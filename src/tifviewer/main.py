
import sys
from pathlib import Path

import pyvips

from PySide6.QtCore import (
    Qt,
    QObject,
    Signal,
    QRunnable,
    QThreadPool,
    QSize,
)
from PySide6.QtGui import (
    QAction,
    QImage,
    QPainter,
    QPixmap,
    QIcon,
    QColor,
)
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QGraphicsScene,
    QGraphicsView,
    QGraphicsPixmapItem,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QListView,
    QMainWindow,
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

    page_error = Signal(
        int, str
    )

    thumbnail_loaded = Signal(
        int, int, int, int, str, object
    )

    thumbnail_error = Signal(
        int, int, str
    )


# ============================================================
# Full-resolution page loader
# ============================================================

class PageLoader(QRunnable):

    def __init__(self, filename, page_index, token):

        super().__init__()

        self.filename = filename
        self.page_index = page_index
        self.token = token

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

            pixel_data = image.write_to_memory()

            self.signals.page_loaded.emit(
                self.token,
                image.width,
                image.height,
                image_format,
                pixel_data,
            )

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
        max_width=120,
        max_height=150,
    ):

        super().__init__()

        self.filename = filename
        self.page_index = page_index
        self.file_token = file_token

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
                self.page_index,
                image.width,
                image.height,
                image_format,
                pixel_data,
            )

        except Exception as error:

            self.signals.thumbnail_error.emit(
                self.file_token,
                self.page_index,
                str(error),
            )


# ============================================================
# Image display area
# ============================================================

class ImageView(QGraphicsView):

    MIN_ZOOM = 0.05
    MAX_ZOOM = 16.0
    WHEEL_ZOOM_FACTOR = 1.15

    def __init__(self, parent=None):

        super().__init__(parent)

        self.scene = QGraphicsScene(self)

        self.setScene(self.scene)

        self.image_item = None

        self.fit_mode = True

        self._middle_drag_position = None

        self.setBackgroundBrush(
            Qt.GlobalColor.darkGray
        )

        self.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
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

    def clear_image(self):

        self.scene.clear()

        self.image_item = None

    def set_image(self, pixmap):

        self.scene.clear()

        self.image_item = QGraphicsPixmapItem(pixmap)

        self.scene.addItem(self.image_item)

        self.scene.setSceneRect(
            self.image_item.boundingRect()
        )

        if self.fit_mode:
            self.fit_to_window()
        else:
            self.show_actual_size()

    def fit_to_window(self):

        if self.image_item is None:
            return

        self.fit_mode = True

        self.resetTransform()

        self.fitInView(
            self.image_item,
            Qt.AspectRatioMode.KeepAspectRatio,
        )

    def show_actual_size(self):

        if self.image_item is None:
            return

        self.fit_mode = False

        self.resetTransform()

        self.centerOn(self.image_item)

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

        event.accept()

    def mousePressEvent(self, event):

        if (
            event.button() == Qt.MouseButton.MiddleButton
            and self.image_item is not None
        ):
            self._middle_drag_position = event.position().toPoint()
            self.fit_mode = False
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return

        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):

        if self._middle_drag_position is not None:
            position = event.position().toPoint()
            delta = position - self._middle_drag_position
            self._middle_drag_position = position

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
            event.button() == Qt.MouseButton.MiddleButton
            and self._middle_drag_position is not None
        ):
            self._middle_drag_position = None
            self.unsetCursor()
            event.accept()
            return

        super().mouseReleaseEvent(event)

    def resizeEvent(self, event):

        super().resizeEvent(event)

        if self.fit_mode:
            self.fit_to_window()


# ============================================================
# Main window
# ============================================================

