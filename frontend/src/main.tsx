// Entry point: loads the Refract fonts and styles, then mounts <App/> into index.html's #root.
import "@fontsource/funnel-display/latin-300.css";
import "@fontsource/funnel-display/latin-400.css";
import "@fontsource/funnel-sans/latin-400.css";
import "@fontsource/funnel-sans/latin-500.css";
import "./app.css";

import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import { captureRedirect } from "./auth";

captureRedirect(); // after a Google sign-in, save the token from the URL before the router reads it

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
