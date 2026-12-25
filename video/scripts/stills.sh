#!/usr/bin/env bash
# One poster PNG per video (a frame that explains the video on its own).
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p out
npx remotion still src/index.ts Arcade16x9 out/arcade-16x9-poster.png --frame=2060 --log=error
npx remotion still src/index.ts Arcade9x16 out/arcade-9x16-poster.png --frame=2060 --log=error
npx remotion still src/index.ts Promo16x9 out/promo-16x9-poster.png --frame=1010 --log=error
npx remotion still src/index.ts Promo9x16 out/promo-9x16-poster.png --frame=1010 --log=error
ls -1 out/*-poster.png
