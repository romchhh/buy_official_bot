import re
from pathlib import Path

from utils.cards import full_text, item_subtitle, item_title
from utils.catalog import (
    accessories,
    compatible_for,
    load_catalog,
    offers,
    products,
    service_centers,
    shops,
    tradein_points,
)

CATEGORY_ALIASES = {
    "iphone": "iPhone",
    "mac": "Mac",
    "ipad": "iPad",
    "watch": "Watch",
    "apple watch": "Watch",
    "apple_watch": "Watch",
    "applewatch": "Watch",
    "airpods": "AirPods",
    "universal": "universal",
}


def normalize_category(value: str) -> str:
    key = (value or "").strip()
    return CATEGORY_ALIASES.get(key.lower(), key)


QUERY_CATEGORY = {
    "iPhone": "iphone",
    "Mac": "mac",
    "iPad": "ipad",
    "Watch": "apple watch",
    "AirPods": "airpods",
    "universal": "універсальні",
}


def city_query_name(key: str) -> str:
    names = load_catalog().get("city_names") or {}
    return (names.get(key) or key).lower()


def inline_query_for(kind: str, key: str) -> str | None:
    category = QUERY_CATEGORY.get(key, (key or "").lower())
    if kind == "offer":
        return f"акції {category}"
    if kind == "prod":
        return f"продукція {category}"
    if kind == "acc":
        return f"аксесуари {category}"
    if kind == "news":
        return "новини"
    if kind == "life":
        return "лайфхаки"
    if kind == "faq":
        return "питання"
    if kind == "online":
        return "онлайн"
    if kind == "trdon":
        return "трейд-ін онлайн"
    if kind == "shop":
        return f"магазини {city_query_name(key)}"
    if kind == "trdpt":
        return f"трейд-ін {city_query_name(key)}"
    if kind == "ascpt":
        return f"сервіс {city_query_name(key)}"
    if kind == "compat":
        return f"сумісні {key}"
    return None


def resolve_city(value: str) -> str | None:
    needle = (value or "").strip().casefold()
    if not needle:
        return None
    names = load_catalog().get("city_names") or {}
    for key, title in names.items():
        if needle in {key.casefold(), str(title).casefold()}:
            return key
    return None


def take_category(rest: str) -> tuple[str, str] | None:
    text = (rest or "").strip()
    if not text:
        return None
    aliases = sorted(CATEGORY_ALIASES.items(), key=lambda item: len(item[0]), reverse=True)
    aliases.append(("універсальні", "universal"))
    aliases.append(("універсальний", "universal"))
    lowered = text.casefold()
    for alias, key in aliases:
        if lowered == alias or lowered.startswith(alias + " "):
            search = text[len(alias):].strip()
            return key, search
    first, _, search = text.partition(" ")
    return normalize_category(first), search.strip()


def parse_readable_query(query: str) -> tuple[str, str, str] | None:
    text = " ".join((query or "").strip().split())
    lowered = text.casefold()
    singles = {
        "лайфхаки": ("life", "-", ""),
        "лайфхак": ("life", "-", ""),
        "новини": ("news", "-", ""),
        "питання": ("faq", "-", ""),
        "faq": ("faq", "-", ""),
        "онлайн": ("online", "-", ""),
        "трейд-ін онлайн": ("trdon", "-", ""),
        "трейдін онлайн": ("trdon", "-", ""),
    }
    if lowered in singles:
        return singles[lowered]
    for prefix, kind in (
        ("трейд-ін онлайн", "trdon"),
        ("трейдін онлайн", "trdon"),
        ("аксесуари", "acc"),
        ("продукція", "prod"),
        ("магазини", "shop"),
        ("трейд-ін", "trdpt"),
        ("трейдін", "trdpt"),
        ("сервіс", "ascpt"),
        ("сумісні", "compat"),
        ("акції", "offer"),
        ("лайфхаки", "life"),
        ("новини", "news"),
        ("питання", "faq"),
        ("онлайн", "online"),
    ):
        if lowered == prefix or lowered.startswith(prefix + " "):
            rest = text[len(prefix):].strip()
            if kind in {"life", "news", "faq", "online", "trdon"}:
                return kind, "-", rest
            if kind == "compat":
                return ("compat", rest, "") if rest else None
            if kind in {"shop", "trdpt", "ascpt"}:
                city, _, search = rest.partition(" ")
                resolved = resolve_city(city)
                return (kind, resolved, search.strip()) if resolved else None
            parsed = take_category(rest)
            return (kind, parsed[0], parsed[1]) if parsed else None
    return None


