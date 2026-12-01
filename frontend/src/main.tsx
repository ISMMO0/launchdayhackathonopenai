import { useCallback, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { LogOut } from 'lucide-react'
import { api, readableError, SIGNED_OUT } from './api'
import type { Account, Config, Project, ProjectPage, ProjectSummary } from './api'
import { AuthPage } from './AuthPage'
import { Dashboard } from './Dashboard'
import { Library } from './Library'
import { ProjectPage as ProjectView } from './ProjectPage'
import { BillingOffers } from './BillingOffers'
import { Plans } from './Plans'
import { Logo, PoweredBy } from './ui'
import './styles.css'

type Route = { page: 'dashboard'; id: string | null } | { page: 'library' } | { page: 'project'; id: string } | { page: 'billing' }

function currentRoute(): Route {
  if (location.hash === '#/library') return { page: 'library' }
  const project = location.hash.match(/^#\/library\/([^/]+)$/)?.[1]
  if (project) return { page: 'project', id: project }
  if (location.hash === '#/billing') return { page: 'billing' }
  return { page: 'dashboard', id: location.hash.match(/^#\/projects\/([^/]+)$/)?.[1] ?? null }
}

function App({ account, onSignOut }: { account: Account; onSignOut: () => void }) {
  const [route, setRoute] = useState(currentRoute)
  const id = route.page === 'dashboard' || route.page === 'project' ? route.id : null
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
      const next = currentRoute()
      setRoute(next)
      // Dashboard → library keeps the same project id, so keep it loaded instead of waiting for a refetch.
      setProject(loaded => 'id' in next && loaded?.id === next.id ? loaded : null)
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
    setAttempt(value => value + 1)
    location.hash = '/projects/' + projectId
    void loadProjects()
  }

  const running = projects.some(row => row.status === 'running')
  const current = project?.id === id ? project : null
  const errors = [configError, detailError, listError].filter(Boolean)

  return (
    <>
      <header className="topbar">
        <a className="brand" href="#/" aria-label="FirstLaunch dashboard"><Logo />FirstLaunch</a>
        <nav className="tabs" aria-label="Main">
          <a href="#/" aria-current={route.page === 'dashboard' ? 'page' : undefined}>Dashboard</a>
          <a href="#/library" aria-current={route.page === 'library' || route.page === 'project' ? 'page' : undefined}>
            Research library{projects.length > 0 && <span className="count">{projects.length}{hasMore ? '+' : ''}</span>}
          </a>
          <a href="#/billing" aria-current={route.page === 'billing' ? 'page' : undefined}>Plans</a>
        </nav>
        <div className="topbar-status">
          <span className={'pulse' + (running ? ' is-live' : '')} aria-hidden="true" />
          {running ? 'Agents working' : 'Agents on standby'}
          {config && <span className="mode-badge">{config.mode === 'demo' ? 'Demo data' : 'Live research'}</span>}
          <PoweredBy />
          <span className="account" title={account.email}>
            <span className="account-email">{account.email}</span>
            <button className="account-out" type="button" onClick={onSignOut} aria-label="Sign out" title="Sign out">
              <LogOut size={16} aria-hidden="true" />
            </button>
          </span>
        </div>
      </header>
      {errors.length > 0 && (
        <p role="alert" className="banner-error">{errors[0]}
          <button className="ghost-link" onClick={() => { setAttempt(attempt + 1); void loadProjects() }}>Retry</button>
        </p>
      )}
      <main>
        {route.page === 'billing' ? <Plans config={config} /> : route.page === 'project' ? (
          current && config ? <>
            <ProjectView key={current.id} project={current} config={config} />
            {config.billing_configured && current.status === 'complete' && current.prototype?.status === 'ready' && (
              <BillingOffers plans={config.billing_plans} />
            )}
          </>
            : !detailError && <p className="library-state page-loading" role="status">Loading the project…</p>
        ) : route.page === 'library' ? (
          <Library projects={projects} pending={pending} hasMore={hasMore} onMore={() => loadProjects(projects.length)} />
        ) : <>
          <Dashboard config={config} project={current} projectId={id} projects={projects} onCreated={onCreated} />
        </>}
      </main>
    </>
  )
}

/** Checks the session once, then shows the sign-in page or the app. The app remounts for each account. */
function Root() {
  const [account, setAccount] = useState<Account | null | undefined>(undefined)

  useEffect(() => {
    api<Account>('/auth/me').then(setAccount).catch(() => setAccount(null))
    const signedOut = () => setAccount(null)
    window.addEventListener(SIGNED_OUT, signedOut)
    return () => window.removeEventListener(SIGNED_OUT, signedOut)
  }, [])

  async function signOut() {
    await api('/auth/logout', { method: 'POST' }).catch(() => undefined)
    setAccount(null)
  }

  if (account === undefined) return <p className="library-state page-loading" role="status">Loading…</p>
  if (account === null) return <AuthPage onSignedIn={setAccount} />
  return <App key={account.id} account={account} onSignOut={signOut} />
}

createRoot(document.getElementById('root')!).render(<Root />)
