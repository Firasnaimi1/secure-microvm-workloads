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
winpath() {
  if command -v cygpath >/dev/null 2>&1; then cygpath -m "$1"; else echo "$1"; fi
}

health="$(curl -fsS "${BASE}/health")" || fail "GET /health failed"
echo "$health" | grep -q '"ok"' || fail "unexpected /health response: $health"

case "$PORT" in
  8001)
    token="$(curl -fsS -X POST "${BASE}/auth/login" \
      -H 'Content-Type: application/json' \
      -d '{"username":"admin","password":"Admin#Lab2026"}' \
      | sed -n 's/.*"token":"\([^"]*\)".*/\1/p')"
    [ -n "$token" ] || fail "login failed"
    curl -fsS "${BASE}/api/citizens" -H "Authorization: Bearer ${token}" >/dev/null || fail "list citizens failed"
    code="$(curl -sS -o "$(winpath /tmp/smoke-write.json 2>/dev/null || echo /tmp/smoke-write.json)" -w '%{http_code}' -X POST "${BASE}/api/citizens" \
      -H "Authorization: Bearer ${token}" -H 'Content-Type: application/json' \
      -d '{"full_name":"Smoke Test","national_id":"SMOKE-0001","date_of_birth":"1990-01-01","city":"Test","address":"1 Test St","phone":"+10000000000","email":"smoke@example.test","status":"active"}')" || true
    [[ "$code" == "201" || "$code" == "409" ]] || fail "citizen write failed (http $code)"
    ;;
  8002)
    curl -fsS "${BASE}/api/documents" >/dev/null || fail "list documents failed"
    tmp="$(mktemp)"; printf 'smoke\n' >"$tmp"
    code="$(curl -sS -o "$(winpath /tmp/smoke-upload.json 2>/dev/null || echo /tmp/smoke-upload.json)" -w '%{http_code}' -X POST "${BASE}/api/documents" \
      -F 'title=Smoke Doc' -F 'owner=smoke' -F 'classification=public' \
      -F "file=@$(winpath "$tmp");type=text/plain")" || true
    rm -f "$tmp"
    [[ "$code" == "201" || "$code" == "400" || "$code" == "415" ]] || fail "document write failed (http $code)"
    ;;
  8003)
    curl -fsS "${BASE}/api/datasets" >/dev/null || fail "list datasets failed"
    tmp="$(mktemp)"; printf 'name,value\na,1\n' >"$tmp"
    code="$(curl -sS -o "$(winpath /tmp/smoke-ds.json 2>/dev/null || echo /tmp/smoke-ds.json)" -w '%{http_code}' -X POST "${BASE}/api/datasets" \
      -F "file=@$(winpath "$tmp");type=text/csv")" || true
    rm -f "$tmp"
    [[ "$code" == "201" || "$code" == "400" || "$code" == "415" ]] || fail "dataset write failed (http $code)"
    ;;
  *)
    fail "unknown port: $PORT"
    ;;
esac

echo "SMOKE OK (${BASE})"
