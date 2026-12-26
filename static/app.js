"use strict";
const $ = (id) => document.getElementById(id);
const money = (n) => new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR" }).format(n);
let meta = { categories: [], rules: [], imports: [] };
let token = null;

// Text is always set with textContent, so statement contents can never run as HTML.
function el(tag, text, attrs = {}) {
  const node = document.createElement(tag);
  if (text !== undefined && text !== null) node.textContent = text;
  Object.assign(node, attrs);
  return node;
}
function row(...cells) {
  const tr = el("tr");
  cells.forEach((c) => {
    const td = c instanceof HTMLTableCellElement ? c : el("td");
    if (td !== c) td.append(c);
    tr.append(td);
  });
  return tr;
}
const amountCell = (t) =>
  el("td", (t.direction === "credit" ? "+ " : "") + money(t.amount), { className: "num " + t.direction });

async function api(path, options = {}) {
  const response = await fetch(path, options);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error);
  return data;
}
const post = (path, body) =>
  api(path, { method: "POST", headers: { "X-Wallet": "1" }, body: JSON.stringify(body) });
const say = (text) => { $("message").textContent = text; };

function options(select, items, first) {
  const current = select.value;
  select.replaceChildren();
  if (first) select.append(el("option", first, { value: "" }));
  items.forEach((i) => select.append(el("option", i, { value: i })));
  if ([...select.options].some((o) => o.value === current)) select.value = current;
}

function show(tab) {
  document.querySelectorAll("section").forEach((s) => { s.hidden = s.id !== tab; });
  document.querySelectorAll("nav button").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
  $("monthPick").hidden = !["dashboard", "transactions"].includes(tab);
}

async function loadSummary() {
  const s = await api("/api/summary?month=" + $("month").value);
  options($("month"), s.months, "All time");
  $("spent").textContent = money(s.totals.spent);
  $("invested").textContent = money(s.totals.invested);
  $("income").textContent = money(s.totals.income);
  $("uncategorized").textContent = s.uncategorized;
  $("note").textContent = "Transfers and credit card bill payments are left out. Refunds reduce spend." +
    (s.totals.unsorted_credits ? ` ${money(s.totals.unsorted_credits)} of uncategorized money received is not counted yet.` : "");
  const max = Math.max(1, ...s.categories.map((c) => c.amount));
  $("categories").replaceChildren(...s.categories.map((c) => {
    const line = el("button", null, { className: "catline", title: "Show these transactions" });
    const fill = el("i");
    fill.style.width = Math.max(0, (c.amount / max) * 100) + "%";
    const track = el("span", null, { className: "track" });
    track.append(fill);
    line.append(el("span", c.name), track, el("span", money(c.amount), { className: "num" }));
    line.onclick = () => { $("filter").value = c.name; show("transactions"); run(loadRows); };
    return line;
  }));
  if (!s.categories.length) $("categories").append(el("p", "Nothing yet. Start on the Upload tab."));
  $("monthly").replaceChildren(...s.monthly.slice().reverse().map((m) =>
    row(m.month, ...["spent", "invested", "income"].map((k) => el("td", money(m[k]), { className: "num" })))));
}

async function loadRows() {
  const query = new URLSearchParams({ month: $("month").value, category: $("filter").value, search: $("search").value });
  const list = await api("/api/transactions?" + query);
  $("rows").replaceChildren(...list.map((t) => {
    const select = el("select", null, { ariaLabel: "Category" });
    options(select, meta.categories);
    select.value = t.category;
    select.onchange = () => run(async () => {
      await post("/api/category", { id: t.id, category: select.value });
      const keyword = prompt("Apply to similar transactions too? Keep the shop name or UPI ID below, or press Cancel for only this one.", t.description);
      if (keyword) await post("/api/rule", { keyword, category: select.value });
      say("Category updated.");
      await refresh();
    });
    const actions = el("span");
    actions.append(select);
    if (t.import_id === null) {
      const remove = el("button", "Delete", { type: "button" });
      remove.onclick = () => run(async () => {
        if (!confirm(`Delete "${t.description}" (${money(t.amount)})?`)) return;
        await post("/api/transaction/delete", { id: t.id });
        say("Entry deleted.");
        await refresh();
      });
      actions.append(" ", remove);
    }
    return row(t.date, t.description, t.account, amountCell(t), actions);
  }));
}

