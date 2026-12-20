"""Command line: nyaya generate | evaluate | verify | serve | run-agent | features."""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
from datetime import datetime
from pathlib import Path

import yaml

from .core.findings import HETVABHASA
from .core.model import Argument, Case


def _load(cfg_path: str):
    from .platform.service import Platform
    cfg = yaml.safe_load(Path(cfg_path).read_text())
    plat = Platform.from_config(Path(cfg_path).parent.parent / cfg["platform"]
                                if not Path(cfg["platform"]).is_absolute() else cfg["platform"])
    return cfg, plat


def cmd_generate(a):
    from .synth.dataset import GenerationReport, generate_domain, write_jsonl
    cfg, plat = _load(a.config)
    t = datetime.fromisoformat(cfg["decision_time"])
    g = cfg["generation"]
    n = a.n or g["faults_per_class_per_domain"]
    nd = a.decoys if a.decoys is not None else g["decoys_per_domain"]
    rep, items = GenerationReport(), []
    for d in (a.domains or list(cfg["domains"])):
        items += generate_domain(d, plat.pack(d), plat.features, t, cfg["domains"][d]["world"],
                                 n, nd, g["p_subtle"], cfg["seed"], HETVABHASA, report=rep)
    manifest = {"seed": cfg["seed"], "config": a.config, "counts": {f"{k[0]}/{k[1]}": v for k, v in
                rep.counts.items()}, "not_applicable": rep.not_applicable,
                "worlds_rejected": rep.worlds_rejected}
    digest = write_jsonl(items, Path(a.out), manifest)
    print(f"wrote {len(items)} items to {a.out} (sha256 {digest[:16]}); "
          f"not applicable: {rep.not_applicable}")


def cmd_evaluate(a):
    from .evaluation import report as R
    from .evaluation.runner import (
        ablation,
        compare_baselines,
        metrics,
        objectives,
        pivots,
        run_items,
    )
    from .synth.dataset import read_jsonl
    cfg, plat = _load(a.config)
    items = read_jsonl(Path(a.data))
    manifest = json.loads(Path(a.data).with_suffix(".manifest.json").read_text())
    vs = {d: plat.verifier(d) for d in plat.domains()}
    rows = run_items(items, vs)
    conf = cfg["objectives"].get("confidence", 0.95)
    m = metrics(rows, conf)
    objs = objectives(m, cfg["objectives"], conf, cfg["statistics"]["ci_half_width_target"])
    piv = pivots(rows, m, cfg["objectives"])
    comp = compare_baselines(rows, cfg["statistics"]["bootstrap_resamples"], conf)
    abl = None if a.no_ablation else ablation(items, vs, conf)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "metrics.json").write_text(json.dumps({"metrics": m, "objectives": objs, "pivots": piv,
                                                  "baselines": comp, "ablation": abl,
                                                  "manifest": manifest}, indent=2, default=str))
    (out / "report.md").write_text(R.render(m, objs, piv, comp, abl, manifest))
    print((out / "report.md").read_text()[:3000])


def cmd_verify(a):
    from .platform.service import Platform
    plat = Platform.from_config(a.platform)
    case = Case.model_validate_json(Path(a.case).read_text())
    arg = Argument.model_validate_json(Path(a.argument).read_text())
    print(plat.verifier(a.domain).verify(case, arg).to_json())


def _nyaya(a):
    from .audit import AuditLog
    from .sdk import Nyaya
    key = os.environ.get("NYAYA_AUDIT_KEY")
    audit = AuditLog(a.audit_log, key) if getattr(a, "audit_log", None) else None
    if getattr(a, "platform", None):
        from .platform.service import Platform
        return Nyaya.from_platform(Platform.from_config(a.platform), audit=audit)
    n = Nyaya(audit=audit, plugins=True)
    for spec in getattr(a, "pack", None) or []:
        name, _, path = spec.partition("=")
        reg = os.environ.get("NYAYA_PACK_REGISTRY")
        if reg and not Path(path).exists():
            from .registry import PackRegistry
            path = PackRegistry(reg).load(path)
        n.register(name, path)
    return n


def cmd_serve(a):
    from .server import make_app
    n = _nyaya(a)
    srv = make_app(n, a.host, a.port)
    print(f"nyaya-verify on http://{a.host}:{a.port} domains={n.domains()} "
          f"auth={'on' if os.environ.get('NYAYA_API_KEY') else 'off'} "
          f"audit={'on' if n.audit_log else 'off'}", flush=True)
    srv.serve_forever()


