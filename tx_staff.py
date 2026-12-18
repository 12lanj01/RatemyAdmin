"""Texas staff records (TEA PEIMS non-teacher staff file, PRU_12024_26_NON_TEACHER_MASTER, 2025-26 school year).

  python tx_staff.py extract <csv>   -> sources/tx_tea_admins_2025-26.csv  (administrators only)
  python tx_staff.py compare         -> out/tx_staff_compare.md
  python tx_staff.py load [--dry]    -> rma.sqlite, source 'opra' (state staff records)

The full file is never committed: it holds pay, age, sex, ethnicity, degrees and every aide, nurse and
counselor in Texas. `extract` keeps only administrator roles (codes below) and from those only the district
and campus numbers and names, the person's first and last name and the role code. Listings carry the end of
the 2025-26 school year (2026-06-01) as their last-checked date.

The file is for 2025-26, so it can be a year older than what the crawler finds on district websites:
  * Superintendents and principals are added only where no other source lists one for that district
    or school.
  * Everyone else is added unless the same person is already listed in that district.
  * Nobody already on the site is removed because they're missing here.
Rows share source 'opra' with nj_opra.py (site text: "the <state> education department's staff
records for 2025-26"); each loader only touches rows with its own source_url.
"""
import argparse, csv, re, sqlite3, time
from collections import defaultdict
from pathlib import Path

from nj_opra import name_key, last_first, RANK

ROOT = Path(__file__).parent
ST = "TX"
CSV = ROOT / "sources" / "tx_tea_admins_2025-26.csv"
SOURCE_URL = "records:tx-tea-staff-2025-26"   # a label, not a link: TEA's PEIMS staff file
AS_OF = time.mktime(time.strptime("2026-06-01", "%Y-%m-%d"))   # end of the 2025-26 school year

# PEIMS role codes kept (ROLE / ROLEX in the file)
JOBS = {
    "027": ("Superintendent", "superintendent"),
    "004": ("Assistant Superintendent", "central_office"),
    "045": ("Director of Human Resources", "central_office"),
    "020": ("Principal", "principal"),
    "003": ("Assistant Principal", "assistant_principal"),
    "012": ("Director of Instructional Programs", "supervisor"),
    "028": ("Teacher Supervisor", "supervisor"),
    "040": ("Athletic Director", "supervisor"),
}
FIELDS = ["district", "school", "district_name", "school_name", "last", "first", "job"]
SUFFIX = {"jr", "jr.", "sr", "sr.", "ii", "iii", "iv"}


def extract(path):
    out = []
    with open(path, encoding="latin-1", newline="") as f:
        for r in csv.DictReader(f):
            if r["ROLE"] in JOBS and r["FNAME"].strip() and r["LNAME"].strip():
                out.append({"district": r["DISTRICT"], "school": r["CAMPUS"], "district_name": r["DISTNAME"],
                            "school_name": r["CAMPNAME"], "last": r["LNAME"].strip(), "first": r["FNAME"].strip(),
                            "job": r["ROLE"]})
    with open(CSV, "w", newline="") as f:
        w = csv.DictWriter(f, FIELDS)
        w.writeheader()
        w.writerows(out)
    print(f"{len(out)} administrator rows -> {CSV}")


def display(first, last):
    """'Kasey Marie', 'Aberasturi' -> 'Kasey Aberasturi' (site style: first and last name)."""
    f = [w for w in first.split() if w.lower() not in SUFFIX]
    name = f"{f[0] if f else ''} {last}".strip()
    if name.isupper() or name.islower():
        name = re.sub(r"\b(Mc)([a-z])", lambda m: m.group(1) + m.group(2).upper(), name.title())
    return name


def ids():
    import gzip
    lea, sch = {}, {}
    for r in csv.DictReader(gzip.open(ROOT / "sources" / "ccd_ids.csv.gz", "rt", encoding="latin-1")):
        if r["ST"] != ST:
            continue
        p = r["state_id"].removeprefix(ST + "-").split("-")
        if r["kind"] == "district":
            lea[p[0]] = r["nces_id"]
        elif len(p) == 2:
            sch[(p[0], p[1])] = r["nces_id"]
    return lea, sch


