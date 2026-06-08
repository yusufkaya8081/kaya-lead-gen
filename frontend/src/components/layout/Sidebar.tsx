import { useEffect, useState } from 'react'
import {
  Search, Clock, ChevronLeft, Zap, Settings,
} from 'lucide-react'
import { cn } from '@/lib/utils'
import { getJobs, getStats } from '@/lib/api'
import type { Job, Stats } from '@/lib/types'

interface SidebarProps {
  collapsed: boolean
  onToggle: () => void
  activeJobId: string | null
  onJobSelect: (jobId: string) => void
  onSettingsOpen: () => void
}

function statusColor(s: Job['status']): string {
  if (s === 'done') return 'bg-[var(--color-success)]'
  if (s === 'error') return 'bg-[var(--color-danger)]'
  if (s === 'stopped') return 'bg-[var(--color-warning)]'
  if (s === 'running' || s === 'scoring') return 'bg-[var(--color-accent)]'
  return 'bg-[var(--color-text-disabled)]'
}

function relativeTime(iso: string): string {
  const ms = Date.now() - new Date(iso).getTime()
  const mins = Math.floor(ms / 60000)
  if (mins < 1) return 'just now'
  if (mins < 60) return `${mins}m ago`
  const hrs = Math.floor(mins / 60)
  if (hrs < 24) return `${hrs}h ago`
  return `${Math.floor(hrs / 24)}d ago`
}

