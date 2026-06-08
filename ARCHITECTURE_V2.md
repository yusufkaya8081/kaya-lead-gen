# Kaya Lead Gen — Architecture V2

Evolves the working V1 app. All modules from V1 are retained unchanged except where noted. Nothing in V2 breaks the $0 / residential-IP / local-only constraint.

---

## New Module: `modules/brain.py`

### Purpose
Provides AI-powered scoring and pitch generation with a transparent, prioritised fallback chain. The app must be fully functional with no key and no Ollama installed.

### Boot behaviour — three-mode priority

At import time, `brain.py` detects and locks in one of three modes:

```
Priority 1 — API mode (paid, fastest)
  Condition:  USE_API=true  AND  ANTHROPIC_API_KEY is set
  Model:      claude-haiku-4-5
  Log:        "brain: API mode"

Priority 2 — LOCAL mode (free, default happy path)
  Condition:  Ollama answers GET http://localhost:11434/ within 1 s
  Model:      config.yaml → brain.ollama_model  (default: "llama3.2:3b")
  Log:        "brain: LOCAL (ollama) mode"

Priority 3 — RULE mode (zero dependencies, always works)
  Condition:  neither of the above
  Log:        "brain: RULE mode"
```

Implementation sketch:

```python
import os, logging, requests

def _detect_mode() -> str:
    if os.getenv("USE_API", "").lower() == "true" and os.getenv("ANTHROPIC_API_KEY"):
        return "API"
    try:
        requests.get("http://localhost:11434/", timeout=1).raise_for_status()
        return "LOCAL"
    except Exception:
        pass
    return "RULE"

_MODE = _detect_mode()
logging.getLogger(__name__).info(
    "brain: %s",
    {"API": "API mode", "LOCAL": "LOCAL (ollama) mode", "RULE": "RULE mode"}[_MODE],
)
```

`_MODE` is read-only after boot. Changing mode requires a process restart (intentional — prevents mid-run inconsistency).

### Background scoring

LLM scoring (both API and LOCAL modes) runs in a **background thread pool** after the scraper delivers each lead. It must never block the SSE stream or the UI render. The scraper pushes raw leads to the UI immediately; score badges arrive as a second pass and update cells in place.

- `score_lead` and `pitch_angle` are called from a `ThreadPoolExecutor` in `app.py`, not from the SSE generator directly.
- Maximum 2 concurrent Ollama calls at a time (LOCAL mode is CPU-bound on the host machine — more than 2 causes thrashing).
- If an Ollama call stalls past `brain.ollama_timeout` seconds (config, default 15 s), it is cancelled, the lead is scored via RULE mode for that call only, and a `WARNING` is logged. The next lead retries Ollama normally.
- Prompts are intentionally short (< 300 tokens input, ≤ 120 tokens output) to keep LOCAL latency tolerable.

---

### Function 1 — `score_lead(business: dict) -> dict`

Returns `{"score": int(0-100), "reason": str}`.

**API mode**
- Sends a single compact prompt to Claude (claude-haiku-4-5).
- Context given: name, address, website_status, phone, review_count, rating, email_confidence, plus the last N feedback rows for this lead (if any).
- Prompt frames the scoring task as: *"Rate this business's fit for Kaya Digital's services (web design, AI automation for SMBs). Higher = better prospect."*
- Response parsed as JSON `{score, reason}`.
- `max_tokens=120`.

**LOCAL mode**
- Same compact prompt sent to Ollama (`POST /api/generate`, model from config).
- `num_predict=120`, `stream=false`.
- Entire call wrapped in a `brain.ollama_timeout`-second timeout; on timeout → silent fallback to RULE for this lead only.
- Response parsing identical to API mode (JSON `{score, reason}`); if Ollama returns malformed JSON, fall back to RULE.

**Rule mode**
Weighted formula (all weights tunable in `config.yaml`):

| Signal | Weight | Note |
|---|---|---|
| `website_status == NO_WEBSITE` | +45 | Core buying signal |
| `review_count >= 10` | +15 | Active business |
| `rating >= 4.0` | +10 | Quality signal |
| `has_phone` | +10 | Reachable |
| `email_confidence == found_on_site` | +10 | Direct contact available |
| `linkedin_url present` | +5 | Additional verification |
| `review_count < 3` | −10 | Too small / new |

