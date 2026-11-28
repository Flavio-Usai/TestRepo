"""Pure helpers that turn a captured message into a Markdown note.

No network or Telegram objects here, so everything is easy to test.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime

HASHTAG_RE = re.compile(r"(?<![\w#])#([\w-]+)", re.UNICODE)
URL_RE = re.compile(r"https?://[^\s<>\"')\]]+", re.IGNORECASE)
_FIRST_WORD_RE = re.compile(r"^\W*(\w+)", re.UNICODE)
_UNSAFE_NAME_RE = re.compile(r"[^\w-]+", re.UNICODE)


@dataclass
class Attachment:
    """A binary file stored next to a note."""

    suffix: str  # e.g. "audio", "1", "2"
    extension: str  # e.g. "ogg", "jpg"
    mime_type: str
    data: bytes

    def filename(self, stem: str) -> str:
        return f"{stem}_{self.suffix}.{self.extension}"


@dataclass
class Link:
    url: str
    title: str | None = None


@dataclass
class Note:
    created: datetime  # timezone-aware
    type: str  # voice | text | forward | photo | link
    body: str = ""
    language: str | None = None
    forwarded_from: str | None = None
    forwarded_date: datetime | None = None
    attachments: list[Attachment] = field(default_factory=list)
    links: list[Link] = field(default_factory=list)
    tag: str | None = None
    tags: list[str] = field(default_factory=list)


def detect_tags(text: str, known_tags: frozenset[str]) -> tuple[str | None, list[str]]:
    """Return (primary tag, all tags).

    The primary tag is the first word if it is a known tag, otherwise the
    first #hashtag. All tags keeps order and drops duplicates.
    """
    found: list[str] = []
    first = _FIRST_WORD_RE.match(text or "")
    if first and first.group(1).lower() in known_tags:
        found.append(first.group(1).lower())
    for match in HASHTAG_RE.finditer(text or ""):
        tag = match.group(1).lower()
        if tag not in found:
            found.append(tag)
    return (found[0] if found else None), found


def find_urls(text: str) -> list[str]:
    urls: list[str] = []
    for match in URL_RE.finditer(text or ""):
        url = match.group(0).rstrip(".,;:!?")
        if url not in urls:
            urls.append(url)
    return urls


def safe_label(value: str) -> str:
    cleaned = _UNSAFE_NAME_RE.sub("-", value.strip().lower()).strip("-")
    return cleaned or "note"


def file_stem(note: Note) -> str:
    label = safe_label(note.tag or note.type)
    return f"{note.created:%Y-%m-%d_%H%M%S}_{label}"


def _yaml_value(value: str) -> str:
    """Quote a scalar when plain YAML would misread it."""
    if value == "" or re.search(r"[:#\[\]{},&*!|>'\"%@`]|^\s|\s$|^-", value):
        return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return value


def render(note: Note, stem: str | None = None) -> str:
    stem = stem or file_stem(note)
    lines = ["---", f"created: {note.created.isoformat(timespec='seconds')}", f"type: {note.type}"]
    if note.tag:
        lines.append(f"tag: {_yaml_value(note.tag)}")
    if len(note.tags) > 1:
        lines.append("tags: [" + ", ".join(_yaml_value(t) for t in note.tags) + "]")
    if note.language:
        lines.append(f"language: {_yaml_value(note.language)}")
    if note.forwarded_from:
        lines.append(f"forwarded_from: {_yaml_value(note.forwarded_from)}")
    if note.forwarded_date:
        lines.append(f"forwarded_date: {note.forwarded_date.isoformat(timespec='seconds')}")
    if note.attachments:
        names = ", ".join(a.filename(stem) for a in note.attachments)
        lines.append(f"attachments: [{names}]")
    lines.append("---")
    lines.append("")

    body = note.body.strip()
    if body:
        lines.append(body)
        lines.append("")
    images = [a for a in note.attachments if a.mime_type.startswith("image/")]
    for image in images:
        lines.append(f"![{image.filename(stem)}]({image.filename(stem)})")
    if images:
        lines.append("")
    if note.links:
        lines.append("Links:")
        for link in note.links:
            lines.append(f"- [{link.title}]({link.url})" if link.title else f"- {link.url}")
        lines.append("")
    return "\n".join(lines)


def summary(note: Note, limit: int = 60) -> str:
    """Short one-line text for the Telegram confirmation."""
    text = " ".join(note.body.split())
    if not text and note.links:
        text = note.links[0].title or note.links[0].url
    if not text:
        text = f"{len(note.attachments)} file(s)" if note.attachments else "(empty)"
    if len(text) > limit:
        text = text[: limit - 1].rstrip() + "…"
    label = note.tag or note.type
    return f"{note.created:%Y-%m-%d} {label} – {text}"
