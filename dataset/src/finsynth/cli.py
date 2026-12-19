from __future__ import annotations

import argparse
import json
from pathlib import Path

from .release import SIZES, generate


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="finsynth")
    p.add_argument("--size", choices=list(SIZES), default="small")
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--variants", action="store_true", help="AML evasion variants: split_hops cycles, long_dwell pass-through (schemes get variant/evasion)")
    p.add_argument("--extended-variants", action="store_true", help="also: cycle long_dwell, structuring split_accounts, smurfing two_collectors (implies --variants)")
    p.add_argument("--templates", type=Path, help="directory with dev/test/fresh policy templates: also writes policy documents and outcome histories")
    p.add_argument("--outcome-splits", default="dev", help="comma list of splits for outcome histories (all splits is ~80 MB)")
    p.add_argument("--policy-splits", default="dev,test,fresh")
    p.add_argument("--policies-only", action="store_true", help="skip the transaction data")
    a = p.parse_args(argv)
    if not a.policies_only:
        print(json.dumps(generate(a.out, a.size, a.seed, a.variants, a.extended_variants)["counts"], indent=2))
    if a.templates:
        from . import outcomes, policy
        a.out.mkdir(parents=True, exist_ok=True)
        print(policy.build(a.templates, a.out, tuple(a.policy_splits.split(","))), outcomes.build(a.templates, a.out, tuple(a.outcome_splits.split(","))))
        if a.policies_only:
            from .release import write_manifest
            write_manifest(a.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
