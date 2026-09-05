# Nivara Onboarding & User Guide

Welcome to **Nivara**, the autonomous corporate financial controller. This guide will help your finance team get started in under 5 minutes.

---

## 1. Enterprise User Roles & Permissions Matrix

| Capability | VIEWER (Auditor) | CONTROLLER | CFO | SYSTEM ADMIN |
|---|:---:|:---:|:---:|:---:|
| View Dashboards & Analytics | ✅ | ✅ | ✅ | ✅ |
| Ingest Transactions / Statements | ❌ | ✅ | ✅ | ✅ |
| Run 16-State Month-End Close | ❌ | ✅ | ✅ | ✅ |
| Approve / Override Exceptions | ❌ | ✅ | ✅ | ✅ |
| Certify Month-End Close (State 15) | ❌ | ❌ | ✅ | ✅ |
| Seal & Lock Period (State 16) | ❌ | ❌ | ✅ | ✅ |
| Export Form 26Q & Audit CSV | ✅ | ✅ | ✅ | ✅ |
| Manage Tenant Users & Policies | ❌ | ❌ | ❌ | ✅ |

---

## 2. Quickstart: Running Your First Month-End Close

### Step 1: Log In
Navigate to `http://localhost:8501/` (or `http://localhost/` via Nginx) and log in with your corporate credentials.

For a new tenant, the first non-admin user may bootstrap the tenant through the registration screen. Existing tenants are intentionally closed to public registration: a tenant administrator must create any additional user accounts, preventing self-assigned access to another company's financial data.

### Step 2: Upload Bank Statement
1. Go to **Command Center** (`1_command_center.py`).
2. Upload your corporate bank statement (`.csv` or `.xlsx` from HDFC, ICICI, SBI, Axis).
3. The statement will be parsed into standardized transactions.

### Step 3: Run Month-End Close
1. Click **⚡ Execute 16-State Close Engine**.
2. Watch the live state machine progress across the 16 stages:
   - Tiered classification & substance-over-form analysis.
   - 4-way matching against Invoices, POs, GRNs, and GSTR-2B.
   - TDS Form 26Q validation.
   - Subledger vs General Ledger trial balance verification.
   - SHA-256 cryptographic audit chain verification.

### Step 4: Review Exceptions & Human Overrides
1. If any high-value or low-confidence transactions require human review, go to **⚠️ Exception Queue** (`3_exception_queue.py`).
2. Click **Approve** to accept the AI recommendation or **Override** to supply a corrected GL code.
3. Every override feeds the **8 Active Learning Loops** to improve future accuracy.

### Step 5: CFO Certification & Immutable Lock
1. Once the state reaches `READY_FOR_CERTIFICATION`, the CFO clicks **Certify Period**.
2. Form 16A certificates are automatically drafted.
3. Click **Seal & Lock Period** to generate the final immutable cryptographic seal.
