"""General-purpose adapter: reads a state directory file whose layout it hasn't seen, by recognising
name, title and id columns from their headers. Each state below is a few lines of configuration.
Every run prints the columns it found, so a state whose file changes shows up in the log.
"""
import io, re
from urllib.parse import urljoin

from adapters import Ids, person, get, table, aspnet_post, classify, UA  # noqa: F401

NOT_PERSON = re.compile(r"school|district|building|org|entity|lea\b|county|city|facility|site|campus|corporation|division|"
                        r"agency|street|address|mail|phone|fax|web|e-?mail|zip|state|region|type|grade|level|status", re.I)
ROLE_WORDS = [("superintendent", "Superintendent"), ("supt", "Superintendent"), ("principal", "Principal"),
              ("prin", "Principal"), ("chief", "Chief administrator"), ("director", "Director"),
              ("administrator", "Administrator"), ("admin", "Administrator"), ("head", "Head of school"), ("", "")]


def col(cols, must, avoid=None):
    for c in cols:
        lc = c.lower()
        if all(re.search(m, lc) for m in must) and not (avoid and re.search(avoid, lc)):
            return c
    return None


def groups(cols, kind=None):
    """[(first, last, full, default title)] — one per person a row holds."""
    out, used = [], set()
    firsts = [c for c in cols if re.search(r"first|fname|^f ?name", c, re.I)]

    def last_for(f):
        pre = re.split(r"first|fname|f ?name", f, flags=re.I)[0].lower()
        cands = [c for c in cols if re.search(r"last|\blname|^l ?name|surname", c, re.I) and c not in used]
        plain = next((c for c in cands if re.match(r"(?i)(last|lname|l ?name|surname)", c)), None)
        if not pre:
            return plain
        same = next((c for c in cands if c.lower().startswith(pre)), None)
        other_firsts = [x for x in firsts if x != f]
        return same or (plain if not other_firsts else None)     # "Staff First Name" + "Last Name"

    order = sorted(firsts, key=lambda f: (0 if kind == "school" and re.search(r"school|sch|bldg|building|site|principal|entity", f, re.I) else
                                         0 if kind == "district" and re.search(r"lea|district|super|supt", f, re.I) else 1))
    for f in order:
        l = last_for(f)
        if l:
            pre = re.split(r"first|fname|f ?name", f, flags=re.I)[0]
            pre_title = " ".join(re.sub(r"([a-z])([A-Z])", r"\1 \2", pre).replace("_", " ").split()).title()
            if re.search(r"counsel|nurs|business|board|secretary|clerk|test|food|transport|coordinator|contact|homeless|title|liaison|account|manager|data|technolog|personnel|assessment", pre, re.I):
                continue
            if classify(pre_title) or re.search(r"director|officer|supervisor|dean|head\b", pre_title, re.I):
                word = pre_title             # the column says the job: "Special Education Director First Name"
            else:
                word = next((t for w, t in ROLE_WORDS if w and re.search(rf"\b{w}|{w}", f, re.I)), "")
            if pre.strip(" _-") and not word and not re.match(r"(?i)\s*(staff|employee|person|contact person|admin|administrator|leader|lea|district|dist|school|sch|building|bldg|org|entity|site)\b", pre):
                continue                     # a named job we don't know (e.g. "McKinney-Vento Liaison"): never the default title
            out.append((f, l, None, word))
            used.update((f, l))
    if out:
        return out
    for word, title in ROLE_WORDS:
        if not word:
            full = col([c for c in cols if c not in used], [r"^(full )?name$|^contact name$|^administrator$|^person$|^contact$"])
        else:
            full = col([c for c in cols if c not in used], [rf"\b{word}|{word}", r"name|^" + word + r"$"],
                       avoid=r"first|last|middle|school name|district name|building name|org|entity|county|city|site|lea|facility|corporation|division|agency|sau|email|phone")
            full = full or col([c for c in cols if c not in used], [rf"^{word}s?$"])
        if full:
            if not word and out:
                break                        # "NAME" next to "ADMINISTRATOR" is the school's name
            out.append((None, None, full, title))
            used.add(full)
            if not word:
                break
    return out


