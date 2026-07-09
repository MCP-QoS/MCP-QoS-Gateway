# Chapter 1 — MCP and the Tool-Serving Layer

> *Where the scarce resource lives, and why a proxy has to read the payload to protect it.*

This chapter builds the vocabulary the rest of the handbook uses. It answers: what is the
Model Context Protocol, what does a `tools/call` actually look like on the wire, what runs
underneath it, and *where in that stack MCP-QoS inserts itself*. If you already know MCP,
skim to §1.6 — that is where the tool-serving layer becomes a *resource-contention* problem.

---

## 1.1 What MCP is, and why it exists

A large language model is, on its own, a closed box: it can only produce text. To *act* — read
a file, run a SQL query, call an API — it needs an external interface. Before 2024 every agent
framework invented its own: OpenAI function-calling schemas, LangChain tools, bespoke plugin
JSON. Each integration was `M` models × `N` tools bespoke glue — the classic `M×N` problem.

**The Model Context Protocol (MCP)**, introduced by Anthropic as an open standard in **November
2024**, collapses that to `M+N`. It is a single, model-agnostic protocol by which an AI
application discovers and invokes *tools*, reads *resources*, and fills *prompts* exposed by
any conforming server. Write a server once; every MCP-capable host can use it. Adoption since
has been broad — IDEs (Cursor, VS Code), desktop assistants (Claude Desktop), and a large
ecosystem of community servers (filesystem, Git, Postgres, Slack, browsers, …).

MCP is often described as *"USB-C for AI"*: a universal port between models and the world.
That framing is useful but hides the systems consequence this project is about — **a universal
port funnels many callers onto shared hardware.** Once every agent reaches its tools through
the same protocol and the same servers, those servers and their backends become a *shared,
bounded resource*. That is exactly where quality-of-service problems are born (Chapter 2).

## 1.2 The participants: host, client, server

MCP defines three roles.

```
        ┌─────────────────────── HOST (the AI application) ───────────────────────┐
        │   Claude Desktop / Cursor / an agent runtime — owns the LLM & the UI     │
        │                                                                          │
        │   ┌── MCP CLIENT ──┐   ┌── MCP CLIENT ──┐   ┌── MCP CLIENT ──┐           │
        │   │  (1:1 w/ srv)  │   │                │   │                │           │
        └───┼────────────────┼───┼────────────────┼───┼────────────────┼──────────┘
            │ JSON-RPC 2.0   │   │                │   │                │
            ▼                ▼   ▼                ▼   ▼                ▼
     ┌─────────────┐   ┌─────────────┐               ┌─────────────┐
     │ MCP SERVER  │   │ MCP SERVER  │      …        │ MCP SERVER  │
     │ filesystem  │   │  postgres   │               │   slack     │
     └──────┬──────┘   └──────┬──────┘               └──────┬──────┘
            ▼                 ▼                             ▼
        local FS        Postgres pool                  Slack API   ← the bounded backends
```

- **Host** — the user-facing AI application (Claude Desktop, Cursor, an agent orchestrator).
  It embeds the model and manages one or more clients.
- **Client** — a connector living inside the host, maintaining a **1:1 stateful session** with
  exactly one server. If a host talks to five servers it runs five clients.
- **Server** — a program that exposes capabilities (tools/resources/prompts) over MCP. It may
  be a thin local process wrapping the filesystem, or a network service in front of a database.

The role that matters for QoS is the **server and what sits behind it**. A `postgres` MCP
server is a small stateless translator; the *real* scarce resource is the **bounded connection
pool** it holds to the database. MCP-QoS never touches the model or the host — it sits on the
wire between clients and servers (§1.6).

## 1.3 The wire format: JSON-RPC 2.0

MCP messages are **JSON-RPC 2.0**. There are exactly three message shapes:

- **Request** — has an `id`; expects a response. `{"jsonrpc":"2.0","id":1,"method":…,"params":…}`
- **Response** — echoes the `id`; carries either `result` or `error`.
- **Notification** — no `id`; fire-and-forget (e.g. `notifications/initialized`).

A minimal tool invocation and its reply:

```json
// request  (client → server)
{ "jsonrpc": "2.0", "id": 42, "method": "tools/call",
  "params": { "name": "db_query_simple", "arguments": { "q": "topic_17" } } }

// response (server → client)
{ "jsonrpc": "2.0", "id": 42,
  "result": { "content": [ { "type": "text", "text": "count = 128" } ], "isError": false } }
```

Errors use a structured object with a numeric `code` (the negative codes are JSON-RPC
reserved: `-32601` method-not-found, `-32602` invalid-params, and `-32000…-32099` for
implementation-defined server errors):

```json
{ "jsonrpc": "2.0", "id": 42, "error": { "code": -32602, "message": "unknown tool: frobnicate" } }
```

You can see this exact surface in the project's reference server: it dispatches on `method`,
returns `_ok(id, result)` / `_err(id, code, msg)`, and reserves `-32601` for a wrong method and
`-32000` for a backend failure — [`mcp_servers/reference_server.py:112`](../../mcp_servers/reference_server.py).

