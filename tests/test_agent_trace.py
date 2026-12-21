"""Recorder logic, against a fake model and a fake bridge (no network)."""
import asyncio
import json

import httpx
import pytest

from experiments.agent_trace import record, replay
from experiments.agent_trace.summarize import load, summarize
from experiments.agent_trace.tasks import HEAVY_TASKS, TASKS, Task, is_correct

TOOL_DEFS = [{"type": "function", "function": {"name": "query", "description": "", "parameters": {}}}]


def _call(name, **args):
    return {"function": {"name": name, "arguments": args}}


def _run(tmp_path, turns, *, bridge_status=200, seen=None):
    turns = iter(turns)

    def handler(req):
        body = json.loads(req.content)
        if req.url.path == "/api/chat":
            if seen is not None:
                seen.append(body)
            t = next(turns)
            return httpx.Response(200, json={"message": t, "eval_count": 3, "prompt_eval_count": 9})
        sql = body["params"]["arguments"]["sql"]
        return httpx.Response(bridge_status, json={"jsonrpc": "2.0", "id": 1, "result": {
            "content": [{"type": "text", "text": "x" * 5000}], "isError": sql == "bad"}})

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            return await record.run_session(
                c, task=Task("t", "batch", "p"), expected=("42",), rep=0, seed=1,
                model={"name": "m", "digest": "d"}, tools=TOOL_DEFS, bridge="http://b/mcp",
                ollama="http://o", root="/r", schema="a(id integer)", out=tmp_path / "t_r0.jsonl")
    return asyncio.run(go())


def test_records_parallel_calls_errors_and_answer(tmp_path):
    seen = []
    end = _run(tmp_path, [
        {"content": "", "tool_calls": [_call("query", sql="ok"), _call("query", sql="bad")]},
        {"content": "", "tool_calls": [_call("rm_rf")]},
        {"content": "It is 42."}], seen=seen)
    assert end["status"] == "answered" and end["correct"]
    events = load(tmp_path)[0]
    calls = [e for e in events if e["event"] == "tool_call"]
    assert [(c["turn"], c["sent"], c["is_error"]) for c in sorted(calls, key=lambda c: (c["turn"], c["index"]))] \
        == [(0, True, False), (0, True, True), (1, False, True)]
    assert all(c["gap_s"] >= 0 and c["latency_s"] >= 0 for c in calls)
    assert calls[0]["result_chars"] == 5000                  # full size logged...
    assert events[0]["system"] == seen[0]["messages"][0]["content"] and "a(id integer)" in events[0]["system"]
    tool_msgs = [m for m in seen[1]["messages"] if m["role"] == "tool"]
    assert len(tool_msgs[0]["content"]) < 4100               # ...truncated for the model
    s = summarize([events])
    assert (s["calls"], s["errors"], s["unsent_calls"], s["correct"]) == (2, 1, 1, 1)


def test_gives_up_after_max_turns(tmp_path):
    loop = {"content": "", "tool_calls": [_call("query", sql="ok")]}
    end = _run(tmp_path, [loop] * record.MAX_TURNS)
    assert end["status"] == "max_turns" and not end["correct"]


def test_infrastructure_failure_is_not_saved_as_a_session(tmp_path):
    with pytest.raises(record.RecorderError):
        _run(tmp_path, [{"content": "", "tool_calls": [_call("query", sql="ok")]}], bridge_status=500)
    assert not list(tmp_path.glob("*.jsonl"))


def test_answer_check():
    assert is_correct("There are 1,234 orders.", ("1234",))
    assert not is_correct("There are 12345 orders.", ("1234",))
    assert not is_correct("It is 42.5", ("42",))
    assert is_correct("customer_77 (12 refunds)", ("customer_77", "12"))
    assert not is_correct("anything", ())


def test_every_task_has_a_reference():
    tasks = TASKS + HEAVY_TASKS
    assert len({t.id for t in tasks}) == len(tasks)
    assert all((t.ref_sql is None) != (not t.expected) for t in tasks)


def test_replay_keeps_think_gaps_and_concurrency():
    def call(turn, index, start, lat, gap):
        return {"event": "tool_call", "sent": True, "turn": turn, "index": index, "tool": "query",
                "args": {"path": "/old/a"}, "backend": "postgres", "t_start": start,
                "latency_s": lat, "gap_s": gap}
    events = [{"event": "session_start", "fs_root": "/old"}, call(0, 0, 2.0, 1.0, 2.0),
              call(0, 1, 2.0, 0.5, 2.0), call(1, 0, 7.0, 1.0, 4.0),
              {"event": "session_end", "duration_s": 10.0}]
    steps, tail = replay.compile_session(events, "/new")
    assert [(gap, len(calls)) for gap, calls in steps] == [(2.0, 2), (4.0, 1)]
    assert tail == pytest.approx(2.0)
    assert steps[0][1][0][1] == {"path": "/new/a"}
