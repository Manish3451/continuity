// Small helpers both videos share.
import tl from "./timeline.json";

export const FPS = tl.fps;
export const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;

// screenshots in public/screens are 1440 x 900 (copied from docs/screens, synthetic data)
export const SHOT_W = 1440;
export const SHOT_H = 900;
export type Rect = { x: number; y: number; w: number; h: number };
export const FULL: Rect = { x: 0, y: 0, w: SHOT_W, h: SHOT_H };

// deterministic 0..1 "random" number for index i (same every render)
export const hash = (i: number) => {
  const s = Math.sin(i * 127.1 + 311.7) * 43758.5453;
  return s - Math.floor(s);
};

export const money = (v: number) => "$" + Math.round(v).toLocaleString("en-US");

// mix two rects (used to pan / zoom inside a screenshot)
export const lerpRect = (a: Rect, b: Rect, p: number): Rect => ({
  x: a.x + (b.x - a.x) * p, y: a.y + (b.y - a.y) * p, w: a.w + (b.w - a.w) * p, h: a.h + (b.h - a.h) * p,
});
