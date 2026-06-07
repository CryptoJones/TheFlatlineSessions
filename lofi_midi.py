#!/usr/bin/env python3
"""Lo-fi chill study-music generator for the Neuromancer ASCII movie.

One mood per chapter, derived from that chapter's ASCII scene (see the MOODS table
below and the matching scene in ascii_anim.py). For every chapter this emits BOTH:
  * a real Standard-MIDI-File   -> output/music/<key>.mid   (the "24 midi tracks")
  * a rendered lo-fi audio loop -> output/music/<key>.wav   (numpy software synth)

No external synth/soundfont is needed -- the audio is synthesised in numpy:
a Rhodes-ish FM electric piano + warm pad + sine sub-bass + dusty swung drums,
then run through a lo-fi master chain (tape wow/flutter, vinyl crackle+hiss,
gentle low-pass warmth, soft-clip saturation, kick side-chain pump). The .mid
mirrors the same note data so the score is portable to any DAW/soundfont.

Loops are rendered SEAMLESS (tail ring wrapped to the head) so they can be tiled
to fill a whole chapter with no click at the seam.

usage:
  lofi_midi.py midi [all|<key>]      write .mid file(s)
  lofi_midi.py audio [all|<key>]     write .mid + .wav loop(s)
  lofi_midi.py sample <key>          .mid+.wav, then a short mp4 (ASCII loop+music)
keys: ch01..ch23, coda   (default: all / ch01)
"""
import os
import sys
import struct
import math
import zlib
import subprocess
import numpy as np
from scipy.signal import butter, sosfilt

# Output root. Override with FLATLINE_BASE=/path; defaults to this repo's own dir.
BASE = os.environ.get("FLATLINE_BASE", os.path.dirname(os.path.abspath(__file__)))
MUSIC = f"{BASE}/output/music"
SR = 44100
TPB = 480           # MIDI ticks per beat
BARS = 16           # loop length in 4/4 bars  (~50s at ~75 BPM)
BEATS_PER_BAR = 4

# ---- chapter timeline (start lines in /tmp/neuromancer.txt) -> proportional run ----
# total movie = 9.5h; each chapter's share is proportional to its line count.
STARTS = dict(ch01=18, ch02=897, ch03=1391, ch04=1807, ch05=2370, ch06=2685,
              ch07=2857, ch08=3317, ch09=3823, ch10=4022, ch11=4500, ch12=4987,
              ch13=5194, ch14=5415, ch15=5763, ch16=6196, ch17=6669, ch18=7063,
              ch19=7474, ch20=7691, ch21=8048, ch22=8206, ch23=8466, coda=8772)
END = 8931
KEYS = list(STARTS.keys())
MOVIE_SECONDS = 9.5 * 3600


def chapter_lines():
    ks = KEYS
    out = {}
    for i, k in enumerate(ks):
        nxt = STARTS[ks[i + 1]] if i + 1 < len(ks) else END
        out[k] = nxt - STARTS[k]
    return out


def chapter_durations():
    ln = chapter_lines()
    tot = sum(ln.values())
    return {k: MOVIE_SECONDS * ln[k] / tot for k in KEYS}


