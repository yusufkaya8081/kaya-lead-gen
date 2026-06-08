# Kaya Lead Gen — Architecture

## Purpose

A local-only B2B lead generation tool for Kaya Digital. The user enters a niche and city in a browser UI at `localhost:5000`, the app scrapes Google Maps, classifies each result as `HAS_WEBSITE` or `NO_WEBSITE`, enriches leads with best-effort contact data, streams live progress back to the browser, and lets the user export results to CSV or Excel.

Runs entirely on the user's local machine. The residential IP is an intentional anti-blocking asset — do not deploy to cloud/VPS.

---

## Stack

| Layer | Technology |
|---|---|
| Web server | Flask (Python) |
| Scraping | Playwright + playwright-stealth |
| HTML parsing | BeautifulSoup4 |
| HTTP requests | requests |
| DNS/MX validation | dnspython |
| Storage | SQLite (via Python `sqlite3`) |
| Export | pandas + openpyxl |
| Frontend | Plain HTML/CSS/JS — no framework |
| Live progress | Server-Sent Events (SSE) via `/stream/<job_id>` |
| Config | config.yaml + python-dotenv (.env) |

---

## Data Flow

```
User: enters niche + city in browser
        │
        ▼
[app.py] POST /start_job
  → creates Job row in SQLite (status: queued)
  → spawns background thread → scraper.run(job_id)
        │
        ▼
[scraper.py] Playwright Google Maps
  → searches "{niche} in {city}"
  → scrolls result list, extracts business cards
  → for each business: name, address, phone, website_url (if shown)
  → writes raw Business rows to SQLite
  → emits progress events: "scraped X of ~Y"
        │
        ▼
[classifier.py] Website / No-Website split
  → for each business: checks whether website_url is populated
  → tags: HAS_WEBSITE | NO_WEBSITE
  → updates Business row
        │
        ▼
[enricher.py] Contact enrichment (honest)
  → runs per-business, updates rows as it goes
  → emits "enriching X of Y" progress events
        │
        ▼
[storage.py] SQLite read, CSV/Excel export
  → /results/<job_id> endpoint reads rows
  → /export/<job_id>?fmt=csv|xlsx streams file download
        │
        ▼
Browser: live table + progress bar, export buttons
```

---

## Module Map

### `app.py`
Flask application entry point. Defines all routes, serves the frontend, receives job parameters, spawns background threads for scrape jobs, and exposes the SSE stream endpoint. Owns the job lifecycle (queued → running → done/error).

### `modules/scraper.py`
Playwright-based Google Maps scraper. Opens a stealth browser, navigates to Maps, searches the niche+city query, scrolls the result panel to load all visible cards, and extracts structured data for each listing. Respects pacing config (randomized delays, single concurrency). Writes raw results to SQLite via `storage.py`. Emits progress updates via a shared queue that the SSE endpoint drains.

### `modules/classifier.py`
Pure function module. Takes a list of Business records and tags each as `HAS_WEBSITE` or `NO_WEBSITE` based on whether a website URL was found in the Maps listing. Optionally performs a lightweight HTTP probe to confirm the URL resolves (not a full crawl). Updates the `website_status` column in SQLite.

### `modules/enricher.py`
Best-effort, honest contact enrichment. See **Enrichment Honesty Rules** below. For `HAS_WEBSITE` businesses: scrapes the site's contact/about pages for email addresses. For all businesses: generates pattern-guessed email candidates. Validates syntax and checks domain MX records. Attempts one search per business for a company LinkedIn URL. Writes results with confidence labels — never overwrites a higher-confidence find with a lower one.

### `modules/storage.py`
All SQLite reads and writes. Schema creation, Business upsert with deduplication (keyed on `place_id` from Maps), job state management, query helpers for the results endpoint, and CSV/Excel export via pandas.

### `templates/index.html`
Single-page UI. Search form (niche + city), a live progress bar + status text fed by EventSource, and a results table that appends rows as they arrive. Export buttons for CSV and Excel appear when the job finishes.

### `static/css/style.css`
Minimal stylesheet — clean, functional, no framework.

### `static/js/app.js`
Handles form submission (POST /start_job), opens an EventSource to /stream/<job_id>, parses progress and result events, updates the DOM live. No build step.

### `config.yaml`
User-editable defaults: delay range, daily cap, headless toggle, max scroll pages.

