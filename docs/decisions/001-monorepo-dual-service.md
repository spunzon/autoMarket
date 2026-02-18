# ADR-001: Monorepo con dual service (Next.js + FastAPI)

**Estado:** aceptada
**Fecha:** 2026-02 (retroactiva)

## Contexto
Necesitamos un frontend para visualización y una API ML para predicción. Podríamos usar un solo servicio o separar.

## Decisión
Monorepo con dos servicios separados:
- `apps/web/` — Next.js (frontend + BFF)
- `apps/ml/` — Python (FastAPI + ML pipeline)

Comunicación via HTTP REST. Ambos comparten PostgreSQL y Redis.

## Consecuencias
- **Pro:** Cada servicio usa el lenguaje óptimo (TS para UI, Python para ML)
- **Pro:** Pueden escalar independientemente
- **Pro:** El ML service puede correr sin frontend
- **Con:** Dos Dockerfiles, dos ecosistemas de dependencias
- **Con:** Necesita coordinación de schemas entre servicios
