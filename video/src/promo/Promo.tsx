// 38 s promo in Continuity's own look (frontend/src/tokens.css: paper, ink, accent blue, Funnel Display/Sans).
//   0-7 pain · 7-18 what it does (3 real screens) · 18-27 proof (EVAL.md, synthetic test data) · 27-32 offer · 32-38 call to action
import { loadFont as loadDisplay } from "@remotion/google-fonts/FunnelDisplay";
import { loadFont as loadSans } from "@remotion/google-fonts/FunnelSans";
import React from "react";
import { AbsoluteFill, Easing, Html5Audio, interpolate, Sequence, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { clamp, FPS, lerpRect, Rect } from "../lib";
import { Shot } from "../Shot";
import tl from "../timeline.json";

const DISPLAY = loadDisplay("normal", { weights: ["400", "500"] }).fontFamily;
const SANS = loadSans("normal", { weights: ["400", "500", "600"] }).fontFamily;

const T = tl.promo;
const s = (sec: number) => Math.round(sec * FPS);
export const PROMO_FRAMES = s(T.total);

// tokens.css, converted from oklch to hex
const C = {
  paper: "#f9f8f3",
  paper2: "#f3f2ec",
  paper3: "#ebe9e1",
  ink: "#152133",
  ink2: "#2e3b4d",
  muted: "#5b6778",
  rule: "#dce1e5",
  accent: "#0b6496",
  accentSoft: "#dcf0f7",
  shade: "#bfe1ec",
  shade2: "#8cc3d8",
  error: "#c2392f",
  success: "#24784d",
  light: "#fffffd",
};

const ease = Easing.bezier(0.16, 1, 0.3, 1);

function useV() {
  const { width, height } = useVideoConfig();
  return { v: height > width, width, height };
}

// fade + rise in at `at` seconds (local to the scene)
function useIn(at: number, dist = 40) {
  const f = useCurrentFrame();
  const p = interpolate(f, [s(at), s(at) + 14], [0, 1], { ...clamp, easing: ease });
  return { opacity: p, transform: `translateY(${(1 - p) * dist}px)` } as React.CSSProperties;
}

// whole scene fades out over its last 8 frames
function SceneFade({ dur, children }: { dur: number; children: React.ReactNode }) {
  const f = useCurrentFrame();
  const o = interpolate(f, [s(dur) - 8, s(dur)], [1, 0], clamp);
  return <AbsoluteFill style={{ opacity: o }}>{children}</AbsoluteFill>;
}

// the soft "water" panel the app uses behind its key numbers
function Water({ style }: { style: React.CSSProperties }) {
  const f = useCurrentFrame();
  const a = 30 + Math.sin(f / 40) * 10, b = 70 + Math.cos(f / 50) * 10;
  return (
    <div
      style={{
        position: "absolute", borderRadius: 32,
        background: `radial-gradient(ellipse at ${a}% 30%, ${C.light} 0%, rgba(255,255,255,0) 35%), radial-gradient(ellipse at ${b}% 80%, ${C.shade2} 0%, rgba(0,0,0,0) 45%), ${C.shade}`,
        ...style,
      }}
    />
  );
}

function Label({ text }: { text: string }) {
  const { v } = useV();
  return (
    <div style={{ position: "absolute", ...(v ? { left: 0, right: 0, bottom: 70, display: "flex", justifyContent: "center" } : { right: 64, bottom: 44 }) }}>
      <div style={{ fontFamily: SANS, fontSize: v ? 26 : 22, color: C.muted, background: C.paper2, border: `1px solid ${C.rule}`, borderRadius: 999, padding: "8px 20px" }}>{text}</div>
    </div>
  );
}

// ---------- 1. pain ----------
function Pain() {
  const { v } = useV();
  const size = v ? 76 : 88;
  const lines: { at: number; text: React.ReactNode; tag: string }[] = [
    { at: 0.3, text: "PODs missing.", tag: "load held" },
    { at: 1.9, text: <>Detention and lumper paid to the carrier.<br /><span style={{ color: C.error }}>Never billed.</span></>, tag: "money lost" },
    { at: 3.9, text: "Loads sitting unbilled.", tag: "cash late" },
  ];
  return (
    <AbsoluteFill style={{ padding: v ? "220px 70px" : "130px 140px", justifyContent: "center" }}>
      <div style={{ ...useIn(0, 20), fontFamily: SANS, fontSize: v ? 32 : 28, color: C.accent, fontWeight: 500, marginBottom: v ? 60 : 50 }}>
        Small US freight brokers, after delivery:
      </div>
      {lines.map((l, i) => <PainLine key={i} {...l} size={size} />)}
    </AbsoluteFill>
  );
}
function PainLine({ at, text, tag, size }: { at: number; text: React.ReactNode; tag: string; size: number }) {
  const { v } = useV();
  const st = useIn(at);
  return (
    <div style={{ ...st, marginBottom: v ? 64 : 44, fontFamily: DISPLAY, fontSize: size, color: C.ink, letterSpacing: "-0.03em", lineHeight: 1.12, maxWidth: v ? 940 : 1600 }}>
      {text}
      <span style={{ display: "inline-block", verticalAlign: "middle", marginLeft: 24, marginTop: -8, fontFamily: SANS, letterSpacing: 0, fontSize: v ? 28 : 26, fontWeight: 600, color: C.accent, background: C.accentSoft, borderRadius: 999, padding: "6px 18px", whiteSpace: "nowrap" }}>{tag}</span>
    </div>
  );
}

// ---------- 2. what it does ----------
const SHOTS: { src: string; n: string; title: string; sub: string; focusV: Rect; focusH: Rect }[] = [
  { src: "screens/03-ld1042-overview.png", n: "1", title: "Finds what blocks billing", sub: "Reads the rate con, POD and receipts. Fixed rules hold any money line with a problem.", focusV: { x: 290, y: 70, w: 780, h: 830 }, focusH: { x: 0, y: 0, w: 1440, h: 900 } },
  { src: "screens/07-call-simulated.png", n: "2", title: "Chases the carrier", sub: "Email draft or AI follow-up call. The carrier's own words, typed into the record.", focusV: { x: 300, y: 70, w: 780, h: 830 }, focusH: { x: 0, y: 0, w: 1440, h: 900 } },
  { src: "screens/08-ld1042-audit-packet.png", n: "3", title: "Builds the audit packet", sub: "Every paper, rule check and call quote in one PDF. Proof for every line you bill.", focusV: { x: 300, y: 70, w: 780, h: 830 }, focusH: { x: 0, y: 0, w: 1440, h: 900 } },
];
const SHOT_LEN = (T.proof - T.what) / 3;

function WhatShot({ i }: { i: number }) {
  const { v } = useV();
  const f = useCurrentFrame();
  const sh = SHOTS[i];
  const p = interpolate(f, [0, s(SHOT_LEN)], [0, 1], clamp);
  const box = v ? { w: 960, h: 1020 } : { w: 1120, h: 700 };
  const focus = v ? lerpRect(sh.focusV, { ...sh.focusV, w: sh.focusV.w * 0.93, h: sh.focusV.h * 0.93 }, p) : lerpRect(sh.focusH, { x: 36, y: 22, w: 1368, h: 855 }, p);
  const cardIn = interpolate(f, [0, 16], [0, 1], { ...clamp, easing: ease });
  const out = interpolate(f, [s(SHOT_LEN) - 8, s(SHOT_LEN)], [1, 0], clamp);
  return (
    <AbsoluteFill style={{ opacity: out }}>
      <div style={{ position: "absolute", ...(v ? { left: 60, right: 60, top: 150 } : { left: 110, top: 300, width: 560 }) }}>
        <div style={{ ...useIn(0.05, 24), fontFamily: SANS, fontSize: v ? 30 : 26, color: C.accent, fontWeight: 600 }}>What Continuity does · {sh.n} of 3</div>
        <div style={{ ...useIn(0.15, 30), fontFamily: DISPLAY, fontSize: v ? 76 : 72, color: C.ink, letterSpacing: "-0.03em", lineHeight: 1.08, marginTop: 20 }}>{sh.title}</div>
        <div style={{ ...useIn(0.4, 30), fontFamily: SANS, fontSize: v ? 34 : 30, color: C.ink2, lineHeight: 1.4, marginTop: 26 }}>{sh.sub}</div>
      </div>
      <div style={{ position: "absolute", ...(v ? { left: 60, top: 600 } : { left: 730, top: 190 }), opacity: cardIn, transform: `translateX(${(1 - cardIn) * 80}px)` }}>
        <Water style={{ left: -30, top: -30, width: box.w + 60, height: box.h + 60 }} />
        <div style={{ position: "relative", borderRadius: 22, overflow: "hidden", boxShadow: "18px 28px 48px -26px rgba(40,100,140,0.45), 2px 3px 6px -2px rgba(30,50,70,0.15)", border: `1px solid ${C.rule}` }}>
          <Shot src={sh.src} w={box.w} h={box.h} focus={focus} />
        </div>
      </div>
    </AbsoluteFill>
  );
}

function What() {
  return (
    <AbsoluteFill>
      {SHOTS.map((_, i) => (
        <Sequence key={i} from={s(i * SHOT_LEN)} durationInFrames={s(SHOT_LEN)}><WhatShot i={i} /></Sequence>
      ))}
      <Label text="Screens show synthetic sample data" />
    </AbsoluteFill>
  );
}

// ---------- 3. proof ----------
function Proof() {
  const { v } = useV();
  const stats = [
    { at: 0.5, big: "10/10", line: "loads decided right", sub: "Problems, status, $ held and $ ready: all four must match." },
    { at: 2.3, big: "10/10", line: "office scans and rough phone photos", sub: "Phone photos were 9/10. We fixed the money reader: 10/10." },
    { at: 4.1, big: "Fail safe", line: "when a number reads wrong", sub: "The money is held. Never billed by mistake." },
  ];
  return (
    <AbsoluteFill style={{ padding: v ? "60px 60px 200px" : "110px 110px", justifyContent: v ? "center" : "flex-start" }}>
      <div style={{ ...useIn(0, 20), fontFamily: SANS, fontSize: v ? 30 : 26, color: C.accent, fontWeight: 600 }}>Measured, not promised</div>
      <div style={{ ...useIn(0.1, 24), fontFamily: DISPLAY, fontSize: v ? 64 : 64, color: C.ink, letterSpacing: "-0.03em", marginTop: 14 }}>Tested on synthetic loads</div>
      <div style={{ display: "flex", flexDirection: v ? "column" : "row", gap: v ? 34 : 36, marginTop: v ? 60 : 64 }}>
        {stats.map((st, i) => <Stat key={i} {...st} />)}
      </div>
      <Label text="Synthetic test papers (EVAL.md). Real broker papers are next." />
    </AbsoluteFill>
  );
}
function Stat({ at, big, line, sub }: { at: number; big: string; line: string; sub: string }) {
  const { v } = useV();
  const st = useIn(at, 50);
  return (
    <div style={{ ...st, flex: 1, background: C.light, borderRadius: 22, padding: v ? "34px 40px" : "44px 40px", boxShadow: "18px 28px 48px -26px rgba(40,100,140,0.38), 2px 3px 6px -2px rgba(30,50,70,0.12)", border: `1px solid ${C.rule}` }}>
      <div style={{ fontFamily: DISPLAY, fontSize: v ? 92 : 104, color: C.accent, letterSpacing: "-0.035em", lineHeight: 1 }}>{big}</div>
      <div style={{ fontFamily: SANS, fontSize: v ? 36 : 34, color: C.ink, fontWeight: 500, marginTop: 18, lineHeight: 1.25 }}>{line}</div>
      <div style={{ fontFamily: SANS, fontSize: v ? 28 : 26, color: C.muted, marginTop: 14, lineHeight: 1.4 }}>{sub}</div>
    </div>
  );
}

// ---------- 4. offer ----------
function Offer() {
  const { v } = useV();
  return (
    <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", textAlign: "center", padding: v ? 70 : 140 }}>
      <Water style={{ left: v ? 40 : 200, right: v ? 40 : 200, top: v ? 520 : 170, bottom: v ? 520 : 170, opacity: 0.55 }} />
      <div style={{ position: "relative" }}>
        <div style={{ ...useIn(0, 20), fontFamily: SANS, fontSize: v ? 32 : 30, color: C.accent, fontWeight: 600 }}>The offer</div>
        <div style={{ ...useIn(0.1, 30), fontFamily: DISPLAY, fontSize: v ? 96 : 108, color: C.ink, letterSpacing: "-0.035em", lineHeight: 1.05, marginTop: 20 }}>14-day{v ? <br /> : " "}shadow pilot.</div>
        <div style={{ ...useIn(0.9, 30), fontFamily: SANS, fontSize: v ? 42 : 44, color: C.ink2, marginTop: 40, lineHeight: 1.35 }}>Runs beside your team{v ? <br /> : " "}on your real papers.</div>
        <div style={{ ...useIn(1.9, 30), fontFamily: SANS, fontSize: v ? 42 : 44, color: C.ink, fontWeight: 600, marginTop: 22, lineHeight: 1.35 }}>Changes nothing{v ? <br /> : " "}until you say so.</div>
      </div>
    </AbsoluteFill>
  );
}

// ---------- 5. call to action ----------
function CTA() {
  const { v } = useV();
  const f = useCurrentFrame();
  const pulse = 1 + 0.02 * Math.sin(f / 6);
  return (
    <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", textAlign: "center", padding: 60 }}>
      <div style={{ ...useIn(0, 20), fontFamily: DISPLAY, fontSize: v ? 120 : 130, color: C.ink, letterSpacing: "-0.04em" }}>Continuity</div>
      <div style={{ ...useIn(0.2, 20), fontFamily: SANS, fontSize: v ? 36 : 34, color: C.muted, marginTop: 10, lineHeight: 1.4 }}>POD-to-invoice and accessorial recovery{v ? <br /> : " "}for small freight brokers</div>
      <div style={{ ...useIn(0.6, 30), marginTop: v ? 90 : 70, transform: `scale(${pulse})` }}>
        <div style={{ fontFamily: SANS, fontWeight: 600, fontSize: v ? 50 : 50, color: C.light, background: C.accent, borderRadius: 999, padding: v ? "30px 60px" : "28px 64px" }}>Book a 15-minute call</div>
      </div>
      <div style={{ ...useIn(1.0, 20), fontFamily: SANS, fontWeight: 500, fontSize: v ? 44 : 46, color: C.accent, marginTop: 44 }}>cal.com/manish-mandal-ofbw27</div>
    </AbsoluteFill>
  );
}

export function PromoVideo() {
  const scene = (from: number, to: number, node: React.ReactNode) => (
    <Sequence from={s(from)} durationInFrames={s(to - from)}><SceneFade dur={to - from}>{node}</SceneFade></Sequence>
  );
  return (
    <AbsoluteFill style={{ background: C.paper }}>
      <Html5Audio src={staticFile("promo.wav")} volume={0.9} />
      {scene(T.pain, T.what, <Pain />)}
      {scene(T.what, T.proof, <What />)}
      {scene(T.proof, T.offer, <Proof />)}
      {scene(T.offer, T.cta, <Offer />)}
      <Sequence from={s(T.cta)}><CTA /></Sequence>
    </AbsoluteFill>
  );
}
