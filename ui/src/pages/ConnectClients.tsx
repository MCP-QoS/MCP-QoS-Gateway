import { useMemo, useState } from 'react'
import { Check, CheckCircle2, Globe, KeyRound, Laptop, PlugZap, Radio, ShieldCheck, Terminal } from 'lucide-react'
import { api, TIERS, Tier } from '../lib/api'
import { usePoll } from '../lib/poll'
import { ago, num } from '../lib/format'
import { ClientBrand, ClientBrandIcon } from '../components/BrandIcons'
import { Banner, Card, CopyCommand, Empty, ErrorNote, LoadingRows, Pill, Segmented, Stat, TierLabel, toast } from '../components/ui'

type ClientId = ClientBrand

const CLIENTS: { id: ClientId; label: string; scope: string; remoteWarning?: boolean }[] = [
  { id: 'claude-code', label: 'Claude Code', scope: 'CLI · Streamable HTTP' },
  { id: 'claude-desktop', label: 'Claude Desktop', scope: 'Desktop · mcp-remote stdio' },
  { id: 'cursor', label: 'Cursor', scope: 'IDE · .cursor/mcp.json' },
  { id: 'codex', label: 'Codex / ChatGPT', scope: 'CLI & App · config.toml' },
  { id: 'openai-responses', label: 'OpenAI Responses', scope: 'Cloud API · mcp tool', remoteWarning: true },
  { id: 'anthropic-messages', label: 'Anthropic API', scope: 'Cloud API · MCP connector', remoteWarning: true },
  { id: 'custom-sdk', label: 'Custom MCP SDK', scope: 'Python / TS Streamable HTTP' },
]

