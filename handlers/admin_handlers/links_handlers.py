from html import escape

from aiogram import F, Router, types
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext

from database_functions.links_db import add_link, delete_link, get_link_by_id, get_link_detailed_stats, update_link_name
from keyboards.admin_keyboards import (
    admin_keyboard,
    cancel_button,
    get_delete_link_confirm_keyboard,
    get_link_stats_keyboard,
    get_links_keyboard,
)
from states.admin_states import LinkStates
from utils.admin_ui import safe_edit
from utils.filters import IsAdmin
from utils.loader import bot

router = Router()
router.message.filter(F.chat.type == ChatType.PRIVATE)
router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE)
LINK_TEXTS = {"Посилання", "🔗 Посилання"}


def links_home_text() -> str:
    return "<b>Посилання</b>\nОберіть посилання для статистики або додайте нове."


async def link_stats_text(link_id: int) -> str | None:
    link_data = get_link_by_id(link_id)
    if not link_data:
        return None
    link_name, _link_url = link_data
    me = await bot.get_me()
    bot_link = f"https://t.me/{me.username}?start=linktowatch_{link_id}"
    visits_count = 0
    for stat in get_link_detailed_stats():
        if stat[0] == link_id:
            visits_count = stat[2]
            break
    return (
        f"<b>Статистика посилання</b>\n"
        f"Назва: {escape(link_name or 'Без назви')}\n"
        f"Посилання: <code>{bot_link}</code>\n\n"
        f"Переходів у бот: {visits_count}\n\n"
        "Скопіюйте це посилання для розповсюдження."
    )


@router.message(IsAdmin(), F.text.in_(LINK_TEXTS))
async def manage_links(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer(links_home_text(), reply_markup=get_links_keyboard(), parse_mode="HTML")


@router.callback_query(IsAdmin(), F.data.startswith("link_stats_"))
async def show_link_stats(callback: types.CallbackQuery):
    link_id = int(callback.data.split("_")[2])
    text = await link_stats_text(link_id)
    if not text:
        await callback.answer("Посилання не знайдено", show_alert=True)
        return
    try:
        await callback.message.edit_text(text, parse_mode="HTML", reply_markup=get_link_stats_keyboard(link_id))
    except TelegramBadRequest:
        await callback.answer("Статистика вже актуальна")
        return
    await callback.answer()


@router.callback_query(IsAdmin(), F.data.startswith("edit_link_"))
async def edit_link_start(callback: types.CallbackQuery, state: FSMContext):
    link_id = int(callback.data.split("_")[2])
    await state.update_data(edit_link_id=link_id)
    await callback.message.answer("Введіть нову назву для посилання:", reply_markup=cancel_button())
    await state.set_state(LinkStates.waiting_for_edit_name)
    await callback.answer()


@router.message(IsAdmin(), LinkStates.waiting_for_edit_name)
async def process_edit_link(message: types.Message, state: FSMContext):
    if (message.text or "").strip() == "Скасувати":
        await state.clear()
        await message.answer("Зміну скасовано.", reply_markup=admin_keyboard())
        await manage_links(message, state)
        return
    name = (message.text or "").strip()
    if not name:
        await message.answer("Назва не може бути порожньою.", reply_markup=cancel_button())
        return
    data = await state.get_data()
    update_link_name(data["edit_link_id"], name)
    await state.clear()
    await message.answer("Назву посилання змінено.", reply_markup=admin_keyboard())
    await message.answer(links_home_text(), reply_markup=get_links_keyboard(), parse_mode="HTML")


@router.callback_query(IsAdmin(), F.data.startswith("delete_link_"))
async def delete_link_confirm(callback: types.CallbackQuery):
    await callback.message.edit_text(
        "Видалити це посилання?\nЦю дію не можна скасувати.",
        reply_markup=get_delete_link_confirm_keyboard(int(callback.data.split("_")[2])),
    )
    await callback.answer()


@router.callback_query(IsAdmin(), F.data.startswith("confirm_delete_"))
async def delete_link_process(callback: types.CallbackQuery):
    delete_link(int(callback.data.split("_")[2]))
    await callback.message.edit_text(
        "Посилання видалено.\n\n" + links_home_text(),
        parse_mode="HTML",
        reply_markup=get_links_keyboard(),
    )
    await callback.answer()


@router.callback_query(IsAdmin(), F.data == "back_to_links")
async def back_to_links(callback: types.CallbackQuery):
    await safe_edit(callback, links_home_text(), get_links_keyboard())
    await callback.answer()


@router.callback_query(IsAdmin(), F.data == "add_link")
async def start_add_link(callback: types.CallbackQuery, state: FSMContext):
    await callback.message.answer("Введіть назву для нового посилання:", reply_markup=cancel_button())
    await state.set_state(LinkStates.waiting_for_name)
    await callback.answer()


@router.message(IsAdmin(), LinkStates.waiting_for_name)
async def process_link_name(message: types.Message, state: FSMContext):
    if (message.text or "").strip() == "Скасувати":
        await state.clear()
        await message.answer("Створення скасовано.", reply_markup=admin_keyboard())
        await manage_links(message, state)
        return
    link_name = (message.text or "").strip()
    if not link_name:
        await message.answer("Назва не може бути порожньою.", reply_markup=cancel_button())
        return
    me = await bot.get_me()
    link_id = add_link(link_name)
    bot_link = f"https://t.me/{me.username}?start=linktowatch_{link_id}"
    await state.clear()
    await message.answer("Посилання створено.", reply_markup=admin_keyboard())
    await message.answer(
        f"Назва: {escape(link_name)}\n"
        f"Посилання: <code>{bot_link}</code>\n\n"
        "Скопіюйте це посилання для розповсюдження.",
        parse_mode="HTML",
        reply_markup=get_links_keyboard(),
    )
