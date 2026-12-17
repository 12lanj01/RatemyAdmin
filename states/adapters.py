"""State education department directories -> rma.sqlite admins (source='state').

  python states/adapters.py CA,IL,IN,VA,TX,PA      # or "all"

Each adapter downloads its state's official file, reads superintendents and principals,
ties each to an NCES district or school id, and replaces that state's earlier 'state' rows.
Runs in GitHub Actions (state sites are reachable there). Prints a match report per state;
a state whose file can't be read is skipped, so one broken site never blocks the others.
"""
import csv, gzip, io, re, sqlite3, sys, time, traceback
from collections import Counter
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from roles import classify, clean_name, looks_like_name  # noqa: E402

UA = "RateMyAdminBot/0.1 (+https://github.com/lancasterj1-ai/RatemyAdmin)"
ROOT = Path(__file__).resolve().parent.parent
BLANK = re.compile(r"^(no data|n/?a|none|tbd|vacant|open|-+|0|position vacant|vacant position|vacancy)$", re.I)


# ---------- shared helpers ----------
class Ids:
    """NCES ids, plus lookups from each state's own ids (digits only) and from names, to NCES ids.
    A key that points at two different schools is dropped rather than guessed."""
    AMBIG = "?"

    def __init__(self):
        self.nces, self.by_state, self.by_name, self.by_suffix = set(), {}, {}, {}
        with gzip.open(ROOT / "sources/ccd_ids.csv.gz", "rt") as f:
            for r in csv.DictReader(f):
                k = "L" if r["kind"] == "district" else "S"
                org = k + r["nces_id"]
                self.nces.add(org)
                parts = r["state_id"].split("-")[1:]          # "TX-054901-054901001" -> ["054901","054901001"]
                keys = {"-".join(parts), parts[-1], "".join(parts)}
                if len(parts) > 1:
                    keys.add(parts[0] + parts[-1][-4:])       # district + 4-digit building code
                for key in keys:
                    d = re.sub(r"\D", "", key)
                    for v in {d, d.lstrip("0")}:
                        self._put(self.by_state, (r["ST"], k, v), org)
                last = re.sub(r"\D", "", parts[-1])
                for n in range(4, len(last)):                  # "001010" -> KY "001001010"
                    self._put(self.by_suffix, (r["ST"], k, last[-n:]), org)
                self._put(self.by_name, (r["ST"], k, self.norm(r["name"])), org)
                self._put(self.by_name, (r["ST"], k, self.norm(r["name"]), (r["city"] or "").lower()), org)
                self._put(self.by_name, (r["ST"], k, self.norm(r["name"]), r["leaid"]), org)

    def _put(self, d, key, org):
        if d.get(key, org) != org:
            d[key] = self.AMBIG
        else:
            d[key] = org

    @staticmethod
    def norm(n):
        n = (n or "").lower()
        n = re.sub(r"\b(elementary|elem|el)\b", "e", n)
        n = re.sub(r"\b(high school|h s|hs|high)\b", "h", n)
        n = re.sub(r"\b(middle school|middle|ms|jr high|junior high)\b", "m", n)
        n = re.sub(r"\b(school district|public schools|school|schools|district|sd|isd|usd|the|of|and)\b", "", n)
        return re.sub(r"[^a-z0-9]", "", n)

    def org(self, nces):
        """'1730990' -> 'L1730990'; '173099003226' -> 'S173099003226' (if NCES knows it)."""
        n = re.sub(r"\D", "", str(nces or ""))
        if len(n) in (6, 11):
            n = "0" + n                                   # leading zero lost in a spreadsheet
        k = "L" + n if len(n) == 7 else "S" + n if len(n) == 12 else None
        return k if k in self.nces else None

    def state(self, st, kind, sid):
        d = re.sub(r"\D", "", str(sid or ""))
        if not d:
            return None
        for v in (d, d.lstrip("0"), d.zfill(6), d.zfill(9)):
            o = self.by_state.get((st, kind, v))
            if o and o != self.AMBIG:
                return o
        o = self.by_suffix.get((st, kind, d)) if len(d) >= 5 else None   # unique trailing digits only
        return o if o and o != self.AMBIG else None

    def named(self, st, kind, name, city=None, leaid=None):
        n = self.norm(name)
        if not n:
            return None
        for key in ((st, kind, n, leaid) if leaid else None, (st, kind, n, (city or "").lower()) if city else None, (st, kind, n)):
            o = self.by_name.get(key) if key else None
            if o and o != self.AMBIG:
                return o
        return None


def person(first, last=None):
    first = "" if BLANK.match(str(first or "").strip()) else first
    last = None if last is None else ("" if BLANK.match(str(last).strip()) else last)
    n = " ".join(f"{first or ''} {last or ''}".split()) if last is not None else " ".join(str(first or "").split())
    if not n or BLANK.match(n):
        return ""
    n = clean_name(n)
    if n.isupper() or n.islower():
        n = n.title()
        n = re.sub(r"\b(Mc)([a-z])", lambda m: m.group(1) + m.group(2).upper(), n)   # MCDONALD -> McDonald
        n = re.sub(r"'S\b", "'s", n)
    return n if len(n) >= 4 and not re.search(r"\d|@", n) else ""


def get(url, **kw):
    with httpx.Client(headers={"User-Agent": UA}, follow_redirects=True, timeout=180) as c:
        r = c.get(url, **kw)
        r.raise_for_status()
        return r