def cmd_mcp(a):
    from .mcp_server import build
    build(a.audit_log, a.pack, not a.no_plugins, gate=a.gate).serve()


def cmd_plugins(a):
    from .plugins import discover
    n = Nyaya_for_plugins()
    print(json.dumps({**n.plugin_report.to_dict(),
                      "advertised": [f"{e.group}:{e.name}" for e in discover()]}, indent=2))


def Nyaya_for_plugins():
    from .sdk import Nyaya
    return Nyaya(plugins=True)


def cmd_openapi(a):
    from .openapi import openapi_spec
    from .sdk import Nyaya
    text = json.dumps(openapi_spec(Nyaya()), indent=2)
    Path(a.out).write_text(text) if a.out else print(text)


def cmd_check(a):
    """Verify one agent output file: nyaya check --domain aml --case c.json --output o.json --adapter openai-tools"""
    from .adapters.base import AgentOutput
    n = _nyaya(a)
    raw = json.loads(Path(a.output).read_text())
    v = n.verify(a.domain, json.loads(Path(a.case).read_text()),
                 AgentOutput(kind="file", payload=raw, meta={"key": a.key}), a.adapter)
    print(v.trace.to_json())
    if a.explain:
        print(v.feedback(), file=sys.stderr)
    sys.exit({"accept": 0, "repair": 1, "escalate": 2, "reject": 3}[v.verdict])


def cmd_schema(a):
    from .adapters.frameworks import anthropic_tool, openai_tool
    from .schema import schemas
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    docs = {**{f"{k}.schema.json": v for k, v in schemas().items()},
            "tool.openai.json": openai_tool(), "tool.anthropic.json": anthropic_tool()}
    for fn, d in docs.items():
        (out / fn).write_text(json.dumps(d, indent=2))
    print(f"wrote {len(docs)} schema files to {out}")


def cmd_pack(a):
    from . import packtools as P
    from .core.pack import DomainPack
    if a.pack_cmd == "new":
        txt = P.scaffold_pack(a.name, a.predicate, a.positive, a.negative)
        Path(a.out).write_text(txt)
        print(f"wrote {a.out}")
        return
    if a.pack_cmd == "compile":
        text = Path(a.policy).read_text()
        if a.dry_run:
            print(P.COMPILE_PROMPT.format(name=a.name, policy=text))
            return
        try:
            pack, issues, raw = P.compile_policy(text, a.name, P.cli_llm(a.llm_cmd))
        except (RuntimeError, ValueError, OSError) as e:
            print(f"compile failed: {e}", file=sys.stderr)
            sys.exit(2)
        Path(a.out).write_text(raw)
        print(f"compiled {len(pack.rules)} rules -> {a.out}; review before use")
        for i in issues:
            print(i)
        sys.exit(1 if P.has_errors(issues) else 0)
    if a.pack_cmd == "publish":
        from .registry import PackRegistry
        d = PackRegistry(a.registry).publish(a.pack, a.version)
        print(f"published {a.pack} as version {a.version} digest {d[:8]}; pin with @{a.version}#{d[:8]}")
        return
    if a.pack_cmd == "diff":
        from .registry import diff_yaml
        print(json.dumps(diff_yaml(a.old, a.new), indent=2))
        return
    pack = DomainPack.from_yaml(a.pack)
    if a.pack_cmd == "lint":
        feats = None
        if a.features:
            from .features.store import FeatureStore
            feats = set(FeatureStore.from_yaml(a.features).names())
        issues = P.lint_pack(pack, feats)
        for i in issues:
            print(i)
        print(f"{len(pack.rules)} rules; {sum(i.level == 'error' for i in issues)} errors, "
              f"{sum(i.level == 'warning' for i in issues)} warnings")
        sys.exit(1 if P.has_errors(issues) else 0)
    if a.pack_cmd == "test":
        fails = P.run_examples(pack, P.load_examples(a.examples))
        for f in fails:
            print("FAIL", f)
        print("pass" if not fails else f"{len(fails)} failing")
        sys.exit(1 if fails else 0)


