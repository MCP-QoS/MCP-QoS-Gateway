import { ReactNode, useEffect, useState, useSyncExternalStore } from 'react'
import { AlertTriangle, CheckCircle2, Copy, Info, RefreshCw, WifiOff, X, XCircle } from 'lucide-react'
import { isOfflineMessage } from '../lib/api'
import { ago } from '../lib/format'
import { useGateway } from '../lib/gateway'

export function BrandLogo({ size = 26 }: { size?: number }) {
  return (
    <>
      <img src="/ui/logo-black.png" alt="MCP-QoS" className="brand-logo logo-light" style={{ width: size, height: size }} />
      <img src="/ui/logo-white.png" alt="MCP-QoS" className="brand-logo logo-dark" style={{ width: size, height: size }} />
    </>
  )
}

export function Card(props: { title?: ReactNode; sub?: ReactNode; actions?: ReactNode; children: ReactNode; flush?: boolean; className?: string; style?: React.CSSProperties }) {
  return (
    <section className={`card ${props.className ?? ''}`} style={props.style}>
      {(props.title || props.actions) && (
        <header className="card-head">
          <div>
            {props.title && <h2 className="card-title">{props.title}</h2>}
            {props.sub && <div className="card-sub">{props.sub}</div>}
          </div>
          {props.actions && <div className="row">{props.actions}</div>}
        </header>
      )}
      <div className={`card-body ${props.flush ? 'flush' : ''}`}>{props.children}</div>
    </section>
  )
}

export function Stat(props: { label: ReactNode; value: ReactNode; unit?: string; foot?: ReactNode; spark?: ReactNode; tone?: 'ok' | 'warn' | 'err'; icon?: ReactNode; isText?: boolean }) {
  const color = props.tone ? `var(--${props.tone})` : undefined
  const autoText = props.isText ?? (typeof props.value === 'string' && /[a-zA-Z]/.test(props.value) && props.value !== '—')
  return (
    <div className="card stat">
      <div className="stat-label">{props.icon}{props.label}</div>
      <div className={`stat-value ${autoText ? 'is-text' : ''}`} style={{ color }}>{props.value}{props.unit && <small>{props.unit}</small>}</div>
      <div className="stat-foot">{props.foot}</div>
      {props.spark && <div className="stat-spark">{props.spark}</div>}
    </div>
  )
}

export function Pill(props: { tone?: 'ok' | 'warn' | 'err' | 'accent' | 'outline'; dot?: boolean; pulse?: boolean; children: ReactNode; title?: string }) {
  return (
    <span className={`pill ${props.tone ?? ''}`} title={props.title}>
      {props.dot && <span className={`dot ${props.pulse ? 'pulse' : ''}`} />}
      {props.children}
    </span>
  )
}

export function StalePill({ updatedMs }: { updatedMs?: number | null }) {
  if (!updatedMs) return <Pill tone="warn">cached</Pill>
  return <Pill tone="warn" title="Showing last received gateway snapshot">stale · {ago(updatedMs / 1000)}</Pill>
}

export function TierLabel({ tier }: { tier: string }) {
  return <span className={`tier tier-${tier}`}>{tier}</span>
}

export function StatusPill({ status }: { status: string }) {
  const tone = status === 'ready' ? 'ok' : status === 'quarantined' ? 'warn' : status === 'failed' ? 'err' : undefined
  return <Pill tone={tone} dot>{status}</Pill>
}

export function GradePill({ grade }: { grade: string | null }) {
  if (!grade) return <span className="dim">—</span>
  const tone = grade === 'A' || grade === 'B' ? 'ok' : grade === 'F' ? 'err' : 'warn'
  return <Pill tone={tone}>Grade {grade}</Pill>
}

export function Toggle(props: { checked: boolean; onChange: (v: boolean) => void; label: string; disabled?: boolean }) {
  return (
    <button type="button" role="switch" aria-checked={props.checked} aria-label={props.label}
            className="toggle" disabled={props.disabled} onClick={() => props.onChange(!props.checked)} />
  )
}

export function Segmented<T extends string | number>(props: { value: T; options: { value: T; label: ReactNode }[]; onChange: (v: T) => void; label: string }) {
  return (
    <div className="segmented" role="group" aria-label={props.label}>
      {props.options.map(o => (
        <button key={String(o.value)} type="button" aria-pressed={o.value === props.value} onClick={() => props.onChange(o.value)}>{o.label}</button>
      ))}
    </div>
  )
}

export function Tip(props: { text: ReactNode; children: ReactNode }) {
  return <span className="tip" tabIndex={0}>{props.children}<span className="tip-box" role="tooltip">{props.text}</span></span>
}

export function Gauge({ value, max }: { value: number; max: number }) {
  const f = max > 0 ? Math.min(1, value / max) : 0
  const tone = f >= 1 ? 'err' : f >= 0.8 ? 'warn' : ''
  return <div className={`gauge ${tone}`} role="meter" aria-valuenow={value} aria-valuemin={0} aria-valuemax={max}><span style={{ width: `${f * 100}%` }} /></div>
}

export function Empty(props: { icon: ReactNode; title: string; children?: ReactNode; command?: string; action?: ReactNode }) {
  return (
    <div className="empty">
      <div className="icon">{props.icon}</div>
      <h3>{props.title}</h3>
      {props.children && <p>{props.children}</p>}
      {props.command && <CopyCommand text={props.command} />}
      {props.action}
    </div>
  )
}

