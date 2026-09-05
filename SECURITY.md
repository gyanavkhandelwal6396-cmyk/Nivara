# Security Policy — Nivara Financial Controller

## Pre-Deployment Security Checklist

### Secrets & Authentication
- [ ] **Rotate JWT secret** — The development JWT key has been committed to git history. Generate a new key with `make secrets` and set `NIVARA_JWT_SECRET_KEY`.
- [ ] **Rotate admin password** — Set `NIVARA_ADMIN_DEFAULT_PASSWORD` to a strong, unique password.
- [ ] **Verify `.env` is gitignored** — Run `git status .env` and confirm it shows as untracked.
- [ ] **Purge secrets from git history** — Use `git filter-repo` or BFG Repo-Cleaner to remove `.env` from all past commits.
- [ ] **Enforce HTTPS** — Set `NIVARA_CORS_ORIGINS` to only allow `https://` origins in production.

### Network & Transport
- [ ] TLS certificates deployed in `certs/` directory
- [ ] `nginx.prod.conf` configured with your domain
- [ ] HTTP → HTTPS redirect enabled
- [ ] Rate limiting configured (`NIVARA_RATE_LIMIT_PER_MINUTE`)
- [ ] Auth rate limiting configured (`NIVARA_AUTH_RATE_LIMIT_PER_MINUTE`)

### Application
- [ ] `NIVARA_ENV` set to `production` (enables startup validation)
- [ ] CORS wildcard (`*`) disabled in production
- [ ] Container runs as non-root user (`nivara`)
- [ ] Resource limits set in `docker-compose.prod.yml`
- [ ] Log rotation configured (10MB × 5 files per container)

### Monitoring
- [ ] `/health` endpoint monitored by uptime service
- [ ] `/metrics` endpoint scraped by Prometheus
- [ ] Container logs forwarded to centralized logging (ELK / CloudWatch / Datadog)
- [ ] Alerts configured for container restarts and health failures

---

## Secret Rotation Procedure

### JWT Secret Key

```bash
# 1. Generate new secret
python -c "import secrets; print(secrets.token_urlsafe(64))"

# 2. Update .env with the new NIVARA_JWT_SECRET_KEY value

# 3. Restart services (all existing JWTs will be invalidated)
make prod-down && make prod-up

# 4. Verify
make verify
```

> **Note**: Rotating the JWT secret immediately invalidates all active user sessions. Plan rotations during maintenance windows.

### Admin Password

```bash
# 1. Generate new password
python -c "import secrets; print(secrets.token_urlsafe(24))"

# 2. Update NIVARA_ADMIN_DEFAULT_PASSWORD in .env

# 3. Delete existing admin user data to force re-creation
#    (the admin user is created on first boot if not present)

# 4. Restart
make prod-down && make prod-up
```

---

## Purging Secrets from Git History

The `.env` file with real secrets was previously committed. After rotating all secrets, purge history:

```bash
# Option A: BFG Repo-Cleaner (recommended)
java -jar bfg.jar --delete-files .env

# Option B: git filter-repo
git filter-repo --path .env --invert-paths

# Then force-push (coordinate with team)
git push --force --all
git push --force --tags
```

---

## Reporting a Vulnerability

If you discover a security vulnerability in Nivara:

1. **Do NOT** open a public GitHub issue.
2. Email **security@nivara.ai** with:
   - Description of the vulnerability
   - Steps to reproduce
   - Impact assessment
3. You will receive acknowledgment within **48 hours**.
4. We will coordinate a fix and disclosure timeline.

---

## Dependency Security

- Production dependencies are pinned to exact versions in `requirements.txt`
- Run `bandit -r src/ api/` regularly or via CI (`make security-scan`)
- Review dependency updates monthly; test before upgrading
- The CI pipeline includes automated Bandit scanning on every PR
