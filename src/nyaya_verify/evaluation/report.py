"""Markdown report: objectives first, then pivots, comparisons, ablation, breakdowns."""
from __future__ import annotations


def _pct(s):
    return f"{s['p']:.1%} [{s['lo']:.1%}, {s['hi']:.1%}] (n={s['n']})" if s["n"] else "n/a"


def render(m: dict, objs: list[dict], piv: list[dict], comp: dict, abl: dict | None,
           manifest: dict) -> str:
    L = ["# nyaya-verify benchmark report (regression suite)", "",
         "> **How to read this.** The synthetic items are generated from the same rules, record "
         "resolution and decision tables the detectors use, and the fault operators were written "
         "against the same specification. Pass rates here are *regression* evidence (the verifier "
         "still detects what it was built to detect, with no false alarms on gold arguments by "
         "construction). They are not an estimate of detection on unseen faults. See the adversarial "
         "suite (`tests/test_adversarial.py`) and the live arms ((private research report, not part of this repository)) for validation "
         "evidence, and the cluster table below for the effective sample size.", ""]
    L += [f"Dataset sha256 `{manifest.get('sha256', '')[:16]}`, seed {manifest.get('seed')}, "
          f"{m['n_faults']} faulty items, {m['n_clean']} clean items (controls + decoys).", ""]
    met = sum(o["status"].startswith("met") for o in objs)
    L += ["## Objectives", "", f"{met} of {len(objs)} objectives met at the point estimate. "
          "Intervals are Wilson 95%. A miss is a pivot signal, not a stop.", "",
          "| Objective | Estimate | Status |", "| --- | --- | --- |"]
    for o in objs:
        L.append(f"| {o['objective']} | {_pct(o)} | {o['status']} |")
    if m.get("clustered_recall"):
        L += ["", "## Recall with dependence accounted for", "",
              "Items are mutations of generated worlds that come from a few scenario templates. "
              "`worlds` is a cluster bootstrap over source worlds (trivial when every fault has its "
              "own world); `templates` is a Wilson interval treating each domain/scenario template "
              "as one trial that succeeds only if every item in it is detected. Templates are the "
              "honest sample size for generalisation.", "",
              "| Class | Items | Worlds | Worlds bootstrap 95% | Templates (all-hit/total) | Templates Wilson 95% |",
              "| --- | --- | --- | --- | --- | --- |"]
        for cls, c in m["clustered_recall"].items():
            t = c["template_level"]
            L.append(f"| {cls} | {c['n_items']} | {c['n_worlds']} | "
                     f"[{c['world_bootstrap'][0]:.1%}, {c['world_bootstrap'][1]:.1%}] | "
                     f"{t['clusters_all_hit']}/{t['clusters']} | [{t['lo']:.1%}, {t['hi']:.1%}] |")
    L += ["", "## Pivot diagnostics", ""]
    if not piv:
        L.append("No class is below target. Next lever: harder operators and real-agent faults.")
    for p in piv:
        L += [f"- **{p['class']}** recall {p['recall']:.1%}, {p['misses']} misses. "
              f"By operator {p['by_operator']}; by domain {p['by_domain']}; "
              f"detected instead {p['detected_instead']}. Lever: {p['lever']}"]
    L += ["", "## Verifier vs baselines (all faulty items)", "",
          "| Baseline | Baseline detection | Verifier detection | Difference [95% CI] | McNemar b/c, p | Baseline false alarms |",
          "| --- | --- | --- | --- | --- | --- |"]
    for n, c in comp.items():
        L.append(f"| {n} | {_pct(c['baseline_detection'])} | {_pct(c['verifier_detection'])} | "
                 f"{c['diff']:+.1%} [{c['diff_ci'][0]:+.1%}, {c['diff_ci'][1]:+.1%}] | "
                 f"{c['mcnemar_b_c'][0]}/{c['mcnemar_b_c'][1]}, p={c['mcnemar_p']:.2g} | "
                 f"{_pct(c['baseline_false_alarm'])} |")
    L += ["", "Outcome-recheck recall by class (what a shadow rules engine catches):", "",
          "| Class | Verifier | Outcome recheck |", "| --- | --- | --- |"]
    for cls, s in m["recall_per_class"].items():
        b = comp["outcome_recheck"]["baseline_recall_per_class"].get(cls)
        L.append(f"| {cls} | {_pct(s)} | {_pct(b) if b else 'n/a'} |")
    L += ["", "## Recall by class and domain", "", "| Class / domain | Recall [95% CI] |",
          "| --- | --- |"]
    for k, s in m["recall_per_domain_class"].items():
        L.append(f"| {k} | {_pct(s)} |")
    L += ["", "## By difficulty and operator", "", "| Slice | Recall |", "| --- | --- |"]
    for k, s in m["by_difficulty"].items():
        L.append(f"| difficulty={k} | {_pct(s)} |")
    for k, s in m["by_operator"].items():
        L.append(f"| operator={k} | {_pct(s)} |")
    L += ["", "## Exact attribution (only the injected class raised)", "",
          "| Class | Exact attribution |", "| --- | --- |"]
    for cls, s in m["recall_per_class"].items():
        L.append(f"| {cls} | {s['exact_attribution']:.1%} |")
    if abl:
        classes = list(m["recall_per_class"])
        L += ["", "## Ablation: recall when one detector is removed", "",
              "| Removed detector | " + " | ".join(classes) + " |",
              "| --- |" + " --- |" * len(classes)]
        for det, rec in abl.items():
            L.append(f"| {det} | " + " | ".join(f"{rec.get(c, 0):.0%}" for c in classes) + " |")
    L += ["", "## Clean items", "",
          f"- False alarms on matched controls: {_pct(m['false_alarm_control'])}",
          f"- False alarms on decoys: {_pct(m['false_alarm_decoy'])}",
          f"- Escalation inflation on clean items: {_pct(m['escalation_inflation'])}", ""]
    return "\n".join(L)
