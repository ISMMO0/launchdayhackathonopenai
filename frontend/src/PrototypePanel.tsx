import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { ArrowDownRight, ArrowRight, Download, LoaderCircle, PanelsTopLeft } from 'lucide-react'
import { api, readableError } from './api'
import type { Config, Project, Prototype, PrototypeSite } from './api'
import { CodexMark } from './ui'
import './prototype.css'

export type PrototypeState = ReturnType<typeof usePrototype>

/** Shared MVP-website build state: the project page's top card and the MVP panel use the same instance. */
export function usePrototype(project: Project, config: Config) {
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
        const generate = () => api<Prototype>(path + '/prototype?regenerate=true', { method: 'POST', signal })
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
  const generate = () => { setRequesting(true); setRetry(count => count + 1) }
  return { preview, building, failure, subtitle, canBuild, reportReady, generate }
}

export function PrototypePanel({ project, state }: { project: Project; state: PrototypeState }) {
  const { preview, building, failure, subtitle, canBuild, reportReady, generate } = state
  return (
    <section className="prototype-pane" aria-label="Website preview">
      <div className="prototype-toolbar">
        <span><PanelsTopLeft size={17} aria-hidden="true" />MVP website</span>
        {preview?.status === 'ready' && <div className="prototype-ready-actions">
          <span className="prototype-ready" role="status">Ready</span>
          <button className="secondary" disabled={!canBuild || building} onClick={generate}>Rebuild website</button>
        </div>}
      </div>
      {preview?.status === 'ready' ? preview.site.artifact ? (
        <div className="generated-website">
          <p className="generated-website-note">Generated landing page · interactions are local demonstrations.</p>
          <a className="ghost-link" href={'/api/projects/' + encodeURIComponent(project.id) + '/prototype.zip'}>
            <Download size={16} aria-hidden="true" />Download website (.zip)
          </a>
          <iframe title={preview.site.name + ' — generated website'} sandbox="allow-scripts allow-forms"
            referrerPolicy="no-referrer" srcDoc={preview.site.artifact.document} />
          <details><summary>Design direction and references</summary>
            <p>{preview.site.artifact.design_brief.art_direction}</p>
            <ul>{preview.site.artifact.design_brief.references?.map(reference => (
              <li key={reference.url}><a href={reference.url} target="_blank" rel="noopener noreferrer">{reference.url}</a>
                <p>{reference.observation}</p><small>{reference.method === 'web_open' ? 'Page opened' : 'Search reference'} · visual appearance not independently verified</small>
              </li>
            ))}</ul>
            <p>Generator self-review, not a browser test: {preview.site.artifact.review}</p>
          </details>
        </div>
      ) : <SitePreview site={preview.site} location={project.location} /> : (
        <div className="prototype-placeholder">
          {building ? <CodexSession project={project} /> : <div className="build-icon"><CodexMark size={30} /></div>}
          {building ? null : failure ? (
            <div className="build-status" role="alert">
              <h2>Build unavailable</h2>
              <p>{failure}</p>
              {canBuild && <button className="primary" onClick={generate}>Try again</button>}
            </div>
          ) : reportReady && canBuild ? (
            <div className="build-status">
              <h2>Turn this research into an MVP website</h2>
              <p>{project.mode === 'demo' ? 'Demo mode builds a saved example page. In live mode, Codex writes it from your findings and market gap.' : 'Research references, define a design direction, then generate a standalone landing page from your saved findings and plan.'}</p>
              <button className="primary" onClick={generate}>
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

const SECTIONS = ['Reference research', 'Art direction', 'Source generation', 'Validation']

/** What the build actually sends and asks for (see backend `codex_builder.py`); no invented progress. */
function CodexSession({ project }: { project: Project }) {
  const facts = project.companies.reduce((total, company) => total + company.facts.length, 0)
  const live = project.mode === 'live'
  return (
    <div className="codex-session" role="status">
      <div className="codex-head">
        <CodexMark size={26} />
        <div><strong>{live ? 'Researching and building your landing page' : 'Building the demo landing page'}</strong>
          <span>{live ? 'Design brief → Codex source → validation' : 'Saved demo template · in live mode Codex writes this'}</span></div>
        <LoaderCircle size={18} className="spin" aria-hidden="true" />
      </div>
      <div className="codex-block">
        <span className="codex-label">Brief</span>
        <ul className="codex-inputs">
          <li>{project.idea}</li>
          <li>{project.location}</li>
          <li>Market gap and first test</li>
          <li>{facts} sourced finding{facts === 1 ? '' : 's'}</li>
        </ul>
      </div>
      <div className="codex-block">
        <span className="codex-label">Workflow</span>
        <ul className="codex-sections">{SECTIONS.map(section => <li key={section}>{section}</li>)}</ul>
      </div>
      <p className="codex-rule">No invented prices, schedules, testimonials or traction. Unknown terms stay labelled as undecided.</p>
    </div>
  )
}

function SitePreview({ site, location }: { site: PrototypeSite; location: string }) {
  const email = useRef<HTMLInputElement>(null)
  const offer = useRef<HTMLElement>(null)
  const [submitted, setSubmitted] = useState(false)
  const landing = site.landing

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    event.currentTarget.reset()
    setSubmitted(true)
  }

  const signupForm = (
    <form className="site-form" onSubmit={submit}>
      <label htmlFor="preview-email">Email</label>
      <input ref={email} id="preview-email" type="email" placeholder="you@example.com" required onChange={() => setSubmitted(false)} />
      <button className="site-action" type="submit">{site.action_label}</button>
      <p role="status">{submitted ? 'Signup tested. Your email was not saved.' : 'Preview only. Email addresses are not collected.'}</p>
    </form>
  )

  return (
    <div className={'preview-site theme-' + site.theme}>
      <div className="site-nav">
        <strong>{site.name}</strong>
        <button onClick={() => offer.current?.scrollIntoView({ block: 'start' })}>
          {landing ? site.offer_title : 'The offer'}<ArrowDownRight size={15} aria-hidden="true" />
        </button>
      </div>
      <div className="site-hero">
        <p className="site-location">{location}</p>
        <h2>{site.headline}</h2>
        <p className="site-description">{site.description}</p>
        <button className="site-action" onClick={() => email.current?.focus()}>
          {site.action_label}<ArrowRight size={17} aria-hidden="true" />
        </button>
      </div>
      {landing && (
        <>
          <section className="site-section site-overview">
            <h3>{landing.overview.title}</h3>
            <p>{landing.overview.description}</p>
          </section>
          <section className="site-section">
            <h3>{landing.benefits.title}</h3>
            <ul className="site-benefits">
              {landing.benefits.items.map((item, index) => (
                <li key={index}><h4>{item.title}</h4><p>{item.description}</p></li>
              ))}
            </ul>
          </section>
        </>
      )}
      <section className={'site-offer' + (landing ? ' site-pilot' : '')} ref={offer}>
        <div>
          <h3>{site.offer_title}</h3>
          <p>{site.offer_description}</p>
        </div>
        {landing
          ? <button className="site-action" onClick={() => email.current?.focus()}>{site.action_label}<ArrowRight size={17} aria-hidden="true" /></button>
          : signupForm}
      </section>
      {landing && (
        <>
          <section className="site-section">
            <h3>{landing.steps.title}</h3>
            <ol className="site-steps">
              {landing.steps.items.map((item, index) => (
                <li key={index}><div><h4>{item.title}</h4><p>{item.description}</p></div></li>
              ))}
            </ol>
          </section>
          <section className="site-section site-faq">
            <h3>{landing.faq.title}</h3>
            <div>
              {landing.faq.items.map((item, index) => (
                <details key={index}><summary>{item.title}</summary><p>{item.description}</p></details>
              ))}
            </div>
          </section>
          <section className="site-offer site-signup">
            <div><h3>{landing.signup.title}</h3><p>{landing.signup.description}</p></div>
            {signupForm}
          </section>
        </>
      )}
    </div>
  )
}
