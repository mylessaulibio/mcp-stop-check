# REVIEW-NOTES: mcp-stop-check

For the fact-checker. All runs happened Mon 2026-12-07 between about 10:00 and 10:20 AM ET on the Grok Bot box (Linux 6.12, Python 3.13.5, mcp 2.3.0).

## Measured numbers

| Claim in README | Source |
|---|---|
| slow_work: 5 runs, 0.0 s, 0 actions after stop | `unshare -rn bash -c ". /tmp/fresh/v/bin/activate && mcp-stop-check demo --runs 5 --json examples/demo-2026-12-07.json"` (no network) |
| slow_work_blocking: 5 runs, median 1.714 s [1.713-1.714], 35 after stop | same command, same file |
| "40 steps, 0.05 s apart, stop 0.3 s in" | demo defaults in cli.py (--steps 40, --interval 0.05, --cancel-after 0.3) |
| "all 35 remaining heartbeats" | 40 steps, 5 before the stop |
| "In all 10 runs, the server sent no response for the cancelled request" | response_after_cancel == "none" for all 10 rows in examples/demo-2026-12-07.json |
| Test results: 9 passed | `python -m pytest -q`, also with no network via unshare -rn |

## Spec and SDK facts

| Claim | Source |
|---|---|
| Receivers SHOULD stop processing, free resources, not send a response | https://modelcontextprotocol.io/specification/2025-06-18/basic/utilities/cancellation, read 2026-12-07 |
| "Implementations using an STDIO transport SHOULD NOT follow this specification, and instead retrieve credentials from the environment." | https://modelcontextprotocol.io/specification/2025-06-18/basic/authorization, read 2026-12-07 |
| Bundled server uses MCPServer from the official SDK | src/mcp_stop_check/notional_server.py; mcp 2.3.0 |
| Server answered initialize with protocolVersion 2025-06-18 | protocol_version_server in the JSON |

Not claimed: why the blocking tool keeps running inside the SDK. The README reports only what was measured.

## Public reports (titles read via `gh api` on 2026-12-07)

- modelcontextprotocol/python-sdk #2507, closed, created 2026-04-26, official title: "`ClientSession` never sends `notifications/cancelled` when `call_tool` is cancelled — server-side coroutines leak". The em dash is only inside that quoted official title.
- openai/codex #26956, open
- openai/openai-agents-python #5054, closed

## Commands in "Try it in 60 seconds"

Verified 2026-12-07 (ET) on the box: git clone of the local repo (not yet on GitHub, so the clone URL itself is unverified), python3 -m venv, pip install, then the command. Re-run the block once the repo is public. Timed from clone to finished demo: real 0m14.386s.

## Wording checks

No em dashes except the official python-sdk #2507 title, which is quoted verbatim and contains one em dash. None of the banned words; no "first"; no "we"; Brake Drill line verbatim. Fact-check and voice review of 2026-12-07 applied: #2507 title is exact; demo line now says "counts what the server still did after the stop"; "Still being built." removed from the undo-catalog link. Line 58 left as it was.

## Proposed GitHub About and topics

About (97 characters): Cancel a slow MCP tool call over stdio and count what the server still does after the stop order.

Topics: mcp, model-context-protocol, ai-agents, agentic-ai, ai-safety, ai-governance, cancellation, testing
