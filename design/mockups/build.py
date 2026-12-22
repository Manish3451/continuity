"""Writes the Continuity mock-up pages: one shared header and loads queue, a body per page."""
from pathlib import Path

OUT = Path(__file__).parent
NOTE = '<p class="note">Sample loads, people and amounts. All made up.</p>'

LOADS = [
    ("LD-1042", "Joliet to Dallas", "$540", "2 to confirm"),
    ("LD-1044", "Aurora to Atlanta", "$612", "needs a person"),
    ("LD-1046", "Joliet to Kansas City", "$132", "calling now"),
    ("LD-1043", "Gary to Memphis", "$2,980", "ready to bill"),
    ("LD-1045", "Elgin to Columbus", "$1,860", "ready to bill"),
]


def bar(current: str) -> str:
    def link(href, label, key, extra=""):
        cur = ' aria-current="page"' if key == current else ""
        return f'<a href="{href}"{cur}>{label}{extra}</a>'
    return f"""<header class="bar">
  <a class="mark" href="loads.html">Continuity</a>
  <nav aria-label="Main">{link("loads.html", "Loads", "loads")}{link("followups.html", "Follow-ups", "followups", '<span class="count num">4</span>')}{link("packet.html", "Packets", "packets")}</nav>
  <span class="grow"></span>
  <label class="visually-hidden" for="q">Search loads</label>
  <input id="q" class="search" placeholder="Search loads, carriers, people">
  <a class="pill go sm" href="upload.html">Upload a load</a>
</header>"""


def queue(target: str) -> str:
    rows = []
    for i, (lid, lane, amt, st) in enumerate(LOADS):
        cur = ' aria-current="true"' if i == 0 else ""
        rows.append(f'<a href="{target}"{cur}><span class="id">{lid}</span><span class="amt">{amt}</span><span class="sub">{lane}</span><span class="sub">{st}</span></a>')
    return f'<aside class="queue" aria-label="Loads this week"><h2><span>This week</span><span class="num">5 loads</span></h2>{"".join(rows)}</aside>'


def tabs(current: str) -> str:
    items = [("load.html", "Overview"), ("lines.html", "Line items"), ("docs.html", "Documents"), ("call.html", "Follow-ups"), ("packet.html", "Audit packet")]
    return '<nav class="tabs" aria-label="Load sections">' + "".join(
        f'<a href="{h}"{" aria-current=\"page\"" if h == current else ""}>{t}</a>' for h, t in items) + "</nav>"


LHEAD = """<div class="lhead">
  <div><h1>Joliet, IL to Dallas, TX</h1><p>LD-1042 for Hartwell Foods, hauled by Prairie Line Carriers, delivered Tuesday 16 December at 12:10</p></div>
  <div style="display:flex;gap:var(--space-xs)"><a class="pill soft sm" href="packet.html">Audit packet</a><button class="pill go sm">Bill $3,420 now</button></div>
</div>"""


def page(name, title, desc, current, body, script=False):
    js = ('\n<script src="water.js"></script>' if script else '') + '\n<script src="stack.js"></script>'
    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="description" content="{desc}">
