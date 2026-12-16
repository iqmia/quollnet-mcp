"""Combined ASGI entrypoint for the existing Quollnet and dedicated CashflowPot MCPs.

The legacy ``app.py`` remains unchanged so its /mcp behavior and compatibility
tools stay intact. Production should run ``combined_app:app`` to expose both MCP
resources from one process and one shared backend-client pool.
"""

from collections.abc import AsyncGenerator
from contextlib import AsyncExitStack, asynccontextmanager
from html import escape
from urllib.parse import urlsplit

from mcp.server.transport_security import TransportSecuritySettings
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse
from starlette.routing import Mount, Route

import app as legacy
from quollnet_mcp.cashflowpot.server import build_cashflowpot_server
from quollnet_mcp.dependencies import (
    qapp_client,
    qauth_client,
    qflow_client,
    qledger_client,
)


settings = legacy.settings
cashflowpot_mcp = build_cashflowpot_server(settings)
_cashflowpot_http_app = cashflowpot_mcp.streamable_http_app(
    streamable_http_path="/",
    json_response=True,
    stateless_http=True,
    transport_security=TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=["mcp.quollnet.com", "mcp.quollnet.com:*"],
        allowed_origins=["https://chatgpt.com"],
    ),
)


class CanonicalCashflowPotPathMiddleware:
    """Internally normalize the exact resource URI without an HTTP redirect.

    Starlette ``Mount('/cashflowpot', ...)`` dispatches subpaths such as
    ``/cashflowpot/`` but does not dispatch the exact no-trailing-slash path.
    QAuth and MCP deliberately use the canonical resource URI
    ``https://mcp.quollnet.com/cashflowpot``. Rewriting only the ASGI routing
    path keeps that public URI exact while letting the mounted MCP app receive
    its expected inner ``/`` path.
    """

    def __init__(self, application, resource_paths=("/cashflowpot",)) -> None:
        self.application = application
        self.resource_paths = resource_paths

    async def __call__(self, scope, receive, send) -> None:
        if (
            scope.get("type") in {"http", "websocket"}
            and scope.get("path") in self.resource_paths
        ):
            scope = dict(scope)
            scope["path"] = scope["path"] + "/"
            scope["raw_path"] = scope["path"].encode("ascii")
        await self.application(scope, receive, send)


async def cashflowpot_protected_resource_metadata(_: Request) -> JSONResponse:
    """Expose RFC 9728 metadata for the mounted CashflowPot resource.

    The MCP SDK creates this route inside its ASGI application. Because that
    application is mounted at ``/cashflowpot``, the generated well-known route
    is otherwise hidden below the mount even though clients are correctly told
    to discover it at the host root.
    """

    return JSONResponse(
        {
            "resource": settings.cashflowpot_mcp_resource_uri,
            "authorization_servers": [settings.qauth_issuer_url],
            "scopes_supported": ["mcp:connect"],
            "bearer_methods_supported": ["header"],
        },
        headers={"Cache-Control": "public, max-age=3600"},
    )


