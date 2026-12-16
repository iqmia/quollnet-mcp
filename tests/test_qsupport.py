import os
import subprocess
import sys
import textwrap
import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

os.environ.setdefault("QAUTH_APP_ID", "test-app-id")
os.environ.setdefault("QAUTH_PUBLIC_KEY", "test-public-key")
os.environ.setdefault("QAPP_APP_ID", "qapp-test-app")
os.environ.setdefault("CASHFLOWPOT_APP_ID", "cashflowpot-test-app")

from quollnet_mcp.config import get_settings
from quollnet_mcp.qsupport import client
from quollnet_mcp.qsupport.tools import build_public_support_server, register_private_support_tools


def settings():
    return replace(get_settings(), qsupport_app_id="qsupport-test",
                   qsupport_public_enabled=True, qsupport_base_url="https://support.quollnet.com")


class QSupportToolsTests(unittest.IsolatedAsyncioTestCase):
    async def test_tool_sets_are_isolated_and_annotated(self):
        public = build_public_support_server(settings())
        private = MCPServer("test-private")
        register_private_support_tools(private, settings())
        public_tools = {t.name: t for t in await public.list_tools()}
        private_tools = {t.name: t for t in await private.list_tools()}
        self.assertEqual(set(public_tools), {"list_support_apps", "get_support_app",
                                              "search_support_knowledge", "get_support_article"})
        self.assertEqual(len(private_tools), 15)
        self.assertFalse(set(public_tools) & set(private_tools))
        for tool in public_tools.values():
            self.assertTrue(tool.annotations.read_only_hint)
            self.assertEqual(tool.meta["securitySchemes"], [{"type": "noauth"}])
        self.assertFalse(private_tools["reply_qsupport_conversation"].annotations.read_only_hint)
        self.assertEqual(private_tools["reply_qsupport_conversation"].meta["securitySchemes"],
                         [{"type": "oauth2", "scopes": ["mcp:connect"]}])

    async def test_public_calls_never_use_qauth_or_send_token(self):
        public = build_public_support_server(settings())
        with patch.object(client, "get_access_token", side_effect=AssertionError("No public auth")), \
             patch.object(client.qauth_client, "exchange_app_token", new_callable=AsyncMock) as exchange, \
             patch.object(client.QSupportClient, "_request", new_callable=AsyncMock,
                          return_value={"data": {"title": "Overview"}}) as request:
            response = await public.call_tool("get_support_app", {"app_slug": "valrig"})
            self.assertFalse(response.is_error)
            request.assert_awaited_once_with("GET", "/api/public/apps/valrig", params=None)
            exchange.assert_not_awaited()
            with self.assertRaises(ToolError):
                await public.call_tool("get_support_app", {"app_slug": "../api/apps"})
            self.assertEqual(request.await_count, 1)

    async def test_private_exchange_scoped_to_qsupport_and_reply(self):
        private = MCPServer("test-private")
        register_private_support_tools(private, settings())
        with patch.object(client, "get_access_token", return_value=SimpleNamespace(subject="admin", token="mcp-token")), \
             patch.object(client.qauth_client, "exchange_app_token", new_callable=AsyncMock,
                          return_value="app-token") as exchange, \
             patch.object(client.QSupportClient, "_request", new_callable=AsyncMock,
                          return_value={"message": {"delivery_status": "pending"}}) as request:
            response = await private.call_tool("reply_qsupport_conversation",
                {"app_id": "valrig", "conversation_id": "thread-1", "content": "This is the answer."})
            self.assertFalse(response.is_error)
            exchange.assert_awaited_once_with(mcp_access_token="mcp-token", target_app_id="qsupport-test")
            request.assert_awaited_once_with("POST", "/api/apps/valrig/conversations/thread-1/action",
                token="app-token", params=None, payload={"action": "reply", "content": "This is the answer."})

    async def test_private_never_calls_backend_without_identity(self):
        private = MCPServer("test-private")
        register_private_support_tools(private, settings())
        with patch.object(client, "get_access_token", return_value=None), \
             patch.object(client.QSupportClient, "_request", new_callable=AsyncMock) as request:
            with self.assertRaises(ToolError):
                await private.call_tool("list_qsupport_apps", {})
            request.assert_not_awaited()

    async def test_overview_edit_passes_revision_and_explicit_false(self):
        private = MCPServer("test-private")
        register_private_support_tools(private, settings())
        with patch.object(client.QSupportClient, "private", new_callable=AsyncMock,
                          return_value={"data": {"revision": 3}}) as request:
            response = await private.call_tool("edit_qsupport_knowledge", {
                "app_id": "valrig", "knowledge_id": "article-1", "revision": 2,
                "changes": {"is_overview": False, "summary": None}})
            self.assertFalse(response.is_error)
            request.assert_awaited_once_with("PATCH", "/valrig/knowledge/article-1",
                                             payload={"is_overview": False, "summary": None, "revision": 2})


class QSupportMountTests(unittest.TestCase):
    def test_public_endpoint_has_no_oauth_and_private_endpoint_remains_protected(self):
        # SDK session managers are single-lifespan objects. Test the actual
        # combined entrypoint in a fresh process; other suites also start it.
        env = dict(os.environ, QSUPPORT_PUBLIC_ENABLED="true", QSUPPORT_APP_ID="qsupport-test")
        for key in ("ALL_PROXY", "all_proxy", "HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy"):
            env.pop(key, None)
        script = textwrap.dedent("""
            import asyncio
            from starlette.testclient import TestClient
            from combined_app import app
            from app import mcp
            assert app.state.public_support_mcp is not mcp
            assert "reply_qsupport_conversation" in {t.name for t in asyncio.run(mcp.list_tools())}
            headers = {"Accept": "application/json, text/event-stream"}
            with TestClient(app, base_url="https://mcp.quollnet.com") as connection:
                init = connection.post("/support", headers=headers, json={
                    "jsonrpc": "2.0", "id": 1, "method": "initialize",
                    "params": {"protocolVersion": "2025-03-26", "capabilities": {},
                               "clientInfo": {"name": "test", "version": "1"}},
                }, follow_redirects=False)
                assert init.status_code == 200, init.text
                assert "result" in init.json()
                response = connection.post("/support", headers=headers, json={
                    "jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
                    follow_redirects=False)
                assert response.status_code == 200, response.text
                assert len(response.json()["result"]["tools"]) == 4
                assert connection.get("/support-help").status_code == 200
                assert "https://mcp.quollnet.com/support" in connection.get("/support-help").text
                private = connection.post("/mcp", headers=headers, json={
                    "jsonrpc": "2.0", "id": 3, "method": "tools/list", "params": {}},
                    follow_redirects=False)
                assert private.status_code in (401, 403), private.text
        """)
        result = subprocess.run([sys.executable, "-c", script], env=env, capture_output=True,
                                text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