### `.env` / `.env.example`
Placeholder for any future secrets (API keys, proxies). Currently likely empty — all scraping uses the local residential IP with no paid services.

---

## Database Schema

```sql
CREATE TABLE jobs (
    id          TEXT PRIMARY KEY,   -- uuid4
    niche       TEXT NOT NULL,
    city        TEXT NOT NULL,
    status      TEXT NOT NULL,      -- queued | running | done | error
    created_at  TEXT NOT NULL,
    finished_at TEXT
);

CREATE TABLE businesses (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id          TEXT NOT NULL REFERENCES jobs(id),
    place_id        TEXT,           -- Google Maps place_id for deduplication
    name            TEXT,
    address         TEXT,
    phone           TEXT,
    website_url     TEXT,
    website_status  TEXT,           -- HAS_WEBSITE | NO_WEBSITE
    email_found     TEXT,           -- email address or NULL
    email_confidence TEXT,          -- found_on_site | guessed | NULL
    linkedin_url    TEXT,
    scraped_at      TEXT
);
```

---

## Enrichment Honesty Rules

These rules are non-negotiable. The tool must not misrepresent data confidence.

### Email

1. **Scrape first**: For `HAS_WEBSITE` businesses, request the site's `/contact`, `/about`, and homepage. Parse all `mailto:` links and `@`-containing text with BeautifulSoup4. Store these with `email_confidence = "found_on_site"`.

2. **Pattern-guess fallback**: Generate candidates: `info@domain`, `hello@domain`, `contact@domain`. If a person's name is available: `firstname@domain`, `firstname.lastname@domain`. Store these with `email_confidence = "guessed"`.

3. **MX validation**: For any candidate email, resolve the domain's MX records via dnspython.
   > **Important**: a passing MX check proves only that the domain is configured to *receive* mail. It does **not** confirm the specific address exists or that the mailbox is active. This must be noted in the UI tooltip and export column header.

4. **Never label "verified"**: UI and export columns must use `found_on_site` or `guessed (MX ok)` — never "verified".

5. **No SMTP probing**: Do not open SMTP connections to test addresses. This is intrusive and likely to get the IP flagged.

### LinkedIn

- Retrieve the **company page URL only** (e.g. `linkedin.com/company/acme-roofing`).
- Use one lightweight search request per business — no deep crawling.
- Do not scrape individual employee profiles or use LinkedIn dorking loops.

---

## Safety & Pacing

- **playwright-stealth** patches browser fingerprints to avoid bot detection signals.
- **Randomized delays**: 800–2000 ms between interactions (configurable in `config.yaml`).
- **Simulated scrolling**: incremental scroll steps with micro-pauses, not instant jumps.
- **Single concurrency**: one browser tab, one job at a time. No parallelism.
- **Daily cap**: configurable hard limit on total businesses processed per day (default: 150). Stored in SQLite; checked before each job starts.
- **No auth scraping**: only public Maps data, no login, no account.

### Realistic yield expectations

Google Maps bot detection is real. A single search typically surfaces **20–40 usable results** before pagination becomes unreliable or rate limiting kicks in. The UI must display this caveat — do not promise 50+ results per query.

---

## Live Progress (SSE)

1. `POST /start_job` → returns `{ "job_id": "<uuid>" }`
2. Frontend opens `EventSource("/stream/<job_id>")`
3. Background thread emits newline-delimited `data:` events:
   - `data: {"type": "progress", "stage": "scraping", "current": 5, "total": 30}`
   - `data: {"type": "result", "business": { ... }}`
   - `data: {"type": "done", "total": 28}`
   - `data: {"type": "error", "message": "..."}`
4. Frontend parses each event: updates progress bar for `progress`, appends table row for `result`, shows summary for `done`.
5. SSE connection closes on `done` or `error`.

The progress queue is a `queue.Queue` instance passed from `app.py` into the scraper/enricher threads. The `/stream/<job_id>` generator drains it with a short timeout loop so the HTTP connection stays open.

---

## Local-Only Constraints

- No authentication, no user accounts — single-user local tool.
- SQLite file lives at `./data/leads.db` (created on first run).
- All exports written to `./exports/` directory.
- No environment-specific config needed — `config.yaml` covers everything.
- Flask runs in development mode (`debug=False`, `threaded=True`) on `localhost:5000`.
