"""Quality audit of rma.sqlite. Finds listings that are probably wrong and says why.

    python audit.py            # print counts by problem and state, write out/audit.csv
    python audit.py --ids      # also print the ids rma.py export will hide (used by export)

Problems:
  not_a_person     the "name" is a school/district/place, not a person
  principal_at_district  a principal (or AP) attached to a district instead of a school
  ambiguous_head   2+ people with the same plain head title (Superintendent / Principal / Director)
                   from one state file for one organization, and nothing to tell which is real
  duplicate_spelling  same organization, same last name, first names one letter apart (Eric / Erich)
  same_person      checked by hand: an old name of someone listed under their current name (sources/same_person.csv),
                   e.g. a maiden name. Name changes the rules can spot on their own are merged in rma.py export.
  unconfirmed      from a state list that spot checks found out of date (CONFIRM_ONLY): shown only once the
                   school's or district's own website, read by the crawler, names the same person
  gone             a re-check of the website found the page no longer lists them (rma.py crawl --refresh)
  stale            not confirmed by any source for over STALE_DAYS (state files reload monthly, websites are
                   re-checked about every 75 days, so this means every source has gone quiet)
  supt_one_source  a superintendent confirmed by only one source and not in the last SUPT_DAYS: a district head
                   is the listing people notice most, so it needs a second source (state file + the district's site)
                   or a recent check
For ambiguous_head, a person is kept (not flagged) when the organization's own website, read by the
crawler, also lists that person with a head title. The others in that group are flagged.
"""
import collections, csv, os, re, sqlite3, sys, time

DB = os.environ.get("RMA_DB") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "rma.sqlite")
STALE_DAYS, SUPT_DAYS = 365, 270
# a yearly file published long after its as-of date: it counts as current until the next school year starts
STALE_UNTIL = {"opra": time.mktime((2027, 7, 1, 0, 0, 0, 0, 0, -1))}   # NJ staff records 2025-26 (nj_opra.py)
PLACE = re.compile(r"\b(school|schools|elementary|elem|middle|high|secondary|academy|district|center|centre|campus|"
                   r"county|charter|learning|institute|program|preparatory|prep|primary|intermediate|junior|"
                   r"montessori|virtual|online|public|usd|isd|cusd|no\.)\b", re.I)
HEADS = {"superintendent": re.compile(r"^(superintendent|supt\.?|superintendent of schools|director|executive director|"
                                       r"chief administrator|administrator|head of school)$", re.I),
         "principal": re.compile(r"^(principal|head of school|director|building principal)$", re.I)}
CONFIRM_ONLY = ("https://app3.doe.k12.ga.us/",)      # Georgia: 3 of 8 spot-checked principals had moved on (Dec 2026)
# people checked by hand and found not to be administrators (or not in the role listed): sources/not_admins.csv
_NA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sources", "not_admins.csv")
NOT_ADMIN = {(r["district_id"], r["name"].lower()) for r in csv.DictReader(open(_NA))} if os.path.exists(_NA) else set()
# the same person under two names, checked by hand: the "old_name" listing is hidden (sources/same_person.csv)
_SP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sources", "same_person.csv")
OLD_NAME = {(r["district_id"], r["old_name"].strip().lower()) for r in csv.DictReader(open(_SP))} if os.path.exists(_SP) else set()
# Crawled "names" that are page text, not people ("Who We Are", "Enroll Now", "Eighth Grade", "Bannockburn ES"),
# found by the Dec 2026 accuracy review. Only for crawled/AI rows: state files have real surnames like Page or Read.
JUNK_NAME = re.compile(
    r"^(by|from|chair-?|founding|meet|welcome|dear|hello|contact|send|learn|watch|discover|choose|enroll|apply|join|get|"
    r"who|how|why|what|what's|when|where|log|sign|click|read|view|see|visit|call|email|our|my|your|the|a|an|recent|"
    r"weekly|daily|monthly|annual|state|tax|topic|shop|south|north|east|west|member|component|pilgrim)\b"
    r"|\b(log in|honor roll|who we are|how to|choose us|in touch|my desk|of the month|letter grade|reports to|grade level)\b"
    r"|\b(accountability|reports|newsletter|bulletin|updates?|headlines|announcements?|pathways?|success|favorite|things|"
    r"hudl|references|extension|conservation|districts|enroll|enrolling|now|tuesday|monday|wednesday|thursday|friday|"
    r"eighth|seventh|sixth|fifth|fourth|kindergarten|basketball|football|volleyball|soccer|baseball|softball|lacrosse|"
    r"coach|disabilities|today|contract|calendar|menu|portal|testimonials|chromebook|collector|collection|preschool|"
    r"bio|hslt|flacs|happening|spotlight|slides|visitation|virtually|facts|website|structure|process|admissions?|organizational|organization|chart)\b"
    r"|\b(es|ms|hs|jhs|ies|dc|ex)$", re.I)
