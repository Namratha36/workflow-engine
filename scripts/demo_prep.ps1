$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$BackendDir = Join-Path $RepoRoot "backend"
$FrontendDir = Join-Path $RepoRoot "frontend"
$EnvPath = Join-Path $BackendDir ".env"

Write-Host "=== 1. Checking PostgreSQL 16 service ===" -ForegroundColor Cyan
$pgServices = Get-Service -Name "postgresql*" -ErrorAction SilentlyContinue
if (-not $pgServices) {
    Write-Host "WARNING: Could not query postgresql* service (may require elevated PowerShell or custom service name)." -ForegroundColor Yellow
} else {
    foreach ($svc in $pgServices) {
        if ($svc.Status -ne "Running") {
            Write-Host "Starting service $($svc.Name)..."
            try {
                Start-Service -Name $svc.Name
            } catch {
                Write-Host "ERROR: Could not start $($svc.Name). Re-run PowerShell as Administrator and run: Start-Service $($svc.Name)" -ForegroundColor Red
                exit 1
            }
        }
        Write-Host "  $($svc.Name): $($svc.Status)" -ForegroundColor Green
    }
}

Write-Host "`n=== 2. Checking backend/.env ===" -ForegroundColor Cyan
if (-not (Test-Path $EnvPath)) {
    throw "Missing $EnvPath. Copy backend\.env.example to backend\.env first."
}
$envMap = @{}
foreach ($line in Get-Content $EnvPath) {
    if ($line -match '^\s*#' -or $line -notmatch '=') { continue }
    $parts = $line -split '=', 2
    $envMap[$parts[0].Trim()] = $parts[1].Trim()
}
if (-not $envMap["PLATFORM_API_KEY"]) { throw "PLATFORM_API_KEY is missing in backend/.env" }
if (-not $envMap["JWT_SECRET"]) { throw "JWT_SECRET is missing in backend/.env" }
$aiMock = ($envMap["AI_MOCK"] -eq "true")
$hasGoogleKey = [bool]$envMap["GOOGLE_API_KEY"]
Write-Host "  PLATFORM_API_KEY: set"
Write-Host "  JWT_SECRET: set"
Write-Host "  AI_MOCK: $aiMock"
Write-Host "  GOOGLE_API_KEY: $(if ($hasGoogleKey) { 'non-empty' } else { 'empty' })"

Write-Host "`n=== 3. Running migrations & idempotent seed ===" -ForegroundColor Cyan
Push-Location $BackendDir
try {
    & .\.venv\Scripts\alembic.exe upgrade head
    if ($LASTEXITCODE -ne 0) { throw "alembic upgrade head failed" }
    & .\.venv\Scripts\python.exe seed.py
    if ($LASTEXITCODE -ne 0) { throw "seed.py failed" }
} finally {
    Pop-Location
}

Write-Host "`n=== 4. Ensuring backend (:8000) and frontend (:5173) are running ===" -ForegroundColor Cyan
$beUp = $false
try {
    $h = Invoke-RestMethod -Uri "http://127.0.0.1:8000/health" -TimeoutSec 2
    if ($h.status -eq "ok") { $beUp = $true }
} catch {}

if (-not $beUp) {
    Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$BackendDir'; .\.venv\Scripts\uvicorn.exe app.main:app --reload --host 127.0.0.1 --port 8000"
}

$feUp = $false
try {
    $h2 = Invoke-RestMethod -Uri "http://localhost:5173/api/health" -TimeoutSec 2
    if ($h2.status -eq "ok") { $feUp = $true }
} catch {}

if (-not $feUp) {
    Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$FrontendDir'; npm run dev -- --port 5173"
}

$deadline = (Get-Date).AddSeconds(30)
$beReady = $false
$feReady = $false
while ((Get-Date) -lt $deadline) {
    if (-not $beReady) {
        try {
            $r = Invoke-RestMethod -Uri "http://127.0.0.1:8000/health" -TimeoutSec 2
            if ($r.status -eq "ok") { $beReady = $true }
        } catch {}
    }
    if (-not $feReady) {
        try {
            $r2 = Invoke-RestMethod -Uri "http://localhost:5173/api/health" -TimeoutSec 2
            if ($r2.status -eq "ok") { $feReady = $true }
        } catch {}
    }
    if ($beReady -and $feReady) { break }
    Start-Sleep -Seconds 1
}

