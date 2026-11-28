import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import {
  ArrowLeft, ArrowRight, ArrowUpRight, BarChart3, ChevronDown, Download, FileText, Globe2, Layers, LoaderCircle,
  Map as MapIcon, MapPin, MessagesSquare, PanelsTopLeft, Route, Users,
} from 'lucide-react'
import { api, displayDate, readableError } from './api'
import type { Claim, Config, Fact, MapData, Orchestration, Point, Project, Source } from './api'
import { AREA_LETTERS, MapBoundary, MarketMap } from './MarketMap'
import { ProjectChat } from './ProjectChat'
import { PrototypePanel, usePrototype } from './PrototypePanel'
import type { PrototypeState } from './PrototypePanel'
import { Findings, factNumbers, openFact } from './Report'
import { LiquidMetalHover } from './LiquidMetal'
import { NeuralBrain } from './NeuralBrain'
import { CodexMark, DemoBadge, StatusPill, factCount, host } from './ui'

type PanelId = 'summary' | 'map' | 'market' | 'plan' | 'competitors' | 'sources' | 'mvp'

const KIND_COLORS = { offering: 'var(--research)', price: 'var(--saffron)', rating: 'var(--analysis)', location: 'var(--scout)' }
const BASIS = { evidence: 'Evidence', recommendation: 'Recommendation', assumption: 'Assumption' }
const METHODS: Record<Source['method'], string> = {
  web_open: 'Page opened', web_search: 'Search result', demo_fixture: 'Demo fixture', geocode: 'Address match',
}
const PLAN_SECTIONS = [
  ['target_users', 'Target users'], ['opportunity', 'Opportunity'], ['alternatives', 'What customers use today'],
  ['scope', 'Product or service scope'], ['distribution', 'Distribution'], ['pricing_logic', 'Pricing logic'],
  ['operations', 'Operations'], ['risks', 'Risks'], ['kpis', 'KPIs'],
] as const
const TIMELINE = [
  ['before_launch', 'Before launch'], ['first_week', 'First week'], ['days_30', '30 days'], ['days_60', '60 days'], ['days_90', '90 days'],
] as const

/** Finding chips open the Competitors panel, then scroll to the cited fact. */
const RevealFact = createContext<(id: number) => void>(openFact)

function logo(domain: string) {
  return `https://www.google.com/s2/favicons?domain=${encodeURIComponent(domain)}&sz=64`
}

const MONOGRAMS = [['#8052ff', '#3b1d9e'], ['#ffb829', '#b4570b'], ['#2ed3b7', '#0f6f5f'], ['#e255c9', '#7c1f6c'], ['#4c8dff', '#1b3f99']]

function initials(name: string) {
  const words = name.replace(/\(.*?\)/g, '').match(/[\p{L}\p{N}]+/gu) ?? []
  const [first = '?', second] = words
  return (second ? first.slice(0, 1) + second.slice(0, 1) : first.slice(0, 2)).toUpperCase()
}

/** Company favicon; Google answers unknown sites with a 16px globe, so anything that small becomes an initials badge. */
function Logo({ domain, name }: { domain: string; name: string }) {
  const [failed, setFailed] = useState(false)
  if (failed) {
    let hash = 0
    for (const char of name) hash = (hash * 31 + char.charCodeAt(0)) | 0
    const [from, to] = MONOGRAMS[Math.abs(hash) % MONOGRAMS.length]
    return <span className="logo-mark logo-initials" aria-hidden="true" style={{ background: `linear-gradient(135deg, ${from}, ${to})` }}>{initials(name)}</span>
  }
  return <img className="logo-mark" src={logo(domain)} alt="" loading="lazy" referrerPolicy="no-referrer"
    onError={() => setFailed(true)} onLoad={event => { if (event.currentTarget.naturalWidth <= 16) setFailed(true) }} />
}

