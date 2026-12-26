#!/usr/bin/env python3
"""
Hikvision class footage downloader. Runs without asking anything.

Every camera carries its own weekly timetable. For every class the script saves
every bit of footage the NVR has, as one video per unbroken stretch, and names each
video after the NVR clock time of its own first and last frame:

    data/
      ch7/                       channel 7, whatever the NVR calls the camera
        2026-11-17/
          09-45-00_11-00-00.mp4     the whole class was recorded
          12-15-38_12-43-26.mp4     the recording started late and stopped at 12:43:26
          12-51-10_13-30-00.mp4     and started again at 12:51:10
      report.json   the clips missing from each class, and what lets a rerun continue
      log.txt       one short block per class

A camera's folder is named after its channel number (ch1, ch2, ...), so renaming
a camera on the NVR changes nothing here.

All times are on the NVR's own clock, from the start and end it lists for every
recording. The clock printed on the picture is not used.

A class is written as "09-45-00_11-00-00" in the timetable, the same form the videos
are named in. That covers 09:45:00 through 11:00:00. No other form is accepted.

Fill in CONNECTION and TIMETABLE below, then run:

    python hik_class_downloader.py

Needs Python 3.8 or newer, the requests package (pip install requests), and ffmpeg
with ffprobe on PATH. Everything is fetched over HTTP from the NVR's web port. A
stopped run continues where it stopped: finished classes are skipped and recordings
already downloaded are reused. Running one copy per camera at the same time is safe.
"""

# ============================== CONNECTION ==============================
# HOST, USERNAME and PASSWORD are private, so they live in local_settings.py next
# to this script (ignored by git). That file holds three lines:
#     HOST = "..."       # NVR IP address only, no http:// and no /doc/page/...
#     USERNAME = "..."   # same as the web login, case sensitive
#     PASSWORD = r"..."  # keep the r before the quotes
from local_settings import HOST, PASSWORD, USERNAME

PORT = 80  # HTTP port of the NVR web page (80 unless changed)
USE_HTTPS = False  # True if the web page only opens with https://
AUTH_METHOD = "auto"  # "auto", or force one of "digest", "session", "basic"

OUTPUT_DIR = "data"  # main folder for everything this script saves
STREAM = 1  # 1 = main stream (full quality), 2 = sub stream
UTC_MODE = False  # True only if every video comes out shifted by 5:45

# How downloads are handled when the recorder is slow or stalls.
DOWNLOAD_RETRIES = 8  # tries in a row that get no further before a recording
# is left for the next run ("not downloaded yet")
STALL_SECONDS = 60  # a transfer that sends nothing for this long is cut off

# ============================== TIMETABLE ==============================
# One dictionary per camera. Keys:
#
#   "channel"     NVR channel number, as in the web page. Required.
#   "start_date"  first day to download, "YYYY-MM-DD". Required.
#   "end_date"    last day to download, "YYYY-MM-DD". Required, included.
#   "timetable"   the weekly routine. For each weekday, the classes of that
#                 day. Every class is one text in exactly this form:
#                     "hour-minute-second_hour-minute-second"
#                 for example "09-45-00_11-00-00" is 09:45:00 to 11:00:00,
#                 both seconds included. Two digits for each part, on the 24
#                 hour clock, so 1 pm is "13". Any other form, such as
#                 09:45-11:00, stops the script with an error.
#                 Put in as many classes as that day has, in any order, with
#                 no limit on the number. A weekday with [] or left out has
#                 no classes, so nothing is downloaded for it.
#   "dates"       classes for one particular date, replacing the weekly
#                 routine for that date: {"2026-12-08": ["09-00-00_10-00-00"]}.
#                 Use it for exam days or a rescheduled class. Optional.
#   "exclude"     days with no classes at all: dates, weekday names, or both:
#                 ["2026-11-25", "Fri"]. Optional.
#   "name"        your own folder name for this camera. Optional; without it the
#                 folder is the channel number, such as "ch7". The camera name
#                 set on the NVR is never used for folders.
#
# There is no separate break setting. A break is simply the gap between two
# class times, so nothing between two classes is ever downloaded.

CAMERAS = [
    #     {
    #         "channel": 1,  # moot court
    #         "start_date": "2026-12-14",  # after KU day
    #         "end_date": "2026-12-23",  # before ubhauli
    #         "timetable": {
    #             "Monday": ["09-45-00_11-00-00", "12-15-00_13-30-00", "14-15-00_15-30-00"],
    #             "Tuesday": ["09-45-00_11-00-00", "12-15-00_13-30-00", "14-15-00_15-30-00"],
    #             "Thursday": ["09-45-00_11-00-00", "14-15-00_15-30-00"],
    #             "Friday": ["12-15-00_13-30-00", "14-15-00_15-30-00"],
    #         },
    #         "exclude": [
    #             "Sun",
    #             "Sat",
    #             "Wed",
    #             "2026-12-15",  # convocation day
    #         ],  # holidays ["Sun", "Mon"] or ["2026-12-08"]
    #     },
    #     {
    #         "channel": 2,  # GPU lab
    #         "start_date": "2026-12-14",  # after KU day
    #         "end_date": "2026-12-23",  # before ubhauli
    #         "timetable": {
    #             "Monday": ["09-45-00_11-00-00", "12-15-00_13-30-00", "14-15-00_15-30-00"],
    #             "Tuesday": ["09-45-00_11-00-00", "12-15-00_13-30-00", "14-15-00_15-30-00"],
    #             "Wednesday": [
    #                 "09-45-00_11-00-00",
    #                 "12-15-00_13-30-00",
    #                 "14-15-00_15-30-00",
    #             ],
    #             "Friday": ["09-45-00_11-00-00", "12-15-00_13-30-00"],
    #         },
    #         "exclude": [
    #             "Sun",
    #             "Sat",
    #             "Thu",
    #             "2026-12-15",
    #         ],  # holidays ["Sun", "Mon"] or ["2026-12-08"]
    #     },
    #     {
    #         "channel": 6,  # shed s1
    #         "start_date": "2026-12-14",  # after KU day
    #         "end_date": "2026-12-23",  # before ubhauli
    #         "timetable": {
    #             "Monday": ["09-45-00_11-00-00", "12-15-00_13-30-00", "14-15-00_15-30-00"],
    #             "Tuesday": ["09-45-00_11-00-00", "12-15-00_13-30-00", "14-15-00_15-30-00"],
    #             "Wednesday": ["09-45-00_11-00-00"],
    #             "Thursday": ["09-45-00_11-00-00", "12-15-00_13-30-00"],
    #             "Friday": ["12-15-00_13-30-00"],
    #         },
    #         "exclude": [
    #             "Sat",
    #             "Sun",
    #             "2026-12-15",
    #         ],  # holidays ["Sun", "Mon"] or ["2026-12-08"] or []
    #     },
    #     {
    #         "channel": 7,  # room 101
    #         "start_date": "2026-12-14",  # after KU day
    #         "end_date": "2026-12-23",  # before ubhauli
    #         "timetable": {
    #             "Monday": ["09-45-00_11-00-00", "12-15-00_13-30-00", "14-15-00_15-30-00"],
    #             "Wednesday": [
    #                 "09-45-00_11-00-00",
    #                 "12-15-00_13-30-00",
    #                 "14-15-00_15-30-00",
    #             ],
    #             "Thursday": [
    #                 "09-45-00_11-00-00",
    #                 "12-15-00_13-30-00",
    #             ],
    #             "Friday": [],
    #         },
    #         "exclude": [
    #             "Sun",
    #             "Sat",
    #             "2026-12-15",
    #         ],  # holidays ["Sun", "Mon"] or ["2026-12-08"]
    #     },
]