# ---- music theory ----
SCALES = {
    "minor":   [0, 2, 3, 5, 7, 8, 10],
    "dorian":  [0, 2, 3, 5, 7, 9, 10],
    "major":   [0, 2, 4, 5, 7, 9, 11],
    "lydian":  [0, 2, 4, 6, 7, 9, 11],
    "harm":    [0, 2, 3, 5, 7, 8, 11],
    "phryg":   [0, 1, 3, 5, 7, 8, 10],
}
QUAL = {
    "maj7":  [0, 4, 7, 11],
    "maj9":  [0, 4, 7, 11, 14],
    "min7":  [0, 3, 7, 10],
    "min9":  [0, 3, 7, 10, 14],
    "min6":  [0, 3, 7, 9],
    "dom7":  [0, 4, 7, 10],
    "dom9":  [0, 4, 7, 10, 14],
    "m7b5":  [0, 3, 6, 10],
    "add9":  [0, 4, 7, 14],
    "sus2":  [0, 2, 7, 14],
    "mmaj7": [0, 3, 7, 11],
}
# progression templates: list of (semitone offset from key root, chord quality)
PROG = {
    "min_a":  [(0, "min9"), (5, "min7"), (8, "maj7"), (7, "dom7")],
    "min_b":  [(0, "min9"), (-2, "maj9"), (5, "min7"), (0, "min9")],
    "min_c":  [(0, "mmaj7"), (0, "min7"), (8, "maj7"), (3, "dom9")],
    "maj_a":  [(0, "maj9"), (9, "min7"), (2, "min7"), (7, "dom9")],
    "maj_b":  [(0, "maj9"), (5, "maj9"), (9, "min7"), (4, "min7")],
    "dor_a":  [(0, "min9"), (5, "dom9"), (0, "min9"), (10, "maj7")],
    "lyd_a":  [(0, "maj9"), (2, "dom9"), (0, "maj9"), (-3, "maj7")],
    "drift":  [(0, "sus2"), (5, "add9"), (3, "maj7"), (7, "sus2")],
    "dark":   [(0, "mmaj7"), (1, "maj7"), (0, "m7b5"), (-1, "dom7")],
}

# per-chapter mood, distilled from the ASCII scene prompt.
# root = pitch class (0=C..11=B); bright lifts melody presence + opens the filter;
# dens = drum density; lead = melody note probability per slot; swing 0..1.
M = lambda root, scale, bpm, prog, bright, dens, lead, swing=0.55: dict(
    root=root, scale=scale, bpm=bpm, prog=prog, bright=bright,
    dens=dens, lead=lead, swing=swing)
MOODS = {
    "ch01": M(9, "minor",  72, "min_a", 0.35, 0.7, 0.30),  # Chiba night, neon rain
    "ch02": M(2, "phryg",  76, "dark",  0.25, 0.8, 0.22),  # fight-dome, blood
    "ch03": M(5, "major",  82, "maj_a", 0.75, 0.6, 0.40),  # summer mall, hazy sun
    "ch04": M(7, "minor",  80, "min_c", 0.30, 0.85, 0.25), # Sense/Net riot
    "ch05": M(3, "dorian", 74, "dor_a", 0.45, 0.6, 0.32),  # BAMA platform, cigar
    "ch06": M(10, "minor", 66, "min_b", 0.20, 0.4, 0.22),  # industrial dawn, cold
    "ch07": M(0, "dorian", 80, "dor_a", 0.50, 0.7, 0.35),  # Grand Bazaar, rain
    "ch08": M(7, "major",  70, "maj_b", 0.70, 0.65, 0.34), # Zion cluster, dub-warm
    "ch09": M(9, "dorian", 76, "dor_a", 0.45, 0.7, 0.33),  # Ninsei arcade, neon
    "ch10": M(4, "lydian", 82, "lyd_a", 0.85, 0.55, 0.42), # sunny canyon, blue sky
    "ch11": M(2, "minor",  63, "min_c", 0.30, 0.35, 0.28), # candlelit lake, ghostly
    "ch12": M(8, "minor",  78, "min_a", 0.40, 0.7, 0.36),  # nightclub strip, wistful
    "ch13": M(0, "major",  80, "maj_b", 0.80, 0.6, 0.40),  # Freeside curve, midday
    "ch14": M(5, "minor",  74, "min_b", 0.30, 0.6, 0.26),  # Straylight corridor
    "ch15": M(7, "harm",   68, "dark",  0.25, 0.45, 0.24), # museum, night-vision
    "ch16": M(10, "minor", 66, "drift", 0.20, 0.35, 0.22), # zero-g yacht tomb
    "ch17": M(2, "phryg",  76, "dark",  0.30, 0.7, 0.26),  # tunnel gash, blue light
    "ch18": M(9, "harm",   74, "min_c", 0.35, 0.7, 0.30),  # 3Jane pool, tense beauty
    "ch19": M(5, "dorian", 74, "dor_a", 0.40, 0.6, 0.28),  # docking gangway
    "ch20": M(3, "minor",  66, "min_b", 0.35, 0.45, 0.30), # bunker beach, melancholy
    "ch21": M(8, "lydian", 70, "drift", 0.50, 0.5, 0.30),  # void breaking apart
    "ch22": M(0, "minor",  72, "min_b", 0.30, 0.5, 0.24),  # empty pool, sterile shaft
    "ch23": M(4, "lydian", 80, "lyd_a", 0.75, 0.75, 0.40), # cyberspace cores, epic
    "coda": M(0, "major",  70, "maj_a", 0.65, 0.55, 0.36), # Hyatt, bittersweet
}


