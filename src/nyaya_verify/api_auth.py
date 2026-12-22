"""Who is calling the REST API, and with which roles (docs/SERVER_ACCESS.md).

The same token checks as for human approval (:mod:`approvers`: OIDC with the provider's published keys, or a local
Ed25519 token whose key the operator binds to a subject and roles; expiry, age, deny list, introspection), with two
differences: programs may call the API, and an API token is a different kind of token (own audience and type), so
neither kind is accepted where the other is expected. Approving a held action is not an API route: it stays with the
action gate and its own, person-only token.
"""
from __future__ import annotations

import os
import secrets
import time
from dataclasses import dataclass

from .approvers import ApproverAuthenticator, AuthenticationFailed, _jwt, audiences

ROLES = ("read", "submit", "approve", "administer")
AUDIENCE = "nyaya-api"
TOKEN_TYPE = "nyaya-api+jwt"


@dataclass(frozen=True)
class Caller:
    subject: str
    roles: frozenset


class ApiAuthenticator(ApproverAuthenticator):
    local_type = TOKEN_TYPE
    local_audience = AUDIENCE

    @classmethod
    def load(cls, path: str | None = None, **kw) -> "ApiAuthenticator | None":
        """From a JSON file (`path`, else NYAYA_API_AUTH); None when neither is given. Same keys as the approver file,
        without `agents` and `require_ticket_binding`."""
        path = path or os.environ.get("NYAYA_API_AUTH")
        if not path:
            return None
        auth = super().load(path, **kw)
        if auth.agents or auth.require_ticket_binding is not None:
            raise ValueError("agents and require_ticket_binding belong to the approver config, not the API one")
        other = ApproverAuthenticator.load()
        if other and other.oidc and auth.oidc and other.oidc["issuer"] == auth.oidc["issuer"] and (
                audiences(other.oidc["audience"]) & audiences(auth.oidc["audience"])):
            raise ValueError("the API and approvals need different OIDC audiences")
        return auth

    def _check_audience(self, named: frozenset, own: frozenset) -> None:
        if not named <= own:                # one token, one purpose: an API token names the API and nothing else
            raise AuthenticationFailed("token refused: it names an audience besides the API's")

    def caller(self, token: str) -> Caller:
        """The subject and the API roles of a good token; :class:`AuthenticationFailed` otherwise."""
        claims, cfg = self._verified(token)
        sub = str(claims["sub"]).strip()
        raw = [r for r in self._roles(claims, cfg) if isinstance(r, str)]
        if self.role_map and "bound" not in cfg:        # with a map, only what it maps grants anything
            roles = frozenset(self.role_map[r] for r in raw if r in self.role_map)
        else:
            roles = frozenset(self.role_map.get(r, r) for r in raw)
        if "bound" in cfg:                  # local: who the key is for and what it may do come from the operator
            holder = cfg["bound"]
            if sub != holder["subject"]:
                raise AuthenticationFailed("token refused: this key belongs to another caller")
            roles &= holder["roles"]
        self._still_good(token, claims, cfg, sub)
        if not sub:
            raise AuthenticationFailed("token refused: no subject")
        return Caller(sub, roles & frozenset(ROLES))


def api_token(private_pem: bytes | str, subject: str, roles: list, ttl_s: float = 3600.0, clock=time.time) -> str:
    """A signed local API token. It lasts `ttl_s`, and no longer than the server's `max_age_s` (default one hour)."""
    unknown = set(roles) - set(ROLES)
    if unknown or not roles:
        raise ValueError(f"roles must be among {', '.join(ROLES)}")
    now = int(clock())
    claims = {"iss": "nyaya-local", "aud": AUDIENCE, "sub": subject, "roles": list(roles), "iat": now,
              "exp": now + int(ttl_s), "jti": secrets.token_hex(8)}
    return _jwt().encode(claims, private_pem, algorithm="EdDSA", headers={"typ": TOKEN_TYPE})