GENERIC = {"Administrator", "Director", "Chief administrator", ""}
_ONE = None


def one_school_districts():
    """District ids with exactly one school (most charters): their leader can stand for the school."""
    global _ONE
    if _ONE is None:
        import sqlite3
        from pathlib import Path
        db = Path(__file__).resolve().parent.parent / "rma.sqlite"
        con = sqlite3.connect(db)
        _ONE = {r[0] for r in con.execute("select district_id from orgs where kind='school' group by district_id having count(*)=1")}
    return _ONE


def auto(ids, st, rows, default=None, kind=None, show=True):
    """Yield (org, name, title, role) from rows with unknown column names."""
    if not rows:
        print(f"  {st}: no rows"); return
    cols = list(rows[0])
    gs = groups(cols, kind)
    c_title = col(cols, [r"^(pos\.?|position) ?name$"]) or col(cols, [r"title|position|pos\.|role|job|assignment"], avoid=r"name|first|last|salutation|begin|expire|date|org|linked|phone|contact|email|title (i|1)\b|number")
    c_nces_s = col(cols, [r"nces"], avoid=r"dist|lea|agency|corp")
    c_nces_d = col(cols, [r"nces"], avoid=r"school|sch\b|building|site")
    c_sch = col(cols, [r"branch"]) or col(cols, [r"school|building|site|campus|bldg|attendance center|entity|location", r"number|code|\bid\b|\bno\b|num|#"], avoid=r"nces|aun|district|lea|isd|county|agreement|type|chartering|phone|first|last|name|zip")
    c_any = col(cols, [r"^(lea|lea code|org(anization)? ?(#|code|number|id)|irn|entity code|org id|agencyid|agency id)$"])
    c_dist = col(cols, [r"district|\blea\b|corporation|division|county.?district|\bsau\b|\bdist\b|agency|aun|irn", r"number|code|\bid\b|\bno\b|num|#|aun|irn"], avoid=r"nces|congress|legislat|senat|house|phone|first|last|zip")
    c_sname = col(cols, [r"org.?id.?title|entityofficialname|school.?name|building.?name|site.?name|location.?name|instname|school|building|site|campus|attendance center|facility"], avoid=r"number|code|\bid\b|#|type|level|grade|principal|first|last|nces|phone|mail|addr|web|zip")
    c_dname = col(cols, [r"district|\blea\b|corporation|division|agency"], avoid=r"number|code|\bid\b|type|first|last|nces|phone|mail|addr|web|zip|superintendent")
    c_city = col(cols, [r"city"], avoid=r"mail")
    if show:
        print(f"  {st} columns: {cols[:40]}")
        print(f"  {st} picked: people={gs} title={c_title} nces={c_nces_s}/{c_nces_d} ids={c_sch}/{c_dist} names={c_sname}/{c_dname} city={c_city}")
        for r in rows[:2]:
            print("   ", {k: v for k, v in list(r.items())[:24]})
    prefixes = {g: (re.split(r"first|fname|f ?name", g[0], flags=re.I)[0].lower() if g[0] else "") for g in gs}
    gtitle_col, gkind = {}, {}
    for g, pre in prefixes.items():
        own = col(cols, [rf"^{re.escape(pre)}.*(title|position)"], avoid=r"name|salut") if pre else None
        other = c_title and any(p and p != pre and c_title.lower().startswith(p) for p in prefixes.values())
        gtitle_col[g] = own or (None if other else c_title)
        gkind[g] = "district" if re.search(r"^(lea|district|corp|supt|super)", pre) else kind
    c_status = [c for c in cols if re.search(r"type|status|operational", c, re.I)]
    for r in rows:
        if any(re.search(r"retired|closed|inactive|\bclosing\b", r.get(c) or "", re.I) for c in c_status):
            continue                         # closed schools keep their last principal in some directories (TN)
        for g in gs:
            f, l, full, gtitle = g
            raw = r.get(full) if full else None
            extra_title = ""
            if raw and ", " in raw and classify(raw.split(", ", 1)[1]):
                raw, extra_title = raw.split(", ", 1)          # "Dr. Jane Roe, Interim Superintendent"
            name = person(r.get(f), r.get(l)) if f else person(raw)
            tc_ = gtitle_col[g]
            title = " ".join((r.get(tc_) or "").split()) if tc_ else ""
            if re.fullmatch(r"(mr|mrs|ms|dr|miss|mx)\.?", title, re.I):
                title = ""                                   # a salutation column called "Title"
            title = title or extra_title or (gtitle if gtitle not in GENERIC else "") or default or ""
            if title.isupper():
                title = title.title()
            role = classify(title) or ({"Superintendent": "superintendent", "Principal": "principal",
                                         "Head of school": "principal"}.get(gtitle or default or ""))
            if not role and re.search(r"\b(director|chief|coordinator of|administrator)\b", title, re.I) and \
                    not re.search(r"board|secretary|clerk|athletic|food|transport|maint|police|security|nurse|health|payroll|purchas|custod|bus\b", title, re.I):
                role = "central_office"
            school_level = gkind[g] != "district" and (role in ("principal", "assistant_principal") or gkind[g] == "school")
            dist_code = r.get(c_dist) if c_dist else ""
            org = None
            if c_any and r.get(c_any):            # an organisation code: for a school's leader only take it if it names a school
                org = ids.state(st, "S", r[c_any]) if school_level else (ids.state(st, "L", r[c_any]) or ids.state(st, "S", r[c_any]))
            if org:
                pass
            elif school_level:
                sc = r.get(c_sch) if c_sch else ""
                d_pad = "-".join([dist_code.split("-")[0]] + [x.zfill(3) for x in dist_code.split("-")[1:]]) if "-" in (dist_code or "") else ""
                org = (ids.org(r.get(c_nces_s)) if c_nces_s else None) or \
                      (ids.state(st, "S", f"{d_pad}{sc}") if sc and d_pad else None) or \
                      (ids.state(st, "S", f"{dist_code}{sc}") if sc and dist_code else None) or \
                      (ids.state(st, "S", f"{dist_code}-{sc}") if sc and dist_code else None) or \
                      (ids.state(st, "S", sc) if sc else None)
                if not org and c_sname:
                    lea = ids.state(st, "L", dist_code) if dist_code else (ids.state(st, "L", r[c_any]) if c_any and r.get(c_any) else None)
                    org = ids.named(st, "S", r.get(c_sname), r.get(c_city) if c_city else None, lea[1:] if lea else None)
            if not org and school_level and c_any and r.get(c_any):
                org = ids.state(st, "L", r[c_any])   # school not found: the district it belongs to
            if not org:
                d_pad = "-".join([dist_code.split("-")[0]] + [x.zfill(3) for x in dist_code.split("-")[1:]]) if "-" in (dist_code or "") else ""
                org = (ids.org(r.get(c_nces_d)) if c_nces_d else None) or (ids.state(st, "L", dist_code) if dist_code else None) or \
                      (ids.state(st, "L", d_pad) if d_pad else None) or \
                      (ids.named(st, "L", r.get(c_dname), r.get(c_city) if c_city else None) if c_dname else None)
                if org and school_level and kind == "school" and role not in ("principal", "assistant_principal"):
                    pass
            if org and org[0] == "L" and school_level and org[1:] not in one_school_districts():
                continue                     # school not found: don't list a principal under the whole district
            if not role and not default and org and not c_title:
                sname, dname = (r.get(c_sname) or "") if c_sname else "", (r.get(c_dname) or "") if c_dname else ""
                if org[0] == "L" and sname and Ids.norm(sname) != Ids.norm(dname):
                    continue                     # a school's leader whose school we couldn't place: don't call them superintendent
                role, title = ("superintendent", "Superintendent") if org[0] == "L" else ("principal", "Principal")
            yield org, name, title, role


