"""Contact enrichment: site emails with pattern detection, honest confidence,
   owner/social discovery, MX validation. No SMTP probing — see note in _check_mx."""

from __future__ import annotations

import json
import os
import queue
import random
import re
import threading
import time
from datetime import datetime
from typing import Generator
from urllib.parse import quote, urlparse

import dns.resolver
import logging
import requests
from bs4 import BeautifulSoup

_logger = logging.getLogger(__name__)


# ─── Constants ─────────────────────────────────────────────────────────────────

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

_REQUEST_TIMEOUT = 10

_EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}")

_PHONE_RE = re.compile(
    r"(?:\+?1[\s\-.]?)?"
    r"(?:\(?\d{3}\)?[\s\-.]?)"
    r"\d{3}[\s\-.]?\d{4}",
)

_LINKEDIN_CO_RE = re.compile(
    r"https?://(?:www\.)?linkedin\.com/company/[a-zA-Z0-9\-_%]{2,}",
    re.IGNORECASE,
)

_LINKEDIN_IN_RE = re.compile(
    r"https?://(?:www\.)?linkedin\.com/in/[a-zA-Z0-9\-_%]{2,}",
    re.IGNORECASE,
)

# Facebook page URL — exclude utility/system paths
_FACEBOOK_RE = re.compile(
    r"https?://(?:www\.)?facebook\.com/"
    r"(?!sharer|share\.php|dialog|login|pages/create|events/|help/|groups/create|watch|marketplace)"
    r"([a-zA-Z0-9.\-_]{2,})",
    re.IGNORECASE,
)

_INSTAGRAM_RE = re.compile(
    r"https?://(?:www\.)?instagram\.com/([a-zA-Z0-9._]{2,})/?",
    re.IGNORECASE,
)

_EMAIL_FALSE_POS_EXTS = frozenset(
    [".png", ".jpg", ".jpeg", ".gif", ".svg", ".css", ".js", ".webp"]
)

_YP_COUNTRY_RE = re.compile(r"\b(ca|canada)\b", re.IGNORECASE)

# Owner/decision-maker title keywords for About/Team page parsing
_OWNER_TITLE_RE = re.compile(
    r"\b(owner|co[\s\-]?owner|founder|co[\s\-]?founder|president|principal|"
    r"ceo|chief\s+executive|managing\s+director|managing\s+partner|"
    r"director|proprietor|operator)\b",
    re.IGNORECASE,
)

# Role-based local-parts to skip during email pattern detection
_ROLE_LOCALS = frozenset([
    "info", "hello", "contact", "support", "admin", "sales", "marketing",
    "noreply", "no-reply", "office", "mail", "webmaster", "team", "help",
    "service", "billing", "accounts", "enquiries", "enquiry", "general",
    "reception", "bookings", "reservations", "hr", "jobs", "careers",
    "feedback", "media", "press", "legal", "privacy", "security",
])

# Known disposable/spam-trap email domains
_DISPOSABLE_DOMAINS = frozenset([
    "mailinator.com", "guerrillamail.com", "10minutemail.com", "tempmail.com",
    "trashmail.com", "yopmail.com", "getnada.com", "throwawaymail.com",
    "maildrop.cc", "sharklasers.com", "dispostable.com", "fakeinbox.com",
    "mailnesia.com", "tempr.email", "mohmal.com", "emailondeck.com",
    "spam4.me", "mintemail.com", "mytemp.email", "temp-mail.org",
])

# Role-based local-parts for quality flagging
_ROLE_LOCALPARTS = frozenset([
    "info", "sales", "contact", "admin", "support", "hello", "office",
    "enquiries", "inquiries", "help", "team", "mail", "booking",
    "reception", "accounts",
])


def _is_disposable(email: str) -> bool:
    """True if the email's domain is a known disposable/throwaway provider."""
    at = email.find("@")
    if at < 0:
        return False
    return email[at + 1:].lower() in _DISPOSABLE_DOMAINS


def _is_role_address(email: str) -> bool:
    """True if the email's local-part is a role-based address (not a person)."""
    at = email.find("@")
    if at < 0:
        return False
    return email[:at].lower() in _ROLE_LOCALPARTS


# ─── Delay ─────────────────────────────────────────────────────────────────────

def _delay(min_s: float = 0.8, max_s: float = 2.0) -> None:
    time.sleep(random.uniform(min_s, max_s))


