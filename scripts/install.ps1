<#
.SYNOPSIS
  Instalador local de Conciencia Platform (Windows / PowerShell).

.DESCRIPTION
  Perfil A (Local CLI / Quick Demo): crea un entorno virtual aislado, instala
  el paquete (extras opcionales) y ejecuta `conciencia setup --local`.

  - NO descarga ni ejecuta codigo remoto arbitrario.
  - NO modifica variables de entorno globales del sistema ni politicas de
    seguridad (ExecutionPolicy, PATH del usuario, etc.).
  - Idempotente: si el venv ya existe lo reutiliza; si el paquete ya esta
    instalado lo reinstala/actualiza.
  - Imprime cada comando antes de ejecutarlo (auditable).

.PARAMETER Source
  Directorio del paquete (por defecto: <repo>\backend) o 'git+https://...'.

.PARAMETER Extras
  Extras a instalar: '' (solo CLI), 'web', 'agents', 'all'.

.PARAMETER VenvPath
  Ruta del entorno virtual (por defecto: <repo>\.venv).

.PARAMETER SkipSetup
  No ejecutar `conciencia setup --local` al finalizar.

.EXAMPLE
  pwsh -File scripts\install.ps1
  pwsh -File scripts\install.ps1 -Extras all -VenvPath C:\conciencia\.venv
#>
[CmdletBinding()]
param(
    [string]$Source = "",
    [ValidateSet("", "dev", "web", "agents", "worker", "all")]
    [string]$Extras = "",
    [string]$VenvPath = "",
    [switch]$SkipSetup
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
if (-not $Source) { $Source = Join-Path $RepoRoot "backend" }
if (-not $VenvPath) { $VenvPath = Join-Path $RepoRoot ".venv" }

function Step([string]$Message) { Write-Host "==> $Message" -ForegroundColor Cyan }
function Run([string]$Exe, [string[]]$Arguments) {
    Write-Host "    $Exe $($Arguments -join ' ')"
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Fallo el comando: $Exe $($Arguments -join ' ') (exit $LASTEXITCODE)" }
}

Step "Verificando Python (>= 3.11)"
$python = $null
foreach ($candidate in @("py -3.11", "py -3", "python", "python3")) {
    $parts = $candidate.Split(" ")
    $cmd = Get-Command $parts[0] -ErrorAction SilentlyContinue
    if (-not $cmd) { continue }
    try {
        $ver = & $parts[0] @($parts[1..($parts.Length - 1)] + @("-c", "import sys; print('%d.%d' % sys.version_info[:2])")) 2>$null
        if ($LASTEXITCODE -eq 0 -and [version]$ver -ge [version]"3.11") { $python = $candidate; break }
    } catch { }
}
if (-not $python) { throw "No se encontro Python 3.11+. Instalalo desde python.org y reintenta." }
Write-Host "    Python: $python"

Step "Creando/reutilizando entorno virtual en $VenvPath"
if (-not (Test-Path (Join-Path $VenvPath "Scripts\python.exe"))) {
    $parts = $python.Split(" ")
    Run $parts[0] (@($parts[1..($parts.Length - 1)] + @("-m", "venv", $VenvPath)))
} else {
    Write-Host "    venv existente: se reutiliza"
}
$venvPython = Join-Path $VenvPath "Scripts\python.exe"

Step "Instalando conciencia-platform"
$target = $Source
if ($Extras) { $target = "$Source[$Extras]" }
Run $venvPython @("-m", "pip", "install", "--upgrade", "pip")
Run $venvPython @("-m", "pip", "install", $target)

$conciencia = Join-Path $VenvPath "Scripts\conciencia.exe"
if (-not (Test-Path $conciencia)) { throw "No se encontro el entry point: $conciencia" }

Step "Verificando entry point"
Run $conciencia @("--version")

if (-not $SkipSetup) {
    Step "Inicializando workspace local (setup --local)"
    Run $conciencia @("setup", "--local")
    Step "Diagnostico"
    Run $conciencia @("doctor")
}

Write-Host ""
Write-Host "Listo. Para usar conciencia en esta terminal:" -ForegroundColor Green
Write-Host "    & '$VenvPath\Scripts\Activate.ps1'"
Write-Host "    conciencia demo"
