"""Преміум-стрілки як в AdFocusBot."""

from aiogram.types import InlineKeyboardButton, KeyboardButton

EMOJI_NAV_BACK = "5303395187257525049"
EMOJI_NAV_FORWARD = "5303045662818976637"
PREV_FALLBACK = "⬅️"
NEXT_FALLBACK = "➡️"


def tg_emoji(emoji_id: str, fallback: str) -> str:
    return f'<tg-emoji emoji-id="{emoji_id}">{fallback}</tg-emoji>'


def arrow_hint() -> str:
    return f"{tg_emoji(EMOJI_NAV_BACK, PREV_FALLBACK)} і {tg_emoji(EMOJI_NAV_FORWARD, NEXT_FALLBACK)}"


def prev_button(callback_data: str, text: str = " ") -> InlineKeyboardButton:
    return InlineKeyboardButton(
        text=text,
        callback_data=callback_data,
        icon_custom_emoji_id=EMOJI_NAV_BACK,
    )


def next_button(callback_data: str, text: str = " ") -> InlineKeyboardButton:
    return InlineKeyboardButton(
        text=text,
        callback_data=callback_data,
        icon_custom_emoji_id=EMOJI_NAV_FORWARD,
    )


def back_button(callback_data: str, text: str = "Назад") -> InlineKeyboardButton:
    return InlineKeyboardButton(
        text=text,
        callback_data=callback_data,
        icon_custom_emoji_id=EMOJI_NAV_BACK,
    )


def back_reply_button(text: str = "Назад") -> KeyboardButton:
    return KeyboardButton(
        text=text,
        icon_custom_emoji_id=EMOJI_NAV_BACK,
    )
