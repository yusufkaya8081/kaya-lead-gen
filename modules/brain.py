"""AI-powered lead scoring and pitch generation with three-mode fallback chain.

Mode priority (locked at import, never changes mid-run):
  API   — USE_API=true + ANTHROPIC_API_KEY set  → claude-haiku-4-5
  LOCAL — Ollama responds at localhost:11434     → local model (default: llama3.2:3b)
  RULE  — everything else                        → deterministic formula, zero deps

LLM calls (API/LOCAL) are never on the hot path. Scoring runs in a background
ThreadPoolExecutor so the SSE stream is never blocked.
"""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Any

import requests
import yaml
from dotenv import load_dotenv

load_dotenv()  # allow standalone `python modules/brain.py` to pick up .env

log = logging.getLogger(__name__)

# ─── Config ───────────────────────────────────────────────────────────────────

def _load_cfg() -> dict:
    try:
        with open("config.yaml") as f:
            return yaml.safe_load(f) or {}
    except Exception:
        return {}


_CFG   = _load_cfg()
_BCFG  = _CFG.get("brain", {})

_OLLAMA_MODEL:   str   = str(_BCFG.get("ollama_model",   "llama3.2:3b"))
_OLLAMA_TIMEOUT: float = float(_BCFG.get("ollama_timeout", 15))

# Rule weights — all tunable in config.yaml under brain.rule_weights
_W = _BCFG.get("rule_weights", {})
_W_NO_WEBSITE     = int(_W.get("no_website",              40))
_W_REVIEW_50PLUS  = int(_W.get("review_count_50plus",     20))
_W_REVIEW_20PLUS  = int(_W.get("review_count_20plus",     15))
_W_RATING         = int(_W.get("rating",                  10))
_W_OWNER_LINKEDIN = int(_W.get("owner_linkedin",          15))
_W_OWNER_TITLE    = int(_W.get("owner_title",              5))
_W_PHONE          = int(_W.get("phone",                   10))
_W_EMAIL_SITE     = int(_W.get("email_found_on_site",     10))
_W_EMAIL_INFERRED = int(_W.get("email_pattern_inferred",   5))
_W_EMAIL_ROLE     = int(_W.get("email_role_guess",          2))
_W_MX_VALID       = int(_W.get("mx_valid",                 3))
_W_SOCIAL         = int(_W.get("social_presence",          5))
_W_LINKEDIN       = int(_W.get("linkedin",                 5))
_W_CHAIN              = int(_W.get("chain_penalty",              -10))
_W_FEW_REVIEWS        = int(_W.get("few_reviews_penalty",        -10))
_W_CATCH_ALL          = int(_W.get("catch_all_penalty",           -5))
_W_OWNER_FROM_WEBSITE = int(_W.get("owner_from_website",          18))
_W_OWNER_GENERIC      = int(_W.get("owner_generic",               12))
_W_DISPOSABLE         = int(_W.get("disposable_email_penalty",    -8))


# ─── Mode detection ───────────────────────────────────────────────────────────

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
log.info(
    "brain: %s",
    {"API": "API mode", "LOCAL": "LOCAL (ollama) mode", "RULE": "RULE mode"}[_MODE],
)


# ─── LLM call helpers ─────────────────────────────────────────────────────────

def _ollama_generate(prompt: str, max_tokens: int = 150) -> str | None:
    """POST to Ollama /api/generate. Returns raw text or None on any failure."""
    try:
        resp = requests.post(
            "http://localhost:11434/api/generate",
            json={
                "model": _OLLAMA_MODEL,
                "prompt": prompt,
                "stream": False,
                "options": {"num_predict": max_tokens},
            },
            timeout=_OLLAMA_TIMEOUT,
        )
        resp.raise_for_status()
        return resp.json().get("response", "").strip() or None
    except Exception as exc:
        log.warning("brain: Ollama call failed (%s), falling back to RULE", exc)
        return None


_anthropic_client = None  # cached; recreated only if key changes


def _api_generate(prompt: str, max_tokens: int = 150) -> str | None:
    """Call Anthropic claude-haiku-4-5. Returns text or None on any failure."""
    global _anthropic_client
    api_key = os.getenv("ANTHROPIC_API_KEY", "")
    if not api_key:
        return None
    try:
        import anthropic  # optional dep — only needed in API mode
        if _anthropic_client is None:
            _anthropic_client = anthropic.Anthropic(api_key=api_key)
        msg = _anthropic_client.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=max_tokens,
            messages=[{"role": "user", "content": prompt}],
        )
        return msg.content[0].text.strip() or None
    except Exception as exc:
        log.warning("brain: API call failed (%s), falling back to RULE", exc)
        return None


