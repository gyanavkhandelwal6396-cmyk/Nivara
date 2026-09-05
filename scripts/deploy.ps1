# ==============================================================================
# Nivara Autonomous Corporate Financial Controller
# Production & Staging Deployment Automation Script (PowerShell)
# ==============================================================================

[CmdletBinding()]
param (
    [switch]$Prod,
    [switch]$Ssl,
    [switch]$Build,
    [switch]$Help
)

if ($Help) {
    Write-Host "Usage: .\scripts\deploy.ps1 [-Prod] [-Ssl] [-Build]"
    Write-Host ""
    Write-Host "Parameters:"
    Write-Host "  -Prod     Deploy using production override (docker-compose.prod.yml)"
    Write-Host "  -Ssl      Generate self-signed TLS certificates in ./certs if missing"
    Write-Host "  -Build    Force rebuild of Docker images"
    exit 0
}

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RootDir = Split-Path -Parent $ScriptDir
Set-Location $RootDir

Write-Host "================================================================================" -ForegroundColor Cyan
Write-Host "    Nivara Autonomous Corporate Financial Controller - Deployer               " -ForegroundColor Cyan
Write-Host "================================================================================" -ForegroundColor Cyan

# 1. Secret & Environment Generation
if (-not (Test-Path ".env")) {
    Write-Host "[*] .env file not found. Generating cryptographically strong secrets..." -ForegroundColor Yellow
    $envType = if ($Prod) { "production" } else { "development" }
    python scripts/generate_secrets.py --env $envType
} else {
    Write-Host "[✓] .env file detected." -ForegroundColor Green
}

# 2. SSL / TLS Certificate Preparation
if (-not (Test-Path "certs")) {
    New-Item -ItemType Directory -Path "certs" -Force | Out-Null
}

if ($Ssl -or $Prod) {
    if (-not (Test-Path "certs/nivara.crt") -or -not (Test-Path "certs/nivara.key")) {
        Write-Host "[*] Generating development/testing TLS certificates..." -ForegroundColor Yellow
        try {
            openssl req -x509 -nodes -days 365 -newkey rsa:2048 `
                -keyout certs/nivara.key `
                -out certs/nivara.crt `
                -subj "/C=IN/ST=Maharashtra/L=Mumbai/O=Nivara/OU=Engineering/CN=localhost" 2>$null
            Write-Host "[✓] Generated TLS certificates in ./certs" -ForegroundColor Green
        } catch {
            Write-Warning "OpenSSL command unavailable. Please place TLS certificates in ./certs manually."
        }
    }
}

# 3. Assemble Docker Compose Arguments
$ComposeArgs = @("compose", "-f", "docker-compose.yml")
if ($Prod) {
    $ComposeArgs += @("-f", "docker-compose.prod.yml")
}
$ComposeArgs += @("up", "-d")
if ($Build) {
    $ComposeArgs += @("--build")
}

Write-Host "[*] Launching containers: docker $($ComposeArgs -join ' ')" -ForegroundColor Cyan
& docker $ComposeArgs

# 4. Probe API Health
Write-Host "[*] Waiting for Nivara API service to become healthy..." -ForegroundColor Yellow
$MaxAttempts = 30
$Attempt = 0
$Healthy = $false

while ($Attempt -lt $MaxAttempts) {
    $Attempt++
    try {
        $resp = Invoke-RestMethod -Uri "http://localhost:8000/health" -TimeoutSec 3 -ErrorAction SilentlyContinue
        if ($resp.status -eq "healthy") {
            $Healthy = $true
            break
        }
    } catch {
        Start-Sleep -Seconds 2
    }
}

if ($Healthy) {
    Write-Host "[✓] Nivara services are online and reporting healthy!" -ForegroundColor Green
    Write-Host ""
    Write-Host "Access URLs:" -ForegroundColor Cyan
    Write-Host "  • Financial Controller Dashboard: http://localhost:8501" -ForegroundColor White
    Write-Host "  • REST API Documentation:        http://localhost:8000/docs" -ForegroundColor White
    Write-Host "  • Observability Metrics:         http://localhost:8000/metrics" -ForegroundColor White
    Write-Host ""
    Write-Host "[*] Running end-to-end verification..." -ForegroundColor Yellow
    python scripts/verify_deployment.py
} else {
    Write-Host "[!] Health check probe timed out. Inspect container logs with: docker compose logs" -ForegroundColor Red
}
