"""Turn a CSV / XLSX / XLS / PDF statement into [{date, description, amount, direction}]."""
import csv
import io
import re
from datetime import date, datetime

DATE_FORMATS = ["%d/%m/%Y", "%d/%m/%y", "%d-%m-%Y", "%d-%m-%y", "%Y-%m-%d",
                "%d %b %Y", "%d %b %y", "%d-%b-%Y", "%d-%b-%y", "%d.%m.%Y", "%d %B %Y"]

HEADERS = {
    "date": ["txn date", "transaction date", "value date", "value dt", "date"],
    "description": ["narration", "description", "transaction remarks", "particulars",
                    "details", "remarks", "merchant", "transaction details"],
    "debit": ["withdrawal amt", "withdrawal amount", "debit amount", "withdrawals",
              "withdrawal", "debit"],
    "credit": ["deposit amt", "deposit amount", "credit amount", "deposits", "deposit", "credit"],
    "amount": ["transaction amount", "amount"],
    "drcr": ["dr / cr", "dr/cr", "cr/dr", "cr / dr", "type", "debit/credit"],
}


def parse_date(value):
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    # Drop a trailing time, e.g. "05/11/2026 13:45:00"
    text = re.sub(r"[ T|]+\d{1,2}:\d{2}(:\d{2})?.*$", "", text)
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            pass
    return None


def parse_amount(value):
    """Return (number, 'cr'|'dr'|None), or (None, None) for blank/non-numeric."""
    if isinstance(value, (int, float)):
        return float(value), None
    text = str(value or "").strip().lower()
    marker = re.search(r"(cr|dr)\.?$", text)
    text = re.sub(r"(cr|dr)\.?$|₹|inr|rs\.?|,|\s", "", text)
    if text.startswith("(") and text.endswith(")"):
        text = "-" + text[1:-1]
    try:
        return float(text), marker.group(1) if marker else None
    except ValueError:
        return None, None


def _match_header(row):
    cells = [re.sub(r"\s+", " ", str(c or "")).strip().lower() for c in row]
    found = {}
    for field, names in HEADERS.items():
        for name in names:
            idx = next((i for i, c in enumerate(cells)
                        if i not in found.values() and
                        (c == name or c.startswith(name + " ") or c.startswith(name + "(")
                         or c.startswith(name + "."))), None)
            if idx is not None:
                found[field] = idx
                break
    ok = "date" in found and "description" in found and \
         any(k in found for k in ("debit", "credit", "amount"))
    return found if ok else None


def from_rows(rows):
    header, start = None, 0
    for i, row in enumerate(rows[:80]):  # banks put account info above the header
        header = _match_header(row)
        if header:
            start = i + 1
            break
    if not header:
        raise ValueError("Could not find a header row. It needs a Date column, a "
                         "Narration/Description column and Debit/Credit or Amount columns.")

    def cell(row, field):
        i = header.get(field)
        return row[i] if i is not None and i < len(row) else None

    parsed, signed = [], []
    for row in rows[start:]:
        day = parse_date(cell(row, "date"))
        desc = re.sub(r"\s+", " ", str(cell(row, "description") or "")).strip()
        if not day or not desc:
            continue
        if "debit" in header or "credit" in header:
            debit = parse_amount(cell(row, "debit"))[0]
            credit = parse_amount(cell(row, "credit"))[0]
            if debit:
                parsed.append(_txn(day, desc, abs(debit), "debit"))
            elif credit:
                parsed.append(_txn(day, desc, abs(credit), "credit"))
        else:
            number, marker = parse_amount(cell(row, "amount"))
            if not number:
                continue
            flag = str(cell(row, "drcr") or "").strip().lower()
            if flag.startswith(("cr", "credit")):
                marker = "cr"
            elif flag.startswith(("dr", "debit")):
                marker = "dr"
            signed.append((day, desc, number, marker))

    if signed:
        unmarked = [n for _, _, n, m in signed if not m]
        has_markers = any(m for *_, m in signed)
        # Bank exports usually show spends as negative; card exports as positive.
        negative_is_spend = not has_markers and \
            sum(n < 0 for n in unmarked) > len(unmarked) / 2
        for day, desc, number, marker in signed:
            if marker:
                direction = "credit" if marker == "cr" else "debit"
            else:
                direction = "debit" if (number < 0) == negative_is_spend else "credit"
            parsed.append(_txn(day, desc, abs(number), direction))
    return parsed


