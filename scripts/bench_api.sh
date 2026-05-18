#!/usr/bin/env bash
set -euo pipefail

BASE_URL="${BASE_URL:-http://127.0.0.1:8001}"
RUNS="${RUNS:-5}"
SEASON="${SEASON:-2025-26}"
TEMPLATE_ID="${TEMPLATE_ID:-33333333-3333-4333-8333-333333333333}"

measure_get() {
  local label="$1"
  local url="$2"
  local run headers body app_ms db_ms bytes

  for run in $(seq 1 "$RUNS"); do
    headers="$(mktemp)"
    body="$(mktemp)"
    curl -s -D "$headers" "$url" -o "$body"
    app_ms="$(awk 'BEGIN{IGNORECASE=1} /^x-process-time-ms:/ {gsub("\r", "", $2); print $2}' "$headers")"
    db_ms="$(awk 'BEGIN{IGNORECASE=1} /^x-db-time-ms:/ {gsub("\r", "", $2); print $2}' "$headers")"
    bytes="$(wc -c < "$body" | tr -d ' ')"
    printf '%s,%s,%s,%s,%s\n' "$label" "$run" "${app_ms:-0}" "${db_ms:-0}" "$bytes"
    rm -f "$headers" "$body"
  done
}

measure_post() {
  local label="$1"
  local url="$2"
  local payload="$3"
  local run headers body app_ms db_ms bytes

  for run in $(seq 1 "$RUNS"); do
    headers="$(mktemp)"
    body="$(mktemp)"
    curl -s -D "$headers" -H 'content-type: application/json' -d "$payload" "$url" -o "$body"
    app_ms="$(awk 'BEGIN{IGNORECASE=1} /^x-process-time-ms:/ {gsub("\r", "", $2); print $2}' "$headers")"
    db_ms="$(awk 'BEGIN{IGNORECASE=1} /^x-db-time-ms:/ {gsub("\r", "", $2); print $2}' "$headers")"
    bytes="$(wc -c < "$body" | tr -d ' ')"
    printf '%s,%s,%s,%s,%s\n' "$label" "$run" "${app_ms:-0}" "${db_ms:-0}" "$bytes"
    rm -f "$headers" "$body"
  done
}

preview_payload="$(cat <<JSON
{"name":"bench fwd","season":"$SEASON","position":"FWD","league_slug":null,"weights":{"xg":0.4,"goals":0.3,"npxg":0.2,"shots":0.1},"limit":50}
JSON
)"

tmp_csv="$(mktemp)"
{
  printf 'label,run,app_ms,db_ms,bytes\n'
  measure_get "curated" "$BASE_URL/templates/curated?season=$SEASON"
  measure_get "players_cached" "$BASE_URL/players?template_id=$TEMPLATE_ID&season=$SEASON&limit=50"
  measure_post "preview" "$BASE_URL/rankings/preview" "$preview_payload"
} | tee "$tmp_csv"

printf '\nsummary\n'
awk -F, '
  NR > 1 {
    n[$1]++
    app[$1] += $3
    db[$1] += $4
    bytes[$1] = $5
  }
  END {
    printf "label,avg_app_ms,avg_db_ms,bytes\n"
    for (label in n) {
      printf "%s,%.2f,%.2f,%s\n", label, app[label] / n[label], db[label] / n[label], bytes[label]
    }
  }
' "$tmp_csv" | sort

rm -f "$tmp_csv"
