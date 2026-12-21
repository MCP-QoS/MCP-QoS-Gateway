import { Radio } from 'lucide-react'
import { Empty } from '../components/ui'

/** Shown instead of charts while no call has passed the gateway. */
export function NoTraffic({ compact }: { compact?: boolean }) {
  const url = `${window.location.origin}/mcp`
  return (
    <Empty icon={<Radio size={18} />} title="Waiting for MCP traffic"
           command={compact ? undefined : `claude mcp add --transport http mcp-qos ${url} --header "X-Agent-Tier: interactive"`}>
      Nothing has called a tool through this gateway {compact ? 'yet.' : 'since this page opened. Point an MCP client at the gateway and the charts start filling in.'}
    </Empty>
  )
}

export const EVENT_LABEL: Record<string, string> = {
  upstream_connect: 'Server connected', rescan: 'Rescan', gateway_restore: 'Servers restored',
  assignment_set: 'Tier assignment changed', assignment_config: 'Assignment policy changed',
  assignment_block: 'Call refused by assignment', tools_list: 'Tool list scanned', config: 'Configuration changed',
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
      return parts.join(' · ')
    }
    case 'tools_list': return `${e.n_tools} tools · ${e.findings} findings${e.withheld ? ` · ${e.withheld} withheld` : ''}`
    case 'rescan': return `${e.server} · ${String(e.change).replace('_', ' ')}`
    default: return Object.entries(e).filter(([k]) => !['ts', 'event'].includes(k)).slice(0, 3).map(([k, v]) => `${k}=${typeof v === 'object' ? JSON.stringify(v) : v}`).join(' · ')
  }
}
