Voy a consultar Context7 para las librerías clave de ambos stacks y actualizar los documentos con versiones compatibles.Now let me check the remaining key libraries quickly:Now let me look up the last two key libraries and then build the version compatibility document:Now let me do one final check to verify the very latest stable versions:Now I have all the data I need. Let me create the version compatibility addendum:Ahora actualizo la guía de prompts para incluir el bloque de versiones:Listo. Ahora tienes **cuatro documentos**:

1. **PLAN_PROYECTO_V1.md** → Specs de features, modelos, métricas
2. **PLAN_PROYECTO_V2.md** → Arquitectura Next.js, Docker, Terraform
3. **GUIA_PROMPTS_POR_SPRINT.md** → Prompts por sprint (actualizada)
4. **VERSIONES_COMPATIBILIDAD.md** → Versiones exactas verificadas con Context7 (nuevo)

Lo que verifiqué con Context7 y web search:

**Next.js 16.1** es la versión estable actual (salió en diciembre 2025). Turbopack ya es el bundler por defecto, `middleware.ts` se renombra a `proxy.ts`, y viene con React 19.2. Es la que debéis usar.

**Recharts**: puse v2.15+ y no v3 porque Recharts v3 está en RC y puede dar problemas con SSR en Next.js 16. Cuando sea estable podéis actualizar.

**NumPy**: limitado a `<2.1` porque PyMC/pytensor puede tener incompatibilidades con NumPy 2.x. Es el punto de fricción más común en el stack de ML.

**PyMC**: la instalación más fiable es via conda-forge, no pip. En el Dockerfile hay que tener esto en cuenta — el documento incluye ambas opciones.

**Python 3.11** y no 3.12 o 3.13, porque es la que tiene mejor compatibilidad probada con todo el stack de ML (PyMC, pytensor, hmmlearn).

La guía de prompts ya incluye un bloque de versiones que debéis copiar al inicio de cada prompt a Claude Code para que no se invente versiones.