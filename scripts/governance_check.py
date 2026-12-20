#!/usr/bin/env python3
"""Governance gate (CI): data-file guard, secret scan, licence scan. Exit 1 on any finding.

  python scripts/governance_check.py files     # data-file guard + secret scan over git-tracked files
  python scripts/governance_check.py licences  # licence scan of the installed environment
"""
from __future__ import annotations
import re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAX_BYTES = 20 * 1024 * 1024
BANNED_SUFFIX = {".whl", ".pt", ".pth", ".ckpt", ".safetensors", ".onnx", ".gguf", ".pem", ".key", ".p12"}
BANNED_PARTS = {".remember", ".env"}
# Restricted-data patterns are not hard-coded here. A repository that holds restricted material keeps
# regexes (one per line, `header:` or `row:` prefix) in .governance-restricted.txt, or in the file named by
# GOVERNANCE_RESTRICTED. Without that file only the generic checks run.
import os
def _load_patterns():
    f = Path(os.environ.get("GOVERNANCE_RESTRICTED", ROOT / ".governance-restricted.txt"))
    hdr, row = [], []
    if f.is_file():
        for ln in f.read_text().splitlines():
            if ln.startswith("header:"): hdr.append(re.compile(ln[7:], re.I))
            elif ln.startswith("row:"): row.append(re.compile(ln[4:], re.I | re.M))
    return hdr, row
RESTRICTED_HEADERS, CONVERTED_ROWS = _load_patterns()
RESTRICTED_PATH = ()
NC_LICENCE = re.compile(r"non-?commercial|share-?alike|\bNC\b|BY-SA", re.I)
SECRETS = [re.compile(p) for p in (
    r"sk-ant-[A-Za-z0-9_\-]{30,}", r"gh[pousr]_[A-Za-z0-9]{30,}", r"github_pat_[A-Za-z0-9_]{40,}",
    r"AKIA[0-9A-Z]{16}", r"hf_[A-Za-z0-9]{34}", r"xox[bp]-[A-Za-z0-9\-]{20,}",
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----", r"AIza[0-9A-Za-z_\-]{35}",
)]
# Licences that must not enter the dependency tree unless listed with a reason in docs/THIRD_PARTY.md.
BAD_LICENCE = re.compile(r"\b(AGPL|GPL|SSPL|CC[- ]BY[- ]NC|Non-?Commercial|BUSL|Commons Clause)", re.I)
LICENCE_EXCEPTIONS = {"pygambit": "GPL-2.0+, optional `gt` extra, imported lazily, never vendored or linked into the wheel"}


def tracked() -> list[Path]:
    out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout
    return [ROOT / p for p in out.decode().split("\0") if p and (ROOT / p).is_file()]


def scan(paths: list[Path], root: Path = ROOT) -> list[str]:
    bad: list[str] = []
    for p in paths:
        rel = p.relative_to(root).as_posix()
        if rel.endswith(RESTRICTED_PATH):
            bad.append(f"{rel}: restricted label file")
            continue
        if p.name == "SOURCE.json" and NC_LICENCE.search(p.read_text("utf-8", "ignore")):
            bad.append(f"{rel}: SOURCE.json records a non-commercial or share-alike licence")
            continue
        if p.suffix.lower() in BANNED_SUFFIX or BANNED_PARTS & set(p.parts):
            bad.append(f"{rel}: banned file type or path (weights, wheels, keys, tool state)")
            continue
        size = p.stat().st_size
        if size > MAX_BYTES:
            bad.append(f"{rel}: {size/1e6:.1f} MB exceeds {MAX_BYTES/1e6:.0f} MB limit")
        if p.suffix.lower() in {".csv", ".jsonl", ".json", ".txt", ".md", ".py", ".yaml", ".yml", ".sh", ".cs"} and size < MAX_BYTES:
            head = p.read_bytes()[:400_000].decode("utf-8", "ignore")
            if p.suffix.lower() == ".csv" and any(r.search(head[:300]) for r in RESTRICTED_HEADERS):
                bad.append(f"{rel}: matches a restricted-data header pattern")
            if p.suffix.lower() == ".csv" and any(r.search(head[:200_000]) for r in CONVERTED_ROWS):
                bad.append(f"{rel}: matches a restricted-data row pattern")
            if rel != "scripts/governance_check.py":
                for r in SECRETS:
                    if r.search(head):
                        bad.append(f"{rel}: matches secret pattern {r.pattern[:30]}")
    return bad


def files() -> int:
    bad = scan(tracked())
    for b in bad:
        print("FAIL", b)
    print(f"files: {len(bad)} finding(s)")
    return 1 if bad else 0


def licences() -> int:
    from importlib import metadata
    bad = []
    for d in metadata.distributions():
        name = (d.metadata.get("Name") or "").lower()
        meta = d.metadata
        text = " ".join([meta.get("License-Expression") or "", (meta.get("License") or "")[:200]]
                        + [c for c in (meta.get_all("Classifier") or []) if c.startswith("License ::")])
        if BAD_LICENCE.search(text) and name not in LICENCE_EXCEPTIONS:
            bad.append(f"{name}: {text.strip()[:100]}")
    for b in bad:
        print("FAIL", b)
    print(f"licences: {len(bad)} finding(s); excepted: {', '.join(LICENCE_EXCEPTIONS)}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit({"files": files, "licences": licences}[sys.argv[1] if len(sys.argv) > 1 else "files"]())
