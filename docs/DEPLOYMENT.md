# Deployment & Wiring Guide

This guide covers: (1) registering the ServiceNow OAuth app, (2) hosting the MCP server,
(3) wiring it into Copilot Studio, and (4) the critical Phase-0 auth verification.

> Want a literal click-by-click walkthrough, including creating the Copilot Studio agent from
> scratch and exposing a local server via a dev tunnel? See
> [COPILOT_STUDIO_SETUP.md](COPILOT_STUDIO_SETUP.md).

---

## 1. ServiceNow — register an OAuth API endpoint (per instance)

The server uses **per-user OAuth 2.0 authorization-code** flow, pointed directly at ServiceNow.
Each user's token is forwarded to ServiceNow so their own ACLs apply.

1. In ServiceNow, go to **System OAuth → Application Registry**.
2. Select **New → Create an OAuth API endpoint for external clients**.
3. Set:
   - **Name**: `Copilot Studio MCP`
   - **Redirect URL**: leave blank for now — Copilot Studio generates a callback URL you paste
     back here in step 3 below.
   - **Refresh Token Lifespan / Access Token Lifespan**: per your security policy.
4. Save and copy the generated **Client ID** and **Client Secret**.

Key endpoints (used by Copilot Studio):
- Authorization URL: `https://<instance>.service-now.com/oauth_auth.do`
- Token URL: `https://<instance>.service-now.com/oauth_token.do`
- Scope: `useraccount`

> ACL enforcement is automatic: because each REST call carries the *user's* token, ServiceNow
> applies that user's roles/ACLs. The MCP server needs no elevated service account.

---

## 2. Host the MCP server

The server is a container listening on `/mcp` (Streamable HTTP) with a `/health` probe. It needs
one setting: `SERVICENOW_INSTANCE_URL`. **No ServiceNow credentials are stored** — auth is
per-user passthrough.

### Azure Container Apps (recommended)

```bash
# Build & push image
az acr build -r <registry> -t servicenow-mcp:latest .

# Create the container app (external ingress on 8000)
az containerapp create \
  --name servicenow-mcp \
  --resource-group <rg> \
  --environment <aca-env> \
  --image <registry>.azurecr.io/servicenow-mcp:latest \
  --target-port 8000 \
  --ingress external \
  --min-replicas 0 --max-replicas 3 \
  --env-vars SERVICENOW_INSTANCE_URL=https://<instance>.service-now.com
```

The public URL becomes your MCP **Server URL**: `https://<app>.<region>.azurecontainerapps.io/mcp`.

> Nothing secret lives on the server, so no Key Vault is strictly required for Phase 0. The
> OAuth **client secret** lives in Copilot Studio's connection config, not here.

---

## 3. Copilot Studio — add the MCP server

1. Open your agent → **Tools → Add a tool → New tool → Model Context Protocol**.
2. Fill in:
   - **Server name**: `ServiceNow`
   - **Server description**: what it does (the orchestrator uses this to decide when to call it).
   - **Server URL**: `https://<app>.../mcp`
3. **Authentication → OAuth 2.0 → Manual**:
   - **Client ID / Client Secret**: from ServiceNow (step 1).
   - **Authorization URL**: `https://<instance>.service-now.com/oauth_auth.do`
   - **Token URL template**: `https://<instance>.service-now.com/oauth_token.do`
   - **Refresh URL**: `https://<instance>.service-now.com/oauth_token.do`
   - **Scopes**: `useraccount`
4. Select **Create**. Copy the generated **callback URL** and paste it into the ServiceNow OAuth
   app's **Redirect URL** (step 1).
5. **Add to agent**. The tools appear as actions and stay in sync with the server.

Transport note: Copilot Studio requires the **Streamable** transport
(`x-ms-agentic-protocol: mcp-streamable-1.0`); this server implements it. SSE is not supported.

---

## 4. Phase-0 verification (do this first — it de-risks the whole design)

**Goal:** prove the per-user ServiceNow token reaches the server and ServiceNow enforces ACLs.

1. **Local smoke test** with the MCP Inspector:
   ```bash
   SERVICENOW_INSTANCE_URL=https://<instance>.service-now.com .venv/Scripts/servicenow-mcp
   npx @modelcontextprotocol/inspector   # connect to http://localhost:8000/mcp (Streamable HTTP)
   ```
   Obtain a ServiceNow user access token (OAuth password/authorization-code grant against the
   endpoints above) and set it as the Inspector's Bearer token. Call `get_incident` with a known
   number and confirm the record returns.

2. **ACL test (critical):** repeat with tokens for **two users** of differing roles. A restricted
   user must **not** be able to `get_incident` on a record their ACLs hide, while a permitted user
   can. This proves passthrough + native ACL enforcement.

3. **Copilot Studio end-to-end:** after wiring, ask the agent for a specific incident; confirm the
   consent card appears, the user signs in, and the record returns.

### If token passthrough fails

If Copilot Studio's OAuth will not relay a ServiceNow-audience token to the server, fall back to:
the server becomes its own OAuth resource server (Entra ID) and performs an on-behalf-of / token
exchange to a ServiceNow token. This is more complex and only needed if the direct passthrough
above does not work — verify before building it.

---

## Governance notes

- MCP connectivity in Copilot Studio rides on a Power Platform connector under the hood, so it is
  subject to **Power Platform DLP** policies and **Copilot Credit** metering (per tool call).
- Write tools (`create_incident`, `update_incident`, `add_work_note`) exist and are confirm-gated:
  each defaults to `confirm=false` and returns a preview instead of touching ServiceNow, only
  executing once called again with `confirm=true`. They're also marked without the
  `readOnlyHint` MCP annotation, so compliant clients (Microsoft 365 Copilot, and Copilot Studio
  as that support lands) show their own native confirmation prompt on top. See
  [COPILOT_STUDIO_SETUP.md](COPILOT_STUDIO_SETUP.md) for the agent-instructions wording that
  reinforces this.
- The server caps result sizes (`SERVICENOW_MAX_LIMIT`) and sanitizes free-text query terms to
  prevent overly broad or injected encoded queries.
