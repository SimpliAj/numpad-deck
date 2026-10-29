# Builds dist\NumpadDeck\NumpadDeck.exe and, if Inno Setup is installed, the installer in installer\Output.
#   powershell -ExecutionPolicy Bypass -File build.ps1
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

$vendor = 'build\vendor'
$release = 'https://github.com/oblitum/Interception/releases/download/v1.0.1/Interception.zip'
if (-not (Test-Path "$vendor\interception.dll")) {
    New-Item -ItemType Directory -Force $vendor | Out-Null
    Invoke-WebRequest -Uri $release -OutFile "$vendor\Interception.zip"
    Expand-Archive "$vendor\Interception.zip" -DestinationPath "$vendor\zip" -Force
    Copy-Item "$vendor\zip\Interception\library\x64\interception.dll" $vendor
    Copy-Item "$vendor\zip\Interception\command line installer\install-interception.exe" $vendor
    Copy-Item "$vendor\zip\Interception\licenses\non-commercial-usage\LGPL 3.0.txt" "$vendor\Interception-LICENSE.txt"
}

python -m pip install --quiet -r requirements.txt pyinstaller
python -m PyInstaller --noconfirm --clean --windowed --name NumpadDeck `
    --icon numpad_deck\web\numpad.ico `
    --add-data "numpad_deck\web;numpad_deck\web" `
    --add-binary "$vendor\interception.dll;." `
    --hidden-import zeroconf._utils.ipaddress --hidden-import zeroconf._handlers.answers `
    --collect-submodules pycaw --collect-submodules comtypes `
    run.pyw
if ($LASTEXITCODE) { throw 'PyInstaller failed' }

$iscc = 'C:\Program Files (x86)\Inno Setup 6\ISCC.exe'
if (Test-Path $iscc) {
    & $iscc installer\numpad-deck.iss
    if ($LASTEXITCODE) { throw 'Inno Setup failed' }
} else {
    Write-Host 'Inno Setup not found: skipped the installer, dist\NumpadDeck is ready.'
}
