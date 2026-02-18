.PHONY: up down lint lint-fix typecheck format test test-ml test-web structural-tests validate \
       logs logs-ml logs-web logs-db logs-redis smoke status

# --- Docker ---
up:
	docker compose up -d

down:
	docker compose down

build:
	DOCKER_BUILDKIT=0 docker compose build

logs:
	docker compose logs -f --tail 50

logs-ml:
	docker compose logs -f --tail 50 ml-api

logs-web:
	docker compose logs -f --tail 50 web

logs-db:
	docker compose logs -f --tail 50 db

logs-redis:
	docker compose logs -f --tail 50 redis

# --- Agent feedback loop ---
status:
	@docker compose ps
	@echo ""
	@echo "--- Health ---"
	@curl -sf http://localhost:8000/api/v1/health | python3 -m json.tool 2>/dev/null || echo "ml-api: UNREACHABLE"
	@curl -sf http://localhost:3000/api/health | python3 -m json.tool 2>/dev/null || echo "web: UNREACHABLE"

smoke:
	@echo "Checking ml-api..."
	@curl -sf http://localhost:8000/api/v1/health > /dev/null && echo "  ml-api: OK" || echo "  ml-api: FAIL"
	@echo "Checking web..."
	@curl -sf http://localhost:3000/api/health > /dev/null && echo "  web: OK" || echo "  web: FAIL"
	@echo "Checking db..."
	@docker compose exec -T db pg_isready -U user -d predictor > /dev/null 2>&1 && echo "  db: OK" || echo "  db: FAIL"
	@echo "Checking redis..."
	@docker compose exec -T redis redis-cli ping > /dev/null 2>&1 && echo "  redis: OK" || echo "  redis: FAIL"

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
