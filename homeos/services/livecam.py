"""Multi-Stream Live Grounding Hub for Habernthal HomeOS.

Provides:
1. Direct zero-chrome local-proxied HLS video channels (San Diego Zoo Penguin Cove,
   Elephant Odyssey, Panda Ridge, Tiger Trail, and Heidelberg Altstadt) served over
   local Gigabit LAN at /api/livecam/{cam_id}/stream.m3u8 + /seg/{seg_id} with zero CORS.
2. Official public 24/7 YouTube Live embeds (Monterey Bay Aquarium Sea Nettles & Sea Otters,
   Sen 4K Earth from the ISS, and Tokyo Shibuya Scramble Crossing) with background
   live-ID validation.
3. Smart 'Follow the Light & Vibe' 3-window lineup choreography (Hero + 2 simultaneous
   Sidekick windows) so the 55" TV always feels alive — even on a dark German Friday evening.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import io
import json
import re
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

import av
import httpx
from PIL import Image

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
HEIDELCAM_REFERER = "https://www.heidelcam.com/"
HEIDELCAM_CONFIG_URL = (
    "https://cm.livespotting.com/v2/player/"
    "c61cba4f-68a3-488e-b2e4-ffb8e182794f/"
    "44c4b400-41c2-41da-88f0-2ee0073dbf1c/camera/"
    "6c97711d-daa8-4e47-8586-35e14a560691/config.js"
)
ALTE_BRUECKE_URL = "https://ww2.heidelberg.de/webcams/AlteBruecke/aktuell.jpg"


@dataclass
class LiveChannel:
    id: str
    title: str
    short: str
    place: str
    emoji: str
    kind: str  # "hls" | "youtube"
    tz: str
    hls_url: str = ""
    yt_id: str = ""
    yt_live_page: str = ""
    referer: str = ""
    vibe: str = "ambient"


CHANNEL_DEFS: list[LiveChannel] = [
    LiveChannel(
        id="jellyfish",
        title="Monterey Bay · Sea Nettles",
        short="Jellies",
        place="Monterey Bay, CA",
        emoji="🪼",
        kind="youtube",
        tz="America/Los_Angeles",
        yt_id="eQ_foBERmzA",
        vibe="glow",
    ),
    LiveChannel(
        id="tokyo",
        title="Tokyo · Shibuya Crossing",
        short="Shibuya",
        place="Tokyo, Japan",
        emoji="🗼",
        kind="youtube",
        tz="Asia/Tokyo",
        yt_id="dfVK7ld38Ys",
        vibe="city",
    ),
    LiveChannel(
        id="iss",
        title="Orbit · Earth from ISS 4K",
        short="ISS 4K",
        place="420 km Orbit",
        emoji="🛰️",
        kind="youtube",
        tz="UTC",
        yt_id="fO9e9jnhYK8",
        yt_live_page="https://www.youtube.com/@Sen/live",
        vibe="cosmos",
    ),
    LiveChannel(
        id="penguins",
        title="San Diego · Penguin Cove",
        short="Penguins",
        place="San Diego, CA",
        emoji="🐧",
        kind="hls",
        tz="America/Los_Angeles",
        hls_url="https://zssd-penguin.hls.camzonecdn.com/CamzoneStreams/zssd-penguin/Playlist.m3u8",
        vibe="wildlife",
    ),
    LiveChannel(
        id="elephants",
        title="San Diego · Elephant Odyssey",
        short="Elephants",
        place="San Diego, CA",
        emoji="🐘",
        kind="hls",
        tz="America/Los_Angeles",
        hls_url="https://elephants.hls.camzonecdn.com/CamzoneStreams/elephants/playlist.m3u8",
        vibe="wildlife",
    ),
    LiveChannel(
        id="panda",
        title="San Diego · Panda Ridge",
        short="Panda",
        place="San Diego, CA",
        emoji="🐼",
        kind="hls",
        tz="America/Los_Angeles",
        hls_url="https://zssd-panda2024.hls.camzonecdn.com/CamzoneStreams/zssd-panda2024/Playlist.m3u8",
        vibe="wildlife",
    ),
    LiveChannel(
        id="otters",
        title="Monterey Bay · Sea Otters",
        short="Otters",
        place="Monterey Bay, CA",
        emoji="🦦",
        kind="youtube",
        tz="America/Los_Angeles",
        yt_id="abbR-Ttd-cA",
        vibe="wildlife",
    ),
    LiveChannel(
        id="tiger",
        title="San Diego · Tiger Trail",
        short="Tiger",
        place="San Diego, CA",
        emoji="🐅",
        kind="hls",
        tz="America/Los_Angeles",
        hls_url="https://zssd-tiger.hls.camzonecdn.com/CamzoneStreams/zssd-tiger/Playlist.m3u8",
        vibe="wildlife",
    ),
    LiveChannel(
        id="heidelberg",
        title="Heidelberg · Altstadt",
        short="Heidelberg",
        place="Heidelberg, DE",
        emoji="🏰",
        kind="hls",
        tz="Europe/Berlin",
        referer=HEIDELCAM_REFERER,
        vibe="home",
    ),
]

CHANNELS_BY_ID: dict[str, LiveChannel] = {c.id: c for c in CHANNEL_DEFS}

# Curated multi-stream presets exposed in /app
PRESETS: list[dict[str, str]] = [
    {"id": "remix", "label": "Auto Remix", "emoji": "✨", "desc": "Follow-the-light 3-window world wall"},
    {"id": "wildlife", "label": "Sunny Zoo", "emoji": "🐧", "desc": "Penguins, Elephants & Panda (100% HLS)"},
    {"id": "cosmos", "label": "Night & Orbit", "emoji": "🛰️", "desc": "ISS 4K Earth, Tokyo Shibuya & Sea Nettles"},
]

VALID_CHANNEL_SETTINGS: set[str] = {p["id"] for p in PRESETS} | set(CHANNELS_BY_ID.keys())


@dataclass
class _HlsState:
    media_playlist_url: str = ""
    poster_url: str = ""
    resolved_at: float = 0.0
    poster_bytes: bytes = b""
    poster_at: float = 0.0
    live_frame_bytes: bytes = b""
    live_frame_at: float = 0.0
    frame_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    segments: OrderedDict[str, str] = field(default_factory=OrderedDict)


class LiveCamProxy:
    def __init__(self) -> None:
        self._client = httpx.AsyncClient(
            timeout=10.0,
            follow_redirects=True,
            headers={"User-Agent": UA},
        )
        self._hls: dict[str, _HlsState] = {c.id: _HlsState() for c in CHANNEL_DEFS if c.kind == "hls"}
        self._alte_bytes: bytes = b""
        self._alte_at: float = 0.0
        self._yt_ids: dict[str, str] = {c.id: c.yt_id for c in CHANNEL_DEFS if c.kind == "youtube"}
        self._yt_checked_at: float = 0.0

    def _headers_for(self, cam_id: str) -> dict[str, str]:
        ch = CHANNELS_BY_ID.get(cam_id)
        hdrs = {"User-Agent": UA}
        if ch and ch.referer:
            hdrs["Referer"] = ch.referer
        return hdrs

    async def refresh_youtube_ids_if_needed(self) -> None:
        """Quietly refresh dynamic YouTube /live channels every 2 hours."""
        now = time.monotonic()
        if self._yt_checked_at and (now - self._yt_checked_at) < 7200:
            return
        self._yt_checked_at = now
        for ch in CHANNEL_DEFS:
            if ch.kind != "youtube" or not ch.yt_live_page:
                continue
            try:
                resp = await self._client.get(
                    ch.yt_live_page,
                    cookies={"SOCS": "CAI"},
                    headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"},
                    timeout=6.0,
                )
                m = re.search(
                    r'<link rel="canonical" href="https://www\.youtube\.com/watch\?v=([A-Za-z0-9_-]{11})"',
                    resp.text,
                )
                if m:
                    self._yt_ids[ch.id] = m.group(1)
            except Exception:
                pass

    def _serialize_channel(self, cam_id: str, now_utc: dt.datetime) -> dict[str, Any]:
        ch = CHANNELS_BY_ID[cam_id]
        try:
            loc = now_utc.astimezone(ZoneInfo(ch.tz))
            local_time = loc.strftime("%H:%M")
        except Exception:
            local_time = ""
        out: dict[str, Any] = {
            "id": ch.id,
            "title": ch.title,
            "short": ch.short,
            "place": ch.place,
            "emoji": ch.emoji,
            "kind": ch.kind,
            "tz": ch.tz,
            "local_time": local_time,
            "vibe": ch.vibe,
        }
        if ch.kind == "hls":
            out["stream_url"] = f"/api/livecam/{ch.id}/stream.m3u8"
            out["frame_url"] = f"/api/livecam/{ch.id}/live.jpg"
            out["poster_url"] = (
                "/api/livecam/heidelberg/poster.jpg" if ch.id == "heidelberg" else f"/api/livecam/{ch.id}/live.jpg"
            )
        else:
            vid = self._yt_ids.get(ch.id, ch.yt_id)
            out["youtube_id"] = vid
            out["embed_url"] = (
                f"https://www.youtube.com/embed/{vid}"
                "?autoplay=1&mute=1&controls=0&playsinline=1&rel=0"
                "&modestbranding=1&iv_load_policy=3&disablekb=1&fs=0"
            )
        return out

    def build_live_payload(self, selected: str, *, is_day_local: bool) -> dict[str, Any]:
        """Build the 3-window live grounding lineup + selector catalog.

        Guarantees at most 1 YouTube embed on screen at a time (paired with 2 direct
        local-proxied HLS streams) so Android TV WebView never pauses a second YouTube player.
        """
        mode = selected if selected in VALID_CHANNEL_SETTINGS else "remix"
        now_utc = dt.datetime.now(dt.timezone.utc)

        if mode == "remix":
            if is_day_local:
                picks = ["heidelberg", "penguins", "elephants"]
            else:
                picks = ["jellyfish", "penguins", "elephants"]
        elif mode == "wildlife":
            picks = ["penguins", "elephants", "panda"]
        elif mode == "cosmos":
            picks = ["iss", "penguins", "panda"]
        else:
            # Specific hero channel chosen — pair with 2 direct local HLS sidekicks
            hls_pool = ["penguins", "elephants", "panda", "tiger"]
            if is_day_local and mode != "heidelberg":
                hls_pool.insert(0, "heidelberg")
            pair = [c for c in hls_pool if c != mode][:2]
            picks = [mode, *pair]

        active = [self._serialize_channel(cid, now_utc) for cid in picks]
        catalog = [self._serialize_channel(c.id, now_utc) for c in CHANNEL_DEFS]
        return {
            "selected": mode,
            "hero": active[0],
            "sidekicks": active[1:3],
            "active": active,
            "presets": PRESETS,
            "channels": catalog,
        }

    async def _ensure_hls_channel(self, cam_id: str, force: bool = False) -> _HlsState:
        ch = CHANNELS_BY_ID.get(cam_id)
        if not ch or ch.kind != "hls":
            raise KeyError(f"Unknown HLS channel: {cam_id}")
        st = self._hls[cam_id]
        now = time.monotonic()
        ttl = 3000 if cam_id == "heidelberg" else 1800
        if not force and st.media_playlist_url and (now - st.resolved_at) < ttl:
            return st

        hdrs = self._headers_for(cam_id)
        if cam_id == "heidelberg":
            resp = await self._client.get(HEIDELCAM_CONFIG_URL, headers=hdrs)
            resp.raise_for_status()
            m = re.search(r"var\s+playerConfig\s*=\s*(\{.*\})", resp.text, re.S)
            if not m:
                raise RuntimeError("Unexpected Heidelcam config format")
            cfg = json.loads(m.group(1).rstrip("; \n\r"))
            st.poster_url = cfg.get("poster", "")
            sources = cfg.get("sources") or []
            master_url = sources[0]["src"] if sources else ""
        else:
            master_url = ch.hls_url

        if master_url:
            mresp = await self._client.get(master_url, headers=hdrs)
            mresp.raise_for_status()
            sub_lines = [ln.strip() for ln in mresp.text.splitlines() if ln.strip() and not ln.startswith("#")]
            if sub_lines:
                # If master already lists segments (.ts), use master directly; else follow sub-playlist
                if any(s.split("?", 1)[0].endswith((".ts", ".m4s")) for s in sub_lines):
                    st.media_playlist_url = str(mresp.url)
                else:
                    st.media_playlist_url = urljoin(str(mresp.url), sub_lines[0])
        st.resolved_at = now
        return st

    async def get_poster(self, cam_id: str = "heidelberg") -> bytes:
        st = await self._ensure_hls_channel(cam_id)
        now = time.monotonic()
        if st.poster_bytes and (now - st.poster_at) < 45:
            return st.poster_bytes
        if not st.poster_url:
            raise RuntimeError(f"No poster URL for {cam_id}")
        hdrs = self._headers_for(cam_id)
        resp = await self._client.get(st.poster_url, headers=hdrs)
        if resp.status_code in (401, 403):
            st = await self._ensure_hls_channel(cam_id, force=True)
            resp = await self._client.get(st.poster_url, headers=hdrs)
        resp.raise_for_status()
        st.poster_bytes = resp.content
        st.poster_at = now
        return st.poster_bytes

    async def get_media_playlist(self, cam_id: str = "heidelberg") -> str:
        st = await self._ensure_hls_channel(cam_id)
        if not st.media_playlist_url:
            raise RuntimeError(f"No HLS playlist available for {cam_id}")
        hdrs = self._headers_for(cam_id)
        resp = await self._client.get(st.media_playlist_url, headers=hdrs)
        if resp.status_code in (401, 403, 404):
            st = await self._ensure_hls_channel(cam_id, force=True)
            resp = await self._client.get(st.media_playlist_url, headers=hdrs)
        resp.raise_for_status()

        out_lines: list[str] = []
        base_url = str(resp.url)
        for raw_line in resp.text.splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                out_lines.append(line)
                continue
            full_url = urljoin(base_url, line)
            seg_name = line.split("?", 1)[0].rsplit("/", 1)[-1]
            seg_id = re.sub(r"[^A-Za-z0-9._-]", "", seg_name)
            st.segments[seg_id] = full_url
            while len(st.segments) > 36:
                st.segments.popitem(last=False)
            out_lines.append(f"/api/livecam/{cam_id}/seg/{seg_id}")
        return "\n".join(out_lines) + "\n"

    async def get_segment(self, seg_id: str, cam_id: str = "heidelberg") -> bytes | None:
        st = self._hls.get(cam_id)
        if not st:
            return None
        url = st.segments.get(seg_id)
        if not url:
            return None
        resp = await self._client.get(url, headers=self._headers_for(cam_id))
        if resp.status_code != 200:
            return None
        return resp.content

    @staticmethod
    def _decode_ts_to_jpeg(ts_bytes: bytes) -> bytes:
        with av.open(io.BytesIO(ts_bytes)) as container:
            frame = next(container.decode(video=0))
            im = frame.to_image()
            if im.width > 720:
                im = im.resize((720, int(im.height * 720 / im.width)), Image.Resampling.BILINEAR)
            buf = io.BytesIO()
            im.save(buf, format="JPEG", quality=82)
            return buf.getvalue()

    async def get_live_frame(self, cam_id: str) -> bytes:
        """Return a fresh live JPEG frame decoded from the newest HLS segment (cached 3.5s)."""
        st = await self._ensure_hls_channel(cam_id)
        now = time.monotonic()
        if st.live_frame_bytes and (now - st.live_frame_at) < 3.5:
            return st.live_frame_bytes

        async with st.frame_lock:
            now = time.monotonic()
            if st.live_frame_bytes and (now - st.live_frame_at) < 3.5:
                return st.live_frame_bytes
            hdrs = self._headers_for(cam_id)
            resp = await self._client.get(st.media_playlist_url, headers=hdrs)
            if resp.status_code in (401, 403, 404):
                st = await self._ensure_hls_channel(cam_id, force=True)
                resp = await self._client.get(st.media_playlist_url, headers=hdrs)
            resp.raise_for_status()
            seg_lines = [ln.strip() for ln in resp.text.splitlines() if ln.strip() and not ln.startswith("#")]
            if not seg_lines:
                if st.live_frame_bytes:
                    return st.live_frame_bytes
                raise RuntimeError(f"No segments in playlist for {cam_id}")
            seg_url = urljoin(str(resp.url), seg_lines[-1])
            sresp = await self._client.get(seg_url, headers=hdrs)
            sresp.raise_for_status()
            jpg = await asyncio.to_thread(self._decode_ts_to_jpeg, sresp.content)
            st.live_frame_bytes = jpg
            st.live_frame_at = time.monotonic()
            return jpg

    async def get_alte_bruecke(self) -> bytes:
        now = time.monotonic()
        if self._alte_bytes and (now - self._alte_at) < 30:
            return self._alte_bytes
        resp = await self._client.get(ALTE_BRUECKE_URL, headers={"User-Agent": UA})
        resp.raise_for_status()
        self._alte_bytes = resp.content
        self._alte_at = now
        return self._alte_bytes
