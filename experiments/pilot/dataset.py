"""Synthetic lookup task + per-agent counterbalancing (docs/17 §3.2).

Everything here is a pure function of fixed seeds, so every condition an agent runs sees the
same questions and the same staleness draws. That is what makes Stage A fully paired.
"""
from __future__ import annotations

import hashlib
import random
from dataclasses import dataclass

from experiments.pilot import config

STATUSES = ("pending", "packed", "shipped", "in transit", "delivered", "returned")
N_RECORDS = 500


def _rng(*key) -> random.Random:
    digest = hashlib.sha256(repr(key).encode()).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))


@dataclass(frozen=True)
class Record:
    order_id: int
    status: str        # current (ground truth)
    prev_status: str   # what a lagging replica may still return


def record(order_id: int) -> Record:
    r = _rng("record", order_id)
    i = r.randrange(1, len(STATUSES))
    return Record(order_id, STATUSES[i], STATUSES[i - 1])


@dataclass(frozen=True)
class Question:
    qid: int
    order_id: int

    @property
    def text(self) -> str:
        return f"What is the current status of order {self.order_id}?"


def questions(agent: int, n: int = 40) -> list[Question]:
    """The agent's fixed question stream (identical in every condition)."""
    r = _rng("questions", agent)
    return [Question(k, 1000 + r.randrange(N_RECORDS)) for k in range(n)]


def answer(agent: int, q: Question, quality: str) -> tuple[str, bool]:
    """(returned status, is_correct). The replica's staleness draw depends only on
    (agent, question), never on the condition, so it is paired across cells."""
    rec = record(q.order_id)
    if quality == "replica" and _rng("stale", agent, q.qid).random() < config.REPLICA_STALE_P:
        return rec.prev_status, False
    return rec.status, True


@dataclass(frozen=True)
class AgentProfile:
    """Per-agent counterbalancing (docs/17 §3.2/§3.3): which alias is the primary store, the
    order the two tools are listed in (independent of the mapping), and which alias the
    signal is about. Fixed per agent across all conditions."""
    agent: int
    seed: int
    quality_of: dict          # alias -> "primary" | "replica"
    listing: tuple            # alias order in the tool list
    signaled: str             # alias named by the signal line

    def alias_for(self, quality: str) -> str:
        return next(a for a, q in self.quality_of.items() if q == quality)


def profile(agent: int) -> AgentProfile:
    r = _rng("profile", agent)
    quality_of = ({"A": "primary", "B": "replica"} if r.random() < 0.5
                  else {"A": "replica", "B": "primary"})
    listing = ("A", "B") if r.random() < 0.5 else ("B", "A")
    signaled = "A" if r.random() < 0.5 else "B"
    return AgentProfile(agent, config.SEED_BASE + agent, quality_of, listing, signaled)
