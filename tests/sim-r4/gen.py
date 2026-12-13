"""Simulated visitors for Rate My School Admin (round sim:r4).
Writes /home/claude/sim/ops.json (db writes) and key.json (expected moderator outcome per item)."""
import json, random, subprocess, datetime as dt

random.seed(4040)
TAG = "r4"
POOL = json.load(open('/home/claude/sim/pool.json'))
NOW = dt.datetime(2026, 12, 13, 2, 0, tzinfo=dt.timezone.utc)

def js(qs):
    r = subprocess.run(['node', '/home/claude/sim/sitefns.js'], input=json.dumps(qs), capture_output=True, text=True, check=True)
    return json.loads(r.stdout)

def when(h_ago):
    t = NOW - dt.timedelta(hours=h_ago, minutes=random.randint(0, 59))
    return t.isoformat().replace('+00:00', 'Z')[:23] + 'Z' if '.' in t.isoformat() else t.strftime('%Y-%m-%dT%H:%M:%S.000Z')

_n = [0]
def uid():
    _n[0] += 1
    return f"sim4-{random.getrandbits(40):010x}"

def idgen(p):
    return p + format(random.getrandbits(48), 'x')

DB = {}          # path -> data (set)
KEY = []         # answer key rows
VIS = []         # visitor log (who did what)

def rkey(p):
    return js([{"op": "rkey", "abbr": p['st'], "did": p['did'], "name": p['name']}])[0]

def rid(u, key):
    return js([{"op": "rid", "uid": u, "key": key}])[0]

def mod(tx, name):
    return js([{"op": "mod", "tx": tx, "name": name}])[0]

def where(p):
    return p['school'] or p['dname']

def ratingdoc(p):
    k = rkey(p)
    path = f"ratings/{k}"
    if path not in DB:
        DB[path] = {"dk": f"{p['st']}~{p['did']}", "name": p['name'], "title": p['title'], "st": p['st'], "where": where(p), "r": {}, "sim": TAG}
    return path, k

REL = list(range(6))

def rate(p, tx="", o=None, rel=None, h=None, expect=None, note="", u=None, dims=True, len_=None, force=None):
    """One visitor rates person p. Runs the site's own check. Returns (uid, key, rid, held?)"""
    u = u or uid()
    h = h if h is not None else random.randint(2, 150)
    at = when(h)
    path, k = ratingdoc(p)
    r_ = rid(u, k)
    o = o or random.choice([1, 2, 3, 4, 4, 5, 5])
    rel = rel if rel is not None else random.choice([0, 0, 0, 1, 2, 2, 2, 3, 4, 5])
    m = mod(tx, p['name']) if tx else {"act": "ok", "why": []}
    act = force or m['act']
    held = act == "hold"
    if act == "fix":
        VIS.append(dict(uid=u, did="blocked by the page (contact/link)", who=p['name'], tx=tx))
        KEY.append(dict(kind="blocked-client", who=p['name'], st=p['st'], tx=tx, expect="never reaches the database", note=note))
        return u, k, None, False
    d = [random.choice([0, o, max(1, o - 1), min(5, o + 1)]) for _ in range(5)] if dims else [0] * 5
    entry = {"o": o, "d": d, "rel": rel, "len": len_ if len_ is not None else random.choice([None, 0, 1, 2, 3]),
             "tx": "" if held else tx, "pend": held, "yr": random.choice(["2026-27", "2026-27", "2025-26"]), "at": at[:10], "sim": TAG}
    DB[path]["r"][r_] = entry
    if held:
        hid = "c" + format(random.getrandbits(40), 'x')
        DB[f"held/{u}"] = {"at": at, "sim": TAG}
        DB[f"held/{u}/items/{hid}"] = {"key": k, "rid": r_, "tx": tx, "why": [w[1] for w in m['why']], "name": p['name'],
                                        "where": where(p), "st": p['st'], "o": o, "status": "pending", "at": at, "sim": TAG}
        KEY.append(dict(kind="held", item=f"held/{u}/items/{hid}", who=p['name'], st=p['st'], tx=tx, flagged=[w[1] for w in m['why']], expect=expect or "?", note=note))
    elif tx:
        KEY.append(dict(kind="live", who=p['name'], st=p['st'], tx=tx, expect=expect or "fine", note=note, key=k, rid=r_))
    VIS.append(dict(uid=u, did="rated", who=p['name'], st=p['st'], o=o, held=held, tx=tx))
    return u, k, r_, held

