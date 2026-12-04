# ==============================================================================
# setup.ps1 — Sets up the Python 3.11 environment strictly inside this folder
# (Nothing is cached or installed onto the C: drive.)
# ==============================================================================

$ErrorActionPreference = "Stop"

# Move to the project root folder (one level up from /scripts)
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

Write-Host "=== Quick Meaning Finder: Phase 0 Setup ===" -ForegroundColor Cyan
Write-Host "Project folder: $ProjectRoot"

# 1. Create local folders inside this project so nothing touches C:\
$Folders = @(
    ".cache\pip",
    ".cache\tmp",
    "runtime\llama",
    "models",
    "data",
    "src"
)
foreach ($Folder in $Folders) {
    $FullPath = Join-Path $ProjectRoot $Folder
    if (-not (Test-Path $FullPath)) {
        New-Item -ItemType Directory -Path $FullPath -Force | Out-Null
    }
}

# 2. Force pip and Windows temp folders to use .\.cache\ inside this project
$env:PIP_CACHE_DIR = Join-Path $ProjectRoot ".cache\pip"
$env:TMP           = Join-Path $ProjectRoot ".cache\tmp"
$env:TEMP          = Join-Path $ProjectRoot ".cache\tmp"

# 3. Locate Python 3.11 cleanly
$Python311Candidates = @(
    "$env:LOCALAPPDATA\Programs\Python\Python311\python.exe",
    "C:\Python311\python.exe"
)

$PythonExe = $null
foreach ($Candidate in $Python311Candidates) {
    if (Test-Path $Candidate) {
        $PythonExe = $Candidate
        break
    }
}

if (-not $PythonExe) {
    # Fallback to Windows py launcher if installed
    $PyLauncher = Get-Command py -ErrorAction SilentlyContinue
    if ($PyLauncher) {
        $PythonExe = (& py -3.11 -c "import sys; print(sys.executable)" 2>$null)
    }
}

if (-not $PythonExe -or -not (Test-Path $PythonExe)) {
    Write-Error "Could not find Python 3.11. Please install Python 3.11 or verify its path."
    exit 1
}

Write-Host "Using Python: $PythonExe" -ForegroundColor Green
& $PythonExe --version

# 4. Create the virtual environment strictly inside .\.venv
$VenvPath = Join-Path $ProjectRoot ".venv"
$VenvPython = Join-Path $VenvPath "Scripts\python.exe"

if (-not (Test-Path $VenvPython)) {
    Write-Host "Creating virtual environment in .\.venv ..." -ForegroundColor Yellow
    & $PythonExe -m venv $VenvPath
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} else {
    Write-Host "Virtual environment already exists at .\.venv" -ForegroundColor Green
}

# 5. Upgrade pip and install minimal dependencies using local D: cache only
Write-Host "Installing lightweight requirements into .\.venv ..." -ForegroundColor Yellow
& $VenvPython -m pip install --upgrade pip --cache-dir $env:PIP_CACHE_DIR
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

& $VenvPython -m pip install -r (Join-Path $ProjectRoot "requirements.txt") --cache-dir $env:PIP_CACHE_DIR
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host ""
Write-Host "Environment setup complete! All packages & caches stayed inside:" -ForegroundColor Green
Write-Host "  $ProjectRoot"
Write-Host ""
Write-Host "Next step: download llama-server (CUDA) + the lightweight LLM:" -ForegroundColor Cyan
Write-Host "  .\.venv\Scripts\python.exe .\scripts\download_llm.py"
