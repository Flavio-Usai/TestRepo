"""Speech-to-text through OpenRouter, using an audio-capable chat model."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import re
from dataclasses import dataclass

import httpx

log = logging.getLogger(__name__)

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"

PROMPT = (
    "Transcribe this voice memo exactly as spoken. The speaker may use Italian, "
    "German or English, and may switch language mid-sentence: keep every word "
    "in the language it was spoken, do not translate, do not summarise. "
    "Add normal punctuation. Reply with JSON only, no code fences, in this form: "
    '{"language": "<main ISO 639-1 code, or a comma list like it,de if mixed>", '
    '"transcript": "<the transcript>"}'
)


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


def parse_reply(content: str) -> Transcript:
    """Read the model's JSON reply, tolerating code fences or stray text."""
    text = content.strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    if fenced:
        text = fenced.group(1).strip()
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        try:
            data = json.loads(text[start : end + 1])
            transcript = str(data.get("transcript", "")).strip()
            language = str(data.get("language") or "").strip().lower() or None
            if transcript:
                return Transcript(transcript, language)
        except json.JSONDecodeError:
            pass
    # The model ignored the format: keep its whole answer as the transcript.
    return Transcript(content.strip(), None)


class Transcriber:
    def __init__(self, api_key: str, model: str, client: httpx.AsyncClient | None = None):
        self.api_key = api_key
        self.model = model
        self.client = client or httpx.AsyncClient(timeout=120)

    async def transcribe(self, audio: bytes) -> Transcript:
        mp3 = await to_mp3(audio)
        payload = {
            "model": self.model,
            "temperature": 0,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": PROMPT},
                        {
                            "type": "input_audio",
                            "input_audio": {
                                "data": base64.b64encode(mp3).decode("ascii"),
                                "format": "mp3",
                            },
                        },
                    ],
                }
            ],
        }
        headers = {"Authorization": f"Bearer {self.api_key}", "X-Title": "Claude Inbox Bot"}
        try:
            resp = await self.client.post(OPENROUTER_URL, json=payload, headers=headers)
        except httpx.HTTPError as exc:
            raise TranscriptionError(f"OpenRouter request failed: {exc}") from exc
        if resp.status_code != 200:
            raise TranscriptionError(f"OpenRouter returned {resp.status_code}: {resp.text[:300]}")
        try:
            content = resp.json()["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise TranscriptionError(f"Unexpected OpenRouter reply: {resp.text[:300]}") from exc
        if isinstance(content, list):  # some providers return content parts
            content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
        if not content or not str(content).strip():
            raise TranscriptionError("OpenRouter returned an empty transcript")
        return parse_reply(str(content))
