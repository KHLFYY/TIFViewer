"""Asynchronous, viewport-sized TIFF rendering with libvips."""
from threading import Event

from PySide6.QtCore import QObject, QRunnable, QRectF, Qt, Signal, Slot
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QGraphicsObject, QGraphicsItem


class RenderSignals(QObject):
    finished = Signal(object, object, str)


class RegionRender(QRunnable):
    def __init__(self, source, image_format, key, cancelled):
        super().__init__()
        self.source = source
        self.image_format = image_format
        self.key = key
        self.cancelled = cancelled
        self.signals = RenderSignals()

    def run(self):
        x, y, width, height, out_width, out_height = self.key
        try:
            if self.cancelled.is_set():
                return
            image = self.source.crop(x, y, width, height)
            if (out_width, out_height) != (width, height):
                image = image.resize(out_width / width, vscale=out_height / height,
                                     kernel="lanczos3")
            pixels = image.write_to_memory()
            if self.cancelled.is_set():
                return
            formats = {
                "gray": (QImage.Format.Format_Grayscale8, 1),
                "rgb": (QImage.Format.Format_RGB888, 3),
                "rgba": (QImage.Format.Format_RGBA8888, 4),
            }
            fmt, bands = formats[self.image_format]
            result = QImage(pixels, image.width, image.height, image.width * bands, fmt).copy()
            if result.isNull():
                raise RuntimeError("无法创建显示图像")
            self.signals.finished.emit(self.key, result, "")
        except Exception as error:
            self.signals.finished.emit(self.key, None, str(error))


class RegionDrawingItem(QGraphicsObject):
    """Keep a lazy source and at most one rendered viewport in memory."""
    render_failed = Signal(str)
    def __init__(self, source, image_format, pool):
        super().__init__()
        self.source = source
        self.image_format = image_format
        self.pool = pool
        self._cache_key = None
        self._cache = None
        self._worker = None
        self._cancel = Event()
        self._failed_key = None
        cancel = self._cancel
        self.destroyed.connect(lambda: cancel.set())
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemUsesExtendedStyleOption)

    def boundingRect(self):
        return QRectF(0, 0, self.source.width, self.source.height)

    def paint(self, painter, option, widget=None):
        transform = painter.deviceTransform()
        scale = (transform.m11() ** 2 + transform.m12() ** 2) ** 0.5
        if scale <= 0:
            return
        rect = option.exposedRect.intersected(self.boundingRect()).toAlignedRect()
        if rect.isEmpty():
            return
        # Native pixels suffice at 100% and above. At smaller scales render
        # at the current display resolution to preserve thin-line coverage.
        ratio = min(scale, 1.0)
        key = (rect.x(), rect.y(), rect.width(), rect.height(),
               max(1, round(rect.width() * ratio)),
               max(1, round(rect.height() * ratio)))
        if self._cache is not None:
            x, y, width, height, _, _ = self._cache_key
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            painter.drawImage(QRectF(x, y, width, height), self._cache)
            painter.restore()
        if key != self._cache_key and key != self._failed_key and self._worker is None:
            self._worker = RegionRender(self.source, self.image_format, key, self._cancel)
            self._worker.signals.finished.connect(self._render_finished)
            self.pool.start(self._worker, 5)

    @Slot(object, object, str)
    def _render_finished(self, key, image, error):
        self._worker = None
        if self._cancel.is_set():
            return
        if error:
            self._failed_key = key
            self.render_failed.emit(error)
        else:
            self._cache_key = key
            self._cache = image
        self.update()
