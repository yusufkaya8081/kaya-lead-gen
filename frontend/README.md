# Kaya Prospector — Frontend

React + TypeScript + Tailwind CSS frontend built with Vite.

## Production build (required before running Flask)

```bash
cd frontend
npm install
npm run build
```

This outputs the compiled bundle into `../static/app/`. Flask serves it at `/`.

## Live development (optional)

```bash
cd frontend
npm run dev
```

The Vite dev server runs on `http://localhost:5173` and proxies `/api`, `/stream`, and `/export`
requests to Flask at `http://127.0.0.1:5000`. Start Flask first (`python app.py`), then start
the dev server.

Hot-module replacement is active during dev — no rebuild needed to see UI changes.

## Tech stack

- **Vite 8** — bundler and dev server
- **React 19 + TypeScript** — UI framework
- **Tailwind CSS v4** — utility-first styling (via `@tailwindcss/vite`)
- **lucide-react** — icons
- **framer-motion** — animation
- **Radix UI primitives** — accessible headless components
- **clsx + tailwind-merge** — conditional class utilities

## Path alias

`@/` maps to `src/` — e.g. `import { cn } from '@/lib/utils'`.

## Key modules

| Path | Purpose |
|------|---------|
| `src/lib/types.ts` | TypeScript types for `Lead`, `Job`, `Stats`, SSE events |
| `src/lib/api.ts` | Typed fetch wrappers + `streamJob()` SSE helper |
| `src/lib/utils.ts` | `cn()` class-merge utility |
| `src/components/layout/` | `AppShell`, `Sidebar`, `Topbar` |
| `src/pages/ProspectorPage.tsx` | Main lead search and results view |
