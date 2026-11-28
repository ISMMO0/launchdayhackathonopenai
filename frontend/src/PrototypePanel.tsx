import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { ArrowDownRight, ArrowRight, Code2, PanelsTopLeft } from 'lucide-react'
import { api, readableError } from './api'
import type { Config, Project, Prototype, PrototypeSite } from './api'
import './prototype.css'

export function PrototypePanel({ project, config }: { project: Project; config: Config }) {
  const [preview, setPreview] = useState(project.prototype)
  const [error, setError] = useState('')
  const [retry, setRetry] = useState(0)
  const [requesting, setRequesting] = useState(false)
  const canBuild = project.mode === 'demo' || config.codex_configured
  const reportReady = ['complete', 'partial'].includes(project.status) && project.companies.some(company => company.facts.length)
  const path = '/projects/' + encodeURIComponent(project.id)

  useEffect(() => {
    if (!reportReady) return
    const controller = new AbortController()
    const { signal } = controller
    let timer: ReturnType<typeof setTimeout> | undefined
    const read = async (start = false) => {
      try {
        const generate = () => api<Prototype>(path + '/prototype', { method: 'POST', signal })
        let next = start ? await generate() : (await api<Project>(path, { signal })).prototype
        if (signal.aborted) return
        setPreview(next)
        setError('')
        if (next?.status === 'building') timer = setTimeout(() => { void read() }, 550)
      } catch (failure) {
        if (!signal.aborted) setError(readableError(failure))
      } finally {
        if (!signal.aborted) setRequesting(false)
      }
    }
    void read(retry > 0)
    return () => { controller.abort(); clearTimeout(timer) }
  }, [canBuild, path, reportReady, retry])

  const building = requesting || (!error && reportReady && preview?.status === 'building')
  const failure = error || (preview?.status === 'failed' ? 'The build was interrupted or could not finish.' : '')
  const subtitle = project.status === 'running' ? 'Your site will start building when the report is ready.'
    : !reportReady ? 'A finished report with saved findings is needed to build a site.'
    : 'Live generation requires live mode and a configured Codex API key.'

  return (
    <section className="prototype-pane" aria-label="Website preview">
      <div className="prototype-toolbar">
        <span><PanelsTopLeft size={17} aria-hidden="true" />MVP website</span>
        {preview?.status === 'ready' && <span className="prototype-ready" role="status">Ready</span>}
      </div>
      {preview?.status === 'ready' ? <SitePreview site={preview.site} location={project.location} /> : (
        <div className="prototype-placeholder">
          <div className={'build-icon' + (building ? ' build-icon-active' : '')}><Code2 size={30} aria-hidden="true" /></div>
          {building ? (
            <div className="build-status" role="status">
              <h2>Codex is building</h2>
              <p>Turning your market report into a website.</p>
              <div className="build-progress" role="progressbar" aria-label="Building website"><span /></div>
            </div>
          ) : failure ? (
            <div className="build-status" role="alert">
              <h2>Build unavailable</h2>
              <p>{failure}</p>
              {canBuild && <button className="primary" onClick={() => { setRequesting(true); setRetry(retry + 1) }}>Try again</button>}
            </div>
          ) : reportReady && canBuild ? (
            <div className="build-status">
              <h2>Turn this research into an MVP website</h2>
              <p>Codex writes a landing page from the saved findings and launch plan, ready to test demand.</p>
              <button className="primary" onClick={() => { setRequesting(true); setRetry(retry + 1) }}>
                Generate MVP website<ArrowRight size={17} aria-hidden="true" />
              </button>
            </div>
          ) : (
            <div className="build-status">
              <h2>{project.status === 'running' ? 'Waiting for the report' : 'Website preview unavailable'}</h2>
              <p>{subtitle}</p>
            </div>
          )}
        </div>
      )}
    </section>
  )
}

function SitePreview({ site, location }: { site: PrototypeSite; location: string }) {
  const signup = useRef<HTMLFormElement>(null)
  const offer = useRef<HTMLElement>(null)
  const [submitted, setSubmitted] = useState(false)

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    event.currentTarget.reset()
    setSubmitted(true)
  }

  return (
    <div className={'preview-site theme-' + site.theme}>
      <div className="site-nav">
        <strong>{site.name}</strong>
        <button onClick={() => offer.current?.scrollIntoView({ block: 'start' })}>The offer <ArrowDownRight size={15} aria-hidden="true" /></button>
      </div>
      <div className="site-hero">
        <p className="site-location">{location}</p>
        <h2>{site.headline}</h2>
        <p className="site-description">{site.description}</p>
        <button className="site-action" onClick={() => signup.current?.querySelector('input')?.focus()}>
          {site.action_label}<ArrowRight size={17} aria-hidden="true" />
        </button>
      </div>
      <section className="site-offer" ref={offer}>
        <div>
          <h3>{site.offer_title}</h3>
          <p>{site.offer_description}</p>
        </div>
        <form className="site-form" ref={signup} onSubmit={submit}>
          <label htmlFor="preview-email">Email address</label>
          <input id="preview-email" type="email" placeholder="you@example.com" required onChange={() => setSubmitted(false)} />
          <button className="site-action" type="submit">{site.action_label}</button>
          <p role="status">{submitted ? 'Signup tested. Your email was not saved.' : 'Preview only. Email addresses are not collected.'}</p>
        </form>
      </section>
    </div>
  )
}
