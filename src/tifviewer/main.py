
import sys
import os
import shutil
import subprocess
import uuid
import json
import math
from collections import deque
from threading import Event
from pathlib import Path

import pyvips

if __package__:
    from .drag_bridge import PageDragBridge
    from .print_support import physical_size_mm, page_layout
    from .print_dialog import PrintDialog, render_job
    from .ui_style import APP_STYLE, toolbar_icon, application_icon, logo_pixmap
    from .region_view import RegionDrawingItem, image_smoothing_enabled
else:
    from drag_bridge import PageDragBridge
    from print_support import physical_size_mm, page_layout
    from print_dialog import PrintDialog, render_job
    from ui_style import APP_STYLE, toolbar_icon, application_icon, logo_pixmap
    from region_view import RegionDrawingItem, image_smoothing_enabled

APP_VERSION = "1.3"
LAST_UPDATED = "2027-01-01"


def find_tiffcp():
    """Find the project-local Windows TIFF tools or a system installation."""
    if getattr(sys, "frozen", False):
        bundled = Path(sys._MEIPASS) / "tiff" / "bin" / "tiffcp.exe"
        if bundled.is_file():
            return str(bundled)
    project_root = Path(__file__).resolve().parents[2]
    local_tool = project_root / ".tools" / "tiff" / "Library" / "bin" / "tiffcp.exe"
    if local_tool.is_file():
        return str(local_tool)
    return shutil.which("tiffcp")

from PySide6.QtCore import (
    Qt,
    QObject,
    Signal,
    QRunnable,
    QThreadPool,
    QSize,
    QMimeData,
    QRectF,
    QPoint,
    QTimer,
    QEventLoop,
    QSettings,
)
from PySide6.QtGui import (
    QAction,
    QImage,
    QPainter,
    QPixmap,
    QIcon,
    QColor,
    QKeySequence,
)
from PySide6.QtPrintSupport import QPrinter
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QGraphicsScene,
    QGraphicsItem,
    QGraphicsView,
    QLabel,
    QPushButton,
    QListWidget,
    QListWidgetItem,
    QListView,
    QMainWindow,
    QMenu,
    QMessageBox,
    QSplitter,
    QToolBar,
    QVBoxLayout,
    QWidget,
    QAbstractItemView,
)


# ============================================================
# Image conversion helpers
# ============================================================

def prepare_image(image):
    """
    Convert a TIFF image into a format suitable for Qt display.

    Supported display formats:
        gray:  8-bit grayscale
        rgb:   8-bit RGB
        rgba:  8-bit RGBA
    """

    interpretation = str(image.interpretation).lower()

    # Convert palette images into RGB.
    if image.bands == 1 and interpretation == "palette":
        image = image.colourspace("srgb")

    # Convert CMYK into RGB.
    elif image.bands == 4 and interpretation == "cmyk":
        image = image.colourspace("srgb")

    # Convert other formats to 8-bit.
    if image.format != "uchar":
        image = image.cast("uchar")

    # Grayscale + alpha: use grayscale for now.
    if image.bands == 2:
        image = image.extract_band(0)

    if image.bands == 1:
        image_format = "gray"

    elif image.bands == 3:
        image_format = "rgb"

    elif image.bands == 4:
        image_format = "rgba"

    else:
        raise ValueError(
            f"Unsupported image format: "
            f"{image.bands} bands, {image.format}"
        )

    return image, image_format


def create_qimage(width, height, image_format, pixel_data):
    """Create a Qt QImage from packed pixel data."""

    if image_format == "gray":
        qt_format = QImage.Format.Format_Grayscale8
        channels = 1

    elif image_format == "rgb":
        qt_format = QImage.Format.Format_RGB888
        channels = 3

    elif image_format == "rgba":
        qt_format = QImage.Format.Format_RGBA8888
        channels = 4

    else:
        raise ValueError(
            f"Unknown image format: {image_format}"
        )

    bytes_per_line = width * channels

    # copy() detaches QImage from the original Python buffer.
    image = QImage(
        pixel_data,
        width,
        height,
        bytes_per_line,
        qt_format,
    ).copy()

    if image.isNull():
        raise RuntimeError("Failed to create QImage.")

    return image


# ============================================================
# Background worker signals
# ============================================================

class WorkerSignals(QObject):

    page_loaded = Signal(
        int, int, int, str, object
    )

    source_loaded = Signal(int, object, str)
    page_cancelled = Signal(int)

    page_error = Signal(
        int, str
    )

    thumbnail_loaded = Signal(
        int, int, int, int, str, object
    )

    thumbnail_error = Signal(
        int, int, str
    )

    merge_finished = Signal(
        str, int
    )

    merge_error = Signal(
        str
    )


# ============================================================
# Full-resolution page loader
# ============================================================

class PageLoader(QRunnable):

    def __init__(self, filename, page_index, token, cancelled=None):

        super().__init__()

        self.filename = filename
        self.page_index = page_index
        self.token = token
        self.cancelled = cancelled or Event()

        self.signals = WorkerSignals()

    def run(self):

        try:
            if self.cancelled.is_set():
                self.signals.page_cancelled.emit(self.token)
                return
            image = pyvips.Image.new_from_file(
                self.filename,
                page=self.page_index,
                n=1,
                access="random",
            )

            image, image_format = prepare_image(image)

            if self.cancelled.is_set():
                self.signals.page_cancelled.emit(self.token)
                return
            # Pass the lazy libvips image to the view. Pixel data is decoded
            # only for the currently visible region by the render worker.
            self.signals.source_loaded.emit(self.token, image, image_format)

        except Exception as error:

            self.signals.page_error.emit(
                self.token,
                str(error),
            )


# ============================================================
# Background thumbnail loader
# ============================================================

class ThumbnailLoader(QRunnable):

    def __init__(
        self,
        filename,
        page_index,
        file_token,
        list_index=None,
        max_width=120,
        max_height=150,
    ):

        super().__init__()

        self.filename = filename
        self.page_index = page_index
        self.file_token = file_token
        self.list_index = (
            page_index if list_index is None else list_index
        )

        self.max_width = max_width
        self.max_height = max_height

        self.signals = WorkerSignals()

    def run(self):

        try:
            image = pyvips.Image.new_from_file(
                self.filename,
                page=self.page_index,
                n=1,
                access="random",
            )

            image, image_format = prepare_image(image)

            # Calculate a proportional thumbnail scale.
            scale = min(
                self.max_width / image.width,
                self.max_height / image.height,
                1.0,
            )

            # Resize before decoding pixel data into memory.
            if scale < 1.0:

                image = image.resize(
                    scale,
                    kernel="lanczos3",
                )

            pixel_data = image.write_to_memory()

            self.signals.thumbnail_loaded.emit(
                self.file_token,
                self.list_index,
                image.width,
                image.height,
                image_format,
                pixel_data,
            )

        except Exception as error:

            self.signals.thumbnail_error.emit(
                self.file_token,
                self.list_index,
                str(error),
            )


# ============================================================
# TIFF merge worker
# ============================================================

