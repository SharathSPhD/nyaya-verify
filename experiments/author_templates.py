"""Have an LLM author independent scenario templates (direction A).

The author never sees the verifier, the detectors or the fault taxonomy. It is given a theme and
structural constraints drawn here, and returns a decision policy as JSON. Output is validated for
well-formedness only. usage: python experiments/author_templates.py N [--model M] [--out DIR]
"""
from __future__ import annotations

import json
import os
import random
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import anthropic

from nyaya_verify.synth.templates import TemplateSpec, validate

ROOT = Path(__file__).parents[1]
THEMES = ["sanctions name screening of retail customers", "sanctions screening of corporate counterparties", "PEP screening at onboarding", "AML transaction monitoring for retail accounts", "AML monitoring of money service businesses", "trade-based money laundering review", "correspondent banking due diligence", "crypto exchange travel-rule alerts", "crypto mixer exposure review", "card-not-present fraud authorisation", "account takeover detection", "authorised push payment scam review", "mule account detection", "synthetic identity onboarding fraud", "first-party credit application fraud", "check deposit fraud", "insurance claim fraud triage", "healthcare billing fraud", "procurement and invoice fraud", "insider trading surveillance", "market manipulation (spoofing) alerts", "bribery and corruption payment review", "charity and NPO transaction review", "real-estate purchase AML review", "casino and gaming AML", "precious metals dealer monitoring", "cross-border remittance monitoring", "payroll card misuse", "merchant onboarding risk (high-risk merchants)", "chargeback and friendly-fraud review", "elder financial exploitation alerts", "romance and investment scam victim detection", "shell company beneficial-ownership review", "dual-use goods export screening", "vessel and shipping sanctions evasion", "sanctions evasion via third countries", "SAR narrative eligibility review", "currency transaction report structuring", "private banking source-of-wealth review", "e-wallet top-up abuse", "BNPL fraud review", "loan stacking detection", "tax-evasion indicator review (CRS/FATCA)", "human-trafficking financial indicators", "wildlife-trafficking proceeds indicators", "cash-intensive business monitoring", "fintech partner-bank program review", "ATM jackpotting and cash-out alerts", "SIM-swap fraud", "business email compromise payment hold", "employee expense fraud"]
SYSTEM = """You design realistic, internally consistent decision policies for financial-crime alert review. Output ONLY one JSON object, no prose, no code fences."""
SHAPE = """JSON shape:
{"name": "<snake_case unique name>", "theme": "<one sentence>", "subject_kind": "<customer|account|payment|merchant|...>",
 "attributes": [{"name": "<snake_case>", "type": "bool|int|float|enum", "min": <num, numeric only>, "max": <num>, "values": ["..."] (enum only),
                 "pramana": "pratyaksha|anumana|shabda|upamana", "source": "<system name>"}],
 "predicate": {"name": "<e.g. suspicion>", "values": ["<positive outcome>", "<negative outcome>"],
               "decisions": {"<positive outcome>": "<action>", "<negative outcome>": "<action>"}, "escalate": "<escalation action>"},
 "rules": [{"id": "<RULE-ID>", "version": 1, "kind": "vyapti|indicator", "priority": <int 1-5>, "effective_from": "YYYY-MM-DD", "effective_to": null or "YYYY-MM-DD",
            "conclusion": "<one of predicate.values>",
            "conditions": [{"attr": "<attribute name>", "op": "eq|ne|gt|ge|lt|le|in", "value": <json>}]}],
 "absence": [{"attr": "<a bool attribute whose false value means 'nothing was found'>", "sources": ["<db>", "..."], "min_variants": <int>, "window_days": <int>}]}
Meaning: a "vyapti" rule is a firm policy rule that can decide a case by itself; an "indicator" is a red flag that is not decisive alone. A higher priority number wins over a lower one. pramana: pratyaksha = directly observed system record, anumana = model/inferred score, shabda = third-party/testimony document, upamana = analogy/peer-comparison. ops gt/ge/lt/le only on int/float; eq/ne on bool/enum; in on enum with a list. Dates in 2019-2026; the policy is evaluated on 2026-06-01."""