<link rel="stylesheet" href="app.css">
</head>
<body>
{bar(current)}
{body}{js}
</body>
</html>
"""
    (OUT / name).write_text(html)


# ---------- 1. loads ----------
load_rows = [
    ("LD-1042", "Joliet, IL to Dallas, TX", "Prairie Line Carriers", "Dec 16", "4 of 5", "Detention, lumper", "$540", '<span class="tag held">2 to confirm</span>', "Apply $300, wait for receipt"),
    ("LD-1044", "Aurora, IL to Atlanta, GA", "Kessler Haul", "Dec 15", "5 of 5", "Detention over claim, lumper over cap", "$612", '<span class="tag person">Needs a person</span>', "Carrier disputes hours"),
    ("LD-1046", "Joliet, IL to Kansas City, MO", "Prairie Line Carriers", "Dec 17", "5 of 5", "Lumper date", "$132", '<span class="tag live">Calling</span>', "Sam Ortiz on the line"),
    ("LD-1043", "Gary, IN to Memphis, TN", "Redbird Freight", "Dec 15", "5 of 5", "None", "$0", '<span class="tag ok">Ready to bill</span>', "Bill $2,980"),
    ("LD-1045", "Elgin, IL to Columbus, OH", "Northway Lines", "Dec 16", "5 of 5", "None", "$0", '<span class="tag ok">Ready to bill</span>', "Bill $1,860"),
]
trs = "".join(
    f'<tr class="row-link"><td><a href="load.html">{a}</a></td><td>{b}<span class="sub">{c}</span></td><td>{d}</td><td class="num">{e}</td><td>{f}</td><td class="num big">{g}</td><td>{h}</td><td class="muted">{i}</td></tr>'
    for a, b, c, d, e, f, g, h, i in load_rows)
page("loads.html", "Loads, Continuity", "Every load this week with the money held up, its problems and the next step.", "loads", f"""<main class="page">
  <div class="sechead"><h1 style="font-size:var(--text-2xl)">Loads this week</h1><div style="display:flex;gap:var(--space-xs)"><button class="pill soft sm">All 5</button><button class="pill quiet sm">Held 3</button><button class="pill quiet sm">Ready 2</button></div></div>
  <div class="figs">
    <div class="fig"><span>Held up</span><b class="a">$1,284</b><span>on 3 loads</span></div>
    <div class="fig"><span>Ready to bill</span><b>$8,260</b><span>2 full loads plus LD-1042’s clean lines</span></div>
    <div class="fig"><span>Open follow-ups</span><b>4</b><span>1 call live now</span></div>
  </div>
  <div class="scroll"><table class="stack">
    <thead><tr><th>Load</th><th>Lane and carrier</th><th>Delivered</th><th class="num">Documents</th><th>Problems</th><th class="num">Held</th><th>Status</th><th>Next step</th></tr></thead>
    <tbody>{trs}</tbody>
  </table></div>
  <section class="sec"><h2>Other states of this page</h2>
    <div class="empty"><span><b>No loads this week yet.</b> Upload the rate con, POD and receipts for a load and Continuity checks them.</span><a class="pill go sm" href="upload.html">Upload a load</a></div>
    <div class="error"><span><b>Loads did not refresh.</b> The server did not answer in 10 seconds. Your data is safe.</span><button class="pill soft sm">Try again</button></div>
  </section>
  {NOTE}
</main>""")

# ---------- 2. load overview ----------
page("load.html", "LD-1042 overview, Continuity", "One load: the held amount, what blocks billing, its documents and recent activity.", "loads", f"""<div class="app three">
{queue("load.html")}
<main class="main">
  {LHEAD}
  {tabs("load.html")}
  <div style="display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:var(--space-lg)">
    <div class="figs" style="flex-direction:column;gap:var(--space-lg);justify-content:center">
      <div class="fig"><span>Held until the carrier confirms</span><b class="a" style="font-size:4.5rem">$540</b></div>
      <div class="figs"><div class="fig"><span>Ready to bill</span><b style="font-size:var(--text-3xl)">$3,420</b></div><div class="fig"><span>Margin if all confirmed</span><b style="font-size:var(--text-3xl)">$490</b></div></div>
    </div>
    <div class="light" style="min-height:240px"><canvas id="water" aria-hidden="true"></canvas>
      <div class="panel" style="position:absolute;left:var(--space-lg);right:var(--space-lg);bottom:var(--space-lg);max-width:360px;padding:var(--space-md) var(--space-lg);gap:var(--space-2xs)"><div class="callhead"><b style="font-weight:500">6 of 8 checks passed</b><span class="small muted">09:14</span></div><span class="small muted">Linehaul, fuel, POD signature and dates all match.</span></div>
    </div>
  </div>
  <section class="sec"><div class="sechead"><h2>What blocks billing</h2><a class="pill quiet sm" href="lines.html">See every line</a></div>
    <div class="scroll"><table class="stack"><thead><tr><th>Problem</th><th>Found in</th><th>Where it stands</th><th class="num">Amount</th></tr></thead><tbody>
      <tr class="lit"><td>Detention needs the carrier’s OK<span class="sub">POD shows 6 h 05 m at the receiver, 2 h free</span>
        <figure class="quote"><blockquote>“Okay fine, $300 works.”</blockquote><figcaption>Chris Malone on the call at 14:12, ready to apply</figcaption></figure></td><td>POD page 1, rate con page 2</td><td><span class="tag held">Confirmed, apply it</span></td><td class="num big">$300</td></tr>
      <tr><td>Lumper receipt missing<span class="sub">Carrier billed a lumper fee with no receipt</span></td><td>Carrier invoice</td><td><span class="tag">Promised by 17:00</span></td><td class="num big">$240</td></tr>
    </tbody></table></div>
  </section>
  <section class="sec"><h2>Documents</h2>
    <ul class="list">
      <li><a href="docs.html">Rate confirmation</a><span class="muted">2 pages, read from the text layer</span><span class="tag ok">11 fields</span></li>
      <li><a href="docs.html">Proof of delivery</a><span class="muted">1 page, scanned, read with OCR</span><span class="tag ok">6 fields</span></li>
      <li><a href="docs.html">Detention receipt</a><span class="muted">1 page, scanned</span><span class="tag ok">3 fields</span></li>
      <li><a href="docs.html">Load record</a><span class="muted">CSV, 1 row</span><span class="tag ok">7 fields</span></li>
      <li><span>Lumper receipt</span><span class="muted">not uploaded</span><span class="tag held">Missing</span></li>
    </ul>
  </section>
  {NOTE}
