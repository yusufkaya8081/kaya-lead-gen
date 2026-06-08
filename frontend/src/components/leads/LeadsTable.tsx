import { AnimatePresence, motion, useReducedMotion } from 'framer-motion'
import { ArrowUpDown, ArrowUp, ArrowDown, Loader2, RefreshCw, Globe, ExternalLink } from 'lucide-react'
import { cn } from '@/lib/utils'
import type { Lead } from '@/lib/types'
import { ScoreBadge } from './ScoreBadge'
import { EmailChip } from './EmailChip'
import { FeedbackControl } from './FeedbackControl'

export type SortCol = 'score' | 'reviews' | 'rating' | 'name'

interface LeadsTableProps {
  leads: Lead[]
  enrichingIds: Set<number>
  onLeadClick: (lead: Lead) => void
  onEnrich: (leadId: number) => void
  onFeedback: (leadId: number, label: 'good' | 'bad' | 'converted') => void
  sortCol: SortCol
  sortDir: 'asc' | 'desc'
  onSort: (col: SortCol) => void
}

function NoSitePill() {
  return (
    <span className="inline-flex items-center px-1.5 py-0.5 rounded-[var(--radius-xs)] text-[10px] font-bold bg-[var(--color-danger-dim)] text-[var(--color-danger)] border border-[rgba(239,68,68,0.3)]">
      NO SITE
    </span>
  )
}

function TierBadge({ tier }: { tier: import('@/lib/types').Lead['outreach_tier'] }) {
  if (!tier) return null
  const cfg = {
    ready: { dot: 'bg-[var(--color-success)]', text: 'text-[var(--color-success)]', label: 'Ready' },
    warm:  { dot: 'bg-[var(--color-warning)]', text: 'text-[var(--color-warning)]', label: 'Warm' },
    cold:  { dot: 'bg-[var(--color-text-muted)]', text: 'text-[var(--color-text-muted)]', label: 'Cold' },
  }[tier]
  return (
    <span className="inline-flex items-center gap-0.5">
      <span className={cn('w-1.5 h-1.5 rounded-full flex-shrink-0', cfg.dot)} />
      <span className={cn('text-[10px] font-medium leading-none', cfg.text)}>{cfg.label}</span>
    </span>
  )
}

function SortBtn({ col, sortCol, sortDir, onSort, children }: {
  col: SortCol; sortCol: SortCol; sortDir: 'asc' | 'desc'
  onSort: (c: SortCol) => void; children: React.ReactNode
}) {
  const active = col === sortCol
  return (
    <button
      onClick={() => onSort(col)}
      aria-label={`Sort by ${col}`}
      className="flex items-center gap-1 text-[11px] font-semibold uppercase tracking-wider text-[var(--color-text-muted)] hover:text-[var(--color-text-secondary)] cursor-pointer transition-colors"
    >
      {children}
      {active
        ? sortDir === 'asc' ? <ArrowUp size={11} /> : <ArrowDown size={11} />
        : <ArrowUpDown size={11} className="opacity-40" />}
    </button>
  )
}

export function LeadsTable({ leads, enrichingIds, onLeadClick, onEnrich, onFeedback, sortCol, sortDir, onSort }: LeadsTableProps) {
  const prefersReduced = useReducedMotion() ?? false

  return (
    <div className="overflow-x-auto" role="region" aria-label="Leads table">
      <table className="w-full border-collapse text-[13px]" role="table">
        <thead>
          <tr role="row" className="border-b border-[var(--color-border-subtle)]">
            <th role="columnheader" scope="col" className="px-3 py-2.5 text-left w-14">
              <SortBtn col="score" sortCol={sortCol} sortDir={sortDir} onSort={onSort}>Score</SortBtn>
            </th>
            <th role="columnheader" scope="col" className="px-3 py-2.5 text-left">
              <SortBtn col="name" sortCol={sortCol} sortDir={sortDir} onSort={onSort}>Business</SortBtn>
            </th>
            <th role="columnheader" scope="col" className="px-3 py-2.5 text-left w-20">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-[var(--color-text-muted)]">Site</span>
            </th>
            <th role="columnheader" scope="col" className="px-3 py-2.5 text-left w-20">
              <SortBtn col="reviews" sortCol={sortCol} sortDir={sortDir} onSort={onSort}>Reviews</SortBtn>
            </th>
            <th role="columnheader" scope="col" className="px-3 py-2.5 text-left w-16">
              <SortBtn col="rating" sortCol={sortCol} sortDir={sortDir} onSort={onSort}>Rating</SortBtn>
            </th>
            <th role="columnheader" scope="col" className="px-3 py-2.5 text-left w-32 hidden lg:table-cell">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-[var(--color-text-muted)]">Phone</span>
            </th>
            <th role="columnheader" scope="col" className="px-3 py-2.5 text-left w-36 hidden xl:table-cell">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-[var(--color-text-muted)]">Owner</span>
            </th>
            <th role="columnheader" scope="col" className="px-3 py-2.5 text-left w-44 hidden xl:table-cell">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-[var(--color-text-muted)]">Email</span>
            </th>
            <th role="columnheader" scope="col" className="px-3 py-2.5 text-right w-28">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-[var(--color-text-muted)]">Actions</span>
            </th>
          </tr>
        </thead>
        <tbody>
          <AnimatePresence initial={false}>
            {leads.map((lead) => (
              <LeadRow
                key={lead.id}
                lead={lead}
                enriching={enrichingIds.has(lead.id)}
                onClick={() => onLeadClick(lead)}
                onEnrich={() => onEnrich(lead.id)}
                onFeedback={onFeedback}
                prefersReduced={prefersReduced}
              />
            ))}
          </AnimatePresence>
        </tbody>
      </table>
    </div>
  )
}

