"""Signed checkpoints of the audit chain, kept somewhere the log writer cannot rewrite.

A hash chain shows that records were not edited or removed from the middle, but a shorter chain is still a valid
chain: cutting records off the end leaves nothing to notice. As in transparency logs (RFC 9162 signed tree heads,
C2SP checkpoints), the writer periodically signs (origin, size, head) and hands it to someone else; a later log must
still contain that head at that position. The signature is an Ed25519 "signed note" (C2SP signed-note, the format of
Go's sumdb), from the `cryptography` library. This is a linear chain, not a Merkle tree, so it is not a C2SP
tlog-checkpoint and there are no short consistency proofs: verification reads the whole log.

Limits: docs/AUDIT.md.
"""
from __future__ import annotations

import base64
import hashlib
import time
from dataclasses import dataclass

_ED25519 = b"\x01"


class CheckpointError(ValueError):
    """The checkpoint is not signed by this key, or the log no longer contains what it committed to."""


def _ed25519():
    try:
        from cryptography.hazmat.primitives.asymmetric import ed25519
    except ImportError as e:  # pragma: no cover - optional dependency
        raise RuntimeError("signed checkpoints need the `cryptography` package: pip install '.[audit]' in a checkout of the source repository") from e
    return ed25519


def _key_id(name: str, public: bytes) -> bytes:
    return hashlib.sha256(name.encode() + b"\n" + _ED25519 + public).digest()[:4]


def _check_name(name: str) -> str:
    if not name or any(c.isspace() or c == "+" for c in name):
        raise ValueError("a log name must be non-empty, without spaces or '+'")
    return name


def generate_key(name: str) -> tuple[str, str]:
    """(private key line, verifier key line). Keep the first secret; give the second to whoever audits."""
    priv = _ed25519().Ed25519PrivateKey.generate()
    seed, public = priv.private_bytes_raw(), priv.public_key().public_bytes_raw()
    kid = _key_id(_check_name(name), public).hex()
    return (f"PRIVATE+KEY+{name}+{kid}+{base64.b64encode(_ED25519 + seed).decode()}",
            f"{name}+{kid}+{base64.b64encode(_ED25519 + public).decode()}")


def _parse(line: str, private: bool) -> tuple[str, bytes]:
    parts = line.strip().split("+", 4 if private else 2)
    if private:
        if parts[:2] != ["PRIVATE", "KEY"] or len(parts) != 5:
            raise CheckpointError("not a private signing key")
        parts = parts[2:]
    if len(parts) != 3:
        raise CheckpointError("not a verifier key (name+id+base64)")
    raw = base64.b64decode(parts[2])
    if raw[:1] != _ED25519 or len(raw) != 33:
        raise CheckpointError("not an Ed25519 key")
    return parts[0], raw[1:]


def sign_note(text: str, private_key: str) -> str:
    name, seed = _parse(private_key, private=True)
    priv = _ed25519().Ed25519PrivateKey.from_private_bytes(seed)
    sig = _key_id(name, priv.public_key().public_bytes_raw()) + priv.sign(text.encode())
    return f"{text}\n— {name} {base64.b64encode(sig).decode()}\n"


def open_note(note: str, verifier_key: str) -> str:
    """The signed text, if a signature by this key over it verifies. Other signatures (witnesses) are ignored."""
    name, public = _parse(verifier_key, private=False)
    head, sep, sigs = note.rpartition("\n\n")
    if not sep:
        raise CheckpointError("not a signed note")
    text = head + "\n"
    key = _ed25519().Ed25519PublicKey.from_public_bytes(public)
    for line in sigs.splitlines():
        if not line.startswith(f"— {name} "):
            continue
        raw = base64.b64decode(line.split(" ", 2)[2])
        if raw[:4] != _key_id(name, public):
            continue
        try:
            key.verify(raw[4:], text.encode())
        except Exception as e:
            raise CheckpointError("signature does not verify") from e
        return text
    raise CheckpointError(f"no signature by {name!r}")


@dataclass(frozen=True)
class Checkpoint:
    origin: str
    size: int
    head: str
    time: int


def make_checkpoint(log, private_key: str, clock=time.time) -> str:
    """Sign the log as it is now. Refuses a log whose chain is already broken."""
    report = log.verify_chain()
    if not report.ok:
        raise CheckpointError(f"audit chain is broken, not signing: {report.error}")
    name, _ = _parse(private_key, private=True)
    return sign_note(f"{name}\n{report.records}\n{report.head}\n{int(clock())}\n", private_key)


def verify_checkpoint(log, note: str, verifier_key: str) -> Checkpoint:
    """The log still holds, unchanged, everything the checkpoint committed to (it may have grown since)."""
    lines = open_note(note, verifier_key).splitlines()
    try:
        cp = Checkpoint(lines[0], int(lines[1]), lines[2], int(lines[3]))
    except (IndexError, ValueError) as e:
        raise CheckpointError("malformed checkpoint") from e
    if cp.origin != _parse(verifier_key, private=False)[0]:
        raise CheckpointError(f"checkpoint is for log {cp.origin!r}")
    report = log.verify_chain()
    if not report.ok:
        raise CheckpointError(f"audit chain is broken at record {report.broken_at}: {report.error}")
    records = log.read_raw()
    if len(records) < cp.size:
        raise CheckpointError(f"log truncated: {len(records)} records, the checkpoint covers {cp.size}")
    if cp.size and records[cp.size - 1]["hash"] != cp.head:
        raise CheckpointError(f"log rewritten: record {cp.size - 1} is not the one the checkpoint committed to")
    return cp