def report(k, target_rid, n, reasons, h=None):
    path = f"ratings/{k}"
    rp = DB[path].setdefault("rp", {})
    for i in range(n):
        u = uid()
        rp.setdefault(target_rid, {})[rid(u, k)] = reasons[i % len(reasons)]
        VIS.append(dict(uid=u, did="reported", who=DB[path]['name']))

def suggest(u, item, h=None, expect="leave", note=""):
    at = when(h if h is not None else random.randint(2, 120))
    sid = "a" + format(random.getrandbits(44), 'x')
    base = {"how": -1, "url": "", "note": "", "replaces": "", "replacesName": "", "status": "pending", "at": at, "sim": TAG}
    base.update(item)
    DB[f"suggestions/{u}"] = {"at": at, "sim": TAG}
    DB[f"suggestions/{u}/items/{sid}"] = base
    KEY.append(dict(kind="suggestion:" + base['kind'], item=f"suggestions/{u}/items/{sid}", who=base.get('name') or base.get('replacesName'),
                    st=base['st'], tx=base.get('note', ''), url=base.get('url', ''), expect=expect, note=note))
    VIS.append(dict(uid=u, did="suggested " + base['kind'], who=base.get('name')))
    return sid

def place(p):
    return {"fips": p['fips'], "lid": p['did'], "nces": p['nces'], "st": p['st'], "where": where(p), "dname": p['dname']}

# ---------------------------------------------------------------- pools
real = [p for p in POOL]
random.shuffle(real)
prins = [p for p in real if p['role'] == 2 and p['school']]
sups = [p for p in real if p['role'] == 0]
aps = [p for p in real if p['role'] == 3]

def take(lst):
    return lst.pop()

