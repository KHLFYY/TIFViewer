"""A lightweight print dialog with a one-page preview."""

from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import QColor, QPainter, QPageLayout, QPageSize
from PySide6.QtPrintSupport import QPrinter, QPrinterInfo
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel,
    QLineEdit, QMessageBox, QPushButton, QSpinBox, QComboBox, QVBoxLayout, QWidget,
)


PAPERS = [
    ("A0", QPageSize.PageSizeId.A0), ("A1", QPageSize.PageSizeId.A1),
    ("A2", QPageSize.PageSizeId.A2), ("A3", QPageSize.PageSizeId.A3),
    ("A4", QPageSize.PageSizeId.A4), ("A5", QPageSize.PageSizeId.A5),
    ("A6", QPageSize.PageSizeId.A6), ("Letter", QPageSize.PageSizeId.Letter),
    ("Legal", QPageSize.PageSizeId.Legal),
]


def is_virtual_printer(name):
    return any(word in name.casefold() for word in
               ("pdf", "xps", "onenote", "fax", "print to file", "文档写入器"))


def image_rect(paper, size_mm, width, height, fit):
    """Return the same physical placement for preview and output."""
    if not size_mm:
        ratio = min(paper.width() / width, paper.height() / height)
        w, h = width * ratio, height * ratio
    else:
        w, h = size_mm
        if fit:
            ratio = min(paper.width() / w, paper.height() / h)
            w, h = w * ratio, h * ratio
    return QRectF(paper.center().x() - w / 2, paper.center().y() - h / 2, w, h)


def layout_key(layout):
    r = layout.fullRect(QPageLayout.Unit.Millimeter)
    return round(r.width(), 2), round(r.height(), 2)


def printable_rect(layout):
    """Use device minimum margins and leave a small safety inset."""
    measured = QPageLayout(layout)
    measured.setUnits(QPageLayout.Unit.Millimeter)
    paper = measured.fullRect(QPageLayout.Unit.Millimeter)
    margins = measured.minimumMargins()
    left, top, right, bottom = (
        max(5.0, value + 1.0)
        for value in (margins.left(), margins.top(), margins.right(), margins.bottom())
    )
    area = paper.adjusted(left, top, -right, -bottom)
    if area.width() <= 0 or area.height() <= 0:
        raise RuntimeError("打印机可打印区域过小，请选择其他纸张或打印机。")
    return area


def render_job(printer, indexes, get_layout, get_info, get_image, fit, *, fit_printable=False):
    """Print one page at a time, changing driver settings only when needed."""
    if not indexes:
        return
    first = get_layout(indexes[0])

    def apply_layout(layout):
        if not printer.setPageSize(layout.pageSize()):
            raise RuntimeError("打印机不支持所选纸张，请选择其他纸张。")
        if not printer.setPageOrientation(layout.orientation()):
            raise RuntimeError("无法设置纸张方向。")

    apply_layout(first)
    printer.setFullPage(True)
    painter = QPainter()
    if not painter.begin(printer):
        raise RuntimeError("无法启动打印任务。")
    try:
        previous = layout_key(first)
        for number, index in enumerate(indexes):
            layout = get_layout(index)
            if number:
                key = layout_key(layout)
                if key != previous:
                    apply_layout(layout)
                if not printer.newPage():
                    raise RuntimeError("无法创建下一页，部分页面可能已打印。")
                previous = key
            image = get_image(index, None)
            size, _, width, height = get_info(index)
            w, h = layout_key(layout)
            paper = QRectF(0, 0, w, h)
            area = printable_rect(printer.pageLayout()) if fit_printable else paper
            target = image_rect(area, size, width, height, fit)
            painter.save()
            try:
                scale = printer.resolution() / 25.4
                painter.scale(scale, scale)
                painter.setClipRect(area)
                painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
                painter.drawImage(target, image)
            finally:
                painter.restore()
    finally:
        painter.end()