/** "A hands-on design workshop gallery" + "New York City" → "Launching a hands-on design workshop gallery in New York City". */
export function reportTitle(project: Project) {
  const idea = (project.brief?.idea || project.idea).trim().replace(/[.!?]+$/, '')
    .replace(/^(?:(?:i|we)\s+(?:want|would like|'d like|plan|am going|are going|'m going)\s+to\s+)?(?:open|start|launch|build|create|run)\s+/i, '')
  const location = (project.brief?.location || project.location).trim()
  const body = /^(a|an|the|my|our)\s/i.test(idea) ? idea[0].toLowerCase() + idea.slice(1)
    : (/^[aeiou]/i.test(idea) ? 'an ' : 'a ') + idea[0].toLowerCase() + idea.slice(1)
  return `Launching ${body}${location && !idea.toLowerCase().includes(location.toLowerCase()) ? ' in ' + location : ''}`
}

/** Competitors orbit a small particle brain, the same one that runs the research on the dashboard. */
function Constellation({ project }: { project: Project }) {
  const companies = project.companies.slice(0, 8)
  if (!companies.length) return null
  // Alternate left and right of the brain; each side curves inward towards its top and bottom.
  const nodes = companies.map((company, index) => {
    const side = index % 2 ? 1 : -1
    const count = side < 0 ? Math.ceil(companies.length / 2) : Math.floor(companies.length / 2)
    const slot = Math.floor(index / 2)
    const t = count === 1 ? 0.5 : slot / (count - 1)
    const y = 50 + (t - 0.5) * (count === 1 ? 0 : count === 2 ? 44 : 64)
    const bend = Math.abs(t - 0.5) * (count > 1 ? 10 : 0)
    return { company, x: 50 + side * (34 - bend), y }
  })
  return (
    <section className="constellation-hero" aria-label="Competitors found">
      <NeuralBrain stage="idle" rings={companies.length} frame={{ center: 0.5, size: 0.3 }} />
      <svg className="constellation-lines" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
        {nodes.map(({ company, x, y }) => <line key={company.id} x1="50" y1="50" x2={x} y2={y} />)}
      </svg>
      <ul>
        {nodes.map(({ company, x, y }, index) => (
          <li key={company.id} style={{ left: x + '%', top: y + '%', animationDelay: index * 90 + 'ms' }}>
            <a href={company.website} target="_blank" rel="noopener noreferrer" title={company.domain}>
              <Logo domain={company.domain} name={company.name} />
              <span>{company.name}</span>
            </a>
          </li>
        ))}
      </ul>
    </section>
  )
}

function Chips({ ids, numbers }: { ids: number[]; numbers: Map<number, number> }) {
  const reveal = useContext(RevealFact)
  const known = [...new Set(ids)].filter(id => numbers.has(id))
  if (!known.length) return null
  return <span className="chips">{known.map(id => (
    <button key={id} className="fact-chip" onClick={() => reveal(id)}>Finding {numbers.get(id)}</button>
  ))}</span>
}

function Claims({ items, numbers }: { items: Claim[]; numbers: Map<number, number> }) {
  return <ul className="claims">{items.map((claim, index) => (
    <li key={index}>
      <p>{claim.text}</p>
      <div className="claim-meta"><span className={'basis basis-' + claim.basis}>{BASIS[claim.basis]}</span><Chips ids={claim.fact_ids} numbers={numbers} /></div>
    </li>
  ))}</ul>
}

function Points({ items, numbers }: { items: Point[]; numbers: Map<number, number> }) {
  return <ul className="claims">{items.map((point, index) => (
    <li key={index}><p>{point.text}</p><div className="claim-meta"><Chips ids={point.fact_ids} numbers={numbers} /></div></li>
  ))}</ul>
}

function Block({ title, children, wide }: { title: string; children: ReactNode; wide?: boolean }) {
  return <div className={'block' + (wide ? ' block-wide' : '')}><h3>{title}</h3>{children}</div>
}

function Bars({ rows, empty }: { rows: { key: string | number; label: string; sub?: string; value: number; display: string; color?: string; fact?: number }[]; empty: string }) {
  const reveal = useContext(RevealFact)
  if (!rows.length) return <p className="chart-empty">{empty}</p>
  const max = Math.max(...rows.map(row => row.value)) || 1
  return <ul className="bars">{rows.map(row => (
    <li key={row.key}>
      <div className="bar-label"><span>{row.label}</span>{row.sub && <small>{row.sub}</small>}</div>
      <div className="bar-track"><span style={{ width: Math.max(3, row.value / max * 100) + '%', background: row.color }} /></div>
      {row.fact ? <button className="bar-value" onClick={() => reveal(row.fact!)}>{row.display}</button> : <span className="bar-value">{row.display}</span>}
    </li>
  ))}</ul>
}

