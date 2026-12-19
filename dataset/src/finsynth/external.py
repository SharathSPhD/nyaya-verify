"""Loaders that turn external public AML datasets into the finsynth schema, for **local benchmark runs only**.

SAML-D (CC BY-NC-SA 4.0) and IBM AMLworld (CDLA-Sharing-1.0) must not be committed or bundled with finsynth releases.
Design for independent evaluation (review of issue 74/93): the ledger is written **without labels**; labels go in a
separate `labels/` folder, so rules can scan the raw ledger and be scored afterwards. No scheme_id is invented for SAML-D
(the source has none); AMLworld pattern files do list attempts, so those become scheme_id in the label file only."""
from __future__ import annotations

import csv
import json
from collections import defaultdict
from pathlib import Path

# SAML-D typology -> finsynth typology where the meaning matches; the rest keep a `saml:` prefix.
SAML_MAP = {"Structuring": "structuring", "Smurfing": "smurfing_fan_in", "Fan_In": "smurfing_fan_in", "Fan_Out": "fan_out_layering",
            "Layered_Fan_Out": "fan_out_layering", "Cycle": "cycle", "Deposit-Send": "rapid_pass_through", "Over-Invoicing": "trade_over_invoicing"}
AMLW_MAP = {"STACK": "saml:stack", "FAN-OUT": "fan_out_layering", "FAN-IN": "smurfing_fan_in", "CYCLE": "cycle", "GATHER-SCATTER": "saml:gather-scatter",
            "SCATTER-GATHER": "saml:scatter-gather", "BIPARTITE": "saml:bipartite", "RANDOM": "saml:random"}
LEDGER_COLS = ["txn_id", "ts", "src_account", "dst_account", "amount", "currency", "payment_format", "source"]


def _write_provenance(out: Path, source: str, licence: str) -> None:
    (out / "SOURCE.json").write_text(json.dumps({"source": source, "licence": licence, "note": "derived locally; do not commit or redistribute; ledger is unlabelled, labels in labels/"}, indent=1))


def saml_d(csv_path: Path, out: Path) -> dict:
    (out / "labels").mkdir(parents=True, exist_ok=True)
    acc_n: dict[str, int] = defaultdict(int)
    acc_l: dict[str, int] = defaultdict(int)
    acc_t: dict[str, set] = defaultdict(set)
    n = nl = 0
    with csv_path.open(newline="") as f, (out / "transactions.csv").open("w", newline="") as fl, (out / "labels" / "transactions_labels.csv").open("w", newline="") as fb:
        r = csv.DictReader(f); w = csv.writer(fl); b = csv.writer(fb)
        w.writerow(LEDGER_COLS); b.writerow(["txn_id", "label", "typology_raw", "typology", "decoy_type"])
        for row in r:
            n += 1
            tid = f"SD{n:08d}"; s, d = f"SD-{row['Sender_account']}", f"SD-{row['Receiver_account']}"
            w.writerow([tid, f"{row['Date']}T{row['Time']}", s, d, row["Amount"], row["Payment_currency"], row["Payment_type"], "saml-d"])
            raw, lab = row["Laundering_type"], int(row["Is_laundering"])
            typ = SAML_MAP.get(raw, f"saml:{raw.lower()}") if lab else ""
            b.writerow([tid, lab, raw, typ, "" if lab else raw])
            for a in (s, d):
                acc_n[a] += 1
                if lab: acc_l[a] += 1; acc_t[a].add(typ)
            nl += lab
    with (out / "labels" / "account_labels.csv").open("w", newline="") as f:
        w = csv.writer(f); w.writerow(["account_id", "n_txns", "n_laundering_txns", "label", "typologies"])
        for a in acc_n: w.writerow([a, acc_n[a], acc_l.get(a, 0), int(acc_l.get(a, 0) > 0), "|".join(sorted(acc_t.get(a, ())))])
    _write_provenance(out, "SAML-D (Oztas et al.)", "CC BY-NC-SA 4.0")
    return {"txns": n, "laundering_txns": nl, "accounts": len(acc_n), "laundering_accounts": sum(1 for a in acc_n if acc_l.get(a))}