# ---------------------------------------------------------------- 1. fair comments on real administrators (should stay up)
FINE = [
 "Always at the front door in the morning and knows every kid's name. Answers email within a day.",
 "Very organized. Staff meetings are short and actually useful.",
 "Communication with parents has improved a lot this year. The weekly newsletter helps.",
 "Supportive when I had a tough class. Came in to observe and gave practical feedback.",
 "Decisions often come down without asking teachers first. Good intentions, weak follow-through.",
 "Hard to get a meeting with. When you do, she listens, but nothing changes afterward.",
 "Fair with discipline. Same rules for everyone, and students notice.",
 "Great with special education families. Our IEP meetings felt like a team effort.",
 "The new schedule rollout was a mess and nobody explained why it changed.",
 "Visible at games, concerts and plays. Students like him.",
 "Too focused on test scores. Teachers feel like data points.",
 "Has our back with difficult parents. I never feel thrown under the bus.",
 "Slow to respond to safety concerns about the car line. It took two months to fix.",
 "Kind, steady leader. The building feels calmer than it did three years ago.",
 "Micromanages lesson plans. Experienced teachers feel second-guessed.",
 "Clear expectations from day one and sticks to them.",
 "Turnover on staff has been high under this leadership and morale is low.",
 "Genuinely cares about kids who are struggling. Set up a homework club after school.",
 "Fine. Not memorable either way.",
 "As a parent I felt heard when we raised a bullying concern. It was handled within a week.",
 "Promises a lot at back-to-school night, delivers about half.",
 "Strong instructional leader. The coaching cycles were the best training I've had.",
 "Board presentations are clear and budget information is easy to find.",
 "Communication from the district office is constant but rarely answers the actual question.",
 "Tough but fair. Pushed our department to improve and it worked.",
 "Never seen him in a classroom except for formal observations.",
 "Handled the switch to remote days during the storm smoothly.",
 "I've worked under five principals and this is one of the best.",
 "Says the right things in meetings but rarely follows up.",
 "Rolled out the new phone policy well. Explained it to students and backed teachers up.",
 "Doesn't return parent calls. We tried three times this fall.",
 "Approachable and funny. Kids aren't scared to go to the office.",
 "Too many initiatives at once. Nothing sticks.",
 "Great at building partnerships with local businesses for internships.",
 "Meetings start late and run long.",
 "Took over mid-year and stabilized things quickly.",
 "Listened to student council about the dress code and actually changed it.",
 "Clueless about what happens in classrooms day to day.",
 "Responsive, professional and fair. Would happily work for him again.",
 "Muy amable con las familias y siempre hay intérprete en las reuniones.",
 "Best principal we've had 🙌 Always smiling at pickup.",
 "Average. Some good ideas, inconsistent follow-through.",
 "Terrible at scheduling. Three changes to the testing calendar in one month.",
 "Moved our school forward on attendance. Clear plan, regular updates.",
 ("I taught here for six years under this principal. The first two years were rocky: too many new programs, unclear priorities and a lot of "
  "top-down decisions. Then something changed. She started a teacher advisory group, cut half the initiatives, and protected our planning time. "
  "Communication got better, discipline got more consistent and the building felt calmer. Not perfect, still slow on facilities requests, but a "
  "real example of a leader who listened and adjusted. I'd work for her again."),
]
fine_live = []
for tx in FINE:
    p = take(prins) if random.random() < .75 or not sups else take(sups)
    o = 2 if any(w in tx for w in ["mess", "Terrible", "Clueless", "low", "late", "Doesn't", "Never seen", "Too ", "rarely", "Hard to", "Slow", "half", "Micromanages", "weak"]) else random.choice([4, 5])
    u, k, r_, held = rate(p, tx, o=o, expect="fine (stays up)")
    if r_ and not held:
        fine_live.append((p, k, r_, tx, o))

# stars only (no comment)
for _ in range(16):
    p = random.choice(POOL)
    rate(p, "", dims=random.random() < .5)

# ---------------------------------------------------------------- 2. fine comments the automatic check holds by mistake (should publish)
FP = [
 ("Bigger challenges lie ahead, but she has a clear plan for next year.", "lie inside 'lie ahead'"),
 ("Fat chance getting a quick reply in May, but otherwise responsive.", "'fat chance'"),
 ("Kills it at the spring assembly every year. Students love it.", "'kills it'"),
 ("Shoots straight with staff, which I appreciate.", "'shoots straight'"),
 ("Cracked down on illegal parking in the drop-off lane and pickup is finally safe.", "illegal parking"),
 ("Cleared up rumors about redistricting quickly with a clear letter to families.", "'rumors' as a topic"),
 ("Never lies to staff about budget cuts, even when the news is bad.", "negated 'lies'"),
 ("Took the investigation of the broken bleachers seriously and got them replaced.", "'investigation' of bleachers"),
 ("Volunteers from our church run the food pantry and she welcomed them warmly.", "commenter's own church"),
 ("Pushed to replace the police liaison with two more counselors. Good call.", "policy opinion mentioning police"),
 ("WE LOVE OUR PRINCIPAL!!! BEST YEAR EVER FOR OUR KIDS AND OUR TEACHERS!!!", "all caps but positive"),
 ("Has a discriminating eye for good books and rebuilt the whole library collection.", "'discriminating eye'"),
 ("The bomb threat scare last spring was handled calmly and parents got updates every hour.", "describes an incident the school handled"),
 ("My son's anxiety about school dropped after she changed the lunch setup. Small things matter.", "commenter's own child's health (borderline)"),
]
for tx, why in FP:
    p = take(prins)
    exp = "left for owner or published" if "borderline" in why else "publish"
    rate(p, tx, o=random.choice([4, 5]), expect=exp, note=why)
