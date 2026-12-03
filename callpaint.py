#!/usr/bin/env python3
"""
callpaint.py - CallPaint: type a message, make audio that paints it on
a receiver's waterfall, save it, and put it into a Thetis slot or the Thetis
WaveList Player.  IT CANNOT TRANSMIT: it opens no connection to a radio or an
amplifier.  It only makes sound files and copies them where you tell it to.

Design and on-air testing: KW4EX.  No warranty, use at your own risk.

HOW THE PROGRAM FLOWS
  main()                 starts a small web server on this computer only
  page.html              your browser shows it and sends your button presses back
  Library.make_draft     Create: builds the audio in memory (nothing saved yet)
  Library.save           Save: writes the .wav and .json into the Messages folder
  Library.prepare_thetis builds the file for LSB or USB and works out where it goes
  Library.copy_thetis    copies it (an old file is backed up first)
  callpaint_engine.py    the engine: letters -> dots -> tones
  callpaint_thetis.py    finds Thetis's folders and copies files
"""
import time
import argparse
import datetime
import json
import os
import re
import subprocess
import sys
import threading
import urllib.request
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import callpaint_engine
import callpaint_files as fm
import callpaint_thetis as th

VERSION = "0.4.0d"
HERE = os.path.dirname(os.path.abspath(__file__))
PORT = 8095                       # KPA Bridge uses 8080, so both can run together
ID_RE = re.compile(r"^[A-Z0-9_-]{1,80}$", re.I)

DEFAULTS = {"call": "", "cw": "none", "wpm": 20, "pitch": 350, "speed": "normal", "gap": 1, "height": 1,
            "low": 600, "high": 2600, "max_seconds": 30, "folder": "",
            "sideband": "LSB", "thetis_folder": ""}


def clean_settings(d):
    s = dict(DEFAULTS)
    s.update({k: d[k] for k in DEFAULTS if k in d})
    s["call"] = str(s["call"]).upper().strip()[:12]
    if s["call"]:
        callpaint_engine.clean_call(s["call"])
    if s["cw"] not in ("none", "together", "after"):
        s["cw"] = "none"
    if s["speed"] not in callpaint_engine.ROW_SAMPLES:
        s["speed"] = "normal"
    if s["sideband"] not in ("LSB", "USB"):
        s["sideband"] = "LSB"
    for key, lo, hi in (("wpm", 5, 20), ("pitch", 200, 2900), ("low", 300, 2000), ("gap", 1, 3), 
                        ("high", 1100, 2800), ("max_seconds", 5, 60)):
        s[key] = max(lo, min(hi, int(s[key])))
    if s["high"] - s["low"] < 800:
        raise ValueError("The text range must be at least 800 Hz wide.")
    s["height"] = callpaint_engine.clean_height(s["height"])
    s["folder"] = str(s["folder"]).strip()
    s["thetis_folder"] = str(s["thetis_folder"]).strip()
    return s


def write_file(path, data):
    """Write to a temporary file first, so a crash cannot leave half a file."""
    with open(path + ".tmp", "wb") as f:
        f.write(data)
    os.replace(path + ".tmp", path)


def read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default
    except (OSError, ValueError) as e:
        print("Could not read %s (%s); starting it fresh." % (os.path.basename(path), e))
        return default


