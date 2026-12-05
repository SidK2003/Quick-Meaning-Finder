# ==============================================================================
# setup.ps1 — Sets up the Python environment strictly inside this folder
# (Nothing is cached or installed onto the C: drive / user AppData.)
# ==============================================================================

$ErrorActionPreference = "Stop"

# Move to the project root folder (one level up from /scripts)
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

Write-Host "=== Quick Meaning Finder: Environment Setup ===" -ForegroundColor Cyan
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
$env:PIP_USER      = "0"
$env:TMP           = Join-Path $ProjectRoot ".cache\tmp"
$env:TEMP          = Join-Path $ProjectRoot ".cache\tmp"

function Test-ValidPython {
    param([string]$ExePath)
    if (-not $ExePath -or -not (Test-Path -LiteralPath $ExePath -PathType Leaf -ErrorAction SilentlyContinue)) {
        return $false
    }
    # Ignore Windows Store App Execution Alias stub
    if ($ExePath -like "*\Microsoft\WindowsApps\*") {
        return $false
    }
    try {
        $verOut = & $ExePath -c "import sys, tkinter; print(f'{sys.version_info[0]}.{sys.version_info[1]}')" 2>$null
        if ($LASTEXITCODE -ne 0 -or -not $verOut) {
            return $false
        }
        $parts = $verOut.Trim().Split(".")
        $major = [int]$parts[0]
        $minor = [int]$parts[1]
        return ($major -eq 3 -and $minor -ge 10)
    } catch {
        return $false
    }
}

# 3. Locate Python cleanly (prefer Python 3.11, fallback to any Python 3.10+)
$PythonCandidates = New-Object System.Collections.Generic.List[string]

function Add-LauncherPython([string]$Version) {
    if ($PyLauncher) {
        try {
            $candidate = & $PyLauncher.Source $Version -c "import sys; print(sys.executable)" 2>$null
            if ($LASTEXITCODE -eq 0 -and $candidate) {
                $PythonCandidates.Add($candidate.Trim())
            }
        } catch {
            # An unavailable launcher version must allow the next candidate.
        }
    }
}

$PyLauncher = Get-Command py -ErrorAction SilentlyContinue
Add-LauncherPython "-3.11"

$PythonCandidates.Add("$env:LOCALAPPDATA\Programs\Python\Python311\python.exe")
$PythonCandidates.Add("C:\Python311\python.exe")
$PythonCandidates.Add("C:\Program Files\Python311\python.exe")
$PythonCandidates.Add("D:\Python311\python.exe")

Add-LauncherPython "-3"

$PythonOnPath = Get-Command python -ErrorAction SilentlyContinue
if ($PythonOnPath) {
    $PythonCandidates.Add($PythonOnPath.Source)
}

$PythonExe = $null
foreach ($Candidate in $PythonCandidates) {
    if (Test-ValidPython -ExePath $Candidate) {
        $PythonExe = $Candidate
        break
    }
}

if (-not $PythonExe) {
    Write-Host ""
    Write-Host "[ERROR] Could not find Python 3.10+ (Python 3.11 recommended) with tkinter support." -ForegroundColor Red
    Write-Host "Please install Python 3.11 from https://www.python.org/downloads/windows/ and re-run." -ForegroundColor Yellow
    exit 1
}

Write-Host "Using Python: $PythonExe" -ForegroundColor Green
& $PythonExe --version

# 4. Create the virtual environment strictly inside .\.venv
$VenvPath = Join-Path $ProjectRoot ".venv"
$VenvPython = Join-Path $VenvPath "Scripts\python.exe"

if (-not (Test-ValidPython $VenvPython) -or -not (Test-Path (Join-Path $VenvPath "Scripts/pythonw.exe"))) {
    if (Test-Path -LiteralPath $VenvPath) {
        $backup = Join-Path $ProjectRoot (".cache/venv-backup-" + [guid]::NewGuid())
        Write-Host "Preserving the unusable environment at $backup"
        Move-Item -LiteralPath $VenvPath -Destination $backup -ErrorAction Stop
    }
    Write-Host "Creating virtual environment in .\.venv ..." -ForegroundColor Yellow
    & $PythonExe -m venv $VenvPath
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} else {
    Write-Host "Virtual environment already exists at .\.venv" -ForegroundColor Green
}

# 5. Install minimal dependencies using local project cache only
Write-Host "Installing lightweight requirements into .\.venv ..." -ForegroundColor Yellow
& $VenvPython -m pip install --upgrade pip --cache-dir $env:PIP_CACHE_DIR
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

& $VenvPython -m pip install -r (Join-Path $ProjectRoot "requirements.txt") --cache-dir $env:PIP_CACHE_DIR
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host ""
Write-Host "Environment setup complete! All packages & caches stayed inside:" -ForegroundColor Green
Write-Host "  $ProjectRoot"