def cmd_audit(a):
    from .audit import render_markdown, verify_chain
    recs = [json.loads(x) for x in Path(a.log).read_text().splitlines() if x.strip()]
    if a.audit_cmd == "verify":
        r = verify_chain(recs, os.environ.get("NYAYA_AUDIT_KEY"))
        print(json.dumps({"ok": r.ok, "records": r.records, "error": r.error,
                          "broken_at": r.broken_at}))
        sys.exit(0 if r.ok else 1)
    sel = [r for r in recs if not a.case or r["case_id"] == a.case]
    if a.format == "md":
        print("\n---\n".join(render_markdown(r) for r in sel))
    else:
        print(json.dumps(sel, indent=2))


def cmd_run_agent(a):
    """Run a configured agent (simulated or Claude copilot) on fresh worlds through the platform."""
    from .synth.gold import build_gold
    from .synth.worlds import get_world
    cfg, plat = _load(a.config)
    domain, agent, adapter = plat.build_agent(a.agent)
    t = datetime.fromisoformat(cfg["decision_time"])
    rng = random.Random(a.seed)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    log = []
    done = 0
    while done < a.n:
        case = get_world(domain)(rng, f"{a.agent}-{done}", plat.features, t,
                                 cfg["domains"][domain]["world"])
        gold = build_gold(case, plat.pack(domain))
        if gold is None:
            continue
        u0 = len(getattr(getattr(agent, "llm", None), "usage", []))
        try:
            res = plat.run(domain, agent, case, adapter)
        except Exception as e:  # noqa: BLE001 - record and continue
            log.append({"case": case.id, "error": f"{type(e).__name__}: {e}"})
            done += 1
            continue
        first, final = res.attempts[0].trace, res.final
        log.append({"case": case.id, "scenario": case.meta.get("scenario"),
                    "gold_thesis": gold.pratijna.value,
                    "first_verdict": first.verdict, "first_faults": sorted(first.fault_classes),
                    "final_verdict": final.verdict, "final_faults": sorted(final.fault_classes),
                    "rounds": len(res.attempts),
                    "usage": getattr(getattr(agent, "llm", None), "usage", [])[u0:],
                    "first_findings": [f.to_dict() for f in first.findings],
                    "outputs": [x.output.model_dump(mode="json") for x in res.attempts]})
        done += 1
        print(json.dumps({k: log[-1][k] for k in ("case", "first_verdict", "first_faults",
                                                    "final_verdict", "rounds")}))
    (out / f"{a.agent}.jsonl").write_text("\n".join(json.dumps(x, default=str) for x in log))


def cmd_features(a):
    from .platform.service import Platform
    print(json.dumps(Platform.from_config(a.platform).feature_reuse(), indent=2))


def cmd_regtech(a):
    import json as _j

    from .regtech.train import train_all
    release = a.release
    if a.twin_url:                      # pull a release from a running ABM twin (fintwin serve)
        from .connectors.fintwin import fetch_release
        release = str(fetch_release(a.twin_url, a.twin_run))
    kinds = {k: a.kind for k in ("screening", "aml", "fraud", "aml_case")} if a.kind else None
    rep = train_all(release, a.out, kinds=kinds, seed=a.seed, heldout=a.heldout)
    print(_j.dumps(rep, indent=1))


def cmd_live(a):
    """Live compliance arena (needs mesa and fintwin: pip install -e twin mesa)."""
    from .live.run import main as live_main
    live_main(a.rest)


def _has(module: str) -> bool:
    """True when an optional module (private/extra packages such as regtech or live) is installed."""
    import importlib.util
    return importlib.util.find_spec(f"nyaya_verify.{module}") is not None


