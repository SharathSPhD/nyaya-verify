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
    a = p.parse_args(argv)
    print(json.dumps(generate(a.out, a.size, a.seed)["counts"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
