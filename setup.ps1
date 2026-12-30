# Windows PowerShell wrapper: finds Python 3 and runs setup.py.
# Easiest: run setup.bat (it bypasses the PowerShell execution policy).
# Or from PowerShell:
#   powershell -ExecutionPolicy Bypass -File setup.ps1

$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot

function Test-Python([string]$Exe, [string[]]$Prefix) {
    if (-not (Get-Command $Exe -ErrorAction SilentlyContinue)) { return $false }
    try {
        & $Exe @Prefix --version *> $null
        return ($LASTEXITCODE -eq 0)
    } catch {
        return $false
    }
}

$setup = Join-Path $PSScriptRoot "setup.py"
if (Test-Python "py" @("-3")) {
    & py -3 $setup @args
} elseif (Test-Python "python" @()) {
    & python $setup @args
} elseif (Test-Python "python3" @()) {
    & python3 $setup @args
} else {
    Write-Host "missing python - install Python 3.10+ from https://www.python.org/downloads/ and tick 'Add python.exe to PATH'." -ForegroundColor Red
    exit 1
}
exit $LASTEXITCODE
