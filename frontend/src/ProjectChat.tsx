import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { ArrowUp, LoaderCircle } from 'lucide-react'
import { api, readableError } from './api'
import type { ChatMessage, Project } from './api'

const ORIGIN_LABELS: Record<string, string> = {
  saved_data: 'From saved project data',
  web_research: 'New web research',
  no_evidence: 'No evidence found',
  error: 'Not answered',
  plan_update: 'Launch plan',
}
const failed = (failure: unknown) => failure instanceof TypeError ? 'The server could not be reached.' : readableError(failure)
const KINDS = { fact: 'saved finding', knowledge: 'saved web note', brief: 'your input', plan: 'plan hypothesis' }
const EXAMPLES = ['Which competitor has the highest published rating?', 'Which competitor has the lowest price?']

function requestId() {
  return crypto.randomUUID?.() ?? Array.from(crypto.getRandomValues(new Uint8Array(16)), byte => byte.toString(16).padStart(2, '0')).join('')
}

export function ProjectChat({ project, onPlanChanged }: { project: Project; onPlanChanged: () => void }) {
  const base = '/projects/' + encodeURIComponent(project.id) + '/chat'
  const [messages, setMessages] = useState<ChatMessage[] | null>(null)
  const [text, setText] = useState('')
  const [pending, setPending] = useState<{ id: string; text: string } | null>(null)
  const [adding, setAdding] = useState<number | null>(null)
  const [error, setError] = useState('')
  const sending = useRef(false)
  const log = useRef<HTMLDivElement>(null)
  const demo = project.mode === 'demo'

  useEffect(() => {
    const controller = new AbortController()
    setMessages(null)
    api<{ messages: ChatMessage[] }>(base, { signal: controller.signal })
      .then(result => { setMessages(result.messages); setError('') })
      .catch(failure => { if (!controller.signal.aborted) { setMessages([]); setError(readableError(failure)) } })
    return () => controller.abort()
  }, [base])

  useEffect(() => {
    if (log.current) log.current.scrollTop = log.current.scrollHeight
  }, [messages, pending])

  // One submission ID per question. A retry after a network failure resends the same ID, so it is never paid for twice.
  async function send(question: { id: string; text: string }) {
    if (sending.current) return
    sending.current = true
    setPending(question)
    setError('')
    try {
      const result = await api<{ messages: ChatMessage[] }>(base, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ request_id: question.id, message: question.text }),
      })
      setMessages(current => [...(current ?? []).filter(message => message.request_id !== question.id), ...result.messages])
      setPending(null)
      setText('')
      if (result.messages.some(message => message.plan_revision)) onPlanChanged()
    } catch (failure) {
      setError(failed(failure))
    } finally {
      sending.current = false
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    const question = text.trim()
    if (question) void send(pending?.text === question ? pending : { id: requestId(), text: question })
  }

  async function addToPlan(message: ChatMessage) {
    if (adding !== null) return
    setAdding(message.id)
    setError('')
    try {
      const result = await api<{ revision: number }>(`${base}/${message.id}/plan`, { method: 'POST' })
      setMessages(current => (current ?? []).map(item => item.id === message.id ? { ...item, added_revision: result.revision } : item))
      onPlanChanged()
    } catch (failure) {
      setError(failed(failure))
    } finally {
      setAdding(null)
    }
  }

  const busy = sending.current || (pending !== null && !error)
  const planLink = (revision: number) => (
    <a href={`/api/projects/${encodeURIComponent(project.id)}/plan.md?revision=${revision}`}>Download revision {revision}</a>
  )

  return (
    <div className="chat">
      <p className="chat-note">
        Answers use this project's saved findings, launch plan and saved web notes first.
        {demo ? ' Demo mode: answers are fictional fixtures and nothing is searched on the web.'
          : ' Only if they cannot answer, one short web search runs and its sourced notes are saved to this project.'}
      </p>
      <div className="chat-log" ref={log} role="log" aria-live="polite" aria-label="Chat messages">
        {messages === null && <p className="chart-empty">Loading the conversation…</p>}
        {messages?.length === 0 && !pending && <div className="chat-empty">
          <p>No questions yet. Try one:</p>
          {EXAMPLES.map(example => <button key={example} type="button" className="fact-chip" onClick={() => setText(example)}>{example}</button>)}
        </div>}
        {messages?.map(message => message.role === 'user'
          ? <p key={message.id} className="chat-msg chat-user">{message.content}</p>
          : <div key={message.id} className={'chat-msg chat-answer chat-' + message.origin}>
            <p className="chat-labels">
              <span className="chat-origin">{ORIGIN_LABELS[message.origin ?? ''] ?? 'Answer'}</span>
              {message.cached && <span className="chat-cached">Cached answer</span>}
              {demo && <span className="mode-badge">Demo fixture</span>}
            </p>
            <p className="chat-text">{message.content}</p>
            {message.citations.length > 0 && <ul className="chat-sources" aria-label="Sources">
              {message.citations.map(citation => <li key={citation.type + citation.id}>
                <a href={citation.url} target="_blank" rel="noopener noreferrer" title={citation.statement}>
                  <b>{citation.label}</b>{citation.title || new URL(citation.url).hostname}</a>
                <small>{KINDS[citation.type]}{citation.method === 'demo_fixture' ? ' · demo fixture' : ''}</small>
              </li>)}
            </ul>}
            {message.plan_revision && <p className="chat-plan">Launch plan revision {message.plan_revision}. {planLink(message.plan_revision)}</p>}
            {message.citations.some(c => c.type === 'fact' || c.type === 'knowledge') && (message.origin === 'saved_data' || message.origin === 'web_research') && (
              message.added_revision
                ? <p className="chat-plan">Added to the launch plan in revision {message.added_revision}. {planLink(message.added_revision)}</p>
                : <button type="button" className="secondary chat-add" disabled={adding !== null || !project.plan} onClick={() => void addToPlan(message)}
                  title={project.plan ? 'Appends a new plan revision with this answer as a supplemental note' : 'This project has no launch plan yet'}>
                  {adding === message.id ? 'Adding…' : 'Add this answer to plan'}</button>
            )}
          </div>)}
        {pending && <>
          <p className="chat-msg chat-user">{pending.text}</p>
          {!error && <p className="chat-msg chat-answer chat-wait"><LoaderCircle className="spin" size={15} aria-hidden="true" />
            Checking saved project data{demo ? '' : ', then the web if needed'}…</p>}
        </>}
      </div>
      {error && <p className="ask-error chat-error" role="alert">{error}{pending && ' Your question was kept: press Send to retry.'}</p>}
      <form className="chat-form" onSubmit={submit}>
        <label className="sr-only" htmlFor="chat-input">Ask about this project</label>
        <textarea id="chat-input" rows={2} maxLength={500} value={text} disabled={busy || messages === null || project.status === 'running'}
          placeholder={project.status === 'running' ? 'Available when research has finished.' : 'Ask about this project, or type “Add this information to the business plan”'}
          onChange={event => { setText(event.target.value); if (pending && !sending.current) setPending(null) }}
          onKeyDown={event => { if (event.key === 'Enter' && !event.shiftKey) submit(event) }} />
        <button className="primary" type="submit" disabled={busy || messages === null || !text.trim() || project.status === 'running'}>
          {busy ? <LoaderCircle className="spin" size={16} aria-hidden="true" /> : <ArrowUp size={16} aria-hidden="true" />}{busy ? 'Answering' : 'Send'}</button>
      </form>
    </div>
  )
}
