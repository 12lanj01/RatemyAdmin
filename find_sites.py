"""Fill in missing school and district websites, so the crawler can visit them.

  python find_sites.py --states GA [--dry] [--browser]

1. Districts with no website: try the usual addresses for the state ("appling.k12.ga.us", "applingschools.org", ...)
   and keep one only when the page that loads names the district (its distinctive words plus "school(s)").
2. Schools with no website whose district has one: read the district's home page and its "Schools" pages and
   keep a link only when its text names exactly that school (every distinctive word of the name, plus
   elementary/middle/high when the name has it) and no other school in the district matches the same link.
Only empty website fields are filled; each filled org is marked 'new' so the next crawl visits it.
"""
import argparse, asyncio, re, time, urllib.parse

import rma

GENERIC = set("school schools elementary elem middle high senior junior jr sr the of and at for county city public charter "
              "academy center centre primary intermediate learning early childhood k-8 k8 k-12 es ms hs magnet program "
              "campus upper lower district schl sch el inc".split())
LEVEL = re.compile(r"\b(elementary|middle|high|primary|intermediate|junior|k-?8)\b")
SKIP = re.compile(r"facebook|twitter|instagram|youtube|linkedin|google\.|x\.com|mailto:|tel:|javascript:|\.gov\b|reportcard|"
                  r"\.(pdf|jpe?g|png|gif|docx?|xlsx?|pptx?|mp4|zip)(\?|$)", re.I)
STATE_NAMES = {"GA": "georgia", "AZ": "arizona", "MO": "missouri", "AL": "alabama", "MN": "minnesota"}
SCHOOLS_LINK = re.compile(r"\b(our schools|schools|find a school|school directory|school websites|campuses|locations)\b", re.I)
TEMPLATES = {   # {s} = the name's main word(s) run together, e.g. "appling", "jeffdavis"
    "GA": ["{s}.k12.ga.us", "{s}schools.org", "{s}countyschools.org", "{s}county.k12.ga.us", "{s}.k12.ga.us/district",
           "{s}city.k12.ga.us", "{s}cityschools.org", "{s}cs.org", "{s}boe.org"],
}
DEFAULT = ["{s}schools.org", "{s}.k12.{st}.us", "{s}district.org", "{s}sd.org", "{s}.org"]


def words(name):
    return re.findall(r"[a-z0-9]+", name.lower().replace("'", ""))


def slugs(name):
    w = [x for x in words(name) if x not in GENERIC]
    out = []
    if w:
        out.append(w[0])
        if len(w) > 1:
            out.append("".join(w[:2]))
    return out


SEM = None   # at most 20 districts at once


async def find_district(c, oid, name, st):
    async with SEM:
        return await _find_district(c, oid, name, st)


async def _find_district(c, oid, name, st):
    key = [x for x in words(name) if x not in GENERIC]
    if not key or re.search(r"resa|department|corrections|juvenile|commission", name, re.I):
        return ""
    for s in slugs(name):
        for t in TEMPLATES.get(st, []) + DEFAULT:
            url = "https://" + t.format(s=s, st=st.lower())
            html, final = await c.get(url, oid)
            if not html:
                continue
            m = re.search(r"(?is)<title[^>]*>(.*?)</title>", html)
            head = (m.group(1) if m else "") + " " + " ".join(re.findall(r"(?is)<h1[^>]*>(.*?)</h1>", html)[:2])
            head = re.sub(r"<[^>]+>", " ", head).lower()
            body = re.sub(r"<[^>]+>", " ", html).lower()
            other = {"county": "city", "city": "county"}
            wrong_kind = any(w in name.lower().split() and re.search(rf"\b{o}\b", head) and not re.search(rf"\b{w}\b", head)
                             for w, o in other.items())
            in_state = re.search(rf"\b{STATE_NAMES.get(st, '#')}\b|[, ]{st.lower()}\.? +\d{{5}}\b", body)   # Georgia / ", GA 31510"
            if all(re.search(rf"\b{re.escape(k)}\b", head) for k in key) and re.search(r"school|district|board of education", head) \
                    and in_state and not wrong_kind:
                p = urllib.parse.urlparse(final)
                return f"{p.scheme}://{p.netloc}"
    return ""


