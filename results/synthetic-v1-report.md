# nyaya-verify benchmark report

Dataset sha256 `bf4570849b17b924`, seed 20261218, 10800 faulty items, 12000 clean items (controls + decoys).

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

## Pivot diagnostics

No class is below target. Next lever: harder operators and real-agent faults.

## Verifier vs baselines (all faulty items)

| Baseline | Baseline detection | Verifier detection | Difference [95% CI] | McNemar b/c, p | Baseline false alarms |
| --- | --- | --- | --- | --- | --- |
| format_only | 0.0% [0.0%, 0.0%] (n=10800) | 100.0% [100.0%, 100.0%] (n=10800) | +100.0% [+100.0%, +100.0%] | 10800/0, p=0 | 0.0% [0.0%, 0.0%] (n=12000) |
| outcome_recheck | 25.1% [24.3%, 25.9%] (n=10800) | 100.0% [100.0%, 100.0%] (n=10800) | +74.9% [+74.1%, +75.7%] | 8092/0, p=0 | 0.8% [0.7%, 1.0%] (n=12000) |

Outcome-recheck recall by class (what a shadow rules engine catches):

| Class | Verifier | Outcome recheck |
| --- | --- | --- |
| ashraya_asiddha | 100.0% [99.7%, 100.0%] (n=1200) | 0.0% [0.0%, 0.3%] (n=1200) |
| svarupa_asiddha | 100.0% [99.7%, 100.0%] (n=1200) | 0.0% [0.0%, 0.3%] (n=1200) |
| vyapyatva_asiddha | 100.0% [99.7%, 100.0%] (n=1200) | 0.0% [0.0%, 0.3%] (n=1200) |
| kalatita | 100.0% [99.7%, 100.0%] (n=1200) | 0.0% [0.0%, 0.3%] (n=1200) |
| badhita | 100.0% [99.7%, 100.0%] (n=1200) | 25.7% [23.3%, 28.2%] (n=1200) |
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
| difficulty=obvious | 100.0% [99.9%, 100.0%] (n=4350) |
| difficulty=subtle | 100.0% [99.9%, 100.0%] (n=6450) |
| operator=contradicted_absence | 100.0% [99.4%, 100.0%] (n=679) |
| operator=embellish_value | 100.0% [97.7%, 100.0%] (n=162) |
| operator=flipped_decision | 100.0% [99.4%, 100.0%] (n=584) |
| operator=future_evidence | 100.0% [99.2%, 100.0%] (n=506) |
| operator=ghost_subject | 100.0% [99.3%, 100.0%] (n=571) |
| operator=ignored_counter | 100.0% [99.7%, 100.0%] (n=1200) |
| operator=ignored_defeater | 100.0% [98.8%, 100.0%] (n=308) |
| operator=indicator_only | 100.0% [99.2%, 100.0%] (n=476) |
| operator=invented_rule | 100.0% [99.4%, 100.0%] (n=599) |
| operator=lookalike_subject | 100.0% [99.4%, 100.0%] (n=629) |
| operator=miscited_evidence | 100.0% [99.1%, 100.0%] (n=415) |
| operator=narrow_search | 100.0% [99.4%, 100.0%] (n=605) |
| operator=partial_reason | 100.0% [99.5%, 100.0%] (n=724) |
| operator=phantom_evidence | 100.0% [99.4%, 100.0%] (n=623) |
| operator=phantom_version | 100.0% [99.4%, 100.0%] (n=601) |
| operator=retired_rule | 100.0% [96.3%, 100.0%] (n=100) |
| operator=self_contradiction | 100.0% [99.4%, 100.0%] (n=616) |
| operator=stale_evidence | 100.0% [99.4%, 100.0%] (n=594) |
| operator=unsearched_absence | 100.0% [99.4%, 100.0%] (n=595) |
| operator=weaker_source | 100.0% [98.2%, 100.0%] (n=213) |

## Exact attribution (only the injected class raised)

| Class | Exact attribution |
| --- | --- |
| ashraya_asiddha | 100.0% |
| svarupa_asiddha | 100.0% |
| vyapyatva_asiddha | 100.0% |
| kalatita | 100.0% |
| badhita | 97.3% |
| viruddha | 100.0% |
| savyabhichara | 94.4% |
| satpratipaksha | 100.0% |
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
