"""
Чернетка йде в групу підтвердження з питанням і кнопками Так / Ні.
Після «Так» той самий пост публікується в канал.
"""

from __future__ import annotations

import logging
from datetime import datetime
from html import escape
from zoneinfo import ZoneInfo

from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import (
    CallbackQuery,
    FSInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    LinkPreviewOptions,
    Message,
)

from database_functions.admin_db import get_all_admin_ids

from .config import settings
from .formatting import caption_fits, format_post_html, post_keyboard
from .media_paths import resolve_stored_image
from .polls import extract_poll
from .storage import PendingPost, storage

logger = logging.getLogger(__name__)

approval_router = Router(name="ai_content_approval")


def _approval_keyboard(post_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="Так", callback_data=f"post_approve:{post_id}"),
                InlineKeyboardButton(text="Ні", callback_data=f"post_reject:{post_id}"),
            ]
        ]
    )


def _approval_question(post) -> str:
    lines = [
        "Чи підтверджувати пост?",
        f"Рубрика: {post.hashtag}",
    ]
    if post.source_url:
        lines.append(f'Джерело: <a href="{escape(post.source_url, quote=True)}">Apple Newsroom</a>')
    if post.image_kind == "ai_photo":
        lines.append("Картинка: згенероване AI-фото")
    elif post.image_kind == "card":
        lines.append("Картинка: шаблонна картка")
    elif post.image_kind == "newsroom_photo":
        lines.append("Картинка: офіційне фото Apple Newsroom")
    if extract_poll(post.text).poll:
        lines.append("Після фото в канал піде окреме опитування з варіантами.")
    return "\n".join(lines)


def _in_approval_chat(chat_id: int | None) -> bool:
    return chat_id == settings.approval_group_id


def _decision_stamp(callback: CallbackQuery, title: str) -> str:
    who = callback.from_user.full_name if callback.from_user else "учасник групи"
    when = datetime.now(ZoneInfo(settings.timezone)).strftime("%d.%m.%Y о %H:%M")
    return f"{title}\nКоли: {when}\nХто: {who}"


def _can_decide(callback: CallbackQuery) -> bool:
    chat = callback.message.chat if callback.message else None
    if chat and _in_approval_chat(chat.id):
        return True
    return bool(callback.from_user and callback.from_user.id in get_all_admin_ids())


async def send_for_approval(bot: Bot, post_id: int) -> None:
    post = storage.get_post(post_id)
    if post is None:
        logger.error("post_id=%s не знайдено для надсилання на апрув", post_id)
        return
    image_file = resolve_stored_image(post.image_path)
    if image_file is None:
        logger.error("Для поста #%s немає файлу зображення: %s", post_id, post.image_path)
        return

    caption = _publication_caption(post)
    if not caption_fits(caption):
        raise RuntimeError(f"Підпис поста #{post_id} довший за ліміт Telegram і не буде обрізаний")

    post_message: Message = await bot.send_photo(
        chat_id=settings.approval_group_id,
        photo=FSInputFile(image_file),
        caption=caption,
        parse_mode="HTML",
        reply_markup=post_keyboard(post),
    )
    await _send_poll_if_needed(bot, settings.approval_group_id, post, post_message.message_id)
    confirm_message = await bot.send_message(
        chat_id=settings.approval_group_id,
        text=_approval_question(post),
        parse_mode="HTML",
        link_preview_options=LinkPreviewOptions(is_disabled=True),
        reply_markup=_approval_keyboard(post_id),
        reply_to_message_id=post_message.message_id,
    )

    storage.set_approval_message(post_id, confirm_message.chat.id, confirm_message.message_id)
    storage.update_meta(post_id, post_message_id=post_message.message_id)


async def _mark_approval_message(callback: CallbackQuery, new_text: str) -> None:
    if callback.message is None:
        return
    try:
        if callback.message.photo:
            await callback.message.edit_caption(caption=new_text[:1024], reply_markup=None)
        else:
            await callback.message.edit_text(
                text=new_text,
                reply_markup=None,
                link_preview_options=LinkPreviewOptions(is_disabled=True),
            )
    except Exception:
        logger.exception("Не вдалося відредагувати повідомлення підтвердження")


def _publication_caption(post: PendingPost) -> str:
    parts = extract_poll(post.text)
    return format_post_html(parts.caption_text, post.rubric_key)


async def _send_poll_if_needed(bot: Bot, chat_id: int, post: PendingPost, reply_to_message_id: int) -> None:
    poll = extract_poll(post.text).poll
    if poll is None:
        return
    await bot.send_poll(
        chat_id=chat_id,
        question=poll.question,
        options=poll.options,
        is_anonymous=True,
        reply_to_message_id=reply_to_message_id,
    )


