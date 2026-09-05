# Nivara Autonomous Corporate Financial Controller
## Enterprise Production Deployment Runbook

Nivara is an autonomous, deterministic Indian corporate financial close system featuring a 16-state finite state machine, dual-entry double accounting, Indian statutory tax compliance (TDS, GST, Section 194), and cryptographic SHA-256 audit chaining.

This document details complete procedures for deploying Nivara across **Docker Compose**, **Kubernetes (k8s)**, **Cloud PaaS (Render, Railway)**, and **Linux VPS (Systemd)**.

---

## 1. System Architecture & Topology

Nivara follows a 3-tier containerized topology:

```
                          [ Internet / Corporate WAN ]
                                       │
                         Port 80 (HTTP) / Port 443 (HTTPS)
                                       ▼
                       ┌───────────────────────────────┐
                       │   Edge Reverse Proxy (Nginx)  │
                       │   TLS, Rate-Limiting, Gzip    │
                       └───────────────┬───────────────┘
                                       │
                 ┌─────────────────────┴─────────────────────┐
                 │                                           │
          /api, /docs, /health                        / (WebSockets & UI)
                 │                                           │
                 ▼                                           ▼
      ┌─────────────────────┐                     ┌─────────────────────┐
      │  FastAPI Backend    │                     │ Streamlit Dashboard │
      │  Uvicorn (Port 8000)│                     │ Python (Port 8501)  │
      └──────────┬──────────┘                     └──────────┬──────────┘
                 │                                           │
                 └─────────────────────┬─────────────────────┘
                                       ▼
                       ┌───────────────────────────────┐
                       │  Multi-Tenant SQLite Storage  │
                       │  WAL Mode, Chained Hash Logs  │
                       │  Mounted Volume: /app/data    │
                       └───────────────────────────────┘
```

| Service | Container Name | Port | Description |
| :--- | :--- | :--- | :--- |
| **Edge Proxy** | `nivara-proxy` | `80`, `443` | TLS termination, DDoS rate limiting, HTTP/2 gateway |
| **REST API** | `nivara-api` | `8000` | Asynchronous FastAPI close engine, JWT auth, RBAC |
| **UI Dashboard** | `nivara-dashboard` | `8501` | Streamlit corporate financial controller interface |
| **Storage** | Named Volume / PVC | N/A | Persistent `/app/data` with multi-tenant company databases |

---

## 2. Production Security Checklist

Before launching in production, ensure the following constraints are satisfied:

- [x] **Secure Random JWT Secret:** In production mode (`NIVARA_ENV=production`), `NIVARA_JWT_SECRET_KEY` must **not** equal the default placeholder.
- [x] **Admin Password:** Change `NIVARA_ADMIN_DEFAULT_PASSWORD` from default to a high-entropy secret.
- [x] **SSL/TLS Certificates:** Place valid X.509 certificates in `./certs/nivara.crt` and `./certs/nivara.key`.
- [x] **CORS Origins:** Restrict `NIVARA_CORS_ORIGINS` to trusted corporate domain origins instead of `*`.
- [x] **Volume Backups:** Configure automated point-in-time database backups.

### Generating Cryptographically Secure Secrets
Run the included cryptographic generator to create a production-ready `.env`:

```bash
# Linux / macOS
python3 scripts/generate_secrets.py --env production

# Windows PowerShell
python scripts/generate_secrets.py --env production
```

To display generated tokens for cloud secret managers without writing to disk:
```bash
python scripts/generate_secrets.py --print-only
```

---

## 3. Quickstart Deployment (One-Click Automated Scripts)

Nivara includes automated deployers that validate prerequisites, create secrets, generate certificates, launch containers, and run verification audits:

### Linux / macOS / Cloud Server
```bash
# Standard local/staging launch
./scripts/deploy.sh

# Hardened production launch with TLS
./scripts/deploy.sh --prod --ssl --build
```

### Windows (PowerShell)
```powershell
# Standard local/staging launch
.\scripts\deploy.ps1

# Hardened production launch
.\scripts\deploy.ps1 -Prod -Ssl -Build
```

---

## 4. Option A: Docker Compose Deployment

### 1. Standard Multi-Container Launch
```bash
docker compose up -d --build
```

### 2. Production Override (Resource Bounds, Log Limits & TLS)
```bash
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
```

### 3. Container Management Commands
```bash
# View live service logs
docker compose logs -f api

# View container resource utilization
docker stats

# Run database schema migrations
docker compose exec api python -m src.db_migrations

# Gracefully stop cluster
docker compose down
```

---

## 5. Option B: Kubernetes (K8s / EKS / GKE / AKS)

Production Kubernetes manifests are located in [`deploy/k8s/`](../deploy/k8s/).

### Step 1: Update Secrets
Generate strong secrets and populate `deploy/k8s/secret.yaml`:
```bash
python scripts/generate_secrets.py --print-only
```

### Step 2: Deploy Cluster Manifests
Deploy the complete stack using Kustomize:
```bash
kubectl apply -k deploy/k8s/
```

