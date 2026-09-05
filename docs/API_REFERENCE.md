# Nivara SaaS API Reference

The **Nivara Autonomous Corporate Financial Controller API** exposes enterprise REST endpoints for Indian corporate month-end financial close orchestration, four-way reconciliation, statutory tax compliance (TDS Form 26Q), double-entry journal drafting, and tamper-evident SHA-256 audit ledger verification.

- **Base URL:** `http://localhost:8000/api/v1` (or `http://localhost/api/v1` via Nginx)
- **Interactive OpenAPI Documentation:** `http://localhost:8000/docs`
- **ReDoc Documentation:** `http://localhost:8000/redoc`

---

## 1. Authentication & Identity (`/auth`)

All secured endpoints require either a **Bearer JWT Token** or a **Corporate API Key** passed in the request header:
```http
Authorization: Bearer <access_token>
# OR
X-API-Key: <api_key>
```

### `POST /auth/login`
Authenticate corporate user credentials.
- **Request Body:**
  ```json
  {
    "email": "controller@your-company.example",
    "password": "<your-password>"
  }
  ```
- **Response (200 OK):**
  ```json
  {
    "access_token": "eyJhbGciOi...",
    "refresh_token": "eyJhbGciOi...",
    "token_type": "bearer",
    "expires_in": 3600,
    "user": {
      "user_id": "USR_ABC123",
      "email": "controller@your-company.example",
      "full_name": "A. Controller",
      "role": "CONTROLLER",
      "company_id": "your_company",
      "is_active": true,
      "created_at": "2026-09-01T12:00:00Z"
    }
  }
  ```

### `POST /auth/register`
Register a new enterprise user. Password must meet enterprise policy (≥8 chars, uppercase, lowercase, digit, special char).
- **Request Body:**
  ```json
  {
    "full_name": "Rajesh Sharma",
    "email": "rajesh@acmecorp.com",
    "password": "SecurePassword2026!",
    "role": "CONTROLLER",
    "company_id": "acme_corp"
  }
  ```

### `POST /auth/refresh`
Exchange a refresh token for a newly rotated access token pair.

### `GET /auth/me`
Retrieve profile and RBAC role of current authenticated session.

### `POST /auth/logout`
Terminates session and immediately revokes the JWT access token in the token blacklist.

---

## 2. Transactions & Ingestion (`/transactions`)

### `POST /transactions/upload`
Upload bank statement files (`.csv`, `.xlsx`, `.xls`) supporting HDFC, ICICI, SBI, Axis Bank formats.
- **Content-Type:** `multipart/form-data`
- **Form Data:** `file: <binary_file>`
- **Response (200 OK):**
  ```json
  {
    "status": "uploaded_and_parsed",
    "filename": "hdfc_aug_2026.csv",
    "count": 142,
    "company_id": "demo_company",
    "transaction_ids": ["TXN_019283", "TXN_019284"]
  }
  ```

### `GET /transactions/`
Paginated search and listing of ingested bank transactions.
- **Query Parameters:**
  - `page` (int, default: 1)
  - `page_size` (int, default: 50, max: 500)
  - `payment_mode` (string: UPI, NEFT, RTGS, IMPS, CORPORATE_CARD, CHEQUE)
  - `start_date` (YYYY-MM-DD)
  - `end_date` (YYYY-MM-DD)
  - `min_amount` (float)

---

## 3. Month-End Close Engine (`/close`)

### `POST /close/run`
Synchronously execute 16-state autonomous month-end financial close.
- **Request Body:**
  ```json
  {
    "period": "2026-08",
    "enable_tier4_llm": false,
    "enable_ensemble": false
  }
  ```
- **Response (200 OK):**
  ```json
  {
    "period": "2026-08",
    "state": "READY_FOR_CERTIFICATION",
    "auto_resolved_count": 85,
    "exceptions_count": 3,
    "audit_chain_ok": true,
    "rolling_accuracy": 0.965
  }
  ```

