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

    TRUTH = ("label", "scheme_id", "typology", "decoy_type")

    def _pub(self, t):
        return {k: v for k, v in t.items() if k not in self.TRUTH}

    def lane(self, aid):
        """Account view for play: KYC + transactions with ground-truth fields removed (the game reveals them only after a verdict)."""
        a = self.account(aid)
        if not a:
            return None
        a["transactions"] = [self._pub(t) for t in a["transactions"]]
        return a

    def packet(self, tid):
        """One transaction for play: rail + messages, no label/scheme."""
        d = self.txn(tid)
        if not d:
            return None
        return {"txn": self._pub(d["txn"]), "rail": d["rail"], "messages": d["messages"]}

    def reveal(self, tid):
        """Ground truth for a transaction (called by the game only after the player's verdict)."""
        d = self.txn(tid)
        if not d:
            return None
        t = d["txn"]
        return {"txn_id": tid, "label": t["label"], "typology": t["typology"], "decoy_type": t["decoy_type"], "scheme": d["scheme"]}

    def cases(self, n=12):
        """Mission list: accounts with 4-80 transactions, mixing accounts that touch laundering, accounts that only touch
        benign look-alikes, and clean ones, shuffled deterministically. Nothing says which is which, so picking a case
        reveals no ground truth."""
        import random
        rng = random.Random(7)
        bad, decoy, cold = [], [], []
        for aid, tids in self.by_account.items():
            if aid not in self.accounts or len(tids) < 4 or len(tids) > 80:
                continue
            if any(self.txns[t]["label"] == "1" for t in tids):
                bad.append(aid)
            elif any(self.txns[t]["scheme_id"] for t in tids):
                decoy.append(aid)
            else:
                cold.append(aid)
        for g in (bad, decoy, cold):
            g.sort(); rng.shuffle(g)
        pick = bad[: n // 2 - 1] + decoy[: n // 4] + cold[: n - (n // 2 - 1) - n // 4]
        rng.shuffle(pick)
        out = []
        for aid in pick:
            a = self.accounts[aid]; b = self.banks.get(a["bank_id"], {})
            out.append({"account_id": aid, "bank_id": a["bank_id"], "country": b.get("country", ""), "n": len(self.by_account[aid])})
        return {"cases": out}

    def flows(self, limit=120):
        """Busiest cross-border country pairs from the twin's own transactions (counts only; no labels)."""
        from collections import Counter
        c = Counter((t["src_country"], t["dst_country"]) for t in self.txns.values() if t["src_country"] != t["dst_country"])
        return {"flows": [{"src": a, "dst": b, "n": n} for (a, b), n in c.most_common(limit)]}

    def packets(self, iso, limit=40):
        """A country's transactions in time order (id, ts, amount, rail, counterpart country), for the game's lanes."""
        out = []
        for t in self.txns.values():
            if t["src_country"] == iso or t["dst_country"] == iso:
                out.append(t)
        out.sort(key=lambda t: t["ts"])
        return {"iso2": iso, "n": len(out), "txns": out[:limit]}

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
