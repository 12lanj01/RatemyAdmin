"""Build the map's data: one small index plus one file per state, loaded only when a visitor opens that state.

  python build_site_data.py out/admins.json site/data

Inputs (in sources/): ccd_schools.csv.gz, ccd_districts.csv.gz (NCES Common Core of Data), us.json (map shapes).
School positions come from NCES EDGE geocodes (sources/school_geo.csv.gz, made by fetch_geo.py);
schools missing from that file fall back to their ZIP code's center, spread a little where they share one.
"""
import collections, csv, gzip, json, math, re, sys
from pathlib import Path

PROGRAM = re.compile(r"\b(program|programs|services|juvenile|detention|hospital|homebound|home bound|transitions?|"
                     r"early childhood|preschool|pre-?k|prekindergarten|ecse|special ed|special education|alc|"
                     r"alternative learning|day treatment|correctional|jail|community ed|independent study|adult|homeschool|"
                     r"home school|tuition|out of district|setting|contracted|targeted services|treatment|residential|youth|"
                     r"head start|infant|birth|summer|evening|cooperative|co-op|consortium|intermediate unit|boces|esu|"
                     r"education service)\b", re.I)


def core_stats(schools, dists, admins):
    heads = {a[4] for a in admins if a[2] == 0 and not re.search(r"assistant|associate|deputy|area|regional", a[1] or "", re.I)}
    prin = {a[3] for a in admins if a[2] == 2 and a[3] >= 0}
    core = [i for i, s in enumerate(schools) if not PROGRAM.search(s[1])]
    per_d = collections.defaultdict(list)
    for i, s in enumerate(schools):
        per_d[s[2]].append(i)
    running = [d for d in range(len(dists)) if per_d[d]]
    led = [d for d in running if d in heads or (len(per_d[d]) == 1 and per_d[d][0] in prin)]
    return {"schoolsCore": len(core), "withPrinCore": sum(1 for i in core if i in prin),
            "districtsCore": len(running), "withHead": len(led)}


import zipcodes

ADMINS, OUT = sys.argv[1], Path(sys.argv[2])
OUT.mkdir(parents=True, exist_ok=True)
SRC = Path(__file__).resolve().parent / "sources"
ROLE = {"superintendent": 0, "central_office": 1, "principal": 2, "assistant_principal": 3, "supervisor": 4}
SOURCE = {"state": 0, "scrape": 1, "county": 2, "agent": 1, "opra": 5}
CLOSED = {"Closed", "Inactive", "Future"}

us = json.load(open(SRC / "us.json"))
state_name = {g["id"]: g["properties"]["name"] for g in us["objects"]["states"]["geometries"]}


def cnorm(s):
    s = s.lower().replace("saint ", "st. ").replace("st ", "st. ")
    return re.sub(r"\s+(county|parish|borough|census area|city and borough|municipality|municipio)$", "", s).strip()


counties = collections.defaultdict(dict)
for g in us["objects"]["counties"]["geometries"]:
    counties[g["id"][:2]][cnorm(g["properties"]["name"])] = g["id"]


county_ids = {g["id"] for g in us["objects"]["counties"]["geometries"]}
geo = {}
if (SRC / "school_geo.csv.gz").exists():
    for r in csv.DictReader(gzip.open(SRC / "school_geo.csv.gz", "rt")):
        geo[r["nces"]] = (float(r["lat"]), float(r["lon"]), r["county"] if r["county"] in county_ids else "")


def county_of(fips, zrec):
    c = cnorm(zrec.get("county", ""))
    d = counties.get(fips, {})
    return d.get(c) or d.get(c.removesuffix(" city")) or ""


ACRO = {"isd", "cisd", "usd", "cusd", "ccsd", "esc", "ufsd", "csd", "sd", "msd", "rsd", "isd.", "ii", "iii", "iv", "vi", "k-8", "k-12",
        "pk", "stem", "steam", "kipp", "idea", "boces", "jjaep", "daep", "ppcd", "ib", "aec", "hs", "ms", "es", "jr", "sr", "lea", "cte", "ese"}
