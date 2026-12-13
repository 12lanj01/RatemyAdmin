"""Load people that agents read off district websites (the supervisor pilot, and later the crawler's AI step).

Input: one or more JSON files shaped like
  {"state": "NJ", "districts": [{"id": "<NCES district id>", "people": [{"name", "title", "where", "source", "confidence"}]}]}
Only "high" confidence people are loaded; the rest are written to a review CSV for the owner.
Usage: python load_agent_people.py results1.json [results2.json ...] [--review out/agent_review.csv]
"""
import csv, json, re, sqlite3, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "states"))
from roles import classify

ROOT = Path(__file__).parent
DB = ROOT / "rma.sqlite"
HONOR = re.compile(r"^(mr|mrs|ms|miss|dr|mx)\.?\s+", re.I)
SUFFIX = re.compile(r",?\s+(ed\.?d|ph\.?d|m\.?ed|m\.?a|m\.?s|lpc|ncsp|bcba|cas)\.?$", re.I)


def tidy_name(n):
    n = " ".join(str(n or "").split())
    n = SUFFIX.sub("", n)
    if "," in n and len(n.split(",")) == 2:                       # "Johnson, Laurie" -> "Laurie Johnson"
        last, first = [x.strip() for x in n.split(",")]
        if first and last and " " not in last:
            n = f"{first} {last}"
    n = HONOR.sub("", n).strip()
    if n.isupper() or n.islower():
        n = n.title()
    words = [w for w in n.split() if w]
    if len(words) < 2 or re.search(r"\d|@", n):                   # surname-only or junk: not loadable
        return ""
    return n


def tidy_title(t):
    t = " ".join(str(t or "").split())
    m = re.match(r"^(Supervisor|Director|Coordinator) \((.+)\)$", t)  # "Supervisor (Mathematics)" -> "Supervisor of Mathematics"
    return f"{m.group(1)} of {m.group(2)}" if m else t


def main(files, review_path):
    db = sqlite3.connect(DB)
    now = time.time()
    added = skipped = 0
    review = []
    for f in files:
        data = json.load(open(f))
        st = data["state"]
        for d in data["districts"]:
            lea = re.sub(r"\D", "", str(d.get("id", "")))
            org = f"L{lea}"
            if not db.execute("select 1 from orgs where id=?", (org,)).fetchone():
                continue
            for p in d.get("people", []):
                name, title = tidy_name(p.get("name")), tidy_title(p.get("title"))
                src = p.get("source", "")
                if p.get("confidence") != "high" or not name or not title:
                    review.append([st, d.get("name", ""), p.get("name", ""), p.get("title", ""), p.get("where", ""), src, p.get("confidence", "")])
                    continue
                role = classify(title)
                if role in ("principal", "assistant_principal", "superintendent"):
                    skipped += 1                                  # these come from the state files
                    continue
                if role is None and re.search(r"custodi|maintenance|transportation|food|nutrition|facilit|payroll|purchas", title, re.I):
                    skipped += 1
                    continue
                role = role or "supervisor"
                # a person named at one school goes to that school; otherwise the district
                where = (p.get("where") or "").strip()
                target = org
                if where and where.lower() != "district":
                    row = db.execute("select id from orgs where kind='school' and district_id=? and lower(name)=lower(?)", (lea, where)).fetchone()
                    if row:
                        target = row[0]
                cur = db.execute("insert or ignore into admins(org_id,name,title,role,email_domain,source_url,found_at,source) values(?,?,?,?,?,?,?,?)",
                                 (target, name, title[:200], role, "", src[:500], now, "agent"))
                added += cur.rowcount
    db.commit()
    if review:
        Path(review_path).parent.mkdir(parents=True, exist_ok=True)
        with open(review_path, "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["state", "district", "name as shown", "title", "where", "source", "confidence"])
            w.writerows(review)
    print(f"added {added}, skipped {skipped} (principals/superintendents or non-instructional), {len(review)} for review -> {review_path}")


if __name__ == "__main__":
    args = sys.argv[1:]
    rp = "out/agent_review.csv"
    if "--review" in args:
        i = args.index("--review"); rp = args[i + 1]; del args[i:i + 2]
    main(args, rp)
