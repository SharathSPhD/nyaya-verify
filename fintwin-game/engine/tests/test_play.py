from pathlib import Path
import pytest
from fintwin_game.store import Store
REL = Path(__file__).resolve().parents[3] / "twin/releases/v0.1-tiny"

@pytest.fixture(scope="module")
def st(): return Store(REL)

def test_lane_and_packet_hide_ground_truth(st):
    aid = next(a for a in st.accounts if st.by_account[a])
    lane = st.lane(aid)
    assert lane["transactions"] and all("label" not in t and "scheme_id" not in t and "typology" not in t for t in lane["transactions"])
    p = st.packet(lane["transactions"][0]["txn_id"])
    assert "scheme" not in p and "label" not in p["txn"]

def test_reveal_returns_truth(st):
    tid = next(t for t, r in st.txns.items() if r["label"] == "1")
    r = st.reveal(tid)
    assert r["label"] == "1" and r["scheme"]["red_flags"]

def test_flows_are_cross_border_counts(st):
    f = st.flows()["flows"]
    assert f and all(x["src"] != x["dst"] and x["n"] > 0 for x in f)
