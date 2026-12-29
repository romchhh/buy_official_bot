"""
Оформлення поста: жирний заголовок, емодзі-маркер, сховані посилання і кнопки.
Фото і текст завжди йдуть одним повідомленням, тому підпис має вміститися повністю.
"""

from __future__ import annotations

import re
from html import escape, unescape

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from .config import partners_link
from .storage import PendingPost

CAPTION_LIMIT = 1024
HOOK_LIMIT = 80
URL_RE = re.compile(r"https?://[^\s<>\"']+")
EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001FAFF"
    "\U00002700-\U000027BF"
    "\U00002600-\U000026FF"
    "]+"
)
HASHTAG_RE = re.compile(r"^#[^\s#]+$")
HTML_TAG_RE = re.compile(r"<[^>]+>")
HTML_MARKUP_RE = re.compile(
    r"</?(?:a|b|i|u|s|code|pre|blockquote|tg-spoiler|tg-emoji)\b",
    re.IGNORECASE,
)

RUBRIC_EMOJI = {
    "ecosystem": "🔗",
    "lifehack": "💡",
    "accessories": "🎧",
    "news": "📰",
    "official": "✅",
    "facts": "💜",
    "shot_on_iphone": "📸",
    "second_life": "♻️",
    "reader_questions": "💬",
    "promo": "🏷",
    "interactive": "🎯",
}

BUTTON_RUBRICS = {"official", "promo", "second_life"}


def _clean_url(raw: str) -> tuple[str, str]:
    url = raw.rstrip(").,;:!?»\"'")
    return url, raw[len(url):]


def _anchor(url: str, label: str) -> str:
    return f'<a href="{escape(url, quote=True)}">{escape(label)}</a>'


def _preferred_labels(url: str) -> list[str]:
    lower = url.lower()
    if "apple.com/newsroom" in lower or "/newsroom/" in lower:
        return ["Apple Newsroom", "Newsroom"]
    if "t.me/" in lower and "partners" in lower:
        return ["список партнерів", "списку партнерів", "партнерів", "тут", "сюди"]
    if "t.me/" in lower:
        return ["бот", "боті", "тут", "сюди"]
    if "checkcoverage.apple.com" in lower:
        return ["сайті Apple", "сайт Apple", "checkcoverage.apple.com"]
    if "support.apple.com" in lower:
        return ["підтримці Apple", "підтримки Apple", "сторінці підтримки"]
    return ["посиланні", "посилання", "тут"]


def _has_html_markup(text: str) -> bool:
    return bool(HTML_MARKUP_RE.search(text or ""))


def hide_links_html(text: str) -> str:
    """Ховає URL у слова поруч: читач бачить клікабельний текст, а не сире посилання."""
    if not text:
        return ""
    if _has_html_markup(text):
        return _hide_links_preserving_html(text)
    return _hide_plain_links_html(text)


def _hide_links_preserving_html(text: str) -> str:
    parts: list[str] = []
    in_anchor = False
    for chunk in re.split(r"(<[^>]+>)", text):
        if not chunk:
            continue
        if HTML_TAG_RE.fullmatch(chunk):
            parts.append(chunk)
            if re.match(r"<a\s", chunk, re.IGNORECASE):
                in_anchor = True
            elif re.match(r"</a>", chunk, re.IGNORECASE):
                in_anchor = False
            continue
        parts.append(escape(chunk) if in_anchor else _hide_plain_links_html(chunk))
    return "".join(parts)


