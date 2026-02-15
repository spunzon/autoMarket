# Agent-First Repository Guide

> Guía para adaptar cualquier repositorio a principios agent-first.
> Entrégala a un agente de código junto con acceso al repo. El agente debe ejecutar cada fase en orden, creando PRs incrementales.

---

## Fase 0: Auditoría inicial

Antes de cambiar nada, analiza el repo y genera un informe:

```markdown
# Informe de auditoría — [nombre del repo]

## Stack
- Lenguaje(s):
- Framework(s):
- Build tool:
- Test runner:
- Linter/formatter:
- CI/CD:

## Estructura actual
- Directorios principales y su propósito
- Patrón arquitectónico actual (si existe)
- Dominios de negocio identificados

## Estado de documentación
- [ ] README útil
- [ ] Instrucciones de build/run/test
- [ ] Documentación de arquitectura
- [ ] ADRs o decisiones documentadas
- [ ] Documentación de API

## Estado de calidad
- [ ] Tests existentes (cobertura estimada: ___%)
- [ ] Linter configurado
- [ ] Formatter configurado
- [ ] CI configurado
- [ ] Type checking (si aplica)

## Deuda técnica visible
- Listar patrones inconsistentes, código muerto, TODOs, hacks evidentes

## Comandos críticos
- Build: `___`
- Test: `___`
- Lint: `___`
- Dev server: `___`
```

**Entregable:** `docs/audit.md` con el informe completo.

---

## Fase 1: Agent Entry Point — El mapa

Crear un archivo de contexto para el agente en la raíz del repo. Máximo 100 líneas. Es una tabla de contenidos, NO una enciclopedia.

### Qué archivo crear

Depende del sistema de agente que uses. Crea **el que corresponda** (o varios si usas más de uno):

| Sistema | Archivo | Notas |
|---------|---------|-------|
| OpenAI Codex | `AGENTS.md` | Estándar de Codex |
| Claude Code (Anthropic) | `CLAUDE.md` | Estándar de Claude Code |
| Cursor | `.cursor/rules/*.mdc` | Un archivo por regla/contexto |
| Windsurf | `.windsurfrules` | Archivo único |
| Aider | `.aider.conf.yml` + `CONVENTIONS.md` | Config + convenciones |
| GitHub Copilot | `.github/copilot-instructions.md` | Instrucciones para Copilot |
| Genérico | `AGENTS.md` | Fallback universal |

Si tu equipo usa múltiples agentes, crea un `AGENTS.md` canónico y haz que los archivos específicos de cada sistema lo referencien o incluyan su contenido adaptado.

### Plantilla

```markdown
# [AGENTS.md / CLAUDE.md / etc.]

## Qué es este proyecto
[1-2 frases describiendo el propósito del proyecto]

## Comandos esenciales
- Build: `[comando]`
- Test: `[comando]`
- Lint: `[comando]`
- Type check: `[comando]`
- Dev server: `[comando]`
- Un solo test: `[comando + patrón]`

## Estructura del proyecto
[Descripción breve de los directorios principales — máximo 10 líneas]
Ver `docs/ARCHITECTURE.md` para el mapa completo.

## Convenciones de código
- [3-5 reglas críticas, no más]
- Para convenciones detalladas: `docs/conventions.md`

## Flujo de trabajo
- Branch principal: `[main/develop/etc]`
- PRs: [requisitos mínimos — tests pasan, lint limpio, etc.]
- Commits: [formato si existe — conventional commits, etc.]

## Documentación
- Arquitectura: `docs/ARCHITECTURE.md`
- Decisiones: `docs/decisions/`
- Planes activos: `docs/plans/`
- Estado de calidad: `docs/quality.md`
```

### Reglas para el agent entry point
- Si algo necesita más de 2 líneas de explicación, va en `docs/` y aquí pones un puntero.
- Revisarlo cada vez que cambien comandos, estructura o convenciones críticas.
- No incluir tutoriales, explicaciones largas ni historiales.
- Si el sistema soporta archivos modulares (Cursor `.mdc`), dividir por dominio en vez de un monolito.

**Entregable:** Archivo(s) de contexto del agente en raíz, adaptado al sistema que uses.

---

## Fase 2: Documentación estructurada en `docs/`

Crear la siguiente estructura:

```
docs/
├── ARCHITECTURE.md      # Mapa de dominios, capas y dependencias
├── conventions.md       # Convenciones de código y estilo
├── quality.md           # Estado de calidad por dominio/capa
├── decisions/           # Architecture Decision Records
│   └── 000-template.md
└── plans/               # Planes de ejecución
    ├── active/
    └── completed/
```

### ARCHITECTURE.md

