# Tests DropFlow, builds the Windows app and installer, and collects them in the release folder.
# Use -InstallerOnly to package an app that is already built.
param([switch]$InstallerOnly)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$Version = '4.1.0'
$Python = '.venv\Scripts\python.exe'
function Check($Text) { if ($LASTEXITCODE) { throw $Text } }

$ISCC = @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe") |
    Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $ISCC) { throw 'Inno Setup 6 is needed for the installer. Get it from https://jrsoftware.org/isdl.php and run this again.' }

if ($InstallerOnly) {
    if (-not (Test-Path dist\DropFlow\DropFlow.exe)) { throw 'The app is not built yet. Run build-release.bat instead.' }
} else {
if (-not (Test-Path $Python)) {
    if (Get-Command py -ErrorAction SilentlyContinue) { py -3.12 -m venv .venv } else { python -m venv .venv }
    Check 'Could not create the Python environment. Install Python 3.12 from python.org.'
}
Write-Host '1/5 Installing libraries'
& $Python -m pip install --disable-pip-version-check -q -r requirements.txt pyinstaller pywin32; Check 'Could not install the libraries'
Write-Host '2/5 Running the tests'
& $Python -m unittest discover -s tests; Check 'Tests failed'
Write-Host '3/5 Building the app'
& $Python -m PyInstaller --noconfirm --clean --log-level WARN --distpath dist --workpath build DropFlow.spec; Check 'Building the app failed'
Copy-Item LICENSE, README.md, THIRD_PARTY_NOTICES.txt dist\DropFlow\
Copy-Item licenses dist\DropFlow\ -Recurse -Force
}
Write-Host '4/5 Checking the built app'
$Test = Start-Process dist\DropFlow\DropFlow.exe -ArgumentList '--selftest' -Wait -PassThru
if (Test-Path "$env:APPDATA\DropFlow\selftest.log") { Get-Content "$env:APPDATA\DropFlow\selftest.log" -Encoding UTF8 }
if ($Test.ExitCode) { throw 'The built app failed its self-test' }
Write-Host '5/5 Building the installer and portable ZIP'
if (Test-Path release) { Remove-Item release -Recurse -Force }
New-Item release -ItemType Directory | Out-Null
# Windows limits paths to 260 characters, so package from a short temporary folder.
$Temp = Join-Path $env:TEMP 'DropFlow-pack'
$App = Join-Path $Temp 'DropFlow'
$Setup = Join-Path $Temp "DropFlow-Setup-$Version.exe"
if (Test-Path $Temp) { Remove-Item $Temp -Recurse -Force }
New-Item $Temp -ItemType Directory | Out-Null
Copy-Item dist\DropFlow $Temp -Recurse
$ErrorActionPreference = 'Continue'  # let the compiler print errors without stopping PowerShell
$Output = & $ISCC "/O$Temp" "/DAppSource=$App" installer\DropFlow-Setup.iss 2>&1 | ForEach-Object { "$_" }
$Code = $LASTEXITCODE
$ErrorActionPreference = 'Stop'
if ($Code -ne 0 -or -not (Test-Path $Setup)) {
    $Output | Select-Object -Last 15 | ForEach-Object { Write-Host "   $_" }
    throw "Building the installer failed (code $Code). The compiler messages are above."
}
Copy-Item $Setup release\
Compress-Archive -Path $App -DestinationPath "release\DropFlow-$Version-Windows-Portable.zip"
Remove-Item $Temp -Recurse -Force -ErrorAction SilentlyContinue
Copy-Item RELEASE-NOTES.md release\
try {
    # The GPL asks for FFmpeg's source to be available next to the copy we ship.
    $ProgressPreference = 'SilentlyContinue'
    Invoke-WebRequest https://ffmpeg.org/releases/ffmpeg-7.1.tar.xz -OutFile release\ffmpeg-7.1.tar.xz -UseBasicParsing
} catch { Write-Warning 'FFmpeg source was not downloaded. Get ffmpeg-7.1.tar.xz from ffmpeg.org and add it to the GitHub release.' }
Get-ChildItem release -File | Where-Object Name -ne 'RELEASE-NOTES.md' | ForEach-Object {
    "$((Get-FileHash $_.FullName -Algorithm SHA256).Hash.ToLower())  $($_.Name)"
} | Set-Content release\SHA256SUMS.txt -Encoding ascii
Write-Host "`nDone. Everything to upload is in the release folder." -ForegroundColor Green
