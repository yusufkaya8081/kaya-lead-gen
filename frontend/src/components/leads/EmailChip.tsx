import { cn } from '@/lib/utils'

interface EmailChipProps {
  email: string | null
  confidence: string | null
}

function confidenceStyle(confidence: string | null) {
  switch (confidence) {
    case 'found_on_site':
      return { badge: 'bg-[var(--color-success-dim)] border border-[rgba(34,197,94,0.3)] text-[var(--color-success)]', label: 'on-site' }
    case 'pattern_inferred':
      return { badge: 'bg-[var(--color-warning-dim)] border border-[rgba(245,158,11,0.3)] text-[var(--color-warning)]', label: 'guessed' }
    default:
      return { badge: 'bg-[var(--color-bg-elevated)] border border-[var(--color-border-subtle)] text-[var(--color-text-muted)]', label: 'inferred' }
  }
}

export function EmailChip({ email, confidence }: EmailChipProps) {
  if (!email) return <span className="text-[var(--color-text-disabled)] text-[12px]">—</span>

  const { badge, label } = confidenceStyle(confidence)

  return (
    <div className="flex flex-col gap-0.5 min-w-0">
      <span className="text-[12px] text-[var(--color-text-secondary)] truncate max-w-[160px]">{email}</span>
      <span className={cn('inline-block text-[10px] font-medium px-1.5 py-0.5 rounded-[var(--radius-xs)] w-fit', badge)}>
        {label}
      </span>
    </div>
  )
}