class Library:
    def __init__(self, base):
        self.base = base
        self.settings_file = os.path.join(base, "callpaint_settings.json")
        self.registry_file = os.path.join(base, "callpaint_registry.json")
        self.lock = threading.Lock()
        self.draft = None
        self.settings = dict(DEFAULTS)
        try:
            self.settings = clean_settings(read_json(self.settings_file, {}))
        except (ValueError, TypeError) as e:
            print("Settings file is not valid, using the standard settings:", e)
        self.registry = read_json(self.registry_file, {"nicknames": {}, "slots": {}})
        self.registry.setdefault("nicknames", {})
        self.registry.setdefault("slots", {})

    # ---- folders -------------------------------------------------------
    def folder(self):
        path = self.settings["folder"] or os.path.join(self.base, "Messages")
        os.makedirs(path, exist_ok=True)
        return path

    def exports(self):
        path = os.path.join(self.base, "Thetis_Exports")
        os.makedirs(path, exist_ok=True)
        return path

    def thetis_dir(self):
        return th.thetis_folder(self.settings["thetis_folder"])

    # ---- settings ------------------------------------------------------
    def save_settings(self, d):
        new = clean_settings(d)
        for key in ("folder", "thetis_folder"):
            if new[key] and not os.path.isabs(new[key]):
                raise ValueError(r"Give the full folder path, for example C:\RadioScripts\Paint_Messages")
        if new["folder"]:
            os.makedirs(new["folder"], exist_ok=True)
        write_file(self.settings_file, json.dumps(new, indent=2).encode())
        self.settings = new

    def recipe(self):
        s = self.settings
        return {k: s[k] for k in ("call", "wpm", "pitch", "speed", "low", "high", "gap", "height")}

    # ---- create / save -------------------------------------------------
    def estimate(self, text):
        s = self.settings
        e = callpaint_engine.estimate(text, call=s["call"], wpm=s["wpm"], speed=s["speed"],
                               gap=s["gap"], low=s["low"], high=s["high"], height=s["height"])
        for k in ("none", "together", "after"):
            if e[k] is not None:
                e[k] = round(e[k], 1)
        e["letter_seconds"] = round(e["letter_seconds"], 1)
        e["limit"] = s["max_seconds"]
        return e

    def audio(self, text, cw, recipe, mirror=False):
        return callpaint_engine.build(text, cw=cw, call=recipe["call"], wpm=recipe["wpm"], pitch=recipe["pitch"],
                               speed=recipe["speed"], low=recipe["low"], high=recipe["high"],
                               gap=recipe.get("gap", 1), height=recipe.get("height", 1), mirror=mirror)

    def make_draft(self, text, cw):
        recipe = self.recipe()
        r = self.audio(text, cw, recipe)
        if r["seconds"] > self.settings["max_seconds"]:
            raise ValueError("This message takes %.0f seconds. Your limit is %d seconds "
                             "(shorten it, or change Settings)." % (r["seconds"], self.settings["max_seconds"]))
        text_out = "\n".join(r["lines"])
        info = {"text": text_out, "cw": cw, "seconds": round(r["seconds"], 1), "rows": r["rows"], "letter_seconds": round(r["letter_seconds"], 1),
                "name": th.safe_name(" ".join(r["lines"]), "Message"), "recipe": recipe}
        self.draft = (info, callpaint_engine.wav_bytes(r["samples"]))
        return info

    def save(self, name):
        with self.lock:
            if not self.draft:
                raise ValueError("Nothing to save. Press Create first.")
            info, wav = self.draft
            now = datetime.datetime.now()
            name = th.safe_name(name, info["name"])
            word = re.sub(r"[^A-Z0-9]+", "-", name.upper()).strip("-")[:30] or "MSG"
            stem = base = "%s_%s" % (now.strftime("%Y%m%d-%H%M%S"), word)
            n = 2
            while os.path.exists(os.path.join(self.folder(), stem + ".json")):
                stem, n = "%s_%d" % (base, n), n + 1
            info = dict(info, id=stem, name=name, made=now.strftime("%Y-%m-%d %H:%M"))
            write_file(os.path.join(self.folder(), stem + ".wav"), wav)
            write_file(os.path.join(self.folder(), stem + ".json"), json.dumps(info).encode())
            self.draft = None
            return info

    def path(self, ident, ext):
        if not ID_RE.match(str(ident)):
            raise ValueError("Unknown message.")
        return os.path.join(self.folder(), ident + ext)

    def messages(self):
        found = []
        for name in sorted(os.listdir(self.folder()), reverse=True):
            if name.endswith(".json"):
                try:
                    with open(os.path.join(self.folder(), name), encoding="utf-8") as f:
                        info = json.load(f)
                    if info["id"] + ".json" == name and os.path.exists(self.path(info["id"], ".wav")):
                        info.setdefault("name", th.safe_name(info["text"].replace("\n", " ")))
                        found.append(info)
                except (OSError, ValueError, KeyError, TypeError):
                    continue              # not one of ours: leave it alone
        return found

    def get(self, ident):
        for m in self.messages():
            if m["id"] == ident:
                return m
        raise ValueError("That message is no longer there.")

    def rename(self, ident, name):
        info = self.get(ident)
        info["name"] = th.safe_name(name, info["name"])
        write_file(self.path(ident, ".json"), json.dumps(info).encode())

    def delete(self, ident):
        self.get(ident)
        for ext in (".wav", ".json"):
            os.remove(self.path(ident, ext))

    # ---- Thetis --------------------------------------------------------
    def save_registry(self):
        write_file(self.registry_file, json.dumps(self.registry, indent=1).encode())

    def thetis_state(self):
        folder = self.thetis_dir()
        out = []
        for c in th.find_containers(folder):
            ours = self.registry["slots"].get(c["id"], {})
            out.append(dict(c, nickname=self.registry["nicknames"].get(c["id"], ""),
                            ours={n: v for n, v in ours.items() if int(n) in c["slots"]}))
        return {"folder": folder, "exists": os.path.isdir(folder), "containers": out,
                "wavelist": os.path.join(folder, th.WAVELIST_SUBFOLDER)}

    def set_nickname(self, cid, name):
        if cid not in [c["id"] for c in th.find_containers(self.thetis_dir())]:
            raise ValueError("That Voice Record/Play folder was not found.")
        name = th.safe_name(name, "")
        if name:
            self.registry["nicknames"][cid] = name
        else:
            self.registry["nicknames"].pop(cid, None)
        self.save_registry()

    def prepare_thetis(self, d):
        """Build the file for the chosen sideband and say where it would go. Copies nothing."""
        info = self.get(d["id"])
        side = d["side"]
        if side not in ("LSB", "USB"):
            raise ValueError("Choose LSB or USB.")
        target = d["target"]
        folder = self.thetis_dir()
        r = self.audio(info["text"], info["cw"], info["recipe"], mirror=(side == "LSB"))
        wav = callpaint_engine.wav_bytes(r["samples"])
        name = th.safe_name(info.get("name", ""), "Message")
        if target == "slot":
            dst = [th.slot_destination(folder, d["container"], d["slot"])]
            src = [os.path.join(self.exports(), "%s_%s.wav" % (name, side))]
            blobs = [wav]
            label = "slot %d of %s" % (int(d["slot"]), self.registry["nicknames"].get(d["container"].lower(), d["container"][:8]))
        elif target == "wavelist":
            dst = [th.wavelist_destination(folder, name, side)]
            dst.append(dst[0][:-4] + ".json")
            src = [os.path.join(self.exports(), "%s - %s.wav" % (name, side)),
                   os.path.join(self.exports(), "%s - %s.json" % (name, side))]
            meta = th.recording_json(len(wav), r["seconds"], callpaint_engine.RATE, side)
            meta["wav_file"] = os.path.basename(dst[0])
            blobs = [wav, json.dumps(meta, indent=2).encode()]
            label = "the WaveList Player folder"
        else:
            raise ValueError("Choose a slot or the WaveList Player.")
        for path, data in zip(src, blobs):
            write_file(path, data)
        return {"src": src, "dst": dst, "label": label, "side": side, "seconds": round(r["seconds"], 1),
                "exists": [os.path.exists(p) for p in dst], "commands": th.copy_commands(src, dst),
                "name": name}

    def copy_thetis(self, d):
        with self.lock:
            p = self.prepare_thetis(d)
            if any(p["exists"]) and not d.get("replace"):
                raise ValueError("There is already a file there. Tick 'Replace it' to continue "
                                 "(the old one is saved in Thetis_Backups first).")
            backups = [th.put_file(s, t, os.path.join(self.base, "Thetis_Backups")) for s, t in zip(p["src"], p["dst"])]
            written = []                                  # read each file back: the copy must really be there
            for s_, t_ in zip(p["src"], p["dst"]):
                if not os.path.isfile(t_) or os.path.getsize(t_) != os.path.getsize(s_):
                    raise ValueError("The copy could not be confirmed: %s is missing or the wrong size. "
                                     "Nothing else was changed. Check that the Thetis folder in Settings is the one Thetis uses "
                                     "and that you can write to it." % t_)
                written.append({"path": t_, "bytes": os.path.getsize(t_)})
            p["written"] = written
            if d["target"] == "slot":
                cid, n = d["container"].lower(), str(int(d["slot"]))
                self.registry["slots"].setdefault(cid, {})[n] = {
                    "name": p["name"], "side": p["side"],
                    "when": datetime.datetime.now().strftime("%Y-%m-%d %H:%M")}
                self.save_registry()
            p["backups"] = [b for b in backups if b]
            return p

    # ---- seeing and managing files ---------------------------------------
    def backups(self):
        path = os.path.join(self.base, "Thetis_Backups")
        os.makedirs(path, exist_ok=True)
        return path

    def wavelist_dir(self):
        return os.path.join(self.thetis_dir(), th.WAVELIST_SUBFOLDER)

    def folder_for(self, key):
        if key == "messages":
            return self.folder()
        if key == "exports":
            return self.exports()
        if key == "backups":
            return self.backups()
        raise ValueError("Unknown folder.")

    def files(self):
        """What is stored in this program's own three folders."""
        known = {m["id"]: m["name"] for m in self.messages()}
        thetis = self.thetis_dir()
        out = []
        for key, label, note in (
                ("messages", "Messages", "Your saved messages: a sound file (.wav) and a details file (.json) for each."),
                ("exports", "Thetis_Exports", "The LSB or USB files made just before copying into Thetis. Safe to delete."),
                ("backups", "Thetis_Backups", "Copies of Thetis files that were replaced or removed through this program.")):
            folder = self.folder_for(key)
            rows = fm.list_folder(folder)
            for r in rows:
                stem, ext = os.path.splitext(r["name"])
                if key == "messages":
                    r["message"] = known.get(stem, "") if ext.lower() in (".wav", ".json") else ""
                if key == "backups":
                    target = fm.restore_target(r["name"], thetis)
                    r["restore"] = target[1] if target else ""
            out.append({"key": key, "label": label, "note": note, "path": folder, "files": rows,
                        "bytes": sum(r["size"] for r in rows)})
        return {"folders": out}

    def file_path(self, key, name):
        return fm.safe_child(self.folder_for(key), name)

    def delete_file(self, key, name):
        with self.lock:
            path = self.file_path(key, name)
            stem, ext = os.path.splitext(name)
            if key == "messages" and ext.lower() in (".wav", ".json") and stem in {m["id"] for m in self.messages()}:
                self.delete(stem)                       # a saved message: sound and details go together
                return {"removed": [stem + ".wav", stem + ".json"]}
            os.remove(path)
            return {"removed": [name]}

    def open_folder(self, key, opener=None):
        paths = {"thetis": self.thetis_dir(), "wavelist": self.wavelist_dir()}
        path = paths[key] if key in paths else self.folder_for(key)
        fm.open_folder(path, opener)

    def thetis_manage(self):
        """Every slot file in every Voice Record/Play item, and the WaveList files this program put there."""
        folder = self.thetis_dir()
        items = []
        for c in th.find_containers(folder):
            full = os.path.join(folder, c["folder_name"])
            ours = self.registry["slots"].get(c["id"], {})
            have = {r["name"].lower(): r for r in fm.list_folder(full)}
            slots = []
            for n in c["slots"]:
                wav = have.get("slot_%d.wav" % n)
                if not wav:
                    continue
                row = {"slot": n, "size": wav["size"], "modified": wav["modified"], "seconds": wav["seconds"],
                       "details": ("slot_%d.json" % n) in have, "ours": ours.get(str(n), None), "mode": ""}
                if row["details"]:
                    meta = read_json(os.path.join(full, "slot_%d.json" % n), {})
                    row["mode"] = str(meta.get("mode", ""))[:12] if isinstance(meta, dict) else ""
                slots.append(row)
            items.append({"id": c["id"], "nickname": self.registry["nicknames"].get(c["id"], ""), "slots": slots})
        wl = self.wavelist_dir()
        return {"folder": folder, "exists": os.path.isdir(folder), "items": items,
                "wavelist": {"path": wl, "files": fm.list_folder(wl)}}

    def thetis_file_path(self, container, slot):
        path = th.slot_destination(self.thetis_dir(), container, slot)
        if not os.path.isfile(path):
            raise ValueError("That slot has no file.")
        return path

    def wavelist_path(self, name):
        return fm.safe_child(self.wavelist_dir(), name)

    def thetis_remove(self, d):
        """Take a file out of Thetis by MOVING it (with its details file) into Thetis_Backups."""
        with self.lock:
            moved = []
            if d.get("wavelist"):
                path = self.wavelist_path(d["wavelist"])
                stem = os.path.splitext(path)[0]
                parts = [path] + ([stem + ".json"] if path.lower().endswith(".wav") and os.path.isfile(stem + ".json") else [])
            else:
                path = self.thetis_file_path(d["container"], d["slot"])
                js = path[:-4] + ".json"
                parts = [path] + ([js] if os.path.isfile(js) else [])
                self.registry["slots"].get(d["container"].lower(), {}).pop(str(int(d["slot"])), None)
                self.save_registry()
            for p in parts:
                moved.append(os.path.basename(fm.move_aside(p, self.backups())))
            return {"moved": moved}

    def restore_backup(self, d):
        """Copy a backup back to where it came from. The file now there (if any) is saved to backups first."""
        with self.lock:
            src = self.file_path("backups", d["name"])
            target = fm.restore_target(d["name"], self.thetis_dir())
            if not target:
                raise ValueError("The original place of this backup cannot be told for certain. "
                                 "Use Download and put it where you want it yourself.")
            dst = target[0]
            if os.path.exists(dst) and not d.get("replace"):
                raise ValueError("There is already a file there. Tick Replace to continue.")
            th.put_file(src, dst, self.backups())
            return {"restored_to": dst, "label": target[1]}