def table(data, sheet=None, header_row=None, find=None):
    """Rows of a csv/tsv/xls/xlsx payload as dicts, header found by `find` (a column name) if given."""
    if data[:2] == b"PK":
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True)
        ws = wb[sheet] if sheet else wb.worksheets[0]
        rows = [[("" if c is None else str(c)) for c in r] for r in ws.iter_rows(values_only=True)]
    elif data[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        import xlrd
        wb = xlrd.open_workbook(file_contents=data)
        sh = wb.sheet_by_name(sheet) if sheet else wb.sheet_by_index(0)
        rows = [[(str(int(v)) if isinstance(v, float) and v == int(v) else str(v)) for v in sh.row_values(i)] for i in range(sh.nrows)]
    else:
        text = data.decode("utf-8-sig", errors="replace")
        first = text.splitlines()[0] if text else ""
        delim = "\t" if first.count("\t") > first.count(",") else ","
        rows = list(csv.reader(io.StringIO(text), delimiter=delim))
    if find:
        header_row = next(i for i, r in enumerate(rows[:30]) if any(c.strip().lower() == find.lower() for c in r))
    h = [" ".join(c.split()) for c in rows[header_row or 0]]
    return [dict(zip(h, (c.strip() for c in r))) for r in rows[(header_row or 0) + 1:] if any(x.strip() for x in r)]


# ---------- adapters: each yields (org_id, name, title, role) ----------
def ca(ids):
    url = "https://www.cde.ca.gov/schooldirectory/report?rid=dl1&tp=txt"
    for r in table(get(url).content):
        if r.get("StatusType") != "Active":
            continue
        name = person(r.get("AdmFName"), r.get("AdmLName"))
        cds = r.get("CDSCode", "")
        if r.get("School") in ("No Data", ""):
            yield ids.org(r.get("NCESDist")) or ids.state("CA", "L", cds[:7]), name, "Superintendent", "superintendent"
        else:
            nces = (r.get("NCESDist") or "") + (r.get("NCESSchool") or "").zfill(5) if r.get("NCESSchool", "").isdigit() else ""
            org = ids.state("CA", "S", cds) or ids.org(nces) or ids.state("CA", "S", cds[-7:])
            yield org, name, "Principal", "principal"
    ca.url = url


def il(ids):
    url = "https://www.isbe.net/_layouts/Download.aspx?SourceUrl=/Documents/dir_ed_entities.xls"
    for r in table(get(url).content, sheet="1 Public Dist & Sch"):
        name = person(r.get("Administrator"))
        if r.get("RecType") == "Dist":
            yield ids.org(r.get("NCES ID")), name, "Superintendent", "superintendent"
        elif r.get("RecType") == "Sch":
            yield ids.org(r.get("NCES ID")), name, "Principal", "principal"
    il.url = url


def in_(ids):
    page = get("https://www.in.gov/doe/it/data-center-and-reports/").text
    m = re.findall(r'href="([^"]*school-directory[^"]*\.xlsx)"', page, re.I)
    url = httpx.URL("https://www.in.gov/doe/it/data-center-and-reports/").join(m[0]) if m else \
        "https://www.in.gov/doe/it/data-center-and-reports/Data-Files/2026-2027-school-directory-2026-10-22.xlsx"
    data = get(str(url)).content
    for r in table(data, sheet="CORP"):
        yield ids.org(r.get("NCES_ID")), person(r.get("SUPERINTENDENT_FIRST_NAME"), r.get("SUPERINTENDENT_LAST_NAME")), "Superintendent", "superintendent"
    for r in table(data, sheet="SCHL"):
        yield ids.org(r.get("NCES_ID")), person(r.get("PRINCIPAL_FIRST_NAME"), r.get("PRINCIPAL_LAST_NAME")), "Principal", "principal"
    in_.url = str(url)


def va(ids):
    url = "https://www.va-doeapp.com/Download.aspx?n=School+Listing"
    for r in table(get(url).content, find="Principal"):
        yield ids.org(r.get("NCES School Num")), person(r.get("Principal")), "Principal", "principal"
    va.url = url


def aspnet_post(url, fields, submit):
    """Fill an ASP.NET WebForms page: keep its hidden fields, set ours, press the button."""
    from bs4 import BeautifulSoup
    with httpx.Client(headers={"User-Agent": UA}, follow_redirects=True, timeout=300) as c:
        soup = BeautifulSoup(c.get(url).text, "html.parser")
        data = {i["name"]: i.get("value", "") for i in soup.select("input[type=hidden][name]")}
        for sel in soup.select("select[name]"):
            opt = sel.find("option", selected=True) or sel.find("option")
            if opt and not sel.has_attr("multiple"):
                data[sel["name"]] = opt.get("value", opt.get_text())
        data.update(submit)
        data.update(fields)          # a list value sends the field once per item (multi-select)
        r = c.post(url, data=data)
        r.raise_for_status()
        return r, soup


def pick_col(cols, *words):
    for w in words:
        for c in cols:
            if all(x in c.lower() for x in w.split()):
                return c
    return None


def tx(ids):
    url = "https://tealprod.tea.state.tx.us/Tea.AskTed.Web/Forms/DownloadFile2.aspx"
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(get(url).text, "html.parser")
    staff = [o.get("value", o.get_text()) for o in soup.select("#lstDistrictStaff option")
             if re.search(r"superintend|director|principal|curriculum|instruction|chief|supervisor|fine arts|athletic|"
                         r"guidance|counsel|bilingual|esl|gifted|career|cte|special programs|federal programs|assessment", o.get_text(), re.I)
             and not re.search(r"board|secretary|clerk", o.get_text(), re.I)]
    r, _ = aspnet_post(url, {"chkPrin": "on", "chkSuper": "on", "lstDistrictStaff": staff},
                       {"btnDownloadFile": "Download File"})
    rows = table(r.content)
    cols = list(rows[0])
    print("  TX columns:", cols)
    c_first, c_last = pick_col(cols, "first name"), pick_col(cols, "last name")
    c_role = pick_col(cols, "role", "position", "title")
    c_type, c_orgnum = pick_col(cols, "organization type"), pick_col(cols, "organization number")
    c_dist = pick_col(cols, "district number")
    print("  TX organization types:", Counter(x.get(c_type) for x in rows).most_common(8))
    for x in rows:
        title = " ".join((x.get(c_role) or "").split()).title()
        low = title.lower()
        role = ("principal" if "principal" in low and "assist" not in low and "vice" not in low else
                "assistant_principal" if "principal" in low else
                classify(title) or ("central_office" if re.search(r"director|chief|coordinator of|administrator", low)
                                    and not re.search(r"board|secretary|clerk|athletic|food|transport|maint|police|security|nurse|health|safety|payroll|purchas", low) else None))
        orgnum = x.get(c_orgnum)
        is_campus = re.search(r"campus|school", x.get(c_type) or "", re.I) and len(re.sub(r"\D", "", orgnum or "")) >= 7
        org = (ids.state("TX", "S", orgnum) if is_campus else None) or ids.state("TX", "L", x.get(c_dist))
        yield org, person(x.get(c_first), x.get(c_last)), title or "Principal", role
    tx.url = url


def pa(ids):
    url = "https://www.edna.pa.gov/Screens/Extracts/wfExtractEntitiesAdmin.aspx"
    f = {"ctl00$MainContent$chkStatusList$0": "1", "ctl00$MainContent$rbAdminTypeList": "0"}
    for i in range(0, 6):                    # all public entity categories (districts, charters, CTCs, IUs ...)
        f[f"ctl00$MainContent$chkPublicEntityCategoryList${i}"] = "on"
    r, _ = aspnet_post(url, f, {"ctl00$MainContent$cmdExport": "Export"})
    print("  PA response:", r.headers.get("content-type"), r.headers.get("content-disposition"), len(r.content))
    rows = table(r.content)
    cols = list(rows[0])
    print("  PA columns:", cols)
    c_first, c_last = pick_col(cols, "first name", "first"), pick_col(cols, "last name", "last")
    c_full = None if c_first else pick_col(cols, "administrator name", "name")
    c_title = pick_col(cols, "title", "position", "admin type")
    c_aun = pick_col(cols, "aun")
    c_sch = pick_col(cols, "school number", "branch", "schl")
    for x in rows:
        title = x.get(c_title) or ""
        role = classify(title) or ("superintendent" if re.search(r"chief executive|chief administrator|superintend|\bceo\b", title, re.I)
                                   else "central_office" if re.search(r"director|chief", title, re.I) else None)
        sch = (x.get(c_sch) or "").strip() if c_sch else ""
        org = (ids.state("PA", "S", f"{x.get(c_aun)}{sch.zfill(4)}") if sch else None)
        if not org:
            org = ids.state("PA", "L", x.get(c_aun))
            if org and role in ("principal", "assistant_principal"):
                import auto
                if org[1:] not in auto.one_school_districts():
                    continue             # school not found: don't list a principal under the whole district
        name = person(x.get(c_full)) if c_full else person(x.get(c_first), x.get(c_last))
        yield org, name, title.strip() or "Administrator", role
    pa.url = url



RI_DIR = "https://datacenter.ride.ri.gov/Directory"


def ri(ids):
    """RIDE Data Center: the public directory lists every school; each school's page lists its leaders by title."""
    from bs4 import BeautifulSoup
    base = "https://datacenter.ride.ri.gov/Directory/"
    with httpx.Client(headers={"User-Agent": UA}, follow_redirects=True, timeout=60) as c:
        html = c.get(RI_DIR).text
        orgs = set(re.findall(r"orgid[\"']?\s*[=:]\s*[\"']?(\d+)", html, re.I))
        queue = [base + "SchoolDetail?orgid=" + o for o in sorted(orgs, key=int)]
        print(f"RI: {len(orgs)} schools in the directory", flush=True)
        seen, done = set(), set()
        while queue:
            url = queue.pop(0)
            if url in done:
                continue
            done.add(url)
            time.sleep(0.3)                                   # polite: one page at a time
            try:
                r = c.get(url)
                if r.status_code != 200:
                    continue
            except Exception:
                continue
            for m in re.finditer(r"(LEA|District)Detail\?orgid=(\d+)", r.text, re.I):   # each school links its district
                u = base + m.group(1) + "Detail?orgid=" + m.group(2)
                if u not in done:
                    queue.append(u)
            is_school = "SchoolDetail" in url
            lines = [l.strip() for l in BeautifulSoup(r.text, "html.parser").get_text("\n").splitlines() if l.strip()]
            body = "\n".join(lines)
            nces = (re.search(r"NCES Code:\s*(\d+)", body) or [None, ""])[1]
            code = (re.search(r"(?:School|LEA|District) Code:\s*(\d+)", body) or [None, ""])[1]
            name = lines[lines.index("School Details") + 1] if "School Details" in lines else ""
            kind = "S" if is_school else "L"
            org = ids.org(nces) or (ids.state("RI", kind, code) if code else None) or (ids.named("RI", kind, name) if name else None)
            for k, l in enumerate(lines):
                if l != "Title:" or k == 0 or k + 1 >= len(lines):
                    continue
                who, title = lines[k - 1], lines[k + 1]
                role = classify(title)
                if not role or (is_school and role in ("superintendent", "central_office", "supervisor")):
                    continue                                  # district staff repeat on every school page
                key = (org, who.lower(), role)
                if key in seen:
                    continue
                seen.add(key)
                yield org, person(who), title, role, url
ri.url = RI_DIR

SC_ARC = "https://services5.arcgis.com/tMDU4iABlmKqkZWJ/arcgis/rest/services/SC_SchoolDirectory_view/FeatureServer"
SC_SCHOOLS, SC_DISTRICTS = 18, 20      # layer ids: every school with its principal; every district with its superintendent


def arcgis_rows(url, layer, fields):
    """All records of a public ArcGIS layer, a page at a time."""
    out, offset = [], 0
    with httpx.Client(headers={"User-Agent": UA}, follow_redirects=True, timeout=120) as c:
        while True:
            r = c.get(f"{url}/{layer}/query", params={"where": "1=1", "outFields": fields, "returnGeometry": "false",
                                                      "orderByFields": "OBJECTID", "resultOffset": offset,
                                                      "resultRecordCount": 1000, "f": "json"})
            r.raise_for_status()
            d = r.json()
            if "error" in d:
                raise RuntimeError(d["error"])
            page = [f["attributes"] for f in d.get("features", [])]
            out += page
            if not page or not d.get("exceededTransferLimit"):
                return out
            offset += len(page)


def interim(raw):
    """'Interim - Mr. John Roe' -> ('Mr. John Roe', 'Interim ')."""
    m = re.match(r"^\s*\(?(acting|interim)\)?\s*[-:,]?\s*(.*)$", raw or "", re.I)
    return (m.group(2), m.group(1).title() + " ") if m else (raw, "")


def sc(ids):
    """SC Department of Education school directory (its public ArcGIS service): principal of every school
    (PrinFullName, keyed by the 7-digit state school id) and superintendent of every district."""
    schools = arcgis_rows(SC_ARC, SC_SCHOOLS, "SID,SchoolName,PrinFullName,District_Name")
    print(f"  SC: {len(schools)} school rows ({len({s['SID'] for s in schools})} distinct ids)")
    for s in schools:
        raw, pre = interim(s.get("PrinFullName"))
        yield (ids.state("SC", "S", s.get("SID")) or ids.named("SC", "S", s.get("SchoolName"))), person(raw), pre + "Principal", "principal"
    districts = arcgis_rows(SC_ARC, SC_DISTRICTS, "DistrictID,SD_Name,District_Name,Name")
    print(f"  SC: {len(districts)} district rows")
    for d in districts:
        raw, pre = interim(d.get("Name"))
        yield (ids.state("SC", "L", str(d.get("DistrictID") or "").zfill(4)) or ids.named("SC", "L", d.get("District_Name"))), \
            person(raw), pre + "Superintendent", "superintendent"
sc.url = SC_ARC

GA_CSV = "https://app3.doe.k12.ga.us/ows-bin/owa/main_pack_school_addr.main_print_addr_csv"


def ga(ids):
    """GaDOE school address list ("DownLoad School Information"): one row per school with the principal's
    title and name. No school codes, so schools are matched by name within their district."""
    data = get(GA_CSV).content
    rows = table(data, find="Principal Name")
    print(f"  GA: {len(rows)} rows, columns {list(rows[0])[:12] if rows else []}")
    lea_cache = {}
    for r in rows:
        dist, school = r.get("District") or "", r.get("School") or ""
        t = " ".join((r.get("Principal Title") or "").split())     # usually a salutation (Mr., Dr.)
        title = t.title() if classify(t) in ("principal", "assistant_principal") or re.search(r"(?i)interim|acting|co-", t) else "Principal"
        role = "principal" if title == "Principal" else classify(title) or "principal"
        dcode, _, dname = dist.partition("-")             # "601-Appling County"
        scode, _, sname = school.partition("-")           # "0103-Appling County High School"
        if dcode.isdigit() and scode.isdigit():
            org = ids.state("GA", "S", f"{dcode}{scode}")
            if org:
                yield org, person(r.get("Principal Name"), r.get("Principal Last Name")), title, role
                continue
            dist, school = dname, sname
        if dist not in lea_cache:
            lea_cache[dist] = ids.named("GA", "L", dist) or ids.named("GA", "L", re.sub(r"(?i)\b(public )?schools?$", "", dist).strip())
        lea = lea_cache[dist]
        org = ids.named("GA", "S", school, r.get("School City"), lea[1:] if lea else None) if lea else None
        org = org or ids.named("GA", "S", school, r.get("School City"))
        yield org, person(r.get("Principal Name"), r.get("Principal Last Name")), title, role
ga.url = GA_CSV

WI_CONTACTS = "https://apps6.dpi.wi.gov/SchDirPublic/contacts"


def wi_download():
    """The WI School Directory is a live app: open Contacts > Statewide Downloads and press 'Download All Contacts'."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        br = pw.chromium.launch()
        ctx = br.new_context(user_agent=UA, accept_downloads=True)
        page = ctx.new_page()
        page.goto(WI_CONTACTS, timeout=120000, wait_until="domcontentloaded")
        page.wait_for_timeout(5000)
        page.get_by_text("Statewide Downloads").first.click()
        page.wait_for_timeout(5000)
        with page.expect_download(timeout=180000) as dl:
            page.get_by_text("Download All Contacts").first.click()
        data = Path(dl.value.path()).read_bytes()
        br.close()
        return data


def wi(ids):
    """WI DPI School Directory, all contacts: 'District Administrator' (WI's superintendent), each public school's
    primary contact when their own title says principal, additional principals and assistant principals."""
    rows = table(wi_download())
    print(f"  WI: {len(rows)} contacts")
    for r in rows:
        if not re.search(r"public school|independent charter|ics governance", r.get("Organization Type") or "", re.I):
            continue
        ctype, local = r.get("Contact Type") or "", " ".join((r.get("Local Title") or "").split())
        lea, sch = (r.get("LEA Code") or "").strip(), (r.get("School Code") or "").strip()
        name = person(r.get("Contact Name"))
        if ctype in ("District Administrator", "Co District Administrator"):
            title = local if classify(local) == "superintendent" else ("Co-Superintendent" if ctype.startswith("Co") else "Superintendent")
            yield ids.state("WI", "L", lea), name, title, "superintendent"
        elif ctype == "Assistant District Administrator":
            title = local if classify(local) == "superintendent" else "Assistant Superintendent"
            yield ids.state("WI", "L", lea), name, title, "superintendent"
        elif ctype in ("Public School Primary Contact", "Add'l Public School Principal", "Assistant Principal"):
            role = classify(local)
            if ctype == "Assistant Principal":
                role, title = "assistant_principal", (local if re.search(r"(?i)principal", local) else "Assistant Principal")
            elif role in ("principal", "assistant_principal"):
                title = local
            elif re.fullmatch(r"(?i)(school )?administrator|director|head of school|school leader|executive director", local):
                role, title = "principal", local     # charter schools' leaders
            else:
                continue                             # a primary contact who isn't the principal (secretary, coordinator)
            org = (ids.state("WI", "S", f"{lea}{sch}") if lea and sch else None) or (ids.state("WI", "S", sch) if sch else None)
            if org:
                yield org, name, title, role
wi.url = WI_CONTACTS

WI_STAFF = "https://publicstaffreports.dpi.wi.gov/PubStaffReport/Public/PublicReport/AllStaffReport"
# DPI position code -> (title, role). Coordinators (09, 64, 92, 93) are left out, as in NJ.
WI_POSITIONS = {
    "05": ("Superintendent", "superintendent"),          # WI calls it "District Administrator"
    "06": ("Assistant Superintendent", "central_office"),
    "08": ("Business Manager", "central_office"),
    "10": ("Director of Instruction", "supervisor"),
    "51": ("Principal", "principal"),
    "52": ("Assistant Principal", "assistant_principal"),
    "79": ("Director of Equity", "supervisor"),
    "80": ("Director of Special Education and Pupil Services", "supervisor"),
    "83": ("Assistant Director of Special Education", "supervisor"),
    "90": ("Central Office Administrator", "central_office"),
    "91": ("Library Media Supervisor", "supervisor"),
}


def wi_staff_download(positions=WI_POSITIONS):
    """DPI Public Staff Reports, All Staff Report, latest year: pick one Assignment Position, Search, Export to Excel.
    The export also has salary and demographics; only name, position, area and agency/school codes are read,
    and nothing is saved to disk."""
    from playwright.sync_api import sync_playwright
    out = {}
    with sync_playwright() as pw:
        br = pw.chromium.launch()
        page = br.new_context(user_agent=UA, accept_downloads=True).new_page()
        page.goto(WI_STAFF, timeout=120000, wait_until="domcontentloaded")
        page.wait_for_function("() => window.$ && $('#PositionDropdown').data('kendoDropDownList')", timeout=60000)
        for code in positions:
            page.evaluate("""async c => { const dd = $('#PositionDropdown').data('kendoDropDownList');
                                         await dd.dataSource.read(); dd.value(c); dd.trigger('change'); }""", code)
            with page.expect_response(lambda r: "GetPublicAllStaffReport" in r.url, timeout=180000):
                page.click("#FilterButton")
            page.wait_for_timeout(1500)
            with page.expect_download(timeout=300000) as dl:
                page.click("#AllStaffReportDownloadButton")
            out[code] = Path(dl.value.path()).read_bytes()
        br.close()
    return out


def wi_staff(ids, files=None):
    """WI DPI All Staff Report: every administrator assignment by name. Adds assistant principals, directors,
    supervisors and central office. Principals and superintendents only where no other source lists one."""
    have, last = set(), set()     # what other sources already list: (org, role) and (org, role, last name)
    db = ROOT / "rma.sqlite"
    if db.exists():
        for o, n, r in sqlite3.connect(db).execute(
                "select a.org_id, a.name, a.role from admins a join orgs o on o.id=a.org_id where o.state='WI' "
                "and a.gone_at is null and coalesce(a.source_url,'') != ?", (WI_STAFF,)):
            have.add((o, r)); last.add((o, r, n.split()[-1].lower()))
    files = files or wi_staff_download()
    code = lambda v: (v or "").split(" - ")[0].strip()
    for pos, data in files.items():
        base, role = WI_POSITIONS[pos]
        rows = table(data)
        print(f"  WI staff {pos} {base}: {len(rows)} assignments")
        for r in rows:
            if code(r.get("Assignment Position")) != pos:
                continue
            lea, sch = code(r.get("Assignment Work Agency")), code(r.get("Assignment Work School"))
            school = sch and sch.strip("0") != ""
            if role in ("principal", "assistant_principal"):
                if not school:
                    continue
                org = ids.state("WI", "S", f"{lea}{sch}") or ids.state("WI", "S", sch)
            else:
                org = ids.state("WI", "L", lea)
            if org and role in ("principal", "superintendent") and (org, role) in have:
                continue
            fix = lambda s: (s or "").title() if (s or "").isupper() else s    # "EMILY Rodriguez" -> "Emily Rodriguez"
            name = person(fix(r.get("First Name")), fix(r.get("Last Name")))
            if org and name and (org, role, name.split()[-1].lower()) in last:
                continue                         # already listed, maybe as "Josh" for "Joshua"
            area = r.get("Assignment Area") or ""
            area = "" if code(area) in ("", "0000") else area.split(" - ", 1)[-1].strip()
            title = f"{base}, {area}" if area and role in ("supervisor", "central_office") else base
            yield org, name, title, role
wi_staff.url = WI_STAFF

MT_OPI = "https://apps.opi.mt.gov/OPIReportingCenter/frmCentralDirectory.aspx?"
MT_SCHOOLS = MT_OPI + ("ProcName=procCentralDirectorySchoolStaffByDistrict&ScreenTitle=Principal%20Database&SelectDistrict=1"
                       "&SelectSector=1&Sector=PUBLIC&SelectRole=1&ShowReport=1")
MT_SYSTEMS = MT_OPI + ("ProcName=procCentralDirectorySystemStaffBySystem&ScreenTitle=Central%20Office%20Staff%20by%20System"
                       "&SelectSystem=1&SelectRole=1&ShowReport=1")


def mt_excel(url):
    r, _ = aspnet_post(url, {}, {"ctl00$ContentPlaceHolder1$btnExcel": "Create Excel Spreadsheet"})
    return table(r.content, find="Last")


def mt(ids):
    """Montana OPI Central Directory: the Principal Database (one row per public school) and Central Office Staff by
    System (superintendents). A system is one or more districts (LEs) sharing a central office, so its superintendent
    is listed on each of them. 'Supervising Teacher' (head teacher of a small rural school) is a teacher: skipped."""
    schools = mt_excel(MT_SCHOOLS)
    print(f"  MT: {len(schools)} schools")
    les = {}
    for r in schools:
        ss, le, sc = [(r.get(k) or "").strip() for k in ("SS", "LE", "SC")]
        if ss and le:
            les.setdefault(ss, set()).add(le)
        title = " ".join((r.get("Title") or "").split())
        if classify(title) not in ("principal", "assistant_principal"):
            continue
        org = (ids.state("MT", "S", f"{le}{sc}") or ids.state("MT", "S", sc)) if sc else None
        yield org, person(r.get("First"), r.get("Last")), title, classify(title), MT_SCHOOLS
    staff = mt_excel(MT_SYSTEMS)
    print(f"  MT: {len(staff)} central office rows")
    for r in staff:
        title = " ".join((r.get("Title") or "").split())
        if not re.match(r"(?i)superintendent", title):
            continue
        name = person(r.get("First"), r.get("Last"))
        for le in sorted(les.get((r.get("SS") or "").strip(), ())):
            yield ids.state("MT", "L", le), name, "Superintendent", "superintendent", MT_SYSTEMS
mt.url = MT_SCHOOLS

ME_STAFF = "https://neo.maine.gov/DOE/neo/Supersearch/ContactSearch/StaffSearchByNonTeachingPosition"
ME_SUPTS = "https://neo.maine.gov/DOE/neo/Supersearch/ContactSearch/ContactSearchByType"
# NEO position id -> (role, title or None to keep NEO's own)
ME_POSITIONS = {"7": ("central_office", "Assistant Superintendent"),
                "16": ("central_office", "Business Manager"), "68": ("principal", None), "89": ("principal", None),
                "4": ("assistant_principal", None), "31": ("supervisor", None), "6": ("supervisor", None),
                "81": ("supervisor", None)}


def me(ids):
    """Maine DOE NEO Contact Search, 'Non Teaching Position' for every SAU, exported (an HTML table sent as .xls).
    No ids in the file: schools are matched by name and town, districts by SAU name."""
    from bs4 import BeautifulSoup
    import urllib.parse
    with httpx.Client(headers={"User-Agent": UA}, follow_redirects=True, timeout=300) as c:
        soup = BeautifulSoup(c.get(ME_STAFF).text, "html.parser")
        data = [(i["name"], i.get("value", "")) for i in soup.select("form input[type=hidden][name]")]
        data += [("SelectedSAU", "")] + [("PostedPositions", k) for k in ME_POSITIONS]
        data += [("action:NonTeachingPositionTypeExport", "Export to Excel")]
        r = c.post(ME_STAFF, content=urllib.parse.urlencode(data),
                   headers={"Content-Type": "application/x-www-form-urlencoded"})
        r.raise_for_status()
    rows = [[td.get_text(" ", strip=True) for td in tr.find_all(["td", "th"])]
            for tr in BeautifulSoup(r.text, "html.parser").find_all("tr")]
    head, rows = rows[0], [dict(zip(rows[0], x)) for x in rows[1:]]
    print(f"  ME: {len(rows)} staff rows")
    titles = {"Asst Superintendent of Schools": "7",
              "Business Administrator/Manager": "16", "Principal": "68", "Teaching Principal": "89",
              "Assistant Principal": "4", "Special Education Director": "31", "Special Education Asst Director": "6",
              "Supervisor of Instruction": "81"}
    for r in rows:
        pos = titles.get(r.get("Position") or "")
        if not pos:
            continue
        role, title = ME_POSITIONS[pos]
        title = title or r["Position"].replace("Special Education Asst Director", "Assistant Director of Special Education")
        name = person(r.get("First Name"), r.get("Last Name"))
        if role in ("principal", "assistant_principal"):
            org = ids.named("ME", "S", r.get("School"), r.get("Town"))
        else:
            org = ids.named("ME", "L", r.get("SAU Name"), r.get("Town"))
        yield org, name, title, role
    # Superintendents: the SAU primary contact (one per SAU, listed once for each member town), not the staff
    # position, which also tags office staff of some SAUs as superintendent.
    with httpx.Client(headers={"User-Agent": UA}, follow_redirects=True, timeout=300) as c:
        soup = BeautifulSoup(c.get(ME_SUPTS).text, "html.parser")
        data = [(i["name"], i.get("value", "")) for i in soup.select("form input[type=hidden][name]")]
        data += [("ContactTypeId", "320"), ("action:ContactTypeExport", "Export to Excel")]
        r = c.post(ME_SUPTS, content=urllib.parse.urlencode(data),
                   headers={"Content-Type": "application/x-www-form-urlencoded"})
        r.raise_for_status()
    rows = [[td.get_text(" ", strip=True) for td in tr.find_all(["td", "th"])]
            for tr in BeautifulSoup(r.text, "html.parser").find_all("tr")]
    print(f"  ME: {len(rows) - 1} superintendent contacts")
    for x in (dict(zip(rows[0], x)) for x in rows[1:]):
        yield ids.named("ME", "L", x.get("SAU Name"), x.get("Town")), person(x.get("First Name"), x.get("Last Name")), \
            "Superintendent", "superintendent", ME_SUPTS
me.url = ME_STAFF

MA_PEOPLE = "https://profiles.doe.mass.edu/search/search.aspx?leftNavId=11239"
# DESE Profiles People Search function code -> (role, title)
MA_FUNCTIONS = {"01": ("superintendent", "Superintendent"), "02": ("central_office", "Assistant Superintendent"),
                "11": ("central_office", "School Business Official"), "82": ("central_office", "Human Resources Director"),
                "22": ("principal", "Principal"), "03": ("supervisor", "Curriculum Director"),
                "05": ("supervisor", "Special Education Director"), "07": ("supervisor", "Career and Technical Education Director"),
                "09": ("supervisor", "Guidance Director")}


def ma(ids):
    """Massachusetts DESE School and District Profiles, People Search by function (all results on one page).
    Each result names the organization with its 8-digit DESE code: ....0000 is a district, anything else a school."""
    import html as htmllib
    for fn, (role, title) in MA_FUNCTIONS.items():
        r, _ = aspnet_post(MA_PEOPLE, {"ctl00$ContentPlaceHolder1$functions": fn},
                           {"ctl00$ContentPlaceHolder1$peopleOrgBtn": "Get Results"})
        blocks = re.split(r"<a href='/home\.aspx\?orgTypeCode=", r.text)[1:]
        print(f"  MA {title}: {len(blocks)} organizations")
        for b in blocks:
            m = re.match(r"(\d+)&orgCode=(\d{8})", b)
            if not m:
                continue
            code = m.group(2)
            org = ids.state("MA", "L", code[:4]) if code.endswith("0000") else ids.state("MA", "S", code)
            for label, name in re.findall(r"<span class='bold'>([^<:]+):</span>&#160;([^<]+)", b):
                if label.strip().lower() != title.lower():
                    continue
                yield org, person(htmllib.unescape(name)), title, role
ma.url = MA_PEOPLE

UT_SCHOOLS = "https://cactus.schools.utah.gov/api/legacy/schools"


def ut(ids):
    """Utah USBE Schools Directory feed (the JSON behind schools.utah.gov/schoolsdirectory.php): one principal per
    open public school, with NCES ids. Charter leaders titled Director/Administrator count as the school's head."""
    data = get(UT_SCHOOLS, params={"overrideCache": "true"}).json()
    rows = [s for s in data.get("schools", []) if not s.get("isPrivate") and s.get("isOpenThisSchoolYear")]
    print(f"  UT: {len(rows)} open public schools")
    for s in rows:
        title = " ".join((s.get("principalTitle") or "").split())
        if not re.fullmatch(r"(?i)(assistant |vice )?principal|director|administrator|executive director|head of school", title):
            continue
        role = "assistant_principal" if re.match(r"(?i)assistant|vice", title) else "principal"
        org = None
        if s.get("ncesAgencyId") and s.get("ncesSchoolId"):
            org = ids.org(f"{s['ncesAgencyId']}{str(s['ncesSchoolId']).zfill(5)}")
        org = org or ids.named("UT", "S", s.get("schoolName"), s.get("physicalCity") or s.get("city"))
        yield org, person(s.get("principalName")), title, role
ut.url = UT_SCHOOLS

OR_PAGE = "https://www.oregon.gov/ode/about-us/Pages/School-Directory.aspx"
OR_ADDR = re.compile(r"(^\d)|(^P\.? ?O\.? Box)|(, ?OR \d{5})|(^HC )|(^Rt )", re.I)
OR_PHONE = re.compile(r"^(Fax|\d{3}-\d{3}-\d{4}|x\d+|\(\d{3}\)|https?:|www\.|\S+@\S+)")
OR_LABELS = {"principal", "director", "head teacher", "technology", "activities", "career", "special", "business",
             "human", "administrative", "cte regional", "coordinator", "assistant", "media/library", "curriculum"}


def or_lines(pdf_bytes):
    """ODE Combined Directory PDF -> the 'Public Schools' pages as one stream of lines, left column then right
    column of each page; each line is [(x from the column's left edge, word), ...]."""
    import pdfplumber
    from collections import defaultdict
    out = []
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        for p in pdf.pages:
            ws = p.extract_words(x_tolerance=1.5)
            if " ".join(w["text"] for w in ws if w["top"] < 45) != "Public Schools":
                continue
            for left, lo, hi in ((30, 0, 300), (311, 300, 700)):
                lines = defaultdict(list)
                for w in ws:
                    if 45 <= w["top"] <= 750 and lo <= w["x0"] < hi and not (150 < w["x0"] < 170 and w["top"] < 250):
                        lines[round(w["top"] / 2.5)].append((w["x0"] - left, w["text"]))
                out += [sorted(v) for _, v in sorted(lines.items())]
    return out


def or_(ids):
    """Oregon ODE Combined Directory (monthly PDF, two columns). District blocks: 'Superintendent  Name' rows.
    School blocks ('Institution ID: n  Grades: ..'): the role column names the Principal / Director / Head Teacher.
    Institution ids are the state ids in NCES, so every match is by id. Other district contacts (Facilities,
    Technology, Special Education...) are function labels, not titles, so they aren't used."""
    html = get(OR_PAGE).text
    href = re.search(r'href="([^"]*CombinedDirectory[^"]*\.pdf)"', html).group(1)
    url = httpx.URL(OR_PAGE).join(href)
    lines = or_lines(get(str(url)).content)
    seg = lambda ln, a, b: " ".join(t for x, t in ln if a <= x < b).strip()
    starts = [i for i, ln in enumerate(lines) if seg(ln, -5, 999).startswith("Institution ID:")]
    print(f"  OR: {url.path.rsplit('/', 1)[-1]}, {len(starts)} districts and schools")
    for n, i in enumerate(starts):
        m = re.search(r"Institution ID: (\d+)", seg(lines[i], -5, 999))
        body = lines[i + 1:starts[n + 1] if n + 1 < len(starts) else len(lines)]
        if "Grades:" not in seg(lines[i], -5, 999):
            org = ids.state("OR", "L", m.group(1))
            for ln in body:
                role, name = seg(ln, -5, 105), seg(ln, 105, 215)
                name = re.sub(r"\s+(Project|Interim|Acting)\b.*$", "", name)   # "Laura Thomas Project Di[rector]"
                if role in ("Superintendent", "Assistant Superintendent") and name:
                    yield org, person(name), role, "superintendent" if role == "Superintendent" else "central_office"
            continue
        org = ids.state("OR", "S", m.group(1))
        col = [seg(ln, 95, 200) for ln in body]
        col = [t for t in col if t and not OR_PHONE.match(t)]
        has_principal = "Principal" in col
        for k, t in enumerate(col):
            if t not in ("Principal", "Director", "Head Teacher"):
                continue
            name = []
            for u in col[k + 1:k + 3]:
                if u.lower() in OR_LABELS or u.split()[0].lower() in OR_LABELS or len(name) and len(" ".join(name).split()) >= 2:
                    break
                name.append(u)
            if name:   # a charter's Director next to its Principal runs the charter, not the building
                yield org, person(" ".join(name)), t, "supervisor" if t == "Director" and has_principal else "principal"
or_.url = OR_PAGE


MO_REPORTS = {"district": "https://apps.dese.mo.gov/MCDS/Reports/SSRS_Print.aspx?ReportId=ee8cf509-bf32-455e-b49e-c366a23b37db",
              "building": "https://apps.dese.mo.gov/MCDS/Reports/SSRS_Print.aspx?ReportId=9cebc711-eb02-48bd-ae0e-47f11d8ef9f4"}


def mo_download(url, tries=3):
    """Missouri DESE's directory reports run in a Reporting Services viewer: filter by State Supervisor Area, tick
    every area, view, then export to Excel. The default filter (County) never loads, so another is chosen first.
    The viewer is slow and sometimes isn't ready when asked, so each step waits for it and the whole thing is retried."""
    from playwright.sync_api import sync_playwright
    viewer = "$find(Object.keys(Sys.Application._components).find(k => /rv/i.test(k)))"
    ready = f"() => {{ try {{ const v = {viewer}; return !!(v && !v.get_isLoading() && v.get_reportAreaContentType() !== 0) }} catch (e) {{ return false }} }}"
    with sync_playwright() as pw:
        br = pw.chromium.launch()
        try:
            for attempt in range(1, tries + 1):
                # ASP.NET serves its script-free "downlevel" viewer to browsers it doesn't recognise, and that viewer never
                # loads the report: say we're Chrome as well as who we are (the same identity auto.py uses)
                page = br.new_context(user_agent="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36 " + UA,
                                      accept_downloads=True).new_page()
                try:
                    page.goto(url, timeout=120000, wait_until="domcontentloaded")
                    page.wait_for_timeout(5000)
                    sel = "select[name$='ddValue']"
                    opts = page.eval_on_selector(sel, "e => [...e.options].map(o => o.text.replace(/\\u00a0/g, ' '))")
                    want = opts.index("State Supervisor Area")
                    for i in (next(i for i in range(len(opts)) if i != want), want):
                        page.select_option(sel, index=i)
                        page.wait_for_timeout(8000)
                    page.click("input[name$='ddDropDownButton']")
                    page.wait_for_timeout(2000)
                    page.query_selector_all("div[id$='divDropDown'] input[type=checkbox]")[0].check()   # (Select All)
                    page.wait_for_timeout(1000)
                    page.mouse.click(5, 5)
                    page.wait_for_timeout(1500)
                    page.click("input[value='View Report']")
                    for _ in range(80):
                        page.wait_for_timeout(3000)
                        if page.evaluate(ready) and "CTYDIST" in page.inner_text("body"):
                            break
                    else:
                        txt = " ".join(page.inner_text("body").split())
                        raise RuntimeError(f"the report never finished loading (viewer ready: {page.evaluate(ready)}; "
                                           f"chosen: {page.eval_on_selector('input[name$=txtValue]', 'e => e.value')[:80]!r}; page: {txt[:300]!r})")
                    page.wait_for_timeout(3000)
                    with page.expect_download(timeout=240000) as dl:
                        page.evaluate(f"() => {viewer}.exportReport('EXCELOPENXML')")
                    data = Path(dl.value.path()).read_bytes()
                    if data[:2] != b"PK":
                        raise RuntimeError("the export wasn't an Excel file")
                    print(f"  MO: {url.rsplit('=', 1)[-1][:8]} exported {len(data):,} bytes on try {attempt}")
                    return data
                except Exception as e:
                    print(f"  MO: try {attempt} failed: {type(e).__name__}: {str(e)[:160]}")
                    page.context.close()
            raise RuntimeError(f"Missouri report didn't export after {tries} tries")
        finally:
            br.close()


MO_TITLES = {"prin": "Principal", "principal": "Principal", "asst. prin": "Assistant Principal", "asst prin": "Assistant Principal",
             "interim prin": "Interim Principal", "co-prin": "Co-Principal", "head prin": "Head Principal"}


_NAME_COUNTS = None


def last_first_fix(name, state):
    """Missouri's building list types some principals last name first ("Copeland Kimberly"). Flip a two-word name
    when, among every other state's administrators, its second word is used almost only as a first name and its
    first word is used at least as often as a last name as a first name. Checked Dec 2026: it caught all 26 swaps
    the crawler had confirmed on district sites and flipped none the sites showed in the given order."""
    global _NAME_COUNTS
    t = name.split()
    if len(t) != 2:
        return name
    if _NAME_COUNTS is None:
        F, L = Counter(), Counter()
        con = sqlite3.connect(ROOT / "rma.sqlite")
        for (n,) in con.execute("select a.name from admins a join orgs o on o.id=a.org_id where o.state<>?", (state,)):
            w = re.sub(r"[^A-Za-z' -]", "", n).lower().split()
            if len(w) >= 2:
                F[w[0]] += 1; L[w[-1]] += 1
        con.close()
        _NAME_COUNTS = F, L
    F, L = _NAME_COUNTS
    a, b = (x.lower().strip(".,") for x in t)
    if F[b] >= 5 and F[b] > 4 * L[b] and L[a] >= F[a]:
        return f"{t[1]} {t[0]}"
    return name


def mo(ids):
    """Missouri DESE District List (superintendent: SD* columns) and Building List (principal: PRIN* columns).
    Buildings are matched by building number + county-district code, the same pair NCES keeps as Missouri's id."""
    d_url, b_url = MO_REPORTS["district"], MO_REPORTS["building"]
    rows = table(mo_download(d_url), find="CTYDIST")
    print(f"  MO districts: {len(rows)} rows, columns {list(rows[0]) if rows else []}")
    fn = next((c for c in (rows[0] if rows else {}) if re.fullmatch(r"SDFNAME", c)), None)
    ln = next((c for c in (rows[0] if rows else {}) if re.fullmatch(r"SDLNAME", c)), None)
    for r in rows if fn and ln else []:
        yield ids.state("MO", "L", r.get("CTYDIST")), person(r.get(fn), r.get(ln)), "Superintendent", "superintendent", d_url
    rows = table(mo_download(b_url), find="SCHNUM")
    print(f"  MO buildings: {len(rows)} rows, titles {Counter(r.get('PRINTITL', '') for r in rows).most_common(15)}")
    for r in rows:
        t = " ".join((r.get("PRINTITL") or "").split())
        key = t.lower().rstrip(".")
        if key in MO_TITLES:
            title = MO_TITLES[key]
        elif classify(t) in ("principal", "assistant_principal") or re.search(r"(?i)\bprin(cipal)?\b\.?", t):
            title = re.sub(r"(?i)\basst\.?\s*", "Assistant ", re.sub(r"(?i)\bprin\b\.?", "Principal", t))   # "Supt./Prin." etc.
            title = re.sub(r"(?i)\bsupt\b\.?", "Superintendent", title)
        elif re.search(r"(?i)^(dir\.?|director|head of school|school leader|administrator|building administrator|campus director)\b", t):
            title = re.sub(r"(?i)^dir\.?\s", "Director of ", t).replace("Director of of", "Director of")   # the building's own head
        else:
            continue
        role = "assistant_principal" if re.search(r"(?i)assistant|asst", title) else "principal"
        dist, num = re.sub(r"\D", "", r.get("CTYDIST") or ""), re.sub(r"\D", "", r.get("SCHNUM") or "")
        org = ids.state("MO", "S", f"{num}{dist.zfill(6)}") if dist and num else None
        if not org and dist:
            lea = ids.state("MO", "L", dist)
            org = ids.named("MO", "S", r.get("SCHNAME"), r.get("SCHCITY"), lea[1:] if lea else None)
        yield org, last_first_fix(person(r.get("PRINFN"), r.get("PRINLN")), "MO"), title, role, b_url
mo.url = MO_REPORTS["building"]

ADAPTERS = {"CA": ca, "IL": il, "IN": in_, "VA": va, "TX": tx, "PA": pa, "RI": ri, "SC": sc, "GA": ga, "WI": wi, "WI-staff": wi_staff, "MO": mo, "MT": mt, "ME": me, "MA": ma, "UT": ut, "OR": or_}


# ---------- load ----------
RETIRED_SOURCES = [   # addresses no adapter reads any more: their rows are removed on every run
    "https://pub.education.mn.gov/MdeOrgView/contact/contactTypeList",   # MN superintendents page; now the contacts extract
]


def load(states, db=ROOT / "rma.sqlite"):
    con = sqlite3.connect(db, timeout=120)
    for u in RETIRED_SOURCES:
        con.execute("delete from admins where source='state' and source_url=?", (u,))
    ids = Ids()
    report = {}
    for key in states:
        fn, st = ADAPTERS[key], key[:2]
        t0, seen, c = time.time(), set(), Counter()
        try:
            rows = [r if len(r) == 5 else (*r, None) for r in fn(ids)]
        except Exception as e:
            print(f"{key}: FAILED to read the state file: {type(e).__name__}: {e}")
            traceback.print_exc(limit=2)
            report[key] = "failed"
            continue
        for u in {r[4] or fn.url for r in rows}:
            con.execute("delete from admins where source='state' and source_url=? and org_id in (select id from orgs where state=?)", (u, st))
        for org, name, title, role, url in rows:
            url = url or fn.url
            c["rows"] += 1
            if not role:
                c["no admin role"] += 1; continue
            if not name or not looks_like_name(name) and len(name.split()) < 2:
                c["no name"] += 1; continue
            if not org:
                c["no NCES match"] += 1; continue
            if (org, name, role) in seen:
                continue
            seen.add((org, name, role))
            con.execute("""insert or replace into admins(org_id,name,title,role,email_domain,source_url,found_at,source)
                           values(?,?,?,?,?,?,?,?)""", (org, name, title, role, "", url, time.time(), "state"))
            c[role] += 1
        con.commit()
        report[key] = dict(c)
        matched = sum(v for k, v in c.items() if k in ("superintendent", "principal", "assistant_principal", "supervisor", "central_office"))
        tried = matched + c["no NCES match"]
        print(f"{key}: {dict(c)} match rate {matched / tried:.0%} in {time.time() - t0:.0f}s" if tried else f"{key}: {dict(c)}")
    return report


def register_auto():
    """Add the configuration-only states from auto.py (imported late: auto.py imports this module)."""
    import auto, manual
    for st, fn in manual.MANUAL_STATES.items():
        ADAPTERS.setdefault(st, fn)
    for st, cfg in auto.STATES.items():
        ADAPTERS.setdefault(st if st not in ADAPTERS else st + "-more", auto.make(st, cfg))


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    register_auto()
    arg = sys.argv[1].upper() if len(sys.argv) > 1 else "ALL"
    want = list(ADAPTERS) if arg == "ALL" else [k for k in ADAPTERS if k[:2] in arg.split(",") or k.upper() in arg.split(",")]
    load(want)
