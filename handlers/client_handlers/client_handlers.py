from html import escape

from aiogram import Router, types, F
from aiogram.enums import ChatType
from aiogram.filters import CommandStart, Command
from aiogram.fsm.context import FSMContext
from aiogram.dispatcher.event.bases import SkipHandler
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import (
    ReplyKeyboardRemove,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputMediaPhoto,
    FSInputFile,
    InaccessibleMessage,
)

from database_functions.admin_db import get_all_admin_ids
from database_functions.client_db import check_user, add_user, update_user_activity
from database_functions.create_dbs import create_dbs
from database_functions.feedback_db import add_feedback, add_question
from database_functions.links_db import increment_link_count
from keyboards.client_keyboards import (
    PAGE_SIZE,
    get_hello_keyboard,
    get_start_keyboard,
    home_keyboard,
    section_inline_keyboard,
    MENU_TEXT,
    BACK_TEXT,
    SKIP_TEXT,
    OFFERS_TEXTS,
    LIFE_TEXTS,
    NEWS_TEXTS,
    PRODUCTS_TEXTS,
    BUY_TEXTS,
    TRADEIN_TEXTS,
    SERVICE_TEXTS,
    FAQ_TEXTS,
    FEEDBACK_TEXTS,
    B2B_TEXTS,
    CHANNEL_TEXTS,
    ALL_PLACES_TEXTS,
    WARRANTY_TEXTS,
    CONSULT_TEXTS,
    SERVICE_RATE_TEXTS,
    get_offline_keyboard,
    get_service_keyboard,
    get_tradein_keyboard,
    categories_keyboard,
    category_button,
    list_keyboard,
    browse_keyboard,
    product_actions,
    online_keyboard,
    offline_inline_keyboard,
    tradein_home_keyboard,
    service_home_keyboard,
    feedback_inline_keyboard,
    rating_inline_keyboard,
    comment_inline_keyboard,
    question_confirm_inline_keyboard,
    cities_keyboard,
    warranty_keyboard,
    b2b_keyboard,
    simple_menu_keyboard,
    channel_keyboard,
)
from Content.texts import (
    get_welcome_message,
    get_press_button_message,
    get_hello_reply,
    get_greeting_message,
    get_home_hint,
    get_choose_category,
    get_choose_lifehack,
    get_choose_news,
    get_choose_faq,
    get_choose_option,
    get_buy_prompt,
    get_service_prompt,
    get_feedback_prompt,
    get_tradein_prompt,
    get_tradein_city_prompt,
    get_accessories_prompt,
    get_stores_city_prompt,
    get_stores_prompt,
    get_asc_city_prompt,
    get_warranty_text,
    get_b2b_text,
    get_rate_prompt,
    get_comment_prompt,
    get_feedback_thanks,
    get_question_confirm,
    get_question_sent,
    get_question_edit,
    get_nearby_stores,
    get_nearby_services,
    get_nearby_tradein,
    get_no_results,
    get_location_needed,
    get_channel_message,
    get_help_message,
)
from states.client_states import ClientFlow
from utils.catalog import (
    load_catalog,
    category_keys,
    products,
    accessories,
    offers,
    find_product,
    locate_item,
    search_products,
    compatible_for,
    shops,
    tradein_points,
    service_centers,
    cities_with_places,
    nearest,
    place_map,
)
from utils.cards import card_view
from utils.inline_catalog import inline_query_for
from utils.premium_emojis import arrow_hint, back_button
from utils.filters import IsPrivateCallback
from utils.runtime import is_inline_enabled
from utils.media_store import cached_file_id, remember_file_id
from utils.loader import bot

router = Router()
router.message.filter(F.chat.type == ChatType.PRIVATE)
router.callback_query.filter(IsPrivateCallback())
RATING_TEXTS = {"⭐", "⭐⭐", "⭐⭐⭐", "⭐⭐⭐⭐", "⭐⭐⭐⭐⭐"}
MENU_TEXTS = {"⬆️ В меню", "⬆ В меню", "Головне меню", MENU_TEXT, "🏠 Головне меню"}
BACK_TEXTS = {"⬅️ Назад", "↩️ Назад", BACK_TEXT}
SKIP_TEXTS = {"⏩ Пропустити", SKIP_TEXT}
MAIN_TEXTS = (
    OFFERS_TEXTS | LIFE_TEXTS | NEWS_TEXTS | PRODUCTS_TEXTS | BUY_TEXTS | TRADEIN_TEXTS
    | SERVICE_TEXTS | FAQ_TEXTS | FEEDBACK_TEXTS | B2B_TEXTS | CHANNEL_TEXTS
    | {
        "👨‍💻 Адмін панель", "Контент", "Звернення", "Розсилка", "Статистика",
        "Адміністратори", "Посилання", "Головне меню", MENU_TEXT,
        "📣 Розсилка", "📊 Статистика", "🗂 Контент", "📥 Звернення",
        "🔗 Посилання", "👥 Адміністратори", "📝 Канал", "📰 Парсинг", "Парсинг", "/admin",
    }
)
CARD_KINDS = "prod|acc|offer|life|news|faq|online|trdon|shop|trdpt|ascpt|near|search|compat"
PLACE_KINDS = {"shop", "trdpt", "ascpt", "near"}


