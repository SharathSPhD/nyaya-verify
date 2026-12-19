---
name: verify-fincrime-decision
description: Use before acting on any screening, AML/SAR or fraud decision, or when asked to check or audit an agent's compliance reasoning. Calls the Nyaya verifier MCP tool and acts only on accept.
---

# Verify a fincrime decision before acting

1. Build the **argument** for your decision as JSON (see `get_schema name=argument`): the thesis
   (`pratijna`), the reasons (`hetu`) each citing evidence ids from the case, the policy rules relied on
   (`udaharana`: rule id and version from `list_rules`), rebuttals of opposing rules, and absence claims
   (what you searched for and did not find).
2. Call `verify_decision` with `domain` (`screening` | `aml` | `fraud`), the `case` and your `argument`.
3. Act on the verdict:
   - `accept`: proceed; mention the verdict in your summary.
   - `repair`: read `feedback`, fix exactly the cited faults, call `verify_decision` again (at most 2 repairs).
   - `escalate` or `reject`: do not act. Hand the case to a human reviewer with the findings.
4. Never edit the case evidence to make a check pass. Never claim a verdict you did not receive.
5. For an audit trail request, call `audit_record` with the case id.
