"""Similar-incident candidate retrieval (Tier 2).

The server does the *bounded retrieval* and a lightweight keyword pre-ranking;
the agent is expected to do the final semantic judgment over the returned
candidates. (No Predictive Intelligence on standard licensing, so this is the
pragmatic split.)
"""

from __future__ import annotations

import re
from typing import Any

from mcp.server.fastmcp import Context, FastMCP

from ..auth import get_bearer_token
from ..config import Settings
from ..servicenow import ServiceNowClient
from .common import READ_ONLY, error_result, not_found

_STOPWORDS = {
    "the", "a", "an", "is", "are", "was", "were", "to", "of", "in", "on", "for",
    "and", "or", "with", "not", "no", "cannot", "cant", "unable", "issue",
    "error", "problem", "when", "after", "from", "this", "that", "it", "at",
}
_CANDIDATE_MULTIPLIER = 5


def register(mcp: FastMCP, client: ServiceNowClient, settings: Settings) -> None:
    @mcp.tool(annotations=READ_ONLY)
    async def find_similar_incidents(
        ctx: Context,
        incident_number: str,
        limit: int | None = None,
    ) -> dict[str, Any]:
        """Find incidents similar to a given incident.

        Retrieves a bounded candidate set (same category, most recent first),
        pre-ranks it by keyword overlap of the short description, and returns the
        top matches. Use the returned candidates to judge true similarity —
        the ``score`` is only a keyword hint, not a semantic verdict.

        Args:
            incident_number: the reference incident (e.g. INC0010001).
            limit: number of similar incidents to return (capped by the server).
        """
        try:
            token = get_bearer_token(ctx)
            top_n = settings.clamp_limit(limit)

            source = await client.get_by_number(
                token, "incident", incident_number.strip(),
                fields=["number", "short_description", "category", "subcategory",
                        "cmdb_ci", "assignment_group"],
                display_value="all",
            )
            if source is None:
                return not_found("incident", incident_number)

            src_num = _val(source.get("number"))
            src_desc = _disp(source.get("short_description")) or ""
            category = _val(source.get("category"))

            # Bounded candidate query: prefer same category; always exclude self.
            clauses = [f"number!={src_num}"]
            if category:
                clauses.append(f"category={category}")
            candidate_query = "^".join(clauses)

            candidates = await client.list_records(
                token, "incident", query=candidate_query,
                fields=["number", "short_description", "state", "priority",
                        "category", "assignment_group", "opened_at",
                        "resolved_at", "close_code", "close_notes"],
                limit=min(top_n * _CANDIDATE_MULTIPLIER, settings.max_limit),
                order_by_desc="opened_at",
            )

            src_tokens = _tokenize(src_desc)
            for c in candidates:
                c["score"] = _overlap(src_tokens, _tokenize(c.get("short_description", "")))
            candidates.sort(key=lambda c: c["score"], reverse=True)

            return {
                "source": {"number": src_num, "short_description": src_desc,
                           "category": _disp(source.get("category"))},
                "count": min(top_n, len(candidates)),
                "candidates": candidates[:top_n],
                "note": "score is a keyword-overlap hint; rank final similarity "
                        "by reading the short descriptions.",
            }
        except Exception as exc:  # noqa: BLE001
            return error_result(exc)


def _tokenize(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", (text or "").lower())
    return {w for w in words if len(w) > 2 and w not in _STOPWORDS}


def _overlap(a: set[str], b: set[str]) -> int:
    return len(a & b)


def _val(field: Any) -> Any:
    return field.get("value") if isinstance(field, dict) else field


def _disp(field: Any) -> Any:
    return field.get("display_value") if isinstance(field, dict) else field