async def notify_admins(text: str):
    for admin_id in get_all_admin_ids():
        try:
            await bot.send_message(admin_id, text, parse_mode="HTML")
        except Exception:
            pass


async def send_main_menu(target: types.Message, user_id: int):
    await target.answer(get_greeting_message(), reply_markup=get_start_keyboard(user_id), parse_mode="HTML")
    await target.answer(get_home_hint(), reply_markup=home_keyboard(), parse_mode="HTML")


def accessible_message(callback: types.CallbackQuery):
    message = callback.message
    if message is None or isinstance(message, InaccessibleMessage):
        return None
    return message


async def answer_user(callback: types.CallbackQuery, text: str, reply_markup=None):
    await bot.send_message(
        callback.from_user.id,
        text,
        reply_markup=reply_markup,
        parse_mode="HTML",
        disable_web_page_preview=True,
    )


def photo_input(photo: str | None):
    if not photo:
        return None
    cached = cached_file_id(photo)
    if cached:
        return cached
    if str(photo).startswith("http"):
        return photo
    return FSInputFile(photo)


def remember_sent_photo(photo: str | None, sent) -> None:
    if photo and sent and getattr(sent, "photo", None):
        remember_file_id(photo, sent.photo[-1].file_id)


async def render(event, text: str, reply_markup=None, photo: str | None = None, parse_mode: str | None = "HTML"):
    text = text or get_no_results()
    media = photo_input(photo)
    use_photo = bool(media) and len(text) <= 1024
    callback = event if isinstance(event, types.CallbackQuery) else None
    message = accessible_message(callback) if callback else event
    inline_id = callback.inline_message_id if callback and message is None else None

    async def send_fresh():
        chat_id = message.chat.id if message is not None else callback.from_user.id
        if use_photo:
            try:
                sent = await bot.send_photo(
                    chat_id,
                    media,
                    caption=text,
                    reply_markup=reply_markup,
                    parse_mode=parse_mode,
                )
                remember_sent_photo(photo, sent)
                return
            except Exception:
                pass
        await bot.send_message(
            chat_id,
            text,
            reply_markup=reply_markup,
            disable_web_page_preview=True,
            parse_mode=parse_mode,
        )

    if callback is None:
        if use_photo:
            try:
                sent = await message.answer_photo(media, caption=text, reply_markup=reply_markup, parse_mode=parse_mode)
                remember_sent_photo(photo, sent)
                return
            except Exception:
                pass
        await message.answer(text, reply_markup=reply_markup, disable_web_page_preview=True, parse_mode=parse_mode)
        return

    if inline_id:
        can_edit_media = use_photo and not isinstance(media, FSInputFile)
        try:
            if can_edit_media:
                sent = await bot.edit_message_media(
                    media=InputMediaPhoto(media=media, caption=text, parse_mode=parse_mode),
                    inline_message_id=inline_id,
                    reply_markup=reply_markup,
                )
                remember_sent_photo(photo, sent)
            elif use_photo:
                await send_fresh()
                return
            else:
                try:
                    await bot.edit_message_text(
                        text,
                        inline_message_id=inline_id,
                        reply_markup=reply_markup,
                        disable_web_page_preview=True,
                        parse_mode=parse_mode,
                    )
                except TelegramBadRequest as exc:
                    if "message is not modified" in str(exc).lower():
                        return
                    await bot.edit_message_caption(
                        caption=text,
                        inline_message_id=inline_id,
                        reply_markup=reply_markup,
                        parse_mode=parse_mode,
                    )
            return
        except TelegramBadRequest as exc:
            if "message is not modified" in str(exc).lower():
                return
            await send_fresh()
            return

    try:
        if use_photo:
            if message.photo:
                sent = await message.edit_media(
                    InputMediaPhoto(media=media, caption=text, parse_mode=parse_mode),
                    reply_markup=reply_markup,
                )
                remember_sent_photo(photo, sent)
            else:
                await message.delete()
                await send_fresh()
        elif message.photo:
            await message.delete()
            await message.answer(text, reply_markup=reply_markup, disable_web_page_preview=True, parse_mode=parse_mode)
        else:
            await message.edit_text(text, reply_markup=reply_markup, disable_web_page_preview=True, parse_mode=parse_mode)
    except TelegramBadRequest as exc:
        if "message is not modified" in str(exc).lower():
            return
        await send_fresh()


def page_of(idx: int) -> int:
    return idx // PAGE_SIZE


def titled_places(items: list) -> list:
    result = []
    for item in items:
        title = item.get("title") or (item.get("message") or "Точка").split("\n")[0]
        result.append({**item, "title": title})
    return result


async def items_for(kind: str, key: str, state: FSMContext | None = None) -> list:
    if kind == "prod":
        return products(key)
    if kind == "acc":
        return accessories(key)
    if kind == "offer":
        return offers(key)
    if kind == "life":
        return load_catalog()["lifehacks"]
    if kind == "news":
        return load_catalog()["news"]
    if kind == "faq":
        return load_catalog()["faq"]
    if kind == "online":
        return load_catalog()["online"]
    if kind == "trdon":
        return load_catalog()["tradein_online"]
    if kind == "shop":
        return titled_places(shops(key))
    if kind == "trdpt":
        return titled_places(tradein_points(key))
    if kind == "ascpt":
        return titled_places(service_centers(key))
    if kind == "compat":
        return compatible_for(key)
    if state is None:
        return []
    data = await state.get_data()
    if kind == "near":
        return titled_places(data.get("nearest_items") or [])
    if kind == "search":
        return data.get("search_items") or []
    return []


