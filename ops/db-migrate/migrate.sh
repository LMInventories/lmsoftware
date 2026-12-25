#!/bin/bash
# One-off: copy the old (US) Postgres into the new (EU) Postgres, inside Railway's private network,
# then print per-table row counts for both so they can be compared. Never writes to the old database.
# Needs OLD_URL and NEW_URL (Railway variable references). Safe to re-run: the restore drops existing objects first.
set -u
if [ -z "${OLD_URL:-}" ] || [ -z "${NEW_URL:-}" ]; then
  echo "[mig] OLD_URL / NEW_URL not set yet - waiting"; sleep 86400; exit 0
fi
# Railway variable values can carry stray whitespace/newlines; connection strings must not.
OLD_URL=$(printf %s "$OLD_URL" | tr -d '[:space:]')
NEW_URL=$(printf %s "$NEW_URL" | tr -d '[:space:]')
echo "[mig] old host: $(printf %s "$OLD_URL" | sed -E 's#^[a-z]+://[^@]*@([^/:]+).*#\1#')  new host: $(printf %s "$NEW_URL" | sed -E 's#^[a-z]+://[^@]*@([^/:]+).*#\1#')"
counts() {
  psql "$1" -At -c "SELECT quote_ident(schemaname)||'.'||quote_ident(tablename) FROM pg_tables WHERE schemaname NOT IN ('pg_catalog','information_schema') ORDER BY 1" \
  | while read -r t; do echo "$t $(psql "$1" -At -c "select count(*) from $t")"; done
}
echo "[mig] start $(date -u +%FT%TZ)"
echo "[mig] checking connections"
psql "$OLD_URL" -At -c "select 'old ok', current_database(), pg_size_pretty(pg_database_size(current_database()))" || { echo "[mig] FAILED: cannot reach old DB"; sleep 86400; exit 1; }
psql "$NEW_URL" -At -c "select 'new ok', current_database()" || { echo "[mig] FAILED: cannot reach new DB"; sleep 86400; exit 1; }
echo "[mig] old counts (before)"; counts "$OLD_URL" > /tmp/old_before.txt; cat /tmp/old_before.txt
echo "[mig] dump start $(date -u +%FT%TZ)"
pg_dump -Fc --no-owner --no-privileges "$OLD_URL" -f /tmp/lm.dump || { echo "[mig] FAILED: dump"; sleep 86400; exit 1; }
ls -l /tmp/lm.dump
echo "[mig] restore start $(date -u +%FT%TZ)"
pg_restore --no-owner --no-privileges --clean --if-exists --exit-on-error -d "$NEW_URL" /tmp/lm.dump || { echo "[mig] FAILED: restore"; sleep 86400; exit 1; }
echo "[mig] restore done $(date -u +%FT%TZ)"
counts "$NEW_URL" > /tmp/new_after.txt
counts "$OLD_URL" > /tmp/old_after.txt
if diff -q /tmp/old_after.txt /tmp/new_after.txt >/dev/null; then echo "[mig] RESULT: COUNTS MATCH"; else echo "[mig] RESULT: COUNTS DIFFER"; diff /tmp/old_after.txt /tmp/new_after.txt; fi
echo "[mig] new counts"; cat /tmp/new_after.txt
echo "[mig] end $(date -u +%FT%TZ)"
sleep 86400