# ---- note-event generation (shared by MIDI + audio) ----
class Note:
    __slots__ = ("ch", "pitch", "vel", "start", "dur")

    def __init__(self, ch, pitch, vel, start, dur):
        self.ch, self.pitch, self.vel = ch, pitch, vel
        self.start, self.dur = start, dur   # beats


CH_KEYS, CH_BASS, CH_PAD, CH_LEAD, CH_DRUM = 0, 1, 2, 3, 9
KICK, SNARE, RIM, HAT, OHAT = 36, 38, 37, 42, 46


def generate(key):
    m = MOODS[key]
    rng = np.random.default_rng(zlib.crc32(key.encode()))
    scale = SCALES[m["scale"]]
    prog = PROG[m["prog"]]
    notes = []
    keys_base = 48 + m["root"]      # ~C3 register for the EP
    bass_base = 36 + m["root"]
    lead_base = 72 + m["root"]
    scale_pcs = scale

    def hum(t):                      # lazy, slightly-behind timing
        return t + float(rng.normal(0, 0.012))

    swing = m["swing"]
    for bar in range(BARS):
        deg, qual = prog[bar % len(prog)]
        croot = keys_base + deg
        ivs = QUAL[qual]
        chord = [croot + iv for iv in ivs]
        b0 = bar * BEATS_PER_BAR
        # EP stabs: beat 1 (anchor) + a swung off-beat; soft velocities
        for hb, vbase, ln in ((0.0, 64, 2.2), (1.5 + swing * 0.15, 52, 1.4),
                              (2.5 + swing * 0.15, 56, 1.3)):
            st = hum(b0 + hb)
            for n in chord:
                notes.append(Note(CH_KEYS, n, int(vbase + rng.integers(-6, 7)),
                                  st, ln + float(rng.normal(0, 0.05))))
        # warm pad: whole-bar sustain, low velocity, root+5th+9th
        for n in (croot - 12, croot - 12 + 7, croot + 14):
            notes.append(Note(CH_PAD, n, 30, b0, BEATS_PER_BAR + 0.5))
        # bass: root on 1, fifth/again on 3 (laid back)
        notes.append(Note(CH_BASS, bass_base + deg, 70, hum(b0 + 0.0), 1.6))
        if rng.random() < 0.7:
            notes.append(Note(CH_BASS, bass_base + deg + 7, 58, hum(b0 + 2.0), 1.3))
        # lead: sparse pentatonic-ish sprinkles from the scale, only some slots
        for slot in range(8):
            if rng.random() < m["lead"] * (0.6 + 0.6 * m["bright"]):
                beat = b0 + slot * 0.5 + (swing * 0.12 if slot % 2 else 0)
                pc = scale_pcs[int(rng.integers(0, len(scale_pcs)))]
                oct_off = 12 * int(rng.integers(0, 2))
                notes.append(Note(CH_LEAD, lead_base + pc + oct_off,
                                  int(40 + rng.integers(0, 22)),
                                  hum(beat), 0.45 + float(rng.random()) * 0.5))
        # drums (channel 10): kick on 1 + lazy, snare/rim on 2 & 4, swung hats
        dens = m["dens"]
        notes.append(Note(CH_DRUM, KICK, 92, b0 + 0.0, 0.4))
        if rng.random() < 0.6 * dens:
            notes.append(Note(CH_DRUM, KICK, 70, b0 + 2.5, 0.4))
        notes.append(Note(CH_DRUM, SNARE if rng.random() < 0.7 else RIM,
                          78, b0 + 1.0, 0.3))
        notes.append(Note(CH_DRUM, SNARE, 80, b0 + 3.0, 0.3))
        for slot in range(8):
            if rng.random() < 0.55 + 0.4 * dens:
                beat = b0 + slot * 0.5 + (swing * 0.14 if slot % 2 else 0)
                hat = OHAT if (slot == 7 and rng.random() < 0.2) else HAT
                notes.append(Note(CH_DRUM, hat, int(34 + rng.integers(0, 18)),
                                  beat, 0.18))
    loop_beats = BARS * BEATS_PER_BAR
    return m["bpm"], notes, loop_beats


