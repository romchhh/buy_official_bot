"""
Підбір і генерація зображення для поста.

- #новини: офіційне фото зі сторінки Apple Newsroom, якщо воно є.
- Інші рубрики: AI-фото 1080×1350 з живим кадром техніки, поверх якого
  накладаються хештег, заголовок і знак каналу.
- Якщо генерація не вдалася — брендована картка-шаблон як запасний варіант.
"""

from __future__ import annotations

import base64
import logging
import time
import uuid
from io import BytesIO
from pathlib import Path
from typing import Optional

import httpx
from openai import OpenAI
from PIL import Image, ImageDraw, ImageFont

from .config import settings
from .generator import GeneratedPost, client
from .rubrics import RUBRICS

logger = logging.getLogger(__name__)

CARD_SIZE = (1080, 1350)
BRAND_MARK = "Купуй Офіційне"
BG = "#F5F5F7"

FONT_CANDIDATES = [
    Path(__file__).resolve().parent.parent / "assets" / "fonts" / "Brand-Bold.ttf",
    Path("/System/Library/Fonts/Supplemental/Arial Unicode.ttf"),
    Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
    Path("/Library/Fonts/Arial Unicode.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    Path("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
]


def _load_font(size: int) -> ImageFont.ImageFont:
    for path in FONT_CANDIDATES:
        if path.exists():
            return ImageFont.truetype(str(path), size)
    return ImageFont.load_default()


def _wrap_title(draw: ImageDraw.ImageDraw, text: str, font, max_width: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
        trial = f"{current} {word}".strip()
        bbox = draw.textbbox((0, 0), trial, font=font)
        if bbox[2] - bbox[0] <= max_width or not current:
            current = trial
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines[:4]


def render_template_card(
    title: str,
    hashtag: str,
    color_hex: str,
    needs_real_photo_note: bool = False,
) -> Path:
    img = Image.new("RGB", CARD_SIZE, color=BG)
    draw = ImageDraw.Draw(img)

    draw.rectangle([(0, 0), (28, CARD_SIZE[1])], fill=color_hex)
    draw.rounded_rectangle([(72, 72), (520, 148)], radius=18, fill=color_hex)

    tag_font = _load_font(36)
    title_font = _load_font(72)
    mark_font = _load_font(32)
    tag_color = "white" if _is_dark(color_hex) else "#111111"
    draw.text((96, 90), hashtag, font=tag_font, fill=tag_color)

    lines = _wrap_title(draw, title, title_font, max_width=CARD_SIZE[0] - 180)
    line_height = title_font.size + 18
    total_text_height = line_height * max(len(lines), 1)
    y = CARD_SIZE[1] // 2 - total_text_height // 2
    for line in lines:
        draw.text((90, y), line, font=title_font, fill="#1C1C1E")
        y += line_height

    draw.text((90, CARD_SIZE[1] - 96), BRAND_MARK, font=mark_font, fill="#6E6E73")

    if needs_real_photo_note:
        note = "Потрібне живе фото — замініть перед публікацією"
        note_font = _load_font(28)
        draw.rounded_rectangle(
            [(72, CARD_SIZE[1] - 170), (CARD_SIZE[0] - 72, CARD_SIZE[1] - 118)],
            radius=14,
            fill="#FFD60A",
        )
        draw.text((96, CARD_SIZE[1] - 160), note, font=note_font, fill="#1C1C1E")

    out_path = settings.media_dir / f"card_{uuid.uuid4().hex}.png"
    img.save(out_path, format="PNG")
    return out_path


def _is_dark(hex_color: str) -> bool:
    hex_color = hex_color.lstrip("#")
    if len(hex_color) != 6:
        return True
    r, g, b = (int(hex_color[i : i + 2], 16) for i in (0, 2, 4))
    luminance = 0.299 * r + 0.587 * g + 0.114 * b
    return luminance < 160


def download_image(url: str) -> Optional[Path]:
    try:
        resp = httpx.get(
            url,
            headers={"User-Agent": "Mozilla/5.0 (compatible; KupuyOfitsiyneContentBot/1.0)"},
            timeout=20,
            follow_redirects=True,
        )
        resp.raise_for_status()
    except httpx.HTTPError as exc:
        logger.warning("Не вдалося завантажити зображення %s: %s", url, exc)
        return None

    content_type = resp.headers.get("content-type", "")
    if "image" not in content_type and not url.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
        logger.warning("Newsroom повернув не зображення: %s", content_type)
        return None

    ext = ".png" if "png" in content_type else ".jpg"
    out_path = settings.media_dir / f"newsroom_{int(time.time())}_{uuid.uuid4().hex[:8]}{ext}"
    out_path.write_bytes(resp.content)
    try:
        with Image.open(out_path) as image:
            image.verify()
    except Exception:
        logger.warning("Завантажений файл не є коректним зображенням: %s", url)
        out_path.unlink(missing_ok=True)
        return None
    return out_path


def _cover_crop(image: Image.Image, size: tuple[int, int]) -> Image.Image:
    src = image.convert("RGB")
    dst_w, dst_h = size
    scale = max(dst_w / src.width, dst_h / src.height)
    resized = src.resize(
        (max(1, int(src.width * scale)), max(1, int(src.height * scale))),
        Image.Resampling.LANCZOS,
    )
    left = max(0, (resized.width - dst_w) // 2)
    top = max(0, (resized.height - dst_h) // 2)
    return resized.crop((left, top, left + dst_w, top + dst_h))


def _photo_prompt(post: GeneratedPost) -> str:
    rubric = RUBRICS[post.rubric_key]
    brief = (post.image_brief or post.topic or post.card_title or rubric.title_ua).strip()
    return (
        "Photorealistic vertical editorial photograph for a Ukrainian consumer-tech magazine. "
        f"Topic: {post.topic or post.card_title}. "
        f"Scene: {brief}. "
        f"Rubric mood: {rubric.audience_value}. "
        "Show modern consumer electronics in a real-life situation: hands, a desk, a home, "
        "a bag, a street, or a cafe. Natural light, lived-in details, candid framing. "
        "The device should look like a current premium smartphone, watch, laptop, tablet, "
        "or earbuds, seen from a natural angle. "
        "No written text, no letters, no numbers as typography, no logos, no watermarks, "
        "no brand marks, no UI labels, no neon, no collage, no studio gray seamless backdrop, "
        "no posed stock smile looking at camera. "
        "Keep the lower third visually calmer so a headline can be overlaid later."
    )


def generate_ai_photo(post: GeneratedPost) -> Optional[Path]:
    if not settings.ai_ready():
        return None
    try:
        openai_client: OpenAI = client()
        result = openai_client.images.generate(
            model=settings.image_model,
            prompt=_photo_prompt(post),
            size=settings.image_size,
            quality=settings.image_quality,
            n=1,
        )
        payload = result.data[0].b64_json if result.data else None
        if not payload:
            logger.warning("Модель зображень не повернула файл для поста %s", post.topic)
            return None
        raw = base64.b64decode(payload)
        with Image.open(BytesIO(raw)) as image:
            image.load()
            photo = image.convert("RGB")
    except Exception:
        logger.exception("Не вдалося згенерувати AI-фото для теми %s", post.topic)
        return None

    out_path = settings.media_dir / f"ai_{uuid.uuid4().hex}.jpg"
    photo.save(out_path, format="JPEG", quality=92)
    return out_path


def compose_branded_photo(photo_path: Path, title: str, hashtag: str, color_hex: str) -> Path:
    with Image.open(photo_path) as source:
        base = _cover_crop(source, CARD_SIZE).convert("RGBA")

    overlay = Image.new("RGBA", CARD_SIZE, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    fade_start = int(CARD_SIZE[1] * 0.42)
    fade_span = CARD_SIZE[1] - fade_start
    for y in range(fade_start, CARD_SIZE[1]):
        progress = (y - fade_start) / fade_span
        alpha = int(28 + 200 * (progress ** 1.15))
        draw.line([(0, y), (CARD_SIZE[0], y)], fill=(12, 12, 14, alpha))

    tag_font = _load_font(34)
    title_font = _load_font(64)
    mark_font = _load_font(30)
    tag_bbox = draw.textbbox((0, 0), hashtag, font=tag_font)
    tag_w = tag_bbox[2] - tag_bbox[0]
    tag_h = tag_bbox[3] - tag_bbox[1]
    pill = (64, 64, 64 + tag_w + 48, 64 + tag_h + 28)
    draw.rounded_rectangle(pill, radius=18, fill=color_hex)
    tag_color = "white" if _is_dark(color_hex) else "#111111"
    draw.text((88, 74), hashtag, font=tag_font, fill=tag_color)

    lines = _wrap_title(draw, title, title_font, max_width=CARD_SIZE[0] - 160)
    line_height = title_font.size + 14
    text_block = line_height * max(len(lines), 1)
    y = CARD_SIZE[1] - 120 - text_block
    for line in lines:
        draw.text((72, y), line, font=title_font, fill="white")
        y += line_height
    draw.text((72, CARD_SIZE[1] - 78), BRAND_MARK, font=mark_font, fill="#F5F5F7")

    composed = Image.alpha_composite(base, overlay).convert("RGB")
    out_path = settings.media_dir / f"post_{uuid.uuid4().hex}.jpg"
    composed.save(out_path, format="JPEG", quality=92)
    return out_path


def resolve_image(post: GeneratedPost, newsroom_image_url: Optional[str] = None) -> tuple[Path, str]:
    if post.rubric_key == "news" and newsroom_image_url:
        downloaded = download_image(newsroom_image_url)
        if downloaded:
            return downloaded, "newsroom_photo"

    rubric = RUBRICS[post.rubric_key]
    title = (post.card_title or post.text.split("\n", 1)[0]).strip()[:60]
    photo_path = generate_ai_photo(post)
    if photo_path:
        branded = compose_branded_photo(
            photo_path,
            title=title or rubric.title_ua,
            hashtag=post.hashtag,
            color_hex=rubric.color_hex,
        )
        return branded, "ai_photo"

    card_path = render_template_card(
        title=title or rubric.title_ua,
        hashtag=post.hashtag,
        color_hex=rubric.color_hex,
        needs_real_photo_note=post.needs_real_photo,
    )
    return card_path, "card"
