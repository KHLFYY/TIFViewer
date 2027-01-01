import os
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pyvips
import pytest
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QRectF, QSettings
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtGui import QMouseEvent
from PySide6.QtCore import Qt, QEvent, QPointF
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QStyleOptionGraphicsItem
from tifviewer.main import DrawingItem, MainWindow, MergeWorker, find_tiffcp
from tifviewer.print_support import physical_size_mm, page_layout
from PySide6.QtPrintSupport import QPrinter
import re


ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "LOCAL" / "dwg"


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


def test_window_state_is_restored(app, tmp_path):
    settings = QSettings(str(tmp_path / "window.ini"), QSettings.Format.IniFormat)
    first = MainWindow(window_settings=settings)
    first.show_with_saved_state()
    app.processEvents()
    assert first.isMaximized()
    first.showNormal()
    first.resize(700, 500)
    app.processEvents()
    size = first.size()
    first.close()

    second = MainWindow(window_settings=settings)
    second.show_with_saved_state()
    app.processEvents()
    assert not second.isMaximized()
    assert second.size() == size
    second.showMaximized()
    app.processEvents()
    second.close()

    third = MainWindow(window_settings=settings)
    third.show_with_saved_state()
    app.processEvents()
    assert third.isMaximized()
    third.close()


@pytest.mark.parametrize("dpr", [1, 2])
@pytest.mark.parametrize("zoom, smooth", [(0.5, True), (0.99, True),
                                          (1.0, False), (1.5, False), (4.0, False)])
def test_image_smoothing_uses_logical_zoom(app, dpr, zoom, smooth):
    from tifviewer.region_view import image_smoothing_enabled
    canvas = QImage(40, 40, QImage.Format.Format_RGB32)
    canvas.setDevicePixelRatio(dpr)
    painter = QPainter(canvas)
    painter.scale(zoom, zoom)
    assert image_smoothing_enabled(painter) is smooth
    painter.end()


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
    image = QImage(100, 70, QImage.Format.Format_RGB32)
    image.fill(QColor("white"))
    from tifviewer.print_dialog import render_job
    layout = page_layout(size, 9933, 7016)
    render_job(printer, [0], lambda i: layout,
               lambda i: (size, layout, 9933, 7016), lambda i, edge: image, True)
    data = output.read_bytes()
    match = re.search(rb"/MediaBox\s*\[\s*0\s+0\s+([\d.]+)\s+([\d.]+)", data)
    assert match
    w, h = (float(v) * 25.4 / 72 for v in match.groups())
    assert (w, h) == pytest.approx((841, 594), abs=2)


def test_print_mixed_sizes(app, tmp_path):
    from tifviewer.print_dialog import render_job
    paths = [tmp_path / "landscape.tif", tmp_path / "portrait.tif"]
    for path, (w, h) in zip(paths, [(420, 297), (297, 420)]):
        pyvips.Image.black(w, h).tiffsave(str(path), xres=2, yres=2, resunit="inch")
    output = tmp_path / "mixed.pdf"
    printer = QPrinter(QPrinter.PrinterMode.HighResolution)
    printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
    printer.setOutputFileName(str(output))
    window = MainWindow()
    window.pages = [{"filename": str(p), "source_page": 0} for p in paths]
    render_job(printer, [0, 1], lambda i: window._print_page_info(i)[1],
               window._print_page_info, window._print_image, True)
    boxes = re.findall(rb"/MediaBox\s*\[\s*0\s+0\s+([\d.]+)\s+([\d.]+)", output.read_bytes())
    assert len(boxes) == 2
    sizes = [(float(w) * 25.4 / 72, float(h) * 25.4 / 72) for w, h in boxes]
    assert sizes[0] == pytest.approx((210, 148.5), abs=2)
    assert sizes[1] == pytest.approx((148.5, 210), abs=2)
    window.close()


def test_print_dialog_controls(app):
    from tifviewer.print_dialog import PrintDialog, layout_key
    from tifviewer.print_support import page_layout
    image = QImage(120, 180, QImage.Format.Format_RGB32)
    image.fill(QColor("white"))
    info = lambda i: ((210, 297), page_layout((210, 297), 120, 180), 120, 180)
    dialog = PrintDialog(None, 31, 0, [1, 3], info, lambda i, edge: image)
    assert len(dialog.indexes) == 31
    assert dialog.paper.currentText() == "A4"
    assert dialog.scale.currentText() == "适合可打印区域"
    assert dialog.ranges.isEnabled()
    QTest.keyClicks(dialog.ranges, "1-3,5")
    assert dialog.scope.currentIndex() == 3
    assert dialog.indexes == [0, 1, 2, 4]
    dialog.ranges.clear()
    dialog.scope.setCurrentIndex(0)
    dialog.paper.setCurrentIndex(4)  # A3
    dialog.orientation.setCurrentIndex(2)
    assert layout_key(dialog._layout(0)) == (420.0, 297.0)
    dialog.scope.setCurrentIndex(2)
    assert dialog.indexes == [1, 3]
    dialog.next.click()
    assert dialog.preview_index == 3
    dialog.scope.setCurrentIndex(3)
    dialog.ranges.setText("1-3,5")
    assert dialog.indexes == [0, 1, 2, 4]
    dialog.ranges.setText("0-99")
    assert not dialog.print_button.isEnabled()
    dialog.close()


