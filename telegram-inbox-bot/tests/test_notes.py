from datetime import datetime
from zoneinfo import ZoneInfo

from inbox_bot.notes import Attachment, Link, Note, detect_tags, file_stem, find_urls, render, summary

TZ = ZoneInfo("Europe/Rome")
TAGS = frozenset({"work", "car", "film", "health", "trip"})


def test_first_word_tag_and_hashtags():
    assert detect_tags("Car: Polo inspection booked #garage", TAGS) == ("car", ["car", "garage"])
    assert detect_tags("buy milk #Shopping #shopping", TAGS) == ("shopping", ["shopping"])
    assert detect_tags("carpool tomorrow", TAGS) == (None, [])
    assert detect_tags("issue #12 and a#b", TAGS) == ("12", ["12"])


def test_find_urls_strips_trailing_punctuation():
    assert find_urls("see https://example.com/a?b=1. and (https://x.org)") == [
        "https://example.com/a?b=1", "https://x.org"]


def test_render_full_note():
    note = Note(
        created=datetime(2026, 11, 28, 14, 32, 5, tzinfo=TZ), type="voice", body="Polo inspection booked",
        language="de", tag="car", tags=["car"],
        attachments=[Attachment("audio", "ogg", "audio/ogg", b"x")],
    )
    stem = file_stem(note)
    assert stem == "2026-11-28_143205_car"
    assert render(note, stem) == (
        "---\ncreated: 2026-11-28T14:32:05+01:00\ntype: voice\ntag: car\nlanguage: de\n"
        "attachments: [2026-11-28_143205_car_audio.ogg]\n---\n\nPolo inspection booked\n"
    )
    assert summary(note) == "2026-11-28 car – Polo inspection booked"


def test_render_forward_photo_and_link():
    note = Note(
        created=datetime(2026, 11, 28, 9, 0, 0, tzinfo=TZ), type="forward", body="Look: here",
        forwarded_from="Anna: Rossi", forwarded_date=datetime(2026, 11, 1, 8, 0, tzinfo=TZ),
        attachments=[Attachment("1", "jpg", "image/jpeg", b"x")],
        links=[Link("https://a.it", "A page"), Link("https://b.it")],
    )
    text = render(note)
    assert 'forwarded_from: "Anna: Rossi"' in text
    assert "forwarded_date: 2026-11-01T08:00:00+01:00" in text
    assert "![2026-11-28_090000_forward_1.jpg](2026-11-28_090000_forward_1.jpg)" in text
    assert "- [A page](https://a.it)\n- https://b.it" in text


def test_summary_truncates_and_falls_back():
    long = Note(created=datetime(2026, 1, 1, tzinfo=TZ), type="text", body="word " * 40)
    assert summary(long).endswith("…") and len(summary(long)) < 90
    link = Note(created=datetime(2026, 1, 1, tzinfo=TZ), type="link", links=[Link("https://a.it", "Title")])
    assert summary(link) == "2026-01-01 link – Title"
