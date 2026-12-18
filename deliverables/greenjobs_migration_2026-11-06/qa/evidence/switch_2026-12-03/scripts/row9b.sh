CODEF=/tmp/claude-0/-home-user-deb-antigravity-claude-workspace/9da29110-a80f-5feb-a8cd-3a12cf725a73/scratchpad/strat_code.txt
GJ=execution/gtm_client_workflows/greenjobs_redesign
# Two trees (panel round 2 R01). $MAIN = the release checkout: rows 1, 2, 3b, 8, 8b and any rollback run there after
# `git checkout <A>` / `<B>` (release.py --execute needs HEAD = the sha). $DATA = a worktree of origin/main: rows 5, 6, 9b,
# 9c run there (B3 lacks ops/d1_dump_to_sqlite.py and has an older export config and runbook; read THIS file from $DATA).
# Not the other way round: the repo's redteam hook refuses release.py (even check-config) from any tree other than the
# tracked workspace (tested 2 Dec 23:30 on a .tmp worktree and on one outside the repo). Ledger + build token stay in $MAIN.
MAIN=$(cd "$(git rev-parse --path-format=absolute --git-common-dir)/.." && pwd); DATA=$MAIN/.tmp/gj_data
# cloud sessions carry GREENJOBS_CF_TOKEN (+ backup _B), not GREENJOBS_PROD_*: release.py reads the PROD names
# (environments.json production), so set them from the session token when unset. GreenJobs' account id is not a secret.
export GREENJOBS_PROD_CLOUDFLARE_API_TOKEN="${GREENJOBS_PROD_CLOUDFLARE_API_TOKEN:-${GREENJOBS_CF_TOKEN:-$GREENJOBS_CF_TOKEN_B}}"
export GREENJOBS_PROD_CLOUDFLARE_ACCOUNT_ID="${GREENJOBS_PROD_CLOUDFLARE_ACCOUNT_ID:-6b0991735e0b119bf486ac8a99291402}"
[ -n "$GREENJOBS_PROD_CLOUDFLARE_API_TOKEN" ] || echo "STOP: no Cloudflare token in GREENJOBS_PROD_*, GREENJOBS_CF_TOKEN or _B"
export CLOUDFLARE_API_TOKEN="$GREENJOBS_PROD_CLOUDFLARE_API_TOKEN" CLOUDFLARE_ACCOUNT_ID="$GREENJOBS_PROD_CLOUDFLARE_ACCOUNT_ID"
WR="npx --no-install --prefix=$GJ/platform_worker wrangler"     # pinned copy: run `npm ci` in $GJ/platform_worker once
WCFG="--config $GJ/platform_worker/wrangler.toml --env production"
LEDGER=$MAIN/.tmp/greenjobs_release/production
CF=https://api.cloudflare.com/client/v4; H="Authorization: Bearer $CLOUDFLARE_API_TOKEN"
doh()  { curl -fsS -H 'accept: application/dns-json' "https://cloudflare-dns.com/dns-query?name=$2&type=$1" | jq -r '.Answer[]?.data'; }
doh8() { curl -fsS "https://dns.google/resolve?name=$2&type=$1" | jq -r '.Answer[]?.data'; }
# BUILD_TOKEN (panel F11): the value lives in the cloud environment secret GREENJOBS_PROD_BUILD_TOKEN (same pattern as the
# session's GREENJOBS_STAGING_BUILD_TOKEN; name per deploy/ENVIRONMENTS.md and greenjobs_promote.yml). Row 3 puts it on the
# Worker; the smoke (row 8) and the section 3 item 2 count check read it here. No operator step (operator 2 Dec: we do it):
# unset -> reuse the session file, else generate once and keep it (0600, gitignored .tmp, never printed). Container lost
# after row 3 -> generate a new one and re-put it on the Worker (row 3's put command): builds read it only from the secret.
BT_FILE=$MAIN/.tmp/greenjobs_release/prod_build_token; mkdir -p $MAIN/.tmp/greenjobs_release
[ -n "$GREENJOBS_PROD_BUILD_TOKEN" ] || { [ -s "$BT_FILE" ] || (umask 077; python3 -c 'import secrets; print(secrets.token_urlsafe(48), end="")' > "$BT_FILE"); export GREENJOBS_PROD_BUILD_TOKEN="$(cat "$BT_FILE")"; }
export GREENJOBS_SMOKE_BUILD_TOKEN="$GREENJOBS_PROD_BUILD_TOKEN"
# r2keep FILE NAME (panel F05): the production ledger is container-local; copy each file to R2 right after it is written,
# read it back, compare bytes. release_ledger_r2.py push refuses non-staging records, so this uses its put/get commands.
r2keep() { local k=greenjobs-backups/release/$2; $WR r2 object put $k --file $1 --remote && $WR r2 object get $k --file $1.r2 --remote && cmp -s $1 $1.r2 && rm -f $1.r2 && echo "ok: $1 -> r2://$k" || echo "FAIL r2keep $1 (re-run)"; }
# restore after a container loss: $WR r2 object get greenjobs-backups/release/<NAME> --file $LEDGER/<file> --remote
A=7f0e452585a86c6dc13e3657298403b1c3018321; B=1d5fd927858ab7e8a506b694655cadb756431a39; B2=d6cde833643c6ca5a01526eaab9895fcf03a67eb
source /tmp/claude-0/-home-user-deb-antigravity-claude-workspace/9da29110-a80f-5feb-a8cd-3a12cf725a73/scratchpad/strat.env
R=$GJ_RUN_DIR; D=$(date -u +%F)   # the import's as-of = today (UTC)
P=strategies_export/cutoff_$D; T0=2026-11-27   # T0: the archive's last day; the delta re-pulls from there (upserts)
cp deliverables/greenjobs_migration_2026-11-06/build/import/candidate_config_2026-11-30.json $R/candidate_config.json
mkdir -p $R/cvs/ie $R/cvs/uk
pids=(); names=()
bg() { local n=$1; shift; "$@" > "$R/$n.log" 2>&1 & pids+=($!); names+=("$n"); }
sq() { local n=$1; shift; "$@" > "$R/$n.log" 2>&1 || { echo "FAIL $n exit $? (see $R/$n.log)"; SQBAD=1; }; }  # serial: reconciles (15 GB container, T-1 2 Dec)
waitall() { local bad=${SQBAD:-0} i rc; SQBAD=0; for i in "${!pids[@]}"; do wait "${pids[$i]}" && continue; rc=$?
  echo "FAIL ${names[$i]} exit $rc (see $R/${names[$i]}.log)"; bad=1; done; pids=(); names=(); return $bad; }
