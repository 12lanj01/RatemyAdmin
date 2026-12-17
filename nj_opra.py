"""New Jersey staff records (NJ DOE, Certificated / Non-Certificated Staff file, received through OPRA).

  python nj_opra.py extract staff.xlsx      -> sources/nj_opra_admins_2025-26.csv  (administrators only)
  python nj_opra.py compare                 -> out/nj_opra_compare.md + out/nj_opra_compare.csv
  python nj_opra.py load [--dry]            -> rma.sqlite, source 'opra'

The full spreadsheet is never committed: it holds salaries, degrees and every teacher and aide.
`extract` keeps only administrator job codes and only county/district/school codes, school name,
first and last name and the job code. Everything else in the file is dropped.

The file describes the 2025-26 school year (staff as reported to NJ SMART in October 2025),
so it is a year older than the NJ directory the site already uses. Rules in `load`:
  * Superintendents and principals are never added where the current NJ directory (source 'state')
    names someone for that district or school: the directory is newer. Where it names nobody,
    the OPRA person is added.
  * Assistant superintendents, business administrators, assistant principals, supervisors and
    directors are added unless already listed (any source) in the same district.
  * Everyone keeps the as-of date 2025-10-15, so profiles say when the record was last checked.
  * Nobody already on the site is removed because they're missing here.
Bergen County Technical Schools (3401470) follows these same automatic rules with no manual
changes, because the owner is recused from listings there.
"""
import argparse, csv, re, sqlite3, sys, time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).parent
CSV = ROOT / "sources" / "nj_opra_admins_2025-26.csv"
SOURCE_URL = "opra:nj-doe-staff-2025-26"   # a label, not a link: the file came through a records request
AS_OF = time.mktime(time.strptime("2025-10-15", "%Y-%m-%d"))
RECUSED = {"3401470"}   # Bergen County Technical Schools

