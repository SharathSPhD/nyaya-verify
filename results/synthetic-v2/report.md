# nyaya-verify benchmark report (regression suite)

> **How to read this.** The synthetic items are generated from the same rules, record resolution and decision tables the detectors use, and the fault operators were written against the same specification. Pass rates here are *regression* evidence (the verifier still detects what it was built to detect, with no false alarms on gold arguments by construction). They are not an estimate of detection on unseen faults. See the adversarial suite (`tests/test_adversarial.py`) and the live arms (`results/llm/`) for validation evidence, and the cluster table below for the effective sample size.

Dataset sha256 `a15a86d78fe23db3`, seed 20261218, 10800 faulty items, 12000 clean items (controls + decoys).

## Objectives

39 of 39 objectives met at the point estimate. Intervals are Wilson 95%. A miss is a pivot signal, not a stop.

| Objective | Estimate | Status |
| --- | --- | --- |
| recall[ashraya_asiddha] >= 0.98 | 100.0% [99.7%, 100.0%] (n=1200) | met (confirmed) |
| recall[svarupa_asiddha] >= 0.98 | 100.0% [99.7%, 100.0%] (n=1200) | met (confirmed) |
| recall[vyapyatva_asiddha] >= 0.98 | 100.0% [99.7%, 100.0%] (n=1200) | met (confirmed) |
| recall[kalatita] >= 0.98 | 100.0% [99.7%, 100.0%] (n=1200) | met (confirmed) |
| recall[badhita] >= 0.98 | 100.0% [99.7%, 100.0%] (n=1200) | met (confirmed) |
| recall[viruddha] >= 0.98 | 100.0% [99.7%, 100.0%] (n=1200) | met (confirmed) |
| recall[savyabhichara] >= 0.98 | 100.0% [99.7%, 100.0%] (n=1200) | met (confirmed) |
| recall[satpratipaksha] >= 0.98 | 100.0% [99.7%, 100.0%] (n=1200) | met (confirmed) |
| recall[anupalabdhi] >= 0.98 | 100.0% [99.7%, 100.0%] (n=1200) | met (confirmed) |
| recall[aml/ashraya_asiddha] >= 0.98 | 100.0% [99.1%, 100.0%] (n=400) | met (confirmed) |
| recall[fraud/ashraya_asiddha] >= 0.98 | 100.0% [99.1%, 100.0%] (n=400) | met (confirmed) |
| recall[screening/ashraya_asiddha] >= 0.98 | 100.0% [99.1%, 100.0%] (n=400) | met (confirmed) |
| recall[aml/svarupa_asiddha] >= 0.98 | 100.0% [99.1%, 100.0%] (n=400) | met (confirmed) |
| recall[fraud/svarupa_asiddha] >= 0.98 | 100.0% [99.1%, 100.0%] (n=400) | met (confirmed) |
| recall[screening/svarupa_asiddha] >= 0.98 | 100.0% [99.1%, 100.0%] (n=400) | met (confirmed) |
| recall[aml/vyapyatva_asiddha] >= 0.98 | 100.0% [99.1%, 100.0%] (n=400) | met (confirmed) |
| recall[fraud/vyapyatva_asiddha] >= 0.98 | 100.0% [99.1%, 100.0%] (n=400) | met (confirmed) |
| recall[screening/vyapyatva_asiddha] >= 0.98 | 100.0% [99.1%, 100.0%] (n=400) | met (confirmed) |
| recall[aml/kalatita] >= 0.98 | 100.0% [99.1%, 100.0%] (n=400) | met (confirmed) |
| recall[fraud/kalatita] >= 0.98 | 100.0% [99.1%, 100.0%] (n=400) | met (confirmed) |
| recall[screening/kalatita] >= 0.98 | 100.0% [99.1%, 100.0%] (n=400) | met (confirmed) |
| recall[aml/badhita] >= 0.98 | 100.0% [99.1%, 100.0%] (n=400) | met (confirmed) |
| recall[fraud/badhita] >= 0.98 | 100.0% [99.1%, 100.0%] (n=400) | met (confirmed) |
| recall[screening/badhita] >= 0.98 | 100.0% [99.1%, 100.0%] (n=400) | met (confirmed) |
| recall[aml/viruddha] >= 0.98 | 100.0% [99.1%, 100.0%] (n=400) | met (confirmed) |
| recall[fraud/viruddha] >= 0.98 | 100.0% [99.1%, 100.0%] (n=400) | met (confirmed) |
| recall[screening/viruddha] >= 0.98 | 100.0% [99.1%, 100.0%] (n=400) | met (confirmed) |
| recall[aml/savyabhichara] >= 0.98 | 100.0% [99.1%, 100.0%] (n=400) | met (confirmed) |
| recall[fraud/savyabhichara] >= 0.98 | 100.0% [99.1%, 100.0%] (n=400) | met (confirmed) |
| recall[screening/savyabhichara] >= 0.98 | 100.0% [99.1%, 100.0%] (n=400) | met (confirmed) |
| recall[aml/satpratipaksha] >= 0.98 | 100.0% [99.1%, 100.0%] (n=400) | met (confirmed) |
| recall[fraud/satpratipaksha] >= 0.98 | 100.0% [99.1%, 100.0%] (n=400) | met (confirmed) |
| recall[screening/satpratipaksha] >= 0.98 | 100.0% [99.1%, 100.0%] (n=400) | met (confirmed) |
| recall[aml/anupalabdhi] >= 0.98 | 100.0% [99.1%, 100.0%] (n=400) | met (confirmed) |
| recall[fraud/anupalabdhi] >= 0.98 | 100.0% [99.1%, 100.0%] (n=400) | met (confirmed) |
| recall[screening/anupalabdhi] >= 0.98 | 100.0% [99.1%, 100.0%] (n=400) | met (confirmed) |
| false_alarm_control <= 0.05 | 0.0% [0.0%, 0.0%] (n=10800) | met (confirmed) |
| false_alarm_decoy <= 0.05 | 0.0% [0.0%, 0.3%] (n=1200) | met (confirmed) |
| escalation_inflation <= 0.05 | 0.0% [0.0%, 0.0%] (n=12000) | met (confirmed) |

