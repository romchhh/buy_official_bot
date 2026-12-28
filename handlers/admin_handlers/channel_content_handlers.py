from aiogram import F, Router, types
from aiogram.enums import ChatType
from aiogram.fsm.context import FSMContext
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from ai_content.config import settings
from ai_content.pipeline import AiContentNotReady, create_news_drafts, create_rubric_draft
from ai_content.rubrics import RUBRICS
from ai_content.scheduler import next_jobs_summary
from ai_content.storage import storage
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
        "переказуються українською та йдуть на апрув."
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
