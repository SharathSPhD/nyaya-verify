"""Versioned model registry: one JSON card per offered model under models/registry/ (cards are committed, weights are not).

A card is only written by `make_card` from a benchmark result file, so every number on it is traceable to a run. Fields that
a buyer needs: version, algorithm and library versions, training data and its licence, evaluation protocol and results on
twin AND external data, known limitations, and the weights' sha256. Served at GET /v1/models and /v1/models/{id}.
"""
from __future__ import annotations

import hashlib
import json
from datetime import date
from pathlib import Path

REGISTRY = Path(__file__).resolve().parents[3] / "models" / "registry"
REQUIRED = ("id", "version", "layer", "algorithm", "training_data", "evaluation", "limitations", "licence")


def load_cards(root: Path | None = None) -> dict[str, dict]:
    root = root or REGISTRY
    out = {}
    for p in sorted(root.glob("*.json")) if root.exists() else []:
        c = json.loads(p.read_text())
        missing = [k for k in REQUIRED if k not in c]
        if missing:
            raise ValueError(f"{p.name}: card missing {missing}")
        out[f"{c['id']}@{c['version']}"] = c
    return out


def sha256(path: str | Path) -> str:
    h = hashlib.sha256()
    h.update(Path(path).read_bytes())
    return h.hexdigest()


def make_card(model_id: str, version: str, algo: str, params: dict, evaluation: dict, training_data: dict,
              limitations: list[str], weights: str | Path | None = None, libs: dict | None = None) -> dict:
    return {"id": model_id, "version": version, "layer": "ml", "algorithm": algo, "params": params, "libraries": libs or {},
            "training_data": training_data, "evaluation": evaluation, "limitations": limitations,
            "weights_sha256": sha256(weights) if weights and Path(weights).exists() else None,
            "licence": {"code": "see repository LICENSE", "weights": training_data.get("weights_licence", "unspecified"),
                        "note": training_data.get("licence_note", "")},
            "issued": date.today().isoformat()}


def card_markdown(c: dict) -> str:
    ev = json.dumps(c["evaluation"], indent=1, default=str)
    return (f"# Model card: {c['id']} {c['version']}\n\nLayer: {c['layer']}. Algorithm: {c['algorithm']} {json.dumps(c.get('params', {}))}.\n\n"
            f"## Training data\n{json.dumps(c['training_data'], indent=1)}\n\n## Evaluation\n```json\n{ev}\n```\n\n"
            "## Limitations\n" + "\n".join(f"- {x}" for x in c["limitations"]) +
            f"\n\n## Licence\n{json.dumps(c['licence'])}\n\nWeights sha256: {c.get('weights_sha256')}\n")
