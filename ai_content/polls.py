"""
Якщо в пості є нумеровані варіанти, у канал іде фото з питанням,
а варіанти — окремим опитуванням Telegram.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

POLL_QUESTION_LIMIT = 300
POLL_OPTION_LIMIT = 100
OPTION_RE = re.compile(
    r"^\s*(?:"
    r"[1-9]\uFE0F?\u20E3"
    r"|[1-9][.)]"
    r"|[①②③④⑤⑥⑦⑧⑨]"
    r")\s+(.+?)\s*$"
)
HEADER_RE = re.compile(r"варіант", re.IGNORECASE)
TIP_RE = re.compile(r"^\s*!?\s*порада\s*:", re.IGNORECASE)
HASHTAG_RE = re.compile(r"^#[^\s#]+$")


@dataclass(frozen=True)
class ChannelPoll:
    question: str
    options: list[str]


@dataclass(frozen=True)
class PublicationParts:
    caption_text: str
    poll: ChannelPoll | None


def _clip(text: str, limit: int) -> str:
    cleaned = " ".join((text or "").split())
    if len(cleaned) <= limit:
        return cleaned
    cut = cleaned[:limit].rsplit(" ", 1)[0].rstrip(".,;:—–-")
    return cut or cleaned[:limit]


def _is_option(line: str) -> re.Match[str] | None:
    return OPTION_RE.match(line or "")


def extract_poll(text: str) -> PublicationParts:
    lines = (text or "").splitlines()
    option_indexes = [index for index, line in enumerate(lines) if _is_option(line)]
    if len(option_indexes) < 2:
        return PublicationParts(caption_text=(text or "").strip(), poll=None)

    start = option_indexes[0]
    end = option_indexes[-1]
    # Беремо лише суцільний блок варіантів, без розриву іншими рядками.
    if option_indexes != list(range(start, end + 1)):
        return PublicationParts(caption_text=(text or "").strip(), poll=None)

    options = []
    for index in option_indexes:
        match = _is_option(lines[index])
        option = _clip(match.group(1) if match else "", POLL_OPTION_LIMIT)
        if option:
            options.append(option)
    if len(options) < 2:
        return PublicationParts(caption_text=(text or "").strip(), poll=None)

    drop = set(option_indexes)
    if start > 0 and HEADER_RE.search(lines[start - 1] or ""):
        drop.add(start - 1)

    caption_lines: list[str] = []
    for index, line in enumerate(lines):
        if index in drop or TIP_RE.match(line or ""):
            continue
        caption_lines.append(line)

    caption_text = re.sub(r"\n{3,}", "\n\n", "\n".join(caption_lines)).strip()
    question_source = next(
        (line.strip() for line in caption_lines if line.strip() and not HASHTAG_RE.match(line.strip())),
        "",
    )
    question = _clip(question_source, POLL_QUESTION_LIMIT)
    if not question or not caption_text:
        return PublicationParts(caption_text=(text or "").strip(), poll=None)
    return PublicationParts(
        caption_text=caption_text,
        poll=ChannelPoll(question=question, options=options[:10]),
    )