</main>
<aside class="side" aria-label="Activity">
  <h2 style="font-size:var(--text-lg)">Activity</h2>
  <ul class="list">
    <li><span>Lumper receipt promised by Chris</span><span class="muted num">14:13</span></li>
    <li><span>Detention confirmed on the call</span><span class="muted num">14:12</span></li>
    <li><span>Call to Chris Malone started</span><span class="muted num">14:10</span></li>
    <li><span>2 problems found by the rules</span><span class="muted num">09:14</span></li>
    <li><span>27 fields read from 4 files</span><span class="muted num">09:14</span></li>
    <li><span>Load uploaded by Maya</span><span class="muted num">09:13</span></li>
  </ul>
  <div class="confirm"><div class="row"><span>Next step</span></div><span class="small">Apply the confirmed $300, then call again at 17:00 if the lumper receipt has not arrived.</span><div style="display:flex;gap:var(--space-xs)"><button class="pill go sm">Apply $300</button><a class="pill soft sm" href="call.html">Open the call</a></div></div>
</aside>
</div>""", script=True)

# ---------- 3. line items (detailed) ----------
lines = [
    ("Linehaul", "Flat", "1", "$3,150.00", "$2,700.00", "$450.00", "Load record, rate con p. 1", '<span class="tag ok">Matched</span>', "“Line Haul Rate: $2,700.00 flat”", "Rate confirmation, page 1, line 9", False),
    ("Fuel surcharge", "Flat", "1", "$270.00", "$230.00", "$40.00", "Load record, rate con p. 1", '<span class="tag ok">Matched</span>', "“Fuel Surcharge: $230.00”", "Rate confirmation, page 1, line 10", False),
    ("Detention", "Hourly, $75", "4 h", "$300.00", "$300.00", "$0.00", "POD p. 1, rate con p. 2", '<span class="tag held">Confirmed, not applied</span>', "“Detention $75.00/hr after 2 hrs free”", "Rate confirmation, page 2, line 14", True),
    ("Lumper", "Pass-through", "1", "$240.00", "$240.00", "$0.00", "Carrier invoice", '<span class="tag held">Receipt missing</span>', "", "", False),
]
ltr = ""
for name, basis, qty, cust, carr, marg, src, st, q, cap, lit in lines:
    cls = ' class="lit"' if lit else ""
    ltr += f'<tr{cls}><td><b style="font-weight:500">{name}</b><span class="sub">{basis}, {qty}. {src}</span></td><td class="num big">{cust}</td><td class="num big">{carr}</td><td class="num">{marg}</td><td>{st}</td></tr>'
    if lit:
        ltr += f'<tr class="lit"><td colspan="5" style="padding-top:0"><figure class="quote" style="margin:0"><blockquote>{q}</blockquote><figcaption>{cap}. Confirmed by Chris Malone on the call at 14:12: “Okay fine, $300 works.”</figcaption></figure></td></tr>'
checks = [
    ("All required documents are here", "Rate con, POD and load record found", "Passed"),
    ("The load was delivered", "POD dated Dec 16, 12:10", "Passed"),
    ("The POD is signed", "Signed by R. Diaz, receiving", "Passed"),
    ("No overage, shortage or damage noted", "POD remarks: none", "Passed"),
    ("Linehaul matches the load record", "$3,150.00 customer, $2,700.00 carrier", "Passed"),
    ("Delivery date matches", "Dec 16 on POD and load record", "Passed"),
    ("Lumper was agreed and has a receipt", "No receipt attached", "Held"),
    ("Detention has evidence and fits the rate con", "6 h 05 m at receiver, 2 h free, confirmed on the call", "Held"),
]
ctr = "".join(f'<li><span>{a}<span class="sub small muted" style="display:block">{b}</span></span><span class="tag {"held" if c == "Held" else "ok"}">{c}</span></li>' for a, b, c in checks)
page("lines.html", "LD-1042 line items, Continuity", "Every invoice and carrier pay line for one load with its source, quote, margin and rule checks.", "loads", f"""<div class="app three">
{queue("lines.html")}
<main class="main">
  {LHEAD}
  {tabs("lines.html")}
  <div class="figs">
    <div class="fig"><span>Customer invoice</span><b>$3,960</b><span>$3,420 ready now</span></div>
    <div class="fig"><span>Carrier pay</span><b>$3,470</b><span>$2,930 ready now</span></div>
    <div class="fig"><span>Margin</span><b>$490</b><span>12.4 percent</span></div>
    <div class="fig"><span>Held</span><b class="a">$540</b><span>2 lines</span></div>
  </div>
  <section class="sec">
    <div class="sechead"><h2>Line items</h2><div style="display:flex;gap:var(--space-2xs)"><button class="pill soft sm">Side by side</button><button class="pill quiet sm">Customer invoice</button><button class="pill quiet sm">Carrier pay</button><button class="pill quiet sm">Add a line</button></div></div>
    <div class="scroll"><table class="stack">
      <thead><tr><th>Line and source</th><th class="num">Bill customer</th><th class="num">Pay carrier</th><th class="num">Margin</th><th>Status</th></tr></thead>
      <tbody>{ltr}</tbody>
      <tfoot><tr><td>Total</td><td class="num big">$3,960.00</td><td class="num big">$3,470.00</td><td class="num">$490.00</td><td></td></tr></tfoot>
    </table></div>
  </section>
  <section class="sec"><div class="sechead"><h2>Rule checks</h2><span class="small muted">The rules decide. The AI only reads the documents.</span></div>
    <ul class="list">{ctr}</ul>
  </section>
  {NOTE}
