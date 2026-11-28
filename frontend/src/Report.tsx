import { useCallback, useMemo, useState } from 'react'
import { ArrowLeft, ArrowUpRight, BookOpen, CheckCircle2, ChevronDown, Compass, MapPin, Radar, Search, Sparkles } from 'lucide-react'
import { CompetitorMap } from './CompetitorMap'
import type { Company, Config, Fact, Insight, Project, Source } from './api'
import { displayDate } from './api'
import { DemoBadge, StatusPill } from './Workspace'

const factLabels = { offering: 'Offering', location: 'Address', price: 'Price', rating: 'Rating' }
const sourceLabels = {
  web_open: 'Page opened by OpenAI web search', web_search: 'Reported by OpenAI web search',
  demo_fixture: 'Demo fixture source', geocode: 'Exact address match',
}

function SourceLink({ source, label }: { source: Source; label?: string }) {
  return <a className="source-link" href={source.url} target="_blank" rel="noopener noreferrer">
    {label ?? source.title ?? new URL(source.url).hostname}<ArrowUpRight size={13} aria-hidden="true" />
  </a>
}

function AnalysisNote({ insight, indices, openFact }: {
  insight: Insight; indices: Map<number, number>; openFact: (id: number) => void
}) {
  return <>
    <p>{insight.text}</p>
    <div className="evidence-references" aria-label="Supporting findings">
      {[...new Set(insight.fact_ids)].filter(id => indices.has(id)).map(id => (
        <button key={id} className="fact-chip" onClick={() => openFact(id)}>Finding {indices.get(id)}</button>
      ))}
    </div>
  </>
}

function FactRow({ fact, number }: { fact: Fact; number: number }) {
  return (
    <li className="fact" id={'fact-' + fact.id} tabIndex={-1}>
      <div className="fact-body"><span className="fact-type">{factLabels[fact.kind]} · Finding {number}</span>
        <strong>{fact.statement}</strong><p>{fact.evidence_note}</p>
      </div>
      <div className="fact-source">
        <SourceLink source={fact.source} />
        <span>{sourceLabels[fact.source.method]}</span>
        {fact.observed_date && <span>Source date {fact.observed_date}</span>}
        {fact.source.retrieved_at && <time dateTime={fact.source.retrieved_at}>Retrieved {displayDate(fact.source.retrieved_at)}</time>}
      </div>
    </li>
  )
}

function CompetitorCard({ company, index, selected, indices, onSelect }: {
  company: Company; index: number; selected: boolean; indices: Map<number, number>; onSelect: () => void
}) {
  const hasLocation = company.facts.some(fact => fact.kind === 'location')
  return (
    <article className={'card competitor' + (selected ? ' competitor-selected' : '')} id={'competitor-' + company.id}>
      <div className="competitor-heading">
        <span className="competitor-number" aria-hidden="true">{index + 1}</span>
        <div className="competitor-name"><h3>{company.name}</h3><a href={company.website} target="_blank" rel="noopener noreferrer">
          {company.domain}<ArrowUpRight size={13} aria-hidden="true" />
        </a></div>
        {company.pin ? <button className="secondary locate" onClick={onSelect} aria-pressed={selected}>
          <MapPin size={15} aria-hidden="true" />Show on map
        </button> : <span className="location-unknown"><MapPin size={15} />{hasLocation ? 'Coordinates unverified' : 'Location unverified'}</span>}
      </div>
      {company.facts.length > 0 ? <>
        <ul className="facts">{company.facts.map(fact => <FactRow key={fact.id} fact={fact} number={indices.get(fact.id) ?? 0} />)}</ul>
        <div className="missing-facts">
          {!company.facts.some(fact => fact.kind === 'price') && <span>Price unknown</span>}
          {!company.facts.some(fact => fact.kind === 'rating') && <span>Rating unknown</span>}
        </div>
      </> : <p className="no-facts">{company.status === 'pending' ? 'Competitor research is pending.' : 'No eligible findings were saved.'}</p>}
      <div className="competitor-footer">
        <SourceLink source={company.discovery} label="Discovery source" />
        {company.pin && <SourceLink source={company.pin.source} label="Coordinate source" />}
      </div>
    </article>
  )
}