HEAD_WORDS = re.compile(r"name|first|last|principal|superintendent|administrator|school|district|title|position|building|city", re.I)


def smart_table(data, **opts):
    """Like table(), but finds the sheet and header row itself when a file opens with title rows."""
    if opts:
        return table(data, **opts)
    import openpyxl, xlrd
    sheets = []
    if data[:2] == b"PK":
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True)
        for ws in wb.worksheets:
            sheets.append((ws.title, [[("" if c is None else str(c)) for c in r] for r in ws.iter_rows(values_only=True)]))
    elif data[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        wb = xlrd.open_workbook(file_contents=data)
        for sh in wb.sheets():
            sheets.append((sh.name, [[(str(int(v)) if isinstance(v, float) and v == int(v) else str(v)) for v in sh.row_values(i)] for i in range(sh.nrows)]))
    else:
        return table(data)
    best = (0, None, 0)
    for name, rows in sheets:
        for i, r in enumerate(rows[:40]):
            cells = [c for c in r if c.strip()]
            score = sum(1 for c in cells if HEAD_WORDS.search(c) and len(c) < 60) * 10 + min(len(rows) - i, 5000) / 1000
            if len(cells) >= 3 and score > best[0]:
                best = (score, name, i)
    _, name, i = best
    rows = dict(sheets)[name] if name else sheets[0][1]
    h = [" ".join(c.split()) for c in rows[i]]
    return [dict(zip(h, (c.strip() for c in r))) for r in rows[i + 1:] if any(x.strip() for x in r)]


def html_rows(html, min_cols=3):
    """The largest table on a page, as dicts."""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, "lxml") if _has_lxml() else BeautifulSoup(html, "html.parser")
    def own_rows(t):          # rows of this table only, not of tables nested inside it
        return t.select(":scope > tr, :scope > tbody > tr, :scope > thead > tr")
    best = max(soup.find_all("table"), key=lambda t: len(own_rows(t)), default=None)
    if not best:
        return []
    trs = own_rows(best)
    head = [" ".join(c.get_text(" ").split()) for c in trs[0].find_all(["th", "td"])]
    out = []
    for tr in trs[1:]:
        cells = [" ".join(c.get_text(" ").split()) for c in tr.find_all(["td", "th"])]
        if len(cells) >= min_cols and cells[:len(head)] != head:     # some pages repeat the header row (VA: before each letter)
            out.append(dict(zip(head, cells)))
    return out


