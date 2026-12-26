# -*- coding: utf-8 -*-
"""任务表：TaskModel（FINAL-SPEC §2.3 列定义）+ TaskTable + 状态胶囊委托。"""

from PyQt5.QtWidgets import (QTableView, QHeaderView, QAbstractItemView,
                             QStyledItemDelegate, QStyleOptionViewItem,
                             QStyle, QWidget, QHBoxLayout, QPushButton)
from PyQt5.QtCore import (Qt, QRectF, pyqtSignal, QAbstractTableModel,
                          QModelIndex)
from PyQt5.QtGui import QPainter, QBrush, QPen, QPalette, QFont

from ..style import PALETTE
from .common import (_task_state_key, _task_rows_signature, _row_file,
                     _row_out, _fmt_size, _fmt_cost, _fmt_pwd, _qcolor,
                     _tk, _pill_colors)
from .inputs import Glyph
# ---- 任务表 ----
_STATE_TEXT = {
    "queued": "排队", "extracting": "解压中", "need_password": "待密码",
    "done": "已完成", "failed": "失败", "canceled": "已取消",
}

# 行内动作图标表：kind -> (glyph, tooltip)。动作集合与任务详情弹窗**同一真源**
# （dialogs.task_details.task_action_set），这里只把文字按钮换成图标按钮：
# 已完成行不再出现「重试」，失败 / 待密码行则能直接在行内「忽略 / 从队列移除」
# （用户 2026-09-29 定稿：动作随状态变化）。
_ROW_ACT = {
    "details": ("info", "详细信息"),
    "open_dir": ("external", "打开输出目录"),
    "retry": ("refresh", "重试"),
    "mark_done": ("check", "忽略（手动转为完成）"),
    "ignore": ("close", "从队列移除"),
}
_ROW_ACT_FALLBACK = ("details", "open_dir", "retry")
# 小表一次性建全行内按钮（兼容测试/小列表）；大表只给当前可见区 ± 缓冲建控件，
# 否则历史视图 500 行会创建 ~2000 个 QPushButton/Glyph，切换时明显卡顿。
_ACTIONS_EAGER_MAX = 60


def _action_kinds_for_task(task):
    """按任务 dict 计算行内动作（唯一真源 task_actions）；只对需要的状态查源文件。"""
    try:
        from ..task_actions import source_exists, task_action_set
    except Exception:
        return list(_ROW_ACT_FALLBACK)
    try:
        state = _task_state_key(task or {})
        src_exists = False
        if state in ("need_password", "failed", "canceled"):
            src_exists = bool(source_exists(task or {}))
        kinds = [k for k, _l, _r in task_action_set(state, src_exists)]
    except Exception:
        return list(_ROW_ACT_FALLBACK)
    picked = [k for k in kinds if k in _ROW_ACT and k != "details"]
    return ["details"] + picked


