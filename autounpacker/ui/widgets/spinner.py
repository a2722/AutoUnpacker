# -*- coding: utf-8 -*-
"""加载转圈遮罩（SpinnerOverlay）+ 事件泵助手。

用途：日志多时切换筛选/范围/任务，内容区需要几百毫秒到数秒才渲染完。加载期间在
内容区（表格/日志视图）上盖一层与表面同色的遮罩并画一个旋转圆弧，旧内容不再定格
在下面；加载结束立刻隐藏并停掉定时器 —— **待机零动画**（不显示时不跑任何定时器，
不抢注意力）。

约定：
- 只在宿主控件**可见**时启用分块/泵事件（不可见页面的后台装载仍同步完成，不额外
  处理事件循环）；
- 延迟 `delay_ms`（默认 80ms）后才显示：快装载（少于延迟）完全看不到遮罩、不闪；
- 显示后每 16ms 推进一次角度（60fps，360°/秒），只在可见期间运行。
"""
import time

from PyQt5.QtCore import (QEvent, QEventLoop, QPointF, QRectF, Qt, QTimer)
from PyQt5.QtGui import QColor, QPainter, QPen
from PyQt5.QtWidgets import QApplication, QWidget

from .. import style as ui_style


def pump_ui_events():
    """处理一轮事件循环（排除用户输入）：让转圈定时器与重绘有机会跑起来。

    装载期间宿主会暂停 drain / 任务表刷新定时器，这里只推进计时器与绘制，不会
    因为鼠标点击在装载中途重入其它页面逻辑。任何异常一律吞掉。
    """
    try:
        app = QApplication.instance()
        if app is not None:
            app.processEvents(QEventLoop.ExcludeUserInputEvents)
    except Exception:
        pass


class SpinnerOverlay(QWidget):
    """覆盖在内容控件（控件本身或 viewport）上的加载遮罩：转圈 + 「加载中…」。"""

    def __init__(self, target, surface_token="table_bg", parent=None):
        host = target
        try:
            vp = target.viewport()
            if vp is not None:
                host = vp
        except Exception:
            pass
        super().__init__(host)
        self._target = target
        self._host = host
        self._surface_token = str(surface_token or "table_bg")
        self._active = False
        self._chunk = False
        self._delay_ms = 80
        self._started_at = 0.0
        self._last_pump = 0.0
        self._angle = 0
        self._shown_count = 0
        self.setObjectName("spinnerOverlay")
        self.setAttribute(Qt.WA_TransparentForMouseEvents, False)
        self.hide()
        self._spin = QTimer(self)
        self._spin.setInterval(16)
        self._spin.timeout.connect(self._advance)
        try:
            host.installEventFilter(self)
        except Exception:
            pass
        self._sync_geometry()

    # ---- 状态 / 控制 ----
    def begin_loading(self, delay_ms=80):
        """进入加载态：记开始时刻；返回是否启用分块（宿主可见才启用）。"""
        self._delay_ms = max(0, int(80 if delay_ms is None else delay_ms))
        self._started_at = time.monotonic()
        self._last_pump = 0.0
        self._active = True
        try:
            self._chunk = bool(self._host is not None and self._host.isVisible())
        except Exception:
            self._chunk = False
        return self._chunk

    def chunking_active(self):
        return bool(self._active and self._chunk)

    def is_active(self):
        return bool(self._active)

    def was_shown(self):
        """本次/历次加载中遮罩是否真的显示过（测试用）。"""
        return self._shown_count > 0

    def shown_count(self):
        return int(self._shown_count)

    def pump(self):
        """装载循环里的让出点：到延迟时间后显示遮罩并处理一轮事件让转圈跑起来。

        未到延迟（快装载）时什么都不做（不处理事件循环，零副作用）。
        """
        if not self.chunking_active():
            return False
        try:
            now = time.monotonic()
            if not self.isVisible():
                elapsed_ms = (now - self._started_at) * 1000.0
                if elapsed_ms < self._delay_ms:
                    return False
                self._show_now()
            elif (now - self._last_pump) < 0.014:
                # 节流到 ~60fps：渲染循环里高频调用也只按帧推进，别让泵事件吞掉渲染时间
                return False
            pump_ui_events()
            self._last_pump = time.monotonic()
            return True
        except Exception:
            return False

    def end_loading(self):
        """退出加载态：停转圈定时器并隐藏（待机零定时器）。"""
        self._active = False
        self._chunk = False
        try:
            self._spin.stop()
        except Exception:
            pass
        try:
            self.hide()
        except Exception:
            pass

    def is_spinning(self):
        """转圈定时器是否在跑（只在遮罩显示期间为真）。"""
        try:
            return bool(self._spin.isActive())
        except Exception:
            return False

    # ---- 内部 ----
    def _show_now(self):
        if not self._active:
            return
        self._sync_geometry()
        try:
            self.raise_()
            self.show()
        except Exception:
            pass
        self._shown_count += 1
        self._angle = 0
        try:
            if not self._spin.isActive():
                self._spin.start()
        except Exception:
            pass
        self.update()

    def _advance(self):
        self._angle = (self._angle + 6) % 360      # 16ms * 6° ≈ 360°/秒
        if self.isVisible():
            self.update()
        else:
            # 遮罩被外部隐藏（如父级切走）：别让定时器空转
            try:
                self._spin.stop()
            except Exception:
                pass

    def angle(self):
        return int(self._angle)

    def _sync_geometry(self):
        try:
            self.setGeometry(self._host.rect())
        except Exception:
            pass

    def eventFilter(self, obj, event):
        try:
            if obj is self._host and event.type() in (QEvent.Resize, QEvent.Show):
                self._sync_geometry()
        except Exception:
            pass
        return False

    def paintEvent(self, event):
        p = QPainter(self)
        try:
            p.setRenderHint(QPainter.Antialiasing, True)
            w, h = self.width(), self.height()
            if w <= 0 or h <= 0:
                return
            try:
                tk = ui_style.tokens() or {}
            except Exception:
                tk = {}

            def _col(key, fallback):
                c = QColor(str(tk.get(key) or fallback))
                return c if c.isValid() else QColor(fallback)

            # 不透明表面底：盖住旧内容，绝不定格在过时数据上
            bg = _col(self._surface_token, "#252526")
            p.fillRect(self.rect(), bg)
            if w < 36 or h < 24:
                return
            accent = _col("ctl_focus", "#0e639c")
            radius = 9.0
            show_text = h >= 64
            cx = w / 2.0
            cy = h / 2.0 - (7.0 if show_text else 0.0)
            rect = QRectF(cx - radius, cy - radius, radius * 2.0, radius * 2.0)
            track = QColor(accent)
            track.setAlpha(50)
            pen = QPen(track, 2.4)
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            p.drawEllipse(QPointF(cx, cy), radius, radius)
            pen2 = QPen(accent, 2.4)
            pen2.setCapStyle(Qt.RoundCap)
            p.setPen(pen2)
            p.drawArc(rect, int(-self._angle * 16), int(-100 * 16))
            if show_text:
                p.setPen(_col("chip_off_fg", "#9aa4b2"))
                f = p.font()
                f.setPixelSize(11)
                p.setFont(f)
                p.drawText(QRectF(0, cy + radius + 5, w, 18),
                           Qt.AlignHCenter | Qt.AlignTop, "加载中…")
        except Exception:
            pass
        finally:
            p.end()
