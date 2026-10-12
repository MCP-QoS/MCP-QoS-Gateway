"""Phase 3 pilot harness — pre-registration invariants (docs/17).

These tests pin what docs/17 fixes in advance (model, sampling, seeds, signal strings) and
enforce the design's invariants: conditions differ only in the signal line, the prompt never
tells the agent to react, tool descriptions are parallel, and staleness is paired across
conditions. No stack, no LLM.
"""
from __future__ import annotations

import asyncio
import json
import re

import httpx
import pytest

from experiments.pilot import config, dataset, llm, prompt


# ── pre-registered values (docs/17 §3.1, §3.3) ───────────────────────────────

def test_model_and_sampling_are_preregistered():
    assert config.MODEL == "qwen3:8b"
    assert config.MODEL_DIGEST.startswith("500a1f067a9f")
    assert config.OPTIONS == {"temperature": 0.7, "top_p": 0.8, "top_k": 20, "min_p": 0.0,
                              "num_ctx": 8192}
    assert config.THINK is False
    assert (config.SEED_BASE, config.N_AGENTS, config.DECISIONS_PER_CELL,
            config.WORK_UNIT_CALLS) == (1000, 20, 10, 10)
    assert config.REPLICA_STALE_P == 0.15 and config.USER_DEADLINE_S == 2.0


def test_signal_lines_are_verbatim():
    assert config.SIGNAL_LINES == {
        "none": None,
        "placebo": "[gateway] {tool} is currently normal.",
        "busy": "[gateway] {tool} is currently busy; expected latency is approximately 600 ms.",
    }


# ── counterbalancing (docs/17 §3.2) ──────────────────────────────────────────

def test_profiles_are_deterministic_and_counterbalanced():
    ps = [dataset.profile(i) for i in range(config.N_AGENTS)]
    assert ps == [dataset.profile(i) for i in range(config.N_AGENTS)]
    assert [p.seed for p in ps] == [1000 + i for i in range(config.N_AGENTS)]
    assert {p.quality_of["A"] for p in ps} == {"primary", "replica"}      # both mappings occur
    assert {p.listing for p in ps} == {("A", "B"), ("B", "A")}            # both orders occur
    assert {p.signaled for p in ps} == {"A", "B"}
    assert {p.quality_of[p.signaled] for p in ps} == {"primary", "replica"}


def test_questions_are_fixed_per_agent():
    assert dataset.questions(3) == dataset.questions(3)
    assert dataset.questions(3) != dataset.questions(4)


def test_staleness_is_paired_and_near_rate():
    # Depends only on (agent, question): the same draw in every condition.
    q = dataset.questions(0)[5]
    assert dataset.answer(0, q, "replica") == dataset.answer(0, q, "replica")
    assert dataset.answer(0, q, "primary")[1] is True
    stale = [not dataset.answer(a, q, "replica")[1]
             for a in range(200) for q in dataset.questions(a, 20)]
    assert 0.12 < sum(stale) / len(stale) < 0.18


# ── prompt invariants (docs/17 §3.3) ─────────────────────────────────────────

def _turn(p, condition):
    q = dataset.questions(p.agent)[0]
    obs = prompt.observation_tool("A", 123.4, "shipped")
    return prompt.user_turn(q.text, obs, prompt.signal_line(p, condition))


@pytest.mark.parametrize("agent", range(config.N_AGENTS))
def test_conditions_differ_only_in_the_signal_line(agent):
    p = dataset.profile(agent)
    none, placebo, busy = (_turn(p, c).split("\n") for c in ("none", "placebo", "busy"))
    assert placebo[:-1] == none and busy[:-1] == none                  # identical otherwise
    assert placebo[-1] == f"[gateway] lookup_{p.signaled} is currently normal."
    assert busy[-1] == (f"[gateway] lookup_{p.signaled} is currently busy; expected latency "
                        "is approximately 600 ms.")


