#!/usr/bin/env python3
"""
Shows the video count, storage size and total duration of the cameras set to True in
CAMERAS below. Asks nothing, takes no arguments:

    python scripts/video_stats.py

Only videos inside those camera folders are included, so data/_temp and videos lying
directly in data/ are left out. A camera whose folder doesn't exist in data/ is shown
as "UNAVAILABLE" and adds nothing to the totals.

Sizes use 1 KB = 1024 bytes. Durations are read with ffprobe, which must be on PATH.
"""

import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

# =============================== CAMERAS ================================
# "exact folder name inside data/": True to include it, False to leave it out

CAMERAS = {
    "ch1": True,
    "ch2": True,
    "ch6": True,
    "ch7": True,
}

# ========================================================================

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
VIDEO_EXTENSIONS = {".mp4", ".mkv", ".avi", ".mov"}


def find_videos(folder):
    return [
        p
        for p in folder.rglob("*")
        if p.suffix.lower() in VIDEO_EXTENSIONS and p.is_file()
    ]


def get_duration(path):
    """Length of the video in seconds, or None if ffprobe can't read it."""
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=nw=1:nk=1",
            str(path),
        ],
        capture_output=True,
        text=True,
    )
    try:
        return float(result.stdout)
    except ValueError:
        return None


def format_size(size):
    if size < 1024:
        return f"{size} B"
    for unit in ("KB", "MB", "GB", "TB"):
        size /= 1024
        if size < 1024 or unit == "TB":
            return f"{size:.2f} {unit}"


def format_duration(seconds):
    minutes, seconds = divmod(round(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}h {minutes:02}m {seconds:02}s"
    if minutes:
        return f"{minutes}m {seconds:02}s"
    return f"{seconds}s"


def print_row(name, count, size, duration):
    print(f"{name:<25} {count:>8} {size:>12} {duration:>14}")


def main():
    if not DATA_DIR.is_dir():
        sys.exit(f"Data folder not found: {DATA_DIR}")
    if not shutil.which("ffprobe"):
        sys.exit("ffprobe not found on PATH (it is installed with ffmpeg)")

    selected = [name for name, wanted in CAMERAS.items() if wanted]
    existing = {p.name for p in DATA_DIR.iterdir() if p.is_dir()}

    total_count = total_size = total_duration = 0
    unreadable = []
    print_row("Channel", "Count", "Size", "Duration")
    with ThreadPoolExecutor() as pool:
        for name in selected:
            if name not in existing:
                print(f"{name:<25} {'UNAVAILABLE':^36}".rstrip())
                continue
            videos = find_videos(DATA_DIR / name)
            size = sum(p.stat().st_size for p in videos)
            duration = 0
            for video, seconds in zip(videos, pool.map(get_duration, videos)):
                if seconds is None:
                    unreadable.append(video)
                else:
                    duration += seconds
            total_count += len(videos)
            total_size += size
            total_duration += duration
            print_row(name, len(videos), format_size(size), format_duration(duration))
    print_row(
        "Total",
        total_count,
        format_size(total_size),
        format_duration(total_duration),
    )

    if unreadable:
        print("\nNot included in duration (ffprobe could not read):", file=sys.stderr)
        for video in unreadable:
            print(f"  {video.relative_to(DATA_DIR)}", file=sys.stderr)


if __name__ == "__main__":
    main()
