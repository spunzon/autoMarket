# ADR-003: APScheduler over Celery

**Status:** accepted
**Date:** 2025-01-01

## Context

Background task scheduling is needed for periodic data collection (every 5 minutes). Celery is the typical Python choice but requires a separate broker and worker process.

## Decision

Use APScheduler 3.x for background scheduling, running in-process with the FastAPI application.

## Consequences

- Simpler deployment: no separate worker/broker containers
- Lower resource footprint for a single-worker use case
- Limited to single-process scheduling (no distributed task queue)
- If we need distributed workers later, we'd migrate to Celery or similar