# ─── HTTP helpers ──────────────────────────────────────────────────────────────

def _fetch(url: str, timeout: int = _REQUEST_TIMEOUT) -> BeautifulSoup | None:
    """GET a URL and return parsed HTML, or None on any failure."""
    try:
        resp = requests.get(url, headers=_HEADERS, timeout=timeout, allow_redirects=True)
        if resp.ok:
            return BeautifulSoup(resp.text, "html.parser")
    except Exception:
        pass
    return None


def _fetch_raw(url: str, timeout: int = _REQUEST_TIMEOUT) -> requests.Response | None:
    try:
        resp = requests.get(url, headers=_HEADERS, timeout=timeout, allow_redirects=True)
        return resp if resp.ok else None
    except Exception:
        return None


# ─── Page content extraction helpers ──────────────────────────────────────────

def _emails_from_soup(soup: BeautifulSoup) -> list[str]:
    found: set[str] = set()
    for a in soup.find_all("a", href=True):
        href: str = a["href"]
        if href.startswith("mailto:"):
            addr = href[7:].split("?")[0].strip().lower()
            if _EMAIL_RE.match(addr):
                found.add(_normalize_email(addr))
    for match in _EMAIL_RE.finditer(soup.get_text(separator=" ")):
        addr = match.group(0).lower()
        if not any(addr.endswith(ext) for ext in _EMAIL_FALSE_POS_EXTS):
            found.add(_normalize_email(addr))
    return sorted(found)


def _phones_from_soup(soup: BeautifulSoup) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for a in soup.find_all("a", href=True):
        href: str = a["href"]
        if href.startswith("tel:"):
            raw = href[4:].strip()
            digits = re.sub(r"\D", "", raw)
            if 10 <= len(digits) <= 15 and digits not in seen:
                seen.add(digits)
                found.append(raw)
    for match in _PHONE_RE.finditer(soup.get_text(separator=" ")):
        raw = match.group(0).strip()
        digits = re.sub(r"\D", "", raw)
        if 10 <= len(digits) <= 15 and digits not in seen:
            seen.add(digits)
            found.append(raw)
    return found


def _extract_social_links(soup: BeautifulSoup) -> dict:
    """Extract Facebook/Instagram page URLs from site (typically header/footer)."""
    fb_url: str | None = None
    ig_url: str | None = None
    for a in soup.find_all("a", href=True):
        href = a.get("href", "")
        if not fb_url and _FACEBOOK_RE.match(href):
            fb_url = href.rstrip("/")
        if not ig_url and _INSTAGRAM_RE.match(href):
            ig_url = href.rstrip("/")
        if fb_url and ig_url:
            break
    return {"facebook_url": fb_url, "instagram_url": ig_url}


# ─── Owner extraction from About/Team pages ───────────────────────────────────

def _looks_like_person_name(text: str) -> bool:
    """True if text looks like a human name: 2–4 title-cased words."""
    if not text:
        return False
    words = text.split()
    if not (1 < len(words) <= 4):
        return False
    return all(re.match(r"[A-Z][a-zA-Z''\-]{0,25}$", w) for w in words)


def _name_from_titled_line(line: str) -> str | None:
    """Extract a person name from a line that also contains a title keyword.
    e.g. 'John Smith - Owner' → 'John Smith', 'Owner: Jane Doe' → 'Jane Doe'
    """
    cleaned = _OWNER_TITLE_RE.sub("", line).strip()
    cleaned = re.sub(r"^[-–—|:,&\s]+|[-–—|:,&\s]+$", "", cleaned).strip()
    cleaned = re.sub(r"\b(at|and|of|the|&)\b", " ", cleaned, flags=re.IGNORECASE).strip()
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned if _looks_like_person_name(cleaned) else None


