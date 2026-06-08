import { cn } from '@/lib/utils'

interface ScoreBadgeProps {
  score: number | null
  size?: 'sm' | 'md'
}

function scoreColors(score: number | null) {
  if (score === null) return { text: 'text-[var(--color-text-disabled)]', bar: 'bg-[var(--color-text-disabled)]', track: 'bg-[var(--color-bg-elevated)]' }
  if (score >= 70) return { text: 'text-[var(--color-success)]', bar: 'bg-[var(--color-success)]', track: 'bg-[var(--color-success-dim)]' }
  if (score >= 40) return { text: 'text-[var(--color-warning)]', bar: 'bg-[var(--color-warning)]', track: 'bg-[var(--color-warning-dim)]' }
  return { text: 'text-[var(--color-text-muted)]', bar: 'bg-[var(--color-text-disabled)]', track: 'bg-[var(--color-bg-elevated)]' }
}

export function ScoreBadge({ score, size = 'md' }: ScoreBadgeProps) {
  const { text, bar, track } = scoreColors(score)
  const pct = score !== null ? Math.max(0, Math.min(100, score)) : 0

  return (
    <div className={cn('flex flex-col items-center gap-0.5', size === 'sm' ? 'w-8' : 'w-10')}>
      <span className={cn('font-bold leading-none tabular-nums', size === 'sm' ? 'text-[12px]' : 'text-[13px]', text)}>
        {score !== null ? score : '—'}
      </span>
      <div className={cn('w-full h-1 rounded-full overflow-hidden', track)}>
        <div
          className={cn('h-full rounded-full transition-all duration-500', bar)}
          style={{ width: `${pct}%` }}
        />
      </div>
    </div>
  )
}
