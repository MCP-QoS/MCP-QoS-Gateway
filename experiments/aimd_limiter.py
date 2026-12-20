"""
AIMD-style concurrency limiter baseline B4 (docs/21 §12.6).

A payload-agnostic additive-increase / multiplicative-decrease limiter written for the E16 study.
It is NOT HiveMind and makes no claim to reproduce it; it is the plain AIMD baseline that
reactive agent proxies and TCP-style congestion control have in common.

Each interval, from /control/state:
    rtt        = observed backend latency (mean service + mean internal-queue wait)
    rtt_noload = decaying running minimum of the backend's min service time (as in B3)
    if rtt > 2.0 * rtt_noload:   cap <- max(1, floor(0.5 * cap))      # multiplicative decrease
    else:                        cap <- min(budget, cap + 1)           # additive increase
and actuates {qos_enabled, equal weights, caps={backend: cap}}. Starts at the budget cap, like B3.

    python -m experiments.aimd_limiter --proxy http://127.0.0.1:8010 --backend external_api
"""
from __future__ import annotations

import argparse
import time

import httpx

EQUAL = {"interactive": 1, "batch": 1, "background": 1}    # payload-agnostic: no prioritization
THRESHOLD = 2.0                                            # congestion: rtt > 2 x no-load rtt
DECREASE = 0.5


def next_cap(cap: int, rtt: float, rtt_noload: float, budget: int) -> int:
    """One AIMD update (pure function; unit-tested)."""
    if rtt > THRESHOLD * rtt_noload:
        return max(1, int(cap * DECREASE))
    return min(budget, cap + 1)


def run(proxy: str, interval: float, backend: str, budget: int, log: str | None) -> None:
    cap = budget
    rtt_noload: float | None = None
    fh = open(log, "w") if log else None
    with httpx.Client(timeout=httpx.Timeout(5.0)) as c:
        try:
            c.post(f"{proxy}/control/config",
                   json={"qos_enabled": True, "weights": EQUAL, "caps": {backend: cap}})
        except httpx.HTTPError:
            pass
        while True:
            time.sleep(interval)
            try:
                st = c.get(f"{proxy}/control/state", params={"window_s": 2.0}).json()
            except httpx.HTTPError:
                continue
            b = st.get("per_backend", {}).get(backend, {})
            n = b.get("n", 0)
            rtt = (b.get("mean_server_ms") or 0.0) + (b.get("mean_queue_ms") or 0.0)
            if n < 2 or rtt <= 0:
                continue
            base = b.get("min_server_ms") or rtt
            if rtt_noload is None:
                rtt_noload = base
            # same decaying running minimum as the Gradient2 baseline, so the two reactive
            # limiters differ only in their update rule
            rtt_noload = max(0.1, min(base, rtt_noload * 1.02))
            cap = next_cap(cap, rtt, rtt_noload, budget)
            try:
                c.post(f"{proxy}/control/config",
                       json={"qos_enabled": True, "weights": EQUAL, "caps": {backend: cap}})
            except httpx.HTTPError:
                continue
            if fh:
                fh.write(f'{{"t": {time.time():.3f}, "rtt_ms": {rtt:.2f}, '
                         f'"rtt_noload_ms": {rtt_noload:.2f}, "cap": {cap}}}\n')
                fh.flush()


def main() -> None:
    ap = argparse.ArgumentParser(description="AIMD-style concurrency limiter baseline (B4)")
    ap.add_argument("--proxy", default="http://127.0.0.1:8010")
    ap.add_argument("--interval", type=float, default=1.0)
    ap.add_argument("--backend", default="external_api")
    ap.add_argument("--budget", type=int, default=32)
    ap.add_argument("--log", default=None)
    a = ap.parse_args()
    try:
        run(a.proxy, a.interval, a.backend, a.budget, a.log)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
