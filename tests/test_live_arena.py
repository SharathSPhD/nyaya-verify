"""Live arena invariants. Needs fintwin and mesa (pip install -e twin mesa); skipped otherwise."""
import pytest

pytest.importorskip("mesa")
pytest.importorskip("fintwin")
from fintwin.release import build, config_for  # noqa: E402

from nyaya_verify.live.agents import LLMAgent, ScriptedAgent  # noqa: E402
from nyaya_verify.live.arena import Arena, LiveConfig  # noqa: E402
from nyaya_verify.live.llm import BudgetExhausted, LLMClient  # noqa: E402
from nyaya_verify.live.metrics import report  # noqa: E402
from nyaya_verify.builtin import load_builtin  # noqa: E402


@pytest.fixture(scope="module")
def world():
    return build(config_for("tiny", 7))


_CACHE = {}


def run(world, **kw):
    kw.setdefault("tiers", ("rules", "agent", "nyaya"))
    key = tuple(sorted(kw.items()))
    if key not in _CACHE:
        _CACHE[key] = Arena(world, LiveConfig(**kw), models={}).run()
    return _CACHE[key]


def test_deterministic(world):
    a, b = run(world), run(world)
    assert a.sar_log == b.sar_log and len(a.executed) == len(b.executed)


def test_exited_accounts_cannot_transact(world):
    a = run(world, tiers=("rules",))
    assert a.exit_log
    exited = {e["account"]: e["day"] for e in a.exit_log}
    late = [r for r in a.executed if (r["src_account"] in exited and r["_day"] > exited[r["src_account"]])
            or (r["dst_account"] in exited and r["_day"] > exited[r["dst_account"]])]
    assert not late


def test_static_control_never_reroutes_and_adaptive_does(world):
    s = run(world, tiers=("rules",), adaptive_crime=False)
    d = run(world, tiers=("rules",), adaptive_crime=True)
    assert sum(o.rerouted for o in s.orgs.values()) == 0
    assert sum(o.rerouted for o in d.orgs.values()) > 0
    assert report(d)["system"]["laundering"]["interdiction_rate"] <= report(s)["system"]["laundering"]["interdiction_rate"]


def test_no_ground_truth_reaches_agents(world):
    seen = []
    a2 = Arena(world, LiveConfig(tiers=("rules", "agent", "nyaya")), models={})
    a2.agent.decide_many = lambda cs: (seen.extend(cs), ScriptedAgent.decide_many(a2.agent, cs))[1]
    a2.run()
    assert seen
    blob = " ".join(e.model_dump_json() for c in seen[:200] for e in c.evidence) + " ".join(str(c.meta) for c in seen[:200])
    leaks = [k for k in ("scheme_id", "label", "decoy", "benign_lookalike", "org_member", "expected_sar") if k in blob]
    assert not leaks, leaks


def test_agent_kind_is_recorded_on_every_decision(world):
    a = run(world, agent="faulty", pack="aml")
    assert a.decisions and all(d.agent == "simulated-faults" for d in a.decisions)


def test_nyaya_flags_injected_faults_in_the_loop(world):
    a = run(world, agent="faulty", pack="aml")
    inj = [d for d in a.decisions if d.injected]
    assert len(inj) > 5
    assert sum(1 for d in inj if d.verdict != "accept" or d.rounds > 0) / len(inj) >= 0.9


def test_without_verifier_injected_faults_are_acted_on(world):
    a = run(world, tiers=("rules", "agent"), agent="faulty", pack="aml")
    inj = [d for d in a.decisions if d.injected and d.decision == "file_sar"]
    assert inj and all(d.action == "sar" for d in inj)


class FakeLLM(LLMClient):
    """TEST DOUBLE for parsing and budget logic only; results are never reported as live."""
    def __init__(self, replies, **kw):
        super().__init__(**kw)
        self.replies = list(replies)

    def complete(self, system, user):
        if self.calls >= self.max_calls:
            raise BudgetExhausted("x")
        self.calls += 1
        return self.replies.pop(0)


def test_llm_agent_batches_one_call_and_falls_back_on_budget(world):
    pack = load_builtin("aml")
    a = Arena(world, LiveConfig(tiers=("rules", "agent")), models={})
    cases = []
    orig = ScriptedAgent.decide_many
    ScriptedAgent.decide_many = lambda self, cs: (cases.extend(cs), orig(self, cs))[1]
    try:
        a.run()
    finally:
        ScriptedAgent.decide_many = orig
    cs = cases[:3]
    gold = ScriptedAgent(pack).decide_many(cs)
    import json
    reply = json.dumps([o.payload for o in gold.values() if o.payload])
    llm = FakeLLM([reply], max_calls=1)
    ag = LLMAgent(pack, llm)
    out = ag.decide_many(cs)
    assert llm.calls == 1 and set(out) == {c.id for c in cs}
    out2 = ag.decide_many(cs)                       # budget gone: labelled fallback, no second call
    assert llm.calls == 1 and ag.errors and set(out2) == {c.id for c in cs}


def test_live_monitor_flags_transactions_of_sar_accounts(world):
    from nyaya_verify.live.monitor import LiveMonitor
    from nyaya_verify.regtech.aml import Txn
    txns = [Txn(t["txn_id"], __import__("datetime").datetime.fromisoformat(t["ts"]), t["src_account"], t["dst_account"], t["amount"],
                {"card_purchase": "card"}.get(t["payment_format"], t["payment_format"])) for t in world.led.txns]
    income = {a["account_id"]: a["monthly_income"] for a in world.led.accounts}
    sch = next(s for s in world.led.schemes if s["kind"] == "laundering" and s["typology"] == "structuring")
    end = __import__("datetime").datetime.fromisoformat(sch["end"]) + __import__("datetime").timedelta(days=1)
    txns = [t for t in txns if end - __import__("datetime").timedelta(days=30) <= t.ts <= end]       # one 30-day review window
    m = LiveMonitor(agent="scripted", verify=True, pack="aml")
    flagged = m(txns, income)
    assert m.last["cases"] > 0
    assert all(isinstance(v, set) and v for v in flagged.values())
    truth = set(sch["txn_ids"])
    assert set(flagged) <= {t.id for t in txns}
    assert truth & set(flagged)                     # catches some laundering transactions