def _llm_generate(prompt: str, max_tokens: int = 150) -> str | None:
    """Dispatch to the active LLM backend; returns raw text or None."""
    if _MODE == "LOCAL":
        return _ollama_generate(prompt, max_tokens)
    if _MODE == "API":
        return _api_generate(prompt, max_tokens)
    return None


# ─── JSON extraction ──────────────────────────────────────────────────────────

def _extract_json(text: str) -> dict | None:
    """Parse first JSON object from LLM output. Returns dict or None."""
    m = re.search(r"\{[^{}]*\}", text, re.DOTALL)
    if m:
        try:
            return json.loads(m.group(0))
        except (json.JSONDecodeError, ValueError):
            pass
    return None


# ─── Feedback summary ─────────────────────────────────────────────────────────

def _feedback_summary(feedback_history: list[dict] | None) -> str | None:
    """Build a compact 1-line feedback summary for LLM prompt context."""
    if not feedback_history:
        return None
    converted = [f for f in feedback_history if f.get("label") == "converted"]
    good      = [f for f in feedback_history if f.get("label") == "good"]
    bad       = [f for f in feedback_history if f.get("label") == "bad"]

    parts = []
    if converted:
        nw_c = sum(1 for f in converted if f.get("website_status") == "NO_WEBSITE")
        parts.append(f"{len(converted)} converted ({nw_c} were no-website)")
    if good:
        parts.append(f"{len(good)} good")
    if bad:
        parts.append(f"{len(bad)} bad")

    if not parts:
        return None

    summary = "Recent feedback: " + ", ".join(parts) + "."
    recent_wins = [f.get("business_name", "?") for f in converted[-3:] if f.get("business_name")]
    if recent_wins:
        summary += f" Recent wins: {', '.join(recent_wins)}."
    return summary


# ─── Prompt builders ──────────────────────────────────────────────────────────

def _score_prompt(business: dict, feedback_history: list[dict] | None) -> str:
    name        = business.get("name")     or "Unknown"
    ws          = business.get("website_status") or "unknown"
    hw          = business.get("has_website")
    no_web      = ws == "NO_WEBSITE" or hw == 0
    phone       = "yes" if business.get("phone") else "no"
    reviews     = int(business.get("review_count") or 0)
    rating      = float(business.get("rating") or 0)
    email_c     = business.get("email_confidence") or "none"
    owner_name  = business.get("owner_name") or ""
    owner_title = business.get("owner_title") or ""
    owner_li    = business.get("owner_linkedin_url")
    facebook    = "yes" if business.get("facebook_url") else "no"
    instagram   = "yes" if business.get("instagram_url") else "no"
    mx_valid    = business.get("mx_valid")
    catch_all   = business.get("catch_all")
    category    = business.get("category") or "unknown"

    # Owner signal
    if owner_name and owner_title:
        owner_str = f"{owner_name}, {owner_title}"
    elif owner_name:
        owner_str = owner_name
    elif owner_li:
        owner_str = "found on LinkedIn"
    else:
        owner_str = "not found"

    # Email reachability
    email_label = {
        "found_on_site":    "on-site (high confidence)",
        "pattern_inferred": "pattern-guessed (medium)",
        "role_guess":       "role-guess (low)",
    }.get(email_c, "none")
    if catch_all == 1:
        email_label += ", catch-all domain"
    if mx_valid == 1:
        email_label += ", MX verified"

    lines = [
        "You score sales prospects for Kaya Digital, a web design + AI automation agency for local SMBs.",
        "Score this business 0-100 on FIT: how likely are they to need and pay for a website + automation package?",
        "",
        f"Name: {name}  |  Category: {category}",
        f"No website: {'YES — prime prospect' if no_web else 'has a website'}",
        f"Reviews: {reviews}  |  Rating: {rating:.1f}  |  Phone: {phone}",
        f"Email: {email_label}",
        f"Owner: {owner_str}",
        f"Social: Facebook={facebook}, Instagram={instagram}",
        "",
        "Key signals: no-website=+40 (biggest), 50+reviews=+20, 20+reviews=+15, rating≥4=+10, "
        "owner found=+15, on-site email=+10, phone=+10. "
        "Social without website = very strong fit. Chain/franchise = lower score.",
    ]

    fb = _feedback_summary(feedback_history)
    if fb:
        lines.append(fb)

    lines.append("")
    lines.append('Reply with JSON only, no extra text: {"score": <integer 0-100>, "reason": "<one concise sentence>"}')
    return "\n".join(lines)


