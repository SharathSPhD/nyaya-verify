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
    from .server import InsecureBind, make_app, serve
    n = _nyaya(a)
    pilot = None
    if a.shadow:
        from .shadow import ShadowPilot
        try:
            pilot = ShadowPilot(a.shadow)
        except (OSError, ValueError, KeyError) as e:
            raise SystemExit(f"nyaya serve: no shadow pilot in {a.shadow} (run nyaya shadow start): {e}") from None
    try:
        srv = make_app(n, a.host, a.port, insecure_no_auth=a.insecure_no_auth or None,
                       behind_tls_proxy=a.behind_tls_proxy or None, insecure_public=a.insecure_public or None,
                       allow_activation=a.workers <= 1, shadow=pilot)
    except (InsecureBind, ValueError) as e:
        raise SystemExit(f"nyaya serve: {e}") from None
    print(f"nyaya-verify on http://{a.host}:{a.port} domains={n.domains()} "
          f"auth={'roles' if os.environ.get('NYAYA_API_AUTH') else 'key' if os.environ.get('NYAYA_API_KEY') else 'off'} "
          f"audit={'on' if n.audit_log else 'off'}", flush=True)
    serve(srv, a.workers)


def cmd_mcp(a):
    from .mcp_server import build
    build(a.audit_log, a.pack, not a.no_plugins, gate=a.gate, shadow=a.shadow, cases=a.cases).serve()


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


def cmd_demo(a):
    from .demo import run_demo
    sys.exit(run_demo(Path(a.out)))


def cmd_case(a):
    """Record in, case out (docs/INTEGRATE.md)."""
    from .builtin import builtin_features
    from .intake import build_cases
    try:
        built = build_cases(json.loads(Path(a.record).read_text()), builtin_features())
    except (OSError, ValueError, KeyError) as e:
        sys.exit(f"nyaya case: {e}")
    for case, skipped in built:
        for why in skipped:
            print(f"{case.id}: left out: {why}", file=sys.stderr)
        text = case.model_dump_json(indent=1)
        if not a.out:
            print(text)
            continue
        out = Path(a.out)
        if len(built) > 1:          # one file per listed entry
            out = out.with_name(f"{out.stem}-{case.id.rsplit(':', 1)[-1]}{out.suffix}")
        out.write_text(text + "\n")
        print(out, file=sys.stderr)


def cmd_contract(a):
    """What to give the agent: decisions, rules with their conditions, absence requirements."""
    from datetime import datetime

    from .intake import contract
    from .sdk import Nyaya
    nyaya = Nyaya()
    if a.pack:
        nyaya.register(a.domain, a.pack)
    try:
        print(json.dumps(contract(nyaya.pack(a.domain), datetime.fromisoformat(a.at) if a.at else datetime.now()), indent=1))
    except (KeyError, ValueError, OSError) as e:
        sys.exit(f"nyaya contract: {e}")


def cmd_rule_audit(a):
    """Past decided cases in, a per-rule report out (docs/INTEGRATE.md). Nothing leaves this machine."""
    from .builtin import builtin_features
    from .rule_audit import audit, read_cases, table
    from .sdk import Nyaya
    nyaya = Nyaya()
    try:
        if a.pack:
            nyaya.register(a.domain, a.pack)
        pack = nyaya.pack(a.domain)
        inputs = [Path(p).resolve() for p in (a.cases, a.pack) if p and Path(p).exists()]
        if a.out and Path(a.out).resolve() in inputs:
            sys.exit("nyaya rule-audit: --out would overwrite an input file")
        rows, skipped = read_cases(a.cases, pack, builtin_features())
    except (OSError, ValueError, KeyError) as e:
        sys.exit(f"nyaya rule-audit: {e}")
    for s in skipped[:20]:
        print(f"line {s['line']} left out: {s['why']}", file=sys.stderr)
    if len(skipped) > 20:
        print(f"... and {len(skipped) - 20} more lines left out", file=sys.stderr)
    if not rows:
        sys.exit("nyaya rule-audit: no usable case in the file")
    report = {**audit(pack, rows), "lines_left_out": len(skipped)}
    print(table(report))
    if a.out:
        Path(a.out).write_text(json.dumps(report, indent=1) + "\n")
        print(f"report written to {a.out}", file=sys.stderr)


