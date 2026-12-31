param([switch]$Zip)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
if (-not (Test-Path ".venv\Scripts\python.exe")) {
    throw "请先运行 setup-windows.ps1。"
}
& ".venv\Scripts\python.exe" -m pip install -r requirements-build.txt
if ($LASTEXITCODE -ne 0) { throw "安装打包依赖失败。" }
& ".venv\Scripts\python.exe" -m PyInstaller --noconfirm "tools\TIFViewer.spec"
if ($LASTEXITCODE -ne 0) { throw "打包失败。" }
if ($Zip) {
    & ".venv\Scripts\python.exe" "tools\package-windows.py"
    if ($LASTEXITCODE -ne 0) { throw "ZIP 压缩失败。" }
}
Write-Host "便携版位于 dist\TIFViewer\TIFViewer.exe"
