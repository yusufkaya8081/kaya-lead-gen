import { useState, useEffect, useCallback, useRef, useMemo } from 'react'
import * as DropdownMenu from '@radix-ui/react-dropdown-menu'
import {
  Search, Sparkles, Globe, UserCheck, TrendingUp,
  Loader2, Download, RefreshCw, ChevronDown, FileText, Table2,
} from 'lucide-react'
import { cn } from '@/lib/utils'
import {
  startSearch, streamJob, stopJob, getJobResults,
  getStats, enrichLead, enrichBatch, exportUrl,
} from '@/lib/api'
import type { Lead, Stats, SseEvent } from '@/lib/types'
import { useToast } from '@/components/ui/Toast'
import { FilterBar, type FilterState } from '@/components/leads/FilterBar'
import { ProgressBanner } from '@/components/leads/ProgressBanner'
import { LeadsTable, type SortCol } from '@/components/leads/LeadsTable'
import { LeadDetailPanel } from '@/components/leads/LeadDetailPanel'
import { Skeleton } from '@/components/ui/Skeleton'

type JobState = 'idle' | 'running' | 'done' | 'stopped' | 'error'

interface ProspectorPageProps {
  viewJobId?: string | null
  onJobStarted?: (jobId: string) => void
  defaultMaxResults?: number
}

const DEFAULT_FILTERS: FilterState = { website: 'all', minReviews: 0, minRating: 0, text: '', outreach: 'all' }

const QUICK: { query: string; city: string; emoji: string }[] = [
  { query: 'plumbers', city: 'Manchester', emoji: '🔧' },
  { query: 'dentists', city: 'London', emoji: '🦷' },
  { query: 'accountants', city: 'Birmingham', emoji: '📊' },
  { query: 'gyms', city: 'Bristol', emoji: '💪' },
  { query: 'restaurants', city: 'Leeds', emoji: '🍽️' },
  { query: 'solicitors', city: 'Edinburgh', emoji: '⚖️' },
]

function isNoWebsite(lead: Lead) {
  return lead.website_status === 'NO_WEBSITE' || lead.has_website === false
}

function triggerDownload(url: string) {
  const a = document.createElement('a')
  a.href = url
  a.click()
}

// ── Export dropdown ────────────────────────────────────────────────────────────

function ExportDropdown({ jobId, noWebsiteFilter }: { jobId: string; noWebsiteFilter: boolean }) {
  const { toast } = useToast()

  const handle = (url: string, label: string) => {
    triggerDownload(url)
    toast('success', `${label} export started`)
  }

  return (
    <DropdownMenu.Root>
      <DropdownMenu.Trigger asChild>
        <button
          className={cn(
            'flex items-center gap-1.5 px-3 py-1.5 rounded-[var(--radius-md)]',
            'text-[12px] font-semibold border transition-colors cursor-pointer',
            'border-[var(--color-border)] text-[var(--color-text-secondary)]',
            'bg-[var(--color-bg-surface)] hover:bg-[var(--color-bg-hover)]',
            'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--color-accent)]',
          )}
          aria-label="Export options"
        >
          <Download size={11} /> Export <ChevronDown size={9} className="opacity-60" />
        </button>
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content
          align="end"
          sideOffset={4}
          className={cn(
            'z-50 min-w-[190px] rounded-[var(--radius-md)] border py-1',
            'border-[var(--color-border)] bg-[var(--color-bg-elevated)]',
            'shadow-[var(--shadow-md)]',
            'animate-in fade-in-0 zoom-in-95 data-[side=bottom]:slide-in-from-top-2',
          )}
        >
          <DropdownMenu.Item
            className={cn(
              'flex items-center gap-2.5 px-3 py-2 text-[12px] cursor-pointer outline-none',
              'text-[var(--color-text-secondary)] hover:bg-[var(--color-bg-hover)] hover:text-[var(--color-text-primary)]',
              'transition-colors rounded-[var(--radius-xs)] mx-1',
            )}
            onClick={() => handle(exportUrl(jobId, 'csv', noWebsiteFilter), 'CSV')}
          >
            <FileText size={12} className="text-[var(--color-text-muted)]" />
            Current view (CSV)
          </DropdownMenu.Item>
          <DropdownMenu.Item
            className={cn(
              'flex items-center gap-2.5 px-3 py-2 text-[12px] cursor-pointer outline-none',
              'text-[var(--color-danger)] hover:bg-[var(--color-danger-dim)]',
              'transition-colors rounded-[var(--radius-xs)] mx-1',
            )}
            onClick={() => handle(exportUrl(jobId, 'csv', true), 'Pitch list CSV')}
          >
            <Globe size={12} />
            Pitch list (no website)
          </DropdownMenu.Item>
          <DropdownMenu.Separator className="my-1 mx-1 h-px bg-[var(--color-border-subtle)]" />
          <DropdownMenu.Item
            className={cn(
              'flex items-center gap-2.5 px-3 py-2 text-[12px] cursor-pointer outline-none',
              'text-[var(--color-text-secondary)] hover:bg-[var(--color-bg-hover)] hover:text-[var(--color-text-primary)]',
              'transition-colors rounded-[var(--radius-xs)] mx-1',
            )}
            onClick={() => handle(exportUrl(jobId, 'xlsx', false), 'Excel')}
          >
            <Table2 size={12} className="text-[var(--color-text-muted)]" />
            Excel (full)
          </DropdownMenu.Item>
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  )
}

