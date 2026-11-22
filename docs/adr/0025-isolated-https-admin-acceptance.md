# ADR 0025 — Isolated HTTPS admin acceptance

- Status: Accepted locally
- Related: [Milestone 8a](../../milestone8a_plan.md), [ADR 0018](0018-isolated-ingress-and-live-refresh-proof.md), [ADR 0024](0024-admin-interface-and-browser-authority.md)

## Decision

Run production Next.js and two independent Gunicorn processes behind an isolated
nginx listener bound to one HTTPS loopback port. Match Flask's exact admin Origin
to the listener. Put PostgreSQL, Redis, Flask, Next.js, and Celery on a Docker
internal network. Only nginx joins the edge network.

nginx replaces the admin client-IP header with its socket peer and strips
generic forwarded identity headers. Flask trusts only the nginx address
resolved on the private network. A lab-only selector routes requests to one
of the two Flask processes and is stripped before forwarding. nginx denies
the internal endpoint and ambiguous encodings before application routing.

Every run generates a short-lived TLS certificate, database credentials, cookie
signing material, and an encryption key. The HTTP runner verifies a loopback
leaf against the disposable CA. Chromium receives a browser-process-scoped exception for
that leaf's SPKI only. TLS material and login proofs travel through owned
temporary files and private subprocess I/O. Retain sanitized observations and
failure names. Keep page captures, cookie values, and provider payloads out of
the evidence stream.

An optional Linux client shares nginx's lab network namespace. It verifies the
same loopback origin and serves as a fallback for host TLS transport failures.
Its browser fixture hands two named deadline requests to the host through
private subprocess pipes. The runner handles Docker and the SQL/Redis controls.

Verify the Compose targets, the empty database/cache, and the actual SQL
connection identity before migrating. Provision a distinct runtime login with
the repository's audit grants. Use the full migrations and audited owner
bootstrap. Exercise recovery and concurrent writes over real HTTP, keeping
the two independent Flask processes on the shared backing stores.

Use persisted fixture deadlines to exercise browser step-up and idle expiry
under normal application limits. Inject the Redis failure by pausing the owned
container and the database failure by suspending the owned runtime login.
Exercise normal Celery recovery after an injected lost enqueue and provider
error. The mail stub records delivery IDs by set membership, and Postgres
provides the durable intent and attempt counts.

## Verification boundary

The result covers the lab's loopback profile, trusted ingress, browser cookies,
and the tested backend failures. Hosted infrastructure, public DNS/TLS, SSM,
IAM, SES, and formal Phase 8a acceptance remain deployment and review work.
