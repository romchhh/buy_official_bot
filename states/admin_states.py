from aiogram.fsm.state import State, StatesGroup


class Mailing(StatesGroup):
    content = State()
    media = State()
    description = State()
    url_buttons = State()


class LinkStates(StatesGroup):
    waiting_for_name = State()
    waiting_for_edit_name = State()


class AdminManagement(StatesGroup):
    waiting_for_admin_username = State()
    waiting_for_admin_id = State()
    waiting_for_admin_removal = State()


class ContentEdit(StatesGroup):
    waiting_value = State()
    waiting_photo = State()
    waiting_new = State()
    waiting_city = State()
    waiting_category = State()
    waiting_search = State()


class InboxReply(StatesGroup):
    waiting_question = State()
    waiting_feedback = State()


class ChannelPost(StatesGroup):
    waiting_content = State()
    waiting_text = State()
    confirm = State()
