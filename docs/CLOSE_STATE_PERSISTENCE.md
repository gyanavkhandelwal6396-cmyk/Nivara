# Durable close state

The FastAPI service, not a Streamlit browser session, is the source of truth for an active tenant close.

## Storage and integrity

- Each tenant has one active snapshot at `data/companies/<company_id>/close_state.json`.
- Snapshots include the active period and state, imported transactions, proposals and review statuses, posted journals, reconciliation results, close-control status, and statutory output summaries.
- The payload has a canonical SHA-256 digest. A mismatched tenant identifier, malformed snapshot, unsupported version, or digest mismatch raises an audit-integrity error and is never restored.
- Saving is atomic: a complete temporary snapshot replaces the prior snapshot only after serialization succeeds.
- The cryptographic audit ledger remains the authoritative event history; the snapshot lets the active working state resume without replaying the entire close.

## API lifecycle

The tenant cache restores a verified snapshot when a controller is created. The service persists after transaction ingestion, webhooks, close completion, every review decision, certification, and lock. Cache eviction also saves the evicted tenant.

`GET /api/v1/close/status` reports whether a tenant snapshot exists and whether its digest is verified. `GET /api/v1/close/reconciliation/{period}` exposes the durable reconciliation results used by the dashboard.

Async closes can be cancelled with `POST /api/v1/close/tasks/{task_id}/cancel`. Cancellation is observed at a deterministic progress boundary and restores the last verified snapshot; a cancelled or failed task can then be queued again through `POST /api/v1/close/tasks/{task_id}/retry`.

## Dashboard contract

Close, Review, Ledger, Reconciliation, and the overview use the authenticated FastAPI API. Streamlit session state holds only authentication tokens and harmless view selections such as the selected review item; active async work is rediscovered from the API task history. It does not hold the accounting controller.

Set `NIVARA_API_BASE_URL` when the dashboard and API are hosted on different origins. It defaults to `http://127.0.0.1:8000` for local development.

The dashboard sign-in form has no prefilled credentials and exchanges credentials with `POST /api/v1/auth/login`. Demo identities are seeded only in local development; production and staging require provisioned tenant users.
