#!/usr/bin/env bash
# Reproducible ParityDock duty walkthrough, standard library only, fully offline.
#
# It exercises:
#   1. The two same-dashboard captures (idle.json vs blind.json) and why their
#      physical basis / deliverable risk differ.
#   2. The new `shift` handover in both split (default) and joint commitments.
#   3. Real queue/fetch receipts and idempotent retries across process restarts.
#   4. The two withdrawal warehouses (withdraw-three rejects, withdraw-two
#      delivers at the equal boundary) with rollback / immutability checks.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
PD=(python3 -I scripts/pdock.py)
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

say() { printf '\n=== %s ===\n' "$*"; }

build() {  # $1 db   $2 busy capture file
  local db=$1 busy=$2
  rm -f "$db"*
  "${PD[@]}" --db "$db" open '{"run":"shadow","start":10,"stop":15}' >/dev/null
  "${PD[@]}" --db "$db" slots @examples/roster.json >/dev/null
  "${PD[@]}" --db "$db" capture-marks @examples/marks.json >/dev/null
  "${PD[@]}" --db "$db" capture-busy @"$busy" >/dev/null
  "${PD[@]}" --db "$db" seal '{"run":"shadow"}' >/dev/null
}

say "1a. idle capture: busy tick 12 has no tensor, so nothing becomes unknown"
build "$WORK/idle.sqlite" examples/idle.json
"${PD[@]}" --db "$WORK/idle.sqlite" diagnose '{"run":"shadow"}' \
  | python3 -c 'import json,sys; d=json.load(sys.stdin); print("dashboard:",d["dashboard"]); print("totals:",d["totals"]); print("b2:",next(r for r in d["rows"] if r["id"]=="b2"))'

say "1b. blind capture: busy [13,14) covers real tensor b2, which becomes unknown"
build "$WORK/blind.sqlite" examples/blind.json
"${PD[@]}" --db "$WORK/blind.sqlite" diagnose '{"run":"shadow"}' \
  | python3 -c 'import json,sys; d=json.load(sys.stdin); print("dashboard:",d["dashboard"]); print("totals:",d["totals"]); print("bank-b:",d["banks"]["bank-b"]); print("b2:",next(r for r in d["rows"] if r["id"]=="b2"))'

say "2a. blind shift, DEFAULT split policy, limit 5000bps (at most half faulty)"
"${PD[@]}" --db "$WORK/blind.sqlite" shift '{"run":"shadow","limit_bps":5000,"dispatch":"night"}' \
  | python3 -c 'import json,sys; d=json.load(sys.stdin); print("delivered:",[(x["dispatch"],x["route"]) for x in d["delivered"]]); print("held:",[(h["bank"],h["risk"]["upper_count"],h["risk"]["tensors"]) for h in d["held"]]); a=d["alternative"]; print("alternative:",a["policy"],"eligible:",a["eligible"])'

say "2b. retry the identical duty request (restart-safe, no duplicate delivery)"
"${PD[@]}" --db "$WORK/blind.sqlite" shift '{"run":"shadow","limit_bps":5000,"dispatch":"night"}' \
  | python3 -c 'import json,sys; d=json.load(sys.stdin); print("delivered again:",[x["dispatch"] for x in d["delivered"]])'
"${PD[@]}" --db "$WORK/blind.sqlite" queue '{"bank":"bank-a"}' \
  | python3 -c 'import json,sys; print("bank-a queue:",[p["dispatch"] for p in json.load(sys.stdin)["ready"]])'

say "2c. the independent worker really fetches and confirms the bytes"
"${PD[@]}" --db "$WORK/blind.sqlite" fetch '{"dispatch":"night-bank-a","bank":"bank-a"}' \
  | python3 -c 'import json,sys; d=json.load(sys.stdin); print("fetched:",[r["id"] for r in d["payload"]],"digest:",d["digest"])'

say "2d. the other compliant commitment: one joint package for the combined worker"
build "$WORK/blind-joint.sqlite" examples/blind.json
"${PD[@]}" --db "$WORK/blind-joint.sqlite" shift '{"run":"shadow","limit_bps":5000,"dispatch":"joint-1","policy":"joint"}' \
  | python3 -c 'import json,sys; d=json.load(sys.stdin); x=d["delivered"][0]; print("joint package:",x["dispatch"],x["route"],"tensors:",len(x["members"])); print("cost of split alternative: bank-b held ->",d["alternative"]["held_banks"])'
"${PD[@]}" --db "$WORK/blind-joint.sqlite" queue '{}' \
  | python3 -c 'import json,sys; print("joint queue tensors:",json.load(sys.stdin)["totals"]["tensors"])'

say "3a. warehouse A: book joint, stage rack, withdraw-three -> dispatch must reject"
build "$WORK/w3.sqlite" examples/blind.json
"${PD[@]}" --db "$WORK/w3.sqlite" book '{"run":"shadow","ticket":"daily","limit_bps":5000}' >/dev/null
"${PD[@]}" --db "$WORK/w3.sqlite" stage '{"load":"rack","ticket":"daily"}' >/dev/null
"${PD[@]}" --db "$WORK/w3.sqlite" withdraw @examples/withdraw-three.json \
  | python3 -c 'import json,sys; d=json.load(sys.stdin); print("revision",d["revision"],"remaining",d["members"])'
"${PD[@]}" --db "$WORK/w3.sqlite" dispatch '{"load":"rack","expected":2,"dispatch":"day-one"}' || true
"${PD[@]}" --db "$WORK/w3.sqlite" queue '{}' \
  | python3 -c 'import json,sys; print("queue after rejection (must be empty):",json.load(sys.stdin)["ready"])'

say "3b. warehouse B: withdraw-two leaves 3/6 = half (equal boundary) -> delivers"
build "$WORK/w2.sqlite" examples/blind.json
"${PD[@]}" --db "$WORK/w2.sqlite" book '{"run":"shadow","ticket":"daily","limit_bps":5000}' >/dev/null
"${PD[@]}" --db "$WORK/w2.sqlite" stage '{"load":"rack","ticket":"daily"}' >/dev/null
"${PD[@]}" --db "$WORK/w2.sqlite" withdraw @examples/withdraw-two.json >/dev/null
"${PD[@]}" --db "$WORK/w2.sqlite" dispatch '{"load":"rack","expected":2,"dispatch":"day-two"}' \
  | python3 -c 'import json,sys; d=json.load(sys.stdin); print("delivered:",d["members"],"risk:",d["risk"]["upper_count"],"/",d["risk"]["tensors"])'
"${PD[@]}" --db "$WORK/w2.sqlite" fetch '{"dispatch":"day-two"}' \
  | python3 -c 'import json,sys; d=json.load(sys.stdin); print("worker pulled:",[r["id"] for r in d["payload"]])'
"${PD[@]}" --db "$WORK/w2.sqlite" dispatch '{"load":"rack","expected":2,"dispatch":"day-two"}' \
  | python3 -c 'import json,sys; print("repeat dispatch reads original digest:",json.load(sys.stdin)["digest"][:12])'

printf '\nAll walkthrough steps completed.\n'
