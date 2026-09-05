# Nivara System Architecture & Technical Design

Nivara is an autonomous corporate financial controller designed specifically for Indian statutory compliance (Ind AS 16, Income Tax TDS 194C/194J/194I, GST reconciliation) and enterprise month-end close acceleration.

---

## 1. System Architecture Diagram

```mermaid
graph TD
    Client[Client / Webhook / Web App] -->|HTTPS| Nginx[Nginx Gateway & Rate Limiter]
    Nginx -->|REST / OpenAPI| FastAPI[FastAPI SaaS Backend]
    Nginx -->|WebSocket / HTTP| Streamlit[Streamlit 10-Page Dashboard]

    subgraph "FastAPI Security & Observability"
        Auth[JWT & Bcrypt RBAC Middleware]
        RateLimit[TokenBucket Rate Limiter]
        ErrHandler[Global Exception Handler]
        Metrics[Prometheus Metric Collector]
    end

    FastAPI --> Auth
    Auth --> RateLimit
    RateLimit --> Controller[FinancialControllerAgent]

    subgraph "Core 16-State Autonomous Engine"
        Controller --> Parser[BankStatementParser HDFC/ICICI/SBI/Axis]
        Controller --> Gate[ConfidenceGate & PID Tuner]
        Controller --> RAG[HybridRAG Dense/Sparse/RRF]
        Controller --> Recon[4-Way Reconciliation Engine]
        Controller --> Tax[Statutory Tax Engine TDS 26Q]
        Controller --> Audit[SHA-256 Cryptographic AuditLogger]
        Controller --> ERP[ERPBridge SAP/NetSuite/Tally]
        Controller --> Loops[8 Active Learning Loops]
    end

    subgraph "Persistent Storage"
        Audit --> AuditDB[(nivara_audit_tenant.db)]
        Auth --> UserDB[(users.db)]
        RAG --> RAGDB[(rag_memory.db)]
        Controller --> NotifDB[(notifications.db)]
    end
```

---

## 2. 16-State Finite State Machine (FSM)

```mermaid
stateDiagram-v2
    [*] --> IDLE
    IDLE --> ASSESSING_PERIOD
    ASSESSING_PERIOD --> INGESTING_DATA
    INGESTING_DATA --> RUNNING_TIERED_CLASSIFICATION
    RUNNING_TIERED_CLASSIFICATION --> EVALUATING_CONFIDENCE
    EVALUATING_CONFIDENCE --> ESCALATING_EXCEPTIONS
    ESCALATING_EXCEPTIONS --> RUNNING_RECONCILIATION
    RUNNING_RECONCILIATION --> RUNNING_TAX_CONTROLS
    RUNNING_TAX_CONTROLS --> CHECKING_SUBLEDGERS
    CHECKING_SUBLEDGERS --> VERIFYING_LEDGER
    VERIFYING_LEDGER --> EVALUATING_CLOSE_CONTROLS
    EVALUATING_CLOSE_CONTROLS --> REMEDIATING_ALLOWED_ISSUES
    REMEDIATING_ALLOWED_ISSUES --> REVALIDATING
    REVALIDATING --> READY_FOR_CERTIFICATION
    READY_FOR_CERTIFICATION --> CERTIFIED : CFO Certification
    CERTIFIED --> LOCKED : Cryptographic Hash Seal
    LOCKED --> [*]
```

---

## 3. Cryptographic Audit Ledger Design

Every state transition, journal posting, exception decision, and human override creates an immutable block linked by SHA-256 hash chaining:

$$\text{Block Hash} = \text{SHA256}(\text{PrevHash} \parallel \text{Actor} \parallel \text{Action} \parallel \text{TxnID} \parallel \text{Payload} \parallel \text{Timestamp})$$

Any modification to historical blocks breaks the hash chain, immediately detected by `verify_chain()`.

---

## 4. Multi-Tenant Data Isolation

- **File System:** Each tenant has an isolated directory `data/companies/{company_id}/`.
- **Database:** Dedicated SQLite database per tenant `nivara_audit_{company_id}.db` operating in WAL mode with connection pooling.
- **Tenant Context:** Authenticated JWT claims strictly bind requests to the user's `company_id`.
