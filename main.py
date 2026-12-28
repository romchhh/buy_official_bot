import asyncio
import logging
from pathlib import Path

from aiogram import BaseMiddleware, Dispatcher
from aiogram.dispatcher.event.bases import UNHANDLED
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import CallbackQuery, Message, TelegramObject

from ai_content.config import settings as ai_settings
from utils.catalog import load_catalog
from utils.loader import bot
from utils.media_store import MEDIA_DIR

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("buyofficial")

storage = MemoryStorage()
dp = Dispatcher(storage=storage)


class PrivateChatMiddleware(BaseMiddleware):
    async def __call__(self, handler, event: TelegramObject, data):
        chat = None
        if isinstance(event, Message):
            chat = event.chat
        elif isinstance(event, CallbackQuery) and event.message:
            chat = event.message.chat
        if chat and chat.type != "private" and chat.id != ai_settings.approval_group_id:
            return None
        return await handler(event, data)


def validate_runtime() -> None:
    Path("database").mkdir(exist_ok=True)
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    catalog = load_catalog()
    if not catalog.get("products"):
        raise RuntimeError("Каталог порожній або пошкоджений")


async def main():
    from handlers.client_handlers.client_handlers import router as client_router, on_startup, on_shutdown
    from handlers.admin_handlers.admin_handlers import router as admin_router
    from handlers.admin_handlers.mailing_handlers import router as mailing_router
    from handlers.admin_handlers.links_handlers import router as links_router
    from handlers.admin_handlers.admin_management_handlers import router as admin_management_router
    from handlers.admin_handlers.content_handlers import router as content_router
    from handlers.admin_handlers.inbox_handlers import router as inbox_router
    from handlers.client_handlers.inline_handlers import router as inline_router
    from handlers.admin_handlers.channel_content_handlers import router as channel_content_router
    from handlers.admin_handlers.parser_handlers import router as parser_router
    from ai_content import approval_router, setup_scheduler, shutdown_scheduler

    validate_runtime()
    dp.message.middleware(PrivateChatMiddleware())
    dp.callback_query.middleware(PrivateChatMiddleware())

    @dp.update.outer_middleware()
    async def log_unhandled(handler, event, data):
        result = await handler(event, data)
        if result is UNHANDLED:
            payload = ""
            if event.callback_query:
                payload = event.callback_query.data or ""
            elif event.inline_query:
                payload = event.inline_query.query or ""
            elif event.message:
                if event.message.chat.id == ai_settings.approval_group_id and not (event.message.text or "").startswith("/"):
                    return result
                payload = event.message.text or event.message.content_type
            logger.warning("Необроблене оновлення %s: %s", event.event_type, payload)
        return result
    dp.include_router(approval_router)
    dp.include_router(content_router)
    dp.include_router(inbox_router)
    dp.include_router(inline_router)
    dp.include_router(client_router)
    dp.include_router(admin_router)
    dp.include_router(channel_content_router)
    dp.include_router(parser_router)
    dp.include_router(mailing_router)
    dp.include_router(links_router)
    dp.include_router(admin_management_router)

    async def start_ai_content(*_args, **_kwargs):
        setup_scheduler(bot)
        if not ai_settings.ai_ready():
            logger.warning("AI-контент вимкнено: у .env немає OPENAI_API_KEY")

    async def stop_ai_content(*_args, **_kwargs):
        shutdown_scheduler()

    dp.startup.register(on_startup)
    dp.startup.register(start_ai_content)
    dp.shutdown.register(stop_ai_content)
    dp.shutdown.register(on_shutdown)

    @dp.errors()
    async def on_error(event):
        logger.exception("Помилка обробки оновлення: %s", event.exception)
        return True

    await dp.start_polling(bot, skip_updates=True)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Бот зупинений вручну")
