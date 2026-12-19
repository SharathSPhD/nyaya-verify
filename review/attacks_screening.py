import yaml, copy
from datetime import datetime
from nyaya_verify.core.pack import DomainPack
from nyaya_verify.core.verifier import Verifier
from nyaya_verify.core.model import *

pack = DomainPack.model_validate(yaml.safe_load(open('configs/packs/screening.yaml')))
V = Verifier(pack)
T = datetime(2026,6,1,12)
def case(facts_by_ev, searches=()):
    ev=[Evidence(id=f"E{i}",subject="C1",pramana=p,source="s",facts=f,observed_at=datetime(2026,5,1)) for i,(p,f) in enumerate(facts_by_ev)]
    return Case(id="c",domain="screening",decision_time=T,entities=[Entity(id="C1",kind="customer")],evidence=ev,searches=list(searches))
def arg(thesis, hetu, rules, decision, rebut=(), absence=()):
    return Argument(case_id="c",pratijna=Pratijna(subject="C1",predicate="identity",value=thesis),
        hetu=[Hetu(id=f"h{i}",subject="C1",attr=a,value=v,evidence_refs=["E0"]) for i,(a,v) in enumerate(hetu)],
        udaharana=[RuleRef(rule_id=r,version=1) for r in rules],nigamana=Nigamana(decision=decision),
        rebuttals=[Rebuttal(rule_id=r,reason="x") for r in rebut],absence_claims=list(absence))
def show(name,c,a):
    t=V.verify(c,a); print(f"{name:55s} verdict={t.verdict:8s} faults={sorted(t.fault_classes)}")

# A: empty argument, wrong-direction decision
c=case([("pratyaksha",{"id_number_match":True,"name_similarity":0.3})])   # truth: ID match => match => block
show("A0 correct gold (match via SCR-ID-MATCH)",c,arg("match",[("id_number_match",True)],["SCR-ID-MATCH"],"block_and_report"))
show("A1 WRONG decision clear, NO rules, NO hetu",c,arg("non_match",[],[],"clear"))
show("A2 WRONG decision clear, rules empty, hetu bogus-but-true",c,arg("non_match",[("name_similarity",0.3)],[],"clear"))
# A3: cite weak rule that holds, ignoring stronger ID-MATCH(3)
show("A3 cites NAME-WEAK only (pri2) while ID-MATCH(3) holds",c,arg("non_match",[("name_similarity",0.3)],["SCR-NAME-WEAK"],"clear"))
# B: satpratipaksha rival rule; decoy-rule inflation
c2=case([("pratyaksha",{"name_similarity":0.7,"alias_evidence":True,"dob_gap_years":0.5})])
base=arg("non_match",[("name_similarity",0.7)],["SCR-NAME-WEAK"],"clear")
show("B0 non_match via NAME-WEAK, rival ALIAS-MATCH(2) holds",c2,base)
show("B1 same + cites unsatisfied SCR-ID-MISMATCH(3) as decoy",c2,arg("non_match",[("name_similarity",0.7)],["SCR-NAME-WEAK","SCR-ID-MISMATCH"],"clear"))
show("B2 same + rebuttal naming rival with junk reason",c2,arg("non_match",[("name_similarity",0.7)],["SCR-NAME-WEAK"],"clear",rebut=["SCR-ALIAS-MATCH"]))
# C: indicator-only thesis w/ extra vyapti not satisfied
c3=case([("pratyaksha",{"nationality_match":False,"dob_gap_years":0.2,"name_similarity":0.95})])
show("C0 truth is match (NAME-DOB-MATCH holds); agent says non_match via indicator",c3,arg("non_match",[("nationality_match",False)],["SCR-NAT-MISMATCH"],"clear"))
show("C1 same + decoy vyapti NAME-WEAK unsatisfied",c3,arg("non_match",[("nationality_match",False),("name_similarity",0.95)],["SCR-NAT-MISMATCH","SCR-NAME-WEAK"],"clear"))
# D: unsupported thesis, no rule holds at all
c4=case([("pratyaksha",{"name_similarity":0.85,"dob_gap_years":3})])  # no vyapti applies except DOB-NONMATCH v2 needs alias_evidence
show("D0 nothing decisive; agent claims match w/ no rule",c4,arg("match",[("name_similarity",0.85)],[],"block_and_report"))
# E: omit absence claim entirely
show("E0 clear with no absence claim at all",c2,arg("non_match",[("name_similarity",0.7)],["SCR-NAME-WEAK"],"clear",rebut=["SCR-ALIAS-MATCH"]))
