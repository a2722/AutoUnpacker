# -*- coding: utf-8 -*-
"""密码本页 PasswordBookPage（阶段6e 自 ui/page_pwbook.py 纯搬移；方法未做任何拆分）。"""
from PyQt5.QtCore import QTimer, Qt, pyqtSignal
from PyQt5.QtGui import QKeySequence
from PyQt5.QtWidgets import (QApplication, QDialog, QHBoxLayout, QLabel,
                             QLineEdit, QMessageBox, QPushButton, QShortcut,
                             QVBoxLayout, QWidget)

from ..widgets import Glyph, SegControl, show_toast
from ..widgets import show_toast_top

from .data import _PwData, _hit_count, _passes_filter, _row_matches
from .dialogs import _PasswordEditDialog
from .models import _PwModel
from .table import _EmptyOverlay, _PwTable, _icon_button


# 空态文案（与 pages.py 的空态语气一致）
EMPTY_BOOK = "密码本还是空的 · 点「新增口令」，或让剪贴板 / 二维码自动收录提取码"
EMPTY_PWFILTER = "没有符合当前搜索 / 筛选条件的口令"

# 筛选分段（key, 文案）——计数在运行期刷新
_FILTERS = (("all", "全部"), ("hit", "命中过"), ("miss", "未命中"), ("src", "有来源"))


# ---------------------------------------------------------------------------
# 密码本页
# ---------------------------------------------------------------------------

class PasswordBookPage(QWidget):
    """密码本页：口令视图（搜索 + 四筛选 + 口令表 + 行内操作，含排序 / 查重）。

    口令数据经 _PwData 行级读写。
    信号：notice(text)（复制/新增/编辑/删除等用户可见回执，绝不携带明文口令）、
          changed()（口令本发生写操作后发出，宿主可据此刷新标签徽标）。
    宿主接缝：reload()（切回本页时重查数据集）/ refresh_theme()（主题切换后重贴内联色）。
    """

    notice = pyqtSignal(str)
    changed = pyqtSignal()

    def __init__(self, state=None, parent=None):
        super().__init__(parent)
        self.state = state
        self._data = _PwData(state)
        self._rows = []
        self._keyword = ""
        self._search_applied = ""      # 已生效的搜索词（防抖尾随去重用）
        self._filter = "all"
        # 视图排序状态：默认「剪贴板临时优先（新→旧）」，没有对应列头；
        # 点击任一列头后才切到按该列排序。仅重排显示，不写库。
        self._sort_col = None
        self._sort_order = Qt.DescendingOrder
        self._live_signature = None
        # 页不可见时释放行内操作控件（主题切换的全量重抛光只碰可见页的行控件）；
        # 再次显示时按当前行重建，并还原隐藏前的滚动 / 选中位置。仅动控件，数据模型不动。
        self._actions_released = False
        self._saved_scroll = 0
        self._saved_selection = []

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 10)
        root.setSpacing(10)

        root.addLayout(self._build_header())
        root.addWidget(self._build_pwd_view(), 1)

        # Ctrl+F：页内任意子控件有焦点时聚焦搜索框（页不可见时不抢焦点）
        self._sc_search = QShortcut(QKeySequence("Ctrl+F"), self)
        self._sc_search.setContext(Qt.WidgetWithChildrenShortcut)
        self._sc_search.activated.connect(self._focus_search)

        self.reload()

        # 实时刷新：页面可见时每 2s 校验一次数据签名（变了才重载；弹窗打开时跳过）。
        # 定时器只在 showEvent 里启动——从未显示过的页面绝不后台轮询（hideEvent 停表）。
        self._live_timer = QTimer(self)
        self._live_timer.setInterval(2000)
        self._live_timer.timeout.connect(self._live_tick)
        self._live_signature = self._data_signature()

    # ---- 构建 ----
    def _build_header(self):
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(Glyph("key", self, 16, role="muted"))
        title = QLabel("密码本", self)
        title.setObjectName("appTitle")
        head.addWidget(title)
        self.total_label = QLabel("", self)
        self.total_label.setObjectName("modeBadge")
        head.addWidget(self.total_label)
        self.hit_label = QLabel("", self)
        self.hit_label.setObjectName("modeBadge")
        head.addWidget(self.hit_label)
        head.addStretch(1)
        self.refresh_btn = _icon_button("refresh", "刷新", self)
        self.refresh_btn.clicked.connect(self._on_refresh)
        head.addWidget(self.refresh_btn)
        return head

    def _build_pwd_view(self):
        """口令视图：细统计条 + 搜索/筛选/操作行 + 口令表 + 空态。"""
        view = QWidget(self)
        lay = QVBoxLayout(view)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)

        # 细统计条：来源 / 命中口径一眼可见（与日志页 stripHint 同语气）
        strip = QHBoxLayout()
        strip.setSpacing(8)
        self.stats_label = QLabel("", self)
        self.stats_label.setObjectName("stripHint")
        strip.addWidget(self.stats_label)
        strip.addStretch(1)
        self.hint_label = QLabel(
            "命中次数来自解压使用记录 · 双击行可复制口令 · 双击备注列可编辑备注", self)
        self.hint_label.setObjectName("stripHint")
        strip.addWidget(self.hint_label)
        lay.addLayout(strip)

        lay.addLayout(self._build_filters())

        self.table = _PwTable(self)
        self.table.copyRequested.connect(self._copy_row)
        self.table.editRequested.connect(self._edit_row)
        self.table.editNoteRequested.connect(self._edit_note_row)
        self.table.promoteRequested.connect(self._promote_row)
        self.table.deleteRowRequested.connect(self._delete_row)
        self.table.deleteKeyPressed.connect(self._delete_selected)
        self.table.headerClicked.connect(self._on_header_clicked)
        self.table.set_sort_indicator(self._sort_col, self._sort_order)
        sm = self.table.selectionModel()
        if sm is not None:
            sm.selectionChanged.connect(self._on_selection_changed)
        lay.addWidget(self.table, 1)
        self.table_empty = _EmptyOverlay(self.table, EMPTY_BOOK)
        return view

    def _build_filters(self):
        row = QHBoxLayout()
        row.setSpacing(8)
        self.search = QLineEdit(self)
        self.search.setPlaceholderText("搜索口令 / 来源 / 备注")
        self.search.setFixedWidth(230)
        # 搜索防抖：键盘连续输入停顿 250ms 后统一过滤一次（与日志页 _search_timer
        # 同规格）；程序性 setText / clear 仍同步立即生效（见 _on_search_changed）。
        self._search_user_edit = False
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(250)
        self._search_timer.timeout.connect(self._flush_search)
        self.search.textEdited.connect(self._on_search_edited)
        self.search.textChanged.connect(self._on_search_changed)   # 内存过滤，实时生效
        row.addWidget(self.search)
        self.seg_filter = SegControl(self)
        self.seg_filter.set_items([(label, key) for key, label in _FILTERS])
        self.seg_filter.currentChanged.connect(self._on_filter_changed)
        row.addWidget(self.seg_filter)
        row.addStretch(1)
        # 多选（>=2 行）时出现；0/1 行或空页时隐藏（不是禁用）
        self.sel_copy_btn = QPushButton("复制选中", self)
        self.sel_copy_btn.setObjectName("ghostSm")
        self.sel_copy_btn.setCursor(Qt.PointingHandCursor)
        self.sel_copy_btn.setToolTip("按表格从上到下的顺序复制选中的口令（每行一条）")
        self.sel_copy_btn.clicked.connect(self._copy_selected)
        self.sel_copy_btn.setVisible(False)
        row.addWidget(self.sel_copy_btn)
        self.sel_del_btn = QPushButton("删除选中", self)
        self.sel_del_btn.setObjectName("ghostSm")
        self.sel_del_btn.setCursor(Qt.PointingHandCursor)
        self.sel_del_btn.setToolTip("删除选中的口令（先确认；字典收录行只从密码字典移除）")
        self.sel_del_btn.clicked.connect(self._delete_selected)
        self.sel_del_btn.setVisible(False)
        row.addWidget(self.sel_del_btn)
        self.dict_clear_btn = QPushButton("清空密码字典", self)
        self.dict_clear_btn.setObjectName("ghostSm")
        self.dict_clear_btn.setCursor(Qt.PointingHandCursor)
        self.dict_clear_btn.setToolTip(
            "清空密码字典（「命中次数 / 最近命中」统计随之归零；不影响密码本与临时口令）")
        self.dict_clear_btn.clicked.connect(self._on_clear_dict)
        row.addWidget(self.dict_clear_btn)
        self.dedup_btn = QPushButton("查重", self)
        self.dedup_btn.setObjectName("ghostSm")
        self.dedup_btn.setCursor(Qt.PointingHandCursor)
        self.dedup_btn.setToolTip("移除重复的长期口令（保留首次出现；备注保留）")
        self.dedup_btn.clicked.connect(self._on_dedup)
        row.addWidget(self.dedup_btn)
        self.add_btn = QPushButton("新增口令", self)
        self.add_btn.setObjectName("primary")
        self.add_btn.setCursor(Qt.PointingHandCursor)
        self.add_btn.clicked.connect(self._on_add)
        row.addWidget(self.add_btn)
        return row

    # ---- 状态读取（宿主 / 测试） ----
    def rows(self):
        """全部行（不受搜索 / 筛选影响）。"""
        return [dict(r) for r in self._rows]

    def visible_rows(self):
        """当前表内可见行。"""
        return self.table.pw_model().rows()

    def keyword(self):
        return self._keyword

    def current_filter(self):
        return self._filter

    def stats(self):
        """页头口径统计：total / hit / miss / source / book / temp / dict。"""
        out = {"total": len(self._rows), "hit": 0, "miss": 0, "source": 0,
               "book": 0, "temp": 0, "dict": 0}
        for row in self._rows:
            if _hit_count(row) > 0:
                out["hit"] += 1
            else:
                out["miss"] += 1
            if str(row.get("source") or ""):
                out["source"] += 1
            kind = str(row.get("kind") or "")
            if kind in out:
                out[kind] += 1
        return out

    # ---- 装载 ----
    def reload(self, keep_view=False):
        """从数据层重读全部口令并重建行（保留仍可见的选中行）。

        keep_view=True 时额外保持竖向滚动位置（实时刷新用，绝不跳回顶部）。"""
        try:
            rows = self._data.rows()
        except Exception:
            rows = []
        self._rows = [dict(r) for r in rows if isinstance(r, dict)]
        self._apply_filters(keep_scroll=keep_view)
        self._live_signature = self._data_signature()

    def _data_signature(self):
        """当前展示数据的廉价指纹：库内任何会改变表格内容的变化都会改变它。"""
        try:
            rows = self._data.rows()
        except Exception:
            rows = []
        out = []
        for rec in rows:
            if not isinstance(rec, dict):
                continue
            try:
                last = float(rec.get("last_hit") or 0)
            except Exception:
                last = 0.0
            out.append((rec.get("id"), str(rec.get("password") or ""),
                        str(rec.get("source") or ""), _hit_count(rec), last,
                        str(rec.get("note") or ""), str(rec.get("kind") or ""),
                        rec.get("temp_order"),
                        round(float(rec.get("temp_at") or 0), 6)))
        return tuple(out)

    @staticmethod
    def _modal_open():
        """是否有本进程的模态对话框打开（有则实时刷新让路，避免动到弹窗下的数据）。"""
        try:
            return QApplication.activeModalWidget() is not None
        except Exception:
            return False

    def refresh_if_changed(self):
        """宿主切回本页时的装载入口：数据签名变了才重装（不无条件重建）。

        与页内 2s 实时刷新（_live_tick）和 showEvent 即时校验共用同一份
        _data_signature/_live_signature 判定，绝不新增第二份真相；
        显式刷新（刷新按钮等）仍走 reload()。"""
        self._live_tick()

    def _live_tick(self):
        """实时刷新 tick：数据签名变了才重载（保留选中 / 滚动位置）。"""
        if self._modal_open():
            return
        try:
            sig = self._data_signature()
        except Exception:
            return
        if sig == self._live_signature:
            return
        self._reload_keep_view()

    def _reload_keep_view(self):
        """重载并恢复选中行（按口令）与竖向滚动位置（实时刷新专用）。"""
        passwords = []
        scroll = 0
        try:
            passwords = self.table.selected_passwords()
            scroll = int(self.table.verticalScrollBar().value())
        except Exception:
            pass
        self.reload(keep_view=True)
        try:
            self.table.select_passwords(passwords)
            self.table.verticalScrollBar().setValue(scroll)
        except Exception:
            pass

    def showEvent(self, event):
        """切回本页时立即校验一次数据（停留期间 QTimer 每 2s 校验）。"""
        super().showEvent(event)
        try:
            self._restore_row_actions()
        except Exception:
            pass
        try:
            self._live_timer.start()
            self._live_tick()
        except Exception:
            pass

    def hideEvent(self, event):
        """离开本页时停表并释放行内操作控件（页面不可见就不轮询、不参与全量重抛光）。"""
        try:
            self._live_timer.stop()
        except Exception:
            pass
        try:
            self._release_row_actions()
        except Exception:
            pass
        super().hideEvent(event)

    def _release_row_actions(self):
        """释放行内操作控件（仅控件，模型 / 数据保持不动），并记住滚动与选中位置。

        只在页不可见时调用；从未显示过的页面收不到 hideEvent，行控件仍按今日语义
        在 set_rows 时即时构建。释放失败绝不影响导航（调用点已包 try/except）。"""
        if self._actions_released:
            return
        self._actions_released = True
        try:
            self._saved_scroll = int(self.table.verticalScrollBar().value())
        except Exception:
            self._saved_scroll = 0
        try:
            self._saved_selection = list(self.table.selected_passwords())
        except Exception:
            self._saved_selection = []
        self.table._clear_actions()

    def _restore_row_actions(self):
        """按当前行重建行内操作控件，并还原隐藏前的滚动与选中位置。

        幂等：已释放才重建，避免重复创建（隐藏期间若发生过重载，行控件已存在则跳过）。"""
        if not self._actions_released:
            return
        self._actions_released = False
        if not getattr(self.table, "_action_widgets", None):
            self.table._build_actions()
        try:
            self.table.verticalScrollBar().setValue(int(self._saved_scroll))
        except Exception:
            pass
        if self._saved_selection:
            try:
                self.table.select_passwords(self._saved_selection)
            except Exception:
                pass

    def _captured_rows(self, rows):
        """默认顺序：剪贴板临时（新捕获在前），其余按命中次数降序。

        临时口令（以及同口令已在长期密码本、但刚被剪贴板重新收录的行）带
        temp_at / temp_order 字段：先按捕获时间戳降序，再按收录顺序下标降序
        （无时间戳的旧桩用下标把列表末尾=最后收录的排最前）。非剪贴板行
        沿用改造前的默认：命中次数降序，并列按口令大小写不敏感升序兜底。
        这只是默认视图顺序，不写库；点任一列头即切到按该列排序。
        """
        out = sorted(rows, key=lambda r: str(r.get("password") or "").casefold())
        captured = [r for r in out if r.get("temp_order") is not None]
        rest = [r for r in out if r.get("temp_order") is None]

        def _cap_key(rec):
            try:
                ts = float(rec.get("temp_at") or 0)
            except Exception:
                ts = 0.0
            try:
                order = int(rec.get("temp_order") or 0)
            except Exception:
                order = 0
            return (ts, order)

        captured.sort(key=_cap_key, reverse=True)
        rest.sort(key=_hit_count, reverse=True)
        return captured + rest

    def _sorted_rows(self, rows):
        """按当前列头排序状态对可见行做「仅显示层」重排（绝不改写库内顺序）。

        未点列头（_sort_col is None）时走默认顺序：刚进剪贴板的临时口令排最前
        （见 _captured_rows）。列头点击只在页面数据层重排本列表：解压尝试顺序
        只由库内 id 顺序决定。排序键：口令（大小写不敏感）/ 来源 / 命中次数
        （整数）/ 最近命中（原始时间戳）/ 备注；「从未命中」在升 / 降序都排最后；
        并列按口令作稳定兜底。"""
        col = self._sort_col
        order = self._sort_order
        if col is None:
            return self._captured_rows(rows)
        if col not in (_PwModel.COL_PWD, _PwModel.COL_SRC, _PwModel.COL_HITS,
                       _PwModel.COL_LAST, _PwModel.COL_NOTE):
            return list(rows)
        out = sorted(rows, key=lambda r: str(r.get("password") or "").casefold())
        if col == _PwModel.COL_LAST:
            def _ts(rec):
                try:
                    return float(rec.get("last_hit") or 0)
                except Exception:
                    return 0.0

            fresh = [r for r in out if _ts(r) > 0]
            never = [r for r in out if _ts(r) <= 0]
            fresh.sort(key=_ts, reverse=(order == Qt.DescendingOrder))
            return fresh + never
        keys = {
            _PwModel.COL_PWD: lambda r: str(r.get("password") or "").casefold(),
            _PwModel.COL_SRC: lambda r: str(r.get("source") or "—").casefold(),
            _PwModel.COL_HITS: lambda r: _hit_count(r),
            _PwModel.COL_NOTE: lambda r: str(r.get("note") or "—").casefold(),
        }
        key = keys.get(col)
        if key is None:
            return out
        return sorted(out, key=key, reverse=(order == Qt.DescendingOrder))

    def _apply_filters(self, keep_scroll=False):
        self._search_applied = self._keyword   # 记录本次已生效的搜索词（防抖尾随用）
        base = [r for r in self._rows if _row_matches(r, self._keyword)]
        picked = [r for r in base if _passes_filter(r, self._filter)]
        picked = self._sorted_rows(picked)
        self._update_stats()
        self._update_seg_labels(base)
        keep = self.table.selected_passwords()          # 单选 / 多选都保留（按口令）
        self.table.set_rows(picked, keep_scroll=keep_scroll)
        if keep:
            self.table.select_passwords(keep)
        self._on_selection_changed()   # 模型重置不发信号：重建后同步「复制/删除选中」显隐
        self.table_empty.set_empty(
            not picked, EMPTY_PWFILTER if self._rows else EMPTY_BOOK)

    def _update_stats(self):
        st = self.stats()
        self.total_label.setText("口令总数 %d" % st["total"])
        self.hit_label.setText("命中过 %d" % st["hit"])
        self.stats_label.setText(
            "长期 %d · 临时 %d · 字典 %d · 有来源 %d"
            % (st["book"], st["temp"], st["dict"], st["source"]))

    def _update_seg_labels(self, base):
        """分段计数按「搜索后的基础集」算（与日志页级别计数同口径）。"""
        counts = {key: 0 for key, _label in _FILTERS}
        counts["all"] = len(base)
        for row in base:
            if _hit_count(row) > 0:
                counts["hit"] += 1
            else:
                counts["miss"] += 1
            if str(row.get("source") or ""):
                counts["src"] += 1
        for key, label in _FILTERS:
            self.seg_filter.set_label(key, "%s %d" % (label, counts[key]))

    def _selected_password(self):
        row = self.table.selected_row()
        return str((row or {}).get("password") or "")

    # ---- 交互 ----
    def _on_search_changed(self, text):
        self._keyword = str(text).strip()
        if self._search_user_edit:
            # 键盘连续输入：只更新关键词，停顿 250ms 后由 _flush_search 统一过滤一次
            self._search_user_edit = False
            self._search_timer.start()
            return
        # 程序性变更（setText / clear / 回填）：保持同步立即生效，语义不变
        self._search_timer.stop()
        self._apply_filters()

    def _on_search_edited(self, _text):
        """记录「本次变更来自键盘输入」：textEdited 先于 textChanged 触发，且
        程序性 setText 不发 textEdited（Qt 文档语义），据此合并输入突发。"""
        self._search_user_edit = True

    def _flush_search(self):
        """防抖窗口结束：关键词在窗口内又变过才重新过滤（避免重复重建）。"""
        if self._keyword != self._search_applied:
            self._apply_filters()

    def _on_filter_changed(self, data):
        key = str(data or "all")
        self._filter = key if key in dict(_FILTERS) else "all"
        self._apply_filters()

    def _on_header_clicked(self, section):
        """点击列头：按该列排序；再点同一列头切换升 / 降序（纯显示层，不写库）。"""
        col = int(section)
        if col == _PwModel.COL_ACT:
            return
        if col == self._sort_col:
            self._sort_order = (Qt.AscendingOrder
                                if self._sort_order == Qt.DescendingOrder
                                else Qt.DescendingOrder)
        else:
            self._sort_col = col
            # 数字列（命中次数）先看「多」的，文本列先看字母序
            self._sort_order = (Qt.DescendingOrder if col == _PwModel.COL_HITS
                                else Qt.AscendingOrder)
        self.table.set_sort_indicator(self._sort_col, self._sort_order)
        self._apply_filters()

    def _focus_search(self):
        """Ctrl+F：聚焦搜索框并全选（重复按 Ctrl+F 便于直接改关键词）。"""
        try:
            self.search.setFocus(Qt.ShortcutFocusReason)
            self.search.selectAll()
        except Exception:
            pass

    def _on_refresh(self):
        self.reload()
        self.notice.emit("密码本已刷新")

    def _copy_row(self, row_index):
        row = self.table.row_at(row_index) or {}
        password = str(row.get("password") or "")
        if not password:
            return
        try:
            QApplication.clipboard().setText(password)
        except Exception:
            self.notice.emit("复制失败：无法写入剪贴板")
            return
        self._toast_row(row_index, "已复制")
        self.notice.emit("已复制口令到剪贴板")

    def _copy_selected(self):
        """复制全部选中行（视图从上到下的顺序，每行一条）到系统剪贴板。"""
        passwords = self.table.selected_passwords()
        if len(passwords) < 2:
            return
        try:
            QApplication.clipboard().setText("\n".join(passwords))
        except Exception:
            self.notice.emit("复制失败：无法写入剪贴板")
            return
        self.notice.emit("已复制选中的 %d 条口令到剪贴板" % len(passwords))

    def _on_selection_changed(self, *_args):
        """选中数 >=2 时显示「复制选中 / 删除选中」；0/1 行或空页时隐藏。"""
        try:
            n = len(self.table.selected_rows_data())
        except Exception:
            n = 0
        show = n >= 2
        for btn in (getattr(self, "sel_copy_btn", None),
                    getattr(self, "sel_del_btn", None)):
            if btn is not None:
                try:
                    btn.setVisible(show)
                except Exception:
                    pass

    def _toast_row(self, row_index, text):
        """在对应行附近弹提示气泡（失败静默——提示绝不打断复制本身）。"""
        try:
            rect = self.table.visualRect(
                self.table.pw_model().index(int(row_index), _PwModel.COL_PWD))
            pos = self.table.viewport().mapToGlobal(rect.center())
            show_toast(self, pos, str(text))
        except Exception:
            pass

    def _toast_top(self, text, msec=1800):
        """应用内**顶部居中**的非阻塞提示（重复口令等「只是告诉你一声」的反馈）。

        以前这两处用 QMessageBox.information 弹模态框：重复添加/重命名只是提醒，
        却要用户点 OK 才能继续 —— 用户 2026-11-15 明确要求改成不打断任何操作的
        临时小弹窗。气泡不抢焦点、鼠标穿透、到点自动淡出；万一气泡建不出来
        （例如无窗口/测试桩），退回页脚 notice，任何情况下都不弹模态框。"""
        try:
            if show_toast_top(self, str(text), msec) is not None:
                return
        except Exception:
            pass
        try:
            self.notice.emit(str(text))
        except Exception:
            pass

    def _ask_edit(self, title, current, note, focus_note=False):
        """弹新增 / 编辑对话框（口令 + 备注）；取消返回 None（口令绝不进日志）。

        focus_note=True 时对话框把键盘焦点锁进备注栏（双击备注列进入编辑用）。
        真实对话框接受备注；旧测试桩只接受 (parent, title, password) 三参，构造
        失败时退回三参并令 note=None（表示该数据源 / 对话框不支持备注）。
        批量导入（仅新增对话框提供）经返回值的 batch 字段传递，页面统一走
        与单条新增相同的 _PwData.add 入口写入。
        """
        try:
            dlg = _PasswordEditDialog(self, title, current, note,
                                      focus_note=focus_note)
            has_note = True
        except TypeError:
            try:
                dlg = _PasswordEditDialog(self, title, current, note)
                has_note = True
            except TypeError:
                dlg = _PasswordEditDialog(self, title, current)
                has_note = False
        if dlg.exec_() != QDialog.Accepted:
            return None
        out = {"password": str(dlg.password() or "").strip()}
        out["note"] = str(dlg.note()).strip() if has_note else None
        out["batch"] = None
        try:
            if has_note and dlg.is_batch():
                values, empty, dup = dlg.batch_values()
                out["batch"] = {"passwords": values, "empty": empty, "dup": dup}
        except Exception:
            out["batch"] = None
        return out

    def _on_add(self):
        result = self._ask_edit("新增口令", "", "")
        if result is None:
            return
        if result.get("batch"):
            self._batch_add(result["batch"], result.get("note") or "")
            return
        password = result["password"]
        if not password:
            return
        if password in self._data.book():
            # 非阻塞：应用内顶部居中的临时提示（2026-11-15 用户要求）。
            # 以前是 QMessageBox.information（模态）—— 重复添加只是"告诉你一声"，
            # 却逼用户点 OK 才能继续，等于每次误重都打断一次操作。
            self._toast_top("该口令已在密码本中")
            return
        if not self._data.add(password, result["note"] or ""):
            self.notice.emit("新增失败：无法写入密码本")
            return
        self.reload()
        self.changed.emit()
        self.notice.emit("已新增口令")

    def _batch_add(self, batch, note):
        """批量导入：逐条走单条新增的同一入口（_PwData.add），最后给出诚实回执。

        依赖 db.add_password 的 INSERT OR IGNORE + UNIQUE(password) 语义：即便
        预检查 / 计数有偏差，重复口令也只会被忽略、绝不覆盖已有行、绝不抛错。"""
        values = [str(p).strip() for p in (batch.get("passwords") or [])
                  if str(p).strip()]
        empty = int(batch.get("empty") or 0)
        dup_batch = int(batch.get("dup") or 0)
        existing = set(self._data.book())
        imported = 0
        dup = dup_batch
        failed = 0
        touched = False
        for p in values:
            if p in existing:
                dup += 1
                continue
            if self._data.add(p, note):
                existing.add(p)
                imported += 1
                touched = True
            else:
                failed += 1
        skipped = dup + empty + failed
        if touched:
            self.reload()
            self.changed.emit()
        self.notice.emit(
            "批量导入完成：新增 %d 条，跳过 %d 条（重复 %d / 空行 %d / 失败 %d）"
            % (imported, skipped, dup, empty, failed))

    def _edit_row(self, row_index, focus_note=False):
        """行内「编辑」/ 双击备注列：打开编辑对话框（focus_note=True 时焦点锁进备注栏）。"""
        row = self.table.row_at(row_index) or {}
        if str(row.get("kind")) != "book":
            self.notice.emit("临时 / 字典口令不支持编辑")
            return
        old = str(row.get("password") or "")
        old_note = str(row.get("note") or "")
        result = self._ask_edit("编辑口令", old, old_note, focus_note=focus_note)
        if result is None:
            return
        new = result["password"]
        note = result["note"]                      # None = 该数据源不支持备注
        if not new:
            return
        if new != old and new in self._data.book():
            # 同新增路径：重复口令只做**非阻塞**顶部提示，绝不弹模态框。
            self._toast_top("该口令已在密码本中")
            return
        if new == old and (note is None or note == old_note):
            return                                 # 口令与备注都没改
        if not self._data.save(row.get("id"), old, new, note):
            self.notice.emit("编辑失败：无法写入密码本")
            return
        self.reload()
        self.changed.emit()
        self.notice.emit("口令已更新" if new != old else "备注已更新")

    def _edit_note_row(self, row_index):
        """双击备注列：打开编辑对话框并把键盘焦点锁进备注栏（其余列双击仍是复制）。"""
        self._edit_row(row_index, focus_note=True)

    def _promote_row(self, row_index):
        """行内「设为永久」：把临时（剪贴板）口令加入长期密码本并移出临时记录。

        与剪贴板自动收录走同一条后端入口（_PwData.add -> state.add_password_row /
        db.add_password，source=manual）：先落库成功再移除临时记录，写库失败时
        绝不误删临时记录；两步结果都如实回执（绝不静默），口令明文不进回执。
        """
        row = self.table.row_at(row_index) or {}
        if str(row.get("kind")) != "temp":
            self.notice.emit("只有临时口令可以设为永久")
            return
        password = str(row.get("password") or "")
        if not password:
            return
        if not self._data.add(password, str(row.get("note") or "")):
            self.notice.emit("设为永久失败：无法写入密码本")
            return
        removed = self._remove_temp(password)
        self.reload()
        self.changed.emit()
        if removed:
            self.notice.emit("已设为永久口令（已移出临时记录）")
        else:
            self.notice.emit("已加入密码本，但临时记录未能移除")

    def _remove_temp(self, password):
        """移除一条临时（剪贴板）口令；state 不支持该接口（旧整表桩）时返回 False。"""
        try:
            remover = getattr(self.state, "remove_temp_password", None)
            if remover is None:
                return False
            return bool(remover(password))
        except Exception:
            return False

    def _delete_rows(self, rows):
        """按行 kind 逐行删除，返回 (deleted, skipped)。

        book -> 数据库按 id 精确删除；temp -> state.remove_temp_password（同步落盘
        剪贴板清单）；dict -> 从密码字典按口令删除（只影响命中统计，不影响密码本）。"""
        deleted = 0
        skipped = 0
        for row in rows or []:
            kind = str((row or {}).get("kind") or "")
            if kind == "book":
                if self._data.remove(row):
                    deleted += 1
                else:
                    skipped += 1
            elif kind == "temp":
                if self._remove_temp(str((row or {}).get("password") or "")):
                    deleted += 1
                else:
                    skipped += 1
            elif kind == "dict":
                if self._data.remove_dict(row):
                    deleted += 1
                else:
                    skipped += 1
            else:
                skipped += 1
        return deleted, skipped

    def _confirm_delete(self, rows):
        """批量删除确认（只说条数与后果，绝不携带明文口令）；确认返回 True。"""
        n_book = sum(1 for r in rows if str(r.get("kind")) == "book")
        n_temp = sum(1 for r in rows if str(r.get("kind")) == "temp")
        n_dict = sum(1 for r in rows if str(r.get("kind")) == "dict")
        detail = []
        if n_book:
            detail.append("长期口令 %d 条（解压将不再尝试）" % n_book)
        if n_temp:
            detail.append("临时口令 %d 条（剪贴板捕获记录）" % n_temp)
        if n_dict:
            detail.append("字典收录 %d 条（仅影响「命中次数 / 最近命中」统计）" % n_dict)
        text = ("确定删除选中的 %d 条口令吗？\n%s\n"
                "删除只影响密码本 / 剪贴板记录 / 命中统计，不会删除任何已解压的文件。"
                % (len(rows), " · ".join(detail)))
        answer = QMessageBox.question(
            self, "删除口令", text,
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        return answer == QMessageBox.Yes

    def _delete_row(self, row_index):
        """行内「删除」按钮：book 先二次确认；temp 是剪贴板临时记录，直接移除；
        dict 从密码字典移除（只影响命中统计，不影响密码本）。"""
        row = self.table.row_at(row_index) or {}
        kind = str(row.get("kind") or "")
        if kind == "book":
            answer = QMessageBox.question(
                self, "删除口令",
                "确定从密码本删除选中的口令吗？\n"
                "删除后解压将不再尝试该口令（不会删除任何已解压的文件）。",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if answer != QMessageBox.Yes:
                return
            deleted, _skipped = self._delete_rows([row])
            if deleted:
                self.reload()
                self.changed.emit()
                self.notice.emit("已删除口令")
            else:
                self.notice.emit("删除失败：无法写入密码本")
            return
        if kind == "temp":
            deleted, _skipped = self._delete_rows([row])
            if deleted:
                self.reload()
                self.changed.emit()
                self.notice.emit("已移除临时口令")
            else:
                self.notice.emit("删除失败：无法移除临时口令")
            return
        if kind == "dict":
            deleted, _skipped = self._delete_rows([row])
            if deleted:
                self.reload()
                self.changed.emit()
                self.notice.emit("已从密码字典删除（命中统计已同步）")
            else:
                self.notice.emit("删除失败：无法写入密码字典")
            return
        self.notice.emit("选中的行不支持删除")

    def _delete_selected(self):
        """删除全部选中行（Delete 键与「删除选中」共用）：先确认，再逐行删除。

        长期行按 id 删、临时行从剪贴板记录移除、字典收录行从密码字典移除（只影响
        命中统计）；无法写入的行跳过并如实回执。"""
        rows = self.table.selected_rows_data()
        if not rows:
            self.notice.emit("请先选择要删除的口令")
            return
        deletable = [r for r in rows
                     if str(r.get("kind") or "") in ("book", "temp", "dict")]
        if not deletable:
            self.notice.emit("选中的行不支持删除")
            return
        if not self._confirm_delete(deletable):
            return
        unknown_skipped = len(rows) - len(deletable)
        deleted, skipped = self._delete_rows(deletable)
        skipped += unknown_skipped
        if deleted:
            self.reload()
            self.changed.emit()
        if deleted and skipped:
            self.notice.emit("已删除 %d 条，跳过 %d 条（无法写入）"
                             % (deleted, skipped))
        elif deleted:
            self.notice.emit("已删除 %d 条口令" % deleted)
        else:
            self.notice.emit("删除失败：无法写入密码本")

    # ---- 密码字典：整表清空（强二次确认，镜像回溯页「清空记录」的两段确认） ----
    def _on_clear_dict(self):
        """清空密码字典：连续两次确认（强二次确认）后整表清空；命中统计随之归零。

        字典只用于「命中次数 / 最近命中」统计，清空不影响密码本与临时口令；
        回执只说条数，绝不携带明文口令。"""
        n = self._data.dict_count()
        if n <= 0:
            self.notice.emit("密码字典为空，无需清空")
            return
        if QMessageBox.question(
                self, "清空密码字典",
                "确定清空密码字典吗？\n将删除全部 %d 条字典收录记录。" % n,
                QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes:
            return
        if QMessageBox.warning(
                self, "再次确认",
                "清空后所有口令的「命中次数 / 最近命中」统计将全部归零且无法恢复"
                "（密码本与临时口令本身不受影响），确定继续？",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        removed = self._data.clear_dict()
        if removed < 0:
            self.notice.emit("清空密码字典失败：无法写入")
            return
        self.reload()
        self.changed.emit()
        self.notice.emit("已清空密码字典（命中统计已归零，删除 %d 条）" % removed)

    # ---- 口令整理：查重（排序已改为点列头的纯视图重排，见 _on_header_clicked） ----
    def _on_dedup(self):
        """移除重复的长期口令（保留首次出现）。"""
        removed = self._data.dedup_book()
        if removed < 0:
            self.notice.emit("查重失败：无法写入密码本")
            return
        if removed == 0:
            self.notice.emit("未发现重复口令")
            return
        self.reload()
        self.changed.emit()
        self.notice.emit("已移除重复口令 %d 条" % removed)

    def refresh_theme(self):
        """主题切换后重贴内联色（表的行内删除按钮 danger 色来自 PALETTE）。"""
        try:
            self.table.refresh_theme()
        except Exception:
            pass
