---
description: Verify a fincrime decision JSON file with the Nyaya verifier
argument-hint: <domain> <case.json> <argument.json>
---
Read the case file and the argument file given in $ARGUMENTS, call the `verify_decision` tool of the
nyaya-verify MCP server, then report the verdict, each finding (class, subtype, member, message) and
the repair feedback. Do not modify either file.
