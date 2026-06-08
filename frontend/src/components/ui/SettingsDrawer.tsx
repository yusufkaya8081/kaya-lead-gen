import { useEffect, useState } from 'react'
import { AnimatePresence, motion } from 'framer-motion'
import { Cpu, Moon, Sun, X } from 'lucide-react'
import { cn } from '@/lib/utils'
import { getMode } from '@/lib/api'

interface SettingsDrawerProps {
  open: boolean
  onClose: () => void
  theme: 'dark' | 'light'
  onThemeChange: (t: 'dark' | 'light') => void
  defaultMaxResults: number
  onDefaultMaxResultsChange: (n: number) => void
}

const MODE_LABELS: Record<string, { name: string; desc: string; badge: string }> = {
  API:   { name: 'Claude API',       desc: 'Powered by Claude Haiku',        badge: 'text-[var(--color-accent)] bg-[var(--color-accent-dim)]' },
  LOCAL: { name: 'Ollama (local)',    desc: 'Running locally via Ollama',     badge: 'text-[var(--color-success)] bg-[var(--color-success-dim)]' },
  RULE:  { name: 'Rule-based',        desc: 'Deterministic scoring, no LLM',  badge: 'text-[var(--color-text-muted)] bg-[var(--color-bg-overlay)]' },
}

export function SettingsDrawer({
  open, onClose, theme, onThemeChange, defaultMaxResults, onDefaultMaxResultsChange,
}: SettingsDrawerProps) {
  const [mode, setMode] = useState<string | null>(null)

  useEffect(() => {
    if (open) {
      getMode().then((m) => setMode(m.mode)).catch(() => setMode('RULE'))
    }
  }, [open])

  useEffect(() => {
    if (!open) return
    const handle = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', handle)
    return () => window.removeEventListener('keydown', handle)
  }, [open, onClose])

  const modeInfo = mode ? (MODE_LABELS[mode] ?? MODE_LABELS.RULE) : null

  return (
    <AnimatePresence>
      {open && (
        <>
          <motion.div
            key="settings-backdrop"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.15 }}
            className="fixed inset-0 z-40 bg-black/30"
            onClick={onClose}
          />
          <motion.aside
            key="settings-panel"
            initial={{ x: '100%' }}
            animate={{ x: 0 }}
            exit={{ x: '100%' }}
            transition={{ type: 'spring', stiffness: 350, damping: 35 }}
            aria-label="Settings"
            className={cn(
              'fixed right-0 top-0 bottom-0 z-50 w-[320px]',
              'flex flex-col bg-[var(--color-bg-surface)] border-l border-[var(--color-border)]',
              'shadow-[var(--shadow-lg)]',
            )}
          >
            {/* Header */}
            <div className="flex items-center justify-between px-5 py-4 border-b border-[var(--color-border-subtle)] flex-shrink-0">
              <h2 className="text-[14px] font-semibold text-[var(--color-text-primary)]">Settings</h2>
              <button
                onClick={onClose}
                aria-label="Close settings"
                className="flex items-center justify-center w-7 h-7 rounded-[var(--radius-md)] text-[var(--color-text-muted)] hover:bg-[var(--color-bg-hover)] hover:text-[var(--color-text-secondary)] transition-colors cursor-pointer"
              >
                <X size={15} />
              </button>
            </div>

            {/* Body */}
            <div className="flex-1 overflow-y-auto px-5 py-5 flex flex-col gap-7">

              {/* Brain mode */}
              <section>
                <div className="text-[10px] font-semibold uppercase tracking-widest text-[var(--color-text-disabled)] mb-3">
                  AI Brain
                </div>
                <div className="flex items-center gap-3 p-3 rounded-[var(--radius-md)] bg-[var(--color-bg-elevated)] border border-[var(--color-border-subtle)]">
                  <Cpu size={15} className="text-[var(--color-accent)] flex-shrink-0" />
                  <div className="min-w-0 flex-1">
                    <div className="text-[12px] font-semibold text-[var(--color-text-primary)]">
                      {modeInfo ? modeInfo.name : '…'}
                    </div>
                    {modeInfo && (
                      <div className="text-[11px] text-[var(--color-text-muted)] mt-0.5 truncate">
                        {modeInfo.desc}
                      </div>
                    )}
                  </div>
                  {mode && (
                    <span className={cn(
                      'text-[10px] font-semibold px-2 py-1 rounded-[var(--radius-xs)] flex-shrink-0',
                      modeInfo?.badge,
                    )}>
                      {mode}
                    </span>
                  )}
                </div>
              </section>

              {/* Appearance */}
              <section>
                <div className="text-[10px] font-semibold uppercase tracking-widest text-[var(--color-text-disabled)] mb-3">
                  Appearance
                </div>
                <div className="flex items-center gap-1 p-1 rounded-[var(--radius-md)] bg-[var(--color-bg-elevated)] border border-[var(--color-border-subtle)]">
                  {(['dark', 'light'] as const).map((t) => (
                    <button
                      key={t}
                      onClick={() => onThemeChange(t)}
                      className={cn(
                        'flex-1 flex items-center justify-center gap-2 py-2 rounded-[var(--radius-sm)]',
                        'text-[12px] font-medium transition-all duration-150 cursor-pointer',
                        theme === t
                          ? 'bg-[var(--color-accent)] text-white shadow-sm'
                          : 'text-[var(--color-text-muted)] hover:text-[var(--color-text-secondary)] hover:bg-[var(--color-bg-hover)]',
                      )}
                    >
                      {t === 'dark' ? <Moon size={13} /> : <Sun size={13} />}
                      {t.charAt(0).toUpperCase() + t.slice(1)}
                    </button>
                  ))}
                </div>
              </section>

              {/* Search defaults */}
              <section>
                <div className="text-[10px] font-semibold uppercase tracking-widest text-[var(--color-text-disabled)] mb-3">
                  Search defaults
                </div>
                <div className="flex items-center justify-between p-3 rounded-[var(--radius-md)] bg-[var(--color-bg-elevated)] border border-[var(--color-border-subtle)]">
                  <div>
                    <div className="text-[12px] font-semibold text-[var(--color-text-primary)]">Max results</div>
                    <div className="text-[11px] text-[var(--color-text-muted)] mt-0.5">Per search query</div>
                  </div>
                  <select
                    value={defaultMaxResults}
                    onChange={(e) => onDefaultMaxResultsChange(Number(e.target.value))}
                    className={cn(
                      'rounded-[var(--radius-md)] border border-[var(--color-border)] px-2.5 py-1.5',
                      'text-[12px] text-[var(--color-text-secondary)] bg-[var(--color-bg-surface)]',
                      'cursor-pointer outline-none focus:border-[var(--color-accent)]',
                    )}
                  >
                    {[20, 40, 60, 100].map((n) => (
                      <option key={n} value={n}>{n} results</option>
                    ))}
                  </select>
                </div>
              </section>

            </div>
          </motion.aside>
        </>
      )}
    </AnimatePresence>
  )
}
