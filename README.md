<p align="center"><em>Proudly Made in Nebraska. Go Big Red! 🌽 <a href="https://xkcd.com/2347/">https://xkcd.com/2347/</a></em></p>

# The Flatline Sessions

A tiny, dependency-light toolkit for generating **long lo-fi "study with me" movies**
— animated ANSI/ASCII-art scenes scored by procedurally generated lo-fi hip-hop —
entirely from pure Python. No soundfont, no DAW, no neural net, no stock footage.

It was born as the visual + musical backdrop for a chapter-by-chapter audiobook
(one animated scene and one lo-fi track per chapter), but the engine is generic:
define scenes and moods, and it renders the clips, synthesizes the music, and
assembles the movie.

Two engines and a builder:

| File | What it does | Output |
|---|---|---|
| `ascii_anim.py` | Renders colored CP437/BBS-style ASCII-art **animation** (block glyphs, 16-color VGA-ish neon, rain, CRT bloom + scanlines), one looping scene at a time. | `output/<key>_ascii_loop.mp4` (+ a still `.png`) |
| `lofi_midi.py` | Generates one lo-fi track per scene as **both** a real Standard MIDI File **and** a rendered audio loop — a numpy software synth (Rhodes-ish FM piano, warm pad, sine sub-bass, dusty swung drums) through a lo-fi master chain (tape wow/flutter, vinyl crackle, soft-clip saturation, side-chain pump). | `output/music/<key>.mid` + `output/music/<key>.wav` |
| `build_movie.sh` | Loops each scene's clip to fill a time slice, scores it with that scene's lo-fi loop, and concatenates everything into one long movie. | `output/flatline_sessions_movie.mp4` |
| `scene_gen.py` | Composes **procedurally generated** scenes instead of replaying the fixed set -- a layer stack built from the primitives in `ascii_anim`, every parameter drawn from the seed. Optionally steered by a source text. | scenes, on demand |
| `render_scenes.py` | Renders a long run of `scene_gen` clips in parallel, resumably, piping frames straight into ffmpeg. Also measures scene distinctness. | `<out>/00000.mp4` ... |

Everything is deterministic: each scene/track is seeded from its key, so re-running
produces the same art and the same music.

## Why it's neat

- **The music is synthesized in numpy** — no SoundFont, no sample packs. The `.wav`
  loops are seamless (the tail ring wraps to the head), so they tile to any length
  with no click at the seam. The `.mid` mirrors the same notes, so you can open the
  score in any DAW and re-voice it.
- **The video is literally text** — every frame is drawn glyph-by-glyph with a
  monospaced font, full RGB color, then given a phosphor-on-glass CRT pass. It's
  ANSI/BBS art, in motion.
- **No GPU, no model weights.** It runs on a laptop. The only external tool is
  `ffmpeg`.

## Install

Requires Python 3.9+, `ffmpeg`/`ffprobe` on `PATH`, and a monospaced TrueType font.

```bash
git clone https://github.com/CryptoJones/TheFlatlineSessions
cd TheFlatlineSessions
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

## Quickstart

```bash
# preview ONE animated scene (silent), ~8s loop + a still frame
python3 ascii_anim.py sample ch01
#   -> output/ch01_ascii_loop.mp4  +  output/ch01_ascii_frame.png

# generate the lo-fi track for that scene (writes .mid AND .wav)
python3 lofi_midi.py audio ch01
#   -> output/music/ch01.mid  +  output/music/ch01.wav

# quick A/V preview of one scene (loop video + tiled music)
python3 lofi_midi.py sample ch01
#   -> output/ch01_lofi_sample.mp4

