# ADR 0008: Public rate enforcement and CORS

Date: 2026-11-12. Status: Implemented locally in Stage 4.9.
Implements the policy already approved in [ADR 0004 §7](0004-public-read-consistency.md).

## Enforcement

All article, category, tag, publisher, story, and update paths share one Redis
fixed-window quota of **120 requests per minute per socket IP**, starting at the
first request. This includes malformed arguments, routing/method errors within
those namespaces, GET, HEAD, response-cache hits, and conditional requests that
would return 304. Path, query, endpoint, method, and app/worker do not create extra
budgets. OPTIONS, liveness/readiness, OpenAPI, and Swagger UI are exempt.
Future admin traffic does not use this public quota.

`config.py` owns the security settings. The quota has no environment/dashboard
override. Tests can explicitly enable enforcement and lower the quota; normal
unit/API fixtures disable enforcement to remain network-free. Non-testing apps
cannot disable it. No ProxyFix is installed: X-Forwarded-For, Forwarded, and
X-Real-IP do not determine identity. IPv6 is normalized, including IPv4-mapped
addresses. Missing peer information shares an `unknown` bucket instead of
bypassing enforcement. A future trusted nginx hop still needs restricted backend
access, overwritten forwarding headers, and an explicit deployment decision.

The single `extensions.limiter` facade initializes an app-owned Flask-Limiter
backend. Flask-Limiter keeps mutable storage/configuration on its instance, so
reusing one backend across factory apps would let later initialization replace
earlier state. Backends share Redis counters, while their clients and policy
remain app-owned. Each backend borrows its app's existing bounded Redis pool;
the Redis holder retains the pool's retirement lifecycle. Counters use the
`LIMITS:LIMITER/public:rate_limits:v1/` namespace and expire after one minute.
Application code performs no limiter keyspace scans or resets.

Enforcement runs before argument parsing and business services. A breach raises
the application `RateLimited` error. A fixed unmatched-route identifier prevents
Flask-Limiter's built-in static exemption from trusting a caller's path suffix;
namespace matching also includes decoded newlines in invalid paths. The existing
central handler returns 429
`application/problem+json`, `code=rate_limited`, and positive numeric Retry-After
to the end of the fixed window. Limits storage exceptions are wrapped and mapped
to 503 `service_unavailable`, Retry-After 5. Errors are no-store and retain request
IDs/CORS. No errors are swallowed and no per-worker memory fallback is enabled.
Only rejected requests query window statistics; automatic limiter response headers
are disabled so an outage cannot cause a second Redis error during error rendering.
Response-cache outages retain their separate fallback semantics from ADR 0007.

## Public CORS

An anchored allowlist matcher includes the six news namespaces and the two
existing health paths. Admin, unknown API namespaces, docs, and non-API paths
receive no public CORS headers, including error/preflight responses. Origins
are escaped, case-sensitive exact matches; wildcard patterns, credentials, paths,
queries, and fragments are rejected at startup. An absent Origin gets no CORS
headers. Credentials remain disabled.

Only GET/HEAD/OPTIONS receive public CORS. Flask-CORS's methods setting governs
preflight only, so a final response hook also removes CORS headers from actual
unsupported methods. Error interception is disabled in Flask-CORS so central
error rendering and the normal response hooks apply consistently. Public headers
expose ETag, Retry-After, X-Request-ID, Age, Date, Cache-Control, and Expires.
If-None-Match remains allowed in preflight. Origin variation and bodyless 304s
retain the Stage 4.8 behavior.

## Dependencies and compatibility

Flask-Limiter **4.1.1** implements the architecture's selected extension; limits
**5.8.0** supplies Redis-backed atomic fixed windows and typed storage exceptions.
Both support the existing Flask/Python/redis stack. Newly resolved ordered-set
4.1.0, deprecated 3.0.1, and wrapt 2.5.2 are pinned alongside them in both runtime
manifests, following the current requirements workflow (no uv.lock exists).
See the [official limiter API](https://flask-limiter.readthedocs.io/en/stable/api.html)
and [limits Redis API](https://limits.readthedocs.io/en/stable/api.html#limits.storage.RedisStorage).
Rebuild the backend dev image after installing these dependencies.

No migration or new environment variable is added. Existing c430001 remains
required. Public contracts add 429 and document Retry-After on news 503 responses;
health contracts remain unchanged. Performance evidence and hosted phase
acceptance remain Stages 4.10–4.11. See [verification](../phase-4-stage-4.9.md).
