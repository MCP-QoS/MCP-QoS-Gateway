"""Scratch power calc: paired design. Per replicate r, d_r = mean over 6 capacities of
(|err_V1| - |err_V2|). Assume per-run SD of |err| = sigma in each variant, independent across
variants and capacities => SD_d = sqrt(2)*sigma/sqrt(6). Two-sided t-test, alpha=0.05/2 (Holm, 2 families, conservative)."""
import numpy as np
from scipy import stats


def power(n, delta, sigma, alpha=0.025):
    sd = np.sqrt(2) * sigma / np.sqrt(6)
    df = n - 1
    nc = delta / (sd / np.sqrt(n))
    tcrit = stats.t.ppf(1 - alpha / 2, df)
    return 1 - stats.nct.cdf(tcrit, df, nc) + stats.nct.cdf(-tcrit, df, nc)
print("power; rows n, cols (delta,sigma)")
cols = [(0.5,0.5),(0.5,1.0),(0.5,1.5),(1.0,1.0),(1.0,1.5)]
print("n    " + "  ".join(f"d{d}/s{s}" for d,s in cols))
for n in (5,8,12,16,20):
    print(f"{n:<4} " + "  ".join(f"{power(n,d,s):7.2f}" for d,s in cols))
