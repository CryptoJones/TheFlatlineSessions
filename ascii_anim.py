#!/usr/bin/env python3
"""Colored ANSI/ASCII-art animation engine for the Neuromancer audiobook videos.

One animated scene PER CHAPTER (the deliverable wrapper around each ch NN.wav).
ch1 = a digital Chiba port: block-glyph skyline + neon windows, drifting clouds,
diagonal rain, and a water-shimmer reflection, finished with a CRT bloom/scanline
pass for the phosphor-on-glass look. Rendered char-by-char with a monospace font
(CP437-style block/box glyphs), full RGB color -- i.e. ANSI/BBS art, in motion.

Modes:
  sample : render the short FRAMES loop -> output/<scene>_ascii_sample.mp4 (+ a
           still .png), silent, for eyeball judgment. (default)
  full   : loop that clip under output/<wav> and mux -> output/<scene>.mp4

Scene params live in SCENES[...] so ch2/ch3 just add an entry.
"""
import os, sys, math, random, subprocess, tempfile
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageChops

# Output root. Override with FLATLINE_BASE=/path; defaults to this repo's own dir.
# All artifacts land under $FLATLINE_BASE/output/.
BASE = os.environ.get("FLATLINE_BASE", os.path.dirname(os.path.abspath(__file__)))
W, H = 1280, 720
# A monospaced TrueType font with good CP437/box-drawing coverage. Override with
# FLATLINE_FONT=/path/to/Mono.ttf; a few common locations are tried as fallbacks.
FONT_PATH = os.environ.get("FLATLINE_FONT", "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf")
FONT_SIZE = 14
FPS = 12
FRAMES = 96  # 8s loop @12fps

def _load_font(size):
    candidates = [FONT_PATH,
                  "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
                  "/Library/Fonts/Menlo.ttc",                       # macOS
                  "/System/Library/Fonts/Menlo.ttc",
                  "C:\\Windows\\Fonts\\consolab.ttf",               # Windows
                  "DejaVuSansMono-Bold.ttf"]
    for c in candidates:
        try:
            return ImageFont.truetype(c, size)
        except OSError:
            continue
    raise SystemExit("No monospaced TrueType font found. Set FLATLINE_FONT=/path/to/Mono.ttf")


