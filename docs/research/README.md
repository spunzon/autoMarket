# Research System

Sistema de registro de investigación para autoMarket. Todo experimento, feature y hipótesis se documenta aquí.

## Estructura

| Archivo | Propósito |
|---------|-----------|
| `log.md` | Diario de experimentos (EXP-NNN) — setup, resultados, conclusiones |
| `features.md` | Catálogo de features probadas — veredicto y notas |
| `hypotheses.md` | Ideas pendientes/probadas (H-NNN) — priorizadas |

## Reglas

1. **Todo experimento tiene ID** (`EXP-NNN`) y se vincula a una hipótesis (`H-NNN`)
2. **Nunca se borra un resultado negativo** — saber qué no funciona es tan valioso como saber qué sí
3. **Antes de implementar algo nuevo**, revisar si ya se probó en `log.md` y `features.md`
4. **Feature nueva → registrar en `features.md`** con veredicto `🧪 En prueba`
5. **Hipótesis nueva → añadir a `hypotheses.md`** antes de codificar
