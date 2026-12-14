param(
    [string]$Python = "python",
    [string]$OutputDirectory = "dist"
)

$ErrorActionPreference = "Stop"
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    New-Item -ItemType Directory -Force -Path .cache/pyinstaller, .cache/tmp | Out-Null
    $env:PYINSTALLER_CONFIG_DIR = Join-Path $PWD '.cache/pyinstaller'
    $env:TEMP = Join-Path $PWD '.cache/tmp'
    $env:TMP = $env:TEMP

    & $Python -m scripts.prepare_dictionary
    if ($LASTEXITCODE -ne 0) { throw "Could not prepare the offline dictionary." }
    $DictionaryAssets = Join-Path $PWD 'assets/wordnet'

    & $Python -m scripts.prepare_engines
    if ($LASTEXITCODE -ne 0) { throw "Could not prepare the offline CPU and Vulkan engines." }
    $Engines = & $Python -c 'from scripts.prepare_engines import BUNDLE; print(BUNDLE)'

    $IconArtwork = Join-Path $PWD 'assets/app_icon1.png'
    $Icon = Join-Path $env:PYINSTALLER_CONFIG_DIR 'QuickMeaningFinder.ico'
    & $Python -c 'import sys; from src.app_icon import load_app_icon; load_app_icon().save(sys.argv[1])' $Icon
    if ($LASTEXITCODE -ne 0) { throw "Could not create the application icon." }

    & $Python -m PyInstaller --noconfirm --clean --onefile --windowed `
        --name installQMF --icon $Icon --paths . `
        --add-data "$DictionaryAssets;assets/wordnet" `
        --add-data "$Engines;assets" `
        --add-data "$IconArtwork;assets" `
        --hidden-import pystray._win32 `
        --specpath .cache/pyinstaller --workpath .cache/pyinstaller/build `
        --distpath $OutputDirectory scripts/windows_app.py
    if ($LASTEXITCODE -ne 0) { throw "The Windows executable build failed." }
} finally {
    Pop-Location
}
