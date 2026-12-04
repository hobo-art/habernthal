"""Live local visual camera proxy for Habernthal HomeOS.

Streams live 720p H.264 HLS video + live JPEG snapshots of Heidelberg Altstadt
(Heiliggeistkirche, Jesuitenkirche, Neckar, Heiligenberg) from Heidelcam / Livespotting,
auto-refreshing upstream session tokens cleanly on habernthal so the TV and phones play
smooth, zero-CORS live video over local Gigabit LAN.
"""
from __future__ import annotations

import json
import re
import time
from collections import OrderedDict
from urllib.parse import urljoin

import httpx

UA = "Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0"
HEIDELCAM_REFERER = "https://www.heidelcam.com/"
HEIDELCAM_CONFIG_URL = (
    "https://cm.livespotting.com/v2/player/"
    "c61cba4f-68a3-488e-b2e4-ffb8e182794f/"
    "44c4b400-41c2-41da-88f0-2ee0073dbf1c/camera/"
    "6c97711d-daa8-4e47-8586-35e14a560691/config.js"
)
ALTE_BRUECKE_URL = "https://ww2.heidelberg.de/webcams/AlteBruecke/aktuell.jpg"


class LiveCamProxy:
    def __init__(self) -> None:
        self._client = httpx.AsyncClient(
            timeout=10.0,
            follow_redirects=True,
            headers={"User-Agent": UA, "Referer": HEIDELCAM_REFERER},
        )
        self._poster_url: str = ""
        self._media_playlist_url: str = ""
        self._config_at: float = 0.0

        self._poster_bytes: bytes = b""
        self._poster_at: float = 0.0

        self._alte_bytes: bytes = b""
        self._alte_at: float = 0.0

        self._segments: OrderedDict[str, str] = OrderedDict()

    async def _ensure_config(self, force: bool = False) -> None:
        now = time.monotonic()
        if not force and self._media_playlist_url and (now - self._config_at) < 3600:
            return
        resp = await self._client.get(HEIDELCAM_CONFIG_URL)
        resp.raise_for_status()
        m = re.search(r"var\s+playerConfig\s*=\s*(\{.*\})", resp.text, re.S)
        if not m:
            raise RuntimeError("Unexpected Heidelcam config format")
        cfg = json.loads(m.group(1).rstrip("; \n\r"))
        self._poster_url = cfg.get("poster", "")
        sources = cfg.get("sources") or []
        master_url = sources[0]["src"] if sources else ""
        if master_url:
            mresp = await self._client.get(master_url)
            mresp.raise_for_status()
            sub_lines = [ln.strip() for ln in mresp.text.splitlines() if ln.strip() and not ln.startswith("#")]
            if sub_lines:
                self._media_playlist_url = urljoin(master_url, sub_lines[0])
        self._config_at = now

    async def get_poster(self) -> bytes:
        now = time.monotonic()
        if self._poster_bytes and (now - self._poster_at) < 45:
            return self._poster_bytes
        await self._ensure_config()
        if not self._poster_url:
            raise RuntimeError("No poster URL available")
        resp = await self._client.get(self._poster_url)
        if resp.status_code in (401, 403):
            await self._ensure_config(force=True)
            resp = await self._client.get(self._poster_url)
        resp.raise_for_status()
        self._poster_bytes = resp.content
        self._poster_at = now
        return self._poster_bytes

    async def get_media_playlist(self) -> str:
        await self._ensure_config()
        if not self._media_playlist_url:
            raise RuntimeError("No HLS playlist available")
        resp = await self._client.get(self._media_playlist_url)
        if resp.status_code in (401, 403, 404):
            await self._ensure_config(force=True)
            resp = await self._client.get(self._media_playlist_url)
        resp.raise_for_status()

        out_lines: list[str] = []
        for raw_line in resp.text.splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                out_lines.append(line)
                continue
            full_url = urljoin(self._media_playlist_url, line)
            seg_name = line.split("?", 1)[0].rsplit("/", 1)[-1]
            # Sanitize segment ID to alphanumeric/underscore/dot
            seg_id = re.sub(r"[^A-Za-z0-9._-]", "", seg_name)
            self._segments[seg_id] = full_url
            while len(self._segments) > 48:
                self._segments.popitem(last=False)
            out_lines.append(f"/api/livecam/heidelberg/seg/{seg_id}")
        return "\n".join(out_lines) + "\n"

    async def get_segment(self, seg_id: str) -> bytes | None:
        url = self._segments.get(seg_id)
        if not url:
            return None
        resp = await self._client.get(url)
        if resp.status_code != 200:
            return None
        return resp.content

    async def get_alte_bruecke(self) -> bytes:
        now = time.monotonic()
        if self._alte_bytes and (now - self._alte_at) < 30:
            return self._alte_bytes
        resp = await self._client.get(ALTE_BRUECKE_URL, headers={"User-Agent": UA})
        resp.raise_for_status()
        self._alte_bytes = resp.content
        self._alte_at = now
        return self._alte_bytes
