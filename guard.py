"""Change guard: compares a new export with the last one before it replaces it.

Called by `rma.py export`. For each state it counts who was added and removed and lists superintendent changes.
If a state suddenly loses a large share of its people (a state file that came back broken, a site redesign the
crawler can't read), the state's previous listings are kept and the change is reported instead of published.
To accept a big drop on purpose (a cleanup you made), run the export with RMA_ACCEPT_DROP=TX,PA (or =all).

Writes out/changes.md, and adds it to the GitHub job summary when running in Actions.
"""
import collections, json, os, time
from pathlib import Path

DROP_SHARE, DROP_MIN = 0.15, 50          # hold a state that loses more than 15% and at least 50 people
SUPT_SHARE, SUPT_MIN = 0.20, 10          # ...or whose superintendents change by more than 20% (and at least 10)


def _key(r):
    return r.get("id") or f"{r['state']}|{r['districtId']}|{r['name']}|{r['role']}"


def guard(admins, prev_path):
    """Returns the admins list to publish (with held states restored) and writes the change report."""
    try:
        prev = json.loads(Path(prev_path).read_text())
    except Exception:
        return admins                       # first export, or unreadable: nothing to compare with
    accept = {s.strip().upper() for s in os.environ.get("RMA_ACCEPT_DROP", "").split(",") if s.strip()}
    old_by, new_by = collections.defaultdict(dict), collections.defaultdict(dict)
    for r in prev:
        old_by[r["state"]][_key(r)] = r
    for r in admins:
        new_by[r["state"]][_key(r)] = r
    lines, held, table = [], [], []
    for st in sorted(set(old_by) | set(new_by)):
        old, new = old_by.get(st, {}), new_by.get(st, {})
        added, removed = new.keys() - old.keys(), old.keys() - new.keys()
        sup_old = {(r["districtId"], r["name"].lower()) for r in old.values() if r["role"] == "superintendent" and not r.get("school")}
        sup_new = {(r["districtId"], r["name"].lower()) for r in new.values() if r["role"] == "superintendent" and not r.get("school")}
        sup_changed = len(sup_old - sup_new)
        drop = len(old) - len(new)
        big = (drop >= DROP_MIN and drop > DROP_SHARE * len(old)) or \
              (sup_changed >= SUPT_MIN and sup_changed > SUPT_SHARE * max(len(sup_old), 1))
        if big and not (accept & {st, "ALL"}):
            held.append((st, len(old), len(new), sup_changed))
            new_by[st] = old
            continue
        if added or removed:
            table.append(f"| {st} | {len(old)} | {len(new)} | +{len(added)} | -{len(removed)} | {sup_changed} |")
        for did, name in sorted(sup_old - sup_new)[:15]:
            repl = sorted(n for d, n in sup_new - sup_old if d == did)
            dname = next((r["district"] for r in old.values() if r["districtId"] == did), did)
            lines.append(f"- {st} {dname}: {name} → {', '.join(repl) if repl else '(none listed)'}")
    out = [f"# Changes in this export ({time.strftime('%Y-%m-%d %H:%M')})", ""]
    if held:
        out += ["## Held back (previous listings kept)", "",
                "These states changed too much at once, which usually means a broken source rather than real turnover.",
                "Check the source; if the change is real, rerun the export with RMA_ACCEPT_DROP=<state>.", ""]
        out += [f"- {st}: {o} → {n} people, {s} superintendents changed" for st, o, n, s in held] + [""]
    out += ["## By state", "", "| State | Before | After | Added | Removed | Superintendents changed |", "|---|---|---|---|---|---|"]
    out += table or ["| (no changes) | | | | | |"]
    if lines:
        out += ["", "## Superintendent changes (up to 15 per state)", ""] + lines
    report = "\n".join(out) + "\n"
    Path(prev_path).with_name("changes.md").write_text(report)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write(report)
    print(f"change guard: {len(held)} state(s) held back" + (": " + ", ".join(h[0] for h in held) if held else ""))
    return [r for st in sorted(new_by) for r in new_by[st].values()]
