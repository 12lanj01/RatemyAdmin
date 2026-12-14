"""Read-only browser probe: open directory pages, click their Export / Download / Excel / CSV controls,
and report the files that come back (columns and first rows). Currently Missouri (Wisconsin done).

    python states/probe15.py
"""
import csv, io, re
from pathlib import Path
from playwright.sync_api import sync_playwright

OUT = Path("probe"); OUT.mkdir(exist_ok=True)
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36 RateMyAdminBot/0.1 (+https://github.com/12lanj01/RatemyAdmin)")
PAGES = [
    ("MO", "https://dese.mo.gov/school-directory/data-downloads"),
    ("MO", "https://apps.dese.mo.gov/MCDS/Reports/SSRS_Print.aspx?ReportId=9cebc711-eb02-48bd-ae0e-47f11d8ef9f4"),
]
CLICK = re.compile(r"export|download|excel|csv|xlsx|spreadsheet", re.I)


def show_file(path):
    data = Path(path).read_bytes()
    print(f"    file {path} {len(data)} bytes, starts {data[:8]!r}")
    rows = []
    if data[:4] == b"%PDF":
        import subprocess
        txt = subprocess.run(["pdftotext", "-layout", "-l", "3", str(path), "-"], capture_output=True, text=True).stdout
        print("    PDF text (first pages):")
        for line in txt.splitlines()[:70]:
            print("      " + line[:200])
        return
    try:
        if data[:2] == b"PK":
            import openpyxl
            ws = openpyxl.load_workbook(io.BytesIO(data), read_only=True).worksheets[0]
            rows = [[("" if c is None else str(c)) for c in r] for r in ws.iter_rows(values_only=True, max_row=8)]
        else:
            text = data.decode("utf-8-sig", errors="replace")
            rows = list(csv.reader(io.StringIO(text)))
    except Exception as e:
        print("    could not read:", e)
    for r in rows[:8]:
        print("     ", r[:30])
    if len(rows) > 2:
        import collections
        head = rows[0]
        print(f"    {len(rows) - 1} data rows")
        for i, h in enumerate(head):
            vals = collections.Counter(r[i] for r in rows[1:] if i < len(r))
            if len(vals) <= 80 or re.search(r"title|position|role|type|contact", h, re.I):
                print(f"    [{h}] {len(vals)} distinct:", vals.most_common(40))


def visit(ctx, st, url, n):
    page = ctx.new_page()
    print(f"\n===== {st} {url}")
    try:
        page.goto(url, timeout=90000, wait_until="domcontentloaded")
        try:
            page.wait_for_load_state("networkidle", timeout=30000)
        except Exception:
            pass
        page.wait_for_timeout(4000)
    except Exception as e:
        print("  error:", type(e).__name__, str(e)[:200])
    print("  title:", (page.title() or "")[:120], "| final", page.url)
    try:
        page.screenshot(path=str(OUT / f"{st}-15-{n}.png"), full_page=False, timeout=20000)
    except Exception:
        pass
    els = page.query_selector_all("a, button, input[type=submit], input[type=button], [role=button], select")
    print(f"  {len(els)} controls")
    for e in els:
        try:
            txt = (e.inner_text() or e.get_attribute("value") or e.get_attribute("title") or e.get_attribute("aria-label") or "").strip()
            tag = e.evaluate("e => e.tagName")
            if tag == "SELECT":
                opts = e.evaluate("e => [...e.options].map(o => o.text).slice(0, 12)")
                print("  select:", e.get_attribute("name") or e.get_attribute("id"), opts)
        except Exception:
            continue
    tried, clicked = 0, set()
    for _ in range(4):                                # a click may open a new page with its own download button
        moved = False
        for e in page.query_selector_all("a, button, input[type=submit], input[type=button], [role=button]"):
            try:
                txt = (e.inner_text() or e.get_attribute("value") or e.get_attribute("title") or e.get_attribute("aria-label") or "").strip()
            except Exception:
                continue
            if not CLICK.search(txt) or txt in clicked or not e.is_visible() or tried >= 6:
                continue
            clicked.add(txt); tried += 1
            before = page.url
            print(f"  clicking {txt[:60]!r}")
            try:
                with page.expect_download(timeout=90000) as dl:
                    e.click()
                d = dl.value
                path = OUT / f"{st}-15-{n}-{tried}-{d.suggested_filename}"
                d.save_as(str(path))
                show_file(path)
            except Exception as ex:
                print("    no download:", type(ex).__name__, str(ex)[:120])
                page.wait_for_timeout(3000)
                print("    now at", page.url, "| title", (page.title() or "")[:80])
                if page.url != before:
                    moved = True
                    break
        if not moved:
            break
    text = page.inner_text("body")[:1500].replace("\n", " | ")
    print("  page text:", text)
    page.close()


with sync_playwright() as pw:
    br = pw.chromium.launch()
    ctx = br.new_context(user_agent=UA, viewport={"width": 1400, "height": 1000}, accept_downloads=True)
    for n, (st, url) in enumerate(PAGES):
        try:
            visit(ctx, st, url, n)
        except Exception as e:
            print("  failed:", type(e).__name__, str(e)[:200])
    br.close()
