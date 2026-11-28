import { useCallback, useMemo, useState } from 'react'
import { ArrowUpRight, MapPin } from 'lucide-react'
import { CompetitorMap } from './CompetitorMap'
import type { Company, Config, Fact, Insight, Project, Source } from './api'
import { displayDate } from './api'
import { DemoBadge, StatusPill } from './ui'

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
    <article className={'competitor' + (selected ? ' competitor-selected' : '')} id={'competitor-' + company.id}>
      <div className="competitor-heading">
        <span className="competitor-number" aria-hidden="true">{index + 1}</span>
        <div className="competitor-name"><h3>{company.name}</h3><a href={company.website} target="_blank" rel="noopener noreferrer">
          {company.domain}<ArrowUpRight size={13} aria-hidden="true" />
        </a></div>
        {company.pin ? <button className="ghost-link locate" onClick={onSelect} aria-pressed={selected}>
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
    <article className="report" id="report" aria-labelledby="report-title">
      <header className="report-head">
        <p className="report-meta"><MapPin size={14} aria-hidden="true" />{project.location}
          <StatusPill status={project.status} />{project.mode === 'demo' && <DemoBadge />}</p>
        <h1 id="report-title">{project.idea}</h1>
        {project.mode === 'demo' && <p className="report-note">Demonstration data only. Competitors, prices and reviews may be fictional fixtures; this is not live market research.</p>}
        {project.plan && <p className="report-note"><a className="ghost-link" href={'/api/projects/' + encodeURIComponent(project.id) + '/plan.md'}>
          Download launch plan · revision {project.plan.revision}
        </a></p>}
      </header>
      {project.analysis && (project.analysis.gap || project.analysis.recommendations.length > 0) && (
        <section className="analysis" aria-labelledby="analysis-title">
          <h2 id="analysis-title" className="sr-only">Market analysis</h2>
          {project.analysis.gap && <div className="analysis-gap"><h3>Potential market gap</h3>
            <AnalysisNote insight={project.analysis.gap} indices={indices} openFact={openFact} /></div>}
          {project.analysis.recommendations.length > 0 && <div className="analysis-tests"><h3>What to test first</h3><ol>
            {project.analysis.recommendations.map((item, index) => (
              <li key={index}><AnalysisNote insight={item} indices={indices} openFact={openFact} /></li>
            ))}
          </ol></div>}
          <p className="analysis-note">A hypothesis drawn from the saved findings, not an observed market fact.</p>
        </section>
      )}
      <CompetitorMap companies={project.companies} config={config} selected={selection} onSelect={selectFromMap} />
      <section aria-labelledby="competitors-title" className="competitors">
        <div className="section-head">
          <h2 id="competitors-title">Competitor findings</h2>
          <p>{indices.size} findings · {pinned.length} mapped · open each source to check it in context</p>
        </div>
        <div className="competitor-list">{project.companies.map((company, index) => (
          <CompetitorCard key={company.id} company={company} index={index} selected={selection === company.id}
            indices={indices} onSelect={() => showMap(company.id)} />
        ))}</div>
      </section>
    </article>
  )
}
