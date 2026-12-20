# E17 summary (5 reps; mean ± Student-t 95% CI)

| Regime | Policy | steady p99 | steady SLO % | full p99 | full SLO % | batch SLO % |
|---|---|---|---|---|---|---|
| cliff | qpc_tiered | 90.5 ± 23.8 | 100.0 ± 0.0 | 441.6 ± 178.6 | 93.5 ± 2.4 | 100.0 ± 0.0 |
| cliff | qpc_equal | 84.4 ± 18.1 | 100.0 ± 0.0 | 553.5 ± 179.6 | 90.9 ± 5.2 | 99.6 ± 0.7 |
| cliff | grad_tiered | 95.1 ± 23.7 | 100.0 ± 0.0 | 320.1 ± 55.7 | 95.8 ± 1.2 | 100.0 ± 0.0 |
| cliff | grad_equal | 92.5 ± 21.8 | 100.0 ± 0.0 | 310.5 ± 131.6 | 96.1 ± 1.9 | 100.0 ± 0.0 |
| cliff | oracle_tiered | 92.6 ± 18.6 | 100.0 ± 0.0 | 92.3 ± 18.3 | 100.0 ± 0.0 | 100.0 ± 0.0 |
| mismatch | qpc_tiered | 83.6 ± 13.2 | 100.0 ± 0.0 | 425.5 ± 54.9 | 92.4 ± 0.5 | 89.7 ± 3.9 |
| mismatch | qpc_equal | 84.0 ± 8.2 | 100.0 ± 0.0 | 460.6 ± 106.1 | 92.0 ± 1.3 | 87.5 ± 5.3 |
| mismatch | grad_tiered | 149.0 ± 27.7 | 99.0 ± 1.5 | 337.4 ± 59.4 | 89.2 ± 3.0 | 92.6 ± 6.8 |
| mismatch | grad_equal | 134.9 ± 28.2 | 99.5 ± 0.7 | 310.5 ± 66.3 | 92.6 ± 2.0 | 82.8 ± 12.6 |
| mismatch | oracle_tiered | 74.2 ± 6.6 | 100.0 ± 0.0 | 93.5 ± 27.8 | 99.8 ± 0.4 | 90.7 ± 3.0 |

## Paired contrasts (ms, interactive p99)

- mismatch steady: qpc_tiered − grad_tiered = -65.4 ± 33.3 **PRIMARY**
- mismatch steady: qpc_equal − grad_equal = -50.9 ± 33.2
- mismatch steady: qpc_tiered − qpc_equal = -0.4 ± 12.7
- mismatch steady: grad_tiered − grad_equal = 14.1 ± 47.1
- mismatch steady: qpc_tiered − oracle_tiered = 9.4 ± 15.6
- mismatch steady: grad_tiered − oracle_tiered = 74.8 ± 25.0
- mismatch full: qpc_tiered − grad_tiered = 88.1 ± 108.9
- mismatch full: qpc_equal − grad_equal = 150.2 ± 62.8
- mismatch full: qpc_tiered − qpc_equal = -35.1 ± 122.7
- mismatch full: grad_tiered − grad_equal = 27.0 ± 79.9
- mismatch full: qpc_tiered − oracle_tiered = 332.0 ± 73.8
- mismatch full: grad_tiered − oracle_tiered = 243.9 ± 42.7
- cliff steady: qpc_tiered − grad_tiered = -4.6 ± 26.2
- cliff steady: qpc_equal − grad_equal = -8.1 ± 14.9
- cliff steady: qpc_tiered − qpc_equal = 6.2 ± 11.2
- cliff steady: grad_tiered − grad_equal = 2.6 ± 14.3
- cliff steady: qpc_tiered − oracle_tiered = -2.1 ± 17.3
- cliff steady: grad_tiered − oracle_tiered = 2.5 ± 21.2
- cliff full: qpc_tiered − grad_tiered = 121.5 ± 187.9
- cliff full: qpc_equal − grad_equal = 243.0 ± 293.3
- cliff full: qpc_tiered − qpc_equal = -111.9 ± 245.1
- cliff full: grad_tiered − grad_equal = 9.5 ± 98.6
- cliff full: qpc_tiered − oracle_tiered = 349.3 ± 182.8
- cliff full: grad_tiered − oracle_tiered = 227.8 ± 47.2

## Steady-window throughput (calls/s)

| Regime | Policy | interactive | batch | background | PostgreSQL tools |
|---|---|---|---|---|---|
| cliff | qpc_tiered | 15.2 ± 0.2 | 265.7 ± 90.7 | 63.9 ± 45.0 | 306.6 ± 105.4 |
| cliff | qpc_equal | 15.3 ± 0.1 | 189.0 ± 128.2 | 173.8 ± 20.9 | 285.4 ± 121.7 |
| cliff | grad_tiered | 15.2 ± 0.2 | 203.2 ± 54.4 | 80.7 ± 22.5 | 253.1 ± 65.3 |
| cliff | grad_equal | 15.2 ± 0.3 | 198.9 ± 55.8 | 187.0 ± 3.6 | 301.7 ± 55.5 |
| cliff | oracle_tiered | 15.2 ± 0.1 | 289.4 ± 49.3 | 115.2 ± 18.9 | 356.8 ± 59.2 |
| mismatch | qpc_tiered | 15.3 ± 0.1 | 75.9 ± 5.5 | 26.3 ± 1.1 | 98.6 ± 5.4 |
| mismatch | qpc_equal | 15.3 ± 0.1 | 72.6 ± 3.5 | 105.5 ± 62.7 | 134.5 ± 31.2 |
| mismatch | grad_tiered | 14.7 ± 0.2 | 78.3 ± 7.7 | 31.1 ± 3.1 | 102.7 ± 9.3 |
| mismatch | grad_equal | 14.8 ± 0.1 | 68.6 ± 6.9 | 135.7 ± 15.7 | 145.8 ± 13.7 |
| mismatch | oracle_tiered | 15.2 ± 0.0 | 75.9 ± 3.7 | 29.7 ± 0.9 | 100.1 ± 4.1 |

Per-rep PostgreSQL calls/s, QPC cliff: qpc_tiered: 409, 327, 280, 179, 337; qpc_equal: 407, 205, 190, 254, 370

## PostgreSQL cap over the steady window (per rep: median [min, max])

- cliff qpc_tiered: 8 [8, 8]; 8 [8, 8]; 8 [8, 8]; 2 [2, 2]; 8 [8, 8]
- cliff qpc_equal: 8 [8, 8]; 2 [1, 2]; 2 [2, 2]; 2 [2, 2]; 8 [2, 8]
- cliff grad_tiered: 5 [4, 6]; 5 [4, 6]; 5 [4, 6]; 4 [4, 6]; 5 [4, 6]
- cliff grad_equal: 5 [4, 6]; 5 [4, 6]; 5 [4, 6]; 5 [4, 6]; 5 [4, 6]
- mismatch qpc_tiered: 1 [1, 1]; 1 [1, 1]; 1 [1, 1]; 1 [1, 1]; 1 [1, 1]
- mismatch qpc_equal: 1 [1, 1]; 1 [1, 1]; 1 [1, 1]; 1 [1, 2]; 2 [2, 2]
- mismatch grad_tiered: 5 [4, 6]; 5 [4, 6]; 5 [4, 6]; 5 [4, 6]; 5 [4, 6]
- mismatch grad_equal: 5 [4, 6]; 4 [4, 6]; 4 [4, 6]; 4 [4, 6]; 5 [4, 6]
