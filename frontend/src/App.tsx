// The app: shared data, then the page for the current URL.
//
//   #/                      Loads          (all loads, money held up)
//   #/upload                Upload
//   #/followups             Follow-ups     (every task on every load)
//   #/packets               Packets        (every load's audit packet)
//   #/loads/LD-1042[/tab]   One load       (overview, lines, docs, followups, packet, call)

import { useEffect } from "react";
import SignIn from "./components/SignIn";
import { DataProvider, needsSignIn, useData } from "./data";
import FollowupsPage from "./pages/FollowupsPage";
import LoadPage from "./pages/LoadPage";
import LoadsPage from "./pages/LoadsPage";
import PacketsPage from "./pages/PacketsPage";
import UploadPage from "./pages/UploadPage";
import { useRoute } from "./router";

function Pages() {
  const route = useRoute();
  const { health } = useData();
  const m = route.path.match(/^\/loads\/([^/]+)(?:\/([a-z]+))?$/);
  const loadId = m ? decodeURIComponent(m[1]) : null;
  const tab = m?.[2] ?? "";

  useEffect(() => {
    const names: Record<string, string> = { "/upload": "Upload", "/followups": "Follow-ups", "/packets": "Packets" };
    document.title = `${loadId ?? names[route.path] ?? "Loads"}, Continuity`;
  }, [loadId, route.path]);

  if (health === null) return <main className="page"><span className="skeleton" style={{ width: 240 }} aria-label="Connecting" /></main>;
  if (needsSignIn(health)) return <SignIn />;
  if (loadId) return <LoadPage key={loadId} loadId={loadId} tab={tab} params={route.params} />;
  if (route.path === "/upload") return <UploadPage />;
  if (route.path === "/followups") return <FollowupsPage params={route.params} />;
  if (route.path === "/packets") return <PacketsPage />;
  return <LoadsPage params={route.params} />;
}

export default function App() {
  return (
    <DataProvider>
      <Pages />
    </DataProvider>
  );
}
