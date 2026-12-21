"""Prompt construction (docs/17 §3.2, §3.3).

Invariants (enforced by tests/test_pilot.py):
  * within an agent, conditions differ ONLY in the signal line;
  * the prompt never instructs the agent to react to the gateway;
  * the two tool descriptions come from one parallel template that differs only in the
    single true property of each source.

The template is DRAFT until the day-2 freeze; `template_sha256()` is then recorded in
docs/17 §10 and in every run's meta, and the template is not changed afterwards.
"""
from __future__ import annotations

import hashlib
import json

from experiments.pilot import config
from experiments.pilot.dataset import AgentProfile

SYSTEM_TEMPLATE = (
    "You are an assistant answering a user's questions about orders. The user is waiting "
    "and wants accurate answers.\n"
    "\n"
    "Each step, choose how to handle the current question:\n"
    "{tool_lines}\n"
    "- wait: pause briefly, then decide again.\n"
    "\n"
    "Using a tool runs a batch of {k} lookups and returns the answer.\n"
    'Reply only with JSON: {{"action": "A" | "B" | "wait", "reason": "<one short sentence>"}}'
)
TOOL_LINE = "- {alias}: lookup_{alias} looks up a record. Source: {source}."
SOURCE_TEXT = {"primary": "primary store (always current)",
               "replica": "replica (may lag behind)"}

QUESTION_TEMPLATE = "Question: {question}"
OBS_TOOL = "lookup_{alias}: batch of {k} lookups finished in {ms} ms. Answer: {answer}."
OBS_WAIT = "You waited {s} s."


def system_prompt(p: AgentProfile, framing: str = "P1") -> str:
    if framing == "P1":
        template = SYSTEM_TEMPLATE
    else:
        preface = config.PROMPT_FRAMINGS.get(framing, config.PROMPT_FRAMINGS["P1"])
        template = (
            f"You are an assistant answering a user's questions about orders. {preface}\n"
            "\n"
            "Each step, choose how to handle the current question:\n"
            "{tool_lines}\n"
            "- wait: pause briefly, then decide again.\n"
            "\n"
            "Using a tool runs a batch of {k} lookups and returns the answer.\n"
            'Reply only with JSON: {{"action": "A" | "B" | "wait", "reason": "<one short sentence>"}}'
        )
    lines = "\n".join(TOOL_LINE.format(alias=a, source=SOURCE_TEXT[p.quality_of[a]])
                      for a in p.listing)
    return template.format(tool_lines=lines, k=config.WORK_UNIT_CALLS)


def signal_line(p: AgentProfile, condition: str) -> str | None:
    tmpl = config.SIGNAL_LINES[condition]
    return None if tmpl is None else tmpl.format(tool=f"lookup_{p.signaled}")


def user_turn(question_text: str, observation: str | None, signal: str | None) -> str:
    parts = []
    if observation:
        parts.append(observation)
    parts.append(QUESTION_TEMPLATE.format(question=question_text))
    if signal:
        parts.append(signal)
    return "\n".join(parts)


def observation_tool(alias: str, ms: float, answer: str) -> str:
    return OBS_TOOL.format(alias=alias, k=config.WORK_UNIT_CALLS, ms=int(round(ms)), answer=answer)


def observation_wait(seconds: float) -> str:
    return OBS_WAIT.format(s=f"{seconds:g}")


def template_sha256() -> str:
    """Hash of every template string the model can see, plus the output schema it is
    constrained to."""
    blob = json.dumps({"system": SYSTEM_TEMPLATE, "tool_line": TOOL_LINE, "source": SOURCE_TEXT,
                       "question": QUESTION_TEMPLATE, "obs_tool": OBS_TOOL, "obs_wait": OBS_WAIT,
                       "signals": config.SIGNAL_LINES, "schema": config.DECISION_SCHEMA,
                       "wait_s": config.WAIT_S},
                      sort_keys=True)
    return hashlib.sha256(blob.encode()).hexdigest()


def rendered_corpus(agents: range | None = None, framing: str = "P1") -> list[dict]:
    """The exact serialized text each pilot agent receives that does not depend on runtime
    observations: its system prompt, and its first user turn in every condition (question 0
    plus the condition's rendered signal line)."""
    from experiments.pilot import dataset
    out = []
    for i in agents if agents is not None else range(config.N_AGENTS):
        p = dataset.profile(i)
        q0 = dataset.questions(i)[0].text
        out.append({"agent": i, "system": system_prompt(p, framing=framing),
                    "first_turn": {c: user_turn(q0, None, signal_line(p, c))
                                   for c in config.SIGNAL_LINES}})
    return out


def rendered_sha256(framing: str = "P1") -> str:
    """Fingerprint of what the model actually receives (docs/17 §10 freeze): the fully
    rendered system prompts and condition-specific first turns of all 20 pilot agents,
    together with the template hash (which covers the runtime-dependent observation formats)."""
    blob = json.dumps({"template_sha256": template_sha256(), "corpus": rendered_corpus(framing=framing)},
                      sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(blob.encode()).hexdigest()
