import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { ArrowDown, ArrowRight, ArrowUpRight, Check, LoaderCircle, MapPin, Search } from 'lucide-react'
import { api, readableError } from './api'
import type { Config, Project, ProjectSummary } from './api'
import { NeuralBrain } from './NeuralBrain'
import type { Stage } from './NeuralBrain'
import { factCount, host, projectStage, sourceCount } from './ui'

const ORDER = ['qualify', 'scout', 'research', 'analysis', 'strategy', 'plan'] as const
type AgentKey = typeof ORDER[number]
type AgentState = 'standby' | 'working' | 'done' | 'stopped'

const AGENTS: { key: AgentKey; name: string; role: string }[] = [
  { key: 'qualify', name: 'Qualifier', role: 'Clarifies the idea and its constraints' },
  { key: 'scout', name: 'Scout', role: 'Finds up to five competitors on the web' },
  { key: 'research', name: 'Researchers', role: 'Check offerings, prices and review evidence' },
  { key: 'analysis', name: 'Analyst', role: 'Compares the saved evidence' },
  { key: 'strategy', name: 'Strategist', role: 'Develops a positioning hypothesis' },
  { key: 'plan', name: 'Planner', role: 'Writes the detailed launch plan' },
]
const ON_DEMAND = [
  { name: 'Watcher', role: 'Checks known competitors for changes' },
  { name: 'Upgrader', role: 'Fills missing or stale evidence' },
]
const EXAMPLES = {
  demo: [{ query: 'A hands-on design workshop gallery in New York City', label: 'Design workshop gallery in New York' }],
  live: [
    { query: 'I want to open a specialty coffee shop in Paris 17e', label: 'Coffee shop in Paris 17e' },
    { query: 'A dating app for young professionals in Paris', label: 'Dating app in Paris' },
  ],
}

const MIN_DWELL = 2400
const running = (stage: Stage) => stage === 'scout' || stage === 'research' || stage === 'analysis'

/** Holds each visible research stage long enough to read; the data itself is never delayed. */
function usePacedStage(actual: Stage, key: string | null) {
  const [shown, setShown] = useState(actual)
  const since = useRef(performance.now())
  const keyRef = useRef(key)
  useEffect(() => {
    if (keyRef.current !== key) {
      keyRef.current = key
      since.current = performance.now()
      setShown(actual)
      return
    }
    if (actual === shown) return
    const wait = running(shown) ? Math.max(0, MIN_DWELL - (performance.now() - since.current)) : 0
    const timer = setTimeout(() => { since.current = performance.now(); setShown(actual) }, wait)
    return () => clearTimeout(timer)
  }, [actual, shown, key])
  return shown
}

function agentState(key: AgentKey, _shown: Stage, project: Project | null): AgentState {
  if (!project) return 'standby'
  const stages = project.events.map(event => event.stage === 'draft' ? 'plan' : event.stage)
  const seen = ORDER.filter(stage => stages.includes(stage))
  const last = [...stages].reverse().find(stage => ORDER.includes(stage as AgentKey)) as AgentKey | undefined
  if (project.outcome === 'needs_input') return key === 'qualify' ? 'stopped' : 'standby'
  if (project.status === 'running') {
    const active = ORDER.indexOf(last ?? 'qualify')
    const index = ORDER.indexOf(key)
    return index < active ? 'done' : index === active ? 'working' : 'standby'
  }
  if (!seen.includes(key)) return 'standby'
  return last === key && project.status !== 'complete' && !project.plan ? 'stopped' : 'done'
}

function agentDetail(key: AgentKey, state: AgentState, project: Project | null) {
  if (!project || state === 'standby') return null
  if (state === 'stopped') return 'Stopped'
  const companies = project.companies.length
  if (key === 'scout') return state === 'working' ? 'Searching the market' : `${companies} competitor${companies === 1 ? '' : 's'}`
  if (key === 'research') {
    const done = project.companies.filter(company => company.status !== 'pending').length
    return state === 'working' ? `${done} of ${companies} checked` : `${factCount(project)} findings`
  }
  if (key === 'qualify') return state === 'working' ? 'Understanding your idea' : 'Brief ready'
  if (key === 'strategy') return state === 'working' ? 'Testing the market hypothesis' : 'Strategy saved'
  if (key === 'plan') return state === 'working' ? 'Writing the launch plan' : 'Launch plan saved'
  return state === 'working' ? 'Weighing the findings' : 'Analysis saved'
}