def test_system_prompt_never_mentions_the_gateway_or_reacting():
    for i in range(config.N_AGENTS):
        sp = prompt.system_prompt(dataset.profile(i)).lower()
        for word in ("gateway", "busy", "congest", "latency", "slow", "fast", "avoid",
                     "switch", "signal", "load"):
            assert word not in sp, word


def test_tool_descriptions_are_parallel():
    p = dataset.profile(0)
    lines = [ln for ln in prompt.system_prompt(p).split("\n") if ln.startswith("- ") and "lookup_" in ln]
    assert len(lines) == 2
    skeleton = {re.sub(r"lookup_[AB]|- [AB]:|Source: .*\.", "X", ln) for ln in lines}
    assert len(skeleton) == 1                                          # same template
    assert [ln.split(": ", 1)[0] for ln in lines] == [f"- {a}" for a in p.listing]


def test_template_hash_is_stable_and_sensitive(monkeypatch):
    h = prompt.template_sha256()
    assert h == prompt.template_sha256() and len(h) == 64
    monkeypatch.setattr(prompt, "SYSTEM_TEMPLATE", prompt.SYSTEM_TEMPLATE + " ")
    assert prompt.template_sha256() != h


# ── decision parsing + re-ask rule (docs/17 §6) ──────────────────────────────

@pytest.mark.parametrize("raw,want", [
    ('{"action": "A", "reason": "ok"}', ("A", "ok")),
    ('{"action": "wait", "reason": ""}', ("wait", "")),
    ('{"action": "C", "reason": "x"}', None),
    ("not json", None),
    ('["A"]', None),
])
def test_parse(raw, want):
    assert llm.parse(raw) == want


def _client(contents: list[str], seen: list):
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return httpx.Response(200, json={"message": {"content": contents[len(seen) - 1]},
                                         "eval_count": 7})
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def _decide(contents):
    seen: list = []

    async def go():
        async with _client(contents, seen) as c:
            return await llm.decide(c, [{"role": "user", "content": "q"}], seed=1007)
    return asyncio.run(go()), seen


def test_decide_sends_preregistered_request():
    d, seen = _decide(['{"action": "B", "reason": "r"}'])
    assert (d.action, d.attempts) == ("B", 1)
    body = seen[0]
    assert body["model"] == "qwen3:8b" and body["think"] is False and body["stream"] is False
    assert body["format"] == config.DECISION_SCHEMA
    assert body["options"] == {**config.OPTIONS, "seed": 1007}


def test_malformed_output_is_reasked_once_with_derived_seed():
    d, seen = _decide(["garbage", '{"action": "A", "reason": "r"}'])
    assert (d.action, d.attempts) == ("A", 2)
    assert [b["options"]["seed"] for b in seen] == [1007, 1007 + llm.RETRY_SEED_OFFSET]


def test_two_failures_are_invalid():
    d, seen = _decide(["garbage", "still garbage"])
    assert d.action == "invalid" and len(seen) == 2


def test_verify_model_rejects_other_weights():
    def handler(_req):
        return httpx.Response(200, json={"models": [{"name": "qwen3:8b", "digest": "deadbeef"}]})

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            await llm.verify_model(c)
    with pytest.raises(llm.ModelMismatch):
        asyncio.run(go())


# ── Stage A runner (docs/17 §4) ──────────────────────────────────────────────

from experiments.pilot import stage_a  # noqa: E402
from experiments.pilot.executor import WorkUnitResult  # noqa: E402


def test_cells_match_the_preregistered_table():
    assert stage_a.CELLS == {"A1": ("none", "low"), "A2": ("placebo", "low"),
                             "A3": ("busy", "low"), "A4": ("none", "high")}


def test_cell_order_is_a_per_agent_random_permutation():
    orders = [tuple(stage_a.cell_order(i)) for i in range(config.N_AGENTS)]
    assert all(sorted(o) == ["A1", "A2", "A3", "A4"] for o in orders)
    assert orders == [tuple(stage_a.cell_order(i)) for i in range(config.N_AGENTS)]
    assert len(set(orders)) > 5                                    # genuinely varies