class MainWindow(QMainWindow):

    def __init__(self):

        super().__init__()

        self.setWindowTitle("TIFViewer")

        self.resize(1200, 800)

        self.current_file = None

        self.page_count = 0

        self.current_page = -1

        # Tokens prevent old background results from
        # overwriting a newly opened file or selected page.
        self.file_token = 0

        self.load_token = 0

        # Keep worker references alive until completion.
        self.page_workers = {}

        self.thumbnail_workers = {}

        self.thread_pool = QThreadPool(self)

        self.thread_pool.setMaxThreadCount(2)

        self.thumbnail_completed = 0

        self.thumbnail_failed = 0

        self._create_ui()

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

        left_layout = QVBoxLayout(left_widget)

        left_layout.setContentsMargins(5, 5, 5, 5)

        page_label = QLabel("页面缩略图")

        page_label.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )

        self.page_list = QListWidget()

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

        self.page_list.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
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

        left_layout.addWidget(page_label)

        left_layout.addWidget(self.page_list)

        left_widget.setMinimumWidth(170)

        # Right image display area.
        self.image_view = ImageView()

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
            "打开 TIFF",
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

        self.fit_action.triggered.connect(
            self.image_view.fit_to_window
        )

        self.actual_size_action = QAction(
            "100%",
            self,
        )

        self.actual_size_action.triggered.connect(
            self.image_view.show_actual_size
        )

    # --------------------------------------------------------
    # Toolbar
    # --------------------------------------------------------

    def _create_toolbar(self):

        toolbar = QToolBar("主工具栏")

        toolbar.setMovable(False)

        self.addToolBar(toolbar)

        toolbar.addAction(self.open_action)

        toolbar.addSeparator()

        toolbar.addAction(self.fit_action)

        toolbar.addAction(self.actual_size_action)

    # --------------------------------------------------------
    # Menu
    # --------------------------------------------------------

    def _create_menu(self):

        file_menu = self.menuBar().addMenu("文件")

        file_menu.addAction(self.open_action)

    # --------------------------------------------------------
    # Open TIFF
    # --------------------------------------------------------

    def open_file(self):

        filename, _ = QFileDialog.getOpenFileName(
            self,
            "打开 TIFF 文件",
            "",
            "TIFF Files (*.tif *.tiff);;All Files (*)",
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
                "目前只支持 TIFF 文件。",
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
                f"无法读取 TIFF 文件：\n{error}",
            )

            return

        # A new file invalidates all previous results.
        self.file_token += 1

        self.load_token += 1

        self.current_file = str(path)

        self.page_count = page_count

        self.current_page = -1

        self.thumbnail_completed = 0

        self.thumbnail_failed = 0

        self.image_view.clear_image()

        self.setWindowTitle(
            f"TIFViewer - {path.name}"
        )

        # Create thumbnail list items.
        self.page_list.blockSignals(True)

        self.page_list.clear()

        for index in range(page_count):

            placeholder = QPixmap(112, 144)

            placeholder.fill(
                QColor("#eeeeee")
            )

            item = QListWidgetItem(
                QIcon(placeholder),
                f"Page {index + 1}",
            )

            item.setTextAlignment(
                Qt.AlignmentFlag.AlignHCenter
            )

            item.setToolTip(
                f"第 {index + 1} 页"
            )

            item.setSizeHint(
                QSize(148, 180)
            )

            self.page_list.addItem(item)

        self.page_list.setCurrentRow(0)

        self.page_list.blockSignals(False)

        # Load the first full-resolution page first.
        self.load_page(0)

        # Generate thumbnails in background workers.
        self.load_thumbnails()

        self._update_status()

    # --------------------------------------------------------
    # Generate thumbnails
    # --------------------------------------------------------

    def load_thumbnails(self):

        if self.current_file is None:
            return

        current_file_token = self.file_token

        filename = self.current_file

        for page_index in range(self.page_count):

            worker = ThumbnailLoader(
                filename,
                page_index,
                current_file_token,
            )

            worker.signals.thumbnail_loaded.connect(
                self.on_thumbnail_loaded
            )

            worker.signals.thumbnail_error.connect(
                self.on_thumbnail_error
            )

            key = (
                current_file_token,
                page_index,
            )

            self.thumbnail_workers[key] = worker

            # Lower priority than full-resolution page loading.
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

        if self.current_file is None:
            return

        if page_index < 0:
            return

        if page_index >= self.page_count:
            return

        self.load_token += 1

        token = self.load_token

        self.current_page = page_index

        worker = PageLoader(
            self.current_file,
            page_index,
            token,
        )

        worker.signals.page_loaded.connect(
            self.on_page_loaded
        )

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

            pixmap = QPixmap.fromImage(image)

            self.image_view.set_image(pixmap)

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
            "TIFF 页面读取失败",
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

            size_text = (
                f"{width} × {height}"
            )

        else:

            size_text = ""

        thumbnail_text = (
            f"缩略图 {self.thumbnail_completed}/"
            f"{self.page_count}"
        )

        if self.thumbnail_failed:

            thumbnail_text += (
                f"（失败 {self.thumbnail_failed}）"
            )

        self.statusBar().showMessage(
            f"{filename} | {page_text} | "
            f"{size_text} | {thumbnail_text}"
        )


# ============================================================
# Application entry point
# ============================================================

def main():

    app = QApplication(sys.argv)

    app.setApplicationName("TIFViewer")

    window = MainWindow()

    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
