# Changelog

All notable changes to the Nivara Autonomous Corporate Financial Controller platform are documented in this file.

## [v2026.1.0] - 2026-09-01 - SaaS Production Release

### Added
- **JWT Authentication & Token Revocation:** Added JWT token blacklist with automatic revocation on logout and refresh token rotation.
- **Enterprise Password Policy:** Enforced strong password rules (≥8 chars, uppercase, lowercase, digit, special character).
- **Security Hardening Middleware:** Added maximum request payload limits, security headers (`X-Frame-Options`, `X-Content-Type-Options`, `X-XSS-Protection`, `HSTS`), and rate limiting per IP.
- **Unified Global Exception Handler:** Structured JSON error responses with standard error codes and correlation IDs across all `NivaraError` subtypes.
- **Bank Statement Upload API:** `POST /api/v1/transactions/upload` for multipart CSV and Excel statements from HDFC, ICICI, SBI, Axis.
- **Asynchronous Close Engine:** `POST /api/v1/close/run-async` and `GET /api/v1/close/tasks/{task_id}` for non-blocking month-end execution with live progress reporting.
- **Financial & Statutory Reports Router:** `GET /api/v1/reports/trial-balance`, `GET /api/v1/reports/form-26q`, `GET /api/v1/reports/journals` with JSON and CSV export formats.
- **Observability & Metrics:** Prometheus metrics `/metrics` endpoint and structured JSON logging.
- **Database Migrations & Backups:** Added `DatabaseMigrator` with schema versioning and `DatabaseBackupManager` for point-in-time snapshots.
- **Multi-Tenant LRU Agent Cache:** Thread-safe tenant caching in memory to scale up to dozens of concurrent corporate tenants.
- **Tally Prime & CSV ERP Export:** Added Tally Prime XML voucher generation to `ERPBridge`.
- **Infrastructure & DevOps:** Multi-stage production `Dockerfile`, Nginx reverse proxy configuration (`nginx.conf`), Docker Compose stack, and GitHub Actions CI/CD pipeline (`.github/workflows/ci.yml`).
- **Comprehensive Test Suite:** 77 passing unit, integration, and security regression tests with 100% pass rate.
- **Complete Documentation:** Added `docs/API_REFERENCE.md`, `docs/DEPLOYMENT_GUIDE.md`, `docs/ARCHITECTURE.md`, `docs/ONBOARDING.md`.

### Fixed
- Fixed unauthenticated fallback vulnerability in `get_current_user` (`auth.py`).
- Fixed multi-threaded SQLite connection sharing in `AuditLogger` and `HybridRAG`.
