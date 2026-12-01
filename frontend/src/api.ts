export type Mode = 'demo' | 'live'
export type Status = 'running' | 'complete' | 'partial' | 'failed' | 'interrupted'

export interface BillingPlan {
  id: string
  name: string
  amount: string
  currency: string
  interval: string
  active_projects_limit: number | null
  description: string
  features: string[]
}

export interface Config {
  billing_configured: boolean
  billing_plans: BillingPlan[]
  mode: Mode
  live_configured: boolean
  codex_configured: boolean
  map_tile_url: string
  map_tile_attribution: string
}

export interface ProjectSummary {
  id: string
  idea: string
  location: string
  mode: Mode
  status: Status
  created_at: string
  message: string | null
}

export interface Source {
  url: string
  title: string | null
  method: 'web_open' | 'web_search' | 'demo_fixture' | 'geocode'
  retrieved_at: string | null
}

export interface Fact {
  id: number
  kind: 'offering' | 'price' | 'rating' | 'location'
  statement: string
  evidence_note: string
  observed_date: string | null
  source: Source
  details?: FactDetails | null
}

export interface FactDetails {
  item?: string
  unit?: string
  currency?: string
  amount?: number
  platform?: string
  score?: number
  scale?: number
  review_count?: number
  signal?: 'score' | 'theme'
}

export interface Company {
  id: number
  domain: string
  name: string
  website: string
  discovery: Source
  status: 'pending' | 'researched' | 'unverified'
  pin: { latitude: number; longitude: number; source: Source } | null
  facts: Fact[]
}

export interface Insight {
  text: string
  fact_ids: number[]
}

export interface Project extends ProjectSummary {
  companies: Company[]
  analysis: { gap: Insight | null; recommendations: Insight[] } | null
  outcome?: 'complete' | 'partial' | 'failed' | 'interrupted' | 'needs_input' | 'cancelled'
  clarification?: { field: 'idea' | 'location'; question: string }[] | null
  plan?: { revision: number; trigger: string; created_at: string } | null
  brief?: { idea: string; location: string | null; business_type?: string; target_customer?: string | null } | null
  events: { id: number; stage: string; message: string; at: string }[]
  prototype: Prototype | null
}

interface LandingItem {
  title: string
  description: string
}

interface LandingSection {
  title: string
  items: LandingItem[]
}

export interface PrototypeSite {
  artifact?: {
    format: string
    document: string
    design_brief: { art_direction?: string; references?: { url: string; observation: string; method?: string }[] }
    skills_sha256: string
    review: string
  } | null
  name: string
  theme: 'plum' | 'pine' | 'terracotta'
  headline: string
  description: string
  offer_title: string
  offer_description: string
  action_label: string
  landing?: {
    overview: LandingItem
    benefits: LandingSection
    steps: LandingSection
    faq: LandingSection
    signup: LandingItem
  }
}

export type Prototype =
  | { status: 'building' | 'failed'; site: null }
  | { status: 'ready'; site: PrototypeSite }

export interface ProjectPage {
  projects: ProjectSummary[]
  has_more: boolean
}

export interface Account {
  id: string
  email: string
}

/** Fired when the server no longer accepts the session (expired or signed out elsewhere). */
export const SIGNED_OUT = 'firstlaunch:signed-out'

export async function api<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch('/api' + path, options)
  if (response.status === 401 && !path.startsWith('/auth/')) window.dispatchEvent(new Event(SIGNED_OUT))
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    throw new Error(typeof body?.detail === 'string' ? body.detail : 'The request could not be completed.')
  }
  return response.json() as Promise<T>
}

export function readableError(error: unknown) {
  return error instanceof Error ? error.message : 'Something went wrong. Try again.'
}

export function displayDate(value: string) {
  return new Date(value).toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' })
}

export interface Point { text: string; fact_ids: number[] }
export interface Claim { text: string; basis: 'evidence' | 'recommendation' | 'assumption'; fact_ids: number[] }
export interface BudgetLine { category: string; driver: string; scenario: string | null }
export interface Experiment { name: string; hypothesis: string; method: string; success_metric: string; fact_ids: number[] }
export interface Option { name: string; rationale: string; conditions: string; fact_ids: number[] }
export interface Area { name: string; rationale: string; conditions: string; fact_ids: number[] }

/** A place as OpenStreetMap returned it; bbox is [south, north, west, east]. */
export interface Place {
  name: string; latitude: number; longitude: number; bbox: [number, number, number, number]
  geojson: GeoJSON.Geometry | null; source: Source
}

/** GET /projects/{id}/map: the target area and suggested areas; competitor pins stay on the project. */
export interface MapData {
  location: string; geocoding: boolean; target: Place | null; areas: (Area & { place: Place | null })[]
}

export interface PlanSections {
  executive_summary: Claim[]
  target_users: Claim[]
  opportunity: Claim[]
  alternatives: Claim[]
  scope: Claim[]
  distribution: Claim[]
  pricing_logic: Claim[]
  budget: BudgetLine[]
  before_launch: Claim[]
  first_week: Claim[]
  days_30: Claim[]
  days_60: Claim[]
  days_90: Claim[]
  experiments: Experiment[]
  operations: Claim[]
  risks: Claim[]
  kpis: Claim[]
  open_questions: string[]
}

/** GET /projects/{id}/orchestration: the structured analysis, strategy and launch plan of a run. */
export interface Orchestration {
  analysis: { comparisons: Point[]; segments: Point[]; demand_signals: Point[]; conflicts: Point[]; missing_data: string[] } | null
  strategy: {
    gap: Point | null; positioning: Point | null; how_to_compete: Point[]; options: Option[]
    areas?: Area[]; assumptions: string[]; counterevidence: Point[]
  } | null
  plan: { revision: number; trigger: string; created_at: string; sections: PlanSections; research_notes?: ResearchNote[] } | null
}

export interface Citation {
  type: 'fact' | 'knowledge' | 'brief' | 'plan'; id: number; label: string; url: string; title: string | null; method: string; statement: string
}
export interface ChatMessage {
  id: number; request_id: string; role: 'user' | 'assistant'; content: string
  origin: 'saved_data' | 'web_research' | 'no_evidence' | 'error' | 'plan_update' | null
  cached: boolean; citations: Citation[]; plan_revision: number | null; added_revision: number | null; created_at: string
}
/** A sourced chat answer the user added to the plan. It is a note, not a competitor finding. */
export interface ResearchNote {
  message_id: number; question: string; text: string; basis: 'saved_data' | 'web_research'; citations: Citation[]; added_at: string
}
