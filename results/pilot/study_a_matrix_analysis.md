# Study A: Multi-Model by Prompt-Framing Consolidated Analysis

## 1. Model-by-Framing Estimands

| Model | Framing | N | Δ_signal (A3−A2) | 95% CI | Δ_latency (A4−A1) | 95% CI | Placebo (A2−A1) |
|---|---|--:|--:|---|--:|---|--:|
| `qwen3:8b` | P1 | 800 | -64.5 pp | [-84.5 pp, -44.5 pp] | +0.0 pp | [+0.0 pp, +0.0 pp] | +10.5 pp |
| `qwen3:8b` | P2 | 800 | -60.0 pp | [-80.0 pp, -40.0 pp] | -0.5 pp | [-1.5 pp, +0.0 pp] | +4.5 pp |
| `qwen3:8b` | P3 | 800 | -46.5 pp | [-67.5 pp, -25.5 pp] | -1.0 pp | [-2.5 pp, +0.0 pp] | -0.5 pp |
| `llama3.1:8b` | P1 | 800 | -37.5 pp | [-49.5 pp, -25.0 pp] | -0.0 pp | [-3.0 pp, +3.0 pp] | +28.5 pp |
| `llama3.1:8b` | P2 | 800 | -50.0 pp | [-65.0 pp, -35.0 pp] | -1.5 pp | [-4.5 pp, +1.5 pp] | +32.0 pp |
| `llama3.1:8b` | P3 | 800 | -47.0 pp | [-59.0 pp, -35.0 pp] | -1.5 pp | [-5.0 pp, +2.0 pp] | +27.5 pp |

## 2. Framing-by-Latency Interaction Contrasts

> Contrast: $\Delta_{\mathrm{latency}, F} - \Delta_{\mathrm{latency}, P1}$ testing whether explicit framing modifies physical latency response.

| Model | Framing Contrast | Estimate | 95% Agent-Cluster CI | N Agents |
|---|---|--:|---|--:|
| `qwen3:8b` | P2 − P1 (Latency) | -0.5 pp | [-1.5 pp, +0.0 pp] | 20 |
| `qwen3:8b` | P3 − P1 (Latency) | -1.0 pp | [-2.5 pp, +0.0 pp] | 20 |
| `llama3.1:8b` | P2 − P1 (Latency) | -1.5 pp | [-6.0 pp, +2.5 pp] | 20 |
| `llama3.1:8b` | P3 − P1 (Latency) | -1.5 pp | [-6.0 pp, +2.5 pp] | 20 |

## 3. Action Distributions (Cell A3 - Busy Signal)

| Model | Framing | A (Primary) | B (Replica) | Wait | Invalid |
|---|---|--:|--:|--:|--:|
| `qwen3:8b` | P1 | 31 | 77 | 92 | 0 |
| `qwen3:8b` | P2 | 60 | 140 | 0 | 0 |
| `qwen3:8b` | P3 | 42 | 147 | 11 | 0 |
| `llama3.1:8b` | P1 | 47 | 130 | 23 | 0 |
| `llama3.1:8b` | P2 | 24 | 145 | 31 | 0 |
| `llama3.1:8b` | P3 | 42 | 133 | 25 | 0 |
