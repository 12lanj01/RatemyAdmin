"""Supervisors for districts whose websites turn automated visitors away (a "Just a moment..." security check).

We don't get around those checks. Instead Claude uses web search, limited to the district's own website
(allowed_domains), and reads what the search engine has indexed. A person is kept only when a search
result from the district's own site, quoted in Claude's citation, contains their name.

  python search_reader.py --n 20            # test: writes out/search_reader_test.csv, changes nothing
  python search_reader.py --n 264 --apply   # also adds the kept people to rma.sqlite (source 'agent')

Picks districts from the by-hand list (site/data/todo.json): blocked, no supervisors yet, biggest first.
Cost: web search is $10 per 1,000 searches plus tokens; max_uses caps searches per district.
"""
import argparse, csv, json, os, re, sqlite3, sys, time
from pathlib import Path
from urllib.parse import urlparse

import httpx

ROOT = Path(__file__).parent
API = "https://api.anthropic.com/v1/messages"
OUT = ROOT / "out" / "search_reader_test.csv"
DONE = ROOT / "sources" / "agent" / "search_done.json"

PROMPT = """Find the administrators who work at the district office of {name} ({state}), a US public school district,
using only its official website ({domain}). Search for its staff directory, departments, curriculum and instruction,
special education / student services, and leadership pages.

List people whose job is a district-level administrator below the superintendent: assistant or deputy
superintendents, directors, supervisors and coordinators of programs or departments (curriculum, special education,
technology, human resources, athletics, etc.). Leave out the superintendent, principals, teachers, secretaries,
board members, and anyone you only infer.

Only list a person if a search result you cite states both their name and their job. Reply with JSON only:
{{"people": [{{"name": "First Last", "title": "exact job title as written", "url": "the page that lists them"}}]}}
If you can't find any, reply {{"people": []}}."""


def ask(key, model, name, state, domain):
    body = {"model": model, "max_tokens": 2500,
            "tools": [{"type": "web_search_20250305", "name": "web_search", "max_uses": 3, "allowed_domains": [domain]}],
            "messages": [{"role": "user", "content": PROMPT.format(name=name, state=state, domain=domain)}]}
    r = httpx.post(API, timeout=180, json=body,
                   headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
    if r.status_code != 200:
        raise RuntimeError(f"API {r.status_code}: {r.text[:200]}")
    data = r.json()
    text, quotes, searches = "", [], 0
    for b in data.get("content", []):
        if b.get("type") == "text":
            text += b.get("text", "")
            for c in b.get("citations") or []:
                quotes.append((c.get("url", ""), (c.get("cited_text") or "") + " " + (c.get("title") or "")))
        elif b.get("type") == "server_tool_use":
            searches += 1
        elif b.get("type") == "web_search_tool_result" and isinstance(b.get("content"), list):
            for res in b["content"]:
                quotes.append((res.get("url", ""), res.get("title") or ""))
    m = re.search(r"\{.*\}", text, re.S)
    try:
        people = json.loads(m.group(0)).get("people", []) if m else []
    except json.JSONDecodeError:
        people = []
    use = data.get("usage", {})
    return people, quotes, searches, use.get("input_tokens", 0), use.get("output_tokens", 0)


def host(u):
    return urlparse(u if "://" in u else "https://" + u).netloc.lower().removeprefix("www.")


def supported(person, quotes, domain):
    """The person's last name (and first name or initial) appears in a citation or result title from the district's site."""
    parts = [p for p in re.findall(r"[A-Za-z'’\-]+", person.get("name", "")) if len(p) > 1]
    if len(parts) < 2:
        return False
    first, last = parts[0].lower(), parts[-1].lower()
    for u, q in quotes:
        h = host(u)
        if not (h == domain or h.endswith("." + domain)):
            continue
        ql = q.lower()
        if last in ql and (first in ql or re.search(rf"\b{first[0]}\.", ql)):
            return True
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--min-schools", type=int, default=20)
    ap.add_argument("--model", default=os.environ.get("AGENT_MODEL", "claude-haiku-5-5"))
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    key = os.environ.get("ANTHROPIC_API_KEY") or sys.exit("ANTHROPIC_API_KEY is not set")
    todo = json.loads((ROOT / "site" / "data" / "todo.json").read_text())
    done = json.loads(DONE.read_text()) if DONE.exists() else {}
    pick = sorted([r for r in todo if r["schools"] >= a.min_schools and not r["hasSup"] and r["lid"] not in done],
                  key=lambda r: -r["schools"])[:a.n]
    print(f"search reader: {len(pick)} districts (blocked sites, {a.min_schools}+ schools, no supervisors yet)")
    con = sqlite3.connect(os.environ.get("RMA_DB") or ROOT / "rma.sqlite")
    from roles import classify
    rows, tin, tout, nsearch, added = [], 0, 0, 0, 0
    for i, r in enumerate(pick, 1):
        domain = host(r["web"])
        try:
            people, quotes, s, ti, to = ask(key, a.model, r["name"], r["st"], domain)
        except Exception as e:
            print(f"{i}/{len(pick)} {r['st']} {r['name']}: error {str(e)[:160]}")
            if "credit" in str(e).lower():
                break
            continue
        tin += ti; tout += to; nsearch += s
        kept = 0
        for p in people:
            ok = supported(p, quotes, domain)
            role = classify(p.get("title", "")) or ""
            ok = ok and role in ("central_office", "supervisor")
            rows.append({"state": r["st"], "district": r["name"], "lid": r["lid"], "name": p.get("name", ""),
                         "title": p.get("title", ""), "role": role, "url": p.get("url", ""), "kept": "yes" if ok else "no"})
            if ok:
                kept += 1
                if a.apply:
                    org = con.execute("select id from orgs where kind='district' and district_id=?", (r["lid"],)).fetchone()
                    if org and not con.execute("select 1 from admins where org_id=? and lower(name)=lower(?)", (org[0], p["name"])).fetchone():
                        con.execute("insert into admins (org_id, name, title, role, email_domain, source_url, found_at, source)"
                                    " values (?,?,?,?,?,?,?,?)", (org[0], p["name"], p["title"], role, "", p.get("url") or r["web"], time.time(), "agent"))
                        added += 1
        done[r["lid"]] = {"at": time.strftime("%Y-%m-%d"), "found": len(people), "kept": kept}
        print(f"{i}/{len(pick)} {r['st']} {r['name']}: {len(people)} found, {kept} kept, {s} searches")
    OUT.parent.mkdir(exist_ok=True)
    with open(OUT, "w", newline="") as f:
        w = csv.DictWriter(f, ["state", "district", "lid", "name", "title", "role", "url", "kept"])
        w.writeheader(); w.writerows(rows)
    if a.apply:
        con.commit()
        DONE.write_text(json.dumps(done, indent=0))
    cost = nsearch * 0.01
    print(f"search reader: {sum(1 for x in rows if x['kept'] == 'yes')} kept of {len(rows)} found; {nsearch} searches "
          f"(${cost:.2f}), tokens {tin:,} in / {tout:,} out; added {added} -> {OUT}")


if __name__ == "__main__":
    main()
