"""Nivara — Production Gunicorn Configuration."""

import multiprocessing
import os

# ── Bind ──────────────────────────────────────────────────
bind = os.getenv("GUNICORN_BIND", "0.0.0.0:8000")

# ── Worker configuration ──────────────────────────────────
# Formula: 2 * CPU_COUNT + 1, capped at 8 for memory safety
_cpu_workers = 2 * multiprocessing.cpu_count() + 1
workers = min(int(os.getenv("GUNICORN_WORKERS", _cpu_workers)), 8)
worker_class = "uvicorn.workers.UvicornWorker"
worker_tmp_dir = "/dev/shm"  # Faster heartbeat checks via shared memory

# ── Timeouts & keep-alive ────────────────────────────────
timeout = 120           # Worker silent for >120s is killed
graceful_timeout = 30   # Seconds to finish in-flight requests on shutdown
keepalive = 5           # Seconds to wait for next request on a Keep-Alive connection

# ── Logging ───────────────────────────────────────────────
accesslog = "-"         # stdout — captured by Docker / CloudWatch
errorlog = "-"          # stdout
loglevel = os.getenv("GUNICORN_LOG_LEVEL", "info")
access_log_format = '%(h)s %(l)s %(u)s %(t)s "%(r)s" %(s)s %(b)s "%(f)s" "%(a)s" %(D)sμs'

# ── Process naming ────────────────────────────────────────
proc_name = "nivara-api"

# ── Server mechanics ──────────────────────────────────────
preload_app = True      # Load app before forking workers (saves memory via COW)
max_requests = 2000     # Restart worker after N requests (guards against memory leaks)
max_requests_jitter = 200  # Randomize restart to avoid thundering herd
