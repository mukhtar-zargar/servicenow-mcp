# Copilot Studio Agent Setup — Step by Step

A complete, from-scratch walkthrough: expose the local MCP server publicly, register ServiceNow
OAuth, create a Copilot Studio agent, wire the MCP server into it, author instructions, and test
end to end with real ACL enforcement.

This is the hands-on version of the auth flow described in
[docs/DEPLOYMENT.md](DEPLOYMENT.md); reuse this doc for future client engagements.

---

## Part 1 — Expose the local server publicly (dev tunnel)

Copilot Studio calls your MCP server over the internet, so `localhost:8000` isn't reachable from
it. For quick testing, use **Microsoft dev tunnels**. (For production, deploy to Azure Container
Apps instead — see [DEPLOYMENT.md §2](DEPLOYMENT.md#2-host-the-mcp-server) — this tunnel is a
stand-in for that URL during development.)

1. Install the CLI (one-time):
   ```powershell
   winget install Microsoft.devtunnel
   ```
2. Sign in (opens a browser):
   ```powershell
   devtunnel user login
   ```
3. Make sure the MCP server is running locally (`.venv/Scripts/servicenow-mcp`, listening on
   `:8000`), then host a tunnel to it:
   ```powershell
   devtunnel host -p 8000 --allow-anonymous
   ```
   `--allow-anonymous` is required — Copilot Studio's requests won't carry a devtunnel login, only
   the ServiceNow Bearer token. Anyone who guesses the tunnel ID could otherwise reach it, so only
   use this for short-lived testing.
4. Copy the printed public URL, e.g. `https://abcd1234-8000.usw2.devtunnels.ms`. This is your
   **Server URL** for Part 4 below — it will be `<tunnel-url>/mcp`.
5. Confirm it works:
   ```powershell
   curl.exe https://<tunnel-url>/health
   ```
   Expect the same JSON your local `/health` returns: `{"status":"ok","instance":"..."}`.

> **The tunnel URL is ephemeral.** If you restart `devtunnel host`, you get a new URL and must
> update the Server URL in Copilot Studio (Part 4) to match.

---

## Part 2 — Register the ServiceNow OAuth app

(Same as [DEPLOYMENT.md §1](DEPLOYMENT.md#1-servicenow--register-an-oauth-api-endpoint-per-instance) — repeated here so this doc is self-contained.)

1. In ServiceNow: **System OAuth → Application Registry**.
2. **New → Create an OAuth API endpoint for external clients.**
3. Set:
   - **Name:** `Copilot Studio MCP`
   - **Redirect URL:** leave blank for now — you'll paste in Copilot Studio's generated callback
     URL in Part 4.
4. Save, then copy the generated **Client ID** and **Client Secret** — you'll need both shortly.

Endpoints you'll reuse in Part 4:
- Authorization URL: `https://<instance>.service-now.com/oauth_auth.do`
- Token URL: `https://<instance>.service-now.com/oauth_token.do`
- Scope: `useraccount`

---

## Part 3 — Create the Copilot Studio agent

1. Go to [copilotstudio.microsoft.com](https://copilotstudio.microsoft.com/) and pick the right
   environment (top right, if you have more than one).
2. On the **Agents** page, select **Create blank agent**.
   (Skipping the natural-language "describe what you want" flow keeps this predictable — you'll
   author instructions explicitly in Part 5.)
3. On the **Overview** page that appears, select **Edit** under **Details**:
   - **Name:** e.g. `ServiceNow Assistant`
   - **Description:** what it does, e.g. "Looks up ServiceNow incidents, changes, service
     requests, CIs, and knowledge articles, and helps investigate root cause."
   - Save.
4. Leave **Instructions** for now — you'll fill them in after the tool is added (Part 5), so the
   instructions can reference the actual tool names.

---

## Part 4 — Add the MCP server as a tool

1. In your agent, go to **Tools → Add a tool → New tool → Model Context Protocol.**
2. Fill in:
   - **Server name:** `ServiceNow`
   - **Server description:** "ServiceNow incidents, changes, service requests, CIs, knowledge,
     users/groups, plus correlation/trend/impact/similar-incident tools. Incident
     create/update/work-notes are supported but require explicit user confirmation before
     executing." (The orchestrator uses this text to decide when to call the server, so be
     specific.)
   - **Server URL:** `<tunnel-url>/mcp` from Part 1, e.g.
     `https://abcd1234-8000.usw2.devtunnels.ms/mcp`
3. **Authentication → OAuth 2.0 → Manual:**
   - **Client ID / Client Secret:** from Part 2.
   - **Authorization URL:** `https://<instance>.service-now.com/oauth_auth.do`
   - **Token URL template:** `https://<instance>.service-now.com/oauth_token.do`
   - **Refresh URL:** `https://<instance>.service-now.com/oauth_token.do`
   - **Scopes:** `useraccount`
4. Select **Create**. Copilot Studio shows a generated **callback URL** — copy it.
5. Go back to ServiceNow (Part 2's OAuth app) and paste that callback URL into the
   **Redirect URL** field. Save. This closes the OAuth loop between the two systems.
6. Back in Copilot Studio, **Create a new connection** for the tool, then **Add to agent**.
7. All 21 tools should now appear as agent actions (matches
   `.venv/Scripts/python scripts/list_tools.py`). If they don't appear, see Troubleshooting below.

---

## Part 5 — Author agent instructions

Edit the agent's **Instructions** (Overview page → Instructions → Edit) with something like:

```
You help users look up, reason about, and (when explicitly asked) create or update ServiceNow
incidents.

Use the ServiceNow tools as follows:
- Direct lookups (a specific number, or "list incidents assigned to X"): use the matching
  get_*/list_* tool directly (get_incident, list_incidents, get_change_request,
  list_change_requests, get_service_request, get_configuration_item, search_knowledge,
  lookup_user, lookup_group, etc).
- "What changes might have caused this incident?": use correlate_changes_to_incident.
- "What would be impacted if CI X goes down?": use get_ci_impact.
- "Any similar incidents to this one?": call find_similar_incidents, then judge true similarity
  yourself by reading the returned short descriptions — the tool's score is only a keyword hint.
- "Why did this happen?" (root cause): call get_incident_context first to gather the incident,
  linked problem, correlated changes, and related CIs, then reason across that bundle.
- Trends/analytics ("incidents by category last 30 days"): use get_incident_trends. Never try to
  count records yourself from a list — always use the aggregation tool.

WRITE OPERATIONS (create_incident, update_incident, add_work_note) are different — follow this
exact sequence every time, no exceptions:
1. If an incident is being reported by the person you're talking to, for themselves, leave the
   `caller` argument to create_incident UNSET — the server automatically attributes it to the
   real signed-in ServiceNow user, which is more reliable than guessing from a name. Only pass
   `caller` explicitly when the incident is being reported on someone else's behalf, and in that
   case call lookup_user first to resolve the correct person before passing their name.
2. Call the write tool WITHOUT confirm (or confirm=false). It will not change anything; it
   returns a preview of the exact fields that would be written — including who the caller will
   be, so the user can catch a wrong attribution before anything is created.
3. Show the user that preview in plain language and explicitly ask them to confirm.
4. Only if the user clearly says yes, call the same tool again with confirm=true.
5. Never set confirm=true on the first call, and never infer approval from an ambiguous or
   unrelated user message — ask directly and wait for a clear yes.

If the user asks "who am I" or you need to sanity-check the signed-in identity, call
get_current_user — it resolves the real ServiceNow account behind the session, which may differ
from the display name Copilot Studio shows for that person.

Always cite the record number(s) you found or created. If a tool returns an
"authentication_required" or "servicenow_error" result, tell the user plainly rather than
guessing at data.
```

Adjust tone/scope to your engagement. For the full tool list with parameters at any time, run
`scripts/list_tools.py` or open MCP Inspector against the running server (see
[README.md](../README.md#inspect-with-mcp-inspector)).

---

## Part 6 — Test end to end

1. Open the agent's test chat pane (top right in the authoring canvas).
2. Ask for a real incident: `What's the status of INC0010001?`
3. The first tool call should trigger an **OAuth consent card** — sign in with a real ServiceNow
   user. Confirm the agent then returns the actual record.
4. **ACL check (do this — it's the whole point of the design):**
   - Sign in as a **second** ServiceNow user with a more restricted role.
   - Ask the same agent for a record that role shouldn't be able to see.
   - Confirm the agent reports it can't find/access the record (a `servicenow_error` with status
     403, or an empty result) — **not** the record contents.
   - Confirm the first, more-privileged user can still see it.
   - If both users see everything (or nothing), the token isn't actually being enforced per-user —
     stop and revisit Part 4's OAuth config before doing anything further with this agent.
5. **Write-tool check:** ask the agent to `create an incident: printer on 3rd floor is jammed`.
   - It should describe what it *would* create and ask you to confirm — it should **not** create
     anything yet. If the agent creates the record immediately without asking, fix the agent
     instructions in Part 5 before using write tools for real.
   - Say yes. Confirm the agent then calls the tool again and gives you back a real incident
     number. Verify that record actually exists in ServiceNow.

---

## Troubleshooting

- **Tools don't appear after adding the server:** re-check the Server URL includes `/mcp` and that
  `curl <tunnel-url>/health` still returns 200 (the tunnel may have restarted with a new URL).
- **Consent card never appears / immediate error:** double check the callback URL was pasted into
  ServiceNow's OAuth app Redirect URL (Part 4 step 5) — a mismatch here is the most common failure.
- **"Not Acceptable" or similar transport errors:** confirm you're not trying to open `/mcp` in a
  plain browser tab — it only responds to a real MCP client's POST requests, not a GET.
- **Passthrough not working (both users see the same data):** see
  [DEPLOYMENT.md "If token passthrough fails"](DEPLOYMENT.md#if-token-passthrough-fails) for the
  fallback design (Entra ID resource server + on-behalf-of exchange).
