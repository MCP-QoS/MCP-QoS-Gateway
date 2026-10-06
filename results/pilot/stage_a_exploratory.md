# Stage A — exploratory checks (NOT pre-registered)

_Run after the pre-registered GO-1 analysis, to interpret it. Nothing here gates._

1. **A4 manipulation:** median work-unit wall on the signaled tool, A1 114.2 ms vs A4 1511.4 ms (signaled = primary). Signaled-replica agents never used that tool in A1/A4.
2. **A1 vs A4 actions identical** for 20/20 agents.
3. **Waited on all 10 busy decisions:** 9 agents [0, 1, 3, 8, 11, 12, 14, 15, 16] (signaled quality: ['primary']).
4. **Floor:** baseline (A2) use of the signaled tool — primary: 100%, replica: 22%.
5. **Response to busy (A3), by signaled quality:**

| Signaled tool | Decisions | Chose signaled | Switched | Waited |
|---|--:|--:|--:|--:|
| primary | 110 | 1% | 16% | 84% |
| replica | 90 | 0% | 100% | 0% |
