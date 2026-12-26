#!/usr/bin/env python3
"""
Counts the videos of the cameras set to True in CAMERAS below. Asks nothing, takes
no arguments:

    python scripts/count_videos.py

Only videos inside those camera folders are counted, so data/_temp and videos lying
directly in data/ are left out. A camera whose folder doesn't exist in data/ is shown
as "UNAVAILABLE" and adds nothing to the total.
"""

import sys
from pathlib import Path

# =============================== CAMERAS ================================
# "exact folder name inside data/": True to count it, False to leave it out

CAMERAS = {
    "ch1": True,
    "ch2": True,
    "ch6": True,
    "ch7": True,
}

# ========================================================================

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
VIDEO_EXTENSIONS = {".mp4", ".mkv", ".avi", ".mov"}


def count_videos(folder):
    return sum(
        1
        for p in folder.rglob("*")
        if p.suffix.lower() in VIDEO_EXTENSIONS and p.is_file()
    )


def main():
    if not DATA_DIR.is_dir():
        sys.exit(f"Data folder not found: {DATA_DIR}")

    selected = [name for name, wanted in CAMERAS.items() if wanted]
    existing = {p.name for p in DATA_DIR.iterdir() if p.is_dir()}

    total = 0
    for name in selected:
        if name not in existing:
            print(f"{name:<25} {'UNAVAILABLE':>11}")
            continue
        count = count_videos(DATA_DIR / name)
        total += count
        print(f"{name:<25} {count:>11}")
    print(f"{'Total':<25} {total:>11}")


if __name__ == "__main__":
    main()
