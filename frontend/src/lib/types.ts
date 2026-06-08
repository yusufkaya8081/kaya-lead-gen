// ── Domain types ─────────────────────────────────────────────────────────────

export interface Lead {
  id: number
  job_id: string
  name: string
  category: string | null
  address: string | null
  phone: string | null
  website_url: string | null
  website_status: string | null
  has_website: boolean | null
  rating: number | null
  review_count: number | null
  score: number | null
  score_reason: string | null
  pitch_text: string | null
  // enrichment
  email_found: string | null
  email_confidence: string | null
  email_all: string[]
  email_pattern: string | null
  mx_valid: boolean | null
  catch_all: boolean | null
  email_is_role: boolean | null
  email_is_disposable: boolean | null
  owner_name: string | null
  owner_title: string | null
  owner_source: string | null
  owner_linkedin_url: string | null
  linkedin_url: string | null
  facebook_url: string | null
  instagram_url: string | null
  // geo
  place_id: string | null
  maps_url: string | null
  latitude: number | null
  longitude: number | null
  // timestamps
  scraped_at: string | null
  enriched_at: string | null
  // outreach readiness
  outreach_tier: 'ready' | 'warm' | 'cold' | null
  // ui-side state
  _last_feedback?: 'good' | 'bad' | 'converted' | null
}

export interface Job {
  id: string
  niche: string
  query?: string
  city: string
  status: 'pending' | 'running' | 'scoring' | 'stopping' | 'done' | 'stopped' | 'error'
  total: number | null
  no_website_count: number | null
  created_at: string
  finished_at?: string | null
}

export interface Stats {
  total_leads: number
  no_website: number
  enriched: number
  conversions: number
  jobs_run: number
}

// ── SSE event types ───────────────────────────────────────────────────────────

export type SseEventType =
  | 'progress'
  | 'result'
  | 'score_update'
  | 'done'
  | 'stopped'
  | 'error'

export interface SseProgressEvent {
  type: 'progress'
  stage?: string
  message?: string
  count?: number
}

export interface SseResultEvent {
  type: 'result'
  business: Lead
}

export interface SseScoreUpdateEvent {
  type: 'score_update'
  lead_id: number
  score: number
  reason: string
  pitch?: string
}

export interface SseDoneEvent {
  type: 'done'
  total: number
  duplicates?: number
  has_website?: number
  no_website?: number
}

export interface SseStoppedEvent {
  type: 'stopped'
  total?: number
}

export interface SseErrorEvent {
  type: 'error'
  message: string
}

export type SseEvent =
  | SseProgressEvent
  | SseResultEvent
  | SseScoreUpdateEvent
  | SseDoneEvent
  | SseStoppedEvent
  | SseErrorEvent