def test_printable_area_respects_margins(app):
    from PySide6.QtCore import QMarginsF
    from PySide6.QtGui import QPageLayout, QPageSize
    from tifviewer.print_dialog import printable_rect, image_rect
    layout = QPageLayout(QPageSize(QPageSize.PageSizeId.A4),
                         QPageLayout.Orientation.Landscape, QMarginsF(),
                         QPageLayout.Unit.Millimeter, QMarginsF(8, 2, 12, 6))
    area = printable_rect(layout)
    assert (area.left(), area.top(), area.right(), area.bottom()) == pytest.approx(
        (9, 5, 284, 203))
    target = image_rect(area, (420, 297), 420, 297, True)
    assert area.contains(target)
    assert target.center() == area.center()
    assert target.width() / target.height() == pytest.approx(420 / 297)


def test_print_fit_leaves_border_on_a4(app, tmp_path):
    from PySide6.QtCore import QSize
    from PySide6.QtPdf import QPdfDocument
    from tifviewer.print_dialog import render_job
    layout = page_layout((297, 210), 420, 297)
    image = QImage(420, 297, QImage.Format.Format_RGB32)
    image.fill(QColor("black"))
    output = tmp_path / "fit.pdf"
    printer = QPrinter(QPrinter.PrinterMode.HighResolution)
    printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
    printer.setOutputFileName(str(output))
    render_job(printer, [0], lambda i: layout,
               lambda i: ((420, 297), layout, 420, 297),
               lambda i, edge: image, True, fit_printable=True)
    del printer
    document = QPdfDocument()
    document.load(str(output))
    rendered = document.render(0, QSize(842, 596))
    assert not rendered.isNull()
    assert rendered.pixelColor(421, 2).alpha() == 0
    assert rendered.pixelColor(2, 298).alpha() == 0
    assert rendered.pixelColor(421, 298).lightness() < 20
    assert rendered.pixelColor(421, 16).lightness() < 20
    document.close()


def test_print_dialog_lists_virtual_printers(app, monkeypatch):
    import tifviewer.print_dialog as printing
    class Printers:
        @staticmethod
        def availablePrinterNames():
            return ["Office Printer", "Adobe PDF", "Microsoft Print to PDF"]
        @staticmethod
        def defaultPrinterName():
            return "Adobe PDF"
        @staticmethod
        def printerInfo(name):
            return None
    monkeypatch.setattr(printing, "QPrinterInfo", Printers)
    monkeypatch.setattr(printing.PrintDialog, "_printable_area",
                        lambda self, layout: printing.printable_rect(layout))
    image = QImage(120, 180, QImage.Format.Format_RGB32)
    image.fill(QColor("white"))
    info = lambda i: ((210, 297), page_layout((210, 297), 120, 180), 120, 180)
    dialog = printing.PrintDialog(None, 1, 0, [], info, lambda i, edge: image)
    assert dialog.printer.count() == 3
    assert dialog.printer.currentData() == "Adobe PDF"
    dialog.close()


def test_duplex_selection_is_sent_to_driver(app, monkeypatch):
    import tifviewer.print_dialog as printing
    real_printer = QPrinter
    class Info:
        def isNull(self):
            return False
        def supportedDuplexModes(self):
            return [real_printer.DuplexMode.DuplexNone,
                    real_printer.DuplexMode.DuplexLongSide,
                    real_printer.DuplexMode.DuplexShortSide]
    class Printers:
        @staticmethod
        def availablePrinterNames():
            return ["Duplex Printer", "Simplex Printer"]
        @staticmethod
        def defaultPrinterName():
            return "Duplex Printer"
        @staticmethod
        def printerInfo(name):
            return Info() if name == "Duplex Printer" else None
    sent = []
    class Printer:
        DuplexMode = real_printer.DuplexMode
        PrinterMode = real_printer.PrinterMode
        def __init__(self, mode):
            pass
        def setPrinterName(self, name):
            pass
        def setDocName(self, name):
            pass
        def isValid(self):
            return True
        def setDuplex(self, mode):
            sent.append(mode)
        def supportsMultipleCopies(self):
            return False
        def setCopyCount(self, count):
            pass
    monkeypatch.setattr(printing, "QPrinterInfo", Printers)
    monkeypatch.setattr(printing.PrintDialog, "_printable_area",
                        lambda self, layout: printing.printable_rect(layout))
    image = QImage(120, 180, QImage.Format.Format_RGB32)
    info = lambda i: ((210, 297), page_layout((210, 297), 120, 180), 120, 180)
    dialog = printing.PrintDialog(None, 1, 0, [], info, lambda i, edge: image)
    dialog.duplex.setCurrentIndex(2)
    dialog.printer.setCurrentIndex(1)
    assert dialog.duplex.currentIndex() == 0
    assert not dialog.duplex.model().item(1).isEnabled()
    dialog.printer.setCurrentIndex(0)
    dialog.duplex.setCurrentIndex(2)
    dialog.copies.setValue(2)
    jobs = []
    monkeypatch.setattr(printing, "QPrinter", Printer)
    monkeypatch.setattr(printing, "render_job", lambda *args, **kwargs: jobs.append(args[1]))
    dialog._print()
    assert sent == [real_printer.DuplexMode.DuplexShortSide]
    assert len(jobs) == 2


