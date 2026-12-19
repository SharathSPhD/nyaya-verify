#!/usr/bin/env python3
"""Build lessons.json for the Fintwin game from the RegTech knowledge base. No finance content is written here:
every card is a glossary entry, or a paragraph of a KB lesson, quoted verbatim, with its module cited.
This script only decides WHICH KB entry attaches to WHICH game concept (the MAP below).

  python3 build_lessons.py [KB_DIR]      (default ~/fin1/regtech-knowledge-base; set KB_DIR env or arg)
Output: ../unity/FintwinGame/Assets/StreamingAssets/lessons.json  (and prints coverage + KB files used)
"""
import glob, html, json, os, re, sys
from pathlib import Path

KB = Path(sys.argv[1] if len(sys.argv) > 1 else os.environ.get("KB_DIR", os.path.expanduser("~/fin1/regtech-knowledge-base")))
OUT = Path(__file__).resolve().parent.parent / "unity/FintwinGame/Assets/StreamingAssets/lessons.json"

# Card spec: "term" -> glossary term (case-insensitive exact); ("x", lesson_id, phrase) -> the paragraph of that lesson containing phrase.
T = lambda t: t
X = lambda lesson, phrase: ("x", lesson, phrase)

MAP = {
    # ---- drill-down levels
    "level:world": ["FATF", "correspondent banking", "sanctions"],
    "level:country": ["FATF", "targeted financial sanctions", "secondary sanctions", "OFAC"],
    "level:bank": ["BIC", "correspondent banking", "nostro", "ISO 20022", "payment screening"],
    "level:account": ["KYC / CDD", "CDD", "PEP", "UBO", "customer screening"],
    "level:transaction": ["UETR", "ISO 20022", "clearing", "settlement", "charge bearer"],
    "level:rail": ["correspondent banking", "nostro", "serial method", "cover method", "gpi"],
    # ---- red flags
    "flag:cash_deposits_just_below_threshold": ["structuring", "CTR"],
    "flag:cash_deposits_far_above_sector_norm": [X("m06-l03", "cannot suit a pensioner")],
    "flag:chain_of_newly_formed_shells": ["shell company", "shell bank", X("m05-l03", "newly formed counterparties")],
    "flag:recently_incorporated_counterparties": ["shell company", X("m05-l03", "newly formed counterparties")],
    "flag:circular_flow_back_to_origin": ["round-tripping", X("m06-l02", "Round-tripping")],
    "flag:funds_return_to_origin_group": ["round-tripping", "layering"],
    "flag:controller_on_sanctions_list": ["sanctions", "OFAC", "SDN", "50 percent rule"],
    "flag:front_companies_in_transshipment_hubs": ["front company", "transshipment", "TBML"],
    "flag:invalid_vessel_identifier": ["IMO number", "vessel tracking"],
    "flag:invoice_value_far_above_benchmark": ["over-invoicing", "TBML"],
    "flag:invoice_value_far_below_benchmark": ["under-invoicing", "TBML"],
    "flag:same_invoice_paid_to_several_accounts": [X("m08-l05", "multiple invoic"), "commercial invoice"],
    "flag:no_transport_document": ["bill of lading", "phantom shipment"],
    "flag:round_value_trade_payments": ["TBML", "commercial invoice"],
    "flag:large_inflow_split_to_many": ["layering", "smurfing"],
    "flag:many_unrelated_senders": ["smurfing", "cuckoo smurfing"],
    "flag:many_victim_payments_in_short_window": ["APP fraud", "money mule"],
    "flag:mule_account": ["mule account", "money mule"],
    "flag:immediate_cashout_and_onward_wire": ["money mule", "layering"],
    "flag:funds_forwarded_within_hours": ["layering", X("m06-l02", "Structuring is a pattern across days")],
    "flag:immediate_forwarding": ["layering", X("m06-l02", "Structuring is a pattern across days")],
    "flag:rapid_onward_wire": ["layering", X("m06-l02", "Structuring is a pattern across days")],
    "flag:pass_through_ratio_over_0.9": ["layering", X("m06-l02", "Structuring is a pattern across days")],
    "flag:onward_wire_to_offshore_shell": ["shell company", "layering"],
    "flag:multi_jurisdiction_hops": ["layering", "correspondent banking"],
    "flag:no_economic_purpose": ["layering", "integration"],
    "flag:nominee_ownership": ["UBO", "shell company", X("m04-l05", "Beta Holdings")],
    "flag:short_window": [X("m06-l02", "Structuring is a pattern across days")],
    # ---- typologies (scheme.typology)
    "typology:structuring": ["structuring", "CTR"],
    "typology:smurfing_fan_in": ["smurfing", "cuckoo smurfing"],
    "typology:fan_out_layering": ["layering"],
    "typology:cycle": ["round-tripping", X("m06-l02", "Round-tripping")],
    "typology:rapid_pass_through": ["layering", X("m06-l02", "Structuring is a pattern across days")],
    "typology:shell_layering": ["shell company", "layering"],
    "typology:mule_app_scam": ["APP fraud", "money mule", "mule account"],
    "typology:trade_over_invoicing": ["over-invoicing", "TBML"],
    "typology:trade_under_invoicing": ["under-invoicing", "TBML"],
    "typology:phantom_shipment": ["phantom shipment", "bill of lading"],
    "typology:multiple_invoicing": [X("m08-l05", "multiple invoic"), "TBML"],
    "typology:sanctions_evasion": ["sanctions", "secondary sanctions", "50 percent rule", X("m05-l03", "newly formed counterparties")],
    "typology:cash_commingling": [X("m06-l03", "cannot suit a pensioner")],
    "kind:benign_lookalike": ["false positive", "alert triage"],
    "kind:laundering": ["placement", "layering", "integration", "typology"],
    # ---- payment rails (rails.csv)
    "rail:SWIFT_SERIAL": ["serial method", "SWIFT", "gpi", "CBPR+"],
    "rail:SWIFT_COVER": ["cover method", "MT202COV", "pacs.009 COV"],
    "rail:SEPA_SCT": ["SEPA", "credit transfer"],
    "rail:SEPA_SCT_INST": ["SEPA", "instant payment"],
    "rail:SEPA_DD_CORE": ["SEPA", "direct debit"],
    "rail:ACH": ["ACH", "NACHA"], "rail:ACH_DEBIT": ["ACH", "NACHA"],
    "rail:DOMESTIC_ACH": ["ACH", "clearing"], "rail:DOMESTIC_ACH_DEBIT": ["ACH", "direct debit"],
    "rail:PIX": ["PIX"], "rail:UPI": ["UPI"], "rail:FEDNOW": ["FedNow", "instant payment"],
    "rail:RTP": ["instant payment"], "rail:FPS": ["FPS", "instant payment"],
    "rail:T2": ["T2", "RTGS"], "rail:DOMESTIC_RTGS": ["RTGS"],
    "rail:UAEFTS_RETAIL": ["UAEFTS"], "rail:SARIE_INSTANT": ["SARIE", "instant payment"], "rail:MADA": ["mada"],
    "rail:CARD_VISA": ["card scheme"], "rail:CARD_MASTERCARD": ["card scheme"], "rail:CARD_LOCAL": ["card scheme"],
    # ---- message types
    "msg:pacs.008": ["pacs.008", "ISO 20022"], "msg:pacs.009": ["pacs.009", "pacs.009 COV"],
    "msg:MT103": ["MT103"], "msg:MT202COV": ["MT202COV", "cover method"],
    "msg:camt.056": ["camt.056"], "msg:camt.029": ["camt.029"], "msg:pacs.002": ["pacs.002"], "msg:pacs.004": ["pacs.004"],
}