def _extract_owner_from_soup(soup: BeautifulSoup) -> tuple[str | None, str | None]:
    """Return (owner_name, owner_title) from an About/Team page, or (None, None)."""
    # 1. Schema.org Person structured data
    for tag in soup.find_all(attrs={"itemtype": re.compile(r"schema\.org/Person", re.I)}):
        name_el = tag.find(attrs={"itemprop": "name"})
        title_el = tag.find(attrs={"itemprop": "jobTitle"})
        if name_el:
            name = name_el.get_text(strip=True)
            title_text = title_el.get_text(strip=True) if title_el else ""
            if _looks_like_person_name(name) and _OWNER_TITLE_RE.search(title_text):
                return name, title_text

    # 2. Scan text lines: find title keywords, look for a nearby person name
    text = soup.get_text(separator="\n")
    lines = [l.strip() for l in text.split("\n") if l.strip() and len(l.strip()) < 120]

    for i, line in enumerate(lines):
        m = _OWNER_TITLE_RE.search(line)
        if not m:
            continue
        title_found = m.group(0).title()

        # Check lines within ±3 positions for a person name
        for j in range(max(0, i - 3), min(len(lines), i + 4)):
            if j == i:
                continue
            if _looks_like_person_name(lines[j]):
                return lines[j], title_found

        # Name and title on the same line: "John Smith - Owner"
        name_candidate = _name_from_titled_line(line)
        if name_candidate:
            return name_candidate, title_found

    return None, None


# ─── Email pattern detection ───────────────────────────────────────────────────

def _infer_email_pattern(found_emails: list[str], known_names: list[str]) -> str | None:
    """Match email local-parts against known person names to detect naming convention."""
    for email in found_emails:
        at_pos = email.find("@")
        if at_pos < 0:
            continue
        local = email[:at_pos].lower()
        if local in _ROLE_LOCALS:
            continue
        for name in known_names:
            parts = name.strip().split()
            if len(parts) < 2:
                continue
            first = re.sub(r"[^a-z]", "", parts[0].lower())
            last = re.sub(r"[^a-z]", "", parts[-1].lower())
            if len(first) < 2 or len(last) < 2:
                continue
            if local == f"{first}.{last}":
                return "first.last"
            if local == f"{first}{last}":
                return "firstlast"
            if local == f"{first[0]}{last}":
                return "flast"
            if local == first:
                return "first"
            if local == last:
                return "last"
            if local == f"{first[0]}.{last}":
                return "finit.last"
            if local == f"{first}.{last[0]}":
                return "first.linit"
    return None


def _apply_email_pattern(pattern: str, owner_name: str, domain: str) -> str | None:
    """Construct an email address from a detected pattern, owner name, and domain."""
    parts = owner_name.strip().split()
    if len(parts) < 2:
        return None
    first = re.sub(r"[^a-z]", "", parts[0].lower())
    last = re.sub(r"[^a-z]", "", parts[-1].lower())
    if not first or not last:
        return None
    constructors = {
        "first.last":  f"{first}.{last}@{domain}",
        "firstlast":   f"{first}{last}@{domain}",
        "flast":       f"{first[0]}{last}@{domain}",
        "first":       f"{first}@{domain}",
        "last":        f"{last}@{domain}",
        "finit.last":  f"{first[0]}.{last}@{domain}",
        "first.linit": f"{first}.{last[0]}@{domain}",
    }
    return constructors.get(pattern)


# ─── Full site scrape (emails + owner + social + phone in one pass) ───────────

def _scrape_site_full(website_url: str) -> dict:
    """
    Scrape homepage + /contact + /contact-us + /about + /team (max 5 pages).
    Returns emails, owner_name, owner_title, facebook_url, instagram_url, phone.
    """
    parsed = urlparse(website_url)
    base = f"{parsed.scheme}://{parsed.netloc}"

    # (url, attempt_owner_extraction)
    pages: list[tuple[str, bool]] = [
        (website_url, False),
        (f"{base}/contact", False),
        (f"{base}/contact-us", False),
        (f"{base}/about", True),
        (f"{base}/team", True),
    ]

    all_emails: set[str] = set()
    owner_name: str | None = None
    owner_title: str | None = None
    facebook_url: str | None = None
    instagram_url: str | None = None
    phone: str | None = None

    for url, try_owner in pages:
        soup = _fetch(url)
        if not soup:
            _delay(0.2, 0.4)
            continue

        all_emails.update(_emails_from_soup(soup))

        if not facebook_url or not instagram_url:
            soc = _extract_social_links(soup)
            facebook_url = facebook_url or soc.get("facebook_url")
            instagram_url = instagram_url or soc.get("instagram_url")

        if not phone:
            phones = _phones_from_soup(soup)
            if phones:
                phone = phones[0]

        if try_owner and not owner_name:
            n, t = _extract_owner_from_soup(soup)
            if n:
                owner_name, owner_title = n, t

        _delay(0.3, 0.7)

        if all_emails and owner_name and facebook_url and instagram_url and phone:
            break

    return {
        "emails": sorted(all_emails),
        "owner_name": owner_name,
        "owner_title": owner_title,
        "facebook_url": facebook_url,
        "instagram_url": instagram_url,
        "phone": phone,
    }


