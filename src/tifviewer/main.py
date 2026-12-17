
import sys
from pathlib import Path

import pyvips

from PySide6.QtCore import (
    Qt,
    QObject,
    Signal,
    QRunnable,
    QThreadPool,
)
from PySide6.QtGui import (
    QAction,
    QImage,
    QPainter,
    QPixmap,
    QTransform,
)
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QGraphicsScene,
    QGraphicsView,
    QGraphicsPixmapItem,
    QLabel,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QSplitter,
    QToolBar,
    QVBoxLayout,
    QWidget,
)


# ============================================================
# Background TIFF page loader
# ============================================================

class WorkerSignals(QObject):
    loaded = Signal(int, int, int, str, bytes)
    error = Signal(int, str)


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

            # Convert non-8-bit data to 8-bit for display.
            if image.format != "uchar":
                image = image.cast("uchar")

            # Handle CMYK images by converting them to RGB.
            if (
                image.bands == 4
                and str(image.interpretation).lower() == "cmyk"
            ):
                image = image.colourspace("srgb")

            # Determine the image format.
            if image.bands == 1:
                image_format = "gray"

            elif image.bands == 2:
                # Grayscale + alpha: use the grayscale channel.
                image = image.extract_band(0)
                image_format = "gray"

            elif image.bands == 3:
                image_format = "rgb"

            elif image.bands == 4:
                image_format = "rgba"

            else:
                raise ValueError(
                    f"Unsupported TIFF channel count: {image.bands}"
                )

            # Decode only the requested page.
            pixel_data = image.write_to_memory()

            self.signals.loaded.emit(
                self.token,
                image.width,
                image.height,
                image_format,
                pixel_data,
            )

        except Exception as error:
            self.signals.error.emit(
                self.token,
                str(error),
            )


# ============================================================
# Image display area
# ============================================================

class ImageView(QGraphicsView):

    def __init__(self, parent=None):
        super().__init__(parent)

        self.scene = QGraphicsScene(self)
        self.setScene(self.scene)

        self.image_item = None
        self.fit_mode = True

        self.setBackgroundBrush(Qt.GlobalColor.darkGray)

        self.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
        )

        self.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )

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

        self.load_token = 0
        self.workers = {}

        self.thread_pool = QThreadPool(self)
        self.thread_pool.setMaxThreadCount(2)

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

        # Left page list.
        left_widget = QWidget()

        left_layout = QVBoxLayout(left_widget)

        page_label = QLabel("页面")

        self.page_list = QListWidget()

        self.page_list.currentRowChanged.connect(
            self.load_page
        )

        left_layout.addWidget(page_label)
        left_layout.addWidget(self.page_list)

        left_widget.setMinimumWidth(160)

        # Right image view.
        self.image_view = ImageView()

        splitter.addWidget(left_widget)
        splitter.addWidget(self.image_view)

        splitter.setSizes([200, 1000])

        self.setCentralWidget(splitter)

    # --------------------------------------------------------
    # Actions
    # --------------------------------------------------------

    def _create_actions(self):

        self.open_action = QAction("打开 TIFF", self)

        self.open_action.setShortcut("Ctrl+O")

        self.open_action.triggered.connect(
            self.open_file
        )

        self.fit_action = QAction("适应窗口", self)

        self.fit_action.triggered.connect(
            self.image_view.fit_to_window
        )

        self.actual_size_action = QAction("100%", self)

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
    # Open TIFF file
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

        if path.suffix.lower() not in (".tif", ".tiff"):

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
                page_count = int(header.get("n-pages"))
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

        self.current_file = str(path)
        self.page_count = page_count

        self.current_page = -1

        self.setWindowTitle(
            f"TIFViewer - {path.name}"
        )

        # Populate page list without triggering page loading.
        self.page_list.blockSignals(True)

        self.page_list.clear()

        for index in range(page_count):
            self.page_list.addItem(
                f"Page {index + 1}"
            )

        self.page_list.setCurrentRow(0)

        self.page_list.blockSignals(False)

        self.load_page(0)

    # --------------------------------------------------------
    # Load one page in background
    # --------------------------------------------------------

    def load_page(self, page_index):

        if self.current_file is None:
            return

        if page_index < 0 or page_index >= self.page_count:
            return

        self.load_token += 1

        token = self.load_token

        self.current_page = page_index

        self.statusBar().showMessage(
            f"正在加载第 {page_index + 1} / {self.page_count} 页..."
        )

        worker = PageLoader(
            self.current_file,
            page_index,
            token,
        )

        worker.signals.loaded.connect(
            self.on_page_loaded
        )

        worker.signals.error.connect(
            self.on_page_error
        )

        self.workers[token] = worker

        self.thread_pool.start(worker)

    # --------------------------------------------------------
    # Page loading completed
    # --------------------------------------------------------

    def on_page_loaded(
        self,
        token,
        width,
        height,
        image_format,
        pixel_data,
    ):

        self.workers.pop(token, None)

        # Ignore old loading results.
        if token != self.load_token:
            return

        if image_format == "gray":

            qt_format = QImage.Format.Format_Grayscale8
            channels = 1

        elif image_format == "rgb":

            qt_format = QImage.Format.Format_RGB888
            channels = 3

        else:

            qt_format = QImage.Format.Format_RGBA8888
            channels = 4

        bytes_per_line = width * channels

        image = QImage(
            pixel_data,
            width,
            height,
            bytes_per_line,
            qt_format,
        ).copy()

        if image.isNull():

            QMessageBox.warning(
                self,
                "显示失败",
                "无法创建图像显示对象。",
            )

            return

        pixmap = QPixmap.fromImage(image)

        self.image_view.set_image(pixmap)

        self.statusBar().showMessage(
            f"{Path(self.current_file).name} | "
            f"第 {self.current_page + 1}/{self.page_count} 页 | "
            f"{width} × {height}"
        )

    # --------------------------------------------------------
    # Page loading failed
    # --------------------------------------------------------

    def on_page_error(self, token, error):

        self.workers.pop(token, None)

        if token != self.load_token:
            return

        self.statusBar().showMessage("页面加载失败")

        QMessageBox.critical(
            self,
            "TIFF 页面读取失败",
            error,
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
