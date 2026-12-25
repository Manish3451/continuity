// Pixel-art building blocks for the arcade video. Every sprite here is original, drawn as a grid of letters.
import { loadFont } from "@remotion/google-fonts/PressStart2P";
import React from "react";
import { hash } from "../lib";

export const PIXEL = loadFont("normal", { weights: ["400"] }).fontFamily;

export const P = {
  bg: "#0a0f24",
  bg2: "#121a3a",
  grid: "#16204a",
  cyan: "#4fd1ff",
  blue: "#2a7fd4",
  yellow: "#ffd23f",
  orange: "#ff9f1c",
  red: "#ff5a5f",
  green: "#5cff8a",
  white: "#f2f5ff",
  dim: "#8a94c7",
  purple: "#9b7bff",
  black: "#05070f",
};

// --- sprites: one letter = one pixel; "." = empty ---
export const SPRITES: Record<string, string[]> = {
  // an angry paper: the "enemy" (a problem found in the papers)
  enemy: [
    "XXXXXXXX...",
    "XWWWWWWXX..",
    "XWWWWWWXWX.",
    "XWWWWWWXXXX",
    "XWKKWWWKKWX",
    "XWWKKWKKWWX",
    "XWWWWWWWWWX",
    "XWWKKKKKWWX",
    "XWKWWWWWKWX",
    "XWWWWWWWWWX",
    "XWXWXWXWXWX",
    "X.X.X.X.X.X",
  ],
  // a plain paper (rate con, POD, receipts)
  doc: [
    "XXXXXXXX...",
    "XHHHHHHXX..",
    "XHHHHHHXWX.",
    "XWWWWWWXXXX",
    "XWKKKKKWWWX",
    "XWWWWWWWWWX",
    "XWKKKKWKKWX",
    "XWWWWWWWWWX",
    "XWKKKWKKKWX",
    "XWWWWWWWWWX",
    "XWKKKKKWWWX",
    "XXXXXXXXXXX",
  ],
  coin: [
    "..YYYY..",
    ".YWYYYY.",
    "YWYYYYOY",
    "YYYOOYOY",
    "YYYOOYOY",
    "YYYYYYOY",
    ".YYYYOO.",
    "..OOOO..",
  ],
  check: [
    "......GG",
    ".....GGG",
    "G...GGG.",
    "GG.GGG..",
    "GGGGG...",
    ".GGG....",
  ],
  truck: [
    "WWWWWWWWWWWW......",
    "WWWWWWWWWWWW.CCCC.",
    "WWWWWWWWWWWW.CBBCC",
    "WWWWWWWWWWWW.CBBCC",
    "WWWWWWWWWWWWCCCCCC",
    "WWWWWWWWWWWWCCCCCC",
    "DDDDDDDDDDDDDDDDDD",
    ".KKK..KKK.....KKK.",
    ".KKK..KKK.....KKK.",
  ],
  phone: [
    "KKKKKKK",
    "KCCCCCK",
    "KCWWWCK",
    "KCWWWCK",
    "KCCCCCK",
    "KKKWKKK",
    "KKKKKKK",
  ],
  envelope: [
    "XXXXXXXXXXX",
    "XXWWWWWWWXX",
    "XWXWWWWWXWX",
    "XWWXWWWXWWX",
    "XWWWXXXWWWX",
    "XWWWWWWWWWX",
    "XXXXXXXXXXX",
  ],
};

export function Sprite({ name, px, colors = {}, style }: { name: string; px: number; colors?: Record<string, string>; style?: React.CSSProperties }) {
  const rows = SPRITES[name];
  const base: Record<string, string> = {
    X: P.red, W: P.white, K: P.black, H: P.cyan, Y: P.yellow, O: P.orange, G: P.green, C: P.cyan, B: P.bg2, D: P.dim,
  };
  const pal = { ...base, ...colors };
  const w = rows[0].length, h = rows.length;
  return (
    <svg width={w * px} height={h * px} viewBox={`0 0 ${w} ${h}`} shapeRendering="crispEdges" style={{ display: "block", ...style }}>
      {rows.flatMap((r, y) =>
        r.split("").map((c, x) => (c === "." ? null : <rect key={`${x}-${y}`} x={x} y={y} width={1.02} height={1.02} fill={pal[c] ?? c} />)),
      )}
    </svg>
  );
}

export function PText({ children, size, color = P.white, style }: { children: React.ReactNode; size: number; color?: string; style?: React.CSSProperties }) {
  return (
    <div style={{ fontFamily: PIXEL, fontSize: size, color, lineHeight: 1.55, letterSpacing: 0, ...style }}>{children}</div>
  );
}