# ---- MIDI file writer (pure python, SMF type 1) ----
def _vlq(n):
    n = max(0, int(n))
    out = bytearray([n & 0x7F])
    n >>= 7
    while n:
        out.insert(0, (n & 0x7F) | 0x80)
        n >>= 7
    return bytes(out)


def _track(events):
    # events: list of (abs_tick, midi_bytes); emit a chunk with delta times
    events = sorted(events, key=lambda e: e[0])
    data = bytearray()
    prev = 0
    for tick, mb in events:
        data += _vlq(tick - prev) + mb
        prev = tick
    data += _vlq(0) + b"\xFF\x2F\x00"           # end of track
    return b"MTrk" + struct.pack(">I", len(data)) + bytes(data)


def write_midi(path, bpm, notes):
    PROGS = {CH_KEYS: 4, CH_BASS: 33, CH_PAD: 89, CH_LEAD: 4}  # GM program values
    # tempo track
    us = int(60_000_000 / bpm)
    tempo = bytes([0xFF, 0x51, 0x03]) + struct.pack(">I", us)[1:]
    head_ev = [(0, tempo)]
    for ch, prog in PROGS.items():
        head_ev.append((0, bytes([0xC0 | ch, prog])))
    ev = list(head_ev)
    for n in notes:
        s = max(0, int(round(n.start * TPB)))
        e = max(s + 1, int(round((n.start + n.dur) * TPB)))
        v = max(1, min(127, n.vel))
        ev.append((s, bytes([0x90 | n.ch, n.pitch & 0x7F, v])))
        ev.append((e, bytes([0x80 | n.ch, n.pitch & 0x7F, 0])))
    hdr = b"MThd" + struct.pack(">IHHH", 6, 0, 1, TPB)
    with open(path, "wb") as f:
        f.write(hdr + _track(ev))


# ---- numpy software synth ----
def _adsr(n, a, d, s, r, sr=SR):
    a, d, r = int(a * sr), int(d * sr), int(r * sr)
    a, d, r = max(1, a), max(1, d), max(1, r)
    sus = max(0, n - a - d - r)
    env = np.concatenate([
        np.linspace(0, 1, a, endpoint=False),
        np.linspace(1, s, d, endpoint=False),
        np.full(sus, s),
        np.linspace(s, 0, r),
    ])
    if len(env) < n:
        env = np.concatenate([env, np.zeros(n - len(env))])
    return env[:n]


def _hz(midi):
    return 440.0 * 2 ** ((midi - 69) / 12.0)


def synth_ep(midi, dur, vel):
    n = int((dur + 1.4) * SR)
    t = np.arange(n) / SR
    f = _hz(midi)
    idx = 1.6 * np.exp(-t * 5.0)                  # FM index env -> tine bark
    car = np.sin(2 * np.pi * f * t + idx * np.sin(2 * np.pi * f * t))
    tine = np.sin(2 * np.pi * f * 3 * t) * np.exp(-t * 26) * 0.25
    env = _adsr(n, 0.004, 1.1, 0.28, 0.5)
    return (car + tine) * env * (vel / 127.0) * 0.5


def synth_pad(midi, dur, vel):
    n = int((dur + 1.0) * SR)
    t = np.arange(n) / SR
    f = _hz(midi)
    det = sum(np.sign(np.sin(2 * np.pi * f * (1 + d) * t)) for d in (-0.004, 0, 0.005))
    env = _adsr(n, 0.25, 0.4, 0.8, 0.6)
    return det / 3.0 * env * (vel / 127.0) * 0.18


def synth_bass(midi, dur, vel):
    n = int((dur + 0.3) * SR)
    t = np.arange(n) / SR
    f = _hz(midi)
    wave = np.sin(2 * np.pi * f * t) + 0.18 * np.sin(2 * np.pi * 2 * f * t)
    env = _adsr(n, 0.006, 0.5, 0.5, 0.25)
    return wave * env * (vel / 127.0) * 0.6


