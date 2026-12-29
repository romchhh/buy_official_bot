import asyncio
import uuid
from pathlib import Path

from aiogram import F, Router, types
from aiogram.enums import ChatType
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    FSInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputMediaPhoto,
)

from ai_content.config import settings
from ai_content.formatting import caption_fits, format_post_html
from ai_content.images import brand_manual_photo
from ai_content.media_paths import store_image_path
from ai_content.pipeline import AiContentNotReady, create_news_drafts, create_rubric_draft
from ai_content.rubrics import RUBRICS
from ai_content.scheduler import next_jobs_summary
from ai_content.storage import storage
from keyboards.admin_keyboards import admin_keyboard, cancel_button
from states.admin_states import ChannelPost
from utils.admin_functions import format_message_text
from utils.admin_ui import answer_admin, safe_edit
from utils.filters import IsAdmin, IsPrivateCallback
from utils.loader import bot

router = Router()
router.message.filter(F.chat.type == ChatType.PRIVATE)
router.callback_query.filter(IsPrivateCallback())

CHANNEL_TEXTS = {"📝 Канал", "Канал"}


def content_keyboard() -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(text="📰 Newsroom", callback_data="aic:news"),
            InlineKeyboardButton(text="🗓 Слот зараз", callback_data="aic:slot"),
        ],
        [InlineKeyboardButton(text="➕ Створити пост", callback_data="aic:create")],
        [InlineKeyboardButton(text="🔄 Оновити", callback_data="aic:status")],
    ]
    rubric_row = []
    for key, rubric in RUBRICS.items():
        rubric_row.append(InlineKeyboardButton(text=rubric.hashtag, callback_data=f"aic:gen:{key}"))
        if len(rubric_row) == 2:
            rows.append(rubric_row)
            rubric_row = []
    if rubric_row:
        rows.append(rubric_row)
    return InlineKeyboardMarkup(inline_keyboard=rows)


def content_status_text() -> str:
    key_state = "є" if settings.ai_ready() else "немає — додайте OPENAI_API_KEY у .env"
    jobs = next_jobs_summary()
    recent = storage.recent_posts(limit=5)
    recent_lines = []
    for post in recent:
        recent_lines.append(f"#{post.id} {post.hashtag} · {post.status}")
    return (
        "<b>Контент каналу</b>\n"
        f"Ключ OpenAI: {key_state}\n"
        f"Група апруву: <code>{settings.approval_group_id}</code>\n"
        f"Канал: <code>{settings.channel_id}</code>\n"
        f"Чернетки на підтвердженні: {storage.count_by_status('pending')}\n"
        f"Опубліковано: {storage.count_by_status('published')} · відхилено: {storage.count_by_status('rejected')}\n\n"
        "<b>Останні чернетки</b>\n"
        + ("\n".join(recent_lines) if recent_lines else "Поки немає")
        + "\n\n<b>Найближчі запуски</b>\n"
        + ("\n".join(jobs[:6]) if jobs else "Планувальник ще не запущений")
        + "\n\nПланові пости йдуть за тижневим ритмом. "
        "Newsroom перевіряється окремо і лише свіжі релевантні новини "
        "переказуються українською та йдуть на апрув. "
        "Кнопка «Створити пост» публікує в канал одне фото або медіагрупу з підписом."
    )


def _confirm_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="Опублікувати в канал", callback_data="aic:publish"),
                InlineKeyboardButton(text="Скасувати", callback_data="aic:cancel"),
            ]
        ]
    )


def _manual_caption(text: str) -> str:
    rubric_key = "news" if "#новини" in (text or "") else "lifehack"
    return format_post_html(text, rubric_key)


def _admin_image_file_id(message: types.Message) -> str | None:
    if message.photo:
        return message.photo[-1].file_id
    document = message.document
    if document and (document.mime_type or "").startswith("image/"):
        return document.file_id
    return None


