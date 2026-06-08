"""Playwright + playwright-stealth Google Maps scraper: search, scroll, extract business cards."""

import asyncio
import logging
import queue
import random
import re
import sys
import threading
import time

log = logging.getLogger(__name__)
from datetime import datetime
from urllib.parse import quote_plus, unquote

import yaml
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeout
from playwright_stealth import stealth_sync


# ─── Config ───────────────────────────────────────────────────────────────────

def _load_config() -> dict:
    try:
        with open("config.yaml") as f:
            return yaml.safe_load(f) or {}
    except FileNotFoundError:
        return {}


def _scraping_cfg(cfg: dict) -> dict:
    defaults = {
        "headless": True,
        "delay_min_ms": 800,
        "delay_max_ms": 2000,
        "max_scroll_pages": 5,
        "detail_concurrency": 3,   # concurrent async pages for detail-page fallback visits
        "block_assets": True,      # abort image/media/font/css on detail visits for speed
    }
    return {**defaults, **cfg.get("scraping", {})}


def _daily_cap(cfg: dict) -> int:
    return cfg.get("limits", {}).get("daily_cap", 150)


# ─── Helpers ──────────────────────────────────────────────────────────────────

def _delay(min_ms: int, max_ms: int) -> None:
    time.sleep(random.randint(min_ms, max_ms) / 1000)


def _wiggle_mouse(page) -> None:
    try:
        page.mouse.move(
            random.randint(200, 1000),
            random.randint(100, 600),
            steps=random.randint(4, 10),
        )
    except Exception:
        pass


_USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:126.0) Gecko/20100101 Firefox/126.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_5) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Safari/605.1.15",
]