def _disposition(name):
    """A download header that survives any file name."""
    plain = re.sub(r'[^A-Za-z0-9._ -]', "_", name)
    return 'attachment; filename="%s"; filename*=UTF-8\'\'%s' % (plain, urllib.parse.quote(name))


def make_handler(lib, port, stop):
    hosts = {"127.0.0.1:%d" % port, "localhost:%d" % port}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, code, body, kind="application/json", extra=()):
            if not isinstance(body, bytes):
                body = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for k, v in extra:
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def watch_page(self, pid):
            """A page keeps this connection open while it is shown. When the browser closes it, the
            connection breaks at once, so the program knows the page is gone (more sure than a goodbye)."""
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.close_connection = True
            try:
                while True:
                    PRESENCE.hello(pid)
                    self.wfile.write(b": still open\n\n")
                    self.wfile.flush()
                    time.sleep(2)
            except OSError:
                pass
            PRESENCE.goodbye(pid)

        def do_GET(self):
            if self.headers.get("Host") not in hosts:
                return self.reply(403, {"message": "This page works on this computer only."})
            path, _, query = self.path.partition("?")
            try:
                if path == "/":
                    with open(os.path.join(HERE, "page.html"), "rb") as f:
                        return self.reply(200, f.read(), "text/html; charset=utf-8")
                if path == "/help":
                    with open(os.path.join(HERE, "CallPaint_Help.html"), "rb") as f:
                        return self.reply(200, f.read(), "text/html; charset=utf-8")
                if path == "/icon.png":
                    with open(os.path.join(HERE, "callpaint_icon.png"), "rb") as f:
                        return self.reply(200, f.read(), "image/png")
                if path == "/whoami":
                    return self.reply(200, {"app": "CallPaint", "version": VERSION})
                if path == "/events":
                    return self.watch_page(urllib.parse.parse_qs(query).get("id", [""])[0])
                if path == "/files":
                    return self.reply(200, lib.files())
                if path == "/thetis_manage":
                    return self.reply(200, lib.thetis_manage())
                if path.startswith(("/f/", "/tf/", "/tw/")):
                    parts = [urllib.parse.unquote(x) for x in path.split("/")[2:]]
                    if path.startswith("/f/") and len(parts) == 2:
                        full, name = lib.file_path(parts[0], parts[1]), parts[1]
                    elif path.startswith("/tf/") and len(parts) == 2:
                        full = lib.thetis_file_path(parts[0], parts[1])
                        name = "slot_%d.wav" % int(parts[1])
                    elif path.startswith("/tw/") and len(parts) == 1:
                        full, name = lib.wavelist_path(parts[0]), parts[0]
                    else:
                        raise ValueError("Not found")
                    with open(full, "rb") as f:
                        data = f.read()
                    extra = [("Content-Disposition", _disposition(name))] if query == "download" else []
                    return self.reply(200, data, fm.content_type(name) if query != "download" else "application/octet-stream", extra)
                if path == "/state":
                    return self.reply(200, {"version": VERSION, "settings": lib.settings,
                                            "folder": lib.folder(), "messages": lib.messages(),
                                            "windows": os.name == "nt"})
                if path == "/thetis":
                    return self.reply(200, lib.thetis_state())
                if path == "/draft.wav" and lib.draft:
                    return self.reply(200, lib.draft[1], "audio/wav")
                if path.startswith("/wav/"):
                    ident = path[5:]
                    with open(lib.path(ident, ".wav"), "rb") as f:
                        extra = [("Content-Disposition", 'attachment; filename="%s.wav"' % ident)] \
                            if query == "download" else []
                        return self.reply(200, f.read(), "audio/wav", extra)
            except (OSError, ValueError) as e:
                return self.reply(404, {"message": str(e)})
            self.reply(404, {"message": "Not found"})

        def do_POST(self):
            origin = self.headers.get("Origin")
            if (self.headers.get("Host") not in hosts
                    or (origin and origin.split("//")[-1] not in hosts)
                    or self.headers.get("Content-Type", "").split(";")[0] != "application/json"):
                return self.reply(403, {"message": "Refused."})
            try:
                size = int(self.headers.get("Content-Length", 0))
                if not 0 <= size <= 10000:
                    raise ValueError("Request too large.")
                d = json.loads(self.rfile.read(size) or b"{}")
                p = self.path
                if p == "/ping":
                    PRESENCE.hello(d.get("id", ""))
                    return self.reply(200, {"ok": True})
                if p == "/bye":
                    PRESENCE.goodbye(d.get("id", ""))
                    return self.reply(200, {"ok": True})
                if p == "/estimate":
                    return self.reply(200, {"ok": True, "estimate": lib.estimate(d["text"])})
                if p == "/create":
                    return self.reply(200, {"ok": True, "info": lib.make_draft(d["text"], d["cw"])})
                if p == "/save":
                    return self.reply(200, {"ok": True, "info": lib.save(d.get("name", ""))})
                if p == "/rename":
                    lib.rename(d["id"], d["name"])
                    return self.reply(200, {"ok": True})
                if p == "/delete":
                    lib.delete(d["id"])
                    return self.reply(200, {"ok": True})
                if p == "/settings":
                    lib.save_settings(d)
                    return self.reply(200, {"ok": True})
                if p == "/nickname":
                    lib.set_nickname(str(d["container"]).lower(), d["name"])
                    return self.reply(200, {"ok": True})
                if p == "/thetis_prepare":
                    return self.reply(200, {"ok": True, "plan": lib.prepare_thetis(d)})
                if p == "/thetis_copy":
                    return self.reply(200, {"ok": True, "result": lib.copy_thetis(d)})
                if p == "/file_delete":
                    return self.reply(200, {"ok": True, "result": lib.delete_file(d["key"], d["name"])})
                if p == "/open_folder":
                    lib.open_folder(d["key"])
                    return self.reply(200, {"ok": True})
                if p == "/thetis_remove":
                    return self.reply(200, {"ok": True, "result": lib.thetis_remove(d)})
                if p == "/restore":
                    return self.reply(200, {"ok": True, "result": lib.restore_backup(d)})
                if p == "/restart":
                    RESTART["on"] = True
                    self.reply(200, {"ok": True})
                    return stop()
                if p == "/quit":
                    self.reply(200, {"ok": True})
                    return stop()
                self.reply(404, {"message": "Not found"})
            except (OSError, ValueError, KeyError, TypeError) as e:
                self.reply(400, {"ok": False, "message": str(e)})

    return Handler


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"    # on Windows this would allow two copies


