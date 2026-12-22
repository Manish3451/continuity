{
  const cv = document.getElementById('water');
  if (cv) {
    const ctx = cv.getContext('2d');
    const W = 200, H = 120;
    cv.width = W; cv.height = H;
    const img = ctx.createImageData(W, H);
    const still = matchMedia('(prefers-reduced-motion: reduce)');
    let on = true, raf = 0;
    const draw = (t) => {
      const s = t / 1000 * 0.5;
      for (let y = 0; y < H; y++) {
        for (let x = 0; x < W; x++) {
          const u = x / W * 9, v = y / H * 6;
          const a = Math.sin(u + s) + Math.sin(v * 1.3 - s * 0.8) + Math.sin((u + v) * 0.7 + s * 0.6) + Math.sin(Math.hypot(u - 4, v - 3) * 1.4 - s);
          const k = Math.pow(1 - Math.abs(Math.sin(a * 1.6)), 7);
          const i = (y * W + x) * 4;
          img.data[i] = 255; img.data[i + 1] = 255; img.data[i + 2] = 252;
          img.data[i + 3] = k * 220;
        }
      }
      ctx.putImageData(img, 0, 0);
    };
    const loop = (t) => { draw(t); if (on && !still.matches) raf = requestAnimationFrame(loop); };
    const io = new IntersectionObserver(([e]) => { on = e.isIntersecting; cancelAnimationFrame(raf); if (on) raf = requestAnimationFrame(loop); });
    io.observe(cv);
    still.addEventListener('change', () => { cancelAnimationFrame(raf); raf = requestAnimationFrame(loop); });
    draw(0);
  }
}
