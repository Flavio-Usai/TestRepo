# Claude Inbox Telegram Bot

A private Telegram bot that saves voice memos, text, forwarded messages,
photos and links as Markdown notes in the **Claude Inbox** Google Drive folder.

- Only your Telegram user ID is accepted; everyone else is ignored silently.
- Voice and audio are transcribed via **OpenRouter**'s speech-to-text API
  (default model `elevenlabs/scribe-v2`, language auto-detected; change
  `TRANSCRIBE_MODEL` to try another). In a test with a mixed Italian/German
  memo, Scribe v2 was the only model that kept both languages word for word;
  Whisper large-v3 translated the Italian part into German.
  The original audio is kept.
- Files reach Drive through a small **Google Apps Script** web app in your own
  Google account, so no Google Cloud project is needed.

## How a note looks

`Claude Inbox/2026-11-28_143205_car.md` (attachments share the name:
`..._car_audio.ogg`, `..._car_1.jpg`)

```
---
created: 2026-11-28T14:32:05+01:00
type: voice
tag: car
language: de
attachments: [2026-11-28_143205_car_audio.ogg]
---

car Polo inspection booked
```

Tags: if the first word is a known tag (`KNOWN_TAGS`, default
`work,car,film,health,trip`) it becomes the tag; `#anything` in the text also
works. Photo albums become one note with `_1.jpg`, `_2.jpg`, ...

## Setup

### 1. Telegram
1. In Telegram, message **@BotFather**, send `/newbot`, copy the token.
2. Message **@userinfobot** to get your numeric user ID.

### 2. OpenRouter
Create an API key at openrouter.ai (Keys) and add a few dollars of credit.
A one-minute memo costs about 0.4 cents with Scribe v2. If your account has
Zero Data Retention turned on, some models (e.g. OpenAI's) are unavailable;
Scribe v2 works with it.

### 3. Apps Script (Drive access)
1. Open script.google.com > **New project**. Name it "Claude Inbox".
2. Replace the contents of `Code.gs` with [`apps_script/Code.gs`](apps_script/Code.gs).
3. Make a long random secret (for example `openssl rand -hex 32`).
   **Project Settings** (gear icon) > **Script Properties** > add
   `SECRET` = that value.
4. **Deploy > New deployment** > gear > **Web app**.
   *Execute as:* **Me**. *Who has access:* **Anyone**. Click **Deploy**.
5. Approve the permission prompt (choose your account; if Google warns the app
   is unverified, click *Advanced* > *Go to Claude Inbox*; it is your own script).
6. Copy the **Web app URL** (ends in `/exec`). Opening it in a browser should
   show `"status":"Claude Inbox endpoint is running"`.

"Anyone" only means the URL can be called without a Google login; every upload
must carry the secret, and the script only writes into the Claude Inbox folder.
If you change the script later, use **Deploy > Manage deployments > Edit >
New version** so the URL stays the same.

### 4. Settings
Copy `.env.example` to `.env` and fill in the values. `.env` is never
committed.

## Run

Locally (needs Python 3.12+ and ffmpeg):

```
pip install -r requirements-dev.txt
pytest
set -a; . ./.env; set +a
python -m inbox_bot.main
```

With Docker (recommended on the server):

```
docker compose up -d --build
docker compose logs -f
```

`restart: unless-stopped` brings the bot back after crashes and reboots.

## Deploy on Hetzner (≈4 €/month)
1. Create the smallest Cloud server (Ubuntu, x86 or Arm) with your SSH key.
2. `ssh root@<ip>`, then `curl -fsSL https://get.docker.com | sh`.
3. `git clone` this repository, `cd telegram-inbox-bot`, create `.env`.
4. `docker compose up -d --build`, then send the bot a test memo.

## Not in v1
Claude replies in Telegram, multiple users, editing notes from Telegram.
Moving notes to `Claude Inbox/Processed` is done by Claude, not the bot.