class TaskModel(QAbstractTableModel):
    """任务表数据模型：列见 FINAL-SPEC §2.3；UserRole=task id，ToolTip=完整文件名/输出路径。"""

    HEADERS = ("状态", "文件", "大小", "密码", "耗时", "输出去向", "")
    (COL_STATE, COL_FILE, COL_SIZE, COL_PWD, COL_COST, COL_OUT, COL_ACT) = range(7)
    STATE_ROLE = Qt.UserRole + 1

    # 每列内容对齐：单元格与表头文字共用同一口径（表头文字才能与单元格文字对齐）
    _ALIGN = {
        COL_STATE: Qt.AlignLeft | Qt.AlignVCenter,
        COL_FILE: Qt.AlignLeft | Qt.AlignVCenter,
        COL_SIZE: Qt.AlignRight | Qt.AlignVCenter,
        COL_PWD: Qt.AlignLeft | Qt.AlignVCenter,
        COL_COST: Qt.AlignRight | Qt.AlignVCenter,
        COL_OUT: Qt.AlignLeft | Qt.AlignVCenter,
        COL_ACT: Qt.AlignLeft | Qt.AlignVCenter,
    }

    def __init__(self, parent=None):
        super().__init__(parent)
        self._rows = []

    def set_tasks(self, rows):
        self.beginResetModel()
        self._rows = [dict(r) for r in (rows or []) if isinstance(r, dict)]
        self.endResetModel()

    def tasks(self):
        return list(self._rows)

    def task_at(self, row):
        try:
            i = int(row)
        except Exception:
            return None
        if 0 <= i < len(self._rows):
            return dict(self._rows[i])
        return None

    def rowCount(self, parent=QModelIndex()):
        if parent.isValid():
            return 0
        return len(self._rows)

    def columnCount(self, parent=QModelIndex()):
        if parent.isValid():
            return 0
        return len(self.HEADERS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation != Qt.Horizontal:
            return None
        if role == Qt.TextAlignmentRole:
            return int(self._ALIGN.get(section, Qt.AlignLeft | Qt.AlignVCenter))
        if role != Qt.DisplayRole:
            return None
        if 0 <= section < len(self.HEADERS):
            return self.HEADERS[section]
        return None

    def flags(self, index):
        if not index.isValid():
            return Qt.NoItemFlags
        return Qt.ItemIsEnabled | Qt.ItemIsSelectable

    def _display(self, row, col):
        if col == self.COL_STATE:
            key = _task_state_key(row)
            return str(row.get("state_text") or _STATE_TEXT.get(key, key or ""))
        if col == self.COL_FILE:
            return _row_file(row)
        if col == self.COL_SIZE:
            return str(row.get("size") or _fmt_size(row.get("file_size")))
        if col == self.COL_PWD:
            return str(row.get("pwd") or _fmt_pwd(row))
        if col == self.COL_COST:
            return str(row.get("cost") or _fmt_cost(row))
        if col == self.COL_OUT:
            return _row_out(row) or "—"
        return ""

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid() or not (0 <= index.row() < len(self._rows)):
            return None
        row = self._rows[index.row()]
        col = index.column()
        if role == Qt.UserRole:
            return row.get("id")
        if role == self.STATE_ROLE:
            return _task_state_key(row)
        if role == Qt.DisplayRole:
            return self._display(row, col)
        if role == Qt.ToolTipRole:
            if col == self.COL_FILE:
                return _row_file(row)
            if col == self.COL_OUT:
                return _row_out(row) or "—"
            if col == self.COL_STATE:
                return self._display(row, col)
            return None
        if role == Qt.TextAlignmentRole:
            return int(self._ALIGN.get(col, Qt.AlignLeft | Qt.AlignVCenter))
        return None


class _StatePillDelegate(QStyledItemDelegate):
    """任务表：状态列圆角胶囊自绘；文件/输出去向列等宽字体（输出去向未选中时 muted 灰）。"""

    def paint(self, painter, option, index):
        col = index.column()
        if col in (TaskModel.COL_FILE, TaskModel.COL_OUT):
            opt = QStyleOptionViewItem(option)
            f = QFont(opt.font)
            f.setFamily("Consolas")
            f.setStyleHint(QFont.Monospace)
            opt.font = f
            if col == TaskModel.COL_OUT and not (option.state & QStyle.State_Selected):
                c = _qcolor(_tk("chip_off_fg", PALETTE["muted"]))
                opt.palette.setColor(QPalette.Text, c)
                opt.palette.setColor(QPalette.WindowText, c)
            super().paint(painter, opt, index)
            return
        if col != TaskModel.COL_STATE:
            super().paint(painter, option, index)
            return
        text = str(index.data(Qt.DisplayRole) or "")
        bg, border, fg = _pill_colors(str(index.data(TaskModel.STATE_ROLE) or ""))
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        if option.state & QStyle.State_Selected:
            try:
                painter.fillRect(option.rect, _qcolor(_tk("table_sel_bg", "#cce4f7")))
            except Exception:
                pass
        f = option.font
        f.setBold(True)
        painter.setFont(f)
        fm = painter.fontMetrics()
        h = 18.0
        w = min(float(option.rect.width() - 6), float(fm.horizontalAdvance(text)) + 16.0)
        if w < 20.0:
            w = min(float(option.rect.width()), 20.0)
        rect = QRectF(float(option.rect.x()) + 3.0,
                      float(option.rect.y()) + (option.rect.height() - h) / 2.0, w, h)
        try:
            painter.setPen(QPen(_qcolor(border), 1.0))
            painter.setBrush(QBrush(_qcolor(bg)))
            painter.drawRoundedRect(rect, h / 2.0, h / 2.0)
            painter.setPen(_qcolor(fg))
            painter.drawText(rect.adjusted(8.0, 0.0, -8.0, 0.0),
                             int(Qt.AlignLeft | Qt.AlignVCenter), text)
        except Exception:
            pass
        painter.restore()

    def sizeHint(self, option, index):
        sh = super().sizeHint(option, index)
        try:
            if index.column() == TaskModel.COL_STATE:
                sh.setWidth(max(sh.width(), 92))
        except Exception:
            pass
        return sh


class TaskTable(QTableView):
    """任务表：TaskModel + 状态胶囊 + 行内操作（详细信息 / 打开输出目录 / 重试）。"""

    taskActivated = pyqtSignal(int)
    taskDoubleClicked = pyqtSignal(int)      # 双击行（详情入口）；与点击选中解耦
    actionTriggered = pyqtSignal(int, str)   # task_id, 'details'|'open_dir'|'retry'

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("taskTable")
        self._model = TaskModel(self)
        self.setModel(self._model)
        self.setItemDelegate(_StatePillDelegate(self))
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        # ExtendedSelection：单击 = 单选（原有行为不变）；Ctrl 点按切换；Shift 范围；
        # Ctrl+A 全选。失败列表的批量「从队列移除」依赖它（与密码本页同口径）。
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setAlternatingRowColors(True)
        self.setShowGrid(False)
        self.setWordWrap(False)
        self.setTextElideMode(Qt.ElideMiddle)
        self.verticalHeader().setVisible(False)
        self.verticalHeader().setDefaultSectionSize(44)
        hh = self.horizontalHeader()
        hh.setHighlightSections(False)
        hh.setStretchLastSection(False)
        hh.setSectionResizeMode(TaskModel.COL_FILE, QHeaderView.Stretch)
        hh.setSectionResizeMode(TaskModel.COL_OUT, QHeaderView.Stretch)
        for col, width in ((TaskModel.COL_STATE, 92), (TaskModel.COL_SIZE, 78),
                           (TaskModel.COL_PWD, 96), (TaskModel.COL_COST, 72),
                           (TaskModel.COL_ACT, 106)):
            hh.setSectionResizeMode(col, QHeaderView.Fixed)
            self.setColumnWidth(col, width)
        self._action_widgets = []
        self._action_by_row = {}
        self._action_kinds_cache = {}
        self._last_tasks_sig = None      # 上次装载的显示行指纹（保视图刷新短路用）
        sm = self.selectionModel()
        if sm is not None:
            sm.currentRowChanged.connect(self._on_current_row)
        self.doubleClicked.connect(self._on_double_clicked)
        try:
            sb = self.verticalScrollBar()
            sb.valueChanged.connect(self._on_scroll_value_changed)
            sb.rangeChanged.connect(self._on_scroll_range_changed)
        except Exception:
            pass

    def _on_scroll_value_changed(self, _value=0):
        self._ensure_visible_actions()

    def _on_scroll_range_changed(self, _minimum=0, _maximum=0):
        self._ensure_visible_actions()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._ensure_visible_actions()

    def showEvent(self, event):
        super().showEvent(event)
        self._ensure_visible_actions()

    def set_tasks(self, rows, scroll_to_top=True):
        """重建任务表。

        scroll_to_top=True（默认，保持既有行为）：重建后回到顶部，供用户显式
        刷新 / 换范围使用。scroll_to_top=False：留给生命周期刷新——由调用方
        （TaskPage.set_tasks(preserve_view=True)）在选中恢复后再还原滚动位置。

        生命周期刷新（scroll_to_top=False）下若显示行指纹与上次完全一致，
        直接返回：不重置模型、不重建行内操作控件（最多 ~500 行 → 1000+ 控件）。
        调用方（TaskPage）的计数 / 空态 / 选中恢复逻辑照常执行。
        """
        rows = [r for r in (rows or []) if isinstance(r, dict)]
        sig = _task_rows_signature(rows)
        if not scroll_to_top and sig == self._last_tasks_sig:
            return
        self._last_tasks_sig = sig
        self._clear_actions()
        self._model.set_tasks(rows)
        if scroll_to_top:
            self.scroll_to_top()
        self._build_actions()
        self._ensure_visible_actions()

    def scroll_value(self):
        """当前垂直滚动位置（异常时返回 0，绝不打断刷新）。"""
        try:
            return int(self.verticalScrollBar().value())
        except Exception:
            return 0

    def set_scroll_value(self, value):
        """还原垂直滚动位置（尽力而为；越界由控件自行钳制）。"""
        try:
            self.verticalScrollBar().setValue(int(value))
        except Exception:
            pass

    def task_model(self):
        return self._model

    def task_at(self, row):
        return self._model.task_at(row)

    def _row_action_kinds(self, task_id):
        """本行该显示哪些动作：与详情弹窗同一口径，只保留行内支持的图标动作，
        「详细信息」恒在首位（它是进入详情窗的入口）。

        绝不写死「每行都一样」：已完成行不该出现「重试」，失败 / 待密码行必须能
        直接在行内「忽略 / 从队列移除」。任何异常退化为旧的 3 按钮集合。
        """
        try:
            task = {}
            for r in self._model.tasks():
                if r.get("id") == task_id:
                    task = r
                    break
            return _action_kinds_for_task(task)
        except Exception:
            return list(_ROW_ACT_FALLBACK)

    def _build_actions(self):
        n = self._model.rowCount()
        widest = 1
        cache = {}
        for row in range(n):
            task = self._model.task_at(row) or {}
            kinds = _action_kinds_for_task(task)
            cache[row] = kinds
            widest = max(widest, len(kinds))
        self._action_kinds_cache = cache
        # 动作列按「本次最宽的一行」给宽：动作数随状态变化，固定宽度会挤掉按钮。
        try:
            self.setColumnWidth(TaskModel.COL_ACT,
                                max(106, widest * 30 + (widest - 1) * 4 + 8))
        except Exception:
            pass
        if n <= _ACTIONS_EAGER_MAX:
            for row in range(n):
                self._add_action_widget(row)
        else:
            # 大表（历史 500 行）：只建可见区 ± 8 行；滚动/缩放时按需补建。
            self._ensure_visible_actions()

    def _add_action_widget(self, row, kinds=None):
        try:
            if row in self._action_by_row:
                return
            task_id = self._model.data(
                self._model.index(row, TaskModel.COL_STATE), Qt.UserRole)
            tid = int(task_id)
            if kinds is None:
                kinds = self._action_kinds_cache.get(row)
                if kinds is None:
                    kinds = _action_kinds_for_task(self._model.task_at(row) or {})
            widget = self._make_action_widget(tid, kinds)
            self.setIndexWidget(self._model.index(row, TaskModel.COL_ACT), widget)
            self._action_by_row[row] = widget
            self._action_widgets.append(widget)
        except Exception:
            pass

    def _ensure_visible_actions(self):
        """大表按需补建可见区动作控件（模板方法：小表已在 _build_actions 全建）。"""
        try:
            n = self._model.rowCount()
            if n <= _ACTIONS_EAGER_MAX or not self._action_kinds_cache:
                return
            top = self.rowAt(0)
            vh = self.viewport().height()
            bottom = self.rowAt(max(0, vh - 1)) if vh > 0 else -1
            if top < 0:
                top = 0
            if bottom < top:
                bottom = min(n - 1, top + 12)
            start = max(0, top - 8)
            end = min(n - 1, bottom + 8)
            for row in range(start, end + 1):
                if row not in self._action_by_row:
                    self._add_action_widget(row)
        except Exception:
            pass

    def _make_action_widget(self, task_id, kinds=None):
        w = QWidget(self)
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0, 6, 0)
        lay.setSpacing(4)
        lay.addStretch(1)
        if not kinds:
            kinds = self._row_action_kinds(task_id)
        for action in kinds:
            glyph, tip = _ROW_ACT.get(str(action), ("info", str(action)))
            btn = QPushButton(w)
            btn.setObjectName("rowAct")
            btn.setFixedSize(30, 30)
            btn.setToolTip(tip)
            btn.setCursor(Qt.PointingHandCursor)
            inner = QHBoxLayout(btn)
            inner.setContentsMargins(0, 0, 0, 0)
            inner.addWidget(Glyph(glyph, btn, 16, role="muted"), 0, Qt.AlignCenter)
            btn.clicked.connect(
                lambda _=False, a=action, t=task_id: self.actionTriggered.emit(t, a))
            lay.addWidget(btn)
        return w

    def _clear_actions(self):
        for w in self._action_widgets:
            try:
                w.setParent(None)
                w.deleteLater()
            except Exception:
                pass
        self._action_widgets = []
        self._action_by_row = {}
        self._action_kinds_cache = {}

    def _on_current_row(self, current, previous=None):
        if not current.isValid():
            return
        task_id = self._model.data(current, Qt.UserRole)
        try:
            self.taskActivated.emit(int(task_id))
        except Exception:
            pass

    def _on_double_clicked(self, index):
        """双击行：发 taskDoubleClicked（详情入口）。

        taskActivated 保持旧行为照发（双击先经选中路径，选中未变时这里兜底），
        详情弹窗只认 taskDoubleClicked，绝不复用 taskActivated（点击选中也会发）。
        """
        if not index.isValid():
            return
        task_id = self._model.data(index, Qt.UserRole)
        try:
            tid = int(task_id)
        except Exception:
            return
        try:
            self.taskActivated.emit(tid)
        except Exception:
            pass
        try:
            self.taskDoubleClicked.emit(tid)
        except Exception:
            pass

    def select_task(self, task_id):
        for row in range(self._model.rowCount()):
            cur = self._model.data(self._model.index(row, TaskModel.COL_STATE),
                                   Qt.UserRole)
            if cur == task_id or str(cur) == str(task_id):
                self.selectRow(row)
                return True
        return False

    def selected_task_ids(self):
        """当前选中行的任务 id 列表（按视图从上到下的顺序；无选中 / 异常返回 []）。

        批量动作取 id 的唯一入口：先在此快照，再逐个发放——宿主每次软取消都会
        重载模型（模型重置即清选中），循环中途按行号现取必漏。"""
        try:
            idxs = sorted(self.selectionModel().selectedRows(),
                          key=lambda i: i.row())
        except Exception:
            return []
        out = []
        for idx in idxs:
            try:
                out.append(int(self._model.data(idx, Qt.UserRole)))
            except Exception:
                continue
        return out

    def scroll_to_top(self):
        try:
            self.verticalScrollBar().setValue(0)
        except Exception:
            pass