def tc(s):
    s = " ".join((s or "").split())
    if not (s.isupper() or s.islower()):
        return s
    t = s.title()
    t = re.sub(r"[A-Za-z0-9.\-]+", lambda m: m.group(0).upper() if m.group(0).lower() in ACRO else m.group(0), t)
    t = re.sub(r"(?<=-)[IVXivx]{2,}\b", lambda m: m.group(0).upper() if re.fullmatch(r"x{0,3}(ix|iv|v?i{0,3})", m.group(0).lower()) else m.group(0), t)   # Missouri "R-Ii" -> "R-II"
    return re.sub(r"(?<=[a-z])'S\b", "'s", re.sub(r"\bMc([a-z])", lambda m: "Mc" + m.group(1).upper(), t))


SCHOOL_ABBR = [   # state files abbreviate: "Mohawk El", "Berkner H S", "Bainbridge El Sch", "Apollo J H"
    (r"\bSr\.? H\.? ?S\.?$", "Senior High School"), (r"\bJr\.? H\.? ?S\.?$", "Junior High School"),
    (r"\bH\.? ?S\.?$", "High School"), (r"\bJ\.? ?H\.? ?S\.?$", "Junior High School"), (r"\bJ\.? ?H\.?$", "Junior High"),
    (r"\bM\.? ?S\.?$", "Middle School"), (r"\bSr\.? High\b", "Senior High"), (r"\bJr\.? High\b", "Junior High"),
    (r"\bEl\b(?=\s*$|\s+Sch(ool)?\b|\s*[-/(])", "Elementary"), (r"\bElem\b\.?", "Elementary"),
    (r"\bSch\b\.?", "School"), (r"\bCtr\b\.?", "Center"), (r"\bAcad\b\.?", "Academy"), (r"\bInt\b\.?(?=\s*$)", "Intermediate"),
    (r"\bMid\b\.?(?=\s*$|\s+Sch)", "Middle"), (r"\bLrng\b\.?|\bLrn\b\.?", "Learning"), (r"\bAlt\b\.?", "Alternative"),
]
SCHOOL_ABBR += [(r"\bJ\.?H\.?S\.?$", "Junior High School"), (r"\bE\.? ?S\.?$", "Elementary School"), (r"\bH\.?S\.?$", "High School"), (r"\bM\.?S\.?$", "Middle School")]
_ABBR = [(re.compile(rx, re.I if rx.endswith("$") else 0), full) for rx, full in SCHOOL_ABBR]
def expand_school(n):
    for rx, full in _ABBR:
        n = rx.sub(full, n)
    return " ".join(n.split())


ROLE_LABEL = {"superintendent": "Superintendent", "principal": "Principal", "assistant_principal": "Assistant Principal",
              "supervisor": "Supervisor", "central_office": "District Office"}
def clean_title(t, role):
    """Website headings crawled as titles ("Meet Our Principal", "From the Superintendent", "Welcome to the 2026-27 school year! I am...")."""
    if re.match(r"(meet|welcome|message from|from|contact|about|a note from|letter from)\b", t, re.I) or len(t) > 70:
        return ROLE_LABEL.get(role, t)
    return t


def fix_chars(t):
    t = re.sub(r"(?<=[a-z])�(?=[a-z])", "ñ", t or "")
    return " ".join(t.replace("�", " ").split())


zcache = {}
def zipinfo(z):
    z = (z or "")[:5]
    if z not in zcache:
        try:
            m = zipcodes.matching(z)
        except Exception:
            m = []
        zcache[z] = m[0] if m else None
    return zcache[z]


admins = json.load(open(ADMINS))
by_state = collections.defaultdict(list)
for a in admins:
    by_state[a["state"]].append(a)
used_school = {a["schoolId"] for a in admins if a.get("schoolId")}

districts = collections.defaultdict(dict)       # st -> leaid -> row
for r in csv.DictReader(gzip.open(SRC / "ccd_districts.csv.gz", "rt")):
    districts[r["st"]][r["leaid"]] = r
schools = collections.defaultdict(list)
for r in csv.DictReader(gzip.open(SRC / "ccd_schools.csv.gz", "rt")):
    if r["status"] in CLOSED and "S" + r["nces"] not in used_school:
        continue
    schools[r["st"]].append(r)

