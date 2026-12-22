# Who may call the server, and over what

`nyaya serve` listens on `127.0.0.1` by default. On any other address it starts only with **both** role-based access and a
TLS proxy in front, unless you override that by name.

## Roles

| role | may |
|---|---|
| `read` | read audit records and checkpoints, metrics, domains, schemas, model cards |
| `submit` | send cases to be verified (and the other checking routes) |
| `administer` | activate a rule pack (also still possible with `NYAYA_ADMIN_KEY`) |
| `approve` | **nothing over REST.** There is no approval route: a held action is approved through the action gate with a person's own token ([HUMAN_APPROVAL.md](HUMAN_APPROVAL.md)). The name is reserved. |

Roles are not nested: give a caller each one it needs. A caller sends `Authorization: Bearer <token>`. Tokens are checked
the same way as approval tokens (OIDC provider keys, or a local Ed25519 key that you bind to a subject and roles; expiry,
age, `revoked_file`, and OIDC introspection). An API token is not accepted as an approval, nor the reverse: the API
refuses a token that names any audience besides its own, and the approval side refuses one that also names the API's. Give
the two different audiences in your identity provider. With a `role_map`, provider claims grant only what it maps.

`NYAYA_API_AUTH` names a JSON file:

```json
{"oidc": {"issuer": "https://idp.bank.example/realms/aml", "audience": "nyaya-api", "roles_claim": "realm_access.roles"},
 "role_map": {"aml-auditor": "read", "screening-agent": "submit"},
 "local": {"public_keys": [{"key": "/config/api.key.pub", "subject": "screening-agent", "roles": ["submit"]}]},
 "max_age_s": 3600}
```

Use one or both of `oidc` and `local`. Local tokens:

```bash
nyaya approver keygen api.key                      # writes api.key and api.key.pub
nyaya api-token api.key --subject screening-agent --role submit --ttl 3600
```

One shared `NYAYA_API_KEY` still works on `127.0.0.1` (it may read and submit). It cannot be combined with `NYAYA_API_AUTH`.

## TLS

The server speaks plain HTTP; a reverse proxy terminates TLS. `docker compose up` starts [Caddy](https://caddyserver.com)
in front, and only Caddy publishes a port:

```bash
mkdir -p deploy/config && cp api-auth.json api.key.pub deploy/config/
NYAYA_HOST=nyaya.bank.example docker compose up -d     # a public name gets its certificate automatically
```

For `localhost` or an internal name Caddy signs with its own authority; give clients its root certificate
(`docker compose cp tls:/data/caddy/pki/authorities/local/root.crt .`) or mount your bank's certificate with a `tls`
line in `deploy/Caddyfile`.

`NYAYA_BEHIND_TLS_PROXY=1` (`--behind-tls-proxy`) is your statement that a proxy does this **and that the server's own
port cannot be reached around it**. The server cannot check either.

## Override

`--insecure-public` (`NYAYA_INSECURE_PUBLIC=1`; the older `--insecure-no-auth` does the same) starts without these.

## Not covered

Rate limiting, client certificates (mTLS), and roles for the case desk, the platform service and the MCP server, which
are separate programs.