def build_combined_app(configuration):
    """Assemble optional QLedger alongside the unchanged existing MCP surfaces."""
    qledger_mcp = None
    public_support_mcp = None
    routes = [
        Route("/health", legacy.health, methods=["GET"]),
        Route(
            "/.well-known/oauth-protected-resource/cashflowpot",
            cashflowpot_protected_resource_metadata,
            methods=["GET"],
        ),
    ]
    paths = ["/cashflowpot"]
    if configuration.qledger_enabled:
        from quollnet_mcp.qledger.server import build_qledger_server

        qledger_mcp = build_qledger_server(configuration)
        qledger_http_app = qledger_mcp.streamable_http_app(
            streamable_http_path="/",
            json_response=True,
            stateless_http=True,
            transport_security=TransportSecuritySettings(
                enable_dns_rebinding_protection=True,
                allowed_hosts=["mcp.quollnet.com", "mcp.quollnet.com:*"],
                allowed_origins=["https://chatgpt.com"],
            ),
        )

        async def qledger_metadata(_: Request) -> JSONResponse:
            return JSONResponse(
                {
                    "resource": configuration.qledger_mcp_resource_uri,
                    "authorization_servers": [configuration.qauth_issuer_url],
                    "scopes_supported": ["mcp:connect"],
                    "bearer_methods_supported": ["header"],
                },
                headers={"Cache-Control": "public, max-age=3600"},
            )

        routes += [
            Route(
                "/.well-known/oauth-protected-resource/qledger",
                qledger_metadata,
                methods=["GET"],
            ),
            Mount("/qledger", app=qledger_http_app),
        ]
        paths.append("/qledger")
    if configuration.qsupport_public_enabled:
        from quollnet_mcp.qsupport.tools import build_public_support_server

        public_support_mcp = build_public_support_server(configuration)
        public_http_app = public_support_mcp.streamable_http_app(
            streamable_http_path="/", json_response=True, stateless_http=True,
            max_request_body_size=64 * 1024,
            transport_security=TransportSecuritySettings(
                enable_dns_rebinding_protection=True,
                allowed_hosts=["mcp.quollnet.com", "mcp.quollnet.com:*"],
                allowed_origins=["https://chatgpt.com"],
            ),
        )

        async def support_help(_: Request) -> HTMLResponse:
            plugin = configuration.qsupport_plugin_url
            parsed = urlsplit(plugin)
            link = (f'<p><a href="{escape(plugin, quote=True)}">Open the Quollnet Support plugin in ChatGPT</a></p>'
                    if parsed.scheme == "https" and parsed.hostname and not parsed.username and not parsed.password
                    else "")
            return HTMLResponse(
                '<!doctype html><html lang="en"><head><meta charset="utf-8">'
                '<meta name="viewport" content="width=device-width, initial-scale=1">'
                '<title>Quollnet Support</title></head><body><main>'
                '<h1>Quollnet Support</h1><p>Ask questions about supported Quollnet applications '
                'using your own AI assistant. No Quollnet login is required for public knowledge.</p>'
                + link +
                '<p>For compatible MCP clients, add this server address:</p>'
                '<p><code>https://mcp.quollnet.com/support</code></p>'
                '<p>Choose no authentication. Then ask your assistant about the application by name. '
                'Availability of custom MCP connections depends on your AI client and plan.</p>'
                '<p>This service provides public documentation only. For account-specific issues, '
                'continue your existing support email conversation.</p></main></body></html>',
                headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
            )

        routes += [Route("/support-help", support_help, methods=["GET"]),
                   Mount("/support", app=public_http_app)]
        paths.append("/support")
    routes += [
        Mount("/cashflowpot", app=_cashflowpot_http_app),
        Mount("/", app=legacy.mcp_http_app),
    ]

    @asynccontextmanager
    async def lifespan(_: Starlette) -> AsyncGenerator[None, None]:
        async with AsyncExitStack() as stack:
            await stack.enter_async_context(qapp_client)
            await stack.enter_async_context(qauth_client)
            await stack.enter_async_context(qflow_client)
            if qledger_mcp is not None:
                await stack.enter_async_context(qledger_client)
            await stack.enter_async_context(legacy.mcp.session_manager.run())
            await stack.enter_async_context(cashflowpot_mcp.session_manager.run())
            if public_support_mcp is not None:
                await stack.enter_async_context(public_support_mcp.session_manager.run())
            if qledger_mcp is not None:
                await stack.enter_async_context(qledger_mcp.session_manager.run())
            yield

    application = Starlette(routes=routes, lifespan=lifespan)
    application.state.qledger_mcp = qledger_mcp
    application.state.public_support_mcp = public_support_mcp
    application.add_middleware(
        CanonicalCashflowPotPathMiddleware, resource_paths=tuple(paths)
    )
    return application


app = build_combined_app(settings)
qledger_mcp = app.state.qledger_mcp
