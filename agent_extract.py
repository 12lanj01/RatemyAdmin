"""Find supervisors on district websites with a real browser plus an AI read of each leadership page.

The supervisor pilot (Dec 2026) showed that reading district Administration / Departments / Curriculum /
Special Services pages finds supervisors accurately (17 of 17 spot checks exact), but a third of sites only
show names once their scripts run. This script opens those pages in headless Chromium, so scripts run, then
asks Claude to copy out the people with supervisory instructional or program titles.

  python agent_extract.py --states NJ,TX --limit 200 [--max-minutes 300] [--model claude-haiku-5-5]
  python agent_extract.py --states ALL --limit 20   # every state with unread districts, 20 each

Needs ANTHROPIC_API_KEY. Writes sources/agent/run_<date>_<states>.json (the same shape the pilot used),
then loads the high-confidence people with load_agent_people.py; the rest go to out/agent_review.csv.
Each district is marked with orgs.ai_at so later runs move on to districts not read yet.
Respects robots.txt and waits between requests to the same site.
"""
import argparse, json, os, re, sqlite3, sys, time, urllib.robotparser
from datetime import date
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx
from itertools import zip_longest

ROOT = Path(__file__).parent
DB = ROOT / "rma.sqlite"
UA = "RateMySchoolAdminBot/1.0 (+https://ratemyschooladmin.com/about)"
API = "https://api.anthropic.com/v1/messages"
LINK_WORDS = re.compile(r"administrat|leadership|central office|district office|departments?|curriculum|instruction|special (services|education|programs)|"
                        r"student services|pupil services|student support|staff directory|directory|our team|admin team|contact us|who.?s who", re.I)
SKIP_LINKS = re.compile(r"calendar|menu|lunch|board (meeting|minutes|agenda)|policy|employment|jobs|careers|login|facebook|twitter|instagram|youtube|\.pdf$", re.I)
MAX_PAGES = 5
MAX_CHARS = 14000
THIN = 400  # a page with less text than this is a block, a challenge or an empty shell: don't pay to read it

PROMPT = """You are reading pages from a US school district's website to find administrators for a public directory.
District: {district} ({state}).

Copy out every person shown with a SUPERVISORY instructional or program title:
- Include: "Supervisor of ..." (any subject or program), "Director of ..." for curriculum, instruction, special education/services, student or pupil services, ELL/bilingual, assessment/testing, gifted, CTE, counseling, athletics, early childhood, professional learning; "Coordinator of/for ..." or "... Coordinator" for an academic or student-services program; instructional supervisors at a school.
- Leave out: superintendents, assistant/deputy superintendents, business administrators, treasurers, CFOs, principals, assistant principals, deans, teachers without a coordinator title, and non-instructional roles (food service, nutrition, transportation, maintenance, facilities, custodial, security, payroll, HR, purchasing, technology/IT, secretaries, clerks).
- Copy names and titles exactly as shown. Never guess or complete a name. Skip titles with no name.
- "where" is "district" unless the page ties the person to one school; then give that school's name.
- confidence: "high" when the name and title are clearly paired, "medium" when the pairing is unclear.

Reply with JSON only: {{"people": [{{"name": "...", "title": "...", "where": "district", "source": "<page url>", "confidence": "high"}}]}}

Pages:
{pages}"""


def allowed(rp_cache, url):
    host = urlparse(url).scheme + "://" + urlparse(url).netloc
    if host not in rp_cache:
        rp = urllib.robotparser.RobotFileParser()
        try:
            r = httpx.get(host + "/robots.txt", headers={"User-Agent": UA}, timeout=15, follow_redirects=True)
            rp.parse(r.text.splitlines() if r.status_code == 200 else [])
        except Exception:
            rp.parse([])
        rp_cache[host] = rp
    return rp_cache[host].can_fetch(UA, url)


def page_text(page, url):
    page.goto(url, timeout=30000, wait_until="domcontentloaded")
    try:
        page.wait_for_load_state("networkidle", timeout=8000)
    except Exception:
        pass
    text = page.evaluate("() => document.body ? document.body.innerText : ''")
    if len(text.strip()) < THIN:
        # some district sites build the page with script after load: give it a few more seconds
        page.wait_for_timeout(5000)
        text = page.evaluate("() => document.body ? document.body.innerText : ''")
    links = page.evaluate("""() => [...document.querySelectorAll('a[href]')].map(a => [a.innerText.trim().slice(0, 80), a.href])""")
    return " ".join(text.split())[:MAX_CHARS], links


