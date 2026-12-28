from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, InaccessibleMessage, Message


def accessible_message(callback: CallbackQuery):
    message = callback.message
    if message is None or isinstance(message, InaccessibleMessage):
        return None
    return message


async def answer_admin(callback: CallbackQuery, text: str, reply_markup=None, parse_mode: str | None = "HTML"):
    message = accessible_message(callback)
    if message is not None:
        return await message.answer(text, reply_markup=reply_markup, parse_mode=parse_mode)
    return await callback.bot.send_message(
        callback.from_user.id,
        text,
        reply_markup=reply_markup,
        parse_mode=parse_mode,
    )


async def safe_edit(target: Message | CallbackQuery, text: str, reply_markup=None, parse_mode: str | None = "HTML") -> None:
    if isinstance(target, CallbackQuery):
        message = accessible_message(target)
        if message is None:
            if target.inline_message_id:
                try:
                    await target.bot.edit_message_text(
                        text,
                        inline_message_id=target.inline_message_id,
                        reply_markup=reply_markup,
                        parse_mode=parse_mode,
                    )
                    return
                except TelegramBadRequest as exc:
                    if "message is not modified" in str(exc).lower():
                        return
            await target.bot.send_message(
                target.from_user.id,
                text,
                reply_markup=reply_markup,
                parse_mode=parse_mode,
            )
            return
        try:
            if message.photo or message.video or message.document:
                await message.answer(text, reply_markup=reply_markup, parse_mode=parse_mode)
                return
            await message.edit_text(text, reply_markup=reply_markup, parse_mode=parse_mode)
            return
        except TelegramBadRequest as exc:
            if "message is not modified" in str(exc).lower():
                return
        await message.answer(text, reply_markup=reply_markup, parse_mode=parse_mode)
        return
    await target.answer(text, reply_markup=reply_markup, parse_mode=parse_mode)
