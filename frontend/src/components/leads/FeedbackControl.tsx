import { useState } from 'react'
import { ThumbsUp, ThumbsDown, BadgeCheck } from 'lucide-react'
import { cn } from '@/lib/utils'
import { recordFeedback } from '@/lib/api'
import type { Lead } from '@/lib/types'

interface FeedbackControlProps {
  lead: Lead
  onUpdate: (leadId: number, label: 'good' | 'bad' | 'converted') => void
  size?: 'sm' | 'md'
}

export function FeedbackControl({ lead, onUpdate, size = 'md' }: FeedbackControlProps) {
  const [submitting, setSubmitting] = useState(false)
  const current = lead._last_feedback
  const iconSize = size === 'sm' ? 12 : 13
  const btnCls = size === 'sm' ? 'w-6 h-6' : 'w-7 h-7'

  const handleFeedback = async (e: React.MouseEvent, label: 'good' | 'bad' | 'converted') => {
    e.stopPropagation()
    if (submitting) return
    setSubmitting(true)
    try {
      await recordFeedback(lead.id, label)
      onUpdate(lead.id, label)
    } catch {
      // silently fail
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="flex items-center gap-0.5" role="group" aria-label="Lead feedback">
      <button
        onClick={(e) => handleFeedback(e, 'good')}
        disabled={submitting}
        aria-label="Mark as good lead"
        aria-pressed={current === 'good'}
        title="Good lead"
        className={cn(
          'flex items-center justify-center rounded-[var(--radius-sm)] transition-colors cursor-pointer',
          btnCls,
          current === 'good'
            ? 'bg-[var(--color-success-dim)] text-[var(--color-success)]'
            : 'text-[var(--color-text-disabled)] hover:text-[var(--color-success)] hover:bg-[var(--color-success-dim)]',
          submitting && 'opacity-50 cursor-not-allowed',
        )}
      >
        <ThumbsUp size={iconSize} />
      </button>
      <button
        onClick={(e) => handleFeedback(e, 'bad')}
        disabled={submitting}
        aria-label="Mark as bad lead"
        aria-pressed={current === 'bad'}
        title="Bad lead"
        className={cn(
          'flex items-center justify-center rounded-[var(--radius-sm)] transition-colors cursor-pointer',
          btnCls,
          current === 'bad'
            ? 'bg-[var(--color-danger-dim)] text-[var(--color-danger)]'
            : 'text-[var(--color-text-disabled)] hover:text-[var(--color-danger)] hover:bg-[var(--color-danger-dim)]',
          submitting && 'opacity-50 cursor-not-allowed',
        )}
      >
        <ThumbsDown size={iconSize} />
      </button>
      <button
        onClick={(e) => handleFeedback(e, 'converted')}
        disabled={submitting}
        aria-label="Mark as converted"
        aria-pressed={current === 'converted'}
        title="Converted"
        className={cn(
          'flex items-center justify-center rounded-[var(--radius-sm)] transition-colors cursor-pointer',
          btnCls,
          current === 'converted'
            ? 'bg-[var(--color-accent-dim)] text-[var(--color-accent)]'
            : 'text-[var(--color-text-disabled)] hover:text-[var(--color-accent)] hover:bg-[var(--color-accent-dim)]',
          submitting && 'opacity-50 cursor-not-allowed',
        )}
      >
        <BadgeCheck size={iconSize} />
      </button>
    </div>
  )
}
