from aiogram.types import (
    ReplyKeyboardMarkup,
    KeyboardButton,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    WebAppInfo,
)
from database_functions.admin_db import get_all_administrators
from Content.texts import TRADEIN_ESTIMATE_URL, WARRANTY_URL, B2B_URL, CHANNEL_URL, CHANNEL_USERNAME
from utils.inline_catalog import inline_query_for
from utils.premium_emojis import back_button, back_reply_button, next_button, prev_button
from utils.runtime import is_inline_enabled


PAGE_SIZE = 8
BACK_TEXT = "Назад"
MENU_TEXT = "🏠 Меню"
SKIP_TEXT = "⏭ Пропустити"


def get_hello_keyboard():
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="Привіт! 👋🏼")]],
        resize_keyboard=True,
    )


OFFERS_TEXTS = {"🔥 Акції"}
LIFE_TEXTS = {"👉 Корисні лайфхаки", "💡 Лайфхаки"}
NEWS_TEXTS = {"📰 Новини"}
PRODUCTS_TEXTS = {"💻 Продукція", "📱 Продукція"}
BUY_TEXTS = {"🛒 Де купити?", "🛒 Де купити"}
TRADEIN_TEXTS = {"🔁 Трейд-ін"}
SERVICE_TEXTS = {"🛠️ Сервісні центри", "🛠 Сервіс"}
FAQ_TEXTS = {"❓ Часті питання", "❓ Питання"}
FEEDBACK_TEXTS = {"🗯️ Зворотний зв'язок", "💬 Зв'язок"}
B2B_TEXTS = {"🤝 B2B", "🤝 Для бізнесу"}
CHANNEL_TEXTS = {"📢 Канал", "📣 Канал"}
CHANNEL_BUTTON = "📢 Канал"
ALL_PLACES_TEXTS = {"👉 Всі пункти обміну", "🗺 Усі пункти", "🌍 Відобразити всі"}
NEAREST_TEXTS = {"📍 Знайти найближчий", "📍 Знайти найближчі", "📍 Найближчий"}
WARRANTY_TEXTS = {"📄 Гарантійні зобов'язання", "📄 Гарантія"}
CONSULT_TEXTS = {"Оцінити консультацію", "💬 Консультація"}
SERVICE_RATE_TEXTS = {"Оцінити Сервісний центр", "🛠 Сервісний центр"}


def get_start_keyboard(user_id: int):
    keyboard = [
        [KeyboardButton(text="🔥 Акції"), KeyboardButton(text="💡 Лайфхаки")],
        [KeyboardButton(text="📰 Новини"), KeyboardButton(text="📱 Продукція")],
        [KeyboardButton(text="🛒 Де купити"), KeyboardButton(text="🔁 Трейд-ін")],
        [KeyboardButton(text="🛠 Сервіс"), KeyboardButton(text="❓ Питання")],
        [KeyboardButton(text="💬 Зв'язок"), KeyboardButton(text="🤝 Для бізнесу")],
        [KeyboardButton(text=CHANNEL_BUTTON)],
    ]
    if user_id in get_all_administrators():
        keyboard.append([KeyboardButton(text="👨‍💻 Адмін панель")])
    return ReplyKeyboardMarkup(keyboard=keyboard, resize_keyboard=True)


def get_tradein_keyboard():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="ℹ️ Оцінити пристрій", web_app=WebAppInfo(url=TRADEIN_ESTIMATE_URL))],
            [KeyboardButton(text="🗺 Усі пункти"), KeyboardButton(text="📍 Найближчий", request_location=True)],
            [KeyboardButton(text=MENU_TEXT)],
        ],
        resize_keyboard=True,
    )


def get_service_keyboard():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="🌍 Усі міста"), KeyboardButton(text="📍 Найближчі", request_location=True)],
            [KeyboardButton(text="📄 Гарантія"), KeyboardButton(text=MENU_TEXT)],
        ],
        resize_keyboard=True,
    )


def get_offline_keyboard():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="🌍 Усі міста"), KeyboardButton(text="📍 Найближчі", request_location=True)],
            [back_reply_button(), KeyboardButton(text=MENU_TEXT)],
        ],
        resize_keyboard=True,
    )