function marketFacts(project: Project) {
  const facts = project.companies.flatMap(company => company.facts.map(fact => ({ fact, company: company.name })))
  return {
    facts,
    prices: facts.filter(({ fact }) => fact.kind === 'price' && fact.details?.amount != null && fact.details.currency),
    ratings: facts.filter(({ fact }) => fact.kind === 'rating' && fact.details?.score != null && fact.details.signal !== 'theme'),
  }
}

function Charts({ project }: { project: Project }) {
  const { prices: priced, ratings } = marketFacts(project)
  const currencies = new Map<string, number>()
  for (const { fact } of priced) currencies.set(fact.details!.currency!, (currencies.get(fact.details!.currency!) ?? 0) + 1)
  const currency = [...currencies].sort((a, b) => b[1] - a[1])[0]?.[0]
  const prices = priced.filter(({ fact }) => fact.details!.currency === currency)
    .sort((a, b) => b.fact.details!.amount! - a.fact.details!.amount!).slice(0, 10)
  const money = (fact: Fact) => new Intl.NumberFormat(undefined, { style: 'currency', currency: fact.details!.currency!, maximumFractionDigits: 2 })
    .format(fact.details!.amount!)
  const kinds = ['offering', 'price', 'rating', 'location'] as const

  return (
    <div className="charts">
      <figure className="chart">
        <figcaption><h3>Published prices</h3><p>{currency ? `Compared in ${currency}. Click a value to see its source.` : 'Only prices with a published amount are charted.'}</p></figcaption>
        <Bars empty="No published prices with an amount were found." rows={prices.map(({ fact, company }) => {
          let display = fact.statement
          try { display = money(fact) } catch { /* Unknown ISO code: show the statement. */ }
          return { key: fact.id, label: company, sub: [fact.details!.item, fact.details!.unit].filter(Boolean).join(' · '), value: fact.details!.amount!, display, color: 'var(--saffron)', fact: fact.id }
        })} />
        {currencies.size > 1 && <p className="chart-note">Prices in other currencies are listed with the competitors, not compared here.</p>}
      </figure>
      <figure className="chart">
        <figcaption><h3>Customer ratings</h3><p>Score on the platform’s own scale, where one was published.</p></figcaption>
        <Bars empty="No attributable ratings with a score were found." rows={ratings.map(({ fact, company }) => {
          const scale = fact.details!.scale ?? 5
          const reviews = fact.details!.review_count
          return { key: fact.id, label: company, sub: [fact.details!.platform, reviews ? reviews.toLocaleString() + ' reviews' : ''].filter(Boolean).join(' · '),
            value: fact.details!.score! / scale, display: `${fact.details!.score} / ${scale}`, color: 'var(--analysis)', fact: fact.id }
        })} />
      </figure>
      <figure className="chart chart-wide">
        <figcaption><h3>What we found per competitor</h3>
          <p className="legend">{kinds.map(kind => <span key={kind}><i style={{ background: KIND_COLORS[kind] }} />{kind}</span>)}</p>
        </figcaption>
        <ul className="stacks">{project.companies.map(company => {
          const total = company.facts.length || 1
          return <li key={company.id}>
            <span className="bar-label"><span>{company.name}</span><small>{company.facts.length} findings</small></span>
            <span className="stack">{kinds.map(kind => {
              const count = company.facts.filter(fact => fact.kind === kind).length
              return count ? <span key={kind} title={`${count} ${kind}`} style={{ width: count / total * 100 + '%', background: KIND_COLORS[kind] }} /> : null
            })}</span>
          </li>
        })}</ul>
      </figure>
    </div>
  )
}

type SourceRow = { source: Source; companies: Set<string>; facts: number[]; roles: Set<string> }