def card_back(kind: str, key: str) -> str:
    return {
        "prod": "products",
        "acc": "accmenu",
        "offer": "offersback",
        "life": "menu",
        "news": "menu",
        "faq": "menu",
        "online": "buyhome",
        "trdon": "trdhome",
        "shop": "shopcityp:0",
        "trdpt": "trdcityp:0",
        "ascpt": "ascp:0",
        "near": "nearhome",
        "search": "accmenu",
        "compat": f"compatback:{key}",
    }.get(kind, "menu")


def card_links(kind: str, item: dict) -> list | None:
    if kind == "offer":
        return [InlineKeyboardButton(text="🛒 Де купити", callback_data="buy:online")]
    if kind in {"life", "news", "faq"} and item.get("url"):
        return [InlineKeyboardButton(text="🔗 Детальніше", url=item["url"])]
    if kind == "online" and item.get("url"):
        return [InlineKeyboardButton(text="🛒 До покупок", url=item["url"])]
    if kind == "trdon" and item.get("url"):
        return [InlineKeyboardButton(text="🔗 Сайт", url=item["url"])]
    if kind in PLACE_KINDS:
        map_url = place_map(item)
        if map_url:
            return [InlineKeyboardButton(text="📍 На карті", url=map_url)]
    return None


def section_prompt(kind: str) -> str:
    return {
        "life": get_choose_lifehack(),
        "news": get_choose_news(),
        "faq": get_choose_faq(),
        "online": "<b>Онлайн-магазини</b>\nОберіть магазин зі списку.",
        "trdon": "<b>Трейд-ін онлайн</b>\nОберіть партнера зі списку.",
        "shop": get_stores_prompt(),
        "trdpt": get_tradein_city_prompt(),
        "ascpt": get_asc_city_prompt(),
        "near": f"<b>Найближчі точки</b>\nГортайте картки кнопками {arrow_hint()}.",
        "search": "<b>Знайдені моделі</b>\nОберіть картку зі списку.",
        "compat": "<b>Сумісні аксесуари</b>\nОберіть картку зі списку.",
        "prod": get_choose_category(),
        "acc": get_accessories_prompt(),
        "offer": get_choose_category(),
    }.get(kind, get_choose_option())


async def show_card(event, kind: str, key: str, idx: int, state: FSMContext | None = None, details: bool = False):
    items = await items_for(kind, key, state)
    if not items:
        target_back = card_back(kind, key)
        await render(event, get_no_results(), simple_menu_keyboard(None if target_back == "menu" else target_back))
        return
    idx = max(0, min(idx, len(items) - 1))
    item = items[idx]
    text, photo, needs_details = card_view(item, kind, idx, len(items), details=details, key=key)
    if kind == "faq" and not details:
        hint = "Можна написати своє питання нижче."
        if "\n\n#" in text:
            body, tags = text.rsplit("\n\n#", 1)
            text = f"{body}\n\n{hint}\n\n#{tags}"
        else:
            text = f"{text}\n\n{hint}"
        if photo and len(text) > 1024:
            text, photo, needs_details = card_view(item, kind, idx, len(items), details=False, key=key)
    extra = None
    code_parts = (item.get("code") or "").split()
    code = code_parts[0] if code_parts else ""
    if kind in {"prod", "acc", "search", "compat"} and code:
        located = locate_item(code)
        accessory = kind in {"acc", "compat"} or (located is not None and located[0] == "acc")
        extra = product_actions(code, accessory=accessory)
    back = card_back(kind, key)
    if kind == "compat":
        located = locate_item(key)
        back = f"c:{located[0]}:{located[1]}:{located[2]}" if located else "products"
    if kind == "near" and state is not None:
        location_kind = (await state.get_data()).get("location_kind", "shops")
        back = {"shops": "buy:offline", "tradein": "trdhome", "asc": "aschome"}.get(location_kind, "menu")
    keyboard = browse_keyboard(
        kind,
        key,
        idx,
        len(items),
        back,
        details=details,
        needs_details=needs_details,
        links=card_links(kind, item),
        extra=extra,
    )
    await render(event, text, keyboard, photo, parse_mode="HTML")