def txt(h):
    return html.unescape(re.sub(r"<[^>]+>", "", h)).strip()


def main():
    mods = {}
    for f in sorted(glob.glob(str(KB / "content/m*.json"))):
        m = json.load(open(f)); mods[m["id"]] = m
    gloss = {}      # term.lower() -> card (first module that defines it wins; verbatim fields)
    for mid, m in mods.items():
        for g in m["glossary"]:
            for key in [g["term"].lower()] + [a.lower() for a in g.get("aka", [])]:
                gloss.setdefault(key, {"term": g["term"], "expansion": g.get("expansion", ""), "plain": g.get("plain", ""),
                                       "biz": g.get("biz", ""), "tech": g.get("tech", ""), "aka": g.get("aka", []),
                                       "module": mid, "moduleTitle": m["title"]})
    paras = {}      # lesson id -> list of paragraphs
    lessons = {}
    for mid, m in mods.items():
        for l in m["lessons"]:
            lessons[l["id"]] = (mid, m["title"], l["title"])
            paras[l["id"]] = [txt(p) for p in re.findall(r"<p>(.*?)</p>", l["body"], re.S)]

    used_mods, used_lessons, missing = set(), set(), []
    cards = {}
    for key, specs in MAP.items():
        out = []
        for s in specs:
            if isinstance(s, tuple):
                _, lid, phrase = s
                hit = next((p for p in paras.get(lid, []) if phrase.lower() in p.lower()), None)
                if not hit:
                    missing.append((key, s)); continue
                mid, mt, lt = lessons[lid]
                out.append({"kind": "excerpt", "title": lt, "text": hit, "module": mid, "moduleTitle": mt, "lesson": lid})
                used_mods.add(mid); used_lessons.add(lid)
            else:
                g = gloss.get(s.lower())
                if not g:
                    missing.append((key, s)); continue
                out.append({"kind": "term", **g}); used_mods.add(g["module"])
        cards[key] = out

    all_gloss = {}
    for k, g in gloss.items():
        all_gloss.setdefault(g["term"], g)
    data = {
        "source": "RegTech knowledge base (content/m01..m14.json), quoted verbatim; module cited on every card.",
        "kbFiles": [f"content/{m}.json" for m in sorted(used_mods)] + ["content/m*.json (glossary: all 14 modules)"],
        "cards": [{"key": k, "items": v} for k, v in cards.items()],
        "glossary": sorted(all_gloss.values(), key=lambda g: g["term"].lower()),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")))
    empty = [k for k, v in cards.items() if not v]
    print(f"wrote {OUT} ({OUT.stat().st_size//1024} KB): {len(cards)} concepts, {len(all_gloss)} glossary terms")
    print("KB modules used for cards:", ", ".join(sorted(used_mods)), "| lessons quoted:", ", ".join(sorted(used_lessons)))
    print("concepts with no card:", empty or "none")
    print("unresolved specs:", missing or "none")


main()
