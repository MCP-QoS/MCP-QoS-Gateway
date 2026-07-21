# MCP-QoS: Contributing Guide

## Introduction
We welcome contributions of all types to the MCP-QoS repository: bug fixes, additional backend integrations, security scanners, queueing models, and dashboard visualizations. This page establishes our development workflow, branch strategies, pull request guidelines, and coding/documentation standards.

---

## Purpose
MCP-QoS is a research-oriented software system. Because our performance claims, queueing models, and figures are evaluated using automated script gates (G0–G7) and verified by non-parametric statistics, a rigorous contribution standard is required. This ensures that any modification to the code does not introduce telemetry drift, client-side event loop starvation, or JIT timing distortions that compromise the validity of the research.

---

## Explanation

### 1. Ground Rules
All contributors must adhere to our four primary research and development rules:
1. **Never Fabricate Data**: Every figure, table, or number in the documentation must be directly generated from raw telemetric CSV files in the `results/` folder using the automated pipeline (`make figures`, `make stats`). Manual editing of results files or plot curves is strictly prohibited.
2. **Exclude Warmup Transients**: telemetric calculations and latency evaluation gates must discard the initial `warmup_s` window. This ensures that the controller's active probing phase is not charged against steady-state scheduling averages.
3. **Position Claims Honestly**: Do not overclaim. If a change improves performance in one regime (e.g. Cliff) but degrades it in another (e.g. Mismatch), document it clearly. Academic credibility relies on transparency regarding system limitations.
4. **Pre-Submission Verification**: Before opening a Pull Request, verify code and UI compilations:
   * **Python Tests**: Run `make test` and ensure the G0 smoke test passes (`make smoke`).
   * **Experiment Gates**: Run the affected experiment script (e.g. `make e7` or `make e9`).
   * **Frontend Compilation**: Execute `cd lab/web && npx tsc --noEmit && npm run build` to confirm Vite builds successfully.

---

### 2. Workflow & Branching Strategy
* **Development Branch**: Create feature branches off of the primary repository branch (e.g. `feature/my-backend` or `bugfix/virtual-time-tag`).
* **Pull Request Target**: All pull requests must target the main branch.
* **Commit Guidelines**: Use descriptive, imperative commit messages (e.g., `Add filesystem tool mappings to classifier`, `Fix virtual time tag advance logic in SFQ gate`).

---

### 3. Pull Request Requirements
When submitting a Pull Request, ensure the description contains:
1. **Motivating Issue**: A clear description of the bug or research gap being addressed.
2. **Before/After Outputs**: If the change modifies scheduling latency or optimization metrics, attach the before/after outputs of the affected script gates (e.g. `scripts/run_e7.sh` logs).
3. **Test Coverage**: Write unit tests for new components and place them in the `tests/` directory (e.g. `test_my_backend.py`).
4. **Licensing**: All contributions are accepted under the [MIT License](License.md).

---

### 4. Coding Standards

#### Python Code Style
* Match the style of surrounding modules.
* Use static typing annotations throughout.
* **Standard Library Priority**: Restrict external dependencies in CLI and core proxy layers to maintain low overhead.
* **Comments and Documentation**: Comment non-obvious mathematical derivations, queue tag calculations, and state changes.

#### TypeScript & React UI Style
* Follow React 18 functional component conventions.
* Maintain the monochrome true-black layout system (`#000` background).
* Rely on the semantic CSS token variables (`--bg`, `--surface`, `--interactive`, etc.) rather than hardcoded Tailwind colors.

---

## Examples

### Before/After PR Comparison Template
When presenting performance enhancements in a PR description, use a table format:

| Policy Configuration | Old Interactive p99 | New Interactive p99 | SLO Compliance |
|---|---|---|---|
| Static c=8 (Mismatch) | $238\text{ ms}$ | $189\text{ ms}$ | 92.4% (FAIL) |
| **QPC (Mismatch)** | $109\text{ ms}$ | **$74\text{ ms}$** | **100% (PASS)** |

---

## Notes
> [!CAUTION]
> Avoid including temporary results (`results/*.csv`, `results/*.meta.json`, `results/*.jsonl`) or local PostgreSQL build folders (`.localpg/`) in your commits. These files are covered under the repository `.gitignore` configuration.

---

## Related Pages
* [Developer Guide](Developer-Guide.md) — Directory maps and backend guide.
* [Troubleshooting](Troubleshooting.md) — Running test verification tools.
* [License](License.md) — License text.

---

## Navigation Footer
[<- Previous Page: Developer Guide](Developer-Guide.md) | [Home](Home.md) | [Next Page: Roadmap](Roadmap.md)
