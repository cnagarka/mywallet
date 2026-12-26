"""Import a personal finance workbook: yearly budget tabs (e.g. "2026-27") and FF tabs.

Rows are found by their labels, so adding lines to the sheet keeps working.
Client codes and folio numbers are deliberately not imported.
"""
import io
import re

COMMITMENTS = ("home loan", "emi", "lic", "mutual fund", "sip", "rd", "ulip", "ppf")
SUBTOTALS = {"total income", "credit card payments", "yearly payments"}
MONTHS = ["april", "may", "june", "july", "aug", "sept", "oct", "nov", "dec", "jan", "feb", "march"]


def text(value):
    return re.sub(r"\s+", " ", str(value)).strip() if value is not None else ""


def num(value):
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def grid(sheet):
    rows = [list(r) for r in sheet.iter_rows(values_only=True)]
    width = max([len(r) for r in rows] + [24])
    return [r + [None] * (width - len(r)) for r in rows]


def block(rows, header, col=1, stop=("total",)):
    """Rows below a header cell, until a blank label or a label starting with a stop word."""
    start = next((i for i, r in enumerate(rows) if text(r[col]).lower() == header), None)
    if start is None:
        return []
    out = []
    for r in rows[start + 1:]:
        label = text(r[col]).lower()
        if not label or label.startswith(stop):
            break
        out.append(r)
    return out


def value_of(rows, label, col=2):
    return next((num(r[col]) for r in rows if text(r[1]).lower() == label), None)


def budget_year(name, rows):
    head = next((r for r in rows if "april" in [text(c).lower() for c in r]), None)
    if head is None:
        return None
    first = [text(c).lower() for c in head].index("april")
    start = int(name[:4])
    months = [f"{start + (i > 8)}-{(i + 3) % 12 + 1:02d}" for i in range(12)]
    items, sheet_savings, mode = [], None, None
    for r in rows:
        a, b = text(r[0]), text(r[1])
        label = b or a
        values = [num(r[first + i]) or 0 for i in range(12)]
        if a.lower() == "credit cards":
            mode = "cards"
        elif a.lower().startswith("yearly one time"):
            mode = "yearly"
        if a.lower() == "savings":
            sheet_savings = values
            continue
        if a.lower() == "total" or b.lower() == "total":
            mode = None
            continue
        if r is head or not b or b.lower() in SUBTOTALS:
            continue
        lower = label.lower()
        if mode:
            group = mode
        elif lower == "salary" or lower.startswith("rent on property"):
            group = "income"
        elif any(re.search(rf"\b{k}", lower) for k in COMMITMENTS):
            group = "commitments"
        else:
            group = "expenses"
        if any(values):
            items.append({"name": label, "group": group, "values": values})
    totals = []
    for i in range(12):
        income = sum(x["values"][i] for x in items if x["group"] == "income")
        out = sum(x["values"][i] for x in items if x["group"] != "income")
        totals.append({"income": income, "out": out, "savings": income - out,
                       "sheet_savings": sheet_savings[i] if sheet_savings else None})
    return {"name": name, "months": months, "items": items, "totals": totals}


def cards(rows):
    """Credit limits from the card block, where the sheet records them."""
    head = next((r for r in rows if "limits" in [text(c).lower() for c in r]), None)
    if head is None:
        return []
    col = [text(c).lower() for c in head].index("limits")
    return [{"name": text(r[1]), "limit": num(r[col])}
            for r in rows if text(r[1]) and r is not head and num(r[col]) and text(r[1]).lower() != "total"]


