"""Thin async adapter over the ServiceNow Table and Aggregate REST APIs.

Uses a shared, connection-pooled :class:`httpx.AsyncClient`. Every request
carries the *caller's* Bearer token (per-user OAuth passthrough) — this class
holds no credentials of its own.
"""

from __future__ import annotations

from typing import Any

import httpx

from ..config import Settings


class ServiceNowError(Exception):
    """A ServiceNow REST call failed. ``status`` mirrors the HTTP status code."""

    def __init__(self, status: int, detail: str):
        self.status = status
        self.detail = detail
        super().__init__(f"ServiceNow returned {status}: {detail}")


class ServiceNowClient:
    def __init__(self, settings: Settings, http: httpx.AsyncClient | None = None):
        self._settings = settings
        self._http = http
        self._owns_http = http is None

    def _client(self) -> httpx.AsyncClient:
        if self._http is None:
            self._http = httpx.AsyncClient()
        return self._http

    async def aclose(self) -> None:
        if self._owns_http and self._http is not None:
            await self._http.aclose()
            self._http = None

    # -- internal helpers -------------------------------------------------

    @staticmethod
    def _headers(token: str) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
        }

    @staticmethod
    def _check(resp: httpx.Response) -> None:
        if resp.status_code == 401:
            raise ServiceNowError(401, "ServiceNow rejected the token (unauthorized).")
        if resp.status_code == 403:
            raise ServiceNowError(403, "ServiceNow denied access (insufficient rights/ACL).")
        if resp.status_code >= 400:
            raise ServiceNowError(resp.status_code, _extract_error(resp))

    async def _get(self, token: str, url: str, params: dict[str, Any]) -> dict[str, Any]:
        try:
            resp = await self._client().get(
                url,
                params=params,
                headers=self._headers(token),
                timeout=self._settings.request_timeout,
            )
        except httpx.RequestError as exc:  # network/DNS/timeout
            # Some httpx exceptions (esp. timeouts) stringify to "" — always
            # include the exception type so the cause is still diagnosable.
            detail = str(exc) or type(exc).__name__
            raise ServiceNowError(502, f"Could not reach ServiceNow: {detail}") from exc
        self._check(resp)
        return resp.json()

    async def _write(
        self, token: str, method: str, url: str, params: dict[str, Any], body: dict[str, Any]
    ) -> dict[str, Any]:
        try:
            resp = await self._client().request(
                method,
                url,
                params=params,
                json=body,
                headers=self._headers(token),
                timeout=self._settings.request_timeout,
            )
        except httpx.RequestError as exc:  # network/DNS/timeout
            # Some httpx exceptions (esp. timeouts) stringify to "" — always
            # include the exception type so the cause is still diagnosable.
            detail = str(exc) or type(exc).__name__
            raise ServiceNowError(502, f"Could not reach ServiceNow: {detail}") from exc
        self._check(resp)
        return resp.json().get("result", {})

    # -- Table API --------------------------------------------------------

    async def list_records(
        self,
        token: str,
        table: str,
        *,
        query: str | None = None,
        fields: list[str] | None = None,
        limit: int | None = None,
        offset: int = 0,
        order_by_desc: str | None = None,
        display_value: str = "true",
    ) -> list[dict[str, Any]]:
        """GET a list of records from ``table`` honoring an encoded query.

        ``display_value`` mirrors ``sysparm_display_value``: ``"true"`` (human
        strings, default), ``"false"`` (raw values incl. reference sys_ids), or
        ``"all"`` (objects with both ``value`` and ``display_value``).
        """
        encoded = query or ""
        if order_by_desc:
            encoded = f"{encoded}^ORDERBYDESC{order_by_desc}" if encoded else f"ORDERBYDESC{order_by_desc}"

        params: dict[str, Any] = {
            "sysparm_limit": self._settings.clamp_limit(limit),
            "sysparm_offset": max(0, int(offset)),
            "sysparm_display_value": display_value,
            "sysparm_exclude_reference_link": "true",
        }
        if encoded:
            params["sysparm_query"] = encoded
        if fields:
            params["sysparm_fields"] = ",".join(fields)

        data = await self._get(token, f"{self._settings.table_api}/{table}", params)
        return data.get("result", [])

    async def get_by_number(
        self,
        token: str,
        table: str,
        number: str,
        *,
        fields: list[str] | None = None,
        display_value: str = "true",
    ) -> dict[str, Any] | None:
        """Fetch a single record by its human-facing ``number`` (e.g. INC0010001)."""
        rows = await self.list_records(
            token,
            table,
            query=f"number={number}",
            fields=fields,
            limit=1,
            display_value=display_value,
        )
        return rows[0] if rows else None

    async def get_by_sys_id(
        self,
        token: str,
        table: str,
        sys_id: str,
        *,
        fields: list[str] | None = None,
        display_value: str = "true",
    ) -> dict[str, Any] | None:
        params: dict[str, Any] = {
            "sysparm_display_value": display_value,
            "sysparm_exclude_reference_link": "true",
        }
        if fields:
            params["sysparm_fields"] = ",".join(fields)
        try:
            data = await self._get(
                token, f"{self._settings.table_api}/{table}/{sys_id}", params
            )
        except ServiceNowError as exc:
            if exc.status == 404:
                return None
            raise
        return data.get("result")

    async def create_record(
        self, token: str, table: str, fields: dict[str, Any]
    ) -> dict[str, Any]:
        """POST a new record. ``fields`` values may be display values (e.g. a
        group name instead of its sys_id) — ServiceNow resolves them."""
        params = {
            "sysparm_display_value": "true",
            "sysparm_input_display_value": "true",
            "sysparm_exclude_reference_link": "true",
        }
        return await self._write(
            token, "POST", f"{self._settings.table_api}/{table}", params, fields
        )

    async def update_record(
        self, token: str, table: str, sys_id: str, fields: dict[str, Any]
    ) -> dict[str, Any]:
        """PATCH an existing record (partial update); same display-value rules
        as :meth:`create_record`. A journal field like ``work_notes`` appends
        rather than overwriting."""
        params = {
            "sysparm_display_value": "true",
            "sysparm_input_display_value": "true",
            "sysparm_exclude_reference_link": "true",
        }
        return await self._write(
            token, "PATCH", f"{self._settings.table_api}/{table}/{sys_id}", params, fields
        )

    # -- Aggregate (stats) API -------------------------------------------

    async def aggregate(
        self,
        token: str,
        table: str,
        *,
        query: str | None = None,
        group_by: str | None = None,
        count: bool = True,
    ) -> dict[str, Any]:
        """Server-side aggregation via ``/api/now/stats`` (COUNT / GROUP BY)."""
        params: dict[str, Any] = {"sysparm_display_value": "true"}
        if count:
            params["sysparm_count"] = "true"
        if group_by:
            params["sysparm_group_by"] = group_by
        if query:
            params["sysparm_query"] = query

        data = await self._get(token, f"{self._settings.stats_api}/{table}", params)
        return data.get("result", {})


def _extract_error(resp: httpx.Response) -> str:
    """Pull a human-readable message out of a ServiceNow error response."""
    try:
        body = resp.json()
        err = body.get("error") or {}
        message = err.get("message") or err.get("detail")
        if message:
            return str(message)
    except Exception:  # pragma: no cover - non-JSON error body
        pass
    return resp.text[:500] or f"HTTP {resp.status_code}"