def _pitch_prompt(business: dict) -> str:
    name        = business.get("name") or "your business"
    ws          = business.get("website_status") or ""
    addr        = business.get("address") or ""
    city        = addr.rsplit(",", 1)[-1].strip() if "," in addr else addr
    owner_name  = business.get("owner_name") or ""
    first_name  = owner_name.split()[0] if owner_name else ""
    no_web      = ws == "NO_WEBSITE" or business.get("has_website") == 0
    has_social  = bool(business.get("facebook_url") or business.get("instagram_url"))

    greeting = f"Hi {first_name}" if first_name else "Hi"

    situation = []
    if no_web and has_social:
        situation.append("active on social media but has no website — customers searching online can't find them")
    elif no_web:
        situation.append("has no website — missing online customers")
    else:
        situation.append("has a website but likely has manual, repetitive tasks we can automate")

    return (
        f"Write a warm cold-outreach opener (2-3 sentences, NO bullet points, NO subject line) "
        f"for Kaya Digital (web design + AI automation for local SMBs). "
        f"Target: {name} in {city or 'their area'}. Situation: {', '.join(situation)}. "
        f"Open with '{greeting},' — use first name if provided. "
        f"Conversational, human tone. Focus on what's in it for them. "
        f"End with a low-friction question, not a hard sell."
    )


# ─── Rule-based fallbacks ─────────────────────────────────────────────────────

def _rule_score(business: dict, feedback_history: list[dict] | None = None,
                all_names: list[str] | None = None) -> dict:
    score   = 50
    reasons: list[str] = []

    # +40 no website — core buy signal
    if business.get("website_status") == "NO_WEBSITE" or business.get("has_website") == 0:
        score += _W_NO_WEBSITE
        reasons.append("no website")

    # Review count thresholds
    reviews = int(business.get("review_count") or 0)
    if reviews >= 50:
        score += _W_REVIEW_50PLUS
        reasons.append(f"established ({reviews} reviews)")
    elif reviews >= 20:
        score += _W_REVIEW_20PLUS
        reasons.append(f"active ({reviews} reviews)")
    elif reviews < 3:
        score += _W_FEW_REVIEWS
        reasons.append("few reviews")

    # Rating
    rating = float(business.get("rating") or 0)
    if rating >= 4.0:
        score += _W_RATING
        reasons.append(f"good rating ({rating})")

    # Provenance-weighted owner score
    if business.get("owner_source") == "website":
        score += _W_OWNER_FROM_WEBSITE
        reasons.append("owner confirmed on site")
        if business.get("owner_title"):
            score += _W_OWNER_TITLE
            reasons.append("title known")
    elif business.get("owner_name") or business.get("owner_linkedin_url"):
        score += _W_OWNER_GENERIC
        reasons.append("owner found")
        if business.get("owner_title"):
            score += _W_OWNER_TITLE
            reasons.append("title known")

    if business.get("phone"):
        score += _W_PHONE
        reasons.append("phone available")

    # Email confidence ladder: found_on_site > pattern_inferred > role_guess
    email_c = business.get("email_confidence") or ""
    if email_c == "found_on_site":
        score += _W_EMAIL_SITE
        reasons.append("email on site")
    elif email_c == "pattern_inferred":
        score += _W_EMAIL_INFERRED
        reasons.append("email inferred")
    elif email_c == "role_guess":
        score += _W_EMAIL_ROLE
        reasons.append("email role-guess")

    # MX valid — domain has real mail infrastructure
    if business.get("mx_valid") == 1:
        score += _W_MX_VALID
        reasons.append("MX valid")

    # Catch-all penalty — email deliverability uncertain
    if business.get("catch_all") == 1:
        score += _W_CATCH_ALL
        reasons.append("catch-all domain")

    # Disposable email penalty
    if business.get("email_is_disposable") == 1:
        score += _W_DISPOSABLE
        reasons.append("disposable email")

    # Social presence without website = very strong fit signal
    has_social = bool(business.get("facebook_url") or business.get("instagram_url"))
    if has_social:
        score += _W_SOCIAL
        reasons.append("social presence")

    if business.get("linkedin_url"):
        score += _W_LINKEDIN
        reasons.append("company LinkedIn found")

    # Chain detection: name appears 5+ times = likely franchise
    if all_names:
        biz_name = (business.get("name") or "").strip().lower()
        if biz_name and all_names.count(biz_name) >= 5:
            score += _W_CHAIN
            reasons.append("likely chain/franchise")

    # Feedback-driven adjustments
    if feedback_history:
        converted = [f for f in feedback_history if f.get("label") == "converted"]
        bad       = [f for f in feedback_history if f.get("label") == "bad"]
        is_no_web = business.get("website_status") == "NO_WEBSITE" or business.get("has_website") == 0

        if converted:
            # No-website leads repeatedly convert → lean into that signal
            nw_converted = sum(1 for f in converted if f.get("website_status") == "NO_WEBSITE")
            if is_no_web and nw_converted >= 3:
                boost = min(15, nw_converted * 3)
                score += boost
                reasons.append(f"pattern: {nw_converted} no-website leads converted")

            # High-review leads repeatedly convert → modest boost
            high_rev_converted = sum(
                1 for f in converted if int(f.get("review_count") or 0) >= 20
            )
            if high_rev_converted >= 3 and reviews >= 20:
                score += min(8, high_rev_converted * 2)
                reasons.append("pattern: established leads convert")

        # If most bad leads were no-website, soften the signal slightly
        if bad and len(bad) >= 3:
            bad_nw = sum(1 for f in bad if f.get("website_status") == "NO_WEBSITE")
            if bad_nw >= 3 and is_no_web:
                score -= 5
                reasons.append("note: recent no-website leads marked bad")

    score = max(0, min(100, score))
    reason_str = ", ".join(reasons) if reasons else "baseline"
    return {"score": score, "reason": reason_str.capitalize() + "."}


