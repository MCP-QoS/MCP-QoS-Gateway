"""Scratch: replay QPC v1's descent logic (control/qpc_controller._Probe) on an ideal
work-conserving station X(cap)=rate*min(cap,C), noise-free and with multiplicative noise.
Analytic prediction only -- NOT an experiment, no repo files touched."""
import random
import sys

sys.path.insert(0, ".")
from control.qpc_controller import _Probe


class Est:  # minimal stand-in for the estimator's per-backend view
    def __init__(self): self.xput_by_cap = {}

def run(C, noise, seed, budget=32, dwell=3, steps=400):
    rnd = random.Random(seed)
    p, est = _Probe(budget, dwell), Est()
    for _ in range(steps):
        # saturated whenever offered load (56 closed-loop agents) exceeds the cap
        sat = True
        x = 10.0 * min(p.cap, C) * (1 + rnd.uniform(-noise, noise))
        # estimator records X at the current cap once a few intervals have accumulated
        if p.age >= 1:
            est.xput_by_cap[p.cap] = x
        p.step(sat, est)
        if p.phase == "settled":
            return p.cap
    return p.cap

for C in (3, 5, 6, 7, 10, 13):
    clean = run(C, 0.0, 0)
    noisy = [run(C, 0.15, s) for s in range(200)]
    from collections import Counter
    print(f"C={C:2d}  noise-free settled={clean:2d} err={clean-C:+d}   15%-noise modal={Counter(noisy).most_common(3)}")
