"""
Конфігурація AI content-planner.

Усі значення можна перевизначити через .env.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass


ROOT = Path(__file__).resolve().parent.parent


def _get_int(name: str, default: int) -> int:
    value = os.getenv(name)
    return int(value) if value else default


def _get_float(name: str, default: float) -> float:
    value = os.getenv(name)
    return float(value) if value else default


def _path(name: str, default: Path) -> Path:
    value = (os.getenv(name) or "").strip()
    return Path(value) if value else default


@dataclass(frozen=True)
class Settings:
    openai_api_key: str = os.getenv("OPENAI_API_KEY", "")
    text_model: str = os.getenv("AI_TEXT_MODEL", "gpt-4.1")
    image_model: str = os.getenv("AI_IMAGE_MODEL", "gpt-image-2.6-flare")
    image_quality: str = os.getenv("AI_IMAGE_QUALITY", "medium")
    image_size: str = os.getenv("AI_IMAGE_SIZE", "1088x1360")

    approval_group_id: int = _get_int("APPROVAL_GROUP_ID", -1005676001585)
    channel_id: int = _get_int("CHANNEL_ID", -1005834803796)

    channel_username: str = os.getenv("CHANNEL_USERNAME", "Buy_Official_Ukraine")
    bot_username: str = os.getenv("BOT_USERNAME", "Buy_Official_Ukraine_bot")

    newsroom_rss_url: str = os.getenv(
        "APPLE_NEWSROOM_RSS", "https://www.apple.com/newsroom/rss-feed.rss"
    )
    newsroom_page_url: str = os.getenv("APPLE_NEWSROOM_PAGE", "https://www.apple.com/newsroom/")
    newsroom_poll_interval_minutes: int = _get_int("NEWSROOM_POLL_MINUTES", 180)
    newsroom_max_age_days: int = _get_int("NEWSROOM_MAX_AGE_DAYS", 14)
    newsroom_drafts_per_poll: int = _get_int("NEWSROOM_DRAFTS_PER_POLL", 2)

    post_min_chars: int = _get_int("POST_MIN_CHARS", 800)
    post_max_chars: int = _get_int("POST_MAX_CHARS", 1000)
    min_hours_between_posts: float = _get_float("MIN_HOURS_BETWEEN_POSTS", 3.0)

    utm_source: str = "telegram"
    utm_medium: str = "channel"

    db_path: Path = _path("AI_CONTENT_DB_PATH", ROOT / "database" / "ai_content.sqlite3")
    media_dir: Path = _path("AI_CONTENT_MEDIA_DIR", ROOT / "Content" / "ai_content_media")

    timezone: str = os.getenv("CHANNEL_TIMEZONE", "Europe/Kyiv")

    def ai_ready(self) -> bool:
        return bool(self.openai_api_key.strip())


settings = Settings()
settings.db_path.parent.mkdir(parents=True, exist_ok=True)
settings.media_dir.mkdir(parents=True, exist_ok=True)

PARTNERS_LIST_URL_TEMPLATE = (
    "https://t.me/{bot}?start=partners"
    "&utm_source={src}&utm_medium={med}&utm_campaign={rubric}"
)


def partners_link(rubric_hashtag: str) -> str:
    return PARTNERS_LIST_URL_TEMPLATE.format(
        bot=settings.bot_username,
        src=settings.utm_source,
        med=settings.utm_medium,
        rubric=rubric_hashtag.lstrip("#"),
    )
