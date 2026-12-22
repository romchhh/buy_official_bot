import re
from html import escape


def item_title(item: dict) -> str:
    return (item.get("title") or item.get("code") or "Картка").strip()


def item_subtitle(item: dict) -> str:
    colors = (item.get("colors") or "").strip()
    if colors:
        return colors
    description = (item.get("description") or "").strip()
    if description:
        return description.split("\n")[0].strip()
    return ""


def preview_text(item: dict) -> str:
    title = item_title(item)
    subtitle = item_subtitle(item)
    if subtitle and subtitle != title:
        return f"{title}\n{subtitle}"
    return title


def full_text(item: dict, kind: str) -> str:
    if kind in {"shop", "trdpt", "ascpt", "near"}:
        return (item.get("message") or item.get("text") or preview_text(item)).strip()
    if kind in {"prod", "acc", "compat", "search"}:
        card = (item.get("card") or "").strip()
        if card:
            return card
        subtitle = item_subtitle(item)
        title = item_title(item)
        if subtitle and subtitle != title:
            return f"ℹ️ {title}\n{subtitle}"
        return f"ℹ️ {title}"
    text = (item.get("text") or item.get("message") or preview_text(item)).strip()
    url = (item.get("url") or "").strip()
    if kind in {"online", "trdon"} and url and url not in text:
        text = f"{text}\n{url}"
    return text


def item_photo(item: dict) -> str | None:
    from utils.media_store import local_photo_path
    return local_photo_path(item.get("thumb"))


KIND_TAGS = {
    "offer": "Акції",
    "prod": "Продукція",
    "acc": "Аксесуари",
    "search": "Продукція",
    "compat": "Аксесуари",
    "life": "Лайфхак",
    "news": "Новини",
    "faq": "FAQ",
    "online": "Онлайн",
    "trdon": "ТрейдІн",
    "shop": "Магазини",
    "trdpt": "ТрейдІн",
    "ascpt": "Сервіс",
    "near": "Поруч",
}

URL_RE = re.compile(r"https?://[^\s<]+")
LABEL_RE = re.compile(r"^([^:\n]{2,42}):\s*(.*)$")
PRICE_RE = re.compile(r"(Від\s+\d[\d\s]*грн(?:/міс)?\.?)", re.IGNORECASE)


def _linkify(text: str) -> str:
    def replace(match):
        url = match.group(0).rstrip(").,;")
        tail = match.group(0)[len(url):]
        safe = escape(url, quote=True)
        return f'<a href="{safe}">{escape(url, quote=False)}</a>{escape(tail, quote=False)}'

    parts = []
    last = 0
    for match in URL_RE.finditer(text):
        parts.append(escape(text[last:match.start()], quote=False))
        parts.append(replace(match))
        last = match.end()
    parts.append(escape(text[last:], quote=False))
    return "".join(parts)


def _format_line(line: str, *, first: bool = False) -> str:
    raw = line.strip()
    if not raw:
        return ""
    if first:
        return f"<b>{_linkify(raw)}</b>"
    label = LABEL_RE.match(raw)
    if label and "http" not in label.group(1):
        name = _linkify(label.group(1))
        value = _linkify(label.group(2)) if label.group(2) else ""
        return f"<b>{name}:</b> {value}".rstrip()
    linked = _linkify(raw)
    return PRICE_RE.sub(r"<b>\1</b>", linked)


def card_tags(kind: str, key: str | None = None) -> str:
    tags = ["КупуйОфіційне"]
    section = KIND_TAGS.get(kind)
    if section:
        tags.append(section)
    clean = (key or "").strip()
    if clean and clean != "-" and clean.replace("_", "").isalnum():
        tags.append(clean)
    unique = []
    for tag in tags:
        if tag not in unique:
            unique.append(tag)
    return " ".join(f"#{tag}" for tag in unique)


def format_card_html(text: str, kind: str = "", key: str | None = None) -> str:
    lines = (text or "Картка").split("\n")
    formatted = []
    first_done = False
    for line in lines:
        if not line.strip():
            if formatted and formatted[-1] != "":
                formatted.append("")
            continue
        formatted.append(_format_line(line, first=not first_done))
        first_done = True
    body = "\n".join(formatted).strip() or "<b>Картка</b>"
    tags = card_tags(kind, key)
    if tags:
        body = f"{body}\n\n{tags}"
    return body


def card_view(item: dict, kind: str, idx: int, total: int, details: bool = False, key: str | None = None) -> tuple[str, str | None, bool]:
    """Return caption/text, photo url, and whether the full text is longer than the card."""
    photo = item_photo(item)
    full = full_text(item, kind)
    needs_details = len(full) > 980
    if details or not needs_details:
        body = full
    else:
        body = preview_text(item)
    html = format_card_html(body, kind, key)
    if photo and (not details or len(body) <= 980) and len(html) <= 1024:
        return html, photo, needs_details
    if len(html) > 1024 and photo and not details:
        html = format_card_html(preview_text(item), kind, key)
        if len(html) <= 1024:
            return html, photo, True
    return html, None, needs_details