def synth_lead(midi, dur, vel):
    n = int((dur + 0.5) * SR)
    t = np.arange(n) / SR
    f = _hz(midi)
    wave = np.sin(2 * np.pi * f * t) + 0.12 * np.sin(2 * np.pi * 2 * f * t)
    env = _adsr(n, 0.01, 0.3, 0.4, 0.4)
    return wave * env * (vel / 127.0) * 0.3


def _kick():
    n = int(0.32 * SR)
    t = np.arange(n) / SR
    f = 120 * np.exp(-t * 30) + 45
    body = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 7)
    click = np.exp(-t * 200) * 0.4
    return (body + click) * 0.9


def _snare():
    n = int(0.22 * SR)
    t = np.arange(n) / SR
    noise = (np.random.default_rng(1).standard_normal(n)) * np.exp(-t * 22)
    tone = np.sin(2 * np.pi * 180 * t) * np.exp(-t * 30) * 0.4
    return (noise * 0.7 + tone) * 0.6


def _rim():
    n = int(0.06 * SR)
    t = np.arange(n) / SR
    return np.sin(2 * np.pi * 1700 * t) * np.exp(-t * 90) * 0.5


def _hat(open_=False):
    dur = 0.18 if open_ else 0.05
    n = int(dur * SR)
    t = np.arange(n) / SR
    noise = np.random.default_rng(2 if open_ else 3).standard_normal(n)
    sos = butter(4, 6000 / (SR / 2), btype="high", output="sos")
    return sosfilt(sos, noise) * np.exp(-t * (12 if open_ else 60)) * 0.4


DRUM_CACHE = None


def _drums():
    global DRUM_CACHE
    if DRUM_CACHE is None:
        DRUM_CACHE = {KICK: _kick(), SNARE: _snare(), RIM: _rim(),
                      HAT: _hat(False), OHAT: _hat(True)}
    return DRUM_CACHE


def _wrap_add(buf, samples, start):
    """Add `samples` into circular buffer `buf` at `start` (wrapping the tail)."""
    L = len(buf)
    start %= L
    n = len(samples)
    if n <= L - start:
        buf[start:start + n] += samples
    else:
        first = L - start
        buf[start:] += samples[:first]
        rem = samples[first:]
        # wrap remainder (may itself exceed L for very long tails)
        i = 0
        while i < len(rem):
            chunk = rem[i:i + L]
            buf[:len(chunk)] += chunk
            i += L


