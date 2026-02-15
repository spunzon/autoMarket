# Cómo funciona el desarrollo en este repo

## La idea central

Antes, cada cambio en el repo seguía este flujo:

```
Humano piensa qué hacer → Humano escribe prompt → Agente ejecuta → Humano valida → Repetir
```

El humano estaba en el loop en cada paso. Si el agente no entendía algo, había que explicárselo. Si rompía algo, había que detectarlo manualmente. Si se desviaba de la arquitectura, no había nada que lo frenara.

Ahora el flujo es:

```
Humano escribe plan → Agente lo encuentra solo → Agente ejecuta → Máquina valida → Agente abre PR → Humano revisa resultado
```

La diferencia clave: **el humano pasó de operador a arquitecto.** Ya no guía cada paso — define el destino y las reglas, y el agente navega solo dentro de esas reglas.

---

## Las tres capas del sistema

El sistema se sostiene sobre tres capas que trabajan juntas:

### 1. Documentación como sistema de registro

El agente no tiene memoria entre sesiones. Cada vez que arranca una conversación nueva, empieza de cero. La documentación es su memoria.

```
.claude/CLAUDE.md          ← Punto de entrada (74 líneas, tabla de contenidos)
  │
  ├── docs/ARCHITECTURE.md       ← Mapa del dominio, capas, reglas de dependencia
  ├── docs/conventions.md        ← Estilo de código, versiones, principios dorados
  ├── docs/quality.md            ← Scorecard de calidad actual
  │
  ├── docs/domains/              ← Specs por dominio
  │   ├── data-pipeline.md           ← Collectors, DB, schemas, workers
  │   ├── dashboard.md               ← Next.js, componentes, hooks, API routes
  │   ├── ml-features.md             ← 30+ features con fórmulas exactas
  │   └── decision-layer.md          ← Kelly criterion, ejecución (placeholder)
  │
  ├── docs/decisions/            ← ADRs (Architecture Decision Records)
  │   ├── 001-psycopg3-dialect.md    ← Por qué psycopg v3 y no v2
  │   ├── 002-dual-orm-ownership.md  ← Por qué Prisma + SQLAlchemy
  │   └── 003-apscheduler-over-celery.md
  │
  └── docs/plans/
      ├── active/                ← Planes listos para ejecutar
      │   ├── TEMPLATE.md
      │   └── sprint-2-features-edge-analysis.md
      └── completed/            ← Planes ya ejecutados
          └── sprint-0-1.md
```

**¿Por qué `CLAUDE.md` es tan corto (74 líneas)?** Porque es lo primero que lee el agente en cada sesión. Si fuera largo, consumiría contexto innecesario. En cambio, le da solo lo esencial y punteros a dónde buscar más. El agente sigue los punteros solo cuando los necesita.

**¿Por qué ADRs?** Porque las decisiones arquitectónicas son las más peligrosas de revertir. Si un agente no sabe *por qué* usamos psycopg v3, podría intentar cambiarlo a psycopg2 "porque es más común". El ADR documenta el razonamiento para que no se pierda.

### 2. Guardrails mecánicos

Las reglas escritas en documentación son sugerencias. Las reglas enforced por código son ley.

El repo tiene **7 golden principles** que se verifican automáticamente:

| Regla | Por qué existe | Cómo se enforce |
|-------|---------------|-----------------|
| Ningún archivo Python >300 líneas | Archivos grandes son señal de responsabilidades mezcladas | Test estructural parsea todos los `.py` y cuenta líneas |
| No `from x import *` | Oculta de dónde vienen los nombres, complica debugging | Test estructural usa `ast` para detectar wildcard imports |
| Dependencias solo fluyen hacia abajo: data→features→models→decision→api | Previene acoplamiento circular que hace el código imposible de testear | Test estructural parsea imports de cada capa y verifica dirección |
| Collectors retornan modelos Pydantic | Valida datos en la frontera, antes de que entren al sistema | Test verifica que cada collector importa desde `schemas.py` |
| No `SessionLocal()` directo en routes | Las routes deben usar dependency injection para ser testeables | Test busca `SessionLocal()` en archivos de `api/routes/` |
| `tsc --noEmit` pasa | TypeScript detecta errores de tipos antes de runtime | CI + Makefile |
| ruff + prettier pasan | Formato consistente = diffs legibles = PRs revisables | CI + pre-commit hooks |