def records(con):
    lea, sch = ids()
    orgs = {i: (k, n, d) for i, k, n, d in con.execute("select id, kind, name, district_id from orgs where state=?", (ST,))}
    by_name = defaultdict(dict)
    for i, (k, n, d) in orgs.items():
        if k == "school":
            by_name[d][re.sub(r"[^a-z0-9]", "", n.lower())] = i
    out, unmatched, unplaced = {}, defaultdict(int), 0
    for r in csv.DictReader(open(CSV)):
        lid = lea.get(r["district"])
        if not lid or f"L{lid}" not in orgs:
            unmatched[r["district_name"]] += 1
            continue
        title, role = JOBS[r["job"]]
        org = f"L{lid}"
        if role not in ("superintendent", "central_office"):
            nces = sch.get((r["district"], r["school"]))
            if nces and f"S{nces}" in orgs:
                org = f"S{nces}"
            else:
                org = by_name[lid].get(re.sub(r"[^a-z0-9]", "", r["school_name"].lower()), org)
        if org.startswith("L") and role in ("principal", "assistant_principal"):
            if len(by_name[lid]) != 1:
                unplaced += 1   # a school leader at the district office or a school not on the site
                continue
            org = next(iter(by_name[lid].values()))   # one-school district (most charters)
        name = display(r["first"], r["last"])
        k = (org, name_key(name), role)
        if k not in out or r["job"] < out[k]["job"]:
            out[k] = {"org": org, "lid": lid, "name": name, "title": title, "role": role, "job": r["job"],
                      "district": r["district_name"], "school": r["school_name"] if org.startswith("S") else ""}
    return list(out.values()), unmatched, unplaced


def site_people():
    """Texas listings in the last export (out/admins.json) from other sources, by district."""
    import json
    by = defaultdict(list)
    for r in json.loads((ROOT / "out" / "admins.json").read_text()):
        if r["state"] == ST and r["source"] != "opra":
            by[r["districtId"]].append(r)
    return by


def classify(rec, listed):
    """'confirmed' | 'changed' | 'new' | 'skip_newer' against the district's current listings."""
    k, lf = name_key(rec["name"]), last_first(rec["name"])
    same = [x for x in listed if name_key(x["name"]) == k or last_first(x["name"]) == lf]
    if same:
        x = min(same, key=lambda x: (x["role"] != rec["role"], RANK[x["role"]]))
        return ("confirmed" if x["role"] == rec["role"] else "changed"), x
    if rec["role"] in ("superintendent", "principal"):
        sid = rec["org"] if rec["org"].startswith("S") else ""
        cur = [x for x in listed if x["role"] == rec["role"] and (rec["role"] == "superintendent" or x["schoolId"] == sid)]
        if cur:
            return "skip_newer", cur[0]
    return "new", None


def compare(con):
    recs, unmatched, unplaced = records(con)
    listed = site_people()
    tally = defaultdict(lambda: defaultdict(int))
    for r in recs:
        tally[classify(r, listed[r["lid"]])[0]][r["role"]] += 1
    roles = list(RANK)
    lines = ["# Texas staff file (2025-26) vs. the site's Texas listings", "",
             f"{len(recs)} administrator records placed; {sum(unmatched.values())} rows in {len(unmatched)} "
             f"districts not on the site; {unplaced} principals/assistant principals skipped (school not found).", "",
             "| result | " + " | ".join(roles) + " | total |", "|---" * (len(roles) + 2) + "|"]
    for c in ("new", "confirmed", "changed", "skip_newer"):
        lines.append(f"| {c} | " + " | ".join(str(tally[c][r]) for r in roles) + f" | {sum(tally[c].values())} |")
    (ROOT / "out" / "tx_staff_compare.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


def load(con, dry=False):
    """Add the 'new' people. Runs before every export, like nj_opra.py."""
    recs, _, _ = records(con)
    listed = site_people()
    want = {(r["org"], r["name"], r["role"]): r for r in recs if classify(r, listed[r["lid"]])[0] == "new"}
    have = {(o, n, ro): i for i, o, n, ro in con.execute(
        "select id, org_id, name, role from admins where source='opra' and source_url=?", (SOURCE_URL,))}
    drop = [i for k, i in have.items() if k not in want]
    add = [r for k, r in want.items() if k not in have]
    if dry:
        print(f"TX staff: would add {len(add)}, remove {len(drop)}, keep {len(have) - len(drop)}")
        return
    con.executemany("delete from admins where id=?", [(i,) for i in drop])
    for r in add:
        con.execute("""insert or ignore into admins(org_id,name,title,role,email_domain,source_url,found_at,source)
                       values(?,?,?,?,?,?,?,?)""", (r["org"], r["name"], r["title"], r["role"], "", SOURCE_URL, AS_OF, "opra"))
    con.commit()
    print(f"TX staff: added {len(add)}, removed {len(drop)} that a newer source now covers")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    s = p.add_subparsers(dest="cmd", required=True)
    s.add_parser("extract").add_argument("file")
    s.add_parser("compare")
    s.add_parser("load").add_argument("--dry", action="store_true")
    a = p.parse_args()
    if a.cmd == "extract":
        extract(a.file)
    else:
        con = sqlite3.connect(ROOT / "rma.sqlite")
        compare(con) if a.cmd == "compare" else load(con, a.dry)
