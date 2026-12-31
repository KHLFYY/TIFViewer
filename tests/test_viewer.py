import os
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pyvips
import pytest
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtGui import QMouseEvent
from PySide6.QtCore import Qt, QEvent, QPointF
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QStyleOptionGraphicsItem
from tifviewer.main import DrawingItem, MainWindow, MergeWorker, find_tiffcp
from tifviewer.print_support import physical_size_mm, page_layout, draw_print_page
from PySide6.QtPrintSupport import QPrinter
import re


ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "dwg"


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def wait_until(app, condition, timeout=30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.processEvents()
        if condition():
            return
        time.sleep(0.01)
    pytest.fail("Timed out waiting for background tasks")


@pytest.mark.parametrize("scale", [0.5, 0.1, 0.05])
def test_thin_line_survives_reduction(app, scale):
    source = QImage(1000, 1000, QImage.Format.Format_Grayscale8)
    source.fill(QColor("white"))
    painter = QPainter(source)
    painter.fillRect(3, 0, 1, 1000, QColor("black"))
    painter.end()
    item = DrawingItem(source)
    option = QStyleOptionGraphicsItem()
    option.exposedRect = QRectF(0, 0, 1000, 1000)
    output = QImage(round(1000 * scale), round(1000 * scale), QImage.Format.Format_RGB32)
    output.fill(QColor("white"))
    painter = QPainter(output)
    painter.scale(scale, scale)
    item.paint(painter, option)
    painter.end()
    assert min(output.pixelColor(x, 0).red() for x in range(output.width())) < 250


@pytest.mark.parametrize("rows,boundary,expected", [
    ([0], 3, [1, 2, 0, 3]),
    ([3], 0, [3, 0, 1, 2]),
    ([1, 2], 4, [0, 3, 1, 2]),
    ([0, 2], 3, [1, 0, 2, 3]),
])
def test_reorder_and_undo(app, rows, boundary, expected):
    window = MainWindow()
    window.pages = [{"filename": "sample.tif", "source_page": i} for i in range(4)]
    window.page_count = 4
    window.current_page = 0
    window._rebuild_page_items(0)
    window.load_page = lambda row: None
    window.load_thumbnails = lambda: None
    window.reorder_pages(rows, boundary)
    assert [p["source_page"] for p in window.pages] == expected
    window.undo_page_edit()
    assert [p["source_page"] for p in window.pages] == [0, 1, 2, 3]
    window.sequence_modified = False
    window.close()


def test_drop_boundaries(app):
    window = MainWindow()
    window.pages = [{"filename": "sample.tif", "source_page": i} for i in range(4)]
    window._rebuild_page_items(0)
    window.show()
    app.processEvents()
    view = window.page_list
    rect = view.visualItemRect(view.item(1))
    assert view._insertion_row(rect.topLeft()) == 1
    assert view._insertion_row(rect.bottomLeft()) == 2
    assert not view.isSelectionRectVisible()
    window.close()


def test_mouse_drag_reorders(app):
    window = MainWindow()
    window.pages = [{"filename": "sample.tif", "source_page": i} for i in range(4)]
    window.page_count = 4
    window.load_page = lambda row: None
    window.load_thumbnails = lambda: None
    window._rebuild_page_items(0)
    window.show()
    app.processEvents()
    view = window.page_list
    start = view.visualItemRect(view.item(0)).center()
    end = view.visualItemRect(view.item(2)).bottomLeft()
    QTest.mousePress(view.viewport(), Qt.MouseButton.LeftButton, pos=start)
    move = QMouseEvent(QEvent.Type.MouseMove, QPointF(end), QPointF(end),
                       Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton,
                       Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(view.viewport(), move)
    assert view._dragging
    QTest.mouseRelease(view.viewport(), Qt.MouseButton.LeftButton, pos=end)
    assert [p["source_page"] for p in window.pages] == [1, 2, 0, 3]
    window.sequence_modified = False
    window.close()


def test_local_bridge_inserts_and_undoes(app):
    window = MainWindow()
    window.pages = [{"filename": "existing.tif", "source_page": 0}]
    window.page_count = 1
    window.load_page = lambda row: None
    window.load_thumbnails = lambda: None
    window._rebuild_page_items(0)
    window._validate_page_references = lambda pages: pages
    window.show()
    app.processEvents()
    view = window.page_list
    point = view.viewport().mapToGlobal(view.visualItemRect(view.item(0)).topLeft())
    bridge = window.drag_bridge
    peer = {"port": bridge.server.serverPort(), "token": bridge.token}
    assert bridge._send(peer, "hover", point)
    wait_until(app, lambda: view._drop_row is not None, timeout=5)
    assert bridge._send(peer, "drop", point, [{"filename": "other.tif", "source_page": 2}])
    wait_until(app, lambda: len(window.pages) == 2, timeout=5)
    assert window.pages[0]["filename"] == "other.tif"
    window.undo_page_edit()
    assert len(window.pages) == 1
    window.sequence_modified = False
    window.close()


def test_print_physical_size_and_pdf(app, tmp_path):
    sample = SAMPLES / "dwg1.tif"
    if not sample.exists():
        pytest.skip("Local sample not present")
    size = physical_size_mm(sample, 0, 9933, 7016)
    assert size == pytest.approx((841.0, 594.0), abs=1.0)
    assert physical_size_mm(tmp_path / "missing.tif", 0, 100, 100) is None
    printer = QPrinter(QPrinter.PrinterMode.HighResolution)
    printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
    output = tmp_path / "a1.pdf"
    printer.setOutputFileName(str(output))
    assert printer.setPageLayout(page_layout(size, 9933, 7016))
    printer.setFullPage(True)
    painter = QPainter(printer)
    image = QImage(100, 70, QImage.Format.Format_RGB32)
    image.fill(QColor("white"))
    draw_print_page(printer, painter, image, size)
    painter.end()
    data = output.read_bytes()
    match = re.search(rb"/MediaBox\s*\[\s*0\s+0\s+([\d.]+)\s+([\d.]+)", data)
    assert match
    w, h = (float(v) * 25.4 / 72 for v in match.groups())
    assert (w, h) == pytest.approx((841, 594), abs=2)


def test_print_mixed_sizes(app, tmp_path, monkeypatch):
    import tifviewer.main as viewer
    paths = [tmp_path / "landscape.tif", tmp_path / "portrait.tif"]
    for path, (w, h) in zip(paths, [(420, 297), (297, 420)]):
        pyvips.Image.black(w, h).tiffsave(str(path), xres=2, yres=2, resunit="inch")
    output = tmp_path / "mixed.pdf"
    printer = QPrinter(QPrinter.PrinterMode.HighResolution)
    printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
    printer.setOutputFileName(str(output))
    original_dialog = viewer.QPrintDialog

    class AcceptedDialog:
        PrintDialogOption = original_dialog.PrintDialogOption
        DialogCode = original_dialog.DialogCode
        def __init__(self, *args): pass
        def setWindowTitle(self, *args): pass
        def setMinMax(self, *args): pass
        def setOption(self, *args): pass
        def exec(self): return self.DialogCode.Accepted

    monkeypatch.setattr(viewer, "QPrintDialog", AcceptedDialog)
    window = MainWindow()
    window.pages = [{"filename": str(p), "source_page": 0} for p in paths]
    window.current_page = 0
    def make_printer():
        printer.setPageLayout(window._print_page_info(0)[1])
        return printer
    monkeypatch.setattr(window, "_make_printer", make_printer)
    window.print_pages()
    boxes = re.findall(rb"/MediaBox\s*\[\s*0\s+0\s+([\d.]+)\s+([\d.]+)", output.read_bytes())
    assert len(boxes) == 2
    sizes = [(float(w) * 25.4 / 72, float(h) * 25.4 / 72) for w, h in boxes]
    assert sizes[0] == pytest.approx((210, 148.5), abs=2)
    assert sizes[1] == pytest.approx((148.5, 210), abs=2)
    window.close()


@pytest.mark.parametrize("name,pages", [
    ("dwg1.tif", 1), ("dwg2.tif", 2), ("dwg3.tif", 31),
])
def test_open_sample(app, name, pages):
    path = SAMPLES / name
    if not path.exists():
        pytest.skip("Local sample not present")
    window = MainWindow()
    window.show()
    window.load_file(str(path))
    wait_until(app, lambda: window.image_view.image_item is not None
               and window.thumbnail_completed + window.thumbnail_failed == pages)
    assert window.page_count == pages
    assert window.thumbnail_failed == 0
    window.image_view.show_actual_size()
    assert abs(window.image_view.transform().m11() - 1.0) < 1e-6
    window.image_view.fit_to_window()
    assert window.image_view.fit_mode
    if pages > 1:
        window.load_page(pages - 1)
        wait_until(app, lambda: not window.page_workers)
        assert window.current_page == pages - 1
    window.close()
    app.processEvents()


def test_merge_samples(app, tmp_path):
    paths = [SAMPLES / "dwg2.tif", SAMPLES / "dwg3.tif"]
    if not all(p.exists() for p in paths) or not find_tiffcp():
        pytest.skip("Local samples or TIFF tools not present")
    output = tmp_path / "merged.tif"
    results, errors = [], []
    worker = MergeWorker([str(p) for p in paths], str(output))
    worker.signals.merge_finished.connect(lambda *args: results.append(args))
    worker.signals.merge_error.connect(errors.append)
    worker.run()
    assert not errors
    assert results and results[0][1] == 33
    header = pyvips.Image.new_from_file(str(output))
    assert header.get("n-pages") == 33
    for out_index, source, source_index in [(0, paths[0], 0), (1, paths[0], 1),
                                            (2, paths[1], 0), (32, paths[1], 30)]:
        actual = pyvips.Image.new_from_file(str(output), page=out_index, n=1)
        expected = pyvips.Image.new_from_file(str(source), page=source_index, n=1)
        assert (actual.width, actual.height, actual.bands) == (expected.width, expected.height, expected.bands)
        assert bytes(actual.write_to_memory()) == bytes(expected.write_to_memory())


def test_save_mixed_page_references(app, tmp_path):
    paths = [SAMPLES / "dwg2.tif", SAMPLES / "dwg3.tif"]
    if not all(p.exists() for p in paths) or not find_tiffcp():
        pytest.skip("Local samples or TIFF tools not present")
    refs = [(paths[1], 1), (paths[0], 0), (paths[1], 1)]
    output = tmp_path / "mixed.tif"
    worker = MergeWorker([f"{path}|{page}" for path, page in refs],
                         str(output), expected_pages=len(refs))
    errors = []
    worker.signals.merge_error.connect(errors.append)
    worker.run()
    assert not errors
    assert pyvips.Image.new_from_file(str(output)).get("n-pages") == len(refs)
    for index, (path, page) in enumerate(refs):
        actual = pyvips.Image.new_from_file(str(output), page=index, n=1)
        expected = pyvips.Image.new_from_file(str(path), page=page, n=1)
        assert bytes(actual.write_to_memory()) == bytes(expected.write_to_memory())
