// Shows the part `focus` of a 1440x900 screenshot, scaled to cover a w x h box.
import { Img, staticFile } from "remotion";
import { FULL, Rect, SHOT_H, SHOT_W } from "./lib";

export function Shot({ src, w, h, focus = FULL }: { src: string; w: number; h: number; focus?: Rect }) {
  const scale = Math.max(w / focus.w, h / focus.h);
  const cx = focus.x + focus.w / 2, cy = focus.y + focus.h / 2;
  // keep the image covering the box (no empty edges)
  const left = Math.min(0, Math.max(w - SHOT_W * scale, w / 2 - cx * scale));
  const top = Math.min(0, Math.max(h - SHOT_H * scale, h / 2 - cy * scale));
  return (
    <div style={{ position: "relative", width: w, height: h, overflow: "hidden", background: "#f9f8f3" }}>
      <Img src={staticFile(src)} style={{ position: "absolute", left, top, width: SHOT_W * scale, height: SHOT_H * scale }} />
    </div>
  );
}
