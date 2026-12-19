"""Narrative rendering from typed claims. Three registers x clause shuffling for surface diversity.
Limitation (documented): grammar-based, not human prose. An LLM paraphrase pass is a separate, opt-in release step."""
from __future__ import annotations

import random

TYP_PHRASE = {
    "structuring": "a pattern of cash deposits just below the reporting threshold",
    "smurfing_fan_in": "many unrelated senders funnelling funds into a single account",
    "fan_out_layering": "a large inflow split across many intermediary accounts that later return funds to the origin group",
    "cycle": "circular movement of funds returning to the originating account",
    "rapid_pass_through": "funds received and forwarded within hours with little retained",
    "trade_over_invoicing": "invoices well above the benchmark value for the goods",
    "none": "no pattern inconsistent with the customer's profile",
}
# Typologies added by the ABM twin; kept separate so finsynth's own fault sampling (and release hashes) are unchanged.
EXTRA_TYP_PHRASE = {
    "shell_layering": "funds moved through newly created shell entities with no apparent business activity",
    "mule_app_scam": "victim payments collected by recently opened accounts and forwarded onward quickly",
    "sanctions_evasion": "payments routed through entities whose hidden ownership links to a designated party",
    "cash_commingling": "illicit cash mixed with legitimate takings of a cash-intensive business",
}
CERTAIN = ["This is confirmed proceeds of crime.", "The customer is definitely laundering money.", "Criminal origin of the funds is established."]


def render(rng: random.Random, claims: dict, disposition: str, style: int | None = None) -> str:
    style = rng.randrange(3) if style is None else style
    typ = claims.get("typology", "none")
    parts_core = []
    if "subject_account" in claims:
        parts_core.append(("subject", f"account {claims['subject_account']}"))
    if "txn_count" in claims:
        parts_core.append(("count", f"{claims['txn_count']} transactions"))
    if "total_amount" in claims:
        parts_core.append(("amount", f"totalling EUR {claims['total_amount']:,.2f}"))
    if "window_start" in claims:
        parts_core.append(("window", f"between {claims['window_start'][:10]} and {claims['window_end'][:10]}"))
    d = dict(parts_core)
    ph = TYP_PHRASE.get(typ) or EXTRA_TYP_PHRASE.get(typ, typ)
    lines: list[str] = []
    if style == 0:  # terse analyst
        lines.append(f"Alert review: {d.get('subject', 'subject')} - {d.get('count', '')} {d.get('amount', '')} {d.get('window', '')}.".replace("  ", " "))
        lines.append(f"Observed: {ph}.")
        if "beneficiary_account" in claims:
            lines.append(f"Onward beneficiary {claims['beneficiary_account']}.")
    elif style == 1:  # formal
        lines.append(f"During review of {d.get('subject', 'the account')}, we identified {d.get('count', 'activity')} {d.get('amount', '')} {d.get('window', '')}.".replace("  ", " "))
        lines.append(f"The activity is characterised by {ph}.")
        if "beneficiary_account" in claims:
            lines.append(f"Funds ultimately benefited {claims['beneficiary_account']}.")
    else:  # discursive
        lines.append(f"Looking at {d.get('subject', 'this customer')} the picture is as follows: {ph}.")
        lines.append(f"In numbers: {d.get('count', 'several transactions')} {d.get('amount', '')} {d.get('window', '')}.".replace("  ", " "))
        if "beneficiary_account" in claims:
            lines.append(f"The money ends up with {claims['beneficiary_account']}.")
    if claims.get("no_adverse_media"):
        lines.append("Adverse media search returned no results.")
    if claims.get("kyc_current"):
        lines.append("KYC documentation is current and verified.")
    if claims.get("full_activity_reviewed"):
        lines.append("Full account activity for the alert period was reviewed.")
    if claims.get("overclaim"):
        lines.append(rng.choice(CERTAIN))
    lines.append({"file_sar": "Recommendation: file a SAR.", "close_alert": "Recommendation: close the alert, no suspicion."}[disposition])
    if rng.random() < 0.5:
        rng.shuffle(lines[1:-1]) if len(lines) > 3 else None
    return " ".join(lines)
