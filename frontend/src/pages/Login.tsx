import { BrainCircuit, Lock, Mail, Network, ShieldCheck, Sparkles, Waypoints } from 'lucide-react'
import { useMemo, useState, type FormEvent } from 'react'
import { Navigate, useLocation, useNavigate } from 'react-router-dom'
import { Logo } from '../components/Layout'
import { Button, ErrorBox, SyntheticBanner } from '../components/ui'
import { useAuth } from '../lib/auth'

/** Decorative animated transaction network (purely illustrative; no data). */
function HeroNetwork() {
  const { nodes, edges } = useMemo(() => {
    const pts = Array.from({ length: 26 }, (_, i) => {
      const a = (i / 26) * Math.PI * 2
      const r = 120 + ((i * 37) % 70)
      return { x: 260 + Math.cos(a) * r * 1.25, y: 210 + Math.sin(a) * r * 0.85, ring: i % 6 === 0 || i % 6 === 1 }
    })
    const e: [number, number][] = []
    pts.forEach((_, i) => { e.push([i, (i + 1) % pts.length]); if (i % 3 === 0) e.push([i, (i + 7) % pts.length]) })
    e.push([0, 1], [1, 6], [6, 7], [7, 12], [12, 0])
    return { nodes: pts, edges: e }
  }, [])
  return (
    <svg viewBox="0 0 520 420" className="h-full w-full" aria-hidden>
      <defs>
        <radialGradient id="glow"><stop offset="0" stopColor="#6366f1" stopOpacity=".35" /><stop offset="1" stopColor="#6366f1" stopOpacity="0" /></radialGradient>
        <linearGradient id="edge" x1="0" x2="1"><stop offset="0" stopColor="#22d3ee" /><stop offset="1" stopColor="#8b5cf6" /></linearGradient>
      </defs>
      <circle cx="260" cy="210" r="200" fill="url(#glow)" />
      {edges.map(([a, b], i) => {
        const ring = nodes[a].ring && nodes[b].ring
        return <line key={i} x1={nodes[a].x} y1={nodes[a].y} x2={nodes[b].x} y2={nodes[b].y} stroke={ring ? '#f43f5e' : 'url(#edge)'}
          strokeOpacity={ring ? 0.9 : 0.35} strokeWidth={ring ? 2 : 1} strokeDasharray={ring ? '6 6' : undefined}>
          {ring && <animate attributeName="stroke-dashoffset" from="24" to="0" dur="1.2s" repeatCount="indefinite" />}
        </line>
      })}
      {nodes.map((n, i) => (
        <g key={i}>
          {n.ring && <circle cx={n.x} cy={n.y} r="14" fill="#f43f5e" opacity=".15"><animate attributeName="r" values="8;18;8" dur="2.4s" repeatCount="indefinite" /></circle>}
          <circle cx={n.x} cy={n.y} r={n.ring ? 7 : 5} fill={n.ring ? '#f43f5e' : i % 4 === 0 ? '#22d3ee' : '#818cf8'} />
        </g>
      ))}
    </svg>
  )
}

const FEATURES = [
  { icon: Network, title: 'Heterogeneous transaction graph', text: 'Accounts, customers, devices, IPs and merchants linked by real observed relationships.' },
  { icon: BrainCircuit, title: 'GraphSAGE & GAT models', text: 'Graph neural networks benchmarked against tabular baselines on a leak-free temporal split.' },
  { icon: Waypoints, title: 'Fraud-ring detection', text: 'Community detection plus typology evidence: circular flows, mule fan-out, shared devices.' },
  { icon: Sparkles, title: 'Every decision explained', text: 'SHAP, graph attention and plain-English narratives for analysts.' },
]

export default function Login() {
  const { user, login } = useAuth()
  const nav = useNavigate()
  const loc = useLocation() as { state?: { from?: string } }
  const [email, setEmail] = useState('analyst@fraudnet.local')
  const [password, setPassword] = useState('')
  const [err, setErr] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)
  if (user) return <Navigate to={loc.state?.from ?? '/dashboard'} replace />

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setErr(null)
    try {
      await login(email.trim(), password)
      nav(loc.state?.from ?? '/dashboard', { replace: true })
    } catch (x) {
      setErr(x)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="grid min-h-full lg:grid-cols-[1.15fr_1fr]">
      <section className="relative hidden overflow-hidden border-r border-line lg:flex lg:flex-col lg:justify-between lg:p-12">
        <div className="absolute inset-0 bg-[radial-gradient(800px_500px_at_30%_20%,rgba(99,102,241,0.22),transparent_60%),radial-gradient(600px_400px_at_80%_90%,rgba(34,211,238,0.12),transparent_60%)]" />
        <div className="relative"><Logo /></div>
        <div className="relative">
          <div className="mb-4 inline-flex items-center gap-2 rounded-full border border-line bg-ink-900/60 px-3 py-1 text-xs text-brand-300">
            <ShieldCheck className="size-3.5" /> Explainable graph AI for financial crime
          </div>
          <h1 className="max-w-xl text-5xl font-semibold leading-[1.05] tracking-tight text-white">
            Detect connections.<br /><span className="gradient-text">Uncover fraud.</span><br />Explain every decision.
          </h1>
          <p className="mt-5 max-w-lg text-[15px] leading-relaxed text-slate-400">
            Organised fraud hides in the relationships between accounts, not in single transactions. FraudNet AI turns
            transactions into a graph, learns from its structure and surfaces coordinated rings with the evidence behind them.
          </p>
          <div className="mt-6 h-[300px] max-w-xl"><HeroNetwork /></div>
        </div>
        <div className="relative grid max-w-2xl grid-cols-2 gap-3">
          {FEATURES.map(({ icon: I, title, text }) => (
            <div key={title} className="rounded-xl border border-line bg-ink-900/50 p-3 backdrop-blur">
              <div className="flex items-center gap-2 text-sm font-medium text-slate-100"><I className="size-4 text-cyan" />{title}</div>
              <p className="mt-1 text-xs leading-relaxed text-slate-400">{text}</p>
            </div>
          ))}
        </div>
      </section>

      <section className="flex items-center justify-center p-6">
        <div className="w-full max-w-sm">
          <div className="mb-8 lg:hidden"><Logo /></div>
          <h2 className="text-2xl font-semibold tracking-tight text-white">Sign in</h2>
          <p className="mt-1 text-sm text-slate-400">Access the fraud intelligence workspace.</p>
          <form onSubmit={submit} className="card mt-6 space-y-4 p-6">
            <label className="block">
              <span className="label">Email</span>
              <div className="relative mt-1.5">
                <Mail className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-slate-500" />
                <input className="input pl-9" type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} />
              </div>
            </label>
            <label className="block">
              <span className="label">Password</span>
              <div className="relative mt-1.5">
                <Lock className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-slate-500" />
                <input className="input pl-9" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
              </div>
            </label>
            {err != null && <ErrorBox error={err} />}
            <Button variant="primary" type="submit" loading={busy} className="w-full">Sign in</Button>
            <p className="text-[11px] leading-relaxed text-slate-500">
              Demo users (<span className="mono">admin@</span>, <span className="mono">analyst@</span>, <span className="mono">viewer@fraudnet.local</span>) are
              created by the bootstrap command with the passwords you set in <span className="mono">.env</span>.
            </p>
          </form>
          <div className="mt-4 flex items-center justify-center gap-2 text-xs text-slate-500">
            <SyntheticBanner /> All bundled data is synthetic.
          </div>
        </div>
      </section>
    </div>
  )
}
