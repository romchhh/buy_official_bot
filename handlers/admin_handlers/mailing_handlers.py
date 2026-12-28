import asyncio
import logging

from aiogram import F, Router, types
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InaccessibleMessage, InlineKeyboardMarkup

from Content.texts import mailing_text
from database_functions.admin_db import get_all_user_ids
from keyboards.admin_keyboards import (
    back_mailing_keyboard,
    confirm_mailing,
    create_post,
    get_broadcast_keyboard,
    post_keyboard,
    publish_post,
)
from states.admin_states import Mailing
from utils.admin_functions import format_message_text, parse_url_buttons
from utils.filters import IsAdmin, IsPrivateCallback
from utils.loader import bot
from utils.premium_emojis import back_button

router = Router()
router.message.filter(F.chat.type == ChatType.PRIVATE)
router.callback_query.filter(IsPrivateCallback())
logger = logging.getLogger("buyofficial")


def accessible_message(callback: CallbackQuery):
    message = callback.message
    if message is None or isinstance(message, InaccessibleMessage):
        return None
    return message


async def send_to_admin(callback: CallbackQuery, text: str, reply_markup=None, parse_mode: str | None = "HTML"):
    message = accessible_message(callback)
    if message is not None:
        return await message.answer(text, reply_markup=reply_markup, parse_mode=parse_mode)
    return await bot.send_message(
        callback.from_user.id,
        text,
        reply_markup=reply_markup,
        parse_mode=parse_mode,
    )


async def edit_or_send(callback: CallbackQuery, text: str, reply_markup=None, parse_mode: str | None = "HTML"):
    message = accessible_message(callback)
    if message is not None:
        try:
            if message.photo or message.video or message.document:
                return await message.answer(text, reply_markup=reply_markup, parse_mode=parse_mode)
            return await message.edit_text(text, reply_markup=reply_markup, parse_mode=parse_mode)
        except TelegramBadRequest as exc:
            if "message is not modified" in str(exc).lower():
                return None
    elif callback.inline_message_id:
        try:
            return await bot.edit_message_text(
                text,
                inline_message_id=callback.inline_message_id,
                reply_markup=reply_markup,
                parse_mode=parse_mode,
            )
        except TelegramBadRequest as exc:
            if "message is not modified" in str(exc).lower():
                return None
    return await send_to_admin(callback, text, reply_markup, parse_mode)


async def draft(state: FSMContext) -> dict:
    data = await state.get_data()
    return {
        "content": data.get("mail_content") or "",
        "media": data.get("mail_media"),
        "media_type": data.get("mail_media_type"),
        "url_buttons": data.get("mail_urls") or [],
        "bell": data.get("mail_bell", 0),
    }


async def show_draft(target: types.Message | CallbackQuery, state: FSMContext):
    data = await draft(state)
    markup = create_post(data)
    text = data["content"] or " "
    chat_id = target.from_user.id if isinstance(target, CallbackQuery) else target.chat.id
    caption = data["content"] or None
    parse_mode = "HTML" if data["content"] else None
    if data["media"] and data["media_type"] == "photo":
        await bot.send_photo(chat_id, data["media"], caption=caption, parse_mode=parse_mode, reply_markup=markup)
    elif data["media"] and data["media_type"] == "video":
        await bot.send_video(chat_id, data["media"], caption=caption, parse_mode=parse_mode, reply_markup=markup)
    elif data["media"] and data["media_type"] == "document":
        await bot.send_document(chat_id, data["media"], caption=caption, parse_mode=parse_mode, reply_markup=markup)
    else:
        await bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=markup)


