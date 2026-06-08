import { useEffect, useRef, useState, useCallback } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import {
  X, Copy, Check, ExternalLink, Star,
  Loader2, RefreshCw, Phone, Link2,
} from 'lucide-react'
import { cn } from '@/lib/utils'
import type { Lead } from '@/lib/types'
import { ScoreBadge } from './ScoreBadge'
import { EmailChip } from './EmailChip'
import { FeedbackControl } from './FeedbackControl'
import { getPitch } from '@/lib/api'

interface LeadDetailPanelProps {
  lead: Lead | null
  enriching: boolean
  onClose: () => void
  onLeadUpdate: (lead: Lead) => void
  onEnrich: (leadId: number) => void
  onFeedback: (leadId: number, label: 'good' | 'bad' | 'converted') => void
}

function CopyBtn({ text }: { text: string }) {
  const [copied, setCopied] = useState(false)
  const copy = async (e: React.MouseEvent) => {
    e.stopPropagation()
    try {
      await navigator.clipboard.writeText(text)
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    } catch {
      // ignore
    }
  }
  return (
    <button
      onClick={copy}
      className="flex items-center justify-center w-6 h-6 rounded-[var(--radius-xs)] text-[var(--color-text-muted)] hover:text-[var(--color-text-secondary)] hover:bg-[var(--color-bg-hover)] transition-colors cursor-pointer flex-shrink-0"
      title="Copy"
    >
      {copied
        ? <Check size={11} className="text-[var(--color-success)]" />
        : <Copy size={11} />}
    </button>
  )
}

function SectionLabel({ label }: { label: string }) {
  return (
    <div className="text-[10px] font-semibold uppercase tracking-widest text-[var(--color-text-disabled)] pt-4 pb-1.5 first:pt-0">
      {label}
    </div>
  )
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-3 py-1.5 border-b border-[var(--color-border-subtle)] last:border-0">
      <span className="text-[11px] text-[var(--color-text-muted)] flex-shrink-0 mt-0.5 w-28">{label}</span>
      <div className="flex-1 min-w-0 flex items-start justify-end">{children}</div>
    </div>
  )
}

function Val({ v }: { v: string | null | undefined }) {
  return (
    <span className={cn('text-[12px]', v ? 'text-[var(--color-text-secondary)]' : 'text-[var(--color-text-disabled)]')}>
      {v || '—'}
    </span>
  )
}

function ExtLink({ href, label }: { href: string; label: string }) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      className="flex items-center gap-1 text-[12px] text-[var(--color-info)] hover:underline max-w-full"
    >
      <span className="truncate">{label}</span>
      <ExternalLink size={10} className="flex-shrink-0 opacity-60" />
    </a>
  )
}

function NoSitePill() {
  return (
    <span className="inline-flex items-center px-1.5 py-0.5 rounded-[var(--radius-xs)] text-[10px] font-bold bg-[var(--color-danger-dim)] text-[var(--color-danger)] border border-[rgba(239,68,68,0.3)]">
      NO SITE
    </span>
  )
}