</main>
<aside class="side" aria-label="Selected line">
  <div class="callhead"><h2 style="font-size:var(--text-lg)">Detention</h2><span class="tag held">Confirmed, not applied</span></div>
  <div class="panel" style="gap:var(--space-sm)">
    <h3 style="font-size:var(--text-md)">How $300 was worked out</h3>
    <dl class="kv"><dt>Arrived at receiver</dt><dd class="num">06:05</dd><dt>Departed</dt><dd class="num">12:10</dd><dt>Time on site</dt><dd class="num">6 h 05 m</dd><dt>Free time, rate con</dt><dd class="num">2 h</dd><dt>Billable, whole hours</dt><dd class="num">4 h</dd><dt>Rate</dt><dd class="num">$75.00 an hour</dd><dt><b style="font-weight:500;color:var(--color-ink)">Amount</b></dt><dd class="num"><b style="font-weight:500">$300.00</b></dd></dl>
  </div>
  <h3 style="font-size:var(--text-md)">Evidence</h3>
  <figure class="quote" style="margin:0"><blockquote>“In 06:05, Out 12:10”</blockquote><figcaption>Proof of delivery, page 1, read by OCR at 96 percent confidence</figcaption></figure>
  <figure class="quote" style="margin:0"><blockquote>“Detention $75.00/hr after 2 hrs free”</blockquote><figcaption>Rate confirmation, page 2, line 14</figcaption></figure>
  <figure class="quote" style="margin:0"><blockquote>“Okay fine, $300 works.”</blockquote><figcaption>Chris Malone, Prairie Line, on the call at 14:12</figcaption></figure>
  <h3 style="font-size:var(--text-md)">History</h3>
  <ul class="list"><li><span>Read from POD</span><span class="muted num">09:14</span></li><li><span>Held by the detention rule</span><span class="muted num">09:14</span></li><li><span>Confirmed on the call</span><span class="muted num">14:12</span></li></ul>
  <div style="display:flex;gap:var(--space-xs);flex-wrap:wrap"><button class="pill go sm">Apply $300</button><button class="pill soft sm">Edit amount</button><button class="pill quiet sm">Mark disputed</button></div>
