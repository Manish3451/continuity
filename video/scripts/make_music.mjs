// Makes the two music beds from scratch (no samples, no copyrighted music):
//   public/arcade.wav  original chiptune: triangle bass, square arpeggios, noise hats, level-up jingles
//   public/promo.wav   soft synth pulse: sine pad + gentle plucks
// Run: node scripts/make_music.mjs   (timings come from src/timeline.json, so jingles land on the scene cuts)
import { readFileSync, writeFileSync, mkdirSync } from "node:fs";

const TL = JSON.parse(readFileSync(new URL("../src/timeline.json", import.meta.url)));
const SR = 44100;

const midi = (n) => 440 * Math.pow(2, (n - 69) / 12);
const NOTE = { C: 0, D: 2, E: 4, F: 5, G: 7, A: 9, B: 11 };
const n = (name, oct) => 12 * (oct + 1) + NOTE[name]; // n("A", 3) = 57

function writeWav(path, samples) {
  const data = Buffer.alloc(samples.length * 2);
  for (let i = 0; i < samples.length; i++) {
    const s = Math.max(-1, Math.min(1, samples[i]));
    data.writeInt16LE(Math.round(s * 32767), i * 2);
  }
  const h = Buffer.alloc(44);
  h.write("RIFF", 0); h.writeUInt32LE(36 + data.length, 4); h.write("WAVE", 8);
  h.write("fmt ", 12); h.writeUInt32LE(16, 16); h.writeUInt16LE(1, 20); h.writeUInt16LE(1, 22);
  h.writeUInt32LE(SR, 24); h.writeUInt32LE(SR * 2, 28); h.writeUInt16LE(2, 32); h.writeUInt16LE(16, 34);
  h.write("data", 36); h.writeUInt32LE(data.length, 40);
  writeFileSync(path, Buffer.concat([h, data]));
}

// add one note into the buffer
function note(buf, start, dur, freq, gain, wave, { attack = 0.005, release = 0.05, duty = 0.25 } = {}) {
  const i0 = Math.floor(start * SR), len = Math.floor((dur + release) * SR);
  let seed = 12345 + i0;
  for (let i = 0; i < len && i0 + i < buf.length; i++) {
    const t = i / SR;
    const ph = (t * freq) % 1;
    let v;
    if (wave === "square") v = ph < duty ? 1 : -1;
    else if (wave === "tri") v = 4 * Math.abs(ph - 0.5) - 1;
    else if (wave === "sine") v = Math.sin(2 * Math.PI * ph);
    else { seed = (seed * 1103515245 + 12345) & 0x7fffffff; v = (seed / 0x7fffffff) * 2 - 1; } // noise
    let env = Math.min(1, t / attack);
    if (t > dur) env *= Math.max(0, 1 - (t - dur) / release);
    buf[i0 + i] += v * env * gain;
  }
}

function fade(buf, inS, outS) {
  const a = inS * SR, b = outS * SR;
  for (let i = 0; i < buf.length; i++) {
    let g = 1;
    if (i < a) g = i / a;
    if (i > buf.length - b) g = Math.min(g, (buf.length - i) / b);
    buf[i] *= g;
  }
}

