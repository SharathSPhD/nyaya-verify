# Explaining one decision

```bash
nyaya explain audit.jsonl --case C-123 --case-file case.json --notices notices.json     # staff
nyaya explain audit.jsonl --case C-123 --notices notices.json --for-customer           # customer
curl -H "Authorization: Bearer $T" 'https://nyaya.example/v1/audit/C-123?format=explain'   # staff, read role
```

**Staff version (confidential):** what was proposed, what the check found, the facts and rules relied on, who approved or
rejected it, how to challenge it, and the audit chain record. The log holds no fact values unless `store_payload` is on;
otherwise pass `--case-file`, which is used only if its digest matches the record. It may mention reports and alerts, so
it must never be sent to the customer.

**Customer version:** only wording a compliance officer has released, a date and the challenge route. Nothing from the
case, rules, findings or reviewers is copied in. It is not available over REST.

The sentence about the decision is given **only** when all of this holds:

- no record of the case, or of the same subject under any case, names a report or a possible one (`file_sar`,
  `block_and_report`, `escalate_mlro`, a claim of suspicion, and any decision whose name contains sar, str, report, mlro,
  fiu or suspic), and none is erased or unreadable;
- the check accepted the decision and no person rejected it;
- it was actually taken: where the approval policy asks for a person, their authenticated approval of that very argument
  is recorded, or the case release says `"taken": true`;
- the wording is released for that case (`cases`), or, for a case only the fraud domain ever touched, for the decision;
- the wording has no word such as *report*, *police*, *authorities*, *AML*, *flagged*, *monitoring*, *screening* or
  *sanction*. **This net is English only: it does not read Arabic or any other language**, so wording for GCC and Levant
  customers needs a human reading.

Otherwise the customer gets the released `standard` notice, the same for every reason, so that what they receive does not
show whether a report exists. Staff see the reason on the error stream. `released_by`, `released_on`, `challenge` and
`standard` are all required, and `standard` and `challenge` are checked on every run, so a missing document is never the
signal (exit code 2 means the files or the case are wrong). A log holding records sealed by another store, or with no store set, is refused.

**The customer's right remains.** Where the law gives a customer a right to explanation and challenge, having filed a
report does not remove it for other decisions. An exit or refusal on a case that also has a report still carries that
right: this tool's standard notice does not discharge it, and compliance must handle it by hand.

## Limits

- `released_by` is a name in a file, not a signed release, and the wording file must be writable only by compliance.
- Records are tied to a subject only by `subject_ref` (or one case id). A report filed for the same customer under another
  case id without that reference is not seen.
- A report is recognised by the decision's name (or a claim of suspicion). A custom pack that calls a report something
  else is not seen.
- The tool cannot know of reports filed outside it. If a report exists or is being considered for this customer and the
  log does not show it, do not send anything.
- The rules on not tipping off a customer were read for the EU only, by this project's own review; other countries' rules
  have not been checked. Not legal advice.
