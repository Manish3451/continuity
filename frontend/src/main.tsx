// Entry point: loads fonts and styles, then mounts <App/> into index.html's #root.
import "@fontsource/chivo/latin-400.css";
import "@fontsource/chivo/latin-500.css";
import "@fontsource/chivo/latin-700.css";
import "@fontsource/chivo-mono/latin-400.css";
import "@fontsource/chivo-mono/latin-500.css";
import "@fontsource/chivo-mono/latin-800.css";
import "./app.css";

import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
