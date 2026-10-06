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