def _parse_amlworld_patterns(path: Path) -> dict[tuple, tuple[str, str]]:
    """Map a transaction fingerprint (ts, from bank, from acct, to bank, to acct, amount paid) -> (scheme_id, typology)."""
    out: dict[tuple, tuple[str, str]] = {}
    cur, k = None, 0
    for line in path.read_text().splitlines():
        line = line.strip()
        if line.startswith("BEGIN LAUNDERING ATTEMPT"):
            raw = line.split("-", 1)[1].strip().split(":")[0].strip().upper() if "-" in line else "UNKNOWN"
            k += 1; cur = (f"AW{k:06d}", AMLW_MAP.get(raw.split()[0] if raw else raw, f"saml:{raw.lower()}"))
        elif line.startswith("END LAUNDERING ATTEMPT"):
            cur = None
        elif cur and line:
            p = next(csv.reader([line]))
            if len(p) >= 8: out[(p[0], p[1], p[2], p[3], p[4], p[7])] = cur
    return out


def amlworld(trans_csv: Path, patterns_txt: Path | None, out: Path) -> dict:
    """AMLworld transaction columns: Timestamp, From Bank, Account, To Bank, Account, Amount Received, Receiving Currency, Amount Paid, Payment Currency, Payment Format, Is Laundering."""
    (out / "labels").mkdir(parents=True, exist_ok=True)
    pat = _parse_amlworld_patterns(patterns_txt) if patterns_txt else {}
    n = nl = 0; acc_l: dict[str, int] = defaultdict(int); acc_n: dict[str, int] = defaultdict(int); acc_t: dict[str, set] = defaultdict(set)
    with trans_csv.open(newline="") as f, (out / "transactions.csv").open("w", newline="") as fl, (out / "labels" / "transactions_labels.csv").open("w", newline="") as fb:
        r = csv.reader(f); next(r); w = csv.writer(fl); b = csv.writer(fb)
        w.writerow(LEDGER_COLS); b.writerow(["txn_id", "label", "scheme_id", "typology"])
        for p in r:
            n += 1
            tid = f"AW{n:09d}"; s, d = f"AW-{p[1]}-{p[2]}", f"AW-{p[3]}-{p[4]}"
            ts = p[0].replace("/", "-").replace(" ", "T")
            w.writerow([tid, ts, s, d, p[7], p[8], p[9], "amlworld"])
            lab = int(p[10]); sid, typ = pat.get((p[0], p[1], p[2], p[3], p[4], p[7]), ("", "saml:unmatched" if lab else ""))
            b.writerow([tid, lab, sid, typ])
            for a in (s, d):
                acc_n[a] += 1
                if lab: acc_l[a] += 1; acc_t[a].add(typ)
            nl += lab
    with (out / "labels" / "account_labels.csv").open("w", newline="") as f:
        w = csv.writer(f); w.writerow(["account_id", "n_txns", "n_laundering_txns", "label", "typologies"])
        for a in acc_n: w.writerow([a, acc_n[a], acc_l.get(a, 0), int(acc_l.get(a, 0) > 0), "|".join(sorted(acc_t.get(a, ())))])
    _write_provenance(out, "IBM AMLworld (Altman et al.)", "CDLA-Sharing-1.0")
    return {"txns": n, "laundering_txns": nl, "accounts": len(acc_n), "laundering_accounts": sum(1 for a in acc_n if acc_l.get(a)), "pattern_rows": len(pat)}


def main(argv=None) -> int:
    import argparse
    p = argparse.ArgumentParser(prog="finsynth-external", description="Convert SAML-D or AMLworld to the finsynth schema (unlabelled ledger plus labels/). Local use only.")
    p.add_argument("kind", choices=["saml-d", "amlworld"]); p.add_argument("input", type=Path); p.add_argument("--patterns", type=Path); p.add_argument("--out", type=Path, required=True)
    a = p.parse_args(argv); a.out.mkdir(parents=True, exist_ok=True)
    print(json.dumps(saml_d(a.input, a.out) if a.kind == "saml-d" else amlworld(a.input, a.patterns, a.out), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
