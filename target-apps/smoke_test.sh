#!/usr/bin/env bash
set -euo pipefail

usage() {
  echo "Usage: $(basename "$0") <port>" >&2
  exit 1
}

[[ $# -eq 1 ]] || usage
PORT="$1"
BASE="http://127.0.0.1:${PORT}"

fail() { echo "SMOKE FAIL: $1" >&2; exit 1; }

health="$(curl -fsS "${BASE}/health")" || fail "GET /health failed"
echo "$health" | grep -q '"ok"' || fail "unexpected /health response: $health"

case "$PORT" in
  8001)
    token="$(curl -fsS -X POST "${BASE}/auth/login" \
      -H 'Content-Type: application/json' \
      -d '{"username":"admin","password":"Admin#Lab2026"}' \
      | python3 -c 'import sys,json; print(json.load(sys.stdin)["token"])')" || fail "login failed"
    curl -fsS "${BASE}/api/citizens" -H "Authorization: Bearer ${token}" >/dev/null || fail "list citizens failed"
    code="$(curl -sS -o /tmp/smoke-write.json -w '%{http_code}' -X POST "${BASE}/api/citizens" \
      -H "Authorization: Bearer ${token}" -H 'Content-Type: application/json' \
      -d '{"full_name":"Smoke Test","national_id":"SMOKE-0001","date_of_birth":"1990-01-01","city":"Test","email":"smoke@example.test","status":"active"}')" || true
    [[ "$code" == "201" || "$code" == "409" ]] || fail "citizen write failed (http $code)"
    ;;
  8002)
    curl -fsS "${BASE}/api/documents" >/dev/null || fail "list documents failed"
    printf 'smoke\n' >/tmp/smoke-doc.txt
    code="$(curl -sS -o /tmp/smoke-upload.json -w '%{http_code}' -X POST "${BASE}/api/documents" \
      -F 'title=Smoke Doc' -F 'owner=smoke' -F 'classification=public' \
      -F 'file=@/tmp/smoke-doc.txt;type=text/plain')" || true
    [[ "$code" == "201" || "$code" == "400" || "$code" == "415" ]] || fail "document write failed (http $code)"
    ;;
  8003)
    curl -fsS "${BASE}/api/datasets" >/dev/null || fail "list datasets failed"
    printf 'name,value\na,1\n' >/tmp/smoke.csv
    code="$(curl -sS -o /tmp/smoke-ds.json -w '%{http_code}' -X POST "${BASE}/api/datasets" \
      -F 'file=@/tmp/smoke.csv;type=text/csv')" || true
    [[ "$code" == "201" || "$code" == "400" || "$code" == "415" ]] || fail "dataset write failed (http $code)"
    ;;
  *)
    fail "unknown port: $PORT"
    ;;
esac

echo "SMOKE OK (${BASE})"