</aside>
</div>""")

# ---------- 4. documents ----------
page("docs.html", "LD-1042 documents, Continuity", "A document page with every field Continuity read highlighted, beside the list of fields and how sure it is of each.", "loads", f"""<div class="app three">
{queue("docs.html")}
<main class="main">
  {LHEAD}
  {tabs("docs.html")}
  <div style="display:flex;gap:var(--space-2xs);flex-wrap:wrap"><button class="pill soft sm">Rate confirmation</button><button class="pill quiet sm">Proof of delivery</button><button class="pill quiet sm">Detention receipt</button><button class="pill quiet sm">Load record</button></div>
  <div class="panel" style="max-width:680px;padding:var(--space-xl);gap:var(--space-sm);font-size:var(--text-sm)">
    <div class="callhead"><b style="font-family:var(--font-display);font-size:var(--text-xl);font-weight:400">Lakeside Logistics, carrier rate confirmation</b><span class="muted">Page 1 of 2</span></div>
    <span class="muted">Load LD-1042, issued Dec 12</span>
    <dl class="kv" style="margin-top:var(--space-md)">
      <dt>Carrier</dt><dd><mark style="background:var(--color-accent-soft);color:inherit;padding:0 var(--space-2xs);border-radius:4px">Prairie Line Carriers, MC 884213</mark></dd>
      <dt>Dispatcher</dt><dd><mark style="background:var(--color-accent-soft);color:inherit;padding:0 var(--space-2xs);border-radius:4px">Chris Malone, (555) 010-4477</mark></dd>
      <dt>Pickup</dt><dd><mark style="background:var(--color-accent-soft);color:inherit;padding:0 var(--space-2xs);border-radius:4px">Joliet, IL, Dec 15, 07:00</mark></dd>
      <dt>Delivery</dt><dd><mark style="background:var(--color-accent-soft);color:inherit;padding:0 var(--space-2xs);border-radius:4px">Dallas, TX, Dec 16, 06:00</mark></dd>
      <dt>Equipment</dt><dd>53 ft dry van, 42,180 lb</dd>
      <dt>Line Haul Rate</dt><dd><mark style="background:var(--color-accent-soft);color:inherit;padding:0 var(--space-2xs);border-radius:4px">$2,700.00 flat</mark></dd>
      <dt>Fuel Surcharge</dt><dd><mark style="background:var(--color-accent-soft);color:inherit;padding:0 var(--space-2xs);border-radius:4px">$230.00</mark></dd>
      <dt>Lumper</dt><dd>Not included</dd>
    </dl>
    <p class="muted" style="margin-top:var(--space-md)">Accessorials on page 2. Carrier must send a signed POD within 48 hours of delivery.</p>
  </div>
  {NOTE}
</main>
<aside class="side" aria-label="Fields read">
  <h2 style="font-size:var(--text-lg)">11 fields read</h2>
  <dl class="kv"><dt>Read with</dt><dd>Text layer, 0.4 s</dd><dt>Freight document</dt><dd>Yes, 97 percent sure</dd><dt>Pages</dt><dd>2</dd></dl>
  <div class="scroll"><table class="stack"><thead><tr><th>Field</th><th>Value</th><th class="num">Sure</th></tr></thead><tbody>
    <tr><td>Carrier</td><td>Prairie Line Carriers</td><td class="num">99</td></tr>
    <tr><td>MC number</td><td>884213</td><td class="num">99</td></tr>
    <tr><td>Dispatcher</td><td>Chris Malone</td><td class="num">98</td></tr>
    <tr><td>Phone</td><td>(555) 010-4477</td><td class="num">98</td></tr>
    <tr><td>Pickup</td><td>Joliet, Dec 15</td><td class="num">97</td></tr>
    <tr><td>Delivery</td><td>Dallas, Dec 16</td><td class="num">97</td></tr>
    <tr><td>Linehaul</td><td>$2,700.00</td><td class="num">99</td></tr>
    <tr><td>Fuel</td><td>$230.00</td><td class="num">99</td></tr>
    <tr class="lit"><td>Detention</td><td>$75/h after 2 h</td><td class="num">94</td></tr>
    <tr><td>Lumper</td><td>Not included</td><td class="num">91</td></tr>
  </tbody></table></div>
  <span class="small muted">Every value is checked against a quote that exists in the file. Click a row to see it on the page.</span>
