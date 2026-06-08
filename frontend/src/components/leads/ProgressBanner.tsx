import { Square } from 'lucide-react'
import { cn } from '@/lib/utils'

interface ProgressBannerProps {
  stage: string
  message: string
  count: number
  total: number | null
  onStop: () => void
  stopping: boolean
}

const STAGE_LABELS: Record<string, string> = {
  scraping:    'Scraping',
  classifying: 'Classifying',
  scoring:     'Scoring',
  starting:    'Starting',
  enriching:   'Enriching',
}

export function ProgressBanner({ stage, message, count, total, onStop, stopping }: ProgressBannerProps) {
  const pct = total && total > 0 ? Math.min(100, (count / total) * 100) : null
  const stageLabel = STAGE_LABELS[stage] ?? stage

  return (
    <div
      role="status"
      aria-live="polite"
      aria-label={`Search in progress: ${message}`}
      className="flex items-center gap-3 px-4 py-2.5 border-b border-[var(--color-border-subtle)] bg-[var(--color-accent-dim)]"
    >
      {/* Pulse dot */}
      <div className="relative flex-shrink-0 flex items-center justify-center w-4 h-4" aria-hidden="true">
        <span className="animate-ping absolute inline-flex h-2 w-2 rounded-full bg-[var(--color-accent)] opacity-60" />
        <span className="relative inline-flex rounded-full h-2 w-2 bg-[var(--color-accent)]" />
      </div>

      {/* Stage + message */}
      <div className="flex items-center gap-2 min-w-0 flex-1">
        {stageLabel && (
          <span className="text-[11px] font-semibold uppercase tracking-wider text-[var(--color-accent)] flex-shrink-0">
            {stageLabel}
          </span>
        )}
        {message && (
          <span className="text-[12px] text-[var(--color-text-secondary)] truncate">{message}</span>
        )}
      </div>

      {/* Progress bar (only when deterministic progress is known) */}
      {pct !== null && (
        <div
          role="progressbar"
          aria-valuenow={Math.round(pct)}
          aria-valuemin={0}
          aria-valuemax={100}
          className="w-24 h-1 rounded-full bg-[var(--color-bg-elevated)] overflow-hidden flex-shrink-0"
        >
          <div
            className="h-full rounded-full bg-[var(--color-accent)] transition-all duration-300"
            style={{ width: `${pct}%` }}
          />
        </div>
      )}

      {/* Live count */}
      <div className="flex items-center gap-1 flex-shrink-0" aria-label={`${count} leads found`}>
        <span className="text-[12px] font-bold text-[var(--color-text-primary)] tabular-nums">{count}</span>
        <span className="text-[11px] text-[var(--color-text-muted)]">leads</span>
      </div>

      {/* Stop button */}
      <button
        onClick={onStop}
        disabled={stopping}
        aria-label={stopping ? 'Stopping search' : 'Stop search'}
        className={cn(
          'flex items-center gap-1.5 px-3 py-1.5 rounded-[var(--radius-md)] flex-shrink-0',
          'text-[12px] font-semibold transition-colors cursor-pointer border',
          stopping
            ? 'border-[var(--color-border)] bg-[var(--color-bg-elevated)] text-[var(--color-text-muted)] cursor-not-allowed opacity-60'
            : 'border-[var(--color-danger)] bg-[var(--color-danger)] text-white hover:opacity-90 active:scale-[0.97] transition-transform',
        )}
      >
        <Square size={9} fill="currentColor" aria-hidden="true" />
        {stopping ? 'Stopping…' : 'Stop'}
      </button>
    </div>
  )
}
