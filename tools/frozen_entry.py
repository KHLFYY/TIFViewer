import json
import os
from pathlib import Path
import sys
import tempfile
import time
import traceback


def self_test(sample, report):
    from PySide6.QtWidgets import QApplication
    import tifviewer.main as viewer

    result = {"ok": False}
    try:
        app = QApplication([])
        window = viewer.MainWindow()
        window.show()
        errors = []
        viewer.QMessageBox.critical = lambda *args: errors.append(str(args[-1]))
        window.load_file(str(Path(sample).resolve()))
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            app.processEvents()
            item = window.image_view.image_item
            if item and item._cache is not None:
                break
            time.sleep(.01)
        else:
            raise RuntimeError("Viewport rendering timed out")
        result["render"] = True
        result["icons"] = not window.pdf_action.icon().isNull()
        window.image_view.show_actual_size()
        with tempfile.TemporaryDirectory(prefix="TIFViewer-test-") as directory:
            pdf = Path(directory) / "test.pdf"
            viewer.QFileDialog.getSaveFileName = lambda *args: (str(pdf), "PDF")
            viewer.QMessageBox.information = lambda *args: None
            window.convert_to_pdf()
            result["pdf"] = pdf.is_file() and pdf.stat().st_size > 0
            merged = Path(directory) / "merged.tif"
            worker = viewer.MergeWorker([str(Path(sample).resolve())] * 2, str(merged))
            worker.signals.merge_error.connect(errors.append)
            worker.run()
            result["merge"] = merged.is_file() and merged.stat().st_size > 0
            result["tiffcp"] = bool(viewer.find_tiffcp())
        window.close()
        result["errors"] = errors
        result["ok"] = all(result.get(k) for k in ("render", "icons", "pdf", "merge", "tiffcp")) and not errors
    except Exception:
        result["exception"] = traceback.format_exc()
    Path(report).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--self-test":
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        raise SystemExit(self_test(sys.argv[2], sys.argv[3]))
    from tifviewer.main import main
    main()