class Presence:
    """Knows which browser pages are open, so the program can stop itself when the last one is closed.
    Each open page says hello every few seconds and says goodbye when it is closed or reloaded."""
    GRACE = 12      # seconds to wait after the last goodbye (a reload says goodbye and hello again at once)
    STALE = 240     # a page silent this long is taken to be gone (browsers slow down hidden tabs)
    NEVER = 300     # nobody ever opened the page within this many seconds of starting: stop

    def __init__(self, clock=time.monotonic):
        self.clock, self.pages, self.seen, self.empty_since = clock, {}, False, None
        self.started = clock()

    def hello(self, pid):
        self.pages[str(pid)[:40]] = self.clock()
        self.seen, self.empty_since = True, None

    def goodbye(self, pid):
        self.pages.pop(str(pid)[:40], None)
        if not self.pages and self.empty_since is None:
            self.empty_since = self.clock()

    def should_quit(self):
        now = self.clock()
        for k, v in list(self.pages.items()):
            if now - v > self.STALE:
                del self.pages[k]
        if self.pages:
            return False
        if not self.seen:
            return now - self.started > self.NEVER
        if self.empty_since is None:
            self.empty_since = now
        return now - self.empty_since >= self.GRACE


PRESENCE = Presence()
RESTART = {"on": False}      # set by the page's 'Stop and start again'