```markdown
# Arquitectura

## Visión general
[Diagrama o descripción de alto nivel del sistema]

## Dominios de negocio
| Dominio | Directorio | Descripción |
|---------|-----------|-------------|
| [nombre] | `src/[path]` | [qué hace] |

## Capas (por dominio)
Cada dominio sigue esta estructura de capas. Las dependencias solo fluyen hacia adelante:

Types → Config → Repository → Service → UI

- **Types**: Tipos, interfaces, schemas de validación
- **Config**: Constantes, configuración del dominio
- **Repository**: Acceso a datos (DB, APIs externas)
- **Service**: Lógica de negocio
- **UI**: Componentes, páginas, presentación

## Cross-cutting concerns
Elementos transversales (auth, logging, telemetry, feature flags) entran por una interfaz explícita (providers/middleware), no por importación directa.

## Dependencias externas clave
| Paquete | Propósito | Notas |
|---------|----------|-------|
| [nombre] | [para qué] | [versión pinneada, caveats, etc.] |
```

Adapta las capas al stack real del proyecto. Lo importante es que existan y que las dependencias tengan dirección.

### conventions.md

```markdown
# Convenciones de código

## Principios fundamentales
1. **Parse, don't validate**: Validar datos en las fronteras del sistema (API inputs, respuestas externas). Usar schemas tipados (Zod, io-ts, Pydantic, etc.) — nunca confiar en shapes implícitas.
2. **Colocation**: Mantener relacionados juntos (test junto a código, types junto a dominio).
3. **Explícito > implícito**: Preferir imports explícitos, configuración explícita, errores explícitos.

## Naming
- Archivos: `kebab-case`
- Componentes/clases: `PascalCase`
- Funciones/variables: `camelCase`
- Constantes: `UPPER_SNAKE_CASE`
- [Adaptar al lenguaje del proyecto]

## Estructura de archivos
- Máximo ~300 líneas por archivo. Si crece más, dividir.
- Un export principal por archivo cuando sea posible.
- Index files solo para re-exports públicos del módulo, no para lógica.

## Manejo de errores
- [Estrategia del proyecto: exceptions, Result types, error boundaries, etc.]

## Logging
- Structured logging (JSON) en producción.
- Incluir siempre: timestamp, level, message, context relevante.
- No loggear datos sensibles (tokens, passwords, PII).

## Tests
- Nombrar tests describiendo el comportamiento, no la implementación.
- Patrón: Arrange → Act → Assert.
- Cada test debe poder correr aislado.
- Mocks: solo en fronteras (APIs externas, DB). No mockear lógica interna.
```

### decisions/000-template.md

```markdown
# ADR-[número]: [Título]

**Estado:** [propuesta | aceptada | rechazada | deprecada]
**Fecha:** YYYY-MM-DD

## Contexto
[Qué problema necesitamos resolver]

## Decisión
[Qué decidimos hacer]

## Consecuencias
[Qué implica esta decisión — pros, contras, tradeoffs]
```

### quality.md

```markdown
# Estado de calidad

Última actualización: YYYY-MM-DD

| Dominio | Tests | Types | Lint | Docs | Deuda | Nota |
|---------|-------|-------|------|------|-------|------|
| [dominio] | 🟢/🟡/🔴 | 🟢/🟡/🔴 | 🟢/🟡/🔴 | 🟢/🟡/🔴 | baja/media/alta | [comentario] |

## Deuda técnica conocida
- [ ] [Descripción del issue — prioridad alta/media/baja]

## Golden principles (invariantes de calidad)
1. [Regla mecánica verificable — ej: "No hay `any` en código de producción"]
2. [Regla mecánica verificable — ej: "Todo endpoint tiene schema de validación"]
3. [Regla mecánica verificable — ej: "No hay imports circulares"]
```

**Entregable:** Directorio `docs/` completo con contenido adaptado al repo real.

---

## Fase 3: Enforcement mecánico

La documentación sin enforcement se pudre. Cada regla que importe debe ser verificable automáticamente.

### 3.1 Linting y formateo

Si no existe, configurar:
- Linter del lenguaje (ESLint, Ruff, golangci-lint, etc.)
- Formatter (Prettier, Black, gofmt, etc.)
- Reglas custom para las convenciones críticas

**Clave para agentes:** Los mensajes de error de lint deben incluir cómo arreglarlo.

```javascript
// Ejemplo ESLint rule con mensaje de remediación
"no-restricted-imports": ["error", {
  patterns: [{
    group: ["../../../*"],
    message: "Import demasiado profundo. Usa alias de path (@/dominio/modulo) o revisa docs/ARCHITECTURE.md para la estructura de capas."
  }]
}]
```

### 3.2 Tests estructurales

Crear tests que verifiquen la arquitectura, no solo la lógica:

```
tests/
└── architecture/
    ├── dependency-direction.test.ts  # Las capas solo importan hacia adelante
    ├── file-size.test.ts             # Ningún archivo excede 300 líneas
    ├── naming.test.ts                # Convenciones de naming se respetan
    └── boundary-validation.test.ts   # Inputs de API tienen schema
```

Ejemplo conceptual (adaptar al lenguaje):

```typescript
// dependency-direction.test.ts
// Verificar que archivos en /service/ no importan de /ui/
// Verificar que archivos en /types/ no importan de /service/
// etc.
```