function collectSources(project: Project) {
  const rows = new Map<string, SourceRow>()
  const add = (source: Source, company: string, role: string, fact?: number) => {
    const row = rows.get(source.url) ?? { source, companies: new Set(), facts: [], roles: new Set() }
    row.companies.add(company)
    row.roles.add(role)
    if (fact) row.facts.push(fact)
    if (!row.source.title && source.title) row.source = source
    rows.set(source.url, row)
  }
  for (const company of project.companies) {
    add(company.discovery, company.name, 'Discovery')
    for (const fact of company.facts) add(fact.source, company.name, 'Finding', fact.id)
    if (company.pin) add(company.pin.source, company.name, 'Coordinates')
  }
  return [...rows.values()].sort((a, b) => b.facts.length - a.facts.length || host(a.source.url).localeCompare(host(b.source.url)))
}

function Sources({ rows, numbers }: { rows: SourceRow[]; numbers: Map<number, number> }) {
  if (!rows.length) return <p className="chart-empty">No sources were saved for this run.</p>
  return (
    <ul className="sources">
      {rows.map(row => {
        const domain = host(row.source.url)
        return (
          <li key={row.source.url}>
            <Logo domain={domain} name={domain} />
            <div className="source-main">
              <a href={row.source.url} target="_blank" rel="noopener noreferrer">
                {row.source.title || domain}<ArrowUpRight size={13} aria-hidden="true" />
              </a>
              <span className="source-host">{domain}</span>
              <span className="source-meta">
                {METHODS[row.source.method]} · {[...row.roles].join(', ')} · {[...row.companies].join(', ')}
                {row.source.retrieved_at && <> · retrieved {displayDate(row.source.retrieved_at)}</>}
              </span>
            </div>
            <Chips ids={row.facts} numbers={numbers} />
          </li>
        )
      })}
    </ul>
  )
}

function Panel({ id, icon, title, meta, open, onToggle, children }: {
  id: PanelId; icon: ReactNode; title: string; meta: string; open: boolean; onToggle: () => void; children: ReactNode
}) {
  const [mounted, setMounted] = useState(open)
  useEffect(() => { if (open) setMounted(true) }, [open])
  return (
    <section id={'panel-' + id} className={'panel' + (open ? ' is-open' : '')}>
      <h2>
        <button className="panel-head" aria-expanded={open} aria-controls={'panel-' + id + '-body'} onClick={onToggle}>
          <span className="panel-icon" aria-hidden="true">{icon}</span>
          <span className="panel-title">{title}<small>{meta}</small></span>
          <ChevronDown size={20} className="panel-chevron" aria-hidden="true" />
        </button>
      </h2>
      <div id={'panel-' + id + '-body'} className="panel-body" inert={!open}>
        <div className="panel-inner">{mounted && <div className="panel-content">{children}</div>}</div>
      </div>
    </section>
  )
}

function PlanCard({ project, data, onOpen }: { project: Project; data: Orchestration | null; onOpen: () => void }) {
  const sections = data?.plan?.sections
  const actions = sections ? TIMELINE.reduce((total, [key]) => total + sections[key].length, 0) : 0
  return (
    <article className="feature feature-plan">
      <div className="feature-visual" aria-hidden="true">
        <ol className="mini-timeline">{TIMELINE.map(([key, label]) => (
          <li key={key}><span />{label}<b>{sections ? sections[key].length : '·'}</b></li>
        ))}</ol>
      </div>
      <div className="feature-body">
        <span className="feature-icon"><FileText size={18} aria-hidden="true" /></span>
        <h2>Launch plan</h2>
        <p>{project.plan
          ? `Revision ${project.plan.revision}: ${actions || 'the'} actions from before launch to day 90, with budget, experiments and KPIs.`
          : project.status === 'running' ? 'The Planner writes it once the analysis is done.' : 'No launch plan was saved for this run.'}</p>
        <div className="feature-actions">
          <button className="secondary" onClick={onOpen} disabled={!project.plan}>Read the plan<ArrowRight size={16} aria-hidden="true" /></button>
          {project.plan && <a className="ghost-link" href={'/api/projects/' + encodeURIComponent(project.id) + '/plan.md'}>
            <Download size={15} aria-hidden="true" />Download (.md)</a>}
        </div>
      </div>
    </article>
  )
}