# supervisor reader progress: district websites the AI pass has read, by state (from rma.sqlite's orgs.ai_at)
ai_read = {}
if (SRC.parent / "rma.sqlite").exists():
    import sqlite3
    try:
        for st, n, r in sqlite3.connect(SRC.parent / "rma.sqlite").execute(
                """select state, count(*), sum(ai_at is not null) from orgs where kind='district'
                   and coalesce(website,'') like 'http%' and website not like '%n/a%' group by state"""):
            ai_read[st] = (n, r or 0)
    except sqlite3.OperationalError:   # older database without the ai_at column
        pass
index = {"states": {}, "asOf": max((a["scrapedAt"] for a in admins), default="")}
for st in sorted(schools):
    fips = schools[st][0]["fips"]
    if fips not in state_name:          # territories and agencies the map has no shape for
        continue
    dist, dix = [], {}

    def d_index(leaid):
        if leaid not in dix:
            d = districts[st].get(leaid, {})
            dix[leaid] = len(dist)
            nm = tc(d.get("name", "")) if st != "NJ" else d.get("name", "")
            dist.append([leaid, re.sub(r"\s*\(\d+\)\s*$", "", nm), d.get("website", "")])   # Arizona appends its state code: "Nogales Unified District (4457)"
        return dix[leaid]

    out_s, six, by_zip, later = [], {}, collections.defaultdict(list), []
    for r in sorted(schools[st], key=lambda r: r["name"]):
        z = zipinfo(r["zip"])
        g = geo.get(r["nces"])
        if g:                           # the school's real location
            six["S" + r["nces"]] = len(out_s)
            out_s.append([r["nces"], expand_school(fix_chars(tc(r["name"]))), d_index(r["leaid"]), tc(r["city"]),
                          g[2] or (county_of(fips, z) if z else ""), g[0], g[1], tc(r["street"])])
            continue
        if not z:
            later.append(r); continue
        six["S" + r["nces"]] = len(out_s)
        by_zip[z["zip_code"]].append(len(out_s))
        out_s.append([r["nces"], expand_school(fix_chars(tc(r["name"]))), d_index(r["leaid"]), tc(r["city"]), county_of(fips, z),
                      float(z["lat"]), float(z["long"]), tc(r["street"])])
    for r in later:                     # no usable ZIP: place at the district's other schools
        sib = [s for s in out_s if s[2] == dix.get(r["leaid"])]
        if not sib:
            continue
        six["S" + r["nces"]] = len(out_s)
        by_zip["d" + r["leaid"]].append(len(out_s))
        out_s.append([r["nces"], expand_school(fix_chars(tc(r["name"]))), dix[r["leaid"]], tc(r["city"]),
                      collections.Counter(s[4] for s in sib).most_common(1)[0][0],
                      sum(s[5] for s in sib) / len(sib), sum(s[6] for s in sib) / len(sib), tc(r["street"])])
    for ids in by_zip.values():         # spread schools that share a ZIP on a small spiral
        if len(ids) < 2:
            continue
        for k, i in enumerate(ids):
            a, d = k * 2.39996, 0.0035 * math.sqrt(k + .5)
            out_s[i][5] = round(out_s[i][5] + d * math.sin(a), 5)
            out_s[i][6] = round(out_s[i][6] + d * math.cos(a) / max(.2, math.cos(math.radians(out_s[i][5]))), 5)

    urls, uix, out_a = [], {}, []
    for a in by_state.get(st, []):
        if a["districtId"] not in districts[st] and a["districtId"] not in dix:
            continue
        u = a["sourceUrl"]
        if u not in uix:
            uix[u] = len(urls); urls.append(u)
        out_a.append([fix_chars(a["name"]), clean_title(fix_chars(a["title"]), a["role"]), ROLE[a["role"]], six.get(a.get("schoolId") or "", -1),
                      d_index(a["districtId"]), SOURCE.get(a["source"], 1), uix[u], a["scrapedAt"]])

    # tidy district-level people: one-school districts' staff belong to that school; a scraped principal
    # who shares a last name with a listed school principal is the same person ("Jess" / "Jessica")
    placed = collections.defaultdict(list)
    for i, s in enumerate(out_s):
        placed[s[2]].append(i)
    last = lambda n: n.split()[-1].lower() if n.split() else ""
    plast = collections.defaultdict(set)
    for a in out_a:
        if a[2] == 2 and a[3] >= 0:
            plast[a[4]].add(last(a[0]))
    # a "person" whose name is really a place (some state tables repeat the school name in the name column)
    INST = re.compile(r"\b(school|schl|sch|elementary|elem|academy|district|program|childhood|campus|preschool|"
                      r"jr-sr|k-?12|learning center|public schools?)\b", re.I)
    org_names = {re.sub(r"[^a-z0-9]", "", s[1].lower()) for s in out_s} | {re.sub(r"[^a-z0-9]", "", d[1].lower()) for d in dist}
    kept = []
    for a in out_a:
        if INST.search(a[0]) or re.sub(r"[^a-z0-9]", "", a[0].lower()) in org_names:
            continue
        if a[3] < 0 and a[2] in (2, 3, 4):
            if a[2] == 2 and last(a[0]) in plast[a[4]]:
                continue
            if len(placed[a[4]]) == 1:
                a[3] = placed[a[4]][0]
        kept.append(a)

    roles = collections.Counter(a[2] for a in kept)
    json.dump({"st": st, "fips": fips, "districts": dist, "schools": out_s, "admins": kept, "urls": urls},
              open(OUT / f"{st}.json", "w"), separators=(",", ":"))
    index["states"][fips] = {"st": st, "name": state_name.get(fips, st), "schools": len(out_s), "admins": len(kept),
                             "roles": [roles.get(i, 0) for i in range(5)],
                             "sources": sorted({k for k, v in SOURCE.items() if any(a[5] == v for a in kept)}),
                             "supDistricts": len({a[4] for a in kept if a[2] == 4}), "districts": len(dist),
                             # for the console's Data tab: how complete the state is
                             "withPrin": len({a[3] for a in kept if a[2] == 2 and a[3] >= 0}),
                             "withSupt": len({a[4] for a in kept if a[2] == 0 and not re.search(r"assistant|associate|deputy|area|regional", a[1] or "", re.I)}),
                             # the honest version: real schools only (programs, pre-K centers, juvenile and adult
                             # sites rarely have a principal of their own), and districts that run at least one school,
                             # led by a superintendent or, for a one-school district (most charters), the school's principal
                             **core_stats(out_s, dist, kept),
                             "aiSites": ai_read.get(st, (0, 0))[0], "aiRead": ai_read.get(st, (0, 0))[1],
                             "bySrc": [sum(1 for a in kept if a[5] in g) for g in ((0, 5), (1,), (2,))]}
