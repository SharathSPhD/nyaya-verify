"""Which code is judging: a digest of the installed package's sources, and the git commit where there is one.

`__version__` stays the same across many commits, so it cannot tell two engines apart."""
from __future__ import annotations

import hashlib
import subprocess
from functools import lru_cache
from pathlib import Path

PACKAGE = Path(__file__).parent
ROOT = PACKAGE.parents[1]


@lru_cache(maxsize=1)
def stamp() -> dict:
    h = hashlib.sha256()
    for p in sorted(p for p in PACKAGE.rglob("*") if p.suffix in (".py", ".yaml")):
        data = p.read_bytes()
        h.update(f"{p.relative_to(PACKAGE).as_posix()}\0{len(data)}\0".encode() + data)
    out = {"digest": h.hexdigest()}
    try:
        if (ROOT / ".git").exists():
            out["commit"] = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, check=True,
                                           text=True).stdout.strip()
    except Exception:          # no git here: the digest alone identifies the code
        pass
    return out
