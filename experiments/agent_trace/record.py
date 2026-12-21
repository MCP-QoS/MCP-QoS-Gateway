"""Record real LLM-agent tool calls against unmodified MCP servers, for later replay.

One agent runs at a time, with no QoS layer, so tool latencies are *unloaded* and the trace
holds only what the agent decides: which calls, with which arguments, after how much thinking.
Each session is one JSONL file (session_start, llm_turn*, tool_call*, session_end). Times are
seconds from session start. `gap_s` is what replay needs: the time from the end of the previous
tool batch (or session start) to this call. Calls the model emits in one turn share `turn` and
are issued concurrently.

Use scripts/record_agent_trace.sh, which starts an isolated database and the MCP bridge.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from dataplane.classifier import BACKEND
from experiments.agent_trace.tasks import SUITES, Task, is_correct

SCHEMA_VERSION = 2            # 2: database schema in the system prompt, prompt logged
# Read-only subset of the two servers' tools.
TOOLS = ("query", "read_text_file", "list_directory", "directory_tree", "search_files", "get_file_info")
OPTIONS = {"temperature": 0.7, "num_ctx": 8192, "num_predict": 1024}
MAX_TURNS = 12
MAX_RESULT_CHARS = 4000      # what the model sees; the full size is recorded
SYSTEM = ("You are a support-desk assistant. Use the tools to answer; never guess. The database is "
          "PostgreSQL with these tables: {schema}. "
          "The team's files are under {root}. When you know the answer, reply with it briefly.")

# The postgres server publishes table schemas as MCP *resources*, which hosts can put in the
# agent's context. The bridge forwards tools only, so the recorder supplies the same facts.
SCHEMA_SQL = ("SELECT string_agg(t, '; ' ORDER BY t) AS s FROM (SELECT table_name || '(' || "
              "string_agg(column_name || ' ' || data_type, ', ' ORDER BY ordinal_position) || ')' AS t "
              "FROM information_schema.columns WHERE table_schema = 'public' GROUP BY table_name) q")


class RecorderError(RuntimeError):
    """Infrastructure failure: the session is void and is rerun, never saved as agent behaviour."""


async def rpc(client: httpx.AsyncClient, url: str, method: str, params: dict) -> dict:
    r = await client.post(url, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
                          timeout=130)
    r.raise_for_status()
    return r.json()


def result_text(msg: dict) -> tuple[str, bool]:
    """Text and error flag of a tools/call response."""
    if "error" in msg:
        return str(msg["error"].get("message", msg["error"])), True
    res = msg.get("result") or {}
    text = "\n".join(c.get("text", "") for c in res.get("content", []) if c.get("type") == "text")
    return text, bool(res.get("isError"))


async def chat(client: httpx.AsyncClient, ollama: str, model: str, messages: list[dict],
               tools: list[dict], seed: int) -> dict:
    try:
        r = await client.post(f"{ollama}/api/chat", timeout=600, json={
            "model": model, "messages": messages, "tools": tools, "stream": False,
            "think": False, "options": {**OPTIONS, "seed": seed}})
        r.raise_for_status()
        return r.json()
    except (httpx.HTTPError, json.JSONDecodeError) as e:
        raise RecorderError(f"model call failed: {type(e).__name__}: {e}") from e


async def run_session(client: httpx.AsyncClient, *, task: Task, expected: tuple[str, ...], rep: int,
                      seed: int, model: dict, tools: list[dict], bridge: str, ollama: str,
                      root: str, schema: str, out: Path) -> dict:
    """Record one session. The file gets its final name only when the session is complete."""
    part = out.with_suffix(".partial")
    allowed = {t["function"]["name"] for t in tools}
    system = SYSTEM.format(root=root, schema=schema)
    messages: list[dict] = [{"role": "system", "content": system},
                            {"role": "user", "content": task.prompt}]
    n_calls = n_errors = 0
    status, answer = "max_turns", ""
    with part.open("w") as f:
        def emit(event: str, **kw: Any) -> None:
            f.write(json.dumps({"event": event, **kw}) + "\n")
            f.flush()

        emit("session_start", schema=SCHEMA_VERSION, session=out.stem, task=task.id, tier=task.tier,
             rep=rep, seed=seed, model=model, options=OPTIONS, max_turns=MAX_TURNS,
             system=system, prompt=task.prompt, expected=list(expected), fs_root=root,
             utc=datetime.now(timezone.utc).isoformat(timespec="seconds"))
        t0 = time.perf_counter()
        now = lambda: time.perf_counter() - t0  # noqa: E731
        ready = 0.0                          # when the agent could start thinking

        async def one(turn: int, k: int, name: str, args: dict, gap_from: float) -> tuple[str, bool]:
            start = now()
            if name in allowed:
                try:
                    text, err = result_text(await rpc(client, bridge, "tools/call",
                                                      {"name": name, "arguments": args}))
                except (httpx.HTTPError, json.JSONDecodeError) as e:
                    raise RecorderError(f"bridge call failed: {type(e).__name__}: {e}") from e
            else:
                text, err = f"unknown tool {name!r}", True   # never reaches a server
            emit("tool_call", turn=turn, index=k, tool=name, args=args, sent=name in allowed,
                 backend=BACKEND.get(name, "unknown"), t_start=round(start, 6),
                 gap_s=round(start - gap_from, 6), latency_s=round(now() - start, 6),
                 is_error=err, result_chars=len(text))
            return text, err

        for turn in range(MAX_TURNS):
            start = now()
            j = await chat(client, ollama, model["name"], messages, tools, seed + turn)
            msg = j.get("message") or {}
            calls = msg.get("tool_calls") or []
            emit("llm_turn", turn=turn, t_start=round(start, 6), duration_s=round(now() - start, 6),
                 prompt_tokens=j.get("prompt_eval_count"), output_tokens=j.get("eval_count"),
                 load_s=round((j.get("load_duration") or 0) / 1e9, 6), n_tool_calls=len(calls))
            if not calls:
                answer = (msg.get("content") or "").strip()
                status = "answered" if answer else "empty"
                break
            messages.append({"role": "assistant", "content": msg.get("content") or "",
                             "tool_calls": calls})
            parsed = []
            for c in calls:
                fn = c.get("function") or {}
                args = fn.get("arguments")
                parsed.append((str(fn.get("name")), args if isinstance(args, dict) else {}))
            results = await asyncio.gather(*(one(turn, k, n, a, ready)
                                             for k, (n, a) in enumerate(parsed)))
            ready = now()
            for (name, _), (text, err) in zip(parsed, results):
                n_calls += 1
                n_errors += err
                shown = text[:MAX_RESULT_CHARS] + ("\n[truncated]" if len(text) > MAX_RESULT_CHARS else "")
                messages.append({"role": "tool", "tool_name": name, "content": shown})
        end = {"status": status, "answer": answer, "correct": is_correct(answer, expected),
               "duration_s": round(now(), 6), "tool_calls": n_calls, "tool_errors": n_errors}
        emit("session_end", **end)
    part.rename(out)
    return end


async def first_row(client: httpx.AsyncClient, bridge: str, sql: str) -> tuple[str, ...]:
    text, err = result_text(await rpc(client, bridge, "tools/call",
                                      {"name": "query", "arguments": {"sql": sql}}))
    if err:
        raise RecorderError(f"reference query failed: {text}")
    return tuple(str(v) for v in json.loads(text)[0].values())


async def main_async(a: argparse.Namespace) -> None:
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    tasks = [t for t in SUITES[a.suite] if not a.tasks or t.id in a.tasks.split(",")]
    if not tasks:
        raise SystemExit("no matching tasks")
    async with httpx.AsyncClient() as client:
        tags = (await client.get(f"{a.ollama}/api/tags", timeout=10)).json()["models"]
        found = next((m for m in tags if m["name"] == a.model), None)
        if found is None:
            raise SystemExit(f"model {a.model} is not installed in Ollama")
        model = {"name": found["name"], "digest": found["digest"]}
        defs = (await rpc(client, a.bridge, "tools/list", {}))["result"]["tools"]
        tools = [{"type": "function", "function": {
            "name": d["name"], "description": d.get("description", ""),
            "parameters": d["inputSchema"]}} for d in defs if d["name"] in TOOLS]
        if len(tools) != len(TOOLS):
            raise RecorderError(f"bridge offers {[t['function']['name'] for t in tools]}, need {TOOLS}")
        refs = {t.id: await first_row(client, a.bridge, t.ref_sql) if t.ref_sql else t.expected
                for t in tasks}
        schema = (await first_row(client, a.bridge, SCHEMA_SQL))[0]
        # Load the model first, so the first session's think time holds no load time.
        await chat(client, a.ollama, a.model, [{"role": "user", "content": "Reply OK."}], [], 0)
        for rep in range(a.reps):
            for t in tasks:
                path = out / f"{t.id}_r{rep}.jsonl"
                if path.exists():
                    print(f"skip {path.name} (already recorded)", flush=True)
                    continue
                digest = hashlib.sha256(f"{a.seed}:{t.id}:{rep}".encode()).digest()
                end = await run_session(
                    client, task=t, expected=refs[t.id], rep=rep,
                    seed=int.from_bytes(digest[:4], "big") >> 1, model=model, tools=tools,
                    bridge=a.bridge, ollama=a.ollama, root=a.fs_root,
                    schema=schema, out=path)
                print(f"{path.stem:24s} {end['status']:9s} correct={end['correct']!s:5s} "
                      f"calls={end['tool_calls']} errors={end['tool_errors']} "
                      f"{end['duration_s']:.1f}s", flush=True)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--out", required=True)
    p.add_argument("--fs-root", required=True)
    p.add_argument("--model", default="qwen3:8b")
    p.add_argument("--suite", choices=SUITES, default="light")
    p.add_argument("--reps", type=int, default=1)
    p.add_argument("--seed", type=int, default=18)
    p.add_argument("--tasks", default="", help="comma-separated task ids (default: all)")
    p.add_argument("--bridge", default="http://127.0.0.1:8021/mcp")
    p.add_argument("--ollama", default="http://127.0.0.1:11434")
    asyncio.run(main_async(p.parse_args()))


if __name__ == "__main__":
    main()
