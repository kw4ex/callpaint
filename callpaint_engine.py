#!/usr/bin/env python3
"""
callpaint_engine.py - turns typed text into audio that draws the text on a waterfall.

Design and on-air testing: KW4EX.  Standard library only.
This file knows nothing about web pages or radios, so it can later be moved
into another program unchanged.  Nothing in it can key a transmitter.

HOW THE PROGRAM FLOWS (read the functions in this order)
  clean_text()    tidy what was typed
  text_to_rows()  letters -> rows of dots (bottom row first, because the
                  newest line appears at the TOP of a waterfall)
  row_audio()     one row of dots -> a short burst of many tones
  morse_audio()   callsign -> one keyed tone
  build()         puts the pieces together
  wav_bytes()     makes a normal .wav file
"""
import array
import cmath
import io
import math
import random
import sys
import wave

RATE = 12000                     # samples per second (plenty for tones below 3 kHz)
MAX_HEIGHT = 4                     # a dot row may last up to 4 times longer (taller letters)
HEIGHTS = (0.25, 0.5, 1, 2, 3, 4)   # shorter than normal = shorter rows (coarser dots); taller = repeated rows


def clean_height(h):
    """Snap any number to the nearest allowed height."""
    h = float(h)
    best = min(HEIGHTS, key=lambda v: abs(v - h))
    return int(best) if best >= 1 else best


def row_plan(speed, height):
    """(samples per computed row, how many times it is repeated) for a speed and height."""
    n = ROW_SAMPLES.get(speed, ROW_SAMPLES["normal"])
    height = clean_height(height)
    return (int(n * height), 1) if height < 1 else (n, int(height))
ROW_SAMPLES = {"veryfast": 1024, "fast": 2048, "normal": 4096, "slow": 8192}   # 0.09 / 0.17 / 0.34 / 0.68 s per row
MIN_BINS_PER_COLUMN = 3          # a column of dots must span at least this many FFT bins, or tones blur together
MAX_LINES = 4
MAX_CHARS = 10
MIN_COLUMNS = 29                 # short words are centred, not stretched

# Each letter is 7 rows of 5 dots.  Each number is one row, 0-31 (binary dots).
FONT = {
    "A": (14, 17, 17, 31, 17, 17, 17), "B": (30, 17, 17, 30, 17, 17, 30),
    "C": (14, 17, 16, 16, 16, 17, 14), "D": (30, 17, 17, 17, 17, 17, 30),
    "E": (31, 16, 16, 30, 16, 16, 31), "F": (31, 16, 16, 30, 16, 16, 16),
    "G": (14, 17, 16, 23, 17, 17, 15), "H": (17, 17, 17, 31, 17, 17, 17),
    "I": (14, 4, 4, 4, 4, 4, 14),      "J": (7, 2, 2, 2, 2, 18, 12),
    "K": (17, 18, 20, 24, 20, 18, 17), "L": (16, 16, 16, 16, 16, 16, 31),
    "M": (17, 27, 21, 21, 17, 17, 17), "N": (17, 17, 25, 21, 19, 17, 17),
    "O": (14, 17, 17, 17, 17, 17, 14), "P": (30, 17, 17, 30, 16, 16, 16),
    "Q": (14, 17, 17, 17, 21, 18, 13), "R": (30, 17, 17, 30, 20, 18, 17),
    "S": (15, 16, 16, 14, 1, 1, 30),   "T": (31, 4, 4, 4, 4, 4, 4),
    "U": (17, 17, 17, 17, 17, 17, 14), "V": (17, 17, 17, 17, 17, 10, 4),
    "W": (17, 17, 17, 21, 21, 27, 17), "X": (17, 17, 10, 4, 10, 17, 17),
    "Y": (17, 17, 10, 4, 4, 4, 4),     "Z": (31, 1, 2, 4, 8, 16, 31),
    "0": (14, 17, 19, 21, 25, 17, 14), "1": (4, 12, 4, 4, 4, 4, 14),
    "2": (14, 17, 1, 2, 4, 8, 31),     "3": (31, 2, 4, 2, 1, 17, 14),
    "4": (2, 6, 10, 18, 31, 2, 2),     "5": (31, 16, 30, 1, 1, 17, 14),
    "6": (6, 8, 16, 30, 17, 17, 14),   "7": (31, 1, 2, 4, 8, 8, 8),
    "8": (14, 17, 17, 14, 17, 17, 14), "9": (14, 17, 17, 15, 1, 2, 12),
    " ": (0, 0, 0, 0, 0, 0, 0),        "/": (1, 1, 2, 4, 8, 16, 16),
    "-": (0, 0, 0, 31, 0, 0, 0),       ".": (0, 0, 0, 0, 0, 12, 12),
    ",": (0, 0, 0, 0, 12, 4, 8),       "?": (14, 17, 1, 2, 4, 0, 4),
    "!": (4, 4, 4, 4, 4, 0, 4),        "+": (0, 4, 4, 31, 4, 4, 0),
    "=": (0, 0, 31, 0, 31, 0, 0),      ":": (0, 12, 12, 0, 12, 12, 0),
}

