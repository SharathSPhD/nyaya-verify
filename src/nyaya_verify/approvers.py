"""Who is approving: authenticated approvers for the human step of the action gate (docs/HUMAN_APPROVAL.md).

There is no user store here. An approver proves who they are with a signed token (JWT) that carries their roles:

* **OIDC** — a token from the bank's identity provider, checked against the provider's published keys (issuer,
  audience, signature algorithm, expiry and age are all required).
* **Local** — for a laptop or a small install: a token signed with an Ed25519 private key that the reviewer (or their
  administrator) keeps; the host that checks it holds only the public key, which its config binds to one
  person and their roles (`nyaya approver keygen | token`).

An agent must not be able to approve. A token is refused if it has no approver role, if it looks like a
machine-to-machine (client credentials) token, or if its subject or client is listed under `agents`.

A token can be withdrawn before it expires: a local deny list (`revoked_file`), and for OIDC providers that offer it,
token introspection (RFC 7662). Both refuse when they cannot be read. A local token is by default good for one
decision only (ticket binding).

Needs PyJWT (`pip install '.[approvals]' in a checkout of the source repository`). Token checks follow RFC 8725: a fixed list of asymmetric
algorithms, explicit issuer and audience, and no key taken from the token itself.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import time
import urllib.request
from dataclasses import dataclass
from urllib.parse import quote, urlencode, urlparse

LOCAL_ISSUER = "nyaya-local"
AUDIENCE = "nyaya-approval"
LOCAL_TYPE = "nyaya-approval+jwt"
ALGORITHMS = ("RS256", "RS384", "RS512", "PS256", "PS384", "PS512", "ES256", "ES384", "EdDSA")
TICKET_CLAIM = "nyaya_ticket"


class AuthenticationFailed(PermissionError):
    """The token does not prove that a person allowed to approve is approving."""


@dataclass(frozen=True)
class Approver:
    subject: str
    issuer: str
    roles: frozenset
    name: str
    token_id: str                 # the token's jti, else a digest of the token; never the token itself
    aliases: frozenset = frozenset()   # every login the token gives for this person, case-folded

    @property
    def key(self) -> tuple[str, str]:
        return self.issuer, self.subject


def _jwt():
    try:
        import jwt
    except ImportError as e:  # pragma: no cover - exercised only without the extra
        raise RuntimeError("authenticated approvals need PyJWT: pip install '.[approvals]' in a checkout of the source repository") from e
    return jwt


def _claim(claims: dict, path: str):
    """`realm_access.roles` style lookup; a claim whose own name contains dots (a URL) is tried first."""
    if path in claims:
        return claims[path]
    node = claims
    for part in path.split("."):
        node = node.get(part) if isinstance(node, dict) else None
    return node


def audiences(value) -> frozenset:
    """An `aud` claim or a configured audience, written as one string or a list, as a set."""
    return frozenset(value if isinstance(value, list) else [value])


def _api_audiences() -> frozenset:
    """What counts as an API token's audience for the approval side (docs/SERVER_ACCESS.md)."""
    out, path = {"nyaya-api"}, os.environ.get("NYAYA_API_AUTH")
    if path:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        for part in ("oidc", "local"):
            if (d.get(part) or {}).get("audience"):
                out |= audiences(d[part]["audience"])
    return frozenset(out)


def _secure_url(url: str) -> str:
    u = urlparse(url)
    if u.scheme == "https" or (u.scheme == "http" and u.hostname in ("127.0.0.1", "localhost", "::1")):
        return url
    raise ValueError(f"identity provider URL must be https: {url!r}")


def _key_bytes(pem: str) -> bytes:
    """The key itself, so that one key written two ways is still one key."""
    from cryptography.hazmat.primitives import serialization as s

    return s.load_pem_public_key(pem.encode()).public_bytes(s.Encoding.DER, s.PublicFormat.SubjectPublicKeyInfo)


