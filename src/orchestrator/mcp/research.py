"""Streamable HTTP MCP application for research synthesis with pre-discovery origin/auth gate."""

from __future__ import annotations

import inspect
from typing import Any
from fastapi import FastAPI, HTTPException
from mcp.server.fastmcp import FastMCP

# Workaround for Python 3.14 + FastMCP type annotation issue with from_annotations
if not hasattr(inspect, "isclass"):
    setattr(inspect, "isclass", lambda x: isinstance(x, type))

from orchestrator.config import Settings
from orchestrator.research.contracts import ResearchRequest, ResearchResult
from orchestrator.api.dependencies import get_current_mcp_admin_user

MCP_LOOPBACK_ORIGINS = frozenset({"http://localhost", "http://127.0.0.1", "http://[::1]"})


def create_research_mcp_app(fastapi_app: FastAPI) -> Any:
    """Create and return the Streamable HTTP MCP ASGI app wrapped in Origin and Bearer-only auth gates."""

    mcp = FastMCP("Research Orchestrator MCP")

    def execute_research_tool(query: str, dataset: str = "default") -> str:
        req = ResearchRequest(query=query, dataset=dataset)
        service = fastapi_app.state.research_service
        # Handle async execution inside tool wrapper if needed
        import asyncio
        result: ResearchResult = asyncio.run(service.execute(req))
        return str(result.model_dump())

    # Strip annotations to bypass Python 3.14 issubclass string annotation issue in FastMCP
    execute_research_tool.__annotations__ = {}
    mcp.add_tool(execute_research_tool, name="research", description="Execute a grounded research synthesis query across LightRAG and Cognee.")

    # Mount FastMCP streamable HTTP ASGI app
    mcp_asgi = mcp._mcp_server

    class MCPAuthOriginGate:
        def __init__(self, app: Any) -> None:
            self.app = app

        async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
            scope_type = scope.get("type") if isinstance(scope, dict) else getattr(scope, "type", None)
            if scope_type != "http":
                await self.app(scope, receive, send)
                return

            headers = dict(scope.get("headers", []))
            origin_bytes = headers.get(b"origin")
            origin = origin_bytes.decode("utf-8").strip() if origin_bytes else None

            settings: Settings = getattr(fastapi_app.state, "settings", Settings())

            # Origin validation gate
            if origin:
                allowed_set = set(settings.mcp_allowed_origins) | MCP_LOOPBACK_ORIGINS
                if origin not in allowed_set:
                    response = (
                        b"HTTP/1.1 403 Forbidden\r\n"
                        b"Content-Type: text/plain\r\n"
                        b"Content-Length: 17\r\n\r\n"
                        b"Forbidden Origin\r\n"
                    )
                    await send({
                        "type": "http.response.start",
                        "status": 403,
                        "headers": [(b"content-type", b"text/plain")],
                    })
                    await send({
                        "type": "http.response.body",
                        "body": b"Forbidden Origin",
                    })
                    return

            # Bearer-only authentication gate
            auth_bytes = headers.get(b"authorization")
            auth_str = auth_bytes.decode("utf-8").strip() if auth_bytes else ""
            
            if not auth_str.lower().startswith("bearer "):
                await send({
                    "type": "http.response.start",
                    "status": 401,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"www-authenticate", b"Bearer"),
                    ],
                })
                await send({
                    "type": "http.response.body",
                    "body": b'{"detail": "Authentication credentials were not provided"}',
                })
                return

            # Validate bearer token using shared dependency helper
            class MockRequest:
                def __init__(self, scope: dict[str, Any]) -> None:
                    self.scope = scope
                    self.headers = {k.decode("utf-8").lower(): v.decode("utf-8") for k, v in scope.get("headers", [])}
                    self.cookies = {}
                    self.app = fastapi_app

            mock_req = MockRequest(scope)
            session_store = getattr(fastapi_app.state, "session_store", None)

            try:
                await get_current_mcp_admin_user(
                    request=mock_req,  # type: ignore
                    session_store=session_store,
                    db=None,
                )
            except HTTPException as exc:
                await send({
                    "type": "http.response.start",
                    "status": exc.status_code,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"www-authenticate", b"Bearer"),
                    ],
                })
                await send({
                    "type": "http.response.body",
                    "body": f'{{"detail": "{exc.detail}"}}'.encode("utf-8"),
                })
                return

            await self.app(scope, receive, send)

    return MCPAuthOriginGate(mcp_asgi)
