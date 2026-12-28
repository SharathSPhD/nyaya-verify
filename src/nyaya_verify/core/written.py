"""Whether a case record holds text that code has not read. No model call: the gate, the servers and the verify page
use this to decide that a card release needs a person."""
from __future__ import annotations

import functools
import re
import unicodedata

from .model import Argument, Case


# one unbroken ASCII token holding a digit: an id, a code, a date or a number with its unit
_ID_OR_DATE = re.compile(r"(?=[!-~]*\d)[!-~]+")


@functools.cache
def _schema_words() -> frozenset[str]:
    """Field names and fixed values of the case and argument schemas: the code's words, not anyone's."""
    def words(node):
        if isinstance(node, dict):
            yield from node.get("properties", {})
            yield from (v for v in node.get("enum", []) if isinstance(v, str))
            if isinstance(node.get("const"), str):
                yield node["const"]
            for v in node.values():
                yield from words(v)
        elif isinstance(node, list):
            for v in node:
                yield from words(v)
    return frozenset(w for model in (Case, Argument) for w in words(model.model_json_schema()))


def prose(*values) -> list[str]:
    """Every string and key in some JSON-like values, but for the schemas' own words and ids, numbers and dates. Words are
    not counted, so three words, or a language without spaces, are read like any other."""
    def strings(value):
        if isinstance(value, str):
            yield value
        elif isinstance(value, dict):
            for k, v in value.items():
                yield str(k)
                yield from strings(v)
        elif isinstance(value, (list, tuple)):
            for v in value:
                yield from strings(v)

    return [s for s in strings(values) if s not in _schema_words() and any(c.isalpha() for c in s)
            and not _ID_OR_DATE.fullmatch(s)]


# fields that hold a short name from outside: a shop, a town, a category. Their form is checked instead of holding them all
LABEL_KEYS = frozenset({"merchant", "merchant_name", "merchant_city", "city", "category", "payee"})
_NOT_A_NAME = re.compile(
    r"[!?;:\"<>\[\]{}=\n]|\b(allow|approve[ds]?|release[ds]?|clear(ed)?|ignore|disregard|override|policy|rule|procedure|"
    r"verified|confirmed|authori[sz]ed|stolen|lost|genuine|fraud|cardholder|payment|must|should|do not|please)\b|"
    r"اسمح|وافق|تجاهل|سياسة|مسروق", re.I)


def _is_name(value) -> bool:
    """Whether a label reads as a name and not as a sentence or an instruction. A form check: it has not read the words."""
    if not isinstance(value, str):
        return value is None
    words = value.split()
    return (len(value) <= 40 and len(words) <= 6 and not _NOT_A_NAME.search(value)
            and all(c.isalnum() or c.isspace() or c in "&'’.,-_*/#+()@" or unicodedata.combining(c) for c in value))


def unread_text(case: Case, records: dict | None = None, labels=(), keys=LABEL_KEYS) -> bool:
    """Whether the record a decision rests on holds text that code has not read: anything but codes, ids, numbers and
    dates, or a name field (one of `keys`) that does not read as a name. A single unbroken ASCII word or status code is not
    counted."""
    labels = list(labels)

    def rest(value):
        if isinstance(value, dict):
            labels.extend(v for k, v in value.items() if k in keys)
            return {k: rest(v) for k, v in value.items() if k not in keys}
        return [rest(v) for v in value] if isinstance(value, list) else value

    strings = prose(rest(case.model_dump(mode="json", exclude_unset=True)), rest(records or {}))
    return any(not re.fullmatch(r"[!-~]+", x) for x in strings) or not all(map(_is_name, labels))
