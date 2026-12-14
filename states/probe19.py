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


def viewer_ready(page):
    return page.evaluate("""() => { try { const k = Object.keys(Sys.Application._components).find(k => /rv/i.test(k));
        const v = $find(k); return !!(v && !v.get_isLoading() && v.get_reportAreaContentType && v.get_reportAreaContentType() !== 0); } catch (e) { return false } }""")


def run(page, name, url, filt):
    print(f"\n===== {name}, filter {filt}")
    page.goto(url, timeout=90000, wait_until="domcontentloaded")
    page.wait_for_timeout(4000)
    sel = page.query_selector("select[name$='ddValue']")
    if not sel:
        print("  no filter select"); controls(page); return False
    opts = sel.evaluate("e => [...e.options].map(o => o.text.replace(/\\u00a0/g, ' '))")
    print("  filter options:", opts, "current:", sel.evaluate("e => e.options[e.selectedIndex].text"))
    # choosing an option posts the page back and fills the second parameter; the default (County) never posts back,
    # so pick another option first and then the one we want
    other = next(i for i, o in enumerate(opts) if o != filt)
    for i in (other, opts.index(filt)):
        page.select_option("select[name$='ddValue']", index=i)
        page.wait_for_timeout(7000)
    print("  after choosing", filt); controls(page)
    btn = page.query_selector("input[name$='ddDropDownButton']")
    if btn:
        btn.click(); page.wait_for_timeout(1500)
        boxes = page.query_selector_all("div[id$='divDropDown'] input[type=checkbox]")
        print("  value checkboxes:", len(boxes))
        if boxes:
            boxes[0].check()   # (Select All)
            page.wait_for_timeout(800)
            page.mouse.click(5, 5)   # close the list
            page.wait_for_timeout(800)
        print("  chosen:", page.eval_on_selector("input[name$='txtValue']", "e => e.value")[:200])
    else:
        sec = page.query_selector_all("select")[1:]
        for s_ in sec:
            vals = s_.evaluate("e => [...e.options].map(o => o.value)")
            print("  second select options:", len(vals), vals[:5])
            s_.select_option(vals if s_.get_attribute("multiple") else vals[-1])
    page.click("input[value='View Report']")
    for _ in range(60):
        page.wait_for_timeout(3000)
        if viewer_ready(page):
            break
    txt = " ".join(page.inner_text("body").split())
    print("  ready:", viewer_ready(page), " report text:", txt[:1200])
    for fmt in ("EXCELOPENXML", "CSV"):
        try:
            with page.expect_download(timeout=180000) as dl:
                page.evaluate(f"() => {{ const v = $find(Object.keys(Sys.Application._components).find(k => /rv/i.test(k))); v.exportReport('{fmt}'); }}")
            data = open(dl.value.path(), "rb").read()
            print(f"  export {fmt}: {len(data)} bytes")
            import pathlib; pathlib.Path("probe").mkdir(exist_ok=True)
            pathlib.Path(f"probe/mo_{name.replace(' ', '_')}.{'xlsx' if data[:2] == b'PK' else 'csv'}").write_bytes(data)
            if data[:2] == b"PK":
                show(data)
            else:
                print(data[:3000].decode("utf-8", "replace"))
            return True
        except Exception as e:
            print(f"  export {fmt} failed:", type(e).__name__, str(e)[:160])
    return False


with sync_playwright() as p:
    br = p.chromium.launch()
    page = br.new_context(user_agent=UA, accept_downloads=True).new_page()
    for n, u in REPORTS.items():
        for filt in ("State Supervisor Area", "County"):
            try:
                if run(page, n, u, filt):
                    break
            except Exception as e:
                print("  error:", type(e).__name__, str(e)[:300])
    br.close()