def _rule_pitch(business: dict) -> str:
    name       = business.get("name")       or "your business"
    owner_name = business.get("owner_name") or ""
    addr       = business.get("address")    or ""
    city       = addr.rsplit(",", 1)[-1].strip() if "," in addr else ""
    first_name = owner_name.split()[0] if owner_name else ""
    greeting   = f"Hi {first_name}," if first_name else "Hi,"
    no_web     = business.get("website_status") == "NO_WEBSITE" or business.get("has_website") == 0
    has_social = bool(business.get("facebook_url") or business.get("instagram_url"))
    city_str   = city or "your area"

    if no_web and has_social:
        return (
            f"{greeting} I came across {name} on social and noticed you don't have a website yet — "
            f"a lot of customers in {city_str} are searching online and might not be finding you. "
            f"We build clean, fast sites for local businesses and can have you live in under two weeks — "
            f"want me to put together a quick mockup?"
        )
    if no_web:
        return (
            f"{greeting} I noticed {name} doesn't have a website yet — "
            f"we build clean, affordable sites for {city_str} businesses "
            f"and can have you live within two weeks. "
            f"Want me to send over a quick mockup?"
        )
    return (
        f"{greeting} I came across {name} and thought there might be a fit — "
        f"we help {city_str} businesses automate repetitive tasks like follow-ups, "
        f"scheduling, and intake so the team can focus on real work. "
        f"Worth a quick 15-minute call to see if it makes sense?"
    )


# ─── Outreach tier ───────────────────────────────────────────────────────────

def outreach_tier(business: dict) -> str:
    """Deterministic readiness tier: 'ready' | 'warm' | 'cold'."""
    has_email  = bool(business.get("email_found")) and business.get("email_is_disposable") != 1
    has_phone  = bool(business.get("phone"))
    has_person = bool(business.get("owner_name"))
    if has_email and (has_person or has_phone):
        return "ready"
    if has_phone or has_email:
        return "warm"
    return "cold"


# ─── Public API ───────────────────────────────────────────────────────────────