# NJ DOE recognized position titles (2026-27 list). Job codes not here (coordinators 04xx,
# private-school codes 07xx, teachers, aides) are not administrators on the site.
JOBS = {
    "0102": ("Superintendent", "superintendent"),
    "0104": ("Interim Superintendent", "superintendent"),
    "0112": ("School Business Administrator", "central_office"),
    "0114": ("Assistant School Business Administrator", "central_office"),
    "0120": ("Assistant Superintendent", "central_office"),
    "0121": ("Assistant Superintendent for Business", "central_office"),
    "0122": ("Assistant Superintendent for Curriculum and Instruction", "central_office"),
    "0201": ("High School Principal", "principal"),
    "0202": ("High School Assistant Principal", "assistant_principal"),
    "0211": ("Junior High School Principal", "principal"),
    "0212": ("Junior High School Assistant Principal", "assistant_principal"),
    "0221": ("Middle School Principal", "principal"),
    "0222": ("Middle School Assistant Principal", "assistant_principal"),
    "0231": ("Elementary School Principal", "principal"),
    "0232": ("Elementary School Assistant Principal", "assistant_principal"),
    "0241": ("Vocational School Principal", "principal"),
    "0242": ("Vocational School Assistant Principal", "assistant_principal"),
    "0251": ("Principal", "principal"),
    "0252": ("Assistant Principal", "assistant_principal"),
    "0261": ("Adult High School Principal", "principal"),
    "0262": ("Adult High School Assistant Principal", "assistant_principal"),
    "0300": ("Supervisor of Curriculum and Instruction", "supervisor"),
    "0301": ("Supervisor of Basic Skills", "supervisor"),
    "0302": ("Supervisor of Bilingual/ESL", "supervisor"),
    "0303": ("Supervisor of Elementary Education", "supervisor"),
    "0304": ("Supervisor of Secondary Education", "supervisor"),
    "0305": ("Supervisor of Vocational Education", "supervisor"),
    "0306": ("Supervisor of Guidance", "supervisor"),
    "0307": ("Supervisor of Staff Development", "supervisor"),
    "0308": ("Supervisor of Testing and Evaluation", "supervisor"),
    "0309": ("Supervisor of Adult Education", "supervisor"),
    "0310": ("Supervisor of Athletics", "supervisor"),
    "0311": ("Supervisor of Audio-Visual", "supervisor"),
    "0312": ("Supervisor of Art", "supervisor"),
    "0313": ("Supervisor of Business", "supervisor"),
    "0314": ("Supervisor of English", "supervisor"),
    "0315": ("Supervisor of World Languages", "supervisor"),
    "0316": ("Supervisor of Health and Physical Education", "supervisor"),
    "0317": ("Supervisor of Family and Consumer Sciences", "supervisor"),
    "0318": ("Supervisor of Industrial Arts", "supervisor"),
    "0319": ("Supervisor of Mathematics", "supervisor"),
    "0321": ("Supervisor of Music", "supervisor"),
    "0322": ("Supervisor of Science", "supervisor"),
    "0323": ("Supervisor of Social Studies", "supervisor"),
    "0324": ("Supervisor of Special Education", "supervisor"),
    "0325": ("Supervisor of Career and Technical Education", "supervisor"),
    "0326": ("Supervisor of Athletics, Health and Physical Education", "supervisor"),
    "0327": ("Supervisor of Humanities", "supervisor"),
    "0328": ("Supervisor of Mathematics and Science", "supervisor"),
    "0329": ("Supervisor of Early Childhood", "supervisor"),
    "0399": ("Supervisor", "supervisor"),
    "0500": ("Director of Curriculum and Instruction", "central_office"),
    "0501": ("Director of Basic Skills", "supervisor"),
    "0502": ("Director of Bilingual/ESL", "supervisor"),
    "0503": ("Director of Elementary Education", "central_office"),
    "0504": ("Director of Secondary Education", "central_office"),
    "0505": ("Director of Vocational Education", "supervisor"),
    "0506": ("Director of Student Personnel Services", "central_office"),
    "0507": ("Director of Human Resources", "central_office"),
    "0508": ("Director of Data, Planning and Evaluation", "supervisor"),
    "0509": ("Director of Adult Education", "supervisor"),
    "0511": ("Director of Audio-Visual", "supervisor"),
    "0512": ("Director of Art", "supervisor"),
    "0513": ("Director of Business", "supervisor"),
    "0514": ("Director of English", "supervisor"),
    "0515": ("Director of World Languages", "supervisor"),
    "0516": ("Director of Health and Physical Education", "supervisor"),
    "0517": ("Director of Family and Consumer Sciences", "supervisor"),
    "0518": ("Director of Industrial Arts", "supervisor"),
    "0519": ("Director of Mathematics", "supervisor"),
    "0521": ("Director of Music", "supervisor"),
    "0522": ("Director of Science", "supervisor"),
    "0523": ("Director of Social Studies", "supervisor"),
    "0524": ("Director of Special Education", "central_office"),
    "0525": ("Director of Career and Technical Education", "supervisor"),
    "0526": ("Director of Athletics", "supervisor"),
    "0527": ("Director of Staff Development", "supervisor"),
    "0528": ("Director of Humanities", "supervisor"),
    "0529": ("Director of STEM", "supervisor"),
    "0530": ("Director of Technology", "central_office"),
    "0531": ("Director of Early Childhood", "supervisor"),
    "0599": ("Director", "supervisor"),
}
RANK = {"superintendent": 0, "central_office": 1, "principal": 2, "assistant_principal": 3, "supervisor": 4}
FIELDS = ["county", "district", "school", "district_name", "school_name", "last", "first", "job"]


def fix_case(n):
    n = n.title()
    n = re.sub(r"\bMc([a-z])", lambda m: "Mc" + m.group(1).upper(), n)
    return re.sub(r"'([A-Z])(?=[a-z]{0,1}\b)", lambda m: "'" + m.group(1).lower(), n)   # "Mary'S" -> "Mary's" (rare)


def name_key(s):
    w = [x for x in re.findall(r"[a-z'\-]+", s.lower()) if len(x) > 1 and x not in ("jr", "sr", "ii", "iii")]
    return " ".join(sorted(w))


def last_first(s):
    w = re.findall(r"[a-z]+", s.lower())
    return (w[-1], w[0][:1]) if w else ("", "")


def extract(xlsx):
    import openpyxl
    ws = openpyxl.load_workbook(xlsx, read_only=True).worksheets[0]
    it = ws.iter_rows(values_only=True)
    head = [str(h or "").strip() for h in next(it)]
    ix = {h: i for i, h in enumerate(head)}
    out, seen = [], set()
    for r in it:
        job = str(r[ix["Job Code"]] or "").strip()
        if job not in JOBS or str(r[ix["Status"]] or "A").strip() != "A":
            continue
        rec = {"county": r[ix["County Code Assigned"]], "district": r[ix["District Code Assigned"]],
               "school": r[ix["School Code Assigned"]], "district_name": r[ix["District Name"]],
               "school_name": r[ix["School Name"]], "last": r[ix["Last Name"]], "first": r[ix["First Name"]], "job": job}
        rec = {k: " ".join(str(v or "").split()) for k, v in rec.items()}
        k = tuple(rec.values())
        if rec["last"] and rec["first"] and k not in seen:
            seen.add(k)
            out.append(rec)
    out.sort(key=lambda x: (x["county"], x["district"], x["school"], x["job"], x["last"]))
    with open(CSV, "w", newline="") as f:
        w = csv.DictWriter(f, FIELDS)
        w.writeheader()
        w.writerows(out)
    print(f"{len(out)} administrator rows -> {CSV}")


