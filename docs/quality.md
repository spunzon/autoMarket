# Estado de calidad

Última actualización: 2026-02-18

| Dominio | Tests | Types | Lint | Docs | Deuda | Nota |
|---------|-------|-------|------|------|-------|------|
| Data Collection | 🟢 53 tests | 🟢 Pydantic | 🔴 Sin ruff | 🟢 | baja | Sólido |
| Feature Engineering | 🔴 Vacío | — | — | 🟡 En plan | alta | Sprint 2 |
| ML Models | 🔴 Vacío | — | — | 🟡 En plan | alta | Sprint 3 |
| Evaluation | 🔴 Vacío | — | — | 🟡 En plan | alta | Sprint 3 |
| Decision | 🔴 Vacío | — | — | 🟡 En plan | alta | Sprint 4 |
| Dashboard | 🔴 Sin tests | 🟢 TS | 🟢 ESLint | 🟢 | media | Sin tests |
| Infra/CI | 🔴 Sin CI | — | — | 🟡 | alta | Sin GitHub Actions |

## Deuda técnica conocida

- [ ] **ALTA** — Sin CI/CD (GitHub Actions)
- [ ] **ALTA** — Sin tests TypeScript
- [ ] **ALTA** — Sin linter Python (ruff)
- [ ] **MEDIA** — Prisma migration no aplicada
- [ ] **MEDIA** — Alembic migration no generada
- [ ] **BAJA** — CLAUDE_CONVERSATION.md commiteado (debería estar en .gitignore)
- [ ] **BAJA** — Sin comando `validate` unificado

## Golden principles

1. Todo dato externo se valida con Pydantic/Zod en la frontera
2. No hay `any` en TypeScript de producción
3. No hay `print()` en Python — usar `structlog`
4. Todo archivo < 300 líneas
5. Tests para toda lógica de negocio (collectors, features, models, decision)
6. Docker Compose es el entorno canónico — nada se ejecuta fuera