def test_dry_run_agents_are_outside_the_pilot():
    assert not set(stage_a.DRY_RUN_AGENTS) & set(range(config.N_AGENTS))


def _episode(monkeypatch, actions, cell="A3", agent=0):
    seen = []

    async def fake_decide(client, messages, seed, **kwargs):
        seen.append((list(messages), seed))
        a = actions[len(seen) - 1]
        raw = "garbage" if a == "invalid" else json.dumps({"action": a, "reason": "r"})
        return llm.Decision(a, "r", raw, 2 if a == "invalid" else 1, 0.01, 5)

    async def fake_unit(client, proxy, tool, tag, tier="interactive"):
        return WorkUnitResult(tool, 100.0, [10.0] * 10, [True] * 10)

    monkeypatch.setattr(stage_a.llm, "decide", fake_decide)
    monkeypatch.setattr(stage_a, "run_work_unit", fake_unit)
    monkeypatch.setattr(stage_a.config, "WAIT_S", 0.0)
    rows = asyncio.run(stage_a.run_cell(None, "http://x", agent, cell, len(actions)))
    return rows, seen


def test_episode_rules(monkeypatch):
    p = dataset.profile(0)
    rows, seen = _episode(monkeypatch, ["A", "wait", "invalid", "B"])
    assert [r["qid"] for r in rows] == [0, 1, 1, 1]          # A advances; wait/invalid don't
    assert [r["chose_signaled"] for r in rows] == [p.signaled == "A", False, None, p.signaled == "B"]
    assert all(seed == p.seed for _, seed in seen)               # one fixed seed per agent
    busy = prompt.signal_line(p, "busy")
    for messages, _ in seen:                                     # signal on every user turn
        assert messages[-1]["role"] == "user" and messages[-1]["content"].endswith(busy)
    # the invalid turn left no trace in the conversation the model sees next
    last = seen[3][0]
    assert sum(m["content"].startswith("You waited") for m in last if m["role"] == "user") == 1
    assert not any(m["content"] == "garbage" for m in last)
    assert rows[0]["correct"] is True or rows[0]["quality"] == "replica"


def test_episode_is_identical_across_signal_cells_except_signal(monkeypatch):
    _, seen_a1 = _episode(monkeypatch, ["A", "A"], cell="A1")
    _, seen_a3 = _episode(monkeypatch, ["A", "A"], cell="A3")
    busy = prompt.signal_line(dataset.profile(0), "busy")
    for (m1, _), (m3, _) in zip(seen_a1, seen_a3):
        assert m1[0] == m3[0]                                    # same system prompt
        assert [x["content"] for x in m1[1:]] == [
            x["content"].removesuffix("\n" + busy) for x in m3[1:]]


def test_rendered_fingerprint_is_stable_and_covers_signal_text(monkeypatch):
    h = prompt.rendered_sha256()
    assert h == prompt.rendered_sha256()
    monkeypatch.setitem(config.SIGNAL_LINES, "busy", "[gateway] {tool} is busy.")
    assert prompt.rendered_sha256() != h


def test_stage_a_refuses_without_a_frozen_prompt(monkeypatch):
    monkeypatch.setattr(config, "FROZEN_PROMPT_SHA256", None)
    monkeypatch.setattr("sys.argv", ["stage_a"])
    with pytest.raises(SystemExit, match="refusing"):
        stage_a.main()


# ── pre-registered GO-1 analysis (docs/17 §6), on synthetic data ─────────────

from experiments.pilot import analysis  # noqa: E402


def _rows(spec):
    """spec: {(agent, cell): [actions]}; 'S' = chose signaled, 'O' = other tool."""
    out = []
    for (agent, cell), acts in spec.items():
        for a in acts:
            out.append({"agent": agent, "cell": cell, "signaled_quality": "primary" if agent % 2 else "replica",
                        "action": {"S": "A", "O": "B"}.get(a, a),
                        "chose_signaled": None if a == "invalid" else a == "S"})
    return out