# ─── Domain helpers ────────────────────────────────────────────────────────────

def _root_domain(url: str) -> str | None:
    """Strip scheme, www., path/query; return lowercase registrable domain. None if invalid."""
    try:
        host = urlparse(url).hostname or None
        if not host:
            return None
        host = re.sub(r"^www\.", "", host.lower())
        return host if "." in host else None
    except Exception:
        return None


# Keep alias so any external callers aren't broken
_domain_from_url = _root_domain


def _normalize_email(addr: str) -> str:
    """Strip www. from the domain part of an email (e.g. info@www.foo.ca → info@foo.ca)."""
    at = addr.find("@")
    if at < 0:
        return addr
    return addr[:at + 1] + re.sub(r"^www\.", "", addr[at + 1:])


# ─── MX validation ─────────────────────────────────────────────────────────────

def _check_mx(domain: str) -> bool:
    # Confirms the domain CAN receive mail — NOT that any specific mailbox exists.
    # SMTP probing is intentionally omitted: ~30% of domains are catch-all and
    # major providers (Gmail/Outlook) return affirmative RCPT responses to defeat
    # harvesting, making probes unreliable and risking residential IP reputation.
    try:
        answers = dns.resolver.resolve(domain, "MX", lifetime=5)
        return bool(answers)
    except Exception:
        return False


# ─── Yellow Pages fallback ─────────────────────────────────────────────────────

def _yellow_pages_lookup(name: str, city: str) -> dict:
    """Search Yellow Pages for a business by name + city. Returns phone, website."""
    result: dict = {"phone": None, "website": None}
    tld = "ca" if _YP_COUNTRY_RE.search(city or "") else "com"
    url = f"https://www.yellowpages.{tld}/search?what={quote(name)}&where={quote(city)}"
    try:
        soup = _fetch(url, timeout=12)
        if not soup:
            return result
        listing = soup.select_one(".result, .v-card, [class*='listing']") or soup
        for sel in ["[class*='phone']", ".phones", "[itemprop='telephone']", "a[href^='tel:']"]:
            el = listing.select_one(sel)
            if el:
                phone_text = el.get_text(strip=True) or el.get("href", "").replace("tel:", "")
                if phone_text:
                    result["phone"] = phone_text
                    break
        for a in listing.select("a[href^='http']"):
            href = a.get("href", "")
            if "yellowpages" not in href:
                result["website"] = href
                break
    except Exception:
        pass
    return result


# ─── DuckDuckGo Lite searches ──────────────────────────────────────────────────

def _parse_linkedin_from_html(html: str, pattern: re.Pattern) -> str | None:
    soup = BeautifulSoup(html, "html.parser")
    for a in soup.find_all("a", href=True):
        m = pattern.search(a["href"])
        if m:
            return m.group(0).rstrip("/")
    m = pattern.search(html)
    return m.group(0).rstrip("/") if m else None


def _find_linkedin_url(company_name: str) -> str | None:
    """DuckDuckGo Lite search for company LinkedIn page."""
    search_url = f"https://lite.duckduckgo.com/lite/?q={quote(company_name + ' linkedin')}"
    for attempt in range(2):
        try:
            resp = _fetch_raw(search_url)
            if not resp:
                if attempt == 0:
                    _delay(1.5, 3.0)
                    continue
                return None
            return _parse_linkedin_from_html(resp.text, _LINKEDIN_CO_RE)
        except Exception:
            if attempt == 0:
                _delay(1.5, 3.0)
                continue
            return None
    return None