class MergeWorker(QRunnable):

    def __init__(
        self,
        filenames,
        output_filename,
        expected_pages=None,
        separator="|",
    ):

        super().__init__()

        self.filenames = list(filenames)
        self.output_filename = output_filename
        self.expected_pages = expected_pages
        self.separator = separator
        self.signals = WorkerSignals()

    @staticmethod
    def _page_count(filename):

        header = pyvips.Image.new_from_file(
            filename,
            access="random",
        )

        if header.get_typeof("n-pages"):
            return max(1, int(header.get("n-pages")))

        return 1

    def run(self):

        temporary_filename = None

        try:
            executable = find_tiffcp()

            if executable is None:
                raise RuntimeError(
                    "找不到 tiffcp。请先安装 LibTIFF 并确保 tiffcp 在 PATH 中。"
                )

            output_path = Path(self.output_filename)
            temporary_filename = str(
                output_path.with_name(
                    f".{output_path.stem}.{uuid.uuid4().hex}.tmp.tif"
                )
            )

            expected_pages = self.expected_pages

            if expected_pages is None:
                expected_pages = sum(
                    self._page_count(filename)
                    for filename in self.filenames
                )

            # Use '|' as the directory-index separator so commas in paths
            # remain ordinary filename characters.
            separator = self.separator
            if (
                self.expected_pages is None
                and any(separator in filename for filename in self.filenames)
            ):
                separator = next(
                    (
                        candidate
                        for candidate in ("%", "^", "~", ";", "!")
                        if all(candidate not in name for name in self.filenames)
                    ),
                    None,
                )
                if separator is None:
                    raise RuntimeError(
                        "输入路径含有 TIFF 页面分隔符，无法安全读取。"
                    )

            command = [
                executable,
                f"-,={separator}",
                *self.filenames,
                temporary_filename,
            ]

            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                check=False,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )

            if result.returncode != 0:
                details = result.stderr.strip() or result.stdout.strip()
                raise RuntimeError(
                    details or f"tiffcp 退出代码：{result.returncode}"
                )

            actual_pages = self._page_count(temporary_filename)

            if actual_pages != expected_pages:
                raise RuntimeError(
                    f"合并后页数不符：预计 {expected_pages} 页，"
                    f"实际 {actual_pages} 页。"
                )

            # Decode every page before replacing the destination file.
            for page_index in range(actual_pages):
                page = pyvips.Image.new_from_file(
                    temporary_filename,
                    page=page_index,
                    n=1,
                    access="random",
                )
                # Evaluate the complete page as a streaming reduction.
                # Avoid allocating a full-page Python buffer just for validation.
                page.avg()

            os.replace(temporary_filename, self.output_filename)
            temporary_filename = None

            self.signals.merge_finished.emit(
                self.output_filename,
                actual_pages,
            )

        except Exception as error:
            self.signals.merge_error.emit(str(error))

        finally:
            if temporary_filename and os.path.exists(temporary_filename):
                try:
                    os.remove(temporary_filename)
                except OSError:
                    pass


