"""Idaho staff records (Idaho SDE, FY2026 All Employee Info Report, 2025-26 school year).

  python id_staff.py extract report.xlsx   -> sources/id_staff_admins_2025-26.csv  (administrators only)
  python id_staff.py compare               -> out/id_staff_compare.md
  python id_staff.py load [--dry]          -> rma.sqlite, source 'opra' (state staff records)

The full spreadsheet is never committed: it holds salaries, degrees and every teacher and classified
employee. `extract` reads only the CertStaff sheet and keeps only rows whose assignment codes include an
administrator code (the report's own AssignmentIdentification sheet marks these Admin = Y), and from
those only the district and school codes and names, the person's last and first name and the admin codes.
People with a StaffExitDate are dropped. The report was run 2026-07-07 and records exits into
August 2026, so June retirements are already out; listings carry 2026-07-07 as their last-checked date.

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
CSV = ROOT / "sources" / "id_staff_admins_2025-26.csv"
SOURCE_URL = "records:id-sde-staff-2025-26"   # a label, not a link: the SDE's staff report file
AS_OF = time.mktime(time.strptime("2026-07-07", "%Y-%m-%d"))   # report run date; exits through Aug 2026 are in it

# Admin = Y codes from the report's AssignmentIdentification sheet.
JOBS = {
    "41010": ("Superintendent", "superintendent"),
    "41020": ("Assistant Superintendent", "central_office"),
    "41050": ("Charter School Administrator", "principal"),
    "42100": ("Principal", "principal"),
    "42110": ("Assistant Principal", "assistant_principal"),
    "42300": ("Head Teacher", "principal"),
    "43040": ("Special Education Director", "central_office"),
    "46020": ("Administrator", "supervisor"),
    "460600": ("CTE Administrator", "supervisor"),
}
FIELDS = ["district", "school", "district_name", "school_name", "last", "first", "job"]
SUFFIX = {"jr", "jr.", "sr", "sr.", "ii", "iii", "iv"}


def extract(xlsx):
    import openpyxl
    ws = openpyxl.load_workbook(xlsx, read_only=True)["CertStaff"]
    it = ws.iter_rows(values_only=True)
    head = [str(h or "").strip() for h in next(it)]
    ix = {h: i for i, h in enumerate(head)}
    out, seen = [], set()
    for r in it:
        if r[ix["StaffExitDate"]]:
            continue
        codes = re.findall(r"(\d{5,6})-", str(r[ix["AssignmentCodes"]] or ""))
        name = str(r[ix["PersonName"]] or "")
        if "," not in name:
            continue
        last, first = (x.strip() for x in name.split(",", 1))
        first = next((w for w in first.split() if w.lower() not in SUFFIX), "")   # first given name only
        for job in codes:
            if job not in JOBS:
                continue
            rec = {"district": r[ix["DistrictCode"]], "school": r[ix["BaseSchoolId"]],
                   "district_name": r[ix["DistrictName"]], "school_name": r[ix["BaseSchoolName"]],
                   "last": last, "first": first, "job": job}
            rec = {k: " ".join(str(v or "").split()) for k, v in rec.items()}
            k = tuple(rec.values())
            if rec["last"] and rec["first"] and k not in seen:
                seen.add(k)
                out.append(rec)
    out.sort(key=lambda x: (x["district"], x["school"], x["job"], x["last"]))
    with open(CSV, "w", newline="") as f:
        w = csv.DictWriter(f, FIELDS)
        w.writeheader()
        w.writerows(out)
    print(f"{len(out)} administrator rows -> {CSV}")


def display(first, last):
    """'Kasey Marie', 'Aberasturi' -> 'Kasey Aberasturi' (site style: first and last name)."""
    f = [w for w in first.split() if w.lower() not in SUFFIX]
    name = f"{f[0] if f else ''} {last}".strip()
    return name.title() if name.isupper() or name.islower() else name


def ids():
    import gzip
    lea, sch = {}, {}
    for r in csv.DictReader(gzip.open(ROOT / "sources" / "ccd_ids.csv.gz", "rt", encoding="latin-1")):
        if r["ST"] != "ID":
            continue
        p = r["state_id"].removeprefix("ID-").split("-")
        if r["kind"] == "district":
            lea[p[0]] = r["nces_id"]
        elif len(p) == 2:
            sch[(p[0], p[1])] = r["nces_id"]
    return lea, sch


def records(con):
    lea, sch = ids()
    orgs = {i: (k, n, d) for i, k, n, d in con.execute("select id, kind, name, district_id from orgs where state='ID'")}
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
    """Idaho listings in the last export (out/admins.json) from other sources, by district."""
    import json
    by = defaultdict(list)
    for r in json.loads((ROOT / "out" / "admins.json").read_text()):
        if r["state"] == "ID" and r["source"] != "opra":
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
    lines = ["# Idaho staff file (2025-26) vs. the site's Idaho listings", "",
             f"{len(recs)} administrator records placed; {sum(unmatched.values())} rows in {len(unmatched)} "
             f"districts not on the site; {unplaced} principals/assistant principals skipped (school not found).", "",
             "| result | " + " | ".join(roles) + " | total |", "|---" * (len(roles) + 2) + "|"]
    for c in ("new", "confirmed", "changed", "skip_newer"):
        lines.append(f"| {c} | " + " | ".join(str(tally[c][r]) for r in roles) + f" | {sum(tally[c].values())} |")
    (ROOT / "out" / "id_staff_compare.md").write_text("\n".join(lines) + "\n")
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
        print(f"ID staff: would add {len(add)}, remove {len(drop)}, keep {len(have) - len(drop)}")
        return
    con.executemany("delete from admins where id=?", [(i,) for i in drop])
    for r in add:
        con.execute("""insert or ignore into admins(org_id,name,title,role,email_domain,source_url,found_at,source)
                       values(?,?,?,?,?,?,?,?)""", (r["org"], r["name"], r["title"], r["role"], "", SOURCE_URL, AS_OF, "opra"))
    con.commit()
    print(f"ID staff: added {len(add)}, removed {len(drop)} that a newer source now covers")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    s = p.add_subparsers(dest="cmd", required=True)
    s.add_parser("extract").add_argument("xlsx")
    s.add_parser("compare")
    s.add_parser("load").add_argument("--dry", action="store_true")
    a = p.parse_args()
    if a.cmd == "extract":
        extract(a.xlsx)
    else:
        con = sqlite3.connect(ROOT / "rma.sqlite")
        compare(con) if a.cmd == "compare" else load(con, a.dry)
