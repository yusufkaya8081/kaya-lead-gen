---
name: project-kaya-leadgen
description: Kaya Lead Gen — local B2B lead gen web app for Kaya Digital agency, Python/Flask, Google Maps scraping
metadata:
  type: project
---

Local-only Flask app for scraping Google Maps leads for Kaya Digital (user's web/automation agency).

**Why:** Zero-cost B2B lead generation using residential IP as anti-blocking asset. Not to be deployed to cloud.

**How to apply:** Never suggest cloud hosting, authentication, or multi-user design. Pacing and stealth are first-class concerns. Keep enrichment confidence labels honest — never say "verified".

Stack: Flask, Playwright + playwright-stealth, SQLite, requests, dnspython, BeautifulSoup4, pandas/openpyxl. Frontend: plain HTML/CSS/JS, live progress via SSE.

Scaffold completed 2026-06-02. Next phase: implement storage.py schema + app.py routes, then scraper.py.