def _txn(day, desc, amount, direction):
    return {"date": day, "description": desc[:300], "amount": round(amount, 2),
            "direction": direction}


def read_csv(data):
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = data.decode("latin-1")
    lines = text.splitlines()
    delimiter = max(",;\t|", key=lambda d: sum(line.count(d) for line in lines[:80]))
    return from_rows(list(csv.reader(io.StringIO(text), delimiter=delimiter)))


def read_xlsx(data):
    import openpyxl
    book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    return from_rows([list(r) for r in book.active.iter_rows(values_only=True)])


def read_xls(data):
    if data.lstrip()[:1] == b"<":
        raise ValueError("This .xls is really an HTML page. Open it in a spreadsheet "
                         "app and save it as CSV or XLSX.")
    if data[:2] == b"PK":
        return read_xlsx(data)
    if data[:4] != b"\xd0\xcf\x11\xe0":
        return read_csv(data)
    import xlrd
    book = xlrd.open_workbook(file_contents=data)
    sheet = book.sheet_by_index(0)
    rows = []
    for r in range(sheet.nrows):
        row = []
        for c in sheet.row(r):
            if c.ctype == xlrd.XL_CELL_DATE:
                row.append(xlrd.xldate_as_datetime(c.value, book.datemode))
            else:
                row.append(c.value)
        rows.append(row)
    return from_rows(rows)


LINE = re.compile(r"^(\d{1,2}[/\-. ](?:\d{1,2}|[A-Za-z]{3})[/\-. ]\d{2,4})\s+(.*)$")
MONEY = re.compile(r"-?(?:\d{1,3}(?:,\d{2,3})+|\d+)\.\d{2}(?:\s?(?:Cr|Dr|CR|DR)\b\.?)?")


def read_pdf_text(text):
    """Fallback for PDFs without ruled tables: one transaction per line."""
    parsed, previous_balance = [], None
    for line in text.splitlines():
        match = LINE.match(line.strip())
        opening = re.search(r"opening balance.*?([\d,]+\.\d{2})", line, re.I)
        if opening:
            previous_balance = parse_amount(opening.group(1))[0]
        if not match:
            continue
        day, rest = parse_date(match.group(1)), match.group(2)
        money = list(MONEY.finditer(rest))
        if not day or not money:
            continue
        # Two or more figures: the last is the running balance, the one before is the amount.
        picked = money[-2] if len(money) > 1 else money[-1]
        amount, marker = parse_amount(picked.group())
        balance = parse_amount(money[-1].group())[0] if len(money) > 1 else None
        desc = rest[:picked.start()].strip(" -|")
        if marker:
            direction = "credit" if marker == "cr" else "debit"
        elif balance is not None and previous_balance is not None:
            direction = "credit" if balance > previous_balance else "debit"
        else:
            direction = "credit" if re.search(r"salary|neft cr|refund|reversal|\bcr\b",
                                              desc, re.I) else "debit"
        previous_balance = balance
        if desc and amount:
            parsed.append(_txn(day, desc, abs(amount), direction))
    return parsed


# Some statements draw digits with private-use font glyphs,
# which would otherwise come out as blank boxes.
GLYPHS = str.maketrans({**{0xE03B + i: str(i) for i in range(10)},
                        0xE045: ",", 0xE046: ".", 0xE048: ":", 0xE04E: "+"})

