"""Uploads files to Google Drive through the Apps Script web app."""

from __future__ import annotations

import base64
import os
from dataclasses import dataclass

import httpx


class UploadError(RuntimeError):
    pass


@dataclass
class UploadFile:
    name: str
    mime_type: str
    data: bytes


class DriveUploader:
    def __init__(self, url: str, secret: str, folder_id: str, client: httpx.AsyncClient | None = None):
        self.url = url
        self.secret = secret
        self.folder_id = folder_id
        # Apps Script answers a POST with a redirect to the result page;
        # following it with GET is the documented behaviour.
        self.client = client or httpx.AsyncClient(timeout=120, follow_redirects=True)

    async def upload(self, files: list[UploadFile]) -> list[str]:
        """Save all files in the inbox folder; returns the final file names."""
        payload = {
            "secret": self.secret,
            "folderId": self.folder_id,
            "files": [
                {
                    "name": f.name,
                    "mimeType": f.mime_type,
                    "data": base64.b64encode(f.data).decode("ascii"),
                }
                for f in files
            ],
        }
        try:
            resp = await self.client.post(self.url, json=payload)
        except httpx.HTTPError as exc:
            raise UploadError(f"Could not reach Apps Script: {exc}") from exc
        try:
            data = resp.json()
        except ValueError as exc:
            # A login page instead of JSON means the web app is not deployed
            # with access "Anyone".
            raise UploadError(
                f"Apps Script did not return JSON (HTTP {resp.status_code}). "
                "Check the deployment URL and that access is set to 'Anyone'."
            ) from exc
        if not data.get("ok"):
            raise UploadError(f"Apps Script error: {data.get('error', 'unknown')}")
        return [f["name"] for f in data.get("files", [])]


class LocalUploader:
    """Test mode: writes files to a local folder instead of Drive."""

    def __init__(self, directory: str):
        self.directory = directory
        os.makedirs(directory, exist_ok=True)

    async def upload(self, files: list[UploadFile]) -> list[str]:
        for f in files:
            with open(os.path.join(self.directory, os.path.basename(f.name)), "wb") as out:
                out.write(f.data)
        return [f.name for f in files]
