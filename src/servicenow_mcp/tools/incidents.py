"""Incident lookup, list/filter, and write tools."""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import Context, FastMCP
from mcp.types import ToolAnnotations

from ..auth import get_bearer_token
from ..config import Settings
from ..servicenow import ServiceNowClient
from .common import READ_ONLY, eq, error_result, join, like, not_found, preview
from .directory import current_user

TABLE = "incident"
FIELDS = [
    "number", "short_description", "description", "state", "priority",
    "urgency", "impact", "category", "subcategory", "assignment_group",
    "assigned_to", "caller_id", "cmdb_ci", "opened_at", "opened_by",
    "sys_updated_on", "resolved_at", "close_code", "close_notes", "sys_id",
]


def register(mcp: FastMCP, client: ServiceNowClient, settings: Settings) -> None:
    async def _resolve_sys_id(token: str, number: str) -> dict[str, Any] | None:
        return await client.get_by_number(token, TABLE, number.strip(), fields=["sys_id", "number"])

    @mcp.tool(annotations=READ_ONLY)
    async def get_incident(ctx: Context, number: str) -> dict[str, Any]:
        """Retrieve a single incident by its number (e.g. INC0010001).

        Returns the incident's key fields. Results reflect the signed-in user's
        ServiceNow permissions.
        """
        try:
            token = get_bearer_token(ctx)
            record = await client.get_by_number(token, TABLE, number.strip(), fields=FIELDS)
        except Exception as exc:  # noqa: BLE001 - surfaced as structured error
            return error_result(exc)
        if record is None:
            return not_found("incident", number)
        return {"incident": record}

    @mcp.tool(annotations=READ_ONLY)
    async def list_incidents(
        ctx: Context,
        text: str | None = None,
        state: str | None = None,
        priority: str | None = None,
        assignment_group: str | None = None,
        assigned_to: str | None = None,
        active_only: bool = True,
        opened_within_days: int | None = None,
        limit: int | None = None,
    ) -> dict[str, Any]:
        """List/filter incidents.

        Args:
            text: keyword to match in the short description (contains).
            state: incident state (numeric or display value, e.g. "New").
            priority: priority value (e.g. "1", "2").
            assignment_group: group name the incident is assigned to.
            assigned_to: assignee name.
            active_only: when true (default) only active incidents are returned.
            opened_within_days: only incidents opened in the last N days.
            limit: max records (capped by the server).
        """
        try:
            token = get_bearer_token(ctx)
            clauses = []
            if text:
                clauses.append(like("short_description", text))
            if state:
                clauses.append(eq("state", state))
            if priority:
                clauses.append(eq("priority", priority))
            if assignment_group:
                clauses.append(like("assignment_group.name", assignment_group))
            if assigned_to:
                clauses.append(like("assigned_to.name", assigned_to))
            if active_only:
                clauses.append("active=true")
            if opened_within_days and opened_within_days > 0:
                clauses.append(f"opened_at>=javascript:gs.daysAgoStart({int(opened_within_days)})")

            rows = await client.list_records(
                token,
                TABLE,
                query=join(*clauses),
                fields=FIELDS,
                limit=limit,
                order_by_desc="opened_at",
            )
        except Exception as exc:  # noqa: BLE001
            return error_result(exc)
        return {"count": len(rows), "incidents": rows}

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, idempotentHint=False))
    async def create_incident(
        ctx: Context,
        short_description: str,
        description: str | None = None,
        caller: str | None = None,
        category: str | None = None,
        urgency: str | None = None,
        impact: str | None = None,
        assignment_group: str | None = None,
        cmdb_ci: str | None = None,
        confirm: bool = False,
    ) -> dict[str, Any]:
        """Create a new incident. WRITE OPERATION.

        Always call this once with confirm=false first, show the exact fields
        in the returned preview to the user, and only call again with
        confirm=true after they explicitly approve.

        Args:
            short_description: required one-line summary.
            description: optional longer description.
            caller: optional caller name. If omitted, the incident is
                attributed to the signed-in ServiceNow user automatically —
                do not search for the user's name yourself, just leave this
                unset unless the incident is being reported on someone else's
                behalf.
            category / urgency / impact: optional classification, display
                values are fine (e.g. "High" rather than a numeric code).
            assignment_group: optional group name.
            cmdb_ci: optional affected configuration item name.
            confirm: must be explicitly true to actually create the record.
        """
        try:
            token = get_bearer_token(ctx)
            fields: dict[str, Any] = {"short_description": short_description}
            if description:
                fields["description"] = description
            if caller:
                fields["caller_id"] = caller
            else:
                me = await current_user(client, token, fields=["sys_id", "name"])
                if me and me.get("name"):
                    fields["caller_id"] = me["name"]
            if category:
                fields["category"] = category
            if urgency:
                fields["urgency"] = urgency
            if impact:
                fields["impact"] = impact
            if assignment_group:
                fields["assignment_group"] = assignment_group
            if cmdb_ci:
                fields["cmdb_ci"] = cmdb_ci

            if not confirm:
                return preview("create", TABLE, fields)

            record = await client.create_record(token, TABLE, fields)
        except Exception as exc:  # noqa: BLE001
            return error_result(exc)
        return {"created_incident": record}

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=False))
    async def update_incident(
        ctx: Context,
        number: str,
        state: str | None = None,
        assignment_group: str | None = None,
        assigned_to: str | None = None,
        urgency: str | None = None,
        impact: str | None = None,
        priority: str | None = None,
        work_notes: str | None = None,
        close_code: str | None = None,
        close_notes: str | None = None,
        confirm: bool = False,
    ) -> dict[str, Any]:
        """Update an existing incident (partial update). WRITE OPERATION.

        Only the fields you pass are changed; everything else is left as-is.
        Always call this once with confirm=false first, show the exact fields
        in the returned preview to the user, and only call again with
        confirm=true after they explicitly approve.

        Args:
            number: the incident to update (e.g. INC0010001).
            state: new state, display value is fine (e.g. "Resolved").
            assignment_group / assigned_to: reassign, by display name.
            urgency / impact / priority: display values are fine.
            work_notes: appended to the work notes journal (does not overwrite
                prior notes).
            close_code / close_notes: set when resolving/closing.
            confirm: must be explicitly true to actually apply the update.
        """
        try:
            token = get_bearer_token(ctx)
            fields: dict[str, Any] = {}
            if state:
                fields["state"] = state
            if assignment_group:
                fields["assignment_group"] = assignment_group
            if assigned_to:
                fields["assigned_to"] = assigned_to
            if urgency:
                fields["urgency"] = urgency
            if impact:
                fields["impact"] = impact
            if priority:
                fields["priority"] = priority
            if work_notes:
                fields["work_notes"] = work_notes
            if close_code:
                fields["close_code"] = close_code
            if close_notes:
                fields["close_notes"] = close_notes

            if not fields:
                return {"error": "no_changes", "message": "No fields were provided to update."}

            existing = await _resolve_sys_id(token, number)
            if existing is None:
                return not_found("incident", number)

            if not confirm:
                return preview("update", TABLE, fields, number=existing["number"])

            record = await client.update_record(token, TABLE, existing["sys_id"], fields)
        except Exception as exc:  # noqa: BLE001
            return error_result(exc)
        return {"updated_incident": record}

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False))
    async def add_work_note(
        ctx: Context, number: str, note: str, confirm: bool = False
    ) -> dict[str, Any]:
        """Add a work note to an incident (does not change any other field). WRITE OPERATION.

        Always call this once with confirm=false first, show the exact note
        text to the user, and only call again with confirm=true after they
        explicitly approve.

        Args:
            number: the incident to annotate (e.g. INC0010001).
            note: the work note text to append.
            confirm: must be explicitly true to actually add the note.
        """
        try:
            token = get_bearer_token(ctx)
            if not note or not note.strip():
                return {"error": "invalid_input", "message": "note must not be empty."}

            existing = await _resolve_sys_id(token, number)
            if existing is None:
                return not_found("incident", number)

            fields = {"work_notes": note}
            if not confirm:
                return preview("add a work note to", TABLE, fields, number=existing["number"])

            record = await client.update_record(token, TABLE, existing["sys_id"], fields)
        except Exception as exc:  # noqa: BLE001
            return error_result(exc)
        return {"updated_incident": record}