function MvpCard({ project, state, onOpen }: { project: Project; state: PrototypeState; onOpen: () => void }) {
  const { preview, building, failure, canBuild, reportReady, generate, subtitle } = state
  const site = preview?.status === 'ready' ? preview.site : null
  return (
    <article className={'feature feature-mvp' + (building ? ' is-building' : '')}>
      <div className="feature-visual" aria-hidden="true">
        <div className={'mini-browser' + (site ? ' theme-' + site.theme : '')}>
          <div className="mini-bar"><i /><i /><i /><span>{site ? site.name : 'your-mvp.site'}</span></div>
          {site ? <div className="mini-page"><strong>{site.headline}</strong><em>{site.action_label}</em></div>
            : <div className="mini-page mini-skeleton"><span /><span /><span /><em /></div>}
        </div>
      </div>
      <div className="feature-body">
        <span className="codex-chip"><CodexMark size={16} />{project.mode === 'live' ? 'Built with Codex' : 'Codex in live mode'}</span>
        <h2>MVP website</h2>
        <p role="status">{site ? `${site.name} is ready: a landing page built from this research to test demand.`
          : building ? (project.mode === 'live' ? 'Codex is writing your landing page from the sourced findings and market gap…' : 'Building the demo landing page…')
          : failure ? failure
          : reportReady && canBuild ? 'Codex turns this research into a landing page with an offer, FAQ and signup, ready to test demand.'
          : subtitle}</p>
        <div className="feature-actions">
          {site ? <button className="primary" onClick={onOpen}>Open the website<ArrowRight size={17} aria-hidden="true" /></button>
            : <button className="primary" disabled={building || !reportReady || !canBuild} onClick={() => { generate(); onOpen() }}>
              {building ? <><LoaderCircle size={17} className="spin" aria-hidden="true" />Building…</> : <>Generate MVP website<ArrowRight size={17} aria-hidden="true" /></>}
            </button>}
        </div>
      </div>
    </article>
  )
}

