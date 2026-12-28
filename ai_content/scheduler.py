"""
Планувальник тижневого ритму і регулярної перевірки Apple Newsroom.
"""

from __future__ import annotations

import logging
import json
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from aiogram import Bot
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from .config import settings
from .pipeline import AiContentNotReady, create_news_drafts, create_rubric_draft
from .rubrics import WEEKLY_SCHEDULE, rubric_for_slot

logger = logging.getLogger(__name__)

_scheduler: AsyncIOScheduler | None = None
_STATE_PATH = settings.db_path.parent / "ai_content_state.json"


def _read_state() -> dict:
    if not _STATE_PATH.exists():
        return {}
    try:
        return json.loads(_STATE_PATH.read_text())
    except Exception:
        return {}


def _write_state(**updates) -> None:
    state = _read_state()
    state.update(updates)
    _STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    _STATE_PATH.write_text(json.dumps(state, ensure_ascii=False))


def mark_newsroom_polled() -> None:
    _write_state(last_newsroom_poll=time.time())


def last_newsroom_poll_at() -> datetime | None:
    last = float(_read_state().get("last_newsroom_poll") or 0)
    if not last:
        return None
    return datetime.fromtimestamp(last, ZoneInfo(settings.timezone))


def _newsroom_next_run() -> datetime:
    now = datetime.now(ZoneInfo(settings.timezone))
    last = float(_read_state().get("last_newsroom_poll") or 0)
    elapsed = time.time() - last
    wait = settings.newsroom_poll_interval_minutes * 60
    if last and elapsed < wait:
        return now + timedelta(seconds=max(30, wait - elapsed))
    return now


async def _run_scheduled_slot(bot: Bot, weekday: int, time_str: str) -> None:
    iso_week = datetime.now(ZoneInfo(settings.timezone)).isocalendar().week
    rubric = rubric_for_slot(weekday, time_str, iso_week)
    if rubric is None:
        logger.warning("Немає рубрики для слоту weekday=%s time=%s", weekday, time_str)
        return
    if not settings.ai_ready():
        logger.warning("Пропускаю слот %s: немає OPENAI_API_KEY", rubric.key)
        return
    try:
        await create_rubric_draft(bot, rubric.key)
    except Exception:
        logger.exception("Помилка генерації запланованого поста %s", rubric.key)


async def _run_newsroom_poll(bot: Bot) -> None:
    if not settings.ai_ready():
        logger.warning("Пропускаю опитування Newsroom: немає OPENAI_API_KEY")
        return
    try:
        created = await create_news_drafts(bot)
        mark_newsroom_polled()
        if created:
            logger.info("Створено %s чернеток #новини за свіжими статтями", len(created))
        else:
            logger.info("Apple Newsroom: нових релевантних статей немає")
    except AiContentNotReady:
        logger.warning("Пропускаю опитування Newsroom: немає OPENAI_API_KEY")
    except Exception:
        logger.exception("Помилка опитування Apple Newsroom")


def setup_scheduler(bot: Bot) -> AsyncIOScheduler:
    global _scheduler
    if _scheduler and _scheduler.running:
        return _scheduler

    scheduler = AsyncIOScheduler(timezone=settings.timezone)

    seen_slots = set()
    for weekday, time_str, _rubric_key in WEEKLY_SCHEDULE:
        if (weekday, time_str) in seen_slots:
            continue
        seen_slots.add((weekday, time_str))
        hour, minute = map(int, time_str.split(":"))
        scheduler.add_job(
            _run_scheduled_slot,
            trigger=CronTrigger(day_of_week=weekday, hour=hour, minute=minute),
            kwargs={"bot": bot, "weekday": weekday, "time_str": time_str},
            id=f"rubric_slot_{weekday}_{time_str}",
            misfire_grace_time=1800,
            replace_existing=True,
        )

    scheduler.add_job(
        _run_newsroom_poll,
        trigger="interval",
        minutes=settings.newsroom_poll_interval_minutes,
        kwargs={"bot": bot},
        id="newsroom_poll",
        next_run_time=_newsroom_next_run(),
        misfire_grace_time=300,
        replace_existing=True,
    )

    scheduler.start()
    _scheduler = scheduler
    logger.info(
        "AI content scheduler запущено: %s слотів рубрик + опитування Newsroom кожні %s хв",
        len(seen_slots),
        settings.newsroom_poll_interval_minutes,
    )
    for line in next_jobs_summary():
        logger.info("Наступний запуск %s", line)
    return scheduler


def shutdown_scheduler() -> None:
    global _scheduler
    if _scheduler and _scheduler.running:
        _scheduler.shutdown(wait=False)
    _scheduler = None


def next_jobs_summary() -> list[str]:
    if not _scheduler:
        return []
    lines = []
    for job in _scheduler.get_jobs():
        nxt = job.next_run_time.strftime("%d.%m %H:%M") if job.next_run_time else "—"
        lines.append(f"{job.id}: {nxt}")
    return lines
