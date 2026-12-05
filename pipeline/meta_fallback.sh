#!/usr/bin/env bash
# Run the Meta Graph API fallback in GitHub Actions and print its RESULT line (JSON).
# Usage: bash pipeline/meta_fallback.sh check | bash pipeline/meta_fallback.sh publish <id> <instagram|facebook>
set -euo pipefail
R=arif8972/faceless-shorts-autopilot
MODE=$1; ID=${2:-}; PLAT=${3:-}
since=$(date -u +%Y-%m-%dT%H:%M:%SZ)
gh api -X POST repos/$R/actions/workflows/meta-publish.yml/dispatches -f ref=main \
  -f "inputs[mode]=$MODE" -f "inputs[id]=$ID" -f "inputs[platform]=$PLAT" >/dev/null
run=""
for i in $(seq 1 20); do
  sleep 6
  run=$(gh api "repos/$R/actions/workflows/meta-publish.yml/runs?per_page=5&event=workflow_dispatch" \
        --jq "[.workflow_runs[]|select(.created_at>=\"$since\")][-1].id // empty")
  [ -n "$run" ] && break
done
[ -z "$run" ] && { echo 'RESULT {"ok": false, "error": "workflow did not start"}'; exit 1; }
for i in $(seq 1 80); do  # up to ~13 min
  st=$(gh api repos/$R/actions/runs/$run --jq '.status+" "+(.conclusion//"")')
  [[ $st == completed* ]] && break
  sleep 10
done
tmp=$(mktemp -d)
gh api repos/$R/actions/runs/$run/logs > "$tmp/l.zip" 2>/dev/null || true
line=$(unzip -p "$tmp/l.zip" 2>/dev/null | grep -o 'RESULT {.*' | tail -1 || true)
if [ -n "$line" ]; then echo "$line"; else echo "RESULT {\"ok\": false, \"error\": \"no result in logs\", \"run\": $run, \"status\": \"$st\"}"; fi
