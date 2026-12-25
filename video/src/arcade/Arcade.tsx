// "Arcade" feature tour: one sample load (LD-1042, synthetic) played as a 5-level game.
//   0-5 s title · L1 upload · L2 read anything · L3 find the money (6 problems = enemies) · L4 chase it ·
//   L5 audit packet · STAGE CLEAR · end card with the call link.
// Scene times live in src/timeline.json (the music script reads the same file, so jingles land on the cuts).
import React from "react";
import { AbsoluteFill, Html5Audio, interpolate, Sequence, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { clamp, FPS, FULL, lerpRect, money, Rect } from "../lib";
import { Shot } from "../Shot";
import tl from "../timeline.json";
import { CRT, GridBG, P, PixelFrame, PixelWipe, PText, Sprite, stepped } from "./pixel";

const A = tl.arcade;
const s = (sec: number) => Math.round(sec * FPS);
export const ARCADE_FRAMES = s(A.total);
const CARD = 2; // seconds each "LEVEL n" card stays up

// level 3 timing (seconds after the level's card ends). make_music.mjs uses the same numbers for the coin blips.
const ENEMY_START = 2;
const ENEMY_STEP = 1.7;
const HIT = 0.7;
const TALLY = 12.5;

// ---------- the money, all from the synthetic demo loads ----------
// held: 5 demo loads hold $9,145, $4,875 is ready (docs/screens/01-loads.png). LD-1042 holds $3,370.
const ENEMIES: { name: [string, string]; load: string; held: number; note: string[]; color: string }[] = [
  { name: ["POD", "MISSING"], load: "LD-1043", held: 2350, note: ["$2,350 HELD"], color: P.red },
  { name: ["POD", "UNSIGNED"], load: "LD-1046", held: 3100, note: ["$3,100 HELD"], color: P.orange },
  { name: ["DAMAGE", "ON POD"], load: "LD-1042", held: 3370, note: ["$3,370 HELD", "2 CARTONS"], color: P.purple },
  { name: ["DETENTION", "OVERCLAIMED"], load: "LD-1042", held: 0, note: ["$350 CLAIMED", "$300 ALLOWED"], color: P.red },
  { name: ["LUMPER", "OVER CAP"], load: "LD-1045", held: 325, note: ["$325 HELD", "$2,350 READY"], color: P.orange },
  { name: ["LINEHAUL", "MISMATCH"], load: "TEST LOAD 7", held: 0, note: ["RATE CON $2,100", "TMS $2,000"], color: P.purple },
];
const HELD_ALL = 9145;
const READY_ALL = 4875;
const LD1042 = 3370;

function hud(frame: number) {
  const t = frame / FPS;
  const l3play = A.l3 + CARD;
  let held = 0;
  ENEMIES.forEach((e, i) => {
    if (t >= l3play + ENEMY_START + i * ENEMY_STEP + HIT) held += e.held;
  });
  let score = interpolate(t, [l3play + TALLY, l3play + TALLY + 1], [0, READY_ALL], clamp);
  const clearUp = interpolate(t, [A.clear + 1.2, A.clear + 2.6], [0, LD1042], clamp);
  score += clearUp;
  held -= clearUp;
  const level = t < A.l1 ? 0 : t < A.l2 ? 1 : t < A.l3 ? 2 : t < A.l4 ? 3 : t < A.l5 ? 4 : 5;
  return { held: Math.round(held / 5) * 5, score: Math.round(score / 5) * 5, level };
}

// ---------- layout per shape ----------
function useLayout() {
  const { width, height } = useVideoConfig();
  const v = height > width;
  return v
    ? { v, width, height, hudH: 170, frame: { x: 18, y: 330, w: 1012, h: 640 }, panel: { x: 60, y: 1060, w: 960 }, title: { y: 196 }, text: 34, head: 40 }
    : { v, width, height, hudH: 112, frame: { x: 56, y: 150, w: 1088, h: 680 }, panel: { x: 1236, y: 168, w: 640 }, title: { y: 0 }, text: 24, head: 34 };
}

// ---------- HUD ----------
function HUD({ frame }: { frame: number }) {
  const L = useLayout();
  const { held, score, level } = hud(frame);
  const blink = Math.floor(frame / 8) % 2 === 0;
  const box: React.CSSProperties = { position: "absolute", left: 0, top: 0, width: L.width, height: L.hudH, background: P.black, borderBottom: `6px solid ${P.blue}` };
  const label = L.v ? 18 : 16;
  const val = L.v ? 40 : 34;
  return (
    <div style={box}>
      <div style={{ position: "absolute", left: L.v ? 36 : 56, top: L.v ? 28 : 20 }}>
        <PText size={label} color={P.dim}>SCORE: $ READY TO BILL</PText>
        <PText size={val} color={P.yellow} style={{ marginTop: 8 }}>{money(score)}</PText>
      </div>
      {L.v ? (
        <div style={{ position: "absolute", right: 36, top: 28, textAlign: "right" }}>
          <PText size={label} color={P.dim}>LEVEL {level || "-"}/5</PText>
          <PText size={val} color={P.red} style={{ marginTop: 8 }}>{held > 0 ? `${money(held)}` : "$0"}</PText>
          <PText size={14} color={P.dim} style={{ marginTop: 6 }}>HELD</PText>
        </div>
      ) : (
        <>
          <div style={{ position: "absolute", left: 0, right: 0, top: 30, textAlign: "center" }}>
            <PText size={30} color={P.white}>LEVEL {level || "-"}<span style={{ color: P.dim }}>/5</span></PText>
            <PText size={14} color={blink ? P.cyan : P.dim} style={{ marginTop: 10 }}>LOAD LD-1042</PText>
          </div>
          <div style={{ position: "absolute", right: 56, top: 20, textAlign: "right" }}>
            <PText size={label} color={P.dim}>HELD, NOT BILLED</PText>
            <PText size={val} color={P.red} style={{ marginTop: 8 }}>{money(held)}</PText>
          </div>
        </>
      )}
    </div>
  );
}

function SyntheticLabel() {
  const L = useLayout();
  const style: React.CSSProperties = L.v
    ? { position: "absolute", left: 0, right: 0, bottom: 70, display: "flex", justifyContent: "center" }
    : { position: "absolute", left: 56, bottom: 28 };
  return (
    <div style={style}>
      <div style={{ background: "rgba(5,7,15,0.85)", border: `3px solid ${P.dim}`, padding: L.v ? "12px 18px" : "10px 14px" }}>
        <PText size={L.v ? 20 : 16} color={P.white}>SAMPLE DATA, SYNTHETIC</PText>
      </div>
    </div>
  );
}

// ---------- pop-in helper (stepped, like an old game) ----------
function usePop(atSec: number) {
  const f = useCurrentFrame();
  const p = interpolate(f, [s(atSec), s(atSec) + 6], [0, 1], clamp);
  return { p, shown: p > 0, style: { opacity: p > 0 ? 1 : 0, transform: `translateX(${stepped(1 - p, 3) * 60}px)` } as React.CSSProperties };
}

type Item = { at: number; until?: number; icon?: "doc" | "check" | "coin" | "envelope" | "phone" | "say" | "none"; text: string; color?: string; tilt?: number; blur?: number; small?: boolean };

function ItemRow({ it, size }: { it: Item; size: number }) {
  const f = useCurrentFrame();
  const { style } = usePop(it.at);
  if (it.until !== undefined && f >= s(it.until)) return null;
  const px = Math.round(size / 6);
  const icon =
    it.icon === "doc" ? <Sprite name="doc" px={px} colors={{ X: P.dim }} style={{ transform: `rotate(${it.tilt ?? 0}deg)`, filter: it.blur ? `blur(${it.blur}px)` : undefined }} />
    : it.icon === "check" ? <Sprite name="check" px={px + 1} style={{ marginTop: 6 }} />
    : it.icon === "coin" ? <Sprite name="coin" px={px} />
    : it.icon === "envelope" ? <Sprite name="envelope" px={px} colors={{ X: P.cyan }} />
    : it.icon === "phone" ? <Sprite name="phone" px={px + 1} />
    : it.icon === "say" ? <div style={{ width: px * 8, height: px * 2, marginTop: size * 0.4, background: P.dim }} />
    : <div style={{ width: px * 8 }} />;
  return (
    <div style={{ display: "flex", alignItems: "flex-start", gap: size * 0.8, marginBottom: size * 0.75, ...style }}>
      <div style={{ width: px * 11, flexShrink: 0, display: "flex", justifyContent: "center" }}>{icon}</div>
      <PText size={it.small ? size * 0.75 : size} color={it.color ?? P.white}>{it.text}</PText>
    </div>
  );
}

// ---------- the level card ("LEVEL 3 / FIND THE MONEY") ----------
function LevelCard({ n, name, hint }: { n: number; name: string; hint: string }) {
  const L = useLayout();
  const f = useCurrentFrame();
  const blink = Math.floor(f / 6) % 2 === 0;
  return (
    <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", textAlign: "center", padding: 60 }}>
      <PText size={L.v ? 34 : 30} color={blink ? P.cyan : P.blue}>GET READY</PText>
      <PText size={L.v ? 96 : 120} color={P.yellow} style={{ marginTop: 30, textShadow: `8px 8px 0 ${P.orange}` }}>LEVEL {n}</PText>
      <PText size={L.v ? 46 : 52} color={P.white} style={{ marginTop: 40 }}>{name}</PText>
      <PText size={L.v ? 26 : 24} color={P.dim} style={{ marginTop: 30, maxWidth: L.v ? 900 : 1400 }}>{hint}</PText>
    </AbsoluteFill>
  );
}

// ---------- one level: card, then a screenshot in a pixel frame + items ----------
type ShotStep = { from: number; src: string; title: string; hFocus?: Rect; vFocus: Rect };

function LevelPlay({ n, name, shots, items, children }: { n: number; name: string; shots: ShotStep[]; items: Item[]; children?: React.ReactNode }) {
  const L = useLayout();
  const f = useCurrentFrame();
  const t = f / FPS;
  const cur = [...shots].reverse().find((x) => t >= x.from) ?? shots[0];
  const next = shots.find((x) => x.from > cur.from);
  const span = (next ? next.from : 9) - cur.from;
  const p = interpolate(t - cur.from, [0, span], [0, 1], clamp);
  const focus = L.v ? lerpRect(cur.vFocus, { ...cur.vFocus, x: cur.vFocus.x + 20, w: cur.vFocus.w * 0.94, h: cur.vFocus.h * 0.94 }, p) : lerpRect(FULL, cur.hFocus ?? FULL, p * 0.3);
  // a short static "channel change" when the screen switches
  const flash = interpolate(t - cur.from, [0, 0.2], [1, 0], clamp) * (cur.from > 0 ? 1 : 0);
  return (
    <AbsoluteFill>
      {L.v ? (
        <div style={{ position: "absolute", left: 60, right: 60, top: L.title.y }}>
          <PText size={22} color={P.yellow}>LEVEL {n}</PText>
          <PText size={L.head} color={P.white} style={{ marginTop: 12 }}>{name}</PText>
        </div>
      ) : null}
      <div style={{ position: "absolute", left: L.frame.x, top: L.frame.y }}>
        <PixelFrame w={L.frame.w} h={L.frame.h} title={cur.title}>
          <Shot src={cur.src} w={L.frame.w} h={L.frame.h} focus={focus} />
          <div style={{ position: "absolute", inset: 0, background: P.white, opacity: flash * 0.8 }} />
        </PixelFrame>
      </div>
      <div style={{ position: "absolute", left: L.panel.x, top: L.panel.y, width: L.panel.w }}>
        {!L.v ? (
          <div style={{ marginBottom: 44 }}>
            <PText size={22} color={P.yellow}>LEVEL {n}</PText>
            <PText size={L.head} color={P.white} style={{ marginTop: 14 }}>{name}</PText>
          </div>
        ) : null}
        {items.map((it, i) => <ItemRow key={i} it={it} size={L.text} />)}
        {children}
      </div>
    </AbsoluteFill>
  );
}

function Level(props: { n: number; name: string; hint: string; shots: ShotStep[]; items: Item[]; children?: React.ReactNode }) {
  return (
    <>
      <Sequence durationInFrames={s(CARD)}><LevelCard n={props.n} name={props.name} hint={props.hint} /></Sequence>
      <Sequence from={s(CARD)}><LevelPlay {...props} /></Sequence>
    </>
  );
}

// ---------- RESOLVED stamp for level 4 ----------
function Stamp({ at, text, color }: { at: number; text: string; color: string }) {
  const L = useLayout();
  const f = useCurrentFrame();
  const p = interpolate(f, [s(at), s(at) + 5], [0, 1], clamp);
  if (p <= 0) return null;
  const sc = stepped(1.8 - 0.8 * p, 4);
  return (
    <div style={{ display: "inline-block", marginTop: 10, border: `6px solid ${color}`, padding: "14px 22px", transform: `scale(${sc}) rotate(-4deg)`, transformOrigin: "left center" }}>
      <PText size={L.v ? 44 : 38} color={color}>{text}</PText>
    </div>
  );
}

// ---------- level 3: the enemies ----------
function EnemyTile({ i, w, h }: { i: number; w: number; h: number }) {
  const L = useLayout();
  const f = useCurrentFrame();
  const e = ENEMIES[i];
  const t0 = ENEMY_START + i * ENEMY_STEP;
  const t = f / FPS - t0;
  if (t < 0) {
    return <div style={{ width: w, height: h, border: `4px dashed ${P.grid}` }} />;
  }
  const hit = t >= HIT;
  const flashing = t >= HIT - 0.15 && t < HIT + 0.15;
  const bob = hit ? 0 : stepped(Math.sin(t * 10), 2) * 8;
  const shake = flashing ? (Math.floor(f / 2) % 2 ? 6 : -6) : 0;
  const pop = stepped(interpolate(t, [0, 0.2], [0.4, 1], clamp), 3);
  const nameSize = L.v ? 26 : 20;
  const small = L.v ? 20 : 15;
  return (
    <div
      style={{
        width: w, height: h, boxSizing: "border-box", padding: L.v ? 18 : 16, position: "relative",
        background: hit ? "#0d1f1a" : P.black, border: `5px solid ${hit ? P.green : e.color}`, transform: `scale(${pop}) translateX(${shake}px)`,
        display: "flex", flexDirection: "column", gap: L.v ? 10 : 8,
      }}
    >
      <div style={{ display: "flex", alignItems: "center", gap: 16 }}>
        <div style={{ transform: `translateY(${bob}px)`, opacity: flashing ? 0.3 : 1 }}>
          {hit ? <Sprite name="check" px={L.v ? 7 : 6} /> : <Sprite name="enemy" px={L.v ? 6 : 5} colors={{ X: e.color }} />}
        </div>
        <PText size={small} color={hit ? P.green : e.color}>{hit ? "CAUGHT!" : "PROBLEM!"}</PText>
      </div>
      <PText size={nameSize} color={P.white} style={{ lineHeight: 1.35 }}>{e.name[0]}<br />{e.name[1]}</PText>
      <PText size={small} color={P.cyan}>{e.load}</PText>
      <div style={{ opacity: hit ? 1 : 0 }}>
        {e.note.map((line, k) => (
          <PText key={k} size={small} color={line.includes("READY") || line.includes("ALLOWED") ? P.green : line.includes("HELD") ? P.red : P.yellow}>{line}</PText>
        ))}
      </div>
      {flashing ? <div style={{ position: "absolute", inset: 0, background: P.white, opacity: 0.7 }} /> : null}
    </div>
  );
}

function Tally() {
  const L = useLayout();
  const f = useCurrentFrame();
  const p = interpolate(f, [s(TALLY), s(TALLY) + 6], [0, 1], clamp);
  if (p <= 0) return null;
  const big = L.v ? 40 : 36;
  return (
    <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", background: `rgba(5,7,15,${0.6 * p})` }}>
      <div style={{ background: P.black, border: `8px solid ${P.yellow}`, padding: L.v ? "44px 50px" : "40px 60px", transform: `scale(${stepped(p, 3)})`, textAlign: "center", boxShadow: `14px 14px 0 ${P.orange}` }}>
        <PText size={L.v ? 26 : 24} color={P.dim}>5 SAMPLE LOADS CHECKED</PText>
        <PText size={big} color={P.red} style={{ marginTop: 28 }}>HELD {money(HELD_ALL)}</PText>
        <PText size={big} color={P.green} style={{ marginTop: 16 }}>READY {money(READY_ALL)}</PText>
        <PText size={L.v ? 24 : 22} color={P.white} style={{ marginTop: 28 }}>NOTHING WRONG GETS BILLED</PText>
      </div>
    </AbsoluteFill>
  );
}

function Level3() {
  const L = useLayout();
  const f = useCurrentFrame();
  const scanning = f < s(ENEMY_START);
  const frame = L.v ? { x: 18, y: 330, w: 1012, h: 440 } : { x: 56, y: 150, w: 720, h: 450 };
  const grid = L.v ? { x: 44, y: 868, cols: 2, w: 480, h: 280, gap: 22 } : { x: 856, y: 150, cols: 3, w: 330, h: 330, gap: 20 };
  const focus: Rect = L.v ? { x: 130, y: 300, w: 1180, h: 513 } : FULL;
  const beam = (f % 40) / 40;
  return (
    <AbsoluteFill>
      {L.v ? (
        <div style={{ position: "absolute", left: 60, right: 60, top: L.title.y }}>
          <PText size={22} color={P.yellow}>LEVEL 3</PText>
          <PText size={L.head} color={P.white} style={{ marginTop: 12 }}>FIND THE MONEY</PText>
        </div>
      ) : null}
      <div style={{ position: "absolute", left: frame.x, top: frame.y }}>
        <PixelFrame w={frame.w} h={frame.h} title="LOADS: 5 SAMPLES">
          <Shot src="screens/01-loads.png" w={frame.w} h={frame.h} focus={focus} />
          {scanning ? <div style={{ position: "absolute", left: 0, right: 0, top: beam * frame.h, height: 14, background: P.cyan, opacity: 0.7 }} /> : null}
        </PixelFrame>
      </div>
      {!L.v ? (
        <div style={{ position: "absolute", left: 60, top: 700, width: 740 }}>
          <PText size={22} color={P.yellow}>LEVEL 3</PText>
          <PText size={L.head} color={P.white} style={{ marginTop: 14 }}>FIND THE MONEY</PText>
          <PText size={20} color={P.dim} style={{ marginTop: 24 }}>8 FIXED MONEY RULES.</PText>
          <PText size={20} color={P.dim} style={{ marginTop: 6 }}>AI READS. CODE DECIDES.</PText>
        </div>
      ) : null}
      {scanning ? (
        <div style={{ position: "absolute", left: grid.x, top: grid.y + 40 }}>
          <PText size={L.v ? 30 : 28} color={P.cyan}>SCANNING 5 LOADS...</PText>
          {L.v ? <PText size={22} color={P.dim} style={{ marginTop: 24 }}>AI READS. CODE DECIDES.</PText> : null}
        </div>
      ) : null}
      <div style={{ position: "absolute", left: grid.x, top: grid.y, display: "grid", gridTemplateColumns: `repeat(${grid.cols}, ${grid.w}px)`, gap: grid.gap }}>
        {!scanning ? ENEMIES.map((_, i) => <EnemyTile key={i} i={i} w={grid.w} h={grid.h} />) : null}
      </div>
      <Tally />
    </AbsoluteFill>
  );
}

// ---------- title, stage clear, end ----------
function Title() {
  const L = useLayout();
  const f = useCurrentFrame();
  const blink = Math.floor(f / 12) % 2 === 0;
  const truckX = interpolate(f, [0, s(5)], [-500, L.width + 100]);
  const drop = stepped(interpolate(f, [0, 14], [0, 1], clamp), 4);
  return (
    <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", textAlign: "center" }}>
      <div style={{ transform: `translateY(${(1 - drop) * -300}px)` }}>
        <PText size={L.v ? 84 : 128} color={P.cyan} style={{ textShadow: `8px 8px 0 ${P.blue}, 16px 16px 0 ${P.black}` }}>CONTINUITY</PText>
      </div>
      <PText size={L.v ? 34 : 38} color={P.yellow} style={{ marginTop: 50 }}>THE BILLING QUEST</PText>
      <PText size={L.v ? 26 : 26} color={P.white} style={{ marginTop: 40, lineHeight: 1.9, maxWidth: L.v ? 900 : 1500 }}>
        ONE LOAD. FIVE LEVELS.{L.v ? <br /> : " "}GET IT BILLED.
      </PText>
      <PText size={L.v ? 32 : 32} color={blink ? P.yellow : "transparent"} style={{ marginTop: 70 }}>PRESS START</PText>
      <div style={{ position: "absolute", left: truckX, bottom: L.v ? 240 : 120 }}>
        <Sprite name="truck" px={L.v ? 14 : 12} />
      </div>
      <div style={{ position: "absolute", left: 0, right: 0, bottom: L.v ? 220 : 100, height: 8, background: P.blue }} />
    </AbsoluteFill>
  );
}

function StageClear() {
  const L = useLayout();
  const f = useCurrentFrame();
  const col = [P.yellow, P.cyan, P.green, P.white][Math.floor(f / 5) % 4];
  const plus = interpolate(f, [s(1.2), s(1.3)], [0, 1], clamp);
  const coins = Array.from({ length: 18 }, (_, i) => {
    const x = ((i * 97) % 100) / 100 * L.width;
    const y = ((f * (6 + (i % 5)) + i * 137) % (L.height + 200)) - 100;
    return <div key={i} style={{ position: "absolute", left: x, top: y }}><Sprite name="coin" px={L.v ? 7 : 6} /></div>;
  });
  return (
    <AbsoluteFill>
      {f > s(1.2) ? coins : null}
      <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", textAlign: "center", padding: 40 }}>
        <PText size={L.v ? 100 : 130} color={col} style={{ textShadow: `10px 10px 0 ${P.black}`, lineHeight: 1.3 }}>STAGE{L.v ? <br /> : " "}CLEAR!</PText>
        <PText size={L.v ? 34 : 36} color={P.white} style={{ marginTop: 50 }}>LD-1042 READY TO BILL</PText>
        <PText size={L.v ? 80 : 88} color={P.yellow} style={{ marginTop: 40, opacity: plus, textShadow: `8px 8px 0 ${P.orange}` }}>+{money(LD1042)}</PText>
        <div style={{ marginTop: 50, display: "flex", flexDirection: L.v ? "column" : "row", gap: L.v ? 22 : 60, alignItems: "center" }}>
          {["PROBLEMS 2/2 CLOSED", "AUDIT PACKET BUILT"].map((x) => (
            <div key={x} style={{ display: "flex", alignItems: "center", gap: 18 }}>
              <Sprite name="check" px={5} />
              <PText size={L.v ? 26 : 24} color={P.green}>{x}</PText>
            </div>
          ))}
        </div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
}

function EndCard() {
  const L = useLayout();
  const f = useCurrentFrame();
  const blink = Math.floor(f / 12) % 2 === 0;
  return (
    <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", textAlign: "center", padding: 50 }}>
      <PText size={L.v ? 80 : 100} color={P.cyan} style={{ textShadow: `8px 8px 0 ${P.blue}` }}>CONTINUITY</PText>
      <PText size={L.v ? 28 : 30} color={P.white} style={{ marginTop: 40, lineHeight: 1.8 }}>
        POD-TO-INVOICE DESK<br />FOR SMALL FREIGHT BROKERS
      </PText>
      <PText size={L.v ? 24 : 24} color={P.dim} style={{ marginTop: 40, lineHeight: 1.8 }}>
        14-DAY SHADOW PILOT{L.v ? <br /> : " "}ON YOUR REAL PAPERS
      </PText>
      <PText size={L.v ? 34 : 36} color={P.yellow} style={{ marginTop: 60 }}>BOOK A 15-MIN CALL</PText>
      <PText size={L.v ? 30 : 34} color={P.green} style={{ marginTop: 24, textTransform: "none" }}>cal.com/manish-mandal-ofbw27</PText>
      <PText size={L.v ? 26 : 26} color={blink ? P.white : P.dim} style={{ marginTop: 60 }}>CONTINUE? YES</PText>
    </AbsoluteFill>
  );
}

// ---------- the film ----------
const CUTS = [A.l1, A.l2, A.l3, A.l4, A.l5, A.clear, A.end, A.l1 + CARD, A.l2 + CARD, A.l3 + CARD, A.l4 + CARD, A.l5 + CARD].map(s);
const WIPE = 7;

export function ArcadeVideo() {
  const f = useCurrentFrame();
  const { width, height } = useVideoConfig();
  let cover = 0;
  for (const c of CUTS) {
    if (f >= c - WIPE && f < c) cover = Math.max(cover, (f - (c - WIPE) + 1) / WIPE);
    if (f >= c && f < c + WIPE) cover = Math.max(cover, 1 - (f - c + 1) / WIPE);
  }
  const showHud = f >= s(A.l1) && f < s(A.end);
  const scene = (from: number, to: number, node: React.ReactNode) => (
    <Sequence from={s(from)} durationInFrames={s(to - from)}>{node}</Sequence>
  );
  return (
    <AbsoluteFill style={{ background: P.bg, fontFamily: "sans-serif" }}>
      <Html5Audio src={staticFile("arcade.wav")} volume={0.9} />
      <GridBG frame={f} width={width} height={height} />
      {scene(A.title, A.l1, <Title />)}
      {scene(A.l1, A.l2, (
        <Level
          n={1} name="UPLOAD THE PAPERS" hint="RATE CON, BOL, POD, LUMPER AND DETENTION RECEIPTS"
          shots={[{ from: 0, src: "screens/upload.png", title: "UPLOAD A LOAD", vFocus: { x: 270, y: 400, w: 900, h: 570 }, hFocus: { x: 270, y: 380, w: 900, h: 560 } }]}
          items={[
            { at: 0.3, icon: "doc", text: "RATE CON" },
            { at: 0.9, icon: "doc", text: "BOL" },
            { at: 1.5, icon: "doc", text: "POD" },
            { at: 2.1, icon: "doc", text: "LUMPER RECEIPT" },
            { at: 2.7, icon: "doc", text: "DETENTION RECEIPT" },
            { at: 3.8, icon: "check", text: "SORTED BY TYPE. READ.", color: P.green },
          ]}
        />
      ))}
      {scene(A.l2, A.l3, (
        <Level
          n={2} name="READ ANYTHING" hint="CLEAN PDFS, OFFICE SCANS, ROUGH PHONE PHOTOS"
          shots={[{ from: 0, src: "screens/04-ld1042-documents.png", title: "LD-1042: RATE CON, READ", vFocus: { x: 312, y: 360, w: 1128, h: 714 }, hFocus: { x: 312, y: 340, w: 1128, h: 560 } }]}
          items={[
            { at: 0.3, icon: "doc", text: "CLEAN PDF" },
            { at: 1.1, icon: "doc", text: "OFFICE SCAN", tilt: 4 },
            { at: 1.9, icon: "doc", text: "ROUGH PHONE PHOTO", tilt: 9, blur: 1.2 },
            { at: 3.0, icon: "coin", text: "LOCAL OCR. NO AI NEEDED.", color: P.yellow },
            { at: 4.2, icon: "check", text: "EVERY NUMBER POINTS TO ITS LINE", color: P.green },
          ]}
        />
      ))}
      {scene(A.l3, A.l4, (
        <>
          <Sequence durationInFrames={s(CARD)}><LevelCard n={3} name="FIND THE MONEY" hint="EVERY PROBLEM THAT BLOCKS BILLING IS AN ENEMY" /></Sequence>
          <Sequence from={s(CARD)}><Level3 /></Sequence>
        </>
      ))}
      {scene(A.l4, A.l5, (
        <Level
          n={4} name="CHASE IT" hint="EMAIL DRAFT + AI FOLLOW-UP CALL TO THE CARRIER"
          shots={[
            { from: 0, src: "screens/06-ld1042-email-draft.png", title: "EMAIL DRAFT: DETENTION", vFocus: { x: 300, y: 480, w: 760, h: 480 }, hFocus: { x: 300, y: 300, w: 1100, h: 600 } },
            { from: 5, src: "screens/07-call-simulated.png", title: "CALL: CHRIS MALONE (SIM)", vFocus: { x: 300, y: 300, w: 760, h: 480 }, hFocus: { x: 300, y: 260, w: 1140, h: 640 } },
          ]}
          items={[
            { at: 0.3, until: 5, icon: "envelope", text: "EMAIL DRAFT WRITTEN" },
            { at: 1.2, until: 5, icon: "none", text: "QUOTES THE PAPERS: $350 CLAIMED, $300 ALLOWED", color: P.dim },
            { at: 2.4, until: 5, icon: "check", text: "A PERSON CHECKS IT AND HITS SEND", color: P.green },
            { at: 5.3, icon: "phone", text: "AI CALLS THE CARRIER" },
            { at: 6.0, icon: "say", text: "CAN YOU CONFIRM $300?", color: P.cyan },
            { at: 7.0, icon: "say", text: "\"YEAH, $300 IS FINE.\"", color: P.yellow },
            { at: 8.0, icon: "check", text: "TYPED: DETENTION OK, $300", color: P.green },
          ]}
        >
          <Stamp at={8.7} text="RESOLVED!" color={P.green} />
        </Level>
      ))}
      {scene(A.l5, A.clear, (
        <Level
          n={5} name="AUDIT PACKET" hint="EVERY PAPER, CHECK AND CALL QUOTE IN ONE PDF"
          shots={[{ from: 0, src: "screens/08-ld1042-audit-packet.png", title: "LD-1042: AUDIT PACKET", vFocus: { x: 600, y: 300, w: 840, h: 531 }, hFocus: { x: 312, y: 250, w: 1128, h: 650 } }]}
          items={[
            { at: 0.2, icon: "check", text: "DAMAGE: YOU CHOSE BILL IN FULL", color: P.white },
            { at: 1.0, icon: "check", text: "RATE CON + POD", color: P.green },
            { at: 1.6, icon: "check", text: "LUMPER + DETENTION", color: P.green },
            { at: 2.2, icon: "check", text: "TMS EXPORT", color: P.green },
            { at: 2.8, icon: "check", text: "CALL + CARRIER QUOTE", color: P.green },
            { at: 3.4, icon: "check", text: "AUDIT TRAIL", color: P.green },
            { at: 4.4, icon: "coin", text: "PACKET READY", color: P.yellow },
          ]}
        />
      ))}
      {scene(A.clear, A.end, <StageClear />)}
      {scene(A.end, A.total, <EndCard />)}
      {showHud ? <HUD frame={f} /> : null}
      <SyntheticLabel />
      <PixelWipe coverage={cover} width={width} height={height} />
      <CRT frame={f} />
    </AbsoluteFill>
  );
}
