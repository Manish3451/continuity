// One load: picks the tab from the URL and fills the three panes.
//
//   #/loads/LD-1042             Overview
//   #/loads/LD-1042/lines       Line items     (?line=detention-1&view=both)
//   #/loads/LD-1042/docs        Documents      (?file=...&field=...)
//   #/loads/LD-1042/followups   Follow-ups
//   #/loads/LD-1042/packet      Audit packet
//   #/loads/LD-1042/call        Call           (?task=...)
//   #/loads/LD-1042/email       Email draft    (?task=...)

import { LoadHeader, ThreePane, TopBar } from "../components/Shell";
import { ErrorBox, Loading } from "../components/ui";
import { useLoad } from "../data";
import { go } from "../router";
import { lineItems } from "../views";
import CallPage from "./CallPage";
import EmailPage from "./EmailPage";
import { DocsMain, DocsSide, useDocText } from "./DocsPage";
import { LineSide, LinesMain } from "./LinesPage";
import { LoadTasksMain } from "./LoadTasksPage";
import { OverviewMain, OverviewSide } from "./OverviewPage";
import { PacketMain, PacketSide } from "./PacketPage";

export default function LoadPage({ loadId, tab, params }: { loadId: string; tab: string; params: URLSearchParams }) {
  const { load, error, reload, setLoad } = useLoad(loadId);
  const file = params.get("file") ?? load?.documents[0]?.filename;
  const doc = useDocText(loadId, tab === "docs" ? file : undefined);
  const section = tab === "packet" ? "packets" : tab === "followups" || tab === "call" || tab === "email" ? "followups" : "loads";

  if (error) {
    return (<><TopBar current={section} /><main className="page"><ErrorBox title={`${loadId} did not load.`} onRetry={reload}>{error}</ErrorBox></main></>);
  }
  if (!load) {
    return (<><TopBar current={section} /><ThreePane loadId={loadId} tab={tab}><Loading rows={6} /></ThreePane></>);
  }

  if (tab === "call" || tab === "email") {
    const task = load.tasks.find((t) => t.id === params.get("task")) ?? load.tasks.find((t) => t.status !== "resolved") ?? load.tasks[0];
    if (!task) { go(`/loads/${loadId}/followups`); return null; }
    const Page = tab === "email" ? EmailPage : CallPage;
    return (<><TopBar current="followups" /><Page key={task.id} load={load} task={task} onLoad={setLoad} /></>);
  }

  const rows = lineItems(load);
  const firstHeld = rows.findIndex((r) => r.status === "held");
  const line = params.get("line") ?? (rows.length ? `${rows[Math.max(firstHeld, 0)].kind}-${Math.max(firstHeld, 0)}` : "");
  const view = (params.get("view") as "both" | "customer" | "carrier") || "both";
  const pickLine = (k: string, v?: string) => go(`/loads/${loadId}/lines`, { line: k, view: v && v !== "both" ? v : null });
  const field = params.get("field");

  const [main, side] =
    tab === "lines" ? [<LinesMain load={load} selected={line} view={view} onSelect={pickLine} />, <LineSide load={load} selected={line} />]
    : tab === "docs" ? [<DocsMain load={load} file={file} field={field} text={doc.text} error={doc.error} />, <DocsSide load={load} file={file} field={field} text={doc.text} />]
    : tab === "followups" ? [<LoadTasksMain load={load} />, <OverviewSide load={load} />]
    : tab === "packet" ? [<PacketMain load={load} />, <PacketSide load={load} />]
    : [<OverviewMain load={load} resolving={params.get("resolve")} onLoad={setLoad} />, <OverviewSide load={load} />];

  return (
    <>
      <TopBar current={section} />
      <ThreePane loadId={loadId} tab={tab} side={side}>
        <LoadHeader load={load} tab={tab} />
        {main}
      </ThreePane>
    </>
  );
}
