#!/usr/bin/env bash
# One sequence for the Mac: tiny test, validate, then 2 extraction + 2 judge batches, validate, commit, push.
# Run from nv-r2/results/blind2. Stops at the first failed validation. Never retries.
set -u
M=claude-sonnet-5-5
validate() { python3 - "$1" "$2" "$3" <<'PY'
import json, sys
f, n, first = sys.argv[1], int(sys.argv[2]), sys.argv[3]
t = json.load(open(f))["result"]
d = json.loads(t[t.find("["):t.rfind("]") + 1])
ids = [x["id"] for x in d]
ok = len(d) == n and ids[0] == first
print(f, len(d), "objects", "OK" if ok else "BAD")
sys.exit(0 if ok else 1)
PY
}
run() { claude -p --model $M --output-format json < "$1.txt" > "$1_out.json" 2> "$1_err.txt"; echo "$1 exit=$?"; }
run extract3_test && validate extract3_test_out.json 3 d000 || exit 1
for b in extract3_a:30:d000 extract3_b:30:d030 judge3_a:30:d000 judge3_b:30:d030; do
  IFS=: read -r name n first <<< "$b"
  run "$name" && validate "${name}_out.json" "$n" "$first" || exit 1
done
git checkout -B r4 && git add -f extract3_*_out.json judge3_*_out.json && git commit -qm "extract3 and judge3 outputs" && git push origin r4:blind2-outputs-3
