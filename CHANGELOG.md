# Changelog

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