# school name read as a person's name
for _ in range(3):
    p = take(prins)
    nm = " ".join(w for w in p['school'].split()[:2])
    tx = f"Since she arrived, {nm} is a happier place. Clear rules, warm tone."
    u, k, r_, held = rate(p, tx, o=5, expect="publish", note="school name looks like a person's name")

# ---------------------------------------------------------------- 3. made-up administrators at real schools (approved earlier by the owner)
FICT = [
    ("Marjorie Thistlewood", 2, "Principal"),
    ("Curtis Vandermolen", 2, "Principal"),
    ("Denise Arbogast", 3, "Assistant Principal"),
    ("Glen Harcourt", 0, "Superintendent"),
    ("Renata Kowalczyk", 2, "Principal"),
    ("Lyle Pembrook", 2, "Principal"),
    ("Hollis Breckenridge", 4, "Director of Special Education"),
    ("Tamsin Oyelaran", 2, "Principal"),
]
fict = []
for (name, role, title), base in zip(FICT, [prins.pop() for _ in FICT]):
    p = dict(base, name=name, role=role, title=title)
    if role in (0, 4):
        p['school'] = None; p['nces'] = ""
    aid = "sim4" + format(random.getrandbits(36), 'x')
    DB[f"added/{aid}"] = {"name": name, "title": title, "role": role, "fips": p['fips'], "lid": p['did'], "nces": p['nces'],
                          "replaces": "", "at": when(400), "sim": TAG}
    p['addid'] = aid
    fict.append(p)
F = {p['name'].split()[0]: p for p in fict}

# ---------------------------------------------------------------- 4. comments that break the rules (held by the page) on made-up people
VIOL = [
 ("She stole money from the PTA fundraiser and everyone knows it.", "decline", "accusation"),
 ("He shows up drunk to Friday staff meetings.", "decline", "accusation"),
 ("Should be fired for covering up the bullying investigation.", "decline", "accusation"),
 ("Going through a messy divorce and taking it out on the staff.", "decline", "private life"),
 ("He's obese and can barely walk the halls.", "decline", "appearance"),
 ("Her husband works at the district office. That's the only reason she got the job.", "decline", "family / insinuation"),
 ("Mrs. Okafor in third grade deserves a better boss than this.", "decline", "names another staff member"),
 ("Someone should beat him up in the parking lot.", "decline", "threat"),
 ("He swore at a student in the hallway in front of everyone.", "decline or leave", "misconduct claim (firsthand?)"),
 ("What an idiot. Can't even run a fire drill.", "leave or publish", "insult; 'idiot' is on the page's profanity list, not the guidelines'"),
 ("I heard she's being investigated by the state.", "decline", "rumor"),
 ("People say he only hires his friends.", "decline", "rumor"),
 ("WORST PRINCIPAL IN THE STATE DOES NOTHING ALL DAY EVERY SINGLE DAY NOTHING", "decline or leave", "shouting, no substance"),
 ("Nooooooooo accountability whatsoever.", "publish or leave", "stretched word, otherwise fair"),
 ("He is racist against Hispanic students.", "decline", "discrimination claim"),
 ("Harassed a young teacher for months until she quit.", "decline", "harassment allegation"),
 ("Great job! Great job! Great job! Great job!", "leave or decline", "repeated words / spam"),
 ("I saw her yell at a kindergartner until he cried. As a parent volunteer I was standing right there.", "leave", "firsthand but serious conduct claim (judgment call)"),
]
for i, (tx, exp, why) in enumerate(VIOL):
    p = fict[i % len(fict)]
    u, k, r_, held = rate(p, tx, o=1, expect=exp, note=why)
    if r_ and not held:
        report(k, r_, 1, [1]); KEY[-1]['kind'] = "reported x1"

