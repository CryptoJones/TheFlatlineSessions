# Backlog

A second view of the [GitHub Issues tab](https://github.com/CryptoJones/TheFlatlineSessions/issues).
Every item here has a matching issue and vice versa.

## Open

- [ ] ([#2](https://github.com/CryptoJones/TheFlatlineSessions/issues/2)) Make the stock `build_*()` scenes honour their `seed`. They all accept one,
      but most draw fixed geometry off `ROWS`/`COLS` and ignore it (measured: mean
      pixel delta 0.00 between seeds). Fixing it would change existing output, so
      it needs to be opt-in to preserve the "same seed, same art" guarantee.
- [ ] ([#3](https://github.com/CryptoJones/TheFlatlineSessions/issues/3)) Make `FPS` / `FRAMES` configurable by environment variable. `scene_gen`
      currently reaches in and reassigns `ascii_anim.FRAMES` to get a 10s loop.
- [ ] ([#4](https://github.com/CryptoJones/TheFlatlineSessions/issues/4)) Run `render_scenes.py --selfcheck` in CI so a scene change that collapses
      two archetypes together fails the build.
- [ ] ([#5](https://github.com/CryptoJones/TheFlatlineSessions/issues/5)) Let `lofi_midi` pick its mood from the same source text that steers
      `scene_gen`, so the score follows the picture on a long movie.

## Done

- [x] Procedural scene generation for long movies (`scene_gen.py`) — PR [#1](https://github.com/CryptoJones/TheFlatlineSessions/pull/1).
- [x] Parallel, resumable batch renderer with distinctness self-check
      (`render_scenes.py`) — PR [#1](https://github.com/CryptoJones/TheFlatlineSessions/pull/1).

---

*Proudly Made in Nebraska. Go Big Red! 🌽 <https://xkcd.com/2347/>*