def _has_lxml():
    try:
        import lxml  # noqa: F401
        return True
    except ImportError:
        return False


def find_link(page_url, rx):
    html = get(page_url).text
    for m in re.finditer(r'href="([^"]+)"[^>]*>(.*?)</a>', html, re.I | re.S):
        href, text = m.group(1), re.sub(r"<[^>]+>", " ", m.group(2))
        if re.search(rx, href + " " + " ".join(text.split()), re.I):
            return urljoin(page_url, href.replace("&amp;", "&"))
    return None


def aspnet_export(url, choose=None, button=r"export|download", check_all=False, extra=None):
    """Fill an ASP.NET form: optionally tick every checkbox, set selects by visible text, press the export button."""
    from bs4 import BeautifulSoup
    import httpx
    with httpx.Client(headers={"User-Agent": UA}, follow_redirects=True, timeout=300) as c:
        soup = BeautifulSoup(c.get(url).text, "html.parser")
        data = {i["name"]: i.get("value", "") for i in soup.select("input[type=hidden][name]")}
        for sel in soup.select("select[name]"):
            opts = sel.find_all("option")
            pick = None
            for label, want in (choose or {}).items():
                if re.search(label, sel.get("name", ""), re.I):
                    pick = next((o for o in opts if re.search(want, o.get_text(), re.I)), None)
            pick = pick or sel.find("option", selected=True) or (opts[0] if opts else None)
            if pick is not None:
                data[sel["name"]] = pick.get("value", pick.get_text())
        if check_all:
            for cb in soup.select("input[type=checkbox][name]"):
                data[cb["name"]] = cb.get("value") or "on"
        for rb in soup.select("input[type=radio][checked][name]"):
            data[rb["name"]] = rb.get("value", "")
        btn = next((b for b in soup.select("input[type=submit][name],input[type=image][name]")
                    if re.search(button, (b.get("value") or "") + " " + b.get("name", ""), re.I)), None)
        if btn is None:
            raise RuntimeError("no export button found")
        if btn.get("type") == "image":
            data[btn["name"] + ".x"] = "5"; data[btn["name"] + ".y"] = "5"
        else:
            data[btn["name"]] = btn.get("value", "")
        data.update(extra or {})
        r = c.post(url, data=data)
        r.raise_for_status()
        return r


