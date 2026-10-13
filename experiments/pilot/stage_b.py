"""Stage B — closed loop: synchronization and utility (docs/17 §5; precise rules: §10 amendment 3).

Round t:
  1. every agent decides (all 20 submitted together; the local Ollama serves them in turn);
  2. every chosen work unit executes concurrently through the real proxy;
  3. each backend's round latency L_b = median wall of the round's agent work units on b
     (or of one probe work unit on b if no agent used it);
  4. status_b = busy iff L_b >= BUSY_FACTOR x the calibrated uncongested wall, else normal.
Under B2 the next round shows every agent both tools' statuses, rendered with the FROZEN
signal strings in that agent's own listing order (same information for all; only the alias
names differ). Under B1 no signal line is shown. The prompt templates are the frozen ones.

    python -m experiments.pilot.stage_b --dry-run   # 2 non-pilot agents, 3 rounds, format only
    python -m experiments.pilot.stage_b             # 6 reps (3 x B1, 3 x B2), ~5-6 h
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import statistics
import time
from dataclasses import dataclass, field

import httpx

from experiments.pilot import config, dataset, llm, prompt
from experiments.pilot.executor import BackgroundLoad, run_work_unit
from experiments.pilot.stack import ROOT, Stack

OUT = os.path.join(ROOT, "results", "pilot")
CONDITIONS = ("B1", "B2")
CONDITIONS_THREE_ARM = ("B1", "B2", "B3")
DRY_RUN_AGENTS = (900, 901)
QUESTIONS_PER_REP = 80          # >= rounds; rep r uses its own block of the agent's stream


def rep_order(three_arm: bool = False) -> list[str]:
    """Fixed random order of reps (seeded; independent of any data)."""
    conds = CONDITIONS_THREE_ARM if three_arm else CONDITIONS
    order = [c for c in conds for _ in range(config.STAGE_B_REPS)]
    random.Random("stage-b-rep-order").shuffle(order)
    return order


def status_of(latency_ms: float, quality: str) -> str:
    return "busy" if latency_ms >= config.BUSY_FACTOR * config.UNCONGESTED_WALL_MS[quality] else "normal"


def signal_block(p: dataset.AgentProfile, statuses: dict[str, str] | None) -> str | None:
    """Both tools' statuses in the agent's listing order, using the frozen strings
    ('busy' -> the busy line, 'normal' -> the normal line). None under B1."""
    if statuses is None:
        return None
    key = {"busy": "busy", "normal": "placebo"}
    return "\n".join(config.SIGNAL_LINES[key[statuses[p.quality_of[a]]]].format(tool=f"lookup_{a}")
                     for a in p.listing)


def signal_block_b3(p: dataset.AgentProfile, statuses: dict[str, str],
                    latency: dict[str, float], rng: random.Random) -> str:
    """Randomized, calibrated marking ramp for Arm B3 (docs/17 Amendment 4)."""
    lines = []
    for a in p.listing:
        q = p.quality_of[a]
        stat = statuses.get(q, "normal")
        if stat == "busy":
            lat = latency.get(q, config.RAMP_W0_MS)
            prob = max(0.0, min(1.0, (lat - config.RAMP_W0_MS) / (config.RAMP_W1_MS - config.RAMP_W0_MS)))
            line_key = "busy" if rng.random() < prob else "placebo"
        else:
            line_key = "placebo"
        lines.append(config.SIGNAL_LINES[line_key].format(tool=f"lookup_{a}"))
    return "\n".join(lines)



@dataclass
class AgentState:
    profile: dataset.AgentProfile
    questions: list
    k: int = 0
    observation: str | None = None
    turns: list = field(default_factory=list)      # [(user, assistant)] completed exchanges

    def messages(self, user: str) -> list[dict]:
        msgs = [{"role": "system", "content": prompt.system_prompt(self.profile)}]
        for u, a in self.turns[-config.HISTORY_TURNS:]:
            msgs += [{"role": "user", "content": u}, {"role": "assistant", "content": a}]
        return msgs + [{"role": "user", "content": user}]


async def run_rep(proxy: str, rep: int, condition: str, agents: list[int], rounds: int,
                  settle_s: float) -> tuple[list[dict], list[dict]]:
    states = [AgentState(dataset.profile(a),
                         dataset.questions(a, QUESTIONS_PER_REP * (config.STAGE_B_REPS + 1))
                         [rep * QUESTIONS_PER_REP:(rep + 1) * QUESTIONS_PER_REP]) for a in agents]
    bg = {config.REAL_TOOL[q]: n for q, n in config.STAGE_B_BG.items()}
    decisions, round_rows = [], []
    async with httpx.AsyncClient(timeout=httpx.Timeout(600.0)) as http:
        with BackgroundLoad(proxy, bg):
            await asyncio.sleep(settle_s)
            # Round-0 status: one probe unit per backend under background only.
            statuses = {}
            for q in ("primary", "replica"):
                u = await run_work_unit(http, proxy, config.REAL_TOOL[q], f"r{rep}-init-{q}")
                statuses[q] = status_of(u.wall_ms, q)
            latency = {q: config.UNCONGESTED_WALL_MS[q] for q in ("primary", "replica")}
            for t in range(rounds):
                t0 = time.time()
                if condition == "B2":
                    shown = statuses
                    users = [prompt.user_turn(s.questions[s.k].text, s.observation,
                                              signal_block(s.profile, statuses)) for s in states]
                elif condition == "B3":
                    shown = statuses
                    users = [prompt.user_turn(s.questions[s.k].text, s.observation,
                                              signal_block_b3(s.profile, statuses, latency,
                                                              random.Random(f"b3-r{rep}-t{t}-a{s.profile.agent}")))
                             for s in states]
                else:  # B1
                    shown = None
                    users = [prompt.user_turn(s.questions[s.k].text, s.observation, None) for s in states]
                decs = await asyncio.gather(*[llm.decide(http, s.messages(u), s.profile.seed)
                                              for s, u in zip(states, users)])
                t_dec = time.time()

                async def execute(s: AgentState, d):
                    if d.action not in ("A", "B"):
                        return None
                    q = s.profile.quality_of[d.action]
                    return q, await run_work_unit(http, proxy, config.REAL_TOOL[q],
                                                  f"r{rep}-t{t}-a{s.profile.agent}")
                units = await asyncio.gather(*[execute(s, d) for s, d in zip(states, decs)])

                walls = {"primary": [], "replica": []}
                for s, u, d, unit in zip(states, users, decs, units):
                    row = {"rep": rep, "condition": condition, "round": t, "agent": s.profile.agent,
                           "qid": s.questions[s.k].qid, "statuses_shown": shown, **d.as_dict()}
                    if unit is not None:
                        q, wu = unit
                        walls[q].append(wu.wall_ms)
                        ans, correct = dataset.answer(s.profile.agent, s.questions[s.k], q)
                        row.update(quality=q, chose_primary=q == "primary", wall_ms=round(wu.wall_ms, 1),
                                    call_ms=wu.call_ms, calls_ok=wu.n_ok, correct=correct,
                                    on_time=wu.wall_ms <= config.USER_DEADLINE_S * 1000.0)
                        s.turns.append((u, d.raw))
                        s.observation = prompt.observation_tool(d.action, wu.wall_ms, ans)
                        s.k += 1
                    elif d.action == "wait":
                        row.update(quality=None, chose_primary=False)
                        s.turns.append((u, d.raw))
                        s.observation = prompt.observation_wait(config.WAIT_S)
                    else:                                    # invalid: excluded; turn re-asked
                        row.update(quality=None, chose_primary=None)
                    decisions.append(row)

                latency = {}
                for q in ("primary", "replica"):
                    if walls[q]:
                        latency[q] = statistics.median(walls[q])
                    else:
                        u = await run_work_unit(http, proxy, config.REAL_TOOL[q], f"r{rep}-t{t}-probe-{q}")
                        latency[q] = u.wall_ms
                statuses = {q: status_of(latency[q], q) for q in latency}
                round_rows.append({
                    "rep": rep, "condition": condition, "round": t,
                    "n_primary": sum(1 for x in units if x and x[0] == "primary"),
                    "n_replica": sum(1 for x in units if x and x[0] == "replica"),
                    "n_wait": sum(d.action == "wait" for d in decs),
                    "n_invalid": sum(d.action == "invalid" for d in decs),
                    "latency_ms": {q: round(v, 1) for q, v in latency.items()},
                    "probed": {q: not walls[q] for q in latency},
                    "status_next": statuses, "status_shown": shown,
                    "decide_s": round(t_dec - t0, 1), "round_s": round(time.time() - t0, 1)})
                print(f"    rep {rep} {condition} round {t + 1}/{rounds} ({round_rows[-1]['round_s']}s)",
                      flush=True)
    return decisions, round_rows


def main() -> None:
    ap = argparse.ArgumentParser(description="Phase 3 pilot, Stage B")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--three-arm", action="store_true", help="Run three-arm trial (B1, B2, B3) per Amendment 4")
    ap.add_argument("--settle", type=float, default=3.0)
    a = ap.parse_args()
    if a.dry_run:
        agents, rounds, plan = list(DRY_RUN_AGENTS), 3, ["B2"]
    else:
        live = prompt.rendered_sha256()
        if config.FROZEN_PROMPT_SHA256 is None or live != config.FROZEN_PROMPT_SHA256:
            raise SystemExit(f"refusing to run Stage B: prompt not frozen or changed (live {live})")
        agents, rounds, plan = list(range(config.N_AGENTS)), config.STAGE_B_ROUNDS, rep_order(three_arm=a.three_arm)

    async def verify() -> dict:
        async with httpx.AsyncClient() as c:
            return await llm.verify_model(c)
    model = asyncio.run(verify())

    decisions, rounds_log, settings = [], [], None
    completed_reps = set()
    dec_file = os.path.join(OUT, "stage_b_decisions.jsonl")
    rnd_file = os.path.join(OUT, "stage_b_rounds.jsonl")
    if not a.dry_run and os.path.exists(dec_file):
        with open(dec_file) as fh:
            decisions = [json.loads(line) for line in fh if line.strip()]
        if os.path.exists(rnd_file):
            with open(rnd_file) as fh:
                rounds_log = [json.loads(line) for line in fh if line.strip()]
        rep_counts = {}
        for d in decisions:
            rep_counts[d["rep"]] = rep_counts.get(d["rep"], 0) + 1
        expected_per_rep = len(agents) * rounds
        completed_reps = {r for r, count in rep_counts.items() if count >= expected_per_rep}
        # Keep only decisions and rounds from fully completed reps
        decisions = [d for d in decisions if d["rep"] in completed_reps]
        rounds_log = [r for r in rounds_log if r["rep"] in completed_reps]
        if completed_reps:
            print(f"Resuming Stage B: found completed reps {sorted(completed_reps)} ({len(decisions)} decisions retained)", flush=True)

    for rep, condition in enumerate(plan):
        if rep in completed_reps:
            print(f"  rep {rep}: {condition} (already completed, skipping)", flush=True)
            continue
        print(f"  rep {rep}: {condition}", flush=True)
        with Stack(f"stage_b{'_dry' if a.dry_run else ''}_rep{rep}", **config.STACK) as stack:
            settings = stack.settings
            d, r = asyncio.run(run_rep(stack.proxy, rep, condition, agents, rounds, a.settle))
        decisions += d
        rounds_log += r

        if not a.dry_run:
            os.makedirs(OUT, exist_ok=True)
            with open(dec_file, "w") as fh:
                fh.writelines(json.dumps(x) + "\n" for x in decisions)
            with open(rnd_file, "w") as fh:
                fh.writelines(json.dumps(x) + "\n" for x in rounds_log)
            print(f"  [checkpoint] rep {rep} ({condition}) saved ({len(decisions)} decisions total)", flush=True)

    if a.dry_run:
        n = len(decisions)
        print(json.dumps({"decisions": n, "invalid": sum(x["action"] == "invalid" for x in decisions),
                          "first_attempt_ok": sum(x["attempts"] == 1 for x in decisions),
                          "rounds": len(rounds_log),
                          "round_s": [r["round_s"] for r in rounds_log]}, indent=2))
        return
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "stage_b_decisions.jsonl"), "w") as fh:
        fh.writelines(json.dumps(x) + "\n" for x in decisions)
    with open(os.path.join(OUT, "stage_b_rounds.jsonl"), "w") as fh:
        fh.writelines(json.dumps(x) + "\n" for x in rounds_log)
    with open(os.path.join(OUT, "stage_b.meta.json"), "w") as fh:
        json.dump({"stage": "B", "model": model, "options": config.OPTIONS, "think": config.THINK,
                   "rendered_sha256": prompt.rendered_sha256(),
                   "frozen_prompt_sha256": config.FROZEN_PROMPT_SHA256, "stack": settings,
                   "real_tool": config.REAL_TOOL, "stage_b_bg": config.STAGE_B_BG,
                   "uncongested_wall_ms": config.UNCONGESTED_WALL_MS, "busy_factor": config.BUSY_FACTOR,
                   "history_turns": config.HISTORY_TURNS, "rounds": rounds, "rep_order": plan,
                   "ollama_execution": "sequential (server default; unchanged)", "ts": time.time()},
                  fh, indent=2)
    print(f"wrote {len(decisions)} decisions, {len(rounds_log)} rounds -> results/pilot/stage_b_*.jsonl")


if __name__ == "__main__":
    main()
