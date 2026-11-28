"""Telegram bot entry point: python -m inbox_bot.main"""

from __future__ import annotations

import asyncio
import logging
from collections import OrderedDict

import httpx
from telegram import Message, Update
from telegram.ext import Application, ContextTypes, MessageHandler, filters

from .capture import build_note
from .config import Config
from .drive import DriveUploader, LocalUploader, UploadError, UploadFile
from .links import fetch_title
from .notes import file_stem, render, summary
from .transcribe import Transcriber

log = logging.getLogger("inbox_bot")

ALBUM_WAIT_SECONDS = 2.0


class InboxBot:
    def __init__(self, config: Config):
        self.config = config
        self.http = httpx.AsyncClient(timeout=30)
        self.transcriber = Transcriber(config.openrouter_api_key, config.transcribe_model)
        if config.local_inbox_dir:
            log.warning("TEST MODE: saving notes to %s, not Drive", config.local_inbox_dir)
            self.uploader = LocalUploader(config.local_inbox_dir)
        else:
            self.uploader = DriveUploader(
                config.apps_script_url, config.apps_script_secret, config.drive_folder_id
            )
        self._albums: dict[str, list[Message]] = {}
        self._used_stems: OrderedDict[str, None] = OrderedDict()
        self._lock = asyncio.Lock()

    def unique_stem(self, stem: str) -> str:
        """Avoid two notes sharing a name when sent in the same second."""
        candidate, n = stem, 1
        while candidate in self._used_stems:
            n += 1
            candidate = f"{stem}-{n}"
        self._used_stems[candidate] = None
        while len(self._used_stems) > 500:
            self._used_stems.popitem(last=False)
        return candidate

    async def on_message(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        message = update.effective_message
        if message is None:
            return
        group = message.media_group_id
        if not group:
            await self.save(context, [message])
            return
        # Albums arrive as separate messages: collect them, then save once.
        if group in self._albums:
            self._albums[group].append(message)
            return
        self._albums[group] = [message]
        await asyncio.sleep(ALBUM_WAIT_SECONDS)
        await self.save(context, self._albums.pop(group))

    async def save(self, context: ContextTypes.DEFAULT_TYPE, messages: list[Message]) -> None:
        first = messages[0]

        async def download(file_id: str) -> bytes:
            tg_file = await context.bot.get_file(file_id)
            return bytes(await tg_file.download_as_bytearray())

        try:
            note, warnings = await build_note(
                sorted(messages, key=lambda m: m.message_id),
                tz=self.config.timezone,
                known_tags=self.config.known_tags,
                download=download,
                transcribe=self.transcriber.transcribe,
                fetch_title=lambda url: fetch_title(self.http, url),
            )
        except ValueError:
            await first.reply_text("Not saved: this message type is not supported yet.")
            return
        except Exception:
            log.exception("Could not read message %s", first.message_id)
            await first.reply_text("Error: could not read this message. Please try again.")
            return

        async with self._lock:
            stem = self.unique_stem(file_stem(note))
        files = [UploadFile(f"{stem}.md", "text/markdown", render(note, stem).encode("utf-8"))]
        files += [UploadFile(a.filename(stem), a.mime_type, a.data) for a in note.attachments]
        try:
            await self.uploader.upload(files)
        except UploadError as exc:
            log.error("Upload failed for %s: %s", stem, exc)
            await first.reply_text(f"Error: not saved to Drive. {exc}")
            return
        except Exception:
            log.exception("Upload failed for %s", stem)
            await first.reply_text("Error: not saved to Drive. Please try again.")
            return

        reply = f"Saved: {summary(note)}"
        if warnings:
            reply += "\n⚠️ " + "; ".join(warnings)
        await first.reply_text(reply)
        log.info("Saved %s (%d file(s))", stem, len(files))

    async def on_error(self, update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
        log.error("Unhandled error", exc_info=context.error)


def build_application(config: Config) -> Application:
    bot = InboxBot(config)
    app = Application.builder().token(config.telegram_token).concurrent_updates(True).build()
    only_me = filters.User(user_id=config.allowed_user_id) & filters.ChatType.PRIVATE
    # Messages from anyone else match no handler and are silently ignored.
    app.add_handler(MessageHandler(only_me & ~filters.COMMAND, bot.on_message))
    app.add_handler(
        MessageHandler(
            only_me & filters.COMMAND,
            lambda u, c: u.effective_message.reply_text(
                "Send me a voice memo, text, photo, link or forwarded message and I'll save it."
            ),
        )
    )
    app.add_error_handler(bot.on_error)
    return app


def main() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)  # hides the bot token in URLs
    config = Config.from_env()
    log.info("Starting; accepting messages from user %s only", config.allowed_user_id)
    build_application(config).run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