# ---------- per-state configuration ----------
def make(st, sources):
    """sources: list of (fetch, kind, default title, table options). fetch() returns bytes or rows."""
    def adapter(ids):
        urls = []
        for fetch, kind, default, opts in sources:
            try:
                got, url = fetch()
            except Exception as e:
                print(f"  {st}: could not fetch a source: {type(e).__name__}: {str(e)[:200]}")
                continue
            urls.append(url)
            rows = got if isinstance(got, list) else smart_table(got, **opts)
            yield from ((o, n, t, r, url) for o, n, t, r in auto(ids, st, rows, default, kind))
        adapter.url = urls[0] if urls else ""
    adapter.multi = True
    return adapter


def file(url):
    return lambda: (get(url).content, url)


def linked(page, rx):
    def f():
        u = find_link(page, rx)
        if not u:
            raise RuntimeError(f"no link matching {rx} on {page}")
        return get(u).content, u
    return f


def html_page(url):
    return lambda: (html_rows(get(url).text), url)


def posted(url, **kw):
    return lambda: (aspnet_export(url, **kw).content, url)


def browser(url, js=None, headers=None, wait=None):
    """Open a page in Chromium (for sites that need JavaScript, or whose certificates only a browser accepts).
    Returns the page's HTML, or what `js` returns."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        br = pw.chromium.launch()
        page = br.new_page(user_agent="Mozilla/5.0 Chrome/130 " + UA)
        if headers:
            page.set_extra_http_headers(headers)
        page.goto(url, timeout=120000, wait_until="networkidle")
        if wait:
            page.wait_for_selector(wait, timeout=60000)
        out = page.evaluate(js) if js else page.content()
        br.close()
        return out


def browser_table(url, wait=None):
    return lambda: (html_rows(browser(url, wait=wait)), url)


DATATABLE_JS = """async (sel) => { if (window.jQuery && jQuery.fn.DataTable && jQuery.fn.DataTable.isDataTable(sel)) {
    const t = jQuery(sel).DataTable(); t.page.len(-1).draw(); await new Promise(r => setTimeout(r, 1500)); }
  if (!document.querySelector(sel)) sel = 'table';
  const h = [...document.querySelectorAll(sel + ' thead th')].map(th => th.innerText.trim());
  return [...document.querySelectorAll(sel + ' tbody tr')].map(tr => Object.fromEntries([...tr.children].map((td, i) => [h[i] || ('c' + i), td.innerText.trim()]))) }"""


def datatable(url, sel):
    def f():
        rows = browser(url, js=f"({DATATABLE_JS})('{sel}')")
        return rows, url
    return f


def sharepoint_list(site, path):
    """All items of a public SharePoint list, through its REST interface."""
    def f():
        import json
        url = f"{site}/_api/web/GetList('{path}')/items?$top=5000"
        body = browser(f"{site}/SitePages/Home.aspx",
                       js=f"async () => (await fetch(\"{url}\", {{headers: {{'Accept': 'application/json;odata=verbose'}}}})).text()")
        try:
            data = json.loads(body)
        except ValueError:
            raise RuntimeError("SharePoint answered: " + body[:300])
        items = data.get("d", {}).get("results", data.get("value", []))
        def clean(k):
            k = re.sub(r"_x([0-9a-fA-F]{4})_", lambda m: chr(int(m.group(1), 16)), k)
            return "Last Name" if k == "Title" else k      # SharePoint's built-in Title column holds the surname here
        rows = [{clean(k): ("" if v is None else str(v)) for k, v in it.items()
                 if not k.startswith(("odata", "__")) and not isinstance(v, (dict, list))
                 and k not in ("Id", "ID", "GUID", "ContentTypeId", "FileSystemObjectType", "ServerRedirectedEmbedUri", "ServerRedirectedEmbedUrl")}
                for it in items]
        return rows, f"{site}{path}/AllItems.aspx"
    return f


def mn_contacts(word):
    def f():
        page = "https://pub.education.mn.gov/MdeOrgView/contact/contactTypeList"
        u = find_link(page, word)
        if not u:
            raise RuntimeError("no MN contact list for " + word)
        html = get(u).text
        csv_link = re.search(r'href="([^"]+(?:format=csv|\.csv|export)[^"]*)"', html, re.I)
        if csv_link:
            return get(urljoin(u, csv_link.group(1).replace("&amp;", "&"))).content, u
        return html_rows(html), u
    return f


def vt_supervisory_unions(page, rx):
    """AOE lists each superintendent under the supervisory union's code (SU001); federal data has it as VT-SU001."""
    def f():
        import csv as _csv, gzip
        from pathlib import Path
        su = {}
        with gzip.open(Path(__file__).resolve().parent.parent / "sources/ccd_ids.csv.gz", "rt") as fh:
            for r in _csv.DictReader(fh):
                if r["ST"] == "VT" and r["kind"] == "district":
                    su[r["state_id"].split("-", 1)[1]] = r["nces_id"]
        rows, url = linked(page, rx)()
        rows = smart_table(rows)
        for r in rows:
            r["NCES District ID"] = su.get((r.get("ORG_ID") or "").strip().upper(), "")
        return rows, url
    return f