def _hide_plain_links_html(text: str) -> str:
    if not text:
        return ""

    parts: list[str] = []
    pos = 0
    for match in URL_RE.finditer(text):
        url, punct = _clean_url(match.group(0))
        before = text[pos:match.start()]
        labels = _preferred_labels(url)
        linked = False

        source_match = re.search(r"Джерело:\s*([^\n]+?)\s*$", before)
        if source_match and source_match.group(1).strip():
            label = source_match.group(1).strip()
            abs_idx = source_match.start(1)
            parts.append(escape(before[:abs_idx]))
            parts.append(_anchor(url, before[abs_idx:abs_idx + len(label)]))
            parts.append(escape(punct))
            pos = match.end()
            continue

        window_start = max(0, len(before) - 56)
        window = before[window_start:]
        for label in labels:
            found = window.lower().rfind(label.lower())
            if found == -1:
                continue
            abs_idx = window_start + found
            between = before[abs_idx + len(label):]
            if between.strip(" \t\n\r:—–-"):
                continue
            parts.append(escape(before[:abs_idx]))
            parts.append(_anchor(url, before[abs_idx:abs_idx + len(label)]))
            linked = True
            break

        if not linked:
            label = labels[0]
            parts.append(escape(before))
            if before and not before[-1].isspace():
                parts.append(" ")
            parts.append(_anchor(url, label))

        parts.append(escape(punct))
        pos = match.end()

    parts.append(escape(text[pos:]))
    return "".join(parts)


def ensure_emoji(text: str, rubric_key: str) -> str:
    cleaned = (text or "").strip()
    if not cleaned:
        return cleaned
    first, *rest = cleaned.splitlines()
    if EMOJI_RE.search(first):
        return cleaned
    marker = RUBRIC_EMOJI.get(rubric_key, "✨")
    headed = f"{marker} {first}".strip()
    return "\n".join([headed, *rest])


def ensure_hook(text: str, title: str, rubric_key: str) -> str:
    cleaned = (text or "").strip()
    if not cleaned:
        return cleaned
    first = cleaned.splitlines()[0].strip()
    if first and len(first) <= HOOK_LIMIT:
        return cleaned
    hook = (title or "").strip()
    if not hook:
        hook = first[:HOOK_LIMIT].rsplit(" ", 1)[0].rstrip(".,;:")
    hook = ensure_emoji(hook, rubric_key)
    if first.startswith(hook):
        return cleaned
    return f"{hook}\n\n{cleaned}"


def visible_caption(html: str) -> str:
    return unescape(re.sub(r"<[^>]+>", "", html or ""))


def caption_fits(html: str) -> bool:
    # Telegram рахує ліміт підпису після розбору HTML, тож довгі href не обрізають текст.
    return len(visible_caption(html)) <= CAPTION_LIMIT


def format_post_html(text: str, rubric_key: str) -> str:
    prepared = ensure_emoji(text, rubric_key)
    lines = prepared.splitlines()
    if not lines:
        return ""

    first = lines[0]
    body_lines = lines[1:]
    hashtag = ""
    while body_lines and not body_lines[-1].strip():
        body_lines.pop()
    if body_lines and HASHTAG_RE.match(visible_caption(body_lines[-1]).strip()):
        hashtag = visible_caption(body_lines[-1]).strip()
        body_lines = body_lines[:-1]
        while body_lines and not body_lines[-1].strip():
            body_lines.pop()

    first_html = hide_links_html(first)
    already_bold = first_html.startswith("<b>") and first_html.endswith("</b>")
    html = (
        first_html
        if already_bold or len(visible_caption(first)) > HOOK_LIMIT
        else f"<b>{first_html}</b>"
    )
    rest = "\n".join(body_lines)
    if rest:
        html += f"\n{hide_links_html(rest)}"
    if hashtag:
        html += f"\n\n<i>{escape(hashtag)}</i>"
    return html


def post_keyboard(post: PendingPost) -> InlineKeyboardMarkup | None:
    buttons: list[InlineKeyboardButton] = []
    if post.source_url:
        buttons.append(InlineKeyboardButton(text="📰 Джерело", url=post.source_url))
    elif post.rubric_key in BUTTON_RUBRICS:
        buttons.append(InlineKeyboardButton(text="🤖 Де купити", url=partners_link(post.hashtag)))
    if not buttons:
        return None
    return InlineKeyboardMarkup(inline_keyboard=[buttons])
