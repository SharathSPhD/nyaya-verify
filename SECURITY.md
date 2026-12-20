# Security policy

Report vulnerabilities privately through GitHub "Report a vulnerability" (Security tab) on this repository. Do not open a public issue for a vulnerability. Expect an acknowledgement within 7 days.

Scope: the `nyaya_verify` package, the HTTP/MCP server, the audit log, and the fixture generators. The project is pre-1.0; only `main` is supported.

Never commit credentials. CI runs `scripts/governance_check.py` (secret, restricted-data and weights guard) and GitHub secret scanning should be enabled on the repository.
