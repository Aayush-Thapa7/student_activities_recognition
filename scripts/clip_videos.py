"""
remove_clips.py - keep only the useful time ranges of the videos in data/.

HOW IT WORKS
    1. In CLIPS_TO_KEEP below, list for each video the time ranges to KEEP
       (relative to the START of that video file). Everything else is cut out.
    2. Each kept range is saved as its own video in the SAME folder as the
       original. The kept parts are NOT joined, so each file name still matches
       the real clock time of its footage. Only the kept parts are encoded,
       which is much faster than re-encoding the whole video.
    3. Names follow the downloader's style: 09-45-03_11-00-00.mp4 with the
       ranges 00:00:00-00:05:00 and 00:09:00-END kept becomes
           09-45-03_09-50-03.mp4   (start -> 5 min)
           09-54-03_11-00-00.mp4   (9 min -> end)
    4. If the list of ranges is empty ([]), nothing is kept and the video is
       simply deleted.
    5. Once all parts were written and checked, the original file is deleted
       (set DELETE_ORIGINAL = False to keep it).

USAGE (from the project root)
    python scripts/remove_clips.py              # do it
    python scripts/remove_clips.py --dry-run    # only print what would happen

REQUIREMENTS
    ffmpeg and ffprobe on PATH (no Python packages needed).

TIMESTAMP FORMATS (relative to the start of the video file)
    "MM:SS"  "HH:MM:SS"  "HH:MM:SS.mmm"  plain seconds (90 or 12.5)
    "END"    end of the video (only as the second value of a range)
    "START"  start of the video (only as the first value of a range)
    If USE_WALL_CLOCK = True, write wall-clock times instead (e.g. "10:15:00");
    the start time in the file name is subtracted for you.
"""

import argparse
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

# --------------------------------------------------------------------------
# SETTINGS
# --------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"

# True: delete the original video after all kept parts were written successfully.
# False: keep the original next to the new files.
DELETE_ORIGINAL = True

# False: re-encode the kept parts (frame-accurate cuts, slower).
# True : copy streams without re-encoding (very fast, but cuts snap to the
#        nearest keyframe, so a part may start a little early).
COPY_STREAMS = True

# False: timestamps are offsets from the start of the video ("00:29:57").
# True : timestamps are wall-clock times ("10:15:00").
USE_WALL_CLOCK = False

# Re-encode settings. Re-encoding makes cuts frame-accurate (copying streams
# can only cut on keyframes). Lower CRF = better quality / bigger file.
VIDEO_CODEC = ["-c:v", "libx264", "-preset", "fast", "-crf", "20"]
AUDIO_CODEC = ["-c:a", "aac"]
if COPY_STREAMS:
    VIDEO_CODEC, AUDIO_CODEC = ["-c:v", "copy"], ["-c:a", "copy"]

# --------------------------------------------------------------------------
# PLACEHOLDERS: FILL THESE IN
# --------------------------------------------------------------------------
# "<camera folder>/<date folder>/<file name>.mp4": [
#     ("<keep from>", "<keep to>"),   # this range is KEPT
#     ...
# ],
# Paths are relative to data/. An empty list [] deletes the whole video.
CLIPS_TO_KEEP = {
    # "ch1/2026-11-23/09-45-00_11-00-00.mp4": [
    #     ("START", "00:47:00"),
    #     ("01:01:30", "END"),
    # ],
    # "ch2/2026-11-19/14-15-00_15-30-00.mp4": [
    #     ("00:05:30", "END"),
    # ],
}


# --------------------------------------------------------------------------
# HELPERS
# --------------------------------------------------------------------------
def parse_ts(value, duration, offset=0.0):
    """Convert a timestamp (str or number) to seconds from video start."""
    if isinstance(value, str) and value.strip().upper() == "END":
        return duration
    if isinstance(value, str) and value.strip().upper() == "START":
        return 0.0
    if isinstance(value, (int, float)):
        return float(value) - offset
    secs = 0.0
    for p in value.strip().split(":"):  # works for SS, MM:SS and HH:MM:SS(.mmm)
        secs = secs * 60 + float(p)
    return secs - offset


