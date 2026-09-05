#!/usr/bin/env bash
# ==============================================================================
# Nivara Autonomous Corporate Financial Controller
# Production & Staging Deployment Automation Script
# ==============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

cd "${ROOT_DIR}"

MODE="standard"
SSL=false
REBUILD=false

for arg in "$@"; do
    case $arg in
        --prod)
            MODE="production"
            shift
            ;;
        --ssl)
            SSL=true
            shift
            ;;
        --build)
            REBUILD=true
            shift
            ;;
        --help|-h)
            echo "Usage: ./scripts/deploy.sh [OPTIONS]"
            echo ""
            echo "Options:"
            echo "  --prod        Deploy using production override (docker-compose.prod.yml)"
            echo "  --ssl         Generate self-signed TLS certs if missing in ./certs"
            echo "  --build       Force rebuild of Docker images"
            echo "  --help, -h    Show this help message"
            exit 0
            ;;
    esac
done

echo "================================================================================"
echo "    Nivara Autonomous Corporate Financial Controller — Deployer               "
echo "    Mode: ${MODE}                                                              "
echo "================================================================================"

# 1. Prerequisite Check
command -v docker >/dev/null 2>&1 || { echo "[!] Docker is not installed. Aborting."; exit 1; }
if docker compose version >/dev/null 2>&1; then
    DOCKER_COMPOSE="docker compose"
elif command -v docker-compose >/dev/null 2>&1; then
    DOCKER_COMPOSE="docker-compose"
else
    echo "[!] Docker Compose is not installed. Aborting."
    exit 1
fi

PYTHON_CMD="python3"
if ! command -v python3 >/dev/null 2>&1; then
    if command -v python >/dev/null 2>&1; then
        PYTHON_CMD="python"
    fi
fi

# 2. Secret & Environment Generation
if [ ! -f .env ]; then
    echo "[*] .env file not found. Generating cryptographically strong secrets..."
    ${PYTHON_CMD} scripts/generate_secrets.py --env "${MODE}"
else
    echo "[✓] .env file detected."
fi

# 3. SSL / TLS Certificate Preparation (if in production mode or --ssl requested)
mkdir -p certs
if [ "${SSL}" = true ] || [ "${MODE}" = "production" ]; then
    if [ ! -f certs/nivara.crt ] || [ ! -f certs/nivara.key ]; then
        echo "[*] TLS certificate missing in ./certs. Generating self-signed TLS certificate..."
        openssl req -x509 -nodes -days 365 -newkey rsa:2048 \
            -keyout certs/nivara.key \
            -out certs/nivara.crt \
            -subj "/C=IN/ST=Maharashtra/L=Mumbai/O=Nivara/OU=Engineering/CN=localhost" \
            >/dev/null 2>&1 || echo "[!] Notice: OpenSSL not found or failed. Please place valid certificates in ./certs/"
        echo "[✓] Generated development/staging certificate in ./certs"
    fi
fi

# 4. Compose Command Assembly
COMPOSE_FILES=("-f" "docker-compose.yml")
if [ "${MODE}" = "production" ]; then
    COMPOSE_FILES+=("-f" "docker-compose.prod.yml")
fi

BUILD_FLAG=""
if [ "${REBUILD}" = true ]; then
    BUILD_FLAG="--build"
fi

echo "[*] Launching containers via ${DOCKER_COMPOSE}..."
${DOCKER_COMPOSE} "${COMPOSE_FILES[@]}" up -d ${BUILD_FLAG}

# 5. Service Health Probe
echo "[*] Waiting for Nivara API service to become healthy..."
MAX_ATTEMPTS=30
ATTEMPT=0
HEALTHY=false

while [ $ATTEMPT -lt $MAX_ATTEMPTS ]; do
    ATTEMPT=$((ATTEMPT + 1))
    if curl -s -f http://localhost:8000/health >/dev/null 2>&1 || curl -s -f http://localhost/health >/dev/null 2>&1; then
        HEALTHY=true
        break
    fi
    sleep 2
done

if [ "${HEALTHY}" = true ]; then
    echo "[✓] Nivara services are online and reporting healthy!"
    echo ""
    echo "Access URLs:"
    echo "  • Financial Controller Dashboard: http://localhost:8501 (or http://localhost)"
    echo "  • REST API Documentation:        http://localhost:8000/docs (or http://localhost/docs)"
    echo "  • Observability Metrics:         http://localhost:8000/metrics"
    echo ""
    # 6. Run verification suite
    echo "[*] Executing end-to-end deployment verification test..."
    ${PYTHON_CMD} scripts/verify_deployment.py || true
else
    echo "[!] Timed out waiting for service healthcheck."
    echo "    Check logs via: ${DOCKER_COMPOSE} logs"
    exit 1
fi