if (-not $beReady) { throw "Timed out waiting for http://127.0.0.1:8000/health" }
if (-not $feReady) { throw "Timed out waiting for http://localhost:5173/api/health" }
Write-Host "  Backend http://127.0.0.1:8000/health -> ok" -ForegroundColor Green
Write-Host "  Frontend http://localhost:5173/api/health -> ok" -ForegroundColor Green

Write-Host "`n=== 5. Cleaning rehearsal leftovers (demo-* tenants & Demo -* workflows) ===" -ForegroundColor Cyan
$platHeaders = @{ "X-Platform-Key" = $envMap["PLATFORM_API_KEY"] }
$tenants = Invoke-RestMethod -Uri "http://127.0.0.1:8000/platform/tenants" -Headers $platHeaders
$seedPwd = if ($envMap["SEED_PASSWORD"]) { $envMap["SEED_PASSWORD"] } else { "Passw0rd!demo" }

foreach ($t in $tenants) {
    if ($t.slug -like "demo-*") {
        Write-Host "  Deleting rehearsal tenant $($t.slug) ($($t.id))"
        Invoke-RestMethod -Method Delete -Uri "http://127.0.0.1:8000/platform/tenants/$($t.id)" -Headers $platHeaders | Out-Null
    } elseif ($t.slug -in @("acme", "globex")) {
        try {
            $login = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/auth/login" -ContentType "application/json" -Body (@{
                tenant_slug = $t.slug
                email = "admin@$($t.slug).test"
                password = $seedPwd
            } | ConvertTo-Json)
            $ah = @{ "Authorization" = "Bearer $($login.access_token)" }
            $wfs = Invoke-RestMethod -Uri "http://127.0.0.1:8000/workflows" -Headers $ah
            foreach ($wf in $wfs) {
                if ($wf.name -like "Demo -*") {
                    Write-Host "  Deleting rehearsal workflow '$($wf.name)' in $($t.slug)"
                    Invoke-RestMethod -Method Delete -Uri "http://127.0.0.1:8000/workflows/$($wf.id)" -Headers $ah | Out-Null
                }
            }
        } catch {
            Write-Host "  Skipped workflow cleanup for $($t.slug): $($_.Exception.Message)" -ForegroundColor Yellow
        }
    }
}

Write-Host "`n=== 6. AI Smoke Check ===" -ForegroundColor Cyan
if (-not $aiMock) {
    Push-Location $BackendDir
    try {
        & .\.venv\Scripts\python.exe scripts/ai_smoke.py
        if ($LASTEXITCODE -eq 0) {
            Write-Host "  AI Smoke: PASS" -ForegroundColor Green
        } else {
            Write-Host "  AI Smoke: FAIL. Fallback: set AI_MOCK=true in backend/.env and restart uvicorn." -ForegroundColor Yellow
        }
    } finally {
        Pop-Location
    }
} else {
    Write-Host "  AI_MOCK=true (deterministic FakeLLM active; skipping live LLM check)" -ForegroundColor Yellow
}

Write-Host "`n=== 7. Demo Checklist ===" -ForegroundColor Cyan
Write-Host "  Frontend URL : http://localhost:5173"
Write-Host "  Backend URL  : http://localhost:8000/docs"
Write-Host "  Platform Key : $($envMap['PLATFORM_API_KEY'])"
Write-Host "  Acme Admin   : slug=acme | admin@acme.test / $seedPwd"
Write-Host "  Acme Member  : slug=acme | alice@acme.test / $seedPwd"
Write-Host "  Globex Admin : slug=globex | admin@globex.test / $seedPwd"
Write-Host "  Demo Triggers: . .\scripts\demo_triggers.ps1"