def ids():
    """NJ state codes -> NCES ids, from the CCD id list."""
    import gzip
    lea, sch = {}, {}
    for r in csv.DictReader(gzip.open(ROOT / "sources" / "ccd_ids.csv.gz", "rt", encoding="latin-1")):
        if r["ST"] != "NJ":
            continue
        p = r["state_id"].removeprefix("NJ-").split("-")
        if r["kind"] == "district":
            lea[p[0]] = r["nces_id"]
        elif len(p) == 2:
            sch[(p[0], p[1])] = r["nces_id"]
    return lea, sch


def records(con):
    """OPRA rows, placed on the site's districts and schools: one per (person, place, role)."""
    lea, sch = ids()
    orgs = {i: (k, n, d) for i, k, n, d in con.execute("select id, kind, name, district_id from orgs where state='NJ'")}
    by_name = defaultdict(dict)
    for i, (k, n, d) in orgs.items():
        if k == "school":
            by_name[d][re.sub(r"[^a-z0-9]", "", n.lower())] = i
    out, unmatched, unplaced = {}, defaultdict(int), defaultdict(int)
    for r in csv.DictReader(open(CSV)):
        cd = r["county"] + r["district"]
        lid = lea.get(cd)
        if not lid or f"L{lid}" not in orgs:
            unmatched[r["district_name"]] += 1
            continue
        title, role = JOBS[r["job"]]
        org = f"L{lid}"
        if r["school"] not in ("", "000") and role not in ("superintendent", "central_office"):
            nces = sch.get((cd, r["school"]))
            if nces and f"S{nces}" in orgs:
                org = f"S{nces}"
            else:
                org = by_name[lid].get(re.sub(r"[^a-z0-9]", "", r["school_name"].lower()), org)
        if org.startswith("L") and role in ("principal", "assistant_principal"):
            if len(by_name[lid]) != 1:
                unplaced[r["school"] == "000"] += 1   # a school leader whose school we can't find is skipped
                continue
            org = next(iter(by_name[lid].values()))   # one-school district (most charters)
        name = fix_case(f"{r['first']} {r['last']}")
        k = (org, name_key(name), role)
        old = out.get(k)
        if old and role == "supervisor":
            old["jobs"].add(r["job"])               # one person can hold several supervisor codes (Art + English + Music)
            old["title"] = supervisor_title(old["jobs"])
        elif not old or r["job"] < old["job"]:
            out[k] = {"org": org, "lid": lid, "name": name, "title": title, "role": role, "job": r["job"], "jobs": {r["job"]},
                      "district": r["district_name"], "school": r["school_name"] if org.startswith("S") else ""}
    return list(out.values()), unmatched, unplaced


def supervisor_title(jobs):
    """'Supervisor of Art, English and Music' from codes 0312, 0314, 0321; the plain 'Supervisor' code adds nothing."""
    subj = [JOBS[j][0].removeprefix("Supervisor of ").removeprefix("Supervisor") for j in sorted(jobs)]
    subj = [s for s in subj if s]
    if not subj:
        return "Supervisor"
    return "Supervisor of " + (subj[0] if len(subj) == 1 else ", ".join(subj[:-1]) + " and " + subj[-1])


def site_people(con):
    """Who the site lists in NJ now (out/admins.json, the last export), by district.
    People this loader added earlier don't count, so each run decides afresh against the other sources."""
    import json
    by = defaultdict(list)
    for r in json.loads((ROOT / "out" / "admins.json").read_text()):
        if r["state"] == "NJ" and r["source"] != "opra":
            by[r["districtId"]].append(r)
    return by


def classify(rec, listed):
    """'confirmed' | 'changed' | 'new' | 'skip_newer' against the district's current listings."""
    k, lf = name_key(rec["name"]), last_first(rec["name"])
    same = [x for x in listed if name_key(x["name"]) == k or last_first(x["name"]) == lf]
    if same:
        x = min(same, key=lambda x: (x["role"] != rec["role"], RANK[x["role"]]))
        sid = rec["org"] if rec["org"].startswith("S") else ""
        if x["role"] != rec["role"] or (sid and x["schoolId"] and x["schoolId"] != sid):
            return "changed", x
        return "confirmed", x
    if rec["role"] in ("superintendent", "principal"):
        sid = rec["org"] if rec["org"].startswith("S") else ""
        cur = [x for x in listed if x["role"] == rec["role"] and x["source"] == "state"
               and (rec["role"] == "superintendent" or x["schoolId"] == sid)]
        if cur:
            return "skip_newer", cur[0]
    return "new", None


