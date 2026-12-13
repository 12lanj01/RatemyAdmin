"""Dry run of a state loader: loads it into a throwaway copy of rma.sqlite and prints what would change.
Nothing is saved or pushed.

  python states/probe12.py SC
"""
import random, shutil, sqlite3, sys, tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import adapters  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
states = (sys.argv[1] if len(sys.argv) > 1 else "SC").upper().split(",")
adapters.register_auto()


def coverage(con, st):
    q = """select count(distinct o.id), count(distinct case when a.id is not null then o.id end)
           from orgs o left join admins a on a.org_id=o.id where o.state=? and o.kind=?"""
    return {k: con.execute(q, (st, k)).fetchone() for k in ("school", "district")}


sys.path.insert(0, str(ROOT))
import audit  # noqa: E402


def flags_by_state(db):
    f, orgs, rows = audit.audit(sqlite3.connect(db))
    out = {}
    for i, reason in f.items():
        st = orgs[rows[i]["org_id"]]["state"]
        out.setdefault(st, {}).setdefault(reason, 0)
        out[st][reason] += 1
    return out


tmp = Path(tempfile.mkdtemp()) / "rma.sqlite"
shutil.copy(ROOT / "rma.sqlite", tmp)
before = {st: coverage(sqlite3.connect(tmp), st) for st in states}
flags_before = flags_by_state(tmp)
report = adapters.load([k for k in adapters.ADAPTERS if k[:2] in states], db=tmp)
con = sqlite3.connect(tmp)
flags_after = flags_by_state(tmp)
for st in states:
    print(f"\n===== AUDIT {st}: flagged before {flags_before.get(st, {})}  after {flags_after.get(st, {})}")
    for r in con.execute("""select o.name, a.name, a.title, a.role from admins a join orgs o on o.id=a.org_id where o.state=? and a.source='state'
                            and (o.name like 'Eagle Butte%' or o.name like 'Avon%' or o.name like 'Prague%' or o.name like 'Anderson County%'
                                 or o.name like 'Rock Creek%' or o.name like 'Shelburne%' or o.name like 'David City%' or o.name like 'Albuquerque%')
                            order by o.name""", (st,)):
        print("   watch:", " | ".join(str(x) for x in r))
    after = coverage(con, st)
    print(f"\n===== DRY RUN {st}: {report}")
    for k in ("school", "district"):
        (n, b), (_, a) = before[st][k], after[k]
        print(f"  {k}s with at least one administrator: {b} -> {a} of {n}")
    rows = con.execute("""select o.name, o.city, a.name, a.title from admins a join orgs o on o.id=a.org_id
                          where o.state=? and a.source='state'""", (st,)).fetchall()
    random.seed(7)
    print(f"  {len(rows)} state-directory rows; random sample:")
    for r in random.sample(rows, min(25, len(rows))):
        print("   ", " | ".join(str(x) for x in r))
    dupes = con.execute("""select o.name, group_concat(a.name || ' [' || a.source || ']', '; ') from admins a join orgs o on o.id=a.org_id
                           where o.state=? and a.role in ('principal','superintendent') group by a.org_id, a.role
                           having count(*) > 1 limit 15""", (st,)).fetchall()
    print("  places that would show two people in the same top role (state file vs. earlier website crawl):")
    for d in dupes:
        print("   ", d[0], "->", d[1])
