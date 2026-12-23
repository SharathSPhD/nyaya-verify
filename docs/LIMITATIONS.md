# Limitations

What this software does not do. Read it before putting a verdict in front of a decision.

## What a verdict means

- It is not claimed to make decisions more accurate than a strong model judge. It checks and records the agent's reasons.
- The verifier checks that an agent's argument agrees with the case record and the rule pack. It does not check that the
  record is true. A wrong or incomplete record can give an accepted argument for a wrong decision.
- It checks the rules in the pack and nothing else. A typology, exemption or obligation that no rule expresses is not
  looked for.
- With the `json` and tool-call adapters only the structured claims are checked. Free text sent alongside them is only
  checked for certainty wording the pack lists. Figures in it are not compared with the record. So it is not accepted
  until a reading is recorded; the verifier cannot tell how good that reading was. `unread_text="pass"` turns this off,
  and an argument can then be accepted while its text says something false.
- Text copied word for word from the case record or the rules still passes, wherever the argument puts it. It is
  treated as your text, not the agent's.
- It does not require the agent to look. The bundled AML pack accepts a clearance when adverse media, a prior SAR and a
  high-risk jurisdiction are all true on the record, or when no search was ever run, if the argument mentions none of
  them. If a check must happen before a case is cleared, write a rule that requires it or enforce it outside.
- It verifies arguments. It does not detect fraud or laundering: which cases reach the agent is decided upstream.
- Accept is not approval. Whether a person reviews accepted decisions is your control to design.

## Rule packs

- The bundled screening, AML and fraud packs are small illustrations. They are not regulatory rules or legal advice, and
  their thresholds are not calibrated to any institution.
- A pack compiled from policy prose with a language model can change meaning. Review it line by line and test it with
  your own examples before use.
- A release that rests on a model's score (`FRD-MODEL-LOW`) judges the payment, not who holds the device or the
  credentials. It needs your own device and account safeguards beside it.

## Name screening

- Names in non-Latin scripts, names with letters the score cannot map to a-z, and names with nothing left after titles are
  removed are not compared: they get no name fact and need a person. The one exception: two Arabic-script names whose parts
  all match exactly count as a full name match (a date is still needed to confirm; it never clears).
  In tests on synthetic data from one generator, about 7 in 10 Latin-script queries went to a person; about 8 in 10
  Arabic-script queries did where the list also holds Arabic-script names, and more than 9 in 10 where it holds Latin names
  only; more than 9 in 10 Cyrillic queries did. The shares depend on the data. If you use this, measure the rate by script
  on your own data and plan for the delay to those customers.
- In the bundled `screening` pack a clearance is refused unless both records are on the case and the comparison facts follow from them. Your own packs with
  another name get this check only if they set `recompute_to_clear`. The check trusts those records; it cannot tell whether they are correct.
- A date of birth clears a hit only when no single recording error explains the difference. A recorded date that is wrong
  in two or more parts still clears it.
- The name score is crude. No shipped pack clears on it alone, so many alerts need a person.

## Free text

- Structured arguments (`json` or tool-call adapters) are the reliable path.
- The `narrative` adapter reads tagged lines only. Extracting claims from untagged prose needs a model, which can miss
  or invent claims, and the verifier can only check what was extracted.

## Evidence behind it

- Tests use fixtures generated from code. There is no validation on a financial institution's data, no outcome study and
  no independent model validation.
- There is no published accuracy figure for this package, and you should not assume one.

## Server and audit log

- The server speaks plain HTTP and has no rate limiting. Beyond `127.0.0.1` it needs role tokens and a TLS proxy in front
  ([SERVER_ACCESS.md](SERVER_ACCESS.md)); it cannot check that the proxy is really there.
- The audit log is a hash chain in a file. It shows edits and reordering. It cannot show that the newest records were
  removed unless you keep signed checkpoints or the head hash somewhere else, and without `NYAYA_AUDIT_KEY` someone who
  can write the file can rebuild the chain. See [AUDIT.md](AUDIT.md).
- Audit records written by 0.6.0 to 0.6.3 keep some of the agent's words and analyst notes readable after an erasure,
  and upgrading does not fix them ([RETENTION.md](RETENTION.md)).
- Retention and erasure are off unless you configure them, and nothing is erased on its own
  ([RETENTION.md](RETENTION.md)).