class ApproverAuthenticator:
    """Checks a token and returns the :class:`Approver`, or raises :class:`AuthenticationFailed`."""

    local_type = LOCAL_TYPE            # the header type and default audience a local token must carry
    local_audience = AUDIENCE

    def __init__(self, *, oidc: dict | None = None, local: dict | None = None, role_map: dict | None = None,
                 agents: list | None = None, max_age_s: float = 3600.0, require_ticket_binding: bool | None = None,
                 revoked_file: str | None = None,
                 leeway_s: float = 30.0, clock=time.time):
        if not oidc and not local:
            raise ValueError("configure an OIDC provider, local public keys, or both")
        jwt = _jwt()
        self.role_map = dict(role_map or {})
        self.agents = frozenset(agents or ())
        self.max_age_s, self.leeway_s, self._clock = float(max_age_s), float(leeway_s), clock
        self.require_ticket_binding = require_ticket_binding    # None: local tokens yes, identity provider tokens no
        self.revoked_file = revoked_file
        if revoked_file:
            self._denied()                                     # a list that cannot be read stops the process
        self.oidc = self.local = None
        if oidc:
            unknown = set(oidc) - {"issuer", "audience", "jwks_uri", "roles_claim", "algorithms", "introspection"}
            if unknown or not oidc.get("issuer") or not oidc.get("audience"):
                raise ValueError(f"oidc needs issuer and audience; unknown keys: {sorted(unknown)}")
            algs = tuple(oidc.get("algorithms", ALGORITHMS))
            if not algs or set(algs) - set(ALGORITHMS):
                raise ValueError(f"oidc algorithms must be among {ALGORITHMS}")
            self.oidc = {"roles_claim": "roles", **oidc, "algorithms": list(algs)}
            self.oidc["jwks_uri"] = _secure_url(oidc.get("jwks_uri") or self._discover(oidc["issuer"]))
            self._jwks = jwt.PyJWKClient(self.oidc["jwks_uri"], cache_keys=True, timeout=10)
            if intro := oidc.get("introspection"):
                if set(intro) - {"endpoint", "client_id", "client_secret_env"} or not intro.get("client_id"):
                    raise ValueError('introspection needs {"client_id", "client_secret_env"} and optionally "endpoint"')
                secret = os.environ.get(intro.get("client_secret_env") or "NYAYA_INTROSPECTION_SECRET")
                if not secret:
                    raise ValueError("introspection is configured but its client secret variable is not set")
                endpoint = intro.get("endpoint") or self._discover(oidc["issuer"], "introspection_endpoint")
                self.oidc["introspection"] = (_secure_url(endpoint), intro["client_id"], secret)
        if local:
            unknown = set(local) - {"issuer", "audience", "public_keys"}
            if unknown or not local.get("public_keys"):
                raise ValueError(f"local needs public_keys (PEM files); unknown keys: {sorted(unknown)}")
            # a key is bound to one person and their roles here, by the operator: the token cannot choose them
            keys, holders = [], {}
            for entry in local["public_keys"]:
                if (not isinstance(entry, dict) or set(entry) - {"key", "subject", "roles", "name"}
                        or not entry.get("key") or not entry.get("subject") or not entry.get("roles")):
                    raise ValueError('each local public key needs {"key": "file.pub", "subject": "...", "roles": [..]}')
                with open(entry["key"], encoding="utf-8") as f:
                    pem = f.read()
                if holders.setdefault(_key_bytes(pem), entry["subject"]) != entry["subject"]:
                    raise ValueError("one local key is listed for two people")
                keys.append({"pem": pem, "subject": str(entry["subject"]), "roles": frozenset(entry["roles"]),
                             "name": str(entry.get("name") or entry["subject"])})
            self.local = {"issuer": local.get("issuer", LOCAL_ISSUER), "audience": local.get("audience", self.local_audience),
                          "keys": keys}
            if self.oidc and self.oidc["issuer"] == self.local["issuer"]:
                raise ValueError("the local issuer must differ from the OIDC issuer")

    @staticmethod
    def _discover(issuer: str, field: str = "jwks_uri") -> str:
        url = _secure_url(issuer).rstrip("/") + "/.well-known/openid-configuration"
        with urllib.request.urlopen(url, timeout=10) as r:  # noqa: S310  scheme checked above
            doc = json.load(r)
        if doc.get("issuer") != issuer:
            raise ValueError(f"discovery document is for issuer {doc.get('issuer')!r}, not {issuer!r}")
        if not doc.get(field):
            raise ValueError(f"the identity provider does not publish {field}")
        return doc[field]

    def _denied(self) -> tuple[frozenset, frozenset]:
        """(subjects, token ids) on the deny list, read fresh so that a change applies at once."""
        if not self.revoked_file:
            return frozenset(), frozenset()
        with open(self.revoked_file, encoding="utf-8") as f:
            d = json.load(f)
        if set(d) - {"subjects", "tokens"}:
            raise ValueError("the deny list takes only subjects and tokens")
        return frozenset(d.get("subjects", [])), frozenset(d.get("tokens", []))

    def revoked(self, subject: str, token_id: str = "") -> bool:
        """True if on the deny list, or if the list cannot be read."""
        try:
            subjects, tokens = self._denied()
        except Exception:
            return True
        return subject in subjects or token_id in tokens

    def _introspect(self, token: str) -> None:
        """Ask the identity provider whether the token is still good; no answer means no."""
        endpoint, client, secret = self.oidc["introspection"]
        basic = base64.b64encode(f"{quote(client, safe='')}:{quote(secret, safe='')}".encode()).decode()
        req = urllib.request.Request(endpoint, urlencode({"token": token, "token_type_hint": "access_token"}).encode(),
                                     {"Authorization": f"Basic {basic}"})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:  # noqa: S310  scheme checked at load
                active = json.load(r).get("active")
        except Exception as e:
            raise AuthenticationFailed(f"approver token refused: the identity provider could not confirm it: {e}") from e
        if active is not True:
            raise AuthenticationFailed("approver token refused: the identity provider says it is no longer active")

    @classmethod
    def load(cls, path: str | None = None, **kw) -> "ApproverAuthenticator | None":
        """From a JSON file (`path`, else NYAYA_APPROVERS); None when neither is given. Keys: oidc, local,
        role_map, agents, max_age_s, require_ticket_binding, revoked_file."""
        path = path or os.environ.get("NYAYA_APPROVERS")
        if not path:
            return None
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        unknown = set(d) - {"oidc", "local", "role_map", "agents", "max_age_s", "require_ticket_binding",
                            "revoked_file"}
        if unknown:
            raise ValueError(f"unknown keys in approver config: {sorted(unknown)}")
        return cls(**d, **kw)

    def _verified(self, token: str) -> tuple[dict, dict]:
        """(claims, provider settings) of a token whose signature, issuer, audience and times are good."""
        jwt = _jwt()
        try:
            header = jwt.get_unverified_header(token)
            # the unverified issuer only selects which trusted keys to try; decode() checks it again
            issuer = jwt.decode(token, options={"verify_signature": False}).get("iss")
            claims, cfg = self._decode(token, header, issuer)
        except AuthenticationFailed:
            raise
        except Exception as e:  # any parsing, key or signature error is a refusal
            raise AuthenticationFailed(f"approver token refused: {e}") from e
        try:
            self._check_audience(audiences(claims["aud"]), audiences(cfg["audience"]))
        except AuthenticationFailed:
            raise
        except Exception as e:
            raise AuthenticationFailed(f"approver token refused: its audience could not be checked: {e}") from e
        if any(type(claims[c]) not in (int, float) for c in ("exp", "iat")):
            raise AuthenticationFailed("approver token refused: exp and iat must be numbers")
        now = self._clock()
        if claims["exp"] < now - self.leeway_s:
            raise AuthenticationFailed("approver token refused: expired")
        if claims["iat"] > now + self.leeway_s:
            raise AuthenticationFailed("approver token refused: issued in the future")
        if now - claims["iat"] > self.max_age_s + self.leeway_s:
            raise AuthenticationFailed("approver token refused: too old; sign in again")
        return claims, cfg

    def _check_audience(self, named: frozenset, own: frozenset) -> None:
        if named & _api_audiences():
            raise AuthenticationFailed("approver token refused: it is also meant for the API")

    def _roles(self, claims: dict, cfg: dict) -> list:
        raw = _claim(claims, cfg.get("roles_claim", "roles"))
        if raw is not None and not isinstance(raw, (str, list)):
            raise AuthenticationFailed("approver token refused: the roles claim must be a string or a list")
        return raw.split() if isinstance(raw, str) else list(raw or [])

    def _still_good(self, token: str, claims: dict, cfg: dict, sub: str) -> str:
        """The token's id, after the deny list and (for OIDC, when configured) introspection have not refused it."""
        token_id = str(claims.get("jti") or hashlib.sha256(token.encode()).hexdigest()[:32])
        if self.revoked(sub, token_id):
            raise AuthenticationFailed("approver token refused: revoked (deny list)")
        if "bound" not in cfg and cfg.get("introspection"):
            self._introspect(token)
        return token_id

    def authenticate(self, token: str, ticket_digest: str | None = None) -> Approver:
        """`ticket_digest`: SHA-256 of what is being decided: the ticket, or `decision_digest` where there is none."""
        claims, cfg = self._verified(token)
        sub = str(claims["sub"]).strip()
        # the client is azp (OIDC), client_id (RFC 9068), cid (Okta) or appid (Entra v1)
        clients = {str(claims[c]) for c in ("azp", "client_id", "cid", "appid") if claims.get(c)}
        # an Entra application token has no delegated scope and its subject is the application's own object id
        app_only = bool(clients) and claims.get("oid") == sub and "scp" not in claims
        if (not sub or claims.get("gty") == "client-credentials" or sub in clients or app_only or sub.endswith("@clients")
                or claims.get("idtyp") == "app"
                or str(claims.get("preferred_username", "")).startswith("service-account-")):
            raise AuthenticationFailed("approver token refused: it belongs to a program, not a person")
        if sub in self.agents or clients & self.agents:
            raise AuthenticationFailed("approver token refused: this subject or client is registered as an agent")
        bound = claims.get(TICKET_CLAIM)
        required = ("bound" in cfg) if self.require_ticket_binding is None else self.require_ticket_binding
        if bound is None and required:
            raise AuthenticationFailed("approver token refused: it must be signed for this decision")
        if bound is not None and bound != ticket_digest:
            raise AuthenticationFailed("approver token refused: it was signed for another decision")
        roles = frozenset(self.role_map.get(r, r) for r in self._roles(claims, cfg) if isinstance(r, str))
        name = str(claims.get("name") or claims.get("preferred_username") or claims.get("email") or sub)[:200]
        if "bound" in cfg:                  # local: who and what the key is for comes from the operator's config
            holder = cfg["bound"]
            if sub != holder["subject"]:
                raise AuthenticationFailed("approver token refused: this key belongs to another person")
            roles, name = roles & holder["roles"], holder["name"]
        token_id = self._still_good(token, claims, cfg, sub)
        logins = (sub, name, *(claims.get(c) for c in ("name", "preferred_username", "email", "upn", "unique_name")))
        return Approver(sub, claims["iss"], roles, name, token_id,
                        frozenset(x.strip().casefold() for x in logins if isinstance(x, str) and x.strip()))

    def _decode(self, token: str, header: dict, issuer: str) -> tuple[dict, dict]:
        jwt = _jwt()
        options = {"require": ["exp", "iat", "iss", "sub", "aud"], "verify_exp": False, "verify_iat": False,
                   "verify_nbf": True}            # exp and iat are checked against this object's clock
        if self.local and issuer == self.local["issuer"]:
            if header.get("typ") != self.local_type:
                raise AuthenticationFailed("approver token refused: not a Nyaya approval token")
            error: Exception | None = None
            for key in self.local["keys"]:
                try:
                    claims = jwt.decode(token, key["pem"], algorithms=["EdDSA"], audience=self.local["audience"],
                                        issuer=issuer, options=options, leeway=self.leeway_s)
                    return claims, {**self.local, "bound": key}
                except jwt.InvalidSignatureError as e:
                    error = e
            raise AuthenticationFailed(f"approver token refused: {error}")
        if self.oidc and issuer == self.oidc["issuer"]:
            key = self._jwks.get_signing_key_from_jwt(token).key
            return jwt.decode(token, key, algorithms=self.oidc["algorithms"], audience=self.oidc["audience"],
                              issuer=issuer, options=options, leeway=self.leeway_s), self.oidc
        raise AuthenticationFailed("approver token refused: unknown issuer")