export function CopyCommand({ text }: { text: string }) {
  const [done, setDone] = useState(false)
  return (
    <span className="cmd">
      <span>{text}</span>
      <button type="button" className="btn ghost icon sm" aria-label="Copy command" title="Copy"
              onClick={() => navigator.clipboard?.writeText(text).then(() => { setDone(true); setTimeout(() => setDone(false), 1200) })}>
        {done ? <CheckCircle2 size={14} /> : <Copy size={14} />}
      </button>
    </span>
  )
}

/** Calm contextual notice when a view has no cached data because the gateway is offline. */
export function OfflineNotice({ title = 'Waiting for gateway connection', detail, onRetry }: { title?: string; detail?: string; onRetry?: () => void }) {
  const gw = useGateway()
  return (
    <Empty icon={<WifiOff size={18} />} title={title}
           action={<button type="button" className="btn sm" onClick={onRetry ?? gw.retry}><RefreshCw size={13} />Retry</button>}>
      {detail ?? 'Data on this view resumes automatically once the gateway responds.'}
    </Empty>
  )
}

export function ErrorNote({ error, onRetry }: { error: string; onRetry?: () => void }) {
  const gw = useGateway()
  if (!gw.online && isOfflineMessage(error)) {
    return <OfflineNotice onRetry={onRetry ?? gw.retry} />
  }
  return (
    <div className="banner err" role="alert">
      <XCircle size={16} />
      <div style={{ flex: 1 }}><b>Could not load data.</b> {error}</div>
      {onRetry && <button type="button" className="btn sm" onClick={onRetry}>Retry</button>}
    </div>
  )
}

export function Banner(props: { tone?: 'info' | 'warn' | 'err'; children: ReactNode }) {
  const Icon = props.tone === 'warn' ? AlertTriangle : props.tone === 'err' ? XCircle : Info
  return <div className={`banner ${props.tone ?? 'info'}`}><Icon size={16} /><div>{props.children}</div></div>
}

export function Skeleton({ h = 16, w = '100%' }: { h?: number; w?: number | string }) {
  return <div className="skeleton" style={{ height: h, width: w }} aria-hidden />
}

export function LoadingRows({ rows = 4 }: { rows?: number }) {
  return <div className="stack" aria-busy="true" aria-label="Loading">{Array.from({ length: rows }, (_, i) => <Skeleton key={i} h={18} />)}</div>
}

export function Modal(props: { title: string; onClose: () => void; children: ReactNode; footer?: ReactNode }) {
  useEffect(() => {
    const k = (e: KeyboardEvent) => { if (e.key === 'Escape') props.onClose() }
    window.addEventListener('keydown', k)
    return () => window.removeEventListener('keydown', k)
  }, [props])
  return (
    <div className="scrim" onMouseDown={e => { if (e.target === e.currentTarget) props.onClose() }}>
      <div className="modal" role="dialog" aria-modal="true" aria-label={props.title}>
        <div className="modal-head"><h2>{props.title}</h2><button type="button" className="btn ghost icon sm" aria-label="Close" onClick={props.onClose}><X size={16} /></button></div>
        <div className="modal-body">{props.children}</div>
        {props.footer && <div className="modal-foot">{props.footer}</div>}
      </div>
    </div>
  )
}

export function Confirm(props: { title: string; body: ReactNode; confirm: string; danger?: boolean; busy?: boolean; onConfirm: () => void; onClose: () => void }) {
  return (
    <Modal title={props.title} onClose={props.onClose} footer={<>
      <button type="button" className="btn" onClick={props.onClose}>Cancel</button>
      <button type="button" className={`btn ${props.danger ? 'danger' : 'primary'}`} disabled={props.busy} onClick={props.onConfirm}>{props.confirm}</button>
    </>}>
      <div className="muted">{props.body}</div>
    </Modal>
  )
}

// ---------------------------------------------------------------- toasts
type Toast = { id: number; tone: 'ok' | 'err'; text: string }
let toasts: Toast[] = []
const toastListeners = new Set<() => void>()
export function toast(text: string, tone: 'ok' | 'err' = 'ok') {
  const t = { id: Date.now() + Math.random(), tone, text }
  toasts = [...toasts, t]; toastListeners.forEach(l => l())
  setTimeout(() => { toasts = toasts.filter(x => x.id !== t.id); toastListeners.forEach(l => l()) }, tone === 'err' ? 7000 : 3500)
}
export function Toasts() {
  const list = useSyncExternalStore(cb => { toastListeners.add(cb); return () => toastListeners.delete(cb) }, () => toasts)
  return (
    <div className="toasts" aria-live="polite">
      {list.map(t => (
        <div key={t.id} className={`toast ${t.tone}`} role="status">
          {t.tone === 'ok' ? <CheckCircle2 size={16} /> : <XCircle size={16} />}<span>{t.text}</span>
        </div>
      ))}
    </div>
  )
}

/** Run an action with toast feedback. */
export async function act(fn: () => Promise<unknown>, okText: string): Promise<boolean> {
  try { await fn(); toast(okText); return true }
  catch (e) { toast(e instanceof Error ? e.message : String(e), 'err'); return false }
}