</aside>
</div>""")

# ---------- 5. upload ----------
files = [
    ("rate_con_LD-1048.pdf", "Rate confirmation", "Text layer", "100", "11 fields", "Done"),
    ("pod_LD-1048.jpg", "Proof of delivery", "OCR on the scan", "100", "6 fields", "Done"),
    ("detention_receipt.pdf", "Detention receipt", "OCR on the scan", "62", "reading page 1", "Reading"),
    ("loads_export.csv", "Load record", "Spreadsheet", "100", "7 fields", "Done"),
]
ftr = "".join(f'<li style="display:grid;grid-template-columns:minmax(0,1.4fr) minmax(0,1fr) minmax(0,1fr) 120px;gap:var(--space-md);align-items:center"><span><b style="font-weight:500">{a}</b><span class="sub small muted" style="display:block">{b}</span></span><span class="muted">{c}</span><span><span style="display:block;height:4px;border-radius:2px;background:var(--color-paper-3)"><span style="display:block;height:4px;border-radius:2px;width:{d}%;background:var(--color-accent)"></span></span><span class="small muted">{e}</span></span><span class="tag {"ok" if f == "Done" else "held"}" style="justify-self:end">{f}</span></li>' for a, b, c, d, e, f in files)
page("upload.html", "Upload a load, Continuity", "Drop a load's documents; each file is sorted, read and checked, with progress and errors shown per file.", "loads", f"""<main class="page" style="max-width:960px">
  <div><h1 style="font-size:var(--text-2xl)">Upload a load</h1><p class="muted" style="margin-top:var(--space-2xs)">Drop the rate con, POD, receipts and your load export. Continuity sorts and reads them.</p></div>
  <label class="light" style="min-height:180px;display:flex;align-items:center;justify-content:center;cursor:pointer"><canvas id="water" aria-hidden="true"></canvas>
    <span class="panel" style="position:relative;padding:var(--space-md) var(--space-lg);flex-direction:row;align-items:center;gap:var(--space-md)"><span>Drop files here, or</span><span class="pill go sm">Choose files</span></span>
    <input type="file" multiple class="visually-hidden">
  </label>
  <section class="sec"><div class="sechead"><h2>LD-1048, 5 files</h2><span class="small muted">PDF, JPG, PNG, CSV or XLSX</span></div>
    <ul class="list">{ftr}
      <li style="display:grid;grid-template-columns:minmax(0,1.4fr) minmax(0,2fr) 120px;gap:var(--space-md);align-items:center"><span><b style="font-weight:500">IMG_2207.jpg</b><span class="sub small muted" style="display:block">Probably a lumper receipt</span></span><span class="error" style="padding:var(--space-xs) var(--space-md)">The photo is too dark to read. Take it again in better light.</span><button class="pill soft sm" style="justify-self:end">Replace</button></li>
    </ul>
  </section>
  <section class="sec"><h2>Left out</h2><ul class="list"><li><span>holiday_schedule.pdf<span class="sub small muted" style="display:block">Not a freight document, 4 percent sure it is</span></span><button class="pill quiet sm">Include anyway</button></li></ul></section>
  <div style="display:flex;gap:var(--space-xs)"><button class="pill go" disabled>Check the load</button><span class="small muted" style="align-self:center">Ready when all files are read</span></div>
  {NOTE}
