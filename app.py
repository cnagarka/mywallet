#!/usr/bin/env python3
"""Personal wallet: local web app. Makes no outbound network connections."""
import csv
import hashlib
import io
import json
import math
import os
import secrets
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import importer
import workbook
from categories import CATEGORIES, NEUTRAL, categorize

ROOT = Path(__file__).parent
DATA = Path(os.environ.get("WALLET_DATA", ROOT / "data"))
HOST = os.environ.get("WALLET_HOST", "127.0.0.1")  # loopback only by default
PORT = int(os.environ.get("WALLET_PORT", "8765"))
MAX_UPLOAD = 20 * 1024 * 1024
PENDING = {}  # previews waiting for confirmation

SCHEMA = """
CREATE TABLE IF NOT EXISTS imports(id INTEGER PRIMARY KEY, filename TEXT, account TEXT,
  created TEXT DEFAULT (datetime('now','localtime')));
CREATE TABLE IF NOT EXISTS txns(id INTEGER PRIMARY KEY, date TEXT, description TEXT,
  amount REAL, direction TEXT, category TEXT, account TEXT, manual INTEGER DEFAULT 0,
  import_id INTEGER, fingerprint TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS finance(id INTEGER PRIMARY KEY, filename TEXT, data TEXT,
  created TEXT DEFAULT (datetime('now','localtime')));
CREATE TABLE IF NOT EXISTS rules(id INTEGER PRIMARY KEY, keyword TEXT UNIQUE, category TEXT);
"""


def db():
    DATA.mkdir(parents=True, exist_ok=True, mode=0o700)
    con = sqlite3.connect(DATA / "wallet.db", timeout=10)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


def user_rules(con):
    return [(r["keyword"], r["category"]) for r in con.execute("SELECT * FROM rules")]


def fingerprints(account, rows):
    """Same row in overlapping statements gets the same key; true repeats in one file do not."""
    seen = Counter()
    for row in rows:
        desc = " ".join(row["description"].lower().split())
        key = f'{account.lower()}|{row["date"]}|{desc}|{row["amount"]:.2f}|{row["direction"]}'
        seen[key] += 1
        row["fingerprint"] = hashlib.sha256(f"{key}|{seen[key]}".encode()).hexdigest()


def preview(con, filename, account, data, password):
    rows = importer.parse(filename, data, password)
    fingerprints(account, rows)
    rules = user_rules(con)
    for row in rows:
        row["category"] = categorize(row["description"], row["direction"], rules)
        row["duplicate"] = bool(con.execute("SELECT 1 FROM txns WHERE fingerprint=?",
                                            (row["fingerprint"],)).fetchone())
    token = secrets.token_hex(8)
    PENDING.clear()
    PENDING[token] = (filename, account, rows)
    public = [{k: v for k, v in r.items() if k != "fingerprint"} for r in rows]
    return {"token": token, "rows": public}


def confirm(con, token):
    if token not in PENDING:
        raise ValueError("Preview expired. Upload the file again.")
    filename, account, rows = PENDING.pop(token)
    import_id = con.execute("INSERT INTO imports(filename, account) VALUES(?,?)",
                            (filename, account)).lastrowid
    added = 0
    for r in rows:
        added += con.execute(
            "INSERT OR IGNORE INTO txns(date, description, amount, direction, category,"
            " account, import_id, fingerprint) VALUES(?,?,?,?,?,?,?,?)",
            (r["date"], r["description"], r["amount"], r["direction"], r["category"],
             account, import_id, r["fingerprint"])).rowcount
    if not added:
        con.execute("DELETE FROM imports WHERE id=?", (import_id,))
    return {"added": added, "skipped": len(rows) - added}


def recategorize(con):
    """Re-apply rules to everything you have not set by hand."""
    rules = user_rules(con)
    for t in con.execute("SELECT * FROM txns WHERE manual=0").fetchall():
        con.execute("UPDATE txns SET category=? WHERE id=?",
                    (categorize(t["description"], t["direction"], rules), t["id"]))


def net(row):
    """Spend: debits minus refunds. Income: credits minus reversals."""
    sign = 1 if row["direction"] == "debit" else -1
    return -sign * row["amount"] if row["category"] == "Income" else sign * row["amount"]