# =====================================================================

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
import xml.etree.ElementTree as ET
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from xml.sax.saxutils import escape

try:
    import requests
    from requests.auth import HTTPBasicAuth
except ImportError:
    sys.exit("Install requests first:  pip install requests")
import urllib3

urllib3.disable_warnings()

LOG_FILE = None
CURRENT = None  # the class being worked on, whose log block collects the notes
SEARCH_MARGIN_HOURS = (
    6  # search this far around the classes so recordings are not clipped
)
REPORT_ABOUT = (
    "camera -> date -> class -> the clips missing from that class. [] means "
    'nothing is missing. A clip marked "not downloaded yet" is on the NVR but '
    "could not be downloaded, so the next run tries it again; every other clip is "
    "not on the NVR. Remove a class from this file to download it again."
)
RETRY_MARK = "not downloaded yet"


# ------------------------------------------------------------ messages


def say(msg="", end="\n"):
    """Console only."""
    print(msg, end=end, flush=True)


def log_write(text):
    """Add text to log.txt in one piece, so runs side by side never mix their lines."""
    if not LOG_FILE:
        return
    with locked("log"):
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(text)


def log(msg=""):
    """A line about the whole run: console and log.txt."""
    say(msg)
    log_write(msg + "\n")


def note(kind, text):
    """A line about the class being worked on: console now, log.txt with its block."""
    if CURRENT is not None:
        CURRENT.add(kind, text)
    else:
        log(f"{kind:<8} {text}")


class ClassLog:
    """What happened to one class, written to log.txt as one block when it is done."""

    def __init__(self, header):
        self.header, self.lines = header, []
        say("\n" + header)

    def add(self, kind, text):
        line = f"       {kind:<8} {text}"
        if not self.lines or self.lines[-1] != line:
            self.lines.append(line)
            say(line)

    def write(self):
        log_write(
            f"{datetime.now():%H:%M}  {self.header}\n"
            + "".join(l + "\n" for l in self.lines)
        )


# ------------------------------------------------------------ runs side by side
# Several copies of this script may run at once, for example one per camera. Each
# camera gets its own work folder and a lock, so no two runs ever share files.


def temp_root():
    return os.path.join(OUTPUT_DIR, "_temp")


def camera_temp(channel):
    return os.path.join(temp_root(), f"ch{channel}")


def lock_file(f, wait):
    if os.name == "nt":
        import msvcrt

        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_LOCK if wait else msvcrt.LK_NBLCK, 1)
    else:
        import fcntl

        fcntl.flock(f.fileno(), fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))


def unlock_file(f):
    try:
        if os.name == "nt":
            import msvcrt

            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(f.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass
    f.close()


def claim_camera(channel):
    """Lock one camera for this run. None means another run is already working on it."""
    os.makedirs(temp_root(), exist_ok=True)
    f = open(os.path.join(temp_root(), f"ch{channel}.lock"), "a+")
    try:
        lock_file(f, wait=False)
    except OSError:
        f.close()
        return None
    return f


@contextmanager
def locked(name):
    """Hold a lock shared by every run of this script, for files they all write."""
    os.makedirs(temp_root(), exist_ok=True)
    f = open(os.path.join(temp_root(), name + ".lock"), "a+")
    try:
        for _ in range(600):
            try:
                lock_file(f, wait=True)
                break
            except OSError:
                time.sleep(0.2)
        yield
    finally:
        unlock_file(f)


# ------------------------------------------------------------ report.json
#
#   {
#     "about": "...",
#     "cameras": {
#       "ch7 (channel 7)": {
#         "2026-11-17": {
#           "09-45-00_11-00-00": [],
#           "12-15-00_13-30-00": ["12-15-00_12-15-37", "13-28-12_13-30-00"],
#           "14-15-00_15-30-00": ["14-15-00_15-30-00 not downloaded yet"]
#         }
#       }
#     }
#   }
#
# A class that is in the file and has no "not downloaded yet" clip is finished, and
# later runs skip it. Everything else is downloaded (again) by the next run.


def report_path():
    return os.path.join(OUTPUT_DIR, "report.json")


def report_read():
    empty = {"about": REPORT_ABOUT, "cameras": {}}
    path = report_path()
    if not os.path.exists(path):
        return empty
    try:
        with open(path, encoding="utf-8") as f:
            rep = json.load(f)
        if not isinstance(rep, dict) or not isinstance(rep.get("cameras"), dict):
            raise ValueError
        return rep
    except (OSError, ValueError):
        bad = os.path.join(
            OUTPUT_DIR, f"report_unreadable_{datetime.now():%Y%m%d_%H%M%S}.json"
        )
        os.replace(path, bad)
        log(
            f"report.json could not be read, so it was renamed to {os.path.basename(bad)} "
            f"and a new one was started"
        )
        return empty


def report_camera(rep, channel, folder):
    """The camera's entry, found by channel number, renamed if its folder name changed."""
    want = f"{folder} (channel {channel})"
    for key in list(rep["cameras"]):
        m = re.search(r"\(channel (\d+)\)$", key)
        if m and int(m.group(1)) == channel:
            if key != want:
                rep["cameras"][want] = rep["cameras"].pop(key)
            return rep["cameras"][want]
    rep["cameras"][want] = {}
    return rep["cameras"][want]


def report_finished(channel, folder):
    """(date, class) pairs of this camera that are finished."""
    with locked("report"):
        rep = report_read()
    days = report_camera(rep, channel, folder)
    return {
        (day, cls)
        for day, classes in days.items()
        if isinstance(classes, dict)
        for cls, missing in classes.items()
        if isinstance(missing, list) and not any(RETRY_MARK in str(m) for m in missing)
    }


def report_text(rep):
    def block(items, indent, inner):
        lines = []
        for n, (key, value) in enumerate(items):
            comma = "," if n < len(items) - 1 else ""
            lines.append(
                " " * indent
                + json.dumps(key, ensure_ascii=False)
                + ": "
                + inner(value)
                + comma
            )
        return lines

    out = [
        "{",
        '  "about": '
        + json.dumps(rep.get("about", REPORT_ABOUT), ensure_ascii=False)
        + ",",
        '  "cameras": {',
    ]
    cams = sorted(
        rep["cameras"].items(),
        key=lambda kv: int((re.search(r"\(channel (\d+)\)$", kv[0]) or [0, 0])[1]),
    )
    for n, (cam, days) in enumerate(cams):
        out.append("    " + json.dumps(cam, ensure_ascii=False) + ": {")
        day_items = sorted(days.items())
        for d, (day, classes) in enumerate(day_items):
            out.append("      " + json.dumps(day) + ": {")
            out += block(
                sorted(classes.items()), 8, lambda v: json.dumps(v, ensure_ascii=False)
            )
            out.append("      }" + ("," if d < len(day_items) - 1 else ""))
        out.append("    }" + ("," if n < len(cams) - 1 else ""))
    out += ["  }", "}"]
    return "\n".join(out) + "\n"


def report_set(channel, folder, day, cls, missing):
    with locked("report"):
        rep = report_read()
        rep["about"] = REPORT_ABOUT
        report_camera(rep, channel, folder).setdefault(day, {})[cls] = missing
        tmp = report_path() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(report_text(rep))
        os.replace(tmp, report_path())


# ------------------------------------------------------------ timetable

WEEKDAYS = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]
FULL_WEEKDAYS = [
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
]
CAMERA_KEYS = {
    "channel",
    "name",
    "start_date",
    "end_date",
    "timetable",
    "dates",
    "exclude",
}


