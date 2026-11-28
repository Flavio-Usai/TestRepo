"""Speech-to-text through OpenRouter's /audio/transcriptions endpoint."""

from __future__ import annotations

import asyncio
import base64
import logging
from dataclasses import dataclass

import httpx

log = logging.getLogger(__name__)

OPENROUTER_STT_URL = "https://openrouter.ai/api/v1/audio/transcriptions"

# Context prompt: tells the model which languages to expect, which helps
# with memos that switch between them.
CONTEXT_PROMPT = "Memo in Italiano, Deutsch and English, sometimes mixed in one sentence."

# Models report languages as names ("german") or 3-letter codes ("deu");
# notes use 2-letter ISO 639-1 codes.
LANGUAGE_CODES = {
    "italian": "it", "german": "de", "english": "en", "french": "fr",
    "spanish": "es", "portuguese": "pt", "dutch": "nl",
    "ita": "it", "deu": "de", "ger": "de", "eng": "en", "fra": "fr", "fre": "fr",
    "spa": "es", "por": "pt", "nld": "nl", "dut": "nl",
}


class TranscriptionError(RuntimeError):
    pass


@dataclass
class Transcript:
    text: str
    language: str | None


async def to_mp3(data: bytes) -> bytes:
    """Convert any audio (Telegram voice notes are OGG/Opus) to small mono MP3."""
    proc = await asyncio.create_subprocess_exec(
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-i", "pipe:0",
        "-vn", "-ac", "1", "-ar", "16000", "-b:a", "48k", "-f", "mp3", "pipe:1",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    out, err = await proc.communicate(data)
    if proc.returncode != 0 or not out:
        raise TranscriptionError(f"ffmpeg failed: {err.decode(errors='replace').strip()}")
    return out


def normalize_language(value: object) -> str | None:
    if not value:
        return None
    name = str(value).strip().lower()
    return LANGUAGE_CODES.get(name, name) or None


class Transcriber:
    def __init__(self, api_key: str, model: str, client: httpx.AsyncClient | None = None):
        self.api_key = api_key
        self.model = model
        self.client = client or httpx.AsyncClient(timeout=180)

    async def _post(self, payload: dict) -> httpx.Response:
        headers = {"Authorization": f"Bearer {self.api_key}", "X-Title": "Claude Inbox Bot"}
        try:
            return await self.client.post(OPENROUTER_STT_URL, json=payload, headers=headers)
        except httpx.HTTPError as exc:
            raise TranscriptionError(f"OpenRouter request failed: {exc}") from exc

    async def transcribe(self, audio: bytes) -> Transcript:
        mp3 = await to_mp3(audio)
        payload = {
            "model": self.model,
            "input_audio": {"data": base64.b64encode(mp3).decode("ascii"), "format": "mp3"},
            "prompt": CONTEXT_PROMPT,
            "temperature": 0,
            # verbose_json also returns the detected language.
            "response_format": "verbose_json",
        }
        resp = await self._post(payload)
        if resp.status_code == 400:
            # Some models reject verbose_json or prompts: retry with the basics.
            log.info("Retrying transcription without extras: %s", resp.text[:200])
            payload.pop("response_format")
            payload.pop("prompt")
            resp = await self._post(payload)
        if resp.status_code != 200:
            raise TranscriptionError(f"OpenRouter returned {resp.status_code}: {resp.text[:300]}")
        try:
            data = resp.json()
        except ValueError as exc:
            raise TranscriptionError(f"Unexpected OpenRouter reply: {resp.text[:300]}") from exc
        text = str(data.get("text") or "").strip()
        if not text:
            raise TranscriptionError("Empty transcript (silent or unclear audio?)")
        return Transcript(text, normalize_language(data.get("language")))
