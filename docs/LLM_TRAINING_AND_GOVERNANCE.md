# LLM Training and Governance

Nivara does not fine-tune or self-promote a model inside the accounting runtime. The runtime's local financial classifier is currently a deterministic, auditable fallback; human corrections improve RAG and statistical controls immediately, while model training remains an offline governed process.

## Preparing reviewed examples

Each human override creates one tenant-isolated, JSONL supervised-learning example at `data/companies/<company_id>/training/verified_corrections.jsonl`. Targets are strict JSON objects with `category`, `account_code`, `confidence`, `tax_notes`, and short `reasoning`; unknown fields are rejected. Direct identifiers are redacted. A one-way vendor hash and transaction month support a privacy-safe unseen-vendor split without exporting the vendor name.

- Transaction narratives have email addresses, PAN-like identifiers, and long numeric identifiers redacted before persistence.
- Reviewer names, raw transaction IDs, and amounts are not exported in the example. The tenant identifier is retained solely to enforce adapter isolation.
- Only an administrator of that tenant can inspect export status or download the file.

Use `GET /api/v1/learning/training-dataset` to inspect the count and `GET /api/v1/learning/training-dataset/export` to download the redacted JSONL. These endpoints require admin authentication and use `Cache-Control: no-store`.

## Fine-tuning workflow

Use an isolated Python environment with `requirements-ml.txt`; do not add those heavy training dependencies to the API container. Start only after collecting at least 500 human-reviewed corrections. Every observed category needs 20 examples and no category may comprise more than 55% of the dataset. Training holds out complete vendors across every time period, with at least 20 unseen-vendor cases.

```powershell
python -m pip install -r requirements-ml.txt
python scripts/train_financial_lora.py --tenant-id <company_id> --dataset data/companies/<company_id>/training/verified_corrections.jsonl --base-model <local-instruct-model> --output-dir data/models/financial_classifier/tenants/<company_id>/candidates/v1
python scripts/evaluate_financial_lora.py --tenant-id <company_id> --dataset data/companies/<company_id>/training/verified_corrections.jsonl --base-model <local-instruct-model> --adapter-path data/models/financial_classifier/tenants/<company_id>/candidates/v1 --output data/models/financial_classifier/tenants/<company_id>/candidates/v1/evaluation.json
python scripts/promote_financial_lora.py --tenant-id <company_id> --metrics data/models/financial_classifier/tenants/<company_id>/candidates/v1/evaluation.json --approved-by <reviewer> --approval-reference <change-ticket> --rollback-target deterministic
```

Evaluation measures overall and per-category accuracy, GL-code accuracy, valid-JSON rate, taxonomy-valid rate, unseen-vendor accuracy, a later-period accuracy check, and a labeled adversarial suite (ambiguous narration, vendor spoofing, split invoices, missing tax identifiers, and novel payment descriptions). It uses constrained decoding from the shared JSON schema.

Promotion requires at least 95% category/GL exact accuracy, 100% valid JSON, 100% taxonomy-valid output, 90% unseen-vendor, later-period, and adversarial accuracy, 20 or more unseen-vendor and later-period cases, five adversarial cases, an approval reference, and a rollback target:

```text
python scripts/promote_financial_lora.py --tenant-id <company_id> --metrics <evaluation.json> --approval-reference <change-id> --approved-by <name> --rollback-target deterministic
```

Set `NIVARA_LLM_BACKEND=approved_lora` only after promotion. The local runtime reads only `data/models/financial_classifier/tenants/<company_id>/current.json`, so one tenant cannot load another tenant's adapter. Each registry records dataset hash, evaluation metrics, approval, and rollback target. It uses local files and schema-constrained decoding by default, and falls back safely to the deterministic classifier on any missing dependency, malformed result, or inference failure.

## Backend governance API

The FastAPI backend records model lifecycle metadata in an append-only, SHA-256 chained ledger per tenant. It deliberately does not accept arbitrary model weights over HTTP; deploy candidate adapter files through the controlled deployment path at `data/models/financial_classifier/tenants/<company_id>/candidates/<candidate_id>/`.

- `GET /api/v1/learning/model-status` returns the tenant registry and ledger-integrity result.
- `POST /api/v1/learning/model-candidates` registers the offline `training_manifest.json` with a tenant-local candidate ID.
- `POST /api/v1/learning/model-evaluations` registers a report only if its tenant, dataset hash, base model, split policy, schema setting, and metric ranges match the registered candidate.
- `POST /api/v1/learning/model-promotions` independently rechecks every promotion threshold, confirms the deployed tenant adapter directory exists, atomically writes `current.json`, and logs the action to both model and accounting audit ledgers.

All four endpoints require the tenant administrator role. A modified governance event makes the integrity endpoint fail; a model is not eligible for runtime loading without a complete approved registry.

## Promotion gate

Before any external fine-tune or local model replacement, require: a reviewed dataset, a held-out evaluation set, taxonomy-valid JSON checks, human exception routing for low confidence, comparative accuracy and calibration results, an approval record, and rollback to the current deterministic classifier. A model result must remain advisory: the deterministic confidence gate and human governance continue to decide posting.

## Production configuration

Production and staging startup now rejects the sample JWT secret, sample administrator password, wildcard CORS, and HTTP CORS origins. Set unique secret values and explicit HTTPS origins through environment variables before deployment.

The executive summary is authenticated and always derives its tenant from the identity token; a caller cannot select a company through a query parameter. Public registration may only bootstrap a previously unused tenant identifier, so accounts for existing tenants must be provisioned by their administrator.