# Claude's second look at odd crawled names (name_review.py): hide what it says isn't a person, or isn't in that job
_NR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sources", "name_review.csv")
NAME_REVIEW = {(r["name"], r["title"]): r["verdict"] for r in csv.DictReader(open(_NR))} if os.path.exists(_NR) else {}
# Page text whose *title* holds the real person: "Principal: Jessica Drzewucki", "Laura Pawson, Principal",
# "From Principal Anna Kasper". rescue(name, title) -> (person, role title) for listings the name check hid.
_ROLE = r"(?:Assistant |Associate |Vice |Interim |Acting |Co-)?(?:Principal|Superintendent|Head of School)"
_HON = r"(?:(?:Mr|Mrs|Ms|Miss|Dr)\.?\s+)?"
_NM = r"(?P<name>[A-Z][a-zA-Z'’\-]+(?:\s+[A-Z]\.)?(?:\s+[A-Z][a-zA-Z'’\-]+){1,2})"
_RESCUE = [re.compile(r"^(?:From |Meet |Introducing |Welcome |Message from |By )?(?:(?:Our|the|Your) )?(?:New )?(?P<role>" + _ROLE
                      + r")\s*[-–—:,]?\s*" + _HON + _NM + r"\s*$"),
           re.compile(r"^(?:By )?" + _HON + _NM + r"\s*[,\-–—]\s*(?P<role>" + _ROLE + r")\s*$")]
_NOT_NAME = re.compile(r"\b(credential|training|advisory|committee|teams?|group|support|council|search|update|office|"
                       r"message|corner|page|letter|newsletter|search|cabinet|evaluation|contract)\b", re.I)


def rescue(name, title):
    if NAME_REVIEW.get((name, title or "")) != "not_person":
        return None
    t = " ".join((title or "").split())
    for p in _RESCUE:
        m = p.match(t)
        if m and not _NOT_NAME.search(m["name"]) and not JUNK_NAME.search(m["name"]):
            return m["name"], m["role"]
    return None


HEAD_WORD = re.compile(r"superintendent|principal|head of school|executive director|chief executive|ceo\b", re.I)


def last(n):
    p = n.split()
    return p[-1].lower() if p else ""


def one_apart(a, b):
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) == 1
    s, l = sorted((a, b), key=len)
    return any(l[:i] + l[i + 1:] == s for i in range(len(l)))


