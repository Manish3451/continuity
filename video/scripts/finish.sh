#!/usr/bin/env bash
# Render one video, then set the sound to a QUIET level (-24 LUFS, peaks under -3 dB),
# so it sits under the on-screen text and works muted on LinkedIn.
#   ./scripts/finish.sh Arcade16x9 arcade-16x9      →  out/arcade-16x9.mp4
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p out
npx remotion render src/index.ts "$1" "out/$2.raw.mp4" --log=error
ffmpeg -v error -y -i "out/$2.raw.mp4" -c:v copy -af loudnorm=I=-24:TP=-3:LRA=11 -ar 48000 -c:a aac -b:a 128k -movflags +faststart "out/$2.mp4"
rm "out/$2.raw.mp4"
echo "out/$2.mp4"