def get_feedback_keyboard():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="💬 Консультація"), KeyboardButton(text="🛠 Сервісний центр")],
            [KeyboardButton(text=MENU_TEXT)],
        ],
        resize_keyboard=True,
    )


def get_rating_keyboard():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="⭐"), KeyboardButton(text="⭐⭐")],
            [KeyboardButton(text="⭐⭐⭐"), KeyboardButton(text="⭐⭐⭐⭐")],
            [KeyboardButton(text="⭐⭐⭐⭐⭐"), back_reply_button()],
            [KeyboardButton(text=MENU_TEXT)],
        ],
        resize_keyboard=True,
    )


def get_comment_keyboard():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=SKIP_TEXT), back_reply_button()],
            [KeyboardButton(text=MENU_TEXT)],
        ],
        resize_keyboard=True,
    )


def get_question_confirm_keyboard():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="✅ Так, відправити"), KeyboardButton(text="🖋️ Відкоригувати")],
            [KeyboardButton(text=MENU_TEXT)],
        ],
        resize_keyboard=True,
    )


def nav_row(back: str | None = None, prev_cb: str | None = None, next_cb: str | None = None):
    rows = []
    arrows = []
    if prev_cb:
        arrows.append(prev_button(prev_cb))
    if next_cb:
        arrows.append(next_button(next_cb))
    if arrows:
        rows.append(arrows)
    bottom = []
    if back and back != "menu":
        bottom.append(back_button(back))
    bottom.append(InlineKeyboardButton(text=MENU_TEXT, callback_data="menu"))
    rows.append(bottom)
    return rows


CATEGORY_LABELS = {
    "iPhone": "📱 iPhone",
    "Mac": "💻 Mac",
    "iPad": "📲 iPad",
    "Watch": "⌚️ Watch",
    "AirPods": "🎧 AirPods",
    "universal": "🔌 Універсальні",
}


def home_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🔥 Акції", callback_data="home:offers"),
            InlineKeyboardButton(text="💡 Лайфхаки", callback_data="home:life"),
        ],
        [
            InlineKeyboardButton(text="📰 Новини", callback_data="home:news"),
            InlineKeyboardButton(text="📱 Продукція", callback_data="home:products"),
        ],
        [
            InlineKeyboardButton(text="🛒 Де купити", callback_data="home:buy"),
            InlineKeyboardButton(text="🔁 Трейд-ін", callback_data="home:tradein"),
        ],
        [
            InlineKeyboardButton(text="🛠 Сервіс", callback_data="home:service"),
            InlineKeyboardButton(text="❓ Питання", callback_data="home:faq"),
        ],
        [
            InlineKeyboardButton(text="💬 Зв'язок", callback_data="home:feedback"),
            InlineKeyboardButton(text="🤝 Для бізнесу", callback_data="home:b2b"),
        ],
        [InlineKeyboardButton(text=f"📢 Канал @{CHANNEL_USERNAME}", url=CHANNEL_URL)],
    ])


def channel_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"📢 Відкрити @{CHANNEL_USERNAME}", url=CHANNEL_URL)],
        [InlineKeyboardButton(text=MENU_TEXT, callback_data="menu")],
    ])


def section_inline_keyboard(button_text: str, query: str):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=button_text, switch_inline_query_current_chat=query)],
        [InlineKeyboardButton(text=MENU_TEXT, callback_data="menu")],
    ])


INLINE_PREFIX = {
    "offers": "offer",
    "products": "prod",
    "acc": "acc",
}


def category_button(prefix: str, key: str) -> InlineKeyboardButton:
    title = CATEGORY_LABELS.get(key, key)
    kind = INLINE_PREFIX.get(prefix)
    query = inline_query_for(kind, key) if kind and is_inline_enabled() else None
    if query:
        return InlineKeyboardButton(text=title, switch_inline_query_current_chat=query)
    return InlineKeyboardButton(text=title, callback_data=f"{prefix}:{key}:0")


