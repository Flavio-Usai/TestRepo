from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest
from telegram import Audio, Chat, Message, MessageEntity, MessageOriginUser, PhotoSize, User, Voice

from inbox_bot.capture import build_note
from inbox_bot.transcribe import Transcript, TranscriptionError

TZ = ZoneInfo("Europe/Rome")
TAGS = frozenset({"work", "car"})
CHAT = Chat(1, Chat.PRIVATE)
ME = User(1, "Kaleb", False)
WHEN = datetime(2026, 11, 28, 13, 32, 5, tzinfo=timezone.utc)


def msg(mid=1, **kw):
    return Message(mid, WHEN, CHAT, from_user=ME, **kw)


async def download(file_id):
    return f"bytes-{file_id}".encode()


async def transcribe_ok(data):
    return Transcript("car Polo inspection booked", "de")


async def transcribe_fail(data):
    raise TranscriptionError("boom")


async def title(url):
    return "Page title"


async def build(messages, transcribe=transcribe_ok):
    return await build_note(messages, tz=TZ, known_tags=TAGS, download=download,
                            transcribe=transcribe, fetch_title=title)


async def test_voice_memo():
    note, warnings = await build([msg(voice=Voice("v1", "u1", 3))])
    assert (note.type, note.tag, note.language) == ("voice", "car", "de")
    assert note.created.isoformat() == "2026-11-28T14:32:05+01:00"
    assert note.attachments[0].data == b"bytes-v1" and note.attachments[0].extension == "ogg"
    assert warnings == []


async def test_voice_transcription_failure_keeps_audio():
    note, warnings = await build([msg(voice=Voice("v1", "u1", 3))], transcribe_fail)
    assert note.body == "(transcription failed)" and len(note.attachments) == 1
    assert warnings == ["transcription failed, audio saved"]


async def test_audio_file_extension():
    note, _ = await build([msg(audio=Audio("a1", "u", 3, mime_type="audio/mpeg", file_name="memo.m4a"))])
    assert note.attachments[0].extension == "m4a"


async def test_text_with_hashtag():
    note, _ = await build([msg(text="remember the dentist #health")])
    assert (note.type, note.tag) == ("text", "health")


async def test_link_with_hidden_text_link():
    text = "read this article"
    entity = MessageEntity(MessageEntity.TEXT_LINK, 10, 7, url="https://ex.com/a")
    note, _ = await build([msg(text=text, entities=[entity])])
    assert note.type == "link"
    assert [(l.url, l.title) for l in note.links] == [("https://ex.com/a", "Page title")]


async def test_plain_url_entity():
    text = "work https://ex.com/b"
    note, _ = await build([msg(text=text, entities=[MessageEntity(MessageEntity.URL, 5, 16)])])
    assert note.type == "link" and note.tag == "work" and [l.url for l in note.links] == ["https://ex.com/b"]


async def test_forwarded_message():
    origin = MessageOriginUser(datetime(2026, 11, 1, 7, 0, tzinfo=timezone.utc),
                               User(5, "Anna", False, last_name="Rossi", username="anna"))
    note, _ = await build([msg(text="see you at 8", forward_origin=origin)])
    assert note.type == "forward" and note.forwarded_from == "Anna Rossi (@anna)"
    assert note.forwarded_date.isoformat() == "2026-11-01T08:00:00+01:00"


async def test_photo_album_with_caption():
    p1 = msg(1, photo=[PhotoSize("small", "s", 1, 1), PhotoSize("big1", "b", 9, 9)], caption="car scratches",
             media_group_id="g")
    p2 = msg(2, photo=[PhotoSize("big2", "b2", 9, 9)], media_group_id="g")
    note, _ = await build([p1, p2])
    assert note.type == "photo" and note.tag == "car"
    assert [(a.suffix, a.data) for a in note.attachments] == [("1", b"bytes-big1"), ("2", b"bytes-big2")]


async def test_unsupported_message():
    with pytest.raises(ValueError):
        await build([msg()])