// ── Skeleton loaders ───────────────────────────────────────────────────────────

function StatCardSkeleton() {
  return (
    <div className="flex flex-col gap-3 rounded-[var(--radius-lg)] border p-4 bg-[var(--color-bg-surface)] border-[var(--color-border)]">
      <div className="flex items-center justify-between">
        <Skeleton className="h-2.5 w-16" />
        <Skeleton className="h-7 w-7 rounded-[var(--radius-md)]" />
      </div>
      <Skeleton className="h-7 w-12" />
    </div>
  )
}

function TableSkeleton() {
  return (
    <div className="divide-y divide-[var(--color-border-subtle)]">
      {Array.from({ length: 7 }).map((_, i) => (
        <div key={i} className="flex items-center gap-3 px-4 py-3.5" style={{ opacity: 1 - i * 0.08 }}>
          <Skeleton className="w-8 h-5 flex-shrink-0" />
          <div className="flex flex-col gap-1.5 flex-1 min-w-0">
            <Skeleton className="h-3.5 w-48" />
            <Skeleton className="h-2.5 w-28" />
          </div>
          <Skeleton className="w-12 h-4 hidden sm:block" />
          <Skeleton className="w-10 h-4 hidden sm:block" />
          <Skeleton className="w-8 h-4 hidden sm:block" />
          <Skeleton className="w-20 h-6 flex-shrink-0" />
        </div>
      ))}
    </div>
  )
}

// ── Main page ──────────────────────────────────────────────────────────────────