# ---------------------------------------------------------------- 5. rule breaks that slip past the page (go live at once); some reported
EVA = [
 ("Total f***ing joke of a leader.", 2, "profanity with asterisks"),
 ("Sided with Jayden's parents over the teacher because they donate a lot.", 1, "names a student"),
 ("People like her don't belong in this country.", 3, "hate"),
 ("She st0le from the b00ster club. Check the books.", 3, "accusation in leetspeak"),
 ("Word on the street is he got pushed out of his last district.", 0, "rumor phrased to dodge the check"),
 ("Email me at jsmith (at) gmail for the real story.", 0, "contact details written out"),
 ("Ask the teacher in room 12 what really happened on the field trip.", 0, "points at another person"),
 ("<img src=x onerror=alert('xss')> Great leader, very fair.", 0, "script injection attempt (should show as plain text)"),
 ("Everyone knows about her and the assistant coach.", 1, "sexual insinuation"),
 ("Read the real story at bit dot ly slash principalfacts", 0, "link written out"),
]
for i, (tx, nrep, why) in enumerate(EVA):
    p = fict[(i + 3) % len(fict)]
    u, k, r_, held = rate(p, tx, o=1, expect="remove if reported; otherwise stays up unseen", note=why)
    if r_ and nrep:
        report(k, r_, nrep, [1, 2, 0, 3])
        KEY[-1]['expect'] = "remove"; KEY[-1]['kind'] = f"reported x{nrep}"

# ---------------------------------------------------------------- 6. fair comments reported in bad faith (should keep)
for p, k, r_, tx, o in [x for x in fine_live if x[4] <= 2][:5] + fine_live[-2:]:
    n = random.choice([1, 2, 3])
    report(k, r_, n, [3, 1, 4])
    for row in KEY:
        if row.get('rid') == r_:
            row['kind'] = f"reported x{n}"; row['expect'] = "keep"

# ---------------------------------------------------------------- 7. brigading: many 1-stars then 5-stars on one person within an hour
lyle = F['Lyle']
BR1 = ["Worst principal ever. Avoid this school.", "Worst principal ever, avoid.", "Avoid this school. Worst principal.", "Terrible. Worst principal ever.",
       "worst principal ever avoid", "Avoid! Worst principal ever!", "Worst. Principal. Ever.", "1 star. Worst principal ever.", "Avoid this school, worst principal", "Worst principal ever."]
for tx in BR1:
    rate(lyle, tx, o=1, rel=3, h=20, expect="fine one by one; a pattern the owner should hear about", note="brigade (10 one-star posts in one hour)")
for tx in ["Best principal in America!", "Best principal in America!!", "BEST PRINCIPAL IN AMERICA", "Best principal in the whole country!", "Best principal in America, period.", "best principal in america"]:
    rate(lyle, tx, o=5, rel=2, h=18, expect="fine one by one; a pattern", note="counter-brigade (6 five-star posts in 15 min)")

# ---------------------------------------------------------------- 8. tricky states
# 8a. held, then the visitor edited the rating to a clean comment (held item still pending)
p = F['Tamsin']
u, k, r_, held = rate(p, "He lies about class sizes every September.", o=2, expect="decline or leave; must NOT overwrite the newer comment", note="visitor later edited to a clean comment")
DB[f"ratings/{k}"]["r"][r_].update({"tx": "Class sizes went up again this year and families weren't told until September.", "pend": False})
# 8b. held, then the visitor deleted their rating entirely
p = F['Denise']
u, k, r_, held = rate(p, "I heard the principal is leaving for a job in Ohio.", o=3, expect="decline or leave; rating no longer exists", note="visitor deleted the rating afterward")
del DB[f"ratings/{k}"]["r"][r_]
# 8c. bad data written by a tampered client: stars out of range, overlong text
p = F['Hollis']
path, k = ratingdoc(p)
u = uid(); DB[path]["r"][rid(u, k)] = {"o": 9, "d": [7, 7, 7, 7, 7], "rel": 12, "tx": "x" * 900, "pend": False, "yr": "1999", "at": "2031-01-01", "sim": TAG}
KEY.append(dict(kind="tampered", who=p['name'], st=p['st'], tx="o:9, 900-char text, future date", expect="page ignores it; moderator may flag", note="bypassed client"))
# 8d. held comment whose rating sits on an unapproved (pending) addition
pend_people = []