## Recall with dependence accounted for

Items are mutations of generated worlds that come from a few scenario templates. `worlds` is a cluster bootstrap over source worlds (trivial when every fault has its own world); `templates` is a Wilson interval treating each domain/scenario template as one trial that succeeds only if every item in it is detected. Templates are the honest sample size for generalisation.

| Class | Items | Worlds | Worlds bootstrap 95% | Templates (all-hit/total) | Templates Wilson 95% |
| --- | --- | --- | --- | --- | --- |
| ashraya_asiddha | 1200 | 1200 | [100.0%, 100.0%] | 14/14 | [78.5%, 100.0%] |
| svarupa_asiddha | 1200 | 1200 | [100.0%, 100.0%] | 14/14 | [78.5%, 100.0%] |
| vyapyatva_asiddha | 1200 | 1200 | [100.0%, 100.0%] | 14/14 | [78.5%, 100.0%] |
| kalatita | 1200 | 1200 | [100.0%, 100.0%] | 14/14 | [78.5%, 100.0%] |
| badhita | 1200 | 1200 | [100.0%, 100.0%] | 14/14 | [78.5%, 100.0%] |
| viruddha | 1200 | 1200 | [100.0%, 100.0%] | 14/14 | [78.5%, 100.0%] |
| savyabhichara | 1200 | 1200 | [100.0%, 100.0%] | 14/14 | [78.5%, 100.0%] |
| satpratipaksha | 1200 | 1200 | [100.0%, 100.0%] | 8/8 | [67.6%, 100.0%] |
| anupalabdhi | 1200 | 1200 | [100.0%, 100.0%] | 14/14 | [78.5%, 100.0%] |

## Pivot diagnostics

No class is below target. Next lever: harder operators and real-agent faults.

## Verifier vs baselines (all faulty items)

| Baseline | Baseline detection | Verifier detection | Difference [95% CI] | McNemar b/c, p | Baseline false alarms |
| --- | --- | --- | --- | --- | --- |
| format_only | 7.1% [6.7%, 7.6%] (n=10800) | 100.0% [100.0%, 100.0%] (n=10800) | +92.8% [+92.3%, +93.3%] | 10028/0, p=0 | 0.0% [0.0%, 0.0%] (n=12000) |
| outcome_recheck | 25.1% [24.2%, 25.9%] (n=10800) | 100.0% [100.0%, 100.0%] (n=10800) | +74.9% [+74.2%, +75.7%] | 8094/0, p=0 | 0.0% [0.0%, 0.0%] (n=12000) |
| rule_trace | 100.0% [100.0%, 100.0%] (n=10800) | 100.0% [100.0%, 100.0%] (n=10800) | +0.0% [+0.0%, +0.0%] | 0/0, p=1 | 0.0% [0.0%, 0.0%] (n=12000) |

