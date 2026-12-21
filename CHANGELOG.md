# Changelog

## 0.4.0 (2026-12-22)

**Rules changed, so some verdicts change.**

- Fraud pack: new rule `FRD-BURST` (six or more transactions on the account within an hour).
- Screening pack: new rule `SCR-NAME-DOB-EXACT` (partial name similarity with an exact date of birth).
- Both new rules were set on synthetic data only and are not validated. The screening rule can turn a clear into
  block-and-report, and its measured gain is circular: the generator gives true matches the same date of birth.
- Claim checks understand two more scopes, `per_hop` and `further`, for amounts along a chain of transfers.

Server and audit log:

- The audit log is safe for concurrent requests, syncs each record to disk by default, and sets a half-written last line
  aside instead of failing on it.
- The server limits requests in flight, cuts off slow request bodies, and no longer echoes submitted field values in validation errors (errors can still name the
  `case_id` and adapter).

Documentation: a new [limitations](docs/LIMITATIONS.md) page and a quickstart that runs from a clean clone.

## 0.3.1 (2026-12-22)

**Security fix. Please upgrade.**

In 0.3.0, a caller of the REST server or the MCP server could make it import an arbitrary Python module and call an
attribute of it, through the `adapter` field of a verification request. Requests from callers may now only name a
registered adapter. Third-party adapters given as `package.module:Class` still work when set from your own Python code
or configuration.

All earlier commits of this repository contain the problem. No package or container image of this project was published
by the maintainers.

**Behaviour change.** The server now refuses to listen on a non-loopback address unless `NYAYA_API_KEY` is set. This
includes the bundled Dockerfile, which in 0.3.0 listened on all interfaces without requiring a key: `docker run` without
`NYAYA_API_KEY` now exits. If something else protects the port, `--insecure-no-auth` (or `NYAYA_INSECURE_NO_AUTH=1`)
overrides.

Also fixed: a negative `Content-Length` got past the request size limit, and a refused request (401, 404, 413) left its
body on the connection.

If you run `nyaya serve`, `nyaya mcp` or a container built from 0.3.0, upgrade and set `NYAYA_API_KEY`.
