# Quality Scorecard

## Current State

| Metric | Value | Target |
|--------|-------|--------|
| Python lint (ruff) | Clean | Clean |
| Python types (mypy) | Clean | Clean |
| Web types (tsc) | Clean | Clean |
| Web format (prettier) | Clean | Clean |
| Python tests | 48 passing | All pass |
| Web tests | 1 passing | All pass |
| Structural tests | 6 passing | All pass |
| Max file lines | <300 | <300 |
| Wildcard imports | 0 | 0 |
| CI pipeline | Configured | All green |

## Validation Command

```bash
make validate
```

Runs: lint → typecheck → test → structural-tests

## Quality Tools

| Tool | Scope | Config |
|------|-------|--------|
| ruff | Python lint + format | `apps/ml/pyproject.toml` |
| mypy | Python types | `apps/ml/pyproject.toml` |
| ESLint | Web lint | `apps/web/eslint.config.mjs` |
| Prettier | Web format | `apps/web/.prettierrc` |
| Vitest | Web tests | `apps/web/vitest.config.ts` |
| pytest | Python tests | `apps/ml/pyproject.toml` |
| pre-commit | Git hooks | `.pre-commit-config.yaml` |
| GitHub Actions | CI | `.github/workflows/ci.yml` |
