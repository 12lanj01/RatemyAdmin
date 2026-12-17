"""Weekly spot check: picks random people from the published list and looks for each name on their school's or
district's own website, then keeps a running miss rate per state and source.

    python spotcheck.py [--n 200] [--browser]

A name missing from a website doesn't prove the listing is wrong (many sites don't list staff), so the useful number
is the rate: among sites that loaded and list at least some staff, how often is our person there? A state source
whose rate falls well below the others is going stale, and is a candidate for confirm-only (audit.py CONFIRM_ONLY).
A confirmed name also counts as a fresh check for that person (admins.seen_at).

Writes out/spotcheck.md and keeps every result in the `checks` table of rma.sqlite.
"""
import argparse, asyncio, json, random, re, sqlite3, time
from collections import defaultdict
from pathlib import Path

import rma

WINDOW_DAYS, MIN_CHECKS, WARN_RATE = 120, 15, 0.6


def text_of(html):
    return " ".join(re.sub(r"<[^>]+>", " ", re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", html)).split()).lower()


async def check(c, person, site):
    """confirmed / last_name_only / not_listed / no_staff_pages / unreachable, plus the page where it was found."""
    home, base = await c.home(site, "spotcheck")
    if not home:
        return "unreachable", ""
    pages = [(base, home)]
    links = rma.candidate_links(home, base, limit=6)
    if len(links) < 2:
        root = "{0.scheme}://{0.netloc}".format(rma.urllib.parse.urlparse(base))
        links += [root + g for g in rma.GUESS_PATHS]
    for link in links[:8]:
        h, final = await c.get(link, "spotcheck")
        if h:
            pages.append((final, h))
    name = " ".join(person["name"].split()).lower()
    parts = name.split()
    first, lastn = parts[0], parts[-1]
    staff = False
    for url, h in pages:
        t = text_of(h)
        if name in t or re.search(rf"\b{re.escape(first)}\b(?:\s+[\w'-]+\.?){{0,2}}\s+{re.escape(lastn)}\b", t):   # middle names/initials
            return "confirmed", url
        staff = staff or bool(rma.extract_people(h, url))
    if any(re.search(rf"\b{re.escape(lastn)}\b", text_of(h)) for _, h in pages):
        return "last_name_only", ""
    return ("not_listed" if staff else "no_staff_pages"), ""


async def main(a):
    con = rma.db()
    con.execute("create table if not exists checks(at real, state text, source text, role text, name text, org text,"
                " site text, result text, url text)")
    people = json.loads(Path("out/admins.json").read_text())
    web = {}
    for oid, did, kind, site in con.execute("select id, district_id, kind, website from orgs where website!=''"):
        web[oid] = site
        if kind == "district":
            web["district:" + did] = site
    roles = ("superintendent", "principal", "assistant_principal") + (("supervisor",) if a.audit else ())
    pool = [p for p in people if p["role"] in roles
            and (web.get(p.get("schoolId") or "") or web.get("district:" + p["districtId"]))]
    random.seed(a.seed or time.time())
    sample = []
    if a.audit:   # accuracy audit: equal shares of superintendents, supervisors and principals, from random states
        for role in ("superintendent", "supervisor", "principal"):
            lst = [p for p in pool if p["role"] == role]
            sample += random.sample(lst, min(len(lst), a.n // 3 + (1 if role == "principal" else 0) * (a.n % 3)))
    else:
        by_src = defaultdict(list)
        for p in pool:
            by_src[p["source"]].append(p)
        for src, lst in by_src.items():   # every source gets a share, so a small one isn't drowned out
            sample += random.sample(lst, min(len(lst), max(10, a.n * len(lst) // len(pool))))
    c = rma.Crawler(con, 10, 1.5, a.browser)
    if a.browser:
        await c.start_browser()

    gate = asyncio.Semaphore(8)

    async def one(p):
        site = web.get(p.get("schoolId") or "") or web.get("district:" + p["districtId"])
        try:
            async with gate:   # the time limit starts when this check starts, not while it waits its turn
                res, url = await asyncio.wait_for(check(c, p, site), 180)
        except Exception:
            res, url = "unreachable", ""
        con.execute("insert into checks values(?,?,?,?,?,?,?,?,?)",
                    (time.time(), p["state"], p["source"], p["role"], p["name"], p.get("schoolId") or p["districtId"], site, res, url))
        if res == "confirmed":   # counts as a fresh check of that person, under any source
            orgs = [p.get("schoolId")] if p.get("schoolId") else []
            orgs.append("L" + p["districtId"])
            con.execute(f"update admins set seen_at=? where name=? and org_id in ({','.join('?' * len(orgs))})",
                        (time.time(), p["name"], *orgs))
        if a.audit:
            audit_rows.append({"state": p["state"], "role": p["role"], "name": p["name"], "title": p.get("title", ""),
                               "school": p.get("school", ""), "district": p.get("district", ""), "source": p["source"],
                               "sourceUrl": p.get("sourceUrl", ""), "site": site, "result": res, "foundOn": url})
        return res
    audit_rows = []
    res = await asyncio.gather(*(one(p) for p in sample))
    if a.audit:
        import csv
        Path("out").mkdir(exist_ok=True)
        with open("out/accuracy_audit.csv", "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(audit_rows[0]))
            w.writeheader(); w.writerows(audit_rows)
        hist = Path("out/accuracy_history.csv")   # one row per role per audit, so accuracy can be followed month to month
        new = not hist.exists()
        with open(hist, "a", newline="") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["date", "role", "checked", "confirmed", "last_name_only", "not_listed", "no_staff_pages", "unreachable", "confirmed_share_of_checkable"])
            for role in ("superintendent", "supervisor", "principal"):
                rs = [r["result"] for r in audit_rows if r["role"] == role]
                print(f"audit {role}: " + ", ".join(f"{k} {rs.count(k)}" for k in sorted(set(rs))))
                ok, ln, nl = rs.count("confirmed"), rs.count("last_name_only"), rs.count("not_listed")
                w.writerow([time.strftime("%Y-%m-%d"), role, len(rs), ok, ln, nl, rs.count("no_staff_pages"), rs.count("unreachable"),
                            f"{(ok + ln) / max(1, ok + ln + nl):.2f}"])
    await c.close()
    con.commit()
    print(f"checked {len(sample)}:", dict(sorted(((r, res.count(r)) for r in set(res)), key=lambda t: -t[1])))
    report(con)


def report(con):
    since = time.time() - WINDOW_DAYS * 86400
    rows = con.execute("select state, source, result, name, site, at from checks where at>=?", (since,)).fetchall()
    agg = defaultdict(lambda: defaultdict(int))
    for st, src, res, *_ in rows:
        agg[(st, src)][res] += 1
    out = [f"# Spot check ({time.strftime('%Y-%m-%d')}, last {WINDOW_DAYS} days)", "",
           "Found = our person's full name appears on their school's or district's own website. Only sites that loaded",
           "and list some staff count toward the rate. Low rates mean the source is going stale (or the sites name people",
           "differently); a state source below " + f"{WARN_RATE:.0%} with at least {MIN_CHECKS} checks is flagged.", "",
           "| State | Source | Checks | Found | Not listed | Rate | |", "|---|---|---|---|---|---|---|"]
    flagged = []
    for (st, src), r in sorted(agg.items()):
        counted = r["confirmed"] + r["not_listed"] + r["last_name_only"]
        rate = r["confirmed"] / counted if counted else None
        warn = rate is not None and counted >= MIN_CHECKS and rate < WARN_RATE
        if warn:
            flagged.append(f"{st} {src}")
        out.append(f"| {st} | {src} | {sum(r.values())} | {r['confirmed']} | {r['not_listed'] + r['last_name_only']} | "
                   f"{'' if rate is None else f'{rate:.0%}'} | {'⚠ check this source' if warn else ''} |")
    tot = defaultdict(int)
    for r in agg.values():
        for k, v in r.items():
            tot[k] += v
    counted = tot["confirmed"] + tot["not_listed"] + tot["last_name_only"]
    out[2:2] = [f"Overall: {tot['confirmed']} of {counted} found ({tot['confirmed'] / counted:.0%})." if counted else "No checks yet.", ""]
    if flagged:
        out += ["", "Flagged: " + ", ".join(flagged)]
    miss = [r for r in rows if r[2] == "not_listed"][-25:]
    if miss:
        out += ["", "## Recent misses to look at by hand", ""] + [f"- {st} {nm} ({src}) — {site}" for st, src, _, nm, site, _ in miss]
    Path("out").mkdir(exist_ok=True)
    Path("out/spotcheck.md").write_text("\n".join(out) + "\n")
    print("\n".join(out[:4]))
    if flagged:
        print("flagged:", ", ".join(flagged))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--n", type=int, default=200)
    p.add_argument("--seed", type=int)
    p.add_argument("--browser", action="store_true")
    p.add_argument("--audit", action="store_true", help="equal thirds of superintendents, supervisors and principals; writes out/accuracy_audit.csv")
    a = p.parse_args()
    asyncio.run(main(a))
