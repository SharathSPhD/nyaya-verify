"""Read-only loader over a fintwin release folder. No data is invented here:
every drill-down answer is a join over the twin's own release files."""
import csv, json
from collections import defaultdict
from pathlib import Path


def _csv(p):
    with open(p, newline="") as f:
        return list(csv.DictReader(f))


class Store:
    def __init__(self, release: Path):
        r = Path(release)
        self.juris = {j["iso2"]: j for j in _csv(r / "geo/jurisdictions.csv")}
        self.banks = {b["bank_id"]: b for b in _csv(r / "banks/banks.csv")}
        self.accounts = {a["account_id"]: a for a in _csv(r / "aml/accounts.csv")}
        self.kyc = {k["customer_id"]: k for k in _csv(r / "kyc/customers_kyc.csv")}
        self.txns = {t["txn_id"]: t for t in _csv(r / "aml/transactions.csv")}
        self.rails = {t["txn_id"]: t for t in _csv(r / "payments/rails.csv")}
        self.messages = defaultdict(list)
        for line in open(r / "messaging/messages.jsonl"):
            m = json.loads(line)
            self.messages[m["txn_id"]].append(m)
        self.schemes = {}
        for line in open(r / "aml/schemes.jsonl"):
            s = json.loads(line)
            self.schemes[s["scheme_id"]] = s
        self.by_account = defaultdict(list)
        for t in self.txns.values():
            self.by_account[t["src_account"]].append(t["txn_id"])
            if t["dst_account"] != t["src_account"]:
                self.by_account[t["dst_account"]].append(t["txn_id"])
        self.bank_accounts = defaultdict(list)
        for a in self.accounts.values():
            self.bank_accounts[a["bank_id"]].append(a["account_id"])
        self.manifest = json.loads((r / "MANIFEST.json").read_text())

    # ---- drill-down layers: world -> country -> bank -> account -> transaction -> message
    def world(self):
        out = []
        for iso, j in self.juris.items():
            nb = sum(1 for b in self.banks.values() if b["country"] == iso)
            na = sum(1 for a in self.accounts.values() if a["country"] == iso)
            out.append({"iso2": iso, "name": j["name"], "lat": float(j["lat"]), "lon": float(j["lon"]),
                        "tier": j["tier"], "hub": j["hub"] == "True", "banks": nb, "accounts": na})
        return {"release": self.manifest.get("version"), "countries": out}

    def country(self, iso):
        j = self.juris.get(iso)
        if not j:
            return None
        banks = [b for b in self.banks.values() if b["country"] == iso]
        return {"country": j, "banks": [{**b, "accounts": len(self.bank_accounts[b["bank_id"]])} for b in banks]}

    def bank(self, bid):
        b = self.banks.get(bid)
        if not b:
            return None
        return {"bank": b, "accounts": [self.accounts[a] for a in self.bank_accounts[bid]]}

    def account(self, aid):
        a = self.accounts.get(aid)
        if not a:
            return None
        tx = [self.txns[t] for t in sorted(self.by_account[aid], key=lambda t: self.txns[t]["ts"])]
        return {"account": a, "kyc": self.kyc.get(a["customer_id"]), "transactions": tx}

    def txn(self, tid):
        t = self.txns.get(tid)
        if not t:
            return None
        s = self.schemes.get(t["scheme_id"]) if t["scheme_id"] else None
        return {"txn": t, "rail": self.rails.get(tid), "messages": self.messages.get(tid, []),
                "scheme": None if not s else {k: s[k] for k in ("scheme_id", "kind", "typology", "red_flags", "n_txns", "total_amount", "start", "end") if k in s}}