def cmd_shadow(a):
    """Watch a feed and report, blocking nothing (docs/SHADOW_PILOT.md)."""
    from .shadow import ShadowPilot, text
    try:
        if a.shadow_cmd == "start":
            packs = dict(p.split("=", 1) for p in a.pack or [])
            pilot = ShadowPilot.start(a.dir, days=a.days, keep_days=a.keep_days, packs=packs)
            print(f"pilot started: {a.days} days, ends {pilot.ends:%Y-%m-%d}")
            return
        pilot = ShadowPilot(a.dir)
        if a.shadow_cmd == "feed":
            if a.file in (None, "-"):
                n = pilot.feed(sys.stdin)
            else:
                with open(a.file, encoding="utf-8") as f:
                    n = pilot.feed(f)
            print(f"read {n} lines", file=sys.stderr)
        elif a.shadow_cmd == "finished":
            pilot.finished(json.loads(Path(a.case).read_text()))
        elif a.shadow_cmd == "erase":
            gone = pilot.erase(a.case, a.subject)
            print(f"removed {gone} lines")
            if a.subject and (lost := len(pilot.without_subject())):
                print(f"{lost} cases name no subject and cannot be found this way; remove them with --case")
            if not gone:
                sys.exit("nyaya shadow: nothing erased: no line names this " + ("case" if a.case else "subject"))
        elif a.shadow_cmd == "purge":
            print("observations deleted" if pilot.purge() else "not yet due: nothing deleted")
        else:
            from .gate import ApprovalPolicy
            volume = {k: int(v) for k, v in (x.split("=", 1) for x in a.monthly_volume or [])}
            for target in (a.out, a.differences, a.held):
                if target and Path(target).resolve().parent == pilot.dir.resolve():
                    sys.exit("nyaya shadow: write outside the pilot directory")
            report = pilot.report(ApprovalPolicy.load(a.approvals), a.region, volume)
            if not report["domains"]:
                sys.exit("nyaya shadow: no case observed yet")
            print(text(report))
            if a.out:
                Path(a.out).write_text(json.dumps(report, indent=1) + "\n")
            for target, rows in ((a.differences, pilot.differences), (a.held, pilot.held)):
                if not target:
                    continue
                fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)      # it names cases
                with os.fdopen(fd, "w") as f:
                    f.write("".join(json.dumps(r) + "\n" for r in rows()))
    except (OSError, ValueError, KeyError) as e:
        sys.exit(f"nyaya shadow: {type(e).__name__}: {e}")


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


