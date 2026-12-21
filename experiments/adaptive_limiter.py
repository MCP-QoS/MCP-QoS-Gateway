"""
Adaptive concurrency-limiter baseline (RQ4/RQ8) — the payload-AGNOSTIC comparison.

A faithful stand-in for a deployed adaptive concurrency limiter (Netflix
concurrency-limits' Gradient2; TCP-Vegas-style AIMD on an in-flight limit): it moves the
per-backend admission cap online from a latency *gradient*, with

  * NO queueing model,
  * NO active capacity probe (it never deliberately sweeps the cap to find a knee), and
  * NO tier semantics (equal WFQ weights — it cannot read payloads),

so it *reacts* to congestion rather than *identifying* capacity. This is exactly the
capability an off-the-shelf limiter already provides, and therefore the baseline MCP-QoS's
online-identification claim must be measured against — not a static cap.

Algorithm (Gradient2). Each interval, from /control/state:
    rtt        = observed backend latency (mean service + mean internal-queue wait)
    rtt_noload = a decaying running minimum of the backend's min service time
    gradient   = clip(rtt_noload / rtt, 0.5, 1.0)     # < 1 exactly when congested
    headroom   = sqrt(limit)
    limit     <- (1-a)*limit + a*(limit*gradient + headroom)   # smoothed
    cap        = round(clip(limit, 1, budget))
and actuate {qos_enabled, equal weights, caps={backend: cap}}.

    python -m experiments.adaptive_limiter --proxy http://127.0.0.1:8010 --interval 1.0
"""
from __future__ import annotations

import argparse
import math
import time

import httpx

EQUAL = {"interactive": 1, "batch": 1, "background": 1}   # payload-agnostic: no prioritization


def _caps(backend: str, cap: int) -> dict[str, int]:
    """Caps to actuate. The limiter drives ``backend`` only; the other backend is parked at 8.

    When ``backend`` IS ``external_api`` the second entry would silently overwrite the first and
    pin the cap at 8 forever, so it is omitted then (docs/21 Amendment 2, A1). For every other
    backend the payload is identical to the original ``{backend: cap, "external_api": 8}``.
    """
    caps = {backend: cap}
    if backend != "external_api":
        caps["external_api"] = 8
    return caps


def run(proxy: str, interval: float, backend: str, budget: int, smoothing: float,
        log: str | None) -> None:
    limit = float(budget)          # start optimistic (like QPC's budget start), react downward
    rtt_noload: float | None = None
    fh = open(log, "w") if log else None
    with httpx.Client(timeout=httpx.Timeout(5.0)) as c:
        # neutral, payload-agnostic starting config: enforcement on, equal weights.
        try:
            c.post(f"{proxy}/control/config",
                   json={"qos_enabled": True, "weights": EQUAL,
                         "caps": _caps(backend, int(limit))})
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
            # decaying running minimum: track the floor, but let it inflate 2%/interval so the
            # estimate recovers after a genuine capacity/latency shift (Gradient2 probe reset).
            rtt_noload = max(0.1, min(base, rtt_noload * 1.02))
            gradient = max(0.5, min(1.0, rtt_noload / rtt))
            headroom = math.sqrt(max(1.0, limit))
            new_limit = limit * gradient + headroom
            limit = (1.0 - smoothing) * limit + smoothing * new_limit
            limit = max(1.0, min(float(budget), limit))
            cap = int(round(limit))
            try:
                c.post(f"{proxy}/control/config",
                       json={"qos_enabled": True, "weights": EQUAL,
                             "caps": _caps(backend, cap)})
            except httpx.HTTPError:
                continue
            if fh:
                fh.write(f'{{"t": {time.time():.3f}, "rtt_ms": {rtt:.2f}, '
                         f'"rtt_noload_ms": {rtt_noload:.2f}, "gradient": {gradient:.3f}, '
                         f'"cap": {cap}}}\n')
                fh.flush()


def main() -> None:
    ap = argparse.ArgumentParser(description="Adaptive (gradient) concurrency-limiter baseline")
    ap.add_argument("--proxy", default="http://127.0.0.1:8010")
    ap.add_argument("--interval", type=float, default=1.0)
    ap.add_argument("--backend", default="postgres")
    ap.add_argument("--budget", type=int, default=32, help="max admission cap (same ceiling as QPC)")
    ap.add_argument("--smoothing", type=float, default=0.4)
    ap.add_argument("--log", default=None)
    a = ap.parse_args()
    try:
        run(a.proxy, a.interval, a.backend, a.budget, a.smoothing, a.log)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
