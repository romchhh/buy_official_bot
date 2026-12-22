from aiogram.fsm.state import State, StatesGroup


class ClientFlow(StatesGroup):
    faq_question = State()
    faq_confirm = State()
    feedback_comment = State()
    accessory_search = State()
    waiting_location = State()
