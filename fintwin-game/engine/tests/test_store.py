from pathlib import Path
import pytest
from fintwin_game.store import Store
REL = Path(__file__).resolve().parents[3] / "twin/releases/v0.1-tiny"

@pytest.fixture(scope="module")
def st(): return Store(REL)

def test_drill_down_chain_is_consistent(st):
    w = st.world(); assert w["countries"]
    bank = next(b for b in st.bank_accounts if any(st.by_account[a] for a in st.bank_accounts[b]))
    iso = st.banks[bank]["country"]
    assert bank in [b["bank_id"] for b in st.country(iso)["banks"]]
    accts = st.bank(bank)["accounts"]
    assert all(a["bank_id"] == bank for a in accts)
    a = next(a for a in accts if st.by_account[a["account_id"]])
    acc = st.account(a["account_id"])
    t = acc["transactions"][0]
    d = st.txn(t["txn_id"])
    assert d["txn"]["txn_id"] == t["txn_id"] and a["account_id"] in (t["src_account"], t["dst_account"])

def test_illicit_txn_links_scheme_with_red_flags(st):
    t = next(t for t in st.txns.values() if t["scheme_id"] and st.schemes[t["scheme_id"]]["kind"] == "laundering")
    d = st.txn(t["txn_id"])
    assert d["scheme"]["red_flags"] and t["txn_id"] in st.schemes[t["scheme_id"]]["txn_ids"]

def test_unknown_returns_none(st):
    assert st.txn("T99999999") is None and st.country("ZZ") is None

def test_benign_lookalike_has_no_red_flags(st):
    # decoys must look suspicious structurally but carry no laundering red flags
    assert all(not s["red_flags"] for s in st.schemes.values() if s["kind"] == "benign_lookalike")