### 3.3 CI pipeline

El CI debe validar, como mínimo:
1. `lint` — pasa
2. `typecheck` — pasa (si aplica)
3. `test` — pasa
4. `build` — pasa

Cada paso debe fallar con mensajes claros y accionables.

**Entregable:** Configuración de lint actualizada, tests estructurales, CI validando todo.

---

## Fase 4: Scripts de desarrollo local

El agente necesita poder ejecutar el proyecto localmente para validar cambios.

### Scripts recomendados

```json
// package.json (ejemplo Node.js — adaptar al stack)
{
  "scripts": {
    "dev": "...",
    "build": "...",
    "test": "...",
    "test:watch": "...",
    "lint": "...",
    "lint:fix": "...",
    "typecheck": "...",
    "validate": "npm run typecheck && npm run lint && npm run test",
    "quality-check": "node scripts/quality-check.js"
  }
}
```

### Script de validación completa

Crear un script `validate` o `check` que ejecute todo lo necesario para confirmar que el código está listo para merge. El agente debe poder correr UN comando para saber si su trabajo está bien.

**Entregable:** Scripts documentados en AGENTS.md, comando de validación único.

---

## Fase 5: Garbage collection — Limpieza continua

### Golden Principles

Definir en `docs/quality.md` una lista de invariantes mecánicas. Ejemplos:

- No hay `console.log` en código de producción (usar logger estructurado)
- No hay `any` en TypeScript (o equivalente en el lenguaje)
- Todo archivo < 300 líneas
- No hay imports circulares
- Todo endpoint público tiene tests
- No hay TODOs sin issue asociado
- No hay dependencias sin usar

### Checklist de limpieza periódica

Instrucciones para que el agente ejecute periódicamente:

```markdown
## Tarea de limpieza

1. Ejecuta `validate` — arregla cualquier fallo
2. Busca archivos > 300 líneas — propón splits
3. Busca código duplicado (>20 líneas repetidas) — extrae a utilidad compartida
4. Busca TODOs/FIXMEs sin issue — créalos o resuélvelos
5. Revisa `docs/quality.md` — actualiza estados
6. Verifica que `docs/ARCHITECTURE.md` refleja la estructura real
7. Abre PR con los cambios de limpieza
```

**Entregable:** Golden principles definidos, checklist de limpieza documentado.

---

## Fase 6: Flujo de trabajo del agente

### Para cada tarea

```
1. Leer AGENTS.md
2. Leer docs/ relevante (ARCHITECTURE.md, ADRs, plans)
3. Entender el contexto del cambio
4. Implementar en la capa correcta
5. Escribir/actualizar tests
6. Ejecutar `validate` (lint + typecheck + test)
7. Verificar que no viola invariantes arquitectónicas
8. Si el cambio afecta arquitectura → actualizar docs/ARCHITECTURE.md
9. Si se toma una decisión relevante → crear ADR en docs/decisions/
10. Abrir PR con descripción clara del qué y el por qué
```

### Para PRs

```markdown
## PR Template

### Qué cambia
[Descripción concisa]

### Por qué
[Contexto / issue que resuelve]

### Cómo verificar
- [ ] Tests nuevos pasan
- [ ] `validate` pasa
- [ ] No hay regresiones en funcionalidad existente

### Docs actualizados
- [ ] ARCHITECTURE.md (si cambió estructura)
- [ ] ADR creado (si se tomó decisión arquitectónica)
- [ ] quality.md (si cambió estado de calidad)
```

---

## Resumen de entregables por fase

| Fase | Archivos | Objetivo |
|------|----------|----------|
| 0 | `docs/audit.md` | Entender el estado actual |
| 1 | `AGENTS.md` | Punto de entrada para el agente |
| 2 | `docs/*` | Base de conocimiento versionada |
| 3 | Lints, tests estructurales, CI | Enforcement mecánico |
| 4 | Scripts de validación | El agente puede verificar su trabajo |
| 5 | Golden principles, checklist | Limpieza continua |
| 6 | Flujo documentado | Proceso repetible |

## Principios clave a recordar

1. **El repo es el sistema de verdad.** Lo que no está en el repo no existe para el agente.
2. **Mapa, no manual.** AGENTS.md breve, con punteros a docs profundos.
3. **Enforcea fronteras, permite libertad local.** Arquitectura rígida, implementación flexible.
4. **Parse at the boundary.** Validar datos en los bordes, nunca confiar en shapes implícitas.
5. **Si algo falla, el entorno está incompleto.** La pregunta es "¿qué le falta?" no "¿cómo se lo explico mejor?"
6. **Tecnología aburrida > tecnología brillante.** Estable, documentada, predecible.
7. **Correcciones baratas > perfección bloqueante.** PRs pequeños, merge rápido, fix-up si hace falta.
8. **Deuda técnica = interés compuesto.** Pagar continuamente en cuotas pequeñas.
