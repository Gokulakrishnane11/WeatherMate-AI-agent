"""Reliable RSS news retrieval and deduplication for International and Indian news."""

from __future__ import annotations

import html
import re
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import requests

IST = ZoneInfo("Asia/Kolkata")
REQUEST_TIMEOUT = 10

INTERNATIONAL_FEEDS: list[tuple[str, str]] = [
    ("BBC World News", "https://feeds.bbci.co.uk/news/world/rss.xml"),
    ("Al Jazeera", "https://www.aljazeera.com/xml/rss/all.xml"),
    ("NPR World", "https://feeds.npr.org/1004/rss.xml"),
]

INDIAN_FEEDS: list[tuple[str, str]] = [
    ("The Hindu", "https://www.thehindu.com/news/national/feeder/default.rss"),
    ("NDTV India", "https://feeds.feedburner.com/ndtvnews-india-news"),
    ("Indian Express", "https://indianexpress.com/section/india/feed/"),
]

_TAG_RE = re.compile(r"<[^>]+>")
_WHITESPACE_RE = re.compile(r"\s+")
_NON_WORD_RE = re.compile(r"[^a-z0-9\s]")
_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "before", "after", "by", "for",
    "from", "has", "have", "in", "into", "is", "it", "its", "of", "on", "or",
    "over", "that", "the", "to", "under", "was", "were", "will", "with",
}


@dataclass
class NewsArticle:
    """Normalized news story retrieved from an RSS/Atom feed."""

    headline: str
    summary: str
    source: str
    published_at: str
    url: str
    category: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class NewsSectionResult:
    """Top stories for a news category plus any availability notice."""

    category: str
    articles: list[NewsArticle]
    notice: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "category": self.category,
            "articles": [a.to_dict() for a in self.articles],
            "notice": self.notice,
        }


def _clean_text(raw: str | None) -> str:
    if not raw:
        return ""
    unescaped = html.unescape(raw)
    stripped = _TAG_RE.sub(" ", unescaped)
    return _WHITESPACE_RE.sub(" ", stripped).strip()


def _truncate_summary(text: str, max_len: int = 220) -> str:
    if len(text) <= max_len:
        return text
    cut = text[:max_len].rsplit(" ", 1)[0].strip()
    return (cut or text[:max_len]).rstrip(".,;:") + "..."


def _parse_published_dt(raw: str | None) -> tuple[datetime | None, str]:
    cleaned = _clean_text(raw)
    if not cleaned:
        return None, "Date unavailable"

    dt: datetime | None = None
    try:
        dt = parsedate_to_datetime(cleaned)
    except (TypeError, ValueError):
        try:
            dt = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
        except ValueError:
            dt = None

    if dt is None:
        return None, cleaned

    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    dt_ist = dt.astimezone(IST)
    return dt.astimezone(timezone.utc), dt_ist.strftime("%Y-%m-%d %H:%M IST")


def _normalize_url(url: str) -> str:
    parsed = urlparse(url.strip())
    netloc = parsed.netloc.lower().removeprefix("www.")
    path = parsed.path.rstrip("/")
    return f"{netloc}{path}"


def _headline_tokens(headline: str) -> set[str]:
    cleaned = _NON_WORD_RE.sub(" ", headline.lower())
    return {t for t in cleaned.split() if len(t) > 1 and t not in _STOPWORDS}


def is_duplicate_article(candidate: NewsArticle, existing: list[NewsArticle]) -> bool:
    """Detect exact URL, exact headline, or high-overlap story duplicates."""
    cand_url = _normalize_url(candidate.url)
    cand_title = _WHITESPACE_RE.sub(" ", candidate.headline.lower()).strip()
    cand_tokens = _headline_tokens(candidate.headline)

    for prev in existing:
        if cand_url and cand_url == _normalize_url(prev.url):
            return True
        prev_title = _WHITESPACE_RE.sub(" ", prev.headline.lower()).strip()
        if cand_title == prev_title:
            return True

        prev_tokens = _headline_tokens(prev.headline)
        if cand_tokens and prev_tokens:
            overlap = cand_tokens & prev_tokens
            union = cand_tokens | prev_tokens
            jaccard = len(overlap) / len(union)
            containment = len(overlap) / min(len(cand_tokens), len(prev_tokens))
            if jaccard >= 0.55 or (len(overlap) >= 3 and containment >= 0.75):
                return True
    return False