def summary(con, month):
    categories, monthly = Counter(), {}
    totals = {"spent": 0, "invested": 0, "income": 0, "unsorted_credits": 0}
    uncategorized = 0
    rows = con.execute("SELECT * FROM txns").fetchall()
    for r in rows:
        cat, ym = r["category"], r["date"][:7]
        selected = month in ("", ym)
        if selected and cat == "Uncategorized":
            uncategorized += 1
        if cat in NEUTRAL:
            continue
        # An unknown credit could be a refund, gift or repayment: do not guess.
        if cat == "Uncategorized" and r["direction"] == "credit":
            if selected:
                totals["unsorted_credits"] += r["amount"]
            continue
        kind = {"Income": "income", "Investment": "invested"}.get(cat, "spent")
        value = net(r)
        monthly.setdefault(ym, {"month": ym, "spent": 0, "invested": 0, "income": 0})[kind] += value
        if selected:
            totals[kind] += value
            if kind != "income":
                categories[cat] += value
    return {"totals": totals, "uncategorized": uncategorized,
            "categories": [{"name": n, "amount": round(a, 2)} for n, a in categories.most_common()],
            "monthly": [monthly[m] for m in sorted(monthly)][-12:],
            "months": sorted({r["date"][:7] for r in rows}, reverse=True)}


def listing(con, q):
    sql, args = "SELECT * FROM txns WHERE 1=1", []
    for column, value in (("substr(date,1,7)", q.get("month")), ("category", q.get("category"))):
        if value:
            sql += f" AND {column}=?"
            args.append(value)
    if q.get("search"):
        sql += " AND description LIKE ?"
        args.append(f'%{q["search"]}%')
    rows = con.execute(sql + " ORDER BY date DESC, id DESC", args)
    return [{k: r[k] for k in r.keys() if k != "fingerprint"} for r in rows]


def export_csv(con):
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["date", "description", "amount", "direction", "category", "account"])
    for r in listing(con, {}):
        text = [r["description"], r["account"]]
        # Stop spreadsheet apps from running text that looks like a formula.
        text = ["'" + t if t[:1] in "=+-@" else t for t in text]
        writer.writerow([r["date"], text[0], r["amount"], r["direction"], r["category"], text[1]])
    return out.getvalue()


def add_manual(con, body):
    """A spend typed in by hand, e.g. cash. Identical entries are allowed."""
    try:
        day = date.fromisoformat(str(body["date"])).isoformat()
        amount = round(float(body["amount"]), 2)
    except (KeyError, TypeError, ValueError):
        raise ValueError("Enter a valid date and amount.")
    if not (math.isfinite(amount) and 0 < amount <= 1e10):
        raise ValueError("Amount must be more than zero.")
    description = " ".join(str(body.get("description", "")).split())[:300]
    if not description:
        raise ValueError("Enter a description.")
    category = check_category(body.get("category"))
    con.execute("INSERT INTO txns(date, description, amount, direction, category, account,"
                " manual, fingerprint) VALUES(?,?,?,?,?,'Cash',1,?)",
                (day, description, amount, "credit" if category == "Income" else "debit",
                 category, "manual-" + secrets.token_hex(16)))


def check_category(name):
    if name not in CATEGORIES:
        raise ValueError("Unknown category")
    return name


