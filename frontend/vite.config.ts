import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Dev: the React app runs on :5173 and forwards /api calls to FastAPI on :8000.
// Prod: `npm run build` writes into backend/static/, and FastAPI serves those files at /app/ (the marketing
// site in ../site is served at /). API calls use absolute /api/... paths, so they are not affected by base.
export default defineConfig({
  base: "/app/",
  plugins: [react(), tailwindcss()],
  build: { outDir: "../backend/static", emptyOutDir: true },
  server: { proxy: { "/api": "http://localhost:8000" } },
  preview: { proxy: { "/api": "http://localhost:8000" } },
});
