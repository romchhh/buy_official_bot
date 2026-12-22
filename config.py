import json
from os import getenv

from dotenv import load_dotenv

load_dotenv()

token = (getenv("TOKEN") or "").strip()
if not token:
    raise RuntimeError("У .env немає TOKEN")

raw_admins = (getenv("ADMINISTRATORS") or "").strip()
if not raw_admins:
    raise RuntimeError("У .env немає ADMINISTRATORS")

try:
    parsed = json.loads(raw_admins)
except json.JSONDecodeError as exc:
    raise RuntimeError("ADMINISTRATORS має бути списком на кшталт [123, 456]") from exc

if not isinstance(parsed, list) or not parsed:
    raise RuntimeError("ADMINISTRATORS має містити хоча б один id")

administrators = [int(item) for item in parsed]
