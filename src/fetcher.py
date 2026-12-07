"""RSS Feed Fetcher — parses feeds from configured sources."""
from __future__ import annotations

import hashlib
import logging
import re
from datetime import datetime

import feedparser
import httpx
from bs4 import BeautifulSoup
from dateutil import parser as dateparser

from .config import FeedEntry, get_config
from .database import get_session, upsert_article

logger = logging.getLogger(__name__)

_HTTP_TIMEOUT = 20


def _clean_html(raw: str) -> str:
    if not raw:
        return ""
    soup = BeautifulSoup(raw, "html.parser")
    text = soup.get_text(separator=" ", strip=True)
    text = re.sub(r"\s+", " ", text)
    return text[:600]


def _extract_image(entry: dict) -> str:
    if "media_content" in entry:
        for m in entry["media_content"]:
            if m.get("url"):
                return m["url"]
    if "media_thumbnail" in entry:
        for m in entry["media_thumbnail"]:
            if m.get("url"):
                return m["url"]
    if "links" in entry:
        for link in entry["links"]:
            if link.get("type", "").startswith("image"):
                return link.get("href", "")
    summary = entry.get("summary", "") or ""
    img_match = re.search(r'<img[^>]+src=["\']([^"\']+)["\']', summary)
    if img_match:
        return img_match.group(1)
    return ""


def _parse_date(entry: dict) -> datetime | None:
    for field in ("published_parsed", "updated_parsed"):
        t = entry.get(field)
        if t:
            try:
                return datetime(*t[:6])
            except Exception:
                pass
    for field in ("published", "updated"):
        s = entry.get(field)
        if s:
            try:
                return dateparser.parse(s, fuzzy=True)
            except Exception:
                pass
    return None


def _make_guid(entry: dict, feed_url: str) -> str:
    raw = entry.get("id") or entry.get("link") or entry.get("title", "")
    return hashlib.sha256(f"{feed_url}:{raw}".encode()).hexdigest()[:64]


def fetch_feed(feed: FeedEntry, category: str) -> int:
    new_count = 0
    try:
        with httpx.Client(timeout=_HTTP_TIMEOUT, follow_redirects=True) as client:
            resp = client.get(feed.url, headers={"User-Agent": "NoticiasIA/1.0"})
            resp.raise_for_status()

        parsed = feedparser.parse(resp.content)

        session = get_session()
        try:
            for entry in parsed.entries[:50]:
                guid = _make_guid(entry, feed.url)
                pub = _parse_date(entry)
                summary_raw = entry.get("summary") or entry.get("description") or ""
                summary = _clean_html(summary_raw)
                title = entry.get("title", "Sem título").strip()
                link = entry.get("link", feed.url)
                image = _extract_image(entry)

                article = {
                    "guid": guid,
                    "title": title,
                    "summary": summary,
                    "url": link,
                    "source_name": feed.name,
                    "source_icon": feed.icon,
                    "category": category,
                    "published_at": pub,
                    "image_url": image,
                }
                if upsert_article(session, article):
                    new_count += 1
        finally:
            session.close()

    except Exception as e:
        logger.warning(f"Feed error [{feed.name}]: {e}")

    return new_count


def fetch_all_feeds() -> dict:
    config = get_config()
    result = {"total_new": 0, "by_category": {}, "errors": []}

    for category, feeds in config.feeds.items():
        cat_new = 0
        for feed in feeds:
            try:
                n = fetch_feed(feed, category)
                cat_new += n
            except Exception as e:
                result["errors"].append(f"{feed.name}: {e}")
                logger.error(f"Fetch failed [{feed.name}]: {e}")
        result["by_category"][category] = cat_new
        result["total_new"] += cat_new

    logger.info(
        f"Fetch complete: {result['total_new']} new articles "
        f"({result['by_category']})"
    )
    return result