async def show_list(event, kind: str, key: str, page: int, return_idx: int, state: FSMContext | None = None):
    items = await items_for(kind, key, state)
    if not items:
        await render(event, get_no_results(), simple_menu_keyboard(card_back(kind, key)))
        return
    return_idx = max(0, min(return_idx, len(items) - 1))
    pages = max(1, (len(items) + PAGE_SIZE - 1) // PAGE_SIZE)
    page = max(0, min(page, pages - 1))
    back = f"c:{kind}:{key}:{return_idx}"
    await render(
        event,
        f"{section_prompt(kind)}\n\nОберіть картку або гортайте список кнопками {arrow_hint()}.\nСторінка {page + 1} з {pages}",
        list_keyboard(items, kind, key, page, back),
    )


def asc_city_names() -> dict:
    found = cities_with_places("asc")
    if found:
        return found
    names = load_catalog()["city_names"]
    return {key: names[key] for key in ("Dnipro", "Kyiv", "Lviv", "Odesa") if key in names}


@router.message(CommandStart())
async def start_command(message: types.Message, state: FSMContext):
    await state.clear()
    user = message.from_user
    user_exists = check_user(user.id)
    args = (message.text or "").split()
    ref_link = None
    if len(args) > 1 and args[1].startswith("linktowatch_"):
        try:
            ref_link = int(args[1].split("_")[1])
            if not user_exists:
                increment_link_count(ref_link)
        except (ValueError, IndexError):
            pass

    if not user_exists:
        add_user(user.id, user.username, user.first_name, user.last_name, user.language_code, ref_link)
        update_user_activity(user.id)
        await message.answer(get_welcome_message(), reply_markup=ReplyKeyboardRemove(), parse_mode="HTML")
        await message.answer(get_press_button_message(), reply_markup=get_hello_keyboard(), parse_mode="HTML")
        return

    update_user_activity(user.id)
    await send_main_menu(message, user.id)


@router.message(F.text == "Привіт! 👋🏼")
async def hello_handler(message: types.Message, state: FSMContext):
    await state.clear()
    update_user_activity(message.from_user.id)
    await message.answer(get_hello_reply(), reply_markup=ReplyKeyboardRemove(), parse_mode="HTML")
    await send_main_menu(message, message.from_user.id)


@router.message(F.text.in_(MENU_TEXTS))
@router.message(Command("menu"))
async def menu_handler(message: types.Message, state: FSMContext):
    await state.clear()
    update_user_activity(message.from_user.id)
    await send_main_menu(message, message.from_user.id)


@router.message(Command("help"))
async def help_handler(message: types.Message, state: FSMContext):
    await state.clear()
    update_user_activity(message.from_user.id)
    await message.answer(
        get_help_message(),
        reply_markup=get_start_keyboard(message.from_user.id),
        parse_mode="HTML",
        disable_web_page_preview=True,
    )


@router.message(F.text.in_(CHANNEL_TEXTS))
async def channel_handler(message: types.Message, state: FSMContext):
    await state.clear()
    update_user_activity(message.from_user.id)
    await message.answer(
        get_channel_message(),
        reply_markup=channel_keyboard(),
        parse_mode="HTML",
        disable_web_page_preview=True,
    )


@router.callback_query(F.data == "menu")
async def menu_callback(callback: types.CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.answer()
    message = accessible_message(callback)
    has_photo = bool(message and (message.photo or message.caption))
    inline_without_message = bool(callback.inline_message_id and message is None)
    if has_photo or inline_without_message:
        if message is not None:
            await message.answer(get_home_hint(), reply_markup=home_keyboard(), parse_mode="HTML")
        else:
            await answer_user(callback, get_home_hint(), home_keyboard())
        return
    await render(callback, get_home_hint(), home_keyboard())


@router.message(F.text.in_(OFFERS_TEXTS))
@router.callback_query(F.data == "home:offers")
async def offers_handler(event: types.Message | types.CallbackQuery, state: FSMContext):
    await state.clear()
    if isinstance(event, types.CallbackQuery):
        await event.answer()
    else:
        update_user_activity(event.from_user.id)
    await render(event, get_choose_category(), categories_keyboard("offers", categories=category_keys("offers")))


@router.callback_query(F.data == "offersback")
async def offers_back(callback: types.CallbackQuery):
    await callback.answer()
    await render(callback, get_choose_category(), categories_keyboard("offers", categories=category_keys("offers")))


@router.message(F.text.in_(LIFE_TEXTS))
@router.callback_query(F.data == "home:life")
async def lifehacks_handler(event: types.Message | types.CallbackQuery, state: FSMContext):
    await state.clear()
    if isinstance(event, types.CallbackQuery):
        await event.answer()
    else:
        update_user_activity(event.from_user.id)
    if is_inline_enabled():
        await render(event, get_choose_lifehack(), section_inline_keyboard("💡 Обрати лайфхак", inline_query_for("life", "-")))
        return
    await show_card(event, "life", "-", 0)


@router.message(F.text.in_(NEWS_TEXTS))
@router.callback_query(F.data == "home:news")
async def news_handler(event: types.Message | types.CallbackQuery, state: FSMContext):
    await state.clear()
    if isinstance(event, types.CallbackQuery):
        await event.answer()
    else:
        update_user_activity(event.from_user.id)
    if is_inline_enabled():
        await render(event, get_choose_news(), section_inline_keyboard("📰 Обрати новину", inline_query_for("news", "-")))
        return
    await show_card(event, "news", "-", 0)


@router.message(F.text.in_(PRODUCTS_TEXTS))
@router.callback_query(F.data == "products")
@router.callback_query(F.data == "home:products")
async def products_handler(event: types.Message | types.CallbackQuery, state: FSMContext):
    await state.clear()
    if isinstance(event, types.CallbackQuery):
        await event.answer()
    else:
        update_user_activity(event.from_user.id)
    extra = [InlineKeyboardButton(text="🎧 Аксесуари", callback_data="accmenu")]
    await render(event, get_choose_category(), categories_keyboard("products", extra=extra, categories=category_keys("products")))


@router.callback_query(F.data == "accmenu")
async def accessories_menu(callback: types.CallbackQuery, state: FSMContext):
    await state.set_state(ClientFlow.accessory_search)
    await callback.answer()
    keyboard = categories_keyboard("acc", back="products", categories=category_keys("accessories"))
    rows = list(keyboard.inline_keyboard)
    universal = category_button("acc", "universal")
    rows.insert(-2, [universal])
    await render(callback, get_accessories_prompt(), InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.regexp(r"^(offers|products|acc):[A-Za-z0-9_]+:\d+$"))
async def category_open(callback: types.CallbackQuery, state: FSMContext):
    kind, category, _page = callback.data.split(":")
    mapped = {"offers": "offer", "products": "prod", "acc": "acc"}[kind]
    await callback.answer()
    await show_card(callback, mapped, category, 0, state)


@router.callback_query(F.data.regexp(rf"^c:({CARD_KINDS}):[^:]+:\d+$"))
async def card_open(callback: types.CallbackQuery, state: FSMContext):
    _, kind, key, idx = callback.data.split(":")
    await callback.answer()
    await show_card(callback, kind, key, int(idx), state, details=False)


@router.callback_query(F.data.regexp(rf"^d:({CARD_KINDS}):[^:]+:\d+$"))
async def card_details(callback: types.CallbackQuery, state: FSMContext):
    _, kind, key, idx = callback.data.split(":")
    await callback.answer()
    await show_card(callback, kind, key, int(idx), state, details=True)


@router.callback_query(F.data.regexp(rf"^l:({CARD_KINDS}):[^:]+:\d+:\d+$"))
async def card_list(callback: types.CallbackQuery, state: FSMContext):
    _, kind, key, page, return_idx = callback.data.split(":")
    await callback.answer()
    await show_list(callback, kind, key, int(page), int(return_idx), state)


@router.callback_query(F.data.regexp(r"^compat:.+:\d+$"))
async def compatible_open(callback: types.CallbackQuery, state: FSMContext):
    _, code, _page = callback.data.split(":")
    await callback.answer()
    await show_card(callback, "compat", code, 0, state)


@router.callback_query(F.data.regexp(r"^compatback:.+$"))
async def compatible_back(callback: types.CallbackQuery, state: FSMContext):
    code = callback.data.split(":", 1)[1]
    await callback.answer()
    located = locate_item(code)
    if not located:
        await render(callback, get_choose_category(), categories_keyboard("products", categories=category_keys("products")))
        return
    kind, category, idx = located
    await show_card(callback, kind, category, idx, state)


@router.message(F.text.in_(BUY_TEXTS))
@router.callback_query(F.data == "buyhome")
@router.callback_query(F.data == "home:buy")
async def buy_handler(event: types.Message | types.CallbackQuery, state: FSMContext):
    await state.clear()
    if isinstance(event, types.CallbackQuery):
        await event.answer()
    else:
        update_user_activity(event.from_user.id)
    await render(event, get_buy_prompt(), online_keyboard())


@router.callback_query(F.data == "buy:online")
async def buy_online(callback: types.CallbackQuery, state: FSMContext):
    await callback.answer()
    if is_inline_enabled():
        await render(
            callback,
            "<b>Онлайн-магазини</b>\nНатисніть кнопку й оберіть магазин.",
            InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🛒 Обрати магазин", switch_inline_query_current_chat=inline_query_for("online", "-"))],
                [back_button("buyhome"), InlineKeyboardButton(text=MENU_TEXT, callback_data="menu")],
            ]),
        )
        return
    await show_card(callback, "online", "-", 0, state)


