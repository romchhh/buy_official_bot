"""
Підбір і генерація зображення для поста.

- #новини: офіційне фото зі сторінки Apple Newsroom, якщо воно є.
- Інші рубрики: AI-фото 1080×1350 з живим кадром техніки, поверх якого
  накладаються логотип каналу і заголовок.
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
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .config import ROOT, settings
from .generator import GeneratedPost, client
from .rubrics import RUBRICS

logger = logging.getLogger(__name__)

CARD_SIZE = (1080, 1350)
BG = "#F5F5F7"
LOGO_PATH = ROOT / "kupuy_ofitsiine_logo_transparent.png"
TITLE_FONT_PATH = ROOT / "assets" / "fonts" / "Nunito.ttf"

FONT_CANDIDATES = [
    TITLE_FONT_PATH,
    Path("/System/Library/Fonts/Supplemental/Arial Unicode.ttf"),
    Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
    Path("/Library/Fonts/Arial Unicode.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    Path("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
]

_LOGO_CACHE: Optional[Image.Image] = None


def _load_font(size: int) -> ImageFont.ImageFont:
    for path in FONT_CANDIDATES:
        if path.exists():
            font = ImageFont.truetype(str(path), size)
            if path == TITLE_FONT_PATH:
                try:
                    font.set_variation_by_axes([800])
                except Exception:
                    logger.warning("Не вдалося виставити жирність шрифту заголовка")
            return font
    return ImageFont.load_default()


def _logo_image() -> Image.Image:
    global _LOGO_CACHE
    if _LOGO_CACHE is None:
        if not LOGO_PATH.is_file():
            raise FileNotFoundError(f"Немає файлу логотипа: {LOGO_PATH}")
        with Image.open(LOGO_PATH) as source:
            logo = source.convert("RGBA")
        alpha = logo.getchannel("A").point(lambda value: 0 if value < 18 else value)
        logo.putalpha(alpha)
        bbox = alpha.getbbox()
        _LOGO_CACHE = logo.crop(bbox) if bbox else logo
    return _LOGO_CACHE.copy()


def _recolor_logo(logo: Image.Image, color: tuple[int, int, int]) -> Image.Image:
    tinted = Image.new("RGBA", logo.size, color + (255,))
    tinted.putalpha(logo.getchannel("A"))
    return tinted


def overlay_logo(image: Image.Image) -> Image.Image:
    """Накладає kupuy_ofitsiine_logo_transparent.png у зафіксований верхній лівий кут."""
    canvas = image.convert("RGBA")
    logo = _logo_image()
    scale = canvas.width / 1080
    portrait = canvas.height >= canvas.width
    target_w = max(180, int((356 if portrait else 210) * scale))
    target_h = max(1, int(logo.height * (target_w / logo.width)))
    logo = logo.resize((target_w, target_h), Image.Resampling.LANCZOS)
    logo = _recolor_logo(logo, (28, 28, 30))

    x = max(28, int(52 * scale))
    y = max(24, int(46 * scale))
    pad_x = max(14, int(18 * scale))
    pad_y = max(10, int(14 * scale))
    plate = (
        x - pad_x,
        y - pad_y,
        x + target_w + pad_x,
        y + target_h + pad_y,
    )

    shadow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    shadow_draw = ImageDraw.Draw(shadow)
    shadow_draw.rounded_rectangle(
        (plate[0] + 1, plate[1] + 3, plate[2] + 1, plate[3] + 3),
        radius=max(16, int(22 * scale)),
        fill=(20, 20, 22, 36),
    )
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=max(4, int(6 * scale))))
    canvas = Image.alpha_composite(canvas, shadow)

    plate_layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    plate_draw = ImageDraw.Draw(plate_layer)
    plate_draw.rounded_rectangle(
        plate,
        radius=max(16, int(22 * scale)),
        fill=(255, 255, 255, 118),
    )
    canvas = Image.alpha_composite(canvas, plate_layer)
    canvas.alpha_composite(logo, (x, y))
    return canvas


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
    color_hex: str,
    needs_real_photo_note: bool = False,
) -> Path:
    img = Image.new("RGBA", CARD_SIZE, color=BG)
    draw = ImageDraw.Draw(img)

    draw.rectangle([(0, 0), (28, CARD_SIZE[1])], fill=color_hex)

    title_font = _load_font(99)
    lines = _wrap_title(draw, title, title_font, max_width=CARD_SIZE[0] - 180)
    line_height = title_font.size + 16
    total_text_height = line_height * max(len(lines), 1)
    y = CARD_SIZE[1] // 2 - total_text_height // 2
    for line in lines:
        draw.text((90, y), line, font=title_font, fill="#1C1C1E")
        y += line_height

    if needs_real_photo_note:
        note = "Потрібне живе фото — замініть перед публікацією"
        note_font = _load_font(28)
        draw.rounded_rectangle(
            [(72, CARD_SIZE[1] - 170), (CARD_SIZE[0] - 72, CARD_SIZE[1] - 118)],
            radius=14,
            fill="#FFD60A",
        )
        draw.text((96, CARD_SIZE[1] - 160), note, font=note_font, fill="#1C1C1E")

    img = overlay_logo(img).convert("RGB")
    out_path = settings.media_dir / f"card_{uuid.uuid4().hex}.png"
    img.save(out_path, format="PNG")
    return out_path


def _newsroom_download_urls(url: str) -> list[str]:
    clean = url.split("?", 1)[0]
    larger = clean
    if clean.endswith(".large.jpg"):
        larger = clean[: -len(".large.jpg")] + ".large_2x.jpg"
    elif ".og.jpg" in clean:
        larger = clean.replace(".og.jpg", ".landing-big_2x.jpg")
    if larger != clean:
        return [larger, url]
    return [url]


def download_image(url: str) -> Optional[Path]:
    last_error: Optional[Exception] = None
    resp = None
    for candidate in _newsroom_download_urls(url):
        try:
            resp = httpx.get(
                candidate,
                headers={"User-Agent": "Mozilla/5.0 (compatible; KupuyOfitsiyneContentBot/1.0)"},
                timeout=20,
                follow_redirects=True,
            )
            resp.raise_for_status()
            url = candidate
            break
        except httpx.HTTPError as exc:
            last_error = exc
            resp = None
    if resp is None:
        logger.warning("Не вдалося завантажити зображення %s: %s", url, last_error)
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


def compose_branded_photo(photo_path: Path, title: str) -> Path:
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

    title_font = _load_font(92)
    lines = _wrap_title(draw, title, title_font, max_width=CARD_SIZE[0] - 144)
    line_height = title_font.size + 12
    text_block = line_height * max(len(lines), 1)
    y = CARD_SIZE[1] - 88 - text_block
    for line in lines:
        draw.text((72, y), line, font=title_font, fill="white")
        y += line_height

    composed = overlay_logo(Image.alpha_composite(base, overlay)).convert("RGB")
    out_path = settings.media_dir / f"post_{uuid.uuid4().hex}.jpg"
    composed.save(out_path, format="JPEG", quality=92)
    return out_path


def brand_manual_photo(photo_path: Path) -> Path:
    return brand_newsroom_photo(photo_path)


def brand_newsroom_photo(photo_path: Path) -> Path:
    with Image.open(photo_path) as source:
        photo = source.convert("RGBA")
    if photo.height >= photo.width:
        branded = overlay_logo(photo).convert("RGB")
    else:
        corner = photo.getpixel((4, 4))
        band_h = max(88, int(photo.width * 0.12))
        canvas = Image.new("RGBA", (photo.width, photo.height + band_h), corner)
        canvas.paste(photo, (0, band_h))
        branded = overlay_logo(canvas).convert("RGB")
    out_path = settings.media_dir / f"news_{uuid.uuid4().hex}.jpg"
    branded.save(out_path, format="JPEG", quality=92)
    return out_path


def resolve_image(post: GeneratedPost, newsroom_image_url: Optional[str] = None) -> tuple[Path, str]:
    if post.rubric_key == "news" and newsroom_image_url:
        downloaded = download_image(newsroom_image_url)
        if downloaded:
            return brand_newsroom_photo(downloaded), "newsroom_photo"

    rubric = RUBRICS[post.rubric_key]
    title = (post.card_title or post.text.split("\n", 1)[0]).strip()[:60]
    photo_path = generate_ai_photo(post)
    if photo_path:
        branded = compose_branded_photo(
            photo_path,
            title=title or rubric.title_ua,
        )
        return branded, "ai_photo"

    card_path = render_template_card(
        title=title or rubric.title_ua,
        color_hex=rubric.color_hex,
        needs_real_photo_note=post.needs_real_photo,
    )
    return card_path, "card"
