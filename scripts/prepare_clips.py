#!/usr/bin/env python3
"""Download Flow TV clips and transcode them for the Pi Zero panel.

Run this on a regular computer, not on the Pi. Shuffle All is about a
thousand clips and the Zero is too slow to transcode them.

Examples:
  python scripts/prepare_clips.py --shuffle --out clips
  python scripts/prepare_clips.py --channel https://labs.google/flow/tv/channel/rebuilding --out clips
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from flow_tv import USER_AGENT, extract_stream_urls  # noqa: E402

CHANNELS_URL = "https://labs.google/flow/tv/channels"
SLUG_RE = re.compile(r'"slug"\s*:\s*"([a-z0-9-]+)"')
TRANSCODE = [
    "-vf",
    "scale=480:270:force_original_aspect_ratio=decrease,"
    "pad=480:320:(ow-iw)/2:(oh-ih)/2,setsar=1",
    "-c:v",
    "libx264",
    "-preset",
    "veryfast",
    "-profile:v",
    "baseline",
    "-level",
    "3.0",
    "-pix_fmt",
    "yuv420p",
    "-r",
    "24",
    "-b:v",
    "900k",
    "-maxrate",
    "1200k",
    "-bufsize",
    "1800k",
    "-an",
    "-movflags",
    "+faststart",
]


def fetch_text(url: str) -> str:
    response = requests.get(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "text/html"},
        timeout=30,
    )
    response.raise_for_status()
    return response.text


def channel_urls(index_url: str) -> list[str]:
    body = fetch_text(index_url).replace("\\/", "/").replace('\\"', '"')
    slugs = []
    seen: set[str] = set()
    for slug in SLUG_RE.findall(body):
        if slug not in seen:
            seen.add(slug)
            slugs.append(slug)
    if not slugs:
        raise RuntimeError(f"No channel slugs found at {index_url}")
    return [f"https://labs.google/flow/tv/channel/{slug}" for slug in slugs]


def clip_name(url: str) -> str:
    stem = Path(urlparse(url).path).stem
    safe = re.sub(r"[^A-Za-z0-9._-]+", "-", stem).strip("-")
    return f"{safe or 'clip'}-480.mp4"


def download(url: str, destination: Path) -> None:
    with requests.get(
        url,
        headers={"User-Agent": USER_AGENT},
        timeout=60,
        stream=True,
    ) as response:
        response.raise_for_status()
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open("wb") as handle:
            for chunk in response.iter_content(chunk_size=1024 * 256):
                if chunk:
                    handle.write(chunk)


def transcode(source: Path, destination: Path, ffmpeg: str) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    command = [ffmpeg, "-y", "-i", str(source), *TRANSCODE, str(destination)]
    subprocess.run(command, check=True)


def collect(pages: list[str]) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for page in pages:
        urls = extract_stream_urls(page)
        print(f"{page} -> {len(urls)} clip(s)")
        for url in urls:
            if url not in seen:
                seen.add(url)
                found.append(url)
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--shuffle", action="store_true", help="Every channel on the Flow TV index")
    target.add_argument("--channel", help="One channel page URL")
    parser.add_argument("--out", type=Path, default=Path("clips"))
    parser.add_argument("--limit", type=int, default=0, help="Stop after this many clips. 0 means all.")
    parser.add_argument("--dry-run", action="store_true", help="List clips without downloading")
    args = parser.parse_args()

    ffmpeg = shutil.which("ffmpeg")
    if not args.dry_run and not ffmpeg:
        print("ffmpeg is not on PATH.", file=sys.stderr)
        return 1

    pages = channel_urls(CHANNELS_URL) if args.shuffle else [args.channel]
    urls = collect(pages)
    if args.limit:
        urls = urls[: args.limit]
    print(f"{len(urls)} unique clip(s)")

    if args.dry_run:
        for url in urls:
            print(url)
        return 0

    args.out.mkdir(parents=True, exist_ok=True)
    for index, url in enumerate(urls, start=1):
        name = clip_name(url)
        destination = args.out / name
        if destination.exists() and destination.stat().st_size > 0:
            print(f"[{index}/{len(urls)}] skip {name}")
            continue
        print(f"[{index}/{len(urls)}] {name}")
        temporary = destination.with_suffix(".src.mp4")
        try:
            download(url, temporary)
            transcode(temporary, destination, ffmpeg)
        finally:
            temporary.unlink(missing_ok=True)
    print(f"Wrote clips to {args.out.resolve()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