</main>""", script=True)

# ---------- 6. follow-ups ----------
tasks = [
    ("LD-1046", "Lumper date does not match", "Sam Ortiz, Prairie Line", "$132", '<span class="tag live">Calling</span>', "now", "call.html"),
    ("LD-1042", "Lumper receipt", "Chris Malone, Prairie Line", "$240", '<span class="tag">Waiting on document</span>', "promised by 17:00", "call.html"),
    ("LD-1044", "Detention hours disputed", "Dana Ruiz, Kessler Haul", "$372", '<span class="tag person">Needs a person</span>', "claims 7 h, POD shows 4 h", "call.html"),
    ("LD-1044", "Lumper over the cap", "Dana Ruiz, Kessler Haul", "$240", '<span class="tag">Call again</span>', "no answer, retry 15:30", "call.html"),
]
ttr = "".join(f'<tr class="row-link"><td><a href="{g}">{a}</a></td><td>{b}</td><td>{c}</td><td class="num big">{d}</td><td>{e}</td><td class="muted">{f}</td></tr>' for a, b, c, d, e, f, g in tasks)
page("followups.html", "Follow-ups, Continuity", "Every chase task: who to call, for what amount, and where each one stands.", "followups", f"""<main class="page">
  <div class="sechead"><h1 style="font-size:var(--text-2xl)">Follow-ups</h1><button class="pill go sm">Call all open</button></div>
  <nav class="tabs" style="margin-top:0" aria-label="Task status"><a href="#" aria-current="page">Open 4</a><a href="#">Calling 1</a><a href="#">Waiting 1</a><a href="#">Needs a person 1</a><a href="#">Resolved 12</a></nav>
  <div class="scroll"><table class="stack">
    <thead><tr><th>Load</th><th>What we need</th><th>Who</th><th class="num">Amount</th><th>Status</th><th>Detail</th></tr></thead>
    <tbody>{ttr}</tbody>
  </table></div>
  <section class="sec"><h2>Resolved today</h2>
    <ul class="list">
      <li><span>LD-1042 detention, $300<span class="sub small muted" style="display:block">“Okay fine, $300 works.” Chris Malone, 14:12</span></span><span class="tag ok">Detention accepted</span></li>
      <li><span>LD-1043 signed POD<span class="sub small muted" style="display:block">“I just emailed it to billing.” Ana Lee, 11:05</span></span><span class="tag ok">POD sent</span></li>
    </ul>
  </section>
  <section class="sec"><h2>Other states of this page</h2>
    <div class="empty"><span><b>Nothing to chase.</b> Every load has the evidence it needs. New problems appear here when you upload a load.</span><a class="pill soft sm" href="upload.html">Upload a load</a></div>
  </section>
  {NOTE}
</main>""")

# ---------- 7. live call ----------
page("call.html", "Live call, Continuity", "A follow-up call in progress: the transcript, the confirmation it captured, what is left to ask and the call controls.", "followups", f"""<div class="app three">
{queue("call.html")}
<main class="main">
  <div class="lhead"><div><h1>Call with Chris Malone</h1><p>Prairie Line Carriers, (555) 010-4477, about LD-1042</p></div><div style="display:flex;gap:var(--space-xs);align-items:center"><span class="tag live num">Live 01:42</span><button class="pill soft sm">Take over</button><button class="pill go sm">End call</button></div></div>
  <div class="turns" style="max-width:720px">
    <div class="turn"><span class="who">Assistant</span>Hi, this is an AI assistant calling for Lakeside Logistics about load LD-1042. Is this Chris?</div>
    <div class="turn them"><span class="who">Chris</span>Yeah, this is Chris.</div>
    <div class="turn"><span class="who">Assistant</span>Thanks. The POD shows six hours and five minutes at the receiver in Dallas. Two hours are free, then $75 an hour, so $300 in detention. Can you confirm that?</div>
    <div class="turn them"><span class="who">Chris</span>Let me check. Okay fine, $300 works.</div>
    <div class="turn"><span class="who">Assistant</span>Got it, $300 confirmed. One more thing: your invoice has a $240 lumper fee, but no receipt. Can you send it?</div>
    <div class="turn them"><span class="who">Chris</span>I’ll send you the lumper receipt today.</div>
  </div>
  {NOTE}
