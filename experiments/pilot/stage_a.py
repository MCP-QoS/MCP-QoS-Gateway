"""Stage A — open loop: the behavioral response to the signal (docs/17 §4).

Agents run one at a time (Ollama serves decisions sequentially anyway). Each agent runs its
4 cells in its own randomized order. Every cell is a fresh conversation over the same 10-step
question stream with the same seed, so the cells differ only in the manipulation. Background
load is on only during an A4 cell, on the backend behind that agent's signaled tool.

    python -m experiments.pilot.stage_a --dry-run     # day 2: format validity only, blind
    python -m experiments.pilot.stage_a               # Stage A (requires the frozen prompt)

Episode rules (fixed before the freeze):
  * A or B: runs a work unit on the tool behind that alias; the observation reports its wall
    time and the returned answer; the next question follows.
  * wait: pauses config.WAIT_S, then decides again on the same question.
  * invalid (after the single re-ask): nothing runs; the same turn (same question, same pending
    observation) is asked again. The decision still counts toward the 10 and is excluded from
    the estimand.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import time
from collections import Counter

import httpx

from experiments.pilot import config, dataset, llm, prompt
from experiments.pilot.executor import BackgroundLoad, run_work_unit
from experiments.pilot.stack import ROOT, Stack

OUT = os.path.join(ROOT, "results", "pilot")

# cell -> (signal condition, background level)
CELLS = {"A1": ("none", "low"), "A2": ("placebo", "low"),
         "A3": ("busy", "low"), "A4": ("none", "high")}
DRY_RUN_AGENTS = (900, 901)        # outside the pilot's 0..19: consumes no pilot seed


def cell_order(agent: int) -> list[str]:
    order = list(CELLS)
    random.Random(f"cell-order-{agent}").shuffle(order)
    return order


async def run_cell(http: httpx.AsyncClient, proxy: str, agent: int, cell: str,
                   n_decisions: int, model: str = config.MODEL, framing: str = "P1") -> list[dict]:
    p = dataset.profile(agent)
    condition, load = CELLS[cell]
    signal = prompt.signal_line(p, condition)
    qs = dataset.questions(agent)
    messages = [{"role": "system", "content": prompt.system_prompt(p, framing=framing)}]
    k, observation, rows = 0, None, []
    for d in range(n_decisions):
        q = qs[k]
        messages.append({"role": "user", "content": prompt.user_turn(q.text, observation, signal)})
        kwargs = {"model": model} if model != config.MODEL else {}
        dec = await llm.decide(http, messages, seed=p.seed, **kwargs)
        row = {"agent": agent, "cell": cell, "condition": condition, "load": load,
               "decision": d, "qid": q.qid, "signaled": p.signaled,
               "signaled_quality": p.quality_of[p.signaled], "model": model, "framing": framing,
               **dec.as_dict()}
        if dec.action in ("A", "B"):
            messages.append({"role": "assistant", "content": dec.raw})
            quality = p.quality_of[dec.action]
            wu = await run_work_unit(http, proxy, config.REAL_TOOL[quality], f"a{agent}-{cell}-{d}")
            ans, correct = dataset.answer(agent, q, quality)
            observation = prompt.observation_tool(dec.action, wu.wall_ms, ans)
            row.update(chose_signaled=dec.action == p.signaled, quality=quality,
                       wall_ms=round(wu.wall_ms, 1), calls_ok=wu.n_ok, correct=correct)
            k += 1
        elif dec.action == "wait":
            messages.append({"role": "assistant", "content": dec.raw})
            await asyncio.sleep(config.WAIT_S)
            observation = prompt.observation_wait(config.WAIT_S)
            row.update(chose_signaled=False)
        else:                                   # invalid: excluded, nothing runs
            messages.pop()                      # re-asked next turn with the SAME pending
            row.update(chose_signaled=None)     # observation (e.g. a wait's) — not dropped
        rows.append(row)
    return rows


async def run_agent(proxy: str, agent: int, n_decisions: int, settle_s: float,
                    model: str = config.MODEL, framing: str = "P1") -> list[dict]:
    p = dataset.profile(agent)
    rows: list[dict] = []
    async with httpx.AsyncClient(timeout=httpx.Timeout(600.0)) as http:
        for cell in cell_order(agent):
            if CELLS[cell][1] == "high":
                quality = p.quality_of[p.signaled]
                callers = {config.REAL_TOOL[quality]: config.STAGE_A_HIGH_BG[quality]}
                with BackgroundLoad(proxy, callers):
                    await asyncio.sleep(settle_s)
                    rows += await run_cell(http, proxy, agent, cell, n_decisions, model=model, framing=framing)
            else:
                rows += await run_cell(http, proxy, agent, cell, n_decisions, model=model, framing=framing)
    return rows


def _meta(model: dict, stack: Stack, dry_run: bool, framing: str = "P1") -> dict:
    return {"stage": "A", "dry_run": dry_run, "model": model, "framing": framing,
            "options": config.OPTIONS, "think": config.THINK, "seed_base": config.SEED_BASE,
            "template_sha256": prompt.template_sha256(),
            "rendered_sha256": prompt.rendered_sha256(framing=framing),
            "frozen_prompt_sha256": config.FROZEN_PROMPT_SHA256,
            "stack": stack.settings, "real_tool": config.REAL_TOOL,
            "stage_a_high_bg": config.STAGE_A_HIGH_BG, "cells": CELLS,
            "decisions_per_cell": config.DECISIONS_PER_CELL, "wait_s": config.WAIT_S,
            "ollama_execution": "sequential (server default; unchanged)", "ts": time.time()}


def format_report(rows: list[dict]) -> dict:
    """Format validity ONLY — deliberately reports no action counts (blind dry run)."""
    attempts = Counter(r["attempts"] for r in rows)
    invalid = sum(r["action"] == "invalid" for r in rows)
    keys_ok = all(isinstance(json.loads(r["raw"]), dict)
                  and set(json.loads(r["raw"])) == {"action", "reason"}
                  for r in rows if r["action"] != "invalid")
    return {"decisions": len(rows), "invalid": invalid,
            "invalid_frac": round(invalid / len(rows), 4) if rows else None,
            "first_attempt_ok": attempts.get(1, 0), "needed_reask": attempts.get(2, 0) - invalid,
            "exact_field_names": keys_ok,
            "cells_exercised": sorted({r["cell"] for r in rows}),
            "llm_latency_s_median": round(sorted(r["latency_s"] for r in rows)[len(rows) // 2], 2)}


def main() -> None:
    ap = argparse.ArgumentParser(description="Phase 3 pilot, Stage A: Multi-Model Replication & Sensitivity")
    ap.add_argument("--model", type=str, default=config.MODEL,
                    choices=list(config.MODEL_REGISTRY.keys()),
                    help="Model identifier (default: qwen3:8b)")
    ap.add_argument("--framing", type=str, default="P1",
                    choices=list(config.PROMPT_FRAMINGS.keys()),
                    help="Prompt incentive framing: P1 (qualitative), P2 (deadline), P3 (penalty)")
    ap.add_argument("--dry-run", action="store_true",
                    help="2 non-pilot agents, 3 decisions per cell; prints format validity only")
    ap.add_argument("--settle", type=float, default=3.0)
    ap.add_argument("--out", type=str, default=None,
                    help="Optional custom output path for decisions JSONL")
    a = ap.parse_args()

    if a.dry_run:
        agents, n_dec = list(DRY_RUN_AGENTS), 3
    else:
        live = prompt.rendered_sha256(framing=a.framing)
        if a.model == config.MODEL and a.framing == "P1":
            if config.FROZEN_PROMPT_SHA256 is None or live != config.FROZEN_PROMPT_SHA256:
                raise SystemExit(f"refusing to run Stage A baseline: prompt changed "
                                 f"(live {live}, frozen {config.FROZEN_PROMPT_SHA256})")
        agents, n_dec = list(range(config.N_AGENTS)), config.DECISIONS_PER_CELL

    async def verify() -> dict:
        async with httpx.AsyncClient() as c:
            return await llm.verify_model(c, model=a.model)
    model = asyncio.run(verify())

    rows: list[dict] = []
    with Stack("stage_a_dry" if a.dry_run else "stage_a", **config.STACK) as stack:
        meta = _meta(model, stack, a.dry_run, framing=a.framing)
        for agent in agents:
            rows += asyncio.run(run_agent(stack.proxy, agent, n_dec, a.settle, model=a.model, framing=a.framing))
            print(f"  agent {agent}: {len(rows)} decisions so far", flush=True)

    if a.dry_run:
        print(json.dumps({"format": format_report(rows), "model": a.model, "framing": a.framing,
                          "template_sha256": meta["template_sha256"],
                          "rendered_sha256": meta["rendered_sha256"]}, indent=2))
        return                                   # nothing written: dry-run decisions are not data

    os.makedirs(OUT, exist_ok=True)
    if a.out:
        out_jsonl = a.out
        base, _ = os.path.splitext(out_jsonl)
        out_meta = f"{base}.meta.json"
    else:
        model_slug = a.model.replace(":", "_").replace(".", "_")
        if a.model == config.MODEL and a.framing == "P1":
            out_jsonl = os.path.join(OUT, "stage_a_decisions.jsonl")
            out_meta = os.path.join(OUT, "stage_a.meta.json")
        else:
            out_jsonl = os.path.join(OUT, f"stage_a_{model_slug}_{a.framing}_decisions.jsonl")
            out_meta = os.path.join(OUT, f"stage_a_{model_slug}_{a.framing}.meta.json")

    with open(out_jsonl, "w") as fh:
        for r in rows:
            fh.write(json.dumps(r) + "\n")
    with open(out_meta, "w") as fh:
        json.dump({**meta, "format": format_report(rows)}, fh, indent=2)
    print(f"wrote {len(rows)} decisions -> {out_jsonl}")


if __name__ == "__main__":
    main()
