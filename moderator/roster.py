#!/usr/bin/env python3
"""Duplicate check for the Daily moderator.

Given suggested additions, lists the administrators the site already shows in that district
and flags any that look like the same person (nickname, typo, "Last, First", middle initial,
same last name with a matching first initial).

Usage (from a clone of this repo; a sparse clone is fine, the script fetches the state files it needs):
  python3 moderator/roster.py '[{"st":"NJ","lid":"3402280","nces":"","name":"Bob Beers","title":"Superintendent"}]'

Prints JSON: one object per suggestion with "listed" (everyone in that district) and "likely_duplicates".
Approved additions (the database's `added` collection) are not in these files: check those separately.
"""
import json, os, re, subprocess, sys, unicodedata
from difflib import SequenceMatcher

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NICK = {  # nickname -> formal first names (both directions are checked)
    "bob": "robert", "rob": "robert", "bobby": "robert", "bill": "william", "will": "william", "billy": "william", "liam": "william",
    "dan": "daniel", "danny": "daniel", "jim": "james", "jimmy": "james", "jamie": "james", "mike": "michael", "mick": "michael",
    "jen": "jennifer", "jenny": "jennifer", "liz": "elizabeth", "beth": "elizabeth", "betsy": "elizabeth", "lisa": "elizabeth",
    "chris": "christopher", "kate": "katherine", "katie": "katherine", "kathy": "katherine", "cathy": "catherine", "tom": "thomas",
    "tommy": "thomas", "rick": "richard", "rich": "richard", "dick": "richard", "joe": "joseph", "joey": "joseph", "pat": "patricia",
    "patty": "patricia", "peggy": "margaret", "maggie": "margaret", "meg": "margaret", "sue": "susan", "suzy": "susan", "steve": "steven",
    "matt": "matthew", "dave": "david", "kim": "kimberly", "becky": "rebecca", "deb": "deborah", "debbie": "deborah", "tony": "anthony",
    "andy": "andrew", "drew": "andrew", "nick": "nicholas", "ed": "edward", "eddie": "edward", "ted": "edward", "greg": "gregory",
    "jeff": "jeffrey", "jon": "jonathan", "nate": "nathan", "sam": "samuel", "ben": "benjamin", "alex": "alexander", "al": "albert",
    "larry": "lawrence", "jerry": "gerald", "terry": "terrence", "tim": "timothy", "ken": "kenneth", "ron": "ronald", "don": "donald",
    "doug": "douglas", "fred": "frederick", "gene": "eugene", "hank": "henry", "jack": "john", "johnny": "john", "chuck": "charles",
    "charlie": "charles", "frank": "francis", "fran": "frances", "barb": "barbara", "cindy": "cynthia", "sandy": "sandra", "val": "valerie",
    "vicky": "victoria", "tori": "victoria", "abby": "abigail", "mandy": "amanda", "nikki": "nicole", "stacy": "anastasia", "ray": "raymond",
}
SUFFIX = {"jr", "sr", "ii", "iii", "iv", "dr", "mr", "mrs", "ms", "phd", "edd"}

def norm(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z' -]", " ", s)

def parts(name):
    n = norm(name)
    if "," in name:  # "Last, First" -> "First Last"
        a, b = name.split(",", 1); n = norm(b + " " + a)
    w = [x.strip("'") for x in n.replace("-", " ").split() if x.strip("'") and x.strip("'") not in SUFFIX]
    return w

def first_eq(a, b):
    if a == b: return True
    fa, fb = NICK.get(a, a), NICK.get(b, b)
    return fa == fb or (len(a) > 1 and len(b) > 1 and (a.startswith(b) or b.startswith(a)) and min(len(a), len(b)) >= 3)

def same_person(cand, listed):
    c, l = parts(cand), parts(listed)
    if not c or not l: return None
    if c == l: return "same name"
    cl, ll = c[-1], l[-1]
    last_close = cl == ll or (len(cl) > 3 and SequenceMatcher(None, cl, ll).ratio() >= 0.83) or set(c[1:]) & set(l[1:])
    if last_close and first_eq(c[0], l[0]):
        if c[0] != l[0] and NICK.get(c[0], c[0]) == NICK.get(l[0], l[0]): return f"nickname ({c[0]} = {l[0]})"
        if cl != ll: return "spelling variant of the last name"
        return "same first and last name (middle name or initial differs)"
    if SequenceMatcher(None, " ".join(c), " ".join(l)).ratio() >= 0.88: return "nearly identical spelling"
    if last_close and c[0][:1] == l[0][:1]: return "same last name and first initial"
    return None

def load_state(st):
    f = os.path.join(ROOT, "site", "data", f"{st}.json")
    if not os.path.exists(f):  # sparse clone: fetch just this file
        subprocess.run(["git", "-C", ROOT, "sparse-checkout", "add", f"/site/data/{st}.json"], check=False, capture_output=True)
    return json.load(open(f))

def main():
    out, cache = [], {}
    for s in json.loads(sys.argv[1]):
        st = s["st"].upper()
        o = cache.get(st) or cache.setdefault(st, load_state(st))
        di = next((i for i, d in enumerate(o["districts"]) if d[0] == s.get("lid")), None)
        listed = []
        if di is not None:
            for a in o["admins"]:
                if a[4] == di:
                    sc = o["schools"][a[3]][1] if a[3] is not None and a[3] >= 0 else "district office"
                    listed.append({"name": a[0], "title": a[1], "where": sc})
        dups = [dict(p, why=w) for p in listed for w in [same_person(s["name"], p["name"])] if w]
        out.append({"suggested": s["name"], "district": o["districts"][di][1] if di is not None else None,
                    "listed_count": len(listed), "likely_duplicates": dups, "listed": listed[:40]})
    print(json.dumps(out, indent=1))

if __name__ == "__main__":
    main()
