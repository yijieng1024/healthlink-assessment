"""Collect product approval records from the published DCA meeting PDFs into SQLite.

python main.py           process every meeting document not yet in the database
python main.py export    write all approvals to data/approvals.csv
"""

import csv
import hashlib
import re
import sqlite3
import sys
import time
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pdfplumber
from playwright.sync_api import sync_playwright

PAGE_URL = (
    "https://npra.gov.my/index.php/en/informationen/new-products-indication/"
    "new-products-approved-quest3.html"
)
FIRST_DCA = 404
DATA = Path(__file__).parent / "data"
TRIES = 3
PAUSE_SECONDS = 3

# Database field -> accepted PDF header names. Columns are matched by name, never position.
HEADERS = {
    "row_no": ("no.", "bil."),
    "registration_no": ("no. pendaftaran mal",),
    "product_name": ("nama produk",),
    "holder": ("pemegang",),
    "manufacturer": ("pengilang",),
    "status": ("status",),
    "category": ("kategori",),
    "registration_date": ("tarikh daftar",),
    "expiry_date": ("tarikh luput",),
}
FIELDS = list(HEADERS)
COLUMNS = FIELDS + ["status_type", "category_clean", "note"]  # the last three are derived

# Lookup ignores spaces and letter case, because the PDFs wrap words inside cells.
# A value that is not listed stays empty: add it here rather than guessing.
def match_key(text):
    return "".join(text.split()).casefold()


