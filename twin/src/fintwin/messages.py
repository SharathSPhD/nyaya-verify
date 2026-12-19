"""Swift FIN MT103 and ISO 20022 pacs.008 / pacs.009 builders and parsers (field maps from KB modules M02/M03).
Canonical record: msg_ref, uetr, value_date, currency, amount, charges (SHAR|DEBT|CRED), debtor_*, creditor_*, remittance."""
from __future__ import annotations

import re
from xml.etree import ElementTree as ET

CHG_MT2MX = {"SHA": "SHAR", "OUR": "DEBT", "BEN": "CRED"}
CHG_MX2MT = {v: k for k, v in CHG_MT2MX.items()}
BIC_RE = re.compile(r"^[A-Z]{4}[A-Z]{2}[A-Z0-9]{2}([A-Z0-9]{3})?$")
UETR_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
NS = "urn:iso:std:iso:20022:tech:xsd:pacs.008.001.08"
LINE_W = 33          # usable width of a numbered line in 50F/59F (35 incl. the 'n/' prefix)


def fmt_amount(a: float, ccy: str, zero_dec=("JPY", "KRW", "HUF")) -> str:
    return f"{round(a):d}," if ccy in zero_dec else f"{a:.2f}".replace(".", ",")


def _wrap_name(name: str) -> list[str]:
    out, cur = [], ""
    for w in name.split():
        if len(cur) + len(w) + (1 if cur else 0) <= LINE_W:
            cur = f"{cur} {w}".strip()
        else:
            if cur:
                out.append(cur)
            cur = w[:LINE_W]
    if cur:
        out.append(cur)
    return out[:4]


def party_lines(p: dict) -> list[str]:
    """numbered lines for 50F/59F: 1/ name(s), 2/ street, 3/ CC/town."""
    lines = [f"1/{x}" for x in _wrap_name(p["name"])]
    street = p.get("street", "")
    if street:
        lines.append(f"2/{street[:LINE_W]}")
    lines.append(f"3/{p['country']}/{p['town'][:LINE_W - 3]}")
    return lines[:5]


def build_mt103(c: dict, sender_bic: str, receiver_bic: str, legacy_k: bool = False) -> str:
    lt = lambda b: (b[:8] + "A" + (b[8:11] if len(b) == 11 else "XXX"))      # noqa: E731
    d, k = c["debtor"], c["creditor"]
    body = [f":20:{c['msg_ref'][:16]}", ":23B:CRED", f":32A:{c['value_date'].replace('-', '')[2:]}{c['currency']}{fmt_amount(c['amount'], c['currency'])}"]
    if legacy_k:                                           # 50K/59 free-text style (unstructured)
        body += [f":50K:/{d['account']}", *[x[2:] for x in party_lines(d)][:3]]
    else:
        body += [f":50F:/{d['account']}", *party_lines(d)]
    body += [f":52A:{d['agent_bic']}", f":57A:{k['agent_bic']}"]
    body += ([f":59:/{k['account']}", *[x[2:] for x in party_lines(k)][:3]] if legacy_k else [f":59F:/{k['account']}", *party_lines(k)])
    body += [f":70:{c['remittance'][:35]}", f":71A:{CHG_MX2MT[c['charges']]}"]
    return ("{1:F01" + lt(sender_bic) + "0000000000}{2:I103" + receiver_bic[:8] + "XN}{3:{111:001}{121:" + c["uetr"] + "}}{4:\n" + "\n".join(body) + "\n-}{5:{CHK:000000000000}}")


