# ADR 0001: Flask as the backend framework

- Status: Accepted
- Date: 2026-10-28

## Decision

The backend uses Flask 3 with Flask-Smorest (Blueprints, OpenAPI 3, Swagger UI), Marshmallow for validation and serialisation, Flask-SQLAlchemy and Flask-Migrate on PostgreSQL, and Celery with Redis for background jobs. FastAPI and other ASGI frameworks are out of scope.

## Structure

A modular monolith organised by layer: `models/`, `schemas/`, `services/`, `api/v1/`, `ingestion/`, `tasks/`, with `extensions.py` and `config.py`. Routes stay thin, services hold business logic and own transactions, and there is no separate repository layer (architecture.md §5).

## Consequences

- One synchronous WSGI process model (gunicorn). Slow I/O such as feed fetching and image processing runs in Celery, never in requests.
- The OpenAPI contract is generated from Marshmallow schemas and is the source of frontend and mobile types.
- Changing the framework requires a new ADR that supersedes this one.
