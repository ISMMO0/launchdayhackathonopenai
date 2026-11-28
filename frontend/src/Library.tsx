import { useEffect, useState } from 'react'
import { ArrowRight, MapPin } from 'lucide-react'
import { api, displayDate } from './api'
import type { Project, ProjectSummary } from './api'
import { LiquidMetalHover } from './LiquidMetal'
import { NeuralBrain } from './NeuralBrain'
import { DemoBadge, StatusPill, factCount } from './ui'

const PALETTE = ['#8052ff', '#ffb829', '#2ed3b7', '#e255c9', '#4c8dff']

function seeded(text: string) {
  let seed = 0
  for (const char of text) seed = (Math.imul(seed, 31) + char.charCodeAt(0)) | 0
  return () => {
    seed = (Math.imul(seed ^ (seed >>> 15), 2246822507) + 0x9e3779b9) | 0
    return ((seed >>> 0) % 10000) / 10000
  }
}

function Constellation({ id, names }: { id: string; names: string[] }) {
  const r = seeded(id)
  const sparks = Array.from({ length: 34 }, () => ({
    x: r() * 400, y: r() * 190, s: 1.6 + r() * 2.2, a: r() * 6.28, c: PALETTE[Math.floor(r() * PALETTE.length)], o: 0.25 + r() * 0.5,
  }))
  // Same layout as the project page: alternate left and right of the brain, curving inward.
  const nodes = names.map((name, index) => {
    const side = index % 2 ? 1 : -1
    const count = side < 0 ? Math.ceil(names.length / 2) : Math.floor(names.length / 2)
    const t = count === 1 ? 0.5 : Math.floor(index / 2) / (count - 1)
    const y = 92 + (t - 0.5) * (count === 1 ? 0 : count === 2 ? 76 : 104)
    return { name, x: 200 + side * (128 - Math.abs(t - 0.5) * (count > 1 ? 24 : 0)), y }
  })
  return (
    <div className="constellation-thumb" aria-hidden="true">
    <NeuralBrain stage="idle" rings={Math.max(1, names.length)} frame={{ center: 0.505, size: 0.19 }} lite />
    <svg className="constellation" viewBox="0 0 400 190">
      {sparks.map((spark, index) => {
        const points = [0, 2.094, 4.189].map(offset =>
          `${spark.x + Math.cos(spark.a + offset) * spark.s},${spark.y + Math.sin(spark.a + offset) * spark.s}`).join(' ')
        return <polygon key={index} points={points} fill="none" stroke={spark.c} strokeOpacity={spark.o} strokeWidth="0.8" />
      })}
      <g className="constellation-links">{nodes.map(node => <line key={node.name} x1="200" y1="96" x2={node.x} y2={node.y} stroke="#fff" strokeOpacity="0.18" />)}</g>
      {nodes.map(node => (
        <g key={node.name}>
          <circle cx={node.x} cy={node.y} r="11" fill="#000" stroke="#fff" strokeOpacity="0.55" />
          <text x={node.x} y={node.y + 4} textAnchor="middle" className="node-initial">{node.name[0]?.toUpperCase()}</text>
          <text x={node.x} y={node.y + 25} textAnchor="middle" className="node-name">
            {node.name.length > 18 ? node.name.slice(0, 17) + '…' : node.name}
          </text>
        </g>
      ))}
    </svg>
    </div>
  )
}

export function Library({ projects, pending, hasMore, onMore }: {
  projects: ProjectSummary[]
  pending: boolean
  hasMore: boolean
  onMore: () => void
}) {
  const [details, setDetails] = useState<Record<string, Project>>({})

  useEffect(() => {
    const controller = new AbortController()
    const missing = projects.filter(row => !details[row.id] || details[row.id].status !== row.status)
    for (const row of missing) {
      api<Project>('/projects/' + row.id, { signal: controller.signal })
        .then(detail => setDetails(existing => ({ ...existing, [detail.id]: detail })))
        .catch(() => undefined)
    }
    return () => controller.abort()
    // Details are refreshed when the list or a project's status changes.
  }, [projects])

  return (
    <section className="library" aria-labelledby="library-title">
      <header className="library-head">
        <div>
          <h1 id="library-title">Research library</h1>
          <p>Every market you have mapped, with the competitors and sourced findings your agents saved.</p>
        </div>
        <a className="primary" href="#/">New research<ArrowRight size={17} aria-hidden="true" /></a>
      </header>
      {pending && projects.length === 0 && <p className="library-state">Loading your research…</p>}
      {!pending && projects.length === 0 && (
        <div className="library-state">
          <p>No research yet. Describe a business on the dashboard and your agents will map its market.</p>
          <a className="ghost-link" href="#/">Start your first run<ArrowRight size={15} aria-hidden="true" /></a>
        </div>
      )}
      <ul className="library-grid">
        {projects.map(project => {
          const detail = details[project.id]
          return (
            <li key={project.id}><LiquidMetalHover>
              <a className="library-card" href={'#/library/' + project.id}>
                <Constellation id={project.id} names={detail?.companies.map(company => company.name) ?? []} />
                <div className="library-body">
                  <div className="library-tags"><StatusPill status={project.status} />{project.mode === 'demo' && <DemoBadge />}</div>
                  <h2>{project.idea}</h2>
                  <p className="library-location"><MapPin size={13} aria-hidden="true" />{project.location}</p>
                  <p className="library-meta">
                    <time dateTime={project.created_at}>{displayDate(project.created_at)}</time>
                    {detail && <span>{detail.companies.length} competitors</span>}
                    {detail && <span>{factCount(detail)} findings</span>}
                  </p>
                </div>
              </a>
            </LiquidMetalHover></li>
          )
        })}
      </ul>
      {hasMore && <button className="secondary more" onClick={onMore} disabled={pending}>Load more research</button>}
    </section>
  )
}
