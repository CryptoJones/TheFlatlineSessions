"""Procedural scene generator -- endless non-repeating scenes from one seed.

`ascii_anim` ships a fixed set of hand-authored compositions, which is right for
a scene-per-chapter movie and not enough for a long one: a six-hour render at
ten seconds a scene needs a couple of thousand scenes that never repeat.

Re-seeding the stock builders does not get you there. They take a `seed`
argument, but most of them draw fixed geometry off ROWS/COLS and never consult
it -- measured across the set, the majority return a mean pixel delta of 0.00
between two different seeds. What varies their look is randomness hashed from
screen position and frame number, which the scene seed never reaches.

So this composes scenes instead of re-seeding them. A scene is a LAYER STACK
assembled from the drawing primitives in `ascii_anim`, and every parameter --
horizon height, tower density, palette hue, weather, motion, and which layers
are present at all -- comes from the seed. Distinctness is measured rather than
assumed: `render_scenes.py --selfcheck` reports the closest pair over a sample
and fails if any two scenes collapse onto each other.

Optionally the layer stack is chosen from a SOURCE TEXT: hand it a passage and
the archetype is picked from the imagery in it, so a long movie's picture can
follow whatever it is scoring. Parameters only -- no text is ever drawn on
screen, and nothing from the source is copied into the output.
"""
from __future__ import annotations

import colorsys
import math
import random
import re

import ascii_anim as A

FRAMES = 120          # 10s @ 12fps -- one seamless loop per scene, no tiling
A.FRAMES = FRAMES     # helpers phase off A.FRAMES; keep them on OUR loop


# ---- palette -----------------------------------------------------------------

def hshift(col, d, sat=1.0, val=1.0):
    """Rotate hue, optionally scale saturation/value. Keeps art coherent."""
    h, s, v = colorsys.rgb_to_hsv(*[x / 255.0 for x in col])
    r, g, b = colorsys.hsv_to_rgb((h + d) % 1.0,
                                  max(0.0, min(1.0, s * sat)),
                                  max(0.0, min(1.0, v * val)))
    return (int(r * 255), int(g * 255), int(b * 255))


def pal(colors, d, sat=1.0, val=1.0):
    return [hshift(c, d, sat, val) for c in colors]


# ---- what the source text is describing --------------------------------------------
# Keyword families -> layer stack. Scored per passage; the winner picks the
# archetype, and the runners-up survive as modifiers.

FAMILIES = {
    "port":       "harbor port dock bay ship freighter pier wharf tide quay barge",
    "sprawl":     "sprawl city tower skyline block arcology district highway megastructure",
    "street":     "street crowd alley market bazaar stall vendor sidewalk shop bar",
    "interior":   "room corridor hall chamber door wall ceiling elevator cubicle loft cabin",
    "matrix":     "matrix cyberspace deck ice data grid construct console jack program network",
    "orbital":    "orbit spindle station axis dome habitat gravity shaft torus colony",
    "shore":      "beach sand surf shore wave dune ocean sea foam",
    "void":       "void empty nothing blank silence gray absence static",
    "industrial": "machine engine metal rust pipe cable generator weld girder scaffold",
    "garden":     "garden tree grass green leaf terrace vine flower moss",
}
MODS = {
    "rain":  "rain wet drizzle downpour damp puddle",
    "mist":  "fog mist haze smoke steam vapor",
    "night": "night dark neon star moon midnight",
    "day":   "sun morning daylight bright noon dawn",
    "fire":  "fire flame burn ember spark torch",
    "crowd": "crowd people throng faces figures bodies",
}
FAMILIES = {k: set(v.split()) for k, v in FAMILIES.items()}
MODS = {k: set(v.split()) for k, v in MODS.items()}
ORDER = list(FAMILIES)

_word = re.compile(r"[a-z']+")


def read_passage(text):
    """Source passage -> (archetype, modifier strengths).

    Derives parameters only; nothing from the text reaches the screen.
    """
    w = _word.findall(text.lower())
    if not w:
        return "sprawl", {}
    n = len(w)
    score = {k: sum(1 for x in w if x in s) for k, s in FAMILIES.items()}
    arch = max(ORDER, key=lambda k: (score[k], -ORDER.index(k)))
    if score[arch] == 0:
        arch = "sprawl"
    mods = {k: min(1.0, sum(1 for x in w if x in s) / max(6.0, n * 0.04))
            for k, s in MODS.items()}
    return arch, mods


