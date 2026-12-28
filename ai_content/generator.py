"""
Генерація тексту постів через OpenAI.

- generate_rubric_post: пост рубрики за контент-планом.
- generate_news_post: український переказ новини Apple Newsroom.
  Текст не копіюється дослівно: канал переказує суть своїми словами
  і завжди лишає посилання на оригінал.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Optional

from openai import OpenAI

from .config import settings, partners_link
from .rubrics import Rubric, RUBRICS
from .storage import storage
from .style_examples import FEW_SHOT_EXAMPLES, STYLE_RULES_UA
from .sources.newsroom import NewsroomArticle

logger = logging.getLogger(__name__)

_client: Optional[OpenAI] = None


def client() -> OpenAI:
    global _client
    if _client is None:
        if not settings.ai_ready():
            raise RuntimeError("OPENAI_API_KEY не заданий — додайте його в .env")
        _client = OpenAI(api_key=settings.openai_api_key)
    return _client


@dataclass
class GeneratedPost:
    rubric_key: str
    hashtag: str
    text: str
    image_brief: str
    needs_real_photo: bool
    topic: str
    card_title: str = ""
    source_url: Optional[str] = None


@dataclass
class NewsGenerationResult:
    post: Optional[GeneratedPost]
    skip_reason: Optional[str] = None


SYSTEM_PROMPT_TEMPLATE = """\
Ти — редактор Telegram-каналу "Купуй Офіційне" (@{channel_username}) про техніку
Apple в Україні. Канал — не інструкція для покупця, а медіа про те, як отримати
максимум від екосистеми Apple; про офіційну покупку нагадуємо ненав'язливо.

{style_rules}

Приклади постів у правильному стилі й довжині (орієнтуйся на тон і структуру,
але НІКОЛИ не копіюй їх дослівно і не повторюй ці ж теми):
{examples}

Завжди повертай ВИКЛЮЧНО JSON такого вигляду, без жодного тексту поза JSON:
{{
  "title": "заголовок картки, до 6 слів",
  "post_text": "повний завершений текст поста українською, 800-1000 символів. Перший рядок — короткий гачок до 70 символів з одним емодзі, далі порожній рядок і основний текст, в кінці хештег рубрики окремим рядком. У тексті ще 1-2 емодзі як маркери. Останнє речення допиши повністю, без обрізання і без трикрапки замість кінця. Сирі URL у тексті не показуй: якщо треба дати посилання на партнерів, напиши слова на кшталт «тут» або «список партнерів» і одразу після них плейсхолдер {{partners_link}}",
  "image_brief": "1-2 речення англійською: реалістична сцена для фото поста, техніка в житті (руки, стіл, дім, дорога), без тексту і без логотипів у кадрі",
  "topic": "коротка назва теми, 3-6 слів, для внутрішнього логу",
  "relevant": true,
  "skip_reason": ""
}}

Якщо в тексті поста потрібне посилання на партнерів/бота — встав плейсхолдер
{{partners_link}} (без змін, його підставить система).
Ніколи не вигадуй характеристики пристроїв, дати, ціни чи акції партнерів.
Якщо не впевнений у фактичній деталі — сформулюй обережніше або прибери її.
"""


def _format_examples() -> str:
    chunks = []
    for ex in FEW_SHOT_EXAMPLES:
        chunks.append(f"--- приклад ({ex['hashtag']}) ---\n{ex['text']}")
    return "\n\n".join(chunks)


def _system_prompt() -> str:
    return SYSTEM_PROMPT_TEMPLATE.format(
        channel_username=settings.channel_username,
        style_rules=STYLE_RULES_UA,
        examples=_format_examples(),
    )


def _call_openai(system_prompt: str, user_prompt: str) -> dict:
    response = client().chat.completions.create(
        model=settings.text_model,
        temperature=0.7,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    )
    raw = response.choices[0].message.content or ""
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        logger.error("GPT повернув не-JSON: %s", raw)
        raise


def _finalize_text(rubric: Rubric, post_text: str, title: str = "") -> str:
    text = (post_text or "").replace("{partners_link}", partners_link(rubric.hashtag)).strip()
    from .formatting import ensure_emoji, ensure_hook
    text = ensure_hook(text, title, rubric.key)
    if rubric.hashtag not in text:
        text = f"{text}\n\n{rubric.hashtag}"
    return ensure_emoji(text.strip(), rubric.key)


def _caption_ready(text: str, rubric_key: str) -> bool:
    from .formatting import caption_fits, format_post_html
    from .polls import extract_poll
    caption_text = extract_poll(text).caption_text
    return caption_fits(format_post_html(caption_text, rubric_key))


def _ensure_news_ending(text: str, source_url: str, hashtag: str) -> str:
    lines = [line for line in (text or "").splitlines() if line.strip() != hashtag]
    cleaned: list[str] = []
    for line in lines:
        if line.strip().lower().startswith("джерело:"):
            continue
        cleaned.append(line)
    body = "\n".join(cleaned).strip()
    return f"{body}\n\nДжерело: Apple Newsroom — {source_url}\n\n{hashtag}"


def _catalog_offers_brief() -> str:
    try:
        from utils.catalog import load_catalog
    except Exception:
        return ""
    catalog = load_catalog()
    offers = catalog.get("offers") or {}
    lines = []
    for category, items in offers.items():
        for item in items[:3]:
            title = (item.get("title") or "").strip()
            if title:
                lines.append(f"- {category}: {title}")
        if len(lines) >= 10:
            break
    return "\n".join(lines)


def generate_rubric_post(rubric_key: str, topic_hint: Optional[str] = None) -> GeneratedPost:
    rubric = RUBRICS[rubric_key]
    recent_topics = storage.recent_topics(rubric_key, limit=15)

    user_prompt = (
        f"Рубрика: {rubric.hashtag} ({rubric.title_ua}).\n"
        f"Що рубрика дає читачу: {rubric.audience_value}.\n"
        f"Рекомендований формат картинки: {rubric.best_format}.\n"
        f"Тримай текст у межах {settings.post_min_chars}-{settings.post_max_chars} символів "
        "і не довше 1024 символів, щоб пост вмістився в підпис до фото. "
        "Текст має бути завершеним: не обрізай речення і не став трикрапку замість кінця.\n"
    )
    if topic_hint:
        user_prompt += f"Тема цього поста: {topic_hint}\n"
    else:
        user_prompt += "Тему придумай сам, в рамках того, що дає рубрика читачу.\n"
    if rubric.key == "promo":
        offers = _catalog_offers_brief()
        user_prompt += (
            "Це дайджест акцій. Не вигадуй знижки, дати чи умови партнерів. "
            "Якщо точних умов немає, зроби пост про те, де дивитися актуальні "
            "пропозиції в боті, і використай лише ці назви з каталогу бота:\n"
            f"{offers or 'каталог акцій зараз порожній'}\n"
        )
    if rubric.key == "interactive":
        user_prompt += (
            "Це інтерактив. Дай коротке питання і рівно 4 варіанти відповіді, "
            "кожен з нового рядка у форматі «1️⃣ текст», «2️⃣ текст», «3️⃣ текст», «4️⃣ текст». "
            "Перед варіантами постав рядок «Варіанти для вибору:». "
            "Після варіантів попроси пояснити вибір у коментарях. "
            "Не пиши порад про ручне створення опитування: бот сам надішле опитування в канал.\n"
        )
    if recent_topics:
        user_prompt += (
            "Теми, які вже публікували в цій рубриці нещодавно — НЕ повторюй їх і "
            "не бери близькі варіації: " + "; ".join(recent_topics) + "\n"
        )

    data = _call_openai(_system_prompt(), user_prompt)
    title = (data.get("title") or "").strip()
    text = _finalize_text(rubric, data.get("post_text", ""), title)
    if len(text) < settings.post_min_chars or not _caption_ready(text, rubric_key):
        data = _call_openai(
            _system_prompt(),
            user_prompt
            + f"\nПопередній текст не підійшов: він має бути повним, без обрізання, "
            f"у межах {settings.post_min_chars}-{settings.post_max_chars} символів, "
            "з коротким гачком у першому рядку і повністю дописаним останнім реченням.",
        )
        title = (data.get("title") or title).strip()
        text = _finalize_text(rubric, data.get("post_text", ""), title)
    if not _caption_ready(text, rubric_key):
        raise RuntimeError("Текст поста не вміщується в підпис до фото без обрізання")
    return GeneratedPost(
        rubric_key=rubric_key,
        hashtag=rubric.hashtag,
        text=text,
        image_brief=data.get("image_brief", ""),
        needs_real_photo=rubric.needs_real_photo,
        topic=data.get("topic", topic_hint or rubric.title_ua),
        card_title=title,
    )


def generate_news_post(article: NewsroomArticle) -> NewsGenerationResult:
    rubric = RUBRICS["news"]
    user_prompt = (
        f"Рубрика: {rubric.hashtag} ({rubric.title_ua}).\n"
        "Це синхронізація з офіційним Apple Newsroom. Перекажи суть новини "
        "ВЛАСНИМИ словами українською. Не перекладай дослівно і не копіюй "
        "речення з оригіналу. Поясни, що це означає для користувача в Україні "
        "або чому це цікаво українському читачу. Перед хештегом додай рядок "
        "'Джерело: Apple Newsroom' і одразу після цих слів посилання на оригінал. "
        "Не додавай посилання на бота партнерів. Хештег #новини лиши останнім рядком. "
        "Текст має бути завершеним, без обрізання.\n"
        "Якщо новина не має практичного чи читацького сенсу для аудиторії в Україні "
        "(наприклад, локальна подія лише для іншої країни без впливу на користувачів), "
        "постав relevant=false і коротко поясни skip_reason. Тоді post_text можна лишити порожнім.\n\n"
        f"Заголовок статті Apple Newsroom: {article.title}\n"
        f"Категорія: {article.category or 'невідома'}\n"
        f"Короткий опис: {article.summary}\n"
    )
    if article.body_excerpt:
        user_prompt += f"Витяг з тексту статті (для фактчеку, не копіювати): {article.body_excerpt}\n"
    user_prompt += f"Посилання на оригінал: {article.url}\n"
    if article.image_url:
        user_prompt += "Офіційне фото статті є, його використає система. У image_brief опиши це фото.\n"

    data = _call_openai(_system_prompt(), user_prompt)
    relevant = data.get("relevant", True)
    if relevant is False or str(relevant).lower() == "false":
        return NewsGenerationResult(post=None, skip_reason=data.get("skip_reason") or "нерелевантно для України")

    title = (data.get("title") or article.title)[:60]
    text = _finalize_text(rubric, data.get("post_text", ""), title)
    if not text or text == rubric.hashtag:
        return NewsGenerationResult(post=None, skip_reason="порожній текст новини")
    text = _ensure_news_ending(text, article.url, rubric.hashtag)
    text = _finalize_text(rubric, text, title)
    if not _caption_ready(text, "news"):
        data = _call_openai(
            _system_prompt(),
            user_prompt
            + "\nПопередній текст не вмістився в підпис до фото. Напиши коротший завершений пост, "
            "без обрізання речень, без посилання на бота, і залиш рядок 'Джерело: Apple Newsroom' з посиланням.",
        )
        title = (data.get("title") or title)[:60]
        text = _finalize_text(rubric, data.get("post_text", ""), title)
        text = _ensure_news_ending(text, article.url, rubric.hashtag)
        text = _finalize_text(rubric, text, title)
    if not _caption_ready(text, "news"):
        raise RuntimeError("Текст новини не вміщується в підпис до фото без обрізання")

    return NewsGenerationResult(
        post=GeneratedPost(
            rubric_key="news",
            hashtag=rubric.hashtag,
            text=text,
            image_brief=data.get("image_brief", ""),
            needs_real_photo=False,
            topic=data.get("topic", article.title),
            card_title=title,
            source_url=article.url,
        )
    )