class PaperPreview(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumSize(360, 390)
        self.data = None

    def set_page(self, image, size, width, height, layout, fit, area):
        self.data = image, size, width, height, layout, fit, area
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#666970"))
        if not self.data:
            return
        image, size, width, height, layout, fit, area = self.data
        w, h = layout_key(layout)
        scale = min((self.width() - 36) / w, (self.height() - 36) / h)
        if scale <= 0:
            return
        p.translate((self.width() - w * scale) / 2, (self.height() - h * scale) / 2)
        p.scale(scale, scale)
        paper = QRectF(0, 0, w, h)
        p.fillRect(paper, Qt.GlobalColor.white)
        p.setClipRect(area)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        p.drawImage(image_rect(area, size, width, height, fit), image)


class PrintDialog(QDialog):
    def __init__(self, parent, count, current, selected, get_info, get_image,
                 document_name="TIFViewer"):
        super().__init__(parent)
        self.setWindowTitle("打印 TIF")
        self.resize(850, 620)
        self.count, self.current, self.selected = count, max(0, current), selected
        self.get_info, self.get_image = get_info, get_image
        self.document_name = document_name
        self.info_cache = {}
        self.preview_index = None
        self.preview_image = None
        self.printable_areas = {}
        self.indexes = []
        self.printer = QComboBox()
        for name in QPrinterInfo.availablePrinterNames():
            self.printer.addItem(name, name)
        if not self.printer.count():
            self.printer.addItem("未检测到打印机", None)
        default = QPrinterInfo.defaultPrinterName()
        if default and self.printer.findText(default) >= 0:
            self.printer.setCurrentIndex(self.printer.findText(default))
        self.paper = QComboBox()
        self.paper.addItem("按各页原始尺寸", None)
        for label, ident in PAPERS:
            self.paper.addItem(label, ident)
        self.paper.setCurrentIndex(self.paper.findText("A4"))
        self.orientation = QComboBox()
        self.orientation.addItems(["自动", "纵向", "横向"])
        self.scale = QComboBox()
        self.scale.addItems(["适合可打印区域", "原始尺寸"])
        self.duplex = QComboBox()
        for label, mode in (
            ("单面", QPrinter.DuplexMode.DuplexNone),
            ("双面（长边翻转）", QPrinter.DuplexMode.DuplexLongSide),
            ("双面（短边翻转）", QPrinter.DuplexMode.DuplexShortSide),
        ):
            self.duplex.addItem(label, mode)
        self._duplex_modes = {}
        self.scope = QComboBox()
        self.scope.addItems(["全部页面", "当前页", "选中页面", "指定页码"])
        self.scope.model().item(2).setEnabled(bool(selected))
        self.ranges = QLineEdit()
        self.ranges.setPlaceholderText("例如 1-3,5")
        self.copies = QSpinBox()
        self.copies.setRange(1, 999)
        self.dimensions = QLabel()
        self.preview = PaperPreview()
        self.previous = QPushButton("上一页")
        self.next = QPushButton("下一页")
        self.page_label = QLabel()
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        self.print_button = self.buttons.addButton("打印", QDialogButtonBox.ButtonRole.AcceptRole)
        self.buttons.rejected.connect(self.reject)
        self.print_button.clicked.connect(self._print)
        self.previous.clicked.connect(lambda: self._step(-1))
        self.next.clicked.connect(lambda: self._step(1))

        form = QFormLayout()
        for label, widget in [("打印机", self.printer), ("纸张", self.paper),
                              ("方向", self.orientation), ("缩放", self.scale),
                              ("单双面", self.duplex),
                              ("页面", self.scope), ("页码", self.ranges),
                              ("份数", self.copies), ("纸张尺寸", self.dimensions)]:
            form.addRow(label, widget)
        left = QVBoxLayout()
        left.addLayout(form)
        left.addStretch()
        nav = QHBoxLayout()
        nav.addWidget(self.previous)
        nav.addWidget(self.page_label)
        nav.addWidget(self.next)
        right = QVBoxLayout()
        right.addWidget(self.preview, 1)
        right.addLayout(nav)
        body = QHBoxLayout()
        body.addLayout(left, 0)
        body.addLayout(right, 1)
        outer = QVBoxLayout(self)
        outer.addLayout(body, 1)
        outer.addWidget(self.buttons)
        for widget in (self.printer, self.paper, self.orientation, self.scale, self.scope):
            widget.currentIndexChanged.connect(self._refresh)
        self.ranges.textChanged.connect(self._range_changed)
        self.printer.currentIndexChanged.connect(self._update_duplex_options)
        self._update_duplex_options()
        self._refresh()

    def _update_duplex_options(self, *args):
        name = self.printer.currentData()
        if name not in self._duplex_modes:
            info = QPrinterInfo.printerInfo(name) if name else None
            self._duplex_modes[name] = (
                set(info.supportedDuplexModes()) if info and not info.isNull() else set()
            )
        supported = self._duplex_modes[name]
        for index in (1, 2):
            mode = self.duplex.itemData(index)
            self.duplex.model().item(index).setEnabled(mode in supported)
        if self.duplex.currentIndex() and self.duplex.currentData() not in supported:
            self.duplex.setCurrentIndex(0)
        self.duplex.setToolTip(
            "双面选项取决于打印机驱动报告的支持情况。"
            if any(self.duplex.model().item(i).isEnabled() for i in (1, 2))
            else "当前打印机驱动未报告支持自动双面打印。"
        )

    def _range_changed(self, text):
        if text.strip() and self.scope.currentIndex() != 3:
            self.scope.setCurrentIndex(3)
        self._refresh()

    def _info(self, index):
        if index not in self.info_cache:
            self.info_cache[index] = self.get_info(index)
        return self.info_cache[index]

    def _indexes(self):
        scope = self.scope.currentIndex()
        if scope == 1:
            return [self.current]
        if scope == 2:
            return self.selected
        if scope == 3:
            result = []
            for part in self.ranges.text().split(","):
                parts = part.strip().split("-")
                if len(parts) not in (1, 2) or not all(p.strip().isdigit() for p in parts):
                    return []
                a, b = int(parts[0]), int(parts[-1])
                if not 1 <= a <= b <= self.count:
                    return []
                result.extend(range(a - 1, b))
            return list(dict.fromkeys(result))
        return list(range(self.count))

    def _layout(self, index):
        _, source_layout, width, height = self._info(index)
        layout = QPageLayout(source_layout)
        ident = self.paper.currentData()
        if ident is not None:
            layout.setPageSize(QPageSize(ident))
            layout.setOrientation(QPageLayout.Orientation.Landscape if width > height
                                  else QPageLayout.Orientation.Portrait)
        direction = self.orientation.currentIndex()
        if direction:
            layout.setOrientation(QPageLayout.Orientation.Portrait if direction == 1
                                  else QPageLayout.Orientation.Landscape)
        return layout

    def _printable_area(self, layout):
        name = self.printer.currentData()
        key = (name, layout_key(layout))
        if key not in self.printable_areas:
            device_layout = layout
            if name:
                device = QPrinter(QPrinter.PrinterMode.HighResolution)
                device.setPrinterName(name)
                if (device.isValid() and device.setPageSize(layout.pageSize())
                        and device.setPageOrientation(layout.orientation())):
                    device_layout = device.pageLayout()
            self.printable_areas[key] = printable_rect(device_layout)
        return self.printable_areas[key]

    def _refresh(self, *args):
        self.indexes = self._indexes()
        self.print_button.setEnabled(bool(self.indexes) and self.printer.currentData() is not None)
        if not self.indexes:
            self.page_label.setText("请输入有效页码")
            self.previous.setEnabled(False)
            self.next.setEnabled(False)
            return
        if self.preview_index not in self.indexes:
            self.preview_index = self.indexes[0]
        index = self.preview_index
        try:
            size, _, width, height = self._info(index)
            layout = self._layout(index)
            if self.preview_index != getattr(self, "_loaded_index", None):
                self.preview_image = self.get_image(index, 1200)
                self._loaded_index = index
            self.preview.set_page(self.preview_image, size, width, height, layout,
                                  self.scale.currentIndex() == 0, self._printable_area(layout))
            w, h = layout_key(layout)
            self.dimensions.setText(f"{w:g} × {h:g} mm")
            self.page_label.setText(f"第 {index + 1} 页")
            pos = self.indexes.index(index)
            self.previous.setEnabled(pos > 0)
            self.next.setEnabled(pos + 1 < len(self.indexes))
        except Exception as error:
            self.print_button.setEnabled(False)
            self.page_label.setText(str(error))

    def _step(self, delta):
        pos = self.indexes.index(self.preview_index) + delta
        if 0 <= pos < len(self.indexes):
            self.preview_index = self.indexes[pos]
            self._refresh()

    def _print(self):
        name = self.printer.currentData()
        if name is None:
            return
        try:
            printer = QPrinter(QPrinter.PrinterMode.HighResolution)
            printer.setPrinterName(name)
            printer.setDocName(self.document_name)
            if not printer.isValid():
                raise RuntimeError("打印机不可用。")
            printer.setDuplex(self.duplex.currentData())
            driver_copies = bool(name and printer.supportsMultipleCopies())
            printer.setCopyCount(self.copies.value() if driver_copies else 1)
            if driver_copies:
                printer.setCollateCopies(True)
            jobs = 1 if driver_copies else self.copies.value()
            for _ in range(jobs):
                render_job(printer, self.indexes, self._layout, self._info, self.get_image,
                           self.scale.currentIndex() == 0, fit_printable=True)
        except Exception as error:
            QMessageBox.critical(self, "打印失败", str(error))
            return
        self.accept()