_album_lock = asyncio.Lock()
_album_buffers: dict[str, list[types.Message]] = {}


async def _collect_album(message: types.Message) -> list[types.Message] | None:
    group_id = message.media_group_id
    if not group_id:
        return [message]
    async with _album_lock:
        bucket = _album_buffers.setdefault(group_id, [])
        bucket.append(message)
        is_first = len(bucket) == 1
    if not is_first:
        return None
    await asyncio.sleep(1.0)
    async with _album_lock:
        messages = _album_buffers.pop(group_id, [])
    messages.sort(key=lambda item: item.message_id)
    return messages


def _album_caption(messages: list[types.Message]) -> str:
    for item in messages:
        caption = format_message_text(item).strip()
        if caption:
            return caption
    return ""


def _image_paths_from_state(data: dict) -> list[Path]:
    raw_paths = data.get("image_paths") or []
    if not raw_paths and data.get("image_path"):
        raw_paths = [data["image_path"]]
    return [Path(path) for path in raw_paths if Path(path).is_file()]


async def _save_admin_photo(message: types.Message) -> Path:
    file_id = _admin_image_file_id(message)
    if not file_id:
        raise ValueError("У повідомленні немає фото")
    file = await bot.get_file(file_id)
    raw_path = settings.media_dir / f"manual_{uuid.uuid4().hex}.jpg"
    await bot.download_file(file.file_path, destination=raw_path)
    return brand_manual_photo(raw_path)


async def _send_photos(chat_id: int, image_paths: list[Path], caption: str) -> types.Message:
    if len(image_paths) == 1:
        return await bot.send_photo(
            chat_id=chat_id,
            photo=FSInputFile(image_paths[0]),
            caption=caption,
            parse_mode="HTML",
        )
    media = []
    for index, path in enumerate(image_paths):
        media.append(
            InputMediaPhoto(
                media=FSInputFile(path),
                caption=caption if index == 0 else None,
                parse_mode="HTML" if index == 0 else None,
            )
        )
    sent = await bot.send_media_group(chat_id=chat_id, media=media)
    return sent[0]


async def _show_manual_preview(message: types.Message, state: FSMContext) -> None:
    data = await state.get_data()
    text = (data.get("text") or "").strip()
    image_paths = _image_paths_from_state(data)
    if not text or not image_paths:
        await message.answer("Потрібні і фото, і текст поста.")
        return
    caption = _manual_caption(text)
    if not caption_fits(caption):
        await message.answer("Текст довший за підпис до фото. Надішліть коротший варіант.")
        await state.set_state(ChannelPost.waiting_text)
        return
    await state.set_state(ChannelPost.confirm)
    if len(image_paths) == 1:
        await message.answer_photo(
            photo=FSInputFile(image_paths[0]),
            caption=caption,
            parse_mode="HTML",
        )
    else:
        await message.answer_media_group(
            [
                InputMediaPhoto(
                    media=FSInputFile(path),
                    caption=caption if index == 0 else None,
                    parse_mode="HTML" if index == 0 else None,
                )
                for index, path in enumerate(image_paths)
            ]
        )
    await message.answer(
        "Так пост виглядатиме в каналі. Опублікувати?",
        reply_markup=_confirm_keyboard(),
    )


