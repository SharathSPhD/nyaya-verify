"""Reference data for the ecosystem layer. Everything here is illustrative modelling input (rail rules, currencies, FX,
unit values, Incoterm factors), written from the regtech knowledge base and public descriptions, NOT market statistics."""
from __future__ import annotations

EURO_AREA = {"AT", "BE", "HR", "CY", "EE", "FI", "FR", "DE", "GR", "IE", "IT", "LV", "LT", "LU", "MT", "NL", "PT", "SK", "SI", "ES", "BG"}
CCY = {"US": "USD", "GB": "GBP", "JP": "JPY", "CH": "CHF", "CA": "CAD", "AU": "AUD", "CN": "CNY", "IN": "INR", "AE": "AED", "SA": "SAR",
       "BR": "BRL", "MX": "MXN", "TR": "TRY", "ZA": "ZAR", "NG": "NGN", "RU": "RUB", "SG": "SGD", "HK": "HKD", "KR": "KRW", "SE": "SEK",
       "NO": "NOK", "DK": "DKK", "PL": "PLN", "CZ": "CZK", "HU": "HUF", "EG": "EGP", "QA": "QAR", "KW": "KWD", "JO": "JOD", "PK": "PKR"}
# illustrative EUR per 1 unit of currency
FX_EUR = {"EUR": 1.0, "USD": 0.92, "GBP": 1.17, "JPY": 0.0061, "CHF": 1.06, "CAD": 0.68, "AUD": 0.61, "CNY": 0.127, "INR": 0.011,
          "AED": 0.25, "SAR": 0.245, "BRL": 0.17, "MXN": 0.052, "TRY": 0.028, "ZAR": 0.049, "NGN": 0.0006, "RUB": 0.010, "SGD": 0.68,
          "HKD": 0.118, "KRW": 0.00068, "SEK": 0.088, "NOK": 0.086, "DKK": 0.134, "PLN": 0.23, "CZK": 0.04, "HUF": 0.0025,
          "EGP": 0.019, "QAR": 0.253, "KWD": 3.0, "JOD": 1.3, "PKR": 0.0033}
ZERO_DEC = {"JPY", "KRW", "HUF"}
CLEARING = {"USD": "US", "EUR": "DE", "GBP": "GB", "JPY": "JP", "CHF": "CH", "CNY": "HK", "CAD": "CA", "AUD": "AU"}   # where nostro banks sit


def ccy_of(iso2: str) -> str:
    return "EUR" if iso2 in EURO_AREA else CCY.get(iso2, "USD")   # unlisted economies settle in USD (dollarised or USD-pegged)


# domestic rails (country -> {instrument: [(rail, weight)]}); high-value RTGS names per KB module M01/M02
RTGS = {"US": "FEDWIRE", "GB": "CHAPS", "AE": "UAEFTS", "SA": "SARIE", "JP": "BOJ_NET", "CH": "SIC", "IN": "RTGS_IN", "BR": "STR"}
INSTANT = {"US": [("ACH", .85), ("RTP", .10), ("FEDNOW", .05)], "GB": [("FPS", .7), ("BACS", .3)], "AE": [("AANI", .5), ("UAEFTS_RETAIL", .5)],
           "SA": [("SARIE_INSTANT", .6), ("MADA", .4)], "IN": [("UPI", .7), ("NEFT", .3)], "BR": [("PIX", .9), ("TED", .1)]}
SEPA_INST_CAP = None          # no scheme cap since 5 Oct 2025 (KB M02); a 100,000 EUR convention is used for scheme mix only
INSTANT_LIMITS_EUR = {"RTP": 10_000_000 * .92, "FEDNOW": 10_000_000 * .92, "FPS": 1_000_000 * 1.17, "UPI": 100_000 * .011}

# sector/commodity table: hs6 -> (description, base USD per kg, log-sd). Seven rows follow the KB notebook p07; the rest are illustrative.
HS = {"090111": ("Coffee, not roasted", 4.5, .25), "740311": ("Refined copper cathodes", 8.5, .12), "710812": ("Gold, non-monetary, unwrought", 60000.0, .06),
      "300490": ("Medicaments, retail packs", 70.0, .45), "847130": ("Portable computers", 140.0, .30), "870323": ("Passenger cars 1500-3000cc", 14.0, .30),
      "271019": ("Petroleum oils, refined", 0.85, .18), "100199": ("Wheat and meslin", 0.30, .15), "520100": ("Cotton, not carded", 1.9, .15),
      "720890": ("Flat-rolled iron or steel", 0.9, .18), "100630": ("Rice, semi-milled", 0.55, .20), "854231": ("Integrated circuits, processors", 650.0, .55),
      "620342": ("Men's cotton trousers", 22.0, .35), "390110": ("Polyethylene, low density", 1.2, .15)}
INCOTERM_TO_FOB = {"EXW": 1.04, "FCA": 1.02, "FOB": 1.0, "CFR": .95, "CIF": .94, "CIP": .94, "DAP": .92, "DPU": .92, "DDP": .88}
INCOTERM_W = [("FOB", .3), ("CIF", .25), ("CFR", .12), ("EXW", .1), ("FCA", .1), ("DAP", .08), ("DDP", .05)]
PAY_METHOD_W = [("open_account", .80), ("documentary_credit", .12), ("documentary_collection", .08)]   # M07: ~80% open account

DD_RAIL = {"GB": "BACS_DD", "US": "ACH_DEBIT", "AU": "BECS_DD", "CA": "PAD", "JP": "ZENGINSEN_DD"}   # direct-debit schemes outside SEPA
