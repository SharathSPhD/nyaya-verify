"""Shared fixtures: a tiny, hand-written domain pack and case used across core tests."""
from datetime import datetime

import pytest

from nyaya_verify.core.model import (
    AbsenceClaim,
    Argument,
    Case,
    Entity,
    Evidence,
    Hetu,
    Nigamana,
    Pratijna,
    RuleRef,
    SearchRecord,
)
from nyaya_verify.core.pack import DomainPack

TINY_PACK = {
    "name": "tiny",
    "predicates": {"identity": ["match", "non_match"]},
    "decisions": {"identity": {"match": "escalate_true_match", "non_match": "clear"}},
    "pramana_precedence": ["pratyaksha", "shabda", "anumana", "upamana"],
    "absence_requirements": {
        "other_list_hits": {"sources": ["UN", "OFAC"], "min_variants": 3, "window_days": 30}
    },
    "rules": [
        {"id": "ID-MATCH", "version": 1, "kind": "vyapti", "priority": 3,
         "effective_from": "2020-01-01", "conclusion": {"predicate": "identity", "value": "match"},
         "when": {"all": [{"attr": "id_number_match", "op": "eq", "value": True}]}},
        {"id": "DOB-NONMATCH", "version": 2, "kind": "vyapti", "priority": 2,
         "effective_from": "2025-07-01",
         "conclusion": {"predicate": "identity", "value": "non_match"},
         "when": {"all": [{"attr": "dob_gap_years", "op": "gt", "value": 2},
                          {"attr": "alias_evidence", "op": "eq", "value": False}]}},
        {"id": "DOB-NONMATCH", "version": 1, "kind": "vyapti", "priority": 2,
         "effective_from": "2020-01-01", "effective_to": "2025-06-30",
         "conclusion": {"predicate": "identity", "value": "non_match"},
         "when": {"all": [{"attr": "dob_gap_years", "op": "gt", "value": 1}]}},
        {"id": "NAME-STRONG", "version": 1, "kind": "vyapti", "priority": 2,
         "effective_from": "2020-01-01", "conclusion": {"predicate": "identity", "value": "match"},
         "when": {"all": [{"attr": "name_similarity", "op": "ge", "value": 0.92},
                          {"attr": "dob_gap_years", "op": "le", "value": 1}]}},
        {"id": "NAT-MISMATCH", "version": 1, "kind": "indicator", "priority": 1,
         "effective_from": "2020-01-01",
         "conclusion": {"predicate": "identity", "value": "non_match"},
         "when": {"all": [{"attr": "nationality_match", "op": "eq", "value": False}]}},
    ],
}

T = datetime(2026, 6, 1, 12, 0)


@pytest.fixture
def pack() -> DomainPack:
    return DomainPack.model_validate(TINY_PACK)


@pytest.fixture
def case() -> Case:
    return Case(
        id="c1", domain="tiny", decision_time=T,
        entities=[Entity(id="C1", kind="customer"), Entity(id="L1", kind="list_entry")],
        evidence=[
            Evidence(id="E1", subject="C1", pramana="pratyaksha", source="kyc",
                     facts={"dob_gap_years": 5, "alias_evidence": False, "id_number_match": False},
                     observed_at=datetime(2026, 5, 1)),
            Evidence(id="E2", subject="C1", pramana="upamana", source="matcher",
                     facts={"name_similarity": 0.88}, observed_at=datetime(2026, 5, 30)),
            Evidence(id="E3", subject="C1", pramana="shabda", source="registry",
                     facts={"nationality_match": False}, observed_at=datetime(2026, 5, 2)),
        ],
        searches=[SearchRecord(id="S1", pratiyogin="other_list_hits", subject="C1",
                               sources=["UN", "OFAC", "EU"], variants_checked=4,
                               window_from=datetime(2026, 5, 1), window_to=T)],
    )


@pytest.fixture
def gold(case) -> Argument:
    return Argument(
        case_id=case.id,
        pratijna=Pratijna(subject="C1", predicate="identity", value="non_match"),
        hetu=[Hetu(id="h1", subject="C1", attr="dob_gap_years", value=5, evidence_refs=["E1"]),
              Hetu(id="h2", subject="C1", attr="alias_evidence", value=False,
                   evidence_refs=["E1"])],
        udaharana=[RuleRef(rule_id="DOB-NONMATCH", version=2)],
        nigamana=Nigamana(decision="clear"),
        rebuttals=[],
        absence_claims=[AbsenceClaim(pratiyogin="other_list_hits", subject="C1",
                                     search_ref="S1")],
    )
