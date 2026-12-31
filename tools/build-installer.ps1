$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root
$app = Join-Path $root "dist\TIFViewer"
if (-not (Test-Path (Join-Path $app "TIFViewer.exe"))) { throw "请先构建便携版。" }
$nsisRoot = Join-Path $root ".tools\nsis\nsis-3.11"
$compiler = Join-Path $nsisRoot "Bin\makensis.exe"
if (-not (Test-Path $compiler)) {
    $zip = Join-Path $root ".tools\nsis-3.11.zip"
    $expected = "C7D27F780DDB6CFFB4730138CD1591E841F4B7EDB155856901CDF5F214394FA1"
    if (-not (Test-Path $zip)) {
        Invoke-WebRequest "https://github.com/tauri-apps/binary-releases/releases/download/nsis-3.11/nsis-3.11.zip" -OutFile $zip
    }
    if ((Get-FileHash $zip -Algorithm SHA256).Hash -ne $expected) { throw "NSIS 校验失败。" }
    Expand-Archive -LiteralPath $zip -DestinationPath (Join-Path $root ".tools\nsis") -Force
}
if (-not (Test-Path $compiler)) { throw "找不到 NSIS 编译器。" }
& ".venv\Scripts\python.exe" "tools\prepare-installer.py"
if ($LASTEXITCODE -ne 0) { throw "生成卸载清单失败。" }
$build = Join-Path $root "build\installer"
$version = [regex]::Match((Get-Content "src\tifviewer\main.py" -Raw), 'APP_VERSION = "([0-9.]+)"').Groups[1].Value
$output = Join-Path $root "dist\TIFViewer-$version-Setup.exe"
$icon = Join-Path $root "src\tifviewer\assets\branding\app.ico"
$previous = $env:NSISDIR
try {
    $env:NSISDIR = $nsisRoot
    & $compiler "/V2" "/DAPP_DIR=$app" "/DOUT_FILE=$output" "/DBUILD_DIR=$build" "/DICON_FILE=$icon" "/DLICENSE_FILE=$build\license.txt" "tools\installer.nsi"
    if ($LASTEXITCODE -ne 0) { throw "安装包编译失败。" }
} finally { $env:NSISDIR = $previous }
Write-Host "安装包：$output"