class PageListWidget(QListWidget):
    PAGE_MIME_TYPE = "application/x-tifviewer-pages+json"
    reorder_requested = Signal(list, int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setSelectionRectVisible(False)
        self.setDragDropMode(QAbstractItemView.DragDropMode.NoDragDrop)
        self._press_position = None
        self._blank_press = False
        self._dragging = False
        self._drag_rows = []
        self._drag_position = None
        self._drop_row = None
        self.drag_bridge = None
        self._scroll_timer = QTimer(self)
        self._scroll_timer.setInterval(40)
        self._scroll_timer.timeout.connect(self._scroll_during_drag)

    def mousePressEvent(self, event):
        self._press_position = None
        self._blank_press = False
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        index = self.indexAt(event.position().toPoint())
        if not index.isValid():
            self._blank_press = True
            self.clearSelection()
            event.accept()
            return
        item = self.item(index.row())
        preserve = item.isSelected() and len(self.selectedItems()) > 1 and not event.modifiers()
        if not preserve:
            super().mousePressEvent(event)
        self._press_position = event.position().toPoint()
        event.accept()

    def mouseMoveEvent(self, event):
        if self._blank_press:
            event.accept()
            return
        if self._press_position is not None and event.buttons() & Qt.MouseButton.LeftButton:
            position = event.position().toPoint()
            if not self._dragging:
                distance = (position - self._press_position).manhattanLength()
                if distance >= QApplication.startDragDistance():
                    self._drag_rows = sorted(self.row(item) for item in self.selectedItems())
                    self._dragging = bool(self._drag_rows)
                    if self._dragging:
                        self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
                        self._scroll_timer.start()
            if self._dragging:
                self._drag_position = position
                if self.viewport().rect().contains(position):
                    self._drop_row = self._insertion_row(position)
                    if self.drag_bridge:
                        self.drag_bridge.leave()
                else:
                    self._drop_row = None
                    if self.drag_bridge:
                        self.drag_bridge.hover(event.globalPosition().toPoint())
                self.viewport().update()
            event.accept()
            return
        if event.buttons() & Qt.MouseButton.LeftButton:
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            if self._dragging:
                rows = list(self._drag_rows)
                position = event.position().toPoint()
                local = self.viewport().rect().contains(position)
                boundary = self._insertion_row(position) if local else None
                if not local and self.drag_bridge:
                    self.drag_bridge.drop(event.globalPosition().toPoint(), rows)
                self._reset_drag()
                self.setState(QAbstractItemView.State.NoState)
                event.accept()
                if local:
                    self.reorder_requested.emit(rows, boundary)
                return
            self._press_position = None
            if self._blank_press:
                self._blank_press = False
                event.accept()
                return
        super().mouseReleaseEvent(event)

    def _reset_drag(self):
        if self.drag_bridge:
            self.drag_bridge.leave()
        self._scroll_timer.stop()
        self._press_position = None
        self._dragging = False
        self._drag_rows = []
        self._drag_position = None
        self._drop_row = None
        self.viewport().unsetCursor()
        self.viewport().update()

    def _insertion_row(self, position):
        index = self.indexAt(position)
        if index.isValid():
            rect = self.visualRect(index)
            return index.row() + int(position.y() >= rect.center().y())
        for row in range(self.count()):
            rect = self.visualItemRect(self.item(row))
            if rect.isValid() and position.y() < rect.center().y():
                return row
        return self.count()

    def _scroll_during_drag(self):
        if not self._dragging or self._drag_position is None:
            return
        if not self.viewport().rect().contains(self._drag_position):
            if self.drag_bridge:
                self.drag_bridge.hover(self.viewport().mapToGlobal(self._drag_position))
            return
        y = self._drag_position.y()
        bar = self.verticalScrollBar()
        if y < 32:
            bar.setValue(bar.value() - 16)
        elif y > self.viewport().height() - 32:
            bar.setValue(bar.value() + 16)
        else:
            return
        self._drop_row = self._insertion_row(self._drag_position)
        self.viewport().update()

    def paintEvent(self, event):
        super().paintEvent(event)
        if self._drop_row is None or not self.count():
            return
        row = min(self._drop_row, self.count() - 1)
        rect = self.visualItemRect(self.item(row))
        y = rect.top() if self._drop_row < self.count() else rect.bottom()
        painter = QPainter(self.viewport())
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#2878d0"))
        painter.drawRect(4, y - 2, self.viewport().width() - 8, 4)
        painter.end()


# ============================================================
# Image display area
# ============================================================

class DrawingItem(QGraphicsItem):
    """Resample the visible image at the current display scale."""

    def __init__(self, image):
        super().__init__()
        self.image = image
        self._render_key = None
        self._render_image = None
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemUsesExtendedStyleOption)

    def boundingRect(self):
        return QRectF(0, 0, self.image.width(), self.image.height())

    def paint(self, painter, option, widget=None):
        transform = painter.deviceTransform()
        scale = math.hypot(transform.m11(), transform.m12())
        if scale <= 0:
            return

        painter.save()
        try:
            if not image_smoothing_enabled(painter):
                painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
                painter.drawImage(self.boundingRect(), self.image)
                return

            # Decode no new TIFF data. Area-resample only the visible source
            # pixels at the exact current scale, including fractional zoom.
            rect = option.exposedRect.intersected(self.boundingRect()).toAlignedRect()
            if rect.isEmpty():
                return
            sample_scale = min(scale, 1.0)
            width = max(1, round(rect.width() * sample_scale))
            height = max(1, round(rect.height() * sample_scale))
            key = (rect.x(), rect.y(), rect.width(), rect.height(), width, height)
            if key != self._render_key:
                # A full-page crop would duplicate the largest buffer at fit zoom.
                source = self.image if rect == self.image.rect() else self.image.copy(rect)
                self._render_image = source.scaled(
                    width, height,
                    Qt.AspectRatioMode.IgnoreAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                self._render_key = key
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            painter.drawImage(QRectF(rect), self._render_image)
        finally:
            painter.restore()


class ImageView(QGraphicsView):

    zoom_changed = Signal(float)
    open_requested = Signal()

    MIN_ZOOM = 0.05
    MAX_ZOOM = 16.0
    WHEEL_ZOOM_FACTOR = 1.15

    def __init__(self, parent=None):

        super().__init__(parent)

        self.scene = QGraphicsScene(self)

        self.setScene(self.scene)

        self.image_item = None
        self.empty_logo = QPushButton(self.viewport())
        self.empty_logo.setIcon(QIcon(logo_pixmap().scaled(
            208, 208, Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )))
        self.empty_logo.setIconSize(QSize(104, 104))
        self.empty_logo.setStyleSheet("QPushButton { background: transparent; border: none; padding: 0px; }")
        self.empty_logo.setCursor(Qt.CursorShape.PointingHandCursor)
        self.empty_logo.setToolTip("打开 TIF 文件")
        self.empty_logo.setAccessibleName("打开 TIF 文件")
        self.empty_logo.clicked.connect(self.open_requested)
        self.empty_logo.setFixedSize(104, 104)
        self._position_logo()
        self.empty_logo.show()

        self.fit_mode = True

        self._pan_drag_position = None
        self._pan_button = None

        self.setBackgroundBrush(QColor("#596574"))

        self.setRenderHints(
            QPainter.RenderHint.Antialiasing
        )

        self.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )

        # Keep the image point under the cursor stationary while zooming.
        self.setTransformationAnchor(
            QGraphicsView.ViewportAnchor.AnchorUnderMouse
        )

        self.setResizeAnchor(
            QGraphicsView.ViewportAnchor.AnchorViewCenter
        )

        self.setMouseTracking(True)

    def _position_logo(self):
        viewport = self.viewport()
        size = 104
        margin = 24
        self.empty_logo.setGeometry(max(0, viewport.width() - size - margin),
                                    max(0, viewport.height() - size - margin), size, size)
        self.empty_logo.setVisible(viewport.width() >= size + 2 * margin
                                   and viewport.height() >= size + 2 * margin)

    def clear_image(self):

        self.scene.clear()

        self.image_item = None
        self._position_logo()

    def set_image(self, image):

        self.empty_logo.hide()
        self.scene.clear()

        self.image_item = DrawingItem(image)

        self.scene.addItem(self.image_item)

        self.scene.setSceneRect(
            self.image_item.boundingRect()
        )

        # Start every newly selected page in a predictable fit-to-window view.
        self.fit_to_window()

    def set_source(self, source, image_format, pool):
        self.empty_logo.hide()
        self.scene.clear()
        self.image_item = RegionDrawingItem(source, image_format, pool)
        self.scene.addItem(self.image_item)
        self.scene.setSceneRect(self.image_item.boundingRect())
        self.fit_to_window()

    def fit_to_window(self):

        if self.image_item is None:
            return

        self.fit_mode = True

        self.resetTransform()

        self.fitInView(
            self.image_item,
            Qt.AspectRatioMode.KeepAspectRatio,
        )
        self._update_image_transformation()

    def show_actual_size(self):

        if self.image_item is None:
            return

        self.fit_mode = False

        self.resetTransform()

        self.centerOn(self.image_item)
        self._update_image_transformation()

    def _update_image_transformation(self):

        if self.image_item is None:
            return

        zoom = self.transform().m11()
        self.image_item.update()
        self.zoom_changed.emit(zoom)

    def wheelEvent(self, event):

        if self.image_item is None:
            event.ignore()
            return

        delta = event.angleDelta().y()

        if delta == 0:
            event.ignore()
            return

        current_zoom = self.transform().m11()
        factor = self.WHEEL_ZOOM_FACTOR ** (delta / 120.0)
        target_zoom = max(
            self.MIN_ZOOM,
            min(self.MAX_ZOOM, current_zoom * factor),
        )
        factor = target_zoom / current_zoom

        if abs(factor - 1.0) > 1e-9:
            self.fit_mode = False
            self.scale(factor, factor)
            self._update_image_transformation()

        event.accept()

    def mousePressEvent(self, event):

        if (
            event.button() in (
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.MiddleButton,
            )
            and self.image_item is not None
        ):
            self._pan_drag_position = event.position().toPoint()
            self._pan_button = event.button()
            self.fit_mode = False
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return

        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):

        if self._pan_drag_position is not None:
            position = event.position().toPoint()
            delta = position - self._pan_drag_position
            self._pan_drag_position = position

            self.horizontalScrollBar().setValue(
                self.horizontalScrollBar().value() - delta.x()
            )
            self.verticalScrollBar().setValue(
                self.verticalScrollBar().value() - delta.y()
            )

            event.accept()
            return

        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):

        if (
            event.button() == self._pan_button
            and self._pan_drag_position is not None
        ):
            self._pan_drag_position = None
            self._pan_button = None
            self.unsetCursor()
            event.accept()
            return

        super().mouseReleaseEvent(event)

    def resizeEvent(self, event):

        super().resizeEvent(event)

        if hasattr(self, "empty_logo"):
            self._position_logo()
            if self.image_item is not None:
                self.empty_logo.hide()
        if self.fit_mode:
            self.fit_to_window()


# ============================================================
# Main window
# ============================================================