def parse_mt103(text: str) -> dict:
    m4 = re.search(r"\{4:\n(.*?)\n-\}", text, re.S)
    uetr = re.search(r"\{121:([0-9a-f-]{36})\}", text)
    fields: dict[str, list[str]] = {}
    tag = None
    for ln in m4.group(1).split("\n"):
        mt = re.match(r"^:(\d{2}[A-Z]?):(.*)$", ln)
        if mt:
            tag = mt.group(1)
            fields[tag] = [mt.group(2)]
        elif tag:
            fields[tag].append(ln)
    d32 = re.match(r"^(\d{6})([A-Z]{3})([\d,]+)$", fields["32A"][0])
    ccy = d32.group(2)
    amt = float(d32.group(3).replace(",", ".") or 0)

    def party(tag_f, tag_k):
        t = tag_f if tag_f in fields else tag_k
        ls = fields[t]
        acct = ls[0].lstrip("/")
        name_lines, street, country, town = [], "", "", ""
        for x in ls[1:]:
            mm = re.match(r"^([123])/(.*)$", x)
            if mm and t == tag_f:
                n, v = mm.groups()
                if n == "1":
                    name_lines.append(v)
                elif n == "2":
                    street = v
                else:
                    country, _, town = v.partition("/")
            else:
                name_lines.append(x)
        if t != tag_f and name_lines:                       # unstructured block: last line 'CC/Town', one before it the street
            mm = re.match(r"^([A-Z]{2})/(.+)$", name_lines[-1])
            if mm:
                country, town = mm.groups()
                name_lines = name_lines[:-1]
            if len(name_lines) >= 2:
                street = name_lines[-1]
                name_lines = name_lines[:-1]
        return dict(account=acct, name=" ".join(name_lines), street=street, country=country, town=town, name_lines=name_lines)
    deb, cred = party("50F", "50K"), party("59F", "59")
    deb["agent_bic"] = fields["52A"][0]
    cred["agent_bic"] = fields["57A"][0]
    yy = d32.group(1)
    return dict(msg_ref=fields["20"][0], uetr=uetr.group(1), value_date=f"20{yy[:2]}-{yy[2:4]}-{yy[4:]}", currency=ccy, amount=amt,
                charges=CHG_MT2MX[fields["71A"][0]], debtor=deb, creditor=cred, remittance=fields["70"][0])


def build_pacs008(c: dict, sender_bic: str, receiver_bic: str, msg_id: str, created: str) -> str:
    def party(tag, p):
        s = f"<{tag}><Nm>{_x(p['name'])}</Nm><PstlAdr>" + (f"<StrtNm>{_x(p['street'])}</StrtNm>" if p.get("street") else "") + f"<TwnNm>{_x(p['town'])}</TwnNm><Ctry>{p['country']}</Ctry></PstlAdr></{tag}>"
        return s + f"<{tag}Acct><Id><Othr><Id>{p['account']}</Id></Othr></Id></{tag}Acct>"
    x = (f'<Document xmlns="{NS}"><FIToFICstmrCdtTrf><GrpHdr><MsgId>{_x(msg_id)}</MsgId><CreDtTm>{created}</CreDtTm><NbOfTxs>1</NbOfTxs>'
         f'<SttlmInf><SttlmMtd>INDA</SttlmMtd></SttlmInf></GrpHdr><CdtTrfTxInf><PmtId><InstrId>{_x(c["msg_ref"])}</InstrId><EndToEndId>NOTPROVIDED</EndToEndId>'
         f'<UETR>{c["uetr"]}</UETR></PmtId><IntrBkSttlmAmt Ccy="{c["currency"]}">{c["amount"]:.2f}</IntrBkSttlmAmt><IntrBkSttlmDt>{c["value_date"]}</IntrBkSttlmDt>'
         f'<ChrgBr>{c["charges"]}</ChrgBr>{party("Dbtr", c["debtor"])}<DbtrAgt><FinInstnId><BICFI>{c["debtor"]["agent_bic"]}</BICFI></FinInstnId></DbtrAgt>'
         f'<CdtrAgt><FinInstnId><BICFI>{c["creditor"]["agent_bic"]}</BICFI></FinInstnId></CdtrAgt>{party("Cdtr", c["creditor"])}'
         f'<RmtInf><Ustrd>{_x(c["remittance"][:140])}</Ustrd></RmtInf></CdtTrfTxInf></FIToFICstmrCdtTrf></Document>')
    return x