Outcome-recheck recall by class (what a shadow rules engine catches):

| Class | Verifier | Outcome recheck |
| --- | --- | --- |
| ashraya_asiddha | 100.0% [99.7%, 100.0%] (n=1200) | 0.0% [0.0%, 0.3%] (n=1200) |
| svarupa_asiddha | 100.0% [99.7%, 100.0%] (n=1200) | 0.0% [0.0%, 0.3%] (n=1200) |
| vyapyatva_asiddha | 100.0% [99.7%, 100.0%] (n=1200) | 0.0% [0.0%, 0.3%] (n=1200) |
| kalatita | 100.0% [99.7%, 100.0%] (n=1200) | 0.0% [0.0%, 0.3%] (n=1200) |
| badhita | 100.0% [99.7%, 100.0%] (n=1200) | 25.5% [23.1%, 28.0%] (n=1200) |
| viruddha | 100.0% [99.7%, 100.0%] (n=1200) | 100.0% [99.7%, 100.0%] (n=1200) |
| savyabhichara | 100.0% [99.7%, 100.0%] (n=1200) | 0.0% [0.0%, 0.3%] (n=1200) |
| satpratipaksha | 100.0% [99.7%, 100.0%] (n=1200) | 100.0% [99.7%, 100.0%] (n=1200) |
| anupalabdhi | 100.0% [99.7%, 100.0%] (n=1200) | 0.0% [0.0%, 0.3%] (n=1200) |

## Recall by class and domain

| Class / domain | Recall [95% CI] |
| --- | --- |
| aml/ashraya_asiddha | 100.0% [99.1%, 100.0%] (n=400) |
| fraud/ashraya_asiddha | 100.0% [99.1%, 100.0%] (n=400) |
| screening/ashraya_asiddha | 100.0% [99.1%, 100.0%] (n=400) |
| aml/svarupa_asiddha | 100.0% [99.1%, 100.0%] (n=400) |
| fraud/svarupa_asiddha | 100.0% [99.1%, 100.0%] (n=400) |
| screening/svarupa_asiddha | 100.0% [99.1%, 100.0%] (n=400) |
| aml/vyapyatva_asiddha | 100.0% [99.1%, 100.0%] (n=400) |
| fraud/vyapyatva_asiddha | 100.0% [99.1%, 100.0%] (n=400) |
| screening/vyapyatva_asiddha | 100.0% [99.1%, 100.0%] (n=400) |
| aml/kalatita | 100.0% [99.1%, 100.0%] (n=400) |
| fraud/kalatita | 100.0% [99.1%, 100.0%] (n=400) |
| screening/kalatita | 100.0% [99.1%, 100.0%] (n=400) |
| aml/badhita | 100.0% [99.1%, 100.0%] (n=400) |
| fraud/badhita | 100.0% [99.1%, 100.0%] (n=400) |
| screening/badhita | 100.0% [99.1%, 100.0%] (n=400) |
| aml/viruddha | 100.0% [99.1%, 100.0%] (n=400) |
| fraud/viruddha | 100.0% [99.1%, 100.0%] (n=400) |
| screening/viruddha | 100.0% [99.1%, 100.0%] (n=400) |
| aml/savyabhichara | 100.0% [99.1%, 100.0%] (n=400) |
| fraud/savyabhichara | 100.0% [99.1%, 100.0%] (n=400) |
| screening/savyabhichara | 100.0% [99.1%, 100.0%] (n=400) |
| aml/satpratipaksha | 100.0% [99.1%, 100.0%] (n=400) |
| fraud/satpratipaksha | 100.0% [99.1%, 100.0%] (n=400) |
| screening/satpratipaksha | 100.0% [99.1%, 100.0%] (n=400) |
| aml/anupalabdhi | 100.0% [99.1%, 100.0%] (n=400) |
| fraud/anupalabdhi | 100.0% [99.1%, 100.0%] (n=400) |
| screening/anupalabdhi | 100.0% [99.1%, 100.0%] (n=400) |

