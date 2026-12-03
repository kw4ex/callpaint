#!/usr/bin/env python3
"""
callpaint_thetis.py - finds Thetis's recording folders and puts a painted
message into one of them.  Standard library only.  No radio connection.

What Thetis does (read from its published source code, not guessed):
  * Recordings live in one folder (default: Music\\Thetis).
  * Each Voice Record/Play item has its own sub-folder named with a long ID
    (like 47c4de42-1012-40d1-b26a-4e079f768648) holding slot_1.wav, slot_2.wav ...
  * The WaveList Player item plays any .wav you drag onto it. A .json file with
    the same name, if present, shows mode, length and audio format in its list.

Nothing here deletes anything.  A file that would be replaced is copied to a
backup folder first.
"""
import datetime
import json
import os
import re
import shutil

GUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)
SLOT_RE = re.compile(r"^slot_(\d{1,2})\.wav$", re.I)
MAX_SLOTS = 64                      # Thetis's own limit (clsVoiceRecordPlay.MAX_SLOTS)
WAVELIST_SUBFOLDER = "CallPaint"


def music_folder():
    """The Windows Music folder (it may have been moved), else ~/Music."""
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes

            class GUID(ctypes.Structure):
                _fields_ = [("a", wintypes.DWORD), ("b", wintypes.WORD), ("c", wintypes.WORD),
                            ("d", ctypes.c_ubyte * 8)]
            fid = GUID(0x4BD8D571, 0x6D19, 0x48D3, (ctypes.c_ubyte * 8)(0xBE, 0x97, 0x42, 0x22, 0x20, 0x08, 0x0E, 0x43))
            out = ctypes.c_wchar_p()
            if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(fid), 0, None, ctypes.byref(out)) == 0:
                path = out.value
                ctypes.windll.ole32.CoTaskMemFree(out)
                if path:
                    return path
        except Exception:
            pass
    return os.path.join(os.path.expanduser("~"), "Music")


def thetis_folder(setting):
    """The folder to use: the one typed in Settings, or Music\\Thetis."""
    return setting.strip() if setting and setting.strip() else os.path.join(music_folder(), "Thetis")


def safe_name(name, default="Message"):
    """A name that is safe as a Windows file name."""
    s = re.sub(r"[^A-Za-z0-9 _.-]+", "", str(name)).strip(" .")
    return s[:40] or default


def find_containers(folder):
    """Voice Record/Play item folders under the Thetis folder: [{id, slots, modified}]."""
    found = []
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return found
    for name in names:
        full = os.path.join(folder, name)
        if not GUID_RE.match(name) or not os.path.isdir(full):
            continue
        slots, newest = [], 0.0
        try:
            for f in os.listdir(full):
                m = SLOT_RE.match(f)
                if m:
                    slots.append(int(m.group(1)))
                    newest = max(newest, os.path.getmtime(os.path.join(full, f)))
        except OSError:
            continue
        found.append({"id": name.lower(), "folder_name": name, "slots": sorted(set(slots)),
                      "modified": datetime.datetime.fromtimestamp(newest).strftime("%Y-%m-%d %H:%M") if newest else ""})
    return found


def slot_destination(folder, container_id, slot):
    """Full path of slot_N.wav, only inside a container folder that really exists."""
    slot = int(slot)
    if not 1 <= slot <= MAX_SLOTS:
        raise ValueError("The slot number must be 1 to %d." % MAX_SLOTS)
    real = {c["id"]: c["folder_name"] for c in find_containers(folder)}
    if str(container_id).lower() not in real:
        raise ValueError("That Voice Record/Play folder was not found in %s. Press 'Find Thetis folders'." % folder)
    return os.path.join(folder, real[str(container_id).lower()], "slot_%d.wav" % slot)


def wavelist_destination(folder, name, side):
    return os.path.join(folder, WAVELIST_SUBFOLDER, "%s - %s.wav" % (safe_name(name), side))


def recording_json(wav_data_len, seconds, rate, side):
    """The details file Thetis writes beside its own recordings."""
    return {"utc_time": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"), "frequency": "",
            "mode": side, "band": "", "wav_file": "", "wav_file_size_bytes": wav_data_len,
            "wav_file_last_write_utc": "", "play_duration_seconds": round(seconds, 3),
            "sample_rate": rate, "bit_depth": 16, "channels": 1, "format_tag": 1,
            "tag_description": "PCM 16-bit", "mp3_file": "", "mp3_file_size_bytes": 0}


def copy_commands(src_files, dst_files):
    """The same copy as plain commands the user could paste into a Command Prompt."""
    if os.name == "nt":
        return ['copy /Y "%s" "%s"' % (s, d) for s, d in zip(src_files, dst_files)]
    return ['cp -f "%s" "%s"' % (s, d) for s, d in zip(src_files, dst_files)]


def put_file(src, dst, backup_dir):
    """Copy src to dst.  An existing dst is copied to backup_dir first.  Returns the backup path or ''."""
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    backup = ""
    if os.path.exists(dst):
        os.makedirs(backup_dir, exist_ok=True)
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        parent = os.path.basename(os.path.dirname(dst))
        name = "%s_%s_%s" % (stamp, parent[:8], os.path.basename(dst))
        backup, n = os.path.join(backup_dir, name), 2
        while os.path.exists(backup):                 # never overwrite an earlier backup (or the file being restored)
            backup, n = os.path.join(backup_dir, "%d_%s" % (n, name)), n + 1
        shutil.copy2(dst, backup)
    tmp = dst + ".cp_tmp"
    shutil.copyfile(src, tmp)
    os.replace(tmp, dst)
    return backup


if __name__ == "__main__":
    # used by the installer: python callpaint_thetis.py --where
    import sys
    folder = thetis_folder(sys.argv[2] if len(sys.argv) > 2 else "")
    items = find_containers(folder)
    print("FOLDER=%s" % folder)
    print("EXISTS=%s" % ("yes" if os.path.isdir(folder) else "no"))
    print("ITEMS=%d" % len(items))