# run status for the console: states the change guard held back, and the spot check's found-rate
status, src_dir = {}, Path(ADMINS).parent
try:
    ch = (src_dir / "changes.md").read_text()
    status["held"] = re.findall(r"^- ([A-Z]{2}): .*$", ch.split("## By state")[0], re.M)
    status["heldText"] = re.findall(r"^- [A-Z]{2}: .*$", ch.split("## By state")[0], re.M)
except OSError:
    pass
try:
    sp = (src_dir / "spotcheck.md").read_text()
    m = re.search(r"^Overall: .*$", sp, re.M)
    status["spot"] = m.group(0) if m else ""
    status["spotFlag"] = (re.search(r"^Flagged: (.*)$", sp, re.M) or [None, ""])[1]
except OSError:
    pass
index["status"] = status
# districts to check by hand (sites that turn the crawler away), for the console
todo = src_dir / "todo.json"
if todo.exists():
    (OUT / "todo.json").write_text(todo.read_text())
json.dump(index, open(OUT / "index.json", "w"), separators=(",", ":"))
tot = sum(v["admins"] for v in index["states"].values())
print(f"{len(index['states'])} states, {sum(v['schools'] for v in index['states'].values())} schools, {tot} administrators")
for v in sorted(index["states"].values(), key=lambda v: -v["admins"])[:10]:
    print(" ", v["st"], v["schools"], v["admins"], v["roles"])
sd, nd = sum(v["supDistricts"] for v in index["states"].values()), sum(v["districts"] for v in index["states"].values())
print(f"supervisors: {sum(v['roles'][4] for v in index['states'].values())} people in {sd} of {nd} districts ({100 * sd / max(nd, 1):.1f}%)")
print("  by state:", " ".join(f"{v['st']}:{v['supDistricts']}/{v['districts']}" for v in sorted(index["states"].values(), key=lambda v: v["st"])))
