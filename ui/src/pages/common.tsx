import { Radio, Server, Users } from 'lucide-react'
import { BrandLogo, Empty } from '../components/ui'

/** Shown instead of charts while no call has passed the gateway. */
export function NoTraffic({ compact }: { compact?: boolean }) {
  const url = `${window.location.origin}/mcp`
  return (
    <Empty icon={<Radio size={18} />} title="Waiting for MCP traffic"
           command={compact ? undefined : `claude mcp add --transport http mcp-qos ${url} --header "X-Agent-Tier: interactive"`}>
      {!compact && (
        <div className="flow-diagram" aria-hidden>
          <span className="flow-node"><Users size={13} />Agents</span>
          <span className="flow-arrow">-&gt;</span>
          <span className="flow-node"><BrandLogo size={15} />MCP-QoS Gateway</span>
          <span className="flow-arrow">-&gt;</span>
          <span className="flow-node"><Server size={13} />Upstreams</span>
        </div>
      )}
      Nothing has called a tool through this gateway {compact ? 'yet.' : 'since this page opened. Point an MCP client at the gateway and charts fill in automatically.'}
    </Empty>
  )
}

export const EVENT_LABEL: Record<string, string> = {
  upstream_connect: 'Server connected', rescan: 'Rescan', gateway_restore: 'Servers restored',
  assignment_set: 'Tier assignment changed', assignment_config: 'Assignment policy changed',
  assignment_block: 'Call refused by assignment', tools_list: 'Tool list scanned', config: 'Configuration changed',
  policy_upstream: 'Upstream policy updated', policy_tool: 'Tool policy updated',
  upstream_auth_updated: 'Upstream auth updated', upstream_oauth_authorized: 'Upstream OAuth authorized',
  agent_registered: 'Agent identity updated', agent_token_minted: 'Agent token minted',
  agent_token_revoked: 'Agent token revoked', agent_auth_config: 'Agent auth updated',
}

export function describeEvent(e: Record<string, unknown>): string {
  switch (e.event) {
    case 'upstream_connect': return `${e.server} · ${e.status}${e.n_tools !== undefined ? ` · ${e.n_tools} tools` : ''}`
    case 'assignment_set': return `${e.agent} → ${e.tool}: ${e.tier ?? 'cleared'}`
    case 'assignment_config': return `enforce ${e.enforce ? 'on' : 'off'}`
    case 'assignment_block': return `${e.agent} → ${e.tool}`
    case 'gateway_restore': return `${e.restored} server(s)`
    case 'config': {
      const parts: string[] = []
      if (e.caps) parts.push('caps ' + Object.entries(e.caps as Record<string, number>).map(([b, n]) => `${b}=${n}`).join(', '))
      if (e.weights) parts.push('weights ' + Object.entries(e.weights as Record<string, number>).map(([t, w]) => `${t}=${w}`).join(', '))
      if (e.qos_enabled !== undefined) parts.push(`QoS ${e.qos_enabled ? 'on' : 'off'}`)
      const count = Number(e.repeat_count ?? 1)
      return parts.join(' · ') + (count > 1 ? ` (×${count})` : '')
    }
    case 'policy_upstream': return `${e.upstream}`
    case 'policy_tool': return `${e.tool}`
    case 'upstream_auth_updated': return `${e.server} · ${e.auth_type}`
    case 'tools_list': return `${e.n_tools} tools · ${e.findings} findings${e.withheld ? ` · ${e.withheld} withheld` : ''}`
    case 'rescan': return `${e.server} · ${String(e.change).replace('_', ' ')}`
    default: return Object.entries(e).filter(([k]) => !['ts', 'event'].includes(k)).slice(0, 3).map(([k, v]) => `${k}=${typeof v === 'object' ? JSON.stringify(v) : v}`).join(' · ')
  }
}
