exec(open('review/attacks_screening.py').read().split("# A:")[0])
# tie: two same-pramana same-time evidences disagree on id_number_match
ev=[Evidence(id="E0",subject="C1",pramana="pratyaksha",source="s",facts={"id_number_match":True},observed_at=datetime(2026,5,1)),
    Evidence(id="E1",subject="C1",pramana="pratyaksha",source="s",facts={"id_number_match":False,"alias_evidence":False},observed_at=datetime(2026,5,1))]
for order in (ev, ev[::-1]):
    c=Case(id="c",domain="screening",decision_time=T,entities=[Entity(id="C1")],evidence=order)
    a=Argument(case_id="c",pratijna=Pratijna(subject="C1",predicate="identity",value="match"),
      hetu=[Hetu(id="h",subject="C1",attr="id_number_match",value=True,evidence_refs=["E0"])],
      udaharana=[RuleRef(rule_id="SCR-ID-MATCH",version=1)],nigamana=Nigamana(decision="block_and_report"))
    t=V.verify(c,a); print("tie order", [e.id for e in order], t.verdict, sorted(t.fault_classes))
# wrong subject: thesis about C1, hetu facts stated for another entity -> ok? and thesis about unrelated entity
