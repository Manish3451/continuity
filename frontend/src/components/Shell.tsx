// The frame around every page.
//
//   ┌ TopBar: Continuity  Loads  Follow-ups n  Packets      [search] [Upload a load] ┐
//   ├ Queue (load pages only) │ page                              │ side panel        ┤
//
// LoadHeader is the lane title + the tabs: Overview, Line items, Documents, Follow-ups, Audit packet.

import { useEffect, useState, type ReactNode } from "react";
import { api, type LoadDetail } from "../api";
import { signedIn, signOut } from "../auth";
import { useData } from "../data";
import { money as fmt, when } from "../format";
import { href } from "../router";

export type Section = "loads" | "followups" | "packets" | "upload";

export function TopBar({ current }: { current: Section }) {
  const [open, setOpen] = useState<number | null>(null);
  const { loads, health } = useData();
  useEffect(() => {
    api.followups().then((rows) => setOpen(rows.filter((r) => r.status !== "resolved").length)).catch(() => setOpen(null));
  }, [loads]);
  const cur = (s: Section) => (s === current ? ("page" as const) : undefined);
  return (
    <header className="bar">
      <a className="mark" href={href("/")}>Continuity</a>
      <nav aria-label="Main">
        <a href={href("/")} aria-current={cur("loads")}>Loads</a>
        <a href={href("/followups")} aria-current={cur("followups")}>
          Follow-ups{open ? <span className="count num">{open}</span> : null}
        </a>
        <a href={href("/packets")} aria-current={cur("packets")}>Packets</a>
      </nav>
      <span className="grow" />
      <a className="pill go sm" href={href("/upload")} aria-current={cur("upload")}>Upload a load</a>
      {health?.auth_required && signedIn() && (
        <button type="button" className="pill quiet sm" onClick={() => signOut()}>Sign out</button>
      )}
    </header>
  );
}

/** Left column on load pages: every load, the held amount, and where it stands. */
export function Queue({ current, tab }: { current: string; tab: string }) {
  const { loads } = useData();
  const status = (l: NonNullable<typeof loads>[number]) =>
    l.status === "ready_to_bill" ? "ready to bill" : l.open_tasks ? `${l.open_tasks} to chase` : "blocked";
  return (
    <aside className="queue" aria-label="Loads">
      <h2><span>Loads</span><span className="num">{loads?.length ?? 0}</span></h2>
      {(loads ?? []).map((l) => {
        const held = l.held_total ?? l.at_risk;
        return (
          <a key={l.load_id} href={href(`/loads/${l.load_id}${tab ? `/${tab}` : ""}`)}
            aria-current={l.load_id === current ? "true" : undefined}>
            <span className="id">{l.load_id}</span>
            <span className="amt">{held > 0 ? fmt(held) : fmt(l.customer_total)}</span>
            <span className="sub">{l.customer ?? "Unknown customer"}</span>
            <span className="sub">{held > 0 ? "held" : status(l)}</span>
          </a>
        );
      })}
    </aside>
  );
}

export const TABS: [string, string][] = [
  ["", "Overview"], ["lines", "Line items"], ["docs", "Documents"], ["followups", "Follow-ups"], ["packet", "Audit packet"],
];

export function LoadHeader({ load, tab, actions }: { load: LoadDetail; tab: string; actions?: ReactNode }) {
  const s = load.summary;
  const id = s.load_id;
  return (
    <>
      <div className="lhead">
        <div>
          <h1>{id}{s.customer ? ` for ${s.customer}` : ""}</h1>
          <p>{s.carrier ? `Hauled by ${s.carrier}. ` : ""}Updated {when(s.updated_at)}</p>
        </div>
        <div className="row">
          {actions ?? <a className="pill soft sm" href={href(`/loads/${id}/packet`)}>Audit packet</a>}
        </div>
      </div>
      <nav className="tabs" aria-label="Load sections">
        {TABS.map(([t, label]) => (
          <a key={t} href={href(`/loads/${id}${t ? `/${t}` : ""}`)} aria-current={t === tab ? "page" : undefined}>{label}</a>
        ))}
      </nav>
    </>
  );
}

/** queue | main | side, the three-pane layout from the Ultraviolet direction. */
export function ThreePane({ loadId, tab, side, children }: { loadId: string; tab: string; side?: ReactNode; children: ReactNode }) {
  return (
    <div className={`app${side ? " three" : ""}`}>
      <Queue current={loadId} tab={tab} />
      <main className="main">{children}</main>
      {side && <aside className="side">{side}</aside>}
    </div>
  );
}
