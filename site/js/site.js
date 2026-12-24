// The marketing site's only script. Everything on the pages reads fine without it.
//   1. old app links (/#/loads/LD-1042) now live under /app/: send them there
//   2. draw the water light: one still frame of caustics in each <canvas data-light>
//   3. the step switcher on how-it-works.html (tabs with arrow keys)
//   4. the demo form: no server yet, so it opens an email to the address in data-mailto

if (location.pathname === "/" && location.hash.startsWith("#/")) location.replace("/app/" + location.hash);
//   1b. Google sign-in returns to "/" with the session in the fragment: hand it to the app
if (location.pathname === "/" && /(^#|&)(access_token|error)=/.test(location.hash)) location.replace("/app/" + location.hash);

document.querySelectorAll("canvas[data-light]").forEach((cv) => {
  const ctx = cv.getContext("2d");
  if (!ctx) return;
  const W = 220, H = 140, s = Number(cv.dataset.light) || 1.7;
  cv.width = W;
  cv.height = H;
  const img = ctx.createImageData(W, H);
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
});

document.querySelectorAll("[data-switch]").forEach((root) => {
  const tabs = [...root.querySelectorAll('[role="tab"]')];
  const show = (tab, focus) => {
    tabs.forEach((t) => {
      const on = t === tab;
      t.setAttribute("aria-selected", String(on));
      t.tabIndex = on ? 0 : -1;
      document.getElementById(t.getAttribute("aria-controls")).hidden = !on;
    });
    if (focus) tab.focus();
  };
  tabs.forEach((t, i) => {
    t.addEventListener("click", () => show(t, false));
    t.addEventListener("keydown", (e) => {
      const step = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 }[e.key];
      if (e.key === "Home") { e.preventDefault(); show(tabs[0], true); }
      else if (e.key === "End") { e.preventDefault(); show(tabs[tabs.length - 1], true); }
      else if (step) { e.preventDefault(); show(tabs[(i + step + tabs.length) % tabs.length], true); }
    });
  });
  show(tabs[0], false);
});

document.querySelectorAll("form[data-mailto]").forEach((form) => {
  const help = form.querySelector("[aria-live]");
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    const bad = [...form.querySelectorAll("input, select, textarea")].filter((f) => !f.checkValidity());
    form.querySelectorAll("[aria-invalid]").forEach((f) => f.removeAttribute("aria-invalid"));
    if (bad.length) {
      bad.forEach((f) => f.setAttribute("aria-invalid", "true"));
      help.dataset.tone = "error";
      help.textContent = "Please fill in your name, a work email like name@brokerage.com, and your brokerage.";
      bad[0].focus();
      return;
    }
    const d = new FormData(form);
    const body = [
      `Name: ${d.get("name")}`, `Email: ${d.get("email")}`, `Brokerage: ${d.get("company")}`,
      `Loads per week: ${d.get("loads")}`, "", `${d.get("note") || ""}`,
    ].join("\n");
    const subject = `Demo request: ${d.get("company")}`;
    location.href = `mailto:${form.dataset.mailto}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`;
    help.dataset.tone = "ok";
    help.textContent = "Your email app should open with the request filled in. Press send there.";
  });
});
