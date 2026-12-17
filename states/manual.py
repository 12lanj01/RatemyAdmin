"""States whose directory files had to be downloaded by hand (their sites block automated downloads).
The files live in sources/manual/; replace them with newer downloads and the monthly run picks them up.

  NC  EDDIE "Custom Report - School" CSV          -> principals (with federal school ids)
  WV  WVDE County Superintendent List (xlsx)       -> superintendents
  MN  MDE-ORG "MDE Active" contacts extract (CSV)  -> superintendents, principals, APs, charter directors
  FL  FDOE superintendents page + district virtual-school contacts (saved as text)
      FDOE Master School ID file, all schools (tab-separated text)  -> principals (with federal school ids)
  NY  NYSED SEDREF reports (CSV)                   -> superintendents and principals
  OH  OEDS DataExtract CSV                         -> superintendents and principals
  CO  CDE "School Districts/Buildings and Personnel" directory (PDF saved as text) -> superintendents, district leaders, principals
"""
import csv, io, re
from collections import Counter
from pathlib import Path

from adapters import person, classify, ROOT

MANUAL = ROOT / "sources" / "manual"
NC_URL = "https://apps.schools.nc.gov/public/f?p=125:1"
WV_URL = "https://wvde.us/"
CO_URL = "https://www.cde.state.co.us/cdereval/downloadablemailinglabels"


def nc(ids):
    """EDDIE "Active Schools Report - All LEAs" (open, new or re-opened schools; CSV downloaded by hand): each district's
    superintendent and each school's principal/director. Federal school ids come from the older EDDIE custom report
    (nc_eddie_schools.csv) by district + school code."""
    fed = {}
    old = MANUAL / "nc_eddie_schools.csv"
    if old.exists():
        for r in csv.DictReader(io.StringIO(old.read_text(encoding="utf-8-sig", errors="replace"))):
            fed[(r.get("PSU Number", "").strip(), r.get("School Number", "").strip())] = r.get("Federal School Number")
    f = MANUAL / "nc_eddie_active_schools.csv"
    supts = {}
    for r in csv.DictReader(io.StringIO(f.read_text(encoding="utf-8-sig", errors="replace"))):
        psu, code = r["PSU Code"].strip(), r["School Code"].strip()
        if r.get("Superintendent", "").strip() and psu not in supts:
            lea = ids.state("NC", "L", psu) or ids.named("NC", "L", r["PSU Name"], r.get("PSU City"))
            supts[psu] = (lea, person(r["Superintendent"]), "Superintendent", "superintendent")
        org = ids.org(fed.get((psu, code))) or ids.state("NC", "S", psu + code) or ids.named("NC", "S", r["School"], r.get("School City"))
        title = "Director" if "charter" in r.get("PSU Type", "").lower() else "Principal"
        yield org, person(r.get("Principal/Director")), title, "principal"
    yield from supts.values()
nc.url = "https://apps.schools.nc.gov/public/f?p=125:1"   # EDDIE State Reports


def wv(ids):
    import openpyxl
    ws = openpyxl.load_workbook(MANUAL / "wv_county_superintendents.xlsx", read_only=True).active
    rows = [[("" if c is None else str(c)).strip() for c in r] for r in ws.iter_rows(values_only=True)]
    h = next(i for i, r in enumerate(rows) if "County" in r and "Superintendent" in r)
    head = rows[h]
    for r in rows[h + 1:]:
        x = dict(zip(head, r))
        if not x.get("County") or not x.get("Superintendent"):
            continue
        org = ids.named("WV", "L", f"{x['County']} County Schools") or ids.named("WV", "L", f"{x['County']} County")
        raw = x["Superintendent"]
        interim = re.search(r"\((interim|acting)\)", raw, re.I)
        raw = re.sub(r"\s*\([^)]*\)", "", raw).replace('"', "")
        yield org, person(raw), ("Interim Superintendent" if interim else "Superintendent"), "superintendent"
wv.url = WV_URL