CLASS_FORMAT = re.compile(r"(\d{2})-(\d{2})-(\d{2})_(\d{2})-(\d{2})-(\d{2})")


def class_text(s, e):
    """A class in the one form used for it everywhere: 09-45-00_11-00-00."""
    return f"{s:%H-%M-%S}_{e:%H-%M-%S}"


def parse_class(value, where):
    """One class. Only "09-45-00_11-00-00" is accepted: start, underscore, end."""
    m = CLASS_FORMAT.fullmatch(value.strip()) if isinstance(value, str) else None
    if not m:
        sys.exit(
            f"{where}: {value!r} is not in the required form. Write every class as "
            f"hour-minute-second_hour-minute-second on the 24 hour clock, "
            f'like "09-45-00_11-00-00".'
        )
    h0, m0, s0, h1, m1, s1 = (int(x) for x in m.groups())
    try:
        t0, t1 = (
            datetime(2000, 1, 1, h0, m0, s0).time(),
            datetime(2000, 1, 1, h1, m1, s1).time(),
        )
    except ValueError:
        sys.exit(
            f"{where}: {value!r} is not a real time. Hours go from 00 to 23, "
            f"minutes and seconds from 00 to 59."
        )
    if t1 <= t0:
        sys.exit(f"{where}: the class {value!r} ends at or before it starts.")
    return t0, t1


def parse_classes(items, where):
    """A day's classes, checked, in order, with no overlaps."""
    if items is None:
        return []
    if isinstance(items, str):
        items = [items]
    if not isinstance(items, (list, tuple)):
        sys.exit(
            f"{where}: write the classes as a list, like "
            f'["09-45-00_11-00-00", "12-15-00_13-30-00"].'
        )
    out = sorted(parse_class(v, where) for v in items)
    for (s1, e1), (s2, e2) in zip(out, out[1:]):
        if s2 <= e1:
            sys.exit(
                f"{where}: the classes {class_text(s1, e1)} and {class_text(s2, e2)} "
                f"overlap. The end second of a class belongs to that class."
            )
    return out


def parse_timetable(value, where):
    """The weekly routine: weekday number -> list of classes."""
    if not isinstance(value, dict) or not value:
        sys.exit(
            f'{where} needs a "timetable", a weekday to class times, like '
            '{"Sunday": ["09-30-00_11-10-00"], "Monday": ["12-00-00_13-40-00"]}.'
        )
    week = {}
    for day_name, classes in value.items():
        key = str(day_name).strip()[:3].upper()
        if key not in WEEKDAYS:
            sys.exit(
                f"{where} timetable: {day_name!r} is not a weekday. Use names like "
                f"{', '.join(FULL_WEEKDAYS)}."
            )
        n = WEEKDAYS.index(key)
        if n in week:
            sys.exit(f"{where} timetable: {FULL_WEEKDAYS[n]} is listed twice.")
        week[n] = parse_classes(classes, f"{where} {FULL_WEEKDAYS[n]}")
    if not any(week.values()):
        sys.exit(f"{where} timetable has no classes on any weekday.")
    return week


def parse_date(value, where):
    try:
        return datetime.strptime(str(value).strip(), "%Y-%m-%d").date()
    except ValueError:
        sys.exit(f'{where}: {value!r} is not a date. Write it as "2026-11-17".')


def parse_day_list(items, where):
    """Split a list of weekday names and dates into (weekday numbers, dates)."""
    if items is None:
        return set(), set()
    if isinstance(items, str):
        items = [items]
    wd, dates = set(), set()
    for item in items:
        item = str(item).strip()
        if not item:
            continue
        if item[:3].upper() in WEEKDAYS and not item[0].isdigit():
            wd.add(WEEKDAYS.index(item[:3].upper()))
        else:
            dates.add(parse_date(item, where))
    return wd, dates


def load_cameras():
    """Turn CAMERAS into a checked list, each with its days and each day's classes."""
    if not isinstance(CAMERAS, (list, tuple)) or not CAMERAS:
        sys.exit(
            "CAMERAS must be a list of dictionaries, one per camera. "
            "See the examples in the TIMETABLE block."
        )
    cams, seen = [], set()
    for n, entry in enumerate(CAMERAS, 1):
        if not isinstance(entry, dict):
            sys.exit(
                f"CAMERAS entry {n} is {entry!r}. Every camera must be a dictionary with a "
                '"channel", "start_date", "end_date" and "timetable".'
            )
        chan = entry.get("channel", entry.get("ch", entry.get("id")))
        try:
            chan = int(chan)
        except (TypeError, ValueError):
            sys.exit(f'CAMERAS entry {n} has no "channel" number.')
        where = f"Camera {chan}"
        if chan in seen:
            sys.exit(f"{where} is listed twice in CAMERAS.")
        seen.add(chan)
        unknown = set(entry) - CAMERA_KEYS - {"ch", "id"}
        if unknown:
            sys.exit(
                f"{where} has a key I don't know: {', '.join(sorted(unknown))}. "
                f"Allowed keys are: {', '.join(sorted(CAMERA_KEYS))}."
            )
        for key in ("start_date", "end_date"):
            if not entry.get(key):
                sys.exit(f'{where} needs "{key}", written as "2026-11-17".')
        d0 = parse_date(entry["start_date"], f"{where} start_date")
        d1 = parse_date(entry["end_date"], f"{where} end_date")
        if d1 < d0:
            sys.exit(f"{where}: end_date {d1} is before start_date {d0}.")

        week = parse_timetable(entry.get("timetable"), where)
        special = {}
        for day_name, classes in (entry.get("dates") or {}).items():
            day = parse_date(day_name, f"{where} dates")
            special[day] = parse_classes(classes, f"{where} dates {day}")
        skip_wd, skip_dates = parse_day_list(entry.get("exclude"), f"{where} exclude")

        days, d = [], d0
        while d <= d1:
            if d in special:
                classes = special[d]
            elif d.weekday() in skip_wd or d in skip_dates:
                classes = []
            else:
                classes = week.get(d.weekday(), [])
            if classes:
                days.append((d, classes))
            d += timedelta(days=1)
        if not days:
            log(
                f"note: {where} has no classes between {d0} and {d1}, so it is skipped."
            )
        cams.append(
            {
                "channel": chan,
                "days": days,
                "dates": (d0, d1),
                "name": str(entry.get("name") or "").strip(),
            }
        )
    if not any(c["days"] for c in cams):
        sys.exit(
            "No camera has any class to download. Check the timetables and dates in CAMERAS."
        )
    return cams


def folder_name(name):
    """A folder name as close to the camera's own name as the file system allows."""
    clean = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "-", str(name))
    clean = re.sub(r"\s+", " ", clean).strip().strip(".")
    return clean or "camera"


# ------------------------------------------------------------ timing on the NVR's clock
#
# The NVR lists every recording with its start and end on its own clock. A file only
# counts time from its first frame, and over an hour that count runs a little fast or
# slow against the NVR's clock. So every recording is laid out between its listed
# start and end: its first frame sits at the listed start, the end of its last frame
# at the listed end, and the frames in between are spread evenly. A video can only
# begin on a keyframe without re-encoding, so each cut starts on the first keyframe at
# or after the wanted time and never shows anything earlier. Every video is named
# after the NVR time of the first and last frame it really holds.

