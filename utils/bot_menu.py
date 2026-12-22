from aiogram.types import BotCommand, MenuButtonCommands

from utils.loader import bot


BOT_COMMANDS = [
    BotCommand(command="start", description="Головне меню"),
    BotCommand(command="menu", description="Відкрити меню"),
    BotCommand(command="help", description="Допомога"),
]


async def configure_bot_menu() -> None:
    await bot.set_my_commands(BOT_COMMANDS)
    await bot.set_chat_menu_button(menu_button=MenuButtonCommands())