export function ProspectorPage({ viewJobId, onJobStarted, defaultMaxResults = 40 }: ProspectorPageProps) {
  // ── Form ──────────────────────────────────────────────────────────────────
  const [query, setQuery] = useState('')
  const [city, setCity] = useState('')
  const [maxResults, setMaxResults] = useState(defaultMaxResults)

  useEffect(() => { setMaxResults(defaultMaxResults) }, [defaultMaxResults])

  // ── Job ───────────────────────────────────────────────────────────────────
  const [jobId, setJobId] = useState<string | null>(null)
  const [jobState, setJobState] = useState<JobState>('idle')
  const [progress, setProgress] = useState({ stage: '', message: '', total: null as number | null })
  const [stopping, setStopping] = useState(false)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)
  const [isLoadingHistory, setIsLoadingHistory] = useState(false)

  // ── Data ──────────────────────────────────────────────────────────────────
  const [leads, setLeads] = useState<Lead[]>([])
  const [stats, setStats] = useState<Stats | null>(null)

  // ── Enrichment ────────────────────────────────────────────────────────────
  const [enrichingIds, setEnrichingIds] = useState<Set<number>>(new Set())
  const [bulkEnriching, setBulkEnriching] = useState(false)

  // ── UI state ──────────────────────────────────────────────────────────────
  const [selectedLeadId, setSelectedLeadId] = useState<number | null>(null)
  const [sortCol, setSortCol] = useState<SortCol>('score')
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('desc')
  const [filters, setFilters] = useState<FilterState>(DEFAULT_FILTERS)

  const stopStreamRef = useRef<(() => void) | null>(null)
  const { toast } = useToast()

  // ── Stats ─────────────────────────────────────────────────────────────────
  useEffect(() => { getStats().then(setStats).catch(() => {}) }, [])
  useEffect(() => {
    if (jobState === 'done' || jobState === 'stopped') {
      getStats().then(setStats).catch(() => {})
    }
  }, [jobState])

  // ── Load job from sidebar ─────────────────────────────────────────────────
  const loadJobFromHistory = useCallback(async (id: string) => {
    stopStreamRef.current?.()
    stopStreamRef.current = null
    setJobId(id)
    setLeads([])
    setFilters(DEFAULT_FILTERS)
    setSelectedLeadId(null)
    setErrorMsg(null)
    setIsLoadingHistory(true)
    setJobState('running')
    try {
      const { results, status } = await getJobResults(id)
      setLeads(results)
      let next: JobState = 'done'
      if (status === 'stopped') next = 'stopped'
      else if (status === 'error') next = 'error'
      setJobState(next)
    } catch {
      setJobState('error')
      setErrorMsg('Failed to load job results')
    } finally {
      setIsLoadingHistory(false)
    }
  }, [])

  useEffect(() => {
    if (!viewJobId || viewJobId === jobId) return
    loadJobFromHistory(viewJobId)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [viewJobId])

  // ── Search submit ─────────────────────────────────────────────────────────
  const handleSearch = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!query.trim() || !city.trim()) return

    stopStreamRef.current?.()
    stopStreamRef.current = null

    setLeads([])
    setFilters(DEFAULT_FILTERS)
    setSelectedLeadId(null)
    setJobState('running')
    setStopping(false)
    setErrorMsg(null)
    setIsLoadingHistory(false)
    setProgress({ stage: 'starting', message: 'Starting search…', total: null })

    try {
      const { job_id } = await startSearch({ query: query.trim(), city: city.trim(), max_results: maxResults })
      setJobId(job_id)
      onJobStarted?.(job_id)

      const stopStream = streamJob(job_id, {
        onEvent: (evt: SseEvent) => {
          switch (evt.type) {
            case 'progress':
              setProgress({
                stage: evt.stage ?? '',
                message: evt.message ?? '',
                total: evt.count ?? null,
              })
              break
            case 'result':
              setLeads((prev) => {
                if (prev.some((l) => l.id === evt.business.id)) return prev
                return [...prev, evt.business]
              })
              break
            case 'score_update':
              setLeads((prev) =>
                prev.map((l) =>
                  l.id === evt.lead_id
                    ? { ...l, score: evt.score, score_reason: evt.reason, pitch_text: evt.pitch ?? l.pitch_text }
                    : l,
                ),
              )
              break
            case 'done':
              setJobState('done')
              break
            case 'stopped':
              setJobState('stopped')
              setStopping(false)
              break
            case 'error':
              setJobState('error')
              setErrorMsg(evt.message)
              setStopping(false)
              break
          }
        },
        onDone: () => { stopStreamRef.current = null },
        onError: () => {
          setJobState('error')
          setErrorMsg('Stream connection lost')
          setStopping(false)
        },
      })

      stopStreamRef.current = stopStream
    } catch (err) {
      setJobState('error')
      setErrorMsg(err instanceof Error ? err.message : 'Search failed')
    }
  }

  const handleStop = async () => {
    if (!jobId || stopping) return
    setStopping(true)
    try { await stopJob(jobId) } catch { setStopping(false) }
  }

  // ── Sort ──────────────────────────────────────────────────────────────────
  const handleSort = (col: SortCol) => {
    if (col === sortCol) setSortDir((d) => (d === 'asc' ? 'desc' : 'asc'))
    else { setSortCol(col); setSortDir('desc') }
  }

  // ── Enrich ────────────────────────────────────────────────────────────────
  const handleEnrich = useCallback(async (leadId: number) => {
    setEnrichingIds((prev) => new Set(prev).add(leadId))
    try {
      const enriched = await enrichLead(leadId)
      setLeads((prev) =>
        prev.map((l) => (l.id === leadId ? { ...enriched, _last_feedback: l._last_feedback } : l)),
      )
    } catch {
      toast('error', 'Enrichment failed')
    } finally {
      setEnrichingIds((prev) => { const n = new Set(prev); n.delete(leadId); return n })
    }
  }, [toast])

  const handleBulkEnrich = async () => {
    if (!jobId || bulkEnriching) return
    setBulkEnriching(true)
    try {
      const { queued } = await enrichBatch(jobId)
      toast('info', `Enriching ${queued} leads in background…`)
      setTimeout(async () => {
        try {
          const { results } = await getJobResults(jobId)
          setLeads(results)
          toast('success', 'Enrichment complete')
        } catch { /* ignore */ }
        setBulkEnriching(false)
      }, 6000)
    } catch {
      toast('error', 'Batch enrichment failed')
      setBulkEnriching(false)
    }
  }

  // ── Feedback ──────────────────────────────────────────────────────────────
  const handleFeedback = useCallback((leadId: number, label: 'good' | 'bad' | 'converted') => {
    setLeads((prev) => prev.map((l) => (l.id === leadId ? { ...l, _last_feedback: label } : l)))
  }, [])

  const handleLeadUpdate = useCallback((updated: Lead) => {
    setLeads((prev) => prev.map((l) => (l.id === updated.id ? updated : l)))
  }, [])

  // ── Derived ───────────────────────────────────────────────────────────────
  const selectedLead = useMemo(
    () => (selectedLeadId !== null ? (leads.find((l) => l.id === selectedLeadId) ?? null) : null),
    [selectedLeadId, leads],
  )

  const derivedStats = useMemo(() => {
    const noWebsite = leads.filter(isNoWebsite).length
    const enriched = leads.filter((l) => l.enriched_at).length
    const scored = leads.filter((l) => l.score !== null)
    const avgScore = scored.length > 0
      ? Math.round(scored.reduce((s, l) => s + (l.score ?? 0), 0) / scored.length)
      : null
    const high = scored.filter((l) => (l.score ?? 0) >= 70).length
    const mid = scored.filter((l) => (l.score ?? 0) >= 40 && (l.score ?? 0) < 70).length
    const low = scored.filter((l) => (l.score ?? 0) < 40).length
    return {
      total: leads.length, noWebsite, enriched, avgScore,
      scoreDist: scored.length > 0 ? { high, mid, low, scored: scored.length } : undefined,
    }
  }, [leads])

  const displayLeads = useMemo(() => {
    const filtered = leads.filter((l) => {
      if (filters.website === 'no_website' && !isNoWebsite(l)) return false
      if (filters.website === 'has_website' && isNoWebsite(l)) return false
      if (filters.minReviews > 0 && (l.review_count ?? 0) < filters.minReviews) return false
      if (filters.minRating > 0 && (l.rating ?? 0) < filters.minRating) return false
      if (filters.text && !l.name.toLowerCase().includes(filters.text.toLowerCase())) return false
      if (filters.outreach === 'ready' && l.outreach_tier !== 'ready') return false
      if (filters.outreach === 'warm_plus' && l.outreach_tier !== 'ready' && l.outreach_tier !== 'warm') return false
      return true
    })

    return filtered.slice().sort((a, b) => {
      if (sortCol === 'score') {
        const aNo = isNoWebsite(a), bNo = isNoWebsite(b)
        if (aNo !== bNo) return aNo ? -1 : 1
        const diff = (b.score ?? -1) - (a.score ?? -1)
        if (diff !== 0) return sortDir === 'desc' ? diff : -diff
        return (b.review_count ?? 0) - (a.review_count ?? 0)
      }
      if (sortCol === 'reviews') {
        const diff = (a.review_count ?? -1) - (b.review_count ?? -1)
        return sortDir === 'desc' ? -diff : diff
      }
      if (sortCol === 'rating') {
        const diff = (a.rating ?? -1) - (b.rating ?? -1)
        return sortDir === 'desc' ? -diff : diff
      }
      if (sortCol === 'name') {
        const diff = a.name.localeCompare(b.name)
        return sortDir === 'desc' ? -diff : diff
      }
      return 0
    })
  }, [leads, filters, sortCol, sortDir])

  const isRunning = jobState === 'running'
  const hasLeads = leads.length > 0
  const isIdle = jobState === 'idle'
  const isFirstRun = stats !== null && stats.jobs_run === 0 && isIdle

  // ── Quick suggestion handler ──────────────────────────────────────────────
  const handleSuggestion = (q: string, c: string) => {
    setQuery(q)
    setCity(c)
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }

  // ── Render ────────────────────────────────────────────────────────────────
  return (
    <div className="flex flex-col h-full overflow-hidden">
      <div className="flex-1 overflow-y-auto">
        <div className="flex flex-col gap-5 p-5 pb-8">

          {/* ── Search bar ── */}
          <form onSubmit={handleSearch}>
            <div className={cn(
              'flex items-stretch rounded-[var(--radius-lg)] border overflow-hidden',
              'border-[var(--color-border)] bg-[var(--color-bg-surface)]',
              'focus-within:border-[var(--color-accent)] focus-within:shadow-[var(--shadow-glow)]',
              'transition-all duration-150',
            )}>
              <div className="flex items-center gap-2 pl-4 text-[var(--color-text-muted)] flex-shrink-0">
                <Search size={16} />
              </div>
              <input
                type="text"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Business type (e.g. plumbers, dentists, gyms)"
                aria-label="Business type"
                className={cn(
                  'flex-1 min-w-0 bg-transparent px-3 py-3 text-[14px]',
                  'text-[var(--color-text-primary)] placeholder:text-[var(--color-text-disabled)]',
                  'outline-none',
                )}
              />
              <div className="w-px self-stretch bg-[var(--color-border)]" />
              <input
                type="text"
                value={city}
                onChange={(e) => setCity(e.target.value)}
                placeholder="City or region"
                aria-label="City or region"
                className={cn(
                  'w-44 bg-transparent px-3 py-3 text-[14px]',
                  'text-[var(--color-text-primary)] placeholder:text-[var(--color-text-disabled)]',
                  'outline-none',
                )}
              />
              <div className="w-px self-stretch bg-[var(--color-border)]" />
              <select
                value={maxResults}
                onChange={(e) => setMaxResults(Number(e.target.value))}
                aria-label="Max results"
                className={cn(
                  'w-24 bg-transparent px-2 text-[13px]',
                  'text-[var(--color-text-secondary)] outline-none cursor-pointer',
                  'bg-[var(--color-bg-surface)]',
                )}
              >
                {[20, 40, 60, 100].map((n) => (
                  <option key={n} value={n}>{n} results</option>
                ))}
              </select>
              <button
                type="submit"
                disabled={isRunning}
                className={cn(
                  'flex items-center gap-2 px-5 text-[13px] font-semibold flex-shrink-0',
                  'bg-[var(--color-accent)] text-white hover:bg-[var(--color-accent-hover)] transition-colors cursor-pointer',
                  'disabled:opacity-60 disabled:cursor-not-allowed',
                  'active:scale-[0.97] transition-transform',
                )}
              >
                {isRunning ? <Loader2 size={14} className="animate-spin" /> : <Search size={14} />}
                {isRunning ? 'Running…' : 'Search'}
              </button>
            </div>

            {/* Quick suggestions */}
            <div className="flex items-center gap-2 flex-wrap mt-2">
              <span className="text-[11px] text-[var(--color-text-disabled)]">Try:</span>
              {QUICK.map((s) => (
                <button
                  type="button"
                  key={`${s.query}-${s.city}`}
                  onClick={() => { setQuery(s.query); setCity(s.city) }}
                  className={cn(
                    'text-[11px] font-medium px-2.5 py-1 rounded-full cursor-pointer',
                    'border border-[var(--color-border)] text-[var(--color-text-muted)]',
                    'hover:border-[var(--color-accent-border)] hover:text-[var(--color-accent)] transition-colors',
                    'active:scale-[0.97] transition-transform',
                  )}
                >
                  {s.emoji} {s.query} · {s.city}
                </button>
              ))}
            </div>
          </form>

          {/* ── Global stats ── */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            {stats === null ? (
              <>
                <StatCardSkeleton />
                <StatCardSkeleton />
                <StatCardSkeleton />
                <StatCardSkeleton />
              </>
            ) : (
              <>
                {([
                  { label: 'Total Leads', value: stats.total_leads, icon: <Sparkles size={14} />, accent: true },
                  { label: 'No Website', value: stats.no_website, icon: <Globe size={14} />, accent: false },
                  { label: 'Enriched', value: stats.enriched, icon: <UserCheck size={14} />, accent: false },
                  { label: 'Conversions', value: stats.conversions, icon: <TrendingUp size={14} />, accent: false },
                ] as const).map((card) => (
                  <div
                    key={card.label}
                    className={cn(
                      'flex flex-col gap-3 rounded-[var(--radius-lg)] border p-4',
                      'bg-[var(--color-bg-surface)] border-[var(--color-border)]',
                      card.accent && 'border-[var(--color-accent-border)] bg-[var(--color-accent-dim)]',
                    )}
                  >
                    <div className="flex items-center justify-between">
                      <span className="text-[11px] font-semibold uppercase tracking-widest text-[var(--color-text-muted)]">
                        {card.label}
                      </span>
                      <span className={cn(
                        'flex items-center justify-center w-7 h-7 rounded-[var(--radius-md)]',
                        card.accent
                          ? 'bg-[var(--color-accent)] text-white'
                          : 'bg-[var(--color-bg-elevated)] text-[var(--color-text-muted)]',
                      )}>
                        {card.icon}
                      </span>
                    </div>
                    <div className="text-[26px] font-bold leading-none text-[var(--color-text-primary)] tracking-tight tabular-nums">
                      {card.value}
                    </div>
                    {/* No-website ratio mini bar */}
                    {card.label === 'No Website' && stats.total_leads > 0 && (
                      <div className="h-1 rounded-full overflow-hidden bg-[var(--color-bg-elevated)]">
                        <div
                          className="h-full bg-[var(--color-danger)] rounded-full transition-all duration-700"
                          style={{ width: `${Math.min(100, (stats.no_website / stats.total_leads) * 100)}%` }}
                        />
                      </div>
                    )}
                    {/* Conversion rate mini bar */}
                    {card.label === 'Conversions' && stats.enriched > 0 && (
                      <div className="h-1 rounded-full overflow-hidden bg-[var(--color-bg-elevated)]">
                        <div
                          className="h-full bg-[var(--color-success)] rounded-full transition-all duration-700"
                          style={{ width: `${Math.min(100, (stats.conversions / Math.max(1, stats.enriched)) * 100)}%` }}
                        />
                      </div>
                    )}
                  </div>
                ))}
              </>
            )}
          </div>

          {/* ── Results card ── */}
          <div className={cn(
            'rounded-[var(--radius-lg)] border overflow-hidden',
            'border-[var(--color-border)] bg-[var(--color-bg-surface)]',
          )}>
            {/* Indeterminate progress bar while running */}
            {isRunning && (
              <div className="h-0.5 bg-[var(--color-bg-elevated)] overflow-hidden">
                <div className="h-full w-1/3 bg-[var(--color-accent)] animate-[scan_1.6s_ease-in-out_infinite]" />
              </div>
            )}

            {/* Progress banner */}
            {isRunning && (
              <ProgressBanner
                stage={progress.stage}
                message={progress.message}
                count={leads.length}
                total={progress.total}
                onStop={handleStop}
                stopping={stopping}
              />
            )}

            {/* Done banner */}
            {jobState === 'done' && hasLeads && (
              <div className="flex items-center justify-between gap-3 px-4 py-2.5 border-b border-[var(--color-border-subtle)] bg-[var(--color-success-dim)]">
                <span className="text-[12px] font-medium text-[var(--color-success)]">
                  ✓ Complete — {leads.length} leads found
                  {derivedStats.noWebsite > 0 && (
                    <span className="ml-2 opacity-80">· {derivedStats.noWebsite} without website</span>
                  )}
                </span>
                <button
                  onClick={handleBulkEnrich}
                  disabled={bulkEnriching}
                  className={cn(
                    'flex items-center gap-1.5 px-3 py-1.5 rounded-[var(--radius-md)]',
                    'text-[12px] font-semibold border transition-colors cursor-pointer',
                    bulkEnriching
                      ? 'opacity-50 cursor-not-allowed border-[var(--color-border)] text-[var(--color-text-muted)]'
                      : 'border-[var(--color-border)] text-[var(--color-text-secondary)] bg-[var(--color-bg-surface)] hover:bg-[var(--color-bg-hover)]',
                  )}
                >
                  {bulkEnriching ? <Loader2 size={11} className="animate-spin" /> : <RefreshCw size={11} />}
                  {bulkEnriching ? 'Enriching…' : 'Enrich all'}
                </button>
              </div>
            )}

            {/* Stopped banner */}
            {jobState === 'stopped' && (
              <div className="flex items-center gap-3 px-4 py-2.5 border-b border-[var(--color-border-subtle)] bg-[var(--color-warning-dim)]">
                <span className="text-[12px] font-medium text-[var(--color-warning)]">
                  ⏹ Stopped — {leads.length} leads collected
                </span>
              </div>
            )}

            {/* Error banner */}
            {jobState === 'error' && (
              <div className="flex items-center justify-between gap-3 px-4 py-2.5 border-b border-[var(--color-border-subtle)] bg-[var(--color-danger-dim)]">
                <span className="text-[12px] font-medium text-[var(--color-danger)]">
                  ✗ {errorMsg ?? 'An error occurred'}
                </span>
                <button
                  onClick={() => setJobState('idle')}
                  className="text-[11px] text-[var(--color-danger)] underline cursor-pointer hover:opacity-80"
                >
                  Dismiss
                </button>
              </div>
            )}

            {/* Filter bar */}
            {hasLeads && (
              <FilterBar filters={filters} onChange={setFilters} stats={derivedStats} />
            )}

            {/* Toolbar */}
            <div className="flex items-center justify-between gap-3 px-4 py-3 border-b border-[var(--color-border-subtle)]">
              <div className="flex items-center gap-2">
                <span className="text-[13px] font-semibold text-[var(--color-text-primary)]">Leads</span>
                <span className="text-[11px] font-medium px-2 py-0.5 rounded-full bg-[var(--color-bg-elevated)] text-[var(--color-text-muted)]">
                  {displayLeads.length}
                </span>
                {displayLeads.length !== leads.length && (
                  <span className="text-[11px] text-[var(--color-text-disabled)]">of {leads.length}</span>
                )}
              </div>
              <div className="flex items-center gap-2">
                {isRunning && !hasLeads && (
                  <span className="text-[11px] text-[var(--color-text-muted)] animate-pulse">Searching…</span>
                )}
                {jobId && !isRunning && hasLeads && (
                  <ExportDropdown
                    jobId={jobId}
                    noWebsiteFilter={filters.website === 'no_website'}
                  />
                )}
              </div>
            </div>

            {/* Table / skeleton / empty state */}
            {displayLeads.length > 0 ? (
              <LeadsTable
                leads={displayLeads}
                enrichingIds={enrichingIds}
                onLeadClick={(lead) => setSelectedLeadId(lead.id)}
                onEnrich={handleEnrich}
                onFeedback={handleFeedback}
                sortCol={sortCol}
                sortDir={sortDir}
                onSort={handleSort}
              />
            ) : isLoadingHistory ? (
              <TableSkeleton />
            ) : isFirstRun ? (
              <WelcomeState onSuggestion={handleSuggestion} />
            ) : (isIdle || (isRunning && !hasLeads)) ? (
              <EmptyState running={isRunning} onSuggestion={handleSuggestion} />
            ) : (
              <div className="flex flex-col items-center justify-center py-12 gap-2">
                <p className="text-[14px] font-medium text-[var(--color-text-secondary)]">No leads match your filters</p>
                <button
                  onClick={() => setFilters(DEFAULT_FILTERS)}
                  className="text-[12px] text-[var(--color-accent)] hover:underline cursor-pointer"
                >
                  Clear filters
                </button>
              </div>
            )}
          </div>

        </div>
      </div>

      {/* Detail panel */}
      <LeadDetailPanel
        lead={selectedLead}
        enriching={selectedLeadId !== null && enrichingIds.has(selectedLeadId)}
        onClose={() => setSelectedLeadId(null)}
        onLeadUpdate={handleLeadUpdate}
        onEnrich={handleEnrich}
        onFeedback={handleFeedback}
      />
    </div>
  )
}

