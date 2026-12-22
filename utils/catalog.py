import json
import math
import re
import shutil
import threading
from datetime import datetime
from functools import lru_cache
from pathlib import Path

CATALOG_PATH = Path(__file__).resolve().parent.parent / "Content" / "catalog.json"
BACKUP_DIR = CATALOG_PATH.parent / "backups"
_CATALOG_LOCK = threading.Lock()

CATEGORY_ALIASES = {
    "iphone": "iPhone",
    "mac": "Mac",
    "ipad": "iPad",
    "watch": "Watch",
    "apple watch": "Watch",
    "airpods": "AirPods",
}


@lru_cache(maxsize=1)
def load_catalog() -> dict:
    with CATALOG_PATH.open(encoding="utf-8") as fh:
        return json.load(fh)


def reload_catalog() -> dict:
    load_catalog.cache_clear()
    return load_catalog()


def _backup_catalog() -> None:
    if not CATALOG_PATH.exists():
        return
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    shutil.copy2(CATALOG_PATH, BACKUP_DIR / f"catalog_{stamp}.json")
    backups = sorted(BACKUP_DIR.glob("catalog_*.json"))
    for old in backups[:-8]:
        old.unlink(missing_ok=True)


def save_catalog(catalog: dict) -> dict:
    with _CATALOG_LOCK:
        _backup_catalog()
        tmp_path = CATALOG_PATH.with_suffix(".json.tmp")
        tmp_path.write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp_path.replace(CATALOG_PATH)
        load_catalog.cache_clear()
        return load_catalog()


CATEGORY_ORDER = ["iPhone", "Mac", "iPad", "Watch", "AirPods", "universal"]


def category_keys(section: str) -> list[str]:
    keys = list(load_catalog().get(section, {}).keys())
    ordered = [key for key in CATEGORY_ORDER if key in keys]
    ordered.extend(key for key in keys if key not in ordered)
    return ordered


def sync_accessories_index(catalog: dict) -> None:
    index = {}
    for items in catalog.get("accessories", {}).values():
        for item in items:
            code = (item.get("code") or "").strip()
            if code:
                index[code] = item
    catalog["accessories_by_code"] = index


def products(category: str) -> list:
    return load_catalog()["products"].get(category, [])


def accessories(category: str) -> list:
    return load_catalog()["accessories"].get(category, [])


def offers(category: str) -> list:
    return load_catalog()["offers"].get(category, [])


def find_product(code: str) -> dict | None:
    catalog = load_catalog()
    code = (code or "").strip()
    for items in catalog["products"].values():
        for item in items:
            item_code = (item.get("code") or "").strip()
            codes = item_code.split()
            if code == item_code or code in codes:
                return item
    return catalog.get("accessories_by_code", {}).get(code)


def locate_item(code: str) -> tuple[str, str, int] | None:
    code = (code or "").strip()
    catalog = load_catalog()
    for category, items in catalog["products"].items():
        for idx, item in enumerate(items):
            codes = (item.get("code") or "").split()
            if code == item.get("code") or code in codes:
                return "prod", category, idx
    for category, items in catalog["accessories"].items():
        for idx, item in enumerate(items):
            codes = (item.get("code") or "").split()
            if code == item.get("code") or code in codes:
                return "acc", category, idx
    return None


def search_products(query: str, limit: int = 12) -> list:
    q = (query or "").strip().lower()
    if not q:
        return []
    found = []
    catalog = load_catalog()
    pools = list(catalog["products"].values()) + list(catalog["accessories"].values())
    for items in pools:
        for item in items:
            hay = " ".join([
                item.get("title") or "",
                item.get("description") or "",
                item.get("code") or "",
                item.get("card") or "",
            ]).lower()
            if q in hay:
                found.append(item)
            if len(found) >= limit:
                return found
    return found


def compatible_for(code: str) -> list:
    catalog = load_catalog()
    codes = catalog.get("compatible", {}).get(code, [])
    result = []
    for acc_code in codes:
        item = catalog.get("accessories_by_code", {}).get(acc_code) or find_product(acc_code)
        if item:
            result.append(item)
        else:
            result.append({"code": acc_code, "title": acc_code, "card": "", "thumb": None})
    return result


def city_key_by_name(name: str) -> str | None:
    name = (name or "").strip().lower()
    for key, title in load_catalog().get("city_names", {}).items():
        if title.lower() == name or key.lower() == name:
            return key
    return None


def shops(city_key: str) -> list:
    return load_catalog().get("shops", {}).get(city_key, [])


def tradein_points(city_key: str) -> list:
    return load_catalog().get("trade_in", {}).get(city_key, [])


def service_centers(city_key: str) -> list:
    return load_catalog().get("asc", {}).get(city_key, [])


def cities_with_places(store: str) -> dict:
    catalog = load_catalog()
    names = catalog.get("city_names", {})
    result = {}
    for key, items in catalog.get(store, {}).items():
        if items:
            result[key] = names.get(key, key)
    return result


def _coords(item: dict):
    url = item.get("map_url") or ""
    match = re.search(r"destination=([-\d.]+),([-\d.]+)", url)
    if not match:
        # locations dump stores markup list
        markup = item.get("markup") or []
        for row in markup:
            for button in row:
                url = button.get("url") or ""
                match = re.search(r"destination=([-\d.]+),([-\d.]+)", url)
                if match:
                    break
            if match:
                break
    if not match:
        return None
    return float(match.group(1)), float(match.group(2))


def _distance(lat1, lon1, lat2, lon2) -> float:
    r = 6371
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlmb = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def nearest(kind: str, lat: float, lon: float, limit: int = 8) -> list:
    catalog = load_catalog()
    pool = []
    for city_items in catalog.get(kind, {}).values():
        pool.extend(city_items)
    ranked = []
    for item in pool:
        coords = _coords(item)
        if not coords:
            continue
        ranked.append((_distance(lat, lon, coords[0], coords[1]), item))
    ranked.sort(key=lambda pair: pair[0])
    return [item for _, item in ranked[:limit]]


def place_text(item: dict) -> str:
    return item.get("message") or item.get("text") or item.get("title") or ""


def place_map(item: dict) -> str | None:
    if item.get("map_url"):
        return item["map_url"]
    markup = item.get("markup") or []
    for row in markup:
        for button in row:
            if button.get("text") == "📍 На карті" and button.get("url"):
                return button["url"]
    return None
