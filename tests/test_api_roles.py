"""Role tokens on the REST API, and the refusal to serve the network without them and TLS."""
import json
import threading
import urllib.error
import urllib.request

import pytest

pytest.importorskip("jwt")

from nyaya_verify.api_auth import ApiAuthenticator, api_token  # noqa: E402
from nyaya_verify.approvers import ApproverAuthenticator, AuthenticationFailed, generate_keypair, local_token  # noqa: E402
from nyaya_verify.sdk import Nyaya  # noqa: E402
from nyaya_verify.server import InsecureBind, check_public, make_app  # noqa: E402


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for k in ("NYAYA_API_KEY", "NYAYA_API_AUTH", "NYAYA_APPROVERS", "NYAYA_ADMIN_KEY", "NYAYA_ADMIN_KEYS",
              "NYAYA_BEHIND_TLS_PROXY", "NYAYA_INSECURE_PUBLIC", "NYAYA_INSECURE_NO_AUTH"):
        monkeypatch.delenv(k, raising=False)


@pytest.fixture
def keys(tmp_path):
    private, public = generate_keypair()
    (tmp_path / "k.pub").write_bytes(public)
    return private, str(tmp_path / "k.pub")


@pytest.fixture
def auth(keys):
    return ApiAuthenticator(local={"public_keys": [{"key": keys[1], "subject": "svc", "roles": ["read", "submit"]}]})