async function loadMeta() {
  meta = await api("/api/meta");
  options($("filter"), meta.categories, "All categories");
  options($("ruleCategory"), meta.categories);
  options($("cashCategory"), meta.categories);
  $("ruleRows").replaceChildren(...meta.rules.map((r) => {
    const remove = el("button", "Delete");
    remove.onclick = () => run(async () => { await post("/api/rule/delete", { id: r.id }); await refresh(); });
    return row(r.keyword, r.category, remove);
  }));
  $("imports").replaceChildren(...meta.imports.map((i) => {
    const undo = el("button", "Remove");
    undo.onclick = () => run(async () => {
      if (!confirm(`Remove ${i.count} transactions imported from ${i.filename}?`)) return;
      await post("/api/import/delete", { id: i.id });
      await refresh();
    });
    return row(i.filename, i.account, i.created, el("td", i.count, { className: "num" }), undo);
  }));
}

async function refresh() { await loadMeta(); await loadSummary(); await loadRows(); }
async function run(task) { try { await task(); } catch (e) { say(e.message); } }

$("uploadForm").onsubmit = (event) => {
  event.preventDefault();
  run(async () => {
    say("Reading the file…");
    $("preview").hidden = true;
    const file = $("file").files[0];
    const query = new URLSearchParams({ filename: file.name, account: $("account").value });
    const result = await api("/api/preview?" + query, {
      method: "POST", body: file,
      headers: { "X-Wallet": "1", "X-Pdf-Password": encodeURIComponent($("password").value) },
    });
    token = result.token;
    $("password").value = "";
    const sum = (d) => result.rows.filter((r) => r.direction === d).reduce((a, r) => a + r.amount, 0);
    const dupes = result.rows.filter((r) => r.duplicate).length;
    $("previewInfo").textContent = `${result.rows.length} transactions found: ${money(sum("debit"))} out, ` +
      `${money(sum("credit"))} in, ${dupes} already saved. Check these totals against your statement before saving.`;
    $("previewRows").replaceChildren(...result.rows.map((t) => {
      const tr = row(t.date, t.description, amountCell(t), t.duplicate ? "Already saved" : t.category);
      tr.classList.toggle("dupe", t.duplicate);
      return tr;
    }));
    $("preview").hidden = false;
    say("");
  });
};
$("confirm").onclick = () => run(async () => {
  const result = await post("/api/confirm", { token });
  $("preview").hidden = true;
  $("uploadForm").reset();
  say(`Saved ${result.added} transactions, skipped ${result.skipped} duplicates.`);
  await refresh();
});
const today = () => new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10);
$("cashDate").value = today();
$("cashForm").onsubmit = (event) => {
  event.preventDefault();
  run(async () => {
    await post("/api/transaction", { date: $("cashDate").value, description: $("cashText").value,
      amount: $("cashAmount").value, category: $("cashCategory").value });
    $("cashText").value = "";
    $("cashAmount").value = "";
    say("Entry added.");
    await refresh();
  });
};
$("ruleForm").onsubmit = (event) => {
  event.preventDefault();
  run(async () => {
    await post("/api/rule", { keyword: $("keyword").value, category: $("ruleCategory").value });
    $("keyword").value = "";
    await refresh();
  });
};
document.querySelectorAll("nav button").forEach((b) => { b.onclick = () => { say(""); show(b.dataset.tab); }; });
$("month").onchange = () => run(refresh);
$("filter").onchange = () => run(loadRows);
$("search").oninput = () => run(loadRows);

show("overview");
run(refresh);
