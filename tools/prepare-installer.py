"""Generate a conservative uninstaller manifest for the current onedir build."""
from pathlib import Path
import re

root = Path(__file__).resolve().parents[1]
app = root / "dist" / "TIFViewer"
if not (app / "TIFViewer.exe").is_file():
    raise SystemExit("Build the portable application first.")
build = root / "build" / "installer"
build.mkdir(parents=True, exist_ok=True)

def nsis_path(path):
    return str(path.relative_to(app)).replace("/", "\\").replace("$", "$$").replace('"', '$\\"')

files = sorted(p for p in app.rglob("*") if p.is_file())
dirs = sorted((p for p in app.rglob("*") if p.is_dir()),
              key=lambda p: (-len(p.parts), str(p)))
lines = [f'  Delete "$INSTDIR\\{nsis_path(p)}"' for p in files]
lines += [f'  RMDir "$INSTDIR\\{nsis_path(p)}"' for p in dirs]
(build / "uninstall-files.nsh").write_text("\n".join(lines) + "\n", encoding="utf-8-sig")
source = (root / "src" / "tifviewer" / "main.py").read_text(encoding="utf-8")
version = re.search(r'^APP_VERSION = "([0-9.]+)"', source, re.M).group(1)
(build / "version.nsh").write_text(f'!define APP_VERSION "{version}"\n', encoding="utf-8-sig")
print(f"Prepared {len(files)} files for uninstall, version {version}")

# NSIS Unicode license pages recognize UTF-16 with a BOM.
notice = ("TIFViewer 作者：Zhao Guihang/KHLFYY\n"
          "The Shop 是 MIT + NO CLAUDE 许可模板的原始署名。\n"
          "以下保留许可原文及版权声明。\n\n")
(build / "license.txt").write_text(notice + (root / "LICENSE").read_text(encoding="utf-8-sig"), encoding="utf-16")
