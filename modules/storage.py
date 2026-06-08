"""SQLite schema, Business upsert/dedup, job state management, CSV/Excel export via pandas."""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from typing import Iterator

import pandas as pd
import yaml

# ─── Config helpers ───────────────────────────────────────────────────────────

def _load_config() -> dict:
    try:
        with open("config.yaml") as f:
            return yaml.safe_load(f) or {}
    except FileNotFoundError:
        return {}


def _db_path() -> str:
    return _load_config().get("export", {}).get("db_path", "data/leads.db")


def _export_dir() -> str:
    return _load_config().get("export", {}).get("output_dir", "exports")


# ─── Connection ───────────────────────────────────────────────────────────────

@contextmanager
def _conn() -> Iterator[sqlite3.Connection]:
    db = _db_path()
    os.makedirs(os.path.dirname(db) or ".", exist_ok=True)
    con = sqlite3.connect(db, check_same_thread=False, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA foreign_keys=ON")
    try:
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


# ─── Schema ───────────────────────────────────────────────────────────────────

def init_db() -> None:
    """Create tables and indexes if they don't exist. Safe to call on every startup."""
    with _conn() as con:
        con.executescript("""
            CREATE TABLE IF NOT EXISTS jobs (
                id           TEXT PRIMARY KEY,
                niche        TEXT NOT NULL,
                city         TEXT NOT NULL,
                cap          INTEGER,
                status       TEXT NOT NULL DEFAULT 'queued',
                created_at   TEXT NOT NULL,
                finished_at  TEXT
            );

            CREATE TABLE IF NOT EXISTS businesses (
                id               INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id           TEXT NOT NULL REFERENCES jobs(id),
                place_id         TEXT,
                name             TEXT,
                category         TEXT,
                address          TEXT,
                phone            TEXT,
                website_url      TEXT,
                website_status   TEXT,
                rating           REAL,
                review_count     INTEGER,
                email_found      TEXT,
                email_confidence TEXT,
                mx_valid         INTEGER,
                linkedin_url     TEXT,
                scraped_at       TEXT
            );

            CREATE TABLE IF NOT EXISTS feedback (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                lead_id    INTEGER NOT NULL REFERENCES businesses(id),
                label      TEXT NOT NULL CHECK(label IN ('good','bad','converted')),
                created_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_biz_job      ON businesses(job_id);
            CREATE INDEX IF NOT EXISTS idx_biz_place    ON businesses(place_id);
            CREATE INDEX IF NOT EXISTS idx_biz_nameaddr ON businesses(name, address);
            CREATE INDEX IF NOT EXISTS idx_feedback_lead ON feedback(lead_id);
        """)

        # Add V2 columns to businesses if they don't exist yet (idempotent)
        for col_sql in (
            "ALTER TABLE businesses ADD COLUMN score              INTEGER",
            "ALTER TABLE businesses ADD COLUMN score_reason       TEXT",
            "ALTER TABLE businesses ADD COLUMN pitch_text         TEXT",
            "ALTER TABLE businesses ADD COLUMN has_website        INTEGER",
            "ALTER TABLE businesses ADD COLUMN latitude           REAL",
            "ALTER TABLE businesses ADD COLUMN longitude          REAL",
            "ALTER TABLE businesses ADD COLUMN maps_url           TEXT",
            # V3 columns — owner discovery + enrichment timestamp
            "ALTER TABLE businesses ADD COLUMN owner_name         TEXT",
            "ALTER TABLE businesses ADD COLUMN owner_linkedin_url TEXT",
            "ALTER TABLE businesses ADD COLUMN enriched_at        TEXT",
            # V4 columns — richer enrichment fields
            "ALTER TABLE businesses ADD COLUMN owner_title        TEXT",
            "ALTER TABLE businesses ADD COLUMN email_all          TEXT",
            "ALTER TABLE businesses ADD COLUMN email_pattern      TEXT",
            "ALTER TABLE businesses ADD COLUMN facebook_url       TEXT",
            "ALTER TABLE businesses ADD COLUMN instagram_url      TEXT",
            "ALTER TABLE businesses ADD COLUMN catch_all          INTEGER",
            # V5 columns — owner source tracking
            "ALTER TABLE businesses ADD COLUMN owner_source       TEXT",
            # V6 columns — email quality flags
            "ALTER TABLE businesses ADD COLUMN email_is_role       INTEGER",
            "ALTER TABLE businesses ADD COLUMN email_is_disposable INTEGER",
            # V7 columns — outreach tier
            "ALTER TABLE businesses ADD COLUMN outreach_tier TEXT",
        ):
            try:
                con.execute(col_sql)
            except Exception:
                pass  # column already present

        # Backfill has_website for rows that already have website_status set
        try:
            con.execute("""
                UPDATE businesses
                SET has_website = CASE WHEN website_status = 'HAS_WEBSITE' THEN 1 ELSE 0 END
                WHERE has_website IS NULL AND website_status IS NOT NULL
            """)
        except Exception:
            pass


# ─── Job management ───────────────────────────────────────────────────────────

def get_scraped_count_last_24h() -> int:
    """Count leads scraped across all jobs in the last 24 hours."""
    from datetime import timedelta
    cutoff = (datetime.utcnow() - timedelta(hours=24)).isoformat()
    with _conn() as con:
        row = con.execute(
            "SELECT COUNT(*) FROM businesses WHERE scraped_at >= ?", (cutoff,)
        ).fetchone()
        return int(row[0]) if row else 0


def create_job(job_id: str, niche: str, city: str, cap: int | None = None) -> None:
    with _conn() as con:
        con.execute(
            "INSERT INTO jobs (id, niche, city, cap, status, created_at) VALUES (?,?,?,?,?,?)",
            (job_id, niche, city, cap, "queued", datetime.utcnow().isoformat()),
        )


def update_job_status(job_id: str, status: str, finished: bool = False) -> None:
    with _conn() as con:
        if finished:
            con.execute(
                "UPDATE jobs SET status=?, finished_at=? WHERE id=?",
                (status, datetime.utcnow().isoformat(), job_id),
            )
        else:
            con.execute("UPDATE jobs SET status=? WHERE id=?", (status, job_id))


def get_job(job_id: str) -> dict | None:
    with _conn() as con:
        row = con.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        return dict(row) if row else None


def get_all_jobs() -> list[dict]:
    with _conn() as con:
        rows = con.execute(
            """SELECT j.*,
                      (SELECT COUNT(*) FROM businesses b WHERE b.job_id=j.id) AS total,
                      (SELECT COUNT(*) FROM businesses b WHERE b.job_id=j.id
                                                          AND b.website_status='NO_WEBSITE') AS no_website_count
               FROM jobs j ORDER BY created_at DESC"""
        ).fetchall()
        return [dict(r) for r in rows]


# ─── Business upsert / dedup ──────────────────────────────────────────────────

def _is_duplicate(con: sqlite3.Connection, data: dict) -> bool:
    """
    True if a matching business already exists anywhere in the database.
    Check priority: place_id → (name + address) → phone.
    Global dedup so the same lead is never shown twice across jobs.
    """
    place_id = (data.get("place_id") or "").strip()
    name     = (data.get("name")     or "").strip().lower()
    address  = (data.get("address")  or "").strip().lower()
    phone    = (data.get("phone")    or "").strip()

    if place_id:
        if con.execute("SELECT 1 FROM businesses WHERE place_id=?", (place_id,)).fetchone():
            return True

    if name and address:
        if con.execute(
            "SELECT 1 FROM businesses WHERE lower(name)=? AND lower(address)=?",
            (name, address),
        ).fetchone():
            return True

    if phone:
        if con.execute(
            "SELECT 1 FROM businesses WHERE phone=? AND length(trim(phone))>0",
            (phone,),
        ).fetchone():
            return True

    return False


def upsert_business(job_id: str, data: dict) -> int | None:
    """
    Insert a business, skipping duplicates.
    Returns the new row id, or None if skipped.
    """
    with _conn() as con:
        if _is_duplicate(con, data):
            return None

        cur = con.execute(
            """INSERT INTO businesses
                   (job_id, place_id, name, category, address, phone,
                    website_url, website_status, rating, review_count,
                    email_found, email_confidence, mx_valid, linkedin_url,
                    latitude, longitude, maps_url, scraped_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                job_id,
                data.get("place_id"),
                data.get("name"),
                data.get("category"),
                data.get("address"),
                data.get("phone"),
                data.get("website_url"),
                data.get("website_status"),
                data.get("rating"),
                data.get("review_count"),
                data.get("email_found"),
                data.get("email_confidence"),
                _bool_to_int(data.get("mx_valid")),
                data.get("linkedin_url"),
                data.get("latitude"),
                data.get("longitude"),
                data.get("maps_url"),
                data.get("scraped_at") or datetime.utcnow().isoformat(),
            ),
        )
        return cur.lastrowid


def update_website_status(business_id: int, status: str) -> None:
    with _conn() as con:
        con.execute(
            "UPDATE businesses SET website_status=?, has_website=? WHERE id=?",
            (status, 1 if status == "HAS_WEBSITE" else 0, business_id),
        )


def update_enrichment(business_id: int, data: dict) -> None:
    """Persist email / MX / LinkedIn / owner / social results written by the enricher."""
    with _conn() as con:
        con.execute(
            """UPDATE businesses
               SET email_found=?, email_confidence=?, email_all=?, email_pattern=?,
                   mx_valid=?, catch_all=?,
                   linkedin_url=?, owner_name=?, owner_title=?, owner_source=?,
                   owner_linkedin_url=?, facebook_url=?, instagram_url=?,
                   email_is_role=?, email_is_disposable=?,
                   enriched_at=?
               WHERE id=?""",
            (
                data.get("email_found"),
                data.get("email_confidence"),
                data.get("email_all"),
                data.get("email_pattern"),
                _bool_to_int(data.get("mx_valid")),
                data.get("catch_all"),
                data.get("linkedin_url"),
                data.get("owner_name"),
                data.get("owner_title"),
                data.get("owner_source"),
                data.get("owner_linkedin_url"),
                data.get("facebook_url"),
                data.get("instagram_url"),
                _bool_to_int(data.get("email_is_role")),
                _bool_to_int(data.get("email_is_disposable")),
                data.get("enriched_at") or datetime.utcnow().isoformat(),
                business_id,
            ),
        )


def _bool_to_int(v) -> int | None:
    if v is True:
        return 1
    if v is False:
        return 0
    return None


# ─── Read helpers ─────────────────────────────────────────────────────────────

def get_business(business_id: int) -> dict | None:
    with _conn() as con:
        row = con.execute(
            "SELECT * FROM businesses WHERE id=?", (business_id,)
        ).fetchone()
        return dict(row) if row else None


def get_businesses(job_id: str, website_filter: str | None = None) -> list[dict]:
    """
    Return all businesses for *job_id*.
    *website_filter*: None/"all" → all; "has_website" → HAS_WEBSITE only; "no_website" → NO_WEBSITE only.
    """
    sql = "SELECT * FROM businesses WHERE job_id=?"
    params: list = [job_id]

    if website_filter == "has_website":
        sql += " AND website_status='HAS_WEBSITE'"
    elif website_filter == "no_website":
        sql += " AND website_status='NO_WEBSITE'"

    sql += " ORDER BY id"

    with _conn() as con:
        return [dict(r) for r in con.execute(sql, params).fetchall()]


# ─── Brain / V2 helpers ──────────────────────────────────────────────────────

def save_score(business_id: int, score: int, reason: str,
               outreach_tier: str | None = None) -> None:
    with _conn() as con:
        if outreach_tier is not None:
            con.execute(
                "UPDATE businesses SET score=?, score_reason=?, outreach_tier=? WHERE id=?",
                (score, reason, outreach_tier, business_id),
            )
        else:
            con.execute(
                "UPDATE businesses SET score=?, score_reason=? WHERE id=?",
                (score, reason, business_id),
            )


def save_pitch(business_id: int, pitch: str) -> None:
    with _conn() as con:
        con.execute(
            "UPDATE businesses SET pitch_text=? WHERE id=?",
            (pitch, business_id),
        )


def save_feedback(lead_id: int, label: str) -> None:
    with _conn() as con:
        con.execute(
            "INSERT INTO feedback (lead_id, label, created_at) VALUES (?,?,?)",
            (lead_id, label, datetime.utcnow().isoformat()),
        )


def get_feedback_for_lead(lead_id: int) -> list[dict]:
    with _conn() as con:
        rows = con.execute(
            "SELECT * FROM feedback WHERE lead_id=? ORDER BY created_at DESC",
            (lead_id,),
        ).fetchall()
        return [dict(r) for r in rows]


def get_recent_feedback(n: int = 20) -> list[dict]:
    """Return last *n* feedback rows joined with business signals for scoring context."""
    with _conn() as con:
        rows = con.execute(
            """SELECT f.id, f.lead_id, f.label, f.created_at,
                      b.name AS business_name,
                      b.website_status, b.review_count, b.rating
               FROM feedback f
               JOIN businesses b ON b.id = f.lead_id
               ORDER BY f.created_at DESC LIMIT ?""",
            (n,),
        ).fetchall()
        return [dict(r) for r in rows]


def get_latest_feedback_labels(lead_ids: list) -> dict:
    """Return {lead_id: latest_label} for the given ids (most recent row wins)."""
    if not lead_ids:
        return {}
    placeholders = ",".join("?" * len(lead_ids))
    with _conn() as con:
        rows = con.execute(
            f"""SELECT lead_id, label FROM feedback
                WHERE id IN (
                    SELECT MAX(id) FROM feedback
                    WHERE lead_id IN ({placeholders})
                    GROUP BY lead_id
                )""",
            lead_ids,
        ).fetchall()
        return {int(r["lead_id"]): r["label"] for r in rows}


def get_aggregate_stats() -> dict:
    with _conn() as con:
        row = con.execute("""
            SELECT
                COUNT(*)                                                  AS total_leads,
                COALESCE(SUM(website_status='NO_WEBSITE'), 0)             AS no_website,
                COALESCE(SUM(enriched_at IS NOT NULL), 0)                 AS enriched,
                ROUND(AVG(CASE WHEN score IS NOT NULL THEN score END), 1) AS avg_score,
                (SELECT COUNT(*) FROM feedback WHERE label='converted')    AS conversions,
                (SELECT COUNT(*) FROM jobs WHERE status='done')            AS jobs_run
            FROM businesses
        """).fetchone()
        data = dict(row) if row else {}
        # Ensure all expected keys are present
        data.setdefault("total_leads", 0)
        data.setdefault("no_website", 0)
        data.setdefault("enriched", 0)
        data.setdefault("avg_score", None)
        data.setdefault("conversions", 0)
        data.setdefault("jobs_run", 0)
        return data


# ─── Export ───────────────────────────────────────────────────────────────────

_EXPORT_COLUMNS = [
    ("name",               "Name"),
    ("category",           "Category"),
    ("phone",              "Phone"),
    ("website_url",        "Website"),
    ("has_website",        "Has Website"),
    ("rating",             "Rating"),
    ("review_count",       "Reviews"),
    ("owner_name",         "Owner Name"),
    ("owner_title",        "Owner Title"),
    ("owner_linkedin_url", "Owner LinkedIn"),
    ("owner_source",       "Owner Source"),
    ("email_found",        "Email"),
    ("email_confidence",   "Email Confidence"),
    ("email_all",          "All Emails Found"),
    ("email_pattern",      "Email Pattern"),
    ("mx_valid",           "MX Valid"),
    ("catch_all",          "Catch-All / Disposable"),
    ("email_is_role",      "Role Address"),
    ("email_is_disposable","Disposable Domain"),
    ("address",            "Address"),
    ("maps_url",           "Maps Link"),
    ("linkedin_url",       "Company LinkedIn URL"),
    ("facebook_url",       "Facebook URL"),
    ("instagram_url",      "Instagram URL"),
    ("place_id",           "Place ID"),
    ("latitude",           "Latitude"),
    ("longitude",          "Longitude"),
    ("search_niche",       "Search Niche"),
    ("search_location",    "Search Location"),
    ("scraped_at",         "Scraped At"),
    ("enriched_at",        "Enriched At"),
    ("outreach_tier",      "Outreach Tier"),
]


def _build_dataframe(job_id: str, no_website_only: bool = False) -> pd.DataFrame:
    filt = "no_website" if no_website_only else None
    businesses = get_businesses(job_id, website_filter=filt)
    if not businesses:
        return pd.DataFrame(columns=[col for _, col in _EXPORT_COLUMNS])

    job = get_job(job_id)
    niche = (job or {}).get("niche", "")
    city  = (job or {}).get("city", "")

    rows = []
    for b in businesses:
        mx  = b.get("mx_valid")
        hw  = b.get("has_website")
        ca  = b.get("catch_all")
        eir = b.get("email_is_role")
        eid = b.get("email_is_disposable")
        rows.append({
            "name":               b.get("name"),
            "category":           b.get("category"),
            "phone":              b.get("phone"),
            "website_url":        b.get("website_url"),
            "has_website":        "Yes" if hw == 1 else ("No" if hw == 0 else ""),
            "rating":             b.get("rating"),
            "review_count":       b.get("review_count"),
            "owner_name":         b.get("owner_name"),
            "owner_title":        b.get("owner_title"),
            "owner_linkedin_url": b.get("owner_linkedin_url"),
            "owner_source":       b.get("owner_source"),
            "email_found":        b.get("email_found"),
            "email_confidence":   b.get("email_confidence"),
            "email_all":          b.get("email_all"),
            "email_pattern":      b.get("email_pattern"),
            "mx_valid":           "Yes" if mx == 1 else ("No" if mx == 0 else ""),
            "catch_all":          "Yes" if ca == 1 else ("No" if ca == 0 else ""),
            "email_is_role":      "Yes" if eir == 1 else ("No" if eir == 0 else ""),
            "email_is_disposable":"Yes" if eid == 1 else ("No" if eid == 0 else ""),
            "address":            b.get("address"),
            "maps_url":           b.get("maps_url"),
            "linkedin_url":       b.get("linkedin_url"),
            "facebook_url":       b.get("facebook_url"),
            "instagram_url":      b.get("instagram_url"),
            "place_id":           b.get("place_id"),
            "latitude":           b.get("latitude"),
            "longitude":          b.get("longitude"),
            "search_niche":       niche,
            "search_location":    city,
            "scraped_at":         b.get("scraped_at"),
            "enriched_at":        b.get("enriched_at"),
            "outreach_tier":      b.get("outreach_tier"),
        })

    df = pd.DataFrame(rows, columns=[k for k, _ in _EXPORT_COLUMNS])
    df = df.rename(columns=dict(_EXPORT_COLUMNS))
    return df


def export_csv(job_id: str, no_website_only: bool = False) -> str:
    """Write a CSV file and return its path. *no_website_only* exports the pitch list."""
    df = _build_dataframe(job_id, no_website_only)
    out_dir = _export_dir()
    os.makedirs(out_dir, exist_ok=True)
    suffix = "_pitch_list" if no_website_only else ""
    ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    path = os.path.join(out_dir, f"leads_{job_id[:8]}_{ts}{suffix}.csv")
    df.to_csv(path, index=False, encoding="utf-8-sig")
    return path


def export_excel(job_id: str, no_website_only: bool = False) -> str:
    """Write an .xlsx file and return its path. *no_website_only* exports the pitch list."""
    df = _build_dataframe(job_id, no_website_only)
    out_dir = _export_dir()
    os.makedirs(out_dir, exist_ok=True)
    suffix = "_pitch_list" if no_website_only else ""
    ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    path = os.path.join(out_dir, f"leads_{job_id[:8]}_{ts}{suffix}.xlsx")

    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Leads")
        ws = writer.sheets["Leads"]
        for col in ws.columns:
            max_len = max((len(str(cell.value or "")) for cell in col), default=8)
            ws.column_dimensions[col[0].column_letter].width = min(max_len + 3, 55)

    return path
