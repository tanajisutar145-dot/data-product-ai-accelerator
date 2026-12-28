# Starts ProductForge. Usage: .\start.ps1 [-Port 8000]
param([int]$Port = 8000, [switch]$Warehouses, [switch]$Demo, [switch]$Live)   # -Warehouses also installs the Snowflake and Databricks drivers
Set-Location $PSScriptRoot

function Find-Python {
    # Try the py launcher, then python/python3, and skip the Microsoft Store stub (it prints a hint and fails).
    foreach ($c in @(@('py', '-3'), @('python'), @('python3'))) {
        $cmd = Get-Command $c[0] -ErrorAction SilentlyContinue
        if (-not $cmd) { continue }
        $extra = @($c | Select-Object -Skip 1)
        $v = & $cmd.Source @extra -c "import sys; print(sys.version_info[0])" 2>$null
        if ($LASTEXITCODE -eq 0 -and $v -eq '3') { return ,@($cmd.Source) + $extra }
    }
    foreach ($p in (Get-ChildItem "$env:LOCALAPPDATA\Programs\Python\Python3*\python.exe" -ErrorAction SilentlyContinue)) { return ,@($p.FullName) }
    return $null
}

$venvPy = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path $venvPy)) {
    $py = Find-Python
    if (-not $py) { Write-Host "Python 3 was not found. Install it from python.org, then run this again." -ForegroundColor Red; exit 1 }
    Write-Host "Creating .venv with $($py -join ' ') ..."
    $exe = $py[0]; $args2 = @($py | Select-Object -Skip 1) + @('-m', 'venv', '.venv')
    & $exe @args2
    if (-not (Test-Path $venvPy)) { Write-Host "Could not create the virtual environment." -ForegroundColor Red; exit 1 }
}
& $venvPy -m pip install -q --disable-pip-version-check -r requirements.txt
if ($LASTEXITCODE -ne 0) { Write-Host "pip install failed (see above)." -ForegroundColor Red; exit 1 }
if ($Warehouses) {
    & $venvPy -m pip install -q -r requirements-warehouses.txt
    if ($LASTEXITCODE -ne 0) { Write-Host "Could not install the warehouse drivers (see above)." -ForegroundColor Red; exit 1 }
}
# Port check. If an older ProductForge is still running on the port, stop it. If something else owns the port, use the next free one.
function Get-PortOwner([int]$p) {
    $c = Get-NetTCPConnection -LocalPort $p -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $c) { return $null }
    $proc = Get-CimInstance Win32_Process -Filter "ProcessId=$($c.OwningProcess)" -ErrorAction SilentlyContinue
    return [pscustomobject]@{ Id = $c.OwningProcess; Cmd = "$($proc.CommandLine)" }
}
$owner = Get-PortOwner $Port
if ($owner -and $owner.Cmd -match 'productforge\.main') {
    Write-Host "An earlier ProductForge (process $($owner.Id)) is still running on port $Port. Stopping it." -ForegroundColor Yellow
    Stop-Process -Id $owner.Id -Force -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 2
    $owner = Get-PortOwner $Port
}
while ($owner) {
    Write-Host "Port $Port is used by another program (process $($owner.Id)). Trying $($Port + 1)." -ForegroundColor Yellow
    $Port++
    if ($Port -gt 8100) { Write-Host "No free port found between 8000 and 8100." -ForegroundColor Red; exit 1 }
    $owner = Get-PortOwner $Port
}
# Demo mode is the default once a demo state is saved: the app runs on a throwaway copy of it. -Live starts on the data folder instead.
if ($Demo -or (-not $Live -and (Test-Path (Join-Path $PSScriptRoot 'demo\state\saved\productforge.db')))) {
    $master = Join-Path $PSScriptRoot 'demo\state\saved'
    $run = Join-Path $PSScriptRoot 'demo\state\run'
    if (-not (Test-Path (Join-Path $master 'productforge.db'))) { Write-Host "No saved demo state yet. Start without -Demo and use 'Save as demo state'." -ForegroundColor Red; exit 1 }
    if (Test-Path $run) { Remove-Item -LiteralPath $run -Recurse -Force -ErrorAction Stop }
    Copy-Item -LiteralPath $master -Destination $run -Recurse -ErrorAction Stop
    $env:PRODUCTFORGE_DATA = $run
    $env:PRODUCTFORGE_DEMO_SESSION = '1'
    Write-Host "DEMO SESSION: changes are temporary; nothing is sent to Databricks or GitHub." -ForegroundColor Cyan
} else {
    Remove-Item Env:PRODUCTFORGE_DEMO_SESSION -ErrorAction SilentlyContinue
    if ($env:PRODUCTFORGE_DATA -like '*demo-run' -or $env:PRODUCTFORGE_DATA -like '*demo\state\run') { Remove-Item Env:PRODUCTFORGE_DATA }
}
Write-Host "ProductForge on http://localhost:$Port  (demo password for demo users: demo)"
& $venvPy -m uvicorn productforge.main:app --port $Port