def start_from_name(path):
    """(start datetime-of-day) parsed from '09-45-03_11-00-00.mp4'."""
    return datetime.strptime(path.stem.split("_")[0], "%H-%M-%S")


def clip_name(src, a, b):
    """New file name from the real clock time of the clip's start and end."""
    t0 = start_from_name(src)
    s = t0 + timedelta(seconds=round(a))
    e = t0 + timedelta(seconds=round(b))
    return f"{s:%H-%M-%S}_{e:%H-%M-%S}.mp4"


def get_duration(path):
    out = subprocess.run(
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
        check=True,
    )
    return float(out.stdout.strip())


def process(rel_path, ranges, dry_run):
    src = DATA_DIR / rel_path
    if not src.exists():
        print(f"[skip] not found (already processed?): {src}")
        return

    duration = get_duration(src)
    t = start_from_name(src)
    offset = t.hour * 3600 + t.minute * 60 + t.second if USE_WALL_CLOCK else 0.0

    keeps = []
    for a, b in ranges:
        a, b = (
            max(0.0, parse_ts(a, duration, offset)),
            min(duration, parse_ts(b, duration, offset)),
        )
        if b <= a:
            raise ValueError(
                f"range {a:.1f}s -> {b:.1f}s is empty or outside the video"
            )
        keeps.append((a, b))
    # Merge overlapping / touching kept ranges.
    merged = []
    for a, b in sorted(keeps):
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    if merged == [(0.0, duration)]:
        print(f"[skip] {rel_path}  whole video is kept, nothing to cut")
        return
    clips = [(a, b, clip_name(src, a, b)) for a, b in merged if b - a >= 0.5]
    if not clips:  # nothing to keep
        print(
            f"[{'plan' if dry_run else 'del '}] {rel_path}  nothing kept, video removed"
        )
        if not dry_run:
            src.unlink()
        return
    names = [n for _, _, n in clips]
    if len(set(names)) != len(names):
        raise ValueError("two ranges would get the same file name (overlap?)")

    print(
        f"[{'plan' if dry_run else 'cut '}] {rel_path}  ({duration:.0f}s) -> {len(clips)} kept video(s)"
    )
    for a, b, n in clips:
        print(f"         {a:9.2f}s -> {b:9.2f}s   {n}")
    if dry_run:
        return

    with tempfile.TemporaryDirectory(dir=src.parent) as tmp:
        tmp = Path(tmp)
        # 1) cut every kept part into a temp folder inside the same directory
        for a, b, n in clips:
            subprocess.run(
                [
                    "ffmpeg",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-y",
                    "-ss",
                    f"{a:.3f}",
                    "-to",
                    f"{b:.3f}",
                    "-i",
                    str(src),
                    *VIDEO_CODEC,
                    *AUDIO_CODEC,
                    str(tmp / n),
                ],
                check=True,
            )
            got, want = get_duration(tmp / n), b - a
            if abs(got - want) > 2:  # sanity check before deleting anything
                raise RuntimeError(f"{n}: length {got:.1f}s, expected {want:.1f}s")
        # 2) everything worked: remove original, then move the clips next to it
        if DELETE_ORIGINAL:
            src.unlink()
        for _, _, n in clips:
            (tmp / n).replace(src.parent / n)
    print("         done" + (" (original deleted)" if DELETE_ORIGINAL else ""))


def main():
    ap = argparse.ArgumentParser(
        description="Keep only the chosen ranges of videos in data/"
    )
    ap.add_argument("--dry-run", action="store_true", help="print the plan only")
    args = ap.parse_args()

    for rel_path, ranges in CLIPS_TO_KEEP.items():
        try:
            process(rel_path, ranges, args.dry_run)
        except (ValueError, RuntimeError, subprocess.CalledProcessError) as e:
            print(f"[fail] {rel_path}: {e}", file=sys.stderr)


if __name__ == "__main__":
    main()