@router.message(IsAdmin(), F.text.in_({"Розсилка", "📣 Розсилка"}))
async def create_mailing(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer(mailing_text, parse_mode="HTML", reply_markup=get_broadcast_keyboard())


@router.callback_query(IsAdmin(), F.data == "create_post")
async def process_channel_selection(callback_query: CallbackQuery, state: FSMContext):
    await state.clear()
    await state.set_state(Mailing.content)
    await callback_query.answer()
    await edit_or_send(
        callback_query,
        "Надішліть текст, фото, відео або документ для розсилки.",
        InlineKeyboardMarkup(inline_keyboard=[[back_button("back_to_posts")]]),
        parse_mode=None,
    )


@router.message(IsAdmin(), Mailing.content)
async def handle_content(message: types.Message, state: FSMContext):
    media_info = None
    media_type = None
    html_content = format_message_text(message)

    if message.content_type == "text":
        if not html_content:
            await message.answer("Надішліть текст або медіа для розсилки.")
            return
    elif message.content_type == "photo":
        media_info = message.photo[-1].file_id
        media_type = "photo"
    elif message.content_type == "video":
        media_info = message.video.file_id
        media_type = "video"
    elif message.content_type == "document":
        media_info = message.document.file_id
        media_type = "document"
    else:
        await message.answer("Підтримуються текст, фото, відео або документ.")
        return

    await state.update_data(
        mail_content=html_content,
        mail_media=media_info,
        mail_media_type=media_type,
        mail_urls=[],
        mail_bell=0,
    )
    await state.set_state(None)
    await show_draft(message, state)


@router.callback_query(IsAdmin(), F.data == "media_")
async def handle_media(callback_query: types.CallbackQuery, state: FSMContext):
    await state.set_state(Mailing.media)
    await callback_query.answer()
    await send_to_admin(callback_query, "Надішліть фото, відео або документ.", back_mailing_keyboard(), parse_mode=None)


@router.message(IsAdmin(), Mailing.media)
async def handle_media_content(message: types.Message, state: FSMContext):
    media_info = None
    media_type = None
    if message.content_type == "photo":
        media_info = message.photo[-1].file_id
        media_type = "photo"
    elif message.content_type == "video":
        media_info = message.video.file_id
        media_type = "video"
    elif message.content_type == "document":
        media_info = message.document.file_id
        media_type = "document"
    if not media_info:
        await message.answer("Надішліть фото, відео або документ.", reply_markup=back_mailing_keyboard())
        return
    await state.update_data(mail_media=media_info, mail_media_type=media_type)
    await state.set_state(None)
    await show_draft(message, state)


@router.callback_query(IsAdmin(), F.data == "description_")
async def handle_description(callback_query: types.CallbackQuery, state: FSMContext):
    await state.set_state(Mailing.description)
    await callback_query.answer()
    await send_to_admin(callback_query, "Надішліть новий текст або підпис.", back_mailing_keyboard(), parse_mode=None)


@router.message(IsAdmin(), Mailing.description, F.text)
async def handle_description_content(message: types.Message, state: FSMContext):
    await state.update_data(mail_content=format_message_text(message))
    await state.set_state(None)
    await show_draft(message, state)


@router.callback_query(IsAdmin(), F.data == "url_buttons_")
async def handle_url_buttons(callback_query: types.CallbackQuery, state: FSMContext):
    await state.set_state(Mailing.url_buttons)
    await callback_query.answer()
    await send_to_admin(
        callback_query,
        "<b>URL-кнопки</b>\n\n"
        "Надішліть кнопки у форматі:\n"
        "<code>Кнопка 1 - https://example.com</code>\n\n"
        "Кілька кнопок в одному рядку розділяйте через <code> | </code>.\n"
        "Щоб прибрати кнопки, надішліть «-».",
        back_mailing_keyboard(),
    )


@router.message(IsAdmin(), Mailing.url_buttons, F.text)
async def handle_url_buttons_content(message: types.Message, state: FSMContext):
    if message.text.strip() == "-":
        buttons = []
    else:
        buttons = parse_url_buttons(message.text)
        if not buttons:
            await message.answer("Не вдалося розпізнати кнопки. Перевірте формат і посилання.", reply_markup=back_mailing_keyboard())
            return
    await state.update_data(mail_urls=buttons)
    await state.set_state(None)
    await show_draft(message, state)


@router.callback_query(IsAdmin(), F.data == "bell_")
async def handle_bell(callback_query: types.CallbackQuery, state: FSMContext):
    data = await draft(state)
    bell = 0 if data["bell"] else 1
    await state.update_data(mail_bell=bell)
    data["bell"] = bell
    await callback_query.answer("Зі звуком" if bell else "Без звуку")
    message = accessible_message(callback_query)
    if message is not None:
        try:
            await message.edit_reply_markup(reply_markup=create_post(data))
            return
        except TelegramBadRequest:
            pass
    await show_draft(callback_query, state)


@router.callback_query(IsAdmin(), F.data == "nextmailing_")
async def prepare_publish(callback_query: types.CallbackQuery, state: FSMContext):
    data = await draft(state)
    if not data["content"] and not data["media"]:
        await callback_query.answer("Спочатку додайте текст або медіа", show_alert=True)
        return
    users = len(get_all_user_ids())
    await callback_query.answer()
    await send_to_admin(
        callback_query,
        f"<b>Розсилка готова</b>\nОтримувачів: {users}\nЗвук: {'так' if data['bell'] else 'ні'}",
        publish_post(),
    )


@router.callback_query(IsAdmin(), F.data == "publish_")
async def confirm_publish(callback_query: types.CallbackQuery):
    users = len(get_all_user_ids())
    await callback_query.answer()
    await edit_or_send(
        callback_query,
        f"Надіслати розсилку {users} користувачам?",
        confirm_mailing(),
        parse_mode=None,
    )


async def deliver(user_id: int, data: dict) -> bool:
    markup = post_keyboard(data["url_buttons"])
    silent = data["bell"] == 0
    kwargs = {
        "parse_mode": "HTML",
        "reply_markup": markup,
        "disable_notification": silent,
    }
    try:
        if data["media"] and data["media_type"] == "photo":
            await bot.send_photo(user_id, data["media"], caption=data["content"] or None, **kwargs)
        elif data["media"] and data["media_type"] == "video":
            await bot.send_video(user_id, data["media"], caption=data["content"] or None, **kwargs)
        elif data["media"] and data["media_type"] == "document":
            await bot.send_document(user_id, data["media"], caption=data["content"] or None, **kwargs)
        else:
            await bot.send_message(user_id, data["content"], disable_web_page_preview=True, **kwargs)
        return True
    except TelegramRetryAfter as exc:
        await asyncio.sleep(exc.retry_after)
        return await deliver(user_id, data)
    except TelegramForbiddenError:
        return False
    except Exception as exc:
        logger.warning("Не вдалося надіслати розсилку %s: %s", user_id, exc)
        return False


@router.callback_query(IsAdmin(), F.data == "confirm_publish_")
async def handle_publish_confirmation(callback_query: types.CallbackQuery, state: FSMContext):
    data = await draft(state)
    if not data["content"] and not data["media"]:
        await callback_query.answer("Чернетка порожня", show_alert=True)
        return
    await callback_query.answer()
    await edit_or_send(callback_query, "Починаю розсилку...", parse_mode=None)
    user_ids = get_all_user_ids()
    sent_count = 0
    failed = 0
    for index, recipient_id in enumerate(user_ids, start=1):
        if await deliver(int(recipient_id), data):
            sent_count += 1
        else:
            failed += 1
        if index % 25 == 0:
            await asyncio.sleep(1)
        else:
            await asyncio.sleep(0.05)
    await state.clear()
    await send_to_admin(
        callback_query,
        f"Розсилку завершено.\nНадіслано: {sent_count}\nНе доставлено: {failed}",
        parse_mode=None,
    )


@router.callback_query(IsAdmin(), F.data == "mail_draft")
async def restore_draft(callback_query: types.CallbackQuery, state: FSMContext):
    await callback_query.answer()
    await show_draft(callback_query, state)


@router.callback_query(IsAdmin(), F.data == "back_to")
async def cancel_draft(callback_query: types.CallbackQuery, state: FSMContext):
    await state.clear()
    await callback_query.answer("Чернетку скасовано")
    await edit_or_send(callback_query, mailing_text, get_broadcast_keyboard())


@router.callback_query(IsAdmin(), F.data == "back_to_my_post", StateFilter(Mailing.content, Mailing.media, Mailing.description, Mailing.url_buttons))
async def back_to_draft(callback_query: types.CallbackQuery, state: FSMContext):
    await state.set_state(None)
    await callback_query.answer()
    message = accessible_message(callback_query)
    if message is not None:
        try:
            await message.delete()
        except TelegramBadRequest:
            pass
    await show_draft(callback_query, state)


@router.callback_query(IsAdmin(), F.data == "back_to_posts")
async def back_to_posts(callback_query: types.CallbackQuery, state: FSMContext):
    await state.clear()
    await callback_query.answer()
    await edit_or_send(callback_query, mailing_text, get_broadcast_keyboard())


@router.callback_query(IsAdmin(), F.data == "cancel_publish")
async def cancel_publish(callback_query: types.CallbackQuery, state: FSMContext):
    await callback_query.answer("Публікацію скасовано")
    users = len(get_all_user_ids())
    data = await draft(state)
    await edit_or_send(
        callback_query,
        f"<b>Розсилка готова</b>\nОтримувачів: {users}\nЗвук: {'так' if data['bell'] else 'ні'}",
        publish_post(),
    )
