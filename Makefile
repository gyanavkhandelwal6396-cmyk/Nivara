.PHONY: help install install-dev test lint format security-scan run-api run-dashboard \
       docker-up docker-down prod-up prod-down logs secrets rotate-jwt rotate-admin check-env verify clean

# ── Help ──────────────────────────────────────────────────
help:
	@echo ""
	@echo "  Nivara -- Autonomous Corporate Financial Controller"
	@echo "  ─────────────────────────────────────────────────────"
	@echo ""
	@echo "  Development:"
	@echo "    make install          Install production dependencies"
	@echo "    make install-dev      Install all dependencies (prod + dev/test)"
	@echo "    make test             Run full pytest suite"
	@echo "    make lint             Run ruff linter + mypy type checks"
	@echo "    make format           Auto-format code with ruff"
	@echo "    make security-scan    Run bandit security analysis"
	@echo "    make run-api          Start FastAPI dev server (hot-reload)"
	@echo "    make run-dashboard    Start Streamlit dashboard"
	@echo ""
	@echo "  Docker:"
	@echo "    make docker-up        Start dev container stack"
	@echo "    make docker-down      Stop dev container stack"
	@echo "    make prod-up          Start production container stack"
	@echo "    make prod-down        Stop production container stack"
	@echo "    make logs             Tail all container logs"
	@echo ""
	@echo "  Configuration & Secrets:"
	@echo "    make check-env        Run pre-flight environment audit"
	@echo "    make secrets          Generate full production secrets in .env"
	@echo "    make rotate-jwt       Rotate only JWT secret in active .env"
	@echo "    make rotate-admin     Rotate only admin password in active .env"
	@echo "    make verify           Run live deployment verification checks"
	@echo "    make clean            Remove caches and temp artifacts"
	@echo ""

# ── Development ──────────────────────────────────────────
install:
	pip install -r requirements.txt

install-dev:
	pip install -r requirements-dev.txt

test:
	python -m pytest -v --tb=short

lint:
	ruff check src/ api/ dashboard/ tests/
	mypy src/ api/ --ignore-missing-imports

format:
	ruff format src/ api/ dashboard/ tests/
	ruff check --fix src/ api/ dashboard/ tests/

security-scan:
	bandit -r src/ api/ -q

run-api:
	uvicorn api.app:app --host 0.0.0.0 --port 8000 --reload

run-dashboard:
	streamlit run dashboard/app.py --server.port 8501

# ── Docker (Development) ─────────────────────────────────
docker-up:
	docker compose up -d --build

docker-down:
	docker compose down

# ── Docker (Production) ──────────────────────────────────
prod-up:
	docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build

prod-down:
	docker compose -f docker-compose.yml -f docker-compose.prod.yml down

logs:
	docker compose logs -f --tail=100

# ── Configuration & Secrets ──────────────────────────────
check-env:
	python scripts/check_env.py

secrets:
	python scripts/generate_secrets.py --env production --force

rotate-jwt:
	python scripts/generate_secrets.py --rotate-jwt

rotate-admin:
	python scripts/generate_secrets.py --rotate-admin

verify:
	python scripts/verify_deployment.py

clean:
	rm -rf .pytest_cache .mypy_cache .ruff_cache htmlcov .coverage
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name '*.pyc' -delete 2>/dev/null || true