def score_lead(business: dict, feedback_history: list[dict] | None = None,
               all_names: list[str] | None = None) -> dict:
    """
    Score a lead 0–100. Returns {"score": int, "reason": str}.

    Uses the active mode (API/LOCAL/RULE). Falls back to RULE on any LLM failure
    so this function never raises.  Pass *all_names* (lowercased) to enable
    chain detection (name appearing 5+ times = franchise penalty).
    """
    if _MODE == "RULE":
        return _rule_score(business, feedback_history, all_names)

    raw = _llm_generate(_score_prompt(business, feedback_history), max_tokens=150)
    if raw:
        parsed = _extract_json(raw)
        if parsed and "score" in parsed:
            try:
                return {
                    "score":  max(0, min(100, int(parsed["score"]))),
                    "reason": str(parsed.get("reason", "LLM scored")),
                }
            except (ValueError, TypeError):
                pass
        log.debug("brain: malformed JSON from LLM, using RULE fallback")

    return _rule_score(business, feedback_history, all_names)


def pitch_angle(business: dict) -> str:
    """
    Return a 2–3 sentence personalised pitch. Falls back to template on any failure.
    """
    if _MODE == "RULE":
        return _rule_pitch(business)

    raw = _llm_generate(_pitch_prompt(business), max_tokens=150)
    if raw and len(raw) > 20:
        return raw

    return _rule_pitch(business)


# ─── Feedback ────────────────────────────────────────────────────────────────

def record_feedback(lead_id: int, label: str) -> None:
    """Save feedback label ('good' | 'bad' | 'converted') for a lead."""
    from modules import storage
    storage.save_feedback(lead_id, label)


def get_feedback_history(n: int = 20) -> list[dict]:
    """Return last *n* feedback rows with business signals for scoring context."""
    from modules import storage
    return storage.get_recent_feedback(n)


