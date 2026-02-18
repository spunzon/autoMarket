# ADR-001: Use psycopg v3 dialect

**Status:** accepted
**Date:** 2025-01-01

## Context

PostgreSQL connectivity in Python requires a driver. psycopg2 is legacy; psycopg v3 is the modern async-capable driver with better type support.

## Decision

Use `postgresql+psycopg://` as the SQLAlchemy dialect everywhere. The `session.py` module auto-converts `postgresql://` URLs to the correct dialect.

## Consequences

- All code must use psycopg v3 (`psycopg[binary]>=3.2`), never psycopg2
- Alembic's `env.py` also applies the URL conversion
- Docker images need `libpq-dev` for compilation