**Lo importante:** estos tests no solo fallan — **explican cómo arreglar el problema.** Cada test tiene un docstring que funciona como mensaje de remediación. Cuando el agente corre `make validate` y un test falla, pytest imprime el docstring, y el agente lee las instrucciones de cómo arreglarlo.

Ejemplo: si un agente crea un archivo de 350 líneas, el test falla con:

```
FAILED test_golden_principles.py::TestFileSize::test_no_file_exceeds_max_lines
  No Python file should exceed 300 lines.
  Large files are hard to review and a sign that responsibilities should
  be split. If you hit this limit, extract a helper module.
  Files exceeding 300 lines:
  features/price_features.py: 350 lines
```

El agente lee eso, entiende que tiene que partir el archivo, y lo hace.

### 3. Planes de ejecución

Los planes son el contrato entre el humano (que decide qué hacer) y el agente (que lo ejecuta).

Un plan tiene esta estructura:

```markdown
# Plan: Sprint 2 — Feature Engineering

Status: approved          ← El agente solo ejecuta planes "approved"
Sprint: 2

## Goal                   ← 1-2 frases: qué es éxito
Build the complete feature engineering pipeline...

## Approach               ← Pasos numerados con rutas de archivo
1. Price Features (src/features/price_features.py)
   - Returns: log returns at 1h, 4h, 12h, 24h, 7d
   - Volatility: rolling std over 1h, 4h, 24h windows
   ...
2. Volume Features (src/features/volume_features.py)
   ...

## Validation Criteria    ← Checkboxes que definen "terminado"
- [ ] make validate passes
- [ ] All feature functions have unit tests
- [ ] No data leakage (verified by test)
- [ ] Feature computation < 30s for 90 days

## Escalation Items       ← Cosas que el agente NO debe decidir solo
- [ ] RobustScaler or StandardScaler?
- [ ] Include Polymarket price as feature?

## Progress Log           ← El agente registra avance aquí
| Date | Agent | Update |
```

**¿Qué hace especial a este formato?**

- **Approach con rutas de archivo:** El agente sabe exactamente dónde escribir cada cosa. No tiene que adivinar.
- **Validation Criteria con checkboxes:** El agente puede verificar mecánicamente si terminó. No es subjetivo.
- **Escalation Items:** Esto es crucial. Define la frontera entre "el agente decide" y "el humano decide". El agente puede decidir cómo implementar una función. No puede decidir qué scaler usar si eso afecta la accuracy del modelo.

---

## El flujo completo, paso a paso

### Paso 1: El agente arranca y se orienta

Cuando abres una nueva sesión de Claude Code en este repo, el agente lee `CLAUDE.md` automáticamente (está en `.claude/`, que es el directorio de configuración de Claude Code).

Lo primero que ve es:

```
## Agent Workflow
1. Read this file
2. Check docs/plans/active/ for current plan
3. Read relevant docs/domains/ for context
4. Execute plan steps
5. Run `make validate`
6. Open PR
7. If escalation needed → create GitHub Issue
```

Entonces va a `docs/plans/active/` y ve qué planes hay listos.

### Paso 2: El agente lee el plan y el contexto

Digamos que encuentra `sprint-2-features-edge-analysis.md` con status `approved`. Lee el plan completo: goal, approach, validation criteria.

Para el Step 1 (Price Features), el plan dice que cree `src/features/price_features.py` con returns logarítmicos, volatilidad, etc. Pero necesita más contexto sobre las fórmulas exactas, así que sigue el puntero a `docs/domains/ml-features.md` donde está la spec completa con tablas de features, fórmulas, y notas de implementación.

También lee `docs/ARCHITECTURE.md` para entender las reglas de dependencia: `features/` solo puede importar de `data/`. Si necesita un modelo Pydantic, lo importa de `src/data/schemas.py`.

### Paso 3: El agente ejecuta

Escribe código, crea archivos, crea tests. A medida que avanza, anota en el Progress Log del plan:

```
| 2026-02-15 | claude | Step 1 complete: price_features.py + 12 tests |
| 2026-02-15 | claude | Step 2 complete: volume_features.py + 8 tests |
```

### Paso 4: El agente valida

Cuando termina (o periódicamente durante la ejecución), corre:

```bash
make validate
```

Esto ejecuta en secuencia:

```
make lint           → ruff check + ruff format --check + ESLint + prettier --check
make typecheck      → mypy + tsc --noEmit
make test           → pytest + vitest
make structural-tests → tests/architecture/ (golden principles + dependency direction)
```

Si algo falla, el agente lee el error y lo arregla. Por ejemplo:

- Si ruff reporta un import sin usar → lo elimina
- Si mypy reporta un tipo incorrecto → lo corrige
- Si el test de dependencias dice que `features/` importó de `models/` → mueve la lógica
- Si un archivo tiene >300 líneas → lo parte en dos

### Paso 5: El agente abre PR

Cuando `make validate` pasa limpio, el agente:

1. Crea una branch (`feature/sprint-2-price-features`)
2. Commitea los cambios
3. Abre un PR usando el template de `.github/pull_request_template.md`

El PR trigger GitHub Actions CI, que corre los mismos 6 jobs en paralelo:

```
lint-python         → ruff check + format check
typecheck-python    → mypy
lint-web            → prettier + tsc
test-python         → pytest (con postgres + redis reales)
test-web            → vitest
structural-tests    → tests/architecture/
```

Si CI pasa, el PR está listo para review humano.

### Paso 6: El humano revisa

El humano ya no necesita verificar estilo, tipos, imports, o estructura — la máquina ya lo hizo. El humano revisa:

- ¿La lógica del feature engineering es correcta?
- ¿Las fórmulas de los features son las que esperaba?
- ¿La cobertura de tests es suficiente?
- ¿Hay edge cases no considerados?

### Paso 7: Escalación (cuando es necesario)

Si durante la ejecución el agente encuentra un Escalation Item del plan (ej: "¿RobustScaler o StandardScaler?"), se detiene y crea un GitHub Issue:

```
Title: Decision needed: Scaler for feature normalization

Options:
1. RobustScaler — resistant to outliers (recommended for financial data)
2. StandardScaler — faster, simpler, assumes normal distribution

Tradeoffs:
- BTC price data has frequent outliers (flash crashes, pumps)
- RobustScaler uses median/IQR instead of mean/std
- StandardScaler is 2x faster but sensitive to outliers

Recommendation: RobustScaler
```

El humano responde en el issue, y el agente puede continuar en la siguiente sesión.

---

## Los pre-commit hooks

Hay una capa adicional de protección que actúa **antes** de que el código llegue a git.

Cuando alguien (humano o agente) hace `git commit`, los pre-commit hooks se ejecutan automáticamente:

```yaml
# .pre-commit-config.yaml
- trailing-whitespace        # Elimina espacios al final de líneas
- end-of-file-fixer          # Asegura newline al final de archivos
- check-yaml                 # Valida sintaxis YAML
- check-added-large-files    # Bloquea archivos >500KB
- ruff (check + format)      # Lint + format Python
- prettier                   # Format TypeScript/CSS
```

Si ruff o prettier encuentran un problema, el commit se bloquea y los hooks intentan arreglarlo automáticamente. El agente solo tiene que re-stage y commitear de nuevo.

---

## El quality report semanal

Cada lunes a las 6am UTC, un GitHub Action corre `scripts/quality_check.py` que genera un reporte de salud del repo:

- **Archivos oversized:** ¿Algún `.py` excede 300 líneas?
- **TODOs/FIXMEs:** Inventario de deuda técnica pendiente
- **Docs freshness:** ¿Hay documentos sin actualizar hace >90 días?
- **Architecture consistency:** ¿`ARCHITECTURE.md` coincide con los directorios reales?

El reporte se publica como un GitHub Issue con labels `quality` y `automated`. Esto sirve para dos cosas:

1. **Para humanos:** Dashboard semanal de salud del proyecto
2. **Para agentes:** Un agente futuro podría tomar estos issues como tareas de mantenimiento

---

## Cómo crear un nuevo plan

Cuando quieres que un agente ejecute algo nuevo:

1. **Copia el template:**
   ```
   cp docs/plans/active/TEMPLATE.md docs/plans/active/mi-nuevo-plan.md
   ```

2. **Llena las secciones:**
   - **Goal:** Qué es éxito en 1-2 frases
   - **Approach:** Pasos numerados con rutas de archivo exactas
   - **Validation Criteria:** Checkboxes verificables mecánicamente
   - **Escalation Items:** Decisiones que requieren humano

