# Nivara — Autonomous Corporate Financial Controller

> **Production-grade SaaS platform for autonomous Indian corporate month-end financial close** with 16-state machine orchestration, cryptographic audit verification, and deterministic accounting engine.

[![CI/CD](https://github.com/<your-org>/nivara/actions/workflows/ci.yml/badge.svg)](https://github.com/<your-org>/nivara/actions/workflows/ci.yml)

---

## Architecture

```
┌──────────────┐      ┌──────────────────────┐      ┌──────────────────┐
│  Nginx Proxy │─────▶│  FastAPI REST API     │      │  Streamlit       │
│  (TLS/LB)    │      │  (Gunicorn+Uvicorn)  │      │  Dashboard       │
│  :80/:443    │      │  :8000               │      │  :8501           │
└──────────────┘      └──────────┬───────────┘      └────────┬─────────┘
                                 │                           │
                      ┌──────────▼───────────────────────────▼─────────┐
                      │  Nivara Core Engine (src/)                     │
                      │  • 16-State Financial Close Machine            │
                      │  • Deterministic Classification Engine         │
                      │  • Cryptographic Audit Chain                   │
                      │  • Bayesian Learning & PID Controller          │
                      │  • Indian GAAP / Ind AS Compliance             │
                      └────────────────────────────────────────────────┘
```

## Quick Start (Local Development)

```bash
# 1. Clone and install
git clone <repo-url> && cd nivara
pip install -r requirements-dev.txt

# 2. Set up environment
cp .env.example .env
# Edit .env with your local settings

# 3. Run API (hot-reload)
make run-api

# 4. Run Dashboard (separate terminal)
make run-dashboard

# 5. Run tests
make test
```

## Docker Deployment

### Development

```bash
# Start all services (proxy + api + dashboard)
make docker-up

# View logs
make logs

# Stop
make docker-down
```

### Production

```bash
# 1. Generate production secrets
make secrets
# Copy output into your .env file

# 2. Place TLS certificates
#    certs/fullchain.pem  and  certs/privkey.pem

# 3. Start production stack
make prod-up

# 4. Verify deployment
make verify
```

## Environment Variables

| Variable | Required | Default | Description |
|---|---|---|---|
| `NIVARA_ENV` | No | `development` | `development` / `staging` / `production` |
| `NIVARA_JWT_SECRET_KEY` | **Prod: Yes** | dev placeholder | JWT signing secret (min 32 chars) |
| `NIVARA_ADMIN_DEFAULT_PASSWORD` | **Prod: Yes** | dev placeholder | Initial admin password |
| `NIVARA_CORS_ORIGINS` | No | `*` | Comma-separated allowed origins |
| `NIVARA_DATA_DIR` | No | `data` | Persistent data directory |
| `NIVARA_RATE_LIMIT_PER_MINUTE` | No | `120` | API rate limit per client |

See [`.env.example`](.env.example) for the complete reference.

## Production Deployment Checklist

- [ ] Generate and set `NIVARA_JWT_SECRET_KEY` (use `make secrets`)
- [ ] Set a strong `NIVARA_ADMIN_DEFAULT_PASSWORD`
- [ ] Set `NIVARA_ENV=production`
- [ ] Configure `NIVARA_CORS_ORIGINS` with explicit HTTPS origins
- [ ] Place TLS certificates in `certs/`
- [ ] Review `SECURITY.md` for full hardening guide
- [ ] Verify with `make verify` after deployment

## API Documentation

Once running, interactive API docs are available at:

- **Swagger UI**: `http://localhost:8000/docs`
- **ReDoc**: `http://localhost:8000/redoc`

### Key Endpoints

| Endpoint | Method | Auth | Description |
|---|---|---|---|
| `/health` | GET | No | Liveness probe |
| `/ready` | GET | No | Readiness probe |
| `/metrics` | GET | No | Prometheus metrics |
| `/api/v1/auth/login` | POST | No | JWT authentication |
| `/api/v1/summary` | GET | Yes | Executive dashboard KPIs |
| `/api/v1/companies/` | GET | Yes | List tenant companies |
| `/api/v1/close/state` | GET | Yes | Financial close state |

## Development

```bash
# Lint
make lint

# Auto-format
make format

# Security scan
make security-scan

# Full test suite
make test
```

## Project Structure

```
nivara/
├── api/              # FastAPI routes, auth, middleware
├── src/              # Core financial engine
│   ├── close_agent.py        # 16-state machine orchestrator
│   ├── classification.py     # Deterministic transaction classifier
│   ├── reconciliation.py     # Multi-strategy reconciliation
│   ├── audit.py              # Cryptographic audit chain
│   └── config.py             # Pydantic settings
├── dashboard/        # Streamlit interactive UI
├── tests/            # Pytest test suites
├── deploy/           # Kubernetes manifests
├── scripts/          # Utility scripts
└── docs/             # Additional documentation
```

## License

Proprietary. All rights reserved.
