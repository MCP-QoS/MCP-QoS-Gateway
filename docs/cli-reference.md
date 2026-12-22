# CLI reference

The package installs one command, `mcp-qos`. The older name `mcpqos` still works as an alias.

```bash
mcp-qos --help
mcp-qos --version
```

| Command | What it does |
|---|---|
| [`doctor`](#doctor) | Check that your environment is ready |
| [`serve`](#serve) | Start the gateway |
| [`status`](#status) | Show a running gateway's health, upstreams and caps |
| [`config`](#config) | Show the effective configuration |
| [`token`](#token) | Mint a signed per-agent token |
| [`scan`](#scan) | Trust-score an MCP server |
| [`agents`](#agents) | Find installed agents and the MCP servers they use |
| [`benchmark`](#benchmark) | Run an experiment end to end (source checkout) |
| [`lab`](#lab) | Launch the Research Lab UI (source checkout) |
| `version` | Print the version |

## doctor

```bash
mcp-qos doctor
```

Checks the Python version, installed dependencies and free ports, and says what to run next.

## serve

```bash
mcp-qos serve [options]
```

Starts the gateway on port 8010: the MCP endpoint at `/mcp`, the management API at `/control/*` and the console at `/ui/`. The QoS Placement Controller (QPC) runs alongside it unless `--no-controller` is given.

On its own, `serve` puts no MCP server behind the gateway. Add one with `--upstream` or `--upstream-stdio`, register one in the console under **Connected Servers**, or pass `--demo` to start the bundled reference server.

| Option | Meaning |
|---|---|
| `--host HOST` | Address the MCP endpoint listens on (default `127.0.0.1`) |
| `--port PORT` | Gateway port (default `8010`) |
| `--admin-port PORT` | Serve `/control/*` and `/ui/` on a separate loopback-only port |
| `--demo` | Also start the bundled reference demo MCP server |
| `--upstream URL` | HTTP MCP server to put behind the gateway (repeatable) |
| `--upstream-stdio COMMAND` | stdio MCP server to start, for example `"npx -y pkg"`. The command is split without a shell, and its program must be listed in `MCPQOS_STDIO_ALLOWLIST` (repeatable) |
| `--upstream-name NAME` | Name for the upstream given in the same position (repeatable) |
| `--cap BACKEND=N` | Fixed admission cap for a backend (repeatable); use with `--no-controller` |
| `--no-controller` | Run without QPC, so caps stay fixed |
| `--no-qos` | Start with enforcement off (FIFO baseline) |
| `--api-stub` | Also start the rate-limited API stub backend (source checkout only) |
| `--api-concurrency N` | Concurrency of the API stub |

Examples:

```bash
# Try it out with the reference server
mcp-qos serve --demo

# Put an existing HTTP MCP server behind the gateway
mcp-qos serve --upstream http://127.0.0.1:9000/mcp --upstream-name tickets

# Fixed caps, no controller
mcp-qos serve --upstream http://127.0.0.1:9000/mcp --no-controller --cap postgres=8
```

When `--host` is not a loopback address, `serve` warns if `MCPQOS_MCP_TOKEN` is unset. The management API stays local-only unless `MCPQOS_ADMIN_TOKEN` is set or `--admin-port` is used. See [Trust and security](15-trust-and-security.md) and [SECURITY.md](../SECURITY.md).

## status

```bash
mcp-qos status [--port PORT] [--url URL]
```

Reads `/control/state` from a running gateway and prints its health, upstreams and current caps. `--url` overrides `--port`.

## config

```bash
mcp-qos config [--json]
```

Prints the effective configuration: ports, state files and which security variables are set (values of secrets are never printed).

## token

```bash
mcp-qos token AGENT [--key KEY]
```

Mints a signed token that binds the agent name `AGENT`. The key defaults to `MCPQOS_AGENT_SIGNING_KEY`.

## scan

```bash
mcp-qos scan TARGET [--http | --stdio | --file] [--name NAME] [--json] [--no-pin] [--fail-under GRADE]
```

Scores an MCP server's tool descriptions for poisoning and rug-pull risk and gives an A–F grade. `TARGET` is a URL, a stdio command or a saved `tools/list` JSON file; the source is detected automatically unless forced.

| Option | Meaning |
|---|---|
| `--name NAME` | Label for the server in the scorecard |
| `--json` | Print the scorecard as JSON |
| `--no-pin` | Skip rug-pull pinning and the registry update |
| `--fail-under GRADE` | Exit non-zero if the grade is worse than `A`, `B`, `C`, `D` or `F` (useful in CI) |

## agents

```bash
mcp-qos agents [--scan] [--all] [--json]
```

Finds installed MCP clients and the servers in their configuration. `--scan` also trust-scans every server found; `--all` lists every location checked, including absent ones.

## benchmark

```bash
mcp-qos benchmark {smoke,e6,e7,e9,e11,e12,e13,e15}
```

Runs one experiment end to end. Needs a source checkout with the `research` extra installed. See [Experiments and gates](07-experiments-and-gates.md).

## lab

```bash
mcp-qos lab [--port PORT]
```

Launches the Research Lab UI. Needs a source checkout, the `lab` extra and Node.js. See [Research Lab](13-research-lab.md).