def parse(data):
    import openpyxl
    formulas = openpyxl.load_workbook(io.BytesIO(data))
    book = openpyxl.load_workbook(io.BytesIO(data), data_only=True)
    sheets = {ws.title: grid(ws) for ws in book.worksheets}
    result = {"years": [], "warnings": [], "cards": []}
    for name in sorted(n for n in sheets if re.fullmatch(r"\d{4}-\d{2}", n.strip())):
        year = budget_year(name, sheets[name])
        if not year:
            continue
        result["years"].append(year)
        result["cards"] = cards(sheets[name]) or result["cards"]
        wrong = [year["months"][i] for i, t in enumerate(year["totals"])
                 if t["sheet_savings"] is not None and abs(t["sheet_savings"] - t["savings"]) > 1]
        if wrong:
            result["warnings"].append(f"{name}: the app's savings differ from the sheet's "
                                      f"Savings row for {', '.join(wrong)}.")
        check_sheet(name, book[name], formulas[name], result["warnings"])

    ff = lambda name: sheets.get(name, [])
    expenses = block(ff("FF Expenses"), "expense")
    result["monthly_plan"] = [{"name": text(r[1]), "amount": num(r[2]) or 0} for r in expenses if num(r[2])]
    flow = ff("FF Cash Flow")
    result["flow"] = {key: value_of(flow, label) for key, label in (
        ("income", "total monthly income"), ("commitments", "monthly commitments"),
        ("sips", "total active sips"), ("surplus", "surplus before other savings"),
        ("unallocated", "unallocated cash after all savings"))}
    result["sips"] = [{"fund": text(r[1]), "amount": num(r[2]) or 0} for r in block(flow, "fund")]
    split = {text(r[0]).lower(): r for r in ff("FF SIP Goals")}
    for sip in result["sips"]:
        row = split.get(sip["fund"].lower())
        sip["goals"] = {g: num(row[i]) or 0 for i, g in
                        ((2, "Retirement"), (3, "Education"), (4, "Marriage"))} if row else {}
    corpus = ff("FF Corpus")
    result["assets"] = [{"name": text(r[1]), "value": num(r[2]) or 0, "note": text(r[5])}
                        for r in block(corpus, "asset")]
    result["milestones"] = [{"name": text(r[1]), "target": num(r[2]) or 0, "assigned": num(r[3]),
                             "year": int(num(r[4])) if num(r[4]) else None, "note": text(r[5])}
                            for r in block(corpus, "goal / milestone", stop=("total", "do not"))]
    emergency = ff("FF Emergency Fund")
    result["emergency"] = {"target": value_of(emergency, "required emergency fund"),
                           "balance": value_of(emergency, "confirmed emergency balance")}
    result["corpus"] = {"target": value_of(corpus, "initial corpus goal"),
                        "allocated": value_of(corpus, "confirmed corpus allocation")}
    result["old_sips"] = []
    sip_sheet = ff("SIPs")
    if sip_sheet:
        head = [text(c).lower() for c in sip_sheet[0]]
        if "scheme name" in head and "installments amt" in head:
            s, a = head.index("scheme name"), head.index("installments amt")
            result["old_sips"] = [{"fund": text(r[s]), "amount": num(r[a])}
                                  for r in sip_sheet[1:] if text(r[s]) and num(r[a])]
    if not result["years"] and not result["assets"]:
        raise ValueError("No budget year tabs (like 2026-27) or FF tabs found in this workbook.")
    return result


def check_sheet(name, values, formulas, warnings):
    """Point out spreadsheet mistakes worth fixing at the source."""
    broken = [c.coordinate for row in values.iter_rows() for c in row
              if isinstance(c.value, str) and c.value.startswith("#")]
    if broken:
        warnings.append(f"{name}: formula error in {', '.join(broken[:6])}.")
    divisor = values["A1"].value
    if isinstance(divisor, (int, float)) and divisor != 12 and "$A$1" in str(formulas["F2"].value):
        warnings.append(f"{name}: the Avg/Mnt column divides by cell A1, which is {divisor:g}. "
                        "Check that it equals the number of months you mean to average.")
    rows = list(formulas.iter_rows())
    start = next((i for i, r in enumerate(rows) if text(r[0].value).lower() == "credit cards"), None)
    if start is None:
        return
    for i in range(start, len(rows)):
        if text(rows[i][1].value).lower() == "total":
            last = next((j for j in range(i - 1, start, -1) if text(rows[j][1].value)), start)
            short = [c.coordinate for c in rows[i][6:18]
                     if (m := re.fullmatch(r"=SUM\([A-Z]+\d+:[A-Z]+(\d+)\)", str(c.value)))
                     and int(m.group(1)) < last + 1]
            if short:
                warnings.append(f"{name}: card total in {', '.join(short)} leaves out "
                                f"{text(rows[last][1].value)}.")
            return