// quantise motion to steps so it moves "in frames", like an old game
export const stepped = (v: number, steps = 6) => Math.round(v * steps) / steps;

// pixel-framed "screen": a thick stepped border with a title strip
export function PixelFrame({ w, h, title, color = P.cyan, children }: { w: number; h: number; title?: string; color?: string; children: React.ReactNode }) {
  const b = 8;
  const strip = title ? 44 : 0;
  return (
    <div style={{ position: "relative", width: w + b * 4, height: h + b * 4 + strip }}>
      {/* outer stepped border: two rects offset give the cut pixel corners */}
      <div style={{ position: "absolute", left: b, top: 0, right: b, bottom: 0, background: color }} />
      <div style={{ position: "absolute", left: 0, top: b, right: 0, bottom: b, background: color }} />
      <div style={{ position: "absolute", left: b, top: b, right: b, bottom: b, background: P.black }} />
      {title ? (
        <div style={{ position: "absolute", left: b * 2, top: b * 2, height: strip - 6, right: b * 2, display: "flex", alignItems: "center", gap: 12 }}>
          {[P.red, P.yellow, P.green].map((c) => <div key={c} style={{ width: 14, height: 14, background: c }} />)}
          <PText size={16} color={P.dim} style={{ marginLeft: 8, whiteSpace: "nowrap" }}>{title}</PText>
        </div>
      ) : null}
      <div style={{ position: "absolute", left: b * 2, top: b * 2 + strip, width: w, height: h, overflow: "hidden" }}>{children}</div>
      {/* drop shadow block */}
      <div style={{ position: "absolute", left: b * 2, top: b * 2, width: w + b * 4, height: h + b * 4 + strip - b, background: P.black, zIndex: -1, opacity: 0.6, transform: "translate(8px, 8px)" }} />
    </div>
  );
}

// CRT look on top of everything: scanlines + vignette + a very light flicker
export function CRT({ frame }: { frame: number }) {
  const flicker = 0.02 * hash(frame);
  return (
    <>
      <div style={{ position: "absolute", inset: 0, pointerEvents: "none", background: "repeating-linear-gradient(to bottom, rgba(0,0,0,0.22) 0px, rgba(0,0,0,0.22) 2px, rgba(0,0,0,0) 2px, rgba(0,0,0,0) 5px)" }} />
      <div style={{ position: "absolute", inset: 0, pointerEvents: "none", background: "radial-gradient(ellipse at center, rgba(0,0,0,0) 60%, rgba(0,0,0,0.55) 100%)" }} />
      <div style={{ position: "absolute", inset: 0, pointerEvents: "none", background: `rgba(255,255,255,${flicker})` }} />
    </>
  );
}

// chunky block transition: blocks fill the screen in a fixed random order, then clear
export function PixelWipe({ coverage, width, height }: { coverage: number; width: number; height: number }) {
  if (coverage <= 0) return null;
  const size = 90;
  const cols = Math.ceil(width / size), rows = Math.ceil(height / size);
  const cells: React.ReactNode[] = [];
  for (let y = 0; y < rows; y++) {
    for (let x = 0; x < cols; x++) {
      const i = y * cols + x;
      // bias by position so it sweeps left-to-right with noise
      const order = 0.55 * hash(i) + 0.45 * (x / cols);
      if (order < coverage) {
        cells.push(<rect key={i} x={x} y={y} width={1.02} height={1.02} fill={hash(i + 99) > 0.85 ? P.blue : P.black} />);
      }
    }
  }
  return (
    <svg width={width} height={height} viewBox={`0 0 ${cols} ${rows}`} preserveAspectRatio="none" shapeRendering="crispEdges" style={{ position: "absolute", inset: 0 }}>
      {cells}
    </svg>
  );
}

// scrolling pixel grid background
export function GridBG({ frame, width, height }: { frame: number; width: number; height: number }) {
  const off = (frame * 2) % 60;
  return (
    <div style={{ position: "absolute", inset: 0, background: `linear-gradient(${P.bg}, ${P.bg2})` }}>
      <div
        style={{
          position: "absolute", left: 0, top: -60 + off, width, height: height + 60, opacity: 0.6,
          backgroundImage: `linear-gradient(${P.grid} 2px, transparent 2px), linear-gradient(90deg, ${P.grid} 2px, transparent 2px)`,
          backgroundSize: "60px 60px",
        }}
      />
    </div>
  );
}
