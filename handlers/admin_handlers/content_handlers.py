import re
import time
from html import escape
from urllib.parse import urlparse

from aiogram import F, Router, types
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.types import FSInputFile, InaccessibleMessage, InlineKeyboardButton, InlineKeyboardMarkup, InputMediaPhoto

from states.admin_states import ContentEdit
from utils.catalog import category_keys, load_catalog, save_catalog, sync_accessories_index
from utils.premium_emojis import back_button, next_button, prev_button
from utils.admin_ui import answer_admin
from utils.filters import IsAdmin, IsPrivateCallback
from utils.loader import bot
from utils.media_store import MEDIA_DIR, local_photo_path

router = Router()
router.message.filter(F.chat.type == ChatType.PRIVATE)
router.callback_query.filter(IsPrivateCallback())
PAGE_SIZE = 8
URL_FIELDS = {"url", "map_url"}

SECTIONS = {
    "offers": {"title": "🔥 Акції", "store": "offers", "grouped": True, "fields": ["title", "description", "text", "url"]},
    "products": {"title": "💻 Продукція", "store": "products", "grouped": True, "fields": ["title", "code", "colors", "description", "card"]},
    "accessories": {"title": "🎧 Аксесуари", "store": "accessories", "grouped": True, "fields": ["title", "code", "colors", "description", "card"]},
    "life": {"title": "💡 Лайфхаки", "store": "lifehacks", "grouped": False, "fields": ["title", "description", "text", "url"]},
    "news": {"title": "📰 Новини", "store": "news", "grouped": False, "fields": ["title", "description", "text", "url"]},
    "faq": {"title": "❓ Питання", "store": "faq", "grouped": False, "fields": ["title", "description", "text", "url"]},
    "online": {"title": "🛒 Онлайн магазини", "store": "online", "grouped": False, "fields": ["title", "description", "text", "url"]},
    "trdon": {"title": "🔁 Трейд-ін онлайн", "store": "tradein_online", "grouped": False, "fields": ["title", "description", "text", "url"]},
    "shops": {"title": "🏪 Магазини", "store": "shops", "grouped": True, "city": True, "fields": ["title", "description", "message", "map_url"]},
    "tradein": {"title": "📍 Пункти трейд-ін", "store": "trade_in", "grouped": True, "city": True, "fields": ["title", "description", "message", "map_url"]},
    "asc": {"title": "🛠️ Сервісні центри", "store": "asc", "grouped": True, "city": True, "fields": ["title", "description", "message", "map_url"]},
}

FIELD_TITLES = {
    "title": "Назва",
    "description": "Короткий опис",
    "text": "Текст",
    "card": "Характеристики",
    "code": "Код",
    "colors": "Кольори",
    "url": "Посилання",
    "message": "Текст",
    "map_url": "Посилання на карту",
}


def cancel_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="❌ Скасувати", callback_data="ct:cancel")]
    ])


def valid_url(value: str) -> bool:
    parsed = urlparse(value)
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def group_title(section: str, group: str) -> str:
    if group in {None, "", "-"}:
        return SECTIONS[section]["title"]
    if SECTIONS[section].get("city"):
        return load_catalog().get("city_names", {}).get(group, group)
    return group


def section_count(section: str) -> int:
    meta = SECTIONS[section]
    store = load_catalog().get(meta["store"], {})
    if meta["grouped"]:
        return sum(len(items) for items in store.values())
    return len(store)


async def admin_render(event, text: str, markup=None, photo: str | None = None):
    callback = event if isinstance(event, types.CallbackQuery) else None
    message = event.message if callback else event
    if isinstance(message, InaccessibleMessage):
        message = None
    use_photo = bool(photo) and len(text) <= 1024
    if callback and message is not None:
        try:
            if use_photo and message.photo:
                await message.edit_media(
                    InputMediaPhoto(media=FSInputFile(photo), caption=text, parse_mode="HTML"),
                    reply_markup=markup,
                )
                return
            if not use_photo and not message.photo:
                await message.edit_text(text, parse_mode="HTML", reply_markup=markup)
                return
        except TelegramBadRequest as exc:
            if "message is not modified" in str(exc).lower():
                return
    if callback and message is None and callback.inline_message_id and not use_photo:
        try:
            await bot.edit_message_text(
                text,
                inline_message_id=callback.inline_message_id,
                parse_mode="HTML",
                reply_markup=markup,
            )
            return
        except TelegramBadRequest as exc:
            if "message is not modified" in str(exc).lower():
                return
    if message is None:
        chat_id = event.from_user.id
        if use_photo:
            await bot.send_photo(chat_id, FSInputFile(photo), caption=text, parse_mode="HTML", reply_markup=markup)
        else:
            await bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=markup)
        return
    if use_photo:
        await message.answer_photo(FSInputFile(photo), caption=text, parse_mode="HTML", reply_markup=markup)
    else:
        await message.answer(text, parse_mode="HTML", reply_markup=markup)