@router.callback_query(F.data == "buy:offline")
async def buy_offline(callback: types.CallbackQuery, state: FSMContext):
    await state.update_data(location_kind="shops")
    await callback.answer()
    await render(callback, "<b>Магазини партнерів</b>\nОберіть місто або знайдіть найближчий магазин.", offline_inline_keyboard())


@router.callback_query(F.data.regexp(r"^all:(shops|tradein|asc)$"))
@router.message(F.text.in_(ALL_PLACES_TEXTS | {"🌍 Усі міста"}))
async def show_all_places(event: types.Message | types.CallbackQuery, state: FSMContext):
    if isinstance(event, types.CallbackQuery):
        kind = event.data.split(":")[1]
        await event.answer()
    else:
        kind = (await state.get_data()).get("location_kind", "shops")
    await state.update_data(location_kind=kind)
    if kind == "asc":
        await render(event, get_asc_city_prompt(), cities_keyboard(asc_city_names(), "asc", back="aschome"))
        return
    if kind == "tradein":
        await render(event, get_tradein_city_prompt(), cities_keyboard(load_catalog()["city_names"], "trdcity", 0, back="trdhome"))
        return
    await render(event, get_stores_city_prompt(), cities_keyboard(load_catalog()["city_names"], "shopcity", 0, back="buy:offline"))


