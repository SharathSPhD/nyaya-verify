"""Command line: nyaya generate | evaluate | verify | serve | run-agent | features."""
from __future__ import annotations

import argparse
import json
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
    from .evaluation.runner import ablation, compare_baselines, metrics, objectives, pivots, run_items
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


def cmd_serve(a):
    from .platform.service import Platform, make_server
    srv = make_server(Platform.from_config(a.platform), a.host, a.port)
    print(f"nyaya-verify platform on http://{a.host}:{a.port}  (POST /verify/<domain>, GET /domains)")
    srv.serve_forever()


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


def main(argv=None):
    p = argparse.ArgumentParser(prog="nyaya", description=__doc__)
    sub = p.add_subparsers(required=True)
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
    s.add_argument("--platform", default="configs/platform.yaml")
    s.add_argument("--host", default="127.0.0.1"); s.add_argument("--port", type=int, default=8787)
    r = sub.add_parser("run-agent"); r.set_defaults(fn=cmd_run_agent)
    r.add_argument("--config", default="configs/experiment.yaml"); r.add_argument("--agent", required=True)
    r.add_argument("--n", type=int, default=20); r.add_argument("--seed", type=int, default=1)
    r.add_argument("--out", default="runs/agents")
    f = sub.add_parser("features"); f.set_defaults(fn=cmd_features)
    f.add_argument("--platform", default="configs/platform.yaml")
    a = p.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
