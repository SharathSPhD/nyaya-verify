"""Emit one AnTT module per (case, argument): data plus one theorem per audit, each proved by `refl`."""
from __future__ import annotations

from ..core.model import Argument, Case
from ..core.pack import DomainPack
from .encode import Encoder

NAMES = ("Lst nil cons Fa mk_fa Ev mk_ev Cnd mk_cnd mk_cin Rl mk_rl Ht mk_ht Ab mk_ab Sr mk_sr "
         "Rq mk_rq Ag mk_ag Cs mk_cs Hc mk_hc c_history")


def emit_item(case: Case, arg: Argument, pack: DomainPack, audits: dict[str, str], history=None) -> str:
    enc = Encoder(case, arg, pack)
    checks = ", ".join(audits.values())
    lines = [
        "from Prim.Native.Nat use ℕ",
        "from std.Bool use true",
        "from std.Path use refl, ◌≡◌",
        f"from nyaya_formal.Nyaya use {NAMES.replace(' ', ', ')}, {checks}",
        "",
        "abbrev C : Cs",
        f"C = {enc.case_term()}",
        "",
        "abbrev A : Ag",
        f"A = {enc.arg_term()}",
        "",
    ]
    for cls, fn in audits.items():
        lines += [f"thm_{cls} : {fn} C A ≡ true", f"thm_{cls} = refl", ""]
    if history is not None:
        lines += ["abbrev H : Lst Hc", f"H = {enc.history_term(history)}", "",
                  "thm_history : c_history C A H ≡ true", "thm_history = refl", ""]
    return "\n".join(lines)
