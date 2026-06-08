"""
Verify owner enrichment quality.

Usage:
    python scripts/check_owner_yield.py [niche] [city] [cap]

Defaults: niche="accountants", city="Birmingham", cap=6

Pulls matching leads from the local DB (no fresh scrape needed), runs
enrich_owner() on each, asserts correctness, and prints a yield table.
"""

from __future__ import annotations

import os
import sqlite3
import sys
import time

# Load .env before importing project modules
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from modules.enricher import enrich_owner  # noqa: E402

NICHE  = sys.argv[1] if len(sys.argv) > 1 else "accountants"
CITY   = sys.argv[2] if len(sys.argv) > 2 else "Birmingham"
CAP    = int(sys.argv[3]) if len(sys.argv) > 3 else 6

VALID_SOURCES = {"website", "companies_house", None}
BATCH_DELAY   = 3  # seconds between enrichment calls


def _load_businesses() -> list[dict]:
    """Pull businesses from DB matching niche/city; fall back to test fixtures."""
    db_paths = ["data/leads.db", "leads.db"]
    rows: list[dict] = []
    for db_path in db_paths:
        if not os.path.exists(db_path):
            continue
        try:
            con = sqlite3.connect(db_path)
            con.row_factory = sqlite3.Row
            rows = [
                dict(r) for r in con.execute(
                    """SELECT b.name, b.address, b.phone, b.website_url
                       FROM businesses b
                       JOIN jobs j ON j.id = b.job_id
                       WHERE (lower(j.niche) LIKE ? OR lower(b.name) LIKE ?)
                         AND b.website_url IS NOT NULL
                       LIMIT ?""",
                    (f"%{NICHE.lower()}%", f"%{NICHE.lower()}%", CAP),
                ).fetchall()
            ]
            con.close()
            if rows:
                break
        except Exception:
            pass

    if not rows:
        # Fallback fixtures — real Birmingham accountants
        rows = [
            {"name": "Gondal Accountancy",        "address": "Birmingham, UK", "phone": None,
             "website_url": "https://www.gondalaccountancy.co.uk/"},
            {"name": "Naseems Accountants",        "address": "Birmingham, UK", "phone": None,
             "website_url": "http://www.naseems.co.uk/"},
            {"name": "Agile Accountants",          "address": "Birmingham, UK", "phone": None,
             "website_url": "https://agileaccountants.co.uk/"},
            {"name": "Cheylesmore Accountants",    "address": "Birmingham, UK", "phone": None,
             "website_url": "https://www.cheylesmore.com/"},
            {"name": "M A Edwards Accountants",    "address": "Birmingham, UK", "phone": None,
             "website_url": "https://www.maedwards.co.uk/"},
            {"name": "Michael Heaven & Associates","address": "Birmingham, UK", "phone": None,
             "website_url": "http://www.heaven-co.com/"},
        ]

    # Fill in city as address when blank, so UK detection and DDG searches work
    for b in rows:
        if not b.get("address"):
            b["address"] = f"{CITY}, UK"

    return rows[:CAP]


def main() -> None:
    businesses = _load_businesses()
    print(f"Testing enrich_owner() on {len(businesses)} '{NICHE}' leads from '{CITY}'.\n")

    ch_key_raw = os.environ.get("COMPANIES_HOUSE_API_KEY", "").strip()
    ch_key_set = bool(ch_key_raw)
    ch_api_ok  = False
    if ch_key_set:
        try:
            import requests as _r
            probe = _r.get(
                "https://api.company-information.service.gov.uk/search/companies?q=test&items_per_page=1",
                auth=(ch_key_raw, ""), timeout=8,
            )
            ch_api_ok = probe.status_code == 200
            if not ch_api_ok:
                print(f"CH KEY INVALID (HTTP {probe.status_code}) — skipping Companies House assertion\n")
        except Exception as e:
            print(f"CH API UNREACHABLE ({e}) — skipping Companies House assertion\n")
    else:
        print("CH KEY MISSING — skipping Companies House assertion\n")

    results: list[dict] = []
    for i, biz in enumerate(businesses):
        print(f"  [{i+1}/{len(businesses)}] {biz.get('name', '')[:50]}…")
        if i > 0:
            time.sleep(BATCH_DELAY)
        try:
            enriched = enrich_owner(biz)
            combined = {**biz, **enriched}
            results.append(combined)
        except Exception as exc:
            print(f"    ERROR: {exc}")
            results.append(dict(biz))

    # ── Print table ───────────────────────────────────────────────────────────
    COL = [35, 22, 18, 18, 45]
    headers = ["name", "owner_name", "owner_title", "owner_source", "company_linkedin_url"]

    def _cell(v: object, w: int) -> str:
        s = str(v or "")
        return s[:w].ljust(w)

    sep = "+-" + "-+-".join("-" * w for w in COL) + "-+"
    print("\n" + sep)
    print("| " + " | ".join(_cell(h, w) for h, w in zip(headers, COL)) + " |")
    print(sep)
    for r in results:
        print("| " + " | ".join(_cell(r.get(h), w) for h, w in zip(headers, COL)) + " |")
    print(sep)

    # ── Assertions ────────────────────────────────────────────────────────────
    errors: list[str] = []

    if ch_api_ok:
        ch_named = [r for r in results
                    if r.get("owner_name") and r.get("owner_source") == "companies_house"]
        if not ch_named:
            errors.append(
                "FAIL: COMPANIES_HOUSE_API_KEY is set and API is reachable, "
                "but no row has owner_name + owner_source=='companies_house'"
            )

    for r in results:
        li = r.get("company_linkedin_url") or ""
        if li and "linkedin.com/company" not in li:
            errors.append(
                f"FAIL: company_linkedin_url '{li}' for '{r.get('name')}' "
                "does not contain 'linkedin.com/company'"
            )

    for r in results:
        src = r.get("owner_source")
        if src not in VALID_SOURCES:
            errors.append(
                f"FAIL: owner_source='{src}' for '{r.get('name')}' "
                f"not in {VALID_SOURCES}"
            )

    # ── Summary ───────────────────────────────────────────────────────────────
    named  = sum(1 for r in results if r.get("owner_name"))
    linked = sum(1 for r in results if r.get("company_linkedin_url"))
    print(f"\nYield: {named}/{len(results)} owner names  |  {linked}/{len(results)} company LinkedIn URLs")

    if errors:
        for e in errors:
            print(e)
        print("\nOWNER CHECK: FAIL")
        sys.exit(1)
    else:
        print("\nOWNER CHECK: PASS")


if __name__ == "__main__":
    main()
