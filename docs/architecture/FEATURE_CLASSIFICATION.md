# Feature classification (Phase 0)

Classified by what each feature does in the code (API calls, data source), not by its menu name.
Audited at commit `82b9cc7`. Classes: PRODUCT, RESEARCH, INTERNAL, DEPRECATED, UNKNOWN.

## Front-end routes (`lab/web/src/routes.tsx`)

| Feature | Current location | Classification | Product inclusion | Reason |
|---|---|---|---|---|
| Dashboard `/` | `pages/Dashboard` | RESEARCH (concept: PRODUCT) | Rebuild as product dashboard | Buttons start/stop the lab stack, load generator and controller (`/api/stack`, `/api/load`, `/api/controller`). Charts use live telemetry, but "Node Memory Load 42.8%" is a constant. A product dashboard must read gateway state only. |
| Digital Twin `/twin` | `pages/DigitalTwin`, `components/architecture/DigitalTwin` | RESEARCH | No | Architecture visualisation of the simulated system. |
| Workflow Studio `/workflow` | `pages/WorkflowStudio` (2,782 lines) | RESEARCH | No | Design canvas that drives load and controller config through the Lab; its canvas config is not the running gateway config. |
| Experiments `/experiments` | `pages/Experiments` | RESEARCH | No | Runs experiment harnesses through `/ws/experiment/{name}` and the load generator. |
| Sandbox `/sandbox` | `pages/Sandbox` | RESEARCH | No | Experiment socket playground. |
| Replay `/replay` | `pages/Replay` | RESEARCH | No | Animates traces produced by a `Math.random()` generator; must be labelled synthetic. |
| Gateway `/gateway` | `pages/Gateway` | PRODUCT | Yes → "Connected Servers" + "Agents & Tiers" | Calls `/api/gateway/*`, which forward to the gateway's real `/control/upstreams`, `/control/sessions`, `/control/assignments`. |
| Security `/security` | `pages/Security` | PRODUCT (partly INTERNAL) | Yes, without local agent discovery | Trust state and scanning are product features. `/api/agents/discover` reads local agent config files and returns their paths: keep only in the local CLI (`mcp-qos agents`) and the Lab. |
| Traces `/traces` | `pages/TraceExplorer` | RESEARCH (concept: PRODUCT) | Later, as "Live Traces" | Reads saved trace files through `/api/traces`; the product needs a live per-call view from the gateway instead. |
| Metrics `/metrics` | `pages/Metrics` | PRODUCT | Yes | Plots the live telemetry store (p99, throughput, errors). |
| Compare `/compare` | `pages/Compare` | DEPRECATED | No | Hard-coded numbers, including a non-existent "RL Controller". Must be removed or replaced by charts read from `results/`, and labelled. |
| Notebook `/notebook` | `pages/Notebook` | RESEARCH | No | Lists experiment metadata from `results/e*/*.meta.json`. |
| Results & Figures `/figures` | `pages/Figures` | RESEARCH | No | Publication figures and the evaluation table. Previews broken (path mismatch). |
| Settings `/settings` | `pages/Settings` | UNKNOWN | Rebuild | Placeholder text only. |

## Back-end and CLI features

| Feature | Current location | Classification | Product inclusion | Reason |
|---|---|---|---|---|
| MCP gateway `/mcp` | `dataplane/proxy.py` | PRODUCT | Yes | Core data plane. |
| Classifier, fair queue, admission gates | `dataplane/classifier.py`, `scheduler.py` | PRODUCT | Yes | Core QoS. |
| HTTP/stdio upstream registry | `dataplane/upstreams.py` | PRODUCT | Yes | Fronting real servers. |
| Agent→tool tier assignments | `dataplane/assignments.py` | PRODUCT | Yes | Server-side tiers; identity still self-declared (audit S1). |
| Admin guard | `dataplane/admin_guard.py` | PRODUCT | Yes | Management access control. |
| Task decomposer, token bucket, tasks | `dataplane/decomposer.py`, `token_bucket.py`, `tasks.py` | PRODUCT (opt-in) | Yes | Off by default. |
| QPC controller, estimator, optimizer | `control/qpc_controller.py`, `estimator.py`, `optimizer.py` | PRODUCT | Yes (supported controller) | Default controller of `mcpqos serve`. |
| MVA queueing model | `control/qnetwork_model.py` → `mcpqos/control/` | PRODUCT (dependency) | Yes | Imported by the optimizer that QPC uses, so it is on the `serve` path; also used for model validation (E6). Corrected after the audit. |
| Guarded probe | `control/guarded_probe.py` | RESEARCH | No | Evaluated in E20/E21, not wired into `serve`. Must not be advertised as a product controller. |
| Probe variants | `control/probe_variants.py`, `qpc_variants.py` | RESEARCH | No | Uses numpy; experiment comparisons. |
| Trust layer | `trust/` (except `discovery.py`) | PRODUCT | Yes | Scan, risk, pinning, scorecard, policy. |
| Local agent discovery | `trust/discovery.py`, `mcpqos agents` | PRODUCT (CLI only) | CLI yes, web UI no | Reads the local user's config files. |
| Reference demo server | `mcp_servers/reference_server.py` | INTERNAL | Opt-in demo only | Started by default today; product `serve` should not forward to demo tools unless asked. |
| API stub, stdio bridge | `backends/` | INTERNAL / RESEARCH | Bridge: maybe; stub: no | Test backends for experiments. |
| Simulator | `simulator/` | RESEARCH | No | SimPy twin. |
| Analysis | `analysis/` | RESEARCH | No | Imports `experiments`; matplotlib/scipy. |
| Load generator | `load_generator/` | RESEARCH | No | Synthetic agents. |
| `mcpqos benchmark`, `mcpqos lab` | `cli/main.py` | RESEARCH | Keep as commands that need a source checkout | Already refuse to run from a wheel. |
| Research Lab server | `lab/server.py` | RESEARCH | No | Spawns processes, serves results. |
