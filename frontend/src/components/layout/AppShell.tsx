import { useState } from 'react'
import { Sidebar } from './Sidebar'
import { Topbar } from './Topbar'
import { cn } from '@/lib/utils'

interface AppShellProps {
  children: React.ReactNode
  activeJobId: string | null
  onJobSelect: (jobId: string) => void
  onSettingsOpen: () => void
  theme: 'dark' | 'light'
  onThemeToggle: () => void
}

export function AppShell({ children, activeJobId, onJobSelect, onSettingsOpen, theme, onThemeToggle }: AppShellProps) {
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false)
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false)

  return (
    <div className="flex h-full overflow-hidden bg-[var(--color-bg-base)]">
      {mobileSidebarOpen && (
        <div
          className="fixed inset-0 z-20 bg-black/60 md:hidden"
          onClick={() => setMobileSidebarOpen(false)}
        />
      )}

      <div className={cn(
        'fixed inset-y-0 left-0 z-30 md:relative md:z-auto md:flex',
        'transition-transform duration-200',
        mobileSidebarOpen ? 'translate-x-0' : '-translate-x-full md:translate-x-0',
      )}>
        <Sidebar
          collapsed={sidebarCollapsed}
          onToggle={() => setSidebarCollapsed((v) => !v)}
          activeJobId={activeJobId}
          onJobSelect={onJobSelect}
          onSettingsOpen={onSettingsOpen}
        />
      </div>

      <div className="flex flex-1 flex-col min-w-0 overflow-hidden">
        <Topbar
          onMobileMenuToggle={() => setMobileSidebarOpen((v) => !v)}
          theme={theme}
          onThemeToggle={onThemeToggle}
        />
        <main className="flex-1 overflow-hidden">
          {children}
        </main>
      </div>
    </div>
  )
}
