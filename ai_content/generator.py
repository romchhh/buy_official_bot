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
import re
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


def _call_openai(system_prompt: str, user_prompt: str, temperature: float = 0.7) -> dict:
    response = client().chat.completions.create(
        model=settings.text_model,
        temperature=temperature,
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


def _ensure_news_ending(text: str, source_url: str, hashtag: str, source_name: str = "Apple Newsroom") -> str:
    lines = [line for line in (text or "").splitlines() if line.strip() != hashtag]
    cleaned: list[str] = []
    for line in lines:
        if line.strip().lower().startswith("джерело:"):
            continue
        cleaned.append(line)
    body = "\n".join(cleaned).strip()
    source_line = f"Джерело: {source_name}"
    if source_url:
        source_line = f"{source_line} {source_url}"
    return f"{body}\n\n{source_line}\n\n{hashtag}"


NEWS_STYLE = """\
Новина для каналу пишеться коротко і предметно, як готовий редакторський пост, а не як довгий переказ.
Орієнтир за довжиною: 450-850 символів. Не розтягуй текст до 800 символів штучно.
Структура:
1. Перший рядок — короткий гачок з одним емодзі.
2. Що сталося, простими реченнями.
3. Якщо є практична деталь — як це відкрити, які моделі потрібні, де і коли це доступно.
4. Одне живе завершальне речення без заклику купити.
5. Рядок джерела і хештег #новини.
Якщо в матеріалі є ціна, дата, кількість варіантів або країна продажу — залиш ці деталі в пості.
Не додавай абзац «для користувачів в Україні», якщо новина й так зрозуміла.
Не вигадуй ціни, дати, моделі, країни продажу чи функції, яких немає в матеріалі.
Якщо річ продається лише в іншій країні, прямо напиши це.
Сирий URL у видимому тексті не показуй: після назви джерела система сама сховає посилання.
Приклад тону:
🎤 Apple Music запускає Selfie Sing
Тепер під улюблені пісні можна співати на камеру. Відкрийте текст пісні в Apple Music і натисніть кнопку Selfie Sing. Увімкнеться фронтальна камера, а на екрані з'явиться текст. Можна приглушити голос виконавця, додати ефекти й одразу поділитися кліпом.
Що потрібно: iPhone 16 Pro, 16 Pro Max, iPhone Air або новіший, iOS 27.3 і підписка Apple Music.
Джерело: Apple Newsroom
#новини
"""

NEWS_SYSTEM_PROMPT = """\
Ти — редактор Telegram-каналу "Купуй Офіційне" про техніку Apple.
Пиши новини українською, на "ви", дружньо і без канцеляриту.
Для новин не застосовуй правило рубрик про 800–1000 символів і не розтягуй текст.

{news_style}

Не копіюй джерело дослівно. Не вигадуй факти. Якщо деталі немає в матеріалі — не додавай її.
Завжди повертай ВИКЛЮЧНО JSON такого вигляду, без жодного тексту поза JSON:
{{
  "title": "заголовок картки, до 6 слів",
  "post_text": "повний завершений пост українською за структурою новини",
  "image_brief": "1-2 речення англійською: реалістична сцена без тексту і без логотипів у кадрі",
  "topic": "коротка назва теми, 3-6 слів",
  "relevant": true,
  "skip_reason": ""
}}
"""

_NUMBER_RE = re.compile(r"\d[\d\s.,]*")


def _news_system_prompt() -> str:
    return NEWS_SYSTEM_PROMPT.format(news_style=NEWS_STYLE)


def _digit_tokens(text: str) -> set[str]:
    tokens: set[str] = set()
    for match in _NUMBER_RE.finditer(text or ""):
        digits = re.sub(r"\D", "", match.group(0))
        if len(digits) >= 2:
            tokens.add(digits.lstrip("0") or "0")
    return tokens


def _missing_news_facts(source: str, post_text: str) -> list[str]:
    missing = sorted(_digit_tokens(source) - _digit_tokens(post_text))
    return missing[:8]


def _news_needs_retry(source: str, post_text: str) -> bool:
    body = "\n".join(
        line for line in (post_text or "").splitlines()
        if not line.strip().lower().startswith("джерело:") and line.strip() != "#новини"
    )
    if len(body) < 280:
        return True
    return bool(_missing_news_facts(source, post_text))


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


def _news_result_from_data(
    data: dict,
    *,
    fallback_title: str,
    source_url: str,
    source_name: str,
) -> NewsGenerationResult:
    rubric = RUBRICS["news"]
    relevant = data.get("relevant", True)
    if relevant is False or str(relevant).lower() == "false":
        return NewsGenerationResult(post=None, skip_reason=data.get("skip_reason") or "нерелевантно для каналу")

    title = (data.get("title") or fallback_title)[:60]
    text = _finalize_text(rubric, data.get("post_text", ""), title)
    if not text or text == rubric.hashtag:
        return NewsGenerationResult(post=None, skip_reason="порожній текст новини")
    text = _ensure_news_ending(text, source_url, rubric.hashtag, source_name)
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
            topic=data.get("topic", fallback_title),
            card_title=title,
            source_url=source_url or None,
        )
    )


