<#
.SYNOPSIS
  Quickstart Docker local de Conciencia (HTTP, sin TLS, secretos generados).

.DESCRIPTION
  Genera un SECRET_KEY aleatorio (si no hay uno en .env), levanta
  docker-compose.quickstart.yml y muestra las URLs.
  No requiere certificados TLS ni credenciales externas.
#>
[CmdletBinding()]
param([switch]$NoBuild)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

$envFile = Join-Path $RepoRoot ".env"
$hasSecret = $false
if (Test-Path $envFile) {
    $hasSecret = (Select-String -Path $envFile -Pattern '^SECRET_KEY=.+' -Quiet)
}
if (-not $hasSecret) {
    $secret = & python -c "import secrets; print(secrets.token_urlsafe(32))" 2>$null
    if (-not $secret) { throw "Se necesita Python para generar el SECRET_KEY (o agrega SECRET_KEY=<random> a .env)." }
    Add-Content -Path $envFile -Value "SECRET_KEY=$secret" -Encoding utf8
    Write-Host "==> SECRET_KEY aleatorio agregado a .env" -ForegroundColor Cyan
}

$argsList = @("-f", "docker-compose.quickstart.yml", "up", "-d")
if (-not $NoBuild) { $argsList += "--build" }
Write-Host "    docker compose $($argsList -join ' ')"
& docker compose @argsList
if ($LASTEXITCODE -ne 0) { throw "docker compose fallo (exit $LASTEXITCODE)" }

Write-Host ""
Write-Host "Conciencia arriba:" -ForegroundColor Green
Write-Host "  Frontend: http://localhost:8080"
Write-Host "  API docs: http://localhost:8000/docs"
