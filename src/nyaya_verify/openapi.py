"""OpenAPI 3.1 description of the REST /v1 API, generated from the same models that validate requests."""
from __future__ import annotations

from .schema import schemas

API_VERSION = "1.0.0"
_ERR = {"description": "Error", "content": {"application/json": {"schema": {
    "type": "object", "properties": {"error": {"type": "string"}, "request_id": {"type": "string"}}}}}}


def _ref(n: str) -> dict:
    return {"$ref": f"#/components/schemas/{n}"}


def _hoist(schema: dict, comps: dict) -> dict:
    """Move pydantic $defs into components and rewrite refs."""
    schema = dict(schema)
    for k, v in schema.pop("$defs", {}).items():
        comps[k] = _hoist(v, comps)
    return _rewrite(schema)


def _rewrite(o):
    if isinstance(o, dict):
        return {k: (v.replace("#/$defs/", "#/components/schemas/") if k == "$ref" else _rewrite(v))
                for k, v in o.items()}
    if isinstance(o, list):
        return [_rewrite(x) for x in o]
    return o


def openapi_spec(nyaya) -> dict:
    comps: dict = {}
    sc = schemas()
    for name, key in (("Case", "case"), ("Argument", "argument"), ("Trace", "trace")):
        comps[name] = _hoist(sc[key], comps)
    comps["AgentOutput"] = {"type": "object", "required": ["kind", "payload"], "properties": {
        "kind": {"type": "string"}, "payload": {}, "meta": {"type": "object"}}}
    comps["VerifyRequest"] = {"type": "object", "required": ["case", "output"], "properties": {
        "case": _ref("Case"), "output": {"description": "AgentOutput or the raw agent output",
                                         "oneOf": [_ref("AgentOutput"), {}]},
        "adapter": {"type": "string", "description": "json, openai-tools, anthropic-tools, "
                    "langgraph, narrative, or a plugin adapter name"}}}
    comps["VerifyResponse"] = {"allOf": [_ref("Trace"), {"type": "object", "properties": {
        "feedback": {"type": "string", "description": "typed repair message when verdict=repair"},
        "request_id": {"type": "string"}, "audit": {"type": "object"}}}]}
    dom = {"name": "domain", "in": "path", "required": True,
           "schema": {"type": "string", "enum": nyaya.domains()}}
    ok = lambda s: {"200": {"description": "OK", "content": {"application/json": {"schema": s}}}}
    sec = [{"ApiKey": []}, {"Bearer": []}]
    paths = {
        "/healthz": {"get": {"summary": "Liveness", "security": [], "responses": ok({"type": "object"})}},
        "/readyz": {"get": {"summary": "Readiness", "security": [], "responses": ok({"type": "object"})}},
        "/v1/openapi.json": {"get": {"summary": "This document", "security": [],
                                     "responses": ok({"type": "object"})}},
        "/v1/domains": {"get": {"summary": "Registered domains", "responses": ok({"type": "object"})}},
        "/v1/shadow/observe": {"post": {
            "summary": "Shadow pilot feed (only with serve --shadow): a case and what was proposed; answers 202, no verdict",
            "requestBody": {"required": True, "content": {"application/json": {"schema": {
                "type": "object", "required": ["case"],
                "properties": {"case": {"type": "object"}, "output": {}, "adapter": {"type": "string"},
                               "decision": {"type": "string"}, "score": {"type": "number"}}}}}},
            "responses": {"202": {"description": "Taken"}, "400": _ERR, "401": _ERR, "413": _ERR}}},
        "/v1/shadow/decided": {"post": {
            "summary": "Shadow pilot feed: the decision your institution made on a case; answers 202",
            "requestBody": {"required": True, "content": {"application/json": {"schema": {
                "type": "object", "required": ["id", "decision"],
                "properties": {"id": {"type": "string"}, "decision": {"type": "string"}, "domain": {"type": "string"}}}}}},
            "responses": {"202": {"description": "Taken"}, "400": _ERR, "401": _ERR, "413": _ERR}}},
        "/v1/plugins": {"get": {"summary": "Loaded plugins and plugin API version",
                                "responses": ok({"type": "object"})}},
        "/v1/schema/{name}": {"get": {"summary": "JSON Schema for case|argument|pack|trace|claims",
                                      "parameters": [{"name": "name", "in": "path", "required": True,
                                                      "schema": {"type": "string"}}],
                                      "responses": ok({"type": "object"})}},
        "/v1/verify/{domain}": {"post": {
            "summary": "Verify one agent decision", "parameters": [dom],
            "description": "Changed for existing callers: a case that lacks a fact a rule needs (a condition of a model "
                           "release rule, or of a rule that stands against a release, allow, clear or close) is not "
                           "accepted. The verdict is escalate and the finding required_fact_missing names the facts.",
            "requestBody": {"required": True, "content": {"application/json": {
                "schema": _ref("VerifyRequest")}}},
            "responses": {**ok(_ref("VerifyResponse")), "400": _ERR, "401": _ERR, "413": _ERR}}},
        "/v1/verify/{domain}/batch": {"post": {
            "summary": "Verify many decisions; per-item errors are isolated", "parameters": [dom],
            "requestBody": {"required": True, "content": {"application/json": {"schema": {
                "type": "object", "required": ["items"],
                "properties": {"items": {"type": "array", "items": _ref("VerifyRequest")}}}}}},
            "responses": ok({"type": "object"})}},
        "/v1/audit/verify": {"get": {"summary": "Hash-chain integrity of the audit log",
                                     "responses": ok({"type": "object"})}},
        "/v1/audit/checkpoint": {"get": {
            "summary": "Signed checkpoint of the audit log (signed note), to keep outside this host",
            "responses": {"200": {"description": "OK", "content": {"text/plain": {"schema": {"type": "string"}}}},
                          "404": _ERR}}},
        "/v1/audit/{case_id}": {"get": {"summary": "Decision record for a case",
                                        "parameters": [{"name": "case_id", "in": "path", "required": True,
                                                        "schema": {"type": "string"}},
                                                       {"name": "format", "in": "query",
                                                        "schema": {"enum": ["json", "md"]}}],
                                        "responses": {**ok({"type": "array"}), "404": _ERR}}},
        "/metrics": {"get": {"summary": "Prometheus metrics", "responses": {"200": {
            "description": "OK", "content": {"text/plain": {"schema": {"type": "string"}}}}}}},
    }
    for ops in paths.values():
        for op in ops.values():
            op.setdefault("security", sec)
    return {"openapi": "3.1.0",
            "info": {"title": "Nyaya Verify API", "version": API_VERSION,
                     "description": "Deterministic verification layer for agentic fincrime decisions. "
                                    "Stable under /v1; additive changes only within a major version."},
            "paths": paths,
            "components": {"schemas": comps, "securitySchemes": {
                "ApiKey": {"type": "apiKey", "in": "header", "name": "X-API-Key"},
                "Bearer": {"type": "http", "scheme": "bearer"}}}}