def sections_keyboard():
    rows = []
    row = []
    for key, meta in SECTIONS.items():
        row.append(InlineKeyboardButton(text=f"{meta['title']} · {section_count(key)}", callback_data=f"ct:s:{key}"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([InlineKeyboardButton(text="🏙 Міста", callback_data="ct:cities:0")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def groups_for(section: str) -> list[tuple[str, str]]:
    meta = SECTIONS[section]
    catalog = load_catalog()
    if meta.get("city"):
        names = catalog.get("city_names", {})
        keys = list(catalog.get(meta["store"], {}).keys())
        for key in names:
            if key not in keys:
                keys.append(key)
        return [(key, names.get(key, key)) for key in keys]
    return [(key, key) for key in category_keys(meta["store"])]


def items_of(section: str, group: str) -> list:
    meta = SECTIONS[section]
    catalog = load_catalog()
    if meta["grouped"]:
        return list(catalog.get(meta["store"], {}).get(group, []))
    return list(catalog.get(meta["store"], []))


def write_items(section: str, group: str, items: list) -> None:
    catalog = load_catalog()
    meta = SECTIONS[section]
    if meta["grouped"]:
        catalog.setdefault(meta["store"], {})[group] = items
    else:
        catalog[meta["store"]] = items
    if section == "accessories":
        sync_accessories_index(catalog)
        known = set(catalog.get("accessories_by_code", {}))
        compatible = catalog.get("compatible", {})
        for product_code, codes in list(compatible.items()):
            compatible[product_code] = [code for code in codes if code in known]
    save_catalog(catalog)


def item_title(item: dict) -> str:
    return (item.get("title") or item.get("code") or "Без назви")[:60]


def groups_keyboard(section: str, page: int = 0):
    groups = groups_for(section)
    page_size = 10
    start = page * page_size
    chunk = groups[start:start + page_size]
    rows = []
    row = []
    for key, title in chunk:
        count = len(items_of(section, key))
        row.append(InlineKeyboardButton(text=f"{title} · {count}", callback_data=f"ct:g:{section}:{key}"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    nav = []
    if page > 0:
        nav.append(prev_button(f"ct:gp:{section}:{page - 1}"))
    if start + page_size < len(groups):
        nav.append(next_button(f"ct:gp:{section}:{page + 1}"))
    if nav:
        rows.append(nav)
    if not SECTIONS[section].get("city"):
        rows.append([InlineKeyboardButton(text="➕ Категорія", callback_data=f"ct:addcat:{section}")])
    rows.append([back_button("ct:home")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def visible_indices(items: list, query: str | None) -> list[int]:
    if not query:
        return list(range(len(items)))
    needle = query.lower()
    found = []
    for idx, item in enumerate(items):
        hay = " ".join(str(item.get(field) or "") for field in ("title", "code", "description", "text", "card", "message")).lower()
        if needle in hay:
            found.append(idx)
    return found


def list_text(section: str, group: str, query: str | None = None) -> str:
    items = items_of(section, group)
    shown = visible_indices(items, query)
    title = SECTIONS[section]["title"]
    if SECTIONS[section]["grouped"]:
        title = f"{title} · {escape(group_title(section, group))}"
    lines = [f"<b>{title}</b>", f"Пунктів: {len(shown)}"]
    if query:
        lines.append(f"Пошук: {escape(query)}")
    return "\n".join(lines)


def list_keyboard(section: str, group: str, page: int, query: str | None = None):
    items = items_of(section, group)
    indices = visible_indices(items, query)
    start = page * PAGE_SIZE
    chunk = indices[start:start + PAGE_SIZE]
    rows = []
    for idx in chunk:
        rows.append([InlineKeyboardButton(text=item_title(items[idx]), callback_data=f"ct:i:{section}:{group}:{idx}")])
    nav = []
    if page > 0:
        nav.append(prev_button(f"ct:p:{section}:{group}:{page - 1}"))
    if start + PAGE_SIZE < len(indices):
        nav.append(next_button(f"ct:p:{section}:{group}:{page + 1}"))
    if nav:
        rows.append(nav)
    rows.append([
        InlineKeyboardButton(text="➕ Додати", callback_data=f"ct:add:{section}:{group}"),
        InlineKeyboardButton(text="🔎 Пошук", callback_data=f"ct:find:{section}:{group}"),
    ])
    if query:
        rows.append([InlineKeyboardButton(text="✖️ Скинути пошук", callback_data=f"ct:clear:{section}:{group}")])
    back = f"ct:s:{section}" if SECTIONS[section]["grouped"] else "ct:home"
    rows.append([back_button(back)])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def item_keyboard(section: str, group: str, idx: int, total: int):
    rows = []
    fields = SECTIONS[section]["fields"]
    row = []
    for field in fields:
        row.append(InlineKeyboardButton(text=f"✏️ {FIELD_TITLES[field]}", callback_data=f"ct:e:{field}"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    nav = []
    if idx > 0:
        nav.append(prev_button(f"ct:i:{section}:{group}:{idx - 1}", "Попередня"))
    if idx + 1 < total:
        nav.append(next_button(f"ct:i:{section}:{group}:{idx + 1}", "Наступна"))
    if nav:
        rows.append(nav)
    move = []
    if idx > 0:
        move.append(InlineKeyboardButton(text="⬆️ Вище", callback_data="ct:up"))
    if idx + 1 < total:
        move.append(InlineKeyboardButton(text="⬇️ Нижче", callback_data="ct:down"))
    if move:
        rows.append(move)
    rows.append([
        InlineKeyboardButton(text="🖼 Фото", callback_data="ct:photo"),
        InlineKeyboardButton(text="📄 Копія", callback_data="ct:dup"),
        InlineKeyboardButton(text="🗑 Видалити", callback_data="ct:del"),
    ])
    page = idx // PAGE_SIZE
    rows.append([back_button(f"ct:p:{section}:{group}:{page}", "До списку")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def item_text(section: str, group: str, idx: int) -> str:
    items = items_of(section, group)
    item = items[idx]
    heading = SECTIONS[section]["title"]
    if SECTIONS[section]["grouped"]:
        heading = f"{heading} · {escape(group_title(section, group))}"
    lines = [f"<b>{heading}</b>", f"Пункт {idx + 1}/{len(items)}", ""]
    for field in SECTIONS[section]["fields"]:
        value = item.get(field) or "—"
        if len(str(value)) > 280:
            value = str(value)[:277] + "…"
        lines.append(f"<b>{FIELD_TITLES[field]}:</b> {escape(str(value))}")
    photo = "є" if local_photo_path(item.get("thumb")) else "немає"
    lines.append(f"<b>Фото:</b> {photo}")
    return "\n".join(lines)


async def show_item(target, section: str, group: str, idx: int):
    items = items_of(section, group)
    if idx < 0 or idx >= len(items):
        await admin_render(target, "Пункт не знайдено.", list_keyboard(section, group, 0))
        return
    item = items[idx]
    await admin_render(
        target,
        item_text(section, group, idx),
        item_keyboard(section, group, idx, len(items)),
        local_photo_path(item.get("thumb")),
    )


async def remember(state: FSMContext, section: str, group: str, idx: int | None = None, page: int = 0):
    await state.update_data(content_section=section, content_group=group, content_index=idx, content_page=page)


async def current_context(state: FSMContext):
    data = await state.get_data()
    if not data.get("content_section") or data.get("content_index") is None:
        return None
    return data


def home_text() -> str:
    total = sum(section_count(key) for key in SECTIONS)
    return f"<b>Контент</b>\nПунктів у каталозі: {total}\nОберіть розділ, який потрібно змінити або доповнити."


@router.message(IsAdmin(), F.text.in_({"Контент", "🗂 Контент"}))
async def content_home(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer(home_text(), reply_markup=sections_keyboard(), parse_mode="HTML")


@router.callback_query(IsAdmin(), F.data == "ct:home")
async def content_home_cb(callback: types.CallbackQuery, state: FSMContext):
    await state.set_state(None)
    await callback.answer()
    await admin_render(callback, home_text(), sections_keyboard())


@router.callback_query(IsAdmin(), F.data == "ct:cancel")
async def content_cancel(callback: types.CallbackQuery, state: FSMContext):
    data = await state.get_data()
    await state.set_state(None)
    await callback.answer("Скасовано")
    if data.get("content_section") and data.get("content_index") is not None:
        await show_item(callback, data["content_section"], data["content_group"], data["content_index"])
        return
    if data.get("content_section"):
        group = data.get("content_group") or "-"
        await admin_render(
            callback,
            list_text(data["content_section"], group, data.get("content_query")),
            list_keyboard(data["content_section"], group, data.get("content_page") or 0, data.get("content_query")),
        )
        return
    await admin_render(callback, home_text(), sections_keyboard())


@router.callback_query(IsAdmin(), F.data.regexp(r"^ct:s:[a-z]+$"))
async def content_section(callback: types.CallbackQuery, state: FSMContext):
    section = callback.data.split(":")[2]
    await callback.answer()
    if section not in SECTIONS:
        return
    await state.update_data(content_query=None)
    if SECTIONS[section]["grouped"]:
        await admin_render(callback, f"<b>{SECTIONS[section]['title']}</b>\nОберіть групу.", groups_keyboard(section))
        return
    await remember(state, section, "-", 0, 0)
    await admin_render(callback, list_text(section, "-"), list_keyboard(section, "-", 0))


@router.callback_query(IsAdmin(), F.data.regexp(r"^ct:gp:[a-z]+:\d+$"))
async def content_group_page(callback: types.CallbackQuery):
    _, _, section, page = callback.data.split(":")
    await callback.answer()
    await admin_render(callback, f"<b>{SECTIONS[section]['title']}</b>\nОберіть групу.", groups_keyboard(section, int(page)))


@router.callback_query(IsAdmin(), F.data.regexp(r"^ct:g:[a-z]+:[A-Za-z0-9_]+$"))
async def content_group(callback: types.CallbackQuery, state: FSMContext):
    _, _, section, group = callback.data.split(":")
    await remember(state, section, group, None, 0)
    await state.update_data(content_query=None)
    await callback.answer()
    await admin_render(callback, list_text(section, group), list_keyboard(section, group, 0))


@router.callback_query(IsAdmin(), F.data.regexp(r"^ct:p:[a-z]+:[A-Za-z0-9_\-]+:\d+$"))
async def content_page(callback: types.CallbackQuery, state: FSMContext):
    _, _, section, group, page = callback.data.split(":")
    query = (await state.get_data()).get("content_query")
    await remember(state, section, group, None, int(page))
    await callback.answer()
    await admin_render(
        callback,
        list_text(section, group, query),
        list_keyboard(section, group, int(page), query),
    )


@router.callback_query(IsAdmin(), F.data.regexp(r"^ct:clear:[a-z]+:[A-Za-z0-9_\-]+$"))
async def content_search_clear(callback: types.CallbackQuery, state: FSMContext):
    _, _, section, group = callback.data.split(":")
    await state.update_data(content_query=None)
    await remember(state, section, group, None, 0)
    await callback.answer()
    await admin_render(callback, list_text(section, group), list_keyboard(section, group, 0))


@router.callback_query(IsAdmin(), F.data.regexp(r"^ct:find:[a-z]+:[A-Za-z0-9_\-]+$"))
async def content_search_ask(callback: types.CallbackQuery, state: FSMContext):
    _, _, section, group = callback.data.split(":")
    await remember(state, section, group, None, 0)
    await state.set_state(ContentEdit.waiting_search)
    await callback.answer()
    await admin_render(callback, "Надішліть назву, код або частину тексту.", cancel_keyboard())


@router.message(IsAdmin(), ContentEdit.waiting_search, F.text)
async def content_search(message: types.Message, state: FSMContext):
    data = await state.get_data()
    section, group = data.get("content_section"), data.get("content_group")
    if not section or group is None:
        await state.clear()
        await message.answer("Сесію пошуку втрачено. Відкрийте список ще раз.")
        return
    query = message.text.strip()
    await state.update_data(content_query=query)
    await state.set_state(None)
    await message.answer(
        list_text(section, group, query),
        reply_markup=list_keyboard(section, group, 0, query),
        parse_mode="HTML",
    )


@router.callback_query(IsAdmin(), F.data.regexp(r"^ct:i:[a-z]+:[A-Za-z0-9_\-]+:\d+$"))
async def content_item(callback: types.CallbackQuery, state: FSMContext):
    _, _, section, group, idx = callback.data.split(":")
    await remember(state, section, group, int(idx), int(idx) // PAGE_SIZE)
    await state.set_state(None)
    await callback.answer()
    await show_item(callback, section, group, int(idx))


@router.callback_query(IsAdmin(), F.data.regexp(r"^ct:e:[a-z_]+$"))
async def content_edit_field(callback: types.CallbackQuery, state: FSMContext):
    field = callback.data.split(":")[2]
    data = await current_context(state)
    if not data:
        await callback.answer("Спочатку відкрийте пункт", show_alert=True)
        return
    await state.update_data(content_field=field)
    await state.set_state(ContentEdit.waiting_value)
    await callback.answer()
    hint = "\nПосилання має починатися з https://." if field in URL_FIELDS else ""
    await answer_admin(
        callback,
        f"Надішліть нове значення для поля «{FIELD_TITLES.get(field, field)}».\nЩоб очистити поле, надішліть «-».{hint}",
        reply_markup=cancel_keyboard(),
    )


@router.message(IsAdmin(), ContentEdit.waiting_value, F.text)
async def content_save_field(message: types.Message, state: FSMContext):
    data = await current_context(state)
    if not data or not data.get("content_field"):
        await state.clear()
        await message.answer("Сесію редагування втрачено. Відкрийте пункт ще раз.")
        return
    section, group, idx = data["content_section"], data["content_group"], data["content_index"]
    field = data["content_field"]
    items = items_of(section, group)
    if idx >= len(items):
        await state.clear()
        await message.answer("Пункт уже змінено. Відкрийте список ще раз.")
        return
    value = "" if message.text.strip() == "-" else message.text.strip()
    if field in URL_FIELDS and value and not valid_url(value):
        await message.answer("Посилання має починатися з http:// або https://.", reply_markup=cancel_keyboard())
        return
    old_code = items[idx].get("code")
    items[idx][field] = value
    if field == "title" and section in {"shops", "tradein", "asc"} and not items[idx].get("message"):
        items[idx]["message"] = value
    if field == "map_url" and section in {"shops", "tradein", "asc"}:
        items[idx]["markup"] = [[{"text": "📍 На карті", "url": value}]] if value else []
    write_items(section, group, items)
    if section == "accessories" and field == "code" and old_code and value and old_code != value:
        catalog = load_catalog()
        compatible = catalog.get("compatible", {})
        for product_code, codes in compatible.items():
            compatible[product_code] = [value if code == old_code else code for code in codes]
        save_catalog(catalog)
    await state.set_state(None)
    await message.answer("Збережено.")
    await show_item(message, section, group, idx)


@router.callback_query(IsAdmin(), F.data == "ct:photo")
async def content_photo_ask(callback: types.CallbackQuery, state: FSMContext):
    if not await current_context(state):
        await callback.answer("Спочатку відкрийте пункт", show_alert=True)
        return
    await state.set_state(ContentEdit.waiting_photo)
    await callback.answer()
    await answer_admin(callback, "Надішліть нове фото. Щоб прибрати фото, надішліть «-».", reply_markup=cancel_keyboard())


async def save_photo_file(photo) -> str:
    file = await bot.get_file(photo.file_id)
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    dest = MEDIA_DIR / f"admin_{photo.file_unique_id}.jpg"
    await bot.download_file(file.file_path, destination=dest)
    return f"Content/media/{dest.name}"


@router.message(IsAdmin(), ContentEdit.waiting_photo, F.photo)
async def content_save_photo(message: types.Message, state: FSMContext):
    data = await current_context(state)
    if not data:
        await state.clear()
        await message.answer("Сесію редагування втрачено. Відкрийте пункт ще раз.")
        return
    section, group, idx = data["content_section"], data["content_group"], data["content_index"]
    items = items_of(section, group)
    if idx >= len(items):
        await state.clear()
        await message.answer("Пункт уже змінено. Відкрийте список ще раз.")
        return
    items[idx]["thumb"] = await save_photo_file(message.photo[-1])
    items[idx].pop("thumb_url", None)
    write_items(section, group, items)
    await state.set_state(None)
    await message.answer("Фото збережено в папці проєкту.")
    await show_item(message, section, group, idx)


@router.message(IsAdmin(), ContentEdit.waiting_photo, F.text)
async def content_clear_photo(message: types.Message, state: FSMContext):
    data = await current_context(state)
    if not data:
        await state.clear()
        await message.answer("Сесію редагування втрачено. Відкрийте пункт ще раз.")
        return
    section, group, idx = data["content_section"], data["content_group"], data["content_index"]
    if message.text.strip() == "-":
        items = items_of(section, group)
        if idx < len(items):
            items[idx]["thumb"] = None
            items[idx].pop("thumb_url", None)
            write_items(section, group, items)
            await message.answer("Фото прибрано.")
    else:
        await message.answer("Надішліть фото або «-».", reply_markup=cancel_keyboard())
        return
    await state.set_state(None)
    await show_item(message, section, group, idx)


@router.callback_query(IsAdmin(), F.data.in_({"ct:up", "ct:down"}))
async def content_move(callback: types.CallbackQuery, state: FSMContext):
    data = await current_context(state)
    if not data:
        await callback.answer("Спочатку відкрийте пункт", show_alert=True)
        return
    section, group, idx = data["content_section"], data["content_group"], data["content_index"]
    items = items_of(section, group)
    target = idx - 1 if callback.data == "ct:up" else idx + 1
    if not (0 <= idx < len(items) and 0 <= target < len(items)):
        await callback.answer("Далі рухати нікуди")
        return
    items[idx], items[target] = items[target], items[idx]
    write_items(section, group, items)
    await remember(state, section, group, target, target // PAGE_SIZE)
    await callback.answer("Порядок оновлено")
    await show_item(callback, section, group, target)


@router.callback_query(IsAdmin(), F.data == "ct:dup")
async def content_duplicate(callback: types.CallbackQuery, state: FSMContext):
    data = await current_context(state)
    if not data:
        await callback.answer("Спочатку відкрийте пункт", show_alert=True)
        return
    section, group, idx = data["content_section"], data["content_group"], data["content_index"]
    items = items_of(section, group)
    if idx >= len(items):
        await callback.answer("Пункт не знайдено", show_alert=True)
        return
    clone = dict(items[idx])
    clone["id"] = str(int(time.time()))
    title = clone.get("title") or clone.get("code") or "Пункт"
    clone["title"] = f"{title} (копія)"
    items.insert(idx + 1, clone)
    write_items(section, group, items)
    await remember(state, section, group, idx + 1, (idx + 1) // PAGE_SIZE)
    await callback.answer("Копію створено")
    await show_item(callback, section, group, idx + 1)


@router.callback_query(IsAdmin(), F.data == "ct:del")
async def content_delete_ask(callback: types.CallbackQuery, state: FSMContext):
    data = await current_context(state)
    if not data:
        await callback.answer("Спочатку відкрийте пункт", show_alert=True)
        return
    await callback.answer()
    await admin_render(
        callback,
        "Видалити цей пункт? Зміну можна буде відновити лише з резервної копії каталогу.",
        InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="✅ Так", callback_data="ct:delok"),
            InlineKeyboardButton(text="❌ Ні", callback_data=f"ct:i:{data['content_section']}:{data['content_group']}:{data['content_index']}"),
        ]]),
    )


@router.callback_query(IsAdmin(), F.data == "ct:delok")
async def content_delete(callback: types.CallbackQuery, state: FSMContext):
    data = await current_context(state)
    if not data:
        await callback.answer("Спочатку відкрийте пункт", show_alert=True)
        return
    section, group, idx = data["content_section"], data["content_group"], data["content_index"]
    items = items_of(section, group)
    if 0 <= idx < len(items):
        items.pop(idx)
        write_items(section, group, items)
    await callback.answer("Видалено")
    page = min(data.get("content_page") or 0, max(0, (len(items) - 1) // PAGE_SIZE))
    await admin_render(
        callback,
        "Пункт видалено.\n" + list_text(section, group, data.get("content_query")),
        list_keyboard(section, group, page, data.get("content_query")),
    )


@router.callback_query(IsAdmin(), F.data.regexp(r"^ct:add:[a-z]+:[A-Za-z0-9_\-]+$"))
async def content_add(callback: types.CallbackQuery, state: FSMContext):
    _, _, section, group = callback.data.split(":")
    await remember(state, section, group, None, 0)
    await state.update_data(new_step="title", new_item={})
    await state.set_state(ContentEdit.waiting_new)
    await callback.answer()
    await answer_admin(callback, "Надішліть назву нового пункту.", reply_markup=cancel_keyboard())


async def finish_new_item(message: types.Message, state: FSMContext, section: str, group: str, item: dict):
    items = items_of(section, group)
    items.append(item)
    write_items(section, group, items)
    await state.set_state(None)
    await remember(state, section, group, len(items) - 1)
    await message.answer("Новий пункт додано.")
    await show_item(message, section, group, len(items) - 1)


@router.message(IsAdmin(), ContentEdit.waiting_new, F.text | F.photo)
async def content_add_steps(message: types.Message, state: FSMContext):
    data = await state.get_data()
    section, group = data.get("content_section"), data.get("content_group")
    if not section or group is None:
        await state.clear()
        await message.answer("Сесію додавання втрачено. Відкрийте список ще раз.")
        return
    step = data.get("new_step")
    item = data.get("new_item") or {}

    if step == "title" and message.text:
        item["title"] = message.text.strip()
        next_step = "code" if section in {"products", "accessories"} else "body"
        await state.update_data(new_item=item, new_step=next_step)
        prompt = "Надішліть код моделі." if next_step == "code" else "Надішліть основний текст пункту."
        await message.answer(prompt, reply_markup=cancel_keyboard())
        return

    if step == "code" and message.text:
        item["code"] = message.text.strip()
        await state.update_data(new_item=item, new_step="body")
        await message.answer("Надішліть характеристики або основний текст.", reply_markup=cancel_keyboard())
        return

    if step == "body" and message.text:
        body = message.text.strip()
        if section in {"products", "accessories"}:
            item["card"] = body
            item["description"] = body.split("\n")[0][:180]
            item["colors"] = item.get("colors") or ""
            item["category"] = group
            next_step = "photo"
            prompt = "Надішліть фото або «-», якщо фото не потрібне."
        elif section in {"shops", "tradein", "asc"}:
            item["message"] = body
            item["description"] = body
            item["markup"] = []
            next_step = "map"
            prompt = "Надішліть посилання на карту або «-»."
        else:
            item["text"] = body
            item["description"] = body.split("\n")[0][:180]
            item["url"] = None
            next_step = "url"
            prompt = "Надішліть посилання або «-»."
        item["id"] = str(int(time.time()))
        item["thumb"] = None
        await state.update_data(new_item=item, new_step=next_step)
        await message.answer(prompt, reply_markup=cancel_keyboard())
        return

    if step in {"url", "map"} and message.text:
        value = "" if message.text.strip() == "-" else message.text.strip()
        if value and not valid_url(value):
            await message.answer("Посилання має починатися з http:// або https://.", reply_markup=cancel_keyboard())
            return
        if step == "url":
            item["url"] = value or None
        else:
            item["map_url"] = value or None
            item["markup"] = [[{"text": "📍 На карті", "url": value}]] if value else []
        await state.update_data(new_item=item, new_step="photo")
        await message.answer("Надішліть фото або «-», якщо фото не потрібне.", reply_markup=cancel_keyboard())
        return

    if step == "photo":
        if message.photo:
            item["thumb"] = await save_photo_file(message.photo[-1])
        elif not (message.text and message.text.strip() == "-"):
            await message.answer("Надішліть фото або «-».", reply_markup=cancel_keyboard())
            return
        await finish_new_item(message, state, section, group, item)


@router.callback_query(IsAdmin(), F.data.regexp(r"^ct:addcat:[a-z]+$"))
async def content_add_category(callback: types.CallbackQuery, state: FSMContext):
    section = callback.data.split(":")[2]
    await state.update_data(content_section=section)
    await state.set_state(ContentEdit.waiting_category)
    await callback.answer()
    await answer_admin(callback, "Надішліть ключ нової категорії латиницею, наприклад Vision.", reply_markup=cancel_keyboard())


@router.message(IsAdmin(), ContentEdit.waiting_category, F.text)
async def content_save_category(message: types.Message, state: FSMContext):
    key = message.text.strip()
    section = (await state.get_data()).get("content_section")
    if section not in SECTIONS:
        await state.clear()
        await message.answer("Сесію втрачено. Відкрийте розділ ще раз.")
        return
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{1,24}", key):
        await message.answer("Ключ має бути латиницею, без пробілів. Спробуйте ще раз.")
        return
    catalog = load_catalog()
    store = SECTIONS[section]["store"]
    if key in catalog.get(store, {}):
        await message.answer(f"Категорія {escape(key)} уже є.")
        return
    catalog.setdefault(store, {})[key] = []
    save_catalog(catalog)
    await state.set_state(None)
    await message.answer(f"Категорію {escape(key)} додано.", reply_markup=groups_keyboard(section), parse_mode="HTML")


@router.callback_query(IsAdmin(), F.data.regexp(r"^ct:cities:\d+$"))
async def content_cities(callback: types.CallbackQuery):
    page = int(callback.data.split(":")[2])
    names = list(load_catalog().get("city_names", {}).items())
    page_size = 10
    start = page * page_size
    chunk = names[start:start + page_size]
    rows = [[InlineKeyboardButton(text=title, callback_data=f"ct:city:{key}")] for key, title in chunk]
    nav = []
    if page > 0:
        nav.append(prev_button(f"ct:cities:{page - 1}"))
    if start + page_size < len(names):
        nav.append(next_button(f"ct:cities:{page + 1}"))
    if nav:
        rows.append(nav)
    rows.append([InlineKeyboardButton(text="➕ Місто", callback_data="ct:addcity")])
    rows.append([back_button("ct:home")])
    await callback.answer()
    await admin_render(callback, "<b>Міста</b>\nДля магазинів, трейд-ін і сервісу.", InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(IsAdmin(), F.data.regexp(r"^ct:city:[A-Za-z0-9_]+$"))
async def content_city(callback: types.CallbackQuery, state: FSMContext):
    key = callback.data.split(":")[2]
    catalog = load_catalog()
    title = catalog.get("city_names", {}).get(key, key)
    await state.update_data(city_key=key)
    await callback.answer()
    shops = len(catalog.get("shops", {}).get(key, []))
    tradein = len(catalog.get("trade_in", {}).get(key, []))
    asc = len(catalog.get("asc", {}).get(key, []))
    await admin_render(
        callback,
        f"<b>{escape(title)}</b>\nКлюч: <code>{escape(key)}</code>\nМагазини: {shops}\nТрейд-ін: {tradein}\nСервіс: {asc}",
        InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="✏️ Назва", callback_data="ct:cityname")],
            [
                InlineKeyboardButton(text="🏪 Магазини", callback_data=f"ct:g:shops:{key}"),
                InlineKeyboardButton(text="🔁 Трейд-ін", callback_data=f"ct:g:tradein:{key}"),
            ],
            [InlineKeyboardButton(text="🛠 Сервіс", callback_data=f"ct:g:asc:{key}")],
            [back_button("ct:cities:0")],
        ]),
    )


@router.callback_query(IsAdmin(), F.data == "ct:cityname")
async def content_city_name_ask(callback: types.CallbackQuery, state: FSMContext):
    await state.set_state(ContentEdit.waiting_city)
    await state.update_data(city_mode="rename")
    await callback.answer()
    await answer_admin(callback, "Надішліть нову назву міста.", reply_markup=cancel_keyboard())


@router.callback_query(IsAdmin(), F.data == "ct:addcity")
async def content_city_add(callback: types.CallbackQuery, state: FSMContext):
    await state.set_state(ContentEdit.waiting_city)
    await state.update_data(city_mode="key")
    await callback.answer()
    await answer_admin(callback, "Надішліть ключ міста латиницею, наприклад Lutsk.", reply_markup=cancel_keyboard())


@router.message(IsAdmin(), ContentEdit.waiting_city, F.text)
async def content_city_save(message: types.Message, state: FSMContext):
    data = await state.get_data()
    mode = data.get("city_mode")
    catalog = load_catalog()
    if mode == "rename":
        key = data.get("city_key")
        catalog.setdefault("city_names", {})[key] = message.text.strip()
        save_catalog(catalog)
        await state.set_state(None)
        await message.answer("Назву міста збережено.")
        return
    if mode == "key":
        key = message.text.strip()
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{1,24}", key):
            await message.answer("Ключ має бути латиницею, без пробілів.")
            return
        if key in catalog.get("city_names", {}):
            await message.answer("Таке місто вже є.")
            return
        await state.update_data(city_key=key, city_mode="name")
        await message.answer("Надішліть назву міста українською.", reply_markup=cancel_keyboard())
        return
    key = data.get("city_key")
    catalog.setdefault("city_names", {})[key] = message.text.strip()
    for store in ("shops", "trade_in", "asc"):
        catalog.setdefault(store, {}).setdefault(key, [])
    save_catalog(catalog)
    await state.set_state(None)
    await message.answer(f"Місто {escape(message.text.strip())} додано. Тепер у нього можна додавати точки.", parse_mode="HTML")