def cmd_approver(a):
    from .approvers import decision_digest, generate_keypair, local_token

    if a.approver_cmd == "keygen":
        private, public = generate_keypair()
        fd = os.open(a.key, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(private)
        with open(a.key + ".pub", "xb") as f:
            f.write(public)
        print(f"private key: {a.key} (keep it with the reviewer, never on the agent's host)\npublic key:  {a.key}.pub")
        return
    if not a.subject:
        raise SystemExit("approver token needs --subject")
    with open(a.key, "rb") as f:
        private = f.read()
    ticket = None
    if a.ticket:
        with open(a.ticket, encoding="utf-8") as f:
            ticket = f.read().strip()
    print(local_token(private, a.subject, a.role or ["approver"], a.ttl, a.name, ticket,
                      ticket_sha256=decision_digest(a.decision) if a.decision else a.ticket_sha256))


def cmd_api_token(a):
    from .api_auth import api_token

    with open(a.key, "rb") as f:
        print(api_token(f.read(), a.subject, a.role, a.ttl))


def cmd_retention(a):
    """Holds, end-of-relationship dates and erasure (docs/RETENTION.md). Every change is itself recorded in the chain."""
    from datetime import date

    from .audit import AuditLog
    from .retention import Vault, event, load_policy

    directory = a.dir or os.environ.get("NYAYA_RETENTION_DIR")
    if not directory or not Path(directory, "vault.db").exists():
        sys.exit("no retention store: pass --dir (or NYAYA_RETENTION_DIR) as the server was given it")
    vault = Vault(directory)
    log = AuditLog(a.audit_log, os.environ.get("NYAYA_AUDIT_KEY"), vault=vault)

    def need(*names):
        missing = [n for n in names if not getattr(a, n)]
        if missing:
            sys.exit(f"retention {a.retention_cmd} needs " + ", ".join("--" + n.replace("_", "-") for n in missing))

    try:
        if a.retention_cmd == "purge":
            need("actor") if a.apply else None
            policy = load_policy(a.policy)
            due = vault.purge(policy, apply=a.apply)
            if a.apply:
                for d in due:
                    log.append(event("erasure", a.actor, **d))
            stuck = vault.never_erasable()
            names = ({raw["case_id"]: rec["case_id"] for raw, rec in zip(log.read_raw(), log.read()) if "sealed" in raw}
                     if stuck else {})
            print(json.dumps({"applied": a.apply, "rules": sorted(policy), "due": due, "open_holds": vault.open_holds(),
                              "never_erasable": [{"case_ref": r, "case_id": names.get(r)} for r in stuck]}, indent=2))
            return
        need("actor")
        if a.retention_cmd != "release" and bool(a.subject) == bool(a.case):
            sys.exit(f"retention {a.retention_cmd} needs exactly one of --subject or --case")
        target = {"subject": a.subject, "case_id": a.case}
        if a.retention_cmd == "end":
            need("date", "trigger", "jurisdiction")
            kid = vault.end(date.fromisoformat(a.date), a.trigger, a.jurisdiction, **target)
            log.append(event("end", a.actor, subject=kid, trigger=a.trigger, ended_on=a.date, jurisdiction=a.jurisdiction))
        elif a.retention_cmd == "withdraw":
            log.append(event("withdraw", a.actor, subject=vault.withdraw(**target)))
        elif a.retention_cmd == "hold":
            need("why")
            kid, hold_id = vault.hold(a.why, date.fromisoformat(a.until) if a.until else None, **target)
            log.append(event("hold", a.actor, subject=kid, hold=hold_id, until=a.until))
            print(json.dumps({"hold": hold_id}))
        else:
            need("hold")
            log.append(event("release", a.actor, subject=vault.release(a.hold), hold=a.hold))
    except (KeyError, ValueError, OSError) as e:
        sys.exit(f"nyaya retention: {e}")


def cmd_explain(a):
    """A plain-language account of one decision (docs/EXPLANATION.md)."""
    from .audit import AuditLog
    from .explain import NoCustomerExplanation, customer, load_notices, of_same_subject, staff, unreadable

    log = AuditLog(a.audit_log, os.environ.get("NYAYA_AUDIT_KEY"))
    if not log.path.exists():
        sys.exit(f"nyaya explain: no such log: {a.audit_log}")
    chain = log.verify_chain()
    if not chain.ok:
        sys.exit(f"nyaya explain: the audit chain is broken at record {chain.broken_at}: {chain.error}")
    if why := unreadable(log):
        sys.exit(f"nyaya explain: {why}")
    records = log.find(a.case)
    try:
        notices = load_notices(a.notices) if a.notices else {}
        if a.for_customer:
            text, why = customer(records, notices, a.case, of_same_subject(log, a.case),
                                 region=os.environ.get("NYAYA_REGION"))
            if why:
                print(f"standard notice only: {why} (this reason is for staff, not for the customer)", file=sys.stderr)
        else:
            case = None
            if a.case_file:
                with open(a.case_file, encoding="utf-8") as f:
                    case = json.load(f)
                case = case.get("case", case)
            text = staff(records, case, notices.get("challenge"))
    except NoCustomerExplanation as e:
        print(f"no customer explanation: {e} (this reason is for staff, not for the customer)", file=sys.stderr)
        sys.exit(2)
    except (KeyError, ValueError, OSError) as e:
        sys.exit(f"nyaya explain: {e}")
    Path(a.out).write_text(text, encoding="utf-8") if a.out else print(text, end="")


def cmd_audit(a):
    from .audit import AuditLog, render_markdown
    if a.audit_cmd == "keygen":                 # `log` is the log's name here, e.g. bank.example/audit
        from .checkpoint import generate_key
        if not a.key:
            sys.exit("nyaya audit keygen NAME --key FILE  (the verifier key is written to FILE.pub)")
        private, public = generate_key(a.log)
        fd = os.open(a.key, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)      # never overwrite a key
        with os.fdopen(fd, "w") as f:
            f.write(private + "\n")
        Path(a.key + ".pub").write_text(public + "\n")
        print(public)
        return
    log = AuditLog(a.log, os.environ.get("NYAYA_AUDIT_KEY"))
    if a.audit_cmd == "checkpoint":
        from .checkpoint import CheckpointError, make_checkpoint
        if not a.key or not log.path.exists():
            sys.exit("nyaya audit checkpoint LOG --key FILE (the log must exist)")
        try:
            print(make_checkpoint(log, Path(a.key).read_text()), end="")
        except CheckpointError as e:
            sys.exit(f"nyaya audit: {e}")
        return
    if a.audit_cmd == "verify" and a.checkpoint:
        from .checkpoint import CheckpointError, verify_checkpoint
        if not a.public_key or not log.path.exists():
            sys.exit("verifying a checkpoint needs --public-key and an existing log")
        try:
            cp = verify_checkpoint(log, Path(a.checkpoint).read_text(), Path(a.public_key).read_text())
        except CheckpointError as e:
            print(json.dumps({"ok": False, "error": str(e)}))
            sys.exit(1)
        print(json.dumps({"ok": True, "covered_records": cp.size, "signed_at": cp.time, "origin": cp.origin}))
        return
    if a.audit_cmd == "verify":
        if not log.path.exists():
            print(json.dumps({"ok": False, "error": f"no such log: {a.log}"}))
            sys.exit(1)
        r = log.verify_chain(a.expect_head)
        print(json.dumps({"ok": r.ok, "records": r.records, "error": r.error,
                          "broken_at": r.broken_at, "head": r.head}))
        sys.exit(0 if r.ok else 1)
    sel = log.find(a.case) if a.case else log.read()
    if a.format == "md":
        print("\n---\n".join(render_markdown(r) for r in sel))
    else:
        print(json.dumps(sel, indent=2))


def cmd_run_agent(a):
    """Run a configured agent (simulated or Claude copilot) on fresh worlds through the platform."""
    from .synth.gold import build_gold, require_decider, undecided
    from .synth.worlds import get_world
    cfg, plat = _load(a.config)
    domain, agent, adapter = plat.build_agent(a.agent)
    t = datetime.fromisoformat(cfg["decision_time"])
    rng = random.Random(a.seed)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    log = []
    done = misses = 0
    require_decider(plat.pack(domain))
    while done < a.n:
        case = get_world(domain)(rng, f"{a.agent}-{done}", plat.features, t,
                                 cfg["domains"][domain]["world"])
        gold = build_gold(case, plat.pack(domain))
        if gold is None:
            misses = undecided(plat.pack(domain), misses)
            continue
        misses = 0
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




def _has(module: str) -> bool:
    """True when an optional module is installed."""
    import importlib.util
    return importlib.util.find_spec(f"nyaya_verify.{module}") is not None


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
    s.add_argument("--platform", help="platform.yaml; default = built-in packs")
    s.add_argument("--pack", action="append", help="extra domain as name=path/to/pack.yaml")
    s.add_argument("--audit-log"); s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--shadow", help="a started pilot directory: also take its feed on /v1/shadow/ (docs/SHADOW_PILOT.md)")
    s.add_argument("--port", type=int, default=8787)
    s.add_argument("--workers", type=int, default=1,
                   help="worker processes (POSIX); more than 1 disables pack activation and metrics are per process")
    s.add_argument("--insecure-no-auth", action="store_true",
                   help="older name of --insecure-public")
    s.add_argument("--behind-tls-proxy", action="store_true",
                   help="a proxy terminates TLS and nothing else reaches this port (needed, with NYAYA_API_AUTH, off loopback)")
    s.add_argument("--insecure-public", action="store_true",
                   help="listen off loopback without role tokens or TLS, accepting that whoever reaches the port can use it")
    tk = sub.add_parser("api-token", help="a local API token with roles (docs/SERVER_ACCESS.md)")
    tk.set_defaults(fn=cmd_api_token); tk.add_argument("key", help="private key file (nyaya approver keygen)")
    tk.add_argument("--subject", required=True)
    tk.add_argument("--role", action="append", required=True, help="repeatable: read, submit, approve, administer")
    tk.add_argument("--ttl", type=float, default=3600.0, help="seconds (the server's max_age_s also applies)")
    m = sub.add_parser("mcp", help="MCP server over stdio"); m.set_defaults(fn=cmd_mcp)
    m.add_argument("--audit-log"); m.add_argument("--pack", action="append")
    m.add_argument("--no-plugins", action="store_true")
    m.add_argument("--shadow", help="a started pilot directory: only record what the agent proposes, say nothing back "
                                    "(or set NYAYA_SHADOW)")
    m.add_argument("--cases", help="with --shadow: your case file (.json, .jsonl) or folder (or set NYAYA_SHADOW_CASES)")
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
    cs = sub.add_parser("case", help="build a case from a record: the facts are computed (docs/INTEGRATE.md)")
    cs.set_defaults(fn=cmd_case); cs.add_argument("record"); cs.add_argument("--out")
    ct = sub.add_parser("contract", help="the rules and decisions to give your agent (docs/INTEGRATE.md)")
    ct.set_defaults(fn=cmd_contract); ct.add_argument("domain"); ct.add_argument("--pack", help="a pack file or built-in name")
    ct.add_argument("--at", help="rules in force at this time (default now)")
    ra = sub.add_parser("rule-audit", help="how each rule did on your past decided cases, run locally (docs/INTEGRATE.md)")
    ra.set_defaults(fn=cmd_rule_audit); ra.add_argument("domain"); ra.add_argument("cases", help="JSON lines of {case, decision}")
    ra.add_argument("--pack", help="a pack file or built-in name"); ra.add_argument("--out", help="also write the report as JSON")
    sh = sub.add_parser("shadow", help="a pilot that watches your feed, blocks nothing and reports (docs/SHADOW_PILOT.md)")
    sh.set_defaults(fn=cmd_shadow)
    shs = sh.add_subparsers(dest="shadow_cmd", required=True)
    x = shs.add_parser("start"); x.add_argument("dir"); x.add_argument("--days", type=int, default=30)
    x.add_argument("--keep-days", type=int, default=90, help="days after the end before purge deletes the observations")
    x.add_argument("--pack", action="append", help="your own pack as domain=path.yaml")
    x = shs.add_parser("feed"); x.add_argument("dir"); x.add_argument("file", nargs="?", help="JSON lines; default stdin")
    x = shs.add_parser("report"); x.add_argument("dir"); x.add_argument("--out", help="also write the report as JSON")
    x.add_argument("--region"); x.add_argument("--approvals", help="your approval policy (docs/HUMAN_APPROVAL.md)")
    x.add_argument("--monthly-volume", action="append", help="domain=cases a month; default: the rate observed")
    x.add_argument("--differences", help="write the ids of cases to look at (names cases; keep it on your machine)")
    x_held = "write the ids of the cases a person would have to take up (names cases; keep it on your machine)"
    shs.choices["report"].add_argument("--held", help=x_held)
    x = shs.add_parser("finished", help="your agent's run on this case has ended: catch one that recorded nothing")
    x.add_argument("dir"); x.add_argument("case", help="your own case or record file")
    x = shs.add_parser("erase"); x.add_argument("dir"); x.add_argument("--case"); x.add_argument("--subject")
    x = shs.add_parser("purge"); x.add_argument("dir")
    dm = sub.add_parser("demo", help="verify one case per domain and show the audit trail"); dm.set_defaults(fn=cmd_demo)
    dm.add_argument("--out", default="nyaya-demo")
    ap = sub.add_parser("approver", help="keys and tokens for the local approval option (docs/HUMAN_APPROVAL.md)")
    ap.set_defaults(fn=cmd_approver); ap.add_argument("approver_cmd", choices=["keygen", "token"])
    ap.add_argument("key", help="private key file (keygen writes it, and the public key beside it as .pub)")
    ap.add_argument("--subject", help="who the token is for"); ap.add_argument("--name")
    ap.add_argument("--role", action="append", help="repeatable; default: approver")
    ap.add_argument("--ticket", help="file holding the verification ticket being decided; the token is good for it only")
    ap.add_argument("--ticket-sha256", help="the same, by the ticket's SHA-256 (the case desk shows it)")
    ap.add_argument("--decision", help="a desk decision that releases no action (confirm, override, ...), as the desk shows it")
    ap.add_argument("--ttl", type=float, default=900.0, help="seconds the token lasts (default 900)")
    rt = sub.add_parser("retention", help="holds, end dates and erasure for the audit log (docs/RETENTION.md)")
    rt.set_defaults(fn=cmd_retention); rt.add_argument("retention_cmd", choices=["end", "withdraw", "hold", "release", "purge"])
    rt.add_argument("audit_log"); rt.add_argument("--dir", help="retention store; default NYAYA_RETENTION_DIR")
    rt.add_argument("--actor", help="who is doing this"); rt.add_argument("--subject", help="the subject_ref"); rt.add_argument("--case", help="a case id (for cases without a subject)")
    rt.add_argument("--date", help="YYYY-MM-DD the relationship, occasional transaction or refusal ended")
    rt.add_argument("--trigger", choices=["relationship_end", "occasional_transaction", "refusal"])
    rt.add_argument("--jurisdiction"); rt.add_argument("--why", help="reason for a hold (kept in the store, not the log)")
    rt.add_argument("--until", help="YYYY-MM-DD; a hold without it lasts until released"); rt.add_argument("--hold", type=int)
    rt.add_argument("--policy", help="retention policy JSON; default NYAYA_RETENTION_POLICY")
    rt.add_argument("--apply", action="store_true", help="destroy the keys of what is due (without it, only list)")
    ex = sub.add_parser("explain", help="plain-language account of one decision (docs/EXPLANATION.md)")
    ex.set_defaults(fn=cmd_explain); ex.add_argument("audit_log"); ex.add_argument("--case", required=True)
    ex.add_argument("--for-customer", action="store_true", help="only released wording; refuses when there is none")
    ex.add_argument("--notices", help="released wording and the challenge route (JSON)")
    ex.add_argument("--case-file", help="the case as submitted, to show the values of the facts"); ex.add_argument("--out")
    au = sub.add_parser("audit"); au.set_defaults(fn=cmd_audit)
    au.add_argument("audit_cmd", choices=["verify", "show", "checkpoint", "keygen"]); au.add_argument("log")
    au.add_argument("--key", help="private signing key file (checkpoint, keygen)")
    au.add_argument("--checkpoint", help="signed checkpoint file to check the log against (verify)")
    au.add_argument("--public-key", help="verifier key file for --checkpoint")
    au.add_argument("--expect-head", help="a record hash noted earlier; fail if it is gone (truncation)")
    au.add_argument("--case"); au.add_argument("--format", choices=["json", "md"], default="md")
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