def render_audio(key):
    bpm, notes, loop_beats = generate(key)
    spb = 60.0 / bpm
    loop_n = int(round(loop_beats * spb * SR))
    keys = np.zeros(loop_n); pad = np.zeros(loop_n)
    bass = np.zeros(loop_n); lead = np.zeros(loop_n); drums = np.zeros(loop_n)
    kick_env_src = np.zeros(loop_n)
    drum_s = _drums()
    for nt in notes:
        st = int(round(nt.start * spb * SR))
        if nt.ch == CH_DRUM:
            s = drum_s.get(nt.pitch)
            if s is None:
                continue
            _wrap_add(drums, s * (nt.vel / 100.0), st)
            if nt.pitch == KICK:
                ks = np.zeros(int(0.18 * SR))
                ks[:] = np.exp(-np.arange(len(ks)) / SR * 12)
                _wrap_add(kick_env_src, ks, st)
            continue
        if nt.ch == CH_KEYS:
            _wrap_add(keys, synth_ep(nt.pitch, nt.dur, nt.vel), st)
        elif nt.ch == CH_PAD:
            _wrap_add(pad, synth_pad(nt.pitch, nt.dur, nt.vel), st)
        elif nt.ch == CH_BASS:
            _wrap_add(bass, synth_bass(nt.pitch, nt.dur, nt.vel), st)
        elif nt.ch == CH_LEAD:
            _wrap_add(lead, synth_lead(nt.pitch, nt.dur, nt.vel), st)

    bright = MOODS[key]["bright"]
    # side-chain pump: duck the harmonic bus on each kick
    duck = 1.0 - np.clip(kick_env_src, 0, 1) * 0.45
    harm = (keys + pad * 1.0 + lead) * duck
    mix = harm + bass + drums * 0.9

    # --- lo-fi master chain ---
    # warm low-pass (brighter chapters open the filter a touch)
    cut = 6500 + bright * 4000
    sos_lp = butter(4, min(cut, SR / 2 - 1000) / (SR / 2), btype="low", output="sos")
    mix = sosfilt(sos_lp, mix)
    sos_hp = butter(2, 38 / (SR / 2), btype="high", output="sos")
    mix = sosfilt(sos_hp, mix)
    # tape wow/flutter: slow fractional-delay pitch wobble
    t = np.arange(loop_n) / SR
    lfo = (0.6 * np.sin(2 * np.pi * 0.6 * t) + 0.4 * np.sin(2 * np.pi * 5.5 * t))
    rd = np.clip(np.arange(loop_n) + lfo * 0.0016 * SR, 0, loop_n - 1)
    mix = np.interp(rd, np.arange(loop_n), mix)
    # soft-clip tape saturation
    mix = np.tanh(mix * 1.4) / np.tanh(1.4)
    # vinyl crackle + hiss
    rng = np.random.default_rng(7)
    crackle = np.zeros(loop_n)
    pops = rng.random(loop_n) < 0.0009
    crackle[pops] = (rng.random(pops.sum()) - 0.5) * 0.25
    sos_c = butter(2, 3000 / (SR / 2), btype="low", output="sos")
    crackle = sosfilt(sos_c, crackle)
    hiss = sosfilt(butter(2, 9000 / (SR / 2), btype="low", output="sos"),
                   rng.standard_normal(loop_n)) * 0.004
    mix = mix + crackle + hiss

    # normalise + tiny stereo width (Haas on a copy)
    mix /= (np.max(np.abs(mix)) + 1e-9)
    mix *= 0.89
    delay = int(0.012 * SR)
    right = np.concatenate([mix[-delay:], mix[:-delay]])
    stereo = np.stack([mix * 0.96 + right * 0.04,
                       right * 0.96 + mix * 0.04], axis=1)
    return bpm, stereo.astype(np.float32)


# ---- drivers ----
def _save_wav(path, stereo):
    import soundfile as sf
    sf.write(path, stereo, SR, subtype="PCM_16")


def do_midi(key):
    os.makedirs(MUSIC, exist_ok=True)
    bpm, notes, _ = generate(key)
    p = f"{MUSIC}/{key}.mid"
    write_midi(p, bpm, notes)
    print(f"[{key}] MIDI {bpm}bpm {len(notes)} notes -> {p}", flush=True)


def do_audio(key):
    do_midi(key)
    bpm, stereo = render_audio(key)
    p = f"{MUSIC}/{key}.wav"
    _save_wav(p, stereo)
    print(f"[{key}] WAV {len(stereo)/SR:.1f}s loop -> {p}", flush=True)


def do_sample(key, seconds=75):
    do_audio(key)
    # tile the seamless loop to `seconds`
    import soundfile as sf
    loop, _ = sf.read(f"{MUSIC}/{key}.wav")
    reps = int(math.ceil(seconds * SR / len(loop)))
    bed = np.tile(loop, (reps, 1))[:seconds * SR]
    sp = f"{MUSIC}/{key}_sample_bed.wav"
    sf.write(sp, bed, SR, subtype="PCM_16")
    loopmp4 = f"{BASE}/output/{key}_ascii_loop.mp4"
    out = f"{BASE}/output/{key}_lofi_sample.mp4"
    subprocess.run(["ffmpeg", "-y", "-stream_loop", "-1", "-i", loopmp4,
                    "-i", sp, "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-crf", "22", "-c:a", "aac", "-b:a", "160k",
                    "-shortest", out, "-loglevel", "error"], check=True)
    print(f"[{key}] SAMPLE {seconds}s -> {out}", flush=True)


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "audio"
    tgt = sys.argv[2] if len(sys.argv) > 2 else ("all" if cmd != "sample" else "ch01")
    fn = {"midi": do_midi, "audio": do_audio, "sample": do_sample}[cmd]
    if tgt == "all":
        for k in KEYS:
            fn(k)
    else:
        fn(tgt)


if __name__ == "__main__":
    main()