font = _load_font(FONT_SIZE)
ASC, DESC = font.getmetrics()
CELL_H = ASC + DESC
ADV = font.getlength("█")          # true advance of a full block
COLS = int(W // ADV)
ROWS = int(H // CELL_H)


def C(r, g, b):
    return (r, g, b)


def rk(*a):
    """Mix ints into one deterministic seed (random.Random rejects tuples)."""
    h = 1469598103934665603
    for x in a:
        h = ((h ^ (int(x) & 0xffffffff)) * 1099511628211) & 0xffffffffffffffff
    return h


# ---- palette ----------------------------------------------------------------
SKY_BG     = C(6, 8, 18)
SKY_DITHER = [C(16, 20, 40), C(24, 30, 54), C(34, 42, 70)]
STAR_HI, STAR_LO = C(190, 205, 255), C(80, 100, 150)
CLOUD = [C(34, 38, 62), C(52, 56, 86), C(74, 78, 112)]
STATIC = C(120, 122, 134)                     # dead-channel specks
BUILDING = [C(15, 18, 38), C(22, 16, 42), C(12, 26, 38), C(20, 22, 46)]
BLD_EDGE = C(46, 54, 92)
NEON = [C(0, 255, 228), C(255, 46, 200), C(255, 176, 44),
        C(70, 255, 130), C(255, 92, 150), C(120, 180, 255)]
CRANE, CRANE_DK = C(224, 146, 32), C(150, 96, 22)
SIGN = C(255, 64, 188)
RAIN = [C(120, 165, 195), C(160, 205, 230), C(205, 230, 255)]
WATER = [C(16, 54, 70), C(24, 84, 104), C(36, 120, 140)]


def blank():
    ch = [[" "] * COLS for _ in range(ROWS)]
    cl = [[None] * COLS for _ in range(ROWS)]
    return ch, cl


def put(ch, cl, r, c, glyph, color):
    if 0 <= r < ROWS and 0 <= c < COLS:
        ch[r][c] = glyph
        cl[r][c] = color


# ---- ch1: digital Chiba port ------------------------------------------------
def build_chiba(seed=7):
    rng = random.Random(seed)
    waterline = int(ROWS * 0.72)
    # skyline of towers across the width
    towers, x = [], 0
    while x < COLS - 2:
        w = rng.randint(4, 11)
        top = waterline - rng.randint(6, int(ROWS * 0.46))
        color = rng.choice(BUILDING)
        wins = []
        for _ in range(rng.randint(6, 22)):
            wr = rng.randint(top + 1, waterline - 1)
            wc = rng.randint(x + 1, x + w - 2) if w > 3 else x
            wins.append((wr, wc, rng.choice(NEON), rng.random()))
        towers.append(dict(x0=x, x1=x + w, top=top, color=color, wins=wins))
        x += w + rng.randint(0, 2)
    stars = [(rng.randint(0, int(ROWS * 0.4)), rng.randint(0, COLS - 1),
              rng.random()) for _ in range(70)]
    # tileable cloud density (sum of integer-frequency sines)
    cloud = mk_cloud(rng)  # length FRAMES -> seamless drift
    cranes = [(int(COLS * p), waterline) for p in (0.18, 0.62, 0.88)]
    return dict(waterline=waterline, towers=towers, stars=stars,
                cloud=cloud, cranes=cranes, rng=rng)


def render_chiba(scene, t):
    """t in [0,1) -> char/color grid for this frame."""
    ch, cl = blank()
    wl = scene["waterline"]
    cloud = scene["cloud"]
    frame = int(round(t * FRAMES)) % FRAMES

    # sky dither (denser toward horizon)
    for r in range(0, wl):
        depth = r / wl
        for c in range(COLS):
            if random.Random(rk(r, c, 99)).random() < 0.04 + 0.10 * depth:
                g = SKY_DITHER[min(2, int(depth * 3))]
                put(ch, cl, r, c, "·", g)

    # stars (twinkle)
    for (r, c, ph) in scene["stars"]:
        tw = 0.5 + 0.5 * math.sin(2 * math.pi * (t + ph))
        put(ch, cl, r, c, "·" if tw < 0.6 else "*",
            STAR_HI if tw > 0.8 else STAR_LO)

    # drifting clouds (two bands), with dead-channel static flecks
    drift = int(frame)
    for band, (r0, r1) in enumerate(((1, 3), (4, 7))):
        for r in range(r0, r1):
            for c in range(COLS):
                d = cloud[(c + drift + band * 13) % len(cloud)]
                if d > 0.62:
                    inten = min(2, int((d - 0.62) / 0.13))
                    glyph = ["░", "▒", "▓"][inten]
                    put(ch, cl, r, c, glyph, CLOUD[inten])
                elif random.Random(rk(r, c, frame)).random() < 0.01:
                    put(ch, cl, r, c, "▒", STATIC)

    # towers (solid block body + lighter top edge + flickering neon windows)
    for tw in scene["towers"]:
        for r in range(tw["top"], wl):
            for c in range(tw["x0"], tw["x1"]):
                put(ch, cl, r, c, "█", tw["color"])
        for c in range(tw["x0"], tw["x1"]):
            put(ch, cl, tw["top"], c, "▀", BLD_EDGE)
        for (wr, wc, col, ph) in tw["wins"]:
            fl = 0.55 + 0.45 * (0.5 + 0.5 * math.sin(2 * math.pi * (t * 2 + ph)))
            if random.Random(rk(wr, wc, frame // 6)).random() < 0.06:
                fl *= 0.15  # occasional blackout
            put(ch, cl, wr, wc, "■",
                tuple(int(x * fl) for x in col))

    # gantry cranes along the waterline
    for (cx, cy) in scene["cranes"]:
        ht = int(ROWS * 0.16)
        for r in range(cy - ht, cy):
            put(ch, cl, r, cx, "║", CRANE_DK)
        arm = 9
        for c in range(cx - 2, cx + arm):
            put(ch, cl, cy - ht, c, "═", CRANE)
        put(ch, cl, cy - ht, cx + arm, "╗", CRANE)
        hook = cy - ht + 2 + int(2 * (0.5 + 0.5 * math.sin(2 * math.pi * t)))
        put(ch, cl, hook, cx + arm, "│", CRANE_DK)

    # neon sign
    sign = "CHIBA"
    sx = int(COLS * 0.40)
    sr = scene["towers"][0]["top"] + 2 if scene["towers"] else 6
    sfl = 1.0 if random.Random(frame // 4).random() > 0.12 else 0.3
    for i, g in enumerate(sign):
        put(ch, cl, sr, sx + i, g, tuple(int(x * sfl) for x in SIGN))

    # diagonal rain (loops; streaks tilt up-right '/')
    rng = random.Random(123)
    ndrops = int(COLS * 1.3)
    for _ in range(ndrops):
        c0 = rng.randint(0, COLS - 1)
        ln = rng.randint(2, 4)
        # speed = integer # of full falls per loop -> seamless
        spd = rng.randint(3, 5) * (ROWS + ln) / FRAMES
        phase = rng.random()
        y = (phase * (ROWS + ln) + frame * spd) % (ROWS + ln)
        yr = int(y)
        for k in range(ln):
            rr, cc = yr - k, c0 + k
            shade = RAIN[min(2, k)]
            if 0 <= rr < ROWS and ch[rr][cc % COLS] in (" ", "·"):
                put(ch, cl, rr, cc % COLS, "╱", shade)

    # waterline + shimmering reflection
    for c in range(COLS):
        put(ch, cl, wl, c, "═", WATER[1])
    for r in range(wl + 1, ROWS):
        for c in range(COLS):
            v = math.sin(c * 0.35 + 2 * math.pi * 7 * frame / FRAMES + r * 0.7)
            if v > 0.55:
                glyph = "≈" if v > 0.8 else "~"
                put(ch, cl, r, c, glyph, WATER[2] if v > 0.85 else WATER[0])
            # faint reflected neon
            elif random.Random(rk(r, c, frame // 3)).random() < 0.02:
                put(ch, cl, r, c, "·", rng.choice(NEON))
    return ch, cl


# ---- rasterize + CRT post ---------------------------------------------------
def raster(ch, cl):
    img = Image.new("RGB", (W, H), SKY_BG)
    d = ImageDraw.Draw(img)
    for r in range(ROWS):
        y = r * CELL_H
        c = 0
        while c < COLS:
            if ch[r][c] == " ":
                c += 1
                continue
            col = cl[r][c]
            run = []
            c2 = c
            while c2 < COLS and ch[r][c2] != " " and cl[r][c2] == col:
                run.append(ch[r][c2])
                c2 += 1
            d.text((round(c * ADV), y), "".join(run), font=font, fill=col)
            c = c2
    # bloom (phosphor glow)
    bloom = img.filter(ImageFilter.GaussianBlur(2)).point(lambda p: int(p * 0.6))
    img = ImageChops.screen(img, bloom)
    # scanlines
    arr = np.asarray(img).astype(np.float32)
    arr[0::2, :, :] *= 0.80
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
    return img


# ============================================================================
# Shared primitives + extra palettes for the per-chapter scenes (ch2 .. coda).
# Everything composes the same char/color grid and runs through raster().
# ============================================================================
DAY_SKY    = [C(96, 140, 190), C(135, 175, 215), C(180, 205, 230)]
HAZE       = [C(210, 200, 170), C(225, 215, 185), C(235, 228, 205)]
SUN        = C(255, 250, 235)
RUST       = [C(78, 44, 28), C(112, 60, 34), C(142, 84, 46)]
BEACON_RED = C(255, 48, 36)
FIRE       = [C(255, 170, 50), C(255, 96, 24), C(168, 46, 12)]
SAND       = [C(96, 96, 92), C(132, 130, 122), C(168, 166, 156)]
MIST       = [C(70, 76, 86), C(98, 104, 116), C(128, 134, 146)]
POOL       = [C(18, 120, 144), C(40, 180, 200), C(130, 235, 245)]
CARPET     = [C(40, 70, 210), C(210, 44, 64)]
GREENVIS   = [C(16, 70, 28), C(40, 160, 64), C(140, 245, 160)]
GREEN_TERR = [C(20, 70, 30), C(36, 110, 46), C(64, 152, 74)]
PRIMARY    = [C(255, 64, 64), C(64, 130, 255), C(255, 220, 48), C(64, 220, 124)]
CYBER      = [C(0, 255, 255), C(70, 130, 255), C(255, 0, 180),
              C(255, 210, 48), C(90, 255, 130), C(190, 90, 255)]
GOLD       = C(235, 200, 92)
WALL_DK    = [C(18, 16, 22), C(28, 22, 32), C(14, 20, 30), C(24, 20, 26)]
SCREEN_FACE= [C(60, 84, 104), C(120, 150, 172), C(186, 206, 220)]
SCARLET    = [C(120, 0, 22), C(200, 22, 44), C(255, 84, 96)]
ZION_PLATE = [C(200, 50, 40), C(60, 170, 70), C(235, 200, 60)]


def mk_stars(rng, n=70, rmax=None):
    rmax = rmax if rmax is not None else int(ROWS * 0.4)
    return [(rng.randint(0, rmax), rng.randint(0, COLS - 1), rng.random())
            for _ in range(n)]


def mk_cloud(rng, freqs=(1, 2, 3, 5), length=None):
    # Circular density array. length divides FRAMES so a 1-col/frame drift wraps
    # exactly at the loop boundary -> seamless (no cloud "jump" at frame N->0).
    n = length if length is not None else FRAMES
    cloud = np.zeros(n)
    for f in freqs:
        ph = rng.uniform(0, 2 * math.pi)
        cloud += rng.uniform(0.4, 1.0) * (0.5 + 0.5 * np.sin(
            2 * math.pi * f * np.arange(n) / n + ph))
    return cloud / cloud.max()


def mk_towers(rng, wl, minh, maxh, palette=BUILDING, neon=NEON, wins=True,
              x0=0, x1=None):
    x1 = x1 if x1 is not None else COLS - 2
    towers, x = [], x0
    while x < x1:
        w = rng.randint(4, 11)
        top = wl - rng.randint(minh, maxh)
        color = rng.choice(palette)
        ws = []
        if wins:
            for _ in range(rng.randint(6, 22)):
                wr = rng.randint(top + 1, max(top + 1, wl - 1))
                wc = rng.randint(x + 1, x + w - 2) if w > 3 else x
                ws.append((wr, wc, rng.choice(neon), rng.random()))
        towers.append(dict(x0=x, x1=min(x + w, COLS), top=max(0, top),
                           color=color, wins=ws))
        x += w + rng.randint(0, 2)
    return towers


def night_sky(ch, cl, wl):
    for r in range(0, wl):
        depth = r / max(1, wl)
        for c in range(COLS):
            if random.Random(rk(r, c, 99)).random() < 0.04 + 0.10 * depth:
                put(ch, cl, r, c, "·", SKY_DITHER[min(2, int(depth * 3))])


def grad_sky(ch, cl, r0, r1, colors):
    span = max(1, r1 - r0)
    for r in range(r0, r1):
        f = (r - r0) / span
        col = colors[min(len(colors) - 1, int(f * len(colors)))]
        for c in range(COLS):
            if random.Random(rk(r, c, 41)).random() < 0.12 + 0.30 * f:
                put(ch, cl, r, c, ["·", "░", "▒"][min(2, int(f * 3))], col)


def draw_stars(ch, cl, stars, t):
    for (r, c, ph) in stars:
        tw = 0.5 + 0.5 * math.sin(2 * math.pi * (t + ph))
        put(ch, cl, r, c, "·" if tw < 0.6 else "*",
            STAR_HI if tw > 0.8 else STAR_LO)


def draw_clouds(ch, cl, cloud, frame, rows, palette=CLOUD, thr=0.62, static=True):
    drift = int(frame)
    for band, (r0, r1) in enumerate(rows):
        for r in range(r0, r1):
            for c in range(COLS):
                d = cloud[(c + drift + band * 13) % len(cloud)]
                if d > thr:
                    inten = min(2, int((d - thr) / 0.13))
                    put(ch, cl, r, c, ["░", "▒", "▓"][inten], palette[inten])
                elif static and random.Random(rk(r, c, frame)).random() < 0.01:
                    put(ch, cl, r, c, "▒", STATIC)


def draw_mist(ch, cl, r0, r1, frame, palette=MIST):
    for r in range(r0, r1):
        for c in range(COLS):
            v = 0.5 + 0.5 * math.sin(c * 0.07 + r * 0.4 + 2 * math.pi * 2 * frame / FRAMES)
            if v > 0.6:
                put(ch, cl, r, c, "░" if v < 0.8 else "▒",
                    palette[min(2, int((v - 0.6) * 7))])


def draw_skyline(ch, cl, towers, wl, t, frame, edge=BLD_EDGE):
    for tw in towers:
        for r in range(tw["top"], wl):
            for c in range(tw["x0"], tw["x1"]):
                put(ch, cl, r, c, "█", tw["color"])
        for c in range(tw["x0"], tw["x1"]):
            put(ch, cl, tw["top"], c, "▀", edge)
        for (wr, wc, col, ph) in tw["wins"]:
            fl = 0.55 + 0.45 * (0.5 + 0.5 * math.sin(2 * math.pi * (t * 2 + ph)))
            if random.Random(rk(wr, wc, frame // 6)).random() < 0.06:
                fl *= 0.15
            put(ch, cl, wr, wc, "■", tuple(int(x * fl) for x in col))


def draw_rain(ch, cl, frame, density=1.3, glyph="╱", palette=RAIN,
              over=(" ", "·"), seed=123):
    rng = random.Random(seed)
    for _ in range(int(COLS * density)):
        c0 = rng.randint(0, COLS - 1)
        ln = rng.randint(2, 4)
        spd = rng.randint(3, 5) * (ROWS + ln) / FRAMES  # seamless fall
        phase = rng.random()
        yr = int((phase * (ROWS + ln) + frame * spd) % (ROWS + ln))
        for k in range(ln):
            rr, cc = yr - k, (c0 + k) % COLS
            if 0 <= rr < ROWS and ch[rr][cc] in over:
                put(ch, cl, rr, cc, glyph, palette[min(len(palette) - 1, k)])


def draw_water(ch, cl, wl, frame, palette=WATER, neon=NEON, line=True):
    if line:
        for c in range(COLS):
            put(ch, cl, wl, c, "═", palette[1])
    rng = random.Random(7)
    for r in range(wl + 1, ROWS):
        for c in range(COLS):
            v = math.sin(c * 0.35 + 2 * math.pi * 7 * frame / FRAMES + r * 0.7)
            if v > 0.55:
                put(ch, cl, r, c, "≈" if v > 0.8 else "~",
                    palette[2] if v > 0.85 else palette[0])
            elif random.Random(rk(r, c, frame // 3)).random() < 0.02:
                put(ch, cl, r, c, "·", rng.choice(neon))


def neon_text(ch, cl, r, c, text, color, frame, rate=4, prob=0.12, dim=0.3):
    fl = 1.0 if random.Random(frame // max(1, rate)).random() > prob else dim
    for i, g in enumerate(text):
        put(ch, cl, r, c + i, g, tuple(int(x * fl) for x in color))


def blink_beacon(ch, cl, r, c, color, frame, period=10, glyph="●"):
    on = (frame % period) < period // 2
    put(ch, cl, r, c, glyph, color if on else tuple(int(x * 0.18) for x in color))


def draw_fire(ch, cl, r, c, frame, w=3):
    rng = random.Random(rk(r, c, frame // 2))
    for dc in range(-w, w + 1):
        for dr in range(-2, 1):
            if rng.random() < 0.55 - 0.13 * abs(dc):
                gi = rng.randint(0, 2)
                put(ch, cl, r + dr, c + dc, ("█" if dr == 0 else "▲"), FIRE[gi])


def draw_crowd(ch, cl, base_row, frame, color=C(50, 52, 70), density=0.55):
    for c in range(COLS):
        if random.Random(rk(c, base_row, 5)).random() < density:
            bob = int(1.5 + 1.5 * math.sin(c * 0.5 + 2 * math.pi * 4 * frame / FRAMES))
            put(ch, cl, base_row - bob, c, "▄", color)
            put(ch, cl, base_row - bob + 1, c, "█", tuple(int(x * 0.7) for x in color))


def draw_caustics(ch, cl, r0, r1, frame, palette=POOL):
    for r in range(r0, r1):
        for c in range(COLS):
            v = (math.sin(c * 0.3 + 2 * math.pi * 6 * frame / FRAMES + r * 0.5)
                 + math.sin(c * 0.13 - 2 * math.pi * 4 * frame / FRAMES))
            if v > 1.1:
                put(ch, cl, r, c, "≈" if v > 1.5 else "~",
                    palette[2] if v > 1.6 else palette[1])


def pool_rect(ch, cl, r0, c0, r1, c1, frame, palette=POOL, fill=True):
    for c in range(c0 - 1, c1 + 1):
        put(ch, cl, r0 - 1, c, "─", palette[0])
        put(ch, cl, r1, c, "─", palette[0])
    if fill:
        for r in range(r0, r1):
            for c in range(c0, c1):
                v = math.sin(c * 0.4 + 2 * math.pi * 8 * frame / FRAMES + r * 0.6)
                put(ch, cl, r, c, "▓" if v > 0.3 else "▒",
                    palette[2] if v > 0.6 else palette[1])


def draw_corridor(ch, cl, frame, hoop=C(230, 240, 255), wall=WALL_DK, depth=9,
                  floor=None):
    cx, cy = COLS // 2, ROWS // 2
    for d in range(depth, 0, -1):
        f = d / depth
        hw = max(1, int((COLS // 2 - 2) * f))
        hh = max(1, int((ROWS // 2 - 1) * f))
        c0, c1, r0, r1 = cx - hw, cx + hw, cy - hh, cy + hh
        wcol = wall[d % len(wall)]
        for c in range(c0, c1 + 1):
            put(ch, cl, r0, c, "─", wcol)
            put(ch, cl, r1, c, "─", wcol)
        for r in range(r0, r1 + 1):
            put(ch, cl, r, c0, "│", wcol)
            put(ch, cl, r, c1, "│", wcol)
        if (d + frame // 2) % 3 == 0:
            puls = 0.5 + 0.5 * math.sin(2 * math.pi * (frame / FRAMES) + d)
            hc = tuple(int(x * puls) for x in hoop)
            for c in range(c0, c1 + 1):
                put(ch, cl, r0, c, "═", hc)
                put(ch, cl, r1, c, "═", hc)
            for r in range(r0, r1 + 1):
                put(ch, cl, r, c0, "║", hc)
                put(ch, cl, r, c1, "║", hc)


def draw_cyber(ch, cl, towers, wl, frame, palette=CYBER):
    for r in range(wl, ROWS):
        period = max(1, (r - wl) + 2)
        for c in range(0, COLS):
            if (c + (r - wl)) % period == 0:
                put(ch, cl, r, c, "·", palette[1])
        if (r - wl) % 2 == 0:
            for c in range(COLS):
                put(ch, cl, r, c, "─", tuple(int(x * 0.4) for x in palette[1]))
    for tw in towers:
        col = tw["color"]
        for r in range(tw["top"], wl):
            put(ch, cl, r, tw["x0"], "║", col)
            put(ch, cl, r, tw["x1"] - 1, "║", col)
        for c in range(tw["x0"], tw["x1"]):
            put(ch, cl, tw["top"], c, "═", col)
        for (wr, wc, wcol, ph) in tw["wins"]:
            fl = 0.5 + 0.5 * math.sin(2 * math.pi * (frame / FRAMES * 2 + ph))
            put(ch, cl, wr, wc, "▪", tuple(int(x * fl) for x in wcol))


def draw_holo_cube(ch, cl, cr, cc, w, h, frame, color=C(120, 200, 255)):
    fl = 0.6 + 0.4 * math.sin(2 * math.pi * frame / FRAMES * 2)
    col = tuple(int(x * fl) for x in color)
    r0, r1, c0, c1 = cr - h // 2, cr + h // 2, cc - w // 2, cc + w // 2
    o = 2
    for c in range(c0 + o, c1 + o):
        put(ch, cl, r0 - o, c, "─", col)
        put(ch, cl, r1 - o, c, "─", col)
    for r in range(r0 - o, r1 - o):
        put(ch, cl, r, c0 + o, "│", col)
        put(ch, cl, r, c1 + o, "│", col)
    for c in range(c0, c1):
        put(ch, cl, r0, c, "─", col)
        put(ch, cl, r1, c, "─", col)
    for r in range(r0, r1):
        put(ch, cl, r, c0, "│", col)
        put(ch, cl, r, c1, "│", col)
    put(ch, cl, r0, c0, "┌", col); put(ch, cl, r0, c1, "┐", col)
    put(ch, cl, r1, c0, "└", col); put(ch, cl, r1, c1, "┘", col)
    return r0, c0, r1, c1


# ---- ch2: Sammi's hologram fight-dome ---------------------------------------
def build_dome(seed=2):
    rng = random.Random(seed)
    return dict(rng=rng, smoke=mk_cloud(rng), stage=int(ROWS * 0.80))


def render_dome(scene, t):
    ch, cl = blank(); frame = int(round(t * FRAMES)) % FRAMES
    sr, cx = scene["stage"], COLS // 2
    for r in range(ROWS):
        for c in range(COLS):
            if random.Random(rk(r, c, 3)).random() < 0.02:
                put(ch, cl, r, c, "·", C(20, 18, 30))
    for i in range(6):
        rr = sr - int((sr - 4) * (i + 1) / 7)
        col = C(30 + i * 4, 28 + i * 3, 40 + i * 4)
        for c in range(COLS):
            if c < cx - 4 - i * 4 or c > cx + 4 + i * 4:
                put(ch, cl, rr, c, "▀", col)
    draw_clouds(ch, cl, scene["smoke"], frame,
                [(int(ROWS * 0.18), int(ROWS * 0.28)),
                 (int(ROWS * 0.30), int(ROWS * 0.40))],
                palette=[C(40, 40, 50), C(62, 62, 74), C(88, 88, 102)], thr=0.60)
    for c in range(cx - 11, cx + 11):
        put(ch, cl, sr, c, "═", C(120, 120, 140))
    holo = CYBER[frame % len(CYBER)]
    fig = ["  ▄  ", " ███ ", "▀█▀█▀", "  █  ", " ▟ ▙ "]
    if (frame % 6) < 4:
        for i, line in enumerate(fig):
            for j, g in enumerate(line):
                if g != " ":
                    put(ch, cl, int(ROWS * 0.30) + i, cx - 2 + j, g, holo)
    if 40 < frame < 52:
        rng = random.Random(rk(frame, 1, 1))
        for _ in range(34):
            put(ch, cl, sr - rng.randint(0, 3), cx + rng.randint(-9, 9),
                "▄", C(255, 44, 44))
    return ch, cl


# ---- ch3: summer in the Sprawl (daytime mall) -------------------------------
def build_sprawl(seed=3):
    rng = random.Random(seed)
    return dict(rng=rng)


def render_sprawl(scene, t):
    ch, cl = blank(); frame = int(round(t * FRAMES)) % FRAMES
    grad_sky(ch, cl, 0, int(ROWS * 0.55), HAZE)
    cx = COLS // 2
    for c in range(COLS // 2 - 2, COLS // 2 + 2):
        put(ch, cl, 2, c, "█", SUN)
    base = int(ROWS * 0.70)
    fc = int(COLS * 0.5)
    for r in range(base, base + 5):
        for c in range(fc - 6, fc + 6):
            put(ch, cl, r, c, "▓", C(150, 150, 156))
    for c in range(fc - 7, fc + 7):
        put(ch, cl, base - 1, c, "─", C(120, 122, 128))
    neon_text(ch, cl, int(ROWS * 0.20), int(COLS * 0.62),
              "METRO HOLOGRAFIX", SIGN, frame, rate=3)
    draw_crowd(ch, cl, int(ROWS * 0.90), frame, color=C(60, 58, 70), density=0.7)
    draw_crowd(ch, cl, int(ROWS * 0.96), frame, color=C(40, 40, 52), density=0.8)
    for c in range(COLS):  # heat shimmer
        if random.Random(rk(c, frame, 8)).random() < 0.05:
            r = int(ROWS * 0.60 + 2 * math.sin(c + 2 * math.pi * 8 * frame / FRAMES))
            put(ch, cl, r, c, "~", C(220, 210, 180))
    return ch, cl


# ---- ch4: Sense/Net pyramid in riot -----------------------------------------
def build_pyramid(seed=4):
    return dict(rng=random.Random(seed))


def render_pyramid(scene, t):
    ch, cl = blank(); frame = int(round(t * FRAMES)) % FRAMES
    night_sky(ch, cl, int(ROWS * 0.55))
    cx = COLS // 2; apex = int(ROWS * 0.10); base = int(ROWS * 0.74)
    for r in range(apex, base):
        half = int((r - apex) / (base - apex) * (COLS * 0.42))
        for c in range(cx - half, cx + half):
            shade = C(120, 126, 140) if (c + r) % 7 else C(170, 176, 190)
            put(ch, cl, r, c, "▓", shade)
        put(ch, cl, r, cx - half, "╱", C(200, 206, 220))
        put(ch, cl, r, cx + half, "╲", C(200, 206, 220))
    for c in range(COLS):  # foam barricades
        put(ch, cl, base, c, "▄", C(150, 150, 160))
        put(ch, cl, base + 1, c, "█", C(110, 110, 120))
    riot = BEACON_RED if (frame // 3) % 2 == 0 else C(60, 120, 255)
    hx = int(COLS * (0.3 + 0.4 * (0.5 + 0.5 * math.sin(2 * math.pi * frame / FRAMES))))
    for c in range(hx, hx + 10):
        put(ch, cl, int(ROWS * 0.50), c, "▬", C(40, 44, 60))
    blink_beacon(ch, cl, int(ROWS * 0.48), hx + 2, riot, frame, period=3)
    blink_beacon(ch, cl, int(ROWS * 0.48), hx + 8, riot, frame, period=3, glyph="●")
    rng = random.Random(rk(frame, 4, 4))  # scattered yellow printout
    for _ in range(40):
        put(ch, cl, rng.randint(base + 2, ROWS - 1), rng.randint(0, COLS - 1),
            "▒", C(220, 210, 90))
    return ch, cl


# ---- ch5: Trans-BAMA platform + holographic cigar ---------------------------
def build_bama(seed=5):
    return dict(rng=random.Random(seed))


def render_bama(scene, t):
    ch, cl = blank(); frame = int(round(t * FRAMES)) % FRAMES
    for r in range(0, int(ROWS * 0.55)):  # condo-rack honeycomb
        for c in range(COLS):
            if r % 3 == 0 or c % 6 == 0:
                put(ch, cl, r, c, "▒", C(34, 36, 50))
    cy, cx = int(ROWS * 0.30), COLS // 2  # giant white holographic cigar
    for r in range(cy - 3, cy + 4):
        hw = int(math.sqrt(max(0, 1 - ((r - cy) / 3.5) ** 2)) * COLS * 0.30)
        for c in range(cx - hw, cx + hw):
            put(ch, cl, r, c, "█", C(225, 228, 235))
    neon_text(ch, cl, cy + 5, cx - 4, "FREESIDE", C(0, 240, 220), frame, rate=2)
    for c in range(COLS):  # platform deck
        put(ch, cl, int(ROWS * 0.78), c, "─", C(90, 92, 104))
    draw_crowd(ch, cl, int(ROWS * 0.86), frame, color=C(46, 48, 64), density=0.75)
    return ch, cl


# ---- ch6: blasted industrial moonscape at dawn ------------------------------
def build_moonscape(seed=6):
    rng = random.Random(seed)
    refs = mk_towers(rng, int(ROWS * 0.70), 4, int(ROWS * 0.30),
                     palette=RUST, wins=False)
    beacons = [(t["top"], (t["x0"] + t["x1"]) // 2) for t in refs[::3]]
    return dict(rng=rng, refs=refs, beacons=beacons, wl=int(ROWS * 0.70))


def render_moonscape(scene, t):
    ch, cl = blank(); frame = int(round(t * FRAMES)) % FRAMES
    grad_sky(ch, cl, 0, scene["wl"], [C(60, 56, 70), C(110, 96, 100), C(170, 140, 120)])
    draw_skyline(ch, cl, scene["refs"], scene["wl"], t, frame,
                 edge=C(90, 60, 44))
    for (r, c) in scene["beacons"]:
        blink_beacon(ch, cl, r - 1, c, BEACON_RED, frame, period=8)
    for c in range(COLS):  # broken freeway
        put(ch, cl, scene["wl"], c, "═" if c % 5 else " ", C(70, 66, 60))
    for c in range(COLS):  # dead grass
        if random.Random(rk(c, 6, 6)).random() < 0.2:
            put(ch, cl, scene["wl"] + random.Random(rk(c, 1, 6)).randint(1, 3),
                c, "ι" if False else "·", C(86, 80, 56))
    return ch, cl


# ---- ch7: the Grand Bazaar in the rain --------------------------------------
def build_bazaar(seed=7):
    rng = random.Random(seed)
    ads = [(rng.randint(2, int(ROWS * 0.5)), rng.randint(0, COLS - 4),
            rng.choice(NEON), rng.random()) for _ in range(60)]
    return dict(rng=rng, ads=ads)


def render_bazaar(scene, t):
    ch, cl = blank(); frame = int(round(t * FRAMES)) % FRAMES
    for c in range(COLS):  # soot awnings
        put(ch, cl, 0, c, "▄", C(40, 42, 40))
        put(ch, cl, 1, c, "▀", C(28, 30, 28))
    for (r, c, col, ph) in scene["ads"]:  # thousand flickering ads
        fl = 0.4 + 0.6 * (0.5 + 0.5 * math.sin(2 * math.pi * (t * 3 + ph)))
        put(ch, cl, r, c, "■", tuple(int(x * fl) for x in col))
        put(ch, cl, r, c + 1, "■", tuple(int(x * fl) for x in col))
    for c in range(0, COLS, 9):  # green ironwork
        for r in range(2, int(ROWS * 0.72)):
            put(ch, cl, r, c, "│", C(40, 120, 70))
    base = int(ROWS * 0.72)  # gutted locomotive + headless statues
    for c in range(int(COLS * 0.1), int(COLS * 0.4)):
        put(ch, cl, base, c, "▆", C(70, 66, 60))
        put(ch, cl, base - 1, c, "▀", C(54, 50, 46))
    for c in range(int(COLS * 0.55), int(COLS * 0.85), 4):
        for r in range(base - 3, base):
            put(ch, cl, r, c, "█", C(150, 146, 138))
    draw_rain(ch, cl, frame, density=1.4)
    draw_water(ch, cl, base + int(ROWS * 0.12), frame, palette=WATER, line=False)
    return ch, cl


# ---- ch8: the Zion cluster in orbit -----------------------------------------
def build_zion(seed=8):
    rng = random.Random(seed)
    return dict(rng=rng, stars=mk_stars(rng, 90, ROWS - 1),
                cr=ROWS // 2, cc=COLS // 2, rad=int(ROWS * 0.34))


def render_zion(scene, t):
    ch, cl = blank(); frame = int(round(t * FRAMES)) % FRAMES
    for r in range(ROWS):  # deep space
        for c in range(COLS):
            put(ch, cl, r, c, " ", None)
    draw_stars(ch, cl, scene["stars"], t)
    cr, cc, rad = scene["cr"], scene["cc"], scene["rad"]
    for r in range(cr - rad, cr + rad):
        for c in range(cc - 2 * rad, cc + 2 * rad):
            dx = (c - cc) / 2.0; dy = (r - cr)
            d = math.sqrt(dx * dx + dy * dy)
            if d <= rad:
                plate = ZION_PLATE[(r + c + int(d)) % 3]
                lit = 1.0 if (c - cc) < rad * 0.3 else 0.45  # sun on one side
                glyph = "▓" if (r + c) % 2 else "█"
                put(ch, cl, r, c, glyph, tuple(int(x * lit) for x in plate))
                if random.Random(rk(r, c, 8)).random() < 0.05:
                    put(ch, cl, r, c, "+", C(200, 200, 210))  # welder marks
    return ch, cl


# ---- ch9: the Ninsei arcade after rain --------------------------------------
def build_arcade(seed=9):
    rng = random.Random(seed)
    wl = int(ROWS * 0.74)
    return dict(rng=rng, wl=wl,
                towers=mk_towers(rng, wl, 4, int(ROWS * 0.30)),
                signs=[(rng.randint(int(ROWS * 0.2), int(ROWS * 0.55)),
                        rng.randint(2, COLS - 8), rng.choice(NEON),
                        rng.choice(["HI-LO", "PACHINKO", "TANK WAR", "JACK IN",
                                    "OPEN 24H"])) for _ in range(7)])


def render_arcade(scene, t):
    ch, cl = blank(); frame = int(round(t * FRAMES)) % FRAMES
    wl = scene["wl"]
    night_sky(ch, cl, wl)
    draw_skyline(ch, cl, scene["towers"], wl, t, frame)
    for (r, c, col, txt) in scene["signs"]:
        neon_text(ch, cl, r, c, txt, col, frame, rate=3)
    for c in range(0, COLS, 1):  # tangled fiberoptics
        r = int(wl - 4 + 3 * math.sin(c * 0.5 + 2 * math.pi * 5 * frame / FRAMES))
        if random.Random(rk(c, 9, 9)).random() < 0.4:
            put(ch, cl, r, c, "~", C(90, 200, 220))
    if (frame % 16) < 4:  # azure Tank War flash
        for c in range(COLS):
            for r in range(0, int(ROWS * 0.2)):
                if random.Random(rk(r, c, frame)).random() < 0.1:
                    put(ch, cl, r, c, "░", C(60, 160, 255))
    for c in range(int(COLS * 0.45), int(COLS * 0.52)):  # vendor pushcart
        put(ch, cl, wl - 1, c, "▄", C(160, 120, 60))
    draw_water(ch, cl, wl, frame, palette=WATER, line=True)
    return ch, cl


# ---- ch10: Rue Jules Verne by day -------------------------------------------
def build_rjv_day(seed=10):
    rng = random.Random(seed)
    gliders = [(rng.randint(int(ROWS * 0.15), int(ROWS * 0.5)),
                rng.randint(0, COLS), rng.choice(PRIMARY)) for _ in range(5)]
    return dict(rng=rng, gliders=gliders)


def render_rjv_day(scene, t):
    ch, cl = blank(); frame = int(round(t * FRAMES)) % FRAMES
    for r in range(0, int(ROWS * 0.32)):  # Cannes-blue sky band
        for c in range(int(COLS * 0.30), int(COLS * 0.70)):
            if random.Random(rk(r, c, 10)).random() < 0.4:
                put(ch, cl, r, c, "·", C(120, 170, 220))
    for r in range(0, int(ROWS * 0.14)):  # white sun slash
        for c in range(COLS // 2 - 2, COLS // 2 + 2):
            put(ch, cl, r, c, "█", SUN)
    for side in (0, 1):  # green terraced cliff walls
        for r in range(ROWS):
            edge = int(COLS * 0.30 * (1 - r / ROWS * 0.3))
            rng_c = range(0, edge) if side == 0 else range(COLS - edge, COLS)
            for c in rng_c:
                put(ch, cl, r, c, "▓" if (r + c) % 4 else "▒",
                    GREEN_TERR[(r + c) % 3])
    for i, (gy, gc, col) in enumerate(scene["gliders"]):
        span = COLS * 0.4
        x = int((gc + (frame / FRAMES) * span * (i + 1)) % span + COLS * 0.30)
        y = gy + int(2 * math.sin(2 * math.pi * 3 * frame / FRAMES + i))
        put(ch, cl, y, x, "╱", col); put(ch, cl, y, x + 1, "▲", col)
        put(ch, cl, y, x + 2, "╲", col)
    draw_mist(ch, cl, int(ROWS * 0.84), ROWS, frame)
    return ch, cl


# ---- ch11: candlelit lake restaurant + holo cabaret cube --------------------
def build_lake(seed=11):
    rng = random.Random(seed)
    candles = [(rng.randint(int(ROWS * 0.55), int(ROWS * 0.7)),
                rng.randint(2, COLS - 2), rng.random()) for _ in range(18)]
    return dict(rng=rng, candles=candles)


def render_lake(scene, t):
    ch, cl = blank(); frame = int(round(t * FRAMES)) % FRAMES
    for r in range(int(ROWS * 0.40), int(ROWS * 0.46)):  # far-shore glow
        for c in range(COLS):
            if random.Random(rk(r, c, 11)).random() < 0.3:
                put(ch, cl, r, c, "·", C(120, 90, 160))
    r0, c0, r1, c1 = draw_holo_cube(ch, cl, int(ROWS * 0.30), COLS // 2, 26, 16,
                                    frame, color=C(150, 200, 255))
    bed = (r0 + r1) // 2
    for c in range(c0 + 3, c1 - 3):  # iron bedstead
        put(ch, cl, bed, c, "─", C(200, 210, 220))
    put(ch, cl, bed, c0 + 3, "╫", C(200, 210, 220))
    put(ch, cl, bed, c1 - 3, "╫", C(200, 210, 220))
    put(ch, cl, r0 + 2, (c0 + c1) // 2, "●", C(255, 240, 200))  # dusty bulb
    for (r, c, ph) in scene["candles"]:  # candleflame points
        fl = 0.5 + 0.5 * math.sin(2 * math.pi * (t * 3 + ph))
        put(ch, cl, r, c, "*" if fl > 0.6 else "·",
            tuple(int(x * (0.5 + 0.5 * fl)) for x in C(255, 190, 90)))
    draw_water(ch, cl, int(ROWS * 0.74), frame,
               palette=[C(20, 30, 60), C(34, 46, 84), C(60, 80, 130)],
               neon=[C(255, 190, 90)])
    return ch, cl


# ---- ch12: Rue Jules Verne nightclub strip + novelty constellations ---------
def build_rjv_night(seed=12):
    rng = random.Random(seed)
    bars = [(rng.randint(int(ROWS * 0.45), int(ROWS * 0.6)),
             rng.randint(2, COLS - 10), rng.choice(NEON),
             rng.choice(["HI-LO", "PARADISE", "EMERGENCY", "VINGTIEME"]))
            for _ in range(6)]
    stars = mk_stars(rng, 60, int(ROWS * 0.35))
    return dict(rng=rng, bars=bars, stars=stars)


def render_rjv_night(scene, t):
    ch, cl = blank(); frame = int(round(t * FRAMES)) % FRAMES
    night_sky(ch, cl, int(ROWS * 0.7))
    draw_stars(ch, cl, scene["stars"], t)
    cx = COLS // 2
    if frame < 64:  # novelty constellations (dice + martini)
        for (dr, dc) in [(0, 0), (0, 4), (2, 2), (4, 0), (4, 4)]:
            put(ch, cl, 4 + dr, int(COLS * 0.25) + dc, "*", C(220, 230, 255))
        for (dr, dc) in [(0, 0), (0, 6), (1, 1), (1, 5), (2, 2), (2, 4), (3, 3),
                         (4, 3), (5, 3)]:
            put(ch, cl, 3 + dr, int(COLS * 0.7) + dc, "*", C(255, 240, 180))
    else:  # stars rearrange into a face
        for (dr, dc) in [(0, 2), (0, 6), (2, 4), (4, 1), (4, 7), (5, 2), (5, 6),
                         (5, 3), (5, 4), (5, 5)]:
            put(ch, cl, 3 + dr, cx - 4 + dc, "*", C(255, 200, 220))
    for (r, c, col, txt) in scene["bars"]:
        neon_text(ch, cl, r, c, txt, col, frame, rate=3)
    for i in range(3):  # drone microlights banking
        x = int(((frame / FRAMES) * COLS * 2 + i * 40) % COLS)
        y = int(ROWS * 0.3 + 4 * math.sin(2 * math.pi * 3 * frame / FRAMES + i))
        put(ch, cl, y, x, "╳", C(255, 120, 200))
    draw_crowd(ch, cl, int(ROWS * 0.92), frame, color=C(50, 40, 64), density=0.7)
    return ch, cl


# ---- ch13: the curve of Freeside at midday ----------------------------------
def build_curve(seed=13):
    rng = random.Random(seed)
    pools = [(rng.randint(int(ROWS * 0.2), int(ROWS * 0.55)),
              rng.randint(4, COLS - 10), rng.randint(4, 9)) for _ in range(14)]
    return dict(rng=rng, pools=pools)


def render_curve(scene, t):
    ch, cl = blank(); frame = int(round(t * FRAMES)) % FRAMES
    grad_sky(ch, cl, 0, int(ROWS * 0.6), [C(120, 160, 200), C(150, 185, 215),
                                          C(180, 205, 225)])
    cy = int(ROWS * 1.6); cr = int(ROWS * 1.4)  # big hull arc overhead
    for c in range(COLS):
        r = cy - int(math.sqrt(max(0, cr * cr - (c - COLS / 2) ** 2)))
        for rr in range(max(0, r), max(0, r) + 2):
            put(ch, cl, rr, c, "─", C(120, 140, 150))
    for (pr, pc, pw) in scene["pools"]:  # turquoise pools up the curve
        for c in range(pc, pc + pw):
            put(ch, cl, pr, c, "▬", POOL[1])
    for c in range(int(COLS * 0.2), int(COLS * 0.8), 12):  # white casinos
        put(ch, cl, int(ROWS * 0.58), c, "█", C(230, 232, 238))
        put(ch, cl, int(ROWS * 0.58) - 1, c, "▀", C(200, 204, 212))
    for c in range(int(COLS * 0.35), int(COLS * 0.65)):  # iron bridge
        put(ch, cl, int(ROWS * 0.66), c, "═", C(80, 84, 96))
    for c in range(int(COLS * 0.3), int(COLS * 0.7), 3):  # wildflowers
        put(ch, cl, int(ROWS * 0.70) + int(math.sin(c + 2 * math.pi * 6 * frame / FRAMES)), c, "*",
            random.Random(rk(c, 13, 13)).choice(PRIMARY))
    return ch, cl


# ---- ch14: Straylight's front entrance corridor -----------------------------
def build_entrance(seed=14):
    return dict(rng=random.Random(seed))


def render_entrance(scene, t):
    ch, cl = blank(); frame = int(round(t * FRAMES)) % FRAMES
    draw_corridor(ch, cl, frame, hoop=C(235, 245, 255),
                  wall=[C(40, 36, 34), C(52, 46, 42), C(34, 30, 28)], depth=9)
    cx, cy = COLS // 2, ROWS // 2  # circuit-pattern carpet (blue/scarlet)
    for r in range(cy + 2, ROWS):
        for c in range(COLS):
            if (r + c) % 6 == 0:
                put(ch, cl, r, c, "─", CARPET[0])
            elif (r - c) % 6 == 0:
                put(ch, cl, r, c, "│", CARPET[1])
    glow = 0.6 + 0.4 * math.sin(2 * math.pi * frame / FRAMES)  # frosted pedestal
    for r in range(cy - 1, cy + 2):
        for c in range(cx - 1, cx + 2):
            put(ch, cl, r, c, "█", tuple(int(x * glow) for x in C(230, 240, 255)))
    return ch, cl


# ---- ch15: Straylight museum corridor (night-vision green) ------------------
def build_museum(seed=15):
    rng = random.Random(seed)
    cases = [(rng.randint(int(ROWS * 0.3), int(ROWS * 0.7)),
              rng.randint(2, COLS - 8)) for _ in range(12)]
    return dict(rng=rng, cases=cases)


def render_museum(scene, t):
    ch, cl = blank(); frame = int(round(t * FRAMES)) % FRAMES
    for r in range(ROWS):  # grainy night-vision wash
        for c in range(COLS):
            if random.Random(rk(r, c, frame // 2)).random() < 0.12:
                put(ch, cl, r, c, "·", GREENVIS[0])
    for c in range(COLS):  # vaulted arch
        r = int(ROWS * 0.12 + 0.05 * ROWS * math.sin(c / COLS * math.pi))
        put(ch, cl, r, c, "═", GREENVIS[1])
    for (r, c) in scene["cases"]:  # glass display cases
        for cc in range(c, c + 6):
            put(ch, cl, r, cc, "▢" if False else "□", GREENVIS[1])
        put(ch, cl, r - 1, c + 2, "*", GREENVIS[2])  # glint
    ccx = COLS // 2  # crystal candelabrum
    for (dr, dc) in [(0, 0), (1, -2), (1, 2), (2, -3), (2, 0), (2, 3)]:
        fl = 0.5 + 0.5 * math.sin(2 * math.pi * (t + dc * 0.1))
        put(ch, cl, int(ROWS * 0.2) + dr, ccx + dc, "✦" if False else "*",
            tuple(int(x * fl) for x in GREENVIS[2]))
    return ch, cl


# ---- ch16: Haniwa yacht bridge (zero-g) -------------------------------------
def build_yacht(seed=16):
    rng = random.Random(seed)
    papers = [(rng.random(), rng.randint(0, COLS - 1), rng.randint(1, 2))
              for _ in range(24)]  # int loops/cycle -> seamless drift
    return dict(rng=rng, papers=papers)


def render_yacht(scene, t):
    ch, cl = blank(); frame = int(round(t * FRAMES)) % FRAMES
    for r in range(ROWS):  # dark veneer walls
        for c in range(COLS):
            if c < int(COLS * 0.12) or c > int(COLS * 0.88):
                put(ch, cl, r, c, "▓", C(40, 28, 24))
    cx, cy = COLS // 2, ROWS // 2  # dead console drilled with holes
    for r in range(cy - 3, cy + 3):
        for c in range(cx - 8, cx + 8):
            put(ch, cl, r, c, "█", C(60, 62, 70))
    rng = random.Random(16)
    for _ in range(14):
        put(ch, cl, rng.randint(cy - 3, cy + 2), rng.randint(cx - 8, cx + 7),
            "·", C(10, 10, 12))
    for i in range(5):  # alloy spheres orbiting
        ang = 2 * math.pi * (frame / FRAMES + i / 5)
        sr = cy + int(5 * math.sin(ang)); sc = cx + int(14 * math.cos(ang))
        put(ch, cl, sr, sc, "●", C(210, 214, 224))
    for (ph, c, m) in scene["papers"]:  # paper drifting up in zero-g
        y = int((ph * ROWS - frame * m * ROWS / FRAMES) % ROWS)
        put(ch, cl, y, c, "▭" if False else "=", C(220, 220, 224))
    put(ch, cl, int(ROWS * 0.1), cx, "●", C(255, 250, 230))  # hard cabin light
    return ch, cl


# ---- ch17: the ragged gash in Straylight's tunnel ---------------------------
def build_gash(seed=17):
    rng = random.Random(seed)
    edge = [int(COLS * 0.5 + (COLS * 0.18) * math.sin(r * 0.5) +
            rng.randint(-3, 3)) for r in range(ROWS)]
    return dict(rng=rng, edge=edge)


def render_gash(scene, t):
    ch, cl = blank(); frame = int(round(t * FRAMES)) % FRAMES
    for r in range(0, int(ROWS * 0.30)):  # harsh yellow corridor above
        for c in range(COLS):
            if random.Random(rk(r, c, 17)).random() < 0.25:
                put(ch, cl, r, c, "▒", C(180, 160, 40))
    width = int(COLS * 0.34)
    for r in range(ROWS):  # the gash (dark jagged opening) with blue glow below
        l = scene["edge"][r] - width // 2; rr = scene["edge"][r] + width // 2
        jl = l + random.Random(rk(r, 1, 17)).randint(-2, 2)
        jr = rr + random.Random(rk(r, 2, 17)).randint(-2, 2)
        for c in range(jl, jr):
            glow = max(0, (r / ROWS - 0.3)) * 1.6
            put(ch, cl, r, c, "█", tuple(int(x * (0.2 + glow)) for x in POOL[1]))
        put(ch, cl, r, jl, "▟", C(60, 60, 72)); put(ch, cl, r, jr, "▙", C(60, 60, 72))
    for i in range(6):  # descending stairs
        put(ch, cl, int(ROWS * 0.45) + i * 2, scene["edge"][int(ROWS * 0.45)] - 4 + i,
            "▄", C(120, 140, 150))
    for _ in range(20):  # flickering wall holograms
        rng = random.Random(rk(frame, _, 17))
        put(ch, cl, rng.randint(0, int(ROWS * 0.3)), rng.randint(0, COLS - 1),
            "▲", rng.choice(NEON))
    return ch, cl


# ---- ch18: 3Jane's pool chamber (grenade water column) ----------------------
def build_pool_chamber(seed=18):
    return dict(rng=random.Random(seed))


def render_pool_chamber(scene, t):
    ch, cl = blank(); frame = int(round(t * FRAMES)) % FRAMES
    draw_caustics(ch, cl, 0, int(ROWS * 0.3), frame)  # ceiling caustics
    for c in range(COLS):  # low stone ceiling
        put(ch, cl, int(ROWS * 0.30), c, "▄", C(40, 42, 48))
    for c in range(0, COLS, 7):  # waist-high maze walls
        put(ch, cl, int(ROWS * 0.62), c, "▌", C(70, 72, 80))
        put(ch, cl, int(ROWS * 0.62), c + 1, "▐", C(70, 72, 80))
    pool_rect(ch, cl, int(ROWS * 0.66), int(COLS * 0.25),
              int(ROWS * 0.92), int(COLS * 0.75), frame)
    for c in (int(COLS * 0.2), int(COLS * 0.78)):  # white pool chairs
        put(ch, cl, int(ROWS * 0.64), c, "▟", C(230, 232, 238))
    if 36 < frame < 60:  # grenade wedding-cake water column
        h = int((frame - 36) * 0.8); cx = int(COLS * 0.5)
        for r in range(int(ROWS * 0.78), int(ROWS * 0.78) - h, -1):
            w = max(1, (int(ROWS * 0.78) - r) // 2)
            for c in range(cx - w, cx + w):
                put(ch, cl, r, c, "▒", POOL[2])
    return ch, cl


# ---- ch19: Straylight docking gangway ---------------------------------------
def build_gangway(seed=19):
    return dict(rng=random.Random(seed))


def render_gangway(scene, t):
    ch, cl = blank(); frame = int(round(t * FRAMES)) % FRAMES
    for r in range(ROWS):  # blue nonslip-tile airlock floor
        for c in range(COLS):
            if (r // 2 + c // 4) % 2 == 0:
                put(ch, cl, r, c, "▒", C(24, 40, 70))
    cy, cx = int(ROWS * 0.8), int(COLS * 0.3)  # convex hatch
    for r in range(cy - 4, cy + 4):
        hw = int(math.sqrt(max(0, 16 - (r - cy) ** 2)))
        for c in range(cx - hw, cx + hw):
            put(ch, cl, r, c, "▓", C(90, 96, 110))
    for i in range(18):  # corrugated tube curving up around the hull
        f = i / 18
        x = int(cx + (COLS * 0.5) * f)
        y = int(cy - (ROWS * 0.7) * f - 10 * math.sin(f * 2))
        col = tuple(int(x2 * (0.5 + 0.5 * math.sin(2 * math.pi * 5 * frame / FRAMES + i)))
                    for x2 in C(150, 160, 180))
        for d in range(-3, 4):
            put(ch, cl, y + d, x, "║", col)
        put(ch, cl, y, x, "◯" if False else "●", C(200, 210, 225))  # rung ring
    return ch, cl


# ---- ch20: the bunker beach at nightfall ------------------------------------
def build_beach(seed=20):
    rng = random.Random(seed)
    return dict(rng=rng)


def render_beach(scene, t):
    ch, cl = blank(); frame = int(round(t * FRAMES)) % FRAMES
    grad_sky(ch, cl, 0, int(ROWS * 0.45),
             [C(40, 44, 58), C(70, 66, 80), C(110, 90, 96)])
    draw_mist(ch, cl, int(ROWS * 0.40), int(ROWS * 0.52), frame)  # gray city in mist
    for c in range(int(COLS * 0.2), int(COLS * 0.8), 4):  # low city silhouette
        put(ch, cl, int(ROWS * 0.48), c, "▄", C(70, 74, 84))
    for c in range(COLS):  # tarnished-silver shore line
        put(ch, cl, int(ROWS * 0.56), c, "≈", SAND[2])
    for r in range(int(ROWS * 0.58), ROWS):  # combed beach (drift wraps at loop)
        comb = round(frame / FRAMES * 88)  # 88 = 8*11 -> 0 mod 11 at loop end
        for c in range(COLS):
            if (c + r * 2 + comb) % 11 < 2:
                put(ch, cl, r, c, "·", SAND[1])
    bx = int(COLS * 0.62)  # concrete bunker
    for r in range(int(ROWS * 0.62), int(ROWS * 0.78)):
        for c in range(bx, bx + 16):
            put(ch, cl, r, c, "█", C(54, 52, 50))
    for r in range(int(ROWS * 0.70), int(ROWS * 0.78)):  # doorway
        for c in range(bx + 6, bx + 10):
            put(ch, cl, r, c, " ", None)
    draw_fire(ch, cl, int(ROWS * 0.76), bx + 8, frame, w=2)  # firelight in doorway
    for c in range(COLS):  # blowing sand
        if random.Random(rk(c, frame, 20)).random() < 0.04:
            put(ch, cl, int(ROWS * 0.55 + 3 * math.sin(c + 2 * math.pi * 5 * frame / FRAMES)), c, "·",
                SAND[2])
    return ch, cl


# ---- ch21: the gray void breaking apart (neon hieroglyphs) ------------------
def build_void(seed=21):
    rng = random.Random(seed)
    return dict(rng=rng)


def render_void(scene, t):
    ch, cl = blank(); frame = int(round(t * FRAMES)) % FRAMES
    for r in range(ROWS):  # muted dead-gray beach/bunker
        for c in range(COLS):
            if random.Random(rk(r, c, 21)).random() < 0.06:
                put(ch, cl, r, c, "·", C(60, 62, 66))
    for c in range(int(COLS * 0.3), int(COLS * 0.7)):  # bunker wall
        for r in range(int(ROWS * 0.4), int(ROWS * 0.7)):
            put(ch, cl, r, c, "▒", C(46, 46, 50))
    glyphs = ["╬", "╠", "╣", "╦", "╩", "◆", "▲", "║", "═"]
    rng = random.Random(21)
    for _ in range(120):  # crawling neon hieroglyphs speeding across
        gc = rng.randint(0, COLS - 1)
        base = rng.random() * ROWS
        m = rng.randint(1, 3)  # int falls/loop -> seamless
        gr = int((base + frame * m * ROWS / FRAMES) % ROWS)
        col = rng.choice(CYBER)
        st = (frame // 2) % 2  # strobe afterimage
        put(ch, cl, gr, gc, rng.choice(glyphs),
            col if st else tuple(int(x * 0.4) for x in col))
    return ch, cl


# ---- ch22: 3Jane's pool court + climb to the axis ---------------------------
def build_court(seed=22):
    return dict(rng=random.Random(seed))


def render_court(scene, t):
    ch, cl = blank(); frame = int(round(t * FRAMES)) % FRAMES
    for r in range(ROWS):  # white-tiled court
        for c in range(COLS):
            if (r // 2 + c // 3) % 2 == 0:
                put(ch, cl, r, c, "▒", C(180, 184, 190))
    pool_rect(ch, cl, int(ROWS * 0.55), int(COLS * 0.18),
              int(ROWS * 0.85), int(COLS * 0.45), frame,
              palette=[C(150, 160, 170), C(190, 200, 210), C(220, 228, 236)],
              fill=False)
    for c in range(0, int(COLS * 0.6), 8):  # ragged maze walls
        put(ch, cl, int(ROWS * 0.50), c, "▌", C(150, 152, 158))
    cx = int(COLS * 0.75)  # bright vertical shaft to the axis (zero-g)
    for r in range(ROWS):
        glow = 0.4 + 0.4 * math.sin(2 * math.pi * 6 * frame / FRAMES + r * 0.3)
        for c in range(cx - 1, cx + 2):
            put(ch, cl, r, c, "█", tuple(int(x * glow) for x in C(230, 235, 245)))
        if r % 3 == 0:
            put(ch, cl, r, cx, "═", C(120, 130, 150))  # ladder rungs
    return ch, cl


# ---- ch23: the Tessier-Ashpool cores (cyberspace climax) --------------------
def build_cores(seed=23):
    rng = random.Random(seed)
    wl = int(ROWS * 0.6)
    return dict(rng=rng, wl=wl,
                towers=mk_towers(rng, wl, 6, int(ROWS * 0.5),
                                 palette=CYBER, neon=CYBER))


def render_cores(scene, t):
    ch, cl = blank(); frame = int(round(t * FRAMES)) % FRAMES
    wl = scene["wl"]
    draw_cyber(ch, cl, scene["towers"], wl, frame)
    cx = int(COLS * (0.2 + 0.6 * (frame / FRAMES)))  # Kuang program arcing
    cy = int(ROWS * 0.2 + 6 * math.sin(frame * 0.3))
    for d in range(-2, 3):
        put(ch, cl, cy, cx + d, "◆", C(255, 255, 255))
    sx = int(COLS * 0.5)  # dark shadow-mass erupting
    for r in range(wl, ROWS):
        w = (r - wl) * 2
        for c in range(sx - w, sx + w):
            if random.Random(rk(r, c, 23)).random() < 0.5:
                put(ch, cl, r, c, "█", C(8, 6, 14))
    return ch, cl


# ---- coda: the Hyatt suite, Tokyo (wall-screen + shuriken) ------------------
def build_coda(seed=99):
    return dict(rng=random.Random(seed), stars=mk_stars(random.Random(seed), 40,
                int(ROWS * 0.3)))


def render_coda(scene, t):
    ch, cl = blank(); frame = int(round(t * FRAMES)) % FRAMES
    night_sky(ch, cl, int(ROWS * 0.4))  # Imperial Gardens dark beyond window
    draw_stars(ch, cl, scene["stars"], t)
    for c in range(COLS):  # window frame / floor
        put(ch, cl, int(ROWS * 0.40), c, "─", C(60, 60, 70))
    for r in range(int(ROWS * 0.42), ROWS):  # polished pine floor + futons
        for c in range(COLS):
            if (r + c) % 9 == 0:
                put(ch, cl, r, c, "·", C(50, 42, 36))
    for c in range(int(COLS * 0.1), int(COLS * 0.45)):  # black futons
        put(ch, cl, int(ROWS * 0.78), c, "▄", C(20, 20, 24))
    sc0, sc1 = int(COLS * 0.55), int(COLS * 0.92)  # enormous Cray wall-screen
    sr0, sr1 = int(ROWS * 0.10), int(ROWS * 0.62)
    for r in range(sr0, sr1):
        for c in range(sc0, sc1):
            fl = 0.7 + 0.3 * random.Random(rk(r, c, frame)).random()
            put(ch, cl, r, c, "▒", tuple(int(x * fl) for x in SCREEN_FACE[0]))
    fcx, fcy = (sc0 + sc1) // 2, (sr0 + sr1) // 2  # colossal face on screen
    for (dr, dc) in [(-3, -5), (-3, 5)]:  # eyes
        put(ch, cl, fcy + dr, fcx + dc, "█", SCREEN_FACE[2])
        put(ch, cl, fcy + dr, fcx + dc + 1, "█", SCREEN_FACE[2])
    for dr in range(-1, 4):  # nose
        put(ch, cl, fcy + dr, fcx, "▓", SCREEN_FACE[1])
    for dc in range(-5, 6):  # mouth (yellow teeth)
        put(ch, cl, fcy + 6, fcx + dc, "▄", C(210, 200, 120))
    # shuriken sweeps across and back (0->1->0) so the loop closes smoothly
    sx = int(sc0 + (sc1 - sc0) * (0.5 - 0.5 * math.cos(2 * math.pi * frame / FRAMES)))
    put(ch, cl, fcy, sx, "◆", C(235, 240, 250))
    for i in range(3):  # last glimpse: scarlet data-tiers, three tiny figures
        put(ch, cl, ROWS - 2, int(COLS * 0.2) + i, "▲", SCARLET[2])
    for r in range(ROWS - 5, ROWS):
        for c in range(int(COLS * 0.15), int(COLS * 0.30)):
            if (r + c) % 2 == 0:
                put(ch, cl, r, c, "─", SCARLET[(r) % 3])
    return ch, cl


SCENES = {
    "ch01": dict(build=build_chiba,        render=render_chiba,        wav="ch01.wav"),
    "ch02": dict(build=build_dome,         render=render_dome,         wav="ch02.wav"),
    "ch03": dict(build=build_sprawl,       render=render_sprawl,       wav="ch03.wav"),
    "ch04": dict(build=build_pyramid,      render=render_pyramid,      wav="ch04.wav"),
    "ch05": dict(build=build_bama,         render=render_bama,         wav="ch05.wav"),
    "ch06": dict(build=build_moonscape,    render=render_moonscape,    wav="ch06.wav"),
    "ch07": dict(build=build_bazaar,       render=render_bazaar,       wav="ch07.wav"),
    "ch08": dict(build=build_zion,         render=render_zion,         wav="ch08.wav"),
    "ch09": dict(build=build_arcade,       render=render_arcade,       wav="ch09.wav"),
    "ch10": dict(build=build_rjv_day,      render=render_rjv_day,      wav="ch10.wav"),
    "ch11": dict(build=build_lake,         render=render_lake,         wav="ch11.wav"),
    "ch12": dict(build=build_rjv_night,    render=render_rjv_night,    wav="ch12.wav"),
    "ch13": dict(build=build_curve,        render=render_curve,        wav="ch13.wav"),
    "ch14": dict(build=build_entrance,     render=render_entrance,     wav="ch14.wav"),
    "ch15": dict(build=build_museum,       render=render_museum,       wav="ch15.wav"),
    "ch16": dict(build=build_yacht,        render=render_yacht,        wav="ch16.wav"),
    "ch17": dict(build=build_gash,         render=render_gash,         wav="ch17.wav"),
    "ch18": dict(build=build_pool_chamber, render=render_pool_chamber, wav="ch18.wav"),
    "ch19": dict(build=build_gangway,      render=render_gangway,      wav="ch19.wav"),
    "ch20": dict(build=build_beach,        render=render_beach,        wav="ch20.wav"),
    "ch21": dict(build=build_void,         render=render_void,         wav="ch21.wav"),
    "ch22": dict(build=build_court,        render=render_court,        wav="ch22.wav"),
    "ch23": dict(build=build_cores,        render=render_cores,        wav="ch23.wav"),
    "coda": dict(build=build_coda,         render=render_coda,         wav="coda.wav"),
}


def render_one(scene_key, mode):
    spec = SCENES[scene_key]
    scene = spec["build"]()
    os.makedirs(f"{BASE}/output", exist_ok=True)
    print(f"[{scene_key}] grid {COLS}x{ROWS}, {FRAMES} frames @ {FPS}fps", flush=True)
    tmp = tempfile.mkdtemp(prefix="ascii_")
    for i in range(FRAMES):
        ch, cl = spec["render"](scene, i / FRAMES)
        img = raster(ch, cl)
        img.save(f"{tmp}/{i:04d}.png")
        if i == 0:
            img.save(f"{BASE}/output/{scene_key}_ascii_frame.png")
    loop = f"{BASE}/output/{scene_key}_ascii_loop.mp4"
    subprocess.run(["ffmpeg", "-y", "-framerate", str(FPS), "-i", f"{tmp}/%04d.png",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18",
                    loop, "-loglevel", "error"], check=True)
    if mode == "full":
        wav = f"{BASE}/output/{spec['wav']}"
        out = f"{BASE}/output/{scene_key}.mp4"
        subprocess.run(["ffmpeg", "-y", "-stream_loop", "-1", "-i", loop, "-i", wav,
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20",
                        "-c:a", "aac", "-b:a", "160k", "-shortest", out,
                        "-loglevel", "error"], check=True)
        print(f"FULL -> {out}", flush=True)
    else:
        out = f"{BASE}/output/{scene_key}_ascii_sample.mp4"
        subprocess.run(["ffmpeg", "-y", "-stream_loop", "1", "-i", loop,
                        "-c", "copy", out, "-loglevel", "error"], check=True)
        print(f"SAMPLE -> {out}", flush=True)


def main():
    # accept mode ("sample"/"full") and target ("all" or a scene key) in any order
    mode, key = "sample", "ch01"
    for a in sys.argv[1:]:
        if a in ("sample", "full"):
            mode = a
        elif a == "all" or a in SCENES:
            key = a
    if key == "all":
        for k in SCENES:
            render_one(k, mode)
    else:
        render_one(key, mode)


if __name__ == "__main__":
    main()