# build the whole long movie (renders anything missing first)
bash build_movie.sh
#   -> output/flatline_sessions_movie.mp4
```

`all` works wherever a key does: `python3 ascii_anim.py sample all`,
`python3 lofi_midi.py audio all`.

## Configuration

All via environment variables — no editing required:

| Var | Default | Meaning |
|---|---|---|
| `FLATLINE_BASE` | the repo dir | Output root; artifacts land in `$FLATLINE_BASE/output/`. |
| `FLATLINE_FONT` | DejaVu Sans Mono Bold | Path to a monospaced TTF (common macOS/Windows fonts are tried as fallbacks). |
| `SLICE_SECONDS` | `600` | Seconds each scene gets in the assembled movie. |
| `PYTHON` | `python3` | Interpreter `build_movie.sh` calls. |

```bash
# 30-min-per-scene movie written to a scratch disk, with a custom font
FLATLINE_BASE=/mnt/scratch FLATLINE_FONT=/path/Menlo.ttc SLICE_SECONDS=1800 bash build_movie.sh
```

## Adding / changing scenes and moods

- **A scene** is a `build_*()` (sets up persistent state, seeded) + a `render_*(scene, t)`
  (draws frame at phase `t` in `[0,1)`) pair, wired into the `SCENES` dict at the bottom
  of `ascii_anim.py`. Drawing helpers (`put`, `blank`, `pool_rect`, `night_sky`,
  `draw_cyber`, …) keep each scene short.
- **A mood** is one row in the `MOODS` table in `lofi_midi.py`: root note, scale,
  BPM, chord-progression template, brightness, drum density, lead probability, swing.
  Brighter chapters open the master low-pass filter and sprinkle more melody.

Keep the keys aligned between the two files (`ch01`, `ch02`, …) and `build_movie.sh`
picks them up automatically from `lofi_midi.KEYS`.

## Long movies: procedural scenes

The 24 built-in scenes suit a scene-per-chapter movie. A six-hour one at ten
seconds a scene needs a couple of *thousand*, so `scene_gen.py` composes them
instead of replaying them:

```bash
# prove the scenes are distinct BEFORE spending hours rendering them
python3 render_scenes.py --scenes 2331 --selfcheck 400

# 2,331 ten-second clips across all your cores, resumable
python3 render_scenes.py --scenes 2331 --out clips --jobs 22

# let a source text choose what each scene depicts
python3 render_scenes.py --scenes 2331 --out clips --text book.txt
```

Then concatenate the clips and mux your audio over the top:

```bash
ls clips/*.mp4 | sort | sed "s|^|file '$PWD/|; s|$|'|" > video.txt
ffmpeg -f concat -safe 0 -i video.txt -c copy video_only.mp4
ffmpeg -i video_only.mp4 -i audio.wav -c:v copy -c:a aac -b:a 256k \
       -movflags +faststart -shortest movie.mp4
```

**Why not just re-seed the built-in scenes?** Because it does not work, and it
fails quietly. Every `build_*()` takes a `seed`, but most of them draw fixed
geometry off `ROWS`/`COLS` and never consult it -- measured across the set, the
majority return a **mean pixel delta of 0.00** between two different seeds. What
varies their look is randomness hashed from screen position and frame number,
which the scene seed never reaches. You get thousands of clips and the same
handful of pictures.

**Distinctness is measured, not claimed.** `--selfcheck N` renders a sample,
compares every pair as thumbnails, and reports the closest one:

```
sampled 400 scenes
  closest pair      0.52
  median pair       7.25
  near-identical       0
```

It exits non-zero if any two scenes are indistinguishable, which is how the
sparse `void` archetype got caught composing 2-4 layers from five options
instead of always the same two.

**Steering from a text** derives *parameters only* -- an archetype and some
weather -- from the imagery in each passage. Nothing from the source is drawn
on screen or copied into the output.

## The story behind it

This is the engine behind a personal project: an animated, lo-fi-scored reading of a
cyberpunk novel, one scene per chapter. That production also explores **local,
consent-respecting voice work** — narration via local zero-shot TTS, with character
voices grown only from **public-domain** audio seeds (never cloned from living,
identifiable people). The Flatline Sessions is the part that's fully original and
freely shareable: the art and the music.

## License

MIT © CryptoJones (Aaron K. Clark) — see [LICENSE](LICENSE).