function Agents({ shown, project }: { shown: Stage; project: Project | null }) {
  const [now, setNow] = useState(Date.now())
  const active = project?.status === 'running'
  useEffect(() => {
    if (!active) return
    const timer = setInterval(() => setNow(Date.now()), 100)
    return () => clearInterval(timer)
  }, [active])
  const started = project ? new Date(project.created_at).getTime() : 0
  const ended = project && !active ? new Date(project.events.at(-1)?.at ?? project.created_at).getTime() : now
  const stats = [
    { label: 'competitors', value: project?.companies.length ?? 0 },
    { label: 'findings', value: project ? factCount(project) : 0 },
    { label: 'sources', value: project ? sourceCount(project) : 0 },
    { label: 'elapsed', value: project ? ((ended - started) / 1000).toFixed(1) + 's' : '0.0s' },
  ]
  return (
    <aside className="agents" aria-labelledby="agents-title">
      <h2 id="agents-title" className="panel-title">Agents</h2>
      <ul className="agent-list">
        {AGENTS.map(agent => {
          const state = agentState(agent.key, shown, project)
          const detail = agentDetail(agent.key, state, project)
          return (
            <li key={agent.key} className={'agent agent-' + agent.key + ' is-' + state}>
              <span className="agent-dot" aria-hidden="true" />
              <div>
                <strong>{agent.name}</strong>
                <span className="agent-role">{agent.role}</span>
                {detail && <span className="agent-detail">
                  {state === 'working' && <LoaderCircle size={12} className="spin" aria-hidden="true" />}
                  {state === 'done' && <Check size={12} aria-hidden="true" />}
                  {detail}
                </span>}
              </div>
              <span className="sr-only">{state}</span>
            </li>
          )
        })}
        {ON_DEMAND.map(agent => (
          <li key={agent.name} className="agent is-planned">
            <span className="agent-dot" aria-hidden="true" />
            <div><strong>{agent.name}</strong><span className="agent-role">{agent.role}</span></div>
            <span className="planned-tag">On demand</span>
          </li>
        ))}
      </ul>
      <dl className="stats">
        {stats.map(stat => <div key={stat.label}><dt>{stat.label}</dt><dd>{stat.value}</dd></div>)}
      </dl>
    </aside>
  )
}

const stageNames: Record<string, string> = { qualify: 'Qualifier', scout: 'Scout', research: 'Researchers', analysis: 'Analyst', strategy: 'Strategist', draft: 'Planner', plan: 'Planner', outcome: 'Result' }

function LiveFeed({ project }: { project: Project | null }) {
  const facts = project ? project.companies.flatMap(company => company.facts.map(fact => ({ fact, company: company.name })))
    .sort((a, b) => b.fact.id - a.fact.id).slice(0, 24) : []
  return (
    <aside className="feed" aria-labelledby="feed-title">
      <h2 id="feed-title" className="panel-title">Live feed</h2>
      {!project ? (
        <p className="feed-empty">Nothing running. Every step your agents take will show up here, with its source.</p>
      ) : <>
        <ol className="feed-events" aria-live="polite">
          {[...project.events].reverse().map((event, index) => (
            <li key={event.id} className={'feed-event stage-' + event.stage} style={{ animationDelay: Math.min(index, 6) * 40 + 'ms' }}>
              <span className="feed-dot" aria-hidden="true" />
              <div>
                <span className="feed-meta">{stageNames[event.stage]} · <time dateTime={event.at}>
                  {new Date(event.at).toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit', second: '2-digit' })}</time></span>
                <p>{event.message}</p>
              </div>
            </li>
          ))}
        </ol>
        {facts.length > 0 && <>
          <h3 className="feed-subtitle">Findings with sources</h3>
          <ul className="feed-facts">
            {facts.map(({ fact, company }, index) => (
              <li key={fact.id} style={{ animationDelay: Math.min(index, 8) * 50 + 'ms' }}>
                <span className="feed-meta">{company} · {fact.kind}</span>
                <p>{fact.statement}</p>
                <a href={fact.source.url} target="_blank" rel="noopener noreferrer">
                  {host(fact.source.url)}<ArrowUpRight size={12} aria-hidden="true" />
                </a>
              </li>
            ))}
          </ul>
        </>}
      </>}
    </aside>
  )
}

function Composer({ config, busy, onCreated }: { config: Config | null; busy: boolean; onCreated: (id: string) => void }) {
  const [query, setQuery] = useState('')
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const unavailable = !config || (config.mode === 'live' && !config.live_configured)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError('')
    const parts = { idea: query.trim() }
    if (parts.idea.length < 5) return setError('Describe the business in a few more words.')
    setPending(true)
    try {
      const project = await api<{ id: string }>('/projects', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(parts),
      })
      setQuery('')
      onCreated(project.id)
    } catch (failure) {
      setError(readableError(failure))
    } finally {
      setPending(false)
    }
  }

  return (
    <div className="composer">
      <form className="ask" onSubmit={submit}>
        <Search size={19} className="ask-icon" aria-hidden="true" />
        <label className="sr-only" htmlFor="idea">Business idea and location</label>
        <input id="idea" className="ask-idea" value={query} onChange={event => { setQuery(event.target.value); setError('') }}
          maxLength={400} autoComplete="off" placeholder="Describe your business and where, e.g. “a coffee shop in Paris 17e”" />
        <button className="primary" disabled={pending || busy || unavailable}>
          {pending ? 'Starting…' : 'Run agents'}<ArrowRight size={17} aria-hidden="true" />
        </button>
      </form>
      <div className="ask-below">
        {error ? <p className="ask-error" role="alert">{error}</p>
          : config && unavailable ? <p className="ask-error" role="status">Live research needs <code>OPENAI_API_KEY</code> on the server.</p>
          : busy ? <p className="ask-note">A run is in progress. Agents take one market at a time.</p>
          : config && <div className="examples"><span>Try</span>
            {EXAMPLES[config.mode].map(example => (
              <button key={example.label} type="button" className="chip"
                onClick={() => { setQuery(example.query); setError('') }}>{example.label}</button>
            ))}
            {config.mode === 'demo' && <span className="ask-note">Demo uses fictional coffee/SaaS fixtures or saved museum examples; live search is off.</span>}
          </div>}
      </div>
    </div>
  )
}

