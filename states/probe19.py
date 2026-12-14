"""Read-only browser probe: Missouri DESE directory reports (SQL Server Reporting Services viewer).
Picks a filter, selects every value, runs the report and exports it to Excel, then prints the columns and
value counts, to see whether superintendents and principals are listed.

    python states/probe19.py
"""
import io, re, collections
from playwright.sync_api import sync_playwright

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36 RateMyAdminBot/0.1 (+https://github.com/12lanj01/RatemyAdmin)")
REPORTS = {"District List": "https://apps.dese.mo.gov/MCDS/Reports/SSRS_Print.aspx?ReportId=ee8cf509-bf32-455e-b49e-c366a23b37db",
           "Building List": "https://apps.dese.mo.gov/MCDS/Reports/SSRS_Print.aspx?ReportId=9cebc711-eb02-48bd-ae0e-47f11d8ef9f4"}


def controls(page):
    for e in page.query_selector_all("select, input:not([type=hidden]), a[href*='javascript'], button"):
        try:
            tag = e.evaluate("e => e.tagName"); nm = e.get_attribute("name") or e.get_attribute("id") or ""
            if tag == "SELECT":
                print("   select", nm, e.evaluate("e => [...e.options].map(o => o.text).slice(0, 8)"), "multiple" if e.get_attribute("multiple") else "")
            else:
                print("  ", tag, nm, e.get_attribute("type") or "", (e.get_attribute("value") or e.inner_text() or e.get_attribute("title") or "")[:40])
        except Exception:
            pass


def show(data):
    import openpyxl
    ws = openpyxl.load_workbook(io.BytesIO(data), read_only=True).worksheets[0]
    rows = [[("" if c is None else str(c).strip()) for c in r] for r in ws.iter_rows(values_only=True)]
    rows = [r for r in rows if any(r)]
    print(f"   {len(rows)} non-empty rows")
    for r in rows[:14]:
        print("    ", [c for c in r if c][:20])
    hi = next((i for i, r in enumerate(rows) if sum(bool(c) for c in r) >= 4), 0)
    head = rows[hi]
    for i, h in enumerate(head):
        vals = collections.Counter(r[i] for r in rows[hi + 1:] if i < len(r) and r[i])
        if h and (len(vals) <= 40 or re.search(r"title|position|admin|super|princip|contact|name", h, re.I)):
            print(f"   [{h}] {len(vals)} distinct:", vals.most_common(12))


def run(page, name, url):
    print(f"\n===== {name}")
    page.goto(url, timeout=90000, wait_until="domcontentloaded")
    page.wait_for_timeout(4000)
    first = page.query_selector("select")
    if not first:
        print("  no filter select"); controls(page); return
    opts = first.evaluate("e => [...e.options].map(o => o.text)")
    pick = next((o for o in opts if o.strip().lower() == "county"), opts[0])
    first.select_option(label=pick)
    page.wait_for_timeout(6000)   # postback shows the second parameter
    print("  after choosing", pick); controls(page)
    # multi-value parameter: a dropdown of checkboxes with "(Select All)"
    sa = page.query_selector("label:has-text('Select All')")
    if sa:
        for t in page.query_selector_all("input[type=text][readonly], input[id*='txtValue']"):
            try:
                t.click(timeout=3000); break
            except Exception:
                pass
        page.wait_for_timeout(1000)
        try:
            page.check("input[type=checkbox][id*='divDropDown_ctl00'], label:has-text('Select All') >> xpath=preceding-sibling::input", timeout=5000)
        except Exception as e:
            print("  select-all:", str(e)[:120])
    else:
        for s in page.query_selector_all("select")[1:]:
            vals = s.evaluate("e => [...e.options].map(o => o.value)")
            print("  second select options:", len(vals))
            if s.get_attribute("multiple"):
                s.select_option(vals)
    btn = page.query_selector("input[value='View Report'], input[type=submit]")
    if btn:
        btn.click()
        try:
            page.wait_for_load_state("networkidle", timeout=90000)
        except Exception:
            pass
        page.wait_for_timeout(8000)
    txt = " ".join(page.inner_text("body").split())
    print("  report text:", txt[:1500])
    for fmt in ("EXCELOPENXML", "EXCEL", "CSV"):
        try:
            with page.expect_download(timeout=90000) as dl:
                page.evaluate(f"() => {{ const v = $find(Object.keys(Sys.Application._components).find(k => /rv/i.test(k))); v.exportReport('{fmt}'); }}")
            data = open(dl.value.path(), "rb").read()
            print(f"  export {fmt}: {len(data)} bytes, starts {data[:4]!r}")
            if data[:2] == b"PK":
                show(data)
            else:
                print(data[:2000].decode("utf-8", "replace"))
            return
        except Exception as e:
            print(f"  export {fmt} failed:", type(e).__name__, str(e)[:160])


with sync_playwright() as p:
    br = p.chromium.launch()
    page = br.new_context(user_agent=UA, accept_downloads=True).new_page()
    for n, u in REPORTS.items():
        try:
            run(page, n, u)
        except Exception as e:
            print("  error:", type(e).__name__, str(e)[:300])
    br.close()