3. **Cambia status a `approved`**

4. **Abre una sesión de Claude Code.** El agente encontrará el plan y lo ejecutará.

### Tips para buenos planes

- **Sé específico con las rutas de archivo.** "Crear price features" es vago. "Crear `src/features/price_features.py` con funciones `compute_returns()`, `compute_volatility()`" es ejecutable.
- **Los Validation Criteria deben ser mecánicos.** "`make validate` pasa" es mecánico. "El código es limpio" es subjetivo.
- **No pongas más de 6-8 pasos.** Si el plan es más grande, partilo en planes separados.
- **Los Escalation Items son para decisiones de diseño, no para bugs.** Si un test falla, el agente puede arreglarlo. Si hay que decidir entre dos arquitecturas, eso es escalación.

---

## Cómo agregar una nueva golden principle

Si quieres que el repo enforcea una nueva regla:

1. **Escribe un test en `apps/ml/tests/architecture/`.** El test parsea código fuente (usando `ast` o string matching) y falla si encuentra violaciones.

2. **El docstring del test es el mensaje de remediación.** Escríbelo para que un agente entienda qué está mal y cómo arreglarlo.

3. **Documéntalo en `docs/conventions.md`** en la tabla de Golden Principles.

4. **`make validate` lo recoge automáticamente** porque corre `pytest tests/architecture/`.

Ejemplo: si quieres prohibir `print()` en código de producción:

```python
class TestNoPrintStatements:
    """Production code must use structlog, not print().

    print() output is unstructured and gets lost in container logs.
    Fix: replace print(...) with logger.info(...) using structlog.
    """

    def test_no_print_in_src(self):
        violations = []
        for p in _python_files(SRC_ROOT):
            tree = ast.parse(p.read_text(), filename=str(p))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    if isinstance(node.func, ast.Name) and node.func.id == "print":
                        violations.append(f"{p.relative_to(SRC_ROOT)}:{node.lineno}")
        assert not violations, "print() in production code:\n" + "\n".join(violations)
```

---

## Diagrama de todo el sistema

```
                    ┌─────────────────────────────┐
                    │         HUMANO               │
                    │  Escribe plan + Revisa PR    │
                    └──────┬──────────────▲────────┘
                           │              │
                    escribe plan    revisa PR
                           │              │
                    ┌──────▼──────────────┴────────┐
                    │        AGENTE (Claude Code)   │
                    │                               │
                    │  1. Lee CLAUDE.md             │
                    │  2. Encuentra plan en         │
                    │     docs/plans/active/        │
                    │  3. Lee specs en docs/domains/│
                    │  4. Escribe código            │
                    │  5. Corre make validate ──────┼──┐
                    │  6. Abre PR                   │  │
                    │  7. Escala si es necesario     │  │
                    └───────────────────────────────┘  │
                                                       │
                    ┌──────────────────────────────────┘
                    │
                    ▼
          ┌─────────────────────────────────────────┐
          │            make validate                 │
          │                                         │
          │  ┌─────────┐  ┌──────────┐  ┌────────┐ │
          │  │  LINT    │  │TYPECHECK │  │  TEST  │ │
          │  │ ruff     │  │ mypy     │  │ pytest │ │
          │  │ prettier │  │ tsc      │  │ vitest │ │
          │  └─────────┘  └──────────┘  └────────┘ │
          │                                         │
          │  ┌───────────────────────────────────┐  │
          │  │      STRUCTURAL TESTS             │  │
          │  │  - File size < 300 lines          │  │
          │  │  - No wildcard imports            │  │
          │  │  - Dependency direction           │  │
          │  │  - Pydantic at boundaries         │  │
          │  │  - DI in routes                   │  │
          │  └───────────────────────────────────┘  │
          └─────────────────────────────────────────┘
                    │
                    │ Si pasa
                    ▼
          ┌─────────────────────────────────────────┐
          │           GITHUB ACTIONS CI              │
          │  6 jobs paralelos (mismas validaciones)  │
          └─────────────────────────────────────────┘
                    │
                    │ Si pasa
                    ▼
          ┌─────────────────────────────────────────┐
          │           PR LISTO PARA REVIEW           │
          └─────────────────────────────────────────┘
```

---

## Resumen en una frase

**El humano decide el qué y el por qué; el agente decide el cómo; la máquina verifica que no se rompió nada.**
