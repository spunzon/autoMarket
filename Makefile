.PHONY: up down lint lint-fix typecheck format test test-ml test-web structural-tests validate

# --- Docker ---
up:
	docker compose up -d

down:
	docker compose down

build:
	DOCKER_BUILDKIT=0 docker compose build

logs:
	docker compose logs -f --tail 50

# --- Python (ml-api) ---
lint-py:
	docker compose exec ml-api ruff check src/ tests/ scripts/

lint-py-fix:
	docker compose exec ml-api ruff check --fix src/ tests/ scripts/

format-py:
	docker compose exec ml-api ruff format src/ tests/ scripts/

format-py-check:
	docker compose exec ml-api ruff format --check src/ tests/ scripts/

typecheck-py:
	docker compose exec ml-api mypy src/ --ignore-missing-imports

test-ml:
	docker compose exec ml-api python -m pytest tests/ -v

structural-tests:
	docker compose exec ml-api python -m pytest tests/architecture/ -v

# --- Web ---
lint-web:
	docker compose exec web npm run lint

lint-web-fix:
	docker compose exec web npm run lint:fix

format-web:
	docker compose exec web npx prettier --write "src/**/*.{ts,tsx,css}"

format-web-check:
	docker compose exec web npx prettier --check "src/**/*.{ts,tsx,css}"

typecheck-web:
	docker compose exec web npx tsc --noEmit

test-web:
	docker compose exec web npx vitest run

# --- Combined ---
lint: lint-py format-py-check lint-web format-web-check

lint-fix: lint-py-fix format-py lint-web-fix format-web

typecheck: typecheck-py typecheck-web

format: format-py format-web

test: test-ml test-web

# --- The ONE command ---
validate: lint typecheck test structural-tests
	@echo "✅ All validations passed"
