"""Shared interface styling and Lucide toolbar icons."""

from pathlib import Path
from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer


BRANDING_DIR = Path(__file__).parent / "assets" / "branding"


def application_icon():
    return QIcon(str(BRANDING_DIR / "app.ico"))


def logo_pixmap():
    return QPixmap(str(BRANDING_DIR / "logo.png"))


def toolbar_icon(name):
    path = Path(__file__).parent / "assets" / "icons" / (name + ".svg")
    svg = path.read_bytes().replace(b"currentColor", b"#385475")
    renderer = QSvgRenderer(QByteArray(svg))
    pixmap = QPixmap(80, 80)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(painter, QRectF(0, 0, 80, 80))
    painter.end()
    return QIcon(pixmap)


APP_STYLE = """
QMainWindow { background: #f3f6fa; }
QMenuBar { background: #f3f6fa; color: #26384e; padding: 3px 6px; }
QMenuBar::item { padding: 4px 9px; border-radius: 4px; }
QMenuBar::item:selected { background: #dce7f4; }
QMenu { background: #f8fafc; color: #26384e; border: 1px solid #c7d2df; }
QMenu::item { padding: 6px 24px 6px 12px; }
QMenu::item:selected { background: #dce7f4; }
QToolBar {
    background: #f8fafc;
    border-top: 1px solid #d7dfe9;
    border-bottom: 1px solid #c7d2df;
    spacing: 3px;
    padding: 4px 8px;
}
QToolBar QToolButton {
    color: #26384e;
    background: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 5px 8px;
    min-width: 42px;
}
QToolBar QToolButton:hover { background: #e1ebf7; border-color: #c1d3e8; }
QToolBar QToolButton:pressed { background: #cbdcf0; }
QToolBar QToolButton:disabled { color: #8391a2; }
QToolBar::separator { background: #c7d2df; width: 1px; margin: 8px 5px; }
QWidget#thumbnailPanel { background: #eef2f7; }
QLabel#thumbnailTitle { color: #344961; padding: 6px; font-weight: 600; }
QListWidget#pageList { background: #dce3ec; color: #30445b; border: 1px solid #c2cedc; border-radius: 5px; }
QListWidget#pageList::item { border: 1px solid transparent; border-radius: 5px; }
QListWidget#pageList::item:hover { background: #ccd9e8; }
QListWidget#pageList::item:selected { background: #c2d7f1; border: 1px solid #5885bc; color: #193e69; }
QSplitter::handle { background: #c7d2df; width: 4px; }
QStatusBar { background: #f3f6fa; color: #40556d; border-top: 1px solid #c7d2df; }
"""
