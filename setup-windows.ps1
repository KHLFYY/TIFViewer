$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if (-not (Test-Path ".venv\Scripts\python.exe")) {
    py -3.12 -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw "创建虚拟环境失败，需要 Python 3.12。" }
}
& ".venv\Scripts\python.exe" -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw "安装 Python 依赖失败。" }
$tool = Join-Path $PSScriptRoot ".tools\tiff\Library\bin\tiffcp.exe"
if (-not (Test-Path $tool)) {
    New-Item -ItemType Directory -Force ".tools" | Out-Null
    & ".venv\Scripts\python.exe" -c "import urllib.request,tarfile,io; b=urllib.request.urlopen('https://micro.mamba.pm/api/micromamba/win-64/latest').read(); t=tarfile.open(fileobj=io.BytesIO(b),mode='r:bz2'); t.extractall('.tools',filter='data')"
    if ($LASTEXITCODE -ne 0) { throw "下载 micromamba 失败。" }
    & ".tools\Library\bin\micromamba.exe" create -y -p "$PSScriptRoot\.tools\tiff" -c conda-forge libtiff=4.7.2 libdeflate=1.27 libjpeg-turbo=3.2.2 lerc=4.3.0 liblzma=5.8.5 libzlib=1.3.2 zstd=1.6.0
    if ($LASTEXITCODE -ne 0) { throw "安装 LibTIFF 失败。" }
}
if (-not (Test-Path $tool)) { throw "未找到 tiffcp.exe。" }
& ".venv\Scripts\python.exe" -m pip check
if ($LASTEXITCODE -ne 0) { throw "依赖检查失败。" }
Write-Host "环境准备完成。双击 启动 TIFViewer.cmd 启动。"
