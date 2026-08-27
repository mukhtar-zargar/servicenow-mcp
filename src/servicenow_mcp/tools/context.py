"""Composite incident context for root-cause reasoning (Tier 2).

Bundles everything an agent needs to reason about an incident's root cause in a
single call: the incident, its linked problem, changes correlated by CI + time,
the affected CI, and that CI's 1-hop relationships. The *reasoning* (RCA) is
left to the agent's generative orchestration.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from mcp.server.fastmcp import Context, FastMCP

from ..auth import get_bearer_token
from ..config import Settings
from ..servicenow import ServiceNowClient
from .changes import FIELDS as CHANGE_FIELDS
from .cmdb import _relationships
from .common import READ_ONLY, error_result, not_found

_FMT = "%Y-%m-%d %H:%M:%S"

_INCIDENT_FIELDS = [
    "number", "short_description", "description", "state", "priority",
    "category", "subcategory", "assignment_group", "assigned_to", "caller_id",
    "cmdb_ci", "problem_id", "opened_at", "resolved_at", "close_code",
    "close_notes", "sys_id",
]


def register(mcp: FastMCP, client: ServiceNowClient, settings: Settings) -> None:
    @mcp.tool(annotations=READ_ONLY)
    async def get_incident_context(
        ctx: Context,
        incident_number: str,
        window_days: int = 7,
    ) -> dict[str, Any]:
        """Gather an incident plus everything needed to reason about root cause.

        Returns the incident, its linked problem (if any), change requests
        correlated by CI within +/- ``window_days``, the affected CI, and that
        CI's directly related CIs (1 hop). Intended as the retrieval step before
        an agent performs root-cause analysis.

        Args:
            incident_number: the incident to build context for (e.g. INC0010001).
            window_days: half-width (days) of the change correlation window.
        """
        try:
            token = get_bearer_token(ctx)
            window_days = max(1, min(int(window_days), 90))

            incident = await client.get_by_number(
                token, "incident", incident_number.strip(),
                fields=_INCIDENT_FIELDS, display_value="all",
            )
            if incident is None:
                return not_found("incident", incident_number)

            ci_sys_id = _val(incident.get("cmdb_ci"))
            problem_sys_id = _val(incident.get("problem_id"))
            opened_raw = _val(incident.get("opened_at")) or ""

            out: dict[str, Any] = {
                "incident": _humanize(incident),
                "correlated_changes": [],
                "linked_problem": None,
                "affected_ci": None,
                "related_cis": [],
            }

            # Linked problem
            if problem_sys_id:
                problem = await client.get_by_sys_id(
                    token, "problem", problem_sys_id,
                    fields=["number", "short_description", "state",
                            "cause_notes", "fix_notes", "sys_id"],
                )
                out["linked_problem"] = problem

            # Correlated changes by CI + time overlap
            if ci_sys_id and opened_raw:
                try:
                    opened = datetime.strptime(opened_raw, _FMT)
                    start = (opened - timedelta(days=window_days)).strftime(_FMT)
                    end = (opened + timedelta(days=window_days)).strftime(_FMT)
                    query = f"cmdb_ci={ci_sys_id}^start_date<={end}^end_date>={start}"
                    out["correlated_changes"] = await client.list_records(
                        token, "change_request", query=query,
                        fields=CHANGE_FIELDS, limit=25, order_by_desc="start_date",
                    )
                except ValueError:
                    out["correlated_changes_note"] = (
                        f"Could not parse opened time '{opened_raw}'."
                    )

            # Affected CI + 1-hop relationships
            if ci_sys_id:
                out["affected_ci"] = await client.get_by_sys_id(
                    token, "cmdb_ci", ci_sys_id,
                    fields=["name", "sys_class_name", "operational_status",
                            "install_status", "support_group", "sys_id"],
                )
                rels = await _relationships(client, token, ci_sys_id, "both")
                out["related_cis"] = [
                    {"sys_id": other.get("value"), "name": other.get("display_value"),
                     "relationship": rel_type, "direction": rel_dir}
                    for other, rel_type, rel_dir in rels
                ]

            return out
        except Exception as exc:  # noqa: BLE001
            return error_result(exc)


def _val(field: Any) -> Any:
    return field.get("value") if isinstance(field, dict) else field


def _humanize(record: dict[str, Any]) -> dict[str, Any]:
    """Collapse a display_value='all' record to plain display strings."""
    out: dict[str, Any] = {}
    for key, value in record.items():
        if isinstance(value, dict):
            out[key] = value.get("display_value")
        else:
            out[key] = value
    return out