acct() { echo --registration-csv $R/$1_registration.csv --profiles-csv $R/$1_profiles.csv --alerts-csv $R/$1_alerts.csv --recruiters-csv $R/$1_recruiters.csv; }

cutoff() {  # 08:15, done before 08:45 ('Members profile' is refused 08:45-17:00 UTC): profiles first, then the rest
okx() { "$@"; local r=$?; [ $r -eq 0 ] || [ $r -eq 4 ]; }  # bot exit 4 = totals unbalanced (a delta never matches the all-time counters); the assembler checks every file
okx python3 $GJ/strategies_export_bot.py --live --sites ie,uk --reports profiles --delta-since $T0 --until $D --pull-id cutoff --accept-no-total --r2 --r2-prefix $P || { echo "cut-off export (profiles) failed"; return 1; }
okx python3 $GJ/strategies_export_bot.py --live --sites ie,uk --reports recruiters,candidates,jobs,applications,alerts --delta-since $T0 --until $D --pull-id cutoff --accept-no-total --r2 --r2-prefix $P || { echo "cut-off export failed"; return 1; }
python3 $GJ/ops/assemble_import_inputs.py --prefix $P --out-dir $R --execute || { echo "cut-off inputs incomplete"; return 1; }; }

row5() {  # functions return instead of exit: an exit would end the dpa_guard shell and delete $R
# generate all SQL in parallel (10 importer runs), stop on any non-zero exit
for S in ie uk; do
  UKJ=(); [ $S = ie ] && UKJ=(--uk-jobs-csv $R/uk_jobs.csv)
  bg ${S}_accounts python3 $GJ/accounts_import.py --site $S $(acct $S) --cv-dir $R/cvs --as-of $D --emit-sql $R/${S}_accounts.sql --cv-manifest-out $R/${S}_cv_upload.json
  bg ${S}_candidates python3 $GJ/strategies_import.py --site $S --report candidates --csv $R/${S}_registration.csv --candidate-config $R/candidate_config.json --allow-low-yield --as-of $D --emit-sql $R/${S}_candidates.sql
  bg ${S}_profiles python3 $GJ/strategies_import.py --site $S --report profiles --csv $R/${S}_profiles.csv --candidates-csv $R/${S}_registration.csv --candidate-config $R/candidate_config.json --allow-low-yield --as-of $D --emit-sql $R/${S}_profiles.sql
  bg ${S}_jobs python3 $GJ/strategies_import.py --site $S --report jobs --csv $R/${S}_jobs.csv "${UKJ[@]}" --as-of $D --emit-sql $R/${S}_jobs.sql --max-reject-rate 0.05
  bg ${S}_applications python3 $GJ/strategies_import.py --site $S --report applications --csv $R/${S}_applications.csv --jobs-csv $R/${S}_jobs.csv --as-of $D --emit-sql $R/${S}_applications.sql --max-reject-rate 0.05
done
waitall || { echo "row 5: importer failed, nothing applied"; return 1; }
# apply serially (accounts first, then candidate config 3.1, then jobs, then applications)
for f in ie_accounts uk_accounts ie_candidates uk_candidates ie_profiles uk_profiles ie_jobs uk_jobs ie_applications uk_applications; do
  $WR d1 execute greenjobs --remote --file $R/$f.sql --yes $WCFG || [ ! -f $R/$f.sql ] || { echo "row 5: d1 execute $f failed"; return 1; }  # an importer that kept 0 rows writes no SQL file
done
echo "row 5: done"; }  # then upload each CV in $R/<site>_cv_upload.json to R2 as in §1 T-1 (none until the CVs arrive)