function ClarificationPrompt({ project, onUpdated }: { project: Project; onUpdated: (id: string) => void }) {
  const [answers, setAnswers] = useState<Record<string, string>>({})
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setPending(true)
    setError('')
    try {
      await api('/projects/' + encodeURIComponent(project.id) + '/clarify', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(answers),
      })
      onUpdated(project.id)
    } catch (failure) { setError(readableError(failure)) }
    finally { setPending(false) }
  }
  return <form className="clarification-form" onSubmit={submit}>
    {(project.clarification ?? []).map(question => <label key={question.field}>
      {question.question}
      <input required maxLength={question.field === 'location' ? 160 : 400} value={answers[question.field] ?? ''}
        onChange={event => setAnswers({ ...answers, [question.field]: event.target.value })} />
    </label>)}
    {error && <p role="alert">{error}</p>}
    <button className="primary" disabled={pending}>{pending ? 'Resuming…' : 'Continue research'}</button>
  </form>
}

function Caption({ shown, project, activeId }: { shown: Stage; project: Project | null; activeId: string | null }) {
  let text = 'Your agents are on standby. Describe a business above to send them out.'
  if (project) {
    const companies = project.companies.length, facts = factCount(project)
    text = {
      idle: 'Loading research…',
      scout: 'The Scout is searching the web for competitors.',
      research: `Researchers are reading sources for ${companies} competitor${companies === 1 ? '' : 's'}.`,
      analysis: `The Analyst is weighing ${facts} saved finding${facts === 1 ? '' : 's'}.`,
      done: project.message ?? 'Research report is ready.',
      failed: project.message ?? 'Research stopped. Saved findings are available.',
    }[shown]
  }
  return (
    <div className="caption">
      <p aria-live="polite">{text}</p>
      {project && (shown === 'done' || shown === 'failed') && project.companies.length > 0 && (
        <a className="ghost-link" href="#report" onClick={event => {
          event.preventDefault()
          document.getElementById('report')?.scrollIntoView({ behavior: 'smooth' })
        }}>Read the report<ArrowDown size={15} aria-hidden="true" /></a>
      )}
      {!project && activeId && <a className="ghost-link" href={'#/projects/' + activeId}>Follow the run in progress<ArrowRight size={15} aria-hidden="true" /></a>}
    </div>
  )
}

export function Dashboard({ config, project, projectId, projects, onCreated }: {
  config: Config | null
  project: Project | null
  projectId: string | null
  projects: ProjectSummary[]
  onCreated: (id: string) => void
}) {
  const shown = usePacedStage(projectStage(project), projectId)
  const activeId = projects.find(row => row.status === 'running')?.id ?? null
  return (
    <section className="stage" aria-label="Research workspace">
      <NeuralBrain stage={shown} rings={project?.companies.length || 5} />
      <Agents shown={shown} project={project} />
      <div className="stage-center">
        <Composer config={config} busy={Boolean(activeId) || project?.status === 'running'} onCreated={onCreated} />
        {project && <p className="current">
          <span>{project.idea}</span><span className="current-location"><MapPin size={13} aria-hidden="true" />{project.location}</span>
        </p>}
        {project?.outcome === 'needs_input' && <ClarificationPrompt key={project.id} project={project} onUpdated={onCreated} />}
        <Caption shown={shown} project={project} activeId={activeId} />
      </div>
      <LiveFeed project={project} />
    </section>
  )
}