def de_explore(kind):
    """Explore DE Schools (the Delaware DOE's school finder): every district page names its superintendent and every
    school page its principal, at addresses built from the state ids that federal data also uses (DE-34 ->
    /districts/district_34/, DE-34-490 -> /discover-districts-and-schools/34_490/). Read one page per district or school."""
    base = "https://explore.education.delaware.gov"

    def text_of(html):
        html = re.sub(r"(?is)<(script|style|nav|footer)[^>]*>.*?</\1>", " ", html)
        html = re.sub(r"(?i)<br\s*/?>|</(p|div|li|h[1-6]|dt|dd|td|th|tr|span|strong|b)>", "\n", html)
        t = re.sub(r"<[^>]+>", " ", html)
        import html as h
        return [" ".join(h.unescape(l).split()) for l in t.splitlines() if l.strip()]

    def find(lines, word):
        for i, l in enumerate(lines):
            m = re.match(rf"^{word}s?\s*[:\-–]\s*(.+)$", l, re.I)
            if m and len(m.group(1).split()) <= 6:
                return m.group(1)
            if re.fullmatch(rf"{word}s?:?", l, re.I) and i + 1 < len(lines) and len(lines[i + 1].split()) <= 6:
                return lines[i + 1]
        return ""

    def f():
        import csv as _csv, gzip, time
        from pathlib import Path
        todo = []
        with gzip.open(Path(__file__).resolve().parent.parent / "sources/ccd_ids.csv.gz", "rt") as fh:
            for r in _csv.DictReader(fh):
                if r["ST"] == "DE" and r["kind"] == ("district" if kind == "district" else "school"):
                    parts = r["state_id"].split("-")[1:]
                    todo.append((r["nces_id"], parts))
        rows, fails = [], 0
        for nces, parts in todo:
            url = (f"{base}/districts/district_{parts[0]}/" if kind == "district"
                   else f"{base}/discover-districts-and-schools/{parts[0]}_{parts[1]}/")
            lines = None
            for wait in (0, 15, 60):          # the site rate-limits a burst of page reads: back off and retry
                time.sleep(wait)
                try:
                    lines = text_of(get(url).text)
                    break
                except Exception as e:
                    err = f"{type(e).__name__}: {str(e)[:120]}"
            if lines is None:
                fails += 1
                if fails == 1:
                    print("  first failure:", url, err)
                if fails >= 10 and not rows:
                    print("  giving up: the site is refusing page reads right now")
                    break
                continue
            who = find(lines, "Superintendent" if kind == "district" else "Principal")
            if who:
                rows.append({("NCES District ID" if kind == "district" else "NCES School ID"): nces,
                             ("Superintendent" if kind == "district" else "Principal"): who})
            time.sleep(1.5)
        print(f"  Explore DE Schools {kind}: {len(todo)} pages, {len(rows)} named, {fails} not found")
        return rows, base + ("/districts/" if kind == "district" else "/discover-districts-and-schools/")
    return f


