param([switch]$SkipTests)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
if (-not $SkipTests) {
    & ".venv\Scripts\python.exe" -m pytest -q tests
    if ($LASTEXITCODE -ne 0) { throw "测试失败。" }
}
& ".\tools\build-windows.ps1" -Zip
if ($LASTEXITCODE -ne 0) { throw "便携版构建失败。" }
& ".\tools\build-installer.ps1"
if ($LASTEXITCODE -ne 0) { throw "安装包构建失败。" }

& ".venv\Scripts\python.exe" "tools\prepare-release.py"
if ($LASTEXITCODE -ne 0) { throw "发布文件整理失败。" }