⚖️ **Honest scope.** The MCP-QoS artifact speaks a *simplified* JSON-RPC-over-HTTP dialect: a
single `POST /mcp` endpoint, one JSON-RPC object per request, **stateless** (no `Mcp-Session-Id`
required), plus one non-standard header, `X-Agent-Tier`, carrying the caller's priority class.
The full protocol (§1.4–1.5) is richer. This simplification is deliberate — it isolates the
*resource-contention* phenomenon under study from the incidental complexity of session
management and streaming, and it lets a multi-process load generator issue perfectly
reproducible calls. The classifier that reads `method` + `X-Agent-Tier` is
[`dataplane/classifier.py:76`](../../dataplane/classifier.py).

## 1.4 The four capability families

An MCP server advertises capabilities during initialization; the interesting ones are:

| Family | Who offers it | What it is | The relevant method(s) |
|---|---|---|---|
| **Tools** | server | model-invokable *actions* (may have side effects) | `tools/list`, `tools/call` |
| **Resources** | server | readable *context* addressed by URI (files, rows) | `resources/list`, `resources/read` |
| **Prompts** | server | reusable prompt templates the user can select | `prompts/list`, `prompts/get` |
| **Sampling** | *client* | server asks the host's model to complete text | `sampling/createMessage` |
| **Roots / Elicitation** | *client* | filesystem roots; ask the user for input | `roots/list`, `elicitation/create` |

The distinction the QoS layer cares about is **effect**: a *tool* may mutate state (a
`write_record` INSERT) or merely read it (`db_query_simple`). Reads are *idempotent* and can be
safely de-duplicated; writes cannot. MCP itself hints at this via optional tool *annotations*
(`readOnlyHint`, `destructiveHint`, `idempotentHint`). MCP-QoS classifies every call into
`READ`, `WRITE`, or `EXTERNAL` for exactly this reason, and assigns a **dedup key** (a SHA-1 of
`tool + normalized args`) only to READs — [`dataplane/classifier.py:89`](../../dataplane/classifier.py).
The effect table is at [`dataplane/classifier.py:19`](../../dataplane/classifier.py).

**`tools/call` is the hot path.** Of all the methods, `tools/call` is the one issued at high
rate under load, the one that reaches through to the bounded backend, and therefore the one
whose latency the SLOs are written against. Every other method (`initialize`, `tools/list`) is
rare and cheap. The rest of this book is essentially about scheduling `tools/call`.

## 1.5 Transport and lifecycle

**Transports.** MCP is transport-agnostic; two are standard:

- **stdio** — the server is a local subprocess; JSON-RPC messages are newline-delimited on its
  stdin/stdout. Zero network setup; used by most desktop integrations. The project's E11 bridge
  ([`backends/mcp_bridge/server.py`](../../backends/mcp_bridge/server.py)) speaks stdio to the
  *official* off-the-shelf filesystem and postgres MCP servers and multiplexes them to HTTP.
- **HTTP** — for remote servers. The spec has evolved: the 2024-11-05 revision used HTTP+SSE
  (a POST channel plus a long-lived Server-Sent-Events stream); the **2025-03-26** revision
  replaced it with **Streamable HTTP** (a single endpoint that may upgrade to SSE only when the
  server needs to stream). MCP-QoS uses plain HTTP POST — it needs request/response latency, not
  streaming.

**Lifecycle.** Every session is a small state machine:

```
  client                                   server
    │  initialize {protocolVersion, capabilities, clientInfo}
    ├───────────────────────────────────────▶
    │            {protocolVersion, capabilities, serverInfo}
    ◀───────────────────────────────────────┤   ← capability negotiation
    │  notifications/initialized (no id)
    ├───────────────────────────────────────▶
    │                                            ┌──────────────────────────┐
    │  tools/list · tools/call · resources/read  │   OPERATION (steady state │
    ├◀─────────────────────────────────────────▶│   — the hot path)         │
    │                                            └──────────────────────────┘
    │  (transport close)                         SHUTDOWN
    └───────────────────────────────────────▶
```

The `initialize` handshake negotiates a common protocol version and exchanges capability sets,
so a client never calls a method the server did not advertise. After the `initialized`
notification the session is in **operation** — this is where all the load lives — until the
transport closes.

⚖️ **Honest scope.** Because the artifact is stateless per §1.3, it collapses this lifecycle:
each `POST /mcp` is self-contained, so there is no per-session handshake to schedule. That is
faithful for studying *steady-state operation under load* (the regime SLOs live in) and
explicitly out of scope for connection-setup cost, which is negligible here.

## 1.6 Where MCP-QoS sits

Put the pieces together and the deployment MCP-QoS targets is **many agents, few servers, and
a handful of bounded backends they all share**:

```
   interactive ─┐                                             ┌── Postgres (pool = c)  ← scarce
   batch ───────┼─ MCP tools/call ─▶  [ MCP-QoS PROXY ]  ──▶ MCP server ──┼── External API (rate-limited)
   background ──┘   (+ X-Agent-Tier)   classify→WFQ→admit                  └── Filesystem
```

The proxy is a **transparent MCP intermediary**: to the clients it looks like the server; to
the server it looks like a client. It occupies the one place where *all* traffic converges and
where the payload is still readable — before the request disappears into the backend's internal
queue. That vantage point is the whole reason a *payload-semantic* proxy can do what a
byte-level one cannot (Chapter 3):

1. It reads `method` and `X-Agent-Tier`, so it knows an interactive `file_read` from a
   background `slow_api` — **classification** (Chapter 6).
2. It reorders calls by tier before they reach the backend — **weighted fair queuing**.
3. It caps how many calls it lets into each backend at once — **admission control** — keeping
   the queue *in the proxy, where it can still be reordered*, instead of inside the backend
   where it cannot.

Everything downstream of the proxy — the MCP server, the pool, the API — is unmodified. That is
the design constraint that makes the approach deployable: **MCP-QoS is a drop-in intermediary,
not a rewrite of anyone's server or database.**

## 1.7 The reference server and its tools

To study contention reproducibly, the project ships a stateless reference MCP server
([`mcp_servers/reference_server.py`](../../mcp_servers/reference_server.py)) whose five tools
each map to a distinct backend behaviour. Memorize this table — it recurs throughout:

| Tool | Effect | Backend | What it does | Nominal service |
|---|---|---|---|---|
| `file_read` | READ | fs | fast local work, no shared backend | ~5 ms |
| `db_query_simple` | READ | postgres | point/index lookup | ~30 ms |
| `db_query_complex` | READ | postgres | aggregation over ~50k rows | ~150 ms |
| `write_record` | WRITE | postgres | an INSERT (effectful) | ~40 ms |
| `slow_api` | EXTERNAL | external_api | rate-limited HTTP call | ~500 ms |

The contention is *real*, not simulated with sleeps: the DB tools acquire a connection from a
**bounded `asyncpg` pool** (`min==max==PG_POOL_MAX`), and past the pool size they block waiting
for a connection — genuine queueing inside the backend
([`mcp_servers/reference_server.py:156`](../../mcp_servers/reference_server.py)). If no database
is configured the tools fall back to simulated latency so the stack still boots — but *measured*
experiments always use the real Postgres, because the phenomenon under study is precisely that
backend-internal queue. `DB_COMPLEX_FACTOR` is a knob that scales the heavy query's CPU work so
a fast machine can't trivially outrun the pool ([`reference_server.py:27`](../../mcp_servers/reference_server.py)).

E11 goes further and puts MCP-QoS in front of the **official** `@modelcontextprotocol`
filesystem and postgres servers, proving the approach is not tied to the synthetic tools — the
classifier already knows their real tool names (`read_file`, `query`, …) at
[`dataplane/classifier.py:26`](../../dataplane/classifier.py).

---

## Key takeaways

- MCP turns the `M×N` model-to-tool integration problem into `M+N` via one JSON-RPC 2.0
  protocol with three participant roles (host / client / server) and four capability families
  (tools, resources, prompts, plus client-offered sampling/roots/elicitation).
- **`tools/call` is the hot path** — high-rate, backend-reaching, SLO-bearing. The whole system
  is about scheduling it.
- The **scarce resource is the bounded backend** behind the server (a connection pool, a rate
  limit), not the server or the model.
- MCP-QoS is a **transparent, payload-semantic intermediary** at the one point where all
  traffic converges and the payload is still readable — enabling classify → schedule → admit.
- The artifact simplifies the protocol (stateless HTTP POST, an `X-Agent-Tier` header) *on
  purpose*, to isolate steady-state contention; the simplification is faithful for the regime
  SLOs live in.

## Design decisions

| Decision | Why | Alternative rejected |
|---|---|---|
| Intercept at the MCP wire, not the DB | It is the only spot with payload semantics *and* all traffic | A DB-side pooler (PgBouncer) is opaque to tier/effect |
| Stateless HTTP POST dialect | Reproducibility; isolates contention from session mgmt | Full Streamable-HTTP session lifecycle (incidental complexity) |
| `X-Agent-Tier` header for priority | Out-of-band, trivial for any client to set | Infer tier from behaviour (deferred to CN4, Ch. 6) |
| Dedup key on READs only | Reads are idempotent; writes are not | Dedup everything (would drop legitimate writes) |

## References

- Anthropic, *Introducing the Model Context Protocol* (2024); *MCP Specification*, revisions
  2024-11-05, **2025-03-26** (Streamable HTTP), 2025-06-18.
- *JSON-RPC 2.0 Specification*, jsonrpc.org.
- Project docs: [`docs/01-overview.md`](../../docs/01-overview.md),
  [`docs/04-data-plane.md`](../../docs/04-data-plane.md).

## Links to the implementation

- Reference MCP server & tool table — [`mcp_servers/reference_server.py`](../../mcp_servers/reference_server.py)
- Payload-semantic classifier — [`dataplane/classifier.py`](../../dataplane/classifier.py)
- Off-the-shelf server bridge (E11) — [`backends/mcp_bridge/server.py`](../../backends/mcp_bridge/server.py)

---

*Next: Chapter 2 — the problem. How a shared bounded backend turns rising load into a latency
cliff, and the exact point (`N*`) where it happens.*
