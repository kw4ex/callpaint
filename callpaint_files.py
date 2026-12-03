#!/usr/bin/env python3
"""
callpaint_files.py - looks at and manages the files CallPaint and Thetis keep.

Design and on-air testing: KW4EX.  Standard library only.  No web code and no radio code in here.

SAFETY RULES (every one of them is tested in selftest.py)
  * A file is only ever reached by its exact name from a fresh listing of ONE known folder.
    Names with slashes, "..", or a leading dot are refused, so nothing outside those folders can be touched.
  * Nothing is ever deleted from Thetis: "remove" MOVES the file into Thetis_Backups, where it can be restored.
  * Only this program's own folders (Messages, Thetis_Exports, Thetis_Backups) allow real deleting.
"""
import datetime
import os
import re
import shutil
import subprocess
import sys
import wave

import callpaint_thetis as th

# Backups are named  <date>_<first 8 letters of the folder>_<original file name>
BACKUP_RE = re.compile(r"^(?:\d+_)?(\d{8}-\d{6})_([^_]{1,8})_(.+)$")
SLOT_FILE_RE = re.compile(r"^slot_\d+\.(wav|json)$", re.I)


def when(ts):
    return datetime.datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")


def kind_of(name):
    ext = os.path.splitext(name)[1].lower()
    return {".wav": "sound", ".json": "details"}.get(ext, "other")


def content_type(name):
    return {"sound": "audio/wav", "details": "application/json"}.get(kind_of(name), "application/octet-stream")


def wav_seconds(path):
    """Length of a .wav in seconds, or None if it cannot be read as one."""
    try:
        with wave.open(path, "rb") as w:
            return round(w.getnframes() / float(w.getframerate()), 1)
    except (OSError, EOFError, wave.Error, ZeroDivisionError):
        return None


def list_folder(folder):
    """Plain files in one folder, newest first: [{name, size, modified, kind, seconds}]."""
    rows = []
    try:
        names = os.listdir(folder)
    except OSError:
        return rows
    for name in names:
        full = os.path.join(folder, name)
        if name.startswith(".") or name.endswith(".cp_tmp") or os.path.islink(full) or not os.path.isfile(full):
            continue
        try:
            st = os.stat(full)
        except OSError:
            continue
        kind = kind_of(name)
        rows.append({"name": name, "size": st.st_size, "mtime": st.st_mtime, "modified": when(st.st_mtime),
                     "kind": kind, "seconds": wav_seconds(full) if kind == "sound" else None})
    rows.sort(key=lambda r: (-r["mtime"], r["name"]))
    for r in rows:
        del r["mtime"]
    return rows


def safe_child(folder, name):
    """Full path of a file that really is in this folder. Anything else is refused."""
    if (not isinstance(name, str) or not name or name != os.path.basename(name.replace("\\", "/"))
            or "/" in name or "\\" in name or name.startswith(".") or "\x00" in name):
        raise ValueError("That is not a file in this folder.")
    full = os.path.join(folder, name)
    if name not in os.listdir(folder) or not os.path.isfile(full) or os.path.islink(full):
        raise ValueError("That file is no longer there. Press Refresh.")
    return full


def move_aside(path, backup_dir):
    """Move a file into the backups folder (never deletes it). Returns the new path."""
    os.makedirs(backup_dir, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    parent = os.path.basename(os.path.dirname(path))
    base = "%s_%s_%s" % (stamp, parent[:8], os.path.basename(path))
    dest, n = os.path.join(backup_dir, base), 2
    while os.path.exists(dest):
        dest, n = os.path.join(backup_dir, "%d_%s" % (n, base)), n + 1
    shutil.move(path, dest)
    return dest


def restore_target(name, thetis_folder):
    """Where a backup came from: (full path, label), or None if that cannot be told safely."""
    m = BACKUP_RE.match(name)
    if not m:
        return None
    parent, rest = m.group(2), m.group(3)
    if parent == th.WAVELIST_SUBFOLDER[:8] and kind_of(rest) != "other" and "/" not in rest and "\\" not in rest:
        return os.path.join(thetis_folder, th.WAVELIST_SUBFOLDER, rest), "the WaveList Player folder"
    if SLOT_FILE_RE.match(rest):
        match = [c for c in th.find_containers(thetis_folder) if c["id"].startswith(parent.lower())]
        if len(match) == 1:
            return (os.path.join(thetis_folder, match[0]["folder_name"], rest.lower()),
                    "%s in item %s" % (rest, match[0]["id"][:8]))
    return None


def open_folder(path, opener=None):
    """Show a folder in Explorer / Finder. 'opener' lets the tests avoid opening a real window."""
    if not os.path.isdir(path):
        raise ValueError("That folder does not exist yet.")
    if opener:
        return opener(path)
    try:
        if os.name == "nt":
            os.startfile(path)                                    # noqa: windows only
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
    except OSError as e:
        raise ValueError("Could not open the folder: %s" % e)
