import { useEffect, useState } from 'react'
import { AppShell } from '@/components/layout/AppShell'
import { ProspectorPage } from '@/pages/ProspectorPage'
import { ToastProvider } from '@/components/ui/Toast'
import { SettingsDrawer } from '@/components/ui/SettingsDrawer'

export default function App() {
  const [activeJobId, setActiveJobId] = useState<string | null>(null)
  const [theme, setTheme] = useState<'dark' | 'light'>('dark')
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [defaultMaxResults, setDefaultMaxResults] = useState(40)

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme)
  }, [theme])

  return (
    <ToastProvider>
      <AppShell
        activeJobId={activeJobId}
        onJobSelect={setActiveJobId}
        onSettingsOpen={() => setSettingsOpen(true)}
        theme={theme}
        onThemeToggle={() => setTheme((t) => (t === 'dark' ? 'light' : 'dark'))}
      >
        <ProspectorPage
          viewJobId={activeJobId}
          onJobStarted={setActiveJobId}
          defaultMaxResults={defaultMaxResults}
        />
      </AppShell>
      <SettingsDrawer
        open={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        theme={theme}
        onThemeChange={setTheme}
        defaultMaxResults={defaultMaxResults}
        onDefaultMaxResultsChange={setDefaultMaxResults}
      />
    </ToastProvider>
  )
}