class Handler(BaseHTTPRequestHandler):
    def send(self, body, content_type="application/json", status=200, extra=None):
        if content_type == "application/json":
            body = json.dumps(body)
        body = body.encode() if isinstance(body, str) else body
        self.send_response(status)
        self.send_header("Content-Type", content_type + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        # The browser itself blocks any request to another site.
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; form-action 'self'")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def local_host(self):
        # Rejects DNS-rebinding: only requests addressed to this machine.
        host = self.headers.get("Host", "").rsplit(":", 1)[0]
        return host in ("127.0.0.1", "localhost")

    def do_GET(self):
        if not self.local_host():
            return self.send({"error": "Forbidden"}, status=403)
        url = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        static = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
                  "/style.css": ("style.css", "text/css"),
                  "/finance.js": ("finance.js", "text/javascript")}
        if url.path in static:
            name, ctype = static[url.path]
            return self.send((ROOT / "static" / name).read_bytes(), ctype)
        with closing(db()) as con:
            if url.path == "/api/summary":
                return self.send(summary(con, q.get("month", "")))
            if url.path == "/api/finance":
                row = con.execute("SELECT * FROM finance WHERE id=1").fetchone()
                return self.send({"filename": row["filename"], "imported": row["created"],
                                  **json.loads(row["data"])} if row else {})
            if url.path == "/api/transactions":
                return self.send(listing(con, q))
            if url.path == "/api/meta":
                return self.send({
                    "categories": CATEGORIES,
                    "rules": [dict(r) for r in con.execute("SELECT * FROM rules ORDER BY keyword")],
                    "imports": [dict(r) for r in con.execute(
                        "SELECT i.*, COUNT(t.id) AS count FROM imports i LEFT JOIN txns t"
                        " ON t.import_id=i.id GROUP BY i.id ORDER BY i.id DESC")]})
            if url.path == "/api/export":
                return self.send(export_csv(con), "text/csv", extra={
                    "Content-Disposition": "attachment; filename=wallet-export.csv"})
        self.send({"error": "Not found"}, status=404)

    def do_POST(self):
        # The custom header cannot be sent cross-site without permission we never grant.
        if not self.local_host() or self.headers.get("X-Wallet") != "1":
            return self.send({"error": "Forbidden"}, status=403)
        url = urlparse(self.path)
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 <= length <= MAX_UPLOAD:
                raise ValueError("File is larger than 20 MB.")
            raw = self.rfile.read(length)
            with closing(db()) as con, con:
                if url.path == "/api/preview":
                    q = {k: v[0] for k, v in parse_qs(url.query).items()}
                    result = preview(con, q.get("filename", ""),
                                     q.get("account", "").strip() or "Default", raw,
                                     unquote(self.headers.get("X-Pdf-Password", "")))
                elif url.path == "/api/finance/import":
                    q = {k: v[0] for k, v in parse_qs(url.query).items()}
                    name = q.get("filename", "")
                    if not name.lower().endswith(".xlsx"):
                        raise ValueError("The finance workbook must be an .xlsx file.")
                    data = workbook.parse(raw)
                    # One current snapshot: importing again replaces it, never duplicates.
                    con.execute("INSERT OR REPLACE INTO finance(id, filename, data) VALUES(1,?,?)",
                                (name, json.dumps(data)))
                    result = {"years": len(data["years"])}
                else:
                    result = self.change(con, url.path, json.loads(raw or b"{}"))
            self.send(result)
        except ValueError as error:
            self.send({"error": str(error)}, status=400)
        except ImportError as error:
            self.send({"error": f"Missing Python package '{error.name}'. "
                                "Run: pip install -r requirements.txt"}, status=400)
        except Exception as error:
            self.send({"error": f"Could not process this: {type(error).__name__}"}, status=500)

    def change(self, con, path, body):
        if path == "/api/confirm":
            return confirm(con, body.get("token"))
        if path == "/api/category":
            category = check_category(body["category"])
            con.execute("UPDATE txns SET category=?, manual=1 WHERE id=?", (category, body["id"]))
        elif path == "/api/rule":
            keyword = " ".join(str(body["keyword"]).lower().split())
            if len(keyword) < 3:
                raise ValueError("Keyword needs at least 3 characters.")
            con.execute("INSERT INTO rules(keyword, category) VALUES(?,?) ON CONFLICT(keyword)"
                        " DO UPDATE SET category=excluded.category",
                        (keyword, check_category(body["category"])))
            recategorize(con)
        elif path == "/api/rule/delete":
            con.execute("DELETE FROM rules WHERE id=?", (body["id"],))
            recategorize(con)
        elif path == "/api/transaction":
            add_manual(con, body)
        elif path == "/api/transaction/delete":
            # Only hand-typed rows; imported ones are removed with their file.
            if not con.execute("DELETE FROM txns WHERE id=? AND import_id IS NULL",
                               (body["id"],)).rowcount:
                raise ValueError("Only entries you added by hand can be deleted here.")
        elif path == "/api/finance/delete":
            con.execute("DELETE FROM finance")
        elif path == "/api/import/delete":
            con.execute("DELETE FROM txns WHERE import_id=?", (body["id"],))
            con.execute("DELETE FROM imports WHERE id=?", (body["id"],))
        else:
            raise ValueError("Unknown action")
        return {"ok": True}

    def log_message(self, *args):
        pass  # keep statement names out of logs


if __name__ == "__main__":
    print(f"Wallet running at http://127.0.0.1:{PORT}  (Ctrl+C to stop)")
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