def anchors(html, base):
    from bs4 import BeautifulSoup
    out = []
    for a in BeautifulSoup(html, "html.parser").find_all("a", href=True):
        txt = " ".join(a.get_text(" ").split()) or a.get("title", "") or a.get("aria-label", "")
        try:
            href = urllib.parse.urljoin(base, a["href"]).split("#")[0]
        except ValueError:
            continue
        if href.startswith("http") and not SKIP.search(href):
            out.append((txt, href))
    return out


def match(school, links, home):
    w = words(school)
    key = [x for x in w if x not in GENERIC]
    lvl = LEVEL.search(" ".join(w))
    need = key + ([lvl.group(1)] if lvl else [])
    if not key:
        return set()
    hits = set()
    for txt, href in links:
        t = " ".join(words(txt))
        if len(t) > 80 or href.rstrip("/") == home.rstrip("/"):
            continue
        if all(re.search(rf"\b{re.escape(k)}\b", t) for k in need):
            hits.add(href.rstrip("/"))
    return hits


async def find_schools(c, did, dsite, schools):
    async with SEM:
        return await _find_schools(c, did, dsite, schools)


async def _find_schools(c, did, dsite, schools):
    home, base = await c.home(dsite, "L" + did)
    if not home:
        return {}
    links = anchors(home, base)
    for txt, href in [x for x in links if SCHOOLS_LINK.search(x[0])][:3]:
        h, final = await c.get(href, "L" + did)
        if h:
            links += anchors(h, final)
    found = {oid: match(name, links, base) for oid, name in schools}
    used = {}
    for oid, hs in found.items():
        for h in hs:
            used.setdefault(h, set()).add(oid)
    # one link per school, and a link that matches two schools (a "Schools" page) belongs to neither
    return {oid: next(iter(hs)) for oid, hs in found.items() if len(hs) == 1 and len(used[next(iter(hs))]) == 1}


async def main(a):
    global SEM
    SEM = asyncio.Semaphore(20)
    con = rma.db()
    st = a.states.upper().split(",")
    q = ",".join("?" * len(st))
    c = rma.Crawler(con, 20, 1.5, a.browser)
    if a.browser:
        await c.start_browser()
    t0 = time.time()
    # 1. districts
    dists = con.execute(f"select id, name, state from orgs where kind='district' and website='' and state in ({q})", st).fetchall()
    got = await asyncio.gather(*(find_district(c, oid, n, s) for oid, n, s in dists))
    nd = 0
    for (oid, n, s), url in zip(dists, got):
        if url:
            nd += 1
            print(f"district  {s} {n} -> {url}")
            if not a.dry:
                con.execute("update orgs set website=?, status='new', crawled_at=null where id=? and website=''", (url, oid))
    con.commit()
    print(f"districts: {nd} of {len(dists)} found ({time.time() - t0:.0f}s)", flush=True)
    # 2. schools, from their district's site (including districts found just now, unless --dry)
    rows = con.execute(f"""select s.id, s.name, s.district_id, d.website from orgs s join orgs d
                           on d.kind='district' and d.district_id=s.district_id
                           where s.kind='school' and s.website='' and d.website!='' and s.state in ({q})""", st).fetchall()
    by = {}
    for oid, name, did, dsite in rows:
        by.setdefault((did, dsite), []).append((oid, name))
    res = await asyncio.gather(*(find_schools(c, did, dsite, lst) for (did, dsite), lst in by.items()))
    names = {oid: name for oid, name, _, _ in rows}
    ns = 0
    for m in res:
        for oid, url in m.items():
            ns += 1
            if ns <= 60 or a.dry:
                print(f"school    {names[oid]} -> {url}")
            if not a.dry:
                con.execute("update orgs set website=?, status='new', crawled_at=null where id=? and website=''", (url, oid))
    con.commit()
    await c.close()
    print(f"schools: {ns} of {len(rows)} found in {len(by)} district sites ({time.time() - t0:.0f}s)")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--states", required=True)
    p.add_argument("--dry", action="store_true")
    p.add_argument("--browser", action="store_true", help="run each page's JavaScript (menus built in the browser)")
    asyncio.run(main(p.parse_args()))
