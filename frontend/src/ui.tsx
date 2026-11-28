import type { Project, Status } from './api'
import type { Stage } from './NeuralBrain'

export const statusLabels: Record<Status, string> = {
  running: 'In progress', complete: 'Ready', partial: 'Partial', failed: 'Failed', interrupted: 'Interrupted',
}

export function StatusPill({ status }: { status: Status }) {
  return <span className={'status status-' + status}><span />{statusLabels[status]}</span>
}

export function DemoBadge() {
  return <span className="mode-badge">Demo data</span>
}

export function Logo() {
  return (
    <svg className="logo" viewBox="0 0 28 28" aria-hidden="true">
      <defs>
        <linearGradient id="logo-fill" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#8052ff" />
          <stop offset="1" stopColor="#15846e" />
        </linearGradient>
      </defs>
      <path d="M4 22 14 4l10 18z" fill="none" stroke="url(#logo-fill)" strokeWidth="2.2" strokeLinejoin="round" />
      <path d="M14 13.5 18.2 21H9.8z" fill="#ffb829" />
    </svg>
  )
}

/** Where a project's run is, derived only from its saved status and events. */
export function projectStage(project: Project | null): Stage {
  if (!project) return 'idle'
  if (project.status === 'complete' || project.status === 'partial') return 'done'
  if (project.status !== 'running') return 'failed'
  const stage = project.events.at(-1)?.stage
  if (stage === 'strategy' || stage === 'draft' || stage === 'plan') return 'analysis'
  return stage === 'research' || stage === 'analysis' ? stage : 'scout'
}

export function factCount(project: Project) {
  return project.companies.reduce((total, company) => total + company.facts.length, 0)
}

export function sourceCount(project: Project) {
  const urls = new Set<string>()
  for (const company of project.companies) {
    urls.add(company.discovery.url)
    for (const fact of company.facts) urls.add(fact.source.url)
  }
  return urls.size
}

export function host(url: string) {
  try {
    return new URL(url).hostname.replace(/^www\./, '')
  } catch {
    return url
  }
}

/** Placeholder Codex mark (a prompt glyph). Swap in the official asset if the team has one. */
export function CodexMark({ size = 16 }: { size?: number }) {
  return (
    <svg className="codex-mark" width={size} height={size} viewBox="0 0 24 24" aria-hidden="true">
      <rect x="1.5" y="1.5" width="21" height="21" rx="6.5" fill="currentColor" />
      <path d="m7.5 9 3 3-3 3M12.5 15.5h4" fill="none" stroke="var(--codex-ink, #000)" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

export function PoweredByCodex() {
  return (
    <a className="powered-codex" href="https://openai.com/codex/" target="_blank" rel="noopener noreferrer">
      <span>Powered by</span><CodexMark size={18} /><strong>Codex</strong>
    </a>
  )
}
