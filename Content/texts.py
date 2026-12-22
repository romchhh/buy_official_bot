from html import escape

from utils.premium_emojis import arrow_hint


CHANNEL_USERNAME = "Buy_Official_Ukraine"
CHANNEL_URL = "https://t.me/Buy_Official_Ukraine"


def channel_link() -> str:
    return f'<a href="{CHANNEL_URL}">@{CHANNEL_USERNAME}</a>'


def get_welcome_message() -> str:
    return (
        "Вітаємо в чат-боті <b>Купуй Офіційне</b>.\n"
        "Тут зібрані акції, новинки Apple, магазини та сервіс в Україні.\n\n"
        f"Канал із фішками та лайфхаками: {channel_link()}"
    )


def get_press_button_message() -> str:
    return "Натисніть кнопку внизу, і я покажу меню."


def get_hello_reply() -> str:
    return "Раді знайомству. Зараз відкрию меню."


def get_greeting_message() -> str:
    return (
        "<b>Купуй Офіційне</b>\n"
        "Оберіть розділ у меню внизу або кнопкою швидкого вибору.\n"
        f"Канал: {channel_link()}\n"
        "#КупуйОфіційне"
    )


def get_channel_message() -> str:
    return (
        "<b>Канал Купуй Офіційне</b>\n"
        "Фішки, лайфхаки та новини про гаджети.\n"
        f"{channel_link()}"
    )


def get_help_message() -> str:
    return (
        "<b>Як користуватися ботом</b>\n"
        "/start — запустити бота\n"
        "/menu — відкрити меню\n"
        "/help — ця підказка\n\n"
        "Розділи також відкриваються кнопками внизу і меню команд біля поля вводу.\n"
        f"Канал: {channel_link()}"
    )


def get_home_hint() -> str:
    return "<b>Швидкий вибір</b>\nНатисніть розділ, щоб одразу відкрити потрібні картки."


def get_choose_category() -> str:
    return "<b>Оберіть категорію</b>\nВідкриється список карток. Можна також написати пошук."


def get_choose_lifehack() -> str:
    return "<b>Лайфхаки</b>\nОберіть картку зі списку."


def get_choose_news() -> str:
    return "<b>Новини</b>\nОберіть новину зі списку."


def get_choose_faq() -> str:
    return "<b>Часті питання</b>\nОберіть питання зі списку або напишіть своє."


def get_choose_option() -> str:
    return "<b>Оберіть варіант</b>"


def get_buy_prompt() -> str:
    return "<b>Де купити?</b>\nОберіть онлайн-магазин або консультацію в магазині."


def get_service_prompt() -> str:
    return "<b>Сервісні центри</b>\nОберіть місто, найближчий центр або умови гарантії."


def get_feedback_prompt() -> str:
    return "<b>Зворотний зв'язок</b>\nОцініть консультацію або сервісний центр."


def get_tradein_prompt() -> str:
    return "<b>Трейд-ін</b>\nОцініть пристрій, оберіть пункт обміну або знайдіть найближчий."


def get_tradein_city_prompt() -> str:
    return "<b>Трейд-ін</b>\nОберіть місто, щоб побачити пункти обміну."


def get_accessories_prompt() -> str:
    return (
        "<b>Аксесуари</b>\n"
        "Оберіть продукт або напишіть модель, наприклад <code>15 Pro</code>."
    )


def get_stores_city_prompt() -> str:
    return "<b>Де купити?</b>\nОберіть місто, щоб побачити магазини партнерів."


def get_stores_prompt() -> str:
    return "<b>Магазини партнерів</b>\nОберіть магазин зі списку."


def get_asc_city_prompt() -> str:
    return "<b>Сервісні центри</b>\nОберіть місто."


def get_warranty_text() -> str:
    return "<b>Гарантія</b>\nУмови гарантійного обслуговування відкриваються за посиланням нижче."


def get_b2b_text() -> str:
    return (
        "<b>Apple для бізнесу</b>\n\n"
        "Офіційна техніка Apple дає компанії гарантію, підтримку, оновлення та захист даних. "
        "Apple Business Manager допомагає керувати пристроями в команді."
    )


def get_rate_prompt() -> str:
    return "<b>Поставте оцінку</b>\nОберіть кількість зірок."


def get_comment_prompt() -> str:
    return "<b>Коментар</b>\nНапишіть його одним повідомленням або пропустіть цей крок."


def get_feedback_thanks() -> str:
    return "<b>Дякуємо за відгук</b>\nВін допоможе покращити сервіс."


def get_question_confirm(question: str) -> str:
    return f"<b>Надіслати це питання?</b>\n\n{escape(question)}"


def get_question_sent() -> str:
    return "<b>Питання надіслано</b>\nВідповімо найближчим часом."


def get_question_edit() -> str:
    return "Напишіть питання ще раз, будь ласка."


def get_use_buttons() -> str:
    return "Оберіть розділ кнопками меню або швидким вибором."


def get_nearby_stores() -> str:
    return f"<b>Найближчі магазини</b>\nГортайте картки кнопками {arrow_hint()}."


def get_nearby_services() -> str:
    return f"<b>Найближчі сервісні центри</b>\nГортайте картки кнопками {arrow_hint()}."


def get_nearby_tradein() -> str:
    return f"<b>Найближчі пункти обміну</b>\nГортайте картки кнопками {arrow_hint()}."


def get_no_results() -> str:
    return "Нічого не знайдено. Спробуйте інший запит або поверніться в меню."


def get_location_needed() -> str:
    return "<b>Потрібна геолокація</b>\nНадішліть її кнопкою нижче, і я покажу найближчі точки."


WARRANTY_URL = "https://www.apple.com/legal/warranty/products/emea-vad-universal-warranty-ukranian.html"
B2B_URL = "https://solutions.asbis.ua/vendors/apple"
TRADEIN_ESTIMATE_URL = "https://breezy.ua/ua/trade-in"


mailing_text = (
    "<b>Розсилка</b>\n\n"
    "Створіть пост і надішліть його всім користувачам бота.\n"
    "Можна додати текст, фото, відео або документ, URL-кнопки і звук сповіщення.\n\n"
    "1. Надішліть вміст поста.\n"
    "2. За потреби змініть текст, медіа або кнопки.\n"
    "3. Перевірте чернетку і підтвердіть відправку."
)
