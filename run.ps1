# ==============================================================================
# run.ps1 — Launch Quick Meaning Finder using the local D-drive environment
# ==============================================================================

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ProjectRoot

# Keep temp files inside this project folder
$env:TMP  = Join-Path $ProjectRoot ".cache\tmp"
$env:TEMP = Join-Path $ProjectRoot ".cache\tmp"

& (Join-Path $ProjectRoot ".venv\Scripts\python.exe") -m src.main @args
