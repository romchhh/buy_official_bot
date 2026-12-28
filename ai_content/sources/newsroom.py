"""
Клієнт Apple Newsroom: https://www.apple.com/newsroom/

Офіційна стрічка зараз віддає Atom, не класичний RSS. Модуль читає її,
відсікає вже бачені й застарілі матеріали, відкриває сторінку статті
і забирає офіційне фото та короткий витяг для фактчеку.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional
from urllib.parse import urljoin

import feedparser
import httpx
from bs4 import BeautifulSoup

from ..config import settings
from ..storage import storage

logger = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (compatible; KupuyOfitsiyneContentBot/1.0; "
        "+https://t.me/Buy_Official_Ukraine)"
    )
}


@dataclass
class NewsroomArticle:
    title: str
    url: str
    summary: str
    published_at: Optional[datetime]
    image_url: Optional[str] = None
    body_excerpt: Optional[str] = None
    category: Optional[str] = None


def _http_get(url: str, timeout: float = 20) -> httpx.Response:
    response = httpx.get(url, headers=HEADERS, timeout=timeout, follow_redirects=True)
    response.raise_for_status()
    return response


def _entry_datetime(entry) -> Optional[datetime]:
    parsed = getattr(entry, "published_parsed", None) or getattr(entry, "updated_parsed", None)
    if not parsed:
        return None
    return datetime(*parsed[:6], tzinfo=timezone.utc)


def _entry_summary(entry) -> str:
    raw = getattr(entry, "summary", "") or ""
    if not raw and getattr(entry, "content", None):
        raw = entry.content[0].get("value", "")
    return BeautifulSoup(raw, "html.parser").get_text(" ", strip=True)


def fetch_latest_articles(limit: int = 20) -> list[NewsroomArticle]:
    response = _http_get(settings.newsroom_rss_url)
    feed = feedparser.parse(response.content)
    articles: list[NewsroomArticle] = []
    for entry in feed.entries[:limit]:
        category = None
        tags = getattr(entry, "tags", None) or []
        if tags:
            category = tags[0].get("term")
        articles.append(
            NewsroomArticle(
                title=(entry.get("title") or "").strip(),
                url=(entry.get("link") or "").strip(),
                summary=_entry_summary(entry),
                published_at=_entry_datetime(entry),
                category=category,
            )
        )
    return [article for article in articles if article.title and article.url]


def _usable_image(url: str) -> bool:
    lowered = url.lower()
    return (
        "/newsroom/images/" in lowered
        and "apple-logo" not in lowered
        and "/images/default/" not in lowered
    )


def _article_slug(page_url: str) -> str:
    return page_url.rstrip("/").rsplit("/", 1)[-1].lower()


def _srcset_urls(value: str) -> list[str]:
    urls = []
    for part in (value or "").split(","):
        token = part.strip().split(" ", 1)[0]
        if token:
            urls.append(token)
    return urls


def _best_image(soup: BeautifulSoup, page_url: str) -> Optional[str]:
    slug = _article_slug(page_url)
    candidates: list[str] = []
    for attrs in (
        {"property": "og:image"},
        {"name": "twitter:image"},
        {"property": "twitter:image"},
    ):
        tag = soup.find("meta", attrs=attrs)
        if tag and tag.get("content"):
            candidates.append(urljoin(page_url, tag["content"]))

    for tag in soup.find_all(["img", "source"]):
        for attr in ("src", "data-src", "srcset", "data-srcset"):
            raw = tag.get(attr) or ""
            if not raw:
                continue
            values = _srcset_urls(raw) if "srcset" in attr else [raw]
            for src in values:
                candidates.append(urljoin(page_url, src))

    ranked = []
    seen = set()
    for url in candidates:
        clean = url.split("?", 1)[0]
        if clean in seen or not _usable_image(clean) or slug not in clean.lower():
            continue
        seen.add(clean)
        score = 0
        if "/article/" in clean:
            score += 3
        if "large_2x" in clean or "landing-big_2x" in clean:
            score += 5
        elif "hero" in clean or ".large." in clean:
            score += 2
        if "/tile/" in clean:
            score += 1
        ranked.append((score, clean))
    if not ranked:
        return None
    ranked.sort(key=lambda item: item[0], reverse=True)
    return ranked[0][1]


def enrich_with_page_content(article: NewsroomArticle) -> NewsroomArticle:
    try:
        response = _http_get(article.url, timeout=15)
    except httpx.HTTPError as exc:
        logger.warning("Не вдалося завантажити статтю Newsroom %s: %s", article.url, exc)
        return article

    soup = BeautifulSoup(response.text, "html.parser")
    article.image_url = _best_image(soup, article.url)

    container = soup.find("article") or soup.find("main") or soup
    paragraphs = [p.get_text(" ", strip=True) for p in container.find_all("p")]
    paragraphs = [p for p in paragraphs if len(p) > 40]
    article.body_excerpt = " ".join(paragraphs[:8])[:2500]
    if not article.summary and paragraphs:
        article.summary = paragraphs[0][:400]
    return article


def _is_fresh(article: NewsroomArticle) -> bool:
    if article.published_at is None:
        return True
    cutoff = datetime.now(timezone.utc) - timedelta(days=settings.newsroom_max_age_days)
    published = article.published_at
    if published.tzinfo is None:
        published = published.replace(tzinfo=timezone.utc)
    return published >= cutoff


STATUS_LABELS = {
    "new": "нова",
    "drafted": "вже в чернетках",
    "test_draft": "вже в чернетках",
    "skipped": "пропущена",
    "stale": "застаріла",
    "seen": "вже оброблена",
}


def preview_newsroom_feed(limit: int = 12) -> list[dict]:
    """Показує стрічку без позначення статей як уже переглянутих."""
    items: list[dict] = []
    for article in fetch_latest_articles(limit=limit):
        reason = storage.article_seen_reason(article.url)
        if reason:
            status = reason
        elif not _is_fresh(article):
            status = "stale"
        else:
            status = "new"
        items.append(
            {
                "title": article.title,
                "url": article.url,
                "published_at": article.published_at,
                "status": status,
                "label": STATUS_LABELS.get(status, status),
            }
        )
    return items


def get_fresh_unseen_articles(limit: int = 5) -> list[NewsroomArticle]:
    fresh: list[NewsroomArticle] = []
    for article in fetch_latest_articles(limit=max(limit * 4, 20)):
        if storage.is_article_seen(article.url):
            continue
        if not _is_fresh(article):
            storage.mark_article_seen(article.url, reason="stale")
            continue
        fresh.append(article)
        if len(fresh) >= limit:
            break
    return [enrich_with_page_content(article) for article in fresh]