MORSE = dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789/", (
    ".- -... -.-. -.. . ..-. --. .... .. .--- -.- .-.. -- -. --- .--. --.- .-. "
    "... - ..- ...- .-- -..- -.-- --.. ----- .---- ..--- ...-- ....- ..... "
    "-.... --... ---.. ----. -..-.").split()))


def clean_text(text):
    """Return a list of upper-case lines, or raise ValueError saying what is wrong."""
    lines = [ln.strip() for ln in str(text).upper().replace("\r", "").split("\n")]
    lines = [ln for ln in lines if ln]
    if not lines:
        raise ValueError("Type a message first.")
    if len(lines) > MAX_LINES:
        raise ValueError("Use no more than %d lines." % MAX_LINES)
    for ln in lines:
        if len(ln) > MAX_CHARS:
            raise ValueError('"%s" is too long: %d characters per line at most.' % (ln, MAX_CHARS))
        bad = sorted(set(c for c in ln if c not in FONT))
        if bad:
            raise ValueError("These characters cannot be drawn: " + " ".join(bad))
    return lines


def clean_call(call):
    call = str(call).upper().strip()
    if not call or len(call) > 12 or any(c not in MORSE for c in call):
        raise ValueError("Enter your callsign in Settings (letters, numbers and / only).")
    return call


def text_to_rows(lines, gap=1):
    """Rows of dots in the order they are SENT: last line first, bottom row first.
    gap = empty columns between letters (1 = close, 3 = wide)."""
    def line_rows(line):
        rows = []
        for r in range(7):
            bits = ("0" * gap).join(format(FONT[c][r], "05b") for c in line)
            rows.append(bits)
        return rows
    pictures = [line_rows(ln) for ln in lines]
    width = max([MIN_COLUMNS] + [len(p[0]) for p in pictures])
    sent = []
    for n, pic in enumerate(reversed(pictures)):
        if n:
            sent += ["0" * width] * 3                   # gap between lines
        for row in reversed(pic):
            left = (width - len(row)) // 2
            sent.append("0" * left + row + "0" * (width - left - len(row)))
    return sent


