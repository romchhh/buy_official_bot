from html import escape

from aiogram import F, Router, types
from aiogram.enums import ChatType
from aiogram.fsm.context import FSMContext
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from database_functions.feedback_db import (
    count_feedback,
    count_questions,
    get_feedback,
    get_question,
    list_feedback,
    list_questions,
    set_feedback_status,
    set_question_status,
)
from states.admin_states import InboxReply
from utils.admin_ui import safe_edit
from utils.filters import IsAdmin
from utils.loader import bot
from utils.premium_emojis import back_button, next_button, prev_button

router = Router()
router.message.filter(F.chat.type == ChatType.PRIVATE)
router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE)
PAGE_SIZE = 6


def inbox_keyboard():
    questions = count_questions("new")
    feedback = count_feedback("new")
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"❓ Питання · {questions} нових", callback_data="inbox:q:0:1")],
        [InlineKeyboardButton(text=f"🗯️ Відгуки · {feedback} нових", callback_data="inbox:f:0:1")],
        [InlineKeyboardButton(text="Усі питання", callback_data="inbox:q:0:0")],
        [InlineKeyboardButton(text="Усі відгуки", callback_data="inbox:f:0:0")],
    ])


def inbox_home_text() -> str:
    return (
        "<b>Звернення</b>\n"
        f"Нових питань: {count_questions('new')}\n"
        f"Нових відгуків: {count_feedback('new')}\n"
        "Відкрийте список, щоб відповісти користувачу або позначити звернення опрацьованим."
    )


def clip(text: str, limit: int = 42) -> str:
    value = " ".join((text or "").split())
    if len(value) <= limit:
        return value or "Без тексту"
    return value[: limit - 1] + "…"


