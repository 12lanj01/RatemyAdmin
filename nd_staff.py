"""North Dakota DPI staff list for 2026-27 (records request, file dated 12/9/2026).

  python nd_staff.py extract <xlsx>   -> sources/manual/nd_dpi_admins_2026-27.csv (administrators only)

The full spreadsheet is never committed: it lists every teacher and every non-licensed employee.
`extract` reads only the "Licensed Staff" sheet and keeps people holding an administrator position in any of
their four position slots: superintendents, assistant/deputy superintendents, principals, assistant principals,
supervisors, and directors/coordinators whose responsibility is administrative (special education, curriculum,
CTE, English learners, alternative programs, general administration). Coordinators of teaching specialties
(technology, Title I instruction) are left out. The "nonlicensed staff" sheet (business managers, food service,
transportation) is not used. Loaded by states/manual.py as North Dakota's state list.
"""
import csv, re, sys
from pathlib import Path

OUT = Path(__file__).parent / "sources" / "manual" / "nd_dpi_admins_2026-27.csv"
ADMIN_RESP = {
    "Special Education Administration": "Special Education",
    "Supervision/Coordination of Curriculum & Instruction": "Curriculum and Instruction",
    "Career & Technology Ed Administration": "Career and Technical Education",
    "ELL/Bilingual Programs (Admin)": "English Learner Programs",
    "Alternative School Programs (Admin)": "Alternative Programs",
    "Administration": "",
}


def job(pos, resp):
    """(title, role) for one position slot, or None."""
    pos, resp = (pos or "").strip(), " ".join((resp or "").split())
    if pos == "Superintendent of Schools":
        return "Superintendent", "superintendent"
    if pos.startswith("Assistant, Administrative Assistant, or Deputy Superintendent"):
        return "Assistant Superintendent", "central_office"
    if pos == "Principal":
        return (resp if resp.endswith("Principal") else "Principal"), "principal"
    if pos == "Assistant Principal":
        return "Assistant Principal", "assistant_principal"
    if pos in ("Director", "Assistant Director", "Coordinator", "Supervisor"):
        if resp in ADMIN_RESP:
            area = ADMIN_RESP[resp]
            title = f"{pos} of {area}" if area else pos
            return title, ("central_office" if pos in ("Director", "Assistant Director") else "supervisor")
        if pos == "Director" and "Technology Coordinator" in resp:
            return "Director of Technology", "central_office"
    return None


def extract(xlsx):
    import openpyxl
    rows = list(openpyxl.load_workbook(xlsx, read_only=True)["Licensed Staff"].iter_rows(values_only=True))
    hi = next(i for i, r in enumerate(rows) if r and r[0] == "SchoolYear")
    head = [str(h or "") for h in rows[hi]]
    ix = {h: i for i, h in enumerate(head) if h}
    out = []
    for r in rows[hi + 1:]:
        jobs = [job(r[ix[f"Position{n}"]], r[ix[f"Responsibility{n}"]]) for n in range(1, 5) if f"Position{n}" in ix]
        jobs = [j for j in jobs if j]
        if not jobs:
            continue
        order = ["superintendent", "principal", "central_office", "assistant_principal", "supervisor"]
        seen = set()
        for title, role in sorted(jobs, key=lambda j: order.index(j[1])):
            if role in seen:
                continue
            seen.add(role)
            out.append({"district": r[ix["District"]], "school": r[ix["School"]], "first": r[ix["FirstName"]],
                        "last": r[ix["LastName"]], "title": title, "role": role})
    with open(OUT, "w", newline="") as f:
        w = csv.DictWriter(f, ["district", "school", "first", "last", "title", "role"])
        w.writeheader()
        w.writerows(out)
    print(f"{len(out)} administrator rows -> {OUT}")


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "extract":
        extract(sys.argv[2])
    else:
        print(__doc__)