function LeadRow({
  lead, enriching, onClick, onEnrich, onFeedback, prefersReduced,
}: {
  lead: Lead
  enriching: boolean
  onClick: () => void
  onEnrich: () => void
  onFeedback: (leadId: number, label: 'good' | 'bad' | 'converted') => void
  prefersReduced: boolean
}) {
  const noWebsite = lead.website_status === 'NO_WEBSITE' || lead.has_website === false

  return (
    <motion.tr
      layout={false}
      initial={prefersReduced ? false : { opacity: 0, y: -4 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0 }}
      transition={{ duration: 0.15, ease: 'easeOut' }}
      onClick={onClick}
      onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onClick() } }}
      tabIndex={0}
      role="row"
      aria-label={`${lead.name}${noWebsite ? ', no website' : ''}`}
      className={cn(
        'border-b border-[var(--color-border-subtle)] cursor-pointer group',
        'hover:bg-[var(--color-bg-hover)] transition-colors duration-100',
        'focus-visible:outline-none focus-visible:bg-[var(--color-accent-dim)]',
        noWebsite && 'hover:bg-[rgba(239,68,68,0.04)]',
      )}
    >
      <td className="px-3 py-2.5" role="cell">
        <div className="flex flex-col items-start gap-0.5">
          <ScoreBadge score={lead.score} />
          <TierBadge tier={lead.outreach_tier} />
        </div>
      </td>

      <td className="px-3 py-2.5 min-w-[180px]" role="cell">
        <div className="flex flex-col gap-0.5 min-w-0">
          <span className="font-medium text-[var(--color-text-primary)] truncate leading-snug max-w-[220px]">
            {lead.name}
          </span>
          {lead.category && (
            <span className="text-[11px] text-[var(--color-text-muted)] truncate max-w-[220px]">
              {lead.category}
            </span>
          )}
        </div>
      </td>

      <td className="px-3 py-2.5" role="cell">
        {noWebsite ? (
          <NoSitePill />
        ) : lead.website_url ? (
          <a
            href={lead.website_url}
            target="_blank"
            rel="noopener noreferrer"
            aria-label={`Visit ${lead.name}'s website`}
            onClick={(e) => e.stopPropagation()}
            className="flex items-center gap-1 text-[var(--color-info)] hover:underline text-[12px] w-fit"
          >
            <Globe size={11} />
            <span>site</span>
            <ExternalLink size={9} className="opacity-60" />
          </a>
        ) : (
          <span className="text-[var(--color-text-disabled)] text-[12px]">—</span>
        )}
      </td>

      <td className="px-3 py-2.5" role="cell">
        <span className="text-[var(--color-text-secondary)] tabular-nums text-[12px]">
          {lead.review_count ?? '—'}
        </span>
      </td>

      <td className="px-3 py-2.5" role="cell">
        <span className={cn(
          'tabular-nums text-[12px]',
          lead.rating !== null
            ? lead.rating >= 4.5 ? 'text-[var(--color-success)]'
              : lead.rating >= 3.5 ? 'text-[var(--color-text-primary)]'
              : 'text-[var(--color-text-muted)]'
            : 'text-[var(--color-text-disabled)]',
        )}>
          {lead.rating !== null ? lead.rating.toFixed(1) : '—'}
        </span>
      </td>

      <td className="px-3 py-2.5 hidden lg:table-cell" role="cell">
        {lead.phone
          ? <span className="text-[12px] text-[var(--color-text-secondary)] font-mono">{lead.phone}</span>
          : <span className="text-[var(--color-text-disabled)] text-[12px]">—</span>}
      </td>

      <td className="px-3 py-2.5 hidden xl:table-cell" role="cell">
        {lead.owner_name ? (
          <div className="flex flex-col gap-0.5">
            <span className="text-[12px] text-[var(--color-text-secondary)] truncate max-w-[130px]">{lead.owner_name}</span>
            {lead.owner_title && (
              <span className="text-[10px] text-[var(--color-text-muted)] truncate max-w-[130px]">{lead.owner_title}</span>
            )}
          </div>
        ) : <span className="text-[var(--color-text-disabled)] text-[12px]">—</span>}
      </td>

      <td className="px-3 py-2.5 hidden xl:table-cell" role="cell">
        <EmailChip email={lead.email_found} confidence={lead.email_confidence} />
      </td>

      <td className="px-3 py-2.5" role="cell">
        <div
          className="flex items-center justify-end gap-1"
          onClick={(e) => e.stopPropagation()}
        >
          <FeedbackControl lead={lead} onUpdate={onFeedback} size="sm" />
          <button
            onClick={onEnrich}
            disabled={enriching || !!lead.enriched_at}
            aria-label={lead.enriched_at ? 'Already enriched' : 'Enrich lead'}
            title={lead.enriched_at ? 'Already enriched' : 'Enrich lead'}
            className={cn(
              'flex items-center justify-center w-7 h-7 rounded-[var(--radius-sm)] transition-colors cursor-pointer',
              enriching && 'opacity-50 cursor-not-allowed',
              lead.enriched_at && !enriching
                ? 'text-[var(--color-success)] bg-[var(--color-success-dim)]'
                : 'text-[var(--color-text-muted)] hover:text-[var(--color-accent)] hover:bg-[var(--color-accent-dim)]',
              !lead.enriched_at && !enriching && 'cursor-pointer',
            )}
          >
            {enriching
              ? <Loader2 size={12} className="animate-spin" />
              : <RefreshCw size={12} />}
          </button>
        </div>
      </td>
    </motion.tr>
  )
}