def start(base, port):
    holder = {}
    stop = lambda: threading.Thread(target=holder["s"].shutdown, daemon=True).start()
    holder["s"] = Server(("127.0.0.1", port), make_handler(Library(base), port, stop))
    return holder["s"]


def stop_running(port):
    """Ask a running copy to stop (used by Stop_CallPaint.bat)."""
    req = urllib.request.Request("http://127.0.0.1:%d/quit" % port, b"{}", {"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=5).read()
        print("CallPaint was stopped.")
        return 0
    except OSError:
        print("CallPaint is not running.")
        return 0


def already_running(port):
    """True when a CallPaint is answering on this port."""
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d/whoami" % port, timeout=3) as r:
            return json.loads(r.read()).get("app") == "CallPaint"
    except (OSError, ValueError):
        return False


def relaunch():
    """Start a fresh copy (after 'Stop and start again'). It outlives this one."""
    time.sleep(1.5)
    log = open(os.path.join(HERE, "callpaint_run.log"), "a")
    kw = dict(cwd=HERE, stdin=subprocess.DEVNULL, stdout=log, stderr=log, close_fds=True)
    if os.name == "nt":
        kw["creationflags"] = 0x00000008 | 0x00000200      # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    else:
        kw["start_new_session"] = True
    subprocess.Popen([sys.executable, "-u", "-B", os.path.abspath(__file__)] + sys.argv[1:], **kw)


def main():
    ap = argparse.ArgumentParser(description="CallPaint %s (cannot transmit)" % VERSION)
    ap.add_argument("--port", type=int, default=PORT)
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--stop", action="store_true", help="close a running copy")
    ap.add_argument("--autoquit", action="store_true", help="stop by itself when the browser page is closed")
    ap.add_argument("--version", action="store_true")
    a = ap.parse_args()
    if a.version:
        print(VERSION)
        return 0
    if a.stop:
        return stop_running(a.port)
    url = "http://127.0.0.1:%d/" % a.port
    try:
        server = start(HERE, a.port)
    except OSError as e:
        if already_running(a.port):
            print("CallPaint is already running. Opening %s?again=1 (it asks what to do)" % url)
            if not a.no_browser:
                webbrowser.open(url + "?again=1")
        else:
            print("Port %d is busy with another program (%s). Use --port to pick another." % (a.port, e))
        return 0
    print("CallPaint %s is running.  Page: %s\nThis program cannot transmit.\n"
          "To stop: press 'Stop program' on the page%s." % (VERSION, url, ", or close the page" if a.autoquit else ", or close this window"))
    if not a.no_browser:
        webbrowser.open(url)
    if a.autoquit:
        def watch():
            while True:
                time.sleep(2)
                if PRESENCE.should_quit():
                    server.shutdown()
                    return
        threading.Thread(target=watch, daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    server.server_close()
    if RESTART["on"]:
        relaunch()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except BaseException:                      # when run without a window, keep a note of what went wrong
        import traceback
        try:
            with open(os.path.join(HERE, "CallPaint_error.txt"), "w") as f:
                f.write(traceback.format_exc())
        except OSError:
            pass
        raise