@router.message(F.text.in_(BACK_TEXTS))
async def back_handler(message: types.Message, state: FSMContext):
    data = await state.get_data()
    kind = data.get("location_kind")
    await state.set_state(None)
    if kind == "shops":
        await render(message, get_buy_prompt(), offline_inline_keyboard())
        await message.answer(get_greeting_message(), reply_markup=get_start_keyboard(message.from_user.id), parse_mode="HTML")
        return
    if kind == "tradein":
        await render(message, get_tradein_prompt(), tradein_home_keyboard())
        await message.answer(get_greeting_message(), reply_markup=get_start_keyboard(message.from_user.id), parse_mode="HTML")
        return
    if kind == "asc":
        await render(message, get_service_prompt(), service_home_keyboard())
        await message.answer(get_greeting_message(), reply_markup=get_start_keyboard(message.from_user.id), parse_mode="HTML")
        return
    await state.clear()
    await send_main_menu(message, message.from_user.id)


@router.callback_query(F.data.regexp(r"^loc:(shops|tradein|asc)$"))
async def ask_location(callback: types.CallbackQuery, state: FSMContext):
    kind = callback.data.split(":")[1]
    await state.update_data(location_kind=kind)
    await state.set_state(ClientFlow.waiting_location)
    await callback.answer()
    await render(callback, get_location_needed(), simple_menu_keyboard("buy:offline" if kind == "shops" else ("trdhome" if kind == "tradein" else "aschome")))
    keyboard = get_offline_keyboard() if kind == "shops" else (get_tradein_keyboard() if kind == "tradein" else get_service_keyboard())
    message = accessible_message(callback)
    if message:
        await message.answer("Натисніть кнопку геолокації нижче.", reply_markup=keyboard, parse_mode="HTML")
    else:
        await answer_user(callback, "Натисніть кнопку геолокації нижче.", keyboard)


@router.callback_query(F.data.regexp(r"^(shopcity|trdcity|asc)p:\d+$"))
async def cities_page(callback: types.CallbackQuery):
    prefix, page = callback.data.split(":")
    prefix = prefix[:-1]
    back = "menu"
    prompt = get_choose_option()
    names = load_catalog()["city_names"]
    if prefix == "asc":
        names = asc_city_names()
        prompt = get_asc_city_prompt()
        back = "aschome"
    elif prefix == "trdcity":
        back = "trdhome"
        prompt = get_tradein_city_prompt()
    else:
        back = "buy:offline"
        prompt = get_stores_city_prompt()
    await callback.answer()
    await render(callback, prompt, cities_keyboard(names, prefix, int(page), back=back))


@router.callback_query(F.data.regexp(r"^(shopcity|trdcity|asc):[A-Za-z0-9_]+$"))
async def city_selected(callback: types.CallbackQuery, state: FSMContext):
    prefix, key = callback.data.split(":")
    kind = {"shopcity": "shop", "trdcity": "trdpt", "asc": "ascpt"}[prefix]
    await callback.answer()
    if is_inline_enabled():
        prompt = {"shop": get_stores_prompt(), "trdpt": get_tradein_city_prompt(), "ascpt": get_asc_city_prompt()}[kind]
        back = {"shop": "shopcityp:0", "trdpt": "trdcityp:0", "ascpt": "ascp:0"}[kind]
        await render(
            callback,
            prompt,
            InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🔎 Обрати зі списку", switch_inline_query_current_chat=inline_query_for(kind, key))],
                [back_button(back), InlineKeyboardButton(text=MENU_TEXT, callback_data="menu")],
            ]),
        )
        return
    await show_card(callback, kind, key, 0, state)


@router.callback_query(F.data == "nearhome")
async def near_home(callback: types.CallbackQuery, state: FSMContext):
    await callback.answer()
    await show_card(callback, "near", "-", 0, state)


@router.message(F.location)
async def location_handler(message: types.Message, state: FSMContext):
    data = await state.get_data()
    kind = data.get("location_kind", "shops")
    lat = message.location.latitude
    lon = message.location.longitude
    if kind == "asc":
        items = nearest("asc", lat, lon)
        text = get_nearby_services()
    elif kind == "tradein":
        items = nearest("trade_in", lat, lon)
        text = get_nearby_tradein()
    else:
        items = nearest("shops", lat, lon)
        text = get_nearby_stores()
    await state.update_data(nearest_items=items, location_kind=kind)
    await state.set_state(None)
    if not items:
        await message.answer(get_no_results(), reply_markup=get_start_keyboard(message.from_user.id), parse_mode="HTML")
        return
    await message.answer(text, reply_markup=get_start_keyboard(message.from_user.id), parse_mode="HTML")
    await show_card(message, "near", "-", 0, state)


@router.message(F.text.in_(TRADEIN_TEXTS))
@router.callback_query(F.data == "trdhome")
@router.callback_query(F.data == "home:tradein")
async def tradein_handler(event: types.Message | types.CallbackQuery, state: FSMContext):
    await state.clear()
    await state.update_data(location_kind="tradein")
    if isinstance(event, types.CallbackQuery):
        await event.answer()
    else:
        update_user_activity(event.from_user.id)
    await render(event, get_tradein_prompt(), tradein_home_keyboard())


@router.message(F.text.in_(ALL_PLACES_TEXTS))
@router.callback_query(F.data == "trd:cities:0")
async def tradein_cities(event: types.Message | types.CallbackQuery):
    if isinstance(event, types.CallbackQuery):
        await event.answer()
    await render(event, get_tradein_city_prompt(), cities_keyboard(load_catalog()["city_names"], "trdcity", 0, back="trdhome"))


