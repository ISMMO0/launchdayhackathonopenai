import type { Project, Status } from './api'
import { brainMark } from './NeuralBrain'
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

const BRAIN_MARK = brainMark()

/** FirstLaunch logo: a mini particle brain, the same shape as the dashboard and project brains. */
export function Logo() {
  return (
    <svg className="logo" viewBox="0 0 32 32" aria-hidden="true">
      {BRAIN_MARK.map((mark, index) => (
        <polygon key={index} points={mark.points} fill={mark.color} fillOpacity={mark.opacity * 0.6} stroke={mark.color} strokeWidth="0.45" strokeOpacity={mark.opacity} />
      ))}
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

/** Placeholder Mollie mark (a lowercase "m" tile). Swap in the official asset if the team has one. */
function MollieMark({ size = 16 }: { size?: number }) {
  return (
    <svg className="mollie-mark" width={size} height={size} viewBox="0 0 24 24" aria-hidden="true">
      <rect x="1.5" y="1.5" width="21" height="21" rx="6.5" fill="#fff" />
      <path d="M6.5 16.5v-5.2a2.2 2.2 0 0 1 4.4 0v5.2m0-5.2a2.2 2.2 0 0 1 4.4 0v5.2" fill="none" stroke="#000" strokeWidth="1.9" strokeLinecap="round" />
    </svg>
  )
}

/** Codex writes the MVP websites; Mollie handles plan checkout (billing ships from the billing branch). */
export function PoweredBy() {
  return (
    <span className="powered-by">
      <a href="https://openai.com/codex/" target="_blank" rel="noopener noreferrer">
        <span>Powered by</span><CodexMark size={18} /><strong>Codex</strong>
      </a>
      <span className="powered-dot" aria-hidden="true" />
      <a href="https://www.mollie.com/" target="_blank" rel="noopener noreferrer">
        <span>Payments by</span><MollieMark size={18} /><strong>Mollie</strong>
      </a>
    </span>
  )
}
