"""Fill in missing Arizona school and district websites from the Arizona School Report Cards (azreportcards.azed.gov).

Each school's Report Card page has a "Visit Website" link and a link to its federal civil-rights profile, which
carries the school's 12-digit NCES id, so every website lands on exactly the right school. The pages are built in
the browser, so this opens them with Playwright, a few at a time. The list of schools comes from the site's own
entity list. Only empty website fields are filled; each filled org is marked 'new' so the next crawl visits it.

  python az_sites.py [--dry] [--limit N]
"""
import argparse, asyncio, json, re, sqlite3, time, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BASE = "https://azreportcards.azed.gov"
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36 "
      "RateMyAdminBot/0.1 (+https://github.com/12lanj01/RatemyAdmin)")
SKIP = re.compile(r"azed\.gov|az\.gov|ed\.gov|google\.|facebook|twitter|instagram|youtube|\.pdf$", re.I)


def norm(n):
    return re.sub(r"[^a-z0-9]", "", (n or "").lower().replace("elementary", "el").replace("school", ""))


def entities():
    req = urllib.request.Request(BASE + "/api/DataApi/GetFiscalYears", headers={"User-Agent": UA})
    years = json.load(urllib.request.urlopen(req, timeout=60))
    fy = max((y["fiscalYear"] for y in years if y.get("activeFiscalYear")), default=2025)
    req = urllib.request.Request(f"{BASE}/api/Entity/GetEntityList?fiscalYear={fy}", headers={"User-Agent": UA})
    return json.load(urllib.request.urlopen(req, timeout=120))


async def read(ctx, sem, kind, eid):
    async with sem:
        page = await ctx.new_page()
        try:
            await page.goto(f"{BASE}/{kind}/detail/{eid}", timeout=60000, wait_until="domcontentloaded")
            try:
                await page.wait_for_selector("a:has-text('Visit Website')", timeout=20000)
            except Exception:
                pass
            links = await page.eval_on_selector_all("a[href]", "as => as.map(a => [a.innerText.trim(), a.href])")
        except Exception:
            return None, None
        finally:
            await page.close()
    site = next((h for t, h in links if t.lower().startswith("visit website") and h.startswith("http") and not SKIP.search(h)), None)
    nces = next((m.group(1) for _, h in links for m in [re.search(r"[?&]nces=(\d{7,12})", h)] if m), None)
    return site, nces


async def main(a):
    con = sqlite3.connect(ROOT / "rma.sqlite", timeout=120)
    need = {r[0]: r[1:] for r in con.execute("select id, kind, name from orgs where state='AZ' and website=''")}
    by_name = {}
    for oid, (kind, name) in need.items():
        by_name.setdefault((kind, norm(name)), []).append(oid)
    ents = entities()
    todo = []
    for e in ents:
        kind = "district" if e.get("entityType") == "LEA" else "school"
        todo.append((kind, e["educationOrganizationId"], e.get("nameOfInstitution") or ""))
    if a.limit:
        todo = todo[:a.limit]
    print(f"{len(ents)} report-card entities; {len(need)} Arizona orgs without a website", flush=True)
    from playwright.async_api import async_playwright
    async with async_playwright() as p:
        br = await p.chromium.launch()
        ctx = await br.new_context(user_agent=UA)
        sem = asyncio.Semaphore(6)
        t0, filled, seen = time.time(), 0, 0
        for i in range(0, len(todo), 60):
            res = await asyncio.gather(*(read(ctx, sem, "schools" if k == "school" else "districts", eid) for k, eid, _ in todo[i:i + 60]))
            for (kind, eid, name), (site, nces) in zip(todo[i:i + 60], res):
                seen += 1
                if not site:
                    continue
                oid = None
                if nces:
                    cand = ("S" if len(nces) == 12 else "L") + nces
                    oid = cand if cand in need else None
                if not oid:   # no federal id on the page: an exact name match, only when it is unique
                    hit = by_name.get((kind, norm(name)), [])
                    oid = hit[0] if len(hit) == 1 else None
                if not oid or oid not in need:
                    continue
                filled += 1
                print(f"  {need[oid][1]} -> {site}", flush=True)
                if not a.dry:
                    con.execute("update orgs set website=?, status='new', crawled_at=null where id=? and website=''", (site, oid))
                del need[oid]
            con.commit()
            print(f"{seen}/{len(todo)} pages, {filled} websites filled, {time.time() - t0:.0f}s", flush=True)
        await br.close()
    print(f"done: {filled} websites filled{' (dry run, nothing saved)' if a.dry else ''}")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--dry", action="store_true")
    p.add_argument("--limit", type=int, default=0)
    asyncio.run(main(p.parse_args()))
