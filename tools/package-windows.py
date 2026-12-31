"""Create a compressed portable archive from the Windows onedir build."""
import argparse
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

parser = argparse.ArgumentParser()
parser.add_argument("--output", type=Path)
args = parser.parse_args()
root = Path(__file__).resolve().parents[1] / "dist" / "TIFViewer"
if not (root / "TIFViewer.exe").is_file():
    raise SystemExit("Build dist/TIFViewer first.")
output = args.output or root.parent / "TIFViewer-portable.zip"
output.parent.mkdir(parents=True, exist_ok=True)
with ZipFile(output, "w", ZIP_DEFLATED, compresslevel=9) as archive:
    for file in sorted(root.rglob("*")):
        if file.is_file():
            archive.write(file, file.relative_to(root.parent))
with ZipFile(output) as archive:
    if archive.testzip() is not None:
        raise SystemExit("Archive verification failed.")
print(f"{output}: {output.stat().st_size / 1_000_000:.2f} MB")