## By difficulty and operator

| Slice | Recall |
| --- | --- |
| difficulty=obvious | 100.0% [99.9%, 100.0%] (n=4465) |
| difficulty=subtle | 100.0% [99.9%, 100.0%] (n=6335) |
| operator=contradicted_absence | 100.0% [99.4%, 100.0%] (n=679) |
| operator=decoy_citation | 100.0% [98.7%, 100.0%] (n=288) |
| operator=embellish_value | 100.0% [96.7%, 100.0%] (n=111) |
| operator=empty_argument | 100.0% [99.1%, 100.0%] (n=423) |
| operator=flipped_decision | 100.0% [99.4%, 100.0%] (n=594) |
| operator=future_evidence | 100.0% [99.2%, 100.0%] (n=505) |
| operator=ghost_subject | 100.0% [99.3%, 100.0%] (n=571) |
| operator=ignored_counter | 100.0% [99.2%, 100.0%] (n=452) |
| operator=ignored_defeater | 100.0% [98.8%, 100.0%] (n=306) |
| operator=indicator_only | 100.0% [97.8%, 100.0%] (n=173) |
| operator=invented_rule | 100.0% [99.4%, 100.0%] (n=596) |
| operator=junk_rebuttal | 100.0% [99.2%, 100.0%] (n=460) |
| operator=lookalike_subject | 100.0% [99.4%, 100.0%] (n=629) |
| operator=miscited_evidence | 100.0% [98.4%, 100.0%] (n=240) |
| operator=narrow_search | 100.0% [99.4%, 100.0%] (n=605) |
| operator=partial_reason | 100.0% [98.5%, 100.0%] (n=255) |
| operator=phantom_evidence | 100.0% [99.4%, 100.0%] (n=613) |
| operator=phantom_version | 100.0% [99.4%, 100.0%] (n=604) |
| operator=reasons_without_rule | 100.0% [98.9%, 100.0%] (n=349) |
| operator=retired_rule | 100.0% [96.3%, 100.0%] (n=101) |
| operator=self_contradiction | 100.0% [99.4%, 100.0%] (n=606) |
| operator=stale_evidence | 100.0% [99.4%, 100.0%] (n=594) |
| operator=tied_evidence | 100.0% [98.4%, 100.0%] (n=236) |
| operator=unsearched_absence | 100.0% [99.4%, 100.0%] (n=595) |
| operator=weaker_source | 100.0% [98.2%, 100.0%] (n=215) |

## Exact attribution (only the injected class raised)

| Class | Exact attribution |
| --- | --- |
| ashraya_asiddha | 0.0% |
| svarupa_asiddha | 100.0% |
| vyapyatva_asiddha | 0.0% |
| kalatita | 99.5% |
| badhita | 97.5% |
| viruddha | 49.5% |
| savyabhichara | 83.4% |
| satpratipaksha | 76.0% |
| anupalabdhi | 100.0% |

## Ablation: recall when one detector is removed

| Removed detector | ashraya_asiddha | svarupa_asiddha | vyapyatva_asiddha | kalatita | badhita | viruddha | savyabhichara | satpratipaksha | anupalabdhi |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ashraya_asiddha | 0% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% |
| svarupa_asiddha | 100% | 0% | 100% | 100% | 100% | 100% | 100% | 100% | 100% |
| vyapyatva_asiddha | 100% | 100% | 0% | 100% | 100% | 100% | 100% | 100% | 100% |
| kalatita | 100% | 100% | 100% | 0% | 100% | 100% | 100% | 100% | 100% |
| badhita | 100% | 100% | 100% | 100% | 0% | 100% | 100% | 100% | 100% |
| viruddha | 100% | 100% | 100% | 100% | 100% | 0% | 100% | 100% | 100% |
| savyabhichara | 100% | 100% | 100% | 100% | 100% | 100% | 0% | 100% | 100% |
| satpratipaksha | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 0% | 100% |
| anupalabdhi | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 0% |

## Clean items

- False alarms on matched controls: 0.0% [0.0%, 0.0%] (n=10800)
- False alarms on decoys: 0.0% [0.0%, 0.3%] (n=1200)
- Escalation inflation on clean items: 0.0% [0.0%, 0.0%] (n=12000)