def serve(auth, **kw):
    srv = make_app(Nyaya(), port=0, api_auth=auth, **kw)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def call(url, token=None, body=None):
    req = urllib.request.Request(url, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Authorization": f"Bearer {token}"} if token else {})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


def test_each_route_needs_its_role(keys, auth):
    srv, url = serve(auth)
    read, submit = api_token(keys[0], "svc", ["read"]), api_token(keys[0], "svc", ["submit"])
    try:
        assert call(url + "/healthz") == 200
        assert call(url + "/v1/domains") == 401
        assert call(url + "/v1/domains", read) == 200
        assert call(url + "/v1/domains", submit) == 403
        assert call(url + "/v1/verify/aml", body={}) == 401
        assert call(url + "/v1/verify/aml", read, {}) == 403
        assert call(url + "/v1/verify/aml", submit, {}) == 400            # let in, then the empty case is refused
        assert call(url + "/v1/packs/aml", submit, {"pack": "x"}) in (403, 404)     # 404 where the tree has no pack route
    finally:
        srv.shutdown()
        srv.server_close()


def test_a_token_cannot_give_itself_a_role_its_key_does_not_have(keys, auth):
    assert auth.caller(api_token(keys[0], "svc", ["read", "administer"])).roles == {"read"}
    with pytest.raises(AuthenticationFailed):
        auth.caller(api_token(keys[0], "someone-else", ["read"]))


def test_api_and_approval_tokens_are_not_interchangeable(keys, auth):
    approver = ApproverAuthenticator(local={"public_keys": [{"key": keys[1], "subject": "svc", "roles": ["approver"]}]},
                                     require_ticket_binding=False)
    with pytest.raises(AuthenticationFailed):
        auth.caller(local_token(keys[0], "svc", ["read"]))
    with pytest.raises(AuthenticationFailed):
        approver.authenticate(api_token(keys[0], "svc", ["read"]))


def test_expired_and_revoked_tokens_are_refused(keys, tmp_path):
    deny = tmp_path / "deny.json"
    deny.write_text('{"subjects": [], "tokens": []}')
    auth = ApiAuthenticator(local={"public_keys": [{"key": keys[1], "subject": "svc", "roles": ["read"]}]},
                            revoked_file=str(deny))
    with pytest.raises(AuthenticationFailed, match="expired"):
        auth.caller(api_token(keys[0], "svc", ["read"], clock=lambda: 1_000_000))
    token = api_token(keys[0], "svc", ["read"])
    assert auth.caller(token).subject == "svc"
    deny.write_text('{"subjects": ["svc"]}')
    with pytest.raises(AuthenticationFailed, match="revoked"):
        auth.caller(token)


@pytest.mark.parametrize("roles, tls, ok", [(True, True, True), (True, False, False), (False, True, False),
                                            (False, False, False)])
def test_network_address_needs_roles_and_tls(roles, tls, ok):
    check_public("127.0.0.1", roles, tls)
    check_public("0.0.0.0", roles, tls, insecure=True)
    if ok:
        check_public("0.0.0.0", roles, tls)
    else:
        with pytest.raises(InsecureBind):
            check_public("0.0.0.0", roles, tls)


def test_a_shared_key_cannot_be_combined_with_roles(auth):
    with pytest.raises(ValueError, match="not both"):
        make_app(Nyaya(), port=0, api_auth=auth, api_key="k")


def signed(private, typ, **claims):
    import time

    import jwt
    now = int(time.time())
    base = {"iss": "nyaya-local", "sub": "kim", "roles": ["submit", "mlro"], "iat": now, "exp": now + 300}
    return jwt.encode({**base, **claims}, private, algorithm="EdDSA", headers={"typ": typ})


@pytest.mark.parametrize("aud", [["nyaya-api", "nyaya-approval"], ["nyaya-approval", "nyaya-api"]])
def test_a_token_for_both_audiences_is_neither(tmp_path, aud):
    private, public = generate_keypair()
    (tmp_path / "k.pub").write_bytes(public)
    local = {"public_keys": [{"key": str(tmp_path / "k.pub"), "subject": "kim", "roles": ["submit", "mlro"]}]}
    with pytest.raises(AuthenticationFailed, match="audience"):
        ApiAuthenticator(local=local).caller(signed(private, "nyaya-api+jwt", aud=aud))
    with pytest.raises(AuthenticationFailed, match="meant for the API"):
        ApproverAuthenticator(local=local, require_ticket_binding=False).authenticate(
            signed(private, "nyaya-approval+jwt", aud=aud))


@pytest.mark.parametrize("bad", [{"roles": 5}, {"iat": "1"}, {"exp": "9999999999"}, {"iat": True}])
def test_claims_of_the_wrong_type_are_a_refusal(tmp_path, bad):
    private, public = generate_keypair()
    (tmp_path / "k.pub").write_bytes(public)
    local = {"public_keys": [{"key": str(tmp_path / "k.pub"), "subject": "kim", "roles": ["submit"]}]}
    auth = ApiAuthenticator(local=local)
    with pytest.raises(AuthenticationFailed):
        auth.caller(signed(private, "nyaya-api+jwt", aud="nyaya-api", **bad))
    server, url = serve(auth)
    try:
        assert call(url + "/v1/domains", signed(private, "nyaya-api+jwt", aud="nyaya-api", **bad)) == 401
    finally:
        server.shutdown()


@pytest.mark.parametrize("theirs, ours", [("nyaya", ["nyaya"]), (["a", "nyaya"], "nyaya")])
def test_overlapping_oidc_audiences_are_refused_at_start(tmp_path, monkeypatch, theirs, ours):
    for name, aud in (("approvers", theirs), ("api", ours)):
        (tmp_path / name).write_text(json.dumps({"oidc": {"issuer": "https://idp.example", "audience": aud,
                                                          "jwks_uri": "https://idp.example/keys"}}))
    monkeypatch.setenv("NYAYA_APPROVERS", str(tmp_path / "approvers"))
    with pytest.raises(ValueError, match="different OIDC audiences"):
        ApiAuthenticator.load(str(tmp_path / "api"))


def test_with_a_role_map_a_provider_claim_grants_only_what_is_mapped(monkeypatch):
    auth = ApiAuthenticator(oidc={"issuer": "https://idp.example", "audience": "nyaya-api",
                                  "jwks_uri": "https://idp.example/keys"}, role_map={"aml-auditor": "read"})
    claims = {"sub": "kim", "roles": ["administer", "aml-auditor"]}
    monkeypatch.setattr(auth, "_verified", lambda t: (claims, auth.oidc))
    assert auth.caller("t").roles == {"read"}
