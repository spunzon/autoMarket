# ADR-002: Dual ORM ownership

**Status:** accepted
**Date:** 2025-01-01

## Context

The monorepo has two services (Next.js + Python) that both need database access. Using a single ORM would create cross-language coupling.

## Decision

- **Prisma** (web): Owns `Bet`, `DailyMetric`, `UserSettings`, `SystemAlert`
- **SQLAlchemy** (ml-api): Owns `raw_klines`, `raw_funding`, `raw_polymarket`, `features`, `predictions`, `model_registry`

Both connect to the same PostgreSQL database. Table sets are disjoint.

## Consequences

- No migration conflicts — each ORM manages its own tables
- Schema changes require awareness of which ORM owns the table
- Cross-service data access is via HTTP API, not direct DB queries