export function ProjectPage({ project, config }: { project: Project; config: Config }) {
  const [data, setData] = useState<Orchestration | null>(null)
  const [error, setError] = useState('')
  const [open, setOpen] = useState<Set<PanelId>>(() => new Set(['summary']))
  const [planVersion, setPlanVersion] = useState(0)      // bumped when the chat appends a plan revision
  const [mapData, setMapData] = useState<MapData | null>(null)
  const [area, setArea] = useState<number | null>(null)
  const selectArea = useCallback((index: number) => setArea(index), [])
  const numbers = useMemo(() => factNumbers(project), [project])
  const sources = useMemo(() => collectSources(project), [project])
  const prototype = usePrototype(project, config)
  const running = project.status === 'running'

  useEffect(() => {
    const controller = new AbortController()
    api<Orchestration>('/projects/' + encodeURIComponent(project.id) + '/orchestration', { signal: controller.signal })
      .then(result => { setData(result); setError('') })
      .catch(failure => { if (!controller.signal.aborted) setError(readableError(failure)) })
    return () => controller.abort()
  }, [project.id, project.status, project.plan?.revision, planVersion])

  useEffect(() => {
    if (project.status === 'running') return
    const controller = new AbortController()
    api<MapData>('/projects/' + encodeURIComponent(project.id) + '/map', { signal: controller.signal })
      .then(setMapData).catch(() => { if (!controller.signal.aborted) setMapData(null) })
    return () => controller.abort()
  }, [project.id, project.status, project.plan?.revision, planVersion])

  function toggle(id: PanelId) {
    setOpen(current => {
      const next = new Set(current)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  function show(id: PanelId, then?: () => void) {
    setOpen(current => new Set(current).add(id))
    setTimeout(() => {
      if (then) then()
      else document.getElementById('panel-' + id)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    }, 80)
  }

  const reveal = (fact: number) => show('competitors', () => openFact(fact))
  const plan = data?.plan?.sections
  const loading = !data && !error
  const strategy = data?.strategy
  const analysis = data?.analysis
  const gap = strategy?.gap ?? project.analysis?.gap ?? null
  const market = marketFacts(project)
  const site = prototype.preview?.status === 'ready' ? prototype.preview.site : null
  const pinned = project.companies.filter(company => company.pin).length

  return (
    <RevealFact.Provider value={reveal}>
      <article className="project" aria-labelledby="project-title">
        <a className="back-link" href="#/library"><ArrowLeft size={15} aria-hidden="true" />Research library</a>
        <Constellation project={project} />
        <header className="project-head">
          <p className="report-meta"><MapPin size={14} aria-hidden="true" />{project.location}
            <StatusPill status={project.status} />{project.mode === 'demo' && <DemoBadge />}
            <time dateTime={project.created_at}>{displayDate(project.created_at)}</time></p>
          <h1 id="project-title">{reportTitle(project)}</h1>
          <p className="project-request">Your request: “{project.idea}” in {project.location}</p>
          {project.mode === 'demo' && <p className="report-note">Demonstration data only. Competitors, prices and reviews may be fictional fixtures; this is not live market research.</p>}
          {running && <p className="project-running">Agents are still working. This page fills in as findings are saved.
            <a className="ghost-link" href={'#/projects/' + project.id}>Watch on the dashboard<ArrowRight size={14} aria-hidden="true" /></a></p>}
          {!running && project.message && project.status !== 'complete' && <p className="project-running">{project.message}</p>}
        </header>

        <div className="features">
          <LiquidMetalHover><PlanCard project={project} data={data} onOpen={() => show('plan')} /></LiquidMetalHover>
          <LiquidMetalHover><MvpCard project={project} state={prototype} onOpen={() => show('mvp')} /></LiquidMetalHover>
        </div>

        <section className="project-ask" aria-labelledby="ask-title">
          <div className="ask-head">
            <span className="panel-icon" aria-hidden="true"><MessagesSquare size={18} /></span>
            <div><h2 id="ask-title">Ask about this project</h2>
              <p>Answers cite saved evidence. Nothing is added to the plan unless you ask.</p></div>
          </div>
          <div className="project-chat"><ProjectChat project={project} onPlanChanged={() => setPlanVersion(version => version + 1)} /></div>
        </section>

        <div className="panels">
          <Panel id="summary" icon={<Layers size={18} />} title="Summary" open={open.has('summary')} onToggle={() => toggle('summary')}
            meta={gap ? 'Executive summary, market gap and strategy' : 'Executive summary and strategy'}>
            {error && <p className="chart-empty" role="alert">{error}</p>}
            <div className="summary">
              <div className="summary-main">
                {plan?.executive_summary.length ? <Claims items={plan.executive_summary} numbers={numbers} />
                  : <p className="chart-empty">{loading ? 'Loading the summary…' : running ? 'The summary appears when the Planner finishes.' : 'No launch plan was saved for this run.'}</p>}
              </div>
              <div className="summary-side">
                {gap && <Block title="Market gap"><p className="lead">{gap.text}</p><Chips ids={gap.fact_ids} numbers={numbers} /></Block>}
                {strategy?.positioning && <Block title="Positioning"><p className="lead">{strategy.positioning.text}</p><Chips ids={strategy.positioning.fact_ids} numbers={numbers} /></Block>}
                {!strategy && project.analysis?.recommendations.length ? <Block title="What to test first">
                  <Points items={project.analysis.recommendations} numbers={numbers} /></Block> : null}
              </div>
            </div>
            {strategy && (strategy.how_to_compete.length > 0 || strategy.options.length > 0) && <div className="blocks">
              {strategy.how_to_compete.length > 0 && <Block title="How to compete"><Points items={strategy.how_to_compete} numbers={numbers} /></Block>}
              {strategy.options.length > 0 && <Block title="Options">
                <ul className="claims">{strategy.options.map(option => <li key={option.name}>
                  <p><strong>{option.name}.</strong> {option.rationale}</p>
                  <div className="claim-meta"><small>{option.conditions}</small><Chips ids={option.fact_ids} numbers={numbers} /></div>
                </li>)}</ul>
              </Block>}
              {strategy.counterevidence.length > 0 && <Block title="Evidence against"><Points items={strategy.counterevidence} numbers={numbers} /></Block>}
              {strategy.assumptions.length > 0 && <Block title="Assumptions to check"><ul className="plain">{strategy.assumptions.map(item => <li key={item}>{item}</li>)}</ul></Block>}
            </div>}
            <p className="analysis-note">Strategy and plan are hypotheses drawn from the saved findings, not observed market facts.</p>
          </Panel>

          <Panel id="map" icon={<MapIcon size={18} />} title="Map" open={open.has('map')} onToggle={() => toggle('map')}
            meta={`${project.companies.filter(company => company.pin).length} competitors pinned · ${mapData?.areas.length ?? 0} suggested area${mapData?.areas.length === 1 ? '' : 's'}${mapData?.target ? ' · ' + mapData.location + ' outlined' : ''}`}>
            <div className="map-legend" aria-hidden="true">
              <span><i className="legend-target" />Your target area</span>
              <span><i className="legend-area" />Suggested area</span>
              <span><i className="legend-pin" />Competitor</span>
            </div>
            <MapBoundary key={JSON.stringify(mapData?.areas.map(item => item.place?.bbox) ?? [])}>
              <MarketMap companies={project.companies} config={config} data={mapData} selected={area} onSelect={selectArea} />
            </MapBoundary>
            {mapData && !mapData.geocoding && <p className="map-note">{project.mode === 'demo'
              ? 'Demo mode never looks places up, so only fixture pins are shown. Live research places your target area and suggested areas.'
              : 'Place lookup is off. Set GEOCODER_URL and GEOCODER_USER_AGENT on the server to outline your target area and place suggestions.'}</p>}
            {mapData?.geocoding && !mapData.target && mapData.location && <p className="map-note">“{mapData.location}” was not found on OpenStreetMap, so suggested areas cannot be placed.</p>}
            <h3 className="areas-title">Where to consider opening</h3>
            {mapData?.areas.length ? <ul className="areas">{mapData.areas.map((item, index) => (
              <li key={item.name} className={area === index ? 'is-selected' : ''}>
                <button className="area-letter" onClick={() => selectArea(index)} disabled={!item.place}
                  aria-label={item.place ? `Show ${item.name} on the map` : `${item.name} is not on the map`}>{AREA_LETTERS[index]}</button>
                <div>
                  <strong>{item.name}</strong>
                  <p>{item.rationale}</p>
                  <p className="area-verify"><span>Verify first</span>{item.conditions}</p>
                  <div className="claim-meta">
                    <span className="basis basis-recommendation">Suggestion</span>
                    <Chips ids={item.fact_ids} numbers={numbers} />
                    {item.place ? <a className="source-link" href={item.place.source.url} target="_blank" rel="noopener noreferrer">
                      Approximate area on OpenStreetMap<ArrowUpRight size={12} aria-hidden="true" /></a>
                      : <small>Not found on the map</small>}
                  </div>
                </div>
              </li>
            ))}</ul> : <p className="chart-empty">{project.mode === 'demo'
              ? 'Demo fixtures contain no neighbourhood evidence, so no specific areas are suggested.'
              : 'No specific areas were suggested: the business may be online, the evidence too thin, or the research ran before this feature. Run new research to get suggestions.'}</p>}
            <p className="analysis-note">Suggested areas are hypotheses from the Strategist, tied to saved findings. No footfall, rent or demographic data was collected.</p>
          </Panel>

          <Panel id="market" icon={<BarChart3 size={18} />} title="Market data" open={open.has('market')} onToggle={() => toggle('market')}
            meta={`${market.prices.length} prices · ${market.ratings.length} ratings · ${project.companies.length} competitors compared`}>
            <Charts project={project} />
            {analysis && <div className="blocks">
              {analysis.comparisons.length > 0 && <Block title="Comparisons"><Points items={analysis.comparisons} numbers={numbers} /></Block>}
              {analysis.segments.length > 0 && <Block title="Customer segments"><Points items={analysis.segments} numbers={numbers} /></Block>}
              {analysis.demand_signals.length > 0 && <Block title="Demand signals"><Points items={analysis.demand_signals} numbers={numbers} /></Block>}
              {analysis.conflicts.length > 0 && <Block title="Conflicting evidence"><Points items={analysis.conflicts} numbers={numbers} /></Block>}
              {analysis.missing_data.length > 0 && <Block title="Still unknown"><ul className="plain">{analysis.missing_data.map(item => <li key={item}>{item}</li>)}</ul></Block>}
            </div>}
          </Panel>

          <Panel id="plan" icon={<Route size={18} />} title="Launch plan" open={open.has('plan')} onToggle={() => toggle('plan')}
            meta={data?.plan ? `Revision ${data.plan.revision} · ${displayDate(data.plan.created_at)} · before launch to 90 days` : 'Not written yet'}>
            {!plan ? <p className="chart-empty">{loading ? 'Loading the launch plan…' : running ? 'The Planner writes the launch plan after the analysis.' : 'No launch plan was saved for this run.'}</p> : <>
              <div className="timeline">{TIMELINE.map(([key, title]) => (
                <div key={key} className="timeline-step"><h3>{title}</h3>
                  {plan[key].length ? <Claims items={plan[key]} numbers={numbers} /> : <p className="chart-empty">Nothing planned.</p>}</div>
              ))}</div>
              <div className="blocks">
                {PLAN_SECTIONS.filter(([key]) => plan[key].length).map(([key, title]) => (
                  <Block key={key} title={title}><Claims items={plan[key]} numbers={numbers} /></Block>
                ))}
              </div>
              {plan.budget.length > 0 && <Block title="Startup budget categories" wide>
                <table className="budget"><thead><tr><th>Category</th><th>What drives it</th><th>Scenario (assumption)</th></tr></thead>
                  <tbody>{plan.budget.map(line => <tr key={line.category}><td>{line.category}</td><td>{line.driver}</td><td>{line.scenario ?? 'Unknown'}</td></tr>)}</tbody>
                </table>
              </Block>}
              {plan.experiments.length > 0 && <Block title="Validation experiments" wide>
                <ul className="experiments">{plan.experiments.map(item => <li key={item.name}>
                  <strong>{item.name}</strong>
                  <p><span>Hypothesis</span>{item.hypothesis}</p>
                  <p><span>Method</span>{item.method}</p>
                  <p><span>Success looks like</span>{item.success_metric}</p>
                  <Chips ids={item.fact_ids} numbers={numbers} />
                </li>)}</ul>
              </Block>}
              {plan.open_questions.length > 0 && <Block title="Open questions" wide><ul className="plain">{plan.open_questions.map(item => <li key={item}>{item}</li>)}</ul></Block>}
              {(data?.plan?.research_notes?.length ?? 0) > 0 && <Block title="Supplemental research notes" wide>
                <p className="analysis-note">Added from the project chat. These are chat answers, not verified competitor findings; a web note is an unverified hypothesis until its source is checked.</p>
                <ul className="experiments notes">{data!.plan!.research_notes!.map(note => <li key={note.message_id}>
                  <strong>{note.question}</strong>
                  <p><span>{note.basis === 'web_research' ? 'Web research note (unverified hypothesis)' : 'Summary of saved findings'}</span>{note.text}</p>
                  <p className="note-sources">{note.citations.map(citation => <a key={citation.type + citation.id} href={citation.url} target="_blank" rel="noopener noreferrer">{citation.label} · {citation.title || 'source'}</a>)}
                    <small>added {displayDate(note.added_at)}</small></p>
                </li>)}</ul>
              </Block>}
            </>}
          </Panel>

          <Panel id="competitors" icon={<Users size={18} />} title="Competitors" open={open.has('competitors')} onToggle={() => toggle('competitors')}
            meta={`${project.companies.length} competitors · ${factCount(project)} findings · ${pinned} on the map`}>
            {project.companies.length ? <Findings project={project} config={config} />
              : <p className="chart-empty">{running ? 'Competitors appear as the Scout finds them.' : 'No competitors were saved for this run.'}</p>}
          </Panel>

          <Panel id="sources" icon={<Globe2 size={18} />} title="Sources" open={open.has('sources')} onToggle={() => toggle('sources')}
            meta={`${sources.length} sources across ${new Set(sources.map(row => host(row.source.url))).size} websites`}>
            <p className="sources-note">Every page the agents used. A search result is not proof that the page was opened or the claim verified; open each one to check it.</p>
            <Sources rows={sources} numbers={numbers} />
          </Panel>

          <Panel id="mvp" icon={<PanelsTopLeft size={18} />} title="MVP website" open={open.has('mvp')} onToggle={() => toggle('mvp')}
            meta={site ? `Ready · ${site.name}` : prototype.building ? 'Building…' : 'Not generated yet'}>
            <div className="project-mvp"><PrototypePanel project={project} state={prototype} /></div>
          </Panel>
        </div>
      </article>
    </RevealFact.Provider>
  )
}
