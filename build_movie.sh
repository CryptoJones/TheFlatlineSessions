#!/usr/bin/env bash
set -euo pipefail
# Assemble a long lo-fi ASCII-art "study with me" movie: for every scene key, loop its
# animated ASCII clip (output/<key>_ascii_loop.mp4) to fill a slice, score it with that
# scene's lo-fi loop (output/music/<key>.wav, also looped to match), then concat them all.
#
# Video is stream-COPIED (the loop is already h264) -> fast; only the looped music is
# (re)encoded to AAC. Final concat is stream-copy.
#
# Slice length: by default every scene gets EQUAL time (SLICE_SECONDS). The original
# Neuromancer build instead weighted each chapter by its source-text length; that logic
# lives in lofi_midi.chapter_durations() and you can swap it in if you have a manifest.
#
# Requirements: ffmpeg, ffprobe, python3 with this repo's deps (see requirements.txt).
# Override the output root with FLATLINE_BASE=/path (defaults to this repo dir).
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BASE="${FLATLINE_BASE:-$HERE}"
OUT="$BASE/output"
MUSIC="$OUT/music"
WORK="$OUT/movie_parts"
PY="${PYTHON:-python3}"
FINAL="$OUT/flatline_sessions_movie.mp4"
SLICE_SECONDS="${SLICE_SECONDS:-600}"   # 10 min per scene by default
mkdir -p "$WORK" "$MUSIC"

# scene keys come from lofi_midi.KEYS (ch01..ch23, coda by default)
mapfile -t KEYS < <("$PY" - <<'PY'
import lofi_midi as L
print("\n".join(L.KEYS))
PY
)

echo "=== 1) render lo-fi tracks (idempotent) ==="
"$PY" lofi_midi.py audio all

echo "=== 2) render ASCII loops if missing ==="
for k in "${KEYS[@]}"; do
  [ -f "$OUT/${k}_ascii_loop.mp4" ] || "$PY" ascii_anim.py sample "$k"
done

echo "=== 3) build one part per scene ==="
: > "$WORK/concat.txt"
total=0
for k in "${KEYS[@]}"; do
  vid="$OUT/${k}_ascii_loop.mp4"
  wav="$MUSIC/${k}.wav"
  part="$WORK/${k}_part.mp4"
  [ -f "$vid" ] || { echo "missing $vid"; exit 1; }
  [ -f "$wav" ] || { echo "missing $wav"; exit 1; }
  ffmpeg -nostdin -y -stream_loop -1 -i "$vid" -stream_loop -1 -i "$wav" \
    -map 0:v:0 -map 1:a:0 -c:v copy -c:a aac -b:a 160k -t "$SLICE_SECONDS" \
    -movflags +faststart "$part" -loglevel error
  echo "file '$part'" >> "$WORK/concat.txt"
  printf 'built %-6s %ss\n' "$k" "$SLICE_SECONDS"
  total=$((total + SLICE_SECONDS))
done
printf 'total programmed: %ss (%.2f h)\n' "$total" "$(echo "$total/3600" | bc -l)"

echo "=== 4) concat -> $FINAL ==="
ffmpeg -y -f concat -safe 0 -i "$WORK/concat.txt" -c copy \
  -movflags +faststart "$FINAL" -loglevel error
dur=$(ffprobe -v error -show_entries format=duration -of default=nw=1:nk=1 "$FINAL")
printf 'FINAL: %.1fs (%.2f h)\n' "$dur" "$(echo "$dur/3600" | bc -l)"
ls -la "$FINAL"
