import type { Job, Lead, Stats, SseEvent } from './types'

const BASE = ''

async function _json<T>(url: string, opts?: RequestInit): Promise<T> {
  const res = await fetch(BASE + url, opts)
  if (!res.ok) {
    const body = await res.text()
    throw new Error(`${res.status} ${res.statusText}: ${body}`)
  }
  return res.json() as Promise<T>
}

// ── Search ────────────────────────────────────────────────────────────────────

export async function startSearch(params: {
  query: string
  city: string
  max_results?: number
}): Promise<{ job_id: string }> {
  return _json('/api/search', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  })
}

// ── Jobs ──────────────────────────────────────────────────────────────────────

export async function getJobs(): Promise<Job[]> {
  return _json('/api/history')
}

export async function stopJob(jobId: string): Promise<{ ok: boolean; status: string }> {
  return _json(`/api/jobs/${jobId}/stop`, { method: 'POST' })
}

// ── Results ───────────────────────────────────────────────────────────────────

export async function getJobResults(jobId: string): Promise<{
  job_id: string
  status: string
  results: Lead[]
}> {
  return _json(`/api/jobs/${jobId}/results`)
}

// ── Stats ─────────────────────────────────────────────────────────────────────

export async function getStats(): Promise<Stats> {
  return _json('/api/stats')
}

// ── Enrichment ────────────────────────────────────────────────────────────────

export async function enrichLead(leadId: number): Promise<Lead> {
  return _json(`/api/enrich/${leadId}`, { method: 'POST' })
}

export async function enrichBatch(jobId: string): Promise<{ queued: number }> {
  return _json('/api/leads/enrich-batch', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ job_id: jobId }),
  })
}

// ── Feedback ──────────────────────────────────────────────────────────────────

export async function recordFeedback(
  leadId: number,
  label: 'good' | 'bad' | 'converted',
): Promise<{ ok: boolean }> {
  return _json('/api/feedback', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ lead_id: leadId, label }),
  })
}

// ── Pitch ─────────────────────────────────────────────────────────────────────

export async function getPitch(leadId: number): Promise<{ pitch: string }> {
  return _json(`/api/pitch/${leadId}`)
}

// ── Exports ───────────────────────────────────────────────────────────────────

export function exportCsvUrl(jobId: string, filter?: 'no_website'): string {
  const q = new URLSearchParams({ job_id: jobId })
  if (filter) q.set('filter', filter)
  return `/api/leads/export?${q}`
}

export function exportUrl(jobId: string, fmt: 'csv' | 'xlsx', noWebsite = false): string {
  const q = new URLSearchParams({ fmt })
  if (noWebsite) q.set('filter', 'no_website')
  return `/export/${jobId}?${q}`
}

// ── Mode ──────────────────────────────────────────────────────────────────────

export async function getMode(): Promise<{ mode: string }> {
  return _json('/api/mode')
}

// ── SSE helper ────────────────────────────────────────────────────────────────

export function streamJob(
  jobId: string,
  handlers: {
    onEvent?: (evt: SseEvent) => void
    onDone?: () => void
    onError?: (err: Event) => void
  },
): () => void {
  const es = new EventSource(`/stream/${jobId}`)

  es.onmessage = (e: MessageEvent) => {
    try {
      const evt = JSON.parse(e.data) as SseEvent
      handlers.onEvent?.(evt)
      if (evt.type === 'done' || evt.type === 'stopped' || evt.type === 'error') {
        es.close()
        handlers.onDone?.()
      }
    } catch {
      // malformed event — ignore
    }
  }

  es.onerror = (e) => {
    es.close()
    handlers.onError?.(e)
    handlers.onDone?.()
  }

  return () => es.close()
}
