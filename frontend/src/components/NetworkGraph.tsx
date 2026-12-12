import { Background, Controls, Handle, MarkerType, MiniMap, Position, ReactFlow, type Edge, type Node, type NodeProps } from '@xyflow/react'
import clsx from 'clsx'
import { Building2, Globe, Smartphone, Store, User } from 'lucide-react'
import { memo, useMemo } from 'react'
import { riskColor } from '../lib/format'

export interface GNode { id: string; type: 'account' | 'device' | 'ip' | 'merchant'; label: string; risk: number; x: number; y: number;
  seed?: boolean; accounts?: number; ip_type?: string | null; account_type?: string }
export interface GEdge { id: string; source: string; target: string; type: string; count: number; amount: number }
export interface GraphData { nodes: GNode[]; edges: GEdge[] }

type EntityData = { g: GNode; highlighted: boolean; dimmed: boolean; selected: boolean }

const EntityNode = memo(({ data }: NodeProps<Node<EntityData>>) => {
  const { g, highlighted, dimmed, selected } = data
  const isAcc = g.type === 'account'
  const color = isAcc ? riskColor(g.risk) : g.type === 'device' ? '#22d3ee' : g.type === 'ip' ? '#a78bfa' : '#94a3b8'
  const size = isAcc ? 18 + Math.round(g.risk * 18) : 22
  const Icon = isAcc ? (g.account_type === 'business' ? Building2 : User) : g.type === 'device' ? Smartphone : g.type === 'ip' ? Globe : Store
  return (
    <div className={clsx('flex flex-col items-center transition-opacity', dimmed && 'opacity-20')} title={`${g.label}${isAcc ? ` · risk ${(g.risk * 100).toFixed(0)}%` : ''}`}>
      <Handle type="target" position={Position.Top} className="!size-1 !border-0 !bg-transparent" />
      <div
        className={clsx('grid place-items-center rounded-full', isAcc ? '' : 'rounded-lg')}
        style={{
          width: size, height: size,
          background: isAcc ? `radial-gradient(circle at 35% 30%, ${color}, ${color}99 60%, ${color}44)` : `${color}22`,
          border: `1.5px solid ${color}`,
          boxShadow: highlighted || selected ? `0 0 0 3px ${color}55, 0 0 22px ${color}aa` : g.seed ? `0 0 14px ${color}66` : 'none',
        }}
      >
        <Icon className="text-ink-950" style={{ width: size * 0.5, height: size * 0.5, color: isAcc ? '#050816' : color }} />
      </div>
      <div className="mt-1 whitespace-nowrap rounded bg-ink-950/70 px-1 font-mono text-[9px] text-slate-300">{g.label}</div>
      <Handle type="source" position={Position.Bottom} className="!size-1 !border-0 !bg-transparent" />
    </div>
  )
})

const nodeTypes = { entity: EntityNode }

export default function NetworkGraph({ data, height = 520, highlight, selected, onSelect, minimap = true }: {
  data: GraphData; height?: number | string; highlight?: string[]; selected?: string | null; onSelect?: (n: GNode) => void; minimap?: boolean
}) {
  const hl = useMemo(() => new Set(highlight ?? []), [highlight])
  const hlEdges = useMemo(() => {
    const s = new Set<string>()
    const arr = highlight ?? []
    for (let i = 0; i < arr.length - 1; i++) s.add(`${arr[i]}>${arr[i + 1]}`)
    return s
  }, [highlight])

  const nodes: Node<EntityData>[] = useMemo(() => data.nodes.map((g) => ({
    id: g.id, type: 'entity', position: { x: g.x, y: g.y }, draggable: true,
    data: { g, highlighted: hl.has(g.id), dimmed: hl.size > 0 && !hl.has(g.id), selected: selected === g.id },
  })), [data.nodes, hl, selected])

  const edges: Edge[] = useMemo(() => data.edges.map((e) => {
    const transfer = e.type === 'transfers_to'
    const onPath = hlEdges.has(`${e.source}>${e.target}`)
    const color = transfer ? (onPath ? '#f43f5e' : '#818cf8') : e.type === 'uses_device' ? '#22d3ee' : '#a78bfa'
    return {
      id: e.id, source: e.source, target: e.target, animated: transfer && (onPath || hl.size === 0) && e.count > 1,
      style: { stroke: color, strokeWidth: transfer ? Math.min(1 + Math.log2(e.count + 1), 4) + (onPath ? 1.5 : 0) : 1,
        strokeDasharray: transfer ? undefined : '4 4', opacity: hl.size && !onPath && transfer ? 0.25 : 0.85 },
      markerEnd: transfer ? { type: MarkerType.ArrowClosed, color, width: 14, height: 14 } : undefined,
      label: transfer && e.amount > 0 && data.edges.length < 70 ? `$${Math.round(e.amount).toLocaleString('en-GB')}` : undefined,
      labelStyle: { fill: '#cbd5e1', fontSize: 9 }, labelBgStyle: { fill: '#080d22', fillOpacity: 0.85 },
    }
  }), [data.edges, hlEdges, hl.size])

  return (
    <div style={{ height }} className="relative w-full overflow-hidden rounded-xl bg-[radial-gradient(ellipse_at_center,rgba(99,102,241,0.08),transparent_70%)]">
      <ReactFlow nodes={nodes} edges={edges} nodeTypes={nodeTypes} fitView fitViewOptions={{ padding: 0.15 }} minZoom={0.1} maxZoom={2.5}
        onNodeClick={(_, n) => onSelect?.((n.data as EntityData).g)} proOptions={{ hideAttribution: true }} nodesConnectable={false}>
        <Background color="#22306a" gap={22} size={1} />
        <Controls showInteractive={false} position="bottom-left" />
        {minimap && <MiniMap pannable zoomable nodeColor={(n) => { const g = (n.data as EntityData).g; return g.type === 'account' ? riskColor(g.risk) : g.type === 'device' ? '#22d3ee' : '#a78bfa' }}
          maskColor="rgba(5,8,22,0.7)" position="bottom-right" />}
      </ReactFlow>
    </div>
  )
}

export function GraphLegend() {
  const item = (c: string, l: string, round = true) => (
    <span className="flex items-center gap-1.5"><span className={clsx('size-2.5', round ? 'rounded-full' : 'rounded-sm')} style={{ background: c }} />{l}</span>
  )
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] text-slate-400">
      {item('#34d399', 'Low-risk account')}{item('#fbbf24', 'Medium')}{item('#fb923c', 'High')}{item('#f43f5e', 'Critical')}
      {item('#22d3ee', 'Device', false)}{item('#a78bfa', 'IP address', false)}
      <span className="flex items-center gap-1.5"><span className="h-0.5 w-5 bg-brand-400" />Transfer</span>
      <span className="flex items-center gap-1.5"><span className="h-0 w-5 border-t border-dashed border-cyan" />Shared infra</span>
    </div>
  )
}