function buildSnippet(client: ClientId, url: string, tier: Tier, agentName: string, needsMcpToken: boolean, needsAgentAuth: boolean): { title: string; subtitle: string; code: string; steps: string[] } {
  const tokenVal = needsMcpToken ? '<MCPQOS_MCP_TOKEN>' : '<AGENT_TOKEN>'
  const needAuthHeader = needsMcpToken || needsAgentAuth
  const headersObj: Record<string, string> = {
    'X-Agent-Tier': tier,
    'X-Agent-Name': agentName || 'my-agent',
  }
  if (needsAgentAuth) headersObj['X-Agent-Token'] = '<AGENT_TOKEN>'
  if (needsMcpToken) headersObj['Authorization'] = `Bearer ${tokenVal}`

  switch (client) {
    case 'claude-code':
      return {
        title: 'Claude Code CLI command',
        subtitle: 'Registers MCP-QoS as a Streamable-HTTP MCP server in your project or user config.',
        code: `claude mcp add --transport http mcp-qos ${url} \\\n  --header "X-Agent-Tier: ${tier}" \\\n  --header "X-Agent-Name: ${agentName || 'claude-code'}"${needsMcpToken ? ` \\\n  --header "Authorization: Bearer <MCPQOS_MCP_TOKEN>"` : ''}${needsAgentAuth ? ` \\\n  --header "X-Agent-Token: <AGENT_TOKEN>"` : ''}`,
        steps: [
          'Run the command above in your terminal.',
          'Launch Claude Code and run /mcp to confirm mcp-qos initialized cleanly.',
          'Watch Live Handshake Verification below update after the first request.',
        ],
      }
    case 'claude-desktop':
      return {
        title: 'claude_desktop_config.json',
        subtitle: 'Claude Desktop connects through a local stdio adapter (mcp-remote) to this HTTP gateway.',
        code: JSON.stringify({
          mcpServers: {
            'mcp-qos': {
              command: 'npx',
              args: [
                '-y', 'mcp-remote', url,
                '--header', `X-Agent-Tier:${tier}`,
                '--header', `X-Agent-Name:${agentName || 'claude-desktop'}`,
                ...(needsMcpToken ? ['--header', 'Authorization:Bearer <MCPQOS_MCP_TOKEN>'] : []),
                ...(needsAgentAuth ? ['--header', 'X-Agent-Token:<AGENT_TOKEN>'] : []),
              ],
            },
          },
        }, null, 2),
        steps: [
          'Open Claude Desktop Settings → Developer → Edit Config.',
          'Merge mcpServers.mcp-qos into claude_desktop_config.json.',
          'Restart Claude Desktop to complete the MCP initialize handshake.',
        ],
      }
    case 'cursor':
      return {
        title: '.cursor/mcp.json',
        subtitle: 'Works in workspace .cursor/mcp.json or global ~/.cursor/mcp.json.',
        code: JSON.stringify({
          mcpServers: {
            'mcp-qos': {
              url,
              headers: headersObj,
            },
          },
        }, null, 2),
        steps: [
          'Save this entry in .cursor/mcp.json.',
          'Enable mcp-qos under Cursor Settings → Tools & MCP.',
          'Cursor fetches tools/list and appears in the live handshake table below.',
        ],
      }
    case 'codex':
      return {
        title: '~/.codex/config.toml',
        subtitle: 'Shared Streamable HTTP MCP configuration for Codex CLI and ChatGPT Desktop.',
        code: `[mcp_servers.mcp_qos]\nurl = "${url}"\n\n[mcp_servers.mcp_qos.http_headers]\n"X-Agent-Tier" = "${tier}"\n"X-Agent-Name" = "${agentName || 'codex'}"${needsAgentAuth ? `\n"X-Agent-Token" = "<AGENT_TOKEN>"` : ''}${needAuthHeader && needsMcpToken ? `\nbearer_token_env_var = "MCPQOS_MCP_TOKEN"` : ''}`,
        steps: [
          'Append this block to ~/.codex/config.toml.',
          needsMcpToken ? 'Export MCPQOS_MCP_TOKEN in your shell before starting codex.' : 'Start codex and verify mcp_qos tools appear.',
          'Calls from Codex obey your assigned tier and admission caps.',
        ],
      }
    case 'openai-responses':
      return {
        title: 'OpenAI Responses API (mcp tool)',
        subtitle: 'Expose MCP-QoS via HTTPS or a Secure MCP Tunnel so OpenAI servers can reach it.',
        code: JSON.stringify({
          model: 'gpt-4.1',
          tools: [{
            type: 'mcp',
            server_label: 'mcp-qos',
            server_url: url.replace(/^http:\/\/(localhost|127\.0\.0\.1)(:\d+)?/, 'https://your-gateway-host.example.com'),
            require_approval: 'never',
            headers: headersObj,
          }],
          input: 'List and inspect available MCP tools through the gateway.',
        }, null, 2),
        steps: [
          'Replace the placeholder URL with your public HTTPS URL or Secure MCP Tunnel.',
          'Enable MCPQOS_MCP_TOKEN or per-agent tokens whenever exposing /mcp beyond localhost.',
          'Inspect Live Traces after your first API turn for queue wait and backend timing.',
        ],
      }
    case 'anthropic-messages':
      return {
        title: 'Anthropic Messages API (beta MCP connector)',
        subtitle: 'Remote server connector requires a publicly reachable HTTPS endpoint.',
        code: JSON.stringify({
          model: 'claude-sonnet-4-5',
          max_tokens: 1024,
          mcp_servers: [{
            type: 'url',
            name: 'mcp-qos',
            url: url.replace(/^http:\/\/(localhost|127\.0\.0\.1)(:\d+)?/, 'https://your-gateway-host.example.com'),
            authorization_token: needAuthHeader ? '<TOKEN>' : undefined,
          }],
          betas: ['mcp-client-2025-11-20'],
        }, null, 2),
        steps: [
          'Expose this gateway over HTTPS with MCPQOS_MCP_TOKEN or agent tokens enabled.',
          'Include the beta header anthropic-beta: mcp-client-2025-11-20.',
          'Verified calls appear in Connected Clients and Live Traces.',
        ],
      }
    case 'custom-sdk':
      return {
        title: 'Python Streamable HTTP client (httpx)',
        subtitle: 'Works with any custom agent loop or MCP SDK supporting HTTP headers.',
        code: `import httpx\n\nr = httpx.post(\n    "${url}",\n    headers=${JSON.stringify(headersObj, null, 4)},\n    json={\n        "jsonrpc": "2.0",\n        "id": 1,\n        "method": "initialize",\n        "params": {\n            "protocolVersion": "2024-11-05",\n            "capabilities": {},\n            "clientInfo": {"name": "${agentName || 'custom-agent'}", "version": "1.0.0"},\n        },\n    },\n)\nprint(r.json())`,
        steps: [
          'Send initialize once to obtain mcp-session-id, then invoke tools/list and tools/call.',
          'Or use stateless 2026-07-28 headers (MCP-Protocol-Version, Mcp-Method, Mcp-Name).',
          'Mint agent tokens on Agents & Tiers to enforce verified caller identity.',
        ],
      }
  }
}