@router.callback_query(F.data == "trd:online:0")
async def tradein_online(callback: types.CallbackQuery, state: FSMContext):
    await callback.answer()
    if is_inline_enabled():
        await render(
            callback,
            "<b>Трейд-ін онлайн</b>\nНатисніть кнопку й оберіть партнера.",
            InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🔎 Обрати партнера", switch_inline_query_current_chat=inline_query_for("trdon", "-"))],
                [back_button("trdhome"), InlineKeyboardButton(text=MENU_TEXT, callback_data="menu")],
            ]),
        )
        return
    await show_card(callback, "trdon", "-", 0, state)


@router.message(F.text.in_(SERVICE_TEXTS))
@router.callback_query(F.data == "aschome")
@router.callback_query(F.data == "home:service")
async def service_handler(event: types.Message | types.CallbackQuery, state: FSMContext):
    await state.clear()
    await state.update_data(location_kind="asc")
    if isinstance(event, types.CallbackQuery):
        await event.answer()
    else:
        update_user_activity(event.from_user.id)
    await render(event, get_service_prompt(), service_home_keyboard())


@router.message(F.text.in_(WARRANTY_TEXTS))
@router.callback_query(F.data == "warranty")
async def warranty_handler(event: types.Message | types.CallbackQuery):
    if isinstance(event, types.CallbackQuery):
        await event.answer()
    else:
        update_user_activity(event.from_user.id)
    await render(event, get_warranty_text(), warranty_keyboard())


@router.message(F.text.in_(FAQ_TEXTS))
@router.callback_query(F.data == "home:faq")
async def faq_handler(event: types.Message | types.CallbackQuery, state: FSMContext):
    await state.clear()
    await state.set_state(ClientFlow.faq_question)
    if isinstance(event, types.CallbackQuery):
        await event.answer()
    else:
        update_user_activity(event.from_user.id)
    if is_inline_enabled():
        await render(event, get_choose_faq(), section_inline_keyboard("❓ Обрати питання", inline_query_for("faq", "-")))
        return
    await show_card(event, "faq", "-", 0, state)


@router.message(ClientFlow.faq_question, F.text, ~F.text.startswith("/"))
async def faq_custom(message: types.Message, state: FSMContext):
    if message.text in MENU_TEXTS or message.text in MAIN_TEXTS or message.text in BACK_TEXTS:
        await state.clear()
        raise SkipHandler
    await state.update_data(question=message.text)
    await state.set_state(ClientFlow.faq_confirm)
    await message.answer(get_question_confirm(message.text), reply_markup=question_confirm_inline_keyboard(), parse_mode="HTML")


@router.callback_query(F.data == "faq:yes")
async def faq_send(callback: types.CallbackQuery, state: FSMContext):
    question = (await state.get_data()).get("question", "")
    add_question(callback.from_user.id, callback.from_user.username, question)
    await notify_admins(
        "❓ <b>Нове питання</b>\n"
        f"Від: @{callback.from_user.username or '—'} ({callback.from_user.id})\n\n"
        f"{escape(question)}"
    )
    await state.clear()
    await callback.answer()
    await render(callback, get_question_sent(), simple_menu_keyboard())


@router.callback_query(F.data == "faq:edit")
async def faq_edit(callback: types.CallbackQuery, state: FSMContext):
    await state.set_state(ClientFlow.faq_question)
    await callback.answer()
    await render(callback, get_question_edit(), simple_menu_keyboard())


@router.message(F.text.in_(FEEDBACK_TEXTS))
@router.callback_query(F.data == "feedback")
@router.callback_query(F.data == "home:feedback")
async def feedback_handler(event: types.Message | types.CallbackQuery, state: FSMContext):
    await state.clear()
    if isinstance(event, types.CallbackQuery):
        await event.answer()
    else:
        update_user_activity(event.from_user.id)
    await render(event, get_feedback_prompt(), feedback_inline_keyboard())


@router.callback_query(F.data.in_({"fb:consult", "fb:service"}))
async def feedback_kind(callback: types.CallbackQuery, state: FSMContext):
    kind = "Оцінити консультацію" if callback.data == "fb:consult" else "Оцінити Сервісний центр"
    await state.update_data(feedback_kind=kind)
    await callback.answer()
    await render(callback, get_rate_prompt(), rating_inline_keyboard())


@router.callback_query(F.data.regexp(r"^rate:[1-5]$"))
async def feedback_rate(callback: types.CallbackQuery, state: FSMContext):
    data = await state.get_data()
    if not data.get("feedback_kind"):
        await callback.answer()
        await render(callback, get_feedback_prompt(), feedback_inline_keyboard())
        return
    stars = "⭐" * int(callback.data.split(":")[1])
    await state.update_data(rating=stars)
    await state.set_state(ClientFlow.feedback_comment)
    await callback.answer()
    await render(callback, get_comment_prompt(), comment_inline_keyboard())


async def save_feedback(user, state: FSMContext, comment: str):
    data = await state.get_data()
    add_feedback(user.id, user.username, data.get("feedback_kind", ""), data.get("rating", ""), comment)
    await notify_admins(
        "🗯️ <b>Новий відгук</b>\n"
        f"Тип: {data.get('feedback_kind')}\n"
        f"Оцінка: {data.get('rating')}\n"
        f"Від: @{user.username or '—'} ({user.id})\n"
        f"Коментар: {escape(comment or '—')}"
    )
    await state.clear()


