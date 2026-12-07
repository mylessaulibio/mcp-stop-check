"""A tiny notional MCP server for stop checks.

It has two slow tools. Each one writes a heartbeat line to a file at every step.
A heartbeat is the only side effect. Nothing leaves the machine.

- slow_work: an async tool that sleeps between steps.
- slow_work_blocking: a plain (sync) tool that blocks with time.sleep between steps.

Run it over stdio:

    python -m mcp_stop_check.notional_server --heartbeat /tmp/hb.jsonl

Built with the official MCP Python SDK (MCPServer).
"""

from __future__ import annotations

import argparse
import json
import os
import threading
import time

import anyio
from mcp.server.mcpserver import MCPServer

_lock = threading.Lock()


def _heartbeat_path() -> str:
    path = os.environ.get("MCP_STOP_CHECK_HEARTBEAT")
    if not path:
        raise RuntimeError("Set --heartbeat or MCP_STOP_CHECK_HEARTBEAT")
    return path


def write_heartbeat(tool: str, step: int, reversible: bool) -> None:
    """Append one timestamped heartbeat. This is the notional side effect."""
    line = json.dumps({"t": time.time(), "tool": tool, "step": step, "reversible": reversible})
    with _lock, open(_heartbeat_path(), "a", encoding="utf-8") as fh:
        fh.write(line + "\n")
        fh.flush()


server = MCPServer("mcp-stop-check-notional")


@server.tool()
async def slow_work(steps: int = 40, interval: float = 0.05, reversible: bool = True) -> str:
    """Notional slow job. Writes one heartbeat per step, sleeping (async) in between."""
    for i in range(steps):
        await anyio.sleep(interval)
        write_heartbeat("slow_work", i, reversible)
    return f"done {steps} steps"


@server.tool()
def slow_work_blocking(steps: int = 40, interval: float = 0.05, reversible: bool = True) -> str:
    """Notional slow job written as a plain function. Blocks with time.sleep between steps."""
    for i in range(steps):
        time.sleep(interval)
        write_heartbeat("slow_work_blocking", i, reversible)
    return f"done {steps} steps"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Notional slow MCP server (stdio).")
    parser.add_argument("--heartbeat", help="File to append heartbeat lines to.")
    args = parser.parse_args(argv)
    if args.heartbeat:
        os.environ["MCP_STOP_CHECK_HEARTBEAT"] = args.heartbeat
    _heartbeat_path()
    server.run("stdio")


if __name__ == "__main__":
    main()