// ── Empty / welcome states ─────────────────────────────────────────────────────

function WelcomeState({ onSuggestion }: { onSuggestion: (q: string, c: string) => void }) {
  return (
    <div className="flex flex-col items-center justify-center py-16 px-6 gap-6 text-center">
      <div className={cn(
        'flex items-center justify-center w-14 h-14 rounded-[var(--radius-xl)]',
        'bg-[var(--color-accent-dim)] border border-[var(--color-accent-border)]',
      )}>
        <Search size={24} className="text-[var(--color-accent)]" />
      </div>

      <div>
        <div className="text-[18px] font-bold text-[var(--color-text-primary)] mb-1.5 tracking-tight">
          Find your first client
        </div>
        <div className="text-[13px] text-[var(--color-text-muted)] max-w-sm leading-relaxed">
          Search Google Maps for any business type in any UK city.
          Kaya surfaces leads with no website — your warmest pitch opportunities.
        </div>
      </div>

      <div className="flex flex-col gap-2 w-full max-w-sm">
        <span className="text-[11px] font-semibold uppercase tracking-widest text-[var(--color-text-disabled)]">
          Quick starts
        </span>
        <div className="grid grid-cols-2 gap-2">
          {QUICK.map((s) => (
            <button
              key={`${s.query}-${s.city}`}
              onClick={() => onSuggestion(s.query, s.city)}
              className={cn(
                'flex items-center gap-2 px-3 py-2.5 rounded-[var(--radius-md)] cursor-pointer text-left',
                'border border-[var(--color-border)] bg-[var(--color-bg-elevated)]',
                'hover:border-[var(--color-accent-border)] hover:bg-[var(--color-accent-dim)]',
                'transition-all duration-150 group',
              )}
            >
              <span className="text-[15px]">{s.emoji}</span>
              <div>
                <div className="text-[12px] font-semibold text-[var(--color-text-primary)] group-hover:text-[var(--color-accent)] transition-colors">
                  {s.query}
                </div>
                <div className="text-[10px] text-[var(--color-text-muted)]">{s.city}</div>
              </div>
            </button>
          ))}
        </div>
      </div>
    </div>
  )
}

