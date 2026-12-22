from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, InaccessibleMessage, Message


async def safe_edit(target: Message | CallbackQuery, text: str, reply_markup=None, parse_mode: str | None = "HTML") -> None:
    message = target.message if isinstance(target, CallbackQuery) else target
    if message is None or isinstance(message, InaccessibleMessage):
        chat_id = target.from_user.id if isinstance(target, CallbackQuery) else target.chat.id
        bot = target.bot if isinstance(target, CallbackQuery) else target.bot
        await bot.send_message(chat_id, text, reply_markup=reply_markup, parse_mode=parse_mode)
        return
    if isinstance(target, CallbackQuery):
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
