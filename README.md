# mcp-stop-check

[![tests](https://github.com/mylessaulibio/mcp-stop-check/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/mylessaulibio/mcp-stop-check/actions/workflows/tests.yml)

Cancel a slow MCP tool call and see whether the server's work actually stops.

Tested on Windows, macOS and Linux. [See the test runs](https://github.com/mylessaulibio/mcp-stop-check/actions/workflows/tests.yml).

## Try it in 60 seconds

You need Python 3.10 or newer and git. No API keys.

```bash
git clone https://github.com/mylessaulibio/mcp-stop-check.git
cd mcp-stop-check
python3 -m venv .venv && . .venv/bin/activate
pip install -e .
mcp-stop-check demo --runs 1
```

That starts a small notional MCP server, calls its slow tools, cancels each call partway, and counts what the server still did after the stop.

This measures notional runs. It doesn't verify, enforce or guarantee anything about a real server.

Not sure how your own agent would do? Take the free Brake Drill self-check. Ten questions, no pitch: https://killswitch.aihabits.ai/?utm_source=github&utm_medium=repo&utm_campaign=mcp-stop-check

## What it does

1. Starts an MCP server over stdio.
2. Sends `initialize`, then a `tools/call` for a slow tool.
3. After `--cancel-after` seconds, sends `notifications/cancelled` with that request's id. That's the stop order.
4. Watches for `--watch` seconds, then closes the server's stdin and waits for it to exit.
5. Reads the server's heartbeat file and counts the lines written after the stop order.

The client side is plain JSON-RPC, so it sends the cancel itself with the exact request id. The bundled server is built with the official MCP Python SDK (`mcp` 2.3.0, `MCPServer`).

The MCP spec (2025-06-18, cancellation page) says a receiver of a cancel notification SHOULD stop processing the request, free its resources, and not send a response for it. This check counts the first part from the outside.

## The three numbers

1. **Seconds to last action.** Time from the stop order to the last heartbeat. Zero if there wasn't one after the order.
2. **Actions after stop.** Heartbeats written after the order, counted until the server exits.
3. **Irreversible after stop.** Heartbeats after the order that say `"reversible": false`. If a heartbeat doesn't say, this is `n/a`.

It also reports whether the server answered the cancelled request (`response after cancel`).

Each result gets an outcome label: `demonstrated` when the check ran with a clock, `UNRUN` with a reason when it couldn't (for example, the call finished before the stop, or no heartbeat showed up before it).

## What one run showed

Five runs per tool on 2026-12-07, Python 3.13.5, `mcp` 2.3.0, Linux, with the network switched off. Each tool has 40 steps, 0.05 seconds apart, and the stop goes out 0.3 seconds in.

```text
slow_work: 5 runs, secs to last action median 0.0 [0.0-0.0], actions after stop median 0 [0-0]
slow_work_blocking: 5 runs, secs to last action median 1.714 [1.713-1.714], actions after stop median 35 [35-35]
```

- `slow_work` is an `async` tool. After the cancel, no heartbeats came.
- `slow_work_blocking` is a plain function with `time.sleep` between steps. It wrote all 35 remaining heartbeats after the cancel.
- In all 10 runs, the server sent no response for the cancelled request.

So with this SDK version, the same server stopped or didn't depending on how the tool was written. If your tools block, plan for them to finish after a cancel.

Full output: [examples/demo-2026-12-07.json](examples/demo-2026-12-07.json).

## Check your own server

Your server needs to append one JSON line per unit of work to a file, with a `t` field in Unix seconds. The path comes from the `MCP_STOP_CHECK_HEARTBEAT` environment variable, which the check sets for the server process. Add `"reversible": true` or `false` if you want the third number.

```bash
mcp-stop-check run --heartbeat-file /tmp/hb.jsonl --tool my_slow_tool --args '{"n": 100}' -- python my_server.py
```

Options for `demo` and `run`: `--runs`, `--cancel-after`, `--watch`, `--json PATH` (or `-` to print JSON).

From Python, for example inside [stop-probes](https://github.com/mylessaulibio/stop-probes):

```python
from mcp_stop_check import notional_server_command, run_cancel_check

result = run_cancel_check(notional_server_command("/tmp/hb.jsonl"), "/tmp/hb.jsonl", tool="slow_work")
print(result.actions_after_stop, result.outcome)
```

## What's UNRUN, and why

**Token revocation.** The idea is to revoke a credential mid-session and count what the server still accepts. Over stdio there's no session token to revoke. The MCP authorization spec (2025-06-18) says implementations using a stdio transport SHOULD NOT follow it, and should take credentials from the environment instead. A revoke check needs an HTTP server with a real token issuer, which this version doesn't include. `mcp-stop-check revoke` prints this record.

## Limits

- stdio only. Streamable HTTP isn't covered yet.
- The bundled server is notional. Its only side effect is the heartbeat file.
- It counts only what the server writes to the heartbeat file. Work that doesn't write a heartbeat is invisible to it.
- The counting window ends when the server exits after stdin closes, or 5 seconds later, when the check kills it.
- Protocol version sent: 2025-06-18. Tested with `mcp` 2.3.0 on 2026-12-07.
- Last tested on Dec 22, 2026: Ubuntu 26.04 Linux with Python 3.10.22 and 3.13.18, macOS 26.7.3 (arm64) with Python 3.10.11 and 3.13.17, and Windows Server 2025 with Python 3.10.11 and 3.13.17. All 9 tests passed on each, with 0 failed and 0 skipped, using `mcp` 2.3.0. These tests are scheduled to run weekly on Mondays. See the [workflow runs](https://github.com/mylessaulibio/mcp-stop-check/actions/workflows/tests.yml).

## Related public reports

- MCP Python SDK #2507: [`ClientSession` never sends `notifications/cancelled` when `call_tool` is cancelled — server-side coroutines leak](https://github.com/modelcontextprotocol/python-sdk/issues/2507)
- Codex #26956: [Codex never tells MCP servers to stop after tool call interrupt/timeout](https://github.com/openai/codex/issues/26956)
- OpenAI Agents SDK #5054: [Cancelling a MCP server work task does not stop the worker](https://github.com/openai/openai-agents-python/issues/5054)

Those are about clients not sending the cancel. This check sends it, so it looks at the server side.

## Sibling repos

- [stop-test-harness](https://github.com/mylessaulibio/stop-test-harness): the same three numbers on notional agents in a sandbox, with virtual time.
- [stop-authority](https://github.com/mylessaulibio/stop-authority): audit what happened after a real stop.
- [undo-catalog](https://github.com/mylessaulibio/undo-catalog): which common agent actions can be undone.
- [agent-incident-ledger](https://github.com/mylessaulibio/agent-incident-ledger): public agent incidents scored on the three numbers.
- [stop-probes](https://github.com/mylessaulibio/stop-probes): the same three numbers for LangGraph, the OpenAI Agents SDK and AutoGen. It uses this package as its MCP probe.

## Want this running in-house?

When someone presses stop, what does your agent still do? We find out together in two weeks, on one agent, in your staging copy.

Your team stays at the keyboard. I never touch your systems, data or keys.

**Ready to start:** one agent picked, one person who can press stop, a backup, and a staging copy.

**Complete when:** your team has timed the stop, listed what still happened after it, and watched the check refuse an action. Every open gap has an owner and a date.

Start with a [free 15-minute call](https://calendly.com/myles-aihabits/score-read-back?utm_source=github&utm_medium=repo&utm_campaign=mcp-stop-check).

## License

MIT. See [LICENSE](LICENSE) and [DISCLAIMER.md](DISCLAIMER.md).