// ---------- arcade chiptune, 150 bpm ----------
function arcade() {
  const A = TL.arcade, total = A.total;
  const buf = new Float32Array(Math.ceil(total * SR));
  const beat = 60 / 150, e = beat / 2;
  // Am  F  C  G  (root midi, chord tones as semitone offsets)
  const prog = [[n("A", 2), [0, 3, 7]], [n("F", 2), [0, 4, 7]], [n("C", 3), [0, 4, 7]], [n("G", 2), [0, 4, 7]]];
  // an original 2-bar lead motif (scale degrees over A minor), played every other 4-bar phrase
  const motif = [n("E", 5), n("C", 5), n("D", 5), n("E", 5), n("G", 5), n("E", 5), n("D", 5), n("C", 5),
                 n("A", 4), n("C", 5), n("E", 5), n("D", 5), n("C", 5), n("B", 4), n("A", 4), null];
  const quiet = [[A.clear, A.clear + 2.2]]; // the bed drops out for the STAGE CLEAR fanfare
  const isQuiet = (t) => quiet.some(([a, b]) => t >= a && t < b);
  const bars = Math.ceil(total / (beat * 4));
  for (let bar = 0; bar < bars; bar++) {
    const [root, tones] = prog[bar % 4];
    const t0 = bar * beat * 4;
    for (let k = 0; k < 8; k++) {
      const t = t0 + k * e;
      if (t > total - 0.5 || isQuiet(t)) continue;
      note(buf, t, e * 0.8, midi(root + (k % 2 ? 12 : 0)), 0.16, "tri");             // bass, octave bounce
      note(buf, t, e * 0.5, midi(root + 24 + tones[k % 3]), 0.035, "square", { duty: 0.125 }); // arpeggio
      if (k % 2 === 1) note(buf, t, 0.03, 0, 0.03, "noise", { release: 0.02 });       // hat
      if (k % 4 === 0) note(buf, t, 0.06, 0, 0.06, "noise", { release: 0.06 });       // soft snare-ish tick
    }
    if (Math.floor(bar / 4) % 2 === 1 && bar % 4 < 2) {                               // lead
      for (let k = 0; k < 8; k++) {
        const m = motif[(bar % 2) * 8 + k];
        const t = t0 + k * e;
        if (m && !isQuiet(t) && t < total - 1) note(buf, t, e * 0.85, midi(m), 0.05, "square", { duty: 0.25 });
      }
    }
  }
  // level-up jingle at each scene start
  for (const s of [A.l1, A.l2, A.l3, A.l4, A.l5, A.end]) {
    [n("C", 5), n("E", 5), n("G", 5), n("C", 6)].forEach((m, i) => note(buf, s + i * 0.07, 0.08, midi(m), 0.07, "square", { duty: 0.5 }));
  }
  // "coin" blips when each of the six problems is caught in level 3 (see Arcade.tsx: ENEMY_START, ENEMY_STEP)
  for (let i = 0; i < 6; i++) {
    const t = A.l3 + 2 + 2 + i * 1.7 + 0.7;
    note(buf, t, 0.06, midi(n("B", 5)), 0.06, "square", { duty: 0.5 });
    note(buf, t + 0.06, 0.18, midi(n("E", 6)), 0.06, "square", { duty: 0.5 });
  }
  // STAGE CLEAR fanfare (original)
  const f = [[n("C", 5), 0.15], [n("C", 5), 0.15], [n("C", 5), 0.15], [n("G", 5), 0.45], [n("E", 5), 0.2], [n("G", 5), 0.2], [n("C", 6), 0.7]];
  let t = A.clear + 0.1;
  for (const [m, d] of f) { note(buf, t, d * 0.9, midi(m), 0.08, "square", { duty: 0.5 }); note(buf, t, d * 0.9, midi(m - 12), 0.12, "tri"); t += d; }
  fade(buf, 0.3, 2.0);
  return buf;
}

// ---------- promo: soft pulse, 100 bpm ----------
function promo() {
  const P = TL.promo, total = P.total;
  const buf = new Float32Array(Math.ceil(total * SR));
  const beat = 60 / 100, bar = beat * 4;
  const chords = [[n("A", 3), n("C", 4), n("E", 4), n("G", 4)], [n("F", 3), n("A", 3), n("C", 4), n("E", 4)],
                  [n("C", 3), n("E", 3), n("G", 3), n("B", 3)], [n("G", 3), n("B", 3), n("D", 4), n("F", 4) + 1]];
  for (let b = 0; b * bar < total; b++) {
    const ch = chords[b % 4], t0 = b * bar;
    for (const m of ch) note(buf, t0, bar, midi(m), 0.035, "sine", { attack: 0.6, release: 0.8 });   // pad
    note(buf, t0, bar, midi(ch[0] - 12), 0.06, "sine", { attack: 0.3, release: 0.6 });               // sub
    for (let k = 0; k < 8; k++) {                                                                   // pulse
      const t = t0 + k * beat / 2;
      if (t < P.what - 0.2) continue; // the pain section is pad only
      note(buf, t, 0.05, midi(ch[k % 4] + 12), 0.03, "tri", { attack: 0.003, release: 0.18 });
    }
    for (let k = 0; k < 4; k++) {                                                                   // soft thump
      const t = t0 + k * beat;
      if (t < P.what || t > P.cta + 3) continue;
      note(buf, t, 0.08, 55, 0.12, "sine", { attack: 0.002, release: 0.12 });
    }
  }
  fade(buf, 1.0, 2.5);
  return buf;
}

mkdirSync(new URL("../public", import.meta.url), { recursive: true });
writeWav(new URL("../public/arcade.wav", import.meta.url), arcade());
writeWav(new URL("../public/promo.wav", import.meta.url), promo());
console.log("wrote public/arcade.wav and public/promo.wav");