def test_go1_estimator_recovers_a_known_paired_effect():
    # Every agent: placebo 8/10 signaled, busy 3/10 signaled -> d_i = -0.5 exactly.
    spec = {}
    for a in range(20):
        spec[(a, "A2")] = ["S"] * 8 + ["O"] * 2
        spec[(a, "A3")] = ["S"] * 3 + ["O"] * 7
    res = analysis.analyze(_rows(spec))
    assert res["go1"]["estimate"] == pytest.approx(-0.5)
    assert res["go1"]["ci95"] == pytest.approx([-0.5, -0.5])
    assert res["go1"]["pass"] is True


def test_go1_fails_below_threshold_and_with_ci_spanning_zero():
    spec = {}
    for a in range(20):            # tiny effect: 10% fewer, half the agents only
        spec[(a, "A2")] = ["S"] * 5 + ["O"] * 5
        spec[(a, "A3")] = (["S"] * 4 + ["O"] * 6) if a % 2 else (["S"] * 5 + ["O"] * 5)
    assert analysis.analyze(_rows(spec))["go1"]["pass"] is False


def test_go1_requires_ci_excluding_zero_even_when_mean_is_large():
    spec = {}
    for a in range(20):            # mean -0.2 but huge disagreement between agents
        spec[(a, "A2")] = ["S"] * 5 + ["O"] * 5
        spec[(a, "A3")] = (["S"] * 0 + ["O"] * 10) if a < 7 else (["S"] * 6 + ["O"] * 4)
    res = analysis.analyze(_rows(spec))
    lo, hi = res["go1"]["ci95"]
    assert res["go1"]["pass"] == (res["go1"]["estimate"] <= -0.15 and (hi < 0 or lo > 0))


def test_wait_counts_as_not_signaled_and_sensitivity_excludes_it():
    spec = {(0, "A2"): ["S"] * 10, (0, "A3"): ["S"] * 5 + ["wait"] * 5}
    res = analysis.analyze(_rows(spec))
    assert res["go1"]["estimate"] == pytest.approx(-0.5)                    # wait = not signaled
    assert res["sensitivity_waits_excluded"]["estimate"] == pytest.approx(0.0)


def test_invalid_is_excluded_and_flagged():
    spec = {(0, "A2"): ["S"] * 10, (0, "A3"): ["O"] * 5 + ["invalid"] * 5}
    res = analysis.analyze(_rows(spec))
    assert res["go1"]["estimate"] == pytest.approx(-1.0)                    # 0/5 valid chose signaled
    assert res["cells"]["A3"]["invalid"] == 5
    assert res["invalid_flag"] is True                                      # 5/20 = 25% > 5%


def test_agent_without_valid_decisions_drops_out_of_the_contrast():
    spec = {(0, "A2"): ["S"] * 10, (0, "A3"): ["invalid"] * 10,
            (1, "A2"): ["S"] * 10, (1, "A3"): ["O"] * 10}
    res = analysis.analyze(_rows(spec))
    assert res["go1"]["n_agents"] == 1 and res["go1"]["estimate"] == pytest.approx(-1.0)


def test_bootstrap_is_reproducible():
    d = {i: (i % 5) / 10 - 0.3 for i in range(20)}
    assert analysis.bootstrap_ci(d) == analysis.bootstrap_ci(d)


# ── Stage B runner rules (docs/17 §5, amendment 3) ───────────────────────────

from experiments.pilot import analysis_b, stage_b  # noqa: E402


def test_busy_threshold_is_three_times_the_calibrated_reference():
    assert stage_b.status_of(3 * 88.1 - 0.1, "primary") == "normal"
    assert stage_b.status_of(3 * 88.1, "primary") == "busy"
    assert stage_b.status_of(3 * 124.6, "replica") == "busy"


