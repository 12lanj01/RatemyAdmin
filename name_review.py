"""Second look at crawled names that don't start with a known first name ("Hudson HSLT", "Cecil Floyd"
on a page about Cecil Floyd Elementary, "Malcom Fields, Principal of the Month"). Claude reads each name with
its title and the page it came from and says whether it is a real person holding that job.

    python name_review.py [--limit 3000] [--model claude-haiku-5-5]      # needs ANTHROPIC_API_KEY

Answers are kept in sources/name_review.csv (name, title, verdict, why), so each name is asked about once.
audit.py hides rows whose verdict is not_person or not_role. Runs after the supervisors reader
(supervisors_ai.yml), so new crawl results are checked as they arrive; a run with nothing new costs nothing.
"""
import argparse, collections, csv, json, os, re, sqlite3, sys, time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "sources" / "name_review.csv"
API = "https://api.anthropic.com/v1/messages"
BATCH = 80

PROMPT = """These lines were copied automatically from US school websites for a public directory of school administrators.
Each line is: id | name | title | page address. Some "names" are really page text (menu items, headings, school names,
news headlines), and some are real people whose "title" isn't their job (an award, a quote, a student, a coach).

For each id, answer one verdict:
- "person": a real human name, and the title could be that person's school administrator job
- "not_person": not a human name (a heading, button, school or place, program, phrase)
- "not_role": a human name, but the title shows they don't hold that job (award, student, parent, teacher quote, sports coach, a news item about someone else)
Unusual or non-English first names are normal: judge by whether it reads as a name, not by how common it is.

Reply with JSON only: {{"answers": [{{"id": 1, "verdict": "person", "why": "<5 words>"}}]}}

{lines}"""


def known_first_names(con):
    c = collections.Counter()
    for (n,) in con.execute("select name from admins where source in ('state','opra','county')"):
        t = re.findall(r"[a-zà-ÿ'’\-]+", (n or "").lower())
        t = [x for x in t if len(x) > 1]
        if t:
            c[t[0]] += 1
    for line in open(ROOT / "sources" / "nicknames.csv"):
        a, _, b = line.strip().split(",")[:3]
        c[a] += 2; c[b] += 2
    return {k for k, v in c.items() if v >= 2}


def load_done():
    if not OUT.exists():
        return {}
    return {(r["name"], r["title"]): r for r in csv.DictReader(open(OUT))}


def candidates(con, done):
    known = known_first_names(con)
    seen, out = set(), []
    for name, title, url in con.execute("""select name, title, source_url from admins
                                            where coalesce(source,'scrape') in ('scrape','agent') order by found_at desc"""):
        key = (name or "", title or "")
        if key in done or key in seen:
            continue
        t = [x for x in re.findall(r"[a-zà-ÿ'’\-]+", (name or "").lower()) if len(x) > 1]
        odd_title = len(title or "") > 70 or re.search(r"[“”\"!?]|of the month|honor roll|message|corner|letter|newsletter", title or "", re.I)
        if not t or t[0] not in known or odd_title:
            seen.add(key)
            out.append((name, title or "", url or ""))
    return out


def ask(key, model, items):
    lines = "\n".join(f"{i} | {n} | {t[:120]} | {u[:120]}" for i, (n, t, u) in enumerate(items, 1))
    for attempt in range(3):
        try:
            r = httpx.post(API, timeout=120, headers={"x-api-key": key, "anthropic-version": "2023-06-01",
                                                      "content-type": "application/json"},
                           json={"model": model, "max_tokens": 6000,
                                 "messages": [{"role": "user", "content": PROMPT.format(lines=lines)}]})
            r.raise_for_status()
            data = r.json()
            text = "".join(b.get("text", "") for b in data.get("content", []))
            m = re.search(r"\{.*\}", text, re.S)
            ans = json.loads(m.group(0)).get("answers", []) if m else []
            use = data.get("usage", {})
            return ans, use.get("input_tokens", 0), use.get("output_tokens", 0)
        except Exception as e:
            print("  retry after", type(e).__name__, str(e)[:120])
            time.sleep(5 * (attempt + 1))
    return [], 0, 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=3000)
    ap.add_argument("--model", default=os.environ.get("AGENT_MODEL", "claude-haiku-5-5"))
    ap.add_argument("--dry", action="store_true", help="only count what would be asked")
    a = ap.parse_args()
    con = sqlite3.connect(os.environ.get("RMA_DB") or ROOT / "rma.sqlite")
    done = load_done()
    todo = candidates(con, done)[:a.limit]
    print(f"name review: {len(done)} already answered, {len(todo)} to ask")
    if a.dry or not todo:
        return
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        sys.exit("ANTHROPIC_API_KEY is not set")
    new = OUT.exists()
    f = open(OUT, "a", newline="")
    w = csv.DictWriter(f, fieldnames=["name", "title", "verdict", "why", "url", "checked"])
    if not new:
        w.writeheader()
    tin = tout = 0
    tally = collections.Counter()
    for s in range(0, len(todo), BATCH):
        items = todo[s:s + BATCH]
        ans, i, o = ask(key, a.model, items)
        tin += i; tout += o
        for x in ans:
            try:
                n, t, u = items[int(x["id"]) - 1]
            except (KeyError, ValueError, IndexError, TypeError):
                continue
            v = x.get("verdict")
            if v not in ("person", "not_person", "not_role"):
                continue
            tally[v] += 1
            w.writerow({"name": n, "title": t, "verdict": v, "why": (x.get("why") or "")[:80], "url": u,
                        "checked": time.strftime("%Y-%m-%d")})
        f.flush()
    f.close()
    print(f"name review: {dict(tally)}; model {a.model}; tokens {tin:,} in, {tout:,} out")


if __name__ == "__main__":
    main()
