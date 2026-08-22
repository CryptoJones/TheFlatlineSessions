#!/usr/bin/env python3
"""Render a long run of procedural scene clips, in parallel, resumably.

One clip per scene. Frames go straight down a pipe into ffmpeg as raw RGB24
rather than through a temp directory of PNGs -- that round-trip is most of the
cost in `ascii_anim`'s own renderer, and it keeps thousands of temp dirs off
the disk on a long run.

Resumable: a clip that already exists and is non-empty is skipped, so an
interrupted run continues instead of starting from the top.

    # 2,331 scenes of 10s each, steered by a source text
    python3 render_scenes.py --scenes 2331 --out clips --text book.txt

    # no text: archetypes come from the seed
    python3 render_scenes.py --scenes 500 --out clips

    # prove the scenes are actually distinct before spending hours on them
    python3 render_scenes.py --scenes 2331 --text book.txt --selfcheck 400
"""
from __future__ import annotations

import argparse
import multiprocessing as mp
import pathlib
import re
import subprocess
import sys

import ascii_anim as A
import scene_gen as G

WORDS: list[str] = []
OUT = pathlib.Path(".")
N_SCENES = 0
CTX = 120


def passage(i):
    """Source words around scene i, or None when running without a text."""
    if not WORDS:
        return None
    seg = len(WORDS) / N_SCENES
    c = int(i * seg)
    return " ".join(WORDS[max(0, c - CTX // 2): c + CTX // 2])


def _init(words, out, n):
    """Set worker globals explicitly.

    Do not rely on inheriting them. Python 3.14 defaults to the `forkserver`
    start method, where workers RE-IMPORT this module and never see globals
    assigned in main(): WORDS came back empty and OUT reset to ".", so scenes
    rendered from no text at all (every one falling back to a single
    archetype) and landed in the wrong directory -- while still reporting
    success. Python 3.9 forks and inherits them, so two machines running the
    same command silently disagreed. initargs is start-method agnostic.
    """
    global WORDS, OUT, N_SCENES
    WORDS, OUT, N_SCENES = words, pathlib.Path(out), n


def one(i):
    out = OUT / f"{i:05d}.mp4"
    if out.exists() and out.stat().st_size > 0:
        return i, "skip"
    tmp = out.with_suffix(".part.mp4")
    p = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo",
         "-pix_fmt", "rgb24", "-s", f"{A.W}x{A.H}", "-framerate", str(A.FPS),
         "-i", "-", "-an", "-c:v", "libx264", "-preset", "veryfast",
         "-crf", "20", "-pix_fmt", "yuv420p", "-threads", "1", str(tmp)],
        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL)
    try:
        st, _ = G.scene(i, passage(i))
        for f in range(G.FRAMES):
            ch, cl = G.render(st, f / G.FRAMES)
            p.stdin.write(A.raster(ch, cl).tobytes())
        p.stdin.close()
        if p.wait() != 0:
            return i, "ffmpeg-fail"
    except Exception as e:                    # one bad scene must not stop a 6h run
        p.kill()
        return i, f"err:{type(e).__name__}"
    tmp.replace(out)
    return i, "ok"


def selfcheck(n_sample):
    """Report how close the two most similar scenes in a sample are.

    Distinctness is the whole promise of this module, so it is measured rather
    than asserted. Frames are compared as small thumbnails: exact pixels do not
    matter, whether a viewer would see the same picture twice does.
    """
    import numpy as np
    idx = np.linspace(0, N_SCENES - 1, min(n_sample, N_SCENES)).astype(int)
    th = []
    for i in idx:
        st, _ = G.scene(int(i), passage(int(i)))
        ch, cl = G.render(st, 0.0)
        th.append(np.asarray(A.raster(ch, cl).resize((64, 36)),
                             dtype=np.float32).ravel())
    th = np.stack(th)
    d = np.abs(th[:, None, :] - th[None, :, :]).mean(-1)
    np.fill_diagonal(d, np.inf)
    dup = int((d < 0.5).sum() // 2)
    print(f"sampled {len(idx)} scenes\n"
          f"  closest pair    {d.min():6.2f}\n"
          f"  median pair     {np.median(d[np.isfinite(d)]):6.2f}\n"
          f"  near-identical  {dup}")
    if dup:
        print("FAIL: some scenes are visually indistinguishable")
    return 1 if dup else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenes", type=int, required=True,
                    help="total scenes in the run")
    ap.add_argument("--out", help="directory for clips (omit with --selfcheck)")
    ap.add_argument("--text", help="optional source text steering the archetypes")
    ap.add_argument("--start", type=int, default=0)
    ap.add_argument("--end", type=int, default=None)
    ap.add_argument("--jobs", type=int, default=mp.cpu_count())
    ap.add_argument("--selfcheck", type=int, metavar="N",
                    help="measure distinctness over N sampled scenes and exit")
    a = ap.parse_args()

    global WORDS, OUT, N_SCENES
    N_SCENES = a.scenes
    if a.text:
        WORDS = re.findall(r"\S+", pathlib.Path(a.text).read_text(
            encoding="utf-8", errors="ignore"))

    if a.selfcheck:
        return selfcheck(a.selfcheck)
    if not a.out:
        ap.error("--out is required unless --selfcheck is given")

    OUT = pathlib.Path(a.out)
    OUT.mkdir(parents=True, exist_ok=True)
    todo = list(range(a.start, a.end if a.end is not None else a.scenes))
    print(f"{len(todo)} clips, {a.jobs} workers, grid {A.COLS}x{A.ROWS}, "
          f"{G.FRAMES}f @ {A.FPS}fps", flush=True)

    done = bad = 0
    with mp.Pool(a.jobs, initializer=_init,
                 initargs=(WORDS, str(OUT), N_SCENES)) as pool:
        for i, status in pool.imap_unordered(one, todo, chunksize=4):
            done += 1
            if status not in ("ok", "skip"):
                bad += 1
                print(f"  scene {i}: {status}", flush=True)
            if done % 100 == 0:
                print(f"  {done}/{len(todo)}  ({bad} bad)", flush=True)
    print(f"DONE {done} clips, {bad} bad", flush=True)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