def _x(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def parse_pacs008(xml: str) -> dict:
    r = ET.fromstring(xml)
    n = {"n": NS}
    t = r.find("n:FIToFICstmrCdtTrf/n:CdtTrfTxInf", n)
    g = lambda base, path: base.find(path, n).text   # noqa: E731

    def party(tag):
        e = t.find(f"n:{tag}", n)
        return dict(name=g(e, "n:Nm"), street=(e.find("n:PstlAdr/n:StrtNm", n).text if e.find("n:PstlAdr/n:StrtNm", n) is not None else ""),
                    town=g(e, "n:PstlAdr/n:TwnNm"), country=g(e, "n:PstlAdr/n:Ctry"), account=g(t, f"n:{tag}Acct/n:Id/n:Othr/n:Id"))
    deb, cred = party("Dbtr"), party("Cdtr")
    deb["agent_bic"] = g(t, "n:DbtrAgt/n:FinInstnId/n:BICFI")
    cred["agent_bic"] = g(t, "n:CdtrAgt/n:FinInstnId/n:BICFI")
    amt = t.find("n:IntrBkSttlmAmt", n)
    return dict(msg_ref=g(t, "n:PmtId/n:InstrId"), uetr=g(t, "n:PmtId/n:UETR"), value_date=g(t, "n:IntrBkSttlmDt"), currency=amt.attrib["Ccy"],
                amount=float(amt.text), charges=g(t, "n:ChrgBr"), debtor=deb, creditor=cred, remittance=g(t, "n:RmtInf/n:Ustrd"))


def build_cover(c: dict, sender_bic: str, receiver_bic: str, msg_id: str) -> str:
    """MT202COV / pacs.009 COV is a bank-to-bank cover for the customer message; carries the underlying parties."""
    return (f"{{1:F01{sender_bic[:8]}AXXX0000000000}}{{2:I202{receiver_bic[:8]}XN}}{{3:{{111:001}}{{121:{c['uetr']}}}}}{{4:\n:20:{msg_id[:16]}\n:21:{c['msg_ref'][:16]}\n"
            f":32A:{c['value_date'].replace('-', '')[2:]}{c['currency']}{fmt_amount(c['amount'], c['currency'])}\n:58A:{c['creditor']['agent_bic']}\n"
            f":50F:/{c['debtor']['account']}\n1/{c['debtor']['name'][:LINE_W]}\n3/{c['debtor']['country']}/{c['debtor']['town'][:30]}\n"
            f":59F:/{c['creditor']['account']}\n1/{c['creditor']['name'][:LINE_W]}\n3/{c['creditor']['country']}/{c['creditor']['town'][:30]}\n-}}{{5:{{CHK:000000000000}}}}")


def validate_canonical(c: dict) -> list[str]:
    """P01-style validators; returns defect codes."""
    bad = []
    for side in ("debtor", "creditor"):
        p = c[side]
        if not BIC_RE.match(p["agent_bic"]):
            bad.append(f"{side}_bic")
        if not p.get("town") or not p.get("country"):
            bad.append(f"{side}_no_town_or_country")
        if len(p["name"]) > 140:
            bad.append(f"{side}_name_too_long")
    if not UETR_RE.match(c["uetr"]):
        bad.append("uetr")
    return bad


def _doc(ns: str, inner: str) -> str:
    return f'<Document xmlns="urn:iso:std:iso:20022:tech:xsd:{ns}">{inner}</Document>'


def build_pacs009_cov(c: dict, sender_bic: str, receiver_bic: str, msg_id: str, created: str) -> str:
    """pacs.009 COV: bank-to-bank cover with the underlying customer credit transfer parties (UndrlygCstmrCdtTrf)."""
    d, k = c["debtor"], c["creditor"]
    return _doc("pacs.009.001.08", f'<FICdtTrf><GrpHdr><MsgId>{_x(msg_id)}</MsgId><CreDtTm>{created}</CreDtTm><NbOfTxs>1</NbOfTxs><SttlmInf><SttlmMtd>INDA</SttlmMtd></SttlmInf></GrpHdr>'
                f'<CdtTrfTxInf><PmtId><InstrId>{_x(msg_id)}</InstrId><EndToEndId>{_x(c["msg_ref"])}</EndToEndId><UETR>{c["uetr"]}</UETR></PmtId>'
                f'<IntrBkSttlmAmt Ccy="{c["currency"]}">{c["amount"]:.2f}</IntrBkSttlmAmt><IntrBkSttlmDt>{c["value_date"]}</IntrBkSttlmDt>'
                f'<InstgAgt><FinInstnId><BICFI>{sender_bic}</BICFI></FinInstnId></InstgAgt><InstdAgt><FinInstnId><BICFI>{receiver_bic}</BICFI></FinInstnId></InstdAgt>'
                f'<Dbtr><FinInstnId><BICFI>{d["agent_bic"]}</BICFI></FinInstnId></Dbtr><Cdtr><FinInstnId><BICFI>{k["agent_bic"]}</BICFI></FinInstnId></Cdtr>'
                f'<UndrlygCstmrCdtTrf><Dbtr><Nm>{_x(d["name"])}</Nm></Dbtr><DbtrAgt><FinInstnId><BICFI>{d["agent_bic"]}</BICFI></FinInstnId></DbtrAgt>'
                f'<CdtrAgt><FinInstnId><BICFI>{k["agent_bic"]}</BICFI></FinInstnId></CdtrAgt><Cdtr><Nm>{_x(k["name"])}</Nm></Cdtr></UndrlygCstmrCdtTrf></CdtTrfTxInf></FICdtTrf>')


def build_status(uetr: str, status: str, reason: str, created: str) -> str:
    return _doc("pacs.002.001.10", f'<FIToFIPmtStsRpt><GrpHdr><MsgId>ST{uetr[:8]}</MsgId><CreDtTm>{created}</CreDtTm></GrpHdr><TxInfAndSts><OrgnlUETR>{uetr}</OrgnlUETR>'
                f'<TxSts>{status}</TxSts><StsRsnInf><Rsn><Cd>{reason}</Cd></Rsn></StsRsnInf></TxInfAndSts></FIToFIPmtStsRpt>')


def build_return(c: dict, reason: str, created: str) -> str:
    return _doc("pacs.004.001.09", f'<PmtRtr><GrpHdr><MsgId>RT{c["uetr"][:8]}</MsgId><CreDtTm>{created}</CreDtTm><NbOfTxs>1</NbOfTxs></GrpHdr><TxInf><RtrId>RT{c["msg_ref"]}</RtrId>'
                f'<OrgnlUETR>{c["uetr"]}</OrgnlUETR><RtrdIntrBkSttlmAmt Ccy="{c["currency"]}">{c["amount"]:.2f}</RtrdIntrBkSttlmAmt><RtrRsnInf><Rsn><Cd>{reason}</Cd></Rsn></RtrRsnInf></TxInf></PmtRtr>')


def build_recall(c: dict, reason: str, created: str) -> str:
    return _doc("camt.056.001.08", f'<FIToFIPmtCxlReq><Assgnmt><Id>RC{c["uetr"][:8]}</Id><CreDtTm>{created}</CreDtTm></Assgnmt><Undrlyg><TxInf><CxlId>CX{c["msg_ref"]}</CxlId>'
                f'<OrgnlUETR>{c["uetr"]}</OrgnlUETR><OrgnlIntrBkSttlmAmt Ccy="{c["currency"]}">{c["amount"]:.2f}</OrgnlIntrBkSttlmAmt><CxlRsnInf><Rsn><Cd>{reason}</Cd></Rsn></CxlRsnInf></TxInf></Undrlyg></FIToFIPmtCxlReq>')


def build_recall_answer(uetr: str, status: str, created: str) -> str:
    return _doc("camt.029.001.09", f'<RsltnOfInvstgtn><Assgnmt><Id>AN{uetr[:8]}</Id><CreDtTm>{created}</CreDtTm></Assgnmt><Sts><Conf>{status}</Conf></Sts><CxlDtls><OrgnlUETR>{uetr}</OrgnlUETR></CxlDtls></RsltnOfInvstgtn>')


def message_uetr(xml: str) -> str:
    """UETR of any pacs/camt message built here (well-formedness plus identity check used by the release gate)."""
    r = ET.fromstring(xml)
    for el in r.iter():
        if el.tag.endswith("UETR"):
            return el.text
    raise ValueError("no UETR")