# ---- Colorado: a printed directory, so it is read line by line ----
TITLE_START = re.compile(r"^(SUPERINTENDENT|DEPUTY|ASSOCIATE|ASST\.?|ASSISTANT|CHIEF|DIRECTOR|DIR|EXEC|EXECUTIVE|SR|SENIOR|COORDINATOR|"
                         r"PRINCIPAL|GENERAL|PRESIDENT|SCHOOL|BOARD|BUSINESS|ICAP|GRADUATION|CHILD|PLANNING|TELECOMMUNICATIONS|"
                         r"ADMINISTRATIVE|HUMAN|SPECIAL|CURRICULUM|INTERIM|ACTING|MANAGER|SUPERVISOR|SECRETARY|TREASURER|"
                         r"FINANCE|FINANCIAL|TRANSPORTATION|FOOD|NUTRITION|TECHNOLOGY|WORK|SAFETY|HEAD|CFO|CEO|COO|HR|IT|ELL|"
                         r"GIFTED|MIGRANT|HOMELESS|TITLE|FEDERAL|ASSESSMENT|ATHLETIC|ACCOUNTING|PAYROLL|OFFICE|REGISTRAR|NURSE|"
                         r"COMMUNICATIONS|PUBLIC|LEAD|ACCOUNTANT|ADMINISTRATOR|DISTRICT)$")
TITLE_WORD = re.compile(r"^(OF|AND|&|THE|FOR|TO|ED|EDUCATION|EDUATION|SERVICES|SCHOOLS?|ELEMENTARY|SECONDARY|OFFICER|RESOURCES?|"
                        r"OPERATIONS|ACADEMIC|INSTRUCTION|LEARNING|STUDENT|STUDENTS|SUPPORT|PROGRAMS?|FACILITIES|CONSTRUCTION|"
                        r"MAINTENANCE|DATA|LEADERSHIP|EQUITY|ENGAGEMENT|COUNSEL|BUDGET|RISK|MANAGEMENT|DEVELOPMENT|PROF\.?|"
                        r"DEV|K-8|K-12|EARLY|CHILDHOOD|CHILDCARE|INTERVENTION|SECURITY|ENTERPRISE|POST|WORKFORCE|READINESS|"
                        r"CONTACT|LIAISON|WELFARE|GUIDELINES|INITIATIVES|DIVERSE|CULTURALLY|LINGUISTICALLY|CAREER|TECH|"
                        r"POSTSECONDARY|ATHLETICS|ACTIVITIES|COMPUTING|ADMINISTRATIVE|ANALYTICS|EVALUATION|EVLAUATION|"
                        r"INNOVATION|ACCOUNTABILITY|IMPROVEMENT|SPECIAL|SCHOOLS|LIBRARY|MEDIA|ASST|EXEC|BASED|CLDE|ELD|ESL|"
                        r"TRANSPORATION|COORDINATOR|DIRECTOR|ASSESSMENT|CURRICULUM|COMMUNICATIONS|PUPIL|PERSONNEL|"
                        r"OPERATING|BOARD|PRESIDENT|SECRETARY|COMMUNITY|RELATIONS|NUTRITION|FINANCE|HUMAN)$")
GRADES = re.compile(r"\b(PK|K|\d{2})-(PK|\d{2}|K)\b")
HEAD = re.compile(r"^(SCHOOL DISTRICTS/BUILDINGS|MAILING ADDRESS|DISTRICT\s*$|LEGAL NAME|CONGRESSIONAL|EMAIL:|WEB:|FAX#|TYPE$|PRINCIPAL$|"
                  r"ELEMENTARY/JUNIOR SCHOOLS|MIDDLE SCHOOLS|SENIOR SCHOOLS|OTHER SCHOOLS|\d+$)")


def split_people(line):
    """'WILL PIERCE SUPERINTENDENT STACEY YOSHIMOTO CHIEF FINANCIAL OFFICER' -> [(name, title), ...]"""
    toks, out, i = line.split(), [], 0
    while i < len(toks):
        j = i
        while j < len(toks) and not TITLE_START.match(toks[j]):
            j += 1
        name = toks[i:j]
        if j >= len(toks):
            break
        k = j + 1
        while k < len(toks) and (TITLE_WORD.match(toks[k]) or TITLE_START.match(toks[k])):
            k += 1
        title = toks[j:k]
        if 2 <= len(name) <= 4:
            out.append((" ".join(name), " ".join(title)))
        i = k
    return out