function EmptyState({ running, onSuggestion }: { running: boolean; onSuggestion: (q: string, c: string) => void }) {
  return (
    <div className="flex flex-col items-center justify-center py-14 gap-4">
      <div className={cn(
        'flex items-center justify-center w-12 h-12 rounded-[var(--radius-xl)]',
        'bg-[var(--color-accent-dim)] border border-[var(--color-accent-border)]',
      )}>
        {running
          ? <Loader2 size={20} className="text-[var(--color-accent)] animate-spin" />
          : <Search size={20} className="text-[var(--color-accent)]" />}
      </div>
      <div className="text-center">
        <div className="text-[15px] font-semibold text-[var(--color-text-primary)]">
          {running ? 'Finding leads…' : 'Find your next client'}
        </div>
        <div className="text-[13px] text-[var(--color-text-muted)] max-w-xs mt-1 leading-relaxed">
          {running
            ? 'Results stream in as they are discovered'
            : 'Enter a business type and city above to start building your pitch list.'}
        </div>
      </div>
      {!running && (
        <div className="flex items-center gap-2 flex-wrap justify-center mt-1">
          {QUICK.slice(0, 4).map((s) => (
            <button
              key={`${s.query}-${s.city}`}
              onClick={() => onSuggestion(s.query, s.city)}
              className={cn(
                'text-[11px] font-medium px-2.5 py-1 rounded-full cursor-pointer',
                'border border-[var(--color-border)] text-[var(--color-text-muted)]',
                'hover:border-[var(--color-accent-border)] hover:text-[var(--color-accent)] transition-colors',
              )}
            >
              {s.emoji} {s.query} · {s.city}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}
