import logging

from aiogram import F, Router, types
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InlineQueryResultArticle,
    InputTextMessageContent,
)

from handlers.client_handlers.client_handlers import show_card
from utils.inline_catalog import (
    clean_inline_title,
    filter_items,
    inline_description,
    items_for_inline,
    parse_inline_query,
    public_thumb,
)

router = Router()
PAGE = 40
MARK = "\u2063"
logger = logging.getLogger("buyofficial")


def result_id(kind: str, key: str, idx: int) -> str:
    return f"{kind}:{key}:{idx}"[:64]


def inline_markup(kind: str, item: dict) -> InlineKeyboardMarkup | None:
    url = (item.get("url") or "").strip()
    if not url.startswith("http"):
        return None
    labels = {
        "online": "🛒 До покупок",
        "trdon": "🔗 Сайт",
        "life": "🔗 Детальніше",
        "news": "🔗 Детальніше",
        "faq": "🔗 Детальніше",
    }
    label = labels.get(kind)
    if not label:
        return None
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=label, url=url)]])


@router.inline_query()
async def inline_catalog(query: types.InlineQuery):
    parsed = parse_inline_query(query.query)
    if not parsed:
        await query.answer(
            [],
            cache_time=1,
            is_personal=True,
            switch_pm_text="Відкрити меню бота",
            switch_pm_parameter="menu",
        )
        return

    kind, key, search = parsed
    items = items_for_inline(kind, key)
    matched = filter_items(items, kind, search)
    try:
        offset = int(query.offset or 0)
    except ValueError:
        offset = 0
    chunk = matched[offset:offset + PAGE]
    results = []
    plain_results = []
    for idx, item in chunk:
        title = clean_inline_title(item, kind)
        description = inline_description(item, kind)
        thumb = public_thumb(item)
        markup = inline_markup(kind, item)
        content = InputTextMessageContent(
            message_text=f"{MARK}{kind}:{key}:{idx}{MARK}{title}",
        )
        plain_results.append(
            InlineQueryResultArticle(
                id=result_id(kind, key, idx),
                title=title,
                description=description or None,
                input_message_content=content,
                reply_markup=markup,
            )
        )
        article = {
            "id": result_id(kind, key, idx),
            "title": title,
            "description": description or None,
            "input_message_content": content,
            "reply_markup": markup,
        }
        if thumb:
            article["thumbnail_url"] = thumb
            article["thumbnail_width"] = 96
            article["thumbnail_height"] = 96
        results.append(InlineQueryResultArticle(**article))
    next_offset = str(offset + PAGE) if offset + PAGE < len(matched) else None
    logger.info("Inline query %r: %s карток", query.query, len(results))
    try:
        await query.answer(results, cache_time=5, is_personal=True, next_offset=next_offset)
    except TelegramBadRequest:
        logger.exception("Inline-картки з фото не прийняті, повтор без мініатюр")
        await query.answer(plain_results, cache_time=5, is_personal=True, next_offset=next_offset)


@router.message(F.via_bot, F.text.startswith(MARK))
async def inline_card_chosen(message: types.Message):
    payload = (message.text or "").split(MARK)
    if len(payload) < 3:
        return
    parts = payload[1].split(":")
    if len(parts) != 3 or not parts[2].isdigit():
        return
    kind, key, idx = parts[0], parts[1], int(parts[2])
    try:
        await message.delete()
    except Exception:
        pass
    await show_card(message, kind, key, idx)