# ---- scene construction ------------------------------------------------------

STACKS = {
    "port":       ["sky", "stars", "clouds", "skyline", "water", "cranes"],
    "sprawl":     ["sky", "stars", "clouds", "skyline", "ground", "signs"],
    "street":     ["sky", "skyline", "ground", "crowd", "signs"],
    "interior":   ["dark", "walls", "corridor", "floorgrid", "screens"],
    "matrix":     ["dark", "cyber", "holo"],
    "orbital":    ["dark", "spindle", "lake", "beacons"],
    "shore":      ["sky", "stars", "clouds", "water", "sand"],
    "void":       ["dark", "drift"],
    "industrial": ["sky", "skyline", "ground", "fire", "scaffold"],
    "garden":     ["sky", "clouds", "terraces", "ground"],
}


def build(seed, arch, mods):
    """All geometry is drawn from `rng`, so every seed is a different scene."""
    rng = random.Random(int(seed))
    R, C = A.ROWS, A.COLS
    night = mods.get("night", 0) >= mods.get("day", 0)

    hue = rng.uniform(0, 1) if rng.random() < 0.55 else rng.uniform(-0.12, 0.12)
    sat = rng.uniform(0.75, 1.25)
    val = rng.uniform(0.8, 1.15) * (0.85 if night else 1.1)

    wl = int(R * rng.uniform(0.42, 0.78))          # horizon
    s = dict(arch=arch, mods=mods, rng=rng, night=night, wl=wl,
             hue=hue, layers=list(STACKS.get(arch, STACKS["sprawl"])),
             neon=pal(A.NEON, hue, sat, val),
             bld=pal(A.BUILDING, hue, sat, val * 0.9),
             edge=hshift(A.BLD_EDGE, hue, sat, val),
             water=pal(A.WATER, hue, sat, val),
             cyber=pal(A.CYBER, hue, sat, val),
             mistp=pal(A.MIST, hue, sat, val),
             cloudp=pal(A.CLOUD, hue, sat, val),
             sand=pal(A.SAND, hue, sat, val),
             green=pal(A.GREEN_TERR, hue, sat, val),
             pool=pal(A.POOL, hue, sat, val),
             rainp=pal(A.RAIN, hue, sat, val),
             rainseed=rng.randrange(1 << 30),
             scroll=rng.choice((-2, -1, 0, 1, 2)),
             pulse=rng.randint(1, 4))

    # `void` was the ONLY source of near-identical frames (10 of 10 colliding
    # pairs over a 300-scene sample): "dark"+"drift" is sparse motes on black,
    # and sparse motes on black all look alike. Give it real choices.
    if arch == "void":
        s["layers"] = ["dark"] + rng.sample(
            ["drift", "static", "ghostgrid", "holo", "beacons"], rng.randint(2, 4))
    if rng.random() < 0.35:                      # unsettle every other archetype
        extra = rng.choice(["static", "beacons", "holo", "mistband"])
        if extra not in s["layers"]:
            s["layers"].append(extra)

    if "walls" in s["layers"]:
        s["panel"] = rng.randint(5, 16)
        s["wallp"] = pal(A.WALL_DK, hue, sat, val)
        if rng.random() < 0.6:
            s["door"] = (rng.randint(2, max(3, R - 8)), rng.randrange(max(1, C - 12)),
                         rng.randint(5, 11), rng.randint(4, 9))
        if rng.random() < 0.5:
            s["cond"] = sorted(rng.sample(range(1, R - 1), rng.randint(1, 4)))
    if "floorgrid" in s["layers"]:
        s["fg"] = rng.randint(2, 6)
    if "spindle" in s["layers"]:
        s["spamp"] = rng.uniform(0.35, 1.0)
        s["splight"] = rng.randint(20, 90)
    if "lake" in s["layers"]:
        c0 = rng.randrange(max(1, C // 2))
        s["lake"] = (rng.randint(max(1, R // 2), R - 3), c0,
                     c0 + rng.randint(12, max(13, C - c0 - 1)))
    if "static" in s["layers"]:
        s["staticd"] = rng.uniform(0.01, 0.14)
        s["staticg"] = rng.choice(("·", "∙", "▒", "░", "'", "`"))
    if "ghostgrid" in s["layers"]:
        s["gg"] = (rng.randint(3, 11), rng.randint(2, 7),
                   hshift(A.CYBER[rng.randrange(3)], hue, sat, val * 0.5))
    if "mistband" in s["layers"]:
        r0 = rng.randint(0, max(1, R - 8))
        s["mb"] = (r0, min(R, r0 + rng.randint(3, 12)))

    if "skyline" in s["layers"]:
        lo = rng.randint(4, max(5, int(R * 0.22)))
        hi = lo + rng.randint(4, max(5, int(R * 0.40)))
        s["towers"] = A.mk_towers(rng, wl, lo, hi, palette=s["bld"],
                                  neon=s["neon"], wins=rng.random() < 0.85)
    if "cyber" in s["layers"]:
        s["towers"] = A.mk_towers(rng, wl, 3, max(4, int(R * 0.3)),
                                  palette=s["bld"], neon=s["neon"], wins=False)
    if "stars" in s["layers"]:
        s["stars"] = A.mk_stars(rng, n=rng.randint(30, 150),
                                rmax=max(2, wl - 1))
    if "clouds" in s["layers"]:
        s["cloud"] = A.mk_cloud(rng, freqs=tuple(sorted(rng.sample(
            (1, 2, 3, 4, 5, 6, 7), rng.randint(3, 4)))), length=FRAMES)
        s["cbands"] = [(max(0, wl - rng.randint(6, 14)), wl)]
    if "cranes" in s["layers"]:
        s["cranes"] = [(rng.randrange(C), wl) for _ in range(rng.randint(1, 5))]
    if "fire" in s["layers"]:
        s["fires"] = [(wl + rng.randint(1, max(2, R - wl - 2)), rng.randrange(C),
                       rng.randint(2, 4)) for _ in range(rng.randint(1, 5))]
    if "holo" in s["layers"]:
        s["cubes"] = [(rng.randint(6, max(7, R - 6)), rng.randrange(C),
                       rng.randint(7, 22), rng.randint(4, 12))
                      for _ in range(rng.randint(1, 4))]
    if "beacons" in s["layers"]:
        s["bcn"] = [(rng.randint(1, R - 2), rng.randrange(C),
                     rng.randint(6, 20)) for _ in range(rng.randint(2, 9))]
    if "signs" in s["layers"]:
        words = ["OPEN", "24H", "HOTEL", "BAR", "CHEAP", "ROOMS", "LOTTO",
                 "SUSHI", "CLINIC", "PAWN", "LIVE", "COLD", "NOODLE", "LOANS"]
        s["signs"] = [(rng.randint(1, max(2, wl - 1)),
                       rng.randrange(max(1, C - 10)), rng.choice(words),
                       rng.choice(s["neon"])) for _ in range(rng.randint(1, 6))]
    if "terraces" in s["layers"]:
        s["terr"] = [(rng.randint(2, R - 3), rng.randint(6, 30),
                      rng.randrange(C)) for _ in range(rng.randint(3, 10))]
    if "screens" in s["layers"]:
        s["scr"] = [(rng.randint(2, R - 6), rng.randrange(max(1, C - 14)),
                     rng.randint(6, 13), rng.randint(3, 6))
                    for _ in range(rng.randint(1, 5))]
    if "drift" in s["layers"]:
        s["motes"] = [(rng.uniform(0, R), rng.uniform(0, C), rng.random())
                      for _ in range(rng.randint(40, 220))]
    if "scaffold" in s["layers"]:
        s["scaf"] = [(rng.randrange(C), rng.randint(3, max(4, wl)))
                     for _ in range(rng.randint(3, 14))]
    return s


def render(s, t):
    """Draw frame at phase t in [0,1)."""
    ch, cl = A.blank()
    f = int(t * FRAMES) % FRAMES
    R, C, wl, rng = A.ROWS, A.COLS, s["wl"], s["rng"]
    m = s["mods"]

    for layer in s["layers"]:
        if layer == "sky":
            if s["night"]:
                A.night_sky(ch, cl, wl)
            else:
                A.grad_sky(ch, cl, 0, wl, pal(A.DAY_SKY, s["hue"]))
        elif layer == "dark":
            pass
        elif layer == "stars":
            A.draw_stars(ch, cl, s["stars"], t)
        elif layer == "clouds":
            A.draw_clouds(ch, cl, s["cloud"], f, s["cbands"],
                          palette=s["cloudp"], thr=0.55 + 0.2 * (1 - m.get("mist", 0)))
        elif layer == "skyline":
            A.draw_skyline(ch, cl, s["towers"], wl, t, f, edge=s["edge"])
        elif layer == "cyber":
            A.draw_cyber(ch, cl, s["towers"], wl, f, palette=s["cyber"])
        elif layer == "corridor":
            A.draw_corridor(ch, cl, f, depth=6 + (f % 2) + len(s["layers"]))
        elif layer == "water":
            A.draw_water(ch, cl, wl, f, palette=s["water"], neon=s["neon"])
        elif layer == "ground":
            for r in range(wl, R):
                for c in range(C):
                    if random.Random(A.rk(r, c, s["hue"] * 1e6 // 1)).random() < .05:
                        A.put(ch, cl, r, c, "·", s["bld"][(r + c) % len(s["bld"])])
        elif layer == "sand":
            for r in range(wl, R):
                for c in range(C):
                    if random.Random(A.rk(r, c, 7)).random() < 0.35:
                        A.put(ch, cl, r, c, "·", s["sand"][(r - wl) % 3])
        elif layer == "crowd":
            A.draw_crowd(ch, cl, min(R - 2, wl + 2), f,
                         density=0.25 + 0.6 * m.get("crowd", 0.3))
        elif layer == "cranes":
            for cx, cy in s["cranes"]:
                for r in range(max(0, cy - 8), cy):
                    A.put(ch, cl, r, cx, "│", s["edge"])
                for c in range(cx, min(C, cx + 7)):
                    A.put(ch, cl, max(0, cy - 8), c, "─", s["edge"])
        elif layer == "fire":
            for r, c, w in s["fires"]:
                A.draw_fire(ch, cl, r, c, f, w=w)
        elif layer == "holo":
            for cr, cc, w, h in s["cubes"]:
                A.draw_holo_cube(ch, cl, cr, cc, w, h, f,
                                 color=s["cyber"][0])
        elif layer == "beacons":
            for r, c, p in s["bcn"]:
                A.blink_beacon(ch, cl, r, c, s["neon"][1], f, period=p)
        elif layer == "signs":
            for r, c, w, col in s["signs"]:
                A.neon_text(ch, cl, r, c, w, col, f, rate=s["pulse"])
        elif layer == "terraces":
            for r, w, c0 in s["terr"]:
                for c in range(c0, min(C, c0 + w)):
                    A.put(ch, cl, r, c, "▄", s["green"][(c // 3) % 3])
        elif layer == "screens":
            for r, c, w, h in s["scr"]:
                A.pool_rect(ch, cl, r, c, r + h, min(C - 1, c + w), f,
                            palette=s["pool"])
        elif layer == "curve":
            for c in range(C):
                y = int(wl - (R * 0.22) * math.sin(math.pi * c / max(1, C - 1)))
                A.put(ch, cl, max(0, min(R - 1, y)), c, "─", s["edge"])
                for r in range(max(0, min(R - 1, y)) + 1, R):
                    if random.Random(A.rk(r, c, 3)).random() < 0.06:
                        A.put(ch, cl, r, c, "·", s["green"][r % 3])
        elif layer == "scaffold":
            for c0, h in s["scaf"]:
                for r in range(max(0, wl - h), wl):
                    A.put(ch, cl, r, c0, "┃", s["edge"])
                    if r % 3 == 0:
                        for c in range(c0, min(C, c0 + 4)):
                            A.put(ch, cl, r, c, "─", s["edge"])
        elif layer == "walls":
            for r in range(R):
                for c in range(C):
                    v = random.Random(A.rk(r, c, 21)).random()
                    A.put(ch, cl, r, c, "▒" if v < 0.5 else "░",
                          s["wallp"][(r + c) % len(s["wallp"])])
            for c in range(0, C, s["panel"]):
                for r in range(R):
                    A.put(ch, cl, r, c, "│", s["edge"])
            if "cond" in s:
                for r in s["cond"]:
                    for c in range(C):
                        A.put(ch, cl, r, c, "═" if c % 9 else "╪", s["edge"])
            if "door" in s:
                dr, dc, dw, dh = s["door"]
                for r in range(dr, min(R, dr + dh)):
                    for c in range(dc, min(C, dc + dw)):
                        edge = r in (dr, dr + dh - 1) or c in (dc, dc + dw - 1)
                        A.put(ch, cl, r, c, "█" if edge else "▓",
                              s["neon"][0] if edge else s["wallp"][0])
        elif layer == "floorgrid":
            base = int(R * 0.72)
            for r in range(base, R):
                k = (r - base) + 1
                for c in range(0, C, max(2, s["fg"] * k // 2 or 2)):
                    A.put(ch, cl, r, c, "·", s["edge"])
                A.put(ch, cl, r, 0, "─", s["edge"]) if r % 2 == 0 else None
        elif layer == "spindle":
            amp = s["spamp"]
            for c in range(C):
                x = c / max(1, C - 1)
                y = int(wl - amp * (2 * x - 1) ** 2 * (wl * 0.9))
                y = max(0, min(R - 1, y))
                A.put(ch, cl, y, c, "─", s["edge"])
                for r in range(y + 1, R):
                    v = random.Random(A.rk(r, c, 11)).random()
                    if v < 0.12:
                        A.put(ch, cl, r, c, "▄", s["green"][(r + c) % 3])
                    elif v < 0.15:
                        A.put(ch, cl, r, c, "·", s["neon"][c % len(s["neon"])])
            for n in range(s["splight"]):
                rr = random.Random(A.rk(n, 5, 0)).randrange(R)
                cc = random.Random(A.rk(n, 6, 0)).randrange(C)
                A.put(ch, cl, rr, cc, "∙", s["neon"][n % len(s["neon"])])
        elif layer == "lake":
            lr, c0, c1 = s["lake"]
            A.draw_water(ch, cl, lr, f, palette=s["water"], neon=s["neon"])
        elif layer == "static":
            for r in range(R):
                for c in range(C):
                    if random.Random(A.rk(r, c, f // 2, s["rainseed"])).random() < s["staticd"]:
                        A.put(ch, cl, r, c, s["staticg"], A.STATIC)
        elif layer == "ghostgrid":
            gr, gc, col = s["gg"]
            off = int(s["scroll"] * f * 0.25)
            for r in range(R):
                for c in range(C):
                    if (r + off) % gr == 0 or (c - off) % max(1, gc * 3) == 0:
                        A.put(ch, cl, r, c, "─" if (r + off) % gr == 0 else "│", col)
        elif layer == "mistband":
            A.draw_mist(ch, cl, s["mb"][0], s["mb"][1], f, palette=s["mistp"])
        elif layer == "drift":
            for r0, c0, ph in s["motes"]:
                r = int((r0 + s["scroll"] * f * 0.05 + 40 * ph) % R)
                c = int((c0 + f * 0.15 * (1 + ph)) % C)
                A.put(ch, cl, r, c, "·" if ph < .6 else "∙",
                      s["cyber"][int(ph * 3) % 3])

    if m.get("mist", 0) > 0.25:
        A.draw_mist(ch, cl, max(0, wl - 6), min(R, wl + 4), f, palette=s["mistp"])
    if m.get("rain", 0) > 0.15:
        A.draw_rain(ch, cl, f, density=0.4 + 2.2 * m["rain"],
                    palette=s["rainp"], seed=s["rainseed"])
    return ch, cl


def scene(seed, passage=None):
    """seed -> (scene state, archetype name).

    Given a source passage the archetype follows its imagery. Without one it is
    drawn from the seed, so the generator is fully usable with no text at all.
    """
    if passage:
        arch, mods = read_passage(passage)
    else:
        r = random.Random(int(seed) ^ 0x5EED)
        arch = r.choice(ORDER)
        mods = {k: r.random() for k in MODS}
    return build(seed, arch, mods), arch