def generate_keypair() -> tuple[bytes, bytes]:
    """(private PEM, public PEM) Ed25519, for the local option."""
    from cryptography.hazmat.primitives import serialization as s
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    k = Ed25519PrivateKey.generate()
    return (k.private_bytes(s.Encoding.PEM, s.PrivateFormat.PKCS8, s.NoEncryption()),
            k.public_key().public_bytes(s.Encoding.PEM, s.PublicFormat.SubjectPublicKeyInfo))


def decision_digest(ref: str) -> str:
    """What a token signs for a decision that releases no action, such as confirming a desk case (no ticket)."""
    return hashlib.sha256(f"nyaya-decision:{ref}".encode()).hexdigest()


def local_token(private_pem: bytes | str, subject: str, roles: list, ttl_s: float = 900.0, name: str | None = None,
                ticket: str | None = None, issuer: str = LOCAL_ISSUER, audience: str = AUDIENCE,
                clock=time.time, ticket_sha256: str | None = None) -> str:
    """A signed approval token. With `ticket` (or its SHA-256), it is good for that one decision only, which is
    what a verifying host asks for by default."""
    now = int(clock())
    claims = {"iss": issuer, "aud": audience, "sub": subject, "roles": list(roles), "iat": now,
              "exp": now + int(ttl_s), "jti": secrets.token_hex(8)}
    if name:
        claims["name"] = name
    if ticket:
        ticket_sha256 = hashlib.sha256(ticket.encode()).hexdigest()
    if ticket_sha256:
        claims[TICKET_CLAIM] = ticket_sha256
    return _jwt().encode(claims, private_pem, algorithm="EdDSA", headers={"typ": LOCAL_TYPE})