def _scroll_feed(page, feed, pixels: int = 800) -> None:
    """Scroll the results panel via mouse-wheel (triggers Google's lazy loader) with JS fallback."""
    try:
        box = feed.bounding_box()
        if box:
            cx = box["x"] + box["width"] / 2
            cy = box["y"] + box["height"] / 2
            page.mouse.move(cx, cy, steps=random.randint(3, 8))
            steps = random.randint(3, 6)
            per_step = max(80, pixels // steps)
            for _ in range(steps):
                page.mouse.wheel(0, per_step)
                time.sleep(random.uniform(0.06, 0.18))
            return
    except Exception:
        pass

    # Fallback: JS scrollBy on the feed element itself
    steps = random.randint(3, 7)
    per_step = max(1, pixels // steps)
    for _ in range(steps):
        try:
            feed.evaluate(f"el => el.scrollBy(0, {per_step})")
        except Exception:
            break
        time.sleep(random.uniform(0.04, 0.15))
    _wiggle_mouse(page)


def _extract_place_id(url: str) -> str | None:
    """Parse the ChIJ place ID embedded in a Google Maps URL."""
    m = re.search(r'!1s(ChIJ[^!&]+)', url)
    return m.group(1) if m else None


def _extract_coords(url: str) -> tuple[float | None, float | None]:
    """Parse latitude and longitude from a Google Maps place URL (@lat,lng,zoom)."""
    m = re.search(r'@(-?\d+\.?\d*),(-?\d+\.?\d*)', url)
    if m:
        return float(m.group(1)), float(m.group(2))
    return None, None


def _clean_maps_url(url: str) -> str:
    """Strip consent/redirect wrappers from a Maps URL, keep the canonical form."""
    # Remove everything after /data= to shorten while keeping place identity
    m = re.match(r'(https://www\.google\.[^/]+/maps/place/[^?]+)', url)
    return m.group(1) if m else url


def _force_en(url: str) -> str:
    """Append hl=en&gl=us to any google.com URL that doesn't already have them."""
    if "google.com" not in url:
        return url
    sep = "&" if "?" in url else "?"
    if "hl=" not in url:
        url = f"{url}{sep}hl=en"
        sep = "&"
    if "gl=" not in url:
        url = f"{url}{sep}gl=us"
    return url


def _parse_rating(text: str) -> float | None:
    # Primary: decimal with dot or comma separator (locale-neutral, e.g. "4,5 yıldız", "4,2 étoiles")
    m = re.search(r'(?<!\d)(\d)[.,](\d)(?!\d)', text)
    if m:
        val = float(f"{m.group(1)}.{m.group(2)}")
        if 0.0 <= val <= 5.0:
            return val
    # Fallback: English "X star" pattern
    m = re.search(r'([\d.]+)\s*star', text, re.IGNORECASE)
    if m:
        try:
            val = float(m.group(1))
            if 0.0 <= val <= 5.0:
                return val
        except ValueError:
            pass
    return None


def _parse_count(text: str) -> int | None:
    digits = re.sub(r'[^\d]', '', text)
    return int(digits) if digits else None


def _clean_phone(raw: str | None) -> str | None:
    if not raw:
        return None
    # Strip localised label prefixes like "Telepon:", "Phone:", "Téléphone:", etc.
    if ':' in raw:
        after_colon = raw.rsplit(':', 1)[-1]
        if re.search(r'\d', after_colon):
            raw = after_colon
    # Keep only digits, +, spaces, parentheses, hyphens
    raw = re.sub(r'[^\d+\s()\-]', '', raw)
    # Collapse multiple spaces
    raw = re.sub(r'\s+', ' ', raw).strip()
    # Require at least 7 digits
    if len(re.sub(r'\D', '', raw)) < 7:
        return None
    return raw or None


def _first_text(locator, timeout: int = 2000) -> str | None:
    """Return stripped inner_text of the first matching element, or None."""
    try:
        if locator.count() > 0:
            txt = locator.first.inner_text(timeout=timeout).strip()
            return txt or None
    except Exception:
        pass
    return None


# ─── Consent / CAPTCHA guards ─────────────────────────────────────────────────

def _dismiss_consent(page) -> None:
    """Click through Google's EU consent / cookie dialog if it appears."""
    for sel in [
        'button:has-text("Accept all")',
        'button:has-text("Agree")',
        'button:has-text("I agree")',
        'button[aria-label*="Accept"]',
    ]:
        try:
            btn = page.locator(sel).first
            if btn.is_visible(timeout=1500):
                btn.click()
                time.sleep(1.5)
                return
        except PlaywrightTimeout:
            continue


def _is_captcha(page) -> bool:
    url = page.url
    if "/sorry/" in url or "recaptcha" in url.lower():
        return True
    try:
        return page.locator('iframe[src*="recaptcha"]').count() > 0
    except Exception:
        return False


# ─── Feed-card extraction (JS in-page, no navigation) ─────────────────────────

_FEED_CARD_JS = r"""
(cap) => {
    const cards = [];
    const feed = document.querySelector('div[role="feed"]');
    if (!feed) return cards;

    const links = Array.from(feed.querySelectorAll('a[href*="/maps/place/"]'));
    const seen = new Set();

    for (const link of links) {
        if (cards.length >= cap) break;

        const rawHref = link.getAttribute('href') || '';
        if (!rawHref || seen.has(rawHref)) continue;
        seen.add(rawHref);
        const href = rawHref.startsWith('http')
            ? rawHref
            : ('https://www.google.com' + rawHref);

        // Walk up from the link to find the card container: the highest
        // ancestor inside the feed that still contains exactly ONE place link.
        let container = link;
        let candidate = link.parentElement;
        while (candidate && candidate !== feed) {
            if (candidate.querySelectorAll('a[href*="/maps/place/"]').length === 1) {
                container = candidate;
                candidate = candidate.parentElement;
            } else {
                break;
            }
        }

        // ── Name ─────────────────────────────────────────────────────────
        const name = (link.getAttribute('aria-label') || '').trim() || null;

        // ── Rating ───────────────────────────────────────────────────────
        let rating = null;
        // Primary: any [aria-label] with a decimal 0–5 (locale-neutral, e.g. "4,5 yıldız")
        for (const el of container.querySelectorAll('[aria-label]')) {
            const aria = el.getAttribute('aria-label') || '';
            const m = aria.match(/(?<!\d)(\d)[.,](\d)(?!\d)/);
            if (m) {
                const val = parseFloat(m[1] + '.' + m[2]);
                if (val >= 0 && val <= 5.0) { rating = val; break; }
            }
        }
        // Fallback: English "X star"
        if (rating === null) {
            for (const el of container.querySelectorAll('[aria-label*="star"]')) {
                const m = (el.getAttribute('aria-label') || '').match(/([\d.]+)\s*star/i);
                if (m) { rating = parseFloat(m[1]); break; }
            }
        }

        // ── Review count ─────────────────────────────────────────────────
        let reviewCount = null;
        // Primary: parenthesized integer in visible text (locale-neutral, e.g. "(1.234)")
        {
            const text = container.innerText || '';
            const m2 = text.match(/\(([\d,. ]+)\)/);
            if (m2) {
                const n = parseInt(m2[1].replace(/[^\d]/g, ''), 10);
                if (n > 0) reviewCount = n;
            }
        }
        // Secondary: aria-label starting with an integer, not a decimal rating
        if (!reviewCount) {
            for (const el of container.querySelectorAll('[aria-label]')) {
                const aria = el.getAttribute('aria-label') || '';
                if (/(?<!\d)\d[.,]\d(?!\d)/.test(aria)) continue; // skip decimals (ratings)
                const m = aria.match(/^([\d][\d,. ]*\d|[\d])\s*\S/);
                if (m) {
                    const n = parseInt(m[1].replace(/[^\d]/g, ''), 10);
                    if (n > 0 && n < 100000000) { reviewCount = n; break; }
                }
            }
        }
        // Fallback: English "review" in aria-label
        if (!reviewCount) {
            for (const el of container.querySelectorAll('[aria-label]')) {
                const aria = el.getAttribute('aria-label') || '';
                if (aria.toLowerCase().includes('review')) {
                    const digits = aria.replace(/[^\d]/g, '');
                    if (digits) { reviewCount = parseInt(digits, 10); break; }
                }
            }
        }

        // ── Website presence + URL ────────────────────────────────────────
        // Helpers shared across strategies
        function parseWebsiteHref(wh) {
            if (!wh) return null;
            // Google redirect forms: /url?q=, /url?url=, maps/link?url=
            const qm = wh.match(/[?&](?:url|q)=(https?:\/\/[^&]+)/);
            if (qm) return decodeURIComponent(qm[1]);
            // Direct external URL (not a Google Maps page)
            if (wh.startsWith('http') && !wh.includes('google.com/maps') &&
                !wh.includes('google.com/search') && !wh.includes('goo.gl')) {
                return wh;
            }
            return null;
        }

        let hasWebsite = null;
        let websiteUrl = null;

        // Strategy 1: data-item-id="authority" (stable on detail pages; may appear on cards)
        const webEl = container.querySelector('[data-item-id="authority"]');
        if (webEl) {
            hasWebsite = true;
            websiteUrl = parseWebsiteHref(webEl.getAttribute('href'));
        }

        // Strategy 2 (locale-neutral): any <a> going to an external (non-Google) URL.
        // The website action button is the only external link Google renders on a feed card.
        if (hasWebsite === null) {
            for (const el of container.querySelectorAll('a[href]')) {
                const raw = el.getAttribute('href') || '';
                const parsed = parseWebsiteHref(raw);
                if (parsed && !parsed.includes('google.com') &&
                    !raw.startsWith('tel:') && !raw.startsWith('mailto:')) {
                    hasWebsite = true;
                    websiteUrl = parsed;
                    break;
                }
            }
        }

        // Strategy 3 (fallback): aria-label containing "website" (English)
        if (hasWebsite === null) {
            for (const el of container.querySelectorAll('[aria-label]')) {
                const lbl = (el.getAttribute('aria-label') || '').toLowerCase();
                if (lbl.includes('website')) {
                    hasWebsite = true;
                    websiteUrl = parseWebsiteHref(el.getAttribute('href'));
                    break;
                }
            }
        }

        // Strategy 4 (fallback): visible text exactly "Website" (English)
        if (hasWebsite === null) {
            for (const el of container.querySelectorAll('a')) {
                const txt = (el.textContent || '').trim().toLowerCase();
                if (txt === 'website') {
                    hasWebsite = true;
                    websiteUrl = parseWebsiteHref(el.getAttribute('href'));
                    break;
                }
            }
        }

        // ── Phone ────────────────────────────────────────────────────────
        let phone = null;
        const telEl = container.querySelector('a[href^="tel:"]');
        if (telEl) phone = (telEl.getAttribute('href') || '').replace('tel:', '').trim() || null;

        // ── Address ──────────────────────────────────────────────────────
        let address = null;
        const addrEl = container.querySelector('[data-item-id="address"]');
        if (addrEl) {
            const btn = addrEl.querySelector('button');
            const raw = btn
                ? (btn.getAttribute('aria-label') || btn.textContent || '')
                : (addrEl.textContent || '');
            address = raw.trim() || null;
        }

        // ── Category ─────────────────────────────────────────────────────
        const ACTION_LABELS = new Set([
            'Website','Directions','Call','Save','Closed','Open now','Open'
        ]);
        let category = null;
        for (const el of container.querySelectorAll('span, button')) {
            if (el.children.length > 0) continue;
            const t = (el.textContent || '').trim();
            if (t && t.length > 1 && t.length < 60 && t !== name &&
                /^[A-Za-z]/.test(t) && !/^\d/.test(t) && !ACTION_LABELS.has(t) &&
                !t.includes('·') && !t.includes('(')) {
                category = t;
                break;
            }
        }

        cards.push({
            href, name, category, rating, reviewCount,
            hasWebsite, websiteUrl, phone, address,
        });
    }
    return cards;
}
"""


def _extract_cards_from_feed(page, cap: int) -> list[dict]:
    """
    Run JS in the already-loaded feed page to extract card data without
    any additional navigations.  Returns a list of card dicts; individual
    fields may be None when the card didn't expose them.
    """
    try:
        result = page.evaluate(_FEED_CARD_JS, cap)
        return result if isinstance(result, list) else []
    except Exception as exc:
        log.warning("scraper: feed card JS extraction failed — %s", exc)
        return []


def _hrefs_fallback(page, cap: int) -> list[dict]:
    """Fallback when JS extraction yields nothing: collect bare hrefs only."""
    loc = page.locator('div[role="feed"] a[href*="/maps/place/"]')
    seen: set[str] = set()
    cards: list[dict] = []
    for i in range(min(loc.count(), cap)):
        try:
            href = loc.nth(i).get_attribute("href") or ""
            if href and href not in seen:
                seen.add(href)
                full = href if href.startswith("http") else f"https://www.google.com{href}"
                cards.append({
                    "href": full, "name": None, "category": None,
                    "rating": None, "reviewCount": None,
                    "hasWebsite": None, "websiteUrl": None,
                    "phone": None, "address": None,
                })
        except Exception:
            continue
    return cards


# ─── Detail-panel extraction (sync, used as fallback) ─────────────────────────

def _extract_detail(page) -> dict:
    """
    Extract structured fields from an open Google Maps place page.

    Prefers ``data-item-id`` attributes (stable across redesigns) and
    ``aria-label`` values over brittle CSS class names.  Every field is
    wrapped individually so one broken selector doesn't lose the others.
    """
    data: dict = {
        "name": None, "category": None, "address": None,
        "phone": None, "website_url": None,
        "rating": None, "review_count": None,
    }

    # Name — h1 is the most stable landmark on Maps place pages
    data["name"] = _first_text(page.locator("h1"))

    # Category — clickable button immediately below the name.
    # Class names rotate frequently so we try several selectors in order.
    for sel in ("button.DkEaL", "[jsaction*='category']", "h1 + div button"):
        cat = _first_text(page.locator(sel))
        if cat and len(cat) <= 80 and not re.search(r'\d{4,}', cat):
            data["category"] = cat
            break

    # Address — data-item-id="address" is stable.
    # The button's aria-label carries the clean one-line address string.
    try:
        addr_btn = page.locator('[data-item-id="address"] button').first
        if addr_btn.count() > 0:
            data["address"] = (
                addr_btn.get_attribute("aria-label")
                or _first_text(addr_btn)
            )
        if not data["address"]:
            data["address"] = _first_text(page.locator('[data-item-id="address"]'))
    except Exception:
        pass

    # Phone — data-item-id is stable; tel: link is the fallback
    try:
        phone_el = page.locator('[data-item-id*="phone"]').first
        if phone_el.count() > 0:
            data["phone"] = (
                phone_el.get_attribute("aria-label")
                or _first_text(phone_el)
            )
        if not data["phone"]:
            tel = page.locator('a[href^="tel:"]').first
            if tel.count() > 0:
                raw_tel = (tel.get_attribute("href") or "").replace("tel:", "").strip()
                data["phone"] = raw_tel or None
    except Exception:
        pass

    # Website — data-item-id="authority" is stable; aria-label fallback if absent
    try:
        web_el = page.locator('[data-item-id="authority"]').first
        if web_el.count() > 0:
            href = web_el.get_attribute("href") or ""
            m = re.search(r'[?&](?:url|q)=(https?://[^&]+)', href)
            if m:
                data["website_url"] = unquote(m.group(1))
            else:
                data["website_url"] = href or None
        if not data["website_url"]:
            # Locale-neutral: first external link not going through Google domains
            try:
                for el in page.locator('a[href^="http"]').all()[:20]:
                    href = el.get_attribute("href") or ""
                    if href and "google.com" not in href and "goo.gl" not in href:
                        data["website_url"] = href
                        break
            except Exception:
                pass
        if not data["website_url"]:
            # Fallback: English aria-label words
            for sel in ('[aria-label*="website" i]', '[aria-label*="Visit" i]'):
                el = page.locator(f'a{sel}[href^="http"]').first
                if el.count() > 0:
                    fb_href = el.get_attribute("href") or ""
                    if fb_href.startswith("http") and "google.com" not in fb_href:
                        data["website_url"] = fb_href
                        break
    except Exception:
        pass

    # Rating — primary: any element with aria-label containing a decimal 0–5 (locale-neutral)
    try:
        for el in page.locator('[aria-label]').all()[:40]:
            aria = el.get_attribute("aria-label") or ""
            r = _parse_rating(aria)
            if r is not None:
                data["rating"] = r
                break
    except Exception:
        pass

    # Review count — primary: integer-starting aria-label (skip decimals which are ratings)
    try:
        for el in page.locator('[aria-label]').all()[:40]:
            aria = el.get_attribute("aria-label") or ""
            if re.search(r'(?<!\d)\d[.,]\d(?!\d)', aria):
                continue  # skip decimal numbers (rating elements)
            m = re.match(r'^([\d][\d,. ]*\d|[\d])\s*\S', aria.strip())
            if m:
                n_str = re.sub(r'[^\d]', '', m.group(1))
                n = int(n_str) if n_str else 0
                if 0 < n < 100_000_000:
                    data["review_count"] = n
                    break
    except Exception:
        pass
    # Fallback: English "review" in aria-label
    if not data["review_count"]:
        try:
            for el in page.locator('[aria-label*="review"]').all()[:6]:
                aria = el.get_attribute("aria-label") or ""
                c = _parse_count(aria)
                if c is not None:
                    data["review_count"] = c
                    break
        except Exception:
            pass

    data["phone"] = _clean_phone(data["phone"])
    return data


# ─── JS detail extraction (used by async detail visits via page.evaluate) ─────

_DETAIL_JS = r"""
() => {
    const d = {
        name: null, category: null, address: null,
        phone: null, websiteUrl: null, rating: null, reviewCount: null,
    };

    // Name
    const h1 = document.querySelector('h1');
    if (h1) d.name = h1.textContent.trim() || null;

    // Category
    for (const sel of ['button.DkEaL', '[jsaction*="category"]', 'h1 + div button']) {
        const el = document.querySelector(sel);
        if (el) {
            const t = el.textContent.trim();
            if (t && t.length <= 80 && !/\d{4,}/.test(t)) { d.category = t; break; }
        }
    }

    // Address
    const addrEl = document.querySelector('[data-item-id="address"]');
    if (addrEl) {
        const btn = addrEl.querySelector('button');
        const raw = btn
            ? (btn.getAttribute('aria-label') || btn.textContent || '')
            : (addrEl.textContent || '');
        d.address = raw.trim() || null;
    }

    // Phone
    const phoneEl = document.querySelector('[data-item-id*="phone"]');
    if (phoneEl) {
        d.phone = (phoneEl.getAttribute('aria-label') || phoneEl.textContent || '').trim() || null;
    }
    if (!d.phone) {
        const telEl = document.querySelector('a[href^="tel:"]');
        if (telEl) d.phone = (telEl.getAttribute('href') || '').replace('tel:', '').trim() || null;
    }

    // Website
    const webEl = document.querySelector('[data-item-id="authority"]');
    if (webEl) {
        const wh = webEl.getAttribute('href') || '';
        const qm = wh.match(/[?&](?:url|q)=(https?:\/\/[^&]+)/);
        d.websiteUrl = qm ? decodeURIComponent(qm[1]) : (wh || null);
    }
    if (!d.websiteUrl) {
        // Locale-neutral: first external link not going through Google domains
        for (const el of document.querySelectorAll('a[href^="http"]')) {
            if (!el.href.includes('google.com') && !el.href.includes('goo.gl')) {
                d.websiteUrl = el.href; break;
            }
        }
    }
    if (!d.websiteUrl) {
        // Fallback: English aria-label words
        for (const sel of [
            'a[aria-label*="website" i][href^="http"]',
            'a[aria-label*="Visit" i][href^="http"]',
        ]) {
            const el = document.querySelector(sel);
            if (el && !el.href.includes('google.com')) { d.websiteUrl = el.href; break; }
        }
    }

    // Rating — primary: decimal 0–5 in any aria-label (locale-neutral)
    for (const el of document.querySelectorAll('[aria-label]')) {
        const aria = el.getAttribute('aria-label') || '';
        const m = aria.match(/(?<!\d)(\d)[.,](\d)(?!\d)/);
        if (m) {
            const val = parseFloat(m[1] + '.' + m[2]);
            if (val >= 0 && val <= 5.0) { d.rating = val; break; }
        }
    }
    // Fallback: English "X star"
    if (d.rating === null) {
        for (const el of document.querySelectorAll('[aria-label*="star"]')) {
            const m = (el.getAttribute('aria-label') || '').match(/([\d.]+)\s*star/i);
            if (m) { d.rating = parseFloat(m[1]); break; }
        }
    }

    // Review count — primary: integer adjacent to the rating element in DOM order (locale-neutral)
    {
        const allLabeled = Array.from(document.querySelectorAll('[aria-label]'));
        let ratingIdx = -1;
        for (let i = 0; i < allLabeled.length; i++) {
            const aria = allLabeled[i].getAttribute('aria-label') || '';
            const m = aria.match(/(?<!\d)(\d)[.,](\d)(?!\d)/);
            if (m && parseFloat(m[1] + '.' + m[2]) <= 5.0) { ratingIdx = i; break; }
        }
        if (ratingIdx >= 0) {
            for (let delta = 1; delta <= 5 && d.reviewCount === null; delta++) {
                for (const idx of [ratingIdx + delta, ratingIdx - delta]) {
                    if (idx < 0 || idx >= allLabeled.length) continue;
                    const aria = allLabeled[idx].getAttribute('aria-label') || '';
                    if (/(?<!\d)\d[.,]\d(?!\d)/.test(aria)) continue;
                    const m = aria.match(/^([\d][\d,. ]*\d|[\d])\s*\S/);
                    if (m) {
                        const n = parseInt(m[1].replace(/[^\d]/g, ''), 10);
                        if (n > 0 && n < 100000000) { d.reviewCount = n; break; }
                    }
                }
            }
        }
    }
    // Fallback: English "review" in aria-label
    if (d.reviewCount === null) {
        for (const el of document.querySelectorAll('[aria-label]')) {
            const aria = el.getAttribute('aria-label') || '';
            if (aria.toLowerCase().includes('review')) {
                const digits = aria.replace(/[^\d]/g, '');
                if (digits) { d.reviewCount = parseInt(digits, 10); break; }
            }
        }
    }

    return d;
}
"""


# ─── Concurrent detail visits (async Playwright, one browser process) ─────────

async def _visit_detail_async(context, href: str, scfg: dict) -> dict:
    """
    Open one async Playwright page in the shared context, navigate to a place
    detail URL, extract all fields via JS evaluate, and close the page.
    Multiple concurrent calls share one browser process via the semaphore in
    _run_concurrent_detail_visits.
    """
    from playwright.async_api import TimeoutError as AsyncPlaywrightTimeout

    page = await context.new_page()
    if scfg.get("block_assets", True):
        async def _block_heavy(route, request):
            if request.resource_type in ("image", "media", "font", "stylesheet"):
                await route.abort()
            else:
                await route.continue_()
        await page.route("**/*", _block_heavy)
    try:
        place_url = _force_en(href if href.startswith("http") else f"https://www.google.com{href}")
        await page.goto(place_url, wait_until="domcontentloaded", timeout=20_000)
        await asyncio.sleep(random.randint(scfg["delay_min_ms"], scfg["delay_max_ms"]) / 1000)
        try:
            await page.wait_for_selector("h1", timeout=10_000)
        except AsyncPlaywrightTimeout:
            pass

        raw = await page.evaluate(_DETAIL_JS)

        # Parse URL-embedded fields
        place_id = _extract_place_id(page.url)
        maps_url = _clean_maps_url(page.url)
        lat, lng = _extract_coords(page.url)

        return {
            "name":         raw.get("name"),
            "category":     raw.get("category"),
            "address":      raw.get("address"),
            "phone":        raw.get("phone"),
            "website_url":  raw.get("websiteUrl"),
            "rating":       raw.get("rating"),
            "review_count": raw.get("reviewCount"),
            "place_id":     place_id,
            "maps_url":     maps_url,
            "latitude":     lat,
            "longitude":    lng,
        }
    finally:
        try:
            await page.close()
        except Exception:
            pass


async def _run_concurrent_detail_visits(
    cards: list[dict],
    scfg: dict,
    stop_event: "threading.Event | None",
    concurrency: int,
) -> list[tuple[dict, dict | None]]:
    """
    Visit detail pages for *cards* concurrently using the async Playwright API.
    Opens ONE browser process with ONE context; a semaphore limits the number
    of simultaneously open pages to *concurrency*.
    """
    from playwright.async_api import async_playwright

    sem = asyncio.Semaphore(concurrency)

    async def bounded_visit(card: dict) -> tuple[dict, dict | None]:
        async with sem:
            # ── Stop check before each detail visit ───────────────────────
            if stop_event is not None and stop_event.is_set():
                return card, None
            try:
                detail = await _visit_detail_async(context, card["href"], scfg)
                return card, detail
            except Exception as exc:
                log.warning(
                    "scraper: async detail visit failed for %s — %s",
                    card.get("href", "?"), exc,
                )
                return card, None

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(
            headless=scfg["headless"],
            args=["--no-sandbox", "--disable-blink-features=AutomationControlled"],
        )
        context = await browser.new_context(
            viewport={"width": 1280, "height": 800},
            locale="en-US",
            timezone_id="America/New_York",
            user_agent=random.choice(_USER_AGENTS),
            extra_http_headers={"Accept-Language": "en-US,en;q=0.9"},
        )
        try:
            gathered = await asyncio.gather(
                *(bounded_visit(c) for c in cards),
                return_exceptions=True,
            )
        finally:
            await browser.close()

    pairs: list[tuple[dict, dict | None]] = []
    for item in gathered:
        if isinstance(item, BaseException):
            log.warning("scraper: async detail gather exception — %s", item)
        else:
            pairs.append(item)
    return pairs


# ─── Business dict builder ────────────────────────────────────────────────────

def _make_business(card: dict, detail: dict | None, job_id: str, ts: str) -> dict:
    """
    Merge feed-card fields with (optional) detail-page fields into a business
    dict ready for storage.  Detail fields take priority when both are present.
    """
    d = detail or {}

    name         = d.get("name")        or card.get("name")
    category     = d.get("category")    or card.get("category")
    address      = d.get("address")     or card.get("address")
    phone        = _clean_phone(d.get("phone") or card.get("phone"))
    website_url  = d.get("website_url") or card.get("websiteUrl")

    # Numerics: prefer non-None from detail, fall back to card
    rating       = d.get("rating")       if d.get("rating")       is not None else card.get("rating")
    review_count = d.get("review_count") if d.get("review_count") is not None else card.get("reviewCount")

    # Location identifiers (detail page URL is more authoritative than card href)
    href     = card.get("href", "")
    place_id = d.get("place_id")   or _extract_place_id(href)
    maps_url = d.get("maps_url")   or _clean_maps_url(href)
    lat      = d.get("latitude")
    lng      = d.get("longitude")
    if lat is None:
        lat, lng = _extract_coords(href)

    return {
        "name":         name,
        "category":     category,
        "address":      address,
        "phone":        phone,
        "website_url":  website_url,
        "rating":       rating,
        "review_count": review_count,
        "place_id":     place_id,
        "maps_url":     maps_url,
        "latitude":     lat,
        "longitude":    lng,
        "job_id":       job_id,
        "scraped_at":   ts,
    }


# ─── Public API ───────────────────────────────────────────────────────────────

def run(
    job_id: str,
    niche: str,
    city: str,
    progress_queue: "queue.Queue | None" = None,
    cfg: dict | None = None,
    stop_event: "threading.Event | None" = None,
) -> list[dict]:
    """
    Scrape Google Maps for ``{niche} in {city}``.

    Emits structured events to *progress_queue* (if supplied) and writes each
    business to storage (if the storage module is initialised).  Always returns
    the full list of business dicts so callers that don't use storage can still
    read results directly.

    Event shapes:
        ``{"type": "progress", "stage": "...", "current": 5, "total": 30}``
        ``{"type": "result",   "business": {...}}``
        ``{"type": "done",     "total": 28}``
        ``{"type": "error",    "message": "..."}``
        ``{"type": "stopped",  "total": 28}``
    """
    if cfg is None:
        cfg = _load_config()
    scfg = _scraping_cfg(cfg)
    cap  = _daily_cap(cfg)
    detail_concurrency = max(1, int(scfg.get("detail_concurrency", 3)))

    # Storage is optional — skip writes gracefully if module not yet initialised
    _storage = None
    try:
        from modules import storage as _storage  # type: ignore[assignment]
    except Exception:
        pass

    def emit(event: dict) -> None:
        if progress_queue is not None:
            progress_queue.put(event)

    def stopped() -> bool:
        return stop_event is not None and stop_event.is_set()

    query      = f"{niche} in {city}"
    search_url = f"https://www.google.com/maps/search/{quote_plus(query)}?hl=en&gl=us"
    results: list[dict] = []

    # ══════════════════════════════════════════════════════════════════════════
    # Phase 1 — sync Playwright: navigate, scroll, feed-card extraction
    # ══════════════════════════════════════════════════════════════════════════
    card_data: list[dict] = []
    phase1_error: str | None = None

    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            headless=scfg["headless"],
            args=[
                "--no-sandbox",
                "--disable-blink-features=AutomationControlled",
            ],
        )
        context = browser.new_context(
            viewport={"width": 1280, "height": 800},
            locale="en-US",
            timezone_id="America/New_York",
            user_agent=random.choice(_USER_AGENTS),
            extra_http_headers={"Accept-Language": "en-US,en;q=0.9"},
        )
        page = context.new_page()
        stealth_sync(page)

        try:
            emit({"type": "progress", "stage": "searching",
                  "message": f"Searching Google Maps: {query}"})

            page.goto(search_url, wait_until="domcontentloaded", timeout=30_000)
            _dismiss_consent(page)

            if _is_captcha(page):
                emit({"type": "error",
                      "message": (
                          "CAPTCHA / bot-check detected — stopping. "
                          "Wait a while or set headless: false in config.yaml to debug."
                      )})
                return results

            # Wait for the scrollable result list to appear
            try:
                page.wait_for_selector('div[role="feed"]', timeout=15_000)
            except PlaywrightTimeout:
                emit({"type": "error",
                      "message": "Results feed not found — Google Maps layout may have changed."})
                return results

            # ── Scroll the feed to surface all available cards ────────────
            feed = page.locator('div[role="feed"]').first
            emit({"type": "progress", "stage": "scrolling",
                  "message": "Loading all results…"})

            stall      = 0
            prev_count = 0
            max_scrolls = max(scfg["max_scroll_pages"], 20)

            for scroll_i in range(max_scrolls):
                # ── Stop check between scroll iterations ──────────────────
                if stopped():
                    emit({"type": "stopped", "total": len(results)})
                    return results

                if _is_captcha(page):
                    emit({"type": "error",
                          "message": "CAPTCHA detected during scroll — stopping."})
                    break

                # Google's own end-of-list sentinel
                if page.locator("text=\"You've reached the end of the list\"").count() > 0:
                    break

                _scroll_feed(page, feed, pixels=random.randint(700, 1200))
                _delay(scfg["delay_min_ms"], scfg["delay_max_ms"])

                cur = page.locator('div[role="feed"] a[href*="/maps/place/"]').count()
                if scroll_i % 5 == 4:
                    emit({"type": "progress", "stage": "scrolling",
                          "message": f"Loading results… {cur} found so far"})
                if cur >= cap:
                    break
                if cur == prev_count:
                    stall += 1
                    if stall >= 5:  # more patient: was 3
                        break
                else:
                    stall = 0
                    prev_count = cur

            # ── Feed-first extraction (no navigation) ─────────────────────
            emit({"type": "progress", "stage": "scraping",
                  "message": "Extracting data from feed cards…"})

            card_data = _extract_cards_from_feed(page, cap)
            if not card_data:
                log.warning("scraper: JS card extraction returned no cards; using href fallback")
                card_data = _hrefs_fallback(page, cap)

        except Exception as exc:
            phase1_error = str(exc)
        finally:
            browser.close()

    if phase1_error:
        emit({"type": "error", "message": f"Scraper error: {phase1_error}"})
        emit({"type": "done", "total": len(results)})
        return results

    # ── Stop check after scroll / feed-extraction phase ───────────────────────
    if stopped():
        emit({"type": "stopped", "total": len(results)})
        return results

    total = len(card_data)
    emit({"type": "progress", "stage": "scraping",
          "current": 0, "total": total,
          "message": f"Found {total} listings — processing…"})

    # A card is complete from the feed when we have the name AND know the
    # website URL (which also means website-presence is confirmed True).
    # All other cards need a detail-page visit.
    feed_complete: list[dict] = []
    needs_detail:  list[dict] = []
    for card in card_data:
        if card.get("name") and card.get("hasWebsite") is True and card.get("websiteUrl"):
            feed_complete.append(card)
        else:
            needs_detail.append(card)

    log.info(
        "scraper: %d cards — %d feed-only, %d need detail visit",
        total, len(feed_complete), len(needs_detail),
    )

    now_ts = datetime.utcnow().isoformat()

    # ══════════════════════════════════════════════════════════════════════════
    # Emit feed-complete results immediately (no detail visit needed)
    # ══════════════════════════════════════════════════════════════════════════
    for card in feed_complete:
        biz = _make_business(card, None, job_id, now_ts)
        if _storage is not None:
            try:
                new_id = _storage.upsert_business(job_id, biz)
                if new_id:
                    biz["id"] = new_id
            except Exception:
                pass
        results.append(biz)
        emit({"type": "result", "business": biz})
        emit({"type": "progress", "stage": "scraping",
              "current": len(results), "total": total})

    # ══════════════════════════════════════════════════════════════════════════
    # Phase 2 — async Playwright: concurrent detail visits for remaining cards
    # ══════════════════════════════════════════════════════════════════════════
    if needs_detail and not stopped():
        emit({"type": "progress", "stage": "scraping",
              "message": (
                  f"Visiting {len(needs_detail)} detail pages "
                  f"(concurrency={detail_concurrency})…"
              )})

        try:
            detail_pairs = asyncio.run(
                _run_concurrent_detail_visits(
                    needs_detail, scfg, stop_event, detail_concurrency,
                )
            )
        except Exception as exc:
            log.warning("scraper: async detail phase failed (%s) — falling back to sequential", exc)
            # Sequential fallback using sync Playwright
            detail_pairs = []
            with sync_playwright() as pw:
                browser = pw.chromium.launch(
                    headless=scfg["headless"],
                    args=["--no-sandbox", "--disable-blink-features=AutomationControlled"],
                )
                ctx2 = browser.new_context(
                    viewport={"width": 1280, "height": 800},
                    locale="en-US",
                    timezone_id="America/New_York",
                    user_agent=random.choice(_USER_AGENTS),
                    extra_http_headers={"Accept-Language": "en-US,en;q=0.9"},
                )
                pg2 = ctx2.new_page()
                stealth_sync(pg2)
                for card in needs_detail:
                    # ── Stop check before each detail visit (fallback path) ────
                    if stopped():
                        break
                    try:
                        place_url = _force_en(
                            card["href"] if card["href"].startswith("http")
                            else f"https://www.google.com{card['href']}"
                        )
                        pg2.goto(place_url, wait_until="domcontentloaded", timeout=20_000)
                        _delay(scfg["delay_min_ms"], scfg["delay_max_ms"])
                        try:
                            pg2.wait_for_selector("h1", timeout=10_000)
                        except PlaywrightTimeout:
                            pass
                        detail = _extract_detail(pg2)
                        detail["place_id"] = _extract_place_id(pg2.url)
                        detail["maps_url"]  = _clean_maps_url(pg2.url)
                        detail["latitude"], detail["longitude"] = _extract_coords(pg2.url)
                        detail_pairs.append((card, detail))
                    except Exception as exc2:
                        log.warning("scraper: fallback detail visit failed — %s", exc2)
                        detail_pairs.append((card, None))
                browser.close()

        # ── Process detail results (stop checked between each card) ───────────
        for card, detail in detail_pairs:
            # ── Stop check inside the detail-visit worker loop ────────────────
            if stopped():
                break
            biz = _make_business(card, detail, job_id, now_ts)
            if _storage is not None:
                try:
                    new_id = _storage.upsert_business(job_id, biz)
                    if new_id:
                        biz["id"] = new_id
                except Exception:
                    pass
            results.append(biz)
            emit({"type": "result", "business": biz})
            emit({"type": "progress", "stage": "scraping",
                  "current": len(results), "total": total})

    # ── Final stop check ──────────────────────────────────────────────────────
    if stopped():
        emit({"type": "stopped", "total": len(results)})
        return results

    # Warn when every extracted card has no name — selector drift indicator
    if results and not any(r.get("name") for r in results):
        msg = (
            "All extracted cards have no name — "
            "Google Maps selectors may be stale. Check scraper.py."
        )
        log.warning("scraper: %s", msg)
        emit({"type": "progress", "stage": "scraping", "message": f"⚠ {msg}"})

    emit({"type": "done", "total": len(results)})
    return results


# ─── Standalone sanity-check ──────────────────────────────────────────────────

def _print_event(evt: dict) -> None:
    t = evt.get("type")
    if t == "progress":
        stage = evt.get("stage", "")
        msg   = evt.get("message", "")
        cur, tot = evt.get("current", ""), evt.get("total", "")
        if msg:
            print(f"  [{stage}] {msg}")
        elif cur != "" and tot != "":
            sys.stdout.write(f"\r  [{stage}] {cur}/{tot}   ")
            sys.stdout.flush()
    elif t == "error":
        print(f"\n  [ERROR] {evt['message']}")
    elif t == "result":
        biz = evt.get("business", {})
        tag = "has_website" if biz.get("website_url") else "no_website"
        print(f"\n  [{tag}] {biz.get('name', '?')}")
    elif t == "done":
        print(f"\n  Scrape complete — {evt.get('total', '?')} businesses found")
    elif t == "stopped":
        print(f"\n  Scrape stopped — {evt.get('total', '?')} businesses collected so far")


if __name__ == "__main__":
    import os

    # Allow: python modules/scraper.py [niche] [city]
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from modules.classifier import classify  # noqa: E402

    _niche = sys.argv[1] if len(sys.argv) > 1 else "plumbers"
    _city  = sys.argv[2] if len(sys.argv) > 2 else "Manchester"

    print(f"Test search: '{_niche} in {_city}'")
    print("(set headless: false in config.yaml to watch the browser)\n")

    class _LiveQueue:
        """Drop-in replacement that prints events in real time."""
        def put(self, evt: dict) -> None:
            _print_event(evt)
        def empty(self) -> bool:
            return True

    _results = run("__test__", _niche, _city, progress_queue=_LiveQueue())

    _has, _none = classify(_results)
    sep = "-" * 40
    print(f"\n{sep}")
    print(f"  Total scraped : {len(_results)}")
    print(f"  has_website   : {len(_has)}")
    print(f"  no_website    : {len(_none)}")
    print(sep)
