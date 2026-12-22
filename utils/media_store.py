import json
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent.parent
MEDIA_DIR = ROOT / "Content" / "media"
CATALOG_PATH = ROOT / "Content" / "catalog.json"


def media_name(url: str) -> str:
    path = urlparse(url).path.strip("/").replace("/", "_")
    return path or "image.jpg"


FILE_IDS: dict[str, str] = {}


def remember_file_id(path: str | None, file_id: str | None) -> None:
    if path and file_id and not str(path).startswith("http"):
        FILE_IDS[str(path)] = file_id


def cached_file_id(path: str | None) -> str | None:
    if not path:
        return None
    return FILE_IDS.get(str(path))


def local_photo_path(value: str | None) -> str | None:
    photo = (value or "").strip()
    if not photo:
        return None
    if photo.startswith("http"):
        return photo
    path = Path(photo)
    if not path.is_absolute():
        path = ROOT / path
    if path.exists():
        return str(path)
    return None


def _download_one(url: str) -> tuple[str, str | None, str | None]:
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    name = media_name(url)
    dest = MEDIA_DIR / name
    if dest.exists() and dest.stat().st_size > 0:
        return url, f"Content/media/{dest.name}", None
    request = Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urlopen(request, timeout=40) as response:
            data = response.read()
        if not data:
            return url, None, "empty"
        dest.write_bytes(data)
        if dest.suffix.lower() == ".webp":
            jpg = dest.with_suffix(".jpg")
            converted = subprocess.run(
                ["sips", "-s", "format", "jpeg", str(dest), "--out", str(jpg)],
                capture_output=True,
                text=True,
            )
            if converted.returncode == 0 and jpg.exists():
                dest.unlink(missing_ok=True)
                dest = jpg
        return url, f"Content/media/{dest.name}", None
    except Exception as exc:
        return url, None, str(exc)


def download_catalog_photos() -> dict:
    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    urls = set()

    def walk(obj):
        if isinstance(obj, dict):
            thumb = obj.get("thumb")
            if isinstance(thumb, str) and thumb.startswith("http"):
                urls.add(thumb)
            for value in obj.values():
                walk(value)
        elif isinstance(obj, list):
            for value in obj:
                walk(value)

    walk(catalog)
    mapping = {}
    errors = []
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(_download_one, url) for url in sorted(urls)]
        for future in as_completed(futures):
            url, local, error = future.result()
            if local:
                mapping[url] = local
            else:
                errors.append((url, error))

    def replace(obj):
        if isinstance(obj, dict):
            thumb = obj.get("thumb")
            if isinstance(thumb, str) and thumb in mapping:
                obj["thumb"] = mapping[thumb]
            for value in obj.values():
                replace(value)
        elif isinstance(obj, list):
            for value in obj:
                replace(value)

    replace(catalog)
    CATALOG_PATH.write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"total": len(urls), "saved": len(mapping), "errors": errors}