def test_direct_pdf_uses_source_name(app, tmp_path, monkeypatch):
    import tifviewer.main as viewer
    from tifviewer.print_dialog import is_virtual_printer
    source = tmp_path / "drawing.tif"
    pyvips.Image.black(420, 594).tiffsave(str(source), xres=2, yres=2, resunit="inch")
    output = tmp_path / "drawing.pdf"
    seen = []
    def save_dialog(parent, title, suggested, filters):
        seen.append(suggested)
        return str(output), filters
    monkeypatch.setattr(viewer.QFileDialog, "getSaveFileName", save_dialog)
    monkeypatch.setattr(viewer.QMessageBox, "critical",
                        lambda *args: pytest.fail(str(args[-1])))
    window = MainWindow()
    window.current_file = str(source)
    window.pages = [{"filename": str(source), "source_page": 0}] * 2
    window.convert_to_pdf()
    assert seen == [str(output)]
    assert len(re.findall(rb"/Type\s*/Page\b", output.read_bytes())) == 2
    assert is_virtual_printer("Adobe PDF")
    assert is_virtual_printer("Microsoft Print to PDF")
    assert not is_virtual_printer("Brother DCP-1618W Printer")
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

def test_toolbar_layout_and_shortcuts(app):
    from PySide6.QtWidgets import QToolBar
    window = MainWindow()
    toolbar = window.findChild(QToolBar)
    actions = toolbar.actions()
    assert ["|" if action.isSeparator() else action.text() for action in actions] == [
        "打开", "保存", "|", "打印", "转PDF", "合并", "|",
        "复制", "粘贴", "删除", "撤销", "|", "适应窗口", "100%",
    ]
    assert all(not action.icon().isNull() for action in actions if not action.isSeparator())
    assert toolbar.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonTextUnderIcon
    assert window.fit_action.shortcut().toString() == "Ctrl+0"
    assert window.pdf_action.shortcut().toString() == "Ctrl+Shift+P"
    assert window.page_list.objectName() == "pageList"
    window.close()

def test_about_menu(app, monkeypatch):
    from tifviewer.main import APP_VERSION, LAST_UPDATED, QMessageBox
    window = MainWindow()
    assert [a.text() for a in window.menuBar().actions()] == ["文件", "编辑", "视图", "关于"]
    calls = []
    monkeypatch.setattr(QMessageBox, "about", lambda *args: calls.append(args))
    window.about_action.trigger()
    assert len(calls) == 1
    assert APP_VERSION in calls[0][2] and LAST_UPDATED in calls[0][2]
    assert "Zhao Guihang/KHLFYY" in calls[0][2]
    window.close()

def test_cancelled_page_loader(app, monkeypatch):
    from threading import Event
    from tifviewer.main import PageLoader
    cancelled = Event()
    cancelled.set()
    worker = PageLoader("unused.tif", 0, 42, cancelled)
    results = []
    worker.signals.page_cancelled.connect(results.append)
    worker.run()
    assert results == [42]


def test_thumbnail_queue_drains_on_errors(app):
    window = MainWindow()
    window.pages = [{"filename": "missing-test-file.tif", "source_page": i} for i in range(8)]
    window.page_count = len(window.pages)
    window._rebuild_page_items()
    window.load_thumbnails()
    assert len(window.thumbnail_workers) <= 2
    wait_until(app, lambda: window.thumbnail_failed == len(window.pages))
    assert not window.thumbnail_workers
    assert not window._thumbnail_pending
    window.close()

