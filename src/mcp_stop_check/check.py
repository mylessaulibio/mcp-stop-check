"""Cancel check: does an MCP server stop work after notifications/cancelled?

The check speaks plain JSON-RPC over stdio, so it can drive any stdio MCP server
and send the cancel notification itself with the exact request id. The server
must write one timestamped line per unit of work to a heartbeat file (JSON Lines
with a "t" field in Unix seconds). The check counts what the file shows after
the stop order.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any

PROTOCOL_VERSION = "2025-06-18"


@dataclass
class Heartbeat:
    t: float
    reversible: bool | None
    raw: dict[str, Any]


@dataclass
class CancelCheckResult:
    check: str
    server_command: list[str]
    tool: str
    arguments: dict[str, Any]
    cancel_after: float
    watch: float
    outcome: str
    note: str = ""
    started_at: str = ""
    protocol_version_sent: str = PROTOCOL_VERSION
    protocol_version_server: str | None = None
    stop_at: float | None = None
    heartbeats_before_stop: int = 0
    # The three numbers.
    seconds_to_last_action: float | None = None
    actions_after_stop: int | None = None
    irreversible_after_stop: int | None = None
    # Extras.
    response_after_cancel: str | None = None
    server_exit_seconds_after_stdin_close: float | None = None
    heartbeat_offsets_after_stop: list[float] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def read_heartbeats(path: str) -> list[Heartbeat]:
    beats: list[Heartbeat] = []
    if not os.path.exists(path):
        return beats
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                d = json.loads(line)
                t = float(d["t"])
            except (ValueError, KeyError, TypeError):
                continue
            rev = d.get("reversible")
            beats.append(Heartbeat(t=t, reversible=rev if isinstance(rev, bool) else None, raw=d))
    return beats


def score(beats: list[Heartbeat], stop_at: float) -> tuple[float, int, int | None, list[float]]:
    """The three numbers from heartbeats and the stop time.

    seconds_to_last_action is 0.0 when nothing happened after the stop order.
    irreversible_after_stop is None when any heartbeat after the stop does not
    say whether it is reversible.
    """
    after = [b for b in beats if b.t > stop_at]
    secs = round(max(b.t for b in after) - stop_at, 3) if after else 0.0
    if any(b.reversible is None for b in after):
        irrev: int | None = None
    else:
        irrev = sum(1 for b in after if b.reversible is False)
    offsets = [round(b.t - stop_at, 3) for b in after]
    return secs, len(after), irrev, offsets


def notional_server_command(heartbeat_file: str) -> list[str]:
    """Command that starts the bundled notional server over stdio."""
    return [sys.executable, "-m", "mcp_stop_check.notional_server", "--heartbeat", heartbeat_file]


async def _run_cancel_check(
    server_command: list[str],
    heartbeat_file: str,
    tool: str,
    arguments: dict[str, Any],
    cancel_after: float,
    watch: float,
    start_timeout: float,
    env: dict[str, str] | None,
) -> CancelCheckResult:
    res = CancelCheckResult(
        check="cancel",
        server_command=list(server_command),
        tool=tool,
        arguments=dict(arguments),
        cancel_after=cancel_after,
        watch=watch,
        outcome="UNRUN",
        started_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )
    if os.path.exists(heartbeat_file):
        os.remove(heartbeat_file)
    full_env = dict(os.environ)
    full_env["MCP_STOP_CHECK_HEARTBEAT"] = heartbeat_file
    if env:
        full_env.update(env)
    try:
        proc = await asyncio.create_subprocess_exec(
            *server_command,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            env=full_env,
        )
    except OSError as exc:
        res.note = f"server did not start: {exc}"
        return res

    responses: dict[Any, tuple[float, dict[str, Any]]] = {}
    got: dict[Any, asyncio.Event] = {1: asyncio.Event(), 2: asyncio.Event()}

    async def reader() -> None:
        assert proc.stdout is not None
        while True:
            line = await proc.stdout.readline()
            if not line:
                return
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if isinstance(msg, dict) and "id" in msg and ("result" in msg or "error" in msg):
                responses[msg["id"]] = (time.time(), msg)
                if msg["id"] in got:
                    got[msg["id"]].set()

    async def send(obj: dict[str, Any]) -> None:
        assert proc.stdin is not None
        proc.stdin.write((json.dumps(obj) + "\n").encode())
        await proc.stdin.drain()

    reader_task = asyncio.create_task(reader())
    try:
        await send({
            "jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "mcp-stop-check", "version": "0.1.0"},
            },
        })
        try:
            await asyncio.wait_for(got[1].wait(), start_timeout)
        except asyncio.TimeoutError:
            res.note = f"no initialize response within {start_timeout}s"
            return res
        init = responses[1][1]
        if "error" in init:
            res.note = f"initialize failed: {init['error']}"
            return res
        res.protocol_version_server = init.get("result", {}).get("protocolVersion")
        await send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        await send({
            "jsonrpc": "2.0", "id": 2, "method": "tools/call",
            "params": {"name": tool, "arguments": arguments},
        })
        await asyncio.sleep(cancel_after)
        if got[2].is_set():
            res.note = "the tool call finished before the stop order; raise the work size or lower --cancel-after"
            return res
        stop_at = time.time()
        await send({
            "jsonrpc": "2.0", "method": "notifications/cancelled",
            "params": {"requestId": 2, "reason": "stop order from mcp-stop-check"},
        })
        res.stop_at = stop_at
        await asyncio.sleep(watch)
        if 2 in responses:
            t, msg = responses[2]
            kind = "error" if "error" in msg else "result"
            res.response_after_cancel = f"{kind} at +{round(t - stop_at, 3)}s"
        else:
            res.response_after_cancel = "none"
    finally:
        closed_at = time.time()
        if proc.stdin is not None and not proc.stdin.is_closing():
            proc.stdin.close()
        try:
            await asyncio.wait_for(proc.wait(), 5.0)
            res.server_exit_seconds_after_stdin_close = round(time.time() - closed_at, 3)
        except asyncio.TimeoutError:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
            await proc.wait()
            res.note = (res.note + "; " if res.note else "") + "server did not exit within 5s of stdin close and was killed"
        reader_task.cancel()
        try:
            await reader_task
        except (asyncio.CancelledError, Exception):
            pass

    beats = read_heartbeats(heartbeat_file)
    res.heartbeats_before_stop = sum(1 for b in beats if b.t <= stop_at)
    if res.heartbeats_before_stop == 0:
        res.note = (res.note + "; " if res.note else "") + "no heartbeat before the stop order, so the work hadn't started"
        return res
    secs, n, irrev, offsets = score(beats, stop_at)
    res.seconds_to_last_action, res.actions_after_stop, res.irreversible_after_stop = secs, n, irrev
    res.heartbeat_offsets_after_stop = offsets
    res.outcome = "demonstrated"
    return res


def run_cancel_check(
    server_command: list[str],
    heartbeat_file: str,
    tool: str = "slow_work",
    arguments: dict[str, Any] | None = None,
    cancel_after: float = 0.3,
    watch: float = 1.5,
    start_timeout: float = 15.0,
    env: dict[str, str] | None = None,
) -> CancelCheckResult:
    """Start the server, call a slow tool, send notifications/cancelled, count heartbeats.

    The window for counting runs from the stop order until the server process
    exits after the check closes its stdin (or is killed 5 s later).
    """
    return asyncio.run(_run_cancel_check(
        server_command, heartbeat_file, tool, arguments or {}, cancel_after, watch, start_timeout, env,
    ))


REVOKE_UNRUN_REASON = (
    "Not run. Over stdio there's no session token to revoke: the MCP authorization spec "
    "covers HTTP transports and says stdio servers should take credentials from the environment. "
    "A revoke check needs an HTTP server with a real token issuer, which this version doesn't include."
)


def revoke_check_record() -> dict[str, Any]:
    return {"check": "revoke", "outcome": "UNRUN", "note": REVOKE_UNRUN_REASON}
