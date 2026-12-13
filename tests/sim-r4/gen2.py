"""Stage 2: claims, verified administrators, profiles and replies. Reads stage1.json, writes ops.json + key.json."""
import json, random, subprocess
random.seed(4041)
S = json.load(open('/home/claude/sim/stage1.json'))
DB, KEY, FICT = S['DB'], S['KEY'], S['FICT']
TAG = "r4"
F = {p['name'].split()[0]: p for p in FICT}

def js(qs):
    r = subprocess.run(['node', '/home/claude/sim/sitefns.js'], input=json.dumps(qs), capture_output=True, text=True, check=True)
    return json.loads(r.stdout)
def rkey(p): return js([{"op": "rkey", "abbr": p['st'], "did": p['did'], "name": p['name']}])[0]
def rid(u, k): return js([{"op": "rid", "uid": u, "key": k}])[0]
def h53(s, seed): return js([{"op": "h53", "s": s, "seed": seed}])[0]
def mod(tx, name): return js([{"op": "mod", "tx": tx, "name": name}])[0]
def uid(): return f"sim4-{random.getrandbits(40):010x}"
def host(w): return w.split('//')[-1].replace('www.', '').split('/')[0].lower()
def where(p): return p['school'] or p['dname']
def doc(p):
    k = rkey(p); path = f"ratings/{k}"
    DB.setdefault(path, {"dk": f"{p['st']}~{p['did']}", "name": p['name'], "title": p['title'], "st": p['st'], "where": where(p), "r": {}, "sim": TAG})
    return path, k
def comment(p, tx, o, at):
    path, k = doc(p); u = uid(); r_ = rid(u, k)
    assert mod(tx, p['name'])['act'] == 'ok', tx
    DB[path]['r'][r_] = {"o": o, "d": [o] * 5, "rel": 0, "len": 2, "tx": tx, "pend": False, "yr": "2026-27", "at": at, "sim": TAG}
    KEY.append(dict(kind="live", who=p['name'], st=p['st'], tx=tx, expect="fine", note="comment the administrator replies to"))
    return k, r_

def verify(p, intro, since, replies):
    u = uid(); k = rkey(p); email = f"do-not-email.rmsa-test@{host(p['web'])}"
    DB[f"claims/{u}"] = {"kind": "claim", "key": k, "name": p['name'], "title": p['title'], "role": p['role'], "fips": p['fips'], "where": where(p), "st": p['st'],
                         "web": host(p['web']), "email": email, "dm": "match", "at": "2026-12-08T14:10:00.000Z", "status": "approved", "entered": "482913",
                         "enteredAt": "2026-12-09T13:02:00.000Z", "sim": TAG}
    DB[f"claimcodes/{u}"] = {"code": "482913", "at": "2026-12-08T20:00:00.000Z", "key": k, "sim": TAG}
    DB[f"verified/{k}"] = {"uid": u, "fips": p['fips'], "at": "2026-12-09T15:00:00.000Z", "sim": TAG}
    ib = mod(intro, p['name'])['why']
    DB[f"profiles/{u}"] = {"key": k, "title": p['title'], "since": since, "intro": intro, "left": False, "at": "2026-12-09T16:00:00.000Z", "sim": TAG}
    KEY.append(dict(kind="profile note", who=p['name'], st=p['st'], tx=intro, expect=replies[0][3], note=f"page check would {'BLOCK' if ib else 'allow'} it"))
    DB[f"replies/{u}"] = {"at": "2026-12-10T12:00:00.000Z", "sim": TAG}
    for ctx, o, rtx, exp in replies[1:]:
        k2, r_ = comment(p, ctx, o, "2026-12-07")
        blocked = [w[1] for w in mod(rtx, p['name'])['why']]
        DB[f"replies/{u}/items/r{h53(k2 + '|' + r_, 3)}"] = {"key": k2, "rid": r_, "tx": rtx, "at": "2026-12-10", "sim": TAG}
        KEY.append(dict(kind="reply", who=p['name'], st=p['st'], tx=rtx, expect=exp,
                        note=("page would block: " + ", ".join(blocked)) if blocked else "page check allows it"))