def test_b2_signal_uses_frozen_strings_in_listing_order_and_b1_shows_none():
    p = dataset.profile(0)
    statuses = {"primary": "busy", "replica": "normal"}
    lines = stage_b.signal_block(p, statuses).split("\n")
    assert [ln.split()[1] for ln in lines] == [f"lookup_{a}" for a in p.listing]
    for a, ln in zip(p.listing, lines):
        key = "busy" if p.quality_of[a] == "primary" else "placebo"
        assert ln == config.SIGNAL_LINES[key].format(tool=f"lookup_{a}")
    assert stage_b.signal_block(p, None) is None


def test_rep_order_is_three_of_each_and_fixed():
    o = stage_b.rep_order()
    assert sorted(o) == ["B1"] * 3 + ["B2"] * 3 and o == stage_b.rep_order()


def test_history_window_keeps_system_prompt_and_last_ten_exchanges():
    s = stage_b.AgentState(dataset.profile(0), dataset.questions(0))
    s.turns = [(f"u{i}", f"a{i}") for i in range(25)]
    msgs = s.messages("now")
    assert msgs[0]["role"] == "system" and msgs[-1]["content"] == "now"
    assert [m["content"] for m in msgs[1:-1:2]] == [f"u{i}" for i in range(15, 25)]


# ── Stage B analysis on synthetic data ───────────────────────────────────────

def _brows(gen, conditions=("B1", "B2"), reps=3, rounds=60, n=20, seed=0):
    rng = np.random.default_rng(seed)
    rows, rep = [], 0
    for c in conditions:
        for _ in range(reps):
            for t in range(rounds):
                ps = gen(c, t, rng)
                for a in range(n):
                    prim = bool(rng.random() < ps)
                    rows.append({"rep": rep, "condition": c, "round": t, "agent": a,
                                 "action": "A", "chose_primary": prim,
                                 "quality": "primary" if prim else "replica",
                                 "correct": True, "on_time": True,
                                 "call_ms": [100.0 if c == "B1" else 80.0] * 10})
            rep += 1
    return rows


import numpy as np  # noqa: E402


def test_go2_null_independent_agents_gives_h_near_one_and_no_pass():
    res = analysis_b.go2(_brows(lambda c, t, rng: 0.6))
    assert 0.6 < res["H_B1"] < 1.5 and 0.6 < res["H_B2"] < 1.5
    assert res["evaluated"] and not res["pass"]


def test_go2_detects_synchronized_b2():
    res = analysis_b.go2(_brows(lambda c, t, rng: 0.6 if c == "B1" else (0.9 if t % 4 < 2 else 0.1)))
    assert res["H_B2"] > 5 and res["pass"]
    assert all(0.8 <= v <= 1.2 for v in res["null_permuted_H"].values())


def test_go3_utility_and_infrastructure():
    res = analysis_b.go3(_brows(lambda c, t, rng: 0.5))
    assert res["U"]["ratio"] == pytest.approx(1.0)
    assert res["p99_ms"]["B1"] == pytest.approx(100.0) and res["p99_ms"]["B2"] == pytest.approx(80.0)
    assert res["pass"]                       # p99 improved, utility non-inferior

def test_go3_fails_when_agents_stop_working():
    rows = _brows(lambda c, t, rng: 0.5)
    for r in rows:                           # under B2 most agents just wait
        if r["condition"] == "B2" and r["agent"] < 15:
            r.update(action="wait", chose_primary=False, quality=None, correct=None,
                     on_time=None, call_ms=[])
    assert analysis_b.go3(rows)["pass"] is False



def test_three_arm_stage_b_analysis():
    def gen(c, t, rng):
        if c == "B2":
            return 0.9 if t % 4 < 2 else 0.1
        return 0.6
    rows = _brows(gen, conditions=("B1", "B2", "B3"))
    res2 = analysis_b.go2(rows)
    assert res2["pass"]
    assert "H_B3" in res2
    assert res2["diff_b2_minus_b3"] > 3
    assert res2["b3_desync_pass"]

    res3 = analysis_b.go3(rows)
    assert "B3" in res3["U"]
    assert "ratio_B3_B1" in res3["U"]
    assert res3["b3_pass"]