@router.message(IsAdmin(), F.text.in_(CHANNEL_TEXTS))
async def channel_panel(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer(content_status_text(), reply_markup=content_keyboard(), parse_mode="HTML")


@router.callback_query(IsAdmin(), F.data == "aic:status")
async def refresh_status(callback: types.CallbackQuery):
    await callback.answer("Оновлено")
    await safe_edit(callback, content_status_text(), content_keyboard())


@router.callback_query(IsAdmin(), F.data == "aic:news")
async def run_newsroom(callback: types.CallbackQuery):
    await callback.answer("Перевіряю Apple Newsroom")
    try:
        ids = await create_news_drafts(bot)
    except AiContentNotReady as exc:
        await answer_admin(callback, str(exc))
        return
    except Exception:
        await answer_admin(callback, "Не вдалося перевірити Apple Newsroom. Дивіться логи бота.")
        return
    text = (
        f"Створив чернеток: {len(ids)}. Вони вже в групі підтвердження."
        if ids else
        "Нових релевантних статей в Apple Newsroom немає."
    )
    await answer_admin(callback, text)
    await safe_edit(callback, content_status_text(), content_keyboard())


@router.callback_query(IsAdmin(), F.data == "aic:slot")
async def run_current_slot(callback: types.CallbackQuery):
    from datetime import datetime
    from ai_content.rubrics import WEEKLY_SCHEDULE, rubric_for_slot

    now = datetime.now()
    weekday = now.weekday()
    # Беремо найближчий слот сьогодні або перший слот дня як підказку рубрики.
    today_slots = [item for item in WEEKLY_SCHEDULE if item[0] == weekday]
    if not today_slots:
        await callback.answer("Сьогодні немає планового слоту", show_alert=True)
        return
    chosen = today_slots[0]
    for item in today_slots:
        hour, minute = map(int, item[1].split(":"))
        if (hour, minute) <= (now.hour, now.minute):
            chosen = item
    rubric = rubric_for_slot(chosen[0], chosen[1], now.isocalendar().week)
    if rubric is None:
        await callback.answer("Не знайшов рубрику слоту", show_alert=True)
        return
    await callback.answer(f"Генерую {rubric.hashtag}")
    try:
        post_id = await create_rubric_draft(bot, rubric.key)
    except AiContentNotReady as exc:
        await answer_admin(callback, str(exc))
        return
    except Exception:
        await answer_admin(callback, "Не вдалося згенерувати пост. Дивіться логи бота.")
        return
    await answer_admin(callback, f"Чернетку #{post_id} надіслано в групу підтвердження.")
    await safe_edit(callback, content_status_text(), content_keyboard())


@router.callback_query(IsAdmin(), F.data.startswith("aic:gen:"))
async def generate_rubric(callback: types.CallbackQuery):
    rubric_key = callback.data.split(":")[-1]
    rubric = RUBRICS.get(rubric_key)
    if rubric is None:
        await callback.answer("Невідома рубрика", show_alert=True)
        return
    await callback.answer(f"Генерую {rubric.hashtag}")
    try:
        if rubric_key == "news":
            ids = await create_news_drafts(bot)
            text = (
                f"Створив чернеток: {len(ids)}."
                if ids else
                "Нових релевантних статей немає."
            )
        else:
            post_id = await create_rubric_draft(bot, rubric_key)
            text = f"Чернетку #{post_id} надіслано в групу підтвердження."
    except AiContentNotReady as exc:
        await answer_admin(callback, str(exc))
        return
    except Exception:
        await answer_admin(callback, "Не вдалося згенерувати пост. Дивіться логи бота.")
        return
    await answer_admin(callback, text)
    await safe_edit(callback, content_status_text(), content_keyboard())


@router.callback_query(IsAdmin(), F.data == "aic:create")
async def start_manual_post(callback: types.CallbackQuery, state: FSMContext):
    await callback.answer()
    await state.set_state(ChannelPost.waiting_content)
    await answer_admin(
        callback,
        "Надішліть одне фото або кілька фото медіагрупою. "
        "Підпис можна додати одразу або наступним повідомленням.",
    )
    await bot.send_message(
        callback.from_user.id,
        "Щоб вийти, натисніть «Скасувати».",
        reply_markup=cancel_button(),
    )


@router.message(IsAdmin(), ChannelPost.waiting_content, F.text == "Скасувати")
@router.message(IsAdmin(), ChannelPost.waiting_text, F.text == "Скасувати")
@router.message(IsAdmin(), ChannelPost.confirm, F.text == "Скасувати")
async def cancel_manual_post(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer("Створення поста скасовано.", reply_markup=admin_keyboard())
    await message.answer(content_status_text(), reply_markup=content_keyboard(), parse_mode="HTML")


@router.callback_query(IsAdmin(), F.data == "aic:cancel")
async def cancel_manual_post_callback(callback: types.CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.answer("Скасовано")
    await answer_admin(callback, "Створення поста скасовано.")


@router.message(IsAdmin(), ChannelPost.waiting_content, F.photo | F.document)
async def manual_post_photo(message: types.Message, state: FSMContext):
    if not _admin_image_file_id(message):
        await message.answer("Надішліть фото або зображення файлом.")
        return
    album = await _collect_album(message)
    if album is None:
        return
    image_paths: list[str] = []
    try:
        for item in album:
            if not _admin_image_file_id(item):
                continue
            image_paths.append(str(await _save_admin_photo(item)))
    except Exception:
        await message.answer("Не вдалося обробити фото. Надішліть їх ще раз.")
        return
    if not image_paths:
        await message.answer("У повідомленні немає фото. Надішліть фото або медіагрупу.")
        return
    await state.update_data(image_paths=image_paths, image_path=image_paths[0])
    caption = _album_caption(album)
    if caption:
        await state.update_data(text=caption)
        await _show_manual_preview(message, state)
        return
    await state.set_state(ChannelPost.waiting_text)
    count = len(image_paths)
    saved = "Фото збережено." if count == 1 else f"Збережено фото: {count}."
    await message.answer(f"{saved} Тепер надішліть текст поста.", reply_markup=cancel_button())


@router.message(IsAdmin(), ChannelPost.waiting_content, F.text)
async def manual_post_need_photo(message: types.Message):
    await message.answer(
        "Спочатку надішліть фото або медіагрупу. Підпис можна додати одразу або наступним повідомленням."
    )


@router.message(IsAdmin(), ChannelPost.waiting_text, F.text)
async def manual_post_text(message: types.Message, state: FSMContext):
    text = format_message_text(message).strip()
    if not text:
        await message.answer("Текст порожній. Надішліть текст поста.")
        return
    await state.update_data(text=text)
    await _show_manual_preview(message, state)


@router.callback_query(IsAdmin(), ChannelPost.confirm, F.data == "aic:publish")
async def publish_manual_post(callback: types.CallbackQuery, state: FSMContext):
    data = await state.get_data()
    text = (data.get("text") or "").strip()
    image_paths = _image_paths_from_state(data)
    if not text or not image_paths:
        await callback.answer("Чернетка вже недоступна", show_alert=True)
        await state.clear()
        return
    caption = _manual_caption(text)
    if not caption_fits(caption):
        await callback.answer("Текст не вміщується в підпис", show_alert=True)
        return
    try:
        published = await _send_photos(settings.channel_id, image_paths, caption)
    except Exception:
        await callback.answer("Не вдалося опублікувати", show_alert=True)
        await answer_admin(callback, "Пост не опубліковано. Перевірте права бота в каналі і спробуйте ще раз.")
        return
    post_id = storage.create_pending_post(
        rubric_key="manual",
        hashtag="#канал",
        text=text,
        image_path=store_image_path(image_paths[0]),
        image_kind="manual_album" if len(image_paths) > 1 else "manual_photo",
        meta={
            "manual": True,
            "image_paths": [store_image_path(path) for path in image_paths],
        },
    )
    storage.set_status(
        post_id,
        "published",
        published_message_id=published.message_id,
        decided_by=callback.from_user.id,
    )
    await state.clear()
    await callback.answer("Опубліковано")
    await answer_admin(callback, "Пост опубліковано в каналі.")
    await bot.send_message(
        callback.from_user.id,
        content_status_text(),
        reply_markup=admin_keyboard(),
        parse_mode="HTML",
    )
    await bot.send_message(
        callback.from_user.id,
        "Можна створити ще один пост або повернутися до панелі каналу.",
        reply_markup=content_keyboard(),
    )