Score is clamped to [0, 100].
`reason` is a brief template string, e.g. *"No website, active (12 reviews), phone available."*

---

### Function 2 — `pitch_angle(business: dict) -> str`

Returns a short (2–4 sentence) personalised pitch string.

**API mode**
- Prompt: *"Write a short, warm cold-outreach opener for Kaya Digital (web design + AI automation for SMBs) targeting [name], a [category/address] business with [signals]. Max 3 sentences."*
- One API call per lead, result cached in the `businesses` table (`pitch_text` column, see schema delta below).
- `max_tokens=120`.

**LOCAL mode**
- Same prompt sent to Ollama.
- `num_predict=120`, `stream=false`.
- Same timeout / fallback rules as `score_lead`.
- Result cached identically.

**Rule mode**
Template selection based on `website_status`:
- `NO_WEBSITE`: *"Hi [Name], I noticed [Business] doesn't have a website yet — we build clean, affordable sites for [city] businesses and can have you live within two weeks. Happy to send a quick mockup?"*
- `HAS_WEBSITE`: *"Hi [Name], I came across [Business] and noticed there might be room to automate some of your day-to-day operations. We help [city] businesses save hours per week with simple AI tools — worth a 15-minute call?"*

Fields substituted: `name`, `city`, `website_status`, optionally `phone` or `email`.

---

### Function 3 — The Learning Loop

#### Feedback table (new, added to `storage.py`)
```sql
CREATE TABLE IF NOT EXISTS feedback (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    lead_id     INTEGER NOT NULL REFERENCES businesses(id),
    label       TEXT NOT NULL CHECK(label IN ('good','bad','converted')),
    created_at  TEXT NOT NULL
);
```
A lead can receive multiple feedback events (e.g. `good` → later `converted`). The most recent label per lead is the authoritative one for scoring.

#### How feedback feeds `score_lead`

**API mode / LOCAL mode**: The last 5 feedback rows for the business (or for businesses with similar signals) are appended to the prompt as few-shot context:
```
Past feedback on similar leads:
- "Acme Plumbing, no website, 8 reviews" → converted
- "Blue Sky Cafe, has website, 3 reviews" → bad
Score accordingly.
```
(LOCAL mode uses the same snippet; keeping it under ~80 tokens prevents latency spikes on a small model.)

**Rule mode**: Feedback adjusts the formula weights in memory for the session (not persisted — keeps it simple). Specifically:
- Each `converted` lead in the last 30 days: record its signal profile; if ≥3 `converted` leads share `NO_WEBSITE`, boost that weight by +5 (cap +15 extra).
- Each `bad` lead: note its signals; no direct weight penalty (too noisy), but the reason string notes "similar leads marked bad."

No model training, no serialisation of weights — this is intentional to keep the system auditable and reversible.

---

### Schema delta (additions to `storage.py`)

```sql
-- New column on businesses
ALTER TABLE businesses ADD COLUMN score        INTEGER;
ALTER TABLE businesses ADD COLUMN score_reason TEXT;
ALTER TABLE businesses ADD COLUMN pitch_text   TEXT;

-- New table
CREATE TABLE IF NOT EXISTS feedback (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    lead_id    INTEGER NOT NULL REFERENCES businesses(id),
    label      TEXT NOT NULL CHECK(label IN ('good','bad','converted')),
    created_at TEXT NOT NULL
);
```

`storage.py` gains helpers: `save_score()`, `save_pitch()`, `save_feedback()`, `get_feedback_for_lead()`, `get_recent_feedback(n)`.

---

## UI Upgrade: Data Table

### Current state
Results render as plain `<tr>` rows appended live to a static table.

### V2 state
Replace the results section with a rich data table built in **plain JS + CSS** (no framework, no npm, no build step).

#### Columns
| Column | Sortable | Notes |
|---|---|---|
| Score | yes | Colour-coded badge: 0-39 red, 40-69 amber, 70-100 green |
| Business name | yes | |
| City / address | no | |
| Website status | yes | Pill badge: NO WEBSITE (highlighted) / HAS WEBSITE |
| Phone | no | |
| Email | no | Confidence tooltip on hover |
| LinkedIn | no | Icon link |
| Actions | no | Good / Bad / Converted buttons |

