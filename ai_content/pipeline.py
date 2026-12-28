"""
Зв'язує генератор, зображення, сховище і надсилання на підтвердження.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Optional

from aiogram import Bot

from .approval import send_for_approval
from .config import settings
from .generator import generate_rubric_post, generate_news_post, GeneratedPost
from .images import resolve_image
from .media_paths import store_image_path
from .sources.newsroom import (
    NewsroomArticle,
    enrich_with_page_content,
    fetch_latest_articles,
    get_fresh_unseen_articles,
)
from .storage import storage

logger = logging.getLogger(__name__)


class AiContentNotReady(RuntimeError):
    pass


def ensure_ai_ready() -> None:
    if not settings.ai_ready():
        raise AiContentNotReady("OPENAI_API_KEY не заданий — додайте його в .env")


async def _dispatch(bot: Bot, post: GeneratedPost, newsroom_image_url: Optional[str] = None) -> int:
    image_path, image_kind = await asyncio.to_thread(
        resolve_image, post, newsroom_image_url
    )

    post_id = storage.create_pending_post(
        rubric_key=post.rubric_key,
        hashtag=post.hashtag,
        text=post.text,
        image_path=store_image_path(image_path),
        image_kind=image_kind,
        source_url=post.source_url,
        meta={
            "topic": post.topic,
            "image_brief": post.image_brief,
            "card_title": post.card_title,
        },
    )
    storage.record_topic(post.rubric_key, post.topic)
    await send_for_approval(bot, post_id)
    logger.info("Чернетку #%s (%s) надіслано на підтвердження", post_id, post.hashtag)
    return post_id


async def create_rubric_draft(bot: Bot, rubric_key: str, topic_hint: Optional[str] = None) -> int:
    ensure_ai_ready()
    post = await asyncio.to_thread(generate_rubric_post, rubric_key, topic_hint)
    return await _dispatch(bot, post)


async def _draft_article(bot: Bot, article: NewsroomArticle) -> int | None:
    try:
        result = await asyncio.to_thread(generate_news_post, article)
    except Exception:
        logger.exception("Не вдалося згенерувати пост за статтею %s", article.url)
        return None
    if result.post is None:
        storage.mark_article_seen(article.url, reason=result.skip_reason or "skipped")
        logger.info("Newsroom пропущено: %s (%s)", article.title, result.skip_reason)
        return None
    post_id = await _dispatch(bot, result.post, newsroom_image_url=article.image_url)
    storage.mark_article_seen(article.url, reason="drafted")
    return post_id


async def create_news_drafts(bot: Bot, limit: int | None = None) -> list[int]:
    ensure_ai_ready()
    limit = settings.newsroom_drafts_per_poll if limit is None else limit
    articles: list[NewsroomArticle] = await asyncio.to_thread(get_fresh_unseen_articles, limit)
    created_ids: list[int] = []
    for article in articles:
        post_id = await _draft_article(bot, article)
        if post_id is not None:
            created_ids.append(post_id)
    return created_ids


async def create_news_draft_for_url(bot: Bot, url: str) -> int | None:
    ensure_ai_ready()
    articles = await asyncio.to_thread(fetch_latest_articles, 20)
    article = next((item for item in articles if item.url == url), None)
    if article is None:
        raise RuntimeError("Цієї статті вже немає в стрічці Apple Newsroom")
    article = await asyncio.to_thread(enrich_with_page_content, article)
    return await _draft_article(bot, article)
