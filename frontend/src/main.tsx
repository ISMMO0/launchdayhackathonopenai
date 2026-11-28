import { useCallback, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { Compass } from 'lucide-react'
import { api, readableError } from './api'
import type { Config, Project, ProjectPage, ProjectSummary } from './api'
import { DemoBadge, Hero, ModeNotice, ProjectList, Workspace } from './Workspace'
import { Report } from './Report'
import { PrototypePanel } from './PrototypePanel'
import './styles.css'

function currentProject() {
  return location.hash.match(/^#\/projects\/([^/]+)$/)?.[1] ?? null
}

function App() {
  const [id, setId] = useState(currentProject)
  const [config, setConfig] = useState<Config | null>(null)
  const [configError, setConfigError] = useState('')
  const [project, setProject] = useState<Project | null>(null)
  const [projects, setProjects] = useState<ProjectSummary[]>([])
  const [hasMore, setHasMore] = useState(false)
  const [pending, setPending] = useState(true)
  const [listError, setListError] = useState('')
  const [detailError, setDetailError] = useState('')
  const [attempt, setAttempt] = useState(0)

  const loadProjects = useCallback(async (offset = 0) => {
    setPending(true)
    try {
      const page = await api<ProjectPage>('/projects?limit=15&offset=' + offset)
      setProjects(existing => offset ? [...existing, ...page.projects.filter(row => !existing.some(old => old.id === row.id))] : page.projects)
      setHasMore(page.has_more)
      setListError('')
    } catch (error) {
      setListError(readableError(error))
    } finally {
      setPending(false)
    }
  }, [])

  useEffect(() => {
    api<Config>('/config').then(result => { setConfig(result); setConfigError('') })
      .catch(error => setConfigError(readableError(error)))
    void loadProjects()
  }, [loadProjects, attempt])

  useEffect(() => {
    function navigate() {
      setId(currentProject())
      setProject(null)
      setDetailError('')
      window.scrollTo(0, 0)
    }
    window.addEventListener('hashchange', navigate)
    return () => window.removeEventListener('hashchange', navigate)
  }, [])

  useEffect(() => {
    if (!id) return
    const projectId = id
    const controller = new AbortController()
    let timeout: ReturnType<typeof setTimeout> | undefined
    let seen = false
    async function getProject() {
      try {
        const detail = await api<Project>('/projects/' + encodeURIComponent(projectId), { signal: controller.signal })
        if (controller.signal.aborted) return
        setProject(detail)
        setDetailError('')
        setProjects(rows => rows.some(row => row.id === detail.id)
          ? rows.map(row => row.id === detail.id ? detail : row) : rows)
        if (detail.status === 'running') timeout = setTimeout(getProject, 650)
        seen = true
      } catch (error) {
        if (controller.signal.aborted) return
        setDetailError(readableError(error))
        if (seen) timeout = setTimeout(getProject, 2500)
      }
    }
    void getProject()
    return () => { controller.abort(); clearTimeout(timeout) }
  }, [id, attempt])

  useEffect(() => {
    if (id || !projects.some(row => row.status === 'running')) return
    const controller = new AbortController()
    const timeout = setTimeout(async () => {
      const active = projects.find(row => row.status === 'running')
      if (!active) return
      try {
        const detail = await api<Project>('/projects/' + active.id, { signal: controller.signal })
        setProjects(rows => rows.map(row => row.id === active.id ? detail : row))
      } catch {
        if (!controller.signal.aborted) setProjects(rows => [...rows])
      }
    }, 1300)
    return () => { clearTimeout(timeout); controller.abort() }
  }, [id, projects])

  function onCreated(projectId: string) {
    location.hash = '/projects/' + projectId
    void loadProjects()
  }

  return (
    <>
      <header className="topbar">
        <div className="topbar-inner">
          <a className="brand" href="#/" aria-label="Fieldwork home"><span><Compass size={20} aria-hidden="true" /></span>Fieldwork</a>
          <span className="brand-description">Market research</span>
          {config?.mode === 'demo' && <DemoBadge />}
        </div>
      </header>
      <main className={'shell' + (id ? ' report-shell' : '')}>
        {!id && <Hero />}
        {!id && config && <ModeNotice config={config} />}
        {configError && <p role="alert" className="banner-error">{configError} <button className="text-button" onClick={() => setAttempt(attempt + 1)}>Retry</button></p>}
        {id ? (
          <>
            {detailError && <p role="alert" className="banner-error">{detailError} <button className="text-button" onClick={() => setAttempt(attempt + 1)}>Retry</button></p>}
            {project?.id === id && config ? (
              <div key={id} className="project-desk">
                <aside className="report-pane" aria-label="Market report" tabIndex={0}>
                  <Report project={project} config={config} />
                </aside>
                <PrototypePanel project={project} config={config} />
              </div>
            ) : !detailError && <p role="status" className="card list-state">Loading report…</p>}
          </>
        ) : (
          <div className="workspace-grid">
            <Workspace config={config} onCreated={onCreated} />
            <div className="sidebar">
              {listError && <p className="banner-error" role="alert">{listError} <button className="text-button" onClick={() => loadProjects()}>Retry</button></p>}
              <ProjectList projects={projects} pending={pending} hasMore={hasMore} onMore={() => loadProjects(projects.length)} />
            </div>
          </div>
        )}
      </main>
    </>
  )
}

createRoot(document.getElementById('root')!).render(<App />)