def list_markup(kind: str, page: int, only_new: bool, rows: list, total: int):
    buttons = []
    prefix = "qi" if kind == "q" else "fi"
    for item in rows:
        item_id = item[0]
        status = "• " if item[-1] == "new" else ""
        if kind == "q":
            label = f"{status}#{item_id} {clip(item[3])}"
        else:
            label = f"{status}#{item_id} {clip(item[4] or item[3])}"
        buttons.append([InlineKeyboardButton(text=label, callback_data=f"inbox:{prefix}:{item_id}:{page}:{int(only_new)}")])
    nav = []
    flag = int(only_new)
    if page > 0:
        nav.append(prev_button(f"inbox:{kind}:{page - 1}:{flag}"))
    if (page + 1) * PAGE_SIZE < total:
        nav.append(next_button(f"inbox:{kind}:{page + 1}:{flag}"))
    if nav:
        buttons.append(nav)
    buttons.append([back_button("inbox:home")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def item_markup(kind: str, item_id: int, page: int, only_new: bool, user_id: int, username: str | None = None):
    prefix = "q" if kind == "q" else "f"
    rows = [
        [InlineKeyboardButton(text="✉️ Відповісти", callback_data=f"inbox:{prefix}reply:{item_id}:{page}:{int(only_new)}")],
        [InlineKeyboardButton(text="✅ Опрацьовано", callback_data=f"inbox:{prefix}done:{item_id}:{page}:{int(only_new)}")],
    ]
    if username:
        rows.append([InlineKeyboardButton(text="👤 Профіль", url=f"https://t.me/{username}")])
    elif user_id:
        rows.append([InlineKeyboardButton(text="👤 ID користувача", callback_data=f"inbox:uid:{user_id}")])
    rows.append([back_button(f"inbox:{kind}:{page}:{int(only_new)}", "До списку")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def question_text(row) -> str:
    item_id, user_id, username, question, created_at, status = row
    mark = "нове" if status == "new" else "опрацьовано"
    return (
        f"<b>Питання #{item_id}</b> · {mark}\n"
        f"{created_at}\n"
        f"@{escape(username or '—')} ({user_id})\n\n"
        f"{escape(question or '')}"
    )


def feedback_text(row) -> str:
    item_id, user_id, username, kind, rating, comment, created_at, status = row
    mark = "нове" if status == "new" else "опрацьовано"
    return (
        f"<b>Відгук #{item_id}</b> · {mark}\n"
        f"{created_at}\n"
        f"{escape(kind or '—')} · {escape(rating or '—')}\n"
        f"@{escape(username or '—')} ({user_id})\n\n"
        f"{escape(comment or 'Без коментаря')}"
    )


async def show_question_list(target, page: int, only_new: bool):
    total = count_questions("new" if only_new else None)
    rows = list_questions(page * PAGE_SIZE, PAGE_SIZE, only_new)
    title = "Нові питання" if only_new else "Усі питання"
    text = f"<b>{title}</b>\nЗнайдено: {total}"
    if not rows:
        text += "\n\nСписок порожній."
    await safe_edit(target, text, list_markup("q", page, only_new, rows, total))


async def show_feedback_list(target, page: int, only_new: bool):
    total = count_feedback("new" if only_new else None)
    rows = list_feedback(page * PAGE_SIZE, PAGE_SIZE, only_new)
    title = "Нові відгуки" if only_new else "Усі відгуки"
    text = f"<b>{title}</b>\nЗнайдено: {total}"
    if not rows:
        text += "\n\nСписок порожній."
    await safe_edit(target, text, list_markup("f", page, only_new, rows, total))


@router.message(IsAdmin(), F.text.in_({"Звернення", "📥 Звернення"}))
async def inbox_home(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer(inbox_home_text(), reply_markup=inbox_keyboard(), parse_mode="HTML")


@router.callback_query(IsAdmin(), F.data == "inbox:home")
async def inbox_home_cb(callback: types.CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.answer()
    await safe_edit(callback, inbox_home_text(), inbox_keyboard())


@router.callback_query(IsAdmin(), F.data.regexp(r"^inbox:q:\d+:[01]$"))
async def inbox_questions(callback: types.CallbackQuery):
    _, _, page, flag = callback.data.split(":")
    await callback.answer()
    await show_question_list(callback, int(page), flag == "1")


@router.callback_query(IsAdmin(), F.data.regexp(r"^inbox:f:\d+:[01]$"))
async def inbox_feedback(callback: types.CallbackQuery):
    _, _, page, flag = callback.data.split(":")
    await callback.answer()
    await show_feedback_list(callback, int(page), flag == "1")


@router.callback_query(IsAdmin(), F.data.regexp(r"^inbox:qi:\d+:\d+:[01]$"))
async def inbox_question_item(callback: types.CallbackQuery):
    _, _, item_id, page, flag = callback.data.split(":")
    row = get_question(int(item_id))
    await callback.answer()
    if not row:
        await show_question_list(callback, int(page), flag == "1")
        return
    await safe_edit(callback, question_text(row), item_markup("q", row[0], int(page), flag == "1", row[1], row[2]))


@router.callback_query(IsAdmin(), F.data.regexp(r"^inbox:fi:\d+:\d+:[01]$"))
async def inbox_feedback_item(callback: types.CallbackQuery):
    _, _, item_id, page, flag = callback.data.split(":")
    row = get_feedback(int(item_id))
    await callback.answer()
    if not row:
        await show_feedback_list(callback, int(page), flag == "1")
        return
    await safe_edit(callback, feedback_text(row), item_markup("f", row[0], int(page), flag == "1", row[1], row[2]))


@router.callback_query(IsAdmin(), F.data.regexp(r"^inbox:uid:\d+$"))
async def inbox_user_id(callback: types.CallbackQuery):
    await callback.answer(f"ID: {callback.data.split(':')[2]}", show_alert=True)


@router.callback_query(IsAdmin(), F.data.regexp(r"^inbox:qdone:\d+:\d+:[01]$"))
async def inbox_question_done(callback: types.CallbackQuery):
    _, _, item_id, page, flag = callback.data.split(":")
    set_question_status(int(item_id), "done")
    await callback.answer("Позначено як опрацьоване")
    await show_question_list(callback, int(page), flag == "1")


@router.callback_query(IsAdmin(), F.data.regexp(r"^inbox:fdone:\d+:\d+:[01]$"))
async def inbox_feedback_done(callback: types.CallbackQuery):
    _, _, item_id, page, flag = callback.data.split(":")
    set_feedback_status(int(item_id), "done")
    await callback.answer("Позначено як опрацьоване")
    await show_feedback_list(callback, int(page), flag == "1")


@router.callback_query(IsAdmin(), F.data.regexp(r"^inbox:qreply:\d+:\d+:[01]$"))
async def inbox_question_reply(callback: types.CallbackQuery, state: FSMContext):
    _, _, item_id, page, flag = callback.data.split(":")
    row = get_question(int(item_id))
    if not row:
        await callback.answer("Питання не знайдено", show_alert=True)
        return
    await state.set_state(InboxReply.waiting_question)
    await state.update_data(inbox_id=int(item_id), inbox_page=int(page), inbox_new=flag == "1")
    await callback.answer()
    await bot.send_message(callback.from_user.id, "Надішліть відповідь користувачу. Щоб скасувати, надішліть «-».")


@router.callback_query(IsAdmin(), F.data.regexp(r"^inbox:freply:\d+:\d+:[01]$"))
async def inbox_feedback_reply(callback: types.CallbackQuery, state: FSMContext):
    _, _, item_id, page, flag = callback.data.split(":")
    row = get_feedback(int(item_id))
    if not row:
        await callback.answer("Відгук не знайдено", show_alert=True)
        return
    await state.set_state(InboxReply.waiting_feedback)
    await state.update_data(inbox_id=int(item_id), inbox_page=int(page), inbox_new=flag == "1")
    await callback.answer()
    await bot.send_message(callback.from_user.id, "Надішліть відповідь користувачу. Щоб скасувати, надішліть «-».")


async def send_reply(message: types.Message, user_id: int, text: str) -> bool:
    try:
        await bot.send_message(user_id, f"<b>Відповідь від Купуй Офіційне</b>\n\n{escape(text)}", parse_mode="HTML")
        return True
    except Exception:
        await message.answer("Не вдалося надіслати відповідь. Користувач міг зупинити бота.")
        return False


@router.message(IsAdmin(), InboxReply.waiting_question, F.text)
async def inbox_question_reply_send(message: types.Message, state: FSMContext):
    data = await state.get_data()
    if message.text.strip() == "-":
        await state.clear()
        await message.answer("Відповідь скасовано.")
        return
    row = get_question(data.get("inbox_id"))
    if not row:
        await state.clear()
        await message.answer("Питання вже недоступне.")
        return
    if await send_reply(message, row[1], message.text.strip()):
        set_question_status(row[0], "done")
        await message.answer("Відповідь надіслано, питання позначено як опрацьоване.")
    await state.clear()


@router.message(IsAdmin(), InboxReply.waiting_feedback, F.text)
async def inbox_feedback_reply_send(message: types.Message, state: FSMContext):
    data = await state.get_data()
    if message.text.strip() == "-":
        await state.clear()
        await message.answer("Відповідь скасовано.")
        return
    row = get_feedback(data.get("inbox_id"))
    if not row:
        await state.clear()
        await message.answer("Відгук уже недоступний.")
        return
    if await send_reply(message, row[1], message.text.strip()):
        set_feedback_status(row[0], "done")
        await message.answer("Відповідь надіслано, відгук позначено як опрацьований.")
    await state.clear()
