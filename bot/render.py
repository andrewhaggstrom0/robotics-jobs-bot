"""Draw the Reel, its cover and the carousel slides.

Look: robot-arm yellow, black type, white job cards. A two-link arm places each card.
"""
import math
import subprocess
import wave
from datetime import datetime
from pathlib import Path

import cv2
import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw, ImageFont

FONTS = Path(__file__).resolve().parent.parent / "assets" / "fonts"
YELLOW, INK, WHITE = (255, 205, 0), (22, 21, 18), (255, 255, 255)
MUTED, RULE = (98, 94, 84), (222, 218, 206)
CHIP = {"hardware": ((232, 72, 20), WHITE), "software": ((24, 72, 214), WHITE),
        "research": ((14, 116, 84), WHITE), "robotics": (INK, YELLOW)}
LEVEL = {"intern": "INTERNSHIP", "new_grad": "NEW GRAD"}

W, H, FPS = 1080, 1920, 30
CARD_W, CARD_H = 900, 880
CARD_X, CARD_Y = (W - CARD_W) // 2, 470
TAB_W, TAB_H = 180, 34
INTRO, PER_JOB, OUTRO = 2.6, 2.8, 2.8


def font(size, weight="Bold"):
    return ImageFont.truetype(str(FONTS / f"BarlowCondensed-{weight}.ttf"), size)


def wrap(text, f, width):
    lines, line = [], ""
    # Keep a dash with the word before it, so no line starts with one.
    for word in text.replace(" - ", "\u00a0- ").split(" "):
        while f.getlength(word) > width:  # a single word wider than the card
            cut = next(i for i in range(len(word), 0, -1) if f.getlength(word[:i] + "-") <= width)
            if line:
                lines.append(line)
                line = ""
            lines.append(word[:cut] + "-")
            word = word[cut:]
        trial = f"{line} {word}".strip()
        if f.getlength(trial) <= width:
            line = trial
        else:
            lines.append(line)
            line = word
    return lines + [line] if line else lines


def fit(text, width, max_lines, sizes, weight="Bold", height=10 ** 6):
    for size in sizes:
        f = font(size, weight)
        lines = wrap(text, f, width)
        if len(lines) <= max_lines and len(lines) * size * 0.98 <= height:
            return f, lines
    lines = lines[:max_lines]
    while f.getlength(lines[-1] + "...") > width:
        lines[-1] = lines[-1][:-1]
    lines[-1] = lines[-1].rstrip(" ,-") + "..."
    return f, lines


def put(d, xy, lines, f, fill, lead=0.98):
    x, y = xy
    for line in lines:
        d.text((x, y), line, font=f, fill=fill, anchor="ls")
        y += round(f.size * lead)
    return y


def places(job, n=2):
    locs = job["locations"]
    if not locs:
        return "See posting"
    if len(locs) > n:
        return f"{locs[0]} + {len(locs) - 1} more"
    return " / ".join(locs)


def when(job, now):
    days = (datetime.fromtimestamp(now["ts"], now["tz"]).date()
            - datetime.fromtimestamp(job["posted"], now["tz"]).date()).days
    return "Today" if days <= 0 else "Yesterday" if days == 1 else f"{days} days ago"


def chip(d, x, y, text, bg, fg, size=40):
    f = font(size)
    w = f.getlength(text) + 36
    d.rounded_rectangle((x, y, x + w, y + size + 18), 8, fill=bg)
    d.text((x + 18, y + (size + 18) / 2), text, font=f, fill=fg, anchor="lm")
    return x + w + 14


