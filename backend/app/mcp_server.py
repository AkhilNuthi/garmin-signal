"""MCP (Model Context Protocol) servers over Signal's read-only tools.

Two servers are mounted by ``main.create_app``:

- ``/mcp/``: your own synced data. Every request needs ``Authorization: Bearer <agent token>``
  (enforced in ``auth.require_session``; the token is shown in Settings → AI assistants).
- ``/mcp-demo/``: the synthetic demo athlete, open to anyone who can reach the app.

Each tool in ``agent.tools.TOOLS`` becomes an MCP tool whose parameters are the tool's pydantic
argument model, so MCP, Ask Signal and the weekly report validate arguments identically.
"""
from __future__ import annotations

import inspect
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from pydantic import Field
from starlette.responses import JSONResponse
from starlette.types import Receive, Scope, Send

from . import config
from .agent.tools import TOOLS, Tool, run_tool

INSTRUCTIONS = (
    "Read-only access to a person's Garmin data (sleep, HRV, resting heart rate, training, steps) and their own journal "
    "(mood, energy, tags). Dates are YYYY-MM-DD in the person's timezone. Prefer summarize_metric and compare_periods for "
    "averages and comparisons instead of computing them from raw series. Associations are not causes, and nothing here is "
    "medical advice."
)


def _wrapper(tool: Tool, mode: str):
    """A function whose signature mirrors the tool's argument model, so the MCP SDK derives the same JSON schema."""
    def call(**kwargs: Any) -> dict[str, Any]:
        return run_tool(tool.name, {k: v for k, v in kwargs.items() if v is not None}, mode)

    params = [
        inspect.Parameter(name, inspect.Parameter.KEYWORD_ONLY,
                          annotation=Annotated[field.annotation, Field(description=field.description)] if field.description else field.annotation,
                          default=inspect.Parameter.empty if field.is_required() else field.default)
        for name, field in tool.args.model_fields.items()
    ]
    call.__signature__ = inspect.Signature(params)  # type: ignore[attr-defined]
    call.__annotations__ = {p.name: p.annotation for p in params}
    call.__name__ = tool.name
    return call


def allowed_hosts() -> list[str]:
    """Host headers MCP accepts (DNS-rebinding protection). Add more with SIGNAL_ALLOWED_HOSTS=host1,host2."""
    extra = [h.strip() for h in os.getenv("SIGNAL_ALLOWED_HOSTS", "").split(",") if h.strip()]
    return ["127.0.0.1:*", "localhost:*", "[::1]:*", "127.0.0.1", "localhost", "testserver", *extra]


def build_mcp(mode: Literal["live", "demo"]) -> MCPServer:
    server = MCPServer(
        "Garmin Signal" + (" (demo athlete)" if mode == "demo" else ""),
        instructions=INSTRUCTIONS, version=config.APP_VERSION,
    )
    for tool in TOOLS.values():
        server.add_tool(_wrapper(tool, mode), name=tool.name, description=tool.description,
                        annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False), structured_output=False)
    return server


def http_app(server: MCPServer):
    """Stateless streamable-HTTP app served at the mount path itself (e.g. /mcp/)."""
    hosts = allowed_hosts()
    security = TransportSecuritySettings(
        enable_dns_rebinding_protection=True, allowed_hosts=hosts,
        allowed_origins=[f"http://{h}" for h in hosts] + [f"https://{h}" for h in hosts],
    )
    return server.streamable_http_app(streamable_http_path="/", stateless_http=True, json_response=True, transport_security=security)


class MCPMount:
    """ASGI app mounted at /mcp and /mcp-demo.

    The SDK's session manager can be started only once, but the app's lifespan can run several
    times in one process (tests, reloads), so every lifespan builds a fresh HTTP app around the same server.
    """

    def __init__(self, server: MCPServer):
        self.server = server
        self.app = None

    @asynccontextmanager
    async def running(self) -> AsyncIterator[None]:
        self.app = http_app(self.server)
        try:
            async with self.server.session_manager.run():
                yield
        finally:
            self.app = None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if self.app is None:
            await JSONResponse({"detail": "Signal is starting."}, status_code=503)(scope, receive, send)
            return
        await self.app(scope, receive, send)
