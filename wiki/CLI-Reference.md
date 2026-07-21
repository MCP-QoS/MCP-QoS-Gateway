# MCP-QoS: CLI Reference

## Introduction
The MCP-QoS console utility (`mcpqos`) provides a command-line interface to orchestrate the gateway, evaluate security scorecards, discover local agent configurations, run benchmark workloads, and host the web dashboard. This page provides documentation, flags, options, and sample runs for all CLI commands.

---

## Purpose
The `mcpqos` CLI acts as the entry point for both operators managing runtime gateway configurations and researchers running automated workloads. It provides a simple, standard-library-only interface that hides low-level process spawning and environment checking behind standard subcommands.

---

## Explanation

### Global Options
All commands support the version and help flags:
* `-h`, `--help`: Show command usage instructions.
* `-V`, `--version`: Print CLI version (`mcpqos 1.0.0`).

---

### Command: `doctor`
Validates that the local environment matches the requirements to run the gateway and benchmarks.

#### Usage
```bash
mcpqos doctor
```

#### Outputs
Prints a list of status checks for:
* Python version ($\ge$ 3.11)
* Python dependencies (`fastapi`, `uvicorn`, `httpx`, `numpy`, `scipy`, `matplotlib`, `simpy`)
* Available TCP ports (`8010`, `8001`, `8002`)
* Optional tools on system `PATH` (`psql`, `npx`, `node`)

---

### Command: `serve`
Brings up the runtime stack by spawning the proxy, the reference MCP server, and optionally the QPC controller and API stub.

#### Usage
```bash
mcpqos serve [options]
```

#### Options
| Option | Default | Description |
|---|---|---|
| `--host TEXT` | `127.0.0.1` | IP address to bind server endpoints. |
| `--no-controller` | `False` | Run proxy only; do not spawn the QPC controller loop. |
| `--no-qos` | `False` | Start the proxy with QoS disabled (runs in FIFO baseline). |
| `--api-stub` | `False` | Also launch the rate-limited API stub backend. |
| `--api-concurrency INT` | `8` | Bounded concurrency level for the API stub. |

#### Outputs
Launches the child processes and prints their PIDs:
```
MCP-QoS 1.0.0 — starting runtime

  ✓ reference server :8001  (pid 12345)
  ✓ MCP-QoS proxy    :8010  (pid 12346)
  ✓ QPC controller          (pid 12347)

  MCP endpoint:  http://127.0.0.1:8010/mcp
  control API:   http://127.0.0.1:8010/control/state
```

---

### Command: `scan`
Runs a trust, safety, and security scan on an MCP server to detect malicious tool definitions (poisoning), risk signatures, or silent API structural edits (rug-pulls).

#### Usage
```bash
mcpqos scan <target> [options]
```

#### Arguments
* `<target>`: The server to target. Can be an HTTP endpoint (e.g. `http://127.0.0.1:8001/mcp`), a stdio shell command (e.g. `"npx -y @modelcontextprotocol/server-filesystem /tmp"`), or a path to a saved tools list JSON file.

#### Options
| Option | Description |
|---|---|
| `--http` | Force target to be scanned via HTTP transport. |
| `--stdio` | Force target to be scanned via stdio transport (spawns process). |
| `--file` | Force target to be scanned as a local JSON file. |
| `--name TEXT` | Label to identify this server in reports. |
| `--json` | Print the raw security scorecard object as JSON. |
| `--no-pin` | Skip checking or updating the tool definition pin registry. |
| `--fail-under GRADE` | Exit with status code `1` if the final grade is worse than `GRADE` (A\|B\|C\|D\|F). |

#### Outputs
Prints an A–F scorecard detailing security findings, structural hazards, and arguments risks, or returns raw JSON if `--json` is selected.

---

### Command: `agents`
Scans standard local directories to discover installed agent clients (e.g. Claude Desktop, Cursor, Claude Code) and lists the MCP servers they are configured to trust.

#### Usage
```bash
mcpqos agents [options]
```

#### Options
| Option | Description |
|---|---|
| `--scan` | Automatically execute a security scan (`mcpqos scan`) on every discovered server. |
| `--all` | Show all probed config directory paths, including those that are absent. |
| `--json` | Output the agent discovery report as JSON. |

---

### Command: `benchmark`
Runs an end-to-end performance verification benchmark script or experiment gate.

#### Usage
```bash
mcpqos benchmark [name]
```

#### Arguments
* `[name]`: The target experiment name. Choices:
  * `smoke`: (Default) Gate G0 stateless round-trip validation.
  * `e6`: Queueing-model validation (Gate G3).
  * `e7`: Headline QPC vs static placement comparisons (Gate G4).
  * `e9`: Adaptation under capacity shifts (Gate G6).
  * `e11`: Performance in front of real official MCP servers.
  * `e12`: Blind capacity identification on a Postgres pool.
  * `e13`: Scheduler mechanism ablation testing.
  * `e15`: Blind capacity identification on a rate-limited API.

---

### Command: `lab`
Launches the FastAPI orchestrator that serves the web dashboard, Digital Twin node graphs, and experiment runners.

#### Usage
```bash
mcpqos lab [options]
```

#### Options
| Option | Default | Description |
|---|---|---|
| `--port INT` | `8100` | Port to serve the web application. |

---

## Examples

### Scan a local filesystem server
```bash
mcpqos scan --stdio "npx -y @modelcontextprotocol/server-filesystem /tmp" --fail-under C
```

### Run the E7 comparison benchmark
```bash
mcpqos benchmark e7
```

### Launch the Lab on a custom port
```bash
mcpqos lab --port 8200
```

---

## Notes
> [!NOTE]
> The `benchmark` and `lab` commands require files located in the source repository (such as `scripts/` and `lab/`). If you installed `mcpqos` purely via a wheel distribution without cloning the repo, these commands will output installation instructions and exit. The core runtime command `mcpqos serve` and the security command `mcpqos scan` are self-contained and run anywhere.

---

## Related Pages
* [Quick Start](Quick-Start.md) — Running commands in order.
* [Configuration](Configuration.md) — Environment variables that modify CLI behaviors.
* [Dashboard](Dashboard.md) — Interacting with the Lab spawned by `mcpqos lab`.

---

## Navigation Footer
[<- Previous Page: Quick Start](Quick-Start.md) | [Home](Home.md) | [Next Page: Configuration](Configuration.md)
