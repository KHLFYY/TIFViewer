"""Collect the versioned Windows release artifacts and SHA-256 checksums."""
from pathlib import Path
import hashlib
import re
import shutil
from zipfile import ZipFile

root = Path(__file__).resolve().parents[1]
source = (root / "src/tifviewer/main.py").read_text(encoding="utf-8")
version = re.search(r'^APP_VERSION = "([0-9.]+)"', source, re.M).group(1)
dist = root / "dist"
out = dist / "release"
out.mkdir(parents=True, exist_ok=True)
artifacts = {
    dist / "TIFViewer-portable.zip": out / f"TIFViewer-{version}-portable.zip",
    dist / f"TIFViewer-{version}-Setup.exe": out / f"TIFViewer-{version}-Setup.exe",
}
for src, dest in artifacts.items():
    if not src.is_file():
        raise SystemExit(f"Missing artifact: {src}")
    shutil.copy2(src, dest)
with ZipFile(out / f"TIFViewer-{version}-portable.zip") as archive:
    assert archive.testzip() is None
    names = set(archive.namelist())
    assert "TIFViewer/TIFViewer.exe" in names
    assert "TIFViewer/_internal/licenses/THIRD_PARTY_NOTICES.md" in names
lines = []
for path in artifacts.values():
    digest = hashlib.file_digest(path.open("rb"), "sha256").hexdigest()
    lines.append(f"{digest}  {path.name}")
(out / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="ascii")
print(out)
print("\n".join(lines))