STATUS_TYPES = {match_key(text): kind for text, kind in {
    "NEW PRODUCT APPROVED": "NEW",
    "NEW PRODUCT APPROVED (PROSEDUR EDARAN 16 JUN 2025)": "NEW",
    "RE-REGISTRATION (RENEWAL)": "RENEWAL",
    "RENEWAL (RE-REGISTRATION)": "RENEWAL",
    "COS - Approved": "COS",
    "COH APPROVE": "COH",
}.items()}
CATEGORIES = {match_key(name): name for name in (
    "BIOLOGICS-BIOLOGICAL/BIOTECH/BIOSIMILAR",
    "BIOLOGICS-BLOOD PRODUCTS",
    "BIOLOGICS-VACCINES",
    "HEALTH SUPPLEMENT-FEO",
    "HEALTH SUPPLEMENT-FUNCTIONAL (MEDIUM)",
    "HEALTH SUPPLEMENT-GENERAL",
    "NATURAL PRODUCT-FEO",
    "NATURAL PRODUCT-HERBAL (THERAPEUTIC CLAIM)",
    "NATURAL PRODUCT-TRADITIONAL(GENERAL)",
    "NEW CHEMICAL ENTITY-FEO",
    "NEW CHEMICAL ENTITY-NEW CHEMICAL ENTITY/RADIOPHARMACEUTICAL SUBSTANCE",
    "NEW CHEMICAL ENTITY-NEW COMBINATION PRODUCT",
    "NEW CHEMICAL ENTITY-SUPPLEMENTAL PRODUCT",
    "NON PRESCRIPTION-ABRIDGE",
    "NON PRESCRIPTION-FEO",
    "NON PRESCRIPTION-FULL",
    "PRESCRIPTION-FEO",
    "PRESCRIPTION-FULL",
    "VETERINARY-FEO",
    "VETERINARY-INNOVATOR/ NCE",
    "VETERINARY-NON POISON",
    "VETERINARY-SCHEDULED POISON",
)}
# "(cid:9)" is how the PDF reader shows an unprintable tab character.
CATEGORIES[match_key("NON PRESCRIPTION-FULL(cid:9)")] = "NON PRESCRIPTION-FULL"
MONTHS = [
    "januari", "februari", "mac", "april", "mei", "jun",
    "julai", "ogos", "september", "oktober", "november", "disember",
]
SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    dca_no       INTEGER PRIMARY KEY,
    meeting_date TEXT NOT NULL,
    url          TEXT NOT NULL,
    filename     TEXT NOT NULL,
    sha256       TEXT NOT NULL,
    row_count    INTEGER NOT NULL,
    processed_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS approvals (
    dca_no            INTEGER NOT NULL REFERENCES documents (dca_no) ON DELETE CASCADE,
    row_no            INTEGER NOT NULL,
    registration_no   TEXT NOT NULL,
    product_name      TEXT NOT NULL,
    holder            TEXT NOT NULL,
    manufacturer      TEXT NOT NULL,
    status            TEXT NOT NULL,
    category          TEXT NOT NULL,
    registration_date TEXT NOT NULL,
    expiry_date       TEXT NOT NULL,
    status_type       TEXT,
    category_clean    TEXT,
    note              TEXT,
    UNIQUE (dca_no, registration_no, status),
    UNIQUE (dca_no, row_no)
);
"""


class Blocked(Exception):
    """The site refused us. Stop the whole run; never work around it."""


# --- links -------------------------------------------------------------------

def select_links(anchors):
    """(link text, href) pairs -> ({dca_no: url}, {dca_no: error}) for FIRST_DCA and above."""
    found, errors = {}, {}
    for text, href in anchors:
        name = unquote(urlsplit(href).path).rsplit("/", 1)[-1]
        if not name.lower().endswith(".pdf"):
            continue
        in_text = re.match(r"\s*DCA[\s-]*(\d+)", text, re.I)
        in_name = re.search(r"(?:PBKD|DCA)[\s_-]*(\d{3})", name, re.I)
        text_no = int(in_text[1]) if in_text else None
        name_no = int(in_name[1]) if in_name else None
        numbers = [n for n in (text_no, name_no) if n is not None]
        if not numbers or max(numbers) < FIRST_DCA:
            continue
        number = max(numbers)
        if text_no is None:
            errors[number] = f"link text {text!r} has no DCA number (file {name})"
        elif name_no is not None and name_no != text_no:
            errors[number] = f"link text {text!r} does not match filename {name}"
        elif found.setdefault(number, href) != href:
            errors[number] = f"two different files are linked as DCA{number}"
    for number in errors:
        found.pop(number, None)
    return found, errors


# --- parsing -----------------------------------------------------------------

def clean(cell):
    """Join the wrapped lines of one cell."""
    out = ""
    for line in (cell or "").split("\n"):
        line = " ".join(line.split())
        if not line:
            continue
        # "(RE-" + "REGISTRATION)" joins tight; a free-standing "-" keeps its space.
        glue = "" if not out or re.search(r"\S-$", out) else " "
        out += glue + line
    return out


def parse_meeting(text):
    number = re.search(r"KALI\s+KE\W*(\d+)", text, re.I)
    when = re.search(r"TARIKH\s+MESYUARAT\W*(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})", text, re.I)
    if not number or not when or when[2].lower() not in MONTHS:
        raise ValueError("meeting number or date not found in the PDF text")
    return int(number[1]), date(int(when[3]), MONTHS.index(when[2].lower()) + 1, int(when[1])).isoformat()


def parse_tables(tables):
    """Raw pdfplumber tables, in page order -> list of row dicts with cleaned text."""
    columns, width, rows = None, 0, []
    for table in tables:
        for raw in table:
            cells = [clean(c) for c in raw]
            lower = [c.lower() for c in cells]
            if "nama produk" in lower:
                columns = {}
                for field, names in HEADERS.items():
                    hits = [i for i, head in enumerate(lower) if head in names]
                    if len(hits) != 1:
                        raise ValueError(f"header for {field} not found exactly once in {cells}")
                    columns[field] = hits[0]
                width = len(cells)
            elif any(cells):
                # Some files print the header on the first page only, so it carries forward.
                if columns is None or len(cells) != width:
                    raise ValueError(f"table row does not fit the header: {cells}")
                rows.append({field: cells[i] for field, i in columns.items()})
    return rows


def parse_pdf(path):
    with pdfplumber.open(path) as pdf:
        number, meeting_date = parse_meeting(pdf.pages[0].extract_text() or "")
        tables = []
        for page in pdf.pages:
            tables += page.extract_tables()
            page.close()  # drop the page cache; these files are large
    return number, meeting_date, parse_tables(tables)


def iso_date(text):
    if re.fullmatch(r"\d{5}", text):  # an Excel serial date left in the PDF
        converted = date(1899, 12, 30) + timedelta(days=int(text))
        if not 1985 <= converted.year <= 2050:
            raise ValueError(f"serial date {text!r} is outside 1985-2050")
        return converted.isoformat()
    match = re.fullmatch(r"(\d{1,2})([-/])(\d{1,2})\2(\d{4})", text)
    if not match:
        raise ValueError(f"invalid date {text!r}")
    return date(int(match[4]), int(match[3]), int(match[1])).isoformat()


def inferred_new(row, meeting_date):
    """A bare "PRODUCT APPROVED" is NEW only if the number (MAL + YYMM) is from the meeting
    month and the registration date is the meeting date."""
    yymm = meeting_date[2:4] + meeting_date[5:7]
    return (
        match_key(row["status"]) == match_key("PRODUCT APPROVED")
        and row["registration_no"].startswith("MAL" + yymm)
        and row["registration_date"] == meeting_date
    )


def validate(rows, meeting_date):
    """Check one document's rows and return them ready to save. Raises on the first problem."""
    if not rows:
        raise ValueError("no rows found")
    result, seen = [], {}
    for expected, row in enumerate(rows, 1):
        if row["row_no"].rstrip(".") != str(expected):
            raise ValueError(f'"No." should be {expected} but is {row["row_no"]!r}: {row}')
        empty = [field for field in FIELDS if not row[field]]
        if empty:
            raise ValueError(f"row {expected} has empty {', '.join(empty)}: {row}")
        row = dict(row, row_no=expected)
        serials = [f"{f}={row[f]}" for f in ("registration_date", "expiry_date") if re.fullmatch(r"\d{5}", row[f])]
        for field in ("registration_date", "expiry_date"):
            try:
                row[field] = iso_date(row[field])
            except ValueError as error:
                raise ValueError(f"row {expected} {field}: {error}") from None
        if serials and row["expiry_date"] <= row["registration_date"]:
            raise ValueError(f"row {expected}: expiry is not after registration ({', '.join(serials)})")
        row["note"] = f"converted from Excel serial date: {', '.join(serials)}" if serials else None
        row["status_type"] = STATUS_TYPES.get(match_key(row["status"]))
        row["category_clean"] = CATEGORIES.get(match_key(row["category"]))
        if inferred_new(row, meeting_date):
            row["status_type"] = "NEW"
            reason = "status_type NEW decided from registration number month and registration date = meeting date"
            row["note"] = f"{row['note']}; {reason}" if row["note"] else reason
        key = (row["registration_no"], row["status"])
        if key in seen:
            raise ValueError(f"same registration number and status twice:\n  {seen[key]}\n  {row}")
        seen[key] = row
        result.append(row)
    return result


