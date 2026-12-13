"""Fill in Idaho school (and district) websites from the Idaho Report Card, so the crawler can visit them.

Federal data has no websites for Idaho schools, so the crawler never visited one. Every school's Report Card
page (idahoreportcard.org/about-us/school?schoolId=NNNN) links the school's own website; district pages link the
district's. The pages are built in the browser (Blazor), so this opens them with Playwright, a few at a time.
Only empty website fields are filled; each filled site is marked 'new' so the next crawl visits it.

  python idaho_sites.py [--dry] [--limit N] [--districts]
"""
import argparse, asyncio, csv, gzip, re, sqlite3, time
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent
BASE = "https://www.idahoreportcard.org/about-us"
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36 "
      "RateMyAdminBot/0.1 (+https://github.com/12lanj01/RatemyAdmin)")
SKIP_HOSTS = re.compile(r"idahoreportcard|sde\.idaho|idaho\.gov|facebook|twitter|instagram|google|youtube|x\.com", re.I)


def targets(con, districts):
    """(org id, report-card url, name) for Idaho orgs with no website, using the state ids in the federal file."""
    state_id = {}
    with gzip.open(ROOT / "sources/ccd_ids.csv.gz", "rt") as f:
        for r in csv.DictReader(f):
            if r["ST"] == "ID":
                state_id[("L" if r["kind"] == "district" else "S") + r["nces_id"]] = r["state_id"].split("-")[1:]
    kinds = ("school", "district") if districts else ("school",)
    out = []
    for oid, kind, name in con.execute(f"select id, kind, name from orgs where state='ID' and kind in ({','.join('?' * len(kinds))})"
                                       " and coalesce(website,'')=''", kinds):
        parts = state_id.get(oid)
        if not parts:
            continue
        if kind == "school" and len(parts) == 2:
            out.append((oid, f"{BASE}/school?schoolId={parts[1]}", name))
        elif kind == "district":
            out.append((oid, f"{BASE}/district?districtId={int(parts[0])}", name))
    return out


async def site_of(ctx, url):
    page = await ctx.new_page()
    try:
        await page.goto(url, timeout=60000, wait_until="domcontentloaded")
        link = page.locator("a", has_text=re.compile(r"(School|District) Website", re.I)).first
        await link.wait_for(state="attached", timeout=25000)     # the page fills in over its live connection
        href = (await link.get_attribute("href") or "").strip()
        if not href.startswith("http") or SKIP_HOSTS.search(urlparse(href).netloc):
            return None, "no usable link"
        return href, "ok"
    except Exception as e:
        return None, type(e).__name__
    finally:
        await page.close()


async def main(a):
    from playwright.async_api import async_playwright
    con = sqlite3.connect(ROOT / "rma.sqlite", timeout=120)
    todo = targets(con, a.districts)[: a.limit or None]
    print(f"Idaho: {len(todo)} schools/districts without a website", flush=True)
    sem, found, why = asyncio.Semaphore(4), {}, {}
    async with async_playwright() as pw:
        br = await pw.chromium.launch()
        ctx = await br.new_context(user_agent=UA)

        async def one(oid, url, name):
            async with sem:
                href, status = await site_of(ctx, url)
                why[status] = why.get(status, 0) + 1
                if href:
                    found[oid] = (href, name)
                await asyncio.sleep(0.5)                          # polite: at most 4 pages open at once

        t0 = time.time()
        await asyncio.gather(*(one(*t) for t in todo))
        retry = [t for t in todo if t[0] not in found]
        if retry and why.get("TimeoutError"):                     # slow pages: one more try, two at a time
            print(f"Idaho: retrying {len(retry)} pages", flush=True)
            sem, why["TimeoutError"] = asyncio.Semaphore(2), 0
            await asyncio.gather(*(one(*t) for t in retry))
        await br.close()
    print(f"Idaho: websites found for {len(found)} of {len(todo)} in {time.time() - t0:.0f}s; outcomes {why}")
    for oid, (href, name) in list(found.items())[:25]:
        print(f"   {name} -> {href}")
    if a.dry:
        print("dry run: nothing written")
        return
    for oid, (href, _) in found.items():
        con.execute("update orgs set website=?, status='new' where id=? and coalesce(website,'')=''", (href, oid))
    con.commit()
    print(f"Idaho: wrote {len(found)} websites (marked 'new' for the crawler)")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--dry", action="store_true", help="print what would be filled; write nothing")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--districts", action="store_true", help="also fill missing district websites")
    asyncio.run(main(p.parse_args()))