### `POST /close/run-async`
Queue 16-state close in background worker pool. Returns immediately with task tracking ID.
- **Response (200 OK):**
  ```json
  {
    "status": "queued",
    "task_id": "TASK_CLOSE_7E8A9B1C2D3E",
    "period": "2026-08",
    "check_status_url": "/api/v1/close/tasks/TASK_CLOSE_7E8A9B1C2D3E"
  }
  ```

### `GET /close/tasks/{task_id}`
Poll live progress percentage and status of asynchronous close execution.

### `POST /close/certify` (CFO / Admin Only)
State 15: CFO governance sign-off.
- **Request Body:** `{"auditor": "Sarah Jenkins", "notes": "Statutory review complete"}`

### `POST /close/lock` (CFO / Admin Only)
State 16: Terminal immutable seal of accounting period with SHA-256 seal block.

---

## 4. Exception Queue (`/exceptions`)

### `GET /exceptions/`
List pending exceptions requiring human controller review.

### `POST /exceptions/{txn_id}/approve`
Accept AI proposal and post double-entry journal to ledger.

### `POST /exceptions/{txn_id}/override`
Correct GL account code and category. Posts compensating reversal if needed and feeds the 8 active learning loops.
- **Request Body:**
  ```json
  {
    "corrected_category": "Equipment & Hardware",
    "corrected_gl_code": "1510",
    "auditor": "Alex Vance"
  }
  ```

---

## 5. Audit Chain Explorer (`/audit`)

### `GET /audit/verify`
Verify cryptographic integrity across all SHA-256 blocks in the tenant audit chain.

### `GET /audit/chain`
Paginated inspection of individual audit blocks.

### `GET /audit/export`
Download full tamper-evident audit ledger as CSV for statutory audit submission.

---

## 6. Financial & Statutory Reports (`/reports`)

### `GET /reports/trial-balance/{period}`
Returns double-entry trial balance with `is_balanced: true` verification.

### `GET /reports/form-26q/{period}?format=json|csv`
Generate quarterly TDS return Form 26Q report with Section 194C/194J/194I breakups.

### `GET /reports/journals/{period}?format=json|csv`
Export all posted debit/credit journals for ERP migration or archival.

---

## 7. Observability & System (`/health`, `/ready`, `/metrics`)

- `GET /health` — Application health, active database connections, free disk space.
- `GET /ready` — Kubernetes readiness probe.
- `GET /metrics` — Prometheus metrics (HTTP requests counter, request latency histograms).

---

## 8. Tenant Administration & Lifecycle (`/companies`)

### `POST /companies/onboard`
Onboards a new corporate tenant, provisions isolated data directory, seeds genesis audit block, and emits welcome notification.
- **Role Required:** `ADMIN`

### `GET /companies/{company_id}/usage`
Returns resource consumption metrics: journal count, audit blocks, storage footprint, and active status.

### `DELETE /companies/{company_id}`
Soft-deactivates tenant while retaining cryptographic audit ledger for statutory records.
- **Role Required:** `ADMIN`

---

## 9. Headless Integrations & Webhooks (`/integrations`)

### `POST /integrations/webhook/transactions`
Ingests bank transactions pushed via Core Banking APIs or ERP webhooks. Accepts `X-API-Key` header for automated ingestion.

### `POST /integrations/api-keys`
Generates high-entropy corporate API key (`niv_live_...`) for headless background sync.
- **Role Required:** `CFO` or `ADMIN`

### `GET /integrations/api-keys`
Lists active and revoked API keys for the current tenant.

### `DELETE /integrations/api-keys/{key_id}`
Permanently revokes an API key.

### `POST /integrations/subscriptions`
Registers outgoing webhook HTTPS endpoint to receive events (`close.completed`, `exception.created`).

### `GET /integrations/subscriptions`
Lists all registered event webhook subscriptions.

### `DELETE /integrations/subscriptions/{sub_id}`
Deletes an event webhook subscription.
