import asyncio
from html import escape

from aiogram import F, Router, types
from aiogram.enums import ChatType
from aiogram.fsm.context import FSMContext
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, LinkPreviewOptions

from ai_content.pipeline import AiContentNotReady, create_news_draft_for_url, create_news_drafts
from ai_content.scheduler import last_newsroom_poll_at, mark_newsroom_polled
from ai_content.sources.newsroom import preview_newsroom_feed
from utils.admin_ui import answer_admin, safe_edit
from utils.filters import IsAdmin, IsPrivateCallback
from utils.loader import bot

router = Router()
router.message.filter(F.chat.type == ChatType.PRIVATE)
router.callback_query.filter(IsPrivateCallback())

PARSER_TEXTS = {"📰 Парсинг", "Парсинг"}
_PREVIEWS: dict[int, list[dict]] = {}


def _short_title(title: str, limit: int = 42) -> str:
    cleaned = " ".join((title or "").split())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 1].rstrip() + "…"


def parser_keyboard(items: list[dict] | None = None) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(text="🔎 Розібрати стрічку", callback_data="prs:scan"),
            InlineKeyboardButton(text="▶️ Запустити парсер", callback_data="prs:run"),
        ]
    ]
    for index, item in enumerate(items or []):
        if item.get("status") != "new":
            continue
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"Взяти: {_short_title(item['title'], 28)}",
                    callback_data=f"prs:take:{index}",
                )
            ]
        )
    rows.append([InlineKeyboardButton(text="🔄 Оновити", callback_data="prs:status")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def parser_status_text(items: list[dict] | None = None) -> str:
    last = last_newsroom_poll_at()
    last_text = last.strftime("%d.%m.%Y о %H:%M") if last else "ще не було"
    lines = [
        "<b>Парсинг Apple Newsroom</b>",
        f"Остання перевірка: {last_text}",
        "Парсер читає офіційну стрічку, відсікає вже бачені й застарілі статті "
        "і може одразу зібрати чернетки українською.",
    ]
    if items is None:
        lines.append("\nНатисніть «Розібрати стрічку», щоб побачити, що зараз є на сайті Apple.")
        return "\n".join(lines)

    counts = {"new": 0, "stale": 0}
    for item in items:
        if item["status"] == "new":
            counts["new"] += 1
        elif item["status"] == "stale":
            counts["stale"] += 1
    seen = len(items) - counts["new"] - counts["stale"]
    lines.extend(
        [
            "",
            f"У стрічці: {len(items)} · нових: {counts['new']} · "
            f"вже оброблені: {seen} · застарілі: {counts['stale']}",
            "",
            "<b>Останні статті</b>",
        ]
    )
    if not items:
        lines.append("Стрічка зараз порожня.")
        return "\n".join(lines)

    for item in items:
        published = ""
        if item.get("published_at"):
            published = item["published_at"].strftime("%d.%m")
        title = escape(_short_title(item["title"], 64))
        stamp = f"{published} · " if published else ""
        lines.append(f"• {stamp}{title} — {escape(item['label'])}")
    if counts["new"]:
        lines.append("\nНову статтю можна взяти окремою кнопкою або запустити парсер одразу для всіх свіжих.")
    else:
        lines.append("\nНових статей для чернеток зараз немає.")
    return "\n".join(lines)


async def _show_parser(target, user_id: int, items: list[dict] | None = None) -> None:
    if items is not None:
        _PREVIEWS[user_id] = items
    current = items if items is not None else _PREVIEWS.get(user_id)
    await safe_edit(
        target,
        parser_status_text(current),
        parser_keyboard(current),
    )


@router.message(IsAdmin(), F.text.in_(PARSER_TEXTS))
async def parser_panel(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer(
        parser_status_text(_PREVIEWS.get(message.from_user.id)),
        reply_markup=parser_keyboard(_PREVIEWS.get(message.from_user.id)),
        parse_mode="HTML",
        link_preview_options=LinkPreviewOptions(is_disabled=True),
    )


@router.callback_query(IsAdmin(), F.data == "prs:status")
async def refresh_parser(callback: types.CallbackQuery):
    await callback.answer("Оновлено")
    await _show_parser(callback, callback.from_user.id)


@router.callback_query(IsAdmin(), F.data == "prs:scan")
async def scan_parser(callback: types.CallbackQuery):
    await callback.answer("Розбираю стрічку Apple Newsroom")
    try:
        items = await asyncio.to_thread(preview_newsroom_feed)
    except Exception:
        await answer_admin(callback, "Не вдалося розібрати стрічку Apple Newsroom. Дивіться логи бота.")
        return
    await _show_parser(callback, callback.from_user.id, items)


@router.callback_query(IsAdmin(), F.data == "prs:run")
async def run_parser(callback: types.CallbackQuery):
    await callback.answer("Запускаю парсер")
    try:
        ids = await create_news_drafts(bot, limit=5)
        mark_newsroom_polled()
        items = await asyncio.to_thread(preview_newsroom_feed)
    except AiContentNotReady as exc:
        await answer_admin(callback, str(exc))
        return
    except Exception:
        await answer_admin(callback, "Не вдалося запустити парсер. Дивіться логи бота.")
        return
    if ids:
        created = ", ".join(f"#{post_id}" for post_id in ids)
        text = f"Парсер створив чернетки {created}. Вони вже в групі підтвердження."
    else:
        text = "Парсер не знайшов нових релевантних статей для чернеток."
    await answer_admin(callback, text)
    await _show_parser(callback, callback.from_user.id, items)


@router.callback_query(IsAdmin(), F.data.startswith("prs:take:"))
async def take_article(callback: types.CallbackQuery):
    items = _PREVIEWS.get(callback.from_user.id) or []
    try:
        index = int(callback.data.split(":")[-1])
        item = items[index]
    except (ValueError, IndexError):
        await callback.answer("Спочатку розберіть стрічку ще раз", show_alert=True)
        return
    if item.get("status") != "new":
        await callback.answer("Ця стаття вже оброблена", show_alert=True)
        return

    await callback.answer("Збираю чернетку")
    try:
        post_id = await create_news_draft_for_url(bot, item["url"])
        refreshed = await asyncio.to_thread(preview_newsroom_feed)
    except AiContentNotReady as exc:
        await answer_admin(callback, str(exc))
        return
    except Exception as exc:
        await answer_admin(callback, f"Не вдалося взяти статтю: {exc}")
        return
    if post_id is None:
        await answer_admin(callback, "Статтю пропущено: вона не підійшла для каналу.")
    else:
        await answer_admin(callback, f"Чернетку #{post_id} надіслано в групу підтвердження.")
    await _show_parser(callback, callback.from_user.id, refreshed)