function Progress({ project }: { project: Project }) {
  const latest = project.events.at(-1)
  const stages = [
    { key: 'scout', title: 'Scout market', icon: Search },
    { key: 'research', title: 'Check sources', icon: BookOpen },
    { key: 'analysis', title: 'Write analysis', icon: Sparkles },
  ] as const
  return (
    <section className="card progress-card" aria-labelledby="progress-title">
      <div className="section-title"><h2 id="progress-title">Research activity</h2><StatusPill status={project.status} /></div>
      <ol className="stage-list">
        {stages.map(({ key, title, icon: Icon }, index) => {
          const active = project.status === 'running' && latest?.stage === key
          const started = project.events.some(event => event.stage === key)
          const done = started && (project.status === 'complete' || stages.slice(index + 1).some(stage =>
            project.events.some(event => event.stage === stage.key)))
          return <li key={key} className={active ? 'stage-active' : done ? 'stage-done' : ''}>
            {done ? <CheckCircle2 size={17} aria-hidden="true" /> : <Icon size={17} aria-hidden="true" />}
            {title}<span className="sr-only">{active ? ' in progress' : done ? ' complete' : ''}</span>
          </li>
        })}
      </ol>
      <p className="progress-latest" aria-live="polite">{latest?.message}</p>
      <details>
        <summary><ChevronDown size={15} aria-hidden="true" />Activity log</summary>
        <ol className="events">{project.events.map(event => <li key={event.id}>
          <time dateTime={event.at}>{new Date(event.at).toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit', second: '2-digit' })}</time>
          <span>{event.message}</span>
        </li>)}</ol>
      </details>
    </section>
  )
}

export function Report({ project, config }: { project: Project; config: Config }) {
  const [selection, setSelection] = useState<number | null>(null)
  const indices = useMemo(() => new Map(project.companies.flatMap(company => company.facts).map((fact, i) => [fact.id, i + 1])),
    [project.companies])
  const selectFromMap = useCallback((id: number) => {
    setSelection(id)
    document.getElementById('competitor-' + id)?.scrollIntoView({ block: 'nearest' })
  }, [])
  const pinned = useMemo(() => project.companies.filter(company => company.pin), [project.companies])

  function openFact(id: number) {
    const fact = document.getElementById('fact-' + id)
    fact?.focus({ preventScroll: true })
    fact?.scrollIntoView({ block: 'center' })
  }

  function showMap(id: number) {
    setSelection(id)
    document.getElementById('map-title')?.scrollIntoView({ block: 'nearest' })
  }

  return (
    <div className="report">
      <a className="back" href="#/"><ArrowLeft size={16} aria-hidden="true" />New market research</a>
      <header className="report-heading">
        <div className="report-meta"><MapPin size={16} aria-hidden="true" />{project.location}
          {project.mode === 'demo' && <DemoBadge />}</div>
        <h1>{project.idea}</h1>
        {project.mode === 'demo' && <p>Demo fixture market · New York City museums</p>}
      </header>
      <Progress project={project} />
      {project.analysis && (
        <section className="card analysis-card" aria-labelledby="analysis-title">
          <div className="card-heading">
            <div className="icon-box"><Radar size={20} /></div>
            <div><h2 id="analysis-title">Market analysis</h2><p>Hypotheses drawn from the saved findings.</p></div>
          </div>
          <div className="analysis-content">
            {project.analysis.gap && <div><h3>Potential market gap</h3>
              <AnalysisNote insight={project.analysis.gap} indices={indices} openFact={openFact} /></div>}
            {project.analysis.recommendations.length > 0 && <div><h3>What to test first</h3><ol>
              {project.analysis.recommendations.map((item, index) => (
                <li key={index}><AnalysisNote insight={item} indices={indices} openFact={openFact} /></li>
              ))}
            </ol></div>}
          </div>
        </section>
      )}
      {project.companies.length > 0 && <>
        <CompetitorMap companies={project.companies} config={config} selected={selection} onSelect={selectFromMap} />
        <section aria-labelledby="competitors-title">
          <div className="section-title standalone-title">
            <h2 id="competitors-title">Competitor findings</h2><p>{indices.size} findings · {pinned.length} mapped</p>
          </div>
          <p className="evidence-copy">Open each source to check the reported finding in context.</p>
          <div className="competitor-list">{project.companies.map((company, index) => (
            <CompetitorCard key={company.id} company={company} index={index} selected={selection === company.id}
              indices={indices} onSelect={() => showMap(company.id)} />
          ))}</div>
        </section>
      </>}
      {project.status !== 'running' && project.companies.length === 0 && (
        <div className="card report-empty"><Compass size={21} /><p>No competitor findings were saved for this run.</p></div>
      )}
    </div>
  )
}
