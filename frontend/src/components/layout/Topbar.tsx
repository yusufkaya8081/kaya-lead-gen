import { HelpCircle, Menu, Moon, Sun } from 'lucide-react'
import { cn } from '@/lib/utils'

interface TopbarProps {
  onMobileMenuToggle: () => void
  title?: string
  theme: 'dark' | 'light'
  onThemeToggle: () => void
}

export function Topbar({ onMobileMenuToggle, title = 'Prospector', theme, onThemeToggle }: TopbarProps) {
  return (
    <header
      className={cn(
        'flex h-12 items-center justify-between border-b px-4 flex-shrink-0',
        'border-[var(--color-border)] bg-[var(--color-bg-surface)]',
      )}
    >
      {/* Left: mobile hamburger + breadcrumb */}
      <div className="flex items-center gap-3">
        <button
          onClick={onMobileMenuToggle}
          aria-label="Toggle sidebar"
          className="flex md:hidden items-center justify-center w-8 h-8 rounded-[var(--radius-md)] text-[var(--color-text-muted)] hover:bg-[var(--color-bg-hover)] transition-colors cursor-pointer"
        >
          <Menu size={16} />
        </button>
        <div className="flex items-center gap-2">
          <span className="text-[13px] font-semibold text-[var(--color-text-primary)]">{title}</span>
        </div>
      </div>

      {/* Right: status + actions */}
      <div className="flex items-center gap-1">
        <div className="flex items-center gap-1.5 mr-2 rounded-full border border-[var(--color-border)] bg-[var(--color-bg-elevated)] px-2.5 py-1">
          <span className="w-1.5 h-1.5 rounded-full bg-[var(--color-success)]" />
          <span className="text-[11px] font-medium text-[var(--color-text-secondary)]">Ready</span>
        </div>

        <button
          onClick={onThemeToggle}
          aria-label={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
          className="flex items-center justify-center w-8 h-8 rounded-[var(--radius-md)] text-[var(--color-text-muted)] hover:bg-[var(--color-bg-hover)] hover:text-[var(--color-text-secondary)] transition-colors cursor-pointer"
        >
          {theme === 'dark' ? <Sun size={15} /> : <Moon size={15} />}
        </button>

        <button
          aria-label="Help"
          className="flex items-center justify-center w-8 h-8 rounded-[var(--radius-md)] text-[var(--color-text-muted)] hover:bg-[var(--color-bg-hover)] transition-colors cursor-pointer"
        >
          <HelpCircle size={15} />
        </button>

        <div
          className="ml-1 flex items-center justify-center w-7 h-7 rounded-full bg-[var(--color-accent-dim)] border border-[var(--color-accent-border)] text-[11px] font-semibold text-[var(--color-accent)] cursor-default select-none"
          aria-label="Kaya Digital"
        >
          K
        </div>
      </div>
    </header>
  )
}