def _find_social_ddg(company_name: str, want_fb: bool = True, want_ig: bool = True) -> dict:
    """DuckDuckGo Lite search for Facebook/Instagram pages for a business."""
    result: dict = {"facebook_url": None, "instagram_url": None}
    if not want_fb and not want_ig:
        return result

    if want_fb and want_ig:
        platform = "facebook OR instagram"
    elif want_fb:
        platform = "facebook"
    else:
        platform = "instagram"

    search_url = f"https://lite.duckduckgo.com/lite/?q={quote(company_name + ' ' + platform)}"

    for attempt in range(2):
        try:
            resp = _fetch_raw(search_url, timeout=12)
            if not resp:
                if attempt == 0:
                    _delay(1.5, 3.0)
                    continue
                return result
            soup = BeautifulSoup(resp.text, "html.parser")
            for a in soup.find_all("a", href=True):
                href = a.get("href", "")
                if want_fb and not result["facebook_url"] and _FACEBOOK_RE.search(href):
                    result["facebook_url"] = href.rstrip("/")
                if want_ig and not result["instagram_url"] and _INSTAGRAM_RE.search(href):
                    result["instagram_url"] = href.rstrip("/")
                if (result["facebook_url"] or not want_fb) and (result["instagram_url"] or not want_ig):
                    break
            return result
        except Exception:
            if attempt == 0:
                _delay(1.5, 3.0)
                continue
            return result
    return result


def _find_owner_linkedin(company_name: str) -> tuple[str | None, str | None]:
    """
    DuckDuckGo Lite x-ray search for owner's personal LinkedIn /in/ profile.
    Best-effort, low-yield for local/trade businesses — called last, rate-limited.
    Returns (owner_name, linkedin_url) — both may be None.
    """
    query = f'site:linkedin.com/in "{company_name}" owner OR manager OR founder'
    search_url = f"https://lite.duckduckgo.com/lite/?q={quote(query)}"

    for attempt in range(2):
        try:
            resp = _fetch_raw(search_url, timeout=12)
            if not resp:
                if attempt == 0:
                    _delay(2.0, 4.0)
                    continue
                return None, None
            soup = BeautifulSoup(resp.text, "html.parser")
            for a in soup.find_all("a", href=True):
                href = a.get("href", "")
                m = _LINKEDIN_IN_RE.search(href) or _LINKEDIN_IN_RE.search(str(a))
                if m:
                    li_url = m.group(0).rstrip("/")
                    owner_name = _parse_name_from_title(a.get_text(strip=True))
                    return owner_name, li_url
            m = _LINKEDIN_IN_RE.search(resp.text)
            if m:
                return None, m.group(0).rstrip("/")
            return None, None
        except Exception:
            if attempt == 0:
                _delay(2.0, 4.0)
                continue
            return None, None
    return None, None


def _parse_name_from_title(title: str) -> str | None:
    """Extract a person name from 'John Smith | Owner at Acme' style strings."""
    if not title:
        return None
    name_part = re.split(r"[|\-–—]", title)[0].strip()
    name_part = re.sub(r"^(LinkedIn\s*[-|]?\s*)", "", name_part, flags=re.IGNORECASE).strip()
    words = name_part.split()
    if 1 < len(words) <= 4 and all(re.match(r"[A-Za-z\-'.]{1,30}$", w) for w in words):
        return name_part
    return None


# ─── Owner enrichment ─────────────────────────────────────────────────────────

_OWNER_SCRAPE_PATHS = [
    "/about", "/about-us", "/team", "/our-team", "/meet-the-team", "/contact",
]

_UK_PHONE_RE = re.compile(r"^\+44|^0044")
_UK_ADDRESS_RE = re.compile(
    r"\b(UK|United Kingdom|England|Scotland|Wales|London|Birmingham|Manchester|"
    r"Liverpool|Leeds|Sheffield|Bristol|Glasgow|Edinburgh|Cardiff|Belfast|"
    r"[A-Z]{1,2}\d[A-Z\d]?\s+\d[A-Z]{2})\b",
    re.IGNORECASE,
)


def _is_uk_business(phone: str, address: str, website: str = "") -> bool:
    if phone and _UK_PHONE_RE.search(phone.strip()):
        return True
    if address and _UK_ADDRESS_RE.search(address):
        return True
    if website and re.search(r"\.co\.uk|\.org\.uk|\.gov\.uk|\.me\.uk", website, re.IGNORECASE):
        return True
    return False


def _scrape_owner_extended(website_url: str) -> tuple[str | None, str | None]:
    """Try about/team/contact paths for owner name; 8 s timeout per page."""
    try:
        parsed = urlparse(website_url)
        base = f"{parsed.scheme}://{parsed.netloc}"
    except Exception:
        return None, None
    for path in _OWNER_SCRAPE_PATHS:
        try:
            soup = _fetch(f"{base}{path}", timeout=8)
            if not soup:
                continue
            n, t = _extract_owner_from_soup(soup)
            if n:
                return n, t
        except Exception:
            continue
    return None, None