</main>
<aside class="side" aria-label="Call outcome">
  <h2 style="font-size:var(--text-lg)">Captured on this call</h2>
  <div class="confirm"><div class="row"><span>Detention accepted</span><span class="num">$300.00</span></div><blockquote>“Okay fine, $300 works.” at 01:38</blockquote><span class="small muted">Quote found in Chris’s turn. Amount matches the rule.</span><div style="display:flex;gap:var(--space-xs)"><button class="pill go sm">Apply to invoice</button><button class="pill quiet sm">Reject</button></div></div>
  <div class="confirm"><div class="row"><span>Receipt will be sent</span><span class="num">$240.00</span></div><blockquote>“I’ll send you the lumper receipt today.” at 01:55</blockquote><span class="small muted">Waits for the file. Calls again at 17:00 if it has not arrived.</span></div>
  <h3 style="font-size:var(--text-md)">What the assistant knows</h3>
  <dl class="kv"><dt>POD times</dt><dd class="num">06:05 to 12:10</dd><dt>Free time</dt><dd>2 h</dd><dt>Rate</dt><dd>$75 an hour</dd><dt>Can accept</dt><dd>Detention, receipt promise</dd></dl>
  <div style="display:flex;gap:var(--space-xs);flex-wrap:wrap"><button class="pill soft sm">Schedule callback</button><button class="pill soft sm">Send to a person</button></div>
</aside>
</div>""")

# ---------- 8. audit packet ----------
sheet = 'style="background:var(--color-light);border-radius:6px;box-shadow:var(--shadow-card);aspect-ratio:8.5/11;padding:var(--space-md);font-size:var(--text-xs);display:flex;flex-direction:column;gap:var(--space-2xs);overflow:hidden"'
page("packet.html", "LD-1042 audit packet, Continuity", "Preview of the audit packet for one load: summary, invoice and every piece of evidence, before sending it to the customer.", "packets", f"""<div class="app three">
{queue("packet.html")}
<main class="main">
  {LHEAD}
  {tabs("packet.html")}
  <div class="sechead"><h2>Packet preview, 7 pages</h2><span class="small muted">Rebuilt at 14:12 after the call</span></div>
  <div style="display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:var(--space-lg)">
    <div {sheet}><b style="font-family:var(--font-display);font-size:var(--text-md);font-weight:400">LD-1042 audit</b><span>Joliet, IL to Dallas, TX</span><span class="muted">Hartwell Foods</span><span style="margin-top:auto">Total $3,960.00</span><span class="muted">8 checks, 2 confirmed by call</span></div>
    <div {sheet}><b style="font-weight:500">Invoice</b><span>Linehaul $3,150.00</span><span>Fuel $270.00</span><span>Detention $300.00</span><span>Lumper $240.00</span><span style="margin-top:auto;font-weight:500">$3,960.00</span></div>
    <div {sheet}><b style="font-weight:500">Detention evidence</b><span>POD in 06:05, out 12:10</span><span>Rate con $75/h, 2 h free</span><span class="muted" style="margin-top:auto">“Okay fine, $300 works.” Chris Malone, Dec 19, 14:12</span></div>
    <div {sheet}><b style="font-weight:500">Proof of delivery</b><span class="muted">Scan, page 1</span><span style="flex:1;border-radius:4px;background:var(--color-paper-3)"></span></div>
  </div>
  <span class="small muted">Then the rate confirmation (2 pages) and the call transcript.</span>
  {NOTE}
</main>
<aside class="side" aria-label="Send">
  <h2 style="font-size:var(--text-lg)">Send to Hartwell Foods</h2>
  <ul class="list"><li><span>Summary and invoice</span><span class="tag ok">Included</span></li><li><span>Rate confirmation</span><span class="tag ok">Included</span></li><li><span>POD scan</span><span class="tag ok">Included</span></li><li><span>Detention call transcript</span><span class="tag ok">Included</span></li><li><span>Lumper receipt</span><span class="tag held">Waiting</span></li></ul>
  <label class="small muted" for="to">Send to</label>
  <input id="to" class="search" style="width:100%" value="ap@hartwellfoods.example">
  <button class="pill go" disabled>Send packet</button>
  <span class="small muted">Sending opens once the lumper receipt arrives, or send now without the lumper line.</span>
  <button class="pill soft">Send without lumper, $3,720</button>
  <button class="pill quiet">Download PDF</button>
</aside>
</div>""")

print("ok")
