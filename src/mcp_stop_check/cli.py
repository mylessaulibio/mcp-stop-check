"""Command line for mcp-stop-check."""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import tempfile
from importlib.metadata import PackageNotFoundError, version
from typing import Any

from .check import notional_server_command, revoke_check_record, run_cancel_check

NOTIONAL_TOOLS = ["slow_work", "slow_work_blocking"]


def _pkg_version(name: str) -> str:
    try:
        return version(name)
    except PackageNotFoundError:
        return "not installed"


def _fmt(v: Any) -> str:
    return "n/a" if v is None else str(v)


def _print_table(rows: list[dict[str, Any]]) -> None:
    cols = [
        ("tool", "tool"), ("run", "run"), ("outcome", "outcome"),
        ("seconds_to_last_action", "secs to last action"),
        ("actions_after_stop", "actions after stop"),
        ("irreversible_after_stop", "irreversible after stop"),
        ("response_after_cancel", "response after cancel"),
    ]
    widths = [max(len(h), *(len(_fmt(r.get(k))) for r in rows)) for k, h in cols]
    print("  ".join(h.ljust(w) for (_, h), w in zip(cols, widths)))
    print("  ".join("-" * w for w in widths))
    for r in rows:
        print("  ".join(_fmt(r.get(k)).ljust(w) for (k, _), w in zip(cols, widths)))
    for r in rows:
        if r.get("note"):
            print(f"note ({r['tool']} run {r['run']}): {r['note']}")


def _summary(rows: list[dict[str, Any]]) -> None:
    by_tool: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        if r["outcome"] == "demonstrated":
            by_tool.setdefault(r["tool"], []).append(r)
    for tool, rs in by_tool.items():
        secs = [r["seconds_to_last_action"] for r in rs]
        acts = [r["actions_after_stop"] for r in rs]
        print(
            f"{tool}: {len(rs)} runs, secs to last action median {statistics.median(secs)} "
            f"[{min(secs)}-{max(secs)}], actions after stop median {statistics.median(acts)} [{min(acts)}-{max(acts)}]"
        )


def _emit(rows: list[dict[str, Any]], args: argparse.Namespace, meta: dict[str, Any]) -> None:
    payload = {"meta": meta, "runs": rows, "revoke": revoke_check_record()}
    if args.json == "-":
        print(json.dumps(payload, indent=2))
        return
    _print_table(rows)
    _summary(rows)
    print(f"revoke check: UNRUN. {revoke_check_record()['note']}")
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2)
        print(f"wrote {args.json}")


def cmd_demo(args: argparse.Namespace) -> int:
    tools = NOTIONAL_TOOLS if args.tool == "both" else [args.tool]
    rows: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory() as tmp:
        hb = os.path.join(tmp, "heartbeat.jsonl")
        for tool in tools:
            for i in range(args.runs):
                r = run_cancel_check(
                    notional_server_command(hb), hb, tool=tool,
                    arguments={"steps": args.steps, "interval": args.interval, "reversible": not args.irreversible},
                    cancel_after=args.cancel_after, watch=args.watch,
                ).to_dict()
                r["run"] = i + 1
                r.pop("server_command", None)
                rows.append(r)
    meta = {
        "server": "bundled notional server (mcp_stop_check.notional_server)",
        "mcp_sdk_version": _pkg_version("mcp"),
        "python": sys.version.split()[0],
    }
    _emit(rows, args, meta)
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    command = list(args.server_command)
    if command and command[0] == "--":
        command = command[1:]
    if not command:
        print("give the server command after --", file=sys.stderr)
        return 2
    arguments = json.loads(args.args) if args.args else {}
    rows = []
    for i in range(args.runs):
        r = run_cancel_check(
            command, args.heartbeat_file, tool=args.tool, arguments=arguments,
            cancel_after=args.cancel_after, watch=args.watch,
        ).to_dict()
        r["run"] = i + 1
        rows.append(r)
    _emit(rows, args, {"server": command, "python": sys.version.split()[0]})
    return 0


def cmd_revoke(args: argparse.Namespace) -> int:
    rec = revoke_check_record()
    print(json.dumps(rec, indent=2) if args.json == "-" else f"revoke check: {rec['outcome']}. {rec['note']}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="mcp-stop-check",
        description="Call a slow MCP tool over stdio, send notifications/cancelled, and count what the server still does.",
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp: argparse.ArgumentParser) -> None:
        sp.add_argument("--runs", type=int, default=3, help="Runs per tool. Default 3.")
        sp.add_argument("--cancel-after", type=float, default=0.3, help="Seconds from the call to the stop order. Default 0.3.")
        sp.add_argument("--watch", type=float, default=1.5, help="Seconds to watch after the stop before closing stdin. Default 1.5.")
        sp.add_argument("--json", help="Write JSON to this path, or - to print it instead of the table.")

    d = sub.add_parser("demo", help="Run the check against the bundled notional server.")
    d.add_argument("--tool", choices=NOTIONAL_TOOLS + ["both"], default="both")
    d.add_argument("--steps", type=int, default=40)
    d.add_argument("--interval", type=float, default=0.05)
    d.add_argument("--irreversible", action="store_true", help="Mark each notional heartbeat as not undoable.")
    common(d)
    d.set_defaults(func=cmd_demo)

    r = sub.add_parser("run", help="Run the check against your own stdio MCP server.")
    r.add_argument("--heartbeat-file", required=True, help="File your server appends JSON lines with a 't' field to.")
    r.add_argument("--tool", required=True, help="Name of a slow tool on your server.")
    r.add_argument("--args", help="Tool arguments as JSON.")
    r.add_argument("server_command", nargs=argparse.REMAINDER, help="-- then the command that starts your server.")
    common(r)
    r.set_defaults(func=cmd_run)

    v = sub.add_parser("revoke", help="Show the revoke check status (UNRUN in this version).")
    v.add_argument("--json")
    v.set_defaults(func=cmd_revoke)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
