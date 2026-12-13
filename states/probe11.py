"""Second pass for South Carolina and Idaho: print what the data sources found by probe10 actually hold.
  SC: the directory's JSON feed (schooldirectory.cfc) and the ArcGIS SC_SchoolDirectory_view layers:
      field names plus a few sample records, so we can see whether principals are included.
  ID: the Idaho Report Card school page (does it name the principal?), its Data Downloads page,
      and the SDE "Idaho Schools" page.

  python states/probe11.py
"""
import json, re
from pathlib import Path
import httpx
from playwright.sync_api import sync_playwright

OUT = Path("probe"); OUT.mkdir(exist_ok=True)
UA = "RateMyAdminBot/0.1 (+https://github.com/12lanj01/RatemyAdmin)"
CFC = "https://ed.sc.gov/sites/scdoe/includes/schoolDirectory2026/cfc/schooldirectory.cfc?returnformat=json"
ARC = "https://services5.arcgis.com/tMDU4iABlmKqkZWJ/arcgis/rest/services/SC_SchoolDirectory_view/FeatureServer"
PERSON = re.compile(r"princip|admin|superint|contact|director|head|leader|name", re.I)


def show(label, data, n=3):
    print(f"\n===== {label}")
    if isinstance(data, dict):
        print("  keys:", list(data)[:40])
        for k in ("COLUMNS", "columns", "DATA", "data", "features", "fields", "layers", "tables"):
            if k in data:
                v = data[k]
                print(f"  {k}: {len(v) if hasattr(v, '__len__') else v}")
        rows = data.get("DATA") or data.get("data") or data.get("features") or []
        if data.get("COLUMNS"):
            print("  columns:", data["COLUMNS"])
        for r in rows[:n]:
            print("  row:", json.dumps(r, default=str)[:1500])
    elif isinstance(data, list):
        print("  list of", len(data))
        for r in data[:n]:
            print("  row:", json.dumps(r, default=str)[:1500])
    else:
        print("  ", str(data)[:1500])


def sc(c):
    for m in ("getAllDeimsSchoolsFiltered", "getAllDeimsAltFiltered", "getDistricts&schoolyear=2026"):
        try:
            r = c.get(f"{CFC}&method={m}")
            print(f"\n(SC cfc {m}: status {r.status_code}, {len(r.content)} bytes)")
            d = r.json()
            if isinstance(d, str):
                d = json.loads(d)
            (OUT / f"SC-cfc-{m.split('&')[0]}.json").write_text(json.dumps(d)[:5_000_000])
            show(f"SC cfc {m}", d)
            # principal-looking columns, if the feed is COLUMNS/DATA shaped
            cols = d.get("COLUMNS") if isinstance(d, dict) else None
            if cols:
                print("  person-like columns:", [x for x in cols if PERSON.search(x)])
            elif isinstance(d, list) and d and isinstance(d[0], dict):
                print("  person-like keys:", [x for x in d[0] if PERSON.search(x)])
        except Exception as e:
            print(f"\n===== SC cfc {m}: {type(e).__name__} {str(e)[:300]}")
    try:
        svc = c.get(f"{ARC}?f=json").json()
        show("SC arcgis service", svc)
        for lyr in (svc.get("layers") or []) + (svc.get("tables") or []):
            lid = lyr["id"]
            meta = c.get(f"{ARC}/{lid}?f=json").json()
            fields = [f["name"] for f in meta.get("fields", [])]
            print(f"\n===== SC arcgis layer {lid} {lyr.get('name')!r}: {len(fields)} fields")
            print("  fields:", fields)
            print("  person-like fields:", [x for x in fields if PERSON.search(x)])
            cnt = c.get(f"{ARC}/{lid}/query", params={"where": "1=1", "returnCountOnly": "true", "f": "json"}).json()
            print("  record count:", cnt.get("count"))
            q = c.get(f"{ARC}/{lid}/query", params={"where": "1=1", "outFields": "*", "returnGeometry": "false",
                                                    "resultRecordCount": 3, "f": "json"}).json()
            for f in q.get("features", [])[:3]:
                print("  row:", json.dumps(f.get("attributes"), default=str)[:1500])
    except Exception as e:
        print(f"\n===== SC arcgis: {type(e).__name__} {str(e)[:300]}")


def idaho():
    pages = ["https://www.idahoreportcard.org/about-us/school?schoolId=0756",
             "https://www.idahoreportcard.org/about-us/district?districtId=482&schoolId=1346",
             "https://www.idahoreportcard.org/datafiles",
             "https://www.sde.idaho.gov/about-us/idaho-schools/"]
    with sync_playwright() as pw:
        br = pw.chromium.launch()
        ctx = br.new_context(user_agent="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36 " + UA)
        for n, url in enumerate(pages):
            page = ctx.new_page()
            print(f"\n===== ID {url}")
            try:
                page.goto(url, timeout=90000, wait_until="domcontentloaded")
                for _ in range(6):
                    page.wait_for_timeout(4000)
                    if "moment" not in (page.title() or "").lower():
                        break
                try:
                    page.wait_for_load_state("networkidle", timeout=30000)
                except Exception:
                    pass
                page.screenshot(path=str(OUT / f"ID2-{n}.png"), full_page=True)
                print("  title:", page.title()[:150])
                text = page.inner_text("body")
                lines = [l.strip() for l in text.splitlines() if l.strip()]
                hits = [i for i, l in enumerate(lines) if PERSON.search(l)]
                print(f"  {len(lines)} text lines; lines near principal/admin/contact words:")
                shown = set()
                for i in hits[:15]:
                    for j in range(max(0, i - 1), min(len(lines), i + 3)):
                        if j not in shown:
                            print("   |", lines[j][:200]); shown.add(j)
                for t, h in page.evaluate("() => [...document.querySelectorAll('a[href]')].map(a => [(a.innerText||'').trim().slice(0,90), a.href])"):
                    if re.search(r"\.(xlsx?|csv|zip|pdf)(\?|$)|download|datafile|director|principal|school", h + " " + t, re.I):
                        print(f"  link: {t!r} -> {h}")
            except Exception as e:
                print("  error:", type(e).__name__, str(e)[:300])
            page.close()
        br.close()


with httpx.Client(headers={"User-Agent": UA}, follow_redirects=True, timeout=120) as c:
    sc(c)
idaho()
