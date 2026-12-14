"""Second look at the people the AI supervisor reader wasn't sure of ("medium" confidence).

For each one, open the page Claude read and check that the person's name is printed there with their title
next to it (the title's distinctive words within a few hundred characters of the name). Those that pass are
loaded like high-confidence people; the rest stay on the review list (out/agent_review.csv) for the owner.
Costs nothing: no Claude calls, one visit per page, robots.txt respected.

    python agent_verify.py            # every unsure person in sources/agent/run_*.json not yet decided
"""
import csv, json, re, sys, time
from pathlib import Path

from agent_extract import UA, allowed
import load_agent_people

ROOT = Path(__file__).parent
STOP = set("and of the for to in at with a an or de la".split())
HONOR = re.compile(r"^(dr|mr|mrs|ms|miss|mx)\.?\s+|,?\s+(ph\.?d|ed\.?d|ed\.?s|m\.?ed|m\.?a|m\.?s|lmsw|lcsw|nbct|jr|sr|ii|iii)\.?$", re.I)


def norm(s):
    return " ".join(re.sub(r"[^a-z0-9' -]", " ", s.lower()).split())


def name_at(text, name):
    """Positions in text where the name appears (first + last, allowing a middle name or initial)."""
    n = HONOR.sub("", HONOR.sub("", name.strip())).strip()
    parts = [p for p in norm(n).split() if len(p) > 1]
    if len(parts) < 2:
        return []
    first, last = re.escape(parts[0]), re.escape(parts[-1])
    rx = re.compile(rf"\b{first}\b(?:\s+[\w'-]+\.?){{0,2}}\s+{last}\b|\b{last},\s*{first}\b")
    return [m.start() for m in rx.finditer(text)]


def title_near(text, pos, title, others=()):
    """The title printed right after the name (the usual card layout), before the next person on the page starts.
    A title printed in front of the name can't be told apart from the previous person's, so those stay for review."""
    words = [w for w in norm(title).split() if len(w) >= 4 and w not in STOP]
    if not words:
        return False
    end = min([pos + 180] + [o for o in others if o > pos + 2])
    after = text[pos:end]
    return all(re.search(rf"\b{re.escape(w[:6])}", after) for w in words)


def main():
    files = sorted((ROOT / "sources" / "agent").glob("run_*.json"))
    todo = {}   # page url -> [(file, district index, person index)]
    data = {f: json.loads(f.read_text()) for f in files}
    for f, d in data.items():
        for di, dist in enumerate(d["districts"]):
            for pi, p in enumerate(dist.get("people", [])):
                if p.get("confidence") != "high" and not p.get("checked") and p.get("source", "").startswith("http"):
                    todo.setdefault(p["source"], []).append((f, di, pi))
    print(f"{sum(len(v) for v in todo.values())} unsure people on {len(todo)} pages")
    if not todo:
        return
    from playwright.sync_api import sync_playwright
    ok = no = 0
    rp = {}
    with sync_playwright() as pw:
        br = pw.chromium.launch()
        page = br.new_context(user_agent=UA).new_page()
        for url, refs in todo.items():
            try:
                text = ""
                if allowed(rp, url):
                    page.goto(url, timeout=30000, wait_until="domcontentloaded")
                    try:
                        page.wait_for_load_state("networkidle", timeout=8000)
                    except Exception:
                        pass
                    text = norm(page.evaluate("() => document.body ? document.body.innerText : ''"))
            except Exception as e:
                text = ""
                print(f"  could not open {url}: {type(e).__name__}")
            # where everyone Claude found on this page appears, so one person's window stops at the next person
            names = {q.get("name", "") for f_, d_ in data.items() for dist in d_["districts"] for q in dist.get("people", []) if q.get("source") == url}
            for f, di, pi in refs:
                p = data[f]["districts"][di]["people"][pi]
                others = sorted(x for n in names if n != p.get("name") for x in name_at(text, n)) if text else []
                good = bool(text) and any(title_near(text, pos, p.get("title", ""), others) for pos in name_at(text, p.get("name", "")))
                p["checked"] = time.strftime("%Y-%m-%d")
                if good:
                    p["confidence"], p["verified"] = "high", "name and title found together on the page"
                    ok += 1
                else:
                    no += 1
            time.sleep(1.5)
        br.close()
    for f, d in data.items():
        f.write_text(json.dumps(d, indent=1))
    print(f"confirmed {ok}, left for review {no}")
    # load the confirmed ones (already-loaded people are skipped by the database), and rewrite the review list
    load_agent_people.main([str(f) for f in files], str(ROOT / "out" / "agent_review.csv"))


if __name__ == "__main__":
    main()