#### Filter bar (above table)
- **Text search**: filters name + address client-side as user types (debounced 200 ms).
- **Website status** dropdown: All / No Website / Has Website.
- **Score range** slider: min–max.
- **Email available** toggle checkbox.

#### Row expand
Click any row → inline drawer below the row showing:
- Full address, all enrichment fields.
- Pitch angle text (fetched from `/api/pitch/<lead_id>` if not yet generated, otherwise from table data).
- Feedback buttons: Good / Bad / Converted. Clicking POSTs to `/api/feedback` and updates the row's score badge optimistically.

All filter/sort state lives in JS memory only — no URL params needed for a local tool.

---

## UI Upgrade: Search History Sidebar

A collapsible left sidebar (width ~240 px, collapses to icon strip on mobile).

### Data source
New endpoint `GET /api/history` returns all `jobs` rows ordered by `created_at DESC`, with counts:
```json
[
  {
    "job_id": "...",
    "niche": "plumber",
    "city": "Jakarta",
    "created_at": "2026-06-01T14:32:00",
    "lead_count": 27,
    "no_website_count": 18
  }
]
```

### Sidebar behaviour
- Each entry shows: niche, city, date, lead count (with `no_website_count` in a small badge).
- Clicking an entry calls `GET /api/results/<job_id>` and repopulates the data table without a page reload — same SSE infrastructure, but results are pre-loaded rather than streamed.
- Active job is highlighted.
- "New Search" button at the top clears the table and focuses the search form.

Implementation: a `<aside id="history-sidebar">` added to `index.html`, populated by `loadHistory()` in `app.js`.

---

## UI Upgrade: Stats Dashboard

A horizontal card strip between the header and the search form.

### Cards (4)
| Card | Value | Source |
|---|---|---|
| Total leads | COUNT all businesses | `GET /api/stats` |
| No-website leads | COUNT where website_status = NO_WEBSITE | same |
| Avg score | AVG(score) where score NOT NULL | same |
| Conversions | COUNT feedback where label = converted | same |

Cards update on page load and after each job completes (triggered by the SSE `done` event calling `refreshStats()`).

### Chart
A single `<canvas id="scoreChart">` below the cards, rendered by **Chart.js loaded via CDN** (no npm). Two chart options toggled by a radio button:
- **Score distribution**: bar chart, x-axis = score buckets (0-19, 20-39, …, 80-100).
- **Leads per search**: bar chart, x-axis = recent 10 searches (niche+city label), y-axis = lead count.

Chart.js is the only new CDN dependency. Everything else stays in existing `static/` files.

---

## Endpoint additions (app.py)

| Method | Route | Purpose |
|---|---|---|
| GET | `/api/history` | List all past jobs with counts |
| GET | `/api/results/<job_id>` | Return all leads for a completed job (JSON) |
| GET | `/api/stats` | Return aggregate stats for the dashboard |
| POST | `/api/feedback` | Save a feedback label `{lead_id, label}` |
| GET | `/api/pitch/<lead_id>` | Return (or generate) pitch text for a lead |
| GET | `/api/score/<lead_id>` | Return (or generate) score for a lead |

---

## File additions / changes summary

| File | Change |
|---|---|
| `modules/brain.py` | **New** — score_lead, pitch_angle, feedback helpers |
| `modules/storage.py` | Add feedback table, score/pitch columns, new query helpers |
| `app.py` | Register new endpoints |
| `templates/index.html` | Add sidebar, stats strip, chart canvas, richer table markup |
| `static/js/app.js` | Data table logic, filter/sort, history sidebar, stats cards, Chart.js glue |
| `static/css/style.css` | Styles for new components (sidebar, badges, score colours, drawer) |
| `.env.example` | Add `USE_API=false` and `ANTHROPIC_API_KEY=` placeholders with comments |
| `config.yaml` | Add `brain.rule_weights`, `brain.ollama_model` (default `llama3.2:3b`), `brain.ollama_timeout` (default `15`) |

---

## Preserved V1 guarantees

- Scraper, classifier, and enricher modules are untouched.
- Residential IP / local-only — no cloud calls except the optional Anthropic API (API mode only).
- $0 capable — LOCAL (Ollama) mode is the default happy path; RULE mode is the unconditional fallback. Neither costs money.
- No npm, no build step, no new paid services.
- SQLite remains the only datastore.
- SSE live progress is unchanged; LLM scoring never blocks it.
