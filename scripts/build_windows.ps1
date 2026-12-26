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

    $IconArtwork = Join-Path $PWD 'assets/new symbol.png'
    $Icon = Join-Path $env:PYINSTALLER_CONFIG_DIR 'TxtSense.ico'
    & $Python -c 'import sys; from src.app_icon import load_app_icon; load_app_icon().save(sys.argv[1])' $Icon
    if ($LASTEXITCODE -ne 0) { throw "Could not create the application icon." }

    $AppName = & $Python -c 'from src.branding import APP_NAME; print(APP_NAME)'
    if ($LASTEXITCODE -ne 0) { throw "Could not determine app name." }
    $Installer = "install$AppName"
    $Version = & $Python -c 'from src import __version__; print(__version__)'
    if ($LASTEXITCODE -ne 0) { throw "Could not determine app version." }
    $VersionParts = (($Version -split '-')[0] -replace '\.', ',') + ',0'
    $VersionFile = Join-Path $PWD '.cache/pyinstaller/version.txt'
    @"
VSVersionInfo(
  ffi=FixedFileInfo(filevers=($VersionParts), prodvers=($VersionParts),
                    mask=63, flags=0, OS=0x40004, fileType=1, subtype=0, date=(0, 0)),
  kids=[StringFileInfo([StringTable('040904b0', [
    StringStruct('ProductName', '$AppName'),
    StringStruct('FileDescription', '$AppName'),
    StringStruct('ProductVersion', '$Version'),
    StringStruct('FileVersion', '$Version')
  ])]), VarFileInfo([VarStruct('Translation', [1033, 1200])])])
"@ | Set-Content -LiteralPath $VersionFile -Encoding ASCII

    & $Python -m PyInstaller --noconfirm --clean --onefile --windowed `
        --name $Installer --version-file $VersionFile --icon $Icon --paths . `
        --add-data "$DictionaryAssets;assets/wordnet" `
        --add-data "$Engines;assets" `
        --add-data "$IconArtwork;assets" `
        --add-data "$PWD/assets/actions/*.png;assets/actions" `
        --hidden-import pystray._win32 `
        --specpath .cache/pyinstaller --workpath .cache/pyinstaller/build `
        --distpath $OutputDirectory scripts/windows_app.py
    if ($LASTEXITCODE -ne 0) { throw "The Windows executable build failed." }
    # Keep existing latest/download/installQMF.exe links usable.
    Copy-Item -LiteralPath (Join-Path $OutputDirectory "$Installer.exe") -Destination (Join-Path $OutputDirectory 'installQMF.exe') -Force
} finally {
    Pop-Location
}
