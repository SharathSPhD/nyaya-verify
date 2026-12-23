# Shadow pilot

Run the verifier beside your live agent or alert queue for a set period. It blocks nothing and returns nothing to your
flow. At the end you get one report:

- how many cases it would have **accepted**, **held** (not enough to stand on) or **refused** (wrong);
- where that differs from **your own decisions**;
- the **rule audit** of each rule on your cases (see [INTEGRATE.md](INTEGRATE.md#check-the-rules-on-your-own-decided-cases));
- the **person workload** at your own monthly volume, with 95% intervals;
- **where your time goes**, with no rules involved: how early your own queue order, and your model's score if you send
  one, reach the cases you filed, blocked or confirmed.

Everything runs on your machine. The pilot opens no network connection and no case data leaves it.

## Run it

```bash
nyaya shadow start pilot --days 30                 # --pack aml=my_aml.yaml for your own rules
nyaya shadow feed pilot events.jsonl               # as often as you like; or pipe lines in
nyaya shadow report pilot --out report.json        # interim at any time, final after the period
```

A feed line is a case, with what your agent proposed if you have one, or your decision when it is made:

```json
{"case": {...}, "output": {...}, "adapter": "openai-tools", "decision": "close_alert"}
{"id": "AL00017", "decision": "file_sar"}
```

Add `"score": 0.83` to a case line to send your model's ranking (higher is looked at first). Your own order is the order
in which cases first arrive.

`case` is a case or a record, as in [INTEGRATE.md](INTEGRATE.md). Without `output`, the pack's rules decide or the
case is held. A decision may arrive before or after its case; the latest one counts. Decisions must be written in the
pack's words (`nyaya contract aml` lists them); others are counted as left out.

From your own code:

```python
from nyaya_verify.shadow import ShadowPilot
pilot = ShadowPilot("pilot")
pilot.observe(case, output=reply, adapter="openai-tools")   # returns None and never raises
pilot.decided(case_id, "file_sar")
```

Case ids and `meta.subject_ref` must be ids or pseudonyms: up to 128 (reference: 64) characters from letters, digits
and `_.:#/-`. A case with another id is counted as unreadable and a reference that does not fit is not kept. Use no
names.

`observe` does its work on the calling thread. If your flow cannot wait, call it from a queue.

## Feed it from a running system

Around an agent you already call (it behaves as before; only a copy of the case and its reply is observed):

```python
from nyaya_verify.shadow_hooks import watch
agent = watch(ShadowPilot("pilot"), agent, adapter="openai-tools")   # case_of=... if its argument is not the case,
                                                                       # score_of=... for your model's score
```

Over HTTP, from any language: `nyaya serve --shadow pilot`, then `POST /v1/shadow/observe` with a feed line's fields
and `POST /v1/shadow/decided` with `{"id", "decision"}`. Both answer 202 and say nothing about the verdict. They need
the same key or `submit` role as verification. In Python, `NyayaClient.shadow_observe` and `shadow_decided` return
False instead of raising. With role tokens, pass `NyayaClient(url, token=...)` (a string, or a function that returns a
fresh token). A feed call waits at most `feed_timeout` (2 s), and it is synchronous, so a slow pilot can add that much
to your flow. A case the server turns away (too large, busy, not a case) is counted in the report among the lines that
could not be placed. A call that never arrives (server down, token refused, time out) is not in the report: read
`client.not_taken` and state it beside the figures. Anyone with the `submit` role can post `decided`, including the
agent being piloted, which would then be marking its own comparison; give decisions their own identity. The server does
not enforce this.

**Agent frameworks that call tools over MCP** need no code: start the server with
`nyaya mcp --shadow pilot --cases cases/` (or set `NYAYA_SHADOW=pilot` and `NYAYA_SHADOW_CASES` where you cannot change
its arguments). `--cases` is your own copy of the cases: a `.json` file, a `.jsonl` file with one case a line, or a
folder of `.json` files. It then offers `record_decision` in place of `verify_decision`: the agent sends the case id and
its argument, never the case (real models drop parts of a case when they copy it), is told only that it was recorded,
and carries on. "Recorded" is said only when the pilot has a decision it can read; otherwise the call returns an
error (naming the faulty fields of an argument of the wrong shape), so the model can try again. A refused call leaves a trace
in the pilot: the case is held until a good call replaces it (the report then shows only `repeat_observations`), and an
id that matches no case file is reported as unreadable. Tell the agent
in its instructions to call `record_decision` once for each case. It does not offer the rules (`list_rules`), so the
agent is not handed what it is measured against, and it refuses to start with `--gate`, which could not work there.

**Say when each run ends.** A model may skip the call, or state its decision only in prose; the pilot cannot see a run
that recorded nothing. So after every run, pass your own copy of the case: `nyaya shadow finished pilot case.json`,
`pilot.finished(case)`, `client.shadow_finished(case)` or `POST /v1/shadow/finished` with `{"case": ...}`. A run with
no recorded decision is then counted as held (`no_decision_recorded`), and one that recorded a decision on a case that
differs from yours, for example one the model retyped, as held (`case_differs`).

From an alert export that writes JSON lines: `tail -n +1 -F alerts.jsonl | nyaya shadow feed pilot -`. A repeat of a
case already seen is counted once.

## Reading the report

- **to investigate**: held, refused, or the agent itself escalated.
- **to sign off**: accepted, but your approval policy still needs a person ([HUMAN_APPROVAL.md](HUMAN_APPROVAL.md),
  `--approvals`, `--region`).
- Cases the pilot could not read count as **to investigate**. Lines that could not even be placed in a domain are
  reported above the figures with their share of the feed, and are not in the shares.
- **no person**: the rest. In shadow mode a person still sees every case; this is what would happen if you relied on it.
- Monthly volume is the rate observed; after less than a day, or for a replayed file, give `--monthly-volume aml=3000`.
- **The workload is yours only if the feed was your whole queue.** If you fed a picked sample, or added known bad cases,
  restate it at your real share of bad cases and your real mix of honest ones before quoting it.
- The queue comparison counts decided cases only, against your own decisions. A score is compared only if every decided
  case has one.
- Agreement is with your decisions, which can be wrong. Intervals cover sampling only and treat cases as independent.

`--held ids.jsonl` lists every case a person would have to take up (not accepted, or passed on by the agent), with or
without a decision of yours. `--differences ids.jsonl` lists the decided cases to look at again. Both name cases; the
report does not. The pilot keeps no case data, so open each one from your own system by its id.

## What is kept, and removing it

The pilot directory holds, per case: its id, your subject reference (`meta.subject_ref`) if you give one, times, the
outcome, the proposed and your decision, fault names, and which rules could be judged from which fields. No field
values or agent text; a decision is kept only as one of the pack's words, else as `other`. The directory is readable by its owner only; the file is not encrypted, so put it on an
encrypted disk if your case ids are sensitive.

It is a working copy for the pilot, **not your record of a decision**, so it has no legal hold: keep holds in your own
system of record.

```bash
nyaya shadow erase pilot --subject CUST-7741     # every case that named this subject; says how many cases name none
nyaya shadow erase pilot --case AL00017
nyaya shadow purge pilot                         # deletes everything once --keep-days (default 90) have passed
```

`purge` does not run by itself: schedule it. Stop feeding an erased case, or it is stored again. Reports and difference
files you wrote elsewhere are yours to delete. A line that could not be read keeps
a case id but no subject, so only `erase --case` reaches it.

## Limits

- One machine, one directory. Several processes may write to it (file locks, not on Windows).
- A pack changed during the pilot is flagged in the report; the figures then mix versions.
- A pilot says how the verifier behaves on your queue. It does not show that any decision, yours or its own, was right.

