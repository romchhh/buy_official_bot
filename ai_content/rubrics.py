"""
11 рубрик каналу "Купуй Офіційне" — дані взято з контент-плану перезапуску.

Це "джерело істини" для генератора: хештег, колір картки, яка частка
постів припадає на рубрику, який формат їй личить, та стислий бриф,
що саме рубрика дає читачу (використовується у промпті для GPT).
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Rubric:
    key: str                # внутрішній ключ, напр. "ecosystem"
    hashtag: str             # "#екосистема"
    title_ua: str            # людська назва рубрики
    share_percent: int       # приблизна частка в контент-плані
    audience_value: str      # що отримує читач (бриф для GPT)
    best_format: str         # рекомендований формат картинки/альбому
    color_hex: str           # акцентний колір картки
    needs_real_photo: bool   # чи потрібне живе фото (а не текстова картка)
    cadence_hint: str        # коли зазвичай виходить (для довідки)


RUBRICS: dict[str, Rubric] = {
    r.key: r
    for r in [
        Rubric(
            key="ecosystem",
            hashtag="#екосистема",
            title_ua="Екосистема",
            share_percent=20,
            audience_value=(
                "сценарії, де кілька пристроїв Apple працюють разом "
                "(iPhone + Mac, Watch + Mac, AirPods, AirDrop тощо)"
            ),
            best_format="фото + 2-3 скріни з позначками кроків",
            color_hex="#0A84FF",
            needs_real_photo=True,
            cadence_hint="пн і чт зранку",
        ),
        Rubric(
            key="lifehack",
            hashtag="#лайфхак",
            title_ua="Лайфхаки",
            share_percent=15,
            audience_value="одна корисна функція пристрою за пост, крок за кроком",
            best_format="2-4 скріни з позначками (стрілка/кружечок/номер кроку)",
            color_hex="#FF9F0A",
            needs_real_photo=False,
            cadence_hint="вт і пт",
        ),
        Rubric(
            key="accessories",
            hashtag="#аксесуари",
            title_ua="Аксесуари",
            share_percent=12,
            audience_value="як аксесуар робить використання техніки зручнішим",
            best_format="фото в реальному житті, карусель",
            color_hex="#30D158",
            needs_real_photo=True,
            cadence_hint="ср і сб",
        ),
        Rubric(
            key="news",
            hashtag="#новини",
            title_ua="Новини",
            share_percent=10,
            audience_value=(
                "що сталося в світі Apple і що це означає для користувача в Україні"
            ),
            best_format="текст + 1 картинка (офіційне фото з Newsroom, якщо є)",
            color_hex="#FF375F",
            needs_real_photo=False,
            cadence_hint="позапланово, коли щось стається",
        ),
        Rubric(
            key="official",
            hashtag="#офіційно",
            title_ua="Офіційно",
            share_percent=8,
            audience_value="перевірка пристрою, гарантія, сервіс, офіційні партнери",
            best_format="чекліст-картка",
            color_hex="#1C1C1E",
            needs_real_photo=False,
            cadence_hint="ср (через тиждень з #другежиття)",
        ),
        Rubric(
            key="facts",
            hashtag="#факт",
            title_ua="Факти",
            share_percent=8,
            audience_value="історія та цікавинки Apple",
            best_format="текст + архівне або власне фото",
            color_hex="#7B2CBF",
            needs_real_photo=False,
            cadence_hint="вт увечері",
        ),
        Rubric(
            key="shot_on_iphone",
            hashtag="#знятонаiphone",
            title_ua="Знято на iPhone",
            share_percent=7,
            audience_value="красиві фото читачів і те, як їх повторити",
            best_format="фото на весь екран + налаштування зйомки",
            color_hex="#FFFFFF",
            needs_real_photo=True,
            cadence_hint="щонеділі",
        ),
        Rubric(
            key="second_life",
            hashtag="#другежиття",
            title_ua="Друге життя техніки",
            share_percent=5,
            audience_value=(
                "як підготувати пристрій до продажу/обміну, продовжити життя, трейд-ін"
            ),
            best_format="чекліст, факт, картка",
            color_hex="#00C7BE",
            needs_real_photo=False,
            cadence_hint="двічі на місяць",
        ),
        Rubric(
            key="reader_questions",
            hashtag="#питання",
            title_ua="Питання читачів",
            share_percent=5,
            audience_value="відповіді на реальні питання з коментарів",
            best_format="картка з питанням + розгорнута відповідь",
            color_hex="#5E5CE6",
            needs_real_photo=False,
            cadence_hint="щоп'ятниці",
        ),
        Rubric(
            key="promo",
            hashtag="#промо",
            title_ua="Промо партнерів",
            share_percent=5,
            audience_value="діючі акції в мережі офіційних партнерів, без виділення одного",
            best_format="дайджест тижня, одна картка",
            color_hex="#C9A46A",
            needs_real_photo=False,
            cadence_hint="щочетверга",
        ),
        Rubric(
            key="interactive",
            hashtag="#інтерактив",
            title_ua="Інтерактив",
            share_percent=5,
            audience_value="опитування, вікторини",
            best_format="нативне опитування/квіз Telegram",
            color_hex="#FFD60A",
            needs_real_photo=False,
            cadence_hint="пн і чт/нд",
        ),
    ]
}


# Тижневий ритм публікацій (ранок / вечір), з розділу "Тижневий ритм" плану.
# day: 0=понеділок ... 6=неділя (як у datetime.weekday())
WEEKLY_SCHEDULE: list[tuple[int, str, str]] = [
    # (weekday, "HH:MM", rubric_key)
    (0, "10:00", "ecosystem"),
    (0, "19:00", "interactive"),
    (1, "10:00", "lifehack"),
    (1, "19:00", "facts"),
    (2, "10:00", "accessories"),
    (2, "19:00", "official"),       # чергується з second_life через тиждень, див. nuance нижче
    (3, "10:00", "ecosystem"),
    (3, "19:00", "promo"),
    (4, "10:00", "lifehack"),
    (4, "19:00", "reader_questions"),
    (5, "12:00", "accessories"),
    (6, "12:00", "shot_on_iphone"),
]

# Рубрики, що виходять за розкладом, а не щотижня
ALTERNATING_WEDNESDAY_EVENING = ["official", "second_life"]  # чергуються по тижнях


def rubric_for_slot(weekday: int, time_str: str, iso_week: int) -> Rubric | None:
    """
    Повертає рубрику для конкретного дня/часу тижневого ритму.
    Для середи-вечора (official/second_life) чергує по парності номера тижня.
    """
    for wd, t, key in WEEKLY_SCHEDULE:
        if wd == weekday and t == time_str:
            if key == "official":
                key = (
                    "official"
                    if iso_week % 2 == 0
                    else "second_life"
                )
            return RUBRICS.get(key)
    return None
