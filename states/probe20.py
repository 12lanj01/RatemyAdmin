"""Browser probe for the states still missing principals or superintendents (Dec 16 night): same method as probe14.
Opens each page in a real browser, waits out bot checks, lists links/controls/iframes, records the
JSON/CSV/Excel requests the page makes behind the scenes, saves a screenshot and the rendered HTML.

  python states/probe14.py
"""
import json, re
from pathlib import Path
from playwright.sync_api import sync_playwright

OUT = Path("probe"); OUT.mkdir(exist_ok=True)
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36 RateMyAdminBot/0.1 (+https://github.com/12lanj01/RatemyAdmin)")
PAGES = {
    "UT": ["https://schools.utah.gov/schooldistricts"],
    "NE": ["https://educdirsrc.education.ne.gov/QuickDisplay.aspx?code=alld&sort=name",
           "https://educdirsrc.education.ne.gov/quickstaffdisplay.aspx?distnum=28-0010-000"],
    "AK": ["https://education.alaska.gov/DOE_Rolodex/SchoolCalendar/DistrictAndSchoolInfo/Superintendent",
           "https://education.alaska.gov/DOE_Rolodex/SchoolCalendar"],
    "NC": ["https://files.nc.gov/dpi/documents/fbs/resources/leacharterlist.pdf",
           "https://apps.schools.nc.gov/ords/f?p=125:1"],
    "DE": ["https://directory.doe.k12.de.us/"],
    "MN": ["https://pub.education.mn.gov/MdeOrgView/tag/extractContacts/MDE_ACTIVE?description=",
           "https://pub.education.mn.gov/MdeOrgView/contact/contactTypeList"],
    "MS": ["https://newreports.mdek12.org/DataDownload", "https://mdek12.org/dd/"],
    "CT": ["https://public-edsight.ct.gov/overview/find-contacts"],
    "NH": ["https://my.doe.nh.gov/Profiles/PublicReports/PublicReports.aspx?ReportName=SupList",
           "https://my.doe.nh.gov/myNHDOE/Help/PublicReports.aspx?ReportName=SchoolListCSV"],
    "WY": ["https://portals.edu.wyoming.gov/wyedpro/pages/OnlineDirectory/OnlineDirectorySchoolSearch.aspx"],
    "AL": ["https://eddir.alsde.edu/SiteInfo/PublicPrivateReligiousSites"],
    "AZ": ["https://www.ade.az.gov/edd/"],
    "DC": ["https://osse.dc.gov/page/dc-school-directory"],
}
DATA_RX = re.compile(r"json|csv|excel|spreadsheet|octet-stream|api|ajax|directory|search", re.I)
WORD_RX = re.compile(r"principal|director|school|superintend|download|export|excel|csv|xlsx|search|educat", re.I)


def probe(page, st, url, n):
    seen = []

    def on_resp(r):
        ct = r.headers.get("content-type", "")
        if r.request.resource_type in ("xhr", "fetch", "document") or DATA_RX.search(ct):
            if not re.search(r"\.(css|js|png|jpg|svg|woff2?|gif)(\?|$)", r.url) and "google" not in r.url:
                seen.append((r.status, ct[:50], r.request.method, r.url[:300]))
    page.on("response", on_resp)
    print(f"\n===== {st} {url}")
    try:
        page.goto(url, timeout=90000, wait_until="domcontentloaded")
        for _ in range(6):                                   # wait out "One moment, please..." style checks
            page.wait_for_timeout(5000)
            if "moment" not in (page.title() or "").lower():
                break
        try:
            page.wait_for_load_state("networkidle", timeout=30000)
        except Exception:
            pass
    except Exception as e:
        print("  error:", type(e).__name__, str(e)[:300])
    print("  title:", page.title()[:150], "| final", page.url)
    page.screenshot(path=str(OUT / f"{st}-{n}.png"), full_page=True)
    (OUT / f"{st}-{n}.html").write_text(page.content())
    info = page.evaluate("""() => ({
      links: [...document.querySelectorAll('a[href]')].map(a => [(a.innerText||'').trim().replace(/\\s+/g,' ').slice(0,80), a.href]),
      frames: [...document.querySelectorAll('iframe')].map(f => f.src),
      controls: [...document.querySelectorAll('input,select,button')].filter(e => e.offsetParent !== null).slice(0,60)
        .map(e => [e.tagName, e.type||'', e.name||'', e.id||'', (e.innerText||e.value||e.placeholder||'').trim().slice(0,50),
                   e.tagName==='SELECT' ? [...e.options].slice(0,6).map(o=>o.text) : '']),
      tables: [...document.querySelectorAll('table')].map(t => [t.rows.length, (t.rows[0]?.innerText||'').slice(0,200),
                                                                (t.rows[1]?.innerText||'').slice(0,200)])
    })""")
    for t, h in info["links"]:
        if WORD_RX.search(t) or re.search(r"\.(xlsx?|csv|pdf)(\?|$)|download|export", h, re.I):
            print(f"  link: {t!r} -> {h}")
    for f in info["frames"]:
        print("  iframe:", f)
    for c in info["controls"]:
        print("  control:", " | ".join(map(str, c)))
    for t in info["tables"]:
        print("  table:", json.dumps(t)[:500])
    for s in seen:
        print("  request:", *s)
    txt = " ".join((page.evaluate("() => document.body ? document.body.innerText : ''") or "").split())
    print("  text:", len(txt), "chars:", txt[:2500])
    page.remove_listener("response", on_resp)


with sync_playwright() as pw:
    br = pw.chromium.launch()
    ctx = br.new_context(user_agent=UA, viewport={"width": 1280, "height": 900})
    for st, urls in PAGES.items():
        for n, url in enumerate(urls):
            page = ctx.new_page()
            probe(page, st, url, n)
            page.close()
    br.close()
