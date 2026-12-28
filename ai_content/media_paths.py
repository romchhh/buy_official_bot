"""Шляхи до зображень постів: відносні в базі, пошук файлу після переносу на сервер."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from .config import ROOT, settings


def store_image_path(path: Path) -> str:
    resolved = path.resolve()
    try:
        return str(resolved.relative_to(ROOT))
    except ValueError:
        return resolved.name


def resolve_stored_image(image_path: Optional[str]) -> Optional[Path]:
    """Знаходить файл навіть якщо в базі лишився шлях з іншого комп'ютера."""
    if not image_path:
        return None
    raw = Path(image_path)
    candidates = [raw]
    if not raw.is_absolute():
        candidates.append(ROOT / raw)
    candidates.append(settings.media_dir / raw.name)
    seen: set[Path] = set()
    for candidate in candidates:
        resolved = candidate if candidate.is_absolute() else (ROOT / candidate)
        if resolved in seen:
            continue
        seen.add(resolved)
        if resolved.is_file():
            return resolved
    return None