export function Sidebar({ collapsed, onToggle, activeJobId, onJobSelect, onSettingsOpen }: SidebarProps) {
  const [jobs, setJobs] = useState<Job[]>([])
  const [stats, setStats] = useState<Stats | null>(null)

  useEffect(() => {
    getJobs().then((j) => setJobs(j.slice(0, 14))).catch(() => {})
    getStats().then(setStats).catch(() => {})
  }, [activeJobId])

  return (
    <aside className={cn(
      'relative flex h-full flex-col border-r transition-all duration-200',
      'border-[var(--color-border)] bg-[var(--color-bg-surface)]',
      collapsed ? 'w-14' : 'w-56',
    )}>
      {/* Logo */}
      <div className={cn(
        'flex items-center gap-3 px-4 py-5 border-b border-[var(--color-border-subtle)]',
        collapsed && 'justify-center px-0',
      )}>
        <div className="flex-shrink-0 flex items-center justify-center w-7 h-7 rounded-[var(--radius-sm)] bg-[var(--color-accent)] text-white">
          <Zap size={14} strokeWidth={2.5} />
        </div>
        {!collapsed && (
          <div>
            <div className="text-[13px] font-semibold leading-none text-[var(--color-text-primary)] tracking-tight">Kaya</div>
            <div className="text-[10px] font-medium text-[var(--color-text-muted)] mt-0.5 tracking-wide uppercase">Prospector</div>
          </div>
        )}
      </div>

      {/* Nav */}
      <nav className="flex flex-col gap-0.5 px-2 py-3">
        <button
          className={cn(
            'flex items-center gap-2.5 rounded-[var(--radius-md)] px-2.5 py-2',
            'text-[13px] font-medium transition-colors cursor-pointer',
            'bg-[var(--color-accent-dim)] text-[var(--color-accent)] border border-[var(--color-accent-border)]',
            collapsed && 'justify-center px-0 w-full',
          )}
          aria-current="page"
        >
          <Search size={16} className="flex-shrink-0 text-[var(--color-accent)]" />
          {!collapsed && <span>Prospector</span>}
        </button>
        <button
          className={cn(
            'flex items-center gap-2.5 rounded-[var(--radius-md)] px-2.5 py-2',
            'text-[13px] font-medium transition-colors cursor-pointer',
            'text-[var(--color-text-secondary)] hover:bg-[var(--color-bg-hover)]',
            collapsed && 'justify-center px-0 w-full',
          )}
        >
          <Clock size={16} className="flex-shrink-0" />
          {!collapsed && <span>History</span>}
        </button>
      </nav>

      <div className="mx-3 border-t border-[var(--color-border-subtle)]" />

      {/* Recent searches */}
      {!collapsed && (
        <div className="flex flex-col gap-0.5 px-3 py-3 flex-1 overflow-y-auto min-h-0">
          <div className="text-[10px] font-semibold uppercase tracking-widest text-[var(--color-text-disabled)] px-1.5 mb-1.5">
            Recent
          </div>
          {jobs.length === 0 ? (
            <p className="text-[11px] text-[var(--color-text-disabled)] px-1.5 py-1">No searches yet</p>
          ) : (
            jobs.map((job) => (
              <button
                key={job.id}
                onClick={() => onJobSelect(job.id)}
                className={cn(
                  'flex items-center justify-between rounded-[var(--radius-sm)] px-2.5 py-1.5',
                  'text-[12px] text-left transition-colors cursor-pointer group',
                  job.id === activeJobId
                    ? 'bg-[var(--color-accent-dim)] text-[var(--color-accent)]'
                    : 'text-[var(--color-text-secondary)] hover:bg-[var(--color-bg-hover)] hover:text-[var(--color-text-primary)]',
                )}
              >
                <div className="min-w-0 flex items-center gap-2">
                  <span className={cn('flex-shrink-0 w-1.5 h-1.5 rounded-full', statusColor(job.status))} />
                  <div className="min-w-0">
                    <span className="block truncate font-medium max-w-[100px]">{job.niche}</span>
                    <span className="text-[10px] text-[var(--color-text-muted)] truncate block">{job.city}</span>
                  </div>
                </div>
                <div className="flex-shrink-0 flex flex-col items-end gap-0.5 ml-1">
                  {job.total !== null && (
                    <span className="text-[10px] font-medium text-[var(--color-text-disabled)] bg-[var(--color-bg-elevated)] px-1.5 py-0.5 rounded-[var(--radius-xs)]">
                      {job.total}
                    </span>
                  )}
                  <span className="text-[10px] text-[var(--color-text-disabled)] opacity-0 group-hover:opacity-100 transition-opacity">
                    {relativeTime(job.created_at)}
                  </span>
                </div>
              </button>
            ))
          )}
        </div>
      )}

      {!collapsed && <div className="flex-shrink-0 mx-3 border-t border-[var(--color-border-subtle)]" />}

      {/* Stats */}
      {!collapsed && stats && (
        <div className="mx-3 my-3 rounded-[var(--radius-md)] bg-[var(--color-bg-elevated)] border border-[var(--color-border-subtle)] p-3 flex-shrink-0">
          <div className="text-[10px] font-semibold uppercase tracking-widest text-[var(--color-text-disabled)] mb-2.5">Overall</div>
          <div className="grid grid-cols-3 gap-2">
            {([
              { value: stats.total_leads, label: 'Leads' },
              { value: stats.no_website, label: 'No site' },
              { value: stats.conversions, label: 'Conv.' },
            ] as const).map((s) => (
              <div key={s.label} className="text-center">
                <div className="text-[16px] font-bold text-[var(--color-text-primary)] tabular-nums leading-none">{s.value}</div>
                <div className="text-[10px] text-[var(--color-text-muted)] mt-0.5">{s.label}</div>
              </div>
            ))}
          </div>
          {stats.total_leads > 0 && (
            <div className="mt-2.5 h-1 rounded-full overflow-hidden bg-[var(--color-bg-overlay)]">
              <div
                className="h-full bg-[var(--color-danger)] rounded-full transition-all duration-500"
                style={{ width: `${Math.min(100, (stats.no_website / stats.total_leads) * 100)}%` }}
                title={`${Math.round((stats.no_website / stats.total_leads) * 100)}% no website`}
              />
            </div>
          )}
        </div>
      )}

      {/* Footer */}
      <div className={cn(
        'flex items-center border-t border-[var(--color-border-subtle)] px-2 py-2 flex-shrink-0',
        collapsed ? 'flex-col gap-1' : 'justify-between',
      )}>
        <button
          onClick={onSettingsOpen}
          aria-label="Open settings"
          className="flex items-center gap-2 rounded-[var(--radius-md)] px-2.5 py-2 text-[var(--color-text-muted)] hover:bg-[var(--color-bg-hover)] hover:text-[var(--color-text-secondary)] transition-colors cursor-pointer"
        >
          <Settings size={15} />
          {!collapsed && <span className="text-[12px] font-medium">Settings</span>}
        </button>
        <button
          onClick={onToggle}
          aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          className="flex items-center justify-center w-7 h-7 rounded-[var(--radius-md)] text-[var(--color-text-muted)] hover:bg-[var(--color-bg-hover)] hover:text-[var(--color-text-secondary)] transition-colors cursor-pointer"
        >
          <ChevronLeft size={14} className={cn('transition-transform duration-200', collapsed && 'rotate-180')} />
        </button>
      </div>
    </aside>
  )
}
