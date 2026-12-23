# Audit trail

Every verification can append a record to a hash-chained JSONL log (`AuditLog(path, key)`;
`nyaya serve --audit-log`). A record contains: case, domain, risk tier, decision time; the agent's
decision and thesis; the verdict and every typed finding; each policy rule **version** relied on with
its validity window, priority and conditions and whether it was in force at decision time; evidence
ids cited; digests of the exact case, argument, pack and verifier config; engine and schema versions.

* **Tamper evidence**: each record hashes its content and the previous record's hash; with
  `NYAYA_AUDIT_KEY` it is also HMAC-signed. `nyaya audit verify audit.jsonl` (or `GET /v1/audit/verify`)
  detects an edited or reordered record, or one removed from the middle, and reports where. It does **not**
  detect records cut off the end: a shorter chain is still a valid chain. Note the head hash elsewhere and check it with
  `nyaya audit verify audit.jsonl --expect-head <hash>`, or use checkpoints.
* **What applied**: `rules_fired` (under the same switch as `inputs`, below) lists every rule in force whose conditions the record meets (whether or not the agent cited it), and
  `code` carries a digest of the installed engine sources, plus the checked-out git commit where there is one (uncommitted edits show only in the digest). `engine_version` alone does not identify the code.
* **Fact values**: `inputs` (the values the rules in force read) and `rules_fired` (whose conditions would give those values away) are written
  only with `Nyaya(record_inputs=True)` or when retention is on, where both are sealed with the other personal fields and erased with them.
  Without either, neither is written and no digest of them is. Older records have none of these fields.
* **Privacy**: by default the case and argument are stored as digests, not whole (the record still holds the thesis, findings and ids) (TRIZ: separate the proof from the data). Keep
  payloads in your own store keyed by `case_digest`, or opt in with `store_payload=True`.
* **Replay**: record + case + argument + pack reproduce the verdict exactly (deterministic verifier);
  pack and config digests prove which policy version judged the case.
* **Report**: `nyaya audit show audit.jsonl --case C-123 --format md` renders a one-page record for
  model-risk and regulator review.

## Signed checkpoints (truncation and rewrite detection)
A checkpoint is an Ed25519-signed statement "log X had N records and the last hash was H", in the signed-note format
of Go's checksum database (tested against its published example), following the idea of the signed tree heads of
transparency logs (RFC 9162). Needs `pip install '.[audit]'` from a checkout of this repository (the package is not on PyPI).

```bash
nyaya audit keygen bank.example/audit --key /secure/cp.key          # verifier key goes to cp.key.pub
nyaya audit checkpoint audit.jsonl --key /secure/cp.key > cp.txt    # run on a schedule
nyaya audit verify audit.jsonl --checkpoint cp.txt --public-key cp.key.pub
```
`nyaya serve` with `NYAYA_CHECKPOINT_KEY_FILE` also serves `GET /v1/audit/checkpoint`, so a collector on another host
can pull and keep them. The check fails if the log is shorter than the checkpoint or record N-1 has changed.

**What checkpoints cannot do**
- They protect nothing if kept where the log writer can delete or replace them. Store them elsewhere (another host,
  WORM storage, an auditor, a ticketing system).
- Records written after the newest checkpoint you hold can still be cut unnoticed. The interval is your exposure.
- Someone holding the signing key *and* able to replace every stored copy can rewrite history. A key in the server
  process is exposed with the server; an outside witness that countersigns reduces this (not built here).
- Two different logs signed for different readers (a split view) go unnoticed unless the readers compare.
- They do not show that every decision was logged, or that a record was true when written. The time in a
  checkpoint is the signer's clock.
- The chain is linear, so verification reads the whole log; there are no short Merkle consistency proofs.

Not a substitute for your records-retention system: ship the JSONL to WORM storage and keep the key
in your KMS.