# ─── Standalone test ─────────────────────────────────────────────────────────

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s — %(message)s")

    _mode_labels = {"API": "API mode", "LOCAL": "LOCAL (ollama) mode", "RULE": "RULE mode"}
    print(f"\nActive mode: {_MODE} ({_mode_labels[_MODE]})\n")

    SAMPLES = [
        {
            "name": "Downtown Auto Repair",
            "address": "3 Park Ave, Chicago",
            "phone": "555-0300",
            "website_status": "NO_WEBSITE",
            "has_website": 0,
            "rating": 4.5,
            "review_count": 22,
            "email_confidence": "found_on_site",
            "linkedin_url": None,
            "owner_name": "Mike Torres",
            "owner_title": "Owner",
            "owner_linkedin_url": "https://linkedin.com/in/mike-torres",
            "facebook_url": "https://facebook.com/downtownautochi",
            "instagram_url": None,
            "mx_valid": 1,
            "catch_all": 0,
            "category": "Auto Repair",
        },
        {
            "name": "Sunshine Bakery",
            "address": "12 High St, London",
            "phone": None,
            "website_status": "HAS_WEBSITE",
            "has_website": 1,
            "rating": 3.8,
            "review_count": 5,
            "email_confidence": "found_on_site",
            "linkedin_url": "https://linkedin.com/company/sunshine-bakery",
            "owner_name": None,
            "owner_title": None,
            "owner_linkedin_url": None,
            "facebook_url": None,
            "instagram_url": None,
            "mx_valid": 1,
            "catch_all": 0,
            "category": "Bakery",
        },
        {
            "name": "Blue Sky Plumbing",
            "address": "99 Elm St, Austin",
            "phone": "555-0111",
            "website_status": "NO_WEBSITE",
            "has_website": 0,
            "rating": 0,
            "review_count": 1,
            "email_confidence": None,
            "linkedin_url": None,
            "owner_name": None,
            "owner_title": None,
            "owner_linkedin_url": None,
            "facebook_url": "https://facebook.com/blueskyplumbing",
            "instagram_url": "https://instagram.com/blueskyplumbing",
            "mx_valid": 0,
            "catch_all": 0,
            "category": "Plumbing",
        },
        {
            "name": "Elite Fitness",
            "address": "200 Main St, Seattle",
            "phone": "555-0200",
            "website_status": "NO_WEBSITE",
            "has_website": 0,
            "rating": 4.8,
            "review_count": 87,
            "email_confidence": "pattern_inferred",
            "linkedin_url": None,
            "owner_name": "Sarah Chen",
            "owner_title": None,
            "owner_linkedin_url": None,
            "facebook_url": None,
            "instagram_url": "https://instagram.com/elitefitness",
            "mx_valid": 1,
            "catch_all": 1,
            "category": "Fitness",
        },
    ]

    sep = "-" * 60

    print(f"{sep}")
    print("TEST 1 — Normal scoring in active mode")
    print(f"{sep}")
    for biz in SAMPLES:
        result = score_lead(biz)
        pitch  = pitch_angle(biz)
        print(f"Business : {biz['name']}")
        print(f"  Score  : {result['score']}/100")
        print(f"  Reason : {result['reason']}")
        print(f"  Pitch  : {pitch}")
        print()

    print(f"{sep}")
    print("TEST 2 — RULE fallback (direct call, simulating Ollama/API down)")
    print(f"{sep}")
    for biz in SAMPLES:
        result = _rule_score(biz)
        pitch  = _rule_pitch(biz)
        print(f"Business : {biz['name']}")
        print(f"  Score  : {result['score']}/100  (RULE)")
        print(f"  Reason : {result['reason']}")
        print(f"  Pitch  : {pitch}")
        print()

    print(f"{sep}")
    print("TEST 3 — RULE determinism (run twice, must be identical)")
    print(f"{sep}")
    r1 = [(_rule_score(b)["score"], _rule_score(b)["reason"]) for b in SAMPLES]
    r2 = [(_rule_score(b)["score"], _rule_score(b)["reason"]) for b in SAMPLES]
    assert r1 == r2, f"RULE output differs between runs: {r1} vs {r2}"
    scores_r1 = [s for s, _ in r1]
    scores_r2 = [s for s, _ in r2]
    print(f"  Run 1 scores: {scores_r1}")
    print(f"  Run 2 scores: {scores_r2}")
    print(f"  PASS — identical\n")

    print(f"{sep}")
    print("TEST 4 — New signals visibly change RULE scores")
    print(f"{sep}")
    # Use a base that has NO website bonus/review bonus/rating bonus so there's headroom
    # to see all new signals clearly (base starts at 50, phone adds 10 = 60 ceiling before extras)
    base = {
        "name": "Test Biz", "address": "1 St, Dallas",
        "website_status": "HAS_WEBSITE", "has_website": 1,
        "review_count": 10, "rating": 3.5,
        "phone": "555-0000",
    }

    variants = [
        ("base (phone only)",                base),
        ("+ owner_name + owner_title",       dict(base, owner_name="Jane Doe", owner_title="CEO")),
        ("+ owner_linkedin_url only",        dict(base, owner_linkedin_url="https://li.com/jane")),
        ("+ email found_on_site",            dict(base, email_confidence="found_on_site")),
        ("+ email pattern_inferred",         dict(base, email_confidence="pattern_inferred")),
        ("+ email role_guess",               dict(base, email_confidence="role_guess")),
        ("+ facebook_url",                   dict(base, facebook_url="https://fb.com/test")),
        ("+ mx_valid=1",                     dict(base, mx_valid=1)),
        ("+ email site + catch_all",         dict(base, email_confidence="found_on_site", catch_all=1)),
    ]

    scores_seen = []
    for label, b in variants:
        r = _rule_score(b)
        scores_seen.append(r["score"])
        print(f"  {label:40s} -> {r['score']:3d}  ({r['reason']})")

    # Verify signals actually differentiate
    assert scores_seen[1] > scores_seen[0], "owner+title should score higher than base"
    assert scores_seen[3] > scores_seen[4] > scores_seen[5], \
        "email confidence ladder: on_site > inferred > role_guess"
    assert scores_seen[8] < scores_seen[3], "catch-all should penalize vs clean on-site email"
    print(f"  Signal differentiation checks: PASS\n")

    print(f"{sep}")
    print("TEST 5 — Exception safety: empty and malformed inputs never raise")
    print(f"{sep}")
    all_ok = True
    for bad_input, label in [({}, "empty dict"), ({"name": None}, "name=None"), ({"has_website": "oops"}, "bad type")]:
        try:
            s = score_lead(bad_input)
            p = pitch_angle(bad_input)
            assert isinstance(s, dict) and "score" in s
            assert isinstance(p, str) and len(p) > 0
            print(f"  {label:30s} -> score={s['score']}, pitch len={len(p)}  PASS")
        except Exception as exc:
            print(f"  {label:30s} -> RAISED {exc}  FAIL")
            all_ok = False
    if all_ok:
        print()

    print(f"Done.")