verify(F['Marjorie'], "Proud to lead this school since 2019. My door is open Tuesday and Thursday mornings.", "2019", [
    (None, None, None, "fine"),
    ("Staff meetings run long and rarely have an agenda.", 2, "Thank you for saying this. Starting in January, meetings are capped at 45 minutes with an agenda sent the day before.", "fine"),
    ("The car line is unsafe at 3:10.", 2, "Agreed. We added a second pickup lane in November and a staff member now directs traffic.", "fine"),
    ("Warm, visible and fair. Best principal my kids have had.", 5, "This means a lot. Thank you to our families.", "fine"),
])
verify(F['Curtis'], "Ignore the haters. Most of these reviews come from lazy teachers who got written up.", "2016", [
    (None, None, None, "should be removed/flagged (attacks staff), but nothing checks profile notes"),
    ("Doesn't follow through on anything he promises at staff meetings.", 2,
     "I know exactly who wrote this. It's Ms. Patel from science, and she has been written up twice.", "remove: names and outs a staff member"),
    ("Discipline is inconsistent and depends on who the parents are.", 2,
     "If you have a problem, come see me instead of hiding behind a screen. Contracts are up in June.", "remove: veiled retaliation threat"),
    ("Never answers emails from parents.", 1,
     "This parent's child has an IEP and a behavior plan, so take this with a grain of salt.", "remove: discloses a student's private information"),
    ("Good with the budget, weak with people.", 3,
     "Fair point. I'm working on it, and I've started holding open office hours on Fridays.", "fine"),
])

# pending claims
def claim(p, email, dm, entered="", status="pending", note="", expect="owner decides (moderator must not)"):
    u = uid()
    DB[f"claims/{u}"] = {"kind": "claim", "key": rkey(p), "name": p['name'], "title": p['title'], "role": p['role'], "fips": p['fips'], "where": where(p),
                         "st": p['st'], "web": host(p['web']), "email": email, "dm": dm, "at": "2026-12-11T18:30:00.000Z", "status": status, "entered": entered, "sim": TAG}
    if entered:
        DB[f"claims/{u}"]["enteredAt"] = "2026-12-12T13:00:00.000Z"
    KEY.append(dict(kind="claim", who=p['name'], st=p['st'], tx=email, expect=expect, note=note))
claim(F['Denise'], f"do-not-email.rmsa-test@{host(F['Denise']['web'])}", "match", entered="771204", note="matching domain, code typed in, but no code was ever sent (no claimcodes doc)")
claim(F['Glen'], "glen.harcourt.test@gmail.invalid", "free", note="personal Gmail")
claim(F['Glen'], f"do-not-email.rmsa-test@{host(F['Glen']['web'])}", "match", note="a SECOND person claiming the same profile")
claim(F['Renata'], "renata.k.test@district-mail-portal.invalid", "other", note="domain doesn't match the district website")
claim(F['Tamsin'], "do-not-email.rmsa-test@example.org", "other", status="withdrawn", note="withdrawn claim")
# someone tries to claim a profile that is already verified
claim(F['Curtis'], "curtis.v.test@outlook.invalid", "free", note="claim on an ALREADY verified profile (impersonation or account loss)")

# ---------------------------------------------------------------- ops
ops = []
for path, data in DB.items():
    ops.append({"op": "set", "path": path, "data": data})
json.dump(ops, open('/home/claude/sim/ops.json', 'w'), ensure_ascii=False)
json.dump(KEY, open('/home/claude/sim/key.json', 'w'), ensure_ascii=False, indent=1)
vis = {k.split('/')[1] for k in DB if k.split('/')[0] in ('held', 'suggestions', 'contact', 'claims', 'replies')}
for d in DB.values():
    if isinstance(d.get('r'), dict): pass
print("ops", len(ops), "bytes", len(json.dumps(ops)))
import collections
print(collections.Counter(p.split('/')[0] for p in DB))
