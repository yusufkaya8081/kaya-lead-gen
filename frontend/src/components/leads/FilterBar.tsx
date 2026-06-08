import { Search, X } from 'lucide-react'
import { cn } from '@/lib/utils'

export interface FilterState {
  website: 'all' | 'no_website' | 'has_website'
  minReviews: number
  minRating: number
  text: string
  outreach: 'all' | 'ready' | 'warm_plus'
}

interface FilterBarProps {
  filters: FilterState
  onChange: (next: FilterState) => void
  stats: {
    total: number
    noWebsite: number
    enriched: number
    avgScore: number | null
    scoreDist?: { high: number; mid: number; low: number; scored: number }
  }
}

const WEBSITE_OPTS: { value: FilterState['website']; label: string }[] = [
  { value: 'all', label: 'All' },
  { value: 'no_website', label: 'No website' },
  { value: 'has_website', label: 'Has website' },
]

const REVIEW_OPTS = [0, 5, 10, 25, 50]
const RATING_OPTS = [0, 3.0, 4.0, 4.5]
const OUTREACH_OPTS: { value: FilterState['outreach']; label: string }[] = [
  { value: 'all', label: 'All' },
  { value: 'ready', label: 'Ready' },
  { value: 'warm_plus', label: 'Warm+' },
]

