#!/usr/bin/env python3
"""Headless Google Flow TV player for Raspberry Pi Zero W + DPI framebuffer."""

from __future__ import annotations

import os
import random
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Iterable
from urllib.parse import urljoin, urlparse

import requests

# --- Configuration -----------------------------------------------------------
CHANNEL_URL = "https://labs.google/flow/tv/channels"
START_CLIP_ID = ""
SHUFFLE = True
AUDIO = "muted"  # "muted" or "enabled"
FALLBACK_DIR = Path.home() / "flow_clips"
NETWORK_WAIT_SECONDS = 90
REQUEST_TIMEOUT = 25
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux armv6l) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)

FULL_VIDEO_RE = re.compile(
    r'"fullVideo"\s*:\s*\{\s*"type"\s*:\s*"video"\s*,\s*"src"\s*:\s*"(https:[^"]+\.mp4)"',
    re.IGNORECASE,
)
SHORT_VIDEO_RE = re.compile(
    r'"shortVideo"\s*:\s*\{\s*"type"\s*:\s*"video"\s*,\s*"src"\s*:\s*"(https:[^"]+\.mp4)"',
    re.IGNORECASE,
)
VIDEO_SRC_RE = re.compile(
    r'"type"\s*:\s*"video"\s*,\s*"src"\s*:\s*"(https:[^"]+\.mp4)"',
    re.IGNORECASE,
)
MEDIA_URL_RE = re.compile(
    r'https:[^"\'\s>]+\.(?:mp4|m3u8)(?:\?[^"\'\s>]*)?',
    re.IGNORECASE,
)
ROLLOVER_HINT = re.compile(r"-rollover\.mp4(?:\?|$)", re.IGNORECASE)


def log(message: str) -> None:
    print(message, flush=True)


def wait_for_network(url: str, timeout: int = NETWORK_WAIT_SECONDS) -> bool:
    deadline = time.time() + timeout
    host = urlparse(url).hostname or "labs.google"
    probe = f"https://{host}/"
    while time.time() < deadline:
        try:
            requests.head(probe, timeout=8, allow_redirects=True)
            return True
        except requests.RequestException:
            time.sleep(3)
    return False


def unique(urls: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for url in urls:
        cleaned = url.replace("\\u0026", "&").replace("\\/", "/")
        if cleaned not in seen:
            seen.add(cleaned)
            ordered.append(cleaned)
    return ordered


def normalize_payload(body: str) -> str:
    # Flow TV embeds channel JSON inside Next.js flight data with escaped quotes.
    return (
        body.replace("\\u0026", "&")
        .replace("\\/", "/")
        .replace('\\"', '"')
    )


def extract_stream_urls(channel_url: str) -> list[str]:
    headers = {"User-Agent": USER_AGENT, "Accept": "text/html,application/json"}
    response = requests.get(channel_url, headers=headers, timeout=REQUEST_TIMEOUT)
    response.raise_for_status()
    body = normalize_payload(response.text)
    content_type = response.headers.get("Content-Type", "")

    urls: list[str] = []
    if "json" in content_type.lower() or body.lstrip().startswith(("{", "[")):
        urls.extend(MEDIA_URL_RE.findall(body))
    else:
        urls.extend(FULL_VIDEO_RE.findall(body))
        if not urls:
            urls.extend(SHORT_VIDEO_RE.findall(body))
        if not urls:
            urls.extend(VIDEO_SRC_RE.findall(body))
        if not urls:
            urls.extend(
                url
                for url in MEDIA_URL_RE.findall(body)
                if not ROLLOVER_HINT.search(url)
            )

    resolved = [urljoin(channel_url, url) for url in unique(urls)]
    playable = [
        url
        for url in resolved
        if url.lower().split("?", 1)[0].endswith((".mp4", ".m3u8"))
        and "/channelThumbnails/" not in url
        and "/uploads/image/" not in url
    ]
    return playable


def local_fallback_clips() -> list[str]:
    if not FALLBACK_DIR.is_dir():
        return []
    optimized = sorted(
        str(path)
        for path in FALLBACK_DIR.iterdir()
        if path.is_file() and path.name.lower().endswith("-480.mp4")
    )
    if optimized:
        return optimized
    clips = sorted(
        str(path)
        for path in FALLBACK_DIR.iterdir()
        if path.is_file() and path.suffix.lower() == ".mp4"
    )
    return clips


def wait_for_display(timeout: int = 90) -> None:
    deadline = time.time() + timeout
    fb = Path("/dev/fb0")
    while time.time() < deadline:
        if fb.exists() and os.access(fb, os.W_OK):
            log("Framebuffer is ready.")
            return
        time.sleep(2)
    log("Framebuffer did not become ready in time; trying playback anyway.")


def ffmpeg_command(source: str, hwdec: bool = True) -> list[str]:
    cmd = [
        "ffmpeg",
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-re",
    ]
    if source.startswith("http://") or source.startswith("https://"):
        cmd.extend(["-headers", f"User-Agent: {USER_AGENT}\r\n"])
    if hwdec:
        cmd.extend(["-c:v", "h264_mmal"])
    cmd.extend(["-i", source])
    if AUDIO.strip().lower() != "enabled":
        cmd.append("-an")
    cmd.extend(["-pix_fmt", "bgra", "-f", "fbdev", "/dev/fb0"])
    return cmd


def play(playlist: list[str]) -> int:
    log(f"Launching framebuffer playback for {len(playlist)} item(s)")
    while True:
        order = list(playlist)
        if SHUFFLE:
            random.shuffle(order)
            log(f"Shuffled {len(order)} clip(s)")
        for source in order:
            log(f"Playing {source}")
            completed = subprocess.run(ffmpeg_command(source, hwdec=True), check=False)
            if completed.returncode != 0:
                log("MMAL playback failed; retrying with software decode.")
                completed = subprocess.run(
                    ffmpeg_command(source, hwdec=False), check=False
                )
            if completed.returncode != 0:
                log(f"Playback failed for {source} (exit {completed.returncode})")
                time.sleep(2)
    return 0


def main() -> int:
    FALLBACK_DIR.mkdir(parents=True, exist_ok=True)
    log(f"Flow TV player starting. Channel: {CHANNEL_URL}")
    log(f"Audio: {AUDIO}. Fallback folder: {FALLBACK_DIR}")

    wait_for_display()
    online = wait_for_network(CHANNEL_URL)
    if not online:
        log("Wi-Fi/network not ready yet; trying remote fetch anyway.")

    # Prefer locally optimized clips. The panel is 480x320, and the Pi Zero W
    # struggles with streamed 1080p files even when hardware decode is enabled.
    playlist = local_fallback_clips()
    if playlist:
        log(f"Using {len(playlist)} local clip(s) from {FALLBACK_DIR}")
    else:
        try:
            playlist = extract_stream_urls(CHANNEL_URL)
            if playlist:
                log(f"Extracted {len(playlist)} remote stream URL(s):")
                for url in playlist:
                    log(f"  {url}")
            else:
                log(
                    "No direct .mp4/.m3u8 URLs found in the channel response. "
                    "Open the channel in a desktop browser, copy the Network/XHR "
                    "media endpoint that returns JSON or playlist data, and paste "
                    "that URL into CHANNEL_URL."
                )
        except requests.RequestException as exc:
            log(f"Remote extraction failed: {exc}")

    if not playlist:
        log(
            "Nothing to play. Add .mp4 files to "
            f"{FALLBACK_DIR} or restore network access to the channel."
        )
        return 1

    return play(playlist)


if __name__ == "__main__":
    sys.exit(main())
