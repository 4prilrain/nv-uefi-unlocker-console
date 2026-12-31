"""Custom-painted widgets: hero banner, arc gauge and the GPC x TPC core grid.

Everything here is drawn with QPainter so the dashboard can use gradients, glows and motion that
plain Qt style sheets cannot express. Colours come from the active theme dict (see themes.py).
"""
from __future__ import annotations

import math
import random
from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import (QBrush, QColor, QFont, QFontDatabase, QLinearGradient, QMouseEvent, QPainter,
                           QPainterPath, QPen, QRadialGradient)
from PySide6.QtWidgets import QToolTip, QWidget

from .models import TpcMatrix

UI_FONTS = ["Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI"]
NUM_FONTS = ["Bahnschrift", "Segoe UI Semibold", "Microsoft YaHei UI"]

STATE_TEXT = {
    "ON": "已启用",
    "REC": "可回收",
    "OFF": "熔丝屏蔽，不可回收",
    "DEF": "缺陷核，保留",
}


_FAMILY_CACHE: Dict[str, str] = {}
_FONT_CACHE: Dict[Tuple[str, int, str], QFont] = {}


def pick_font(candidates: List[str], size: int, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    """Resolve a font once and reuse it - paint events run at animation rate, and enumerating
    every installed family on each repaint is expensive."""
    key = (candidates[0], size, str(weight))
    font = _FONT_CACHE.get(key)
    if font is None:
        name = _FAMILY_CACHE.get(candidates[0])
        if name is None:
            families = set(QFontDatabase.families())
            name = next((c for c in candidates if c in families), candidates[-1])
            _FAMILY_CACHE[candidates[0]] = name
        font = QFont(name, size)
        font.setWeight(weight)
        _FONT_CACHE[key] = font
    return font


def _alpha(color: str, alpha: int) -> QColor:
    c = QColor(color)
    c.setAlpha(max(0, min(255, alpha)))
    return c


class HeroPanel(QWidget):
    """Rounded banner with a diagonal gradient, two soft glows and a faint diagonal texture."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._t: Dict[str, str] = {}

    def set_theme(self, theme: Dict[str, str]):
        self._t = theme
        self.update()

    def paintEvent(self, _event):
        if not self._t:
            return
        t = self._t
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(rect, 18, 18)

        grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
        grad.setColorAt(0.0, QColor(t["hero_a"]))
        grad.setColorAt(1.0, QColor(t["hero_b"]))
        p.fillPath(path, grad)

        p.save()
        p.setClipPath(path)
        span = max(rect.width(), rect.height())
        for fx, fy, radius, color, alpha in ((0.88, 0.02, 0.62, t["accent"], 78),
                                             (0.06, 1.05, 0.55, t["accent2"], 52)):
            glow = QRadialGradient(rect.width() * fx, rect.height() * fy, span * radius)
            glow.setColorAt(0.0, _alpha(color, alpha))
            glow.setColorAt(1.0, _alpha(color, 0))
            p.fillRect(rect, glow)
        pen = QPen(_alpha("#ffffff", 9), 1)
        p.setPen(pen)
        step = 28
        x = -rect.height()
        while x < rect.width():
            p.drawLine(int(x), int(rect.bottom()), int(x + rect.height()), int(rect.top()))
            x += step
        p.restore()

        p.setPen(QPen(_alpha(t["accent"], 90), 1))
        p.drawPath(path)


class Gauge(QWidget):
    """270-degree arc gauge with an animated value, an optional amber "recoverable" segment and a big number."""

    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self._t: Dict[str, str] = {}
        self._title = title
        self._text = "—"
        self._caption = ""
        self._value = 0.0
        self._target = 0.0
        self._extra = 0.0
        self._extra_target = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)
        self.setFixedSize(184, 216)

    def sizeHint(self) -> QSize:
        return QSize(184, 216)

    def set_theme(self, theme: Dict[str, str]):
        self._t = theme
        self.update()

    def set_value(self, value: float, extra: float = 0.0, text: Optional[str] = None,
                  caption: Optional[str] = None, animate: bool = True):
        self._target = max(0.0, min(1.0, value))
        self._extra_target = max(0.0, min(1.0 - self._target, extra))
        if text is not None:
            self._text = text
        if caption is not None:
            self._caption = caption
        if animate:
            self._timer.start()
        else:
            self._value, self._extra = self._target, self._extra_target
            self._timer.stop()
            self.update()

    def _tick(self):
        done = True
        for attr, target in (("_value", self._target), ("_extra", self._extra_target)):
            cur = getattr(self, attr)
            diff = target - cur
            if abs(diff) < 0.004:
                setattr(self, attr, target)
            else:
                setattr(self, attr, cur + diff * 0.16)
                done = False
        self.update()
        if done:
            self._timer.stop()

    def paintEvent(self, _event):
        if not self._t:
            return
        t = self._t
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()

        p.setFont(pick_font(UI_FONTS, 10, QFont.Weight.DemiBold))
        p.setPen(QColor(t["muted"]))
        p.drawText(QRectF(0, 0, w, 24), Qt.AlignmentFlag.AlignCenter, self._title)

        side = min(w - 24, h - 86)            # clear air between the title, the ring and the caption
        cx, top = w / 2.0, 40.0
        cy = top + side / 2.0
        ring = QRectF(cx - side / 2.0, top, side, side)
        width = max(9.0, side * 0.075)

        track = QPen(QColor(t["track"]), width)
        track.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(track)
        p.drawArc(ring, 225 * 16, -270 * 16)

        value = min(1.0, self._value)
        if value > 0.002:
            glow = QPen(_alpha(t["accent"], 62), width * 2.3)
            glow.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(glow)
            p.drawArc(ring, 225 * 16, int(-270 * 16 * value))
            grad = QLinearGradient(ring.topLeft(), ring.bottomRight())
            grad.setColorAt(0.0, QColor(t["accent2"]))
            grad.setColorAt(1.0, QColor(t["accent"]))
            arc = QPen(QBrush(grad), width)
            arc.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(arc)
            p.drawArc(ring, 225 * 16, int(-270 * 16 * value))

        extra = min(1.0 - value, self._extra)
        if extra > 0.002:
            seg = QPen(_alpha(t["warn"], 210), width)
            seg.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(seg)
            p.drawArc(ring, int((225 - 270 * value) * 16), int(-270 * 16 * extra))

        p.setPen(QColor(t["text"]))
        p.setFont(pick_font(NUM_FONTS, max(14, int(side * 0.25)), QFont.Weight.Bold))
        p.drawText(QRectF(ring.left(), cy - side * 0.24, side, side * 0.36),
                   Qt.AlignmentFlag.AlignCenter, self._text)
        p.setPen(QColor(t["muted"]))
        p.setFont(pick_font(UI_FONTS, 9))
        p.drawText(QRectF(0, top + side + 14, w, 24), Qt.AlignmentFlag.AlignCenter, self._caption)


class CoreGrid(QWidget):
    """GPC x TPC matrix: glowing enabled cores, pulsing recoverable ones, dim fused-off ones."""

    LABEL_W = 54
    HEAD_H = 26
    CELL_W = 46
    CELL_H = 24
    GAP = 6
    LEGEND_H = 32

    def __init__(self, parent=None):
        super().__init__(parent)
        self._t: Dict[str, str] = {}
        self._mx: Optional[TpcMatrix] = None
        self._cells: List[Tuple[QRectF, str]] = []
        self._phase = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(50)
        self._timer.timeout.connect(self._pulse)
        self.setMouseTracking(True)

    def set_theme(self, theme: Dict[str, str]):
        self._t = theme
        self.update()

    def set_matrix(self, mx: Optional[TpcMatrix]):
        self._mx = mx
        self._cells = []
        if mx and mx.rec_tpc:
            self._timer.start()      # pulse the recoverable cells
        else:
            self._timer.stop()
        self.updateGeometry()
        self.update()

    def _pulse(self):
        self._phase = (self._phase + 0.045) % 1.0
        self.update()

    def sizeHint(self) -> QSize:
        mx = self._mx
        cols = mx.tpc_per_gpc if mx and mx.tpc_per_gpc else 6
        rows = len(mx.rows) if mx and mx.rows else 5
        return QSize(int(self.LABEL_W + cols * (self.CELL_W + self.GAP) + 8),
                     int(self.HEAD_H + rows * (self.CELL_H + self.GAP) + self.LEGEND_H))

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def mouseMoveEvent(self, event: QMouseEvent):
        pos = event.position()
        for rect, text in self._cells:
            if rect.contains(pos):
                QToolTip.showText(event.globalPosition().toPoint(), text, self)
                return
        QToolTip.hideText()

    def paintEvent(self, _event):
        if not self._t:
            return
        t = self._t
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        mx = self._mx
        if mx is None or not mx.rows:
            p.setPen(QColor(t["muted"]))
            p.setFont(pick_font(UI_FONTS, 10))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "运行「深度诊断」后在这里显示 GPC × TPC 核心矩阵")
            return

        self._cells = []
        cols = max(len(r) for r in mx.rows)
        p.setFont(pick_font(UI_FONTS, 9, QFont.Weight.DemiBold))
        p.setPen(QColor(t["muted"]))
        for c in range(cols):
            x = self.LABEL_W + c * (self.CELL_W + self.GAP)
            p.drawText(QRectF(x, 0, self.CELL_W, self.HEAD_H - 8), Qt.AlignmentFlag.AlignCenter, f"T{c}")

        pulse = 0.5 + 0.5 * math.sin(self._phase * 2 * math.pi)
        for r, row in enumerate(mx.rows):
            y = self.HEAD_H + r * (self.CELL_H + self.GAP)
            p.setPen(QColor(t["muted"]))
            p.drawText(QRectF(0, y, self.LABEL_W - 10, self.CELL_H), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                       f"GPC{r}")
            for c, state in enumerate(row):
                x = self.LABEL_W + c * (self.CELL_W + self.GAP)
                rect = QRectF(x, y, self.CELL_W, self.CELL_H)
                self._cells.append((rect, f"GPC{r} · TPC{c}：{state}（{STATE_TEXT.get(state, '未知')}）"))
                self._cell(p, rect, state, pulse)

        legend_y = self.HEAD_H + len(mx.rows) * (self.CELL_H + self.GAP) + 12
        x = self.LABEL_W
        p.setFont(pick_font(UI_FONTS, 9))
        for state, label in (("ON", "已启用"), ("REC", "可回收"), ("OFF", "熔丝屏蔽"), ("DEF", "缺陷")):
            chip = QRectF(x, legend_y + 4, 14, 14)
            self._chip(p, chip, state, pulse)
            p.setPen(QColor(t["muted"]))
            p.drawText(QRectF(x + 20, legend_y, 90, 22), Qt.AlignmentFlag.AlignVCenter, label)
            x += 26 + p.fontMetrics().horizontalAdvance(label)

    def _fill_for(self, state: str, pulse: float) -> Tuple[QColor, QColor, QColor]:
        t = self._t
        if state == "ON":
            return _alpha(t["accent"], 70), QColor(t["accent"]), QColor(t["accent_text"])
        if state == "REC":
            return _alpha(t["warn"], int(40 + 70 * pulse)), _alpha(t["warn"], 235), QColor(t["warn"])
        if state == "DEF":
            return _alpha(t["err"], 46), _alpha(t["err"], 200), QColor(t["err"])
        return QColor(t["panel2"]), QColor(t["border"]), QColor(t["muted"])

    def _cell(self, p: QPainter, rect: QRectF, state: str, pulse: float):
        halo, edge, text_color = self._fill_for(state, pulse)
        p.setPen(Qt.PenStyle.NoPen)
        if state in ("ON", "REC"):
            for grow, alpha in ((7, 26), (4, 46)):
                p.setBrush(_alpha(edge.name(), alpha))
                p.drawRoundedRect(rect.adjusted(-grow, -grow, grow, grow), 9, 9)
        path = QPainterPath()
        path.addRoundedRect(rect, 7, 7)
        if state == "ON":
            grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
            grad.setColorAt(0.0, QColor(self._t["accent2"]))
            grad.setColorAt(1.0, QColor(self._t["accent"]))
            p.setBrush(QBrush(grad))
        else:
            p.setBrush(halo)
        p.drawPath(path)
        pen = QPen(edge, 1.4)
        if state == "REC":
            pen.setStyle(Qt.PenStyle.DashLine)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        p.setPen(text_color)
        p.setFont(pick_font(UI_FONTS, 9, QFont.Weight.Bold))
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, state)

    def _chip(self, p: QPainter, rect: QRectF, state: str, pulse: float):
        halo, edge, _ = self._fill_for(state, pulse)
        p.setPen(QPen(edge, 1.2))
        p.setBrush(halo)
        p.drawRoundedRect(rect, 4, 4)


def _star_path(radius: float) -> QPainterPath:
    """Five-pointed star centred on the origin."""
    path = QPainterPath()
    for i in range(10):
        angle = -math.pi / 2 + i * math.pi / 5
        r = radius if i % 2 == 0 else radius * 0.45
        point = QPointF(math.cos(angle) * r, math.sin(angle) * r)
        if i == 0:
            path.moveTo(point)
        else:
            path.lineTo(point)
    path.closeSubpath()
    return path


class StarBurst(QWidget):
    """Cosmetic overlay: a handful of stars pop out of a point, drift away and fade out.

    It never takes mouse events, so whatever is underneath stays clickable.
    """

    DURATION = 1.4          # seconds
    TICK = 0.016

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setProperty("role", "fx")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._t: Dict[str, str] = {}
        self._parts: List[Dict[str, float]] = []
        self._time = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(int(self.TICK * 1000))
        self._timer.timeout.connect(self._tick)
        self.hide()

    def set_theme(self, theme: Dict[str, str]):
        self._t = theme
        self.update()

    def burst(self, origin: QPointF, count: int = 18):
        parent = self.parentWidget()
        if parent is not None:
            self.setGeometry(parent.rect())
        self._parts = []
        for _ in range(count):
            angle = -math.pi / 2 + random.uniform(-1.25, 1.25)      # mostly upwards
            speed = random.uniform(150.0, 330.0)
            self._parts.append({
                "x": origin.x(), "y": origin.y(),
                "vx": math.cos(angle) * speed, "vy": math.sin(angle) * speed,
                "size": random.uniform(7.0, 16.0), "rot": random.uniform(0.0, 360.0),
                "spin": random.uniform(-260.0, 260.0), "delay": random.uniform(0.0, 0.16),
                "gold": 1.0 if random.random() < 0.7 else 0.0,
            })
        self._time = 0.0
        self.raise_()
        self.show()
        self._timer.start()
        self.update()

    def _tick(self):
        self._time += self.TICK
        if self._time >= self.DURATION:
            self._timer.stop()
            self._parts = []
            self.hide()
            return
        self.update()

    def paintEvent(self, _event):
        if not self._parts or not self._t:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        for part in self._parts:
            t = self._time - part["delay"]
            if t <= 0:
                continue
            life = min(1.0, t / (self.DURATION - part["delay"]))
            x = part["x"] + part["vx"] * t
            y = part["y"] + part["vy"] * t + 240.0 * t * t       # gravity pulls the burst back down
            size = part["size"] * (0.55 + 0.45 * min(1.0, t / 0.12))
            p.save()
            p.translate(x, y)
            p.rotate(part["rot"] + part["spin"] * t)
            p.setBrush(_alpha("#ffd34d" if part["gold"] else self._t["accent2"], int(255 * (1.0 - life) ** 1.5)))
            p.drawPath(_star_path(size))
            p.restore()
