import { useEffect, useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import { ArrowLeft, ArrowRight, Download, MapPin } from 'lucide-react'
import { api, displayDate, readableError } from './api'
import type { Claim, Config, Fact, Orchestration, Point, Project } from './api'
import { ProjectChat } from './ProjectChat'
import { PrototypePanel } from './PrototypePanel'
import { Findings, factNumbers, openFact } from './Report'
import { DemoBadge, StatusPill, factCount, sourceCount } from './ui'

const SECTIONS = [
  { id: 'summary', label: 'Summary' },
  { id: 'charts', label: 'Market data' },
  { id: 'plan', label: 'Launch plan' },
  { id: 'competitors', label: 'Competitors' },
  { id: 'mvp', label: 'MVP website' },
  { id: 'chat', label: 'Ask' },
]
const KIND_COLORS = { offering: 'var(--research)', price: 'var(--saffron)', rating: 'var(--analysis)', location: 'var(--scout)' }
const BASIS = { evidence: 'Evidence', recommendation: 'Recommendation', assumption: 'Assumption' }
const PLAN_SECTIONS = [
  ['target_users', 'Target users'], ['opportunity', 'Opportunity'], ['alternatives', 'What customers use today'],
  ['scope', 'Product or service scope'], ['distribution', 'Distribution'], ['pricing_logic', 'Pricing logic'],
  ['operations', 'Operations'], ['risks', 'Risks'], ['kpis', 'KPIs'],
] as const
const TIMELINE = [
  ['before_launch', 'Before launch'], ['first_week', 'First week'], ['days_30', '30 days'], ['days_60', '60 days'], ['days_90', '90 days'],
] as const

function scrollTo(id: string) {
  document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
}

function Chips({ ids, numbers }: { ids: number[]; numbers: Map<number, number> }) {
  const known = [...new Set(ids)].filter(id => numbers.has(id))
  if (!known.length) return null
  return <span className="chips">{known.map(id => (
    <button key={id} className="fact-chip" onClick={() => openFact(id)}>Finding {numbers.get(id)}</button>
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
  if (!rows.length) return <p className="chart-empty">{empty}</p>
  const max = Math.max(...rows.map(row => row.value)) || 1
  return <ul className="bars">{rows.map(row => (
    <li key={row.key}>
      <div className="bar-label"><span>{row.label}</span>{row.sub && <small>{row.sub}</small>}</div>
      <div className="bar-track"><span style={{ width: Math.max(3, row.value / max * 100) + '%', background: row.color }} /></div>
      {row.fact ? <button className="bar-value" onClick={() => openFact(row.fact!)}>{row.display}</button> : <span className="bar-value">{row.display}</span>}
    </li>
  ))}</ul>
}

function Charts({ project }: { project: Project }) {
  const facts = project.companies.flatMap(company => company.facts.map(fact => ({ fact, company: company.name })))
  const priced = facts.filter(({ fact }) => fact.kind === 'price' && fact.details?.amount != null && fact.details.currency)
  const currencies = new Map<string, number>()
  for (const { fact } of priced) currencies.set(fact.details!.currency!, (currencies.get(fact.details!.currency!) ?? 0) + 1)
  const currency = [...currencies].sort((a, b) => b[1] - a[1])[0]?.[0]
  const prices = priced.filter(({ fact }) => fact.details!.currency === currency)
    .sort((a, b) => b.fact.details!.amount! - a.fact.details!.amount!).slice(0, 10)
  const money = (fact: Fact) => new Intl.NumberFormat(undefined, { style: 'currency', currency: fact.details!.currency!, maximumFractionDigits: 2 })
    .format(fact.details!.amount!)
  const ratings = facts.filter(({ fact }) => fact.kind === 'rating' && fact.details?.score != null && fact.details.signal !== 'theme')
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

export function ProjectPage({ project, config }: { project: Project; config: Config }) {
  const [data, setData] = useState<Orchestration | null>(null)
  const [error, setError] = useState('')
  const [planVersion, setPlanVersion] = useState(0)      // bumped when the chat appends a plan revision
  const numbers = useMemo(() => factNumbers(project), [project])
  const running = project.status === 'running'

  useEffect(() => {
    const controller = new AbortController()
    api<Orchestration>('/projects/' + encodeURIComponent(project.id) + '/orchestration', { signal: controller.signal })
      .then(result => { setData(result); setError('') })
      .catch(failure => { if (!controller.signal.aborted) setError(readableError(failure)) })
    return () => controller.abort()
  }, [project.id, project.status, project.plan?.revision, planVersion])

  const plan = data?.plan?.sections
  const loading = !data && !error
  const strategy = data?.strategy
  const analysis = data?.analysis
  const gap = strategy?.gap ?? project.analysis?.gap ?? null
  const stats = [
    ['competitors', project.companies.length], ['findings', factCount(project)], ['sources', sourceCount(project)],
    ['plan revision', data?.plan?.revision ?? project.plan?.revision ?? '—'],
  ] as const

  return (
    <article className="project" aria-labelledby="project-title">
      <a className="back-link" href="#/library"><ArrowLeft size={15} aria-hidden="true" />Research library</a>
      <header className="project-head">
        <p className="report-meta"><MapPin size={14} aria-hidden="true" />{project.location}
          <StatusPill status={project.status} />{project.mode === 'demo' && <DemoBadge />}
          <time dateTime={project.created_at}>{displayDate(project.created_at)}</time></p>
        <h1 id="project-title">{project.idea}</h1>
        {project.mode === 'demo' && <p className="report-note">Demonstration data only. Competitors, prices and reviews may be fictional fixtures; this is not live market research.</p>}
        <div className="project-actions">
          <button className="primary" onClick={() => scrollTo('mvp')}>Generate MVP website<ArrowRight size={17} aria-hidden="true" /></button>
          {project.plan && <a className="secondary" href={'/api/projects/' + encodeURIComponent(project.id) + '/plan.md'}>
            <Download size={15} aria-hidden="true" />Download launch plan</a>}
        </div>
        {running && <p className="project-running">Agents are still working. This page fills in as findings are saved.
          <a className="ghost-link" href={'#/projects/' + project.id}>Watch on the dashboard<ArrowRight size={14} aria-hidden="true" /></a></p>}
        {!running && project.message && project.status !== 'complete' && <p className="project-running">{project.message}</p>}
      </header>

      <nav className="project-nav" aria-label="Project sections">
        {SECTIONS.map(section => <button key={section.id} onClick={() => scrollTo(section.id)}>{section.label}</button>)}
      </nav>

      <dl className="project-stats">
        {stats.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
      </dl>

      <section id="summary" className="project-section" aria-labelledby="summary-title">
        <h2 id="summary-title">Summary</h2>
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
      </section>

      <section id="charts" className="project-section" aria-labelledby="charts-title">
        <h2 id="charts-title">Market data</h2>
        <Charts project={project} />
        {analysis && <div className="blocks">
          {analysis.comparisons.length > 0 && <Block title="Comparisons"><Points items={analysis.comparisons} numbers={numbers} /></Block>}
          {analysis.segments.length > 0 && <Block title="Customer segments"><Points items={analysis.segments} numbers={numbers} /></Block>}
          {analysis.demand_signals.length > 0 && <Block title="Demand signals"><Points items={analysis.demand_signals} numbers={numbers} /></Block>}
          {analysis.conflicts.length > 0 && <Block title="Conflicting evidence"><Points items={analysis.conflicts} numbers={numbers} /></Block>}
          {analysis.missing_data.length > 0 && <Block title="Still unknown"><ul className="plain">{analysis.missing_data.map(item => <li key={item}>{item}</li>)}</ul></Block>}
        </div>}
      </section>

      <section id="plan" className="project-section" aria-labelledby="plan-title">
        <div className="section-head">
          <h2 id="plan-title">Launch plan</h2>
          {data?.plan && <p>Revision {data.plan.revision} · {displayDate(data.plan.created_at)}</p>}
        </div>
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
      </section>

      <section id="competitors" className="project-section" aria-label="Competitors and sources">
        {project.companies.length ? <Findings project={project} config={config} />
          : <p className="chart-empty">{running ? 'Competitors appear as the Scout finds them.' : 'No competitors were saved for this run.'}</p>}
      </section>

      <section id="mvp" className="project-section project-mvp" aria-labelledby="mvp-title">
        <div className="section-head"><h2 id="mvp-title">MVP website</h2><p>A landing page built from this research to test demand.</p></div>
        <PrototypePanel project={project} config={config} />
      </section>

      <section id="chat" className="project-section project-chat" aria-labelledby="chat-title">
        <div className="section-head"><h2 id="chat-title">Ask about this project</h2><p>Answers cite saved evidence. Nothing is added to the plan unless you ask.</p></div>
        <ProjectChat project={project} onPlanChanged={() => setPlanVersion(version => version + 1)} />
      </section>
    </article>
  )
}
