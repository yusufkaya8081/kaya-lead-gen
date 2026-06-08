"""Classify each business as HAS_WEBSITE or NO_WEBSITE based on Maps listing data."""

from __future__ import annotations


def classify(businesses: list[dict]) -> tuple[list[dict], list[dict]]:
    """
    Split *businesses* into two lists based on whether a website URL was found.

    Each returned dict gains a ``website_status`` key:
    ``"HAS_WEBSITE"`` when ``website_url`` is a non-empty string,
    ``"NO_WEBSITE"`` otherwise.

    Returns:
        (has_website, no_website)
    """
    has_website: list[dict] = []
    no_website: list[dict] = []

    for biz in businesses:
        url = (biz.get("website_url") or "").strip()
        tagged = {**biz, "website_status": "HAS_WEBSITE" if url else "NO_WEBSITE"}
        (has_website if url else no_website).append(tagged)

    return has_website, no_website


def classify_and_update(job_id: str) -> tuple[list[dict], list[dict]]:
    """
    Read all businesses for *job_id* from storage, classify them, persist
    the ``website_status`` column, and return (has_website, no_website).
    """
    from modules import storage  # late import — module works without storage

    businesses = storage.get_businesses(job_id)
    has_website, no_website = classify(businesses)

    for biz in has_website + no_website:
        try:
            storage.update_website_status(biz["id"], biz["website_status"])
        except Exception:
            pass

    return has_website, no_website
