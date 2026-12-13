"""Shared Qt artwork and styles for the desktop monitor."""

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QCheckBox, QFrame

LOGO = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 36 36">
<rect width="36" height="36" rx="10" fill="#4f52ce"/>
<path d="M18 5 30 11.5 18 18 6 11.5Z" fill="#a4fae0"/>
<path d="M6 13.6 17 19.6 17 31 6 25Z" fill="#fff"/>
<path d="M19 19.6 30 13.6 30 25 19 31Z" fill="#b6bfff"/>
<path d="M23 20 27 17.8 27 21.8 23 24Z" fill="#4f52ce"/>
</svg>"""

_SYMBOLS = {
    "play": '<path fill="currentColor" d="M6 4 20 12 6 20Z"/>',
    "stop": '<rect x="5" y="5" width="14" height="14" rx="2" fill="currentColor"/>',
    "save": '<path d="M4 3H16L21 8V21H3V3Z M8 3V9H16V3 M7 21V14H17V21"/>',
    "eye": '<path d="M2 12Q12 -3 22 12Q12 27 2 12Z"/><circle cx="12" cy="12" r="3"/>',
    "hide": '<path d="M3 3 21 21 M6 6Q3 9 2 12Q8 21 16 18 M10 5Q17 4 22 12L19 16"/>',
    "folder": '<path d="M2 6Q2 4 4 4H9L12 7H20Q22 7 22 9V18Q22 20 20 20H4Q2 20 2 18Z M2 10H22"/>',
    "detect": '<path d="M8 3H3V8 M16 3H21V8 M8 21H3V16 M16 21H21V16"/><circle cx="12" cy="12" r="4"/>',
    "chat": '<path d="M4 4H20Q22 4 22 6V16Q22 18 20 18H10L5 22V18H4Q2 18 2 16V6Q2 4 4 4Z M7 9H17 M7 13H13"/>',
    "server": '<rect x="2" y="3" width="20" height="8" rx="2"/><rect x="2" y="14" width="20" height="7" rx="2"/><path d="M6 7H7 M6 17.5H7"/>',
    "log": '<path d="M4 6 10 12 4 18 M12 18H20"/>',
    "help": '<circle cx="12" cy="12" r="9"/><path d="M9 9C9 4 18 6 14 11L12 13V14 M12 17V17.2"/>',
}


def icon(name: str, color: str = "#595ecd", size: int = 18) -> QIcon:
    svg = LOGO if name == "logo" else (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
        f'stroke="{color}" stroke-width="1.9" stroke-linejoin="round" stroke-linecap="round">'
        + _SYMBOLS[name].replace("currentColor", color) + "</svg>"
    )
    pixmap = QPixmap(QSize(size, size) * 2)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    QSvgRenderer(svg.encode()).render(painter)
    painter.end()
    pixmap.setDevicePixelRatio(2)
    return QIcon(pixmap)


class Switch(QCheckBox):
    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setOpacity(1 if self.isEnabled() else 0.65)
        top = (self.height() - 18) / 2
        painter.setBrush(QColor("#5053cd" if self.isChecked() else "#b8c2d7"))
        painter.drawRoundedRect(QRectF(0, top, 32, 18), 9, 9)
        painter.setBrush(Qt.GlobalColor.white)
        painter.drawEllipse(QRectF(16 if self.isChecked() else 2, top + 2, 14, 14))
        painter.end()


class Overview(QFrame):
    """A tiny, hand-drawn night landscape behind the live readings."""

    def paintEvent(self, event):
        p = QPainter(self)
        w, h = self.width(), self.height()
        sky = QLinearGradient(0, 0, w, 0)
        sky.setColorAt(0, QColor("#1b2344"))
        sky.setColorAt(0.65, QColor("#272e5d"))
        sky.setColorAt(1, QColor("#5654a7"))
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(sky)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), 15, 15)
        p.drawPath(path)
        p.setClipPath(path)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        p.translate(w, h)
        p.scale(min(w / 950, 1.28) * 3, h / 36)

        def block(x, y, length, height, color):
            p.fillRect(-x - length, -y - height, length, height, QColor(color))

        for x, y in ((6, 28), (21, 33), (42, 28), (50, 20), (73, 27), (86, 18), (65, 33), (35, 18)):
            block(x, y, 1, 1, "#b0baff")
        block(57, 25, 3, 1, "#f2eaff")
        block(58, 24, 1, 3, "#f2eaff")
        block(26, 21, 9, 9, "#fff3c8")
        block(26, 21, 9, 2, "#ffdeac")
        block(10, 23, 20, 1, "#8d81d6")
        block(15, 24, 8, 1, "#8d81d6")
        for offset, heights, color in (
            (0, [16, 14, 11, 10, 9, 12, 15, 17, 14, 12, 10, 8, 8, 6, 3, 2], "#404786"),
            (0, [7, 6, 5, 5, 4, 5, 6, 7, 11, 13, 11, 8, 6, 3, 2], "#313970"),
            (1, [9, 8, 7, 6, 5, 4, 4, 3, 3, 3, 4, 5, 4, 3, 2, 1], "#182340"),
        ):
            for index, height in enumerate(heights):
                x = offset + index * 5
                block(x, 0, 5, height, color)
                if offset:
                    block(x, height, 5, 1, "#51b7a0")
        block(0, 0, 1, 9, "#182340")
        block(0, 9, 1, 1, "#51b7a0")
        for x, y, n, shade in ((51, 9, 2, "#26325a"), (42, 7, 1, "#26325a"), (65, 4, 1, "#1a2547"),
                               (15, 7, 2, "#132443"), (8, 9, 1, "#182950"), (58, 5, 2, "#182543")):
            block(x, y, 1, n * 8, shade)
            for level, radius in enumerate((3, 2, 1)):
                block(x - radius * n, y + (level * 2 + 2) * n, radius * n * 2 + 1, n * 2, shade)
        block(26, 5, 11, 7, "#222344")
        block(28, 7, 2, 3, "#ffc585")
        block(33, 7, 2, 3, "#fff2ab")
        for row in range(4):
            block(24 + row * 2, 12 + row, 15 - row * 4, 1, "#191c3d")
        block(34, 14, 2, 4, "#191c3d")
        p.end()


STYLE = """
QWidget {color:#232941; font-family:'Microsoft YaHei UI','Microsoft YaHei','Segoe UI'; font-size:13px;}
QWidget#body, QScrollArea, QScrollArea > QWidget > QWidget {background:#f3f5fa; border:0;}
QFrame#card, QFrame#footer {background:white; border:1px solid #dfe4ef; border-radius:15px;}
QLabel {background:transparent;}
QLabel#brand {font-family:'Segoe UI'; font-size:23px; font-weight:700; color:#1a2038;}
QLabel#heading {font-size:16px; font-weight:700; color:#1d243e;}
QLabel#muted {color:#67708a; font-size:12px;}
QLabel#label {font-weight:600; color:#39425c;}
QLabel#metric {color:#bdc5e4; font-size:12px;}
QLabel#value {color:white; font-size:21px; font-weight:700;}
QLabel#state {font-weight:600; font-size:12px; padding:5px 10px; border-radius:10px; color:#646d84; background:#e6eaf2;}
QLabel#state[active="true"] {color:#087256; background:#d8f6eb;}
QLabel#symbol {background:#edefff; border-radius:9px;}
QLabel#symbol[green="true"] {background:#dcf7ef;}
QLineEdit, QPlainTextEdit {background:#fbfcff; border:1px solid #d7ddec; border-radius:8px; padding:7px 10px; color:#1e2945; selection-background-color:#5154cb;}
QLineEdit {min-height:21px; font-size:14px;}
QLineEdit:focus {border-color:#565bcc; background:#fff;}
QLineEdit:disabled, QCheckBox:disabled {color:#70768b;}
QPushButton {background:#fff; border:1px solid #d5dbeb; border-radius:8px; padding:8px 14px; font-weight:600;}
QPushButton:hover {background:#f1f3ff; border-color:#a9b1ed; color:#4146af;}
QPushButton:pressed {background:#e4e6fc;}
QPushButton#action {background:#5053cd; color:#fff; border-color:#5053cd; padding:9px 17px;}
QPushButton#action:hover {background:#3a3fae;}
QPushButton#action[active="true"] {background:#bb3e53; border-color:#bb3e53;}
QPushButton#link {background:#f0f2ff; color:#494fc0; border:0; padding:6px 11px; font-size:12px;}
QPushButton#link:hover {background:#e2e6ff;}
QPushButton#quiet {color:#525ab1; background:transparent; border:0; padding:4px;}
QPushButton#quiet:hover {background:#e6ebf8;}
QPushButton:disabled, QPushButton#link:disabled, QPushButton#action:disabled {background:#e7eaf2; border-color:#e1e5ef; color:#9097ad;}
QCheckBox {spacing:6px; color:#535d77; font-size:12px;}
QCheckBox::indicator {width:32px; height:18px; background:transparent; border:none;}
QScrollBar:vertical {background:#f3f5fa; width:10px; margin-left:3px;}
QScrollBar::handle:vertical {background:#bfc6d9; border-radius:3px; min-height:24px;}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {height:0;}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {background:transparent;}
QToolTip {background:#202845; color:white; border:0; padding:6px;}
"""
