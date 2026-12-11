# Starts ProductForge. Usage: .\start.ps1 [-Port 8000]
param([int]$Port = 8000)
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
& $venvPy -m pip install -q -r requirements.txt
if ($LASTEXITCODE -ne 0) { Write-Host "pip install failed (see above)." -ForegroundColor Red; exit 1 }
Write-Host "ProductForge on http://localhost:$Port  (demo password for demo users: productforge)"
& $venvPy -m uvicorn productforge.main:app --port $Port
