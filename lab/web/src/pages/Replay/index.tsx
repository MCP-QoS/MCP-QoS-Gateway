import React, { useState, useEffect, useRef, useCallback } from 'react';
import { Play, Pause, SkipBack, SkipForward, FastForward, RotateCcw } from 'lucide-react';
import { Tier } from '../../types';

// ── Types ────────────────────────────────────────────────────────────────────

interface ReplayPacket {
  id: number;
  tier: Tier;
  tool: string;
  total_ms: number;
  queue_ms: number;
  ok: boolean;
  ts: number; // relative ms from trace start
}

// ── Palette ──────────────────────────────────────────────────────────────────

const TIER_COLOR: Record<Tier, string> = {
  interactive: 'var(--interactive)',
  batch:       'var(--batch)',
  background:  'var(--background-tier)',
};

const TOOLS = ['query_db', 'read_file', 'web_search', 'write_file', 'fetch_api', 'list_dir'];

// ── Synthetic trace generator ─────────────────────────────────────────────────

function generateTrace(scenario: 'baseline' | 'qos' | 'overload'): ReplayPacket[] {
  const packets: ReplayPacket[] = [];
  const duration = 30000; // 30 s of trace
  const tierMix: [Tier, number][] = [['interactive', 0.5], ['batch', 0.3], ['background', 0.2]];
  const rps = scenario === 'overload' ? 25 : scenario === 'qos' ? 12 : 15;
  let id = 0;

  for (let t = 0; t < duration; t += 1000 / rps) {
    const rand = Math.random();
    let cumul = 0;
    let tier: Tier = 'interactive';
    for (const [tname, frac] of tierMix) {
      cumul += frac;
      if (rand < cumul) { tier = tname; break; }
    }

    const baseLatency = tier === 'interactive' ? 40 : tier === 'batch' ? 120 : 200;
    const overloadFactor = scenario === 'overload' && t > 10000 ? 8 : 1;
    const qosFactor = scenario === 'qos' ? 0.6 : 1;
    const noise = 0.7 + Math.random() * 0.6;
    const total_ms = baseLatency * overloadFactor * qosFactor * noise;
    const queue_ms = scenario === 'overload' && t > 10000
      ? total_ms * 0.6
      : total_ms * 0.15;

    const sloLimit = tier === 'interactive' ? 150 : tier === 'batch' ? 500 : 9999;

    packets.push({
      id: id++,
      tier,
      tool: TOOLS[Math.floor(Math.random() * TOOLS.length)],
      total_ms,
      queue_ms,
      ok: total_ms < sloLimit * 1.5,
      ts: t,
    });
  }
  return packets;
}

// ── Pipeline stage layout ────────────────────────────────────────────────────

const STAGES = [
  { id: 'client',      label: 'Client',     x: 60,  color: 'var(--text-muted)' },
  { id: 'gateway',     label: 'Gateway',    x: 200, color: 'var(--controller)' },
  { id: 'classifier',  label: 'Classifier', x: 340, color: 'var(--batch)' },
  { id: 'wfq',         label: 'WFQ Queue',  x: 480, color: 'var(--warning)' },
  { id: 'admission',   label: 'Admission',  x: 620, color: 'var(--hot)' },
  { id: 'backend',     label: 'Backend',    x: 760, color: 'var(--interactive)' },
];

const CANVAS_H = 260;
const DOT_R = 5;
const TIER_Y: Record<Tier, number> = {
  interactive: 70,
  batch:       130,
  background:  190,
};

// ── Animated Dot on canvas ───────────────────────────────────────────────────

interface LiveDot {
  id: number;
  tier: Tier;
  ok: boolean;
  stageIdx: number;    // current stage (0–5)
  progress: number;    // 0–1 within current stage segment
  total_ms: number;
  queue_ms: number;
}

// ── Main component ───────────────────────────────────────────────────────────