def test_region_render_and_zoom(app, tmp_path):
    import pyvips
    from tifviewer.region_view import RegionDrawingItem
    xy = pyvips.Image.xyz(2000, 1200)
    image = (xy[0] != 900).cast("uchar")
    path = tmp_path / "line.tif"
    (image * 255).cast("uchar").tiffsave(str(path))
    window = MainWindow()
    window.show()
    window.load_file(str(path))
    wait_until(app, lambda: isinstance(window.image_view.image_item, RegionDrawingItem)
               and window.image_view.image_item._cache is not None)
    item = window.image_view.image_item
    assert item._cache.width() < 2000
    assert min(item._cache.pixelColor(x, item._cache.height() // 2).red()
               for x in range(item._cache.width())) < 250
    window.image_view.show_actual_size()
    wait_until(app, lambda: item._cache_key[2] == item._cache_key[4]
               and item._cache_key[3] == item._cache_key[5])
    window.image_view.fit_to_window()
    window.close()

def test_rapid_page_switch_and_zoom(app):
    path = SAMPLES / "dwg3.tif"
    if not path.exists():
        pytest.skip("Local sample not present")
    window = MainWindow()
    window.show()
    window.load_file(str(path))
    wait_until(app, lambda: window.image_view.image_item is not None)
    for row in [3, 12, 1, 30, 7, 20, 4]:
        window.load_page(row)
        app.processEvents()
    wait_until(app, lambda: not window.page_workers and window.image_view.image_item
               and window.image_view.image_item._cache is not None)
    assert window.current_page == 4
    item = window.image_view.image_item
    window.image_view.show_actual_size()
    wait_until(app, lambda: item._cache_key[2] == item._cache_key[4])
    window.image_view.fit_to_window()
    wait_until(app, lambda: item._cache_key[2] > item._cache_key[4])
    window.close()

def test_pan_reuses_overscan_cache(app, tmp_path):
    import pyvips
    from PySide6.QtCore import QPointF, QRectF
    path = tmp_path / "pan.tif"
    (pyvips.Image.black(5000, 4000) + 255).cast("uchar").tiffsave(str(path))
    window = MainWindow()
    window.show()
    window.load_file(str(path))
    wait_until(app, lambda: window.image_view.image_item is not None)
    view = window.image_view
    item = view.image_item
    view.show_actual_size()
    view.centerOn(QPointF(2500, 2000))
    view.viewport().update()
    def ready():
        key = item._cache_key
        visible = view.mapToScene(view.viewport().rect()).boundingRect()
        return (key is not None and key[4] == key[2] and item._worker is None
                and QRectF(*key[:4]).contains(visible))
    wait_until(app, ready)
    key = item._cache_key
    visible = view.mapToScene(view.viewport().rect()).boundingRect()
    cached = QRectF(*key[:4])
    assert cached.contains(visible)
    assert cached.width() > visible.width() * 1.3
    view.centerOn(QPointF(2530, 2020))
    view.viewport().repaint()
    for _ in range(10):
        app.processEvents()
    assert item._cache_key == key
    frame = view.viewport().grab().toImage()
    for x, y in [(10, 10), (frame.width() - 10, 10),
                 (10, frame.height() - 10), (frame.width() - 10, frame.height() - 10)]:
        assert frame.pixelColor(x, y).red() > 240
    view.centerOn(QPointF(3400, 2600))
    view.viewport().update()
    wait_until(app, lambda: item._cache_key != key)
    window.close()

def test_branding_and_empty_logo(app, tmp_path):
    import pyvips
    from tifviewer.main import application_icon
    icon = application_icon()
    assert not icon.isNull()
    assert (32, 32) in [(s.width(), s.height()) for s in icon.availableSizes()]
    window = MainWindow()
    window.show()
    app.processEvents()
    view = window.image_view
    assert view.empty_logo.isVisible()
    window.resize(1000, 700)
    app.processEvents()
    assert view.empty_logo.geometry().right() < view.viewport().width()
    assert view.empty_logo.geometry().bottom() < view.viewport().height()
    path = tmp_path / "logo-test.tif"
    (pyvips.Image.black(200, 100) + 255).cast("uchar").tiffsave(str(path))
    window.load_file(str(path))
    wait_until(app, lambda: view.image_item is not None)
    assert view.empty_logo.isHidden()
    view.clear_image()
    assert view.empty_logo.isVisible()
    window.close()

def test_empty_logo_opens_file_dialog(app, monkeypatch):
    import tifviewer.main as viewer
    calls = []
    monkeypatch.setattr(viewer.QFileDialog, "getOpenFileName",
                        lambda *args: (calls.append(args) or ("", "")))
    window = MainWindow()
    window.show()
    app.processEvents()
    QTest.mouseClick(window.image_view.empty_logo, Qt.MouseButton.LeftButton)
    assert len(calls) == 1
    window.close()