def ms_directory(url):
    """MDE District Directory: each district is a heading line, then "Name, Superintendent" (or Interim Superintendent,
    Conservator) on the next line. Read from the page text."""
    def f():
        text = browser(url, js="() => document.body.innerText")
        lines = [" ".join(l.split()) for l in text.splitlines() if l.strip()]
        rows = []
        for i, l in enumerate(lines):
            m = re.match(r"^(.+?), ((?:Interim |Acting |Deputy )?(?:Superintendent|Conservator|Chief Executive Officer|Executive Director|Director))\b", l)
            if not m or i == 0:
                continue
            d = re.sub(r"\s*\(.*?\)\s*$", "", lines[i - 1])
            if re.search(r"district|schools?|academy|agricultural|charter|institute", d, re.I):
                rows.append({"District": d, "Superintendent": m.group(1), "Position": m.group(2)})
        print(f"  MS directory: {len(rows)} districts read")
        return rows, url
    return f


def ne_systems(url):
    """NDE's all-systems list names each system's ADMINISTRATOR: a superintendent for a school district,
    the administrator for an Educational Service Unit."""
    def f():
        rows = html_rows(browser(url))
        for r in rows:
            r["Position"] = "ESU Administrator" if re.search(r"EDUCATIONAL SERVICE UNIT|\bESU\b", r.get("NAME", ""), re.I) else "Superintendent"
        return rows, url
    return f


def va_divisions(url):
    """VDOE names a city division plainly ("Alexandria"); federal data says "Alexandria City Public Schools"."""
    def f():
        import csv as _csv, gzip
        from pathlib import Path
        known = set()
        with gzip.open(Path(__file__).resolve().parent.parent / "sources/ccd_districts.csv.gz", "rt") as fh:
            for r in _csv.DictReader(fh):
                if r["st"] == "VA":
                    known.add(Ids.norm(r["name"]))
        rows = html_rows(get(url).text)
        for r in rows:
            n = r.get("School Division", "")
            if Ids.norm(n) not in known and Ids.norm(n + " City") in known:
                r["School Division"] = n + " City"
        return rows, url
    return f