async def publish_post(bot: Bot, post_id: int) -> int:
    post = storage.get_post(post_id)
    image_file = resolve_stored_image(post.image_path if post else None)
    if post is None or image_file is None:
        raise RuntimeError("Пост або зображення не знайдено")

    caption = _publication_caption(post)
    if not caption_fits(caption):
        raise RuntimeError("Підпис поста довший за ліміт Telegram і не буде обрізаний")

    published = await bot.send_photo(
        chat_id=settings.channel_id,
        photo=FSInputFile(image_file),
        caption=caption,
        parse_mode="HTML",
        reply_markup=post_keyboard(post),
    )
    await _send_poll_if_needed(bot, settings.channel_id, post, published.message_id)
    return published.message_id


@approval_router.callback_query(F.data.startswith("post_approve:"))
async def on_approve(callback: CallbackQuery, bot: Bot) -> None:
    if not _can_decide(callback):
        await callback.answer("Підтверджувати пости можна лише в групі контент-плану.", show_alert=True)
        return

    post_id = int(callback.data.split(":", 1)[1])
    post = storage.get_post(post_id)
    if post is None:
        await callback.answer("Пост не знайдено.", show_alert=True)
        return
    if not storage.claim_status(post_id, "pending", "publishing", decided_by=callback.from_user.id):
        current = storage.get_post(post_id)
        status = current.status if current else "невідомий"
        await callback.answer(f"Цей пост вже має статус: {status}", show_alert=True)
        return

    try:
        published_id = await publish_post(bot, post_id)
    except Exception as exc:
        logger.exception("Не вдалося опублікувати пост %s в канал", post_id)
        storage.set_status(post_id, "pending")
        await callback.answer(f"Помилка публікації: {exc}", show_alert=True)
        return

    storage.set_status(post_id, "published", published_message_id=published_id, decided_by=callback.from_user.id)
    await _mark_approval_message(callback, _decision_stamp(callback, "✅ Опубліковано в каналі"))
    await callback.answer("Опубліковано")


@approval_router.callback_query(F.data.startswith("post_reject:"))
async def on_reject(callback: CallbackQuery) -> None:
    if not _can_decide(callback):
        await callback.answer("Відхиляти пости можна лише в групі контент-плану.", show_alert=True)
        return

    post_id = int(callback.data.split(":", 1)[1])
    post = storage.get_post(post_id)
    if post is None:
        await callback.answer("Пост не знайдено.", show_alert=True)
        return
    if not storage.claim_status(post_id, "pending", "rejected", decided_by=callback.from_user.id):
        current = storage.get_post(post_id)
        status = current.status if current else "невідомий"
        await callback.answer(f"Цей пост вже має статус: {status}", show_alert=True)
        return

    await _mark_approval_message(callback, _decision_stamp(callback, "❌ Відхилено"))
    await callback.answer("Відхилено")


def _allowed_manual_chat(message: Message) -> bool:
    if message.chat.id == settings.approval_group_id:
        return True
    return bool(
        message.chat.type == "private"
        and message.from_user
        and message.from_user.id in get_all_admin_ids()
    )


@approval_router.message(Command("generate_now"))
async def cmd_generate_now(message: Message, command: CommandObject, bot: Bot) -> None:
    from .pipeline import AiContentNotReady, create_news_drafts, create_rubric_draft

    if not _allowed_manual_chat(message):
        return

    raw = (command.args or "").strip()
    if not raw:
        await message.reply(
            "Формат: /generate_now <рубрика> [тема]\n"
            "Або /generate_now news — одразу перевірити Apple Newsroom.\n"
            "Рубрики: ecosystem, lifehack, accessories, news, official, facts, "
            "shot_on_iphone, second_life, reader_questions, promo, interactive"
        )
        return

    parts = raw.split(maxsplit=1)
    rubric_key = parts[0].strip().lower()
    topic_hint = parts[1].strip() if len(parts) > 1 else None

    try:
        if rubric_key == "news":
            ids = await create_news_drafts(bot)
            await message.reply(
                f"Перевірив Apple Newsroom, створив чернеток: {len(ids)}" if ids
                else "Нових релевантних статей в Apple Newsroom не знайшов."
            )
            return
        post_id = await create_rubric_draft(bot, rubric_key, topic_hint=topic_hint)
    except AiContentNotReady as exc:
        await message.reply(str(exc))
        return
    except KeyError:
        await message.reply(f"Невідома рубрика: {rubric_key}")
        return
    except Exception:
        logger.exception("Ручна генерація не вдалася")
        await message.reply("Не вдалося згенерувати пост. Деталі в логах бота.")
        return

    await message.reply(f"Чернетку #{post_id} надіслано на підтвердження.")
