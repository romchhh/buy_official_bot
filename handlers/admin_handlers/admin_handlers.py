import os
from datetime import datetime

from aiogram import F, Router, types
from aiogram.enums import ChatType
from aiogram.fsm.context import FSMContext
from aiogram.types import FSInputFile

from Content.texts import get_greeting_message
from database_functions.admin_db import get_statistics_summary
from database_functions.feedback_db import count_feedback, count_questions
from keyboards.admin_keyboards import admin_keyboard, get_export_database_keyboard
from keyboards.client_keyboards import get_start_keyboard
from utils.admin_functions import format_statistics_message, generate_database_export
from utils.admin_ui import safe_edit
from utils.catalog import load_catalog
from utils.filters import IsAdmin
from utils.loader import bot

router = Router()
router.message.filter(F.chat.type == ChatType.PRIVATE)
router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE)

ADMIN_TEXTS = {"👨‍💻 Адмін панель", "Адмін панель 💻", "/admin"}
STATS_TEXTS = {"Статистика", "📊 Статистика"}
MENU_TEXTS = {"Головне меню", "🏠 Меню"}


def catalog_size() -> int:
    catalog = load_catalog()
    total = 0
    for key in ("offers", "products", "accessories", "shops", "trade_in", "asc"):
        store = catalog.get(key, {})
        total += sum(len(items) for items in store.values())
    for key in ("lifehacks", "news", "faq", "online", "tradein_online"):
        total += len(catalog.get(key, []))
    return total


def admin_dashboard_text() -> str:
    stats = get_statistics_summary()
    return (
        "<b>Адмін-панель</b>\n"
        f"Користувачів: {stats['total_users']} · сьогодні +{stats['new_today']}\n"
        f"Активні сьогодні: {stats['active_today']}\n"
        f"Нові звернення: {count_questions('new')} питань · {count_feedback('new')} відгуків\n"
        f"Пунктів у каталозі: {catalog_size()}\n\n"
        "Оберіть розділ на клавіатурі нижче."
    )


@router.message(IsAdmin(), F.text.in_(ADMIN_TEXTS) | F.text.startswith("/admin"))
async def admin_panel(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer(admin_dashboard_text(), reply_markup=admin_keyboard(), parse_mode="HTML")


@router.message(IsAdmin(), F.text.in_(MENU_TEXTS))
async def admin_to_menu(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer(
        get_greeting_message(),
        reply_markup=get_start_keyboard(message.from_user.id),
        parse_mode="HTML",
    )


@router.message(IsAdmin(), F.text.in_(STATS_TEXTS))
async def statistic_handler(message: types.Message):
    await message.answer(
        format_statistics_message(),
        parse_mode="HTML",
        reply_markup=get_export_database_keyboard(),
    )


@router.callback_query(IsAdmin(), F.data == "stats_refresh")
async def refresh_statistics(callback: types.CallbackQuery):
    await callback.answer("Оновлено")
    await safe_edit(callback, format_statistics_message(), get_export_database_keyboard())


@router.callback_query(IsAdmin(), F.data == "export_database")
async def export_database(callback: types.CallbackQuery):
    await callback.answer("Готую файл")
    chat_id = callback.message.chat.id if callback.message is not None else callback.from_user.id
    await bot.send_message(chat_id, "<b>Експорт бази</b>\nФормую Excel-файл.", parse_mode="HTML")
    filename, users_count, links_count = generate_database_export()
    try:
        await bot.send_document(
            chat_id,
            document=FSInputFile(filename),
            caption=(
                f"📊 База даних експортована\n\n"
                f"👥 Користувачів: {users_count}\n"
                f"🔗 Посилань: {links_count}\n"
                f"📅 Дата: {datetime.now().strftime('%d.%m.%Y %H:%M')}"
            ),
        )
    finally:
        if os.path.exists(filename):
            os.remove(filename)