def co(ids):
    text = (MANUAL / "co_districts_buildings_personnel.txt").read_text(errors="replace")
    lines = [l.rstrip() for l in text.splitlines()]
    district, lea, mode, legal_next = None, None, None, False
    for n, l in enumerate(lines):
        s = l.strip()
        if not s:
            continue
        if s.startswith("SCHOOL DISTRICTS/BUILDINGS"):
            # the next lines are the county and then the district name
            nxt = [x.strip() for x in lines[n + 1:n + 5] if x.strip()]
            if len(nxt) >= 2:
                name = nxt[1]
                if name != district:
                    district, mode = name, None
                    o = ids.named("CO", "L", name)
                    lea = o
            continue
        if s == "LEGAL NAME:":
            legal_next = True
            continue
        if legal_next:
            legal_next = False
            if not lea:
                lea = ids.named("CO", "L", s)
            continue
        if s == "DISTRICT PERSONNEL":
            mode = "district"; continue
        if re.match(r"^(ELEMENTARY/JUNIOR SCHOOLS|MIDDLE SCHOOLS|SENIOR SCHOOLS|OTHER SCHOOLS|SCHOOLS)\b", s):
            mode = "school"; continue
        if HEAD.match(s):
            continue
        if mode == "district" and lea:
            for name, title in split_people(s):
                t = title.title().replace("Asst.", "Assistant").replace("Exec ", "Executive ")
                role = classify(t)
                if role:
                    yield lea, person(name), t, role
        elif mode == "school":
            m = None
            for m in GRADES.finditer(s):
                pass
            if not m:
                continue
            school = re.split(r"\s+\d", s[:m.start()], maxsplit=1)[0].strip()
            names = s[m.end():].split()
            if not names:
                continue
            principals = [" ".join(names)] if len(names) <= 3 else [" ".join(names[:len(names) // 2]), " ".join(names[len(names) // 2:])]
            org = ids.named("CO", "S", school, None, lea[1:] if lea else None) or ids.named("CO", "S", school)
            for p in principals:
                yield org, person(p), "Principal", "principal"
co.url = CO_URL


MN_URL = "https://pub.education.mn.gov/MdeOrgView/contact/contactTypeList"


MN_EXTRACT_URL = "https://pub.education.mn.gov/MdeOrgView/tag/extractContacts/MDE_ACTIVE?description="
CHARTER_HEAD = re.compile(r"^(interim |co-)?(executive )?director$|^head of school$|^administrator$|^director/principal$", re.I)


def mn(ids):
    """MDE-ORG "MDE Active" contacts extract (CSV, one row per organization's main contact, with NCES ids), saved by
    hand because the site blocks automated downloads: principals and assistant principals of public schools,
    superintendents and central office of districts, and the director of each charter school (its head)."""
    f = MANUAL / "mn_mde_active_contacts.csv"
    best = {}
    for r in csv.DictReader(io.StringIO(f.read_text(encoding="utf-8-sig", errors="replace"))):
        org = ids.org(re.sub(r"\D", "", r.get("NCES ID") or ""))
        if not org:
            continue                                   # private and non-school organizations have no federal id
        title = " ".join((r.get("Title") or "").split())
        role = classify(title)
        charter = (r.get("District Type") or "").strip() == "7"
        dtype = (r.get("District Type") or "").strip()
        if not role and CHARTER_HEAD.match(title) and (charter or (org[0] == "L" and dtype not in ("1", "2", "3"))):
            role = "principal" if org[0] == "S" else "superintendent"   # a charter's or education district's / co-op's head
        if role not in ("superintendent", "central_office", "principal", "assistant_principal"):
            continue
        name = person(r.get("First Name"), r.get("Last Name")) or person(r.get("Name"))
        if not name:
            continue
        # the extract lists some people twice (one row per contact type), sometimes with a short first name:
        # keep one row per person, with the fuller name ("Stefanie Youngberg" over "Stef Youngberg")
        k = (org, role, name.split()[-1].lower())
        if k not in best or len(name) > len(best[k][1]):
            best[k] = (org, name, title, role)
    # Some organizations list two different heads (a new and a former director, one row per contact type). Where
    # MDE-ORG's own "District Superintendents" page (saved earlier, sources/manual/mn_superintendents.txt) names one
    # of them, keep only that one; otherwise both go to the audit, which shows whichever the district's site confirms.
    page = MANUAL / "mn_superintendents.txt"
    listed = set()
    if page.exists():
        for line in page.read_text(errors="replace").splitlines():
            parts = line.split("\t")
            if len(parts) >= 3 and re.fullmatch(r"\d{4}-\d{2}", parts[1].strip()):
                listed.add(person(parts[0]).split()[-1].lower() if person(parts[0]) else "")
    heads = {}
    for k, v in best.items():
        if v[3] == "superintendent":
            heads.setdefault(v[0], []).append(k)
    for org, ks in heads.items():
        if len(ks) > 1:
            on_page = [k for k in ks if k[2] in listed]
            if len(on_page) == 1:
                for k in ks:
                    if k != on_page[0]:
                        del best[k]
    yield from best.values()
mn.url = MN_EXTRACT_URL


OH_URL = "https://oeds.education.ohio.gov/dataextract"


def oh(ids):
    """OEDS DataExtract CSVs, one row per organization with SUPERINTENDENT and PRINCIPAL columns and IRNs:
    oh_oeds_extract.csv (schools) and oh_oeds_districts.csv (districts, where the superintendent IRNs match)."""
    val = lambda v: re.sub(r'^="?|"$', "", (v or "").strip())
    rows = []
    for fn in ("oh_oeds_districts.csv", "oh_oeds_extract.csv"):
        if not (MANUAL / fn).exists():
            continue
        lines = (MANUAL / fn).read_text(encoding="utf-8-sig", errors="replace").splitlines()
        start = next(i for i, l in enumerate(lines) if l.startswith("IRN,"))
        rows += list(csv.DictReader(io.StringIO("\n".join(lines[start:]))))
    for r in rows:
        r = {k: val(v) for k, v in r.items() if k}
        if r.get("STATUS", "Open") != "Open" or "Nonpublic" in r.get("ORGANIZATION TYPE", ""):
            continue
        if r.get("ORGANIZATION TYPE") in ("Career Technical Planning District", "Tech Prep. Regional Centers"):
            continue                                     # planning bodies led by a member district's superintendent
        irn = r.get("IRN", "")
        for col, role, kind in (("SUPERINTENDENT", "superintendent", "L"), ("PRINCIPAL", "principal", "S")):
            name = r.get(col, "")
            if not name or name.upper() == "N/A":
                continue
            org = ids.state("OH", kind, irn) or ids.state("OH", "S" if kind == "L" else "L", irn) or \
                ids.named("OH", kind, r.get("ORGANIZATION NAME"))
            title = "Superintendent" if role == "superintendent" else "Principal"
            if role == "superintendent" and org and org[0] == "S":
                title = "Director"                       # community schools list a director in this column
            yield org, person(name), title, role
oh.url = OH_URL


NY_URL = "https://eservices.nysed.gov/sedreports/list?id=1"


def ny(ids):
    """NYSED SEDREF public reports (CSV): district superintendents and public school principals, keyed by SED code."""
    for fname, kind, role in (("ny_superintendents.csv", "L", "superintendent"), ("ny_principals.csv", "S", "principal")):
        for r in csv.DictReader(io.StringIO((MANUAL / fname).read_text(encoding="utf-8-sig", errors="replace"))):
            sed = (r.get("SED Code") or "").strip()
            org = ids.state("NY", kind, sed) or ids.named("NY", kind, r.get("Legal Name")) or ids.named("NY", kind, r.get("Popular Name"))
            title = " ".join((r.get("CEO Title") or "").split()).title() or role.title()
            yield org, person(r.get("CEO FName"), r.get("CEO LName")), title, classify(title) or role
ny.url = NY_URL


FL_URL = "https://www.fldoe.org/accountability/data-sys/school-dis-data/superintendents.stml"
FL_VIRTUAL_URL = "https://www.fldoe.org/schools/school-choice/virtual-edu/directories/"
FL_COUNTY = {"dade": "miami-dade"}


def fl_district(ids, county):
    c = county.strip().lstrip("*").strip()
    return ids.named("FL", "L", FL_COUNTY.get(c.lower(), c)) or ids.named("FL", "L", c + " County")


def fl(ids):
    """FDOE superintendents page and district virtual-school contacts page, both saved as text."""
    lines = [l.strip() for l in (MANUAL / "fl_superintendents.txt").read_text(errors="replace").splitlines()]
    start = lines.index("Florida Public School Superintendents")
    end = next(i for i, l in enumerate(lines) if l.startswith("Special and Lab School"))
    for i in range(start + 1, end - 1):
        m = re.match(r"^(.+?),\s*((?:Interim |Acting )?Superintendent)$", lines[i + 1])
        if m and not re.search(r"\d", lines[i]):
            yield fl_district(ids, lines[i]), person(m.group(1)), m.group(2), "superintendent"
    # district virtual schools: county / name / title / phone / email / school
    v = [l.strip() for l in (MANUAL / "fl_virtual_contacts.txt").read_text(errors="replace").splitlines() if l.strip()]
    for i, l in enumerate(v):
        if "@" in l and i >= 4 and re.match(r"^[\d(]", v[i - 1]):
            county, name, title, school = v[i - 4], v[i - 3], v[i - 2], v[i + 1] if i + 1 < len(v) else ""
            role = "principal" if re.search(r"principal", title, re.I) and not re.search(r"vice|assistant", title, re.I) else classify(title)
            if not role:
                continue
            org = (ids.named("FL", "S", school) if role == "principal" and not school.startswith("www") else None) or fl_district(ids, county)
            yield org, person(name), title, role
fl.url = FL_URL


FL_MSID_URL = "https://www.fldoe.org/accountability/data-sys/school-dis-data/"


def fl_msid(ids):
    """FDOE Master School ID (MSID) file: active schools with principal names and federal district/school numbers."""
    text = (MANUAL / "fl_msid_all_schools.tsv").read_text(encoding="latin-1")
    for r in csv.DictReader(io.StringIO(text), delimiter="\t"):
        if r.get("ACTIVITY_CODE") != "A" or not (r.get("PRINCIPAL_LAST") or "").strip():
            continue
        nces = (r.get("FEDERAL_DIST_NO") or "").strip().zfill(7) + (r.get("FEDERAL_SCHL_NO") or "").strip().zfill(5)
        org = ids.org(nces) or ids.named("FL", "S", r.get("SCHOOL_NAME_LONG"), r.get("PHYSICAL_CITY"))
        yield org, person(r.get("PRINCIPAL_FIRST"), r.get("PRINCIPAL_LAST")), "Principal", "principal"
fl_msid.url = FL_MSID_URL


LA_URL = "https://doe.louisiana.gov/data-and-reports"


def la(ids):
    """LDOE school directory workbook: principals (public and charter sheets) and district superintendents."""
    import openpyxl
    wb = openpyxl.load_workbook(MANUAL / "la_school_directory_2026_27.xlsx", read_only=True)
    def rows(name):
        it = wb[name].iter_rows(values_only=True)
        head = [str(h or "").strip().lower() for h in next(it)]
        for r in it:
            yield {head[i]: ("" if v is None else str(v).strip()) for i, v in enumerate(r) if i < len(head)}
    for sheet in ("Public Schools", "Public Charters"):
        for r in rows(sheet):
            site, sponsor = r.get("sitecd", ""), r.get("sponsorcd", "")
            org = (ids.state("LA", "S", sponsor + site) or ids.state("LA", "S", site)
                   or ids.named("LA", "S", r.get("sitename"), r.get("physicalcityaddr")))
            yield org, person(r.get("firstname"), r.get("lastname")), "Principal", "principal"
    for r in rows("District Superintendents"):
        org = ids.state("LA", "L", r.get("sponsorcd")) or ids.named("LA", "L", r.get("sponsorname"))
        yield org, person(r.get("adminfirstname"), r.get("adminlastname")), "Superintendent", "superintendent"
la.url = LA_URL

HI_URL = "https://iportal.k12.hi.us/phonedirectory"


def hi(ids):
    """HIDOE school directory (page text, newest names) plus the department's SchoolList workbook (codes, cities)."""
    import gzip
    code2nces = {}
    with gzip.open(Path(__file__).resolve().parent.parent / "sources" / "ccd_ids.csv.gz", "rt") as f:
        for r in csv.DictReader(f):
            if r["ST"] == "HI" and r["kind"] == "school":
                code2nces.setdefault(r["state_id"].rsplit("-", 1)[-1].lstrip("0"), r["nces_id"])
    lines = [l.strip() for l in (MANUAL / "hi_directory.txt").read_text(encoding="utf-8").splitlines()]
    seen = set()
    for i, l in enumerate(lines):
        # each school: code, name, "(map)", grades, phones, principal
        if re.fullmatch(r"\d{3}", l) and i + 5 < len(lines) and lines[i + 2] == "(map)":
            code, name, principal = l, lines[i + 1], lines[i + 5]
            if not principal or re.match(r"^\d{3}$", principal):
                continue
            nces = code2nces.get(code.lstrip("0"))
            org = ids.org(nces) if nces else None
            org = org or ids.named("HI", "S", name.replace("Elem", "Elementary").replace("Inter ", "Intermediate "))
            seen.add(code)
            yield org, person(principal), "Principal", "principal"
    xl = MANUAL / "hi_schoollist.xlsx"
    if xl.exists():
        import openpyxl
        wb = openpyxl.load_workbook(xl, read_only=True)
        for ws in wb.worksheets:
            it = ws.iter_rows(values_only=True)
            head = [str(h or "").strip().lower() for h in next(it)]
            for row in it:
                r = dict(zip(head, row))
                code = str(r.get("code") or "").strip()
                if not code or code in seen or not r.get("principal"):
                    continue
                nces = code2nces.get(code.lstrip("0"))
                org = (ids.org(nces) if nces else None) or ids.named("HI", "S", str(r.get("name") or "").replace(" - PCS", ""), r.get("city"))
                yield org, person(str(r["principal"])), "Principal", "principal"
hi.url = HI_URL


NV_URL = "https://doe.nv.gov/school-and-district-information"   # "State of Nevada Local School District Superintendents" PDF, rev. 08/27/2025


def supts_csv(fname, url):
    """A short official superintendent list copied by hand into sources/manual/<fname> (nces, district, superintendent[, title])."""
    def fn(ids):
        for r in csv.DictReader(open(MANUAL / fname)):
            yield ids.org(r["nces"]), person(r["superintendent"]), r.get("title") or "Superintendent", "superintendent"
    fn.url = url
    return fn


nv = supts_csv("nv_superintendents.csv", NV_URL)   # the 17 county districts, from NDE's administrators list
md = supts_csv("md_superintendents.csv", "https://msde.maryland.gov/media/17501")   # MSDE Local Education Agency Superintendents, updated July 1, 2026


AL_URL = "https://eddir.alsde.edu/SiteInfo/PublicPrivateReligiousSites"
_STOP = {"school", "schools", "elementary", "middle", "high", "junior", "intermediate", "primary", "academy", "center",
         "the", "of", "and", "magnet", "k8", "k-8", "el", "elem", "es", "ms", "hs", "jr", "sr", "county", "city"}


def _words(n):
    return {w for w in re.findall(r"[a-z0-9]+", (n or "").lower().replace("magnet", " ").replace("school", " school ")) if w not in _STOP}


def school_in_district(ids, st, leaid, name, city=None):
    """A school by name inside one district: exact (normalized) first, then the only school of that district
    whose distinctive words match ("Jubilee Elementary" = "Jubilee Elementary School", "WE Putnam Middle School-Magnet")."""
    o = ids.named(st, "S", name, city, leaid) or ids.named(st, "S", name, city)
    if o or not leaid:
        return o
    want = _words(name)
    if not want:
        return None
    fits = [sid for sid, sname in district_schools(st).get(leaid, []) if want == _words(sname) or (want <= _words(sname) and len(want) >= 2)]
    return "S" + fits[0] if len(fits) == 1 else None


_DS = {}


def district_schools(st):
    if st not in _DS:
        import gzip
        d = {}
        with gzip.open(Path(__file__).resolve().parent.parent / "sources" / "ccd_ids.csv.gz", "rt") as f:
            for r in csv.DictReader(f):
                if r["ST"] == st and r["kind"] == "school":
                    d.setdefault(r["leaid"], []).append((r["nces_id"], r["name"]))
        _DS[st] = d
    return _DS[st]


def al(ids):
    """ALSDE Education Directory, "School Information - Public" export for 2026-27 (CSV, downloaded by hand: the site
    shows bots a blank page). System Name | School Name | Administrator | address... No ids, so schools are matched by
    name inside their system."""
    rows = list(csv.reader(io.StringIO((MANUAL / "al_school_information_2026_27.csv").read_text(encoding="utf-8-sig", errors="replace"))))
    # the export repeats rows, and lists career-tech centers once per feeder school with that school's principal:
    # one row per school and person, and a school with 3+ different "administrators" is skipped
    uniq = {(r[0].strip(), " ".join(r[1].split()), " ".join(r[2].split())): r for r in rows[2:] if len(r) >= 10 and r[2].strip()}
    per_school = Counter((k[0], k[1]) for k in uniq)
    for (system, school, admin), r in uniq.items():
        if per_school[(system, school)] > 2:
            continue
        city = r[4].strip()
        lea = ids.named("AL", "L", system) or ids.named("AL", "L", system + " County") or ids.named("AL", "L", system + " City")
        org = school_in_district(ids, "AL", lea[1:] if lea else None, school, city)
        yield org, person(admin), "Principal", "principal"
al.url = AL_URL


def nd(ids):
    """ND DPI 2026-27 staff list (records request, dated 12/9/2026), administrators only (nd_staff.py extract).
    District and school by name; superintendents and district staff go on the district, principals on their school."""
    for r in csv.DictReader(open(MANUAL / "nd_dpi_admins_2026-27.csv")):
        lea = ids.named("ND", "L", r["district"])
        if r["role"] in ("principal", "assistant_principal"):
            org = school_in_district(ids, "ND", lea[1:] if lea else None, r["school"])
            sch = district_schools("ND").get(lea[1:], []) if lea else []
            if not org and len(sch) == 1:
                org = "S" + sch[0][0]                                # a one-school district
            if not org and sch:
                # "Alexander Public School" is the whole K-12 building; federal data splits it into Alexander
                # Elementary and Alexander Secondary, so the principal's level picks the school
                level = {"Elementary": r"elem", "Secondary": r"high|secondary|\bhs\b|jr[-/ ]?sr",
                         "Junior High/Middle School": r"middle|junior|jr\b"}
                lv = next((v for k, v in level.items() if r["title"].startswith(k)), None)
                fits = [i for i, n in sch if lv and re.search(lv, n, re.I)]
                if len(fits) == 1:
                    org = "S" + fits[0]
        else:
            org = lea
        yield org, person(r["first"], r["last"]), r["title"], r["role"]
nd.url = "records:nd-dpi-staff-2026-27"


MANUAL_STATES = {"AL": al, "ND": nd, "NV-supts": nv, "MD-supts": md, "NC": nc, "WV": wv, "CO": co, "MN": mn, "OH": oh, "NY": ny, "FL": fl, "FL-msid": fl_msid, "LA": la, "HI": hi}
