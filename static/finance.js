"use strict";
// Screens built from the imported workbook. Uses the helpers in app.js.
let finance = {};
const short = (n) => {
  const a = Math.abs(n), sign = n < 0 ? "-" : "";
  if (a >= 1e7) return sign + "₹" + (a / 1e7).toFixed(2) + " Cr";
  if (a >= 1e5) return sign + "₹" + (a / 1e5).toFixed(2) + " L";
  return sign + "₹" + Math.round(a).toLocaleString("en-IN");
};
const whole = (n) => (n < 0 ? "-" : "") + "₹" + Math.round(Math.abs(n)).toLocaleString("en-IN");
const monthName = (ym) => new Date(ym + "-01T00:00:00").toLocaleString("en-IN", { month: "short", year: "2-digit" });
const now = new Date();
const thisMonth = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`;
const sum = (list) => list.reduce((a, b) => a + b, 0);

function tiles(id, list) {
  $(id).replaceChildren(...list.filter((t) => t[1] !== null && t[1] !== undefined).map(([label, value, hint]) => {
    const box = el("div");
    box.append(el("span", label), el("strong", short(value), { title: whole(value) }));
    if (hint) box.append(el("small", hint));
    return box;
  }));
}

function svg(tag, attrs, parent) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  Object.entries(attrs).forEach(([k, v]) => node.setAttribute(k, v));
  if (parent) parent.append(node);
  return node;
}

function cashChart() {
  const data = finance.years.flatMap((y) => y.months.map((m, i) => ({ month: m, ...y.totals[i] })))
    .filter((d) => d.income || d.out);
  const width = Math.max(640, data.length * 44 + 60), height = 240, base = 210;
  const max = Math.max(1, ...data.map((d) => Math.max(d.income, d.out)));
  const root = svg("svg", { width, height, role: "img", "aria-label": "Monthly income and outgoings" });
  [0, 0.5, 1].forEach((f) => {
    const y = base - f * 190;
    svg("line", { x1: 55, x2: width, y1: y, y2: y, class: "gridline" }, root);
    svg("text", { x: 50, y: y + 4, "text-anchor": "end" }, root).textContent = short(max * f).replace(".00", "");
  });
  data.forEach((d, i) => {
    const x = 62 + i * 44;
    const group = svg("g", { class: d.month > thisMonth ? "future hit" : "hit", tabindex: 0 }, root);
    svg("rect", { x: x - 4, y: 10, width: 40, height: 200, class: "area" }, group);
    [d.income, d.out].forEach((v, k) => {
      const h = Math.max(0, (v / max) * 190);
      svg("rect", { x: x + k * 18, y: base - h, width: 16, height: h, rx: 3, class: "k" + k }, group);
    });
    svg("text", { x: x + 17, y: 228, "text-anchor": "middle" }, group).textContent = monthName(d.month);
    const detail = `${monthName(d.month)}: income ${whole(d.income)}, outgoings ${whole(d.out)}, ${d.savings < 0 ? "shortfall" : "left over"} ${whole(Math.abs(d.savings))}`;
    svg("title", {}, group).textContent = detail;
    group.onclick = group.onfocus = () => { $("chartDetail").textContent = detail; };
  });
  $("cashChart").replaceChildren(root);
  $("cashChart").scrollLeft = width;
}

function bars(id, list) {
  const max = Math.max(1, ...list.map((x) => x.amount));
  $(id).replaceChildren(...list.map((x) => {
    const fill = el("i");
    fill.style.width = (x.amount / max) * 100 + "%";
    const track = el("span", null, { className: "track" });
    track.append(fill);
    const line = el("div", null, { className: "catline" });
    line.append(el("span", x.name), track, el("span", whole(x.amount), { className: "num" }));
    return line;
  }));
}

function table(id, head, body) {
  const header = el("tr");
  head.forEach((h, i) => header.append(el("th", h, { className: i ? "num" : "" })));
  $(id).replaceChildren(header, ...body.map((cells) => {
    const tr = el("tr");
    cells.forEach((c, i) => tr.append(el("td", c, { className: i ? "num" : "" })));
    return tr;
  }));
}

function overview() {
  const f = finance.flow, total = sum(finance.assets.map((a) => a.value));
  tiles("heroTiles", [["Investment holdings", total || null], ["Monthly income", f.income, "Planned"],
    ["Monthly commitments", f.commitments, "Planned"], ["Active SIPs", f.sips, "Per month"],
    ["Surplus", f.surplus, "Before other savings"], ["Unallocated", f.unallocated, "After all savings"]]);
  cashChart();
  const assets = finance.assets.slice().sort((a, b) => b.value - a.value);
  $("assetBar").replaceChildren(...assets.map((a, i) => {
    const part = el("i", null, { className: "k" + (i % 8), title: `${a.name}: ${whole(a.value)}` });
    part.style.flexGrow = a.value;
    return part;
  }));
  table("assetTable", ["Asset", "Value", "Share"], assets.map((a) => [a.name, whole(a.value), Math.round((a.value / total) * 100) + "%"]));
  [...$("assetTable").rows].slice(1).forEach((r, i) => r.cells[0].prepend(el("span", null, { className: "key k" + (i % 8) })));
  bars("planBars", finance.monthly_plan.slice().sort((a, b) => b.amount - a.amount));
  $("checks").hidden = !finance.warnings.length;
  $("checks").querySelector("ul").replaceChildren(...finance.warnings.map((w) => el("li", w)));
}

const GROUPS = [["income", "Income"], ["commitments", "EMI and investments"], ["expenses", "Expenses"],
  ["cards", "Credit card payments"], ["yearly", "Yearly payments"]];

function budget() {
  const y = finance.years.find((x) => x.name === $("year").value);
  if (!y) return;
  const upto = y.months.map((m) => m <= thisMonth);
  const soFar = (values) => sum(values.filter((_, i) => upto[i]));
  const count = upto.filter(Boolean).length;
  const income = soFar(y.totals.map((t) => t.income)), out = soFar(y.totals.map((t) => t.out));
  tiles("yearTiles", [["Income to date", income, `${count} months`], ["Outgoings to date", out],
    [income - out < 0 ? "Shortfall to date" : "Left over to date", income - out],
    ["Average monthly outgoings", count ? out / count : 0]]);
  const rows = [];
  const line = (name, values, kind) => {
    const tr = el("tr", null, { className: kind || "" });
    tr.append(el("th", name));
    values.forEach((v, i) => tr.append(el("td", v ? Math.round(v).toLocaleString("en-IN") : "–",
      { className: "num" + (upto[i] ? "" : " future") + (v < 0 ? " negative" : "") })));
    tr.append(el("td", Math.round(soFar(values)).toLocaleString("en-IN"), { className: "num strong" }));
    rows.push(tr);
  };
  const head = el("tr");
  ["₹", ...y.months.map(monthName), "To date"].forEach((h, i) => head.append(el("th", h, { className: i ? "num" : "" })));
  rows.push(head);
  GROUPS.forEach(([key, title]) => {
    const items = y.items.filter((x) => x.group === key);
    if (!items.length) return;
    line(title, y.months.map((_, i) => sum(items.map((x) => x.values[i]))), "group");
    items.forEach((x) => line(x.name, x.values));
  });
  line("Left over", y.totals.map((t) => t.savings), "group");
  $("budgetTable").replaceChildren(...rows);
}

function goals() {
  const e = finance.emergency, c = finance.corpus;
  tiles("goalTiles", [["Emergency fund target", e.target, e.balance === null ? "Balance not entered in sheet" : `${whole(e.balance)} set aside`],
    ["First corpus target", c.target, c.allocated === null ? "Allocation not entered in sheet" : `${whole(c.allocated)} allocated`]]);
  const names = ["Retirement", "Education", "Marriage"];
  table("sipTable", ["Fund", "Monthly", ...names], finance.sips.map((s) =>
    [s.fund, whole(s.amount), ...names.map((g) => s.goals[g] ? whole(s.goals[g]) : "–")]));
  $("milestones").replaceChildren(...finance.milestones.map((m) => {
    const box = el("div", null, { className: "milestone" });
    box.append(el("b", m.name), el("span", short(m.target) + (m.year ? ` by ${m.year}` : ""), { className: "num" }));
    if (m.assigned !== null) {
      const bar = el("progress", null, { max: m.target, value: m.assigned });
      box.append(bar, el("small", whole(m.assigned) + " assigned"));
    }
    box.append(el("small", m.note));
    return box;
  }));
  table("cardTable", ["Card", "Limit", "30% of limit"], finance.cards.map((x) => [x.name, whole(x.limit), whole(x.limit * 0.3)]));
  table("oldSips", ["Fund", "Monthly"], finance.old_sips.map((s) => [s.fund, whole(s.amount)]));
}

async function loadFinance() {
  finance = await api("/api/finance");
  const has = Boolean(finance.filename);
  document.querySelectorAll(".empty").forEach((n) => { n.hidden = has; });
  document.querySelectorAll(".content").forEach((n) => { n.hidden = !has; });
  $("forget").hidden = !has;
  if (!has) return;
  const names = finance.years.map((y) => y.name);
  const first = !$("year").value;
  options($("year"), names);
  if (first && names.length) $("year").value = names[names.length - 1];
  overview(); budget(); goals();
}

$("year").onchange = budget;
$("workbookForm").onsubmit = (event) => {
  event.preventDefault();
  run(async () => {
    const file = $("workbook").files[0];
    say("Reading the workbook…");
    await api("/api/finance/import?" + new URLSearchParams({ filename: file.name }),
      { method: "POST", body: file, headers: { "X-Wallet": "1" } });
    $("workbookForm").reset();
    await loadFinance();
    say("Workbook imported.");
    show("overview");
    cashChart();
  });
};
$("forget").onclick = () => run(async () => {
  if (!confirm("Remove the imported workbook data from this app? Your Excel file is not touched.")) return;
  await post("/api/finance/delete", {});
  await loadFinance();
});
run(loadFinance);
