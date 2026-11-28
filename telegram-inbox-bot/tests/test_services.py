import base64
import json
import subprocess

import httpx
import pytest

from inbox_bot.drive import DriveUploader, UploadError, UploadFile
from inbox_bot.links import extract_title, fetch_title
from inbox_bot.transcribe import Transcriber, TranscriptionError, normalize_language, to_mp3


def make_ogg() -> bytes:
    return subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
         "-c:a", "libopus", "-f", "ogg", "pipe:1"], capture_output=True, check=True).stdout


def test_normalize_language():
    assert normalize_language("German") == "de"
    assert normalize_language("it") == "it"
    assert normalize_language("deu") == "de"
    assert normalize_language(None) is None


async def test_to_mp3_converts_voice_note():
    mp3 = await to_mp3(make_ogg())
    assert mp3[:3] == b"ID3" or mp3[0] == 0xFF


async def test_transcriber_uses_stt_endpoint():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["body"] = json.loads(request.content)
        seen["auth"] = request.headers["authorization"]
        return httpx.Response(200, json={"text": " hello ", "language": "english"})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    result = await Transcriber("key", "openai/whisper-large-v3", client).transcribe(make_ogg())
    assert result.text == "hello" and result.language == "en"
    assert seen["url"].endswith("/api/v1/audio/transcriptions")
    assert seen["body"]["input_audio"]["format"] == "mp3"
    assert seen["body"]["response_format"] == "verbose_json"
    assert seen["auth"] == "Bearer key"


async def test_transcriber_retries_without_verbose():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        calls.append(body)
        if "response_format" in body:
            return httpx.Response(400, json={"error": "verbose_json not supported"})
        return httpx.Response(200, json={"text": "ciao"})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    result = await Transcriber("key", "m", client).transcribe(make_ogg())
    assert result.text == "ciao" and result.language is None and len(calls) == 2


async def test_transcriber_error_status():
    client = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(402, text="no credit")))
    with pytest.raises(TranscriptionError, match="402"):
        await Transcriber("key", "m", client).transcribe(make_ogg())


async def test_uploader_follows_apps_script_redirect():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "script.google.com":
            body = json.loads(request.content)
            assert body["secret"] == "s" and body["folderId"] == "F"
            assert base64.b64decode(body["files"][0]["data"]) == b"hi"
            return httpx.Response(302, headers={"location": "https://script.googleusercontent.com/echo"})
        assert request.method == "GET"
        return httpx.Response(200, json={"ok": True, "files": [{"name": "a.md", "id": "1"}]})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler), follow_redirects=True)
    up = DriveUploader("https://script.google.com/macros/s/x/exec", "s", "F", client)
    assert await up.upload([UploadFile("a.md", "text/markdown", b"hi")]) == ["a.md"]


async def test_uploader_reports_errors():
    html = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, text="<html>login")))
    with pytest.raises(UploadError, match="Anyone"):
        await DriveUploader("https://x", "s", "F", html).upload([])
    bad = httpx.AsyncClient(transport=httpx.MockTransport(
        lambda r: httpx.Response(200, json={"ok": False, "error": "unauthorized"})))
    with pytest.raises(UploadError, match="unauthorized"):
        await DriveUploader("https://x", "s", "F", bad).upload([])


def test_extract_title():
    assert extract_title(b"<html><title> Hello &amp; bye\n</title>") == "Hello & bye"
    assert extract_title(b'<meta property="og:title" content="OG"><title>T</title>') == "OG"
    assert extract_title(b"no title") is None


async def test_fetch_title_ignores_failures():
    client = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(404)))
    assert await fetch_title(client, "https://a.it") is None
    ok = httpx.AsyncClient(transport=httpx.MockTransport(
        lambda r: httpx.Response(200, headers={"content-type": "text/html"}, content=b"<title>Hi</title>")))
    assert await fetch_title(ok, "https://a.it") == "Hi"