export function LeadDetailPanel({ lead, enriching, onClose, onLeadUpdate, onEnrich, onFeedback }: LeadDetailPanelProps) {
  const [localLead, setLocalLead] = useState<Lead | null>(lead)
  const [fetchingPitch, setFetchingPitch] = useState(false)
  const onLeadUpdateRef = useRef(onLeadUpdate)
  onLeadUpdateRef.current = onLeadUpdate

  useEffect(() => { setLocalLead(lead) }, [lead])

  // Esc to close
  useEffect(() => {
    const handle = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', handle)
    return () => window.removeEventListener('keydown', handle)
  }, [onClose])

  const fetchPitch = useCallback(async (l: Lead) => {
    if (l.pitch_text || fetchingPitch) return
    setFetchingPitch(true)
    try {
      const { pitch } = await getPitch(l.id)
      const updated = { ...l, pitch_text: pitch }
      setLocalLead(updated)
      onLeadUpdateRef.current(updated)
    } catch {
      // silently fail
    } finally {
      setFetchingPitch(false)
    }
  }, [fetchingPitch])

  // Auto-fetch pitch when a new lead is shown without pitch
  useEffect(() => {
    if (lead && !lead.pitch_text) {
      fetchPitch(lead)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lead?.id])

  const l = localLead
  const noWebsite = l?.website_status === 'NO_WEBSITE' || l?.has_website === false

  return (
    <AnimatePresence>
      {lead && (
        <>
          <motion.div
            key="backdrop"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.15 }}
            className="fixed inset-0 z-40 bg-black/30"
            onClick={onClose}
          />
          <motion.div
            key="panel"
            initial={{ x: '100%', opacity: 0 }}
            animate={{ x: 0, opacity: 1 }}
            exit={{ x: '100%', opacity: 0 }}
            transition={{ type: 'spring', stiffness: 350, damping: 35 }}
            className={cn(
              'fixed right-0 top-0 bottom-0 z-50 w-[480px] max-w-[95vw]',
              'flex flex-col bg-[var(--color-bg-surface)] border-l border-[var(--color-border)]',
              'shadow-[var(--shadow-lg)]',
            )}
          >
            {l && (
              <>
                {/* Header */}
                <div className="flex items-start justify-between gap-3 px-5 py-4 border-b border-[var(--color-border-subtle)] flex-shrink-0">
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2 flex-wrap">
                      <h2 className="text-[15px] font-semibold text-[var(--color-text-primary)] truncate">{l.name}</h2>
                      {noWebsite && <NoSitePill />}
                    </div>
                    {l.category && (
                      <p className="text-[12px] text-[var(--color-text-muted)] mt-0.5">{l.category}</p>
                    )}
                  </div>
                  <div className="flex items-center gap-2 flex-shrink-0">
                    <ScoreBadge score={l.score} />
                    <button
                      onClick={onClose}
                      className="flex items-center justify-center w-7 h-7 rounded-[var(--radius-md)] text-[var(--color-text-muted)] hover:bg-[var(--color-bg-hover)] hover:text-[var(--color-text-secondary)] transition-colors cursor-pointer"
                    >
                      <X size={15} />
                    </button>
                  </div>
                </div>

                {/* Scrollable body */}
                <div className="flex-1 overflow-y-auto px-5 py-1">

                  <SectionLabel label="Business" />
                  <Row label="Address"><Val v={l.address} /></Row>
                  {l.maps_url && (
                    <Row label="Maps"><ExtLink href={l.maps_url} label="Open in Maps" /></Row>
                  )}
                  <Row label="Rating">
                    {l.rating !== null ? (
                      <div className="flex items-center gap-1">
                        <Star size={11} className="text-[var(--color-warning)] fill-current" />
                        <span className="text-[12px] text-[var(--color-text-secondary)]">{l.rating.toFixed(1)}</span>
                        {l.review_count !== null && (
                          <span className="text-[11px] text-[var(--color-text-muted)]">({l.review_count} reviews)</span>
                        )}
                      </div>
                    ) : <Val v={null} />}
                  </Row>
                  <Row label="Phone">
                    {l.phone ? (
                      <div className="flex items-center gap-1">
                        <Phone size={10} className="text-[var(--color-text-muted)]" />
                        <span className="text-[12px] font-mono text-[var(--color-text-secondary)]">{l.phone}</span>
                        <CopyBtn text={l.phone} />
                      </div>
                    ) : <Val v={null} />}
                  </Row>

                  <SectionLabel label="Contact" />
                  {l.outreach_tier && (
                    <Row label="Outreach">
                      <span className={cn(
                        'text-[12px]',
                        l.outreach_tier === 'ready' ? 'text-[var(--color-success)]'
                          : l.outreach_tier === 'warm' ? 'text-[var(--color-warning)]'
                          : 'text-[var(--color-text-muted)]',
                      )}>
                        {l.outreach_tier === 'ready' ? 'reachable + personalizable'
                          : l.outreach_tier === 'warm' ? 'partial contact path'
                          : 'no contact path'}
                      </span>
                    </Row>
                  )}
                  <Row label="Email">
                    {l.email_found ? (
                      <div className="flex flex-col items-end gap-1">
                        <div className="flex items-center gap-1">
                          <span className="text-[12px] text-[var(--color-text-secondary)] truncate max-w-[220px]">{l.email_found}</span>
                          <CopyBtn text={l.email_found} />
                        </div>
                        <EmailChip email={l.email_found} confidence={l.email_confidence} />
                        {l.email_is_role && (
                          <span className="text-[10px] text-[var(--color-text-muted)]">(role address)</span>
                        )}
                        {l.email_is_disposable && (
                          <span className="text-[10px] text-[var(--color-warning)]">(disposable domain)</span>
                        )}
                        {l.email_all.length > 1 && (
                          <span className="text-[10px] text-[var(--color-text-muted)] text-right">
                            +{l.email_all.length - 1} more: {l.email_all.slice(1).join(', ')}
                          </span>
                        )}
                      </div>
                    ) : <Val v={null} />}
                  </Row>
                  <Row label="Owner">
                    {l.owner_name ? (
                      <div className="flex flex-col items-end gap-0.5">
                        <span className="text-[12px] text-[var(--color-text-secondary)]">{l.owner_name}</span>
                        {l.owner_title && <span className="text-[10px] text-[var(--color-text-muted)]">{l.owner_title}</span>}
                        {l.owner_source && (
                          <span className="text-[10px] text-[var(--color-text-muted)]">
                            {l.owner_source === 'website' ? 'via their website' : l.owner_source === 'companies_house' ? 'via Companies House (UK)' : l.owner_source}
                          </span>
                        )}
                      </div>
                    ) : <Val v={null} />}
                  </Row>
                  {l.owner_linkedin_url && (
                    <Row label="Owner LinkedIn">
                      <ExtLink href={l.owner_linkedin_url} label="View profile" />
                    </Row>
                  )}

                  <SectionLabel label="Web & Social" />
                  <Row label="Website">
                    {l.website_url
                      ? <ExtLink href={l.website_url} label={l.website_url} />
                      : <span className={cn('text-[12px] font-medium', noWebsite ? 'text-[var(--color-danger)]' : 'text-[var(--color-text-disabled)]')}>
                          {noWebsite ? 'No website' : '—'}
                        </span>}
                  </Row>
                  <Row label="Status"><Val v={l.website_status} /></Row>
                  {l.linkedin_url && <Row label="LinkedIn"><ExtLink href={l.linkedin_url} label="View" /></Row>}
                  {l.facebook_url && <Row label="Facebook"><ExtLink href={l.facebook_url} label="View" /></Row>}
                  {l.instagram_url && <Row label="Instagram"><ExtLink href={l.instagram_url} label="View" /></Row>}
                  {l.email_pattern && <Row label="Email pattern"><Val v={l.email_pattern} /></Row>}
                  <Row label="MX valid">
                    <span className={cn(
                      'text-[12px]',
                      l.mx_valid === true ? 'text-[var(--color-success)]'
                        : l.mx_valid === false ? 'text-[var(--color-danger)]'
                        : 'text-[var(--color-text-disabled)]',
                    )}>
                      {l.mx_valid === true ? 'Yes' : l.mx_valid === false ? 'No' : '—'}
                    </span>
                  </Row>

                  <SectionLabel label="AI Analysis" />
                  {l.score_reason && (
                    <p className="text-[12px] text-[var(--color-text-secondary)] leading-relaxed mb-3">
                      {l.score_reason}
                    </p>
                  )}

                  {/* Pitch box */}
                  <div className="rounded-[var(--radius-md)] border border-[var(--color-border)] bg-[var(--color-bg-elevated)] p-3 mb-4">
                    <div className="flex items-center justify-between mb-2">
                      <span className="text-[10px] font-semibold uppercase tracking-wider text-[var(--color-text-muted)]">
                        Pitch angle
                      </span>
                      {l.pitch_text && <CopyBtn text={l.pitch_text} />}
                    </div>
                    {fetchingPitch ? (
                      <div className="flex items-center gap-2 text-[12px] text-[var(--color-text-muted)]">
                        <Loader2 size={12} className="animate-spin" />
                        Generating…
                      </div>
                    ) : l.pitch_text ? (
                      <p className="text-[12px] text-[var(--color-text-secondary)] leading-relaxed">{l.pitch_text}</p>
                    ) : (
                      <div className="flex items-center justify-between">
                        <p className="text-[12px] text-[var(--color-text-muted)]">No pitch yet</p>
                        <button
                          onClick={() => fetchPitch(l)}
                          className="text-[11px] font-medium text-[var(--color-accent)] hover:underline cursor-pointer"
                        >
                          Generate
                        </button>
                      </div>
                    )}
                  </div>

                </div>

                {/* Footer */}
                <div className="flex items-center justify-between gap-3 px-5 py-3 border-t border-[var(--color-border-subtle)] flex-shrink-0">
                  <FeedbackControl lead={l} onUpdate={onFeedback} size="md" />
                  <div className="flex items-center gap-2">
                    {l.maps_url && (
                      <a
                        href={l.maps_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="flex items-center gap-1.5 px-3 py-2 rounded-[var(--radius-md)] border border-[var(--color-border)] text-[12px] font-medium text-[var(--color-text-secondary)] hover:bg-[var(--color-bg-hover)] transition-colors"
                      >
                        <Link2 size={12} /> Maps
                      </a>
                    )}
                    <button
                      onClick={() => onEnrich(l.id)}
                      disabled={enriching || !!l.enriched_at}
                      className={cn(
                        'flex items-center gap-2 px-4 py-2 rounded-[var(--radius-md)]',
                        'text-[12px] font-semibold transition-colors cursor-pointer',
                        enriching && 'opacity-50 cursor-not-allowed',
                        l.enriched_at
                          ? 'bg-[var(--color-success-dim)] text-[var(--color-success)] border border-[rgba(34,197,94,0.3)]'
                          : 'bg-[var(--color-accent)] text-white hover:bg-[var(--color-accent-hover)]',
                      )}
                    >
                      {enriching
                        ? <><Loader2 size={12} className="animate-spin" /> Enriching…</>
                        : l.enriched_at
                          ? <><Check size={12} /> Enriched</>
                          : <><RefreshCw size={12} /> Enrich lead</>}
                    </button>
                  </div>
                </div>
              </>
            )}
          </motion.div>
        </>
      )}
    </AnimatePresence>
  )
}
