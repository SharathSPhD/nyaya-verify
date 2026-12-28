"""Versioned wire schemas (JSON Schema) for the verifier's inputs and outputs.

Contract: MAJOR changes break integrators; MINOR additions are optional fields only. A reader accepts
any document whose MAJOR matches (`check_compatible`), so agents built against 1.0 keep working
against a 1.x platform (TRIZ: dynamics + prior action, a tolerant reader instead of lockstep upgrades).
"""
from __future__ import annotations

from .core.model import SCHEMA_VERSION, Argument, Case
from .core.pack import DomainPack

TRACE_SCHEMA = {
    "title": "Trace", "type": "object",
    "required": ["case_id", "domain", "verdict", "findings", "config_hash"],
    "properties": {
        "case_id": {"type": "string"}, "domain": {"type": "string"},
        "verdict": {"enum": ["accept", "repair", "escalate", "reject"]},
        "outcome": {"enum": ["accepted", "checked_text_unread", "repair", "escalate", "reject"]},
        "findings": {"type": "array", "items": {
            "type": "object",
            "required": ["hetvabhasa", "subtype", "member", "message", "severity"],
            "properties": {"hetvabhasa": {"type": "string"}, "subtype": {"type": "string"},
                           "member": {"type": "string"}, "message": {"type": "string"},
                           "refs": {"type": "array", "items": {"type": "string"}},
                           "severity": {"enum": ["fault", "warning"]}}}},
        "detectors_run": {"type": "array", "items": {"type": "string"}},
        "timings_ms": {"type": "object"}, "config_hash": {"type": "string"},
        "sublations": {"type": "array"}, "mistimed": {"type": "array"}, "contested": {"type": "array"},
        "not_checked": {"type": "array", "description": "rules that lacked a fact, with the facts not supplied; "
                        "changes no verdict. An accept with entries here was not a full check"},
    },
}


def schemas() -> dict[str, dict]:
    out = {"case": Case.model_json_schema(), "argument": Argument.model_json_schema(),
           "pack": DomainPack.model_json_schema(), "trace": TRACE_SCHEMA}
    return out


def major(version: str) -> int:
    return int(str(version).split(".")[0])


def check_compatible(doc_version: str) -> None:
    if major(doc_version) != major(SCHEMA_VERSION):
        raise ValueError(f"schema_version {doc_version} is incompatible with platform {SCHEMA_VERSION}")