def parse_inline_query(raw: str) -> tuple[str, str, str] | None:
    query = (raw or "").strip()
    if not query.startswith("bot."):
        return parse_readable_query(query)
    body = query[4:].strip()
    search = ""
    if " " in body:
        body, search = body.split(" ", 1)
        search = search.strip()

    if body.startswith("offers."):
        return "offer", normalize_category(body.split(".", 1)[1]), search
    if body.startswith("products.a_"):
        return "acc", normalize_category(body.split("a_", 1)[1]), search
    if body.startswith("products."):
        return "prod", normalize_category(body.split(".", 1)[1]), search
    if body in {"news", "news."}:
        return "news", "-", search
    if body in {"new", "new."}:
        return "life", "-", search
    if body in {"faq", "faq."}:
        return "faq", "-", search
    if body in {"online", "online."}:
        return "online", "-", search
    if body in {"tradein_online", "tradein_online."}:
        return "trdon", "-", search
    if body.startswith("shops."):
        return "shop", body.split(".", 1)[1], search
    if body.startswith("trade_in."):
        return "trdpt", body.split(".", 1)[1], search
    if body.startswith("asc."):
        return "ascpt", body.split(".", 1)[1], search
    if body.startswith("compatible."):
        return "compat", body.split(".", 1)[1], search
    return None


def items_for_inline(kind: str, key: str) -> list:
    if kind == "offer":
        return offers(key)
    if kind == "prod":
        return products(key)
    if kind == "acc":
        return accessories(key)
    if kind == "news":
        return load_catalog()["news"]
    if kind == "life":
        return load_catalog()["lifehacks"]
    if kind == "faq":
        return load_catalog()["faq"]
    if kind == "online":
        return load_catalog()["online"]
    if kind == "trdon":
        return load_catalog()["tradein_online"]
    if kind == "shop":
        return shops(key)
    if kind == "trdpt":
        return tradein_points(key)
    if kind == "ascpt":
        return service_centers(key)
    if kind == "compat":
        return compatible_for(key)
    return []


def public_thumb(item: dict) -> str | None:
    preview = (item.get("thumb_url") or "").strip()
    if preview.startswith("http"):
        return preview
    thumb = (item.get("thumb") or "").strip()
    if thumb.startswith("http"):
        return thumb
    name = Path(thumb).name
    match = re.fullmatch(r"img_d_m_([0-9a-fA-F]+)_([0-9a-fA-F]+)\.(jpg|jpeg|png|webp)", name)
    if not match:
        return None
    folder, file_id, ext = match.groups()
    return f"https://pipe.bot/img/d/m/{folder}/{file_id}.{ext}"


def store_name(item: dict) -> str:
    first = (item.get("text") or "").split("\n")[0].strip()
    return first or item_title(item)


def clean_inline_title(item: dict, kind: str | None = None) -> str:
    if kind == "online":
        title = store_name(item)
    else:
        title = item_title(item)
    title = title.replace("…", "").replace("...", "").strip(" .")
    return title[:90] or "Картка"


def inline_description(item: dict, kind: str) -> str:
    if kind in {"prod", "acc", "compat"}:
        subtitle = item_subtitle(item).split("\n")[0].strip()
        return subtitle[:140]
    if kind == "online":
        slogan = item_title(item)
        name = store_name(item)
        if slogan and slogan.casefold() != name.casefold():
            return slogan[:140]
        lines = [line.strip() for line in (item.get("text") or "").split("\n")[1:] if line.strip()]
        return (lines[0] if lines else "")[:140]
    skip = {"налаштування", "налаштування:", "результат:", "що потрібно:"}
    candidates = [
        (item.get("description") or "").strip(),
        *full_text(item, kind).split("\n")[1:],
    ]
    title = clean_inline_title(item).casefold()
    for candidate in candidates:
        line = " ".join(candidate.split()).strip(" .")
        if not line or line.casefold() in skip or line.casefold() == title or line.startswith("http"):
            continue
        if line.endswith(":") and len(line) < 24:
            continue
        return line[:140]
    return ""


def filter_items(items: list, kind: str, search: str) -> list[tuple[int, dict]]:
    needle = (search or "").strip().lower()
    found = []
    for idx, item in enumerate(items):
        if needle:
            hay = " ".join([
                item_title(item),
                store_name(item),
                item.get("description") or "",
                item.get("code") or "",
                item.get("text") or "",
                item.get("card") or "",
                item.get("message") or "",
                item.get("url") or "",
            ]).lower()
            if needle not in hay:
                continue
        found.append((idx, item))
    return found
