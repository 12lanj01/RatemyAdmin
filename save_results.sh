#!/usr/bin/env bash
# Commit and push a job's results. If someone else pushed first, take their commit, fold this run's database
# rows into theirs, rebuild the generated files from the merged database, and push again.
#   bash save_results.sh "commit message"
set -u
msg="$1"
gen="rma.sqlite out/admins.json out/domains.json site/data out/changes.md out/spotcheck.md out/accuracy_audit.csv out/accuracy_history.csv"
add() { for f in $gen; do [ -e "$f" ] && git add "$f"; done; }   # the two reports exist only after some runs
add
git diff --cached --quiet && { echo "nothing to save"; exit 0; }
git commit -q -m "$msg"
for try in 1 2 3; do
  git fetch -q origin main
  if git rebase -q origin/main 2>/dev/null; then git push -q origin HEAD:main && { echo "saved"; exit 0; }; continue; fi
  git rebase --abort
  echo "someone else saved first: merging this run's database into theirs (try $try)"
  cp rma.sqlite /tmp/ours.sqlite
  # this run's own files besides the generated ones (an AI run's sources/agent/*.json, its review list): keep them
  extra=$(git diff --name-only --diff-filter=AM "$(git merge-base origin/main HEAD)" HEAD -- . $(for f in $gen; do printf " :!%s" "$f"; done))
  rm -rf /tmp/extra && mkdir -p /tmp/extra
  [ -n "$extra" ] && tar -cf /tmp/extra/x.tar $extra
  git reset -q --hard origin/main
  [ -n "$extra" ] && tar -xf /tmp/extra/x.tar && git add $extra
  python merge_db.py /tmp/ours.sqlite rma.sqlite
  python rma.py export --out out && python build_site_data.py out/admins.json site/data && python build_search.py || exit 1
  add
  git diff --cached --quiet && { echo "nothing new after merging"; exit 0; }
  git commit -q -m "$msg (merged)"
  git push -q origin HEAD:main && { echo "saved after merging"; exit 0; }
done
echo "could not save after 3 tries"; exit 1