# --- database ----------------------------------------------------------------

def connect(path):
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    if "note" not in [column[1] for column in conn.execute("PRAGMA table_info(approvals)")]:
        raise RuntimeError(f"{path} has an old layout. Delete it and run again to rebuild.")
    return conn


def save(conn, document, rows):
    """One document and all its rows, in one transaction."""
    with conn:
        conn.execute(
            "INSERT INTO documents VALUES (:dca_no, :meeting_date, :url, :filename, :sha256,"
            " :row_count, :processed_at)",
            document,
        )
        conn.executemany(
            f"INSERT INTO approvals (dca_no, {', '.join(COLUMNS)}) VALUES "
            f"(:dca_no, {', '.join(':' + f for f in COLUMNS)})",
            [dict(row, dca_no=document["dca_no"]) for row in rows],
        )


def warn(number, rows):
    """Report row notes and values that have no clean mapping."""
    for row in rows:
        if row["note"]:
            print(f"WARNING DCA{number} row {row['row_no']}: {row['note']}")
    for source, target in (("status", "status_type"), ("category", "category_clean")):
        for value, count in Counter(r[source] for r in rows if not r[target]).items():
            print(f"WARNING DCA{number}: {source} {value!r} is not mapped, {target} left empty ({count} rows)")


def run(conn, links, errors, fetch, parse=parse_pdf):
    """Process every linked document not yet saved. Returns the summary."""
    done = dict(conn.execute("SELECT dca_no, url FROM documents"))
    for number in sorted(done.keys() & links.keys()):
        if done[number] != links[number]:
            print(f"WARNING DCA{number}: URL changed, not reprocessed.\n  was {done[number]}\n  now {links[number]}")
    new = sorted(links.keys() - done.keys())
    summary = {
        "found": len(links.keys() | errors.keys()),
        "already processed": len(done.keys() & links.keys()),
        "new": len(new),
        "rows added": 0,
        "failed": [],
    }
    for number, message in sorted(errors.items()):
        print(f"FAILED DCA{number}: {message}")
        summary["failed"].append(number)
    for number in new:
        try:
            path = fetch(links[number])
            meeting_no, meeting_date, rows = parse(path)
            if meeting_no != number:
                raise ValueError(f"PDF says meeting {meeting_no}, link says DCA{number}")
            rows = validate(rows, meeting_date)
            save(conn, {
                "dca_no": number,
                "meeting_date": meeting_date,
                "url": links[number],
                "filename": path.name,
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "row_count": len(rows),
                "processed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            }, rows)
        except Blocked:
            raise
        except Exception as error:  # one bad document must not stop the others
            print(f"FAILED DCA{number}: {error}")
            summary["failed"].append(number)
        else:
            summary["rows added"] += len(rows)
            warn(number, rows)
            print(f"DCA{number} {meeting_date}: {len(rows)} rows")
    return summary


# --- browser -----------------------------------------------------------------

def check_blocked(status, url):
    if status in (401, 403, 429):
        raise Blocked(f"the site refused access (HTTP {status}) for {url}")


def read_anchors(page):
    response = page.goto(PAGE_URL, wait_until="domcontentloaded", timeout=90_000)
    check_blocked(response.status, PAGE_URL)
    if not response.ok:
        raise RuntimeError(f"HTTP {response.status} for {PAGE_URL}")
    return page.eval_on_selector_all("a[href]", "els => els.map(a => [a.textContent, a.href])")


def download(request, url, folder):
    """Fetch one PDF. The final name only ever holds a complete file."""
    name = unquote(urlsplit(url).path).rsplit("/", 1)[-1]
    target = folder / re.sub(r"[^\w.()-]", "_", name)
    partial = target.with_name(target.name + ".part")
    for attempt in range(1, TRIES + 1):
        time.sleep(PAUSE_SECONDS * attempt)
        try:
            response = request.get(url, timeout=180_000)
            check_blocked(response.status, url)
            if not response.ok:
                raise RuntimeError(f"HTTP {response.status}")
            body = response.body()
            if not body.startswith(b"%PDF-") or b"%%EOF" not in body[-4096:]:
                raise RuntimeError("response is not a complete PDF")
            partial.write_bytes(body)
            partial.replace(target)
            return target
        except Blocked:
            raise
        except Exception as error:
            print(f"  download attempt {attempt}/{TRIES} failed: {error}")
            if attempt == TRIES:
                raise


# --- commands ----------------------------------------------------------------

def process():
    pdf_dir = DATA / "pdfs"
    pdf_dir.mkdir(parents=True, exist_ok=True)
    conn = connect(DATA / "approvals.db")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        context = browser.new_context()
        links, errors = select_links(read_anchors(context.new_page()))
        if not links and not errors:
            print(f"ERROR: no DCA{FIRST_DCA}+ links on the page. The page may have changed.")
            return 1
        summary = run(conn, links, errors, lambda url: download(context.request, url, pdf_dir))
        browser.close()
    conn.close()
    failed = summary.pop("failed")
    print("\nSummary")
    for label, value in summary.items():
        print(f"  {label}: {value}")
    print(f"  failed: {len(failed)}" + (f" ({', '.join(f'DCA{n}' for n in failed)})" if failed else ""))
    return 1 if failed else 0


def export(conn, path):
    cursor = conn.execute(
        f"SELECT a.dca_no, d.meeting_date, {', '.join('a.' + f for f in COLUMNS)} "
        "FROM approvals a JOIN documents d USING (dca_no) ORDER BY a.dca_no, a.row_no"
    )
    count = 0
    # utf-8-sig: without the byte order mark Excel garbles non-ASCII text.
    with open(path, "w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.writer(handle)
        writer.writerow([column[0] for column in cursor.description])
        for row in cursor:
            # A leading quote stops Excel running PDF text as a formula.
            writer.writerow([f"'{v}" if str(v).startswith(("=", "+", "-", "@")) else v for v in row])
            count += 1
    return count


def main(argv):
    if argv == ["export"]:
        DATA.mkdir(exist_ok=True)
        conn = connect(DATA / "approvals.db")
        print(f"{export(conn, DATA / 'approvals.csv')} rows written to data/approvals.csv")
        return 0
    if argv:
        print(__doc__)
        return 2
    try:
        return process()
    except Exception as error:
        print(f"ERROR: {error}")
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