export function FilterBar({ filters, onChange, stats }: FilterBarProps) {
  const noWebsitePct = stats.total > 0
    ? Math.round((stats.noWebsite / stats.total) * 100)
    : 0

  return (
    <div className="flex flex-col gap-2.5 px-4 py-3 border-b border-[var(--color-border-subtle)]">
      {/* Stats strip */}
      <div className="flex items-center gap-5 flex-wrap">
        {/* Total */}
        <div className="flex items-baseline gap-1.5">
          <span className="text-[15px] font-bold leading-none tabular-nums text-[var(--color-text-primary)]">
            {stats.total}
          </span>
          <span className="text-[11px] text-[var(--color-text-muted)]">Total</span>
        </div>

        {/* No site with mini bar */}
        <div className="flex items-center gap-1.5">
          <span className="text-[15px] font-bold leading-none tabular-nums text-[var(--color-danger)]">
            {stats.noWebsite}
          </span>
          <span className="text-[11px] text-[var(--color-text-muted)]">No site</span>
          {stats.total > 0 && (
            <div className="flex items-center gap-1 ml-0.5" title={`${noWebsitePct}% have no website`}>
              <div className="w-14 h-1.5 rounded-full overflow-hidden bg-[var(--color-bg-elevated)]">
                <div
                  className="h-full bg-[var(--color-danger)] rounded-full transition-all duration-500"
                  style={{ width: `${noWebsitePct}%` }}
                />
              </div>
              <span className="text-[10px] text-[var(--color-text-disabled)] tabular-nums">{noWebsitePct}%</span>
            </div>
          )}
        </div>

        {/* Enriched */}
        <div className="flex items-baseline gap-1.5">
          <span className="text-[15px] font-bold leading-none tabular-nums text-[var(--color-text-primary)]">
            {stats.enriched}
          </span>
          <span className="text-[11px] text-[var(--color-text-muted)]">Enriched</span>
        </div>

        {/* Avg score with distribution bar */}
        <div className="flex items-center gap-1.5">
          <span className="text-[15px] font-bold leading-none tabular-nums text-[var(--color-text-primary)]">
            {stats.avgScore !== null ? stats.avgScore : '—'}
          </span>
          <span className="text-[11px] text-[var(--color-text-muted)]">Avg score</span>
          {stats.scoreDist && stats.scoreDist.scored > 0 && (
            <div
              className="flex h-1.5 w-16 rounded-full overflow-hidden ml-0.5"
              title={`High: ${stats.scoreDist.high}, Mid: ${stats.scoreDist.mid}, Low: ${stats.scoreDist.low}`}
            >
              <div
                className="bg-[var(--color-success)] transition-all duration-500"
                style={{ width: `${(stats.scoreDist.high / stats.scoreDist.scored) * 100}%` }}
              />
              <div
                className="bg-[var(--color-warning)] transition-all duration-500"
                style={{ width: `${(stats.scoreDist.mid / stats.scoreDist.scored) * 100}%` }}
              />
              <div
                className="bg-[var(--color-text-disabled)] transition-all duration-500"
                style={{ width: `${(stats.scoreDist.low / stats.scoreDist.scored) * 100}%` }}
              />
            </div>
          )}
        </div>
      </div>

      {/* Filter controls */}
      <div className="flex items-center gap-2 flex-wrap">
        {/* Website toggle */}
        <div
          role="group"
          aria-label="Filter by website status"
          className="flex items-center rounded-[var(--radius-md)] border border-[var(--color-border)] overflow-hidden"
        >
          {WEBSITE_OPTS.map((opt) => (
            <button
              key={opt.value}
              onClick={() => onChange({ ...filters, website: opt.value })}
              aria-pressed={filters.website === opt.value}
              className={cn(
                'px-3 py-1.5 text-[12px] font-medium transition-colors cursor-pointer',
                filters.website === opt.value
                  ? 'bg-[var(--color-accent-dim)] text-[var(--color-accent)]'
                  : 'text-[var(--color-text-muted)] hover:bg-[var(--color-bg-hover)] hover:text-[var(--color-text-secondary)]',
              )}
            >
              {opt.label}
            </button>
          ))}
        </div>

        {/* Outreach toggle */}
        <div
          role="group"
          aria-label="Filter by outreach tier"
          className="flex items-center rounded-[var(--radius-md)] border border-[var(--color-border)] overflow-hidden"
        >
          {OUTREACH_OPTS.map((opt) => (
            <button
              key={opt.value}
              onClick={() => onChange({ ...filters, outreach: opt.value })}
              aria-pressed={filters.outreach === opt.value}
              className={cn(
                'px-3 py-1.5 text-[12px] font-medium transition-colors cursor-pointer',
                filters.outreach === opt.value
                  ? 'bg-[var(--color-accent-dim)] text-[var(--color-accent)]'
                  : 'text-[var(--color-text-muted)] hover:bg-[var(--color-bg-hover)] hover:text-[var(--color-text-secondary)]',
              )}
            >
              {opt.label}
            </button>
          ))}
        </div>

        {/* Min reviews */}
        <select
          value={filters.minReviews}
          onChange={(e) => onChange({ ...filters, minReviews: Number(e.target.value) })}
          aria-label="Minimum reviews"
          className={cn(
            'rounded-[var(--radius-md)] border border-[var(--color-border)] px-2.5 py-1.5',
            'text-[12px] text-[var(--color-text-secondary)] bg-[var(--color-bg-surface)]',
            'cursor-pointer outline-none focus:border-[var(--color-accent)]',
          )}
        >
          {REVIEW_OPTS.map((v) => (
            <option key={v} value={v}>{v === 0 ? 'Any reviews' : `${v}+ reviews`}</option>
          ))}
        </select>

        {/* Min rating */}
        <select
          value={filters.minRating}
          onChange={(e) => onChange({ ...filters, minRating: Number(e.target.value) })}
          aria-label="Minimum rating"
          className={cn(
            'rounded-[var(--radius-md)] border border-[var(--color-border)] px-2.5 py-1.5',
            'text-[12px] text-[var(--color-text-secondary)] bg-[var(--color-bg-surface)]',
            'cursor-pointer outline-none focus:border-[var(--color-accent)]',
          )}
        >
          {RATING_OPTS.map((v) => (
            <option key={v} value={v}>{v === 0 ? 'Any rating' : `${v}+ ★`}</option>
          ))}
        </select>

        {/* Text search */}
        <div className="relative flex items-center">
          <Search size={12} className="absolute left-2.5 text-[var(--color-text-muted)] pointer-events-none" />
          <input
            type="text"
            placeholder="Search names…"
            value={filters.text}
            onChange={(e) => onChange({ ...filters, text: e.target.value })}
            aria-label="Search by name"
            className={cn(
              'pl-7 pr-7 py-1.5 rounded-[var(--radius-md)] border border-[var(--color-border)]',
              'text-[12px] text-[var(--color-text-secondary)] bg-[var(--color-bg-surface)]',
              'outline-none focus:border-[var(--color-accent)] w-44',
              'placeholder:text-[var(--color-text-disabled)]',
            )}
          />
          {filters.text && (
            <button
              onClick={() => onChange({ ...filters, text: '' })}
              aria-label="Clear search"
              className="absolute right-2 text-[var(--color-text-muted)] hover:text-[var(--color-text-secondary)] cursor-pointer"
            >
              <X size={12} />
            </button>
          )}
        </div>
      </div>
    </div>
  )
}
