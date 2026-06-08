import { createContext, useCallback, useContext, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { AnimatePresence, motion } from 'framer-motion'
import { AlertCircle, CheckCircle, Info, X } from 'lucide-react'
import { cn } from '@/lib/utils'

export type ToastVariant = 'success' | 'error' | 'info'

interface ToastItem {
  id: string
  variant: ToastVariant
  message: string
}

interface ToastContextValue {
  toast: (variant: ToastVariant, message: string) => void
}

const ToastContext = createContext<ToastContextValue>({ toast: () => {} })

export function useToast() {
  return useContext(ToastContext)
}

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [toasts, setToasts] = useState<ToastItem[]>([])
  const timers = useRef<Record<string, ReturnType<typeof setTimeout>>>({})

  const dismiss = useCallback((id: string) => {
    setToasts((prev) => prev.filter((t) => t.id !== id))
    clearTimeout(timers.current[id])
    delete timers.current[id]
  }, [])

  const toast = useCallback(
    (variant: ToastVariant, message: string) => {
      const id = Math.random().toString(36).slice(2)
      setToasts((prev) => [...prev.slice(-4), { id, variant, message }])
      timers.current[id] = setTimeout(() => dismiss(id), 3500)
    },
    [dismiss],
  )

  return (
    <ToastContext.Provider value={{ toast }}>
      {children}
      {createPortal(
        <div
          aria-live="polite"
          aria-atomic="false"
          className="fixed bottom-4 right-4 z-[200] flex flex-col gap-2 pointer-events-none"
        >
          <AnimatePresence mode="popLayout">
            {toasts.map((t) => (
              <ToastEntry key={t.id} item={t} onDismiss={dismiss} />
            ))}
          </AnimatePresence>
        </div>,
        document.body,
      )}
    </ToastContext.Provider>
  )
}

const ICONS = { success: CheckCircle, error: AlertCircle, info: Info }

const BORDER_COLORS = {
  success: 'border-[var(--color-success)]',
  error: 'border-[var(--color-danger)]',
  info: 'border-[var(--color-info)]',
}
const ICON_COLORS = {
  success: 'text-[var(--color-success)]',
  error: 'text-[var(--color-danger)]',
  info: 'text-[var(--color-info)]',
}

function ToastEntry({ item, onDismiss }: { item: ToastItem; onDismiss: (id: string) => void }) {
  const Icon = ICONS[item.variant]
  return (
    <motion.div
      layout
      initial={{ opacity: 0, y: 16, scale: 0.94 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      exit={{ opacity: 0, scale: 0.94, y: 8 }}
      transition={{ duration: 0.18, ease: 'easeOut' }}
      role="alert"
      className={cn(
        'pointer-events-auto flex items-center gap-3 px-4 py-3',
        'rounded-[var(--radius-md)] border shadow-[var(--shadow-md)]',
        'min-w-[260px] max-w-[380px]',
        'bg-[var(--color-bg-elevated)]',
        BORDER_COLORS[item.variant],
      )}
    >
      <Icon size={15} className={cn('flex-shrink-0', ICON_COLORS[item.variant])} />
      <span className="flex-1 text-[13px] font-medium text-[var(--color-text-primary)] leading-snug">
        {item.message}
      </span>
      <button
        onClick={() => onDismiss(item.id)}
        aria-label="Dismiss notification"
        className="flex-shrink-0 text-[var(--color-text-muted)] hover:text-[var(--color-text-secondary)] transition-colors cursor-pointer"
      >
        <X size={13} />
      </button>
    </motion.div>
  )
}