class MainWindow(QMainWindow):

    def __init__(self, window_settings=None):

        super().__init__()
        self.window_settings = window_settings

        self.setWindowTitle("TIFViewer")
        self.setWindowIcon(application_icon())
        self.setStyleSheet(APP_STYLE)

        self.resize(1200, 800)

        self.current_file = None

        self.page_count = 0

        self.current_page = -1

        self.current_image_size = None

        # The editable page sequence can reference pages in one or more files.
        self.pages = []
        self.sequence_modified = False
        self.page_undo_stack = []
        self._close_after_save = False

        # Tokens prevent old background results from
        # overwriting a newly opened file or selected page.
        self.file_token = 0

        self.load_token = 0

        # Keep worker references alive until completion.
        self.page_workers = {}
        self._page_cancel = Event()
        self._thumbnail_pending = deque()
        self._closing = False

        self.thumbnail_workers = {}

        self.merge_workers = {}

        self.thread_pool = QThreadPool(self)

        self.thread_pool.setMaxThreadCount(2)

        self.thumbnail_completed = 0

        self.thumbnail_failed = 0

        self._create_ui()
        self._thumbnail_priority_timer = QTimer(self)
        self._thumbnail_priority_timer.setSingleShot(True)
        self._thumbnail_priority_timer.setInterval(80)
        self._thumbnail_priority_timer.timeout.connect(self._prioritize_thumbnails)
        self.page_list.verticalScrollBar().valueChanged.connect(
            lambda _value: self._thumbnail_priority_timer.start()
        )
        self.drag_bridge = PageDragBridge(
            self, self.page_list,
            lambda rows: [self.pages[row] for row in rows if 0 <= row < len(self.pages)],
            self.receive_external_pages,
        )
        self.page_list.drag_bridge = self.drag_bridge

        self._create_actions()

        self._create_toolbar()

        self._create_menu()

        self.statusBar().showMessage("就绪")

    # --------------------------------------------------------
    # UI
    # --------------------------------------------------------

    def _create_ui(self):

        splitter = QSplitter(
            Qt.Orientation.Horizontal
        )

        # Left thumbnail panel.
        left_widget = QWidget()
        left_widget.setObjectName("thumbnailPanel")

        left_layout = QVBoxLayout(left_widget)

        left_layout.setContentsMargins(5, 5, 5, 5)

        page_label = QLabel("页面缩略图")
        page_label.setObjectName("thumbnailTitle")

        page_label.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )

        self.page_list = PageListWidget()
        self.page_list.setObjectName("pageList")

        self.page_list.setViewMode(
            QListView.ViewMode.IconMode
        )

        self.page_list.setFlow(
            QListView.Flow.TopToBottom
        )

        self.page_list.setWrapping(False)

        self.page_list.setMovement(
            QListView.Movement.Static
        )

        self.page_list.setResizeMode(
            QListView.ResizeMode.Adjust
        )

        self.page_list.setIconSize(
            QSize(112, 144)
        )

        self.page_list.setGridSize(
            QSize(154, 190)
        )

        self.page_list.setSpacing(6)


        self.page_list.setWordWrap(False)

        self.page_list.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )

        self.page_list.currentRowChanged.connect(
            self.load_page
        )
        self.page_list.reorder_requested.connect(self.reorder_pages)

        self.page_list.setContextMenuPolicy(
            Qt.ContextMenuPolicy.CustomContextMenu
        )
        self.page_list.customContextMenuRequested.connect(
            self.show_page_context_menu
        )

        left_layout.addWidget(page_label)

        left_layout.addWidget(self.page_list)

        left_widget.setMinimumWidth(170)

        # Right image display area.
        self.image_view = ImageView()
        self.image_view.open_requested.connect(self.open_file)
        self.image_view.zoom_changed.connect(
            lambda _zoom: self._update_status()
        )

        splitter.addWidget(left_widget)

        splitter.addWidget(self.image_view)

        splitter.setSizes([190, 1010])

        splitter.setStretchFactor(0, 0)

        splitter.setStretchFactor(1, 1)

        self.setCentralWidget(splitter)

    # --------------------------------------------------------
    # Actions
    # --------------------------------------------------------

    def _create_actions(self):

        self.open_action = QAction(
            "打开",
            self,
        )

        self.open_action.setShortcut("Ctrl+O")

        self.open_action.triggered.connect(
            self.open_file
        )

        self.fit_action = QAction(
            "适应窗口",
            self,
        )
        self.fit_action.setShortcut("Ctrl+0")

        self.fit_action.triggered.connect(
            self.image_view.fit_to_window
        )

        self.actual_size_action = QAction("100%", self)
        self.actual_size_action.setShortcut("Ctrl+1")
        self.actual_size_action.triggered.connect(
            self.image_view.show_actual_size
        )

        self.merge_action = QAction(
            "合并",
            self,
        )

        self.merge_action.triggered.connect(
            self.merge_files
        )

        self.print_action = QAction("打印", self)
        self.print_action.setShortcut(QKeySequence(QKeySequence.StandardKey.Print))
        self.print_action.triggered.connect(self.print_pages)
        self.pdf_action = QAction("转PDF", self)
        self.pdf_action.setShortcut("Ctrl+Shift+P")
        self.pdf_action.triggered.connect(self.convert_to_pdf)

        self.copy_pages_action = QAction("复制", self)
        self.copy_pages_action.setShortcut(
            QKeySequence(QKeySequence.StandardKey.Copy)
        )
        self.copy_pages_action.triggered.connect(self.copy_selected_pages)

        self.undo_pages_action = QAction("撤销", self)
        self.undo_pages_action.setShortcut(
            QKeySequence(QKeySequence.StandardKey.Undo)
        )
        self.undo_pages_action.setEnabled(False)
        self.undo_pages_action.triggered.connect(self.undo_page_edit)

        self.paste_pages_action = QAction("粘贴", self)
        self.paste_pages_action.setShortcut(
            QKeySequence(QKeySequence.StandardKey.Paste)
        )
        self.paste_pages_action.triggered.connect(self.paste_pages)

        self.select_all_pages_action = QAction("全选页面", self)
        self.select_all_pages_action.setShortcut(
            QKeySequence(QKeySequence.StandardKey.SelectAll)
        )
        self.select_all_pages_action.triggered.connect(
            self.page_list.selectAll
        )

        self.delete_pages_action = QAction("删除", self)
        self.delete_pages_action.setShortcut(
            QKeySequence(QKeySequence.StandardKey.Delete)
        )
        self.delete_pages_action.triggered.connect(
            self.delete_selected_pages
        )

        self.save_sequence_action = QAction(
            "保存",
            self,
        )
        self.save_sequence_action.setShortcut(
            QKeySequence(QKeySequence.StandardKey.Save)
        )
        self.save_sequence_action.triggered.connect(
            self.save_page_sequence
        )

    # --------------------------------------------------------
    # Toolbar
    # --------------------------------------------------------

    def _create_toolbar(self):

        toolbar = QToolBar("主工具栏")

        toolbar.setMovable(False)
        toolbar.setIconSize(QSize(26, 26))
        toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)

        self.addToolBar(toolbar)

        for action, icon in (
            (self.open_action, "folder-open"), (self.save_sequence_action, "save"),
            (self.print_action, "printer"), (self.pdf_action, "pdf-document"),
            (self.merge_action, "merge-pages"), (self.copy_pages_action, "copy"),
            (self.paste_pages_action, "clipboard-paste"), (self.delete_pages_action, "trash"),
            (self.undo_pages_action, "undo"), (self.fit_action, "scan"),
            (self.actual_size_action, "zoom-in"),
        ):
            action.setIcon(toolbar_icon(icon))

        toolbar.addAction(self.open_action)
        toolbar.addAction(self.save_sequence_action)
        toolbar.addSeparator()
        toolbar.addAction(self.print_action)
        toolbar.addAction(self.pdf_action)
        toolbar.addAction(self.merge_action)
        toolbar.addSeparator()
        toolbar.addAction(self.copy_pages_action)
        toolbar.addAction(self.paste_pages_action)
        toolbar.addAction(self.delete_pages_action)
        toolbar.addAction(self.undo_pages_action)
        toolbar.addSeparator()
        toolbar.addAction(self.fit_action)
        toolbar.addAction(self.actual_size_action)


    # --------------------------------------------------------
    # Menu
    # --------------------------------------------------------

    def _create_menu(self):

        file_menu = self.menuBar().addMenu("文件")

        file_menu.addAction(self.open_action)

        file_menu.addAction(self.merge_action)
        file_menu.addAction(self.print_action)
        file_menu.addAction(self.pdf_action)

        file_menu.addAction(self.save_sequence_action)

        edit_menu = self.menuBar().addMenu("编辑")
        edit_menu.addAction(self.undo_pages_action)
        edit_menu.addAction(self.copy_pages_action)
        edit_menu.addAction(self.paste_pages_action)
        edit_menu.addAction(self.select_all_pages_action)
        edit_menu.addAction(self.delete_pages_action)

        view_menu = self.menuBar().addMenu("视图")
        view_menu.addAction(self.fit_action)
        view_menu.addAction(self.actual_size_action)

        about_menu = self.menuBar().addMenu("关于")
        self.about_action = QAction("关于 TIFViewer", self)
        self.about_action.triggered.connect(self.show_about)
        about_menu.addAction(self.about_action)

    def show_about(self):
        QMessageBox.about(
            self,
            "关于 TIFViewer",
            f"<h2>TIFViewer</h2>"
            f"<p>一款轻量的 TIF 图纸查看器。</p>"
            f"<p>作者：Zhao Guihang/KHLFYY<br>"
            f"辅助：ChatGPT-6 Luna<br>"
            f"许可证：MIT + NO CLAUDE (MITNC-1.0)<br>"
            f"版本：{APP_VERSION}<br>"
            f"最后更新：{LAST_UPDATED}</p>",
        )

    # --------------------------------------------------------
    # Editable page sequence and page clipboard
    # --------------------------------------------------------

    def _rebuild_page_items(self, current_row=-1):

        self.page_list.blockSignals(True)
        self.page_list.clear()

        placeholder = QPixmap(112, 144)
        placeholder.fill(QColor("#c5cfdb"))
        placeholder_icon = QIcon(placeholder)
        for index, page in enumerate(self.pages):
            item = QListWidgetItem(
                placeholder_icon,
                f"Page {index + 1}",
            )
            item.setTextAlignment(Qt.AlignmentFlag.AlignHCenter)
            item.setToolTip(f"第 {index + 1} 页")
            item.setSizeHint(QSize(148, 180))
            item.setData(
                Qt.ItemDataRole.UserRole,
                page["filename"],
            )
            item.setData(
                Qt.ItemDataRole.UserRole + 1,
                page["source_page"],
            )
            self.page_list.addItem(item)

        if 0 <= current_row < self.page_list.count():
            self.page_list.setCurrentRow(current_row)
            self.page_list.item(current_row).setSelected(True)

        self.page_list.blockSignals(False)

    def _apply_page_sequence(self, pages, current_row):

        self.file_token += 1
        self.load_token += 1

        self.pages = [
            {
                "filename": str(page["filename"]),
                "source_page": int(page["source_page"]),
            }
            for page in pages
        ]
        self.sequence_modified = True
        self.page_count = len(self.pages)
        self.current_file = (
            self.pages[0]["filename"] if self.pages else None
        )
        self.current_page = -1
        self.current_image_size = None
        self.thumbnail_completed = 0
        self.thumbnail_failed = 0
        self.image_view.clear_image()

        if len({page["filename"] for page in self.pages}) > 1:
            self.setWindowTitle("TIFViewer - 多文件页面")
        elif self.pages:
            self.setWindowTitle(
                f"TIFViewer - {Path(self.pages[0]['filename']).name}"
            )
        else:
            self.setWindowTitle("TIFViewer")

        if self.sequence_modified:
            self.setWindowTitle(self.windowTitle() + " *")

        self._rebuild_page_items(current_row)

        if self.pages:
            row = max(0, min(current_row, len(self.pages) - 1))
            self.load_page(row)
            self.load_thumbnails()
        else:
            self._update_status()

    def _push_page_undo_state(self):

        self.page_undo_stack.append(
            ([dict(page) for page in self.pages], self.current_page)
        )
        if len(self.page_undo_stack) > 50:
            self.page_undo_stack.pop(0)
        self.undo_pages_action.setEnabled(True)

    def reorder_pages(self, rows, insertion_row):
        """Move selected rows to a boundary in the original page sequence."""
        rows = sorted({row for row in rows if 0 <= row < len(self.pages)})
        if not rows:
            return
        insertion_row = max(0, min(insertion_row, len(self.pages)))
        selected = set(rows)
        order = [row for row in range(len(self.pages)) if row not in selected]
        destination = insertion_row - sum(row < insertion_row for row in rows)
        order[destination:destination] = rows
        if order == list(range(len(self.pages))):
            return
        self._push_page_undo_state()
        self._apply_page_sequence([self.pages[row] for row in order], destination)
        self.page_list.blockSignals(True)
        self.page_list.clearSelection()
        for row in range(destination, destination + len(rows)):
            self.page_list.item(row).setSelected(True)
        self.page_list.blockSignals(False)

    def receive_external_pages(self, pages, boundary):
        try:
            pages = self._validate_page_references(pages)
        except (ValueError, KeyError, TypeError, OSError) as error:
            QMessageBox.warning(self, "无法插入页面", str(error))
            return
        self._push_page_undo_state()
        updated = list(self.pages)
        boundary = max(0, min(boundary, len(updated)))
        updated[boundary:boundary] = pages
        self._apply_page_sequence(updated, boundary)
        self.page_list.blockSignals(True)
        self.page_list.clearSelection()
        for row in range(boundary, boundary + len(pages)):
            self.page_list.item(row).setSelected(True)
        self.page_list.blockSignals(False)

    def undo_page_edit(self):

        if not self.page_undo_stack:
            return

        pages, current_row = self.page_undo_stack.pop()
        self._apply_page_sequence(pages, current_row)
        self.undo_pages_action.setEnabled(bool(self.page_undo_stack))

    def copy_selected_pages(self):

        rows = sorted(
            self.page_list.row(item)
            for item in self.page_list.selectedItems()
        )
        if not rows:
            return

        payload = [self.pages[row] for row in rows]
        mime_data = QMimeData()
        mime_data.setData(
            PageListWidget.PAGE_MIME_TYPE,
            json.dumps(payload).encode("utf-8"),
        )
        QApplication.clipboard().setMimeData(mime_data)

    def show_page_context_menu(self, position):

        row = self.page_list.indexAt(position).row()
        if row >= 0:
            item = self.page_list.item(row)
            if not item.isSelected():
                self.page_list.clearSelection()
                item.setSelected(True)
                self.page_list.setCurrentRow(row)

        has_selection = bool(self.page_list.selectedItems())
        has_clipboard_pages = QApplication.clipboard().mimeData().hasFormat(
            PageListWidget.PAGE_MIME_TYPE
        )

        menu = QMenu(self)
        copy_action = menu.addAction("复制")
        paste_action = menu.addAction("粘贴")
        delete_action = menu.addAction("删除")
        copy_action.setEnabled(has_selection)
        paste_action.setEnabled(has_clipboard_pages)
        delete_action.setEnabled(has_selection)
        copy_action.triggered.connect(self.copy_selected_pages)
        paste_action.triggered.connect(self.paste_pages)
        delete_action.triggered.connect(self.delete_selected_pages)
        menu.exec(self.page_list.mapToGlobal(position))

    def paste_pages(self):

        mime_data = QApplication.clipboard().mimeData()
        if not mime_data.hasFormat(PageListWidget.PAGE_MIME_TYPE):
            return

        try:
            pages = self._validate_page_references(json.loads(
                bytes(
                    mime_data.data(PageListWidget.PAGE_MIME_TYPE)
                ).decode("utf-8")
            ))
        except Exception as error:
            QMessageBox.warning(
                self,
                "无法粘贴页面",
                str(error),
            )
            return

        current_row = self.page_list.currentRow()
        insertion_index = current_row + 1 if current_row >= 0 else len(self.pages)
        self._push_page_undo_state()
        updated = list(self.pages)
        updated[insertion_index:insertion_index] = pages
        selected_row = insertion_index + len(pages) - 1
        self._apply_page_sequence(updated, selected_row)

    @staticmethod
    def _validate_page_references(pages):

        if not isinstance(pages, list) or not pages:
            raise ValueError("剪贴板中没有可插入的页面。")

        validated = []
        for page in pages:
            filename = str(Path(page["filename"]).resolve())
            source_page = int(page["source_page"])
            if not Path(filename).is_file():
                raise ValueError(f"找不到来源文件：{filename}")

            header = pyvips.Image.new_from_file(
                filename,
                access="random",
            )
            page_count = (
                int(header.get("n-pages"))
                if header.get_typeof("n-pages")
                else 1
            )
            if source_page < 0 or source_page >= page_count:
                raise ValueError(
                    f"来源文件页码无效：{Path(filename).name}，"
                    f"第 {source_page + 1} 页。"
                )

            validated.append({
                "filename": filename,
                "source_page": source_page,
            })

        return validated

    def delete_selected_pages(self):

        rows = sorted({
            self.page_list.row(item)
            for item in self.page_list.selectedItems()
        })
        if not rows:
            return

        self._push_page_undo_state()
        first_row = rows[0]
        remove = set(rows)
        updated = [
            page for row, page in enumerate(self.pages)
            if row not in remove
        ]
        self._apply_page_sequence(
            updated,
            min(first_row, len(updated) - 1),
        )

    def show_with_saved_state(self):
        settings = self.window_settings
        geometry = settings.value("window/geometry") if settings is not None else None
        if geometry is not None:
            self.restoreGeometry(geometry)
        maximized = settings.value("window/maximized", True, type=bool) if settings is not None else True
        if maximized:
            self.showMaximized()
        else:
            self.showNormal()

    def closeEvent(self, event):

        if self.merge_workers:
            self.statusBar().showMessage(
                "正在处理 TIF，请等待操作完成后再关闭。"
            )
            event.ignore()
            return

        if self.sequence_modified:
            box = QMessageBox(self)
            box.setWindowTitle("未保存的调整")
            box.setText("是否保存调整？")
            save_button = box.addButton(
                "另存",
                QMessageBox.ButtonRole.AcceptRole,
            )
            discard_button = box.addButton(
                "不保存",
                QMessageBox.ButtonRole.DestructiveRole,
            )
            cancel_button = box.addButton(
                "取消",
                QMessageBox.ButtonRole.RejectRole,
            )
            box.setDefaultButton(save_button)
            box.exec()

            if box.clickedButton() == save_button:
                event.ignore()
                self._close_after_save = True
                self.save_page_sequence()
                return
            if box.clickedButton() == discard_button:
                self.sequence_modified = False
            elif box.clickedButton() == cancel_button:
                event.ignore()
                return

        # Stop scheduling work and cancel obsolete page decoding before waiting.
        self._closing = True
        self._thumbnail_pending.clear()
        self._thumbnail_priority_timer.stop()
        self._page_cancel.set()
        self.thread_pool.waitForDone()
        QApplication.processEvents()
        self.page_workers.clear()
        self.thumbnail_workers.clear()

        event.accept()
        if self.window_settings is not None:
            self.window_settings.setValue("window/geometry", self.saveGeometry())
            self.window_settings.setValue("window/maximized", self.isMaximized())
            self.window_settings.sync()
        self.drag_bridge.close()

    def _print_page_info(self, index):
        page = self.pages[index]
        image = pyvips.Image.new_from_file(
            page["filename"], page=page["source_page"], n=1, access="random"
        )
        size = physical_size_mm(page["filename"], page["source_page"], image.width, image.height)
        return size, page_layout(size, image.width, image.height), image.width, image.height

    def _print_image(self, index, max_edge=None):
        page = self.pages[index]
        image = pyvips.Image.new_from_file(
            page["filename"], page=page["source_page"], n=1, access="random"
        )
        image, image_format = prepare_image(image)
        if max_edge and max(image.width, image.height) > max_edge:
            image = image.resize(max_edge / max(image.width, image.height), kernel="lanczos3")
        return create_qimage(image.width, image.height, image_format, image.write_to_memory())

    def print_pages(self):
        if not self.pages:
            QMessageBox.information(self, "没有页面", "请先打开 TIF 文件。")
            return
        selected = sorted(self.page_list.row(item) for item in self.page_list.selectedItems())
        dialog = PrintDialog(self, len(self.pages), self.current_page, selected,
                             self._print_page_info, self._print_image,
                             Path(self.current_file or "TIFViewer").stem)
        dialog.exec()

    def convert_to_pdf(self):
        if not self.pages:
            QMessageBox.information(self, "没有页面", "请先打开 TIF 文件。")
            return
        suggested = Path(self.current_file or "TIFViewer.tif").with_suffix(".pdf")
        filename, _ = QFileDialog.getSaveFileName(
            self, "转为 PDF", str(suggested), "PDF 文件 (*.pdf)"
        )
        if not filename:
            return
        if not filename.lower().endswith(".pdf"):
            filename += ".pdf"
            if Path(filename).exists() and QMessageBox.question(
                self, "覆盖文件", "该 PDF 已存在，是否覆盖？"
            ) != QMessageBox.StandardButton.Yes:
                return
        output = Path(filename)
        temporary = output.with_name(f".{output.stem}.{uuid.uuid4().hex}.tmp.pdf")
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self.statusBar().showMessage("正在生成 PDF…")
            QApplication.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
            printer = QPrinter(QPrinter.PrinterMode.HighResolution)
            printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
            printer.setOutputFileName(str(temporary))
            printer.setDocName(suggested.stem)
            info = {}

            def get_info(index):
                if index not in info:
                    info[index] = self._print_page_info(index)
                return info[index]

            render_job(printer, list(range(len(self.pages))),
                       lambda i: get_info(i)[1], get_info, self._print_image, True)
            del printer
            os.replace(temporary, output)
            self.statusBar().showMessage(f"PDF 已保存：{output}", 8000)
        except Exception as error:
            QMessageBox.critical(self, "转 PDF 失败", str(error))
        finally:
            QApplication.restoreOverrideCursor()
            if temporary.exists():
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    pass

    def save_page_sequence(self):

        if not self.pages:
            self._close_after_save = False
            QMessageBox.information(
                self,
                "没有页面",
                "当前没有可保存的页面。",
            )
            return

        output_filename, _ = QFileDialog.getSaveFileName(
            self,
            "另存页面序列为 TIF",
            "",
            "TIF 文件 (*.tif *.tiff)",
        )
        if not output_filename:
            self._close_after_save = False
            return

        output_path = Path(output_filename)
        if output_path.suffix.lower() not in (".tif", ".tiff"):
            output_filename += ".tif"
            output_path = Path(output_filename)

        source_paths = {page["filename"] for page in self.pages}
        if str(output_path.resolve()) in {
            str(Path(filename).resolve()) for filename in source_paths
        }:
            self._close_after_save = False
            QMessageBox.warning(
                self,
                "不能覆盖来源文件",
                "另存文件不能覆盖页面来源文件。",
            )
            return

        separators = ("|", "%", "^", "~", ";", "!")
        separator = next(
            (
                candidate for candidate in separators
                if all(candidate not in path for path in source_paths)
            ),
            None,
        )
        if separator is None:
            self._close_after_save = False
            QMessageBox.warning(
                self,
                "无法保存",
                "文件路径包含过多特殊字符，无法安全构造 TIFF 页面列表。",
            )
            return

        page_specs = [
            f"{page['filename']}{separator}{page['source_page']}"
            for page in self.pages
        ]
        worker = MergeWorker(
            page_specs,
            str(output_path),
            expected_pages=len(page_specs),
            separator=separator,
        )
        worker.signals.merge_finished.connect(
            self.on_sequence_saved
        )
        worker.signals.merge_error.connect(
            self.on_sequence_save_error
        )

        worker_id = uuid.uuid4().hex
        self.merge_workers[worker_id] = worker
        self.page_list.setEnabled(False)
        self.open_action.setEnabled(False)
        self.merge_action.setEnabled(False)
        self.save_sequence_action.setEnabled(False)
        self.statusBar().showMessage(
            f"正在保存 {len(page_specs)} 页 TIF..."
        )
        self.thread_pool.start(worker, 5)

    def on_sequence_saved(self, output_filename, page_count):

        self.merge_workers.clear()
        self.page_list.setEnabled(True)
        self.open_action.setEnabled(True)
        self.save_sequence_action.setEnabled(True)
        self.merge_action.setEnabled(True)

        current_row = max(0, min(self.current_page, page_count - 1))
        self.file_token += 1
        self.load_token += 1
        self.pages = [
            {"filename": output_filename, "source_page": index}
            for index in range(page_count)
        ]
        self.current_file = output_filename
        self.page_count = page_count
        self.sequence_modified = False
        self.thumbnail_completed = 0
        self.thumbnail_failed = 0
        self._rebuild_page_items(current_row)
        self.setWindowTitle(
            f"TIFViewer - {Path(output_filename).name}"
        )
        self.load_page(current_row)
        self.load_thumbnails()
        self.statusBar().showMessage(
            f"已保存 {page_count} 页 TIF：{output_filename}"
        )
        QMessageBox.information(
            self,
            "保存完成",
            f"已另存 {page_count} 页 TIF：\n{output_filename}",
        )
        if self._close_after_save:
            self._close_after_save = False
            self.close()

    def on_sequence_save_error(self, error):

        self._close_after_save = False
        self.merge_workers.clear()
        self.page_list.setEnabled(True)
        self.open_action.setEnabled(True)
        self.save_sequence_action.setEnabled(True)
        self.merge_action.setEnabled(True)
        QMessageBox.critical(
            self,
            "保存失败",
            error,
        )

    # --------------------------------------------------------
    # Merge TIFF files
    # --------------------------------------------------------

    def merge_files(self):

        filenames, _ = QFileDialog.getOpenFileNames(
            self,
            "选择要合并的 TIF 文件（按选择顺序合并）",
            "",
            "TIF 文件 (*.tif *.tiff);;所有文件 (*)",
        )

        if len(filenames) < 2:
            if filenames:
                QMessageBox.information(
                    self,
                    "需要多个文件",
                    "请至少选择两个 TIF 文件进行合并。",
                )
            return

        output_filename, _ = QFileDialog.getSaveFileName(
            self,
            "保存合并后的 TIF",
            "",
            "TIF 文件 (*.tif *.tiff)",
        )

        if not output_filename:
            return

        output_path = Path(output_filename)

        if output_path.suffix.lower() not in (".tif", ".tiff"):
            output_filename += ".tif"
            output_path = Path(output_filename)

        input_paths = {
            Path(filename).resolve()
            for filename in filenames
        }

        if output_path.resolve() in input_paths:
            QMessageBox.warning(
                self,
                "不能覆盖输入文件",
                "输出文件不能与任一输入文件相同。",
            )
            return

        worker_id = uuid.uuid4().hex
        worker = MergeWorker(filenames, str(output_path))

        worker.signals.merge_finished.connect(
            self.on_merge_finished
        )
        worker.signals.merge_error.connect(
            self.on_merge_error
        )

        self.merge_workers[worker_id] = worker
        self.merge_action.setEnabled(False)
        self.save_sequence_action.setEnabled(False)

        self.statusBar().showMessage(
            f"正在合并 {len(filenames)} 个 TIF 文件..."
        )

        self.thread_pool.start(worker, 5)

    def on_merge_finished(self, output_filename, page_count):
        # Only one merge is allowed at a time; release its worker reference.
        self.merge_workers.clear()

        self.merge_action.setEnabled(True)
        self.save_sequence_action.setEnabled(True)

        self.statusBar().showMessage(
            f"合并完成：{page_count} 页"
        )

        QMessageBox.information(
            self,
            "合并完成",
            f"已生成 {page_count} 页 TIF：\n{output_filename}",
        )

    def on_merge_error(self, error):

        self.merge_workers.clear()

        self.merge_action.setEnabled(True)
        self.save_sequence_action.setEnabled(True)

        self.statusBar().showMessage("TIF 合并失败")

        QMessageBox.critical(
            self,
            "TIF 合并失败",
            error,
        )

    def open_file(self):

        filename, _ = QFileDialog.getOpenFileName(
            self,
            "打开 TIF 文件",
            "",
            "TIF 文件 (*.tif *.tiff);;所有文件 (*)",
        )

        if filename:
            self.load_file(filename)

    def load_file(self, filename):

        path = Path(filename)

        if path.suffix.lower() not in (
            ".tif",
            ".tiff",
        ):

            QMessageBox.warning(
                self,
                "文件格式错误",
                "目前只支持 TIF 文件。",
            )

            return

        try:

            header = pyvips.Image.new_from_file(
                str(path),
                access="random",
            )

            if header.get_typeof("n-pages") != 0:

                page_count = int(
                    header.get("n-pages")
                )

            else:

                page_count = 1

            page_count = max(1, page_count)

        except Exception as error:

            QMessageBox.critical(
                self,
                "打开失败",
                f"无法读取 TIF 文件：\n{error}",
            )

            return

        if self.sequence_modified:
            answer = QMessageBox.question(
                self,
                "未保存的页面调整",
                "当前页面顺序或页面内容有未保存的调整。继续打开文件会丢弃这些调整，是否继续？",
                QMessageBox.StandardButton.Yes
                | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return

        # A new file invalidates all previous results.
        self.file_token += 1

        self.load_token += 1

        self.current_file = str(path)

        self.sequence_modified = False
        self.page_undo_stack.clear()
        self.undo_pages_action.setEnabled(False)

        self.pages = [
            {
                "filename": str(path),
                "source_page": index,
            }
            for index in range(page_count)
        ]

        self.page_count = len(self.pages)

        self.current_page = -1

        self.thumbnail_completed = 0

        self.thumbnail_failed = 0

        self.image_view.clear_image()

        self.setWindowTitle(
            f"TIFViewer - {path.name}"
        )

        self._rebuild_page_items(0)

        # Load the first full-resolution page first.
        self.load_page(0)

        # Generate thumbnails in background workers.
        self.load_thumbnails()

        self._update_status()

    # --------------------------------------------------------
    # Generate thumbnails
    # --------------------------------------------------------

    def load_thumbnails(self):
        # Keep only a small number of active jobs, even for very long TIFFs.
        # Replacing the sequence discards unstarted jobs from the old sequence.
        self._thumbnail_pending = deque(
            (self.file_token, index, page["filename"], page["source_page"])
            for index, page in enumerate(self.pages)
            if (self.file_token, index) not in self.thumbnail_workers
        )
        self._prioritize_thumbnails()
        self._pump_thumbnails()

    def _prioritize_thumbnails(self):
        if not self._thumbnail_pending:
            return
        viewport = self.page_list.viewport()
        center_row = self.page_list.currentRow()
        for y in range(0, viewport.height(), 20):
            index = self.page_list.indexAt(QPoint(viewport.width() // 2, y))
            if index.isValid():
                center_row = index.row()
                break
        center_row = max(0, center_row)
        current_row = self.page_list.currentRow()
        self._thumbnail_pending = deque(sorted(
            self._thumbnail_pending,
            key=lambda task: (task[1] != current_row, abs(task[1] - center_row)),
        ))

    def _pump_thumbnails(self):
        while not self._closing and self._thumbnail_pending and len(self.thumbnail_workers) < 2:
            token, page_index, filename, source_page = self._thumbnail_pending.popleft()
            if token != self.file_token:
                continue
            worker = ThumbnailLoader(filename, source_page, token, list_index=page_index)
            worker.signals.thumbnail_loaded.connect(self.on_thumbnail_loaded)
            worker.signals.thumbnail_error.connect(self.on_thumbnail_error)
            self.thumbnail_workers[(token, page_index)] = worker
            self.thread_pool.start(worker, -1)

    # --------------------------------------------------------
    # Thumbnail loaded
    # --------------------------------------------------------

    def on_thumbnail_loaded(
        self,
        file_token,
        page_index,
        width,
        height,
        image_format,
        pixel_data,
    ):

        key = (
            file_token,
            page_index,
        )

        self.thumbnail_workers.pop(key, None)
        self._pump_thumbnails()

        # Ignore thumbnails belonging to old files.
        if file_token != self.file_token:
            return

        if page_index >= self.page_list.count():
            return

        try:

            image = create_qimage(
                width,
                height,
                image_format,
                pixel_data,
            )

            pixmap = QPixmap.fromImage(image)

            scaled = pixmap.scaled(
                self.page_list.iconSize(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )

            item = self.page_list.item(page_index)

            item.setIcon(QIcon(scaled))

            self.thumbnail_completed += 1

        except Exception as error:

            self.page_list.item(
                page_index
            ).setToolTip(
                f"缩略图显示失败：{error}"
            )

            self.thumbnail_failed += 1

        self._update_status()

    # --------------------------------------------------------
    # Thumbnail failed
    # --------------------------------------------------------

    def on_thumbnail_error(
        self,
        file_token,
        page_index,
        error,
    ):

        key = (
            file_token,
            page_index,
        )

        self.thumbnail_workers.pop(key, None)
        self._pump_thumbnails()

        if file_token != self.file_token:
            return

        if page_index >= self.page_list.count():
            return

        item = self.page_list.item(page_index)

        item.setToolTip(
            f"缩略图生成失败：{error}"
        )

        self.thumbnail_failed += 1

        self._update_status()

    # --------------------------------------------------------
    # Load one full-resolution page
    # --------------------------------------------------------

    def load_page(self, page_index):

        if page_index < 0:
            return

        if page_index >= self.page_count:
            return

        page = self.pages[page_index]

        self._page_cancel.set()
        self._page_cancel = Event()
        self.load_token += 1

        token = self.load_token

        self.current_page = page_index
        self.current_image_size = None

        worker = PageLoader(
            page["filename"],
            page["source_page"],
            token,
            self._page_cancel,
        )

        worker.signals.page_cancelled.connect(self._on_page_cancelled)
        worker.signals.source_loaded.connect(self.on_source_loaded)

        worker.signals.page_error.connect(
            self.on_page_error
        )

        self.page_workers[token] = worker

        self.statusBar().showMessage(
            f"正在加载第 {page_index + 1} 页..."
        )

        # Higher priority than thumbnail generation.
        self.thread_pool.start(worker, 10)

    # --------------------------------------------------------
    # Page loaded
    # --------------------------------------------------------

    def _on_page_cancelled(self, token):
        self.page_workers.pop(token, None)

    def on_source_loaded(self, token, source, image_format):
        self.page_workers.pop(token, None)
        if token != self.load_token:
            return
        try:
            self.image_view.set_source(source, image_format, self.thread_pool)
            self.image_view.image_item.render_failed.connect(
                lambda error: self.statusBar().showMessage(f"图像显示失败：{error}", 10000)
            )
            self._update_status(source.width, source.height)
        except Exception as error:
            self.on_page_error(token, str(error))

    def on_page_loaded(
        self,
        token,
        width,
        height,
        image_format,
        pixel_data,
    ):

        self.page_workers.pop(token, None)

        # Ignore outdated page results.
        if token != self.load_token:
            return

        try:

            image = create_qimage(
                width,
                height,
                image_format,
                pixel_data,
            )

            self.image_view.set_image(image)

            self._update_status(
                width,
                height,
            )

        except Exception as error:

            self.on_page_error(
                token,
                str(error),
            )

    # --------------------------------------------------------
    # Page loading error
    # --------------------------------------------------------

    def on_page_error(self, token, error):

        self.page_workers.pop(token, None)

        if token != self.load_token:
            return

        self.statusBar().showMessage(
            "页面加载失败"
        )

        QMessageBox.critical(
            self,
            "TIF 页面读取失败",
            error,
        )

    # --------------------------------------------------------
    # Status bar
    # --------------------------------------------------------

    def _update_status(
        self,
        width=None,
        height=None,
    ):

        if self.current_file is None:
            self.statusBar().showMessage("没有页面")
            return

        filename = Path(
            self.current_file
        ).name

        page_text = (
            f"第 {self.current_page + 1}/{self.page_count} 页"
            if self.current_page >= 0
            else "页面未选择"
        )

        if width is not None:
            self.current_image_size = (width, height)

        size_text = (
            f"{self.current_image_size[0]} × {self.current_image_size[1]}"
            if self.current_image_size is not None
            else ""
        )

        zoom_percent = round(self.image_view.transform().m11() * 100)

        modified_text = " | 未保存调整" if self.sequence_modified else ""
        self.statusBar().showMessage(
            f"{filename} | {page_text} | "
            f"{size_text} | {zoom_percent}%{modified_text}"
        )


# ============================================================
# Application entry point
# ============================================================

def main():

    if os.name == "nt":
        # Give the packaged application its own Windows taskbar identity.
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("KHLFYY.TIFViewer")

    app = QApplication(sys.argv)

    app.setApplicationName("TIFViewer")
    app.setWindowIcon(application_icon())

    settings = QSettings("KHLFYY", "TIFViewer")
    window = MainWindow(window_settings=settings)
    window.show_with_saved_state()

    if len(sys.argv) > 1:
        window.load_file(sys.argv[1])

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
