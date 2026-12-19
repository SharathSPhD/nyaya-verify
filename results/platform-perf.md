# Platform performance (2026-12-19)

DGX Spark (aarch64, 20 cores), Python 3.12, single process, 15 pre-built cases across the three
domains, `scripts/bench_platform.py 4000`. Verification is deterministic and model-free.

| path | verifications/s | p50 ms | p99 ms |
|---|---|---|---|
| SDK in-process, no audit | 20,895 | 0.05 | 0.05 |
| SDK + HMAC-signed hash-chained audit log (file append) | 6,847 | 0.15 | 0.16 |
| REST `/v1/verify`, 1 client (new connection per call) | 1,303 | 0.64 | 1.22 |
| REST `/v1/verify`, 8 concurrent clients | 937 | 4.43 | 7.44 |

Reading: the verifier is not the bottleneck; a decision costs about 50 microseconds, the audit write
about 100 microseconds more. The stdlib HTTP server is GIL-bound and does not gain from concurrency
(8 clients are slower than 1). For production throughput run replicas behind a load balancer, one audit
log per replica (a chain is single-writer); at roughly 1,000 decisions/s per replica this is well past
typical AML alert volumes. A faster front end (uvicorn/ASGI) is a possible follow-up, not needed for
correctness. Local Linux x86 container numbers (11.8k SDK, 0.9k REST) agree in shape.