def compare(con):
    recs, unmatched, unplaced = records(con)
    listed = site_people(con)
    tally = defaultdict(lambda: defaultdict(int))
    rows, seen = [], defaultdict(set)
    for r in recs:
        c, x = classify(r, listed[r["lid"]])
        tally[c][r["role"]] += 1
        if x:
            seen[r["lid"]].add(x["id"])
        rows.append([c, r["lid"], r["district"], r["school"], r["name"], r["title"], r["role"],
                     x["name"] if x else "", x["title"] if x else "", x["source"] if x else "",
                     "recused" if r["lid"] in RECUSED else ""])
    opra_lids = {r["lid"] for r in recs}
    missing = defaultdict(int)
    for lid, lst in listed.items():
        if lid not in opra_lids:
            continue
        for x in lst:
            if x["id"] not in seen[lid]:
                missing[(x["role"], x["source"])] += 1
                rows.append(["not_in_opra", lid, x["district"], x["school"], "", "", x["role"], x["name"], x["title"], x["source"],
                             "recused" if lid in RECUSED else ""])
    with open(ROOT / "out" / "nj_opra_compare.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["result", "district_id", "district", "school", "opra_name", "opra_title", "role",
                    "site_name", "site_title", "site_source", "note"])
        w.writerows(rows)
    roles = list(RANK)
    lines = ["# NJ OPRA staff file (2025-26) vs. the site's NJ listings", "",
             f"{len(recs)} administrator records in the file; {sum(unmatched.values())} rows in "
             f"{len(unmatched)} districts not on the site; {sum(unplaced.values())} principals/assistant principals "
             f"skipped because their school isn't on the site.", "",
             "| result | " + " | ".join(roles) + " | total |", "|---" * (len(roles) + 2) + "|"]
    for c in ("new", "confirmed", "changed", "skip_newer"):
        lines.append(f"| {c} | " + " | ".join(str(tally[c][r]) for r in roles) + f" | {sum(tally[c].values())} |")
    lines += ["", "On the site but not in the file (districts the file covers):", "",
              "| role | source | count |", "|---|---|---|"]
    lines += [f"| {r} | {s} | {n} |" for (r, s), n in sorted(missing.items())]
    rec = [x for x in rows if x[1] in RECUSED]
    lines += ["", f"Bergen County Technical Schools (3401470, recused): {len(rec)} rows, automatic rules only."]
    (ROOT / "out" / "nj_opra_compare.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


def load(con, dry=False):
    """Add the 'new' people. Runs before every export (crawl.yml, states.yml): rows a newer source
    now covers are removed, the rest are kept as they are (so a crawler's seen_at survives)."""
    recs, _, _ = records(con)
    listed = site_people(con)
    want = {(r["org"], r["name"], r["role"]): r for r in recs if classify(r, listed[r["lid"]])[0] == "new"}
    have = {(o, n, ro): i for i, o, n, ro in con.execute(
        "select id, org_id, name, role from admins where source='opra' and source_url=?", (SOURCE_URL,))}
    drop = [i for k, i in have.items() if k not in want]
    add = [r for k, r in want.items() if k not in have]
    titles = {i: t for i, t in con.execute("select id, title from admins where source='opra' and source_url=?", (SOURCE_URL,))}
    retitle = [(want[k]["title"], i) for k, i in have.items() if k in want and titles.get(i) != want[k]["title"]]
    if dry:
        print(f"NJ OPRA: would add {len(add)}, remove {len(drop)}, retitle {len(retitle)}, keep {len(have) - len(drop)}")
        return
    con.executemany("delete from admins where id=?", [(i,) for i in drop])
    con.executemany("update admins set title=? where id=?", retitle)
    for r in add:
        con.execute("""insert or ignore into admins(org_id,name,title,role,email_domain,source_url,found_at,source)
                       values(?,?,?,?,?,?,?,?)""", (r["org"], r["name"], r["title"], r["role"], "", SOURCE_URL, AS_OF, "opra"))
    con.commit()
    print(f"NJ OPRA: added {len(add)}, retitled {len(retitle)}, removed {len(drop)} that a newer source now covers (source 'opra', as of 2025-10-15)")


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