row6() {  # one export, then the 4 reconciles in parallel (>= 16 GB RAM: each loads the dump into SQLite)
$WR d1 export greenjobs --remote --output $R/d1.sql $WCFG || return 1
python3 $GJ/ops/d1_dump_to_sqlite.py $R/d1.sql $R/d1.sqlite || return 1  # T-1 2 Dec: --d1-dump loads the dump in RAM and is killed on a 15 GB container
# $R/cv_<site>.json: the staff CV manifest as in §1 T-1; when no CV file was imported: echo '{"cvs":[]}' > $R/cv_<site>.json
for S in ie uk; do
  UKJ=(); [ $S = ie ] && UKJ=(--uk-jobs-csv $R/uk_jobs.csv)
  sq recon_accounts_$S python3 $GJ/reconcile_accounts.py --site $S $(acct $S) --cv-dir $R/cvs --cv-manifest $R/cv_$S.json --d1-sqlite $R/d1.sqlite --as-of $D --accept-recovery-reason cv_not_in_export --accept-recovery-reason email_absent --accept-recovery-reason email_invalid --out $R/recon_$S.json
  sq recon_jobs_$S python3 $GJ/reconcile_jobs.py --site $S --jobs-csv $R/${S}_jobs.csv --applications-csv $R/${S}_applications.csv "${UKJ[@]}" --d1-sqlite $R/d1.sqlite --as-of $D --max-explained 0 --out $R/recon_jobs_$S.json
done
waitall && echo "row 6: all 4 exit 0" || { echo "row 6: RED: fix forward; the flip goes ahead by 12:30 regardless (approvals item 7)"; return 1; }; }
D=2026-12-03   # pinned (panel 2 Dec): a Fri 4 Dec re-run must reuse Thursday's prefixes; Strategies access after 3 Dec is NOT confirmed (§2 hard stop)
P=strategies_export/cutoff_$D   # re-pinned AFTER D (panel round 2 R05): the pasted rows 5-6 definitions computed P from today's date
C=strategies_export/catchup_$D
X="python3 $GJ/strategies_export_bot.py --live --via-origin --accept-no-total --until $D --r2"
okx() { "$@"; local r=$?; [ $r -eq 0 ] || [ $r -eq 4 ]; }
pull_site() { local S=$1 JM=12; [ "$1" = uk ] && JM=3   # one chain per site = one login at a time; UK jobs in quarters as 27 Nov
  okx $X --sites $S --reports applications,alerts --delta-since $T0 --r2-prefix $C/${S}_today &&
  okx $X --sites $S --reports recruiters,candidates --since 2005-01-01 --months 12 --r2-prefix $C/${S}_ids &&
  okx $X --sites $S --reports jobs --since 2005-01-01 --months $JM --r2-prefix $C/${S}_jobs; }