def draw_constraints(rng: random.Random) -> dict:
    return {"n_attributes": rng.randint(8, 14), "n_rules": rng.randint(6, 10),
            "max_conditions_per_rule": rng.choice([2, 3, 3, 4]),
            "n_enum_attributes": rng.randint(0, 3), "n_absence_requirements": rng.choice([1, 1, 2]),
            "priority_levels": rng.choice([3, 4, 5]),
            "has_retired_rule_with_successor_version": rng.random() < 0.7,
            "has_two_opposing_rules_of_same_priority": rng.random() < 0.7,
            "has_rule_that_overrides_others_for_negative_outcome": rng.random() < 0.8}


FORCE = os.environ.get("FORCE_PAIR") == "1"
PAIR = (" Include two firm 'vyapti' rules with the SAME priority and OPPOSITE conclusions, whose conditions use "
        "disjoint sets of attributes (so both can hold together in one real case, which then needs human escalation).")


def prompt(theme, cons, k):
    if FORCE:
        cons = {**cons, "has_two_opposing_rules_of_same_priority": True}
    return (PAIR if FORCE else "") + (f"Design decision policy #{k} for: {theme}.\nStructural constraints (follow them): "
            f"{json.dumps(cons)}.\nAt least one rule of each outcome must be a firm 'vyapti'; at least one rule is an 'indicator'. "
            f"Use realistic attribute names and thresholds for the theme; vary the policy from typical textbook examples. "
            f"Rule conditions must reference only the attributes you define.\n{SHAPE}")


def author(i: int, model: str, out: Path, seed: int):
    path = out / f"t{i:03d}.json"
    if path.exists():
        return i, "cached", 0
    rng = random.Random(f"{seed}:{i}")
    theme, cons = THEMES[i % len(THEMES)], draw_constraints(rng)
    client = anthropic.Anthropic(api_key=os.environ["MA_ANTHROPIC_API_KEY"])
    msgs = [{"role": "user", "content": prompt(theme, cons, i)}]
    toks = 0
    for attempt in range(3):
        r = client.messages.create(model=model, max_tokens=6000, system=SYSTEM, messages=msgs)
        toks += r.usage.output_tokens
        txt = next(b.text for b in r.content if b.type == "text")
        try:
            d = json.loads(txt[txt.find("{"):txt.rfind("}") + 1])
            d["name"] = f"t{i:03d}_{d.get('name', 'x')}"[:60]
            spec = TemplateSpec.model_validate(d)
            probs = validate(spec)
        except Exception as e:  # noqa: BLE001
            probs = [f"parse/schema error: {str(e)[:300]}"]
        if not probs:
            path.write_text(json.dumps({**spec.model_dump(), "_constraints": cons, "_theme": theme}, indent=1))
            return i, "ok", toks
        msgs += [{"role": "assistant", "content": txt},
                 {"role": "user", "content": "Problems: " + "; ".join(probs[:8]) + ". Return the corrected full JSON only."}]
    return i, "failed", toks


if __name__ == "__main__":
    n = int(sys.argv[1])
    START = int(sys.argv[sys.argv.index('--start') + 1]) if '--start' in sys.argv else 0
    model = sys.argv[sys.argv.index("--model") + 1] if "--model" in sys.argv else "claude-sonnet-5-5"
    out = Path(sys.argv[sys.argv.index("--out") + 1]) if "--out" in sys.argv else ROOT / "templates" / "raw"
    out.mkdir(parents=True, exist_ok=True)
    if "MA_ANTHROPIC_API_KEY" not in os.environ:
        os.environ["MA_ANTHROPIC_API_KEY"] = os.environ.get("MA_ANTHROOIC_KEY", "")
    with ThreadPoolExecutor(int(os.environ.get('WORKERS', 8))) as ex:
        res = list(ex.map(lambda i: author(i, model, out, 11), (range(n - 1, -1, -1) if '--rev' in sys.argv else range(START, n))))
    print({s: sum(1 for _, x, _ in res if x == s) for s in ("ok", "cached", "failed")}, "out_tokens", sum(t for *_, t in res))
