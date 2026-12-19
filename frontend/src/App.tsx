// The app shell: top bar with the status strip, then the page for the current URL.
//
//   #/              → LoadsPage   (all loads, totals, upload)
//   #/loads/LD-1042 → LoadPage    (exceptions, documents, money, call drawer)

import { useEffect, useState } from "react";
import { connect, type Health } from "./api";
import StatusStrip from "./components/StatusStrip";
import LoadPage from "./pages/LoadPage";
import LoadsPage from "./pages/LoadsPage";
import { href, useRoute } from "./router";

export default function App() {
  const route = useRoute();
  const [health, setHealth] = useState<Health | null>(null);
  const [demo, setDemo] = useState(false); // true once synthetic demo data is loaded

  useEffect(() => {
    connect().then(setHealth);
  }, []);

  const loadMatch = route.path.match(/^\/loads\/(.+)$/);
  const loadId = loadMatch ? decodeURIComponent(loadMatch[1]) : null;

  useEffect(() => {
    document.title = loadId ? `${loadId} · Continuity` : "Loads · Continuity";
  }, [loadId]);

  return (
    <>
      <header className="topbar">
        <a className="wordmark" href={href("/")} aria-label="Continuity, all loads">
          <span className="wordmark-mark" aria-hidden="true" />
          Continuity
        </a>
        <nav aria-label="Main">
          <a className="navlink" href={href("/")} aria-current={loadId ? undefined : "page"}>
            Loads
          </a>
        </nav>
        <StatusStrip health={health} demo={demo} />
      </header>
      <main className="main">
        {health === null ? (
          <span className="skeleton" style={{ width: 240 }} aria-label="Connecting" />
        ) : loadId ? (
          <LoadPage key={loadId} loadId={loadId} params={route.params} />
        ) : (
          <LoadsPage params={route.params} onDemo={setDemo} />
        )}
      </main>
    </>
  );
}