CU=(--prefix $C/ie_today --prefix $C/ie_ids --prefix $C/ie_jobs --prefix $C/uk_today --prefix $C/uk_ids --prefix $C/uk_jobs)
BASE=(--changed-since strategies_export --changed-since $P)   # EVERY pull imported so far (archive + Wed delta, 08:15)
applycu() { local f; for f in "$@"; do   # serial, accounts first; an importer that kept 0 rows wrote no file
  [ -f $R/$f.sql ] || { echo "$f: no changed rows"; continue; }
  $WR d1 execute greenjobs --remote --file $R/$f.sql --yes $WCFG || { echo "d1 execute $f failed"; return 1; }; done; }

row9b() {  # after row 7 + 10 min
python3 $GJ/ops/assemble_import_inputs.py --prefix strategies_export/delta_2026-12-02 --reports profiles --out-dir $R --execute || return 1   # 08:15 profiles for acct
bg pull_ie pull_site ie; bg pull_uk pull_site uk
waitall || { echo "9b: export failed (see $R/pull_*.log); re-run row9b (done windows are skipped)"; return 1; }
python3 $GJ/ops/assemble_import_inputs.py "${CU[@]}" "${BASE[@]}" --reports recruiters,candidates,jobs,applications,alerts --suffix _cu --out-dir $R --execute || return 1
for S in ie uk; do   # --max-reject-rate 0.25: the changed set is small, a few of the ~0.4% too_long rows can tip 0.05; every refused row is kept verbatim and listed
  UKJ=(); [ $S = ie ] && UKJ=(--uk-jobs-csv $R/uk_jobs_cu_full.csv)
  bg cu_${S}_accounts python3 $GJ/accounts_import.py --site $S --registration-csv $R/${S}_registration_cu.csv --profiles-csv $R/${S}_profiles.csv --alerts-csv $R/${S}_alerts_cu.csv --recruiters-csv $R/${S}_recruiters_cu.csv --cv-dir $R/cvs --as-of $D --emit-sql $R/${S}_accounts_cu.sql --cv-manifest-out $R/${S}_cv_upload_cu.json
  bg cu_${S}_candidates python3 $GJ/strategies_import.py --site $S --report candidates --csv $R/${S}_registration_cu.csv --candidate-config $R/candidate_config.json --allow-low-yield --as-of $D --emit-sql $R/${S}_candidates_cu.sql
  bg cu_${S}_jobs python3 $GJ/strategies_import.py --site $S --report jobs --csv $R/${S}_jobs_cu.csv "${UKJ[@]}" --as-of $D --emit-sql $R/${S}_jobs_cu.sql --max-reject-rate 0.25
  bg cu_${S}_applications python3 $GJ/strategies_import.py --site $S --report applications --csv $R/${S}_applications_cu.csv --jobs-csv $R/${S}_jobs_cu_full.csv --as-of $D --emit-sql $R/${S}_applications_cu.sql --max-reject-rate 0.25
done
waitall || { echo "9b: importer failed, nothing applied"; return 1; }
applycu ie_accounts_cu uk_accounts_cu ie_candidates_cu uk_candidates_cu ie_jobs_cu uk_jobs_cu ie_applications_cu uk_applications_cu || return 1
echo "9b: applied; its export + reconciles run in row9c after 17:00 (panel 2 Dec: a D1 export blocks the live DB, so none on launch morning)"; }

echo "{\"cvs\":[]}" > $R/cv_ie.json; echo "{\"cvs\":[]}" > $R/cv_uk.json
row9b; echo "ROW9B rc=$?"
mkdir -p /tmp/claude-0/-home-user-deb-antigravity-claude-workspace/9da29110-a80f-5feb-a8cd-3a12cf725a73/scratchpad/r9b; cp $R/*.log /tmp/claude-0/-home-user-deb-antigravity-claude-workspace/9da29110-a80f-5feb-a8cd-3a12cf725a73/scratchpad/r9b/ 2>/dev/null