def pick_links(home, links):
    host = urlparse(home).netloc.replace("www.", "")
    seen, out = set(), []
    for label, href in links:
        h = href.split("#")[0]
        if not h.startswith("http") or h in seen or urlparse(h).netloc.replace("www.", "") != host:
            continue
        key = f"{label} {h}"
        if LINK_WORDS.search(key) and not SKIP_LINKS.search(key):
            seen.add(h)
            # department and curriculum pages beat a generic contact page
            score = 0 if re.search(r"curriculum|special|student|pupil|department|administrat|leadership|central", key, re.I) else 1
            out.append((score, h))
    return [h for _, h in sorted(out)][:MAX_PAGES - 1]


class ApiTrouble(Exception):
    """The Claude API refused the call (out of credit, bad key, overloaded): not the district's fault."""


def ask_claude(key, model, district, state, pages):
    body = "\n\n".join(f"=== {u} ===\n{t}" for u, t in pages)
    r = httpx.post(API, timeout=120, headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                   json={"model": model, "max_tokens": 4000,
                         "messages": [{"role": "user", "content": PROMPT.format(district=district, state=state, pages=body)}]})
    if r.status_code in (400, 401, 402, 403, 429, 500, 529):
        raise ApiTrouble(f"{r.status_code}: {r.text[:160]}")
    r.raise_for_status()
    data = r.json()
    text = "".join(b.get("text", "") for b in data.get("content", []))
    m = re.search(r"\{.*\}", text, re.S)
    people = json.loads(m.group(0)).get("people", []) if m else []
    use = data.get("usage", {})
    return [p for p in people if isinstance(p, dict)], use.get("input_tokens", 0), use.get("output_tokens", 0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--states", required=True)
    ap.add_argument("--limit", type=int, default=100)
    ap.add_argument("--max-minutes", type=float, default=300)
    ap.add_argument("--model", default=os.environ.get("AGENT_MODEL", "claude-haiku-5-5"))
    ap.add_argument("--reread", action="store_true", help="also re-read districts already read (oldest first) once none are left unread")
    ap.add_argument("--redo-thin", action="store_true",
                    help="re-read districts whose last AI pass saw only a near-empty home page")
    a = ap.parse_args()
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        sys.exit("ANTHROPIC_API_KEY is not set: add it as a repository secret (Settings > Secrets and variables > Actions).")
    states = [s.strip().upper() for s in a.states.split(",") if s.strip()]
    db = sqlite3.connect(DB)
    try:
        db.execute("alter table orgs add column ai_at real")
    except sqlite3.OperationalError:
        pass
    if states == ["ALL"]:   # every state that still has unread districts, biggest backlog first
        states = [st for (st,) in db.execute("""select state from orgs where kind='district' and ai_at is null
            and coalesce(website,'') like 'http%' and website not like '%n/a%' group by state order by count(*) desc""")]
        if not states:
            print("every district with a website has been read; nothing to do"); return
    if a.redo_thin:
        thin = set()
        for f in sorted((ROOT / "sources" / "agent").glob("run_*.json")):
            for r in json.loads(f.read_text()).get("districts", []):
                if r.get("status") == "thin_page" or (r.get("status") in ("none_listed", "unreachable") and len(set(r.get("pages", []))) <= 1):
                    thin.add(r["id"])
                elif r.get("people") or len(set(r.get("pages", []))) > 1:
                    thin.discard(r["id"])
        if thin:
            db.execute(f"update orgs set ai_at=null where kind='district' and district_id in ({','.join('?'*len(thin))})", tuple(thin))
            db.commit()
        print(f"re-reading up to {len(thin)} districts that showed a near-empty page last time")
    # districts marked "unreachable" only because the Claude API refused the call (e.g. credit ran out on Dec 18)
    # were never really read: put them back in the queue
    api_fail = set()
    for f in sorted((ROOT / "sources" / "agent").glob("run_*.json")):
        for r in json.loads(f.read_text()).get("districts", []):
            if r.get("status") in ("unreachable", "api_error") and "api.anthropic.com" in r.get("note", "") or r.get("status") == "api_error":
                api_fail.add(r["id"])
            elif r.get("status") in ("found", "none_listed", "thin_page"):
                api_fail.discard(r["id"])
    if api_fail:
        db.execute(f"update orgs set ai_at=null where kind='district' and district_id in ({','.join('?'*len(api_fail))})", tuple(api_fail))
        db.commit()
        print(f"re-queued {len(api_fail)} districts whose last read failed on the Claude API, not the site")
    # the limit is per state; states take turns (one district each) so a run that hits its time limit covers them all
    per = {}
    for st in states:
        per[st] = db.execute("""select o.id, o.district_id, o.name, o.state, o.website from orgs o
            where o.kind='district' and o.state=? and coalesce(o.website,'') like 'http%' and o.website not like '%n/a%'
              and (o.ai_at is null or ?)
            order by (o.ai_at is not null), o.ai_at,
                     (select count(*) from admins a where a.org_id=o.id and a.role='supervisor'),
                     (select count(*) from orgs s where s.district_id=o.district_id and s.kind='school') desc
            limit ?""", (st, 1 if a.reread else 0, a.limit)).fetchall()
    rows = [r for group in zip_longest(*per.values()) for r in group if r]
    print("districts to read: " + ", ".join(f"{st} {len(v)}" for st, v in per.items()))
    from playwright.sync_api import sync_playwright
    start, rp_cache, out, tin, tout, api_errors = time.time(), {}, {s: [] for s in states}, 0, 0, 0
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        ctx = browser.new_context(user_agent=UA)
        page = ctx.new_page()
        for n, (oid, lea, name, st, web) in enumerate(rows, 1):
            if (time.time() - start) / 60 > a.max_minutes:
                print("time limit reached"); break
            rec = {"id": lea, "name": name, "status": "found", "pages": [], "people": [], "note": ""}
            try:
                if not allowed(rp_cache, web):
                    rec["status"] = "blocked"; raise StopIteration
                text, links = page_text(page, web)
                pages = [(page.url, text)]
                rec["pages"].append(page.url)
                # pages where supervisors were found before go first (the crawler's or an earlier AI pass)
                known = [u for (u,) in db.execute(
                    "select source_url from admins where org_id=? and role='supervisor' and source_url like 'http%'"
                    " and gone_at is null group by source_url order by count(*) desc limit 3", (oid,))]
                for u in ([k for k in known if k != page.url] + [x for x in pick_links(page.url, links) if x not in known])[:MAX_PAGES - 1]:
                    if not allowed(rp_cache, u):
                        continue
                    time.sleep(1.5)
                    try:
                        t, _ = page_text(page, u)
                        if t:
                            pages.append((u, t)); rec["pages"].append(u)
                    except Exception as e:
                        rec["note"] += f"skip {u}: {type(e).__name__}; "
                if sum(len(t) for _, t in pages) < THIN * len(pages) and len(pages) == 1:
                    rec["status"] = "thin_page"
                    rec["note"] += f"title: {page.title()[:80]!r}; text: {text[:160]!r}"
                    raise StopIteration
                people, i, o = ask_claude(key, a.model, name, st, pages)
                tin += i; tout += o
                rec["people"] = people
                if not people:
                    rec["status"] = "none_listed"
            except StopIteration:
                pass
            except ApiTrouble as e:
                rec["status"] = "api_error"; rec["note"] += f"Claude API: {str(e)[:160]}"
                api_errors += 1
            except Exception as e:
                rec["status"] = "unreachable"; rec["note"] += f"{type(e).__name__}: {str(e)[:120]}"
            if rec["status"] != "api_error":     # an API refusal leaves the district in the queue
                api_errors = 0
                db.execute("update orgs set ai_at=? where id=?", (time.time(), oid)); db.commit()
            out[st].append(rec)
            if api_errors >= 3:
                print(f"stopping: the Claude API refused 3 calls in a row ({rec['note'][-160:]}). "
                      "If it says the credit balance is too low, add credit in the Anthropic Console; the districts stay queued.")
                break
            print(f"{n}/{len(rows)} {st} {name}: {rec['status']}, {len(rec['people'])} people  (tokens so far: {tin:,} in, {tout:,} out)", flush=True)
        browser.close()
    stamp = date.today().isoformat()
    files = []
    for st, recs in out.items():
        if not recs:
            continue
        f = ROOT / "sources" / "agent" / f"run_{stamp}_{st}.json"
        f.parent.mkdir(parents=True, exist_ok=True)
        old = json.loads(f.read_text())["districts"] if f.exists() else []
        f.write_text(json.dumps({"state": st, "districts": old + recs}, indent=1))
        files.append(str(f))
    print(f"done: {sum(len(r) for r in out.values())} districts, {sum(len(x['people']) for r in out.values() for x in r)} people; "
          f"model {a.model}; tokens {tin:,} in, {tout:,} out")
    if files:
        import load_agent_people
        load_agent_people.main(files, str(ROOT / "out" / "agent_review.csv"))


if __name__ == "__main__":
    main()