export function ConnectClients() {
  const ob = usePoll(() => api.onboarding(), [], { intervalMs: 3000 })
  const [selected, setSelected] = useState<ClientId>('claude-code')
  const [tier, setTier] = useState<Tier>('interactive')
  const [agentName, setAgentName] = useState('claude-code')
  const [copied, setCopied] = useState(false)

  const info = ob.data
  const mcpUrl = info?.mcp_url ?? `${window.location.origin}/mcp`
  const isLocal = /^https?:\/\/(localhost|127\.0\.0\.1|\[::1\])(:\d+)?/.test(mcpUrl)
  const meta = CLIENTS.find(c => c.id === selected) ?? CLIENTS[0]
  const snippet = useMemo(
    () => buildSnippet(selected, mcpUrl, tier, agentName.trim(), !!info?.mcp_token_required, !!info?.agent_auth_enabled),
    [selected, mcpUrl, tier, agentName, info?.mcp_token_required, info?.agent_auth_enabled],
  )

  const copySnippet = () => {
    navigator.clipboard?.writeText(snippet.code).then(() => {
      setCopied(true)
      toast('Configuration snippet copied')
      setTimeout(() => setCopied(false), 1400)
    })
  }

  return (
    <>
      <div className="page-head">
        <p>Connect Claude Code, Claude Desktop, Cursor, Codex, cloud LLM connectors, or custom MCP agents to one QoS-scheduled endpoint.</p>
        {info && (
          <div className="row">
            <Pill tone={info.mcp_token_required ? 'ok' : 'outline'}>
              <KeyRound size={11} />{info.mcp_token_required ? '/mcp token required' : 'open /mcp endpoint'}
            </Pill>
            <Pill tone={info.agent_auth_enabled ? 'ok' : 'warn'}>
              <ShieldCheck size={11} />{info.agent_auth_enabled ? 'Agent auth enforced' : 'Self-reported agents'}
            </Pill>
          </div>
        )}
      </div>

      <div className="grid stats">
        <Stat label="Gateway endpoint" icon={<PlugZap size={13} />} value="POST /mcp" isText foot={<span className="mono">{mcpUrl}</span>} />
        <Stat label="Clients seen" icon={<Laptop size={13} />} value={info ? num(info.sessions.length, 0) : '—'}
              foot={info?.sessions[0] ? `latest ${info.sessions[0].client} · ${ago(info.sessions[0].last_seen)}` : 'waiting for first handshake'} />
        <Stat label="Verified agents" icon={<ShieldCheck size={13} />} value={info ? num(info.registered_agents.length, 0) : '—'}
              foot={info?.require_agent_auth ? 'strict agent token mode' : 'verified + open callers'} />
        <Stat label="Protocol scope" icon={<Radio size={13} />} value="Tools + Tasks" isText
              foot={info ? `MCP ${[...info.protocol_versions.modern, ...info.protocol_versions.legacy].slice(0, 3).join(', ')}` : 'loading'} />
      </div>

      <Card title="1. Choose your integration" sub="Select an AI host or SDK to generate its MCP-QoS client configuration.">
        <div className="stack" style={{ gap: 14 }}>
          <div className="client-grid" role="group" aria-label="Supported MCP clients">
            {CLIENTS.map(c => (
              <button key={c.id} type="button" className="client-card" aria-pressed={selected === c.id}
                      onClick={() => {
                        setSelected(c.id)
                        setAgentName(c.id === 'custom-sdk' ? 'custom-agent' : c.id)
                      }}>
                <span className="client-card-icon"><ClientBrandIcon brand={c.id} size={16} /></span>
                <span className="client-card-meta">
                  <strong>{c.label}</strong>
                  <span>{c.scope}</span>
                </span>
              </button>
            ))}
          </div>

          <div className="grid two">
            <label className="field">
              <span>Agent label (<code>X-Agent-Name</code>)</span>
              <input id="connect-agent-name" name="agentName" className="input mono" value={agentName} onChange={e => setAgentName(e.target.value)} placeholder="claude-code" />
              <span className="hint">Must match the token identity when verified agent auth is active.</span>
            </label>
            <div className="field">
              <span>Default request tier (<code>X-Agent-Tier</code>)</span>
              <Segmented label="Tier" value={tier} onChange={setTier} options={TIERS.map(t => ({ value: t, label: <TierLabel tier={t} /> }))} />
              <span className="hint">Operator bindings on Agents &amp; Tiers override client headers.</span>
            </div>
          </div>

          {meta.remoteWarning && isLocal && (
            <Banner tone="warn">
              <Globe size={14} />
              <span><b>Localhost URL detected:</b> Cloud APIs cannot reach <code>{mcpUrl}</code> directly. Expose this gateway over HTTPS or a Secure MCP Tunnel with token authentication enabled before calling from cloud hosts.</span>
            </Banner>
          )}
        </div>
      </Card>

      <div className="grid two-wide">
        <Card title={<span className="row"><ClientBrandIcon brand={selected} size={15} /><span>{snippet.title}</span></span>} sub={snippet.subtitle}
              actions={<button type="button" className="btn sm" onClick={copySnippet}>{copied ? <CheckCircle2 size={13} /> : <Terminal size={13} />}{copied ? 'Copied' : 'Copy snippet'}</button>}>
          <div className="stack" style={{ gap: 12 }}>
            <pre className="code-block">{snippet.code}</pre>
            <div className="stack" style={{ gap: 4 }}>
              <div className="nav-label" style={{ padding: 0 }}>Endpoint URL</div>
              <CopyCommand text={mcpUrl} />
            </div>
          </div>
        </Card>

        <Card title="2. Setup steps &amp; protocol capabilities" sub="Tool-serving QoS gateway scope (resources &amp; prompts planned for P2).">
          <div className="stack" style={{ gap: 14 }}>
            <ol className="steps-list">
              {snippet.steps.map((s, idx) => <li key={idx}>{s}</li>)}
            </ol>
            <div className="stack" style={{ gap: 6, paddingTop: 10, borderTop: '1px solid var(--border)' }}>
              <div className="nav-label" style={{ padding: 0 }}>Supported MCP capabilities</div>
              {info ? Object.entries(info.capabilities_matrix).map(([cap, st]) => (
                <div key={cap} className="row between" style={{ fontSize: 12 }}>
                  <span className="mono">{cap}</span>
                  <span className="row">
                    <span className="dim">{st.note}</span>
                    <Pill tone={st.supported ? 'ok' : 'outline'}>{st.supported ? 'supported' : 'P2 planned'}</Pill>
                  </span>
                </div>
              )) : <LoadingRows rows={3} />}
            </div>
          </div>
        </Card>
      </div>

      <Card flush title="3. Live handshake verification" sub="Updates automatically when a client sends MCP initialize or stateless 2026-07-28 requests.">
        {ob.error ? <div className="card-body"><ErrorNote error={ob.error} onRetry={ob.refresh} /></div>
          : !info ? <div className="card-body"><LoadingRows rows={3} /></div>
          : info.sessions.length === 0 ? (
            <Empty icon={<PlugZap size={18} />} title="Waiting for first client handshake">
              Copy one of the configurations above and connect a client. Its identity status and last-seen time appear here automatically.
            </Empty>
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead><tr><th>Client</th><th>Identity</th><th>Protocol</th><th>Tier</th><th>Last seen</th><th className="num">Handshakes</th></tr></thead>
                <tbody>{info.sessions.map((s, i) => (
                  <tr key={`${s.client}-${s.version}-${i}`}>
                    <td><span style={{ fontWeight: 500 }}>{s.client}</span> {s.version && <span className="mono dim">{s.version}</span>}</td>
                    <td>{s.verified ? <Pill tone="ok"><Check size={10} />Verified</Pill> : <Pill tone="outline">Self-reported</Pill>}</td>
                    <td className="mono dim">{s.protocol_version ?? 'legacy'}</td>
                    <td><TierLabel tier={s.tier ?? 'interactive'} /></td>
                    <td className="dim">{ago(s.last_seen)}</td>
                    <td className="num">{num(s.count ?? 1, 0)}</td>
                  </tr>
                ))}</tbody>
              </table>
            </div>
          )}
      </Card>
    </>
  )
}
