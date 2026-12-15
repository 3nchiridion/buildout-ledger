#!/usr/bin/env bash
# Publishes one AI ledger run after the agent has edited ai/raw/. Deterministic: no model judgment happens here.
#   rebuild -> validate -> merge rule (ai/tools/classify_change.py) -> harness gate -> branch + pull request
#   -> squash-merge only when the merge rule says AUTO and the gate says PASS (daily runs only).
# Anything else stays open as a draft pull request labeled needs-derek. Weekly runs never merge.
# Uses only `git` and `gh api` (REST), so it runs the same in GitHub Actions, a scheduled task or on a Mac.
#
# Usage: ai/tools/publish_run.sh daily|weekly YYYY-MM-DD
set -euo pipefail
MODE="$1"; DAY="$2"
REPO="${GITHUB_REPOSITORY:-3nchiridion/buildout-ledger}"
H=tokenization/harness.py.txt
OUT="${RUNNER_TEMP:-/tmp}/ai-publish"; mkdir -p "$OUT"
case "$MODE" in daily|weekly) ;; *) echo "mode must be daily or weekly"; exit 2;; esac

git fetch -q origin main
python3 "$H" --raw ai/raw build --asof "$DAY" --run-id "run-$DAY" --out ai/ledger.json
python3 "$H" validate ai/ledger.json

BR="${MODE}-ai/${DAY}"
git checkout -q -B "$BR"
git add ai/raw ai/ledger.json ai/collect/processed.json 2>/dev/null || true
if git diff --cached --quiet; then echo "Nothing to publish for $DAY."; exit 0; fi
git -c user.name="${GIT_AUTHOR_NAME:-buildoutledger-run}" -c user.email="${GIT_AUTHOR_EMAIL:-41898282+github-actions[bot]@users.noreply.github.com}" \
  commit -q -m "AI ledger ${MODE} run ${DAY}"

set +e
python3 ai/tools/classify_change.py --base origin/main --head HEAD --json "$OUT/classify.json" > "$OUT/classify.txt"; C=$?
git show origin/main:ai/ledger.json > "$OUT/live.json"
python3 "$H" gate --live "$OUT/live.json" --new ai/ledger.json > "$OUT/gate.txt"; G=$?
set -e
cat "$OUT/classify.txt" "$OUT/gate.txt"

AUTO=0; [ "$MODE" = daily ] && [ $C -eq 0 ] && [ $G -eq 0 ] && AUTO=1
git push -q -f origin "HEAD:refs/heads/$BR"

TITLE="AI ledger ${MODE} run ${DAY}"
{
  if [ $AUTO -eq 1 ]; then echo "Sourced events on entities already on the map. The merge rule and the gate both pass, so this merges on its own."
  elif [ "$MODE" = weekly ]; then echo "Weekly map pass: proposed structural changes. Nothing here merges until Derek does."
  else echo "Held for Derek: the merge rule or the gate found something that waits for him."; fi
  echo; echo '```'; cat "$OUT/classify.txt"; echo; echo "Harness gate:"; cat "$OUT/gate.txt"; echo '```'
  [ -f "${RUNNER_TEMP:-/tmp}/ai-run-notes.md" ] && { echo; cat "${RUNNER_TEMP:-/tmp}/ai-run-notes.md"; }
} > "$OUT/body.md"

DRAFT=true; [ $AUTO -eq 1 ] && DRAFT=false
NUM=$(gh api "repos/$REPO/pulls?head=${REPO%%/*}:$BR&state=open" --jq '.[0].number // empty')
if [ -z "$NUM" ]; then
  NUM=$(gh api -X POST "repos/$REPO/pulls" -f title="$TITLE" -f head="$BR" -f base=main -F draft=$DRAFT -F body=@"$OUT/body.md" --jq .number)
else
  gh api -X PATCH "repos/$REPO/pulls/$NUM" -F body=@"$OUT/body.md" >/dev/null
fi
echo "Pull request #$NUM"
if [ $AUTO -eq 1 ]; then
  gh api -X PUT "repos/$REPO/pulls/$NUM/merge" -f merge_method=squash -f commit_title="$TITLE (#$NUM)" >/dev/null
  echo "Merged #$NUM."
else
  gh api -X POST "repos/$REPO/issues/$NUM/labels" -f "labels[]=needs-derek" >/dev/null || true
  echo "Left open for Derek: #$NUM."
fi
