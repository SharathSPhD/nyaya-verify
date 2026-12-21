# Audit trail

Every verification can append a record to a hash-chained JSONL log (`AuditLog(path, key)`;
`nyaya serve --audit-log`). A record contains: case, domain, risk tier, decision time; the agent's
decision and thesis; the verdict and every typed finding; each policy rule **version** relied on with
its validity window, priority and conditions and whether it was in force at decision time; evidence
ids cited; digests of the exact case, argument, pack and verifier config; engine and schema versions.

* **Tamper evidence**: each record hashes its content and the previous record's hash; with
  `NYAYA_AUDIT_KEY` it is also HMAC-signed. `nyaya audit verify audit.jsonl` (or `GET /v1/audit/verify`)
  detects an edited or reordered record, or one removed from the middle, and reports where. It does not detect removal of
  the newest records: note the head hash elsewhere and check it with `nyaya audit verify audit.jsonl --expect-head <hash>`.
* **Privacy**: by default only digests are stored (TRIZ: separate the proof from the data). Keep
  payloads in your own store keyed by `case_digest`, or opt in with `store_payload=True`.
* **Replay**: record + case + argument + pack reproduce the verdict exactly (deterministic verifier);
  pack and config digests prove which policy version judged the case.
* **Report**: `nyaya audit show audit.jsonl --case C-123 --format md` renders a one-page record for
  model-risk and regulator review.

Not a substitute for your records-retention system: ship the JSONL to WORM storage and keep the key
in your KMS.
