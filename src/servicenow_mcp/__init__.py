"""Self-hosted ServiceNow MCP server.

Exposes ServiceNow (standard-license REST APIs) to MCP clients such as
Microsoft Copilot Studio, using per-user OAuth 2.0 token passthrough so that
each caller's own ServiceNow ACLs are enforced end to end.
"""

__version__ = "0.1.0"