def categories_keyboard(prefix: str, extra: list | None = None, back: str | None = "menu", categories: list | None = None):
    labels = categories or ["iPhone", "Mac", "iPad", "Watch", "AirPods"]
    rows = []
    row = []
    for key in labels:
        if key == "universal":
            continue
        row.append(category_button(prefix, key))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    if extra:
        rows.append(extra)
    rows.extend(nav_row(None if back == "menu" else back))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def list_keyboard(items: list, kind: str, key: str, page: int, back: str, page_size: int = PAGE_SIZE):
    start = page * page_size
    chunk = items[start:start + page_size]
    rows = []
    for idx, item in enumerate(chunk, start=start):
        title = item.get("title") or item.get("code") or "Пункт"
        rows.append([InlineKeyboardButton(text=title[:60], callback_data=f"c:{kind}:{key}:{idx}")])
    prev_cb = f"l:{kind}:{key}:{page - 1}:{back_index(back)}" if page > 0 else None
    next_cb = f"l:{kind}:{key}:{page + 1}:{back_index(back)}" if start + page_size < len(items) else None
    rows.extend(nav_row(back, prev_cb, next_cb))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def back_index(back: str) -> int:
    tail = (back or "").rsplit(":", 1)[-1]
    return int(tail) if tail.isdigit() else 0


def card_nav(kind: str, key: str, idx: int, total: int):
    if total <= 1:
        return None, None, f"{idx + 1}/{max(total, 1)}"
    prev_idx = total - 1 if idx <= 0 else idx - 1
    next_idx = 0 if idx + 1 >= total else idx + 1
    return f"c:{kind}:{key}:{prev_idx}", f"c:{kind}:{key}:{next_idx}", f"{idx + 1}/{total}"


def details_nav(kind: str, key: str, idx: int, total: int):
    if total <= 1:
        return None, None
    prev_idx = total - 1 if idx <= 0 else idx - 1
    next_idx = 0 if idx + 1 >= total else idx + 1
    return f"d:{kind}:{key}:{prev_idx}", f"d:{kind}:{key}:{next_idx}"


def browse_keyboard(
    kind: str,
    key: str,
    idx: int,
    total: int,
    back: str,
    *,
    details: bool = False,
    needs_details: bool = False,
    links: list | None = None,
    extra: list | None = None,
):
    if details:
        prev_cb, next_cb = details_nav(kind, key, idx, total)
    else:
        prev_cb, next_cb, _ = card_nav(kind, key, idx, total)
    rows = []
    arrows = []
    if prev_cb:
        arrows.append(prev_button(prev_cb))
    query = inline_query_for(kind, key) if is_inline_enabled() else None
    if query:
        arrows.append(InlineKeyboardButton(text="🔎 Картки", switch_inline_query_current_chat=query))
    else:
        page = idx // PAGE_SIZE
        arrows.append(InlineKeyboardButton(text=f"{idx + 1}/{total}", callback_data=f"l:{kind}:{key}:{page}:{idx}"))
    if next_cb:
        arrows.append(next_button(next_cb))
    rows.append(arrows)
    if needs_details and not details:
        rows.append([InlineKeyboardButton(text="ℹ️ Характеристики", callback_data=f"d:{kind}:{key}:{idx}")])
    if details and needs_details:
        rows.append([InlineKeyboardButton(text="📷 До картки", callback_data=f"c:{kind}:{key}:{idx}")])
    if links:
        rows.append(links)
    if extra:
        rows.extend(extra)
    rows.extend(nav_row(back))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def product_actions(code: str, accessory: bool = False):
    compat_text = "🔌 Сумісні моделі" if accessory else "🔌 Сумісні аксесуари"
    return [
        [InlineKeyboardButton(text="🛒 Купити онлайн", callback_data="buy:online")],
        [InlineKeyboardButton(text="🙋 Консультація в магазині", callback_data="buy:offline")],
        [InlineKeyboardButton(
            text=compat_text,
            **(
                {"switch_inline_query_current_chat": inline_query_for("compat", code)}
                if is_inline_enabled()
                else {"callback_data": f"compat:{code}:0"}
            ),
        )],
    ]


def online_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🛒 Онлайн", callback_data="buy:online"),
            InlineKeyboardButton(text="🙋 У магазині", callback_data="buy:offline"),
        ],
        [InlineKeyboardButton(text=MENU_TEXT, callback_data="menu")],
    ])


