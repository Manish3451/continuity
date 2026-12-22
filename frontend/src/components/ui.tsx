// Small shared pieces used on every page. Styles live in app.css (the approved mock-ups).
//
//   <Tag>          status words, never coloured dots
//   <Fig>          a label over a large light number (from the Ultraviolet direction)
//   <Quote>        an exact quote and where it came from
//   <WaterLight>   the moving water light (Refract); still under reduced motion
//   <ErrorBox> <Empty> <Loading>   the other states every data region needs

import { useEffect, useRef, type ReactNode } from "react";
import type { LineItem, TaskStatus } from "../api";

type TagKind = "held" | "ok" | "person" | "live" | "plain";

export function Tag({ kind = "plain", children }: { kind?: TagKind; children: ReactNode }) {
  return <span className={`tag${kind === "plain" ? "" : ` ${kind}`}`}>{children}</span>;
}

const TASK: Record<TaskStatus, [string, TagKind]> = {
  open: ["Open", "held"],
  calling: ["Calling", "live"],
  waiting_document: ["Waiting on document", "plain"],
  retry: ["Call again", "plain"],
  needs_human: ["Needs a person", "person"],
  resolved: ["Resolved", "ok"],
};
export const taskLabel = (s: TaskStatus) => TASK[s]?.[0] ?? s;

export function TaskTag({ status }: { status: TaskStatus }) {
  const [label, kind] = TASK[status] ?? [status, "plain"];
  return <Tag kind={kind}>{label}</Tag>;
}

export function LineTag({ row }: { row: LineItem }) {
  if (row.status === "held") return <Tag kind="held">Held</Tag>;
  if (row.status === "confirmed") return <Tag kind="ok">Confirmed</Tag>;
  return <Tag kind="ok">Matched</Tag>;
}

export function Fig({ label, value, note, accent, size }: {
  label: string; value: ReactNode; note?: ReactNode; accent?: boolean; size?: string;
}) {
  return (
    <div className="fig">
      <span>{label}</span>
      <b className={accent ? "a" : undefined} style={size ? { fontSize: size } : undefined}>{value}</b>
      {note && <span>{note}</span>}
    </div>
  );
}

export function Quote({ text, source, flush }: { text: string; source: ReactNode; flush?: boolean }) {
  return (
    <figure className="quote" style={flush ? { margin: 0 } : undefined}>
      <blockquote>“{text}”</blockquote>
      <figcaption>{source}</figcaption>
    </figure>
  );
}

export function ErrorBox({ title, children, onRetry }: { title: string; children?: ReactNode; onRetry?: () => void }) {
  return (
    <div className="error" role="alert">
      <span><b>{title}</b> {children}</span>
      {onRetry && <button type="button" className="pill soft sm" onClick={onRetry}>Try again</button>}
    </div>
  );
}

export function Empty({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="empty">
      <span><b>{title}</b> {children}</span>
      {action}
    </div>
  );
}

export function Loading({ rows = 3 }: { rows?: number }) {
  return (
    <div className="vstack" aria-label="Loading" role="status">
      {Array.from({ length: rows }, (_, i) => <span key={i} className="skeleton" style={{ width: `${90 - i * 15}%` }} />)}
    </div>
  );
}

/** Water caustics drawn into a small canvas, scaled up by CSS. Pauses off screen and under reduced motion. */
export function WaterLight({ children, style }: { children?: ReactNode; style?: React.CSSProperties }) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const cv = ref.current;
    const ctx = cv?.getContext("2d");
    if (!cv || !ctx) return;
    const W = 200, H = 120;
    cv.width = W;
    cv.height = H;
    const img = ctx.createImageData(W, H);
    const still = window.matchMedia("(prefers-reduced-motion: reduce)");
    let on = true;
    let raf = 0;
    const draw = (t: number) => {
      const s = (t / 1000) * 0.5;
      for (let y = 0; y < H; y++) {
        for (let x = 0; x < W; x++) {
          const u = (x / W) * 9, v = (y / H) * 6;
          const a = Math.sin(u + s) + Math.sin(v * 1.3 - s * 0.8) + Math.sin((u + v) * 0.7 + s * 0.6) + Math.sin(Math.hypot(u - 4, v - 3) * 1.4 - s);
          const k = Math.pow(1 - Math.abs(Math.sin(a * 1.6)), 7);
          const i = (y * W + x) * 4;
          img.data[i] = 255; img.data[i + 1] = 255; img.data[i + 2] = 252; img.data[i + 3] = k * 220;
        }
      }
      ctx.putImageData(img, 0, 0);
    };
    const loop = (t: number) => { draw(t); if (on && !still.matches) raf = requestAnimationFrame(loop); };
    const io = new IntersectionObserver(([e]) => { on = e.isIntersecting; cancelAnimationFrame(raf); if (on) raf = requestAnimationFrame(loop); });
    io.observe(cv);
    const onChange = () => { cancelAnimationFrame(raf); raf = requestAnimationFrame(loop); };
    still.addEventListener("change", onChange);
    draw(0);
    return () => { io.disconnect(); cancelAnimationFrame(raf); still.removeEventListener("change", onChange); };
  }, []);
  return (
    <div className="light" style={style}>
      <canvas ref={ref} aria-hidden="true" />
      {children}
    </div>
  );
}