export function Replay() {
  const [scenario, setScenario] = useState<'baseline' | 'qos' | 'overload'>('baseline');
  const [trace, setTrace] = useState<ReplayPacket[]>(() => generateTrace('baseline'));
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);
  const [playhead, setPlayhead] = useState(0); // ms into the 30s trace
  const [liveDots, setLiveDots] = useState<LiveDot[]>([]);
  const [completedCount, setCompletedCount] = useState({ total: 0, ok: 0, slo: 0 });

  const rafRef = useRef<number>(0);
  const lastTRef = useRef<number>(0);
  const emittedRef = useRef<Set<number>>(new Set());
  const dotsRef = useRef<LiveDot[]>([]);
  const completedRef = useRef({ total: 0, ok: 0, slo: 0 });

  const TRACE_DURATION = 30000; // ms

  const reset = useCallback(() => {
    cancelAnimationFrame(rafRef.current);
    setPlaying(false);
    setPlayhead(0);
    setLiveDots([]);
    dotsRef.current = [];
    emittedRef.current = new Set();
    completedRef.current = { total: 0, ok: 0, slo: 0 };
    setCompletedCount({ total: 0, ok: 0, slo: 0 });
  }, []);

  const loadScenario = useCallback((sc: 'baseline' | 'qos' | 'overload') => {
    setScenario(sc);
    setTrace(generateTrace(sc));
    reset();
  }, [reset]);

  // ── Animation loop ─────────────────────────────────────────────────────────
  useEffect(() => {
    if (!playing) return;
    lastTRef.current = performance.now();

    const tick = (now: number) => {
      const dt = (now - lastTRef.current) * speed;
      lastTRef.current = now;

      setPlayhead(prev => {
        const next = Math.min(prev + dt, TRACE_DURATION);

        // Emit packets that should have started by now
        trace.forEach(pkt => {
          if (!emittedRef.current.has(pkt.id) && pkt.ts <= next) {
            emittedRef.current.add(pkt.id);
            dotsRef.current = [...dotsRef.current, {
              id: pkt.id,
              tier: pkt.tier,
              ok: pkt.ok,
              stageIdx: 0,
              progress: 0,
              total_ms: pkt.total_ms,
              queue_ms: pkt.queue_ms,
            }];
          }
        });

        // Advance each dot
        const stageCount = STAGES.length;
        const newDots: LiveDot[] = [];
        let newOk = 0, newSlo = 0, newTotal = 0;

        dotsRef.current.forEach(dot => {
          // speed of traversal: cross all stages in total_ms * 0.01 ticks
          const advancePerMs = 1 / (dot.total_ms * 0.8 / stageCount);
          const newProg = dot.progress + dt * advancePerMs;

          if (newProg >= 1) {
            const nextStage = dot.stageIdx + 1;
            if (nextStage >= stageCount) {
              // Completed pipeline
              newTotal++;
              if (dot.ok) newOk++;
              const sloMs = dot.tier === 'interactive' ? 150 : dot.tier === 'batch' ? 500 : 9999;
              if (dot.total_ms <= sloMs) newSlo++;
              return; // drop dot
            }
            newDots.push({ ...dot, stageIdx: nextStage, progress: newProg - 1 });
          } else {
            newDots.push({ ...dot, progress: newProg });
          }
        });

        dotsRef.current = newDots;
        completedRef.current = {
          total: completedRef.current.total + newTotal,
          ok:    completedRef.current.ok    + newOk,
          slo:   completedRef.current.slo   + newSlo,
        };
        setLiveDots([...newDots]);
        setCompletedCount({ ...completedRef.current });

        if (next >= TRACE_DURATION) {
          setPlaying(false);
          return next;
        }
        return next;
      });

      if (playing) rafRef.current = requestAnimationFrame(tick);
    };

    rafRef.current = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(rafRef.current);
  }, [playing, speed, trace]);

  // ── Canvas render ──────────────────────────────────────────────────────────
  const canvasRef = useRef<SVGSVGElement>(null);

  const pct = playhead / TRACE_DURATION;

  // Compute x position of a dot
  const getDotX = (dot: LiveDot) => {
    const from = STAGES[dot.stageIdx].x;
    const to = STAGES[Math.min(dot.stageIdx + 1, STAGES.length - 1)].x;
    return from + (to - from) * dot.progress;
  };

  const sloFrac = completedCount.total > 0 ? completedCount.slo / completedCount.total : 1;

  return (
    <div className="h-full flex flex-col overflow-hidden" style={{ background: 'var(--bg)', color: 'var(--ink)', fontFamily: 'var(--font-sans)' }}>

      {/* ── Header ── */}
      <div className="flex items-center justify-between px-5 py-3 border-b shrink-0" style={{ borderColor: 'var(--line)', background: 'var(--panel)' }}>
        <div>
          <h1 className="text-sm font-bold tracking-tight">Packet Replay</h1>
          <p className="text-[10px]" style={{ color: 'var(--muted)' }}>
            Visualize request flows through the QoS pipeline frame-by-frame
          </p>
          <p className="text-[10px] font-semibold mt-0.5" style={{ color: '#fbbf24' }}>
            Synthetic traces: generated randomly in the browser, not recorded from a gateway.
          </p>
        </div>

        {/* Scenario selector */}
        <div className="flex gap-2 text-xs">
          {(['baseline', 'qos', 'overload'] as const).map(sc => (
            <button key={sc} onClick={() => loadScenario(sc)}
              className={`px-3 py-1.5 rounded-lg border font-semibold capitalize transition-all ${
                scenario === sc
                  ? sc === 'overload' ? 'bg-danger/20 border-danger/50 text-danger'
                  : sc === 'qos' ? 'bg-interactive/20 border-interactive/50 text-interactive'
                  : 'bg-background-tier/20 border-border-strong/50 text-text'
                  : 'bg-black/20 border-border text-muted hover:text-text'
              }`}>
              {sc === 'qos' ? 'With QoS' : sc}
            </button>
          ))}
        </div>
      </div>

      {/* ── KPI bar ── */}
      <div className="flex gap-6 px-6 py-2.5 border-b shrink-0" style={{ borderColor: 'var(--line)', background: 'var(--panel2)' }}>
        {[
          { label: 'Completed', value: completedCount.total, color: 'var(--ink)' },
          { label: 'Succeeded', value: completedCount.ok, color: 'var(--int)' },
          { label: 'SLO Met', value: `${(sloFrac * 100).toFixed(0)}%`, color: sloFrac > 0.95 ? 'var(--int)' : sloFrac > 0.8 ? 'var(--warn)' : 'var(--bad)' },
          { label: 'In-Flight', value: liveDots.length, color: 'var(--batch)' },
          { label: 'Scenario', value: scenario === 'qos' ? 'With QoS' : scenario, color: scenario === 'overload' ? 'var(--bad)' : scenario === 'qos' ? 'var(--int)' : 'var(--muted)' },
        ].map(kpi => (
          <div key={kpi.label} className="flex flex-col">
            <span className="text-[9px] uppercase tracking-wider font-semibold" style={{ color: 'var(--dim)' }}>{kpi.label}</span>
            <span className="text-base font-bold tabular-nums font-mono" style={{ color: kpi.color }}>{kpi.value}</span>
          </div>
        ))}
      </div>

      {/* ── Pipeline Canvas ── */}
      <div className="flex-1 flex flex-col p-6 gap-4 overflow-hidden">

        {/* Stage headers */}
        <div className="relative shrink-0" style={{ height: CANVAS_H + 60 }}>
          <svg ref={canvasRef} width="100%" height={CANVAS_H + 60} viewBox={`0 0 900 ${CANVAS_H + 40}`} preserveAspectRatio="xMidYMid meet">

            {/* Tier label rows */}
            {(['interactive', 'batch', 'background'] as Tier[]).map(tier => (
              <g key={tier}>
                <line x1={40} y1={TIER_Y[tier]} x2={860} y2={TIER_Y[tier]}
                  stroke={TIER_COLOR[tier]} strokeWidth={0.5} strokeDasharray="4 6" opacity={0.2} />
                <text x={8} y={TIER_Y[tier] + 4} fontSize={8} fill={TIER_COLOR[tier]} fontFamily="var(--font-mono)" fontWeight={700} textAnchor="start">
                  {tier.slice(0, 4).toUpperCase()}
                </text>
              </g>
            ))}

            {/* Stage columns */}
            {STAGES.map(stage => (
              <g key={stage.id}>
                <line x1={stage.x} y1={40} x2={stage.x} y2={CANVAS_H + 10}
                  stroke={stage.color} strokeWidth={1} opacity={0.25} />
                <rect x={stage.x - 36} y={2} width={72} height={22} rx={6}
                  fill={`${stage.color}18`} stroke={`${stage.color}50`} strokeWidth={1} />
                <text x={stage.x} y={16} fontSize={9} fill={stage.color} textAnchor="middle"
                  fontFamily="var(--font-mono)" fontWeight={700}>
                  {stage.label}
                </text>
              </g>
            ))}

            {/* Connection lines between stages */}
            {STAGES.slice(0, -1).map((stage, i) => (
              <line key={`conn-${i}`}
                x1={stage.x + 36} y1={CANVAS_H / 2 + 10}
                x2={STAGES[i + 1].x - 36} y2={CANVAS_H / 2 + 10}
                stroke="var(--line)" strokeWidth={1} opacity={0.3} />
            ))}

            {/* Live dots */}
            {liveDots.map(dot => (
              <g key={dot.id}>
                <circle
                  cx={getDotX(dot)}
                  cy={TIER_Y[dot.tier]}
                  r={DOT_R}
                  fill={dot.ok ? TIER_COLOR[dot.tier] : 'var(--danger)'}
                  style={{ filter: `drop-shadow(0 0 4px ${dot.ok ? TIER_COLOR[dot.tier] : 'var(--danger)'})` }}
                  opacity={0.9}
                />
              </g>
            ))}

          </svg>
        </div>

        {/* ── Timeline scrubber ── */}
        <div className="flex flex-col gap-2 shrink-0">
          <div className="flex items-center justify-between text-[10px] font-mono" style={{ color: 'var(--muted)' }}>
            <span>0s</span>
            <span className="font-semibold text-text">{(playhead / 1000).toFixed(1)}s / 30.0s</span>
            <span>30s</span>
          </div>
          <div className="relative h-2 rounded-full overflow-hidden cursor-pointer" style={{ background: 'var(--line)' }}
            onClick={e => {
              const rect = (e.target as HTMLElement).getBoundingClientRect();
              const frac = (e.clientX - rect.left) / rect.width;
              setPlayhead(frac * TRACE_DURATION);
            }}>
            <div className="h-full rounded-full transition-none" style={{ width: `${pct * 100}%`, background: 'var(--accent)' }} />
          </div>
        </div>

        {/* ── Transport controls ── */}
        <div className="flex items-center justify-center gap-4 shrink-0">
          <button onClick={reset} className="p-2 rounded-lg hover:bg-white/5 transition-all" style={{ color: 'var(--dim)' }}>
            <RotateCcw size={16} />
          </button>
          <button onClick={() => setPlayhead(p => Math.max(0, p - 2000))} className="p-2 rounded-lg hover:bg-white/5 transition-all" style={{ color: 'var(--dim)' }}>
            <SkipBack size={16} />
          </button>
          <button onClick={() => setPlaying(p => !p)}
            className="flex items-center justify-center w-10 h-10 rounded-full font-bold transition-all"
            style={{ background: 'var(--int)', color: '#000' }}>
            {playing ? <Pause size={18} /> : <Play size={18} />}
          </button>
          <button onClick={() => setPlayhead(p => Math.min(TRACE_DURATION, p + 2000))} className="p-2 rounded-lg hover:bg-white/5 transition-all" style={{ color: 'var(--dim)' }}>
            <SkipForward size={16} />
          </button>

          {/* Speed selector */}
          <div className="flex gap-1 ml-4 text-[10px]">
            {[0.5, 1, 2, 4].map(s => (
              <button key={s} onClick={() => setSpeed(s)}
                className={`px-2 py-1 rounded font-semibold font-mono transition-all ${
                  speed === s ? 'bg-controller/20 text-controller' : 'text-muted hover:text-text'
                }`}>
                {s}×
              </button>
            ))}
          </div>
        </div>

        {/* ── Legend ── */}
        <div className="flex items-center gap-6 justify-center text-[10px] shrink-0" style={{ color: 'var(--muted)' }}>
          {(['interactive', 'batch', 'background'] as Tier[]).map(tier => (
            <div key={tier} className="flex items-center gap-1.5">
              <div className="w-2.5 h-2.5 rounded-full" style={{ background: TIER_COLOR[tier], boxShadow: `0 0 6px ${TIER_COLOR[tier]}` }} />
              <span className="capitalize font-semibold">{tier}</span>
            </div>
          ))}
          <div className="flex items-center gap-1.5">
            <div className="w-2.5 h-2.5 rounded-full bg-danger" />
            <span>SLO Violation</span>
          </div>
        </div>
      </div>
    </div>
  );
}