def offline_inline_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🌍 Усі міста", callback_data="all:shops")],
        [InlineKeyboardButton(text="📍 Найближчі", callback_data="loc:shops")],
        [
            back_button("buyhome"),
            InlineKeyboardButton(text=MENU_TEXT, callback_data="menu"),
        ],
    ])


def tradein_home_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="ℹ️ Оцінити пристрій", web_app=WebAppInfo(url=TRADEIN_ESTIMATE_URL))],
        [
            InlineKeyboardButton(text="🗺 Усі пункти", callback_data="trd:cities:0"),
            InlineKeyboardButton(text="🌍 Онлайн", callback_data="trd:online:0"),
        ],
        [InlineKeyboardButton(text="📍 Найближчий", callback_data="loc:tradein")],
        [InlineKeyboardButton(text=MENU_TEXT, callback_data="menu")],
    ])


def tradein_city_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🗺 Обрати місто", callback_data="trd:cities:0"),
            InlineKeyboardButton(text="🌍 Онлайн", callback_data="trd:online:0"),
        ],
        [
            back_button("trdhome"),
            InlineKeyboardButton(text=MENU_TEXT, callback_data="menu"),
        ],
    ])


def service_home_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🌍 Усі міста", callback_data="all:asc"),
            InlineKeyboardButton(text="📍 Найближчі", callback_data="loc:asc"),
        ],
        [InlineKeyboardButton(text="📄 Гарантія", callback_data="warranty")],
        [InlineKeyboardButton(text=MENU_TEXT, callback_data="menu")],
    ])


def feedback_inline_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💬 Консультація", callback_data="fb:consult")],
        [InlineKeyboardButton(text="🛠 Сервісний центр", callback_data="fb:service")],
        [InlineKeyboardButton(text=MENU_TEXT, callback_data="menu")],
    ])


def rating_inline_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="⭐", callback_data="rate:1"),
            InlineKeyboardButton(text="⭐⭐", callback_data="rate:2"),
            InlineKeyboardButton(text="⭐⭐⭐", callback_data="rate:3"),
        ],
        [
            InlineKeyboardButton(text="⭐⭐⭐⭐", callback_data="rate:4"),
            InlineKeyboardButton(text="⭐⭐⭐⭐⭐", callback_data="rate:5"),
        ],
        [
            back_button("feedback"),
            InlineKeyboardButton(text=MENU_TEXT, callback_data="menu"),
        ],
    ])


def comment_inline_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=SKIP_TEXT, callback_data="fb:skip")],
        [
            back_button("feedback"),
            InlineKeyboardButton(text=MENU_TEXT, callback_data="menu"),
        ],
    ])


def question_confirm_inline_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="✅ Так, відправити", callback_data="faq:yes"),
            InlineKeyboardButton(text="🖋️ Відкоригувати", callback_data="faq:edit"),
        ],
        [InlineKeyboardButton(text=MENU_TEXT, callback_data="menu")],
    ])


def cities_keyboard(city_names: dict, prefix: str, page: int = 0, page_size: int = 10, back: str = "menu"):
    items = list(city_names.items())
    start = page * page_size
    chunk = items[start:start + page_size]
    rows = []
    row = []
    for key, title in chunk:
        row.append(InlineKeyboardButton(text=title, callback_data=f"{prefix}:{key}"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    prev_cb = f"{prefix}p:{page - 1}" if page > 0 else None
    next_cb = f"{prefix}p:{page + 1}" if start + page_size < len(items) else None
    rows.extend(nav_row(back, prev_cb, next_cb))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def warranty_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔗 Детальніше", url=WARRANTY_URL)],
        [
            back_button("aschome"),
            InlineKeyboardButton(text=MENU_TEXT, callback_data="menu"),
        ],
    ])


def b2b_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔗 Дізнатись більше", url=B2B_URL)],
        [InlineKeyboardButton(text=MENU_TEXT, callback_data="menu")],
    ])


def simple_menu_keyboard(back: str | None = None):
    return InlineKeyboardMarkup(inline_keyboard=nav_row(back))