# ─── Companies House environment auto-detection ────────────────────────────────

_CH_LIVE_BASE    = "https://api.company-information.service.gov.uk"
_CH_SANDBOX_BASE = "https://api-sandbox.company-information.service.gov.uk"

_CH_BASE_SENTINEL: object = object()
_ch_base_url_cache: object = _CH_BASE_SENTINEL


def _ch_base_url() -> str | None:
    """Return the correct CH base URL for the configured API key, detected once per process."""
    global _ch_base_url_cache
    if _ch_base_url_cache is not _CH_BASE_SENTINEL:
        return _ch_base_url_cache  # type: ignore[return-value]

    raw = os.environ.get("COMPANIES_HOUSE_API_KEY", "")
    key = raw.strip().strip("'\"")
    if not key:
        _ch_base_url_cache = None
        return None

    try:
        r = requests.get(
            f"{_CH_LIVE_BASE}/company/00000006",
            auth=(key, ""),
            timeout=8,
        )
        if r.status_code == 200:
            _logger.info("Companies House: using LIVE")
            _ch_base_url_cache = _CH_LIVE_BASE
            return _CH_LIVE_BASE
        if r.status_code == 429:
            _logger.info("Companies House: using LIVE (rate-limited but authenticated)")
            _ch_base_url_cache = _CH_LIVE_BASE
            return _CH_LIVE_BASE
        if r.status_code in (401, 403):
            try:
                r2 = requests.get(
                    f"{_CH_SANDBOX_BASE}/company/00000006",
                    auth=(key, ""),
                    timeout=8,
                )
                if r2.status_code != 401:
                    _logger.info("Companies House: using SANDBOX")
                    _ch_base_url_cache = _CH_SANDBOX_BASE
                    return _CH_SANDBOX_BASE
            except Exception:
                pass
            _logger.warning("Companies House: key invalid for both environments")
            _ch_base_url_cache = None
            return None
    except Exception:
        _ch_base_url_cache = None
        return None

    _ch_base_url_cache = None
    return None


def _companies_house_lookup(company_name: str) -> dict:
    """Search UK Companies House; return earliest active director. Requires CH API key."""
    base = _ch_base_url()
    if not base:
        return {}

    api_key = os.environ.get("COMPANIES_HOUSE_API_KEY", "").strip().strip("'\"")

    try:
        search_url = f"{base}/search/companies?q={quote(company_name)}&items_per_page=5"
        r = requests.get(search_url, auth=(api_key, ""), timeout=8, headers=_HEADERS)
        if not r.ok:
            return {}
        items = r.json().get("items", [])
        if not items:
            return {}
        company_number = items[0].get("company_number", "")
        if not company_number:
            return {}

        officers_url = f"{base}/company/{company_number}/officers?items_per_page=20"
        r2 = requests.get(officers_url, auth=(api_key, ""), timeout=8, headers=_HEADERS)
        if not r2.ok:
            return {}
        officers = r2.json().get("items", [])

        best = None
        best_date = "9999-99-99"
        for o in officers:
            if o.get("resigned_on"):
                continue
            role = (o.get("officer_role") or "").lower()
            if "director" not in role:
                continue
            appt = o.get("appointed_on") or "9999-99-99"
            if appt < best_date:
                best = o
                best_date = appt

        if not best:
            return {}

        raw = (best.get("name") or "").strip()
        if "," in raw:
            surname, rest = raw.split(",", 1)
            name = f"{rest.strip().title()} {surname.strip().title()}"
        else:
            name = raw.title()

        return {"owner_name": name, "owner_title": "Director"}
    except Exception:
        return {}


def _extract_city_from_address(address: str) -> str:
    if not address:
        return ""
    parts = [p.strip() for p in address.split(",") if p.strip()]
    return parts[-2] if len(parts) >= 2 else (parts[0] if parts else "")


def _find_company_linkedin_ddg(name: str, city: str) -> str | None:
    """DuckDuckGo Lite: "{name}" {city} site:linkedin.com/company → first company page URL."""
    query = f'"{name}" {city} site:linkedin.com/company'
    search_url = f"https://lite.duckduckgo.com/lite/?q={quote(query)}"
    try:
        resp = _fetch_raw(search_url, timeout=8)
        if not resp:
            return None
        return _parse_linkedin_from_html(resp.text, _LINKEDIN_CO_RE)
    except Exception:
        return None


