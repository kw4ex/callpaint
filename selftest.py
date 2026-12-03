#!/usr/bin/env python3
"""Self-test for CallPaint.  Uses only temporary folders; touches no radio and no real Thetis folder.
Checks that the audio really draws the letters (read back with an independent tone detector),
the CW really spells the callsign, and the save / Thetis copy / delete buttons behave."""
import json, math, os, tempfile, threading, urllib.request, urllib.error
import callpaint_engine as p
import callpaint_thetis as th
import callpaint as t

fails = []
def check(name, ok):
    print(("PASS " if ok else "FAIL ") + name)
    if not ok:
        fails.append(name)

def level(block, freq):
    """how much of one frequency is in a block (Goertzel)"""
    c = 2 * math.cos(2 * math.pi * freq / p.RATE)
    a = b = 0.0
    for v in block:
        a, b = v + c * a - b, a
    return math.sqrt(max(a * a + b * b - c * a * b, 0)) / len(block)

def read_back(r, mirror=False, low=600, high=2600, speed="normal", height=1):
    n, rows = int(p.ROW_SAMPLES[speed] * height), r["rows"]
    col, seen = (high - low) / len(rows[0]), []
    for k in range(len(rows)):
        s = r["samples"][p.RATE // 5 + k * n: p.RATE // 5 + (k + 1) * n]
        nb = p.ROW_SAMPLES[speed]                        # the tones sit on bins of the base row length
        e = [sum(level(s, round((low + (i + q) * col) * nb / p.RATE) * p.RATE / nb) for q in (.2, .5, .8)) for i in range(len(rows[0]))]
        top = max(e)
        bits = "".join("1" if top > .001 and x > top * .4 else "0" for x in e)
        seen.append(bits[::-1] if mirror else bits)
    return seen

for mirror in (False, True):
    r = p.build("KW4EX", mirror=mirror)
    check("audio reads back as the picture (%s sideband)" % ("lower" if mirror else "upper"),
          read_back(r, mirror) == r["rows"])
check("widest message reads back", read_back(p.build("ABCDEFGHIJ\n0123456789")) == p.build("ABCDEFGHIJ\n0123456789")["rows"])
for gap in (1, 2, 3):
    r = p.build("KW4EX", gap=gap)
    check("letter spacing %d: %d columns, reads back" % (gap, len(r["rows"][0])),
          len(r["rows"][0]) == 25 + 4 * gap + (0 if 25 + 4 * gap >= p.MIN_COLUMNS else p.MIN_COLUMNS - 25 - 4 * gap)
          and read_back(r) == r["rows"])
check("wider spacing has wider letters gap", "00000" in p.build("KW", gap=3)["rows"][0] and "00000" not in p.build("KW", gap=1)["rows"][0].strip("0"))
for speed, low, high, gap in (("fast", 1200, 2000, 2), ("veryfast", 600, 2600, 1), ("slow", 900, 2300, 1)):
    r = p.build("KW4EX", speed=speed, low=low, high=high, gap=gap)
    check("%s speed, %d-%d Hz reads back (%.1f s)" % (speed, low, high, r["seconds"]),
          read_back(r, False, low, high, speed) == r["rows"])
check("faster speed is shorter", p.build("KW4EX", speed="fast")["seconds"] < p.build("KW4EX")["seconds"] < p.build("KW4EX", speed="slow")["seconds"])
try:
    p.build("KW4EX", speed="veryfast", low=1200, high=2000); check("too-tight speed/width refused", False)
except ValueError as e:
    check("too-tight speed/width refused with advice", "slower speed" in str(e))

# ---- text height: each dot row lasts 1-4 times as long ----------------------
base = p.build("KW4EX")
for h in (0.25, 0.5, 1, 2, 3, 4):
    r = p.build("KW4EX", height=h, low=300, high=2800) if h < 1 else p.build("KW4EX", height=h)
    want = 0.4 + len(r["rows"]) * p.ROW_SAMPLES["normal"] * h / p.RATE
    check("height %sx: length %.2f s is as expected" % (h, r["seconds"]), abs(r["seconds"] - want) < 0.01)
    check("height %sx: reads back as the same picture" % h, read_back(r, False, 300 if h < 1 else 600, 2800 if h < 1 else 2600, "normal", h) == (base["rows"] if h >= 1 else r["rows"]))
    check("height %sx: estimate matches the real build" % h, abs(p.estimate("KW4EX", height=h, low=300, high=2800)["none"] - r["seconds"]) < 0.01)
    check("height %sx: letter height %.2f s" % (h, r["letter_seconds"]), abs(r["letter_seconds"] - 7 * 0.3413 * h) < 0.05
          and abs(p.estimate("KW4EX", height=h, low=300, high=2800)["letter_seconds"] - r["letter_seconds"]) < 0.001)
r3 = p.build("KW4EX", height=3); n = p.ROW_SAMPLES["normal"]
mid = p.RATE // 5 + 3 * 3 * n                           # row 3 of the letters (has dots in it)
seg = r3["samples"][mid: mid + 3 * n]
steps = [abs(seg[i + 1] - seg[i]) for i in range(len(seg) - 1)]
joins = [abs(seg[j * n] - seg[j * n - 1]) for j in (1, 2)]
check("height: the repeats join without a click", max(joins) <= max(steps))
check("height: stays within the headroom", max(abs(v) for v in r3["samples"]) <= 0.81)
check("height: values outside 1-4 are limited, not accepted wildly", abs(p.build("KW4EX", height=9)["seconds"] - p.build("KW4EX", height=4)["seconds"]) < 0.001
      and p.clean_height(0) == 0.25 and p.clean_height(0.6) == 0.5 and p.clean_height(2.4) == 2)
check("height: CW 'after' and 'together' still work", p.build("KW4EX", cw="after", call="KW4EX", height=2)["seconds"] > p.build("KW4EX", height=2)["seconds"]
      and abs(p.estimate("KW4EX", call="KW4EX", height=2)["after"] - p.build("KW4EX", cw="after", call="KW4EX", height=2)["seconds"]) < 0.01)
try:
    p.build("KW4EX", height=0.25, low=1200, high=2000); check("quarter height with a narrow range is refused", False)
except ValueError as ex:
    check("quarter height with a narrow range is refused, with advice", "taller text" in str(ex))
try:
    p.build("KW4EX", speed="veryfast", low=1200, high=2000, height=4); check("tall veryfast too-tight is still refused", False)
except ValueError:
    check("tall veryfast too-tight is still refused", True)

# ---- the program stops itself when the browser page is closed ---------------
now = [0.0]; pr = t.Presence(lambda: now[0])
check("presence: nothing yet, so keep waiting", pr.should_quit() is False)
now[0] = t.Presence.NEVER + 1
check("presence: nobody ever opened the page, so stop", pr.should_quit() is True)
pr = t.Presence(lambda: now[0]); now[0] += 10; pr.hello("a"); now[0] += 5; pr.hello("b")
pr.goodbye("a"); now[0] += 100
check("presence: another page is still open, keep running", pr.should_quit() is False)
pr.goodbye("b"); now[0] += t.Presence.GRACE - 1
check("presence: last page closed but not yet long enough (a reload)", pr.should_quit() is False)
pr.hello("c")                                         # the reloaded page says hello
now[0] += 500; pr.hello("c"); now[0] += 10
check("presence: a reloaded page keeps it alive", pr.should_quit() is False)
pr.goodbye("c"); now[0] += t.Presence.GRACE + 1
check("presence: last page closed for good, stop", pr.should_quit() is True)
pr = t.Presence(lambda: now[0]); pr.hello("d"); now[0] += t.Presence.STALE + 5
check("presence: a page silent for a long time (browser crashed) counts as gone", pr.should_quit() is False)
now[0] += t.Presence.GRACE + 1
check("presence: ...and then the program stops", pr.should_quit() is True)

def decode_cw(samples, wpm=20, pitch=350):
    step = int(p.RATE * 1.2 / wpm)
    start = next(i for i, v in enumerate(samples) if abs(v) > .05)
    on = [level(samples[i:i + step], pitch) > .1 for i in range(start - 1, len(samples) - step, step)]
    code = "".join("1" if x else "0" for x in on).strip("0")
    out = ""
    for letter in code.split("000"):
        sym = "".join("." if m == "1" else "-" for m in letter.strip("0").split("0"))
        out += {v: k for k, v in p.MORSE.items()}.get(sym, "?")
    return out

for call in ("KW4EX", "N0CALL/4"):
    check("CW spells " + call, decode_cw(p.morse_audio(call, 20, 350)) == call)
check("CW speed is capped at 20 wpm", len(p.morse_audio("E", 40, 350)) == int(p.RATE * 1.2 / 20))
a, b, c = (p.build("KW4EX", cw=m, call="KW4EX") for m in ("none", "after", "together"))
check("'after' is longer than no CW", b["seconds"] > a["seconds"] + 3)
check("'together' puts a tone at the CW pitch", level(c["samples"][6000:6700], 350) > .03 and level(a["samples"][6000:6700], 350) < .01)
check("CW 'after' is heard after the picture ends", decode_cw(b["samples"][int(a["seconds"] * p.RATE):]) == "KW4EX")
est = p.estimate("KW4EX", call="KW4EX")
check("time estimate matches the real build",
      all(abs(est[m] - p.build("KW4EX", cw=m, call="KW4EX")["seconds"]) < 0.01 for m in ("none", "together", "after")))
for bad in ("", "A" * 11, "A\nB\nC\nD\nE", "HI@"):
    try:
        p.build(bad); check("refuses %r" % bad, False)
    except ValueError:
        check("refuses %r" % bad, True)

# ---- Thetis folder handling on a fake Thetis folder -------------------------
with tempfile.TemporaryDirectory() as tmp:
    fake = os.path.join(tmp, "Thetis")
    ida, idb = "47c4de42-1012-40d1-b26a-4e079f768648", "61e42052-e66e-44bc-8222-7cde482e9f72"
    for d in (ida, idb, "quickrecord", "waverecord", "notaguid"):
        os.makedirs(os.path.join(fake, d))
    for n in (1, 2):
        open(os.path.join(fake, ida, "slot_%d.wav" % n), "wb").write(b"OLD%d" % n)
    open(os.path.join(fake, "LSB_3.664000MHz_old.wav"), "wb").write(b"x")
    found = th.find_containers(fake)
    check("finds only the ID-named folders", [c["id"] for c in found] == [ida, idb])
    check("lists the slots that have audio", found[0]["slots"] == [1, 2] and found[1]["slots"] == [])
    check("slot path is inside the real folder", th.slot_destination(fake, ida, 1) == os.path.join(fake, ida, "slot_1.wav"))
    for bad in (("../etc", 1), (ida, 0), (ida, 65), ("11111111-1111-1111-1111-111111111111", 1), ("quickrecord", 1)):
        try:
            th.slot_destination(fake, *bad); check("refuses slot target %r" % (bad,), False)
        except ValueError:
            check("refuses slot target %r" % (bad,), True)
    check("safe file names", th.safe_name('KW4EX/\\:*?"<>|') == "KW4EX" and th.safe_name("", "x") == "x")

    # ---- the program itself, over its web interface --------------------------
    base = os.path.join(tmp, "app"); os.makedirs(base)
    server = t.start(base, 8096)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    def call(path, body=None, headers=None):
        h = {"Content-Type": "application/json"}; h.update(headers or {})
        req = urllib.request.Request("http://127.0.0.1:8096" + path, None if body is None else json.dumps(body).encode(), h)
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()
    J = lambda x: json.loads(x[1])
    check("CW without a callsign is refused", call("/create", {"text": "KW4EX", "cw": "after"})[0] == 400)
    cfg = dict(t.DEFAULTS, call="kw4ex", thetis_folder=fake, gap=2, speed="fast", low=900, high=2300)
    check("settings saved", call("/settings", cfg)[0] == 200)
    # text height through the program
    e1 = J(call("/estimate", {"text": "KW4EX"}))["estimate"]
    call("/settings", dict(cfg, height=3))
    e3 = J(call("/estimate", {"text": "KW4EX"}))["estimate"]
    check("setting: taller text takes longer and the estimate says how tall", e3["none"] > e1["none"] * 2
          and abs(e3["letter_seconds"] - 3 * e1["letter_seconds"]) < 0.3)
    d3 = J(call("/create", {"text": "KW4EX", "cw": "none"}))["info"]
    check("setting: the draft records its height", d3["recipe"]["height"] == 3 and d3["letter_seconds"] == e3["letter_seconds"]
          and abs(d3["seconds"] - e3["none"]) < 0.06)
    call("/settings", dict(cfg, height=99)); e99 = J(call("/estimate", {"text": "KW4EX"}))["estimate"]
    call("/settings", dict(cfg, height=0.6)); e0 = J(call("/estimate", {"text": "KW4EX"}))["estimate"]
    check("setting: out-of-range height is limited", abs(e99["letter_seconds"] - 4 * e1["letter_seconds"]) < 0.4
          and abs(e0["letter_seconds"] - e1["letter_seconds"] / 2) < 0.1)
    check("setting: a rubbish height is refused", call("/settings", dict(cfg, height="tall"))[0] == 400)
    call("/settings", cfg)
    page_text0 = call("/")[1].decode()
    check("page says hello and goodbye", call("/ping", {"id": "x1"})[0] == 200 and call("/bye", {"id": "x1"})[0] == 200)
    check("page script sends hello and goodbye", "/ping" in page_text0 and "/bye" in page_text0)
    check("estimate endpoint", J(call("/estimate", {"text": "KW4EX"}))["estimate"]["after"] > 3)
    # ---- page, help and icon ------------------------------------------------
    st, page = call("/"); page = page.decode()
    check("page served", st == 200 and "CallPaint" in page)
    check("no sample callsign greyed in the message box", 'placeholder="KW4EX"' not in page and "placeholder='KW4EX'" not in page)
    check("settings not hidden in a drop-down", "<details" not in page)
    check("menu has Make, My files and Thetis files", all(x in page for x in ("data-view=\"make\"", "data-view=\"files\"", "data-view=\"thetis\"")))
    import re as _re
    keys = set(_re.findall(r'data-help="(\w+)"', page))
    helpjson = json.loads(_re.search(r"const HELP=(\{.*?\});\nconst \$", page, _re.S).group(1))
    check("every field with a ? has help text", keys and keys <= set(helpjson))
    st, hp = call("/help"); hp = hp.decode()
    check("help file served", st == 200 and "Field-by-field" in hp)
    check("help file explains every field", all(v[0] in hp for v in helpjson.values()))
    st, png = call("/icon.png")
    check("icon served", st == 200 and png[:8] == b"\x89PNG\r\n\x1a\n")
    check("create", call("/create", {"text": "kw4ex", "cw": "after"})[0] == 200)
    check("create alone saves nothing", J(call("/state"))["messages"] == [])
    saved = J(call("/save", {"name": "My call: KW4EX!"}))["info"]
    ident = saved["id"]
    check("name is cleaned and kept", saved["name"] == "My call KW4EX" and saved["recipe"]["gap"] == 2)
    check("saved message listed", [m["id"] for m in J(call("/state"))["messages"]] == [ident])
    check("rename", call("/rename", {"id": ident, "name": "Callsign"})[0] == 200 and J(call("/state"))["messages"][0]["name"] == "Callsign")
    check("audio file served", call("/wav/" + ident)[1][:4] == b"RIFF")
    check("path tricks refused", call("/wav/..%2F..%2Fpaint_settings")[0] == 404)
    check("other web sites refused", call("/delete", {"id": ident}, {"Origin": "http://evil.example"})[0] == 403)

    st = J(call("/thetis"))
    check("program sees the fake Thetis folder", st["exists"] and [c["id"] for c in st["containers"]] == [ida, idb])
    check("nickname saved", call("/nickname", {"container": ida, "name": "Main buttons"})[0] == 200
          and J(call("/thetis"))["containers"][0]["nickname"] == "Main buttons")
    plan = {"id": ident, "target": "slot", "side": "LSB", "container": ida, "slot": 1}
    pr = J(call("/thetis_prepare", plan))["plan"]
    check("preview copies nothing", open(os.path.join(fake, ida, "slot_1.wav"), "rb").read() == b"OLD1")
    check("copy command is shown", len(pr["commands"]) == 1 and "slot_1.wav" in pr["commands"][0] and pr["exists"] == [True])
    code, body = call("/thetis_copy", plan)
    check("an existing slot is NOT replaced without permission", code == 400 and open(os.path.join(fake, ida, "slot_1.wav"), "rb").read() == b"OLD1")
    res = J(call("/thetis_copy", dict(plan, replace=True)))["result"]
    check("copy reports the file it wrote and checked", res["written"] and all(os.path.getsize(w["path"]) == w["bytes"] > 1000 for w in res["written"]))
    new = open(os.path.join(fake, ida, "slot_1.wav"), "rb").read()
    check("slot file replaced with RIFF audio", new[:4] == b"RIFF")
    check("old slot file saved in Thetis_Backups", len(res["backups"]) == 1 and open(res["backups"][0], "rb").read() == b"OLD1")
    check("other slot untouched", open(os.path.join(fake, ida, "slot_2.wav"), "rb").read() == b"OLD2")
    check("slot remembered with our name", J(call("/thetis"))["containers"][0]["ours"]["1"]["name"] == "Callsign")
    lsb = new
    J(call("/thetis_copy", dict(plan, side="USB", replace=True)))
    usb = open(os.path.join(fake, ida, "slot_1.wav"), "rb").read()
    check("LSB and USB files differ", lsb != usb)
    new2 = dict(plan, slot=3)
    check("new empty slot needs no permission", call("/thetis_copy", new2)[0] == 200 and os.path.exists(os.path.join(fake, ida, "slot_3.wav")))
    check("target folder tricks refused", call("/thetis_copy", dict(plan, container="../.."))[0] == 400)
    wl = J(call("/thetis_copy", {"id": ident, "target": "wavelist", "side": "LSB"}))["result"]
    wav = os.path.join(fake, "CallPaint", "Callsign - LSB.wav")
    meta = json.load(open(wav[:-4] + ".json"))
    check("WaveList export writes wav and json", os.path.exists(wav) and meta["mode"] == "LSB" and meta["sample_rate"] == p.RATE
          and meta["wav_file"] == "Callsign - LSB.wav")
    check("Thetis's own old recordings untouched", open(os.path.join(fake, "LSB_3.664000MHz_old.wav"), "rb").read() == b"x")
    # ---- seeing and managing files ---------------------------------------------
    import callpaint_files as fm
    msgdir = os.path.join(base, "Messages")
    open(os.path.join(msgdir, "notes.txt"), "w").write("hi")
    open(os.path.join(msgdir, ".hidden"), "w").write("secret")
    byk = {f["key"]: f for f in J(call("/files"))["folders"]}
    mnames = {r["name"]: r for r in byk["messages"]["files"]}
    check("files: saved message files listed", ident + ".wav" in mnames and ident + ".json" in mnames)
    check("files: they belong to the message", mnames[ident + ".wav"]["message"] == "Callsign" and mnames[ident + ".wav"]["seconds"] > 1)
    check("files: foreign file is marked, hidden file is not shown", mnames["notes.txt"]["message"] == "" and ".hidden" not in mnames)
    check("files: exports and backups listed", len(byk["exports"]["files"]) >= 2 and len(byk["backups"]["files"]) >= 1)
    check("files: a backup knows where it came from",
          any("slot_1.wav" in r["restore"] for r in byk["backups"]["files"]))
    st, data = call("/f/messages/" + ident + ".wav")
    check("files: listen/download a message sound", st == 200 and data[:4] == b"RIFF")
    check("files: download a plain file", call("/f/messages/notes.txt?download")[1] == b"hi")
    for bad in ("..%2f..%2fapp%2fcallpaint_settings.json", "%2e%2e%2fcallpaint_settings.json", "..%5cx", ".hidden",
                "nothere.wav", "%2fetc%2fpasswd", ""):
        check("files: path trick refused %r" % bad, call("/f/messages/" + bad)[0] == 404)
    check("files: unknown folder refused", call("/f/thetis/x.wav")[0] == 404 and call("/f/secret/x.wav")[0] == 404)
    check("files: cross-site delete refused", call("/file_delete", {"key": "messages", "name": "notes.txt"}, {"Origin": "http://evil.example"})[0] == 403
          and os.path.exists(os.path.join(msgdir, "notes.txt")))
    for bad in ({"key": "messages", "name": "../x"}, {"key": "messages", "name": ".hidden"}, {"key": "messages", "name": "nothere.txt"},
                {"key": "thetis", "name": "slot_1.wav"}, {"key": "messages", "name": ""}):
        check("files: bad delete refused %r" % (bad,), call("/file_delete", bad)[0] == 400)
    check("files: foreign file deleted by itself", call("/file_delete", {"key": "messages", "name": "notes.txt"})[0] == 200
          and not os.path.exists(os.path.join(msgdir, "notes.txt")) and os.path.exists(os.path.join(msgdir, ident + ".wav")))
    check("files: hidden file untouched", os.path.exists(os.path.join(msgdir, ".hidden")))
    # deleting one half of a saved message removes both halves
    J(call("/create", {"text": "SECOND", "cw": "none"})); second = J(call("/save", {"name": "Second"}))["info"]["id"]
    r = J(call("/file_delete", {"key": "messages", "name": second + ".json"}))["result"]
    check("files: deleting one half deletes both", sorted(r["removed"]) == [second + ".json", second + ".wav"]
          and not os.path.exists(os.path.join(msgdir, second + ".wav")) and not os.path.exists(os.path.join(msgdir, second + ".json")))
    # Thetis side
    tm = J(call("/thetis_manage")); item = [i for i in tm["items"] if i["id"] == ida][0]
    slots = {x["slot"]: x for x in item["slots"]}
    check("thetis files: slots listed", sorted(slots) == [1, 2, 3])
    check("thetis files: CallPaint slot recognised, Thetis recording not", slots[1]["ours"]["name"] == "Callsign" and slots[2]["ours"] is None)
    check("thetis files: length read from real audio only", slots[1]["seconds"] > 1 and slots[2]["seconds"] is None)
    check("thetis files: WaveList files listed", any(x["name"] == "Callsign - LSB.wav" for x in tm["wavelist"]["files"]))
    check("thetis files: listen to a slot", call("/tf/%s/1" % ida)[1][:4] == b"RIFF" and call("/tf/%s/2" % ida)[1] == b"OLD2")
    for bad in ("/tf/%s/9" % ida, "/tf/..%%2f..%%2f/1", "/tf/%s/x" % ida, "/tf/%s/0" % ida, "/tf/%s/65" % ida, "/tw/..%2fx", "/tw/nothere.wav", "/tw/.hidden"):
        check("thetis files: path trick refused %s" % bad, call(bad)[0] == 404)
    check("thetis files: WaveList sound served", call("/tw/Callsign%20-%20LSB.wav")[1][:4] == b"RIFF")
    check("thetis files: take-out is possible only for real slots and items",
          all(call("/thetis_remove", b)[0] == 400 for b in ({"container": ida, "slot": 9}, {"container": "../..", "slot": 1},
                                                          {"container": ida, "slot": 0}, {"wavelist": "../x"}, {"wavelist": "nothere.wav"})))
    res = J(call("/thetis_remove", {"container": ida, "slot": 2}))["result"]
    check("thetis files: taken out of Thetis", not os.path.exists(os.path.join(fake, ida, "slot_2.wav")) and res["moved"][0].endswith("slot_2.wav"))
    moved = os.path.join(base, "Thetis_Backups", res["moved"][0])
    check("thetis files: it was MOVED to backups, not deleted", open(moved, "rb").read() == b"OLD2")
    check("thetis files: other slots untouched", os.path.exists(os.path.join(fake, ida, "slot_3.wav")) and os.path.exists(os.path.join(fake, ida, "slot_1.wav")))
    check("thetis files: Thetis's own loose recording untouched", open(os.path.join(fake, "LSB_3.664000MHz_old.wav"), "rb").read() == b"x")
    check("thetis files: remembered CallPaint slot forgotten when taken out",
          J(call("/thetis_remove", {"container": ida, "slot": 3}))["ok"] and "3" not in J(call("/thetis"))["containers"][0]["ours"])
    # restore
    check("restore: refused when the origin is unknown", call("/restore", {"name": res["moved"][0].replace(ida[:8], "ffffffff"), "replace": True})[0] == 400)
    open(os.path.join(base, "Thetis_Backups", "random.wav"), "wb").write(b"x")
    open(os.path.join(base, "Thetis_Backups", "20240101-000000_ffffffff_slot_9.wav"), "wb").write(b"x")
    check("restore: unknown or unmatched backups refused",
          call("/restore", {"name": "random.wav", "replace": True})[0] == 400
          and call("/restore", {"name": "20240101-000000_ffffffff_slot_9.wav", "replace": True})[0] == 400)
    check("restore: put back where it came from", call("/restore", {"name": res["moved"][0]})[0] == 200
          and open(os.path.join(fake, ida, "slot_2.wav"), "rb").read() == b"OLD2" and os.path.exists(moved))
    check("restore: needs permission to replace", call("/restore", {"name": res["moved"][0]})[0] == 400)
    nb = len(os.listdir(os.path.join(base, "Thetis_Backups")))
    check("restore: replacing saves what was there", call("/restore", {"name": res["moved"][0], "replace": True})[0] == 200
          and len(os.listdir(os.path.join(base, "Thetis_Backups"))) == nb + 1)
    wlres = J(call("/thetis_remove", {"wavelist": "Callsign - LSB.wav"}))["result"]
    check("thetis files: WaveList file and details moved", len(wlres["moved"]) == 2 and not os.path.exists(wav) and not os.path.exists(wav[:-4] + ".json"))
    check("thetis files: WaveList backup can be restored", any("WaveList" in r["restore"] for r in J(call("/files"))["folders"][2]["files"]))
    wlb = [r["name"] for r in J(call("/files"))["folders"][2]["files"] if "WaveList" in r["restore"] and r["name"].endswith(".wav")][0]
    check("restore: WaveList file back", call("/restore", {"name": wlb})[0] == 200 and os.path.exists(wav))
    # helpers
    seen = []
    fm.open_folder(base, opener=seen.append)
    check("open folder: asks the file manager for exactly that folder", seen == [base])
    check("open folder: missing folder refused", call("/open_folder", {"key": "bogus"})[0] == 400)
    try:
        fm.open_folder(os.path.join(tmp, "nope"), opener=seen.append); check("open folder: refuses a missing folder", False)
    except ValueError:
        check("open folder: refuses a missing folder", True)
    d1 = os.path.join(tmp, "mv"); os.makedirs(os.path.join(d1, "a")); bk = os.path.join(tmp, "mvb")
    for n in (1, 2):
        open(os.path.join(d1, "a", "f.wav"), "wb").write(b"%d" % n); fm.move_aside(os.path.join(d1, "a", "f.wav"), bk)
    check("move aside never overwrites an earlier backup", len(os.listdir(bk)) == 2)
    try:
        os.symlink(os.path.join(msgdir, ".hidden"), os.path.join(msgdir, "link.wav"))
        check("symlinks are not followed", all(r["name"] != "link.wav" for r in fm.list_folder(msgdir)))
        try:
            fm.safe_child(msgdir, "link.wav"); check("symlink refused", False)
        except ValueError:
            check("symlink refused", True)
    except (OSError, NotImplementedError):
        pass
    check("delete message", call("/delete", {"id": ident})[0] == 200 and J(call("/state"))["messages"] == [])
    call("/settings", dict(cfg, max_seconds=5))
    check("time limit enforced", call("/create", {"text": "KW4EX", "cw": "after"})[0] == 400)
    check("version option", t.VERSION == "0.4.0c")
    server.shutdown(); server.server_close()

print("\n%s" % ("ALL TESTS PASSED" if not fails else "%d FAILED" % len(fails)))
raise SystemExit(1 if fails else 0)
