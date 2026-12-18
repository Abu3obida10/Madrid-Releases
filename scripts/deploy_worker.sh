#!/usr/bin/env bash
# Deploy the worker payload, and leave its observability on.
#
# Owner 2026-12-17 (parent 09:46 Cairo): every deploy turned Workers Observability off. It was on from 05:40Z with
# 419 events in the first hour, and the 07:37Z deploy came back Disabled with 0 Success and 0 Errors - so any
# diagnosis after a deploy was blind, and the setting had to be switched back on by hand afterwards. A step a person
# has to remember after the fact is not a step. It runs here, in the deploy itself, and the script reads the setting
# back and fails when it is off.
#
# Usage: scripts/deploy_worker.sh [payload]
#   payload defaults to worker/madrid-live.deployed (the repo copy, which is the served bytes byte for byte).
set -uo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PAYLOAD="${1:-$ROOT/worker/madrid-live.deployed}"
ACCOUNT="${CF_ACCOUNT:-152e50622e6cb8efa873c4d36203078d}"
SCRIPT="${CF_SCRIPT:-madrid-live}"
TOKEN_FILE="${CF_TOKEN_FILE:-/home/sandbox/.vault/cloudflare-api-token-677521/password}"
API="https://api.cloudflare.com/client/v4/accounts/$ACCOUNT/workers/scripts/$SCRIPT"

if [ ! -f "$PAYLOAD" ]; then
  echo "deploy: no payload at $PAYLOAD" >&2
  exit 1
fi
TOKEN="${CF_API_TOKEN:-$(cat "$TOKEN_FILE" 2>/dev/null)}"
if [ -z "${TOKEN:-}" ]; then
  echo "deploy: no Cloudflare token (set CF_API_TOKEN or CF_TOKEN_FILE)" >&2
  exit 1
fi

# The BUILD is written into the bytes BEFORE they are sent, so the payload the worker runs and the payload the repo
# carries are the same file. Stamping after the PUT deploys one body and commits another, and the next reader has to
# guess which of the two the build tag describes.
python3 "$ROOT/scripts/stamp_worker_build.py" --write --payload "$PAYLOAD" "${@:2}" || exit 1

BOUNDARY="$(head -1 "$PAYLOAD" | tr -d '\r' | sed 's/^--//')"
if [ -z "$BOUNDARY" ]; then
  echo "deploy: the payload's first line is not a multipart boundary" >&2
  exit 1
fi

echo "deploy: $(wc -c < "$PAYLOAD") bytes, sha256 $(sha256sum "$PAYLOAD" | cut -d' ' -f1)"

# The bindings the lane runs on are read from the payload that is about to be sent, not remembered from a dashboard:
# a version uploaded without HUB or LIVE publishes a worker with no schedule and no KV. Measured 2026-12-17T03:22:26Z
# (version c455a47b, source api): GH_TOKEN and PUBLISH_KEY only, 118 s of a lane with no state until d40522ac. The
# refusal is here, before the PUT, so a payload without them never becomes the live version at all.
python3 "$ROOT/scripts/check_deploy_bindings.py" --payload "$PAYLOAD" || exit 1
# Owner 2026-12-18 (parent 10:18 Cairo): «اربط البوابة بمسار النشر الأول - قبل أي نشر ... ولو خرجت 1 مفيش نشر. ده
# مش تحسين، ده الشرط.» Measured the same morning: `tests/worker_harness.mjs` was named in worker/README.md as the gate
# no payload passes without - and NOTHING called it. No workflow, no script, not this one, so no deploy had ever been
# gated by it. It runs here, on the bytes about to be sent, and its exit code is this script's.
if ! command -v node >/dev/null 2>&1; then
  echo "deploy: node is not on this runner, so the payload gate cannot run - refusing rather than deploying unmeasured" >&2
  exit 1
fi
node "$ROOT/tests/worker_harness.mjs" --payload "$PAYLOAD" || {
  echo "deploy: the payload did not pass tests/worker_harness.mjs - nothing is sent" >&2
  exit 1
}
if ! curl -sS -X PUT "$API" -H "Authorization: Bearer $TOKEN" \
      -H "Content-Type: multipart/form-data; boundary=$BOUNDARY" \
      --data-binary @"$PAYLOAD" -o /tmp/deploy_worker_put.json; then
  echo "deploy: the PUT failed" >&2
  exit 1
fi
python3 - <<'PY' || exit 1
import json
d = json.load(open('/tmp/deploy_worker_put.json'))
if not d.get('success'):
    raise SystemExit('deploy: PUT refused: %s' % json.dumps(d.get('errors')))
print('deploy: PUT ok at %s' % ((d.get('result') or {}).get('modified_on') or '?'))
PY

# Observability, in the same run as the deploy. Not a follow-up step and not a note in a report.
echo "deploy: turning observability on"
curl -sS -X PATCH "$API/script-settings" -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' \
  --data '{"observability":{"enabled":true,"head_sampling_rate":1}}' \
  -o /tmp/deploy_worker_obs.json || { echo "deploy: the observability PATCH failed" >&2; exit 1; }

# Read it back: a PATCH that returned success is not evidence that the setting is on.
curl -sS "$API/script-settings" -H "Authorization: Bearer $TOKEN" -o /tmp/deploy_worker_obs_get.json || {
  echo "deploy: could not read the setting back" >&2; exit 1; }
python3 - <<'PY' || exit 1
import json
d = json.load(open('/tmp/deploy_worker_obs_get.json'))
obs = (d.get('result') or {}).get('observability') or {}
if not obs.get('enabled'):
    raise SystemExit('deploy: observability is OFF after the deploy: %s' % json.dumps(obs))
print('deploy: observability on, head_sampling_rate %s' % obs.get('head_sampling_rate'))
PY

# The meta describes the bytes that were sent, so it is derived from them after the PUT and never typed.
python3 "$ROOT/scripts/worker_meta_from_payload.py" --write || exit 1