def enrich_owner(business: dict) -> dict:
    """
    Discover owner info for a business. Does not modify the input dict.

    Tries IN ORDER, stops at first owner_name found:
    1. Website about/team/contact pages  → owner_source="website"
    2. UK Companies House (if UK phone/address, key in COMPANIES_HOUSE_API_KEY)
                                         → owner_source="companies_house"
    3. Company LinkedIn via DuckDuckGo   → company_linkedin_url (company page only)

    Returns dict with any of: owner_name, owner_title, owner_source,
    company_linkedin_url. Labels are honest — no personal URLs.
    """
    result: dict = {}
    name    = (business.get("name")        or "").strip()
    phone   = (business.get("phone")       or "").strip()
    address = (business.get("address")     or "").strip()
    website = (business.get("website_url") or "").strip()
    already = bool(business.get("owner_name"))

    # Step 1: website pages
    if website and not already:
        try:
            n, t = _scrape_owner_extended(website)
            if n:
                result["owner_name"] = n
                if t:
                    result["owner_title"] = t
                result["owner_source"] = "website"
        except Exception:
            pass

    # Step 2: UK Companies House
    if not result.get("owner_name") and not already and name:
        if _is_uk_business(phone, address, website):
            try:
                ch = _companies_house_lookup(name)
                if ch.get("owner_name"):
                    result.update(ch)
                    result["owner_source"] = "companies_house"
            except Exception:
                pass

    # Step 3: company LinkedIn URL (always attempted)
    if name:
        city = _extract_city_from_address(address)
        try:
            li_url = _find_company_linkedin_ddg(name, city)
            if li_url:
                result["company_linkedin_url"] = li_url
        except Exception:
            pass

    return result


# ─── Public API ────────────────────────────────────────────────────────────────