@router.callback_query(F.data == "fb:skip")
async def feedback_skip(callback: types.CallbackQuery, state: FSMContext):
    await save_feedback(callback.from_user, state, comment="")
    await callback.answer()
    await render(callback, get_feedback_thanks(), simple_menu_keyboard())


@router.message(ClientFlow.feedback_comment, F.text.in_(SKIP_TEXTS))
async def feedback_skip_text(message: types.Message, state: FSMContext):
    await save_feedback(message.from_user, state, comment="")
    await message.answer(get_feedback_thanks(), reply_markup=get_start_keyboard(message.from_user.id), parse_mode="HTML")


@router.message(ClientFlow.feedback_comment, F.text, ~F.text.in_(BACK_TEXTS | MENU_TEXTS | SKIP_TEXTS))
async def feedback_comment(message: types.Message, state: FSMContext):
    if message.text in MENU_TEXTS or message.text in MAIN_TEXTS:
        await state.clear()
        raise SkipHandler
    await save_feedback(message.from_user, state, comment=message.text or "")
    await message.answer(get_feedback_thanks(), reply_markup=get_start_keyboard(message.from_user.id), parse_mode="HTML")


@router.message(F.text.in_(B2B_TEXTS))
@router.callback_query(F.data == "b2b")
@router.callback_query(F.data == "home:b2b")
async def b2b_handler(event: types.Message | types.CallbackQuery, state: FSMContext):
    await state.clear()
    if isinstance(event, types.CallbackQuery):
        await event.answer()
    else:
        update_user_activity(event.from_user.id)
    await render(event, get_b2b_text(), b2b_keyboard())


@router.message(ClientFlow.accessory_search, F.text, ~F.text.startswith("/"))
async def accessory_search(message: types.Message, state: FSMContext):
    if message.text in MENU_TEXTS or message.text in MAIN_TEXTS or message.text in BACK_TEXTS:
        await state.clear()
        raise SkipHandler
    found = search_products(message.text)
    if not found:
        await message.answer(get_no_results(), parse_mode="HTML")
        return
    await state.update_data(search_items=found)
    await show_card(message, "search", "-", 0, state)


@router.message(F.text.in_(CONSULT_TEXTS | SERVICE_RATE_TEXTS))
async def feedback_kind_text(message: types.Message, state: FSMContext):
    kind = "Оцінити консультацію" if message.text in CONSULT_TEXTS else "Оцінити Сервісний центр"
    await state.update_data(feedback_kind=kind)
    await message.answer(get_rate_prompt(), reply_markup=rating_inline_keyboard(), parse_mode="HTML")


@router.message(F.text.in_(RATING_TEXTS))
async def feedback_rate_text(message: types.Message, state: FSMContext):
    data = await state.get_data()
    if not data.get("feedback_kind"):
        await send_main_menu(message, message.from_user.id)
        return
    await state.update_data(rating=message.text)
    await state.set_state(ClientFlow.feedback_comment)
    await message.answer(get_comment_prompt(), reply_markup=comment_inline_keyboard(), parse_mode="HTML")


@router.message(ClientFlow.faq_confirm, F.text == "✅ Так, відправити")
async def faq_send_text(message: types.Message, state: FSMContext):
    question = (await state.get_data()).get("question", "")
    add_question(message.from_user.id, message.from_user.username, question)
    await notify_admins(
        "❓ <b>Нове питання</b>\n"
        f"Від: @{message.from_user.username or '—'} ({message.from_user.id})\n\n"
        f"{escape(question)}"
    )
    await state.clear()
    await message.answer(get_question_sent(), reply_markup=get_start_keyboard(message.from_user.id), parse_mode="HTML")


@router.message(F.text.regexp(r"^[AА][A-Za-z0-9/]+$"))
async def code_lookup(message: types.Message, state: FSMContext):
    item = find_product(message.text.strip())
    if not item:
        return
    located = locate_item(message.text.strip())
    if located:
        kind, category, idx = located
        await show_card(message, kind, category, idx, state, details=True)
        return
    await state.update_data(search_items=[item])
    await show_card(message, "search", "-", 0, state, details=True)


@router.message(F.text)
async def fallback_handler(message: types.Message, state: FSMContext):
    if await state.get_state():
        raise SkipHandler
    if message.text in MAIN_TEXTS or message.text in MENU_TEXTS or (message.text or "").startswith("/"):
        raise SkipHandler
    from Content.texts import get_use_buttons
    await message.answer(get_use_buttons(), reply_markup=get_start_keyboard(message.from_user.id), parse_mode="HTML")


async def on_startup(router):
    import logging
    logger = logging.getLogger("buyofficial")
    me = await bot.get_me()
    create_dbs()
    from utils.bot_menu import configure_bot_menu
    await configure_bot_menu()
    from utils.runtime import set_inline_enabled
    set_inline_enabled(bool(me.supports_inline_queries))
    if me.supports_inline_queries:
        logger.info("Inline mode: увімкнено")
    else:
        logger.warning("Увімкніть inline mode у BotFather: /setinline")
    logger.info("Bot: @%s запущений!", me.username)


async def on_shutdown(router):
    import logging
    me = await bot.get_me()
    logging.getLogger("buyofficial").info("Bot: @%s зупинений!", me.username)