def audit(con):
    con.row_factory = sqlite3.Row
    orgs = {r["id"]: r for r in con.execute("select id, kind, name, state, district_id from orgs")}
    one_school = {r[0] for r in con.execute("select district_id from orgs where kind='school' group by district_id having count(*)=1")}
    cols = {r[1] for r in con.execute("pragma table_info(admins)")}
    extra = ", seen_at, gone_at" if "gone_at" in cols else ", null as seen_at, null as gone_at"
    rows = con.execute("select id, org_id, name, title, role, source, source_url, found_at" + extra + " from admins").fetchall()
    now = time.time()
    checked = lambda r: max(r["found_at"] or 0, r["seen_at"] or 0)
    by_org = collections.defaultdict(list)
    for r in rows:
        by_org[r["org_id"]].append(r)
    flags = {}                                     # admin id -> reason
    dist_people = collections.defaultdict(lambda: collections.defaultdict(list))   # district -> (last, initial) -> rows
    for r in rows:
        o = orgs.get(r["org_id"])
        if o:
            dist_people[o["district_id"]][(last(r["name"] or ""), (r["name"] or " ")[0].lower())].append(r)

    for r in rows:
        o = orgs.get(r["org_id"])
        if not o:
            continue
        nm = r["name"] or ""
        if r["gone_at"]:
            flags[r["id"]] = "gone"
        elif now - checked(r) > STALE_DAYS * 86400 and now > STALE_UNTIL.get(r["source"], 0):
            flags[r["id"]] = "stale"
        elif PLACE.search(nm) or len(nm.split()) < 2 or re.search(r"\d", nm):
            flags[r["id"]] = "not_a_person"
        elif r["source"] in ("scrape", "agent", None) and JUNK_NAME.search(nm):
            flags[r["id"]] = "not_a_person"
        elif r["source"] in ("scrape", "agent", None) and NAME_REVIEW.get((nm, r["title"] or "")) in ("not_person", "not_role") \
                and not rescue(nm, r["title"]):
            flags[r["id"]] = "not_a_person" if NAME_REVIEW[(nm, r["title"] or "")] == "not_person" else "not_admin"
        elif (o["district_id"], nm.lower()) in NOT_ADMIN:
            flags[r["id"]] = "not_admin"
        elif (o["district_id"], nm.strip().lower()) in OLD_NAME:
            flags[r["id"]] = "same_person"
        elif o["kind"] == "district" and r["role"] in ("principal", "assistant_principal") and r["source"] == "state" \
                and o["district_id"] not in one_school:      # one-school districts: export places them on the school
            flags[r["id"]] = "principal_at_district"

    for oid, lst in by_org.items():
        o = orgs.get(oid)
        if not o:
            continue
        crawled_heads = {x["name"].lower() for x in lst if x["source"] != "state" and HEAD_WORD.search(x["title"] or "")}
        groups = collections.defaultdict(list)
        for x in lst:
            if x["source"] == "state" and x["id"] not in flags and x["role"] in HEADS and HEADS[x["role"]].match((x["title"] or "").strip()):
                groups[(x["role"], x["source_url"])].append(x)
        for g in groups.values():
            names = {x["name"].lower() for x in g}
            if len(names) < 2:
                continue
            confirmed = names & crawled_heads
            for x in g:
                if x["name"].lower() not in confirmed:
                    flags[x["id"]] = "ambiguous_head"

        web = {(last(x["name"]), (x["name"] or " ")[0].lower()) for x in lst if x["source"] != "state"}
        for x in lst:
            if x["source"] == "state" and (x["source_url"] or "").startswith(CONFIRM_ONLY) and x["id"] not in flags \
                    and (last(x["name"]), (x["name"] or " ")[0].lower()) not in web:
                flags[x["id"]] = "unconfirmed"
        # a superintendent needs two sources that agree (same last name and first initial, any source, any
        # organization in the district) or a check within SUPT_DAYS
        for x in lst:
            if x["role"] == "superintendent" and x["id"] not in flags and now - checked(x) > SUPT_DAYS * 86400:
                k = (last(x["name"]), (x["name"] or " ")[0].lower())
                others = {y["source"] or "scrape" for y in dist_people[o["district_id"]].get(k, ()) if y["id"] != x["id"] and not y["gone_at"]}
                if not others - {x["source"] or "scrape"}:
                    flags[x["id"]] = "supt_one_source"
        live = [x for x in lst if x["id"] not in flags]
        for i, a in enumerate(live):
            for b in live[i + 1:]:
                if a["name"] != b["name"] and last(a["name"]) == last(b["name"]) and \
                        one_apart(a["name"].split()[0].lower(), b["name"].split()[0].lower()):
                    worse = b if a["source"] == "state" and b["source"] != "state" else (a if len(a["name"]) < len(b["name"]) else b)
                    flags.setdefault(worse["id"], "duplicate_spelling")
    return flags, orgs, {r["id"]: r for r in rows}


def main():
    con = sqlite3.connect(DB)
    flags, orgs, rows = audit(con)
    by = collections.Counter((reason, orgs[rows[i]["org_id"]]["state"]) for i, reason in flags.items())
    total = collections.Counter(flags.values())
    print(f"{len(rows)} listings, {len(flags)} flagged")
    for reason, n in total.most_common():
        top = sorted(((st, c) for (rs, st), c in by.items() if rs == reason), key=lambda t: -t[1])[:12]
        print(f"  {reason}: {n}   " + ", ".join(f"{st} {c}" for st, c in top))
    os.makedirs("out", exist_ok=True)
    with open("out/audit.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["reason", "state", "org", "org_name", "name", "title", "role", "source_url"])
        for i, reason in sorted(flags.items(), key=lambda t: (t[1], orgs[rows[t[0]]["org_id"]]["state"])):
            r = rows[i]; o = orgs[r["org_id"]]
            w.writerow([reason, o["state"], o["id"], o["name"], r["name"], r["title"], r["role"], r["source_url"]])
    print("wrote out/audit.csv")


if __name__ == "__main__":
    main()