Or apply resources sequentially:
```bash
kubectl apply -f deploy/k8s/namespace.yaml
kubectl apply -f deploy/k8s/configmap.yaml
kubectl apply -f deploy/k8s/secret.yaml
kubectl apply -f deploy/k8s/pvc.yaml
kubectl apply -f deploy/k8s/api-deployment.yaml
kubectl apply -f deploy/k8s/api-service.yaml
kubectl apply -f deploy/k8s/dashboard-deployment.yaml
kubectl apply -f deploy/k8s/dashboard-service.yaml
kubectl apply -f deploy/k8s/ingress.yaml
```

### Step 3: Verify Pod Health
```bash
kubectl -n nivara get pods -w
kubectl -n nivara get ingress
```

---

## 6. Option C: Cloud PaaS Deployment

### 1. Render Blueprint Deployment
Nivara includes a native [`render.yaml`](../render.yaml) blueprint specification:
1. Connect your GitHub repository to [Render](https://dashboard.render.com).
2. Click **New +** → **Blueprint**.
3. Select this repository. Render will automatically configure:
   - `nivara-api` (FastAPI with 10GB persistent disk for `/opt/render/project/src/data`).
   - `nivara-dashboard` (Streamlit connected to the shared storage).
   - Automatically generated cryptographically secure JWT keys and admin passwords.

### 2. Railway Deployment
1. Import repository into [Railway](https://railway.app).
2. The project will automatically detect [`railway.json`](../railway.json) and [`Dockerfile`](../Dockerfile).
3. Attach a Persistent Volume to `/app/data`.
4. Define `NIVARA_JWT_SECRET_KEY` in the Railway Variables tab.

---

## 7. Option D: Linux VPS (Systemd + Nginx)

For bare-metal Ubuntu/Debian/RHEL servers:

### Step 1: Provision System User & Virtual Environment
```bash
sudo useradd -r -s /bin/false -d /opt/nivara nivara
sudo mkdir -p /opt/nivara /opt/nivara/data
sudo chown -R nivara:nivara /opt/nivara

cd /opt/nivara
python3 -m venv venv
./venv/bin/pip install -r requirements.txt
python3 scripts/generate_secrets.py --env production
```

### Step 2: Install Systemd Services
```bash
sudo cp deploy/systemd/nivara-api.service /etc/systemd/system/
sudo cp deploy/systemd/nivara-dashboard.service /etc/systemd/system/

sudo systemctl daemon-reload
sudo systemctl enable --now nivara-api
sudo systemctl enable --now nivara-dashboard
```

### Step 3: Verify Service Status
```bash
sudo systemctl status nivara-api
sudo systemctl status nivara-dashboard
```

---

## 8. Post-Deployment Verification & Health Auditing

Verify deployment integrity using the included automated verification suite:

```bash
# Verify against local Docker instance
python scripts/verify_deployment.py

# Verify against remote production domain
python scripts/verify_deployment.py \
  --api-url https://api.yourcompany.com \
  --dashboard-url https://app.yourcompany.com \
  --email admin@yourcompany.com \
  --password "YourAdminPassword2026!"
```

### Verification Checks Performed:
1. **Liveness Probe (`/health`):** Validates database connectivity, storage free space, and deterministic engine status.
2. **Readiness Probe (`/ready`):** Validates Kubernetes traffic acceptance.
3. **Observability Metrics (`/metrics`):** Verifies Prometheus metrics exposition.
4. **JWT & RBAC:** Tests admin authentication, password hashing, and token issuance.
5. **Multi-Tenancy:** Validates company-level database isolation.
6. **Streamlit Gateway:** Confirms frontend UI loads and assets are served.

---

## 9. Disaster Recovery & Automated Point-in-Time Backups

Nivara uses WAL-mode SQLite databases for high-concurrency ACID transactions. Point-in-time snapshots should be executed regularly:

```bash
# Run on-demand backup
python -c "from src.db_backup import DatabaseBackupManager; DatabaseBackupManager().backup_all_system_databases()"
```

### Scheduled Host Crontab
Add the following job to host crontab (`crontab -e`):
```cron
# Execute automated backup daily at 02:00 UTC
0 2 * * * cd /opt/nivara && /opt/nivara/venv/bin/python -c "from src.db_backup import DatabaseBackupManager; DatabaseBackupManager().backup_all_system_databases()" >> /var/log/nivara-backups.log 2>&1
```

---

## 10. Summary of Production Configuration Variables

| Environment Variable | Default | Description |
| :--- | :--- | :--- |
| `NIVARA_ENV` | `development` | Set to `production` for strict secret and TLS enforcement |
| `NIVARA_JWT_SECRET_KEY` | *(Required)* | 64-character URL-safe random string |
| `NIVARA_DATA_DIR` | `data` | Directory where company databases are stored |
| `NIVARA_ADMIN_DEFAULT_EMAIL` | *(Required in production)* | Provisioned superadmin login email |
| `NIVARA_ADMIN_DEFAULT_PASSWORD` | *(Required in production)* | Unique superadmin login password |
| `NIVARA_CORS_ORIGINS` | `*` | Allowed CORS origins (comma-separated URLs) |
| `NIVARA_RATE_LIMIT_PER_MINUTE` | `120` | Max requests per minute per IP |
| `NIVARA_AUTH_RATE_LIMIT_PER_MINUTE` | `10` | Max auth attempts per minute per IP |
