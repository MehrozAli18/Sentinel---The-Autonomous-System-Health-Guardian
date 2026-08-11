"""
mcp_server/client.py
---------------------
Beginner note: MCP tools are called over an async protocol (stdio), but
CrewAI tools are plain synchronous Python functions. This file is a small
adapter: it starts the MCP server (mcp_server/server.py) as a subprocess
ONE time, keeps the connection open, and exposes plain sync functions like

    call_tool("get_system_logs", {"log_level": "ERROR"})

Every agent tool in agents/*.py calls through THIS file, and this file is
the only place that talks to the MCP server. That's what makes MCP "the
only entry point": agents never import db_connector, guardrails, or the
knowledge base directly -- only mcp_server/client.py does, and only
because it IS the MCP layer.
"""

import asyncio
import json
import os
import sys
import threading
from contextlib import AsyncExitStack

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

SERVER_SCRIPT = os.path.join(os.path.dirname(__file__), "server.py")


class _MCPClientLoop:
    """
    Runs a persistent asyncio event loop on a background thread and keeps a
    single MCP ClientSession alive for the lifetime of the program. Agents
    just call `call_tool(...)` synchronously; this class hides all the
    async plumbing.
    """

    def __init__(self):
        self._loop = asyncio.new_event_loop()
        self._ready = threading.Event()
        self._session: ClientSession | None = None
        self._stack: AsyncExitStack | None = None
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()
        self._ready.wait(timeout=30)

    def _run_loop(self):
        asyncio.set_event_loop(self._loop)
        self._loop.run_until_complete(self._connect())
        self._ready.set()
        self._loop.run_forever()

    async def _connect(self):
        self._stack = AsyncExitStack()
        params = StdioServerParameters(command=sys.executable, args=[SERVER_SCRIPT])
        read, write = await self._stack.enter_async_context(stdio_client(params))
        session = await self._stack.enter_async_context(ClientSession(read, write))
        await session.initialize()
        self._session = session

    def call_tool(self, name: str, arguments: dict) -> dict:
        future = asyncio.run_coroutine_threadsafe(
            self._session.call_tool(name, arguments), self._loop
        )
        result = future.result(timeout=30)
        # MCP tool results come back as a list of content blocks; our tools
        # always return a single JSON-serializable dict via FastMCP, which
        # arrives as a text block containing JSON.
        text = result.content[0].text
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return {"raw": text}

    def close(self):
        """
        Beginner note: anyio's cancel-scope machinery only allows the same
        asyncio Task that opened the connection to close it. Since our
        connection was opened inside the background loop's `_connect()`
        task, we schedule the *close* to run as a continuation of that same
        task, then simply stop the loop. This avoids a
        'cancel scope in a different task' error while still shutting the
        MCP server subprocess down cleanly (closing its stdio pipes causes
        it to exit).
        """
        async def _shutdown():
            if self._stack:
                try:
                    await self._stack.aclose()
                except RuntimeError:
                    # anyio cancel-scopes are task-bound; closing from a
                    # continuation of the original task can raise a benign
                    # RuntimeError here. The subprocess's stdio pipes still
                    # get closed, which is what actually stops it.
                    pass
            self._loop.stop()

        self._loop.call_soon_threadsafe(lambda: self._loop.create_task(_shutdown()))
        self._thread.join(timeout=10)


_client_singleton: _MCPClientLoop | None = None


def _get_client() -> _MCPClientLoop:
    global _client_singleton
    if _client_singleton is None:
        _client_singleton = _MCPClientLoop()
    return _client_singleton


def call_tool(name: str, arguments: dict | None = None) -> dict:
    """Public sync function every agent tool calls. e.g.:
    call_tool("get_system_logs", {"log_level": "ERROR", "limit": 10})
    """
    return _get_client().call_tool(name, arguments or {})


def shutdown():
    """Call at program exit to cleanly stop the MCP server subprocess."""
    global _client_singleton
    if _client_singleton is not None:
        _client_singleton.close()
        _client_singleton = None


if __name__ == "__main__":
    # Manual smoke test: `python -m mcp_server.client`
    print(call_tool("get_system_logs", {"log_level": "ERROR", "limit": 3}))
    print(call_tool("query_database", {"nl_query": "which servers are unhealthy"}))
    print(call_tool("execute_system_command", {"command": "system_reboot", "target_server_id": "SRV-002"}))
    shutdown()