def tabbed(fill=WHITE):
    """Card with a grip tab on top, on the video's yellow so it can be pasted opaque."""
    im = Image.new("RGB", (CARD_W, CARD_H + TAB_H), YELLOW)
    d = ImageDraw.Draw(im)
    cx = CARD_W // 2
    d.rounded_rectangle((cx - TAB_W // 2, 0, cx + TAB_W // 2, TAB_H + 30), 12, fill=INK)
    d.rounded_rectangle((0, TAB_H, CARD_W - 1, TAB_H + CARD_H - 1), 26, fill=fill)
    return im, d


def job_card(job, now):
    im, d = tabbed()
    x, right = 56, CARD_W - 56
    top = TAB_H + 52
    nx = chip(d, x, top, LEVEL[job["level"]], INK, WHITE)
    if job["discipline"] != "robotics":
        nx = chip(d, nx, top, job["discipline"].upper(), *CHIP[job["discipline"]])
    if job["phd"]:
        chip(d, nx, top, "PHD", RULE, INK)
    d.text((right, top + 29), f"#{job['n']}", font=font(76), fill=INK, anchor="rm")
    f, lines = fit(job["company"], right - x, 1, (68, 60, 52, 46), "SemiBold")
    put(d, (x, top + 138), lines, f, MUTED)
    rows = [("WHERE", places(job))]
    if job["pay"]:
        rows.append(("PAY", job["pay"]))
    rows.append(("POSTED", when(job, now)))
    row_h = 86
    y = TAB_H + CARD_H - 30 - row_h * len(rows)
    space = y - (top + 138) - 64
    f, lines = fit(job["title"], right - x, 4, (150, 130, 112, 100, 90, 80, 72, 64, 58, 52),
                   height=space)
    put(d, (x, top + 138 + round(f.size * 1.06)), lines, f, INK)
    for label, value in rows:
        d.line((x, y, right, y), fill=RULE, width=3)
        d.text((x, y + row_h / 2 + 2), label, font=font(36, "SemiBold"), fill=MUTED, anchor="lm")
        f, lines = fit(value, right - x - 160, 1, (54, 48, 42, 38), "SemiBold")
        d.text((x + 160, y + row_h / 2 + 2), lines[0], font=f, fill=INK, anchor="lm")
        y += row_h
    return im


def plural(n, word):
    return f"{n} {word}" + ("" if n == 1 else "s")


def mix(jobs):
    i = sum(j["level"] == "intern" for j in jobs)
    g = len(jobs) - i
    parts = ([plural(i, "internship")] if i else []) + ([f"{g} new grad"] if g else [])
    return " + ".join(parts)


def intro_card(jobs, now):
    im, d = tabbed(INK)
    x = 56
    d.text((x, TAB_H + 96), now["label"], font=font(56, "SemiBold"), fill=WHITE, anchor="ls")
    n = str(len(jobs))
    d.text((x - 10, TAB_H + 486), n, font=font(520), fill=YELLOW, anchor="ls")
    put(d, (x, TAB_H + 616), ["new robotics", "roles"] if len(jobs) != 1 else ["new robotics", "role"],
        font(130), WHITE, 0.92)
    d.text((x, TAB_H + CARD_H - 44), mix(jobs), font=font(54, "SemiBold"), fill=YELLOW, anchor="ls")
    return im


def outro_card(total, cfg):
    im, d = tabbed(INK)
    x = 56
    put(d, (x, TAB_H + 200), ["Apply links", "are in the bio"], font(140), YELLOW, 0.95)
    f, lines = fit(f"Search a role's number there. {total} open roles, updated daily.",
                   CARD_W - 112, 3, (66,), "SemiBold")
    put(d, (x, TAB_H + 480), lines, f, WHITE, 1.1)
    f, lines = fit(cfg["handle"], CARD_W - 112, 1, (76, 64, 52, 40))
    d.text((x, TAB_H + CARD_H - 56), lines[0], font=f, fill=WHITE, anchor="ls")
    return im


# --- the arm -----------------------------------------------------------------

BASE, L1, L2 = (830, 40), 350, 500
PARK = (960, 330)
_SH = 4


def _pt(p):
    return round(p[0] * (1 << _SH)), round(p[1] * (1 << _SH))


def draw_arm(img, tip, grip):
    """Two-link inverse kinematics from BASE to tip. grip: 0 open, 1 closed."""
    tx, ty = tip
    dx, dy = tx - BASE[0], ty - BASE[1]
    r = min(math.hypot(dx, dy), L1 + L2 - 2)
    r = max(r, abs(L1 - L2) + 2)
    a = math.atan2(dy, dx)
    b = math.acos((L1 ** 2 + r ** 2 - L2 ** 2) / (2 * L1 * r))
    elbow = max((( BASE[0] + L1 * math.cos(a + s * b), BASE[1] + L1 * math.sin(a + s * b))
                 for s in (1, -1)), key=lambda p: p[0])
    line = lambda p, q, c, w: cv2.line(img, _pt(p), _pt(q), c, w, cv2.LINE_AA, _SH)
    dot = lambda p, rad, c: cv2.circle(img, _pt(p), rad << _SH, c, -1, cv2.LINE_AA, _SH)
    wrist = (tx, ty - 62)
    # Aim the links at the wrist, so the hand always hangs straight down.
    line(BASE, elbow, INK, 66)
    line(elbow, wrist, INK, 50)
    line(BASE, elbow, WHITE, 12)
    line(elbow, wrist, WHITE, 8)
    for p, rad in ((BASE, 64), (elbow, 46), (wrist, 36)):
        dot(p, rad, INK)
        dot(p, rad // 2, YELLOW)
        dot(p, rad // 5, INK)
    half = 64 + (1 - grip) * 34 + 30
    line((tx - half, ty - 26), (tx + half, ty - 26), INK, 22)
    for s in (-1, 1):
        line((tx + s * half, ty - 26), (tx + s * half, ty + 24), INK, 20)


def ease(t):
    t = min(1, max(0, t))
    return 1 - (1 - t) ** 3


def smooth(t):
    t = min(1, max(0, t))
    return t * t * (3 - 2 * t)


def lerp(p, q, t):
    return p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t


def paste(frame, card, x, y):
    h, w = card.shape[:2]
    x, y = round(x), round(y)
    x0, x1, y0, y1 = max(0, x), min(W, x + w), max(0, y), min(H, y + h)
    if x0 < x1 and y0 < y1:
        frame[y0:y1, x0:x1] = card[y0 - y:y1 - y, x0 - x:x1 - x]


def footer(base, i, n, cfg):
    """Brand and progress, just under the card and above Instagram's caption area."""
    im = Image.fromarray(base)
    d = ImageDraw.Draw(im)
    y = CARD_Y + CARD_H + 74
    d.text((CARD_X, y), cfg["brand"], font=font(52), fill=INK, anchor="ls")
    if i is not None:
        d.text((CARD_X + CARD_W, y), f"{i + 1} of {n}", font=font(52), fill=INK, anchor="rs")
        seg = (CARD_W - 10 * (n - 1)) / n
        for k in range(n):
            x = CARD_X + k * (seg + 10)
            d.rectangle((x, y + 26, x + seg, y + 36), fill=INK if k <= i else (214, 172, 0))
    return np.array(im)


TAB_TOP = (W / 2, CARD_Y - TAB_H + 4)
AWAY = (W / 2 + 560, CARD_Y - TAB_H - 60)


def frame_at(cards, backs, starts, t):
    i = max(k for k, s in enumerate(starts) if s <= t + 1e-9)
    u = t - starts[i]
    frame = backs[i].copy()
    home_x, home_y = CARD_X, CARD_Y - TAB_H
    if i == 0:  # the opening card is already in place, so the first frame reads at once
        paste(frame, cards[0], home_x, home_y)
        tip, grip = lerp(TAB_TOP, PARK, smooth((u - 0.7) / 0.6)), 1 - smooth((u - 0.45) / 0.2)
    else:
        go = ease(u / 0.6)
        paste(frame, cards[i - 1], home_x - (W + 40) * smooth(u / 0.36), home_y)
        hold = lerp(AWAY, TAB_TOP, go)
        paste(frame, cards[i], hold[0] - CARD_W / 2, hold[1] - 4)
        tip, grip = hold, 1.0
        if u > 0.6:
            grip = 1 - smooth((u - 0.68) / 0.16)
            tip = lerp(TAB_TOP, PARK, smooth((u - 0.86) / 0.6))
    if i + 1 < len(starts):  # leave to fetch the next card
        left = starts[i + 1] - t
        if left < 0.45:
            tip, grip = lerp(tip, AWAY, smooth(1 - left / 0.45)), smooth(1 - left / 0.2)
    draw_arm(frame, tip, grip)
    return frame


def soundtrack(path, total, starts):
    """An original loop made from sine waves and noise, so there is nothing to license."""
    sr = 48000
    n = int(total * sr)
    out = np.zeros(n + sr, np.float32)
    rng = np.random.default_rng(7)

    def add(at, s, gain):
        a = int(at * sr)
        if a < n:
            out[a:a + len(s)] += (s * gain)[:len(out) - a]

    ts = lambda d: np.arange(int(d * sr), dtype=np.float32) / sr
    t = ts(0.28)
    kick = np.sin(2 * np.pi * (48 * t + 9 * (1 - np.exp(-t * 28)))) * np.exp(-t * 13)
    t = ts(0.05)
    hat = np.diff(rng.standard_normal(len(t) + 1)).astype(np.float32) * np.exp(-t * 95)
    t = ts(0.09)
    clack = (np.sin(2 * np.pi * 1450 * t) + 0.6 * np.sin(2 * np.pi * 2310 * t)) * np.exp(-t * 60)

    def pluck(freq, d=0.6):
        t = ts(d)
        return (np.sin(2 * np.pi * freq * t) + 0.35 * np.sin(4 * np.pi * freq * t)) * np.exp(-t * 6)

    beat = PER_JOB / 4
    offset = INTRO % beat
    notes = [(110, 220, 329.6, 440), (87.3, 174.6, 261.6, 349.2),
             (130.8, 261.6, 392, 523.3), (98, 196, 293.7, 392)]
    k = 0
    while offset + k * beat / 2 < total:
        at, chord = offset + k * beat / 2, notes[(k // 8) % 4]
        if k % 2 == 0:
            add(at, kick, 0.75)
        else:
            add(at, hat, 0.10)
        add(at, pluck(chord[1 + (k * 2) % 3]), 0.13)
        if k % 4 == 0:
            add(at, pluck(chord[0], 1.0), 0.34)
        k += 1
    for s in starts[1:]:
        add(s + 0.58, clack, 0.16)
    out = out[:n]
    fade = int(0.7 * sr)
    out[-fade:] *= np.linspace(1, 0, fade)
    out = np.tanh(out * 1.1) * 0.7
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((np.repeat(out[:, None], 2, 1) * 32767).astype("<i2").tobytes())


def reel(jobs, total_open, cfg, now, out):
    cards = [np.array(im) for im in [intro_card(now["all_new"], now)]
             + [job_card(j, now) for j in jobs] + [outro_card(total_open, cfg)]]
    starts = [0.0] + [INTRO + PER_JOB * k for k in range(len(jobs) + 1)]
    total = starts[-1] + OUTRO
    blank = np.full((H, W, 3), YELLOW, np.uint8)
    backs = [footer(blank, None, 0, cfg)] + [footer(blank, i, len(jobs), cfg)
                                           for i in range(len(jobs))] + [footer(blank, None, 0, cfg)]
    wav = out / "track.wav"
    soundtrack(wav, total, starts)
    cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
           "-i", str(wav), "-vf", "scale=out_color_matrix=bt709:out_range=tv",
           "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
           "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
           "-g", str(FPS * 2), "-c:a", "aac", "-b:a", "128k", "-shortest",
           "-movflags", "+faststart", str(out / "reel.mp4")]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for k in range(round(total * FPS)):
        p.stdin.write(frame_at(cards, backs, starts, k / FPS).tobytes())
    p.stdin.close()
    if p.wait():
        raise RuntimeError("ffmpeg failed")
    wav.unlink()
    Image.fromarray(frame_at(cards, backs, starts, 0)).save(out / "cover.jpg", quality=93)
    return total


# --- carousel ----------------------------------------------------------------

SW, SH, PER_SLIDE = 1080, 1350, 5


def slides(jobs, total_open, cfg, now, out):
    names = []

    def save(im):
        names.append(f"slide-{len(names) + 1:02d}.jpg")
        im.save(out / names[-1], quality=93)

    im = Image.new("RGB", (SW, SH), YELLOW)
    d = ImageDraw.Draw(im)
    d.text((70, 150), now["label"], font=font(64, "SemiBold"), fill=INK, anchor="ls")
    d.text((56, 700), str(len(jobs)), font=font(640), fill=INK, anchor="ls")
    put(d, (70, 870), ["new robotics", "roles" if len(jobs) != 1 else "role"], font(170), INK, 0.9)
    d.text((70, SH - 170), mix(jobs), font=font(66, "SemiBold"), fill=INK, anchor="ls")
    d.text((70, SH - 80), cfg["brand"], font=font(48, "SemiBold"), fill=INK, anchor="ls")
    d.text((SW - 70, SH - 80), "Swipe for the list", font=font(48, "SemiBold"), fill=INK, anchor="rs")
    save(im)

    pages = [jobs[i:i + PER_SLIDE] for i in range(0, len(jobs), PER_SLIDE)]
    for n, page in enumerate(pages, 1):
        im = Image.new("RGB", (SW, SH), WHITE)
        d = ImageDraw.Draw(im)
        d.rectangle((0, 0, SW, 104), fill=YELLOW)
        d.text((70, 54), cfg["brand"], font=font(48), fill=INK, anchor="lm")
        d.text((SW - 70, 54), f"{n} of {len(pages)}", font=font(48), fill=INK, anchor="rm")
        row = (SH - 104 - 30) / PER_SLIDE
        for k, j in enumerate(page):
            y = 104 + 15 + k * row
            if k:
                d.line((70, y, SW - 70, y), fill=RULE, width=3)
            f, lines = fit(j["title"], SW - 140, 2, (58, 52, 48))
            tag = LEVEL[j["level"]].lower()
            tag = (tag if j["discipline"] == "robotics" else f"{j['discipline']} {tag}").capitalize()
            tag += ", PhD" if j["phd"] else ""
            tw = font(38, "SemiBold").getlength(tag)
            no = f"#{j['n']}"
            nw = font(48).getlength(no) + 18
            cf, cl = fit(j["company"], SW - 170 - tw - nw, 1, (44,), "SemiBold")
            block = 44 + len(lines) * f.size + 50
            ty = y + (row - block) / 2 + 36
            d.text((70, ty), no, font=font(48), fill=INK, anchor="ls")
            d.text((70 + nw, ty), cl[0], font=cf, fill=MUTED, anchor="ls")
            color = CHIP[j["discipline"]][0]
            d.text((SW - 70, ty), tag, font=font(38, "SemiBold"), fill=color, anchor="rs")
            ty = put(d, (70, ty + f.size), lines, f, INK, 1.0)
            meta = "  |  ".join(filter(None, [places(j), j["pay"]]))
            mf, ml = fit(meta, SW - 140, 1, (42, 38), "Medium")
            d.text((70, ty - f.size + 50), ml[0], font=mf, fill=INK, anchor="ls")
        save(im)

    im = Image.new("RGB", (SW, SH), INK)
    d = ImageDraw.Draw(im)
    put(d, (70, 420), ["Apply links", "are in the bio"], font(190), YELLOW, 0.95)
    f, lines = fit(f"Search a role's number there. {total_open} open roles, updated daily.",
                   SW - 140, 3, (76,), "SemiBold")
    put(d, (70, 780), lines, f, WHITE, 1.1)
    f, lines = fit(cfg["handle"], SW - 140, 1, (84, 70, 56, 44))
    d.text((70, SH - 110), lines[0], font=f, fill=WHITE, anchor="ls")
    save(im)
    return names