STATES = {
    "IA": [(file("https://educate.iowa.gov/media/13351/download?inline"), "district", "Superintendent", {}),
           (file("https://educate.iowa.gov/media/13350/download?inline"), "school", "Principal", {})],
    "NV": [(linked("https://doe.nv.gov/school-and-district-information", r"school_directory.*\.xlsx"), "school", "Principal", {})],
    "OK": [(linked("https://oklahoma.gov/education/resources/state-school-directory.html", r"OnlineDirectorySiteList\.xlsx"), "school", "Principal", {}),
           (linked("https://oklahoma.gov/education/resources/state-school-directory.html", r"EOYOnlineDirectoryDistrictList\.xlsx"), "district", "Superintendent", {})],
    "SD": [(linked("https://doe.sd.gov/ofm/edudir.aspx", r"Principal\.xlsx"), "school", "Principal", {}),
           (linked("https://doe.sd.gov/ofm/edudir.aspx", r"SupsAdmin\.xlsx"), "district", "Superintendent", {})],
    "VT": [(linked("https://education.vermont.gov/documents/directory-principals-by-school", r"principals.*\.xlsx"), "school", "Principal", {}),
           (vt_supervisory_unions("https://education.vermont.gov/documents/directory-superintendents-by-supervisory-union", r"superintendents.*\.xlsx"), "district", "Superintendent", {})],
    "WA": [(posted("https://eds.ospi.k12.wa.us/directoryeds.aspx", choose={"ReportType": "^School$"}, button="excel"), "school", "Principal", {}),
           (posted("https://eds.ospi.k12.wa.us/directoryeds.aspx", choose={"ReportType": "^District$"}, button="excel"), "district", "Superintendent", {})],
    "PA": [(posted("https://www.edna.pa.gov/Screens/Extracts/wfExtractPublicSchools.aspx", check_all=True, button="export"), "school", "Principal", {})],
    "MI": [(posted("https://cepi.state.mi.us/eem/publicdatasets.aspx", check_all=True, choose={"Format": "^CSV$"}, button="download"), None, None, {})],
    "AR": [(file("https://adedata.arkansas.gov/SPD/Home/ExceliseDirectoryAll?sortDescending=False&sortField=DirectoryName"), None, None, {})],
    "KS": [(posted("https://uapps.ksde.gov/directory_rpts/default.aspx", choose={"ddDistricts": "ALL DISTRICTS"}, button="Run Report",
                   extra={"ctl00$MainContent$rblFormat": "Excel", "ctl00$MainContent$RadioGroup1": "RadioUSD1"}), "district", "Superintendent", {}),
           # Active Building Report: one row per building with its principal and NCES id
           (posted("https://uapps.ksde.gov/directory_rpts/default.aspx", choose={"ddDistricts": "ALL DISTRICTS"}, button="Run Report",
                   extra={"ctl00$MainContent$rblFormat": "Excel", "ctl00$MainContent$RadioGroup1": "RadioUSD13"}), "school", "Principal", {})],
    "NE": [(browser_table("https://educdirsrc.education.ne.gov/QuickDisplay.aspx?code=alls&sort=name"), None, None, {}),
           # all districts/systems: ADMINISTRATOR | AGENCYID (01-0090-000) | NAME ... (public, private, state-operated, ESUs)
           (ne_systems("https://educdirsrc.education.ne.gov/QuickDisplay.aspx?code=alld&sort=name"), "district", "Superintendent", {})],
    # Delaware DOE's Explore DE Schools: one page per district (superintendent) and per school (principal)
    "DE": [(de_explore("district"), "district", "Superintendent", {}),
           (de_explore("school"), "school", "Principal", {})],
    # MDE District Directory (updated by the department as superintendents change)
    "MS": [(ms_directory("https://mdek12.org/dd/"), "district", "Superintendent", {})],
    # USBE Utah School District Directory: District | ... | Superintendent | Superintendent First | Superintendent Last | ...
    "UT": [(browser_table("https://schools.utah.gov/schooldistricts"), "district", "Superintendent", {})],
    "NM": [(sharepoint_list("https://webed.ped.state.nm.us/sites/schooldirectory", "/sites/schooldirectory/Lists/Superintendents"), "district", "Superintendent", {}),
           (sharepoint_list("https://webed.ped.state.nm.us/sites/schooldirectory", "/sites/schooldirectory/Lists/HighPrincipals"), "school", "Principal", {}),
           (sharepoint_list("https://webed.ped.state.nm.us/sites/schooldirectory", "/sites/schooldirectory/Lists/MiddlePrincipals"), "school", "Principal", {}),
           (sharepoint_list("https://webed.ped.state.nm.us/sites/schooldirectory", "/sites/schooldirectory/Lists/ElementaryPrincipals"), "school", "Principal", {})],
    "KY": [(datatable("https://openhouse.education.ky.gov/Principals", "#Principals"), "school", "Principal", {}),
           # District Code | District | Superintendent | ... (one row per district, 170+)
           (html_page("https://openhouse.education.ky.gov/Superintendents"), "district", "Superintendent", {})],
    # VDOE "Virginia Public School Division Superintendents": School Division | Superintendent | Street Address | Phone
    "VA": [(va_divisions("https://www.va-doeapp.com/SuperintendentBySchoolDivisions.aspx?w=true"), "district", "Superintendent", {})],
    "TN": [(datatable("https://tnschooldirectory.tnedu.gov/Results/?customertypecode=100000002&srchstring=&statecode=Active", "#pg-srch-mainresults-tbl"), "district", "Superintendent", {}),
           (datatable("https://tnschooldirectory.tnedu.gov/Results/?customertypecode=100000001&srchstring=&statecode=Active", "#pg-srch-mainresults-tbl"), "school", "Principal", {})],
}
