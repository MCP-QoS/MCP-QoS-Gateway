import { useEffect, useState } from 'react';
import { api, Upstream } from '../services/api';

export interface GatewayStatus {
  servers: Upstream[];
  ready: Upstream[];
  tools: number;
  sessions: number;
  online: boolean;
}

/** Poll the real gateway (registered upstreams + agent sessions) at 2.5 Hz. Shared by the
 *  Gateway page and the Digital Twin gateway node so they show the same live numbers. */
export function useGatewayStatus(): GatewayStatus {
  const [servers, setServers] = useState<Upstream[]>([]);
  const [sessions, setSessions] = useState(0);
  const [online, setOnline] = useState(true);

  useEffect(() => {
    let alive = true;
    const tick = async () => {
      try {
        const u = await api.gateway.upstreams();
        if (alive) { setServers(u.upstreams); setOnline(u.proxy_online !== false); }
      } catch { if (alive) setOnline(false); }
      try {
        const s = await api.gateway.sessions();
        if (alive) setSessions(s.n);
      } catch { /* ignore */ }
    };
    tick();
    const t = setInterval(tick, 2500);
    return () => { alive = false; clearInterval(t); };
  }, []);

  const ready = servers.filter(u => u.status === 'ready');
  return { servers, ready, tools: ready.reduce((n, u) => n + u.n_tools, 0), sessions, online };
}
