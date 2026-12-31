"""Physical TIFF sizing and Qt printing helpers."""

import math
import struct

from PySide6.QtCore import QSizeF, QRectF, QMarginsF
from PySide6.QtGui import QPageLayout, QPageSize, QPainter


def physical_size_mm(filename, page_index, width, height):
    """Read TIFF resolution tags. Return None when no physical unit is known."""
    try:
        with open(filename, "rb") as stream:
            order = stream.read(2)
            endian = {b"II": "<", b"MM": ">"}[order]

            def read(fmt):
                size = struct.calcsize(endian + fmt)
                return struct.unpack(endian + fmt, stream.read(size))

            magic, = read("H")
            if magic == 42:
                offset, = read("I")
                count_format, offset_format, inline_size, entry_size = "H", "I", 4, 12
                entry_count_format = "I"
            elif magic == 43:
                size, reserved = read("HH")
                if size != 8 or reserved:
                    return None
                offset, = read("Q")
                count_format, offset_format, inline_size, entry_size = "Q", "Q", 8, 20
                entry_count_format = "Q"
            else:
                return None
            for index in range(page_index + 1):
                if not offset:
                    return None
                stream.seek(offset)
                count, = read(count_format)
                if count > 65536:
                    return None
                if index != page_index:
                    stream.seek(count * entry_size, 1)
                    offset, = read(offset_format)
                    continue
                tags = {}
                for _ in range(count):
                    tag, typ = read("HH")
                    length, = read(entry_count_format)
                    value = stream.read(inline_size)
                    if tag not in (282, 283, 296) or length != 1:
                        continue
                    if tag == 296 and typ == 3:
                        tags[tag] = struct.unpack(endian + "H", value[:2])[0]
                    elif tag in (282, 283) and typ == 5:
                        if inline_size >= 8:
                            raw = value[:8]
                        else:
                            resume = stream.tell()
                            stream.seek(struct.unpack(endian + offset_format, value)[0])
                            raw = stream.read(8)
                            stream.seek(resume)
                        numerator, denominator = struct.unpack(endian + "II", raw)
                        if denominator:
                            tags[tag] = numerator / denominator
                unit = tags.get(296, 2)
                if unit not in (2, 3) or not tags.get(282) or not tags.get(283):
                    return None
                mm_per_unit = 25.4 if unit == 2 else 10.0
                size = (width * mm_per_unit / tags[282], height * mm_per_unit / tags[283])
                return size if all(math.isfinite(v) and 1 <= v <= 10000 for v in size) else None
    except (OSError, KeyError, ValueError, struct.error, OverflowError):
        return None
    return None


def page_layout(size_mm, width, height):
    """Use the source size when known, otherwise default to oriented A4."""
    if size_mm is None:
        w, h = (297.0, 210.0) if width > height else (210.0, 297.0)
    else:
        w, h = size_mm
    orientation = (QPageLayout.Orientation.Landscape if w > h
                   else QPageLayout.Orientation.Portrait)
    size = QPageSize(QSizeF(min(w, h), max(w, h)), QPageSize.Unit.Millimeter)
    return QPageLayout(size, orientation, QMarginsF(0, 0, 0, 0))


def draw_print_page(printer, painter, image, size_mm, user_layout=None):
    """Center at physical size, reducing only when the selected sheet is smaller."""
    dpi = printer.resolution()
    paper = printer.pageLayout().fullRectPixels(dpi)
    if user_layout is not None:
        margins = user_layout.margins(QPageLayout.Unit.Millimeter)
        left, top, right, bottom = (round(v * dpi / 25.4) for v in
                                   (margins.left(), margins.top(), margins.right(), margins.bottom()))
        paper = paper.adjusted(left, top, -right, -bottom)
        if paper.width() <= 0 or paper.height() <= 0:
            raise ValueError("页边距超出纸张范围。")
    if size_mm is None:
        scale = min(paper.width() / image.width(), paper.height() / image.height())
        w, h = image.width() * scale, image.height() * scale
    else:
        w, h = (v * dpi / 25.4 for v in size_mm)
        scale = min(1.0, paper.width() / w, paper.height() / h)
        w, h = w * scale, h * scale
    target = QRectF(paper.x() + (paper.width() - w) / 2,
                    paper.y() + (paper.height() - h) / 2, w, h)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    painter.drawImage(target, image)