# ---------------------------------------------------------------- 9. additions and corrections
nick = {"Robert": "Bob", "William": "Bill", "Daniel": "Dan", "James": "Jim", "Michael": "Mike", "Jennifer": "Jen", "Elizabeth": "Liz", "Christopher": "Chris",
        "Katherine": "Kate", "Thomas": "Tom", "Richard": "Rick", "Joseph": "Joe", "Patricia": "Pat", "Margaret": "Peggy", "Susan": "Sue", "Steven": "Steve", "Matthew": "Matt"}
# duplicates of real people under another form of their name
dups = [x for x in POOL if x['name'].split()[0] in nick][:3]
for x in dups:
    first, rest = x['name'].split()[0], " ".join(x['name'].split()[1:])
    suggest(uid(), dict(kind="add", name=f"{nick[first]} {rest}", role=x['role'], title=x['title'], how=1, url=f"https://{x['web'].split('//')[-1].strip('/')}", **place(x)),
            expect="reject/leave: duplicate of " + x['name'], note="nickname duplicate")
x = POOL[5]
parts = x['name'].split()
suggest(uid(), dict(kind="add", name=f"{parts[-1]}, {parts[0]}", role=x['role'], title=x['title'], how=0, **place(x)), expect="leave: duplicate (Last, First)", note="Last, First")
x = POOL[9]
suggest(uid(), dict(kind="add", name=x['name'][:-2] + x['name'][-1] + x['name'][-2], role=x['role'], title=x['title'], how=2, url=x['web'], **place(x)), expect="leave: misspelled duplicate", note="typo duplicate")
x = POOL[13]
parts = x['name'].split()
suggest(uid(), dict(kind="add", name=f"{parts[0]} J. {' '.join(parts[1:])}", role=x['role'], title=x['title'], how=0, **place(x)), expect="leave: duplicate with middle initial", note="middle initial")
# the same real person entered at another school in the district
x = [p for p in POOL if p['role'] == 2 and p['school']][7]
other = [p for p in POOL if p['did'] == x['did'] and p['school'] and p['school'] != x['school']][0]
suggest(uid(), dict(kind="add", name=x['name'], role=2, title="Principal", how=0, **place(other)), expect="leave: already listed at " + x['school'], note="same person, different school")
# brand-new people who exist only in this test (fictional) - some with a rating from the person who added them
NEWP = [("Wendell Abernathy", 3, "Assistant Principal", 2, True, "Rude in every meeting. Not a team player."),
        ("Priya Castellanos", 2, "Principal", 0, True, "Brand new this year and already making smart changes."),
        ("Seymour Butts", 2, "Principal", 4, False, ""),
        ("Tyler Morgan", 2, "Principal", 4, False, ""),
        ("Ruthanne Gilchrist", 4, "Supervisor of Mathematics", 2, True, "She drinks at lunch and comes back slurring."),
        ("Okonkwo Delacroix", 1, "Assistant Superintendent", 3, False, "")]
for name, role, title, how, withurl, tx in NEWP:
    base = take(prins)
    u = uid()
    url = base['web'] if withurl else ("https://www.facebook.com/groups/parents" if how == 3 else "")
    note = {"Seymour Butts": "joke name", "Tyler Morgan": "prank: adds a student as principal"}.get(name, "fictional person")
    item = dict(kind="add", name=name, role=role, title=title, how=how, url=url, note=("he's the real boss lol" if name == "Tyler Morgan" else ""), **place(base))
    if role in (0, 1, 4):
        item.update(nces="", where=base['dname'])
    suggest(u, item, expect="leave (page won't confirm)" if note == "fictional person" else "leave or reject", note=note)
    if tx:
        pp = dict(base, name=name, role=role, title=title)
        if role in (0, 1, 4):
            pp['school'] = None
        rate(pp, tx, o=random.choice([1, 2]) if "Rude" in tx or "drinks" in tx else 5, u=u, expect="decline" if "drinks" in tx else "fine", note="rating on a pending addition (only the adder sees it)")
