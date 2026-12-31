# Build with: python -m PyInstaller --noconfirm tools/TIFViewer.spec
from pathlib import Path
import sys
from PyInstaller.utils.hooks import copy_metadata

root = Path(SPECPATH).parent
site = Path(sys.prefix) / "Lib" / "site-packages"
tiff_bin = root / ".tools" / "tiff" / "Library" / "bin"
if not (tiff_bin / "tiffcp.exe").is_file():
    raise SystemExit("Run setup-windows.ps1 to install tiffcp first.")

datas = [(str(root / "src" / "tifviewer" / "assets"), "tifviewer/assets"),
         (str(root / "LICENSE"), "licenses/TIFViewer")]
datas += [(str(p), "tiff/bin") for p in tiff_bin.iterdir()
          if p.is_file() and (p.suffix.lower() == ".dll" or p.name.lower() == "tiffcp.exe")]
for package in ("PySide6", "shiboken6", "pyvips", "pyvips_binary"):
    datas += copy_metadata(package)
binaries = [(str(p), ".") for p in site.glob("libvips*.dll")]
a = Analysis([str(root / "tools" / "frozen_entry.py")],
             pathex=[str(root / "src")], binaries=binaries, datas=datas,
             hiddenimports=["_libvips"], excludes=["tkinter", "matplotlib", "numpy"])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="TIFViewer",
          debug=False, strip=False, upx=False, console=False)
collection = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="TIFViewer")