def _generate_news_result(
    user_prompt: str,
    *,
    fallback_title: str,
    source_url: str,
    source_name: str,
    fact_source: str,
) -> NewsGenerationResult:
    data = _call_openai(_news_system_prompt(), user_prompt, temperature=0.4)
    try:
        result = _news_result_from_data(
            data,
            fallback_title=fallback_title,
            source_url=source_url,
            source_name=source_name,
        )
    except RuntimeError:
        result = NewsGenerationResult(post=None, skip_reason="текст не вмістився")

    if result.post is None and result.skip_reason != "текст не вмістився":
        return result
    if result.post is not None and _caption_ready(result.post.text, "news") and not _news_needs_retry(fact_source, result.post.text):
        return result

    retry_hint = "\nПопередній текст не підійшов. Напиши коротший завершений пост, без обрізання речень і без посилання на бота."
    if result.post is not None:
        missing = _missing_news_facts(fact_source, result.post.text)
        if missing:
            retry_hint += " У матеріалі є ці цифри, їх треба лишити в пості: " + ", ".join(missing) + "."
        if not _caption_ready(result.post.text, "news"):
            retry_hint += " Текст має вміститися в підпис до фото."
    data = _call_openai(
        _news_system_prompt(),
        user_prompt + retry_hint + f" Залиш рядок «Джерело: {source_name}».",
        temperature=0.3,
    )
    return _news_result_from_data(
        data,
        fallback_title=fallback_title,
        source_url=source_url,
        source_name=source_name,
    )


def generate_news_post(article: NewsroomArticle) -> NewsGenerationResult:
    user_prompt = (
        f"Рубрика: #новини.\n{NEWS_STYLE}\n"
        "Це синхронізація з офіційним Apple Newsroom. Перекажи суть новини "
        "власними словами українською. Не копіюй речення з оригіналу.\n"
        "Пропускай лише службові або порожні матеріали без новини для читача. "
        "Цікава новина про Apple, аксесуар чи колаборацію лишається доречною, "
        "навіть якщо продаж стартує не в Україні: тоді прямо напиши, де це буде.\n"
        "Перед хештегом постав рядок «Джерело: Apple Newsroom». "
        "Не додавай посилання на бота партнерів.\n\n"
        f"Заголовок статті Apple Newsroom: {article.title}\n"
        f"Категорія: {article.category or 'невідома'}\n"
        f"Короткий опис: {article.summary}\n"
    )
    if article.body_excerpt:
        user_prompt += f"Витяг з тексту статті (для фактчеку, не копіювати): {article.body_excerpt}\n"
    user_prompt += f"Посилання на оригінал: {article.url}\n"
    if article.image_url:
        user_prompt += "Офіційне фото статті є, його використає система. У image_brief опиши це фото.\n"

    fact_source = "\n".join(part for part in (article.title, article.summary) if part)
    return _generate_news_result(
        user_prompt,
        fallback_title=article.title,
        source_url=article.url,
        source_name="Apple Newsroom",
        fact_source=fact_source,
    )


def generate_news_from_brief(
    title: str,
    brief: str,
    source_url: str = "",
    source_name: str = "Apple Newsroom",
) -> NewsGenerationResult:
    user_prompt = (
        f"Рубрика: #новини.\n{NEWS_STYLE}\n"
        "Напиши пост за цією новиною. Використовуй лише факти з тексту нижче. "
        "Не додавай посилання на бота партнерів.\n"
        f"Перед хештегом постав рядок «Джерело: {source_name}».\n\n"
        f"Заголовок: {title}\n"
        f"Матеріал:\n{brief}\n"
    )
    if source_url:
        user_prompt += f"Посилання на оригінал: {source_url}\n"
    return _generate_news_result(
        user_prompt,
        fallback_title=title,
        source_url=source_url,
        source_name=source_name,
        fact_source=f"{title}\n{brief}",
    )
