"""Turns one Telegram message (or a photo album) into a Note."""

from __future__ import annotations

import logging
import mimetypes
from collections.abc import Awaitable, Callable, Sequence
from datetime import datetime
from zoneinfo import ZoneInfo

from telegram import Message, MessageEntity
from telegram import MessageOriginChannel, MessageOriginChat, MessageOriginHiddenUser, MessageOriginUser

from .notes import Attachment, Link, Note, detect_tags, find_urls
from .transcribe import Transcript, TranscriptionError

log = logging.getLogger(__name__)

Download = Callable[[str], Awaitable[bytes]]
Transcribe = Callable[[bytes], Awaitable[Transcript]]
FetchTitle = Callable[[str], Awaitable[str | None]]


def forward_info(message: Message, tz: ZoneInfo) -> tuple[str | None, datetime | None]:
    origin = message.forward_origin
    if origin is None:
        return None, None
    if isinstance(origin, MessageOriginUser):
        user = origin.sender_user
        name = user.full_name + (f" (@{user.username})" if user.username else "")
    elif isinstance(origin, MessageOriginHiddenUser):
        name = origin.sender_user_name
    elif isinstance(origin, MessageOriginChat):
        name = origin.sender_chat.title or origin.sender_chat.full_name or "unknown chat"
        if origin.author_signature:
            name += f" ({origin.author_signature})"
    elif isinstance(origin, MessageOriginChannel):
        name = origin.chat.title or "unknown channel"
        if origin.author_signature:
            name += f" ({origin.author_signature})"
    else:
        name = "unknown"
    return name, origin.date.astimezone(tz)


def message_text(message: Message) -> str:
    return message.text or message.caption or ""


def entity_urls(message: Message) -> list[str]:
    """URLs from Telegram entities, including hidden links behind text."""
    entities = message.parse_entities() if message.text else message.parse_caption_entities()
    urls: list[str] = []
    for entity, text in entities.items():
        if entity.type == MessageEntity.TEXT_LINK and entity.url:
            urls.append(entity.url)
        elif entity.type == MessageEntity.URL:
            urls.append(text if "://" in text else f"https://{text}")
    return urls


def _audio_extension(mime: str | None, file_name: str | None) -> str:
    if file_name and "." in file_name:
        return file_name.rsplit(".", 1)[1].lower()
    guessed = mimetypes.guess_extension(mime or "") if mime else None
    return (guessed or ".ogg").lstrip(".").replace("oga", "ogg")


async def build_note(
    messages: Sequence[Message],
    *,
    tz: ZoneInfo,
    known_tags: frozenset[str],
    download: Download,
    transcribe: Transcribe,
    fetch_title: FetchTitle,
) -> tuple[Note, list[str]]:
    """Build a note from one message, or from all messages of one album.

    Returns the note and a list of warnings for the Telegram reply.
    """
    first = messages[0]
    warnings: list[str] = []
    note = Note(created=first.date.astimezone(tz), type="text")
    note.forwarded_from, note.forwarded_date = forward_info(first, tz)

    texts = [t for t in (message_text(m) for m in messages) if t.strip()]
    body = "\n\n".join(texts)
    kind = "text"

    # Voice notes and audio files.
    for m in messages:
        media = m.voice or m.audio
        if media is None:
            continue
        kind = "voice"
        if m.voice:
            mime, ext = "audio/ogg", "ogg"
        else:
            mime = m.audio.mime_type or "audio/mpeg"
            ext = _audio_extension(m.audio.mime_type, m.audio.file_name)
        data = await download(media.file_id)
        note.attachments.append(Attachment("audio", ext, mime, data))
        try:
            result = await transcribe(data)
            note.language = result.language
            body = "\n\n".join(x for x in (result.text, body) if x)
        except TranscriptionError as exc:
            log.warning("Transcription failed: %s", exc)
            warnings.append("transcription failed, audio saved")
            body = "\n\n".join(x for x in ("(transcription failed)", body) if x)

    # Photos, including images sent as files.
    photo_index = 0
    for m in messages:
        file_id = mime = ext = None
        if m.photo:
            file_id, mime, ext = m.photo[-1].file_id, "image/jpeg", "jpg"
        elif m.document and (m.document.mime_type or "").startswith("image/"):
            mime = m.document.mime_type
            file_id = m.document.file_id
            ext = _audio_extension(mime, m.document.file_name)
        if file_id is None:
            continue
        if kind == "text":
            kind = "photo"
        photo_index += 1
        note.attachments.append(Attachment(str(photo_index), ext, mime, await download(file_id)))

    # Links.
    urls: list[str] = []
    for m in messages:
        for url in entity_urls(m) + find_urls(message_text(m)):
            if url not in urls:
                urls.append(url)
    for url in urls:
        note.links.append(Link(url, await fetch_title(url)))
    if urls and kind == "text":
        kind = "link"

    if not body.strip() and not note.attachments and not note.links:
        raise ValueError("unsupported message type")

    note.type = "forward" if note.forwarded_from else kind
    note.body = body
    note.tag, note.tags = detect_tags(body, known_tags)
    return note, warnings