# "18 Nov 2026, 19:12  SHOP NAME  +37  + Rs 747.00"  (a + before the rupee sign is a credit)
CARD_LINE = re.compile(
    r"^\W*(\d{1,2} ?[A-Za-z]{3} ?\d{4})\s*[,|]?\s*\d{2}:\d{2}\s+(.*?)\s+"
    r"(?:\+\s?\d+\s+)?(\+\s?)?₹\s?([\d,]+\.\d{2})\b")


def read_card_text(text):
    parsed = []
    for line in text.translate(GLYPHS).splitlines():
        match = CARD_LINE.match(line.strip())
        if not match:
            continue
        day, desc, plus, amount = match.groups()
        # The font leaves a false gap after "m": "Paym ent" -> "Payment".
        desc = re.sub(r"(?<=m) (?=[a-z])", "", desc)
        day = parse_date(re.sub(r"(?<=\d)(?=[A-Za-z])|(?<=[A-Za-z])(?=\d)", " ", day))
        if day:
            parsed.append(_txn(day, desc, parse_amount(amount)[0],
                               "credit" if plus else "debit"))
    return parsed


# Card layout with a serial number: "14/12/2026  14769314981  MERCHANT  13  273.00 CR" (13 = reward points)
SERIAL_LINE = re.compile(r"(\d{2}/\d{2}/\d{4})\s+\d{8,}\s+(.*?)\s+-?\d+\s+"
                        r"([\d,]+\.\d{2})(\s*CR)?\s*$")


def read_serial_text(text):
    parsed = []
    for line in text.splitlines():
        match = SERIAL_LINE.search(line)
        if match:
            day, desc, amount, credit = match.groups()
            parsed.append(_txn(parse_date(day), desc, parse_amount(amount)[0],
                               "credit" if credit else "debit"))
    return parsed


def read_scrambled(pdf):
    """For PDFs whose text layer is garbled; empty list if this one is not."""
    import glyphs
    from pdfplumber.utils import extract_text
    lines = []
    for page in pdf.pages:
        chars = glyphs.decode_chars(page)
        if chars:
            lines.append(extract_text(chars, x_tolerance=1.0))
    return read_serial_text("\n".join(lines))


def read_pdf(data, password):
    import pdfplumber
    try:
        pdf = pdfplumber.open(io.BytesIO(data), password=password or "")
    except Exception:
        raise ValueError("Could not open the PDF. If it is password protected, "
                         "enter the password and try again.")
    with pdf:
        # A tighter tolerance keeps the spaces between words.
        card = read_card_text("\n".join(page.extract_text(x_tolerance=0.8) or ""
                                        for page in pdf.pages))
        if card:
            return card
        scrambled = read_scrambled(pdf) or read_serial_text(
            "\n".join(page.extract_text() or "" for page in pdf.pages))
        if scrambled:
            if any("\ufffd" in t["description"] for t in scrambled):
                print("Some characters could not be read; check the descriptions.")
            return scrambled
        rows = [row for page in pdf.pages for table in page.extract_tables() for row in table]
        try:
            parsed = from_rows(rows)
        except ValueError:
            parsed = []
        text = "\n".join(page.extract_text() or "" for page in pdf.pages)
    from_text = read_pdf_text(text)
    return parsed if len(parsed) >= len(from_text) else from_text


def parse(filename, data, password=""):
    name = filename.lower()
    if name.endswith(".csv") or name.endswith(".txt"):
        result = read_csv(data)
    elif name.endswith(".xlsx"):
        result = read_xlsx(data)
    elif name.endswith(".xls"):
        result = read_xls(data)
    elif name.endswith(".pdf"):
        result = read_pdf(data, password)
    else:
        raise ValueError("Upload a .csv, .xlsx, .xls or .pdf file.")
    if not result:
        raise ValueError("No transactions found. Try the CSV or Excel export from your bank.")
    return result
