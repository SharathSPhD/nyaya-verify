"""Emit one AnTT module per (case, argument): data plus one theorem per audit, each proved by `refl`."""
from __future__ import annotations

from ..core.model import Argument, Case
from ..core.pack import DomainPack
from .encode import BOOL_OFF, INF, NUM_OFF, STR_OFF, Encoder

NAMES = ("Lst nil cons Fa mk_fa Ev mk_ev Cnd mk_cnd mk_cin Rl mk_rl Ht mk_ht Ab mk_ab Sr mk_sr "
         "Rq mk_rq Sc mk_sc Rb mk_rb Ag mk_ag Cs mk_cs Hc mk_hc c_history")


def emit_item(case: Case, arg: Argument, pack: DomainPack, audits: dict[str, str], history=None,
              override: tuple[str, str] | None = None) -> str:
    """`override` = (C term, A term) written by someone else (the Claude pilot); the theorems stay ours."""
    enc = Encoder(case, arg, pack)
    checks = ", ".join(audits.values())
    consts = ["abbrev NUM : ℕ", f"NUM = {NUM_OFF}", "abbrev STR : ℕ", f"STR = {STR_OFF}",
              "abbrev BOOL : ℕ", f"BOOL = {BOOL_OFF}", "abbrev INF : ℕ", f"INF = {INF}", ""] if override else []
    c_term, a_term = override if override else (enc.case_term(), enc.arg_term())
    lines = [
        "from Prim.Native.Nat use ℕ, ◌+◌, ◌*◌",
        "from std.Bool use true",
        "from std.Path use refl, ◌≡◌",
        f"from nyaya_formal.Nyaya use {NAMES.replace(' ', ', ')}, {checks}",
        "",
        *consts,
        "abbrev C : Cs",
        f"C = {c_term}",
        "",
        "abbrev A : Ag",
        f"A = {a_term}",
        "",
    ]
    for cls, fn in audits.items():
        lines += [f"thm_{cls} : {fn} C A ≡ true", f"thm_{cls} = refl", ""]
    if history is not None:
        lines += ["abbrev H : Lst Hc", f"H = {enc.history_term(history)}", "",
                  "thm_history : c_history C A H ≡ true", "thm_history = refl", ""]
    return "\n".join(lines)
