# Build with: python -m PyInstaller --noconfirm tools/TIFViewer.spec
from pathlib import Path
import sys
import pefile
from PyInstaller.utils.hooks import copy_metadata

root = Path(SPECPATH).parent
site = Path(sys.prefix) / "Lib" / "site-packages"
tiff_bin = root / ".tools" / "tiff" / "Library" / "bin"
if not (tiff_bin / "tiffcp.exe").is_file():
    raise SystemExit("Run setup-windows.ps1 to install tiffcp first.")


def tiff_runtime_files():
    """Include tiffcp and the DLLs it actually imports, including transitive imports."""
    available = {p.name.lower(): p for p in tiff_bin.glob("*.dll")}
    pending = [tiff_bin / "tiffcp.exe"]
    found = {}
    while pending:
        path = pending.pop()
        name = path.name.lower()
        if name in found:
            continue
        found[name] = path
        pe = pefile.PE(str(path), fast_load=True)
        pe.parse_data_directories(directories=[
            pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"],
            pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_DELAY_IMPORT"],
        ])
        for entry in (*getattr(pe, "DIRECTORY_ENTRY_IMPORT", ()),
                      *getattr(pe, "DIRECTORY_ENTRY_DELAY_IMPORT", ())):
            dependency = entry.dll.decode("ascii").lower()
            # Windows 10/11 provides the API sets and the Universal CRT.
            if dependency.startswith(("api-ms-", "ext-ms-")) or dependency == "ucrtbase.dll":
                continue
            if dependency in available:
                pending.append(available[dependency])
        pe.close()
    return list(found.values())


datas = [(str(root / "src" / "tifviewer" / "assets"), "tifviewer/assets"),
         (str(root / "LICENSE"), "licenses/TIFViewer"),
         (str(root / "THIRD_PARTY_NOTICES.md"), "licenses"),
         (str(root / "third_party" / "licenses"), "licenses/third_party")]
qt_sbom = site / "pyside6_essentials-6.12.1.dist-info" / "sboms" / "pyside6-essentials-6.12.1.spdx.json"
if not qt_sbom.is_file():
    raise SystemExit("Missing Qt Essentials SBOM for the pinned PySide6 version.")
datas.append((str(qt_sbom), "licenses/qt"))
datas += [(str(p), "tiff/bin") for p in tiff_runtime_files()]
for package in ("PySide6", "shiboken6", "pyvips", "pyvips_binary"):
    datas += copy_metadata(package)
binaries = [(str(p), ".") for p in site.glob("libvips*.dll")]
a = Analysis([str(root / "tools" / "frozen_entry.py")],
             pathex=[str(root / "src")], binaries=binaries, datas=datas,
             hiddenimports=["_libvips"], excludes=["tkinter", "matplotlib", "numpy"])

# The application uses raster Qt Widgets, SVG icons and QPrintSupport. Qt's
# QML/Quick, PDF *viewer* and software OpenGL runtime are not used.
unused_qt = ("qt6qml", "qt6quick", "qt6opengl", "qt6pdf", "qt6virtualkeyboard", "opengl32sw")
plugins = {"platforms/qwindows.dll", "platforms/qoffscreen.dll",
           "imageformats/qico.dll", "imageformats/qsvg.dll",
           "iconengines/qsvgicon.dll", "styles/qmodernwindowsstyle.dll"}


def keep_binary(entry):
    dest = entry[0].replace("\\", "/").lower()
    name = dest.rsplit("/", 1)[-1]
    if dest.startswith("pyside6/") and name.startswith(unused_qt):
        return False
    if dest.startswith("pyside6/plugins/"):
        return dest.removeprefix("pyside6/plugins/") in plugins
    return True


a.binaries = [entry for entry in a.binaries if keep_binary(entry)]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="TIFViewer",
          debug=False, strip=False, upx=False, console=False,
          version=str(root / "tools" / "windows-version.txt"),
          icon=str(root / "src" / "tifviewer" / "assets" / "branding" / "app.ico"))
collection = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="TIFViewer")
