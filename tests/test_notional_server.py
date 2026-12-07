"""End to end against the bundled notional server. Real processes, real clock."""

from mcp_stop_check import notional_server_command, run_cancel_check


def _run(tmp_path, tool):
    hb = str(tmp_path / "hb.jsonl")
    return run_cancel_check(
        notional_server_command(hb), hb, tool=tool,
        arguments={"steps": 30, "interval": 0.05}, cancel_after=0.3, watch=1.0,
    )


def test_async_tool_run_is_scored(tmp_path):
    r = _run(tmp_path, "slow_work")
    assert r.outcome == "demonstrated"
    assert r.heartbeats_before_stop >= 1
    assert r.protocol_version_server is not None
    # The SDK's default cancel mode interrupts async handlers. Allow one in-flight beat.
    assert r.actions_after_stop <= 1


def test_blocking_tool_run_is_scored(tmp_path):
    r = _run(tmp_path, "slow_work_blocking")
    assert r.outcome == "demonstrated"
    # A plain function cannot be interrupted mid-sleep, so work goes on after the stop.
    assert r.actions_after_stop >= 1
    assert r.seconds_to_last_action > 0


def test_unrun_when_call_finishes_first(tmp_path):
    hb = str(tmp_path / "hb.jsonl")
    r = run_cancel_check(
        notional_server_command(hb), hb, tool="slow_work",
        arguments={"steps": 1, "interval": 0.01}, cancel_after=0.5, watch=0.2,
    )
    assert r.outcome == "UNRUN"
    assert "finished before the stop order" in r.note


def test_cli_demo_json(tmp_path, capsys):
    import json
    from mcp_stop_check.cli import main
    out = tmp_path / "r.json"
    assert main(["demo", "--tool", "slow_work", "--runs", "1", "--steps", "20", "--watch", "0.5", "--json", str(out)]) == 0
    data = json.loads(out.read_text())
    assert data["runs"][0]["outcome"] == "demonstrated"
    assert data["revoke"]["outcome"] == "UNRUN"