def _local_tag(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _child_text(elem: ET.Element, names: tuple[str, ...]) -> str:
    for child in elem:
        if _local_tag(child.tag) in names and child.text:
            return child.text
    return ""


def parse_rss_items(
    xml_bytes: bytes,
    source_name: str,
    category: str,
) -> list[tuple[datetime, int, NewsArticle]]:
    """Parse RSS 2.0 or Atom XML bytes into timestamped NewsArticle tuples."""
    root = ET.fromstring(xml_bytes)
    root_name = _local_tag(root.tag)
    parsed: list[tuple[datetime, int, NewsArticle]] = []

    if root_name == "rss" or root.find(".//item") is not None:
        items = root.findall(".//item")
        for idx, item in enumerate(items):
            headline = _clean_text(_child_text(item, ("title",)))
            url = _clean_text(_child_text(item, ("link",)))
            if not headline or not url or not url.startswith(("http://", "https://")):
                continue

            raw_summary = _clean_text(_child_text(item, ("description", "summary")))
            if raw_summary.lower() == headline.lower():
                raw_summary = ""
            summary = _truncate_summary(raw_summary) if raw_summary else ""

            pub_raw = _child_text(item, ("pubdate", "date", "published", "updated"))
            dt_utc, published_str = _parse_published_dt(pub_raw)
            sort_dt = dt_utc or datetime(1970, 1, 1, tzinfo=timezone.utc)

            parsed.append(
                (
                    sort_dt,
                    idx,
                    NewsArticle(
                        headline=headline,
                        summary=summary,
                        source=source_name,
                        published_at=published_str,
                        url=url,
                        category=category,
                    ),
                )
            )
    elif root_name == "feed":
        for idx, entry in enumerate(root):
            if _local_tag(entry.tag) != "entry":
                continue
            headline = _clean_text(_child_text(entry, ("title",)))
            url = ""
            for child in entry:
                if _local_tag(child.tag) == "link":
                    href = child.attrib.get("href", "").strip()
                    rel = child.attrib.get("rel", "alternate")
                    if href and rel in {"alternate", ""}:
                        url = href
                        break
                    if href and not url:
                        url = href

            if not headline or not url or not url.startswith(("http://", "https://")):
                continue

            raw_summary = _clean_text(_child_text(entry, ("summary", "content")))
            if raw_summary.lower() == headline.lower():
                raw_summary = ""
            summary = _truncate_summary(raw_summary) if raw_summary else ""

            pub_raw = _child_text(entry, ("published", "updated"))
            dt_utc, published_str = _parse_published_dt(pub_raw)
            sort_dt = dt_utc or datetime(1970, 1, 1, tzinfo=timezone.utc)

            parsed.append(
                (
                    sort_dt,
                    idx,
                    NewsArticle(
                        headline=headline,
                        summary=summary,
                        source=source_name,
                        published_at=published_str,
                        url=url,
                        category=category,
                    ),
                )
            )

    return parsed


def fetch_news_from_feeds(
    feeds: list[tuple[str, str]],
    *,
    category: str,
    limit: int = 2,
    exclude_articles: list[NewsArticle] | None = None,
) -> NewsSectionResult:
    """Fetch, sort by recency, and deduplicate up to `limit` stories from RSS feeds."""
    candidates: list[tuple[datetime, int, int, NewsArticle]] = []
    errors: list[str] = []

    for feed_rank, (source_name, feed_url) in enumerate(feeds):
        try:
            resp = requests.get(
                feed_url,
                headers={"User-Agent": "WeatherMate-AI/1.0 (+https://github.com)"},
                timeout=REQUEST_TIMEOUT,
            )
            resp.raise_for_status()
            items = parse_rss_items(resp.content, source_name=source_name, category=category)
            for dt_utc, item_idx, article in items:
                candidates.append((dt_utc, -feed_rank, -item_idx, article))
        except Exception as exc:
            errors.append(f"{source_name} ({type(exc).__name__})")

    # Prefer most recent stories first; preserve feed priority and item order as tie-breakers
    candidates.sort(key=lambda row: (row[0], row[1], row[2]), reverse=True)

    selected: list[NewsArticle] = []
    seen: list[NewsArticle] = list(exclude_articles or [])
    for _, _, _, article in candidates:
        if is_duplicate_article(article, seen):
            continue
        selected.append(article)
        seen.append(article)
        if len(selected) >= limit:
            break

    notice = ""
    if len(selected) < limit:
        label = "international" if category == "international" else "Indian"
        if len(selected) == 0:
            err_detail = f" Feed issues: {', '.join(errors)}." if errors else ""
            notice = f"No valid {label} news stories were available at this time.{err_detail}"
        else:
            notice = (
                f"Only {len(selected)} valid {label} news story was available "
                f"(requested {limit})."
            )

    return NewsSectionResult(category=category, articles=selected, notice=notice)


def fetch_international_news(
    limit: int = 2,
    exclude_articles: list[NewsArticle] | None = None,
) -> NewsSectionResult:
    """Fetch top international headlines from reliable RSS feeds."""
    return fetch_news_from_feeds(
        INTERNATIONAL_FEEDS,
        category="international",
        limit=limit,
        exclude_articles=exclude_articles,
    )


def fetch_indian_news(
    limit: int = 2,
    exclude_articles: list[NewsArticle] | None = None,
) -> NewsSectionResult:
    """Fetch top Indian national headlines from reliable RSS feeds."""
    return fetch_news_from_feeds(
        INDIAN_FEEDS,
        category="indian",
        limit=limit,
        exclude_articles=exclude_articles,
    )


def fetch_daily_news(limit_per_category: int = 2) -> tuple[NewsSectionResult, NewsSectionResult]:
    """Fetch top international and Indian news without cross-category duplicates."""
    intl = fetch_international_news(limit=limit_per_category)
    indian = fetch_indian_news(limit=limit_per_category, exclude_articles=intl.articles)
    return intl, indian
