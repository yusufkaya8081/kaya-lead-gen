# Kaya Lead Gen — Project State (canonical)

> Any AI assistant: READ THIS FIRST. The items under "Done & Verified" and "Accepted by Design" are FINAL. Do not re-flag them as bugs, gaps, or improvements unless the user explicitly asks. Only work on what the user requests in the current message.

## What this is

Local-only, $0 B2B lead scraper for Kaya Digital: runs entirely on the user's machine, uses the residential IP as an anti-blocking asset, and must never be moved to cloud, add auth, use proxies, or depend on paid services.

## Architecture (current)

Flask backend (`app.py`), modules (`modules/scraper.py`, `modules/enricher.py`, `modules/classifier.py`, `modules/brain.py`, `modules/storage.py`), SQLite at `data/leads.db`, React+TS+Vite frontend in `frontend/` built into `static/app/` and served at `/`, legacy vanilla-JS UI at `/legacy`. Three-mode brain: API (ANTHROPIC_API_KEY) > LOCAL (Ollama) > RULE (deterministic). SSE stream at `/stream/<job_id>` for live progress. DB schema versioned via idempotent `ALTER TABLE` guards (V2→V7 columns added without dropping tables).

## Done & Verified (do NOT re-audit)

- Scraper: Playwright + playwright-stealth, randomised delays, simulated scroll, async concurrency for detail-page fallback visits (`detail_concurrency`), feed-first card extraction before detail visits, asset-blocking on detail visits, per-job stop via `threading.Event`, rolling 24h daily-cap enforcement.
- Locale-agnostic extraction — rating/reviews/website/phone parse on any Google Maps language (verified TR/ID/FR label strings), not just English.
- Enricher: confidence ladder (`found_on_site` > `pattern_inferred` > `role_guess`), pattern email generation, owner/decision-maker name + title parsing from About/Team pages, Companies House dual-endpoint (Live + Sandbox auto-detect), social discovery (LinkedIn company, Facebook, Instagram), DDG LinkedIn lookup per business.
- Email quality: local disposable-domain list, role-address detection (`email_is_role`, `email_is_disposable` flags), MX validation without SMTP probing, catch-all flag.
- Brain: provenance-weighted owner score (`owner_from_website` > `owner_generic`), disposable email penalty, `outreach_tier` (`ready`/`warm`/`cold`) computed deterministically from config-driven weights; all weights in `config.yaml` under `brain.rule_weights` — no hardcoded values; feedback history injected into LLM prompt.
- Data contract: all fields (`owner_source`, `email_is_role`, `email_is_disposable`, `outreach_tier`, `owner_title`, `email_all`, `email_pattern`, `catch_all`, `facebook_url`, `instagram_url`) flow end-to-end: DB → `storage.py` → `app._safe_biz()` → JSON → `frontend/src/lib/types.ts` → React UI.
- `_safe_biz()`: single normalisation point — integer booleans coerced to `True`/`False`/`None`, `email_all` JSON-string to list, all enrichment fields defaulted to `None`.
- React UI: SSE streaming, live score updates (`score_update` event), stop button (per-job), single-lead and batch enrichment, CSV / XLSX / pitch export, sort/filter bar including outreach-tier filter, `ScoreBadge`, `EmailChip`, `LeadDetailPanel`, `FeedbackControl`, `ProgressBanner`, `SettingsDrawer`, `Toast`.
- Legacy UI kept at `/legacy` for fallback.
- SQLite schema V2–V7 upgrade columns applied idempotently on every startup in `storage.init_db()`.
- `_safe_biz()` and `_ENRICH_FIELDS` tuple are the single source of truth for what the frontend receives — adding a new field means updating both.

## Accepted by Design (NOT bugs — do not "fix")

- Clean scrape yield ~20–40 results/search — Google Maps bot detection is real; this is the realistic ceiling.
- Guessed emails are hypotheses only; confidence labels (`found_on_site`, `guessed (MX ok)`) are intentional — never label "verified".
- Personal/decision-maker emails and individual LinkedIn profiles are not reliably obtainable for free — tool targets company-level data, on-site emails, pattern emails, and company LinkedIn only.
- DDG LinkedIn lookup may return null on some local networks (SSL/cert issues) — works on normal networks; not a code bug.
- Selectors in `scraper.py` need occasional maintenance when Google changes Maps DOM — expected maintenance cost.
- CSS variables only (no hardcoded hex), 9-language rule-of-thumb, mobile-responsive layout (clamp/flex-wrap) — standing UI constraints already satisfied.

## Standing Code Rules (enforce on any change)

- Local-only / $0 / no cloud, no auth, no proxies, no paid services.
- CSS variables only — never hardcode hex or rgb colour literals.
- Honest confidence labels — never call a guessed email "verified".
- Config-driven scoring weights — all numeric weights live under `brain.rule_weights` in `config.yaml`; none hardcoded in Python.
- Idempotent `ALTER TABLE` guard for every new DB column (wrap in `try/except`, no `IF NOT EXISTS` — SQLite doesn't support it on ALTER).
- Any new enrichment field must be added to: DB schema, `_ENRICH_FIELDS` tuple in `app.py`, `_safe_biz()` normalisation, and `types.ts` `Lead` interface.

## Known Open Levers (only if user asks)

- Phase 3 optional: free email-verification tier — Hunter (~100/mo) or EmailAwesome (~1000/mo) for SMTP-level checks beyond MX. Adds an external dependency; only add if the user explicitly opts in.
- Companies House owner yield depends on a working API key + UK businesses; environment auto-detects Live vs Sandbox endpoint.

## How to run

```
cd frontend && npm run build
cd ..
python app.py
# open http://127.0.0.1:5000   (legacy at /legacy)
```
