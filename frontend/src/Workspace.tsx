import { useState } from 'react'
import type { FormEvent } from 'react'
import { ArrowDownRight, ArrowRight, ArrowUpRight, FlaskConical, FolderOpen, ListTodo, MapPin, Search, Sparkles } from 'lucide-react'
import { api, displayDate, readableError } from './api'
import type { Config, ProjectSummary, Status } from './api'

export const statusLabels: Record<Status, string> = {
  running: 'In progress', complete: 'Ready', partial: 'Partial', failed: 'Failed', interrupted: 'Interrupted',
}

export function StatusPill({ status }: { status: Status }) {
  return <span className={'status status-' + status}><span />{statusLabels[status]}</span>
}

export function DemoBadge() {
  return <span className="demo-badge"><FlaskConical size={14} aria-hidden="true" /> Demo</span>
}

export function ProjectList({ projects, selected, pending, hasMore, onMore }: {
  projects: ProjectSummary[]
  selected?: string | null
  pending: boolean
  hasMore: boolean
  onMore: () => void
}) {
  return (
    <aside className="card project-list" id="projects" aria-labelledby="projects-title">
      <div className="card-heading library-heading">
        <div className="icon-box"><FolderOpen size={19} /></div>
        <div><h2 id="projects-title">Saved projects</h2><p>Pick up where you left off.</p></div>
      </div>
      {pending && projects.length === 0 ? <p className="list-state">Loading projects…</p> : null}
      {!pending && projects.length === 0 && (
        <div className="library-empty">
          <ListTodo size={24} aria-hidden="true" />
          <strong>No projects yet</strong>
          <p>Your research reports will appear here.</p>
        </div>
      )}
      {projects.length > 0 && (
        <ul className="saved-list">
          {projects.map(project => (
            <li key={project.id}>
              <a href={'#/projects/' + project.id} aria-current={selected === project.id ? 'page' : undefined}>
                <div className="saved-title"><strong>{project.idea}</strong><ArrowUpRight size={16} aria-hidden="true" /></div>
                <span className="saved-location"><MapPin size={13} aria-hidden="true" />{project.location}</span>
                <div className="saved-meta">
                  <StatusPill status={project.status} />
                  {project.mode === 'demo' && <DemoBadge />}
                  <time dateTime={project.created_at}>{displayDate(project.created_at)}</time>
                </div>
              </a>
            </li>
          ))}
        </ul>
      )}
      {hasMore && <button className="secondary more" onClick={onMore} disabled={pending}>Load more projects</button>}
    </aside>
  )
}

export function Workspace({ config, onCreated }: { config: Config | null; onCreated: (id: string) => void }) {
  const [idea, setIdea] = useState('')
  const [location, setLocation] = useState('')
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError('')
    if (idea.trim().length < 5 || location.trim().length < 2) {
      setError('Enter a business idea and a location to continue.')
      return
    }
    setPending(true)
    try {
      const project = await api<{ id: string }>('/projects', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ idea, location }),
      })
      onCreated(project.id)
    } catch (failure) {
      setError(readableError(failure))
    } finally {
      setPending(false)
    }
  }

  function fillSample() {
    setIdea('A hands-on design workshop gallery')
    setLocation('New York City, USA')
  }

  return (
    <section className="card composer" aria-labelledby="intake-title">
      <div className="card-heading">
        <div className="icon-box"><Search size={20} /></div>
        <div><h2 id="intake-title">New market research</h2><p>Tell us what you want to start and where.</p></div>
      </div>
      <form onSubmit={submit}>
        <div className="field">
          <label htmlFor="idea">Business idea</label>
          <textarea id="idea" value={idea} onChange={event => setIdea(event.target.value)} required
            minLength={5} maxLength={400} placeholder="e.g. A hands-on design workshop gallery" rows={3} />
        </div>
        <div className="field">
          <label htmlFor="location">Target location</label>
          <div className="input-icon"><MapPin size={18} aria-hidden="true" />
            <input id="location" value={location} onChange={event => setLocation(event.target.value)} required
              minLength={2} maxLength={160} placeholder="e.g. New York City, USA" />
          </div>
        </div>
        {error && <p className="inline-error" role="alert">{error}</p>}
        <div className="form-actions">
          <button className="primary" disabled={pending || !config || (config.mode === 'live' && !config.live_configured)}>
            {pending ? 'Starting…' : 'Start research'}<ArrowRight size={18} aria-hidden="true" />
          </button>
          {config?.mode === 'demo' && (
            <button type="button" className="text-button" onClick={fillSample}>Use demo example<ArrowDownRight size={15} aria-hidden="true" /></button>
          )}
        </div>
      </form>
    </section>
  )
}

export function Hero() {
  return (
    <section className="hero" aria-labelledby="hero-title">
      <div className="hero-content">
        <h1 id="hero-title">Explore your<br />market before<br />you launch<span>.</span></h1>
        <p>Find your competitors, see where they operate, and decide what to test first.</p>
      </div>
      <div className="hero-art" aria-hidden="true" />
    </section>
  )
}

export function ModeNotice({ config }: { config: Config }) {
  return config.mode === 'demo' ? (
    <div className="mode-note"><Sparkles size={16} aria-hidden="true" />
      <p>Demo runs use the same saved New York museum example. Live web search is off.</p>
    </div>
  ) : !config.live_configured ? (
    <div className="mode-note mode-error" role="status">
      Live research requires <code>OPENAI_API_KEY</code> in the server environment.
    </div>
  ) : null
}
