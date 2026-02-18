# Convenciones de código

## Principios fundamentales

1. **Parse, don't validate**: Pydantic en las fronteras (API inputs, datos externos). Zod para validación en web. Nunca confiar en shapes implícitas.
2. **Colocación**: Tests junto a su código cuando sea posible. Types junto a su dominio.
3. **Explícito > implícito**: Imports explícitos, configuración explícita, errores explícitos.

## Python (apps/ml/)

### Naming
- Archivos: `snake_case.py`
- Clases: `PascalCase`
- Funciones/variables: `snake_case`
- Constantes: `UPPER_SNAKE_CASE`

### Estructura
- Máximo ~300 líneas por archivo
- Pydantic models para toda validación de datos
- SQLAlchemy para modelos de DB, NO raw SQL excepto en queries.py
- Async donde haya I/O (httpx, DB queries)
- `structlog` para logging, NO `print()`

### Manejo de errores
- `tenacity` para retries en llamadas externas
- Exceptions tipadas, no `except Exception` genérico
- Logging estructurado en cada error

### Tests
- `pytest` + `pytest-asyncio`
- Fixtures para mocks de APIs externas
- Cada collector y query tiene su test file

## TypeScript (apps/web/)

### Naming
- Archivos de componentes: `PascalCase.tsx`
- Archivos de utilidades/hooks: `kebab-case.ts`
- Componentes: `PascalCase`
- Funciones/variables: `camelCase`
- Types/interfaces: `PascalCase`

### Estructura
- Máximo ~300 líneas por archivo
- Server components por defecto, `"use client"` solo cuando necesario
- SWR para data fetching, NO fetch directo en componentes
- Zod para validación de API responses

### Manejo de errores
- Error boundaries para componentes
- Try/catch en API routes con respuesta JSON estructurada
- Nunca `any` — usar `unknown` y validar

## Ambos

### Commits
- Formato: `[sprint N] Descripción concisa del cambio`
- Un commit por cambio lógico, no commits gigantes

### Docker
- Todo se ejecuta dentro de Docker Compose
- No instalar dependencias fuera de los contenedores
- Los tests se ejecutan dentro de los contenedores
