"""Change-to-incident correlation (Tier 2, deterministic).

Finds change requests that touched the same CI as an incident within a time
window around when the incident was opened. This is deterministic correlation —
the agent can then explain *why* a change is a likely contributor.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from mcp.server.fastmcp import Context, FastMCP

from ..auth import get_bearer_token
from ..config import Settings
from ..servicenow import ServiceNowClient
from .changes import FIELDS as CHANGE_FIELDS
from .common import READ_ONLY, error_result, not_found

_FMT = "%Y-%m-%d %H:%M:%S"


def register(mcp: FastMCP, client: ServiceNowClient, settings: Settings) -> None:
    @mcp.tool(annotations=READ_ONLY)
    async def correlate_changes_to_incident(
        ctx: Context,
        incident_number: str,
        window_days: int = 7,
    ) -> dict[str, Any]:
        """Find change requests likely related to an incident.

        Returns changes on the incident's CI whose planned window overlaps a
        +/- ``window_days`` window around the incident's opened time.

        Args:
            incident_number: the incident to correlate (e.g. INC0010001).
            window_days: half-width of the time window in days (default 7).
        """
        try:
            token = get_bearer_token(ctx)
            window_days = max(1, min(int(window_days), 90))

            incident = await client.get_by_number(
                token, "incident", incident_number.strip(),
                fields=["number", "short_description", "cmdb_ci", "opened_at"],
                display_value="all",
            )
            if incident is None:
                return not_found("incident", incident_number)

            ci = _ref_value(incident.get("cmdb_ci"))
            if not ci:
                return {
                    "incident": _summ(incident),
                    "correlated_changes": [],
                    "note": "This incident has no associated CI, so change "
                            "correlation by CI is not possible.",
                }

            opened_raw = _ref_value(incident.get("opened_at")) or ""
            try:
                opened = datetime.strptime(opened_raw, _FMT)
            except ValueError:
                return {
                    "incident": _summ(incident),
                    "correlated_changes": [],
                    "note": f"Could not parse the incident's opened time "
                            f"('{opened_raw}'); cannot compute a time window.",
                }

            start = (opened - timedelta(days=window_days)).strftime(_FMT)
            end = (opened + timedelta(days=window_days)).strftime(_FMT)
            # Overlap test: change starts before window end AND ends after window start.
            query = (
                f"cmdb_ci={ci}^start_date<={end}^end_date>={start}"
            )
            changes = await client.list_records(
                token, "change_request", query=query,
                fields=CHANGE_FIELDS, limit=50, order_by_desc="start_date",
            )
            return {
                "incident": _summ(incident),
                "ci_sys_id": ci,
                "window_days": window_days,
                "correlated_count": len(changes),
                "correlated_changes": changes,
            }
        except Exception as exc:  # noqa: BLE001
            return error_result(exc)


def _ref_value(field: Any) -> Any:
    """Extract the raw value from a display_value='all' field object."""
    if isinstance(field, dict):
        return field.get("value")
    return field


def _summ(incident: dict[str, Any]) -> dict[str, Any]:
    def disp(f: str) -> Any:
        v = incident.get(f)
        return v.get("display_value") if isinstance(v, dict) else v

    return {
        "number": disp("number"),
        "short_description": disp("short_description"),
        "cmdb_ci": disp("cmdb_ci"),
        "opened_at": disp("opened_at"),
    }
