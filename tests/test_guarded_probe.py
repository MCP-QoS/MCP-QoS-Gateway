"""Guarded probe against a closed queueing model, including the cases where QPC's probe fails."""
import random

import pytest

from control.guarded_probe import GuardedProbe, Reading, most_urgent, reading

LIGHT_S = 0.005     # an urgent call is cheap; its wait is what varies


def station(cap: int, c: int, n: int, z: float, s: float) -> Reading:
    """Closed network, n agents, think z, service s, c servers behind a gate of `cap` (mean-value recursion)."""
    k, p, x, r = min(cap, c), [1.0], 0.0, 0.0
    for m in range(1, n + 1):
        r = sum((j / min(j, k)) * s * p[j - 1] for j in range(1, m + 1))
        x = m / (z + r)
        q = [x * s / min(j, k) * p[j - 1] for j in range(1, m + 1)]
        p = [max(0.0, 1 - sum(q)), *q]
    gated = x * r > cap
    hidden = (cap / x if gated else r) - s        # queueing behind the gate, by Little's law
    return Reading(x, 1000 * (LIGHT_S + max(0.0, hidden) + (s / k if gated else 0.0)))


def settle(c: int, n: int, z: float, s: float, noise: float = 0.0, seed: int = 0) -> GuardedProbe:
    rng, p = random.Random(seed), GuardedProbe()
    for _ in range(60):
        v = station(p.cap, c, n, z, s)
        p.on_reading(Reading(v.x * rng.gauss(1, noise), v.t * rng.gauss(1, 2 * noise)))
        if p.phase == "settled":
            return p
    raise AssertionError("never settled")


@pytest.mark.parametrize("c", [1, 2, 4, 8, 16])
def test_finds_a_limit_on_the_grid(c: int) -> None:
    assert settle(c, n=64, z=0.01, s=0.05).kept == c


@pytest.mark.parametrize("c", [3, 5, 6, 10, 13])
def test_off_grid_limit_loses_little_throughput(c: int) -> None:
    cap = settle(c, n=64, z=0.01, s=0.05).kept
    assert station(cap, c, 64, 0.01, 0.05).x >= 0.85 * station(32, c, 64, 0.01, 0.05).x
    assert cap <= 2 * c


def test_leaves_an_unloaded_backend_alone() -> None:
    assert settle(10, n=10, z=3.0, s=0.2).kept == 32


def test_costly_calls_without_queueing_are_not_throttled_below_demand() -> None:
    """80 agents, 3 s pauses, 200 ms scans: about five in flight. QPC went to one here."""
    assert settle(10, n=80, z=3.0, s=0.2).kept >= 8


def test_small_losses_do_not_add_up() -> None:
    """A gentle curve: each halving costs 12 %, so every neighbour test passes but the total must not."""
    p = GuardedProbe()
    while p.phase != "settled":
        k = {32: 0, 16: 1, 8: 2, 4: 3, 2: 4, 1: 5}[p.cap]
        p.on_reading(Reading(20 * .88 ** k, 1000 * .5 ** k))
    assert p.kept == 16


def test_a_false_loss_is_withdrawn_by_the_confirmation() -> None:
    p, first = GuardedProbe(), True
    while p.phase != "settled":
        v = station(p.cap, 4, 64, .01, .05)
        if p.cap == 16 and first:
            v, first = Reading(v.x * .8, v.t), False
        p.on_reading(v)
    assert p.kept == 4


def test_noise_rarely_costs_half_the_throughput() -> None:
    caps = [settle(8, 64, .01, .05, noise=.1, seed=i).kept for i in range(200)]
    assert sum(c < 4 for c in caps) == 0
    assert sum(c < 8 for c in caps) <= 20


def test_follows_a_capacity_increase() -> None:
    p = GuardedProbe()
    while p.phase != "settled":
        p.on_reading(station(p.cap, 2, 64, .01, .05))
    assert p.kept == 2
    for _ in range(30):
        p.on_reading(station(p.cap, 8, 64, .01, .05))
    assert p.kept == 8


def test_leaves_the_budget_when_load_grows_later() -> None:
    """Development run 1 stayed at 32 for good because the load was still building up."""
    p = GuardedProbe()
    while p.phase != "settled":
        p.on_reading(station(p.cap, 8, 5, 1.0, .05))
    assert p.kept == 32
    for _ in range(12):
        p.on_reading(station(p.cap, 8, 64, .01, .05))
    assert p.kept == 8


def test_repeated_searches_do_not_add_up_losses() -> None:
    p, low = GuardedProbe(), 32
    for _ in range(200):
        k = {32: 0, 16: 1, 8: 2, 4: 3, 2: 4, 1: 5}[p.cap]
        p.on_reading(Reading(20 * .88 ** k, 1000 * .5 ** k))
        low = min(low, p.kept)
    assert low == 16


def test_reading_never_falls_back_to_another_tier() -> None:
    state = {"mix": {"interactive": {"pg": 20}, "batch": {"pg": 60, "fs": 5}},
             "tier_backend_ms": {"interactive": {"pg": 7.0}, "batch": {"pg": 300.0, "fs": 1.0}}}
    w = {"interactive": 8.0, "batch": 5.0}
    assert most_urgent(state, "pg", w) == "interactive"
    assert most_urgent(state, "fs", w) == "batch"
    assert reading(state, "pg", "interactive", 4.0) is None
    state["mix"]["interactive"]["pg"] = 40
    assert reading(state, "pg", "interactive", 4.0) == Reading(25.0, 7.0)
