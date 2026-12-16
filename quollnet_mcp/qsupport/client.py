"""Separate public and private QSupport transport; never forward MCP tokens."""
from typing import Any
from urllib.parse import quote
import re

import httpx
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.mcpserver.exceptions import ToolError

from quollnet_mcp.config import Settings
from quollnet_mcp.dependencies import qauth_client
from quollnet_mcp.services.qauth_client import QAuthClientError


def segment(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", value):
        raise ToolError("Invalid application or record identifier")
    return quote(value, safe="")


class QSupportClient:
    def __init__(self, settings: Settings):
        self.settings = settings

    async def _request(self, method: str, path: str, *, token=None, params=None, payload=None) -> dict[str, Any]:
        headers = {"Accept": "application/json"}
        if token:
            headers["Authorization"] = "Bearer " + token
        try:
            async with httpx.AsyncClient(base_url=self.settings.qsupport_base_url,
                                         timeout=self.settings.qsupport_timeout_seconds,
                                         follow_redirects=False) as client:
                response = await client.request(method, path, headers=headers, params=params, json=payload)
        except httpx.RequestError as error:
            raise ToolError("QSupport is temporarily unavailable") from error
        if not 200 <= response.status_code < 300:
            detail = ""
            try:
                body = response.json()
                if isinstance(body, dict) and isinstance(body.get("message"), str):
                    detail = ": " + body["message"][:300]
            except ValueError:
                pass
            raise ToolError(f"QSupport returned HTTP {response.status_code}{detail}")
        try:
            result = response.json()
        except ValueError as error:
            raise ToolError("Invalid QSupport response") from error
        if not isinstance(result, dict):
            raise ToolError("Invalid QSupport response")
        return result

    async def public_get(self, path: str, params=None):
        return await self._request("GET", "/api/public/apps" + path, params=params)

    async def private(self, method: str, path: str, *, params=None, payload=None):
        access = get_access_token()
        if not access or not access.subject or not self.settings.qsupport_app_id:
            raise ToolError("Authentication and QSupport access are required")
        try:
            token = await qauth_client.exchange_app_token(
                mcp_access_token=access.token, target_app_id=self.settings.qsupport_app_id)
        except QAuthClientError as error:
            raise ToolError(str(error)) from error
        return await self._request(method, "/api/apps" + path, token=token, params=params, payload=payload)