def enrich(
    businesses: list[dict],
    progress_queue: "queue.Queue | None" = None,
    stop_event: "threading.Event | None" = None,
) -> Generator[dict, None, None]:
    """
    Enrich each business with best-effort contact data.

    Email confidence ladder (highest→lowest): found_on_site > pattern_inferred > role_guess
    Owner discovery order: website About/Team → social from site → DDG social →
                           company LinkedIn (DDG) → owner LinkedIn (DDG, last/low-yield)

    stop_event: set it to cancel enrichment cleanly between businesses.

    Added/updated keys: email_found, email_confidence, email_all, email_pattern,
                        mx_valid, catch_all, linkedin_url, owner_name, owner_title,
                        owner_linkedin_url, facebook_url, instagram_url,
                        phone (if previously missing), website_url (if previously missing),
                        enriched_at
    """
    total = len(businesses)

    def _emit(evt: dict) -> None:
        if progress_queue is not None:
            progress_queue.put(evt)

    for idx, biz in enumerate(businesses):
        if stop_event and stop_event.is_set():
            break

        name = (biz.get("name") or "").strip()
        city = (biz.get("address") or "").strip()

        _emit({
            "type": "progress",
            "stage": "enriching",
            "current": idx,
            "total": total,
            "message": f"Enriching {name or 'business'}…",
        })

        for key in (
            "email_found", "email_confidence", "email_all", "email_pattern",
            "mx_valid", "catch_all", "linkedin_url", "owner_name", "owner_title",
            "owner_source", "owner_linkedin_url", "facebook_url", "instagram_url",
        ):
            biz.setdefault(key, None)

        website_url = (biz.get("website_url") or "").strip()
        phone = (biz.get("phone") or "").strip()

        # ── Step 1: Yellow Pages fallback for missing phone / website ──────────
        if name and (not phone or not website_url):
            _delay(0.5, 1.2)
            yp = _yellow_pages_lookup(name, city)
            if not phone and yp.get("phone"):
                biz["phone"] = yp["phone"]
                phone = biz["phone"]
            if not website_url and yp.get("website"):
                biz["website_url"] = yp["website"]
                website_url = biz["website_url"]

        # ── Steps 2–5: Full site enrichment ───────────────────────────────────
        if website_url:
            domain = _root_domain(website_url)
            site = _scrape_site_full(website_url)
            site_emails: list[str] = sorted({_normalize_email(e) for e in site["emails"]})

            # Owner from website (highest-priority source for this market)
            if site.get("owner_name") and not biz.get("owner_name"):
                biz["owner_name"] = site["owner_name"]
            if site.get("owner_title") and not biz.get("owner_title"):
                biz["owner_title"] = site["owner_title"]

            # Social links found on site
            if site.get("facebook_url") and not biz.get("facebook_url"):
                biz["facebook_url"] = site["facebook_url"]
            if site.get("instagram_url") and not biz.get("instagram_url"):
                biz["instagram_url"] = site["instagram_url"]

            # Phone from site if still missing
            if not phone and site.get("phone"):
                biz["phone"] = site["phone"]
                phone = biz["phone"]

            # Email waterfall
            if site_emails and domain:
                on_domain = [e for e in site_emails if e.endswith(f"@{domain}")]
                usable_emails = on_domain or site_emails

                biz["email_all"] = json.dumps(site_emails)

                # Pattern detection: requires 2+ real emails to compare against names
                pattern: str | None = None
                if len(usable_emails) >= 2:
                    known_names = [n for n in [biz.get("owner_name")] if n]
                    pattern = _infer_email_pattern(usable_emails, known_names)
                    if pattern:
                        biz["email_pattern"] = pattern

                # Construct owner email via detected pattern
                owner_email: str | None = None
                if pattern and biz.get("owner_name") and domain:
                    owner_email = _apply_email_pattern(pattern, biz["owner_name"], domain)

                if owner_email and owner_email not in site_emails:
                    # Inferred owner email — more targeted but unconfirmed on site
                    biz["email_found"] = owner_email
                    biz["email_confidence"] = "pattern_inferred"
                else:
                    biz["email_found"] = usable_emails[0]
                    biz["email_confidence"] = "found_on_site"

            elif domain:
                # No real emails found — role-based fallback only
                role_emails = [f"info@{domain}", f"hello@{domain}", f"contact@{domain}"]
                biz["email_all"] = json.dumps(role_emails)
                biz["email_found"] = role_emails[0]
                biz["email_confidence"] = "role_guess"

            # MX check (domain-level only — NOT mailbox existence)
            if domain:
                biz["mx_valid"] = _check_mx(domain)
                biz["catch_all"] = 1 if domain.lower() in _DISPOSABLE_DOMAINS else 0

        # ── Step 6: Social discovery via DuckDuckGo if not found on site ──────
        if name:
            want_fb = not biz.get("facebook_url")
            want_ig = not biz.get("instagram_url")
            if want_fb or want_ig:
                _delay(0.8, 1.5)
                social = _find_social_ddg(company_name=name, want_fb=want_fb, want_ig=want_ig)
                if want_fb and social.get("facebook_url"):
                    biz["facebook_url"] = social["facebook_url"]
                if want_ig and social.get("instagram_url"):
                    biz["instagram_url"] = social["instagram_url"]

        # ── Step 7: Owner enrichment (website extended + Companies House + company LinkedIn) ──
        _delay(1.0, 3.0)
        owner_result = enrich_owner(biz)
        if owner_result.get("owner_name") and not biz.get("owner_name"):
            biz["owner_name"] = owner_result["owner_name"]
        if owner_result.get("owner_title") and not biz.get("owner_title"):
            biz["owner_title"] = owner_result["owner_title"]
        if owner_result.get("owner_source") and not biz.get("owner_source"):
            biz["owner_source"] = owner_result["owner_source"]
        if owner_result.get("company_linkedin_url") and not biz.get("linkedin_url"):
            biz["linkedin_url"] = owner_result["company_linkedin_url"]

        # ── Step 8: Owner LinkedIn personal profile (low-yield, last, rate-limited) ──
        if name:
            _delay(3.0, 5.0)  # strict rate limit for owner LinkedIn search
            owner_name, owner_li = _find_owner_linkedin(name)
            if owner_name and not biz.get("owner_name"):
                biz["owner_name"] = owner_name
            if owner_li:
                biz["owner_linkedin_url"] = owner_li

        # Email quality flags — set after the full email waterfall resolves
        _email = biz.get("email_found")
        biz["email_is_role"]       = _is_role_address(_email) if _email else None
        biz["email_is_disposable"] = _is_disposable(_email)   if _email else None

        biz["enriched_at"] = datetime.utcnow().isoformat()

        _emit({"type": "result", "business": biz})
        yield biz

    _emit({
        "type": "progress",
        "stage": "enriching",
        "current": total,
        "total": total,
        "message": "Enrichment complete.",
    })
