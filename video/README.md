# Continuity videos

Two marketing videos, made with [Remotion](https://www.remotion.dev) (React for video). Same setup and versions as Earshot's video folder (remotion 4.0.550, react 19.3.1).

| video | length | shapes | look |
|---|---|---|---|
| **Arcade** feature tour | 76 s | 16:9 and 9:16 | original 8-bit game: pixel font, CRT scanlines, HUD with SCORE = $ ready to bill, five LEVELS |
| **Promo** | 38 s | 16:9 and 9:16 | Continuity's own colours and fonts (`frontend/src/tokens.css`) |

All screens and amounts are from the **synthetic** demo loads (LD-1042 to LD-1046) and the synthetic test set in `EVAL.md`. Both videos say so on screen.

## Preview

```bash
cd video
npm install
npm run music     # makes public/arcade.wav and public/promo.wav (needed once, not committed)
npm run studio    # opens Remotion Studio in the browser: scrub, edit, see changes live
```

## Render

```bash
npm run arcade    # out/arcade-16x9.mp4, out/arcade-9x16.mp4
npm run promo     # out/promo-16x9.mp4,  out/promo-9x16.mp4
npm run stills    # one poster PNG per video
npm run all       # music + all of the above
```

`scripts/finish.sh` renders one composition, then sets the sound to a quiet -24 LUFS with ffmpeg, so the music sits under the text. Both videos are built to work muted: the text carries the message.

## Where things are

```
src/timeline.json      scene start times (seconds) for both videos; the music script reads it too
src/arcade/Arcade.tsx  the arcade film: title, levels 1-5, STAGE CLEAR, end card
src/arcade/pixel.tsx   pixel font, colours, sprites (drawn as letter grids), CRT, pixel wipe
src/promo/Promo.tsx    the promo: pain, 3 screens, proof, offer, call to action
src/Shot.tsx           shows (part of) a 1440x900 screenshot inside a box
public/screens/        copies of docs/screens/*.png, plus the upload mockup (design/mockups/shots)
scripts/make_music.mjs both music beds, synthesised in code (square/triangle/sine waves, noise)
```

Change a scene's timing in `src/timeline.json`, then run `npm run music` so the jingles still land on the cuts.

## Rights

Everything is original: the sprites, the chiptune and the synth bed are made in this folder. No game characters, logos, music or paid voices. Fonts are Google Fonts (Press Start 2P, Funnel Display, Funnel Sans; SIL Open Font License).
