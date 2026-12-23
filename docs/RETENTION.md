# Retention, legal hold and erasure

Not legal advice.

**Off by default, and nothing is ever erased on its own.** Set `NYAYA_RETENTION_DIR` (and install
the `audit` extra from a checkout of this repository: `pip install '.[audit]'`) on every process that writes the audit log. From then on, each record that carries a case has its
personal fields (case id, thesis, findings, evidence ids, payload, reasons, proof details) encrypted under one key per
subject before it is chained. Records written earlier stay as they were and **cannot** be erased.

Give the subject as a pseudonym in `case.meta.subject_ref`. Without it each case is its own subject. A case keeps the key
of its **first** record; a different subject named later only extends holds (a hold on that subject holds the case too).

**Set `subject_ref` from your customer system, never from agent output or end-user input.** Whoever can set it can keep
another subject's records from falling due by adding newer ones, and a case filed under someone else's reference is erased
with that reference.

Erasing destroys the subject's key. No record is removed or changed, so `nyaya audit verify` and signed checkpoints
still pass; the sealed fields read as `[erased]`, in the log and in every copy of it.

What stays in clear is chosen from fixed lists: the agent's decision and cited rule ids are written only when they are
the pack's own (else `other` / `unknown`), and analyst notes are sealed. `subject_ref` must be a single value; use a
pseudonym. Records written before this were not changed.

```bash
export NYAYA_RETENTION_DIR=/data/retention
nyaya retention end   audit.jsonl --subject CUST-7f3a --date 2026-03-01 --trigger relationship_end --jurisdiction eu --actor officer
nyaya retention hold  audit.jsonl --subject CUST-7f3a --why "authority request 12/2026" --until 2030-01-01 --actor officer
nyaya retention purge audit.jsonl --policy retention.json                       # lists what is due, changes nothing
nyaya retention purge audit.jsonl --policy retention.json --apply --actor officer  # irreversible
```

**Schedule `purge --apply` yourself** (cron or your job runner): the law may require deletion when the period ends, and
nothing here runs on its own. `purge` also lists every open hold. A hold without `--until` lasts until released, and the
tool does not enforce any legal limit on how long a hold may be extended: review the list.

Name a subject with `--subject`, or a case recorded without one with `--case`; the two are never guessed from each other. A
case that belongs to a subject cannot be ended on its own. If several ends are recorded, the longest period counts;
`retention withdraw` removes them if one was wrong.

A subject is due only if **all** hold: the policy has a rule for its jurisdiction; you recorded an end date; the period
has passed; no hold is in force; nothing was recorded for the subject after you reported the end (record a new end if the
relationship continued). There is no built-in period. `configs/retention.example.json` holds only one EU five-year
rule; no other jurisdiction's periods have been checked, so none are given. An authority's extension is a hold with
`--until`.

## What this does not cover

- **Records written by 0.6.0 to 0.6.3.** The agent's decision and cited
  rule ids were written in clear exactly as the agent sent them, analyst notes were not sealed, the case desk's action records also
  kept the proposed decision as sent, and a `subject_ref` of 0
  was not recorded. Erasing does not remove those words, and upgrading does not rewrite old records: the chain is
  signed over them. Nothing short of replacing the log removes them. If the law requires it, start a new log and destroy
  the old one with every copy, which also gives up its history and proof; decide that with your data protection officer.

- Screening audit records keep the script of the recorded name (`query_script`) and whether it could be compared in
  clear; a script can hint at origin.
- **`vault.db` is needed to read retained records.** Lose it and they are all unreadable, so back it up as you do the log.
- **A backup of it also still holds erased keys.** Keep such backups for less time than your erasure deadline, or delete
  them when you purge. There is no KMS integration, and the keys are not themselves encrypted: protect the directory as you
  would the data.
- With `store_payload` off (the default) the log holds digests, not the information and circumstances considered, so it is
  **not** by itself a record of the assessment a law may require you to keep.
- `case_digest` and `argument_digest` stay in clear. They are unkeyed SHA-256 of the whole case and argument.
- Reviewer names on approval records stay in clear (accountability).
- Other parties' data inside a case (such as `counterparty_inflows`) is sealed under the case subject's key, so an
  erasure request from one of those parties does not find it.
- The case desk's own files, pack and model records, your proxy logs, and anything a hosted model provider received are
  outside this.

**Limit:** a case first recorded without `subject_ref` that later names a subject cannot be ended with `--case` or through
the subject, so this tool never erases it. `purge` lists these under `never_erasable`. Send `subject_ref` from the first record (claims checks
take it too, and an approval carries the one on the verified case).