def _ifft(a):
    """Inverse FFT (length must be a power of two).  Many tones at once, quickly."""
    n = len(a)
    if n == 1:
        return a
    even, odd = _ifft(a[0::2]), _ifft(a[1::2])
    step, w, tw = cmath.exp(2j * math.pi / n), 1 + 0j, []
    for k in range(n // 2):
        tw.append(w * odd[k])
        w *= step
    return [e + t for e, t in zip(even, tw)] + [e - t for e, t in zip(even, tw)]


def row_audio(row, n, low, high, rng, mirror=False, repeat=1):
    """One row of dots -> n * repeat samples.  A lit dot = 3 tones inside that column.
    The n-sample block is exactly periodic, so repeating it end to end is seamless: that is how a taller
    letter is made (each dot row simply lasts longer)."""
    if mirror:                                          # lower sideband flips the picture
        row = row[::-1]
    if "1" not in row:
        return [0.0] * (n * repeat)
    col = (high - low) / len(row)
    bins = []
    for i, bit in enumerate(row):
        if bit == "1":
            f0, f1 = low + i * col, low + (i + 1) * col
            for part in (0.2, 0.5, 0.8):
                f = f0 + part * (f1 - f0)
                bins.append(int(round(f * n / RATE)))
    best, best_peak = None, None
    for _ in range(3):                                  # try 3 phase sets, keep the smoothest
        spec = [0j] * n
        for b in bins:
            spec[b] = cmath.exp(2j * math.pi * rng.random())
        out = [v.real for v in _ifft(spec)]
        peak = max(map(abs, out))
        if best is None or peak < best_peak:
            best, best_peak = out, peak
    best = best * repeat
    edge = RATE // 100                                  # 10 ms fade stops clicks
    for k in range(edge):
        g = 0.5 - 0.5 * math.cos(math.pi * k / edge)
        best[k] *= g
        best[-1 - k] *= g
    return best


def morse_audio(call, wpm, pitch):
    """Callsign as a keyed tone, peak 1.0.  Never faster than 20 wpm (97.119)."""
    wpm = max(5, min(20, int(wpm)))
    dot = int(RATE * 1.2 / wpm)
    key = morse_key(call)
    edge = RATE // 200                                  # 5 ms rise and fall
    out = [0.0] * (len(key) * dot)
    i = 0
    while i < len(key):
        if not key[i]:
            i += 1
            continue
        j = i
        while j < len(key) and key[j]:
            j += 1
        a, b = i * dot, j * dot
        for s in range(a, b):
            g = min(1.0, (s - a) / edge, (b - 1 - s) / edge)
            out[s] = g * math.sin(2 * math.pi * pitch * s / RATE)
        i = j
    return out


def check_fit(ncols, low, high, speed, height=1):
    """Raise ValueError when the dots would be too close together for this speed."""
    n = row_plan(speed, height)[0]
    need = MIN_BINS_PER_COLUMN * RATE / n
    have = (high - low) / ncols
    if have < need:
        raise ValueError("At this speed each dot column needs %.0f Hz but gets only %.0f Hz. "
                         "Choose a slower speed or taller text, a wider text range, closer letters or a shorter message."
                         % (need, have))


def estimate(text, call="", wpm=20, speed="normal", gap=1, low=600, high=2600, height=1):
    """Seconds each CW choice would take, without building the audio.  Raises ValueError like build().
    The CW answers are None until a callsign is given."""
    lines = clean_text(text)
    gap = max(1, min(3, int(gap)))
    rows = text_to_rows(lines, gap)
    check_fit(len(rows[0]), low, high, speed, height)
    n, rep = row_plan(speed, height)
    pic = RATE // 5 + len(rows) * n * rep + RATE // 5
    out = {"rows": len(rows), "columns": len(rows[0]), "none": pic / RATE, "together": None, "after": None,
           "letter_seconds": 7 * n * rep / RATE}
    if call:
        tone = len(morse_key(clean_call(call))) * int(RATE * 1.2 / max(5, min(20, int(wpm))))
        out["together"] = max(pic, RATE // 2 + tone + RATE // 5) / RATE
        out["after"] = (pic + RATE * 2 // 5 + tone + RATE // 5) / RATE
    return out


def morse_key(call):
    """Callsign -> list of 1 (key down) and 0 (key up), one entry per dot length."""
    key = []
    for i, ch in enumerate(call):
        if i:
            key += [0] * 3
        for j, el in enumerate(MORSE[ch]):
            if j:
                key += [0]
            key += [1] * (1 if el == "." else 3)
    return key


def build(text, cw="none", call="", wpm=20, pitch=350, speed="normal",
          low=600, high=2600, mirror=False, seed=1, gap=1, height=1):
    """Return {samples, seconds, lines, rows}.  cw is 'none', 'together' or 'after'."""
    lines = clean_text(text)
    gap = max(1, min(3, int(gap)))
    if cw not in ("none", "together", "after"):
        raise ValueError("Unknown CW choice.")
    if not (300 <= low and high <= 2800 and high - low >= 800):
        raise ValueError("Text range must be 300-2800 Hz and at least 800 Hz wide.")
    if cw == "together" and not (200 <= pitch <= low - 150 or high + 150 <= pitch <= 2900):
        raise ValueError("For CW 'together', the tone must be at least 150 Hz outside the text range.")
    call = clean_call(call) if cw != "none" else ""
    rows = text_to_rows(lines, gap)
    check_fit(len(rows[0]), low, high, speed, height)
    n, rep = row_plan(speed, height)
    rng = random.Random(seed)
    audio = [0.0] * (RATE // 5)
    for row in rows:
        audio += row_audio(row, n, low, high, rng, mirror, repeat=rep)
    audio += [0.0] * (RATE // 5)
    peak = max(map(abs, audio)) or 1.0
    audio = [v / peak for v in audio]
    if cw != "none":
        tone = morse_audio(call, wpm, pitch)
        if cw == "together":
            lit = [v * v for v in audio if v]
            level = math.sqrt(sum(lit) / len(lit) * 1.5)
            start = RATE // 2
            audio += [0.0] * max(0, start + len(tone) + RATE // 5 - len(audio))
            for i, v in enumerate(tone):
                audio[start + i] += v * level
        else:
            audio += [0.0] * (RATE * 2 // 5) + [v * 0.8 for v in tone] + [0.0] * (RATE // 5)
    peak = max(map(abs, audio)) or 1.0
    audio = [v * 0.8 / peak for v in audio]            # leave headroom
    return {"samples": audio, "seconds": len(audio) / RATE, "lines": lines, "rows": rows,
            "letter_seconds": 7 * n * rep / RATE}


def wav_bytes(samples):
    pcm = array.array("h", (int(v * 32767) for v in samples))
    if sys.byteorder == "big":
        pcm.byteswap()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm.tobytes())
    return buf.getvalue()
