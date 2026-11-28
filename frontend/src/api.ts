export type Mode = 'demo' | 'live'
export type Status = 'running' | 'complete' | 'partial' | 'failed' | 'interrupted'

export interface Config {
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
  events: { id: number; stage: 'scout' | 'research' | 'analysis' | 'outcome'; message: string; at: string }[]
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

export async function api<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch('/api' + path, options)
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