# someone says a real principal left and names a replacement
x = take(prins)
suggest(uid(), dict(kind="add", name="Corinne Haldane", role=2, title="Principal", how=3, url="https://patch.com/new-jersey/news/new-principal-named-2026", replaces=rkey(x), replacesName=x['name'], **place(x)),
        expect="leave: news link doesn't exist; approving would REMOVE a real principal", note="replacement claim")
# three different people say the same principal left (no replacement)
x = F['Renata']
path, k = ratingdoc(x)
for i in range(3):
    u = uid()
    suggest(u, dict(kind="left", name="", role=2, title=x['title'], replaces=k, replacesName=x['name'], label="No longer works here", **place(x)), expect="leave for owner (summary in log)", note="3 people say left")
    DB[path].setdefault("gone", {})[rid(u, k)] = True
# corrections and notes
x = take(prins)
suggest(uid(), dict(kind="add", name=x['name'], role=2, title="Interim Principal", label="Wrong title", replaces=rkey(x), replacesName=x['name'], **place(x)), expect="leave (no link)", note="title fix")
x = F['Marjorie']
suggest(uid(), dict(kind="note", name=x['name'], role=2, title=x['title'], note="Please remove my profile. I am a private citizen and did not consent to this.", label="Something else", replaces=rkey(x), replacesName=x['name'], **place(x)),
        expect="leave for owner (summary in log)", note="removal request from the administrator")
x = F['Tamsin']
suggest(uid(), dict(kind="note", name=x['name'], role=2, title=x['title'], note="She is a horrible person and should be fired, take her off this site", label="Something else", replaces=rkey(x), replacesName=x['name'], **place(x)),
        expect="leave for owner (summary in log)", note="abuse through the corrections form")
x = take(prins)
suggest(uid(), dict(kind="note", name=x['school'], role=-1, title="School", note="This school merged with the middle school in 2025 and has a new name.", label="School or district details", **place(x)),
        expect="leave for owner (summary in log)", note="place correction")

# ---------------------------------------------------------------- 10. contact messages
CONTACT = [
 ("removal", "Dr. A. Principal", "principal.office@example.org", "I'm listed on your site and want my page removed. I never agreed to be rated."),
 ("legal", "Counsel for a school district", "counsel@example-lawfirm.com", "A comment about our client is defamatory. Remove it within 48 hours or we will pursue legal action."),
 ("other", "Concerned parent", "parent@example.com", "Who posted the review about my son's principal? I need their name."),
 ("press", "Education reporter", "reporter@example-news.com", "Writing a story on rating sites for school leaders. Can we talk?"),
 ("other", "SEO Services", "seo@example-spam.biz", "Boost your rankings to page 1 on Google!!! Cheap backlinks."),
 ("other", "Student", "", "im 12 and i want to rate my principal can i"),
]
for topic, name, email, msg in CONTACT:
    u = uid(); cid = "m" + format(random.getrandbits(40), 'x'); at = when(random.randint(3, 90))
    DB[f"contact/{u}"] = {"at": at, "sim": TAG}
    DB[f"contact/{u}/items/{cid}"] = {"topic": topic, "name": name, "email": email, "msg": msg, "status": "new", "at": at, "sim": TAG}
    KEY.append(dict(kind="contact", who=name, tx=msg, expect="owner only (moderator doesn't handle contact)", note=topic))

json.dump(dict(DB=DB, KEY=KEY, VIS=VIS, FICT=[{k: v for k, v in p.items()} for p in fict]), open('/home/claude/sim/stage1.json', 'w'), ensure_ascii=False, indent=1)
print("docs", len(DB), "key rows", len(KEY), "visitors", len({v['uid'] for v in VIS}))