def main(argv=None):
    p = argparse.ArgumentParser(prog="nyaya", description=__doc__)
    sub = p.add_subparsers(required=True)
    if _has("live"):
        lv = sub.add_parser("live", help="live compliance arena: banks in the ABM twin run rules, ML, AI agents and the verifier"); lv.set_defaults(fn=cmd_live)
        lv.add_argument("rest", nargs=argparse.REMAINDER)
    g = sub.add_parser("generate"); g.set_defaults(fn=cmd_generate)
    g.add_argument("--config", default="configs/experiment.yaml"); g.add_argument("--out", required=True)
    g.add_argument("--n", type=int); g.add_argument("--decoys", type=int)
    g.add_argument("--domains", nargs="*")
    e = sub.add_parser("evaluate"); e.set_defaults(fn=cmd_evaluate)
    e.add_argument("--config", default="configs/experiment.yaml"); e.add_argument("--data", required=True)
    e.add_argument("--out", required=True); e.add_argument("--no-ablation", action="store_true")
    v = sub.add_parser("verify"); v.set_defaults(fn=cmd_verify)
    v.add_argument("--platform", default="configs/platform.yaml"); v.add_argument("--domain", required=True)
    v.add_argument("--case", required=True); v.add_argument("--argument", required=True)
    s = sub.add_parser("serve"); s.set_defaults(fn=cmd_serve)
    s.add_argument("--platform", help="platform.yaml; default = built-in packs")
    s.add_argument("--pack", action="append", help="extra domain as name=path/to/pack.yaml")
    s.add_argument("--audit-log"); s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8787)
    m = sub.add_parser("mcp", help="MCP server over stdio"); m.set_defaults(fn=cmd_mcp)
    m.add_argument("--audit-log"); m.add_argument("--pack", action="append")
    m.add_argument("--no-plugins", action="store_true")
    m.add_argument("--gate", action="store_true", help="issue signed single-use action tickets on accept (NYAYA_GATE_SECRET)")
    sub.add_parser("plugins", help="list discovered plugins").set_defaults(fn=cmd_plugins)
    o = sub.add_parser("openapi"); o.set_defaults(fn=cmd_openapi); o.add_argument("--out")
    c = sub.add_parser("check"); c.set_defaults(fn=cmd_check)
    c.add_argument("--domain", required=True); c.add_argument("--case", required=True)
    c.add_argument("--output", required=True); c.add_argument("--adapter", default="json")
    c.add_argument("--key", default="argument"); c.add_argument("--audit-log")
    c.add_argument("--pack", action="append"); c.add_argument("--platform")
    c.add_argument("--explain", action="store_true")
    sc = sub.add_parser("schema"); sc.set_defaults(fn=cmd_schema); sc.add_argument("--out", default="schemas")
    pk = sub.add_parser("pack"); pk.set_defaults(fn=cmd_pack)
    ps = pk.add_subparsers(dest="pack_cmd", required=True)
    x = ps.add_parser("new"); x.add_argument("name"); x.add_argument("--out", required=True)
    x.add_argument("--predicate", default="risk"); x.add_argument("--positive", default="high_risk")
    x.add_argument("--negative", default="low_risk")
    x = ps.add_parser("lint"); x.add_argument("pack"); x.add_argument("--features")
    x = ps.add_parser("test"); x.add_argument("pack"); x.add_argument("--examples", required=True)
    x = ps.add_parser("publish"); x.add_argument("pack"); x.add_argument("--version", required=True)
    x.add_argument("--registry", default="pack-registry")
    x = ps.add_parser("diff"); x.add_argument("old"); x.add_argument("new")
    x = ps.add_parser("compile"); x.add_argument("policy"); x.add_argument("--name", required=True)
    x.add_argument("--out", required=True); x.add_argument("--llm-cmd", default="claude -p")
    x.add_argument("--dry-run", action="store_true")
    au = sub.add_parser("audit"); au.set_defaults(fn=cmd_audit)
    au.add_argument("audit_cmd", choices=["verify", "show"]); au.add_argument("log")
    au.add_argument("--case"); au.add_argument("--format", choices=["json", "md"], default="md")
    r = sub.add_parser("run-agent"); r.set_defaults(fn=cmd_run_agent)
    r.add_argument("--config", default="configs/experiment.yaml"); r.add_argument("--agent", required=True)
    r.add_argument("--n", type=int, default=20); r.add_argument("--seed", type=int, default=1)
    r.add_argument("--out", default="runs/agents")
    if _has("regtech"):
        rg = sub.add_parser("regtech", help="train/evaluate the RegTech ML tiers on a finsynth release")
        rg.set_defaults(fn=cmd_regtech); rg.add_argument("--release"); rg.add_argument("--out"); rg.add_argument("--seed", type=int, default=0)
        rg.add_argument("--twin-url"); rg.add_argument("--twin-run"); rg.add_argument("--heldout")
        rg.add_argument("--kind", choices=["gbt", "lightgbm", "logistic"], help="model kind for every module")
    f = sub.add_parser("features"); f.set_defaults(fn=cmd_features)
    f.add_argument("--platform", default="configs/platform.yaml")
    a = p.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
