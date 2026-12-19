// Tiny hash router: "#/" is the loads list, "#/loads/LD-1042" is one load.
// Query after "?" keeps UI state in the URL (e.g. "#/?filter=blocked", "#/loads/LD-1042?call=T-1").

import { useEffect, useState } from "react";

export type Route = { path: string; params: URLSearchParams };

function read(): Route {
  const raw = window.location.hash.replace(/^#/, "") || "/";
  const [path, query = ""] = raw.split("?");
  return { path, params: new URLSearchParams(query) };
}

export function useRoute(): Route {
  const [route, setRoute] = useState(read);
  useEffect(() => {
    const on = () => setRoute(read());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return route;
}

/** Build a hash link: href("/loads/LD-1042", {call: "T-1"}) → "#/loads/LD-1042?call=T-1" */
export function href(path: string, params?: Record<string, string | null | undefined>): string {
  const q = new URLSearchParams();
  Object.entries(params ?? {}).forEach(([k, v]) => v && q.set(k, v));
  const s = q.toString();
  return `#${path}${s ? `?${s}` : ""}`;
}

export function go(path: string, params?: Record<string, string | null | undefined>) {
  window.location.hash = href(path, params);
}