ONE_SECOND = timedelta(seconds=1)
NAME_RE = re.compile(r"^(\d\d)-(\d\d)-(\d\d)_(\d\d)-(\d\d)-(\d\d)\.mp4$")


def segment_key(s, e):
    return f"{s:%Y%m%d%H%M%S}-{e:%Y%m%d%H%M%S}"


def keys_for(segs, a, b):
    return {segment_key(s, e) for s, e, _ in segs if e > a and s < b}


def whole_second(t):
    return t.replace(microsecond=0)


def clock_text(t):
    return f"{t:%H-%M-%S}"


def video_name(first, last):
    return f"{clock_text(first)}_{clock_text(last)}.mp4"


def mb(n):
    return f"{n / 1e6:,.0f} MB"


def read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def write_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.replace(tmp, path)


def probe_video(path, partial=False):
    """Keyframes, first frame, last frame and frame length of the video track, in seconds
    counted the way ffmpeg's -ss counts them (from the file's start time). For a transfer
    that was cut off, the last group of frames, which may be broken, is left out."""
    fmt = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=start_time",
            "-of",
            "default=nw=1:nk=1",
            path,
        ],
        capture_output=True,
        text=True,
    )
    try:
        base = float(fmt.stdout.strip())
    except ValueError:
        base = 0.0
    out = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "packet=pts_time,flags",
            "-of",
            "compact=p=0",
            path,
        ],
        capture_output=True,
        text=True,
    )
    frames, keys = [], []
    for line in out.stdout.splitlines():
        field = dict(kv.split("=", 1) for kv in line.strip().split("|") if "=" in kv)
        try:
            pts = float(field.get("pts_time", "")) - base
        except ValueError:
            continue
        frames.append(pts)
        if "K" in field.get("flags", ""):
            keys.append(pts)
    if len(frames) < 2 or not keys:
        return None
    frames.sort()
    keys.sort()
    if partial:
        later = [k for k in keys if k > frames[0]]
        if not later:
            return None
        frames = [f for f in frames if f < later[-1]]
        keys = [k for k in keys if k < later[-1]]
        if len(frames) < 2:
            return None
    gaps = sorted(b - a for a, b in zip(frames, frames[1:]) if b > a)
    step = gaps[len(gaps) // 2] if gaps else 0.04
    return {"keys": keys, "first": frames[0], "last": frames[-1], "step": step}


class Recording:
    """One downloaded recording file, laid out on the NVR's clock."""

    def __init__(self, path, start, end, info, anchor, rate=1.0):
        self.path, self.info, self.anchor = path, info, anchor
        length = info["last"] + info["step"] - info["first"]
        span = (end - start).total_seconds()
        if anchor == "both":  # stretched between listed start and end
            self.origin, self.rate = start, length / span
        elif anchor == "end":  # only the listed end is the real one
            self.origin, self.rate = end - timedelta(seconds=length / rate), rate
        else:  # only the listed start is the real one
            self.origin, self.rate = start, rate

    def clock(self, t):
        """NVR clock time of the frame at file time t."""
        return self.origin + timedelta(seconds=(t - self.info["first"]) / self.rate)

    def file_time(self, w):
        """File time of NVR clock time w."""
        return self.info["first"] + (w - self.origin).total_seconds() * self.rate

    @property
    def clock_start(self):
        return self.clock(self.info["first"])

    @property
    def clock_end(self):
        return self.clock(self.info["last"] + self.info["step"])


def fetch_recording(nvr, uri, stem, label):
    """Download one whole recording. A stalled transfer is resumed when the NVR allows,
    and otherwise started again; the longest start that ever arrived is kept. Returns
    ("done", path), ("partial", path of the longest start) or ("failed", None)."""
    part, best = stem + ".ps.part", stem + ".partial.ps"

    def set_aside(p):
        if os.path.exists(best) and os.path.getsize(best) >= os.path.getsize(p):
            os.remove(p)
        else:
            os.replace(p, best)

    top, tries = 0, 0
    while True:
        res, size, why = nvr.transfer(uri, part, label, set_aside)
        if res == "done":
            os.replace(part, stem + ".ps")
            if os.path.exists(best):
                os.remove(best)
            return "done", stem + ".ps"
        if res == "refused":
            note("problem", f"{label}: {why}")
            break
        note("stall", f"{label}: {why}, after {mb(size)}")
        if size > top:
            top, tries = size, 0
        else:
            tries += 1
        if tries >= DOWNLOAD_RETRIES:
            break
        wait = min(120, 15 * (tries + 1))
        say(f"       waiting {wait} s, then trying again")
        time.sleep(wait)
    if os.path.exists(part):
        set_aside(part)
    if os.path.exists(best) and os.path.getsize(best) > 200_000:
        return "partial", best
    if os.path.exists(best):
        os.remove(best)
    return "failed", None


class DayRecordings:
    """The recording files of one camera on one day, each downloaded once and kept in
    the camera's cache until no class of the day needs it."""

    def __init__(self, nvr, folder, win_a, win_b, rates):
        self.nvr, self.folder, self.items, self.failed = nvr, folder, {}, set()
        self.win_a, self.win_b = win_a, win_b  # the search window the times came from
        self.rates = rates  # file speed against the NVR clock, per camera

    def get(self, s, e, uri):
        k = segment_key(s, e)
        if k in self.items:
            return self.items[k]
        self.items[k] = None
        os.makedirs(self.folder, exist_ok=True)
        stem = os.path.join(self.folder, k)
        mp4, js = stem + ".mp4", stem + ".json"
        complete = os.path.exists(mp4) and read_json(js).get("complete") is True
        if not complete:
            label = f"{s:%H:%M:%S}-{e:%H:%M:%S}"
            if os.path.exists(
                stem + ".ps"
            ):  # downloaded before a stop, not yet converted
                got, ps = "done", stem + ".ps"
            else:
                say(f"       recording {label}")
                got, ps = fetch_recording(self.nvr, uri, stem, label)
            if got != "done":
                self.failed.add(k)
            if ps:
                new = stem + ".new.mp4"
                ok = remux(ps, new)
                os.remove(ps)
                older = os.path.exists(mp4) and os.path.getsize(mp4)
                if ok and (got == "done" or not older or os.path.getsize(new) > older):
                    os.replace(new, mp4)
                    complete = got == "done"
                    write_json(js, {"complete": complete})
                elif os.path.exists(new):
                    os.remove(new)
                if not ok and got == "done":
                    note(
                        "problem",
                        f"recording {label} could not be read, the next run tries again",
                    )
                    self.failed.add(k)
            if not os.path.exists(mp4):
                note(
                    "problem",
                    f"recording {label} could not be downloaded, the next run tries again",
                )
                return None
            if got != "done":
                note(
                    "problem",
                    f"only the start of recording {label} could be downloaded, "
                    f"the next run tries the rest again",
                )

        info = probe_video(mp4, partial=not complete)
        if not info:
            self.failed.add(k)
            return None
        start_cut = abs((s - self.win_a).total_seconds()) <= 1
        end_cut = abs((e - self.win_b).total_seconds()) <= 1
        length = info["last"] + info["step"] - info["first"]
        span = (e - s).total_seconds()
        rates = sorted(self.rates)
        rate = rates[len(rates) // 2] if rates else 1.0
        if (start_cut and end_cut) or (start_cut and not complete):
            note(
                "problem",
                f"the NVR did not report where recording {s:%H:%M:%S}-{e:%H:%M:%S} "
                f"really starts, so its footage cannot be placed on the clock",
            )
            return None
        if not complete or end_cut:
            anchor = "start"
        elif start_cut:
            anchor = "end"
        elif span > 0 and 0.9 <= length / span <= 1.1:
            anchor = "both"
            self.rates.append(length / span)
        else:
            anchor, rate = "start", 1.0
            note(
                "note",
                f"recording {s:%H:%M:%S}-{e:%H:%M:%S} runs {length / 60:.1f} min for "
                f"{span / 60:.1f} listed min, so its times are counted from its listed start",
            )
        rec = Recording(mp4, s, e, info, anchor, rate)
        self.items[k] = rec
        return rec

    def keep_only(self, keys):
        for k in list(self.items):
            if k in keys:
                continue
            self.items.pop(k)
            for p in (
                os.path.join(self.folder, k + ".mp4"),
                os.path.join(self.folder, k + ".json"),
            ):
                if os.path.exists(p):
                    os.remove(p)


def cut_piece(rec, x, y, dest):
    """Copy the footage of rec between clock times x and y (y not included) into dest,
    starting on the first keyframe at or after x. Returns the clock time of its first
    and last frame and the file time just after its last frame, or None if no keyframe
    falls inside."""
    t0, t1 = rec.file_time(x), rec.file_time(y)
    keys = [k for k in rec.info["keys"] if k >= t0 - 0.001]
    if not keys or keys[0] >= t1 - rec.info["step"] / 2:
        return None
    k = keys[0]
    if not cut(rec.path, k + 0.001, t1 - k - 0.001, dest):
        return None
    got = probe_video(dest)
    if not got:
        return None
    last = k + (got["last"] - got["first"])
    return rec.clock(k), rec.clock(last), last + rec.info["step"]


def save_class(store, segs, a, b, day_dir, work):
    """Every bit of footage of one class, saved as one video per unbroken stretch.
    a and b are the first and last second of the class. Returns (videos, failed), with
    videos as (first second, last second, file name) and failed the times that could
    not be downloaded."""
    stop = b + ONE_SECOND
    pieces, cursor, failed = [], a, []
    for s, e, uri in segs:
        if e <= a or s >= stop:
            continue
        rec = store.get(s, e, uri)
        if segment_key(s, e) in store.failed:
            failed.append((max(s, a), min(e, b)))
        if rec is None:
            continue
        x, y = max(cursor, a, rec.clock_start), min(stop, rec.clock_end)
        if (y - x).total_seconds() <= 0:
            continue
        path = os.path.join(work, f"piece{len(pieces)}.mp4")
        got = cut_piece(rec, x, y, path)
        if got is None:
            continue
        first, last, after = got
        cursor = rec.clock(after)
        pieces.append(
            {
                "first": max(whole_second(first), a),
                "last": min(whole_second(last), b),
                "starts": first,
                "ends": cursor,
                "step": rec.info["step"] / rec.rate,
                "path": path,
            }
        )

    # Pieces join into one video when the next one's first frame follows straight on from
    # where the previous one's last frame stops being shown, as at the hand-over between
    # two recordings. Any real break in the footage starts a new video.
    stretches = []
    for p in pieces:
        if p["last"] < p["first"]:
            continue
        prev = stretches[-1] if stretches else None
        if (
            prev
            and (p["starts"] - prev["ends"]).total_seconds() <= 0.25 + prev["step"] / 2
        ):
            prev["last"] = max(prev["last"], p["last"])
            prev["ends"], prev["step"] = p["ends"], p["step"]
            prev["paths"].append(p["path"])
        else:
            stretches.append(
                {
                    "first": p["first"],
                    "last": p["last"],
                    "ends": p["ends"],
                    "step": p["step"],
                    "paths": [p["path"]],
                }
            )

    videos = []
    for st in stretches:
        name = video_name(st["first"], st["last"])
        joined = os.path.join(work, "joined.mp4")
        if len(st["paths"]) == 1:
            shutil.move(st["paths"][0], joined)
        else:
            parts = sum(duration(p) for p in st["paths"])
            if (
                not concat(st["paths"], joined)
                or abs(duration(joined) - parts) > 2 + 0.01 * parts
            ):
                note(
                    "problem",
                    f"could not join the pieces of {name}, the next run tries again",
                )
                failed.append((st["first"], st["last"]))
                continue
        os.makedirs(day_dir, exist_ok=True)
        os.replace(joined, os.path.join(day_dir, name))
        videos.append((st["first"], st["last"], name))
    return videos, failed


def missing_parts(a, b, videos, failed):
    """The seconds of class a..b that no saved video holds, as report.json lines."""
    gaps, cur = [], a
    for first, last, _ in sorted(videos):
        if first > cur:
            gaps.append((cur, first - ONE_SECOND))
        cur = max(cur, last + ONE_SECOND)
    if cur <= b:
        gaps.append((cur, b))
    out = []
    for x, y in gaps:
        retry = any(fa <= y and fb >= x for fa, fb in failed)
        out.append(
            f"{clock_text(x)}_{clock_text(y)}" + (" " + RETRY_MARK if retry else "")
        )
    return out


def clear_class(day_dir, a, b):
    """Remove videos of class a..b left by a run that stopped before finishing it."""
    if not os.path.isdir(day_dir):
        return
    lo = a.hour * 3600 + a.minute * 60 + a.second
    hi = b.hour * 3600 + b.minute * 60 + b.second
    for name in os.listdir(day_dir):
        m = NAME_RE.match(name)
        if m:
            g = [int(x) for x in m.groups()]
            if (
                lo <= g[0] * 3600 + g[1] * 60 + g[2]
                and g[3] * 3600 + g[4] * 60 + g[5] <= hi
            ):
                os.remove(os.path.join(day_dir, name))


def search_day(nvr, track, day, first, last):
    """Recordings holding this day's classes, or None if the NVR could not be searched.
    The NVR trims a recording's reported start and end to the search window, so the
    window is widened until no recording touches its edge, which keeps every
    recording's real times."""
    a = datetime.combine(day, first)
    b = datetime.combine(day, last) + ONE_SECOND
    margin = SEARCH_MARGIN_HOURS
    for _ in range(4):
        win_a, win_b = a - timedelta(hours=margin), b + timedelta(hours=margin)
        found = nvr.search(track, win_a, win_b)
        if found is None:
            return None
        segs = [seg for seg in found if seg[1] > a and seg[0] < b]
        if not any(
            abs((s - win_a).total_seconds()) <= 1
            or abs((e - win_b).total_seconds()) <= 1
            for s, e, _ in segs
        ):
            break
        margin *= 2
    return segs, win_a, win_b


# ------------------------------------------------------------ device time


def strip_ns(root):
    for el in root.iter():
        if isinstance(el.tag, str) and "}" in el.tag:
            el.tag = el.tag.split("}", 1)[1]
    return root


def to_device(dt):
    if UTC_MODE:
        dt = dt.astimezone().astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def search_time(dt):
    return to_device(dt).strftime("%Y-%m-%dT%H:%M:%SZ")


def uri_time(dt):
    return to_device(dt).strftime("%Y%m%dT%H%M%SZ")


def from_device(s):
    s = s.strip()
    dt = datetime.strptime(s[:19], "%Y-%m-%dT%H:%M:%S")
    if UTC_MODE and s.endswith("Z"):
        dt = dt.replace(tzinfo=timezone.utc).astimezone().replace(tzinfo=None)
    return dt


# ------------------------------------------------------------ Hikvision ISAPI


class Hikvision:
    """Talks to the NVR. Logs in with Digest, Basic or the web page's session login."""

    PROBE = "/ISAPI/System/deviceInfo"

    def __init__(self, host, user, password):
        self.user, self.pw = user, password
        scheme = "https" if USE_HTTPS else "http"
        hostport = (
            host
            if ":" in host
            else (f"{host}:{PORT}" if PORT not in (80, 443) else host)
        )
        self.base = f"{scheme}://{hostport}"
        self.ip = host.split(":")[0]
        self.s = requests.Session()
        self.s.trust_env = False  # ignore system proxy settings for the local NVR
        self.s.verify = False  # NVRs use self-signed HTTPS certificates
        self.mode, self.chal, self.nc = None, {}, 0
        self.logged_in, self.last_beat, self.trace = False, 0.0, []
        self.dl_method = None
        self.range_ok = None
        self.login()

    # ---------------- login

    def login(self):
        try:
            r0 = self.s.get(self.base + self.PROBE, timeout=10)
        except requests.RequestException as e:
            sys.exit(
                f"Cannot reach {self.base}. Connect this computer to the NVR's network and run again.\n({e})"
            )
        self._note("first contact", r0)
        self._stop_if_locked(r0, attempted=False)
        if r0.status_code == 200:
            self.mode = "none"
            return self._finish(r0)

        offered = parse_challenges(r0)
        if AUTH_METHOD != "auto":
            methods = [AUTH_METHOD]
        else:
            methods = (
                (["digest"] if "digest" in offered else [])
                + (["basic"] if "basic" in offered else [])
                + ["session"]
            )
        for m in methods:
            ok, r = getattr(self, "_login_" + m)(offered)
            self._note(f"{m} login", r)
            if ok:
                return self._finish(r)
            self._stop_if_locked(r)

        for line in self.trace:
            log("  " + line)
        sys.exit(
            "Login failed with every method. Check USERNAME and PASSWORD (both are case sensitive) "
            "and try logging in with them in the browser. Send the lines above if it still fails."
        )

    def _login_digest(self, offered):
        if "digest" not in offered:
            r = self.s.get(self.base + self.PROBE, timeout=10)
            offered = parse_challenges(r)
            if "digest" not in offered:
                return False, r
        self.mode, self.chal, self.nc = "digest", offered["digest"], 0
        r = self.request("GET", self.PROBE, timeout=10)
        return r.status_code == 200, r

    def _login_basic(self, offered):
        self.mode = "basic"
        r = self.request("GET", self.PROBE, timeout=10)
        return r.status_code == 200, r

    def _login_session(self, offered=None):
        self.mode = None
        try:
            r = self.s.get(
                self.base + "/ISAPI/Security/sessionLogin/capabilities",
                params={"username": self.user},
                timeout=10,
            )
            cap = strip_ns(ET.fromstring(r.content))
        except (requests.RequestException, ET.ParseError):
            return False, None
        sid, challenge = cap.findtext("sessionID"), cap.findtext("challenge")
        if not sid or not challenge:
            return False, r
        iterations = int(cap.findtext("iterations") or 100)
        irreversible = (cap.findtext("isIrreversible") or "").lower() == "true"
        salt = cap.findtext("salt") or ""
        version = cap.findtext("sessionIDVersion")

        sha = lambda x: hashlib.sha256(x.encode()).hexdigest()
        if irreversible:
            pwd = sha(sha(self.user + salt + self.pw) + challenge)
            for _ in range(2, iterations):
                pwd = sha(pwd)
        else:
            pwd = sha(self.pw) + challenge
            for _ in range(1, iterations):
                pwd = sha(pwd)

        body = (
            f"<SessionLogin><userName>{escape(self.user)}</userName><password>{pwd}</password>"
            f"<sessionID>{sid}</sessionID><isSessionIDValidLongTerm>false</isSessionIDValidLongTerm>"
            + (f"<sessionIDVersion>{version}</sessionIDVersion>" if version else "")
            + "</SessionLogin>"
        )
        try:
            r = self.s.post(
                self.base + "/ISAPI/Security/sessionLogin",
                params={"timeStamp": int(time.time() * 1000)},
                data=body.encode(),
                timeout=10,
            )
            root = strip_ns(ET.fromstring(r.content))
        except (requests.RequestException, ET.ParseError):
            return False, None
        status = root.findtext(".//statusValue")
        if r.status_code != 200 or (status and status != "200"):
            return False, r
        tag = root.findtext(".//sessionTag")
        if tag:
            self.s.headers["SessionTag"] = tag
        self.mode, self.last_beat = "session", time.time()
        r = self.s.get(self.base + self.PROBE, timeout=10)
        return r.status_code == 200, r

    def _finish(self, r):
        self.logged_in = True
        info = strip_ns(ET.fromstring(r.content))
        self.name = info.findtext("deviceName") or "NVR"
        self.model = info.findtext("model") or "unknown model"

    def _note(self, label, r):
        if r is None:
            self.trace.append(f"{label}: no answer")
            return
        www = r.headers.get("WWW-Authenticate", "-")
        body = (
            re.sub(r"\s+", " ", r.text[:300])
            if "xml" in r.headers.get("Content-Type", "") or r.text[:1] == "<"
            else ""
        )
        self.trace.append(
            f"{label}: HTTP {r.status_code} | WWW-Authenticate: {www} | {body}"
        )

    @staticmethod
    def _stop_if_locked(r, attempted=True):
        if r is None:
            return
        try:
            root = strip_ns(ET.fromstring(r.content))
        except ET.ParseError:
            return
        lock = (root.findtext(".//lockStatus") or "").lower()
        unlock = root.findtext(".//unlockTime") or ""
        retry = root.findtext(".//retryLoginTime") or ""
        if lock == "lock":
            mins = max(1, -(-int(unlock) // 60)) if unlock.isdigit() else 30
            sys.exit(
                f"The NVR has locked logins from this computer after earlier failed tries. "
                f"Wait about {mins} minutes, then run the script again. Do not retry before that, "
                f"each try restarts the lock."
            )
        if attempted and retry.isdigit():
            log(
                f"note     the NVR allows {retry} more failed tries before it locks the account"
            )

    # ---------------- requests after login

    def _digest_header(self, method, uri):
        c = self.chal
        alg = c.get("algorithm", "MD5")
        a = alg.upper().replace("_", "-")
        if "SHA" in a and "256" in a:
            H = lambda x: hashlib.sha256(x.encode()).hexdigest()
        else:
            H = lambda x: hashlib.md5(x.encode()).hexdigest()
        realm, nonce = c.get("realm", ""), c.get("nonce", "")
        qops = [q.strip().lower() for q in c.get("qop", "").split(",") if q.strip()]
        self.nc += 1
        nc, cnonce = f"{self.nc:08x}", os.urandom(8).hex()
        ha1 = H(f"{self.user}:{realm}:{self.pw}")
        if a.endswith("-SESS"):
            ha1 = H(f"{ha1}:{nonce}:{cnonce}")
        ha2 = H(f"{method}:{uri}")
        if "auth" in qops:
            resp = H(f"{ha1}:{nonce}:{nc}:{cnonce}:auth:{ha2}")
            extra = f', qop=auth, nc={nc}, cnonce="{cnonce}"'
        else:
            resp, extra = H(f"{ha1}:{nonce}:{ha2}"), ""
        hdr = (
            f'Digest username="{self.user}", realm="{realm}", nonce="{nonce}", uri="{uri}", '
            f'algorithm={alg}, response="{resp}"{extra}'
        )
        if "opaque" in c:
            hdr += f', opaque="{c["opaque"]}"'
        return hdr

    def heartbeat(self):
        if self.mode == "session" and time.time() - self.last_beat > 30:
            self.last_beat = time.time()
            try:
                self.s.put(self.base + "/ISAPI/Security/sessionHeartbeat", timeout=10)
            except requests.RequestException:
                pass

    def request(self, method, path, **kw):
        self.heartbeat()
        headers = dict(kw.pop("headers", None) or {})
        for attempt in range(2):
            if self.mode == "digest":
                headers["Authorization"] = self._digest_header(method, path)
            elif self.mode == "basic":
                kw["auth"] = HTTPBasicAuth(self.user, self.pw)
            r = self.s.request(method, self.base + path, headers=headers, **kw)
            if r.status_code != 401 or attempt:
                return r
            if self.mode == "digest":
                ch = parse_challenges(r).get("digest")
                stale = ch and ch.get("stale", "").lower() == "true"
                if not ch or not (stale or self.logged_in):
                    return r  # wrong password during login: no second try
                self.chal, self.nc = ch, 0
            elif self.mode == "session" and self.logged_in:
                r.close()
                if not self._login_session()[0]:
                    return r
            else:
                return r
            r.close()
        return r

    # ---------------- recordings

    CHANNEL_SOURCES = (
        ("/ISAPI/ContentMgmt/InputProxy/channels", "InputProxyChannel"),
        ("/ISAPI/System/Video/inputs/channels", "VideoInputChannel"),
        ("/ISAPI/ContentMgmt/InputProxy/channels/status", "InputProxyChannelStatus"),
        ("/ISAPI/Streaming/channels", "StreamingChannel"),
        ("/ISAPI/ContentMgmt/record/tracks", "Track"),
    )
    NAME_TAGS = (
        "name",
        "channelName",
        "trackName",
        "Description",
        "sourceInputPortDescriptor",
    )

    def channels(self):
        """Channel numbers the NVR reports, read from whichever list it answers."""
        found = {}
        for path, tag in self.CHANNEL_SOURCES:
            try:
                r = self.request("GET", path, timeout=10)
                if r.status_code != 200:
                    continue
                root = strip_ns(ET.fromstring(r.content))
            except (requests.RequestException, ET.ParseError):
                continue
            for ch in root.iter():
                if not isinstance(ch.tag, str) or ch.tag.lower() != tag.lower():
                    continue
                raw = ""
                for key in ("id", "channelID", "videoInputChannelID", "trackID"):
                    raw = (ch.findtext(key) or "").strip()
                    if raw:
                        break
                if not raw.isdigit():
                    continue
                num = int(raw)
                if num >= 100:  # 101, 102, 201 mean channel 1, channel 1, channel 2
                    num, stream = divmod(num, 100)
                    if stream not in (1, 2, 3):
                        continue
                if num <= 0 or num in found:
                    continue
                name = ""
                for key in self.NAME_TAGS:
                    name = (ch.findtext(key) or "").strip()
                    if name:
                        break
                found[num] = name or f"Camera {num}"
        return sorted(found.items())

    def search(self, track, a, b):
        items, pos, sid = set(), 0, str(uuid.uuid4()).upper()
        while True:
            body = (
                '<?xml version="1.0" encoding="UTF-8"?><CMSearchDescription>'
                f"<searchID>{sid}</searchID>"
                f"<trackList><trackID>{track}</trackID></trackList>"
                f"<timeSpanList><timeSpan><startTime>{search_time(a)}</startTime>"
                f"<endTime>{search_time(b)}</endTime></timeSpan></timeSpanList>"
                f"<maxResults>50</maxResults><searchResultPostion>{pos}</searchResultPostion>"
                "<metadataList><metadataDescriptor>//recordType.meta.std-cgi.com</metadataDescriptor>"
                "</metadataList></CMSearchDescription>"
            )
            try:
                r = self.request(
                    "POST", "/ISAPI/ContentMgmt/search", data=body.encode(), timeout=30
                )
                root = strip_ns(ET.fromstring(r.content))
            except (requests.RequestException, ET.ParseError) as e:
                note("problem", f"the NVR search failed: {e}")
                return None
            got = 0
            for m in root.iter("searchMatchItem"):
                uri = m.findtext(".//playbackURI")
                st, et = (
                    m.findtext("timeSpan/startTime"),
                    m.findtext("timeSpan/endTime"),
                )
                if uri and st and et:
                    items.add((from_device(st), from_device(et), uri.strip()))
                    got += 1
            if (
                root.findtext("responseStatusStrg") or ""
            ).upper() != "MORE" or got == 0:
                break
            pos += got
        return sorted(items)

    def transfer(self, uri, part, label, set_aside):
        """One HTTP transfer into `part`. Resumes it if the NVR allows; if the NVR starts
        over instead, set_aside(part) keeps what came so far. Returns (result, bytes, why)
        with result "done", "stalled" or "refused"."""
        body = (
            '<?xml version="1.0" encoding="UTF-8"?><downloadRequest version="1.0" '
            'xmlns="http://www.isapi.org/ver20/XMLSchema">'
            f"<playbackURI>{escape(uri)}</playbackURI></downloadRequest>"
        ).encode()
        have = os.path.getsize(part) if os.path.exists(part) else 0
        headers = {"Connection": "close"}
        if have:
            headers["Range"] = f"bytes={have}-"
        why = "the NVR did not accept the download request"
        for method in [self.dl_method] if self.dl_method else ["GET", "POST"]:
            size = have
            try:
                with self.request(
                    method,
                    "/ISAPI/ContentMgmt/download",
                    data=body,
                    headers=headers,
                    stream=True,
                    timeout=(15, STALL_SECONDS),
                ) as r:
                    kind = r.headers.get("Content-Type", "").lower()
                    if (
                        r.status_code not in (200, 206)
                        or "xml" in kind
                        or "html" in kind
                    ):
                        why = f"the NVR answered HTTP {r.status_code}"
                        continue
                    if have and r.status_code == 206:
                        self.range_ok, mode = True, "ab"
                    else:
                        if have:
                            self.range_ok = False
                            set_aside(part)
                        mode, size = "wb", 0
                    expect = r.headers.get("Content-Length")
                    expect = size + int(expect) if expect and expect.isdigit() else None
                    shown, t_start, got = 0.0, time.time(), 0
                    with open(part, mode) as f:
                        for chunk in r.iter_content(1 << 18):
                            f.write(chunk)
                            size += len(chunk)
                            got += len(chunk)
                            self.heartbeat()
                            if time.time() - shown >= 1:
                                shown = time.time()
                                rate = got / max(shown - t_start, 0.1) / 1e6
                                say(
                                    f"\r       {label}  {mb(size)}  {rate:.1f} MB/s   ",
                                    end="",
                                )
                    say("")
                self.dl_method = method
                if expect is not None and size < expect:
                    return "stalled", size, f"the NVR closed the transfer at {mb(size)}"
                if size < 200_000:
                    if os.path.exists(part):
                        os.remove(part)
                    return "refused", 0, "the NVR sent no video"
                return "done", size, None
            except requests.RequestException as e:
                say("")
                size = os.path.getsize(part) if os.path.exists(part) else 0
                text = (
                    "no data for {} s".format(STALL_SECONDS)
                    if "timed out" in str(e).lower()
                    else re.sub(r"\s+", " ", str(e))[:120]
                )
                return "stalled", size, text
        return "refused", 0, why


def parse_challenges(r):
    """All WWW-Authenticate challenges, keyed by scheme ('digest', 'basic')."""
    raw = []
    try:
        raw = r.raw.headers.getlist("WWW-Authenticate")
    except Exception:
        pass
    if not raw and r.headers.get("WWW-Authenticate"):
        raw = [r.headers["WWW-Authenticate"]]
    out = {}
    for h in raw:
        for part in re.split(r",\s*(?=(?:Digest|Basic)\s)", h, flags=re.I):
            bits = part.strip().split(None, 1)
            if not bits:
                continue
            scheme = bits[0].lower()
            params = {}
            for k, q, v in re.findall(
                r'(\w+)\s*=\s*(?:"([^"]*)"|([^,\s]+))', bits[1] if len(bits) > 1 else ""
            ):
                params[k.lower()] = q or v
            out.setdefault(scheme, params)
    return out


# ------------------------------------------------------------ ffmpeg helpers


def run(cmd):
    return (
        subprocess.run(
            cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        ).returncode
        == 0
    )


def remux(src, dst):
    base = ["ffmpeg", "-y", "-fflags", "+genpts", "-i", src, "-map", "0:v:0"]
    if run(base + ["-map", "0:a?", "-c:v", "copy", "-c:a", "aac", dst]):
        return True
    return run(base + ["-c:v", "copy", "-an", dst])


def duration(path):
    out = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=nw=1:nk=1",
            path,
        ],
        capture_output=True,
        text=True,
    )
    try:
        return float(out.stdout.strip())
    except ValueError:
        return 0.0


def cut(src, offset, length, dst):
    return run(
        [
            "ffmpeg",
            "-y",
            "-ss",
            f"{offset:.3f}",
            "-i",
            src,
            "-t",
            f"{length:.3f}",
            "-map",
            "0:v:0",
            "-map",
            "0:a?",
            "-c",
            "copy",
            "-avoid_negative_ts",
            "make_zero",
            dst,
        ]
    )


def concat(pieces, dst):
    lst = dst + ".txt"
    with open(lst, "w") as f:
        for p in pieces:
            f.write("file '" + os.path.abspath(p).replace("\\", "/") + "'\n")
    ok = run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", dst]
    )
    os.remove(lst)
    return ok


# ------------------------------------------------------------ main


def download_camera(nvr, c, rates):
    """Every class of one camera. Runs only while this run holds that camera's lock."""
    global CURRENT
    folder = c["folder"]
    label = f"{folder} (ch {c['channel']})"
    finished = report_finished(c["channel"], folder)
    track = c["channel"] * 100 + STREAM
    tmp = camera_temp(c["channel"])
    work = os.path.join(tmp, "work")
    for day, classes in c["days"]:
        todo = [
            (s, e)
            for s, e in classes
            if (day.isoformat(), class_text(s, e)) not in finished
        ]
        if not todo:
            continue
        cache = os.path.join(tmp, day.isoformat())
        day_dir = os.path.join(OUTPUT_DIR, folder, day.isoformat())
        found = search_day(
            nvr, track, day, min(s for s, _ in todo), max(e for _, e in todo)
        )
        segs, win_a, win_b = found if found else (None, None, None)
        store = DayRecordings(nvr, cache, win_a, win_b, rates)
        day_ok = True
        for i, (s, e) in enumerate(todo):
            a, b = datetime.combine(day, s), datetime.combine(day, e)
            CURRENT = ClassLog(f"{label}  {day} {day:%a}  {class_text(s, e)}")
            clear_class(day_dir, a, b)
            shutil.rmtree(work, ignore_errors=True)
            os.makedirs(work)
            if segs is None:
                videos, failed = [], [(a, b)]
            else:
                videos, failed = save_class(store, segs, a, b, day_dir, work)
            shutil.rmtree(work, ignore_errors=True)
            missing = missing_parts(a, b, videos, failed)
            for _, _, name in sorted(videos):
                note("saved", name)
            for m in missing:
                note("missing", m)
            report_set(c["channel"], folder, day.isoformat(), class_text(s, e), missing)
            CURRENT.write()
            CURRENT = None
            day_ok = day_ok and not any(RETRY_MARK in m for m in missing)

            if segs:  # free the disk of recordings no later class needs
                still_needed = set(store.failed)
                for s2, e2 in todo[i + 1 :]:
                    still_needed |= keys_for(
                        segs,
                        datetime.combine(day, s2),
                        datetime.combine(day, e2) + ONE_SECOND,
                    )
                store.keep_only(still_needed)
        if day_ok:
            shutil.rmtree(cache, ignore_errors=True)
        if os.path.isdir(day_dir) and not os.listdir(day_dir):
            os.rmdir(day_dir)


def main():
    global LOG_FILE
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    LOG_FILE = os.path.join(OUTPUT_DIR, "log.txt")
    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            sys.exit(f"{tool} was not found. Install ffmpeg and add it to PATH.")
    cams = load_cameras()
    say(f"==== {datetime.now():%Y-%m-%d %H:%M}  run started")
    log_write(f"\n==== {datetime.now():%Y-%m-%d %H:%M}  run started\n")

    host = HOST.strip()
    if "//" in host:
        host = host.split("//", 1)[1]
    host = host.split("/")[0]
    nvr = Hikvision(host, USERNAME.strip(), PASSWORD)
    log(f"NVR      {nvr.name} ({nvr.model}), {nvr.mode} login")

    listed = dict(nvr.channels())
    taken = {}
    for c in cams:
        if listed and c["channel"] not in listed:
            log(
                f"note     the NVR did not list channel {c['channel']}, trying it anyway"
            )
        # Never the NVR's camera name: whoever runs the NVR can change it at any time.
        folder = folder_name(c["name"] or f"ch{c['channel']}")
        if taken.get(folder, c["channel"]) != c["channel"]:
            folder = f"{folder} (ch {c['channel']})"
        taken[folder] = c["channel"]
        c["folder"] = folder
        if c["days"]:
            classes = sum(len(cl) for _, cl in c["days"])
            log(
                f"camera   {folder} (ch {c['channel']}): {c['dates'][0]} to {c['dates'][1]}, "
                f"{len(c['days'])} days, {classes} classes, "
                f"NVR name now: {listed.get(c['channel'], 'not listed')}"
            )

    old = [
        p
        for p in [os.path.join(OUTPUT_DIR, "report.csv")]
        + [os.path.join(OUTPUT_DIR, c["folder"], ".classes_done.json") for c in cams]
        if os.path.exists(p)
    ]
    if old:
        log(
            "note     report.csv and .classes_done.json are from an older version and are "
            "no longer used; they can be deleted"
        )
    free = shutil.disk_usage(OUTPUT_DIR).free / 1e9
    if free < 20:
        log(
            f"note     only {free:.0f} GB free; the NVR sends whole recordings, which need room"
        )

    for c in cams:
        if not c["days"]:
            continue
        lock = claim_camera(c["channel"])
        if lock is None:
            log(
                f"note     another run is already downloading {c['folder']} (ch {c['channel']}), "
                f"so this run leaves it alone"
            )
            continue
        try:
            download_camera(nvr, c, [])
        finally:
            unlock_file(lock)

    say(
        f"\n==== {datetime.now():%Y-%m-%d %H:%M}  run finished. Videos are in {os.path.abspath(OUTPUT_DIR)}"
    )
    log_write(f"==== {datetime.now():%Y-%m-%d %H:%M}  run finished\n")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        if CURRENT is not None:
            CURRENT.add("stopped", "by the user before this class was finished")
            CURRENT.write()
        say("\nStopped. Run again and it continues where it stopped.")
        log_write(f"==== {datetime.now():%Y-%m-%d %H:%M}  stopped by the user\n")
