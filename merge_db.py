"""Fold one rma.sqlite into another, so a long crawl's results survive someone else committing first.
  python merge_db.py OURS.sqlite INTO.sqlite
Organisations and pages take whichever copy was crawled more recently; administrators are added when missing.
State-directory rows: for each state list (source_url), whichever copy loaded that list more recently wins, so a
states run that saves after someone else (e.g. the AI reader) still keeps the lists it just loaded."""
import sqlite3, sys

ours, into = sys.argv[1], sys.argv[2]
c = sqlite3.connect(into)
c.execute("attach ? as o", (ours,))
before = c.execute("select count(*) from admins").fetchone()[0]
# organisations: new ones, and newer crawl status for known ones
c.execute("insert or ignore into orgs select * from o.orgs")
c.execute("""update orgs set website = coalesce((select x.website from o.orgs x where x.id = orgs.id), website),
               crawled_at = (select x.crawled_at from o.orgs x where x.id = orgs.id),
               status = (select x.status from o.orgs x where x.id = orgs.id)
             where id in (select x.id from o.orgs x join orgs y on y.id = x.id where coalesce(x.crawled_at, 0) > coalesce(y.crawled_at, 0))""")
# visit stamps of the supervisor pass and the AI pass: the later visit wins (otherwise a merged save
# forgets which districts an AI run already read, and the next run pays to read them again)
for col in ("sup_at", "ai_at"):
    for db_ in ("main", "o"):
        try:
            c.execute(f"alter table {db_}.orgs add column {col} real")
        except sqlite3.OperationalError:
            pass
    c.execute(f"""update orgs set {col} = (select x.{col} from o.orgs x where x.id = orgs.id)
                 where exists (select 1 from o.orgs x where x.id = orgs.id and coalesce(x.{col}, 0) > coalesce(orgs.{col}, 0))""")
# pages: newer fetch wins
c.execute("""insert or replace into pages select x.* from o.pages x left join pages y on y.url = x.url
             where y.url is null or coalesce(x.fetched_at, 0) > coalesce(y.fetched_at, 0)""")
# administrators found by crawling (not state lists) that upstream doesn't have yet
c.execute("""insert or ignore into admins (org_id, name, title, role, email_domain, source_url, found_at, source)
             select org_id, name, title, role, email_domain, source_url, found_at, coalesce(source, 'scrape')
             from o.admins where coalesce(source, 'scrape') != 'state'""")
# state lists: per list address, the copy that loaded it more recently replaces the other's rows for that list
newer = [u for (u,) in c.execute("""select x.source_url from o.admins x where x.source = 'state' group by x.source_url
                                     having max(x.found_at) > coalesce((select max(y.found_at) from admins y
                                                where y.source = 'state' and y.source_url = x.source_url), 0)""")]
for u in newer:
    c.execute("delete from admins where source = 'state' and source_url = ?", (u,))
    c.execute("""insert or ignore into admins (org_id, name, title, role, email_domain, source_url, found_at, source)
                 select org_id, name, title, role, email_domain, source_url, found_at, source
                 from o.admins where source = 'state' and source_url = ?""", (u,))
if newer:
    print(f"merged: {len(newer)} state lists taken from this run (loaded more recently)")
# re-check results: the later look at a person wins (confirmed again, or found gone)
for db_ in ("main", "o"):
    for col in ("seen_at", "gone_at"):
        try:
            c.execute(f"alter table {db_}.admins add column {col} real")
        except sqlite3.OperationalError:
            pass
M = "x.org_id = admins.org_id and x.name = admins.name and x.role = admins.role"
# ours found them gone after upstream last confirmed them -> gone
c.execute(f"""update admins set gone_at = (select max(x.gone_at) from o.admins x where {M})
             where exists (select 1 from o.admins x where {M} and x.gone_at > coalesce(admins.seen_at, 0))""")
# ours confirmed them after upstream marked them gone -> back
c.execute(f"""update admins set gone_at = null
             where gone_at is not null and exists (select 1 from o.admins x where {M} and x.seen_at > admins.gone_at)""")
c.execute(f"""update admins set seen_at = (select max(x.seen_at) from o.admins x where {M})
             where exists (select 1 from o.admins x where {M} and x.seen_at > coalesce(admins.seen_at, 0))""")
# spot-check results
if c.execute("select 1 from o.sqlite_master where name='checks'").fetchone():
    c.execute("create table if not exists checks as select * from o.checks where 0")
    c.execute("insert into checks select * from o.checks except select * from checks")
c.commit()
after = c.execute("select count(*) from admins").fetchone()[0]
print(f"merged: {after - before} administrators added")
