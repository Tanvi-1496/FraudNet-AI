import { useQuery } from '@tanstack/react-query'
import { ArrowRight, Crosshair, Network, Route, Search } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import NetworkGraph, { GraphLegend, type GNode, type GraphData } from '../components/NetworkGraph'
import { Badge, Button, Card, Empty, ErrorBox, Loader, PageHeader, RiskBadge, Select, Stat, Tabs } from '../components/ui'
import { api } from '../lib/api'
import { fmtInt, fmtMoney, fmtPct, titleCase } from '../lib/format'

interface Stats {
  node_counts: Record<string, number>; edge_counts: Record<string, number>; total_nodes: number; total_edges: number; average_degree: number
  evidence_graph: Record<string, number>; shared_infrastructure: Record<string, number>
  top_betweenness_accounts: { account_id: string; betweenness: number }[]; top_degree_accounts: { account_id: string; degree: number }[]; betweenness_note: string
}
interface PathResult { paths: { accounts: string[]; length: number; bottleneck_amount: number; risks: number[] }[] }

export default function NetworkExplorer() {
  const [params, setParams] = useSearchParams()
  const focus = params.get('account') ?? ''
  const [mode, setMode] = useState<'rings' | 'top_risk'>('rings')
  const [hops, setHops] = useState('1')
  const [entities, setEntities] = useState(true)
  const [selected, setSelected] = useState<GNode | null>(null)
  const [pathQ, setPathQ] = useState({ source: '', target: '' })
  const [activePath, setActivePath] = useState<string[] | undefined>()
  const [input, setInput] = useState(focus)

  const graph = useQuery({
    queryKey: ['graph', focus, mode, hops, entities],
    queryFn: () => focus
      ? api.get<GraphData>('/api/graph/subgraph', { accounts: focus, hops, entities, max_nodes: 150 })
      : api.get<GraphData>('/api/graph/overview', { mode, limit: 45 }),
  })
  const stats = useQuery({ queryKey: ['graph-stats'], queryFn: () => api.get<Stats>('/api/graph/stats'), staleTime: 300_000 })
  const paths = useQuery({
    queryKey: ['paths', pathQ], enabled: !!pathQ.source && !!pathQ.target,
    queryFn: () => api.get<PathResult>('/api/graph/paths', { ...pathQ, max_depth: 5 }),
  })

  const go = (e: FormEvent) => { e.preventDefault(); const v = input.trim().toUpperCase(); setActivePath(undefined); setParams(v ? { account: v } : {}) }
  const findPath = (e: FormEvent) => {
    e.preventDefault()
    const f = new FormData(e.target as HTMLFormElement)
    setPathQ({ source: String(f.get('source')).trim().toUpperCase(), target: String(f.get('target')).trim().toUpperCase() })
  }
  const showPath = (accs: string[]) => { setActivePath(accs); setParams({ account: accs.join(',') }); setHops('0') }

  const nAcc = graph.data?.nodes.filter((n) => n.type === 'account').length ?? 0
  return (
    <div className="space-y-5">
      <PageHeader icon={<Network className="size-5" />} title="Fraud Network Explorer"
        subtitle="Accounts, devices and IP addresses linked by observed transfers and shared infrastructure" />
      <div className="grid gap-5 xl:grid-cols-[1fr_340px]">
        <Card pad={false}>
          <div className="flex flex-wrap items-center gap-2 border-b border-line p-3">
            <form onSubmit={go} className="relative">
              <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-slate-500" />
              <input className="input w-64 pl-9 font-mono" placeholder="Focus on account(s)…" value={input} onChange={(e) => setInput(e.target.value)} aria-label="Focus account" />
            </form>
            {focus ? (
              <>
                <Select ariaLabel="Hops" className="w-32" value={hops} onChange={setHops} options={[{ value: '0', label: 'Only these' }, { value: '1', label: '1 hop' }, { value: '2', label: '2 hops' }]} />
                <Button size="sm" variant="ghost" onClick={() => { setParams({}); setInput(''); setActivePath(undefined) }}>Back to overview</Button>
              </>
            ) : (
              <Tabs value={mode} onChange={setMode} tabs={[{ id: 'rings', label: 'Fraud ring members' }, { id: 'top_risk', label: 'Top-risk accounts' }]} />
            )}
            <label className="ml-auto flex items-center gap-2 text-xs text-slate-300">
              <input type="checkbox" checked={entities} onChange={(e) => setEntities(e.target.checked)} className="accent-brand-500" /> Show shared devices / IPs
            </label>
          </div>
          <div className="relative">
            {graph.isLoading ? <Loader className="h-[620px]" label="Laying out graph…" /> : graph.error ? <div className="p-4"><ErrorBox error={graph.error} /></div>
              : graph.data!.nodes.length === 0 ? <Empty title="Nothing to show" /> : (
                <NetworkGraph data={entities ? graph.data! : { nodes: graph.data!.nodes.filter((n) => n.type === 'account'), edges: graph.data!.edges.filter((e) => e.type === 'transfers_to') }}
                  height={620} highlight={activePath} selected={selected?.id} onSelect={setSelected} />
              )}
            <div className="pointer-events-none absolute left-3 top-3 rounded-lg bg-ink-950/80 px-2.5 py-1.5 text-[11px] text-slate-400 backdrop-blur">
              {fmtInt(graph.data?.nodes.length)} nodes · {nAcc} accounts · {fmtInt(graph.data?.edges.length)} edges
            </div>
          </div>
          <div className="border-t border-line px-4 py-2.5"><GraphLegend /></div>
        </Card>

        <div className="space-y-5">
          <Card title="Selected node">
            {selected ? (
              <div className="space-y-3">
                <div className="flex items-center justify-between"><span className="mono text-sm text-white">{selected.label}</span><Badge tone="brand">{titleCase(selected.type)}</Badge></div>
                {selected.type === 'account' ? (
                  <>
                    <RiskBadge tier={selected.risk >= 0.85 ? 'critical' : selected.risk >= 0.5 ? 'high' : selected.risk >= 0.25 ? 'medium' : 'low'} score={selected.risk} />
                    <div className="flex flex-wrap gap-2">
                      <Link to={`/accounts/${selected.id}`}><Button size="sm" icon={<ArrowRight className="size-3.5" />}>Risk profile</Button></Link>
                      <Link to={`/explain/${selected.id}`}><Button size="sm">Explain</Button></Link>
                      <Button size="sm" icon={<Crosshair className="size-3.5" />} onClick={() => { setInput(selected.id); setActivePath(undefined); setParams({ account: selected.id }) }}>Focus</Button>
                    </div>
                  </>
                ) : (
                  <div className="grid grid-cols-2 gap-2">
                    <Stat label="Accounts using it" value={fmtInt(selected.accounts)} />
                    {selected.ip_type && <Stat label="IP type" value={titleCase(selected.ip_type)} />}
                  </div>
                )}
              </div>
            ) : <p className="text-sm text-slate-400">Click a node to inspect it. Drag nodes to untangle the layout.</p>}
          </Card>

          <Card title="Trace money paths" subtitle="Simple transfer paths between two accounts (≤ 5 hops)">
            <form onSubmit={findPath} className="space-y-2">
              <input name="source" className="input font-mono" placeholder="From account" defaultValue={focus.split(',')[0]} aria-label="Path source" />
              <input name="target" className="input font-mono" placeholder="To account" aria-label="Path target" />
              <Button type="submit" size="sm" className="w-full" icon={<Route className="size-3.5" />} loading={paths.isFetching}>Find paths</Button>
            </form>
            {paths.error && <div className="mt-2"><ErrorBox error={paths.error} /></div>}
            {paths.data && (paths.data.paths.length ? (
              <ul className="mt-3 space-y-2">
                {paths.data.paths.slice(0, 5).map((p, i) => (
                  <li key={i}>
                    <button onClick={() => showPath(p.accounts)} className="w-full rounded-lg border border-line bg-ink-950/40 p-2 text-left hover:border-brand-400">
                      <div className="flex items-center justify-between text-[11px] text-slate-400"><span>{p.length} hop{p.length > 1 ? 's' : ''}</span><span>bottleneck {fmtMoney(p.bottleneck_amount, true)}</span></div>
                      <div className="mt-1 flex flex-wrap items-center gap-1 font-mono text-[11px] text-slate-200">
                        {p.accounts.map((a, j) => <span key={a} className="flex items-center gap-1">{j > 0 && <ArrowRight className="size-3 text-slate-500" />}<span style={{ color: p.risks[j] >= 0.5 ? '#fb923c' : undefined }}>{a}</span></span>)}
                      </div>
                    </button>
                  </li>
                ))}
              </ul>
            ) : <p className="mt-3 text-xs text-slate-400">No transfer path found within 5 hops.</p>)}
          </Card>

          <Card title="Whole-network statistics" subtitle={stats.data ? `${fmtInt(stats.data.total_nodes)} nodes · ${fmtInt(stats.data.total_edges)} edges` : undefined}>
            {stats.isLoading ? <Loader label="Computing centrality…" /> : stats.data && (
              <div className="space-y-3 text-xs">
                <div className="grid grid-cols-2 gap-2">
                  {Object.entries(stats.data.node_counts).map(([k, v]) => <Stat key={k} label={`${k} nodes`} value={fmtInt(v)} />)}
                  <Stat label="Avg degree" value={stats.data.average_degree} />
                </div>
                <div className="space-y-1 rounded-lg border border-line p-3">
                  <div className="label mb-1">Account evidence graph</div>
                  <Row k="Louvain communities" v={fmtInt(stats.data.evidence_graph.louvain_communities)} />
                  <Row k="Modularity" v={stats.data.evidence_graph.louvain_modularity} />
                  <Row k="Connected components" v={fmtInt(stats.data.evidence_graph.connected_components)} />
                  <Row k="Largest component" v={fmtInt(stats.data.evidence_graph.largest_component)} />
                  <Row k="Hub IPs ignored" v={fmtInt(stats.data.shared_infrastructure.hub_ips_ignored)} />
                  <Row k="Devices shared by 2+" v={fmtInt(stats.data.shared_infrastructure.devices_shared_by_2plus)} />
                </div>
                <div>
                  <div className="label mb-1">Top betweenness (brokers)</div>
                  {stats.data.top_betweenness_accounts.slice(0, 5).map((a) => (
                    <button key={a.account_id} onClick={() => { setInput(a.account_id); setParams({ account: a.account_id }) }} className="flex w-full justify-between rounded px-1 py-0.5 font-mono hover:bg-ink-800">
                      <span className="text-slate-200">{a.account_id}</span><span className="text-slate-400">{fmtPct(a.betweenness, 2)}</span>
                    </button>
                  ))}
                  <p className="mt-1 text-[10px] text-slate-500">{stats.data.betweenness_note}</p>
                </div>
              </div>
            )}
          </Card>
        </div>
      </div>
    </div>
  )
}

function Row({ k, v }: { k: string; v: React.ReactNode }) {
  return <div className="flex justify-between"><span className="text-slate-400">{k}</span><span className="font-mono text-slate-100">{v}</span></div>
}
