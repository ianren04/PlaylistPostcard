import argparse
import os
import sys
import textwrap
from dataclasses import dataclass
from typing import List, Optional, Tuple
from urllib.parse import parse_qs, urlparse

try:
    import requests
except Exception as exc:  # pragma: no cover - runtime import guard
    print("Missing dependency: requests. Install with: pip install -r requirements.txt", file=sys.stderr)
    raise

STANDARD_MM = (148, 100)
STANDARD_DPI = 300
STANDARD_PX = (1748, 1181)  # 148mm x 100mm at 300dpi
WALLPAPER_PX = (1080, 1920)


@dataclass
class PlaylistInfo:
    title: str
    creator: str
    song_count: int
    top_songs: List[str]
    tags: List[str]
    cover_url: Optional[str] = None


PALETTES = {
    "minimal": ("#F6F4F1", "#2E2E2E", "#D4CFC8"),
    "retro": ("#F5E6D3", "#3B2F2F", "#D06C4D"),
    "modern": ("#0F172A", "#E2E8F0", "#38BDF8"),
    "emotional": ("#1F2937", "#F9FAFB", "#F59E0B"),
}


def parse_playlist_id(url: str) -> Optional[str]:
    try:
        parsed = urlparse(url)
    except Exception:
        return None

    qs = parse_qs(parsed.query)
    if "id" in qs and qs["id"]:
        return qs["id"][0]

    # Fallback for URLs like /playlist/12345
    parts = [p for p in parsed.path.split("/") if p]
    for idx, part in enumerate(parts):
        if part == "playlist" and idx + 1 < len(parts):
            if parts[idx + 1].isdigit():
                return parts[idx + 1]
    return None


def fetch_playlist_info(playlist_id: str, timeout: int = 8) -> Optional[PlaylistInfo]:
    endpoints = [
        f"https://music.163.com/api/playlist/detail?id={playlist_id}",
        f"https://music.163.com/api/v6/playlist/detail?id={playlist_id}",
    ]
    headers = {
        "User-Agent": "Mozilla/5.0",
        "Referer": "https://music.163.com/",
    }

    for url in endpoints:
        try:
            resp = requests.get(url, headers=headers, timeout=timeout)
            if resp.status_code != 200:
                continue
            data = resp.json()
            if "playlist" not in data:
                continue

            playlist = data["playlist"]
            title = playlist.get("name", "Untitled Playlist")
            creator = (playlist.get("creator") or {}).get("nickname", "Unknown")
            song_count = int(playlist.get("trackCount") or 0)
            tags = playlist.get("tags") or []
            tracks = playlist.get("tracks") or []
            top_songs = []
            for track in tracks[:5]:
                name = track.get("name") or ""
                artists = track.get("artists") or track.get("ar") or []
                artist_name = ""
                if artists:
                    artist_name = artists[0].get("name") or ""
                if artist_name:
                    top_songs.append(f"{name} - {artist_name}")
                else:
                    top_songs.append(name)
            cover_url = playlist.get("coverImgUrl")

            return PlaylistInfo(
                title=title,
                creator=creator,
                song_count=song_count,
                top_songs=top_songs,
                tags=tags,
                cover_url=cover_url,
            )
        except Exception:
            continue

    return None


def mock_playlist_info() -> PlaylistInfo:
    return PlaylistInfo(
        title="Midnight City Drive",
        creator="Mock User",
        song_count=25,
        top_songs=[
            "Midnight City - M83",
            "Nightcall - Kavinsky",
            "After Dark - Mr. Kitty",
            "Intro - The xx",
            "Sunset Lover - Petit Biscuit",
        ],
        tags=["Electronic", "Chill", "Night"],
        cover_url=None,
    )


# Command line mode is removed, only AI generation mode is supported
# Please use the web interface instead
