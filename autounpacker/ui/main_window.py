# -*- coding: utf-8 -*-
"""主窗口 MainWindow：监听卡片管理、托盘、日志、暂停/恢复、全局快捷键、网址信任、拖放临时解压。

职责：- 组装主界面（监听路径卡片、日志区、进度条）并定时消费 Hub 队列
- 托盘图标与最小化到托盘、单实例事件响应、Esc/Ctrl+W 关闭行为
- 全局热键注册（RegisterHotKey + 原生事件过滤）、网址信任确认弹窗调度
- 拖入文件临时解压、首次启动 7-Zip 检测
关键入口：MainWindow / _first_run_7z_check()
依赖：PyQt5、hub、state、extract、dialogs、widgets、password_book、trust
注意：stdout 捕获与 Qt 插件路径由 app.main 统一处理，本模块不重复安装
"""
import html  # noqa: F401  （已随日志助手移入 .window.logview，保留旧模块名可用）
import json
import os
import queue
import re  # noqa: F401  （已随常量移入 .window.consts，保留旧模块名可用）
import threading
import time
import types

from PyQt5.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QPlainTextEdit, QSystemTrayIcon, QMenu, QShortcut, QMessageBox, QStackedWidget, QDialog, QScrollArea, QFrame, QLabel)  # noqa: F401
from PyQt5.QtCore import Qt, QTimer, QEvent, QObject, QByteArray, pyqtSignal
from PyQt5.QtGui import QKeySequence, QTextCursor, QTextCharFormat, QColor, QCursor

from .. import extract as smart_extract    # noqa: F401
from .. import trail as deletion_trail     # noqa: F401
from .. import sevenzip as sevenzip_manager  # noqa: F401
from .. import paths
from .. import baidu_manifest as bm
from .. import db
from .. import hub
from ..config import (parse_hotkey, HOTKEY_ID, HOTKEY_ID_SHARE,
                      HOTKEY_ID_SHARE_PICK, MOD_NOREPEAT,
                      bomb_options_from_cfg, baidu_link_on)
from ..trust import add_trust_entry
from ..utils import (_norm_path_for_cfg, split_urls, is_baidu_pan_url,  # noqa: F401
                     watch_path_conflict)
from .widgets import (WatchCard,  # noqa: F401  （M3 起主界面不再创建，保留给目录弹窗/后续里程碑）
                      RainbowBorderButton,  # noqa: F401  （M3 起主界面不再使用，保留导入）
                      make_tray_icon, _HotkeyFilter, NavTabs, DirChipStrip,
                      show_toast, Glyph)
from . import style as ui_style
from .style import PALETTE
from .textfit import fit_text_heights
from . import pages as ui_pages
from .pages import TaskPage, LogPage, StatusBar
from .page_pwbook import PasswordBookPage
from .page_trail import TrailPage
from .page_settings import SettingsPage, _apply_card_shadow
from .dialogs import (SevenZipSetupDialog,
                      CloseActionDialog, TrustAskDialog, WatchDirDialog,
                      DragBehaviorDialog, TaskDetailsDialog, Scrim,
                      RecommendConfigDialog, apply_recommended_config)

# ---------------------------------------------------------------------------
# Stage 6f：模块级常量与助手已拆分到 .window 包（consts/logview/share_flow/chrome）。
# 这里显式再导出，保持 `autounpacker.ui.main_window.X` 旧路径可用；旧模块属性被
# 赋值时由文件底部转发 shim 同步写入新归属模块，新旧路径读写同一份状态。
# ---------------------------------------------------------------------------
import sys as _sys
from types import ModuleType as _ModuleType

from .window import chrome as _chrome_home  # noqa: F401
from .window import consts as _consts_home  # noqa: F401
from .window import logview as _logview_home  # noqa: F401
from .window import share_flow as _share_flow_home  # noqa: F401

from .window.consts import (  # noqa: F401
    SHARE_PREP_STALE_SEC, SHARE_PICK_WAIT_SEC, SHARE_VCODE_WAIT_SEC,
    PENDING_SHARE_TTL_SEC,
    SHARE_INVOKE_BUSY_MAX_SEC, SHARE_GESTURE_DEDUP_SEC, PENDING_SHARE_TEXT,
    PENDING_SHARE_TAG, SHARE_RECENT_MAX_AGE_SEC, IMAGE_EXTS,
    _QR_DROP_MAX_BYTES, _QR_ARCHIVE_MAGICS,
    _HUB_LOG_PREFIX, _LOG_VALUE_LABELS, _PAGE_KEYS, _SCREEN_MARGIN,
    _MIN_FLOOR_W, _MIN_FLOOR_H, _CHROME_COMPACT_W, _SHARE_ASK_NOTIFIED)
from .window.chrome import (  # noqa: F401
    _cycle_key, fit_window_size, fit_min_size, _PageScroll,
    _make_scrollable_page)
from .window.logview import (  # noqa: F401
    _APP_LINK_PREFIX, _APP_LINK_SETTINGS_LABEL, _app_anchor_of_block,
    _find_log_urls, _log_value_spans, _render_log_html, _copy_toast, _log_body,
    _record_degraded_link, _degraded_spans_for, _pop_degraded_link,
    _restore_link_span, _restore_degraded_in_view, _rerender_log_view,
    _restore_link_in_view, _log_view_for, _accepts_in_task_view,
    _append_log_html, _share_log,
    FoldController,
    _fold_item_at, _toggle_log_fold, _show_fold_tip, _hide_fold_tip)
from .window.share_flow import (  # noqa: F401
    _share_dlg_target, _share_window_alive, _share_code_in_window,
    _close_share_ask_dlg, _notify_share_used, _effective_share_code,
    _clipboard_share_target, _share_input_inflight, _share_gesture_wait_sec,
    _share_uk_for_surl, _mark_gesture_launch, _gesture_launched_recently,
    _share_invoke_busy_stale, _call_start_share_pick,
    _queue_share_intent, _pop_queued_share_intent,
    _queue_auto_share_intent, _pop_due_auto_share_intent,
    _auto_share_queue_len,
    _manual_reinvoke_guard, _share_parent_usable,
    _share_notify_via, _notify_fallback_allowed,
    _take_share_ask_notified, _announce_ask_code_hidden,
    _share_pan_open_blocked, _show_share_code_window,
    _pending_ask, _carry_ask_across_mode)

try:
    import win32api
    import win32con
    import win32gui
    import winerror
except ImportError:
    win32api = win32con = win32gui = winerror = None


# ---------- 网址信任：挂起队列的持久化（重启不丢；上限 50 条，超出丢最旧） ----------
PENDING_TRUST_MAX = 50


def _pending_trust_record(req):
    """把一条待确认请求压成可 JSON 持久化的最小记录（只留弹窗需要的字段）。"""
    req = req if isinstance(req, dict) else {}
    return {
        "url": str(req.get("url") or ""),
        "host": str(req.get("host") or ""),
        "category": req.get("category"),
        "purpose": str(req.get("purpose") or "open"),
    }


def load_pending_trust():
    """读取挂起的信任询问请求（启动恢复用）：缺失/损坏一律返回空列表。

    只保留 URL 非空的记录，并防御性裁到上限（写盘时已裁，此处兜底旧文件）。"""
    try:
        if not paths.PENDING_TRUST_FILE.exists():
            return []
        data = json.loads(paths.PENDING_TRUST_FILE.read_text(encoding="utf-8"))
        records = data.get("requests") if isinstance(data, dict) else None
        if not isinstance(records, list):
            return []
        out = [_pending_trust_record(r) for r in records
               if isinstance(r, dict) and str(r.get("url") or "").strip()]
        return out[-PENDING_TRUST_MAX:]
    except Exception:
        return []


def save_pending_trust(requests):
    """原子写挂起请求（先写 .tmp 再 os.replace，与 save_records/_save_temp_passwords 同口径）。"""
    try:
        records = [_pending_trust_record(r) for r in (requests or [])]
        payload = json.dumps({"requests": records[-PENDING_TRUST_MAX:]},
                             ensure_ascii=False)
        tmp = paths.PENDING_TRUST_FILE.with_name(
            paths.PENDING_TRUST_FILE.name + ".tmp")
        tmp.write_text(payload, encoding="utf-8")
        os.replace(tmp, paths.PENDING_TRUST_FILE)
    except Exception:
        pass


def push_pending_trust(requests, req):
    """追加一条待确认请求并裁到上限（超出丢最旧）；返回 (新列表, 丢弃条数)。

    纯函数（不碰磁盘/日志），便于离线验证上限行为；落盘与日志由调用方负责。"""
    out = list(requests or [])
    out.append(_pending_trust_record(req))
    dropped = max(0, len(out) - PENDING_TRUST_MAX)
    if dropped:
        out = out[dropped:]
    return out, dropped


class _ClearLogsConfirmBox(QMessageBox):
    """「清除日志」自绘确认模态（QMessageBox#modalCard，与「恢复默认」同一套自绘卡）。

    保留 QMessageBox.exec_() 语义，外观自建：头（标题 + ✕）/ 警告块（清除范围）/
    说明行（QLabel#stripHint）/ 页脚（取消 + 清除日志 #primary）。确认返回 True；
    取消 / Esc / ✕ 返回 False。样式全部来自既有 QSS（#modalCard / #warnBox /
    #warnText / #primary），不硬编码任何颜色。
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("modalCard")
        self.setWindowTitle("清除日志")
        self.setIcon(QMessageBox.NoIcon)
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setModal(True)
        self._confirmed = False
        # 隐藏标准按钮（保留 QMessageBox 契约：buttons()/clickedButton() 仍可用）
        self._ok_btn = self.addButton("清除日志", QMessageBox.AcceptRole)
        self._cancel_btn = self.addButton("取消", QMessageBox.RejectRole)
        for b in (self._ok_btn, self._cancel_btn):
            b.hide()
        for name in ("qt_msgbox_label", "qt_msgbox_informativelabel",
                     "qt_msgboxex_icon_label"):
            w = self.findChild(QLabel, name)
            if w is not None:
                w.hide()
        try:
            from PyQt5.QtWidgets import QDialogButtonBox
            bb = self.findChild(QDialogButtonBox)
            if bb is not None:
                bb.hide()
        except Exception:
            pass

        host = QWidget(self)
        v = QVBoxLayout(host)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)

        # 头：标题 + 关闭
        head = QFrame(host)
        head.setObjectName("modalHead")
        hl = QHBoxLayout(head)
        hl.setContentsMargins(16, 14, 16, 14)
        hl.setSpacing(10)
        title = QLabel("清除日志", head)
        title.setObjectName("modalTitle")
        hl.addWidget(title)
        hl.addStretch(1)
        close_btn = QPushButton(head)
        close_btn.setObjectName("modalClose")
        close_btn.setFixedSize(24, 24)
        close_btn.setCursor(Qt.PointingHandCursor)
        close_btn.setToolTip("取消")
        cl = QHBoxLayout(close_btn)
        cl.setContentsMargins(0, 0, 0, 0)
        glyph = Glyph("close", close_btn, 12, role="muted")
        glyph.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        cl.addWidget(glyph, 0, Qt.AlignCenter)
        close_btn.clicked.connect(self.reject)
        hl.addWidget(close_btn)
        v.addWidget(head)

        # 体：警告块 + 范围说明
        body = QWidget(host)
        bl = QVBoxLayout(body)
        bl.setContentsMargins(16, 16, 16, 16)
        bl.setSpacing(12)
        warn = QFrame(body)
        warn.setObjectName("warnBox")
        wl = QHBoxLayout(warn)
        wl.setContentsMargins(12, 10, 12, 10)
        wl.setSpacing(10)
        wicon = Glyph("alert", warn, 16, role="muted")
        wl.addWidget(wicon, 0, Qt.AlignTop)
        wtext = QLabel("清除日志会删除全部运行日志与落盘日志文件，且不能撤销。",
                       warn)
        wtext.setObjectName("warnText")
        wtext.setWordWrap(True)
        wl.addWidget(wtext, 1)
        bl.addWidget(warn)
        hint = QLabel("只清除日志：任务记录、密码本、设置与删除回溯不受影响。", body)
        hint.setObjectName("stripHint")
        hint.setWordWrap(True)
        bl.addWidget(hint)
        v.addWidget(body)

        # 脚：取消 + 清除日志（右对齐；#primary 走 QSS 主题色）
        foot = QFrame(host)
        foot.setObjectName("modalFoot")
        fl = QHBoxLayout(foot)
        fl.setContentsMargins(16, 12, 16, 12)
        fl.setSpacing(10)
        fl.addStretch(1)
        cancel_btn = QPushButton("取消", foot)
        cancel_btn.clicked.connect(self.reject)
        fl.addWidget(cancel_btn)
        clear_btn = QPushButton("清除日志", foot)
        clear_btn.setObjectName("primary")
        clear_btn.setCursor(Qt.PointingHandCursor)
        clear_btn.clicked.connect(self._on_confirm)
        fl.addWidget(clear_btn)
        v.addWidget(foot)

        # 自建内容占据原「按钮盒」那一行（隐藏项不参与布局）
        try:
            self.layout().addWidget(host, 3, 0, 1, 2)
        except Exception:
            pass
        host.setMinimumWidth(448)
        try:
            _apply_card_shadow(self, "pop")
        except Exception:
            pass

    def showEvent(self, event):   # noqa: N802 (Qt 命名)
        super().showEvent(event)
        try:
            self.setFixedWidth(480)
        except Exception:
            pass

    def _on_confirm(self):
        self._confirmed = True
        self.accept()

    def confirmed(self):
        """确认返回 True；取消 / Esc / ✕ / 未作选择返回 False。"""
        if self._confirmed:
            return True
        return self.clickedButton() is self._ok_btn

    @classmethod
    def ask(cls, parent=None):
        """弹出确认并返回布尔；构造/执行失败一律按「取消」处理（绝不抛进 UI）。"""
        try:
            box = cls(parent)
            box.exec_()
            return bool(box.confirmed())
        except Exception:
            return False


# 拖放解压「分卷未到齐」类错误的识别词：只对这类失败做「稍后自动重试」。
# 真机 2026-11-22 19:33：三个拖入的 mp4 分别装着同一套 Sayumi7 分卷的一段
# （z02 / z01 / zip 末卷）；串行化之后仍可能出现「先跑的那条缺兄弟卷」，
# 松开门闸等兄弟卷产出后整包重试即可，绝不把这种情况当永久失败。
_GAP_HINTS = ("Missing volume", "Unexpected end of archive", "缺卷",
              "分卷未到齐", "分卷不完整", "Cannot open the file as")


def _is_split_gap_text(err):
    """错误文本是否属于「分卷未到齐」类（可用于稍后重试）。绝不抛异常。"""
    try:
        e = str(err or "")
        return any(k in e for k in _GAP_HINTS)
    except Exception:
        return False


class MainWindow(QMainWindow):
    def __init__(self, state, hub, show_event=None, pauser=None,
                 defer_initial_load=False):
        """`defer_initial_load`：把「首批数据装载」延后到主窗 show 之后的空闲时刻。

        实测冷启动约 2.26s，其中约 2.05s 全在 __init__（日志页整页渲染约 1.4s、
        任务卡与「该任务日志」约 1.0s）。True 时窗口先出现（约 0.25s），装载随后在
        事件循环空闲时完成；默认 False = 原先的同步装载（全部离线测试与直接构造走
        这条路径，行为逐字不变）。
        """
        super().__init__()
        self.state = state
        self.hub = hub
        self.show_event = show_event
        self.pauser = pauser
        # 任务栏按钮进度（Windows 任务栏图标上的进度条）：解压时在任务栏按钮上
        # 显示百分比（与下载软件一样）。QtWinExtras 不可用时对象自身静默 no-op。
        try:
            from .taskbar_progress import TaskbarProgress
            self._taskbar_progress = TaskbarProgress()
        except Exception:
            self._taskbar_progress = None
        self.setWindowTitle("AutoUnpacker")
        # 精简模式（定稿·方案 E）：独立小窗 CompactWindow 与本窗**互斥显示**；
        # 主窗自身尺寸/布局不变（规格 §11.8）。懒建：首次切换时才构造。
        self._compact_window = None
        # 主窗几何记忆（2026-09-28）：saveGeometry/restoreGeometry 自带越界钳制；
        # `_geo_ready` 在恢复完成、防抖定时器建好后置真，恢复/构造期间不写盘。
        self._geo_ready = False
        # M3 工作台布局（标签页 + 胶囊条 + 248px 右栏）：默认宽高 1280×800
        # （2026-09-28 由旧设计稿 1440×880 收小一档：用户反馈默认过大）。
        # 已存几何优先；无/坏值才回落默认。DPI/分辨率自适应见 fit_window_size。
        _aw, _ah = self._available_geometry()
        self._restore_geometry(_aw, _ah)
        self.setWindowIcon(make_tray_icon())
        self.setAcceptDrops(True)   # 支持拖入文件临时解压
        self._build_ui()
        self._drain_timer = QTimer(self)
        self._drain_timer.timeout.connect(self._drain)
        self._drain_timer.start(200)
        # 任务生命周期刷新（防抖）：后台每次写 tasks 表投一条 {"type":"task"}，这里用
        # 单次定时器合并——首个事件后 250ms 内到达的事件不再各自触发，整表重建被
        # 限制在 ≤4 次/秒（解压时哪怕日志刷屏也不会引发刷新风暴）。
        self._tasks_refresh_timer = QTimer(self)
        self._tasks_refresh_timer.setSingleShot(True)
        self._tasks_refresh_timer.setInterval(250)
        self._tasks_refresh_timer.timeout.connect(self._on_tasks_refresh_timer)
        self._initial_load_done = False
        if defer_initial_load:
            # 首屏优先：装载延后到 show 之后的空闲时刻（见 _deferred_initial_load）。
            QTimer.singleShot(0, self._deferred_initial_load)
        else:
            self._do_initial_load()
        # 先按当前（已被屏幕收敛的）宽度做紧凑化，再算最小尺寸：装饰收起后
        # minimumSizeHint 才是放大 200% 时真实需要的下限。
        self._apply_chrome_compact()
        # 最小尺寸必须在 show 之前收敛：布局最小尺寸被长内容顶大时，
        # 超过屏幕的最小尺寸会让窗口在显示时被撑到屏外（见 fit_min_size）。
        self._apply_screen_limits()
        # 主窗几何防抖（2026-09-28）：拖动/缩放期间单次 500ms 合并写盘（绝不逐帧
        # 写 config）；建好后才置 `_geo_ready`，构造期的内部 resize 一概不写。
        self._geo_timer = QTimer(self)
        self._geo_timer.setSingleShot(True)
        self._geo_timer.setInterval(500)
        self._geo_timer.timeout.connect(self._save_geometry)
        self._geo_ready = True
        self._setup_tray()
        if self.show_event is not None:
            self._show_check = QTimer(self)
            self._show_check.timeout.connect(self._check_show_request)
            self._show_check.start(400)
        app = QApplication.instance()
        if app is not None:
            self._hotkey_filter = _HotkeyFilter(
                self._show_window, self._on_system_theme_changed,
                self._on_share_hotkey,
                on_hotkey_share_pick=self._on_share_code_hotkey)
            app.installNativeEventFilter(self._hotkey_filter)
        # 全局快捷键：**等窗口显示后再注册**。在 __init__ 里立刻注册时，winId()
        # 拿到的原生窗口句柄可能尚未“坐实”，偶发 RegisterHotKey 失败(1400 无效句柄)；
        # 延后注册 + 失败重试可彻底消除这个启动偶发。
        # 全局热键的**真实注册结果**（None=未尝试/不适用，True=已注册，False=失败）。
        # 底栏据此诚实标注「（未生效）」，不再拿配置值冒充已生效（见 _sync_hotkey_display）。
        self._hotkey_ok = {"main": None, "share": None, "share_pick": None}
        # 每个热键的注册状态 (state, msg)：供设置页对应行就地显示失败原因
        # （state: ok / unset / disabled / skipped / busy / badhandle / invalid / error）
        self._hotkey_state = {"main": None, "share": None, "share_pick": None}
        QTimer.singleShot(600, self._register_hotkey)
        # 主界面快捷键：Esc / Ctrl+W 触发关闭（走 close_action 逻辑：
        # 询问弹窗 / 隐藏到托盘 / 关闭程序）。仅主界面激活时生效，
        # 模态对话框（设置/密码本等）打开时不干扰。
        self._esc_sc = QShortcut(QKeySequence("Esc"), self)
        self._esc_sc.activated.connect(self.close)
        self._cw_sc = QShortcut(QKeySequence("Ctrl+W"), self)
        self._cw_sc.activated.connect(self.close)
        # 标签页切换：浏览器惯例 Ctrl+PgDn=下一个 / Ctrl+PgUp=上一个（循环）。
        # 与 Esc/Ctrl+W 同为窗口级 QShortcut：仅主界面激活时生效。
        self._next_tab_sc = QShortcut(QKeySequence("Ctrl+PgDown"), self)
        self._next_tab_sc.activated.connect(lambda: self._cycle_page(1))
        self._prev_tab_sc = QShortcut(QKeySequence("Ctrl+PgUp"), self)
        self._prev_tab_sc.activated.connect(lambda: self._cycle_page(-1))
        # 网址信任：挂起的询问请求（数据目录持久化，重启不丢）+ 当前打开的
        # 确认弹窗（防叠加）；恢复的请求在窗口显示后经 _process_pending_trust 弹出。
        self._pending_trust = load_pending_trust()
        self._trust_dlg = None
        # 分享「拉起」：同一时刻只允许一个后台拉起任务（防重复），
        # 自动/手动两条路径共用该忙标志
        self._share_invoke_busy = False
        # 忙标志起始时刻：worker 卡死超过 SHARE_INVOKE_BUSY_MAX_SEC 时强制复位
        self._share_invoke_started_ts = 0.0
        # 无登录态实验链路：本进程首次真正自动拉起时提醒一次（手动路径绝不提醒）
        self._share_nologin_warned = False
        # d7：同一分享本次运行重复拉起需征得用户同意。进程内兜底集合：
        # baidu_manifest 计数器不可用（或测试桩）时保证「只在首见自动拉起」。
        self._share_launched_surls = set()
        # 手势拉起时间戳（surl -> ts）：同一链接随后经解析管线自动分支再次出现时
        # 静默去重，避免「一次手势 → 两次拉起」（见 _gesture_launched_recently）。
        self._share_gesture_launch_ts = {}
        # 二维码解码期「预定任务」：手势在「无分享记录 + 正在解码二维码」时落空，
        # 登记一次性补按（{kind, at}），解码出百度分享链接（share_link 事件）后自动
        # 执行；超过 PENDING_SHARE_TTL_SEC 作废。Alt+3 本次不接线，kind 备用。
        self._pending_share_gesture = None
        # 手动拉起意图排队：同一时刻只允许一条分享管线，忙时（Alt+2/Alt+3）产生的
        # 手动意图排进队列，由 _drain 在忙标志释放后按序补执行；自动路径（manual=
        # False）不排队，保持原「已跳过」行为。
        self._queued_share_intents = []
        # d3：当前打开的「提取码询问」/「文件挑选」面板（防叠加）。后台 worker 只
        # 通过 hub 队列请求，控件一律在 Qt 线程构造。
        self._share_ask_dlg = None
        self._share_pick_dlg = None
        # 拖放在途文件去重：同一文件的真实身份（绝对路径 + 大小 + mtime）为键，
        # 防止同一文件被拖入两次（或 重试 连点）而并发解压进同一输出目录、互相
        # 抢占任务行终态。键在起线程前置位、worker 的 finally 里必定移除（异常也不漏）。
        self._drop_inflight = {}
        self._drop_inflight_lock = threading.Lock()
        # 拖放解压串行闸：同一时刻只跑一条拖放流水线。一次拖入多个**属于同一套分卷**
        # 的文件时（真机 2026-11-22 19:33：三个 mp4 分别装着 Sayumi7 的 z02 / z01 /
        # zip 末卷），三条流水线会并行去解、互相抢占/移动同一批卷文件 —— 结果一条
        # 报「时间戳校准失败（文件被占用）」、另一条因缺卷报「密码错误」。
        # 串行后：前两条先各自解出分卷并保留，最后一条归拢整套再解，全部正确。
        self._drop_extract_lock = threading.Lock()

    # ---------- 首批数据装载（首屏优先：可延后到 show 之后） ----------
    def _do_initial_load(self):
        """首批装载：目录胶囊 + 任务表 + 徽标/统计 + 日志页 + 该任务日志。

        原先这里是 `rebuild_cards()` 紧跟 `_refresh_all()`：两者都会
        `_reload_log_page(force=True)`（rebuild_cards 因 `_strip_sig` 首见必变，
        _refresh_all 又强制一次），于是**同一份日志整页渲染两遍**。首次装载只需
        一遍——`rebuild_cards()` 内那次已带正确的路径与滤镜，故这里显式展开
        `_refresh_all()` 的四步、省掉重复的那一遍。其余调用方仍走 `_refresh_all()`。
        """
        if self._initial_load_done:
            return
        self._initial_load_done = True
        self.rebuild_cards()
        self._refresh_tasks()
        self._refresh_meta(force=True)
        self._refill_task_log()

    def _deferred_initial_load(self):
        """show 之后由定时器调用：跑首批装载，再按内容重算布局下限。

        精简模式只补小窗真正要显示的东西（队列计数 + 紧凑列表），主窗那套首批装载
        （目录胶囊 / 任务全表 / 元信息 / **日志页整页渲染**）一概不做——小窗里一行都
        看不到，却要点掉约两秒（实测小窗与完整模式启动耗时几乎相同，正是这个原因）。
        切回完整界面时由 `_toggle_compact(False)` 再补跑（`_do_initial_load` 自带幂等）。
        """
        if self.is_compact():
            try:
                cw = getattr(self, "_compact_window", None)
                if cw is not None:
                    cw.refresh_tasks()
            except Exception:
                pass
        else:
            try:
                self._do_initial_load()
            except Exception:
                pass
        # 装载后布局最小尺寸会随内容变化：空内容下算出的下限偏小，
        # 内容到位后按同口径重算一次，避免长内容把窗口顶到屏外。
        try:
            self._apply_chrome_compact()
        except Exception:
            pass
        try:
            self._apply_screen_limits()
        except Exception:
            pass

    def _build_ui(self):
        """M3 工作台：NavTabs + DirChipStrip + 页面栈（任务/日志/密码本/回溯/设置）+ StatusBar。

        组件树见 FINAL-SPEC §1；旧的 WatchCard 滚动卡列表不再常驻主页面（只在目录弹窗用）。
        """
        # ---- 工作台运行期状态（M3）----
        self._failed_filter = False       # 失败过滤唯一状态（任务页分段 + 底栏按钮共用）
        self._dir_states = {}             # 规范化目录 -> (state, progress, name)
        self._strip_sig = None            # 目录签名：变化才重建筛选 chip（不丢用户选择）
        self._watchdir_dlg = None         # 当前打开的目录设置弹窗（移除目录后关闭它）
        # M3-QA：日志页/右栏缓存。滤镜集合与数据都没变时切页不再重查重画；
        # 新日志、滤镜变化、清空、显式刷新都会置脏（见 _append_log/_mark_log_dirty）。
        self._log_cache_sig = None
        self._log_cache_dirty = True
        self._log_counts_dirty = True     # 级别分段计数需重算（视图由实时追加保持最新）
        self._meta_cache_dirty = True
        # 最近一次「整页快照」已画出的 log_index 行 id 集：两个日志视图各一份。
        # 启动期后台线程先写日志（探测/监听），窗口稍后才 drain 队列；没有这份
        # 记录时同一批启动行会被"快照 + 实时追加"各画一遍（真机=两组重复的日志）。
        self._log_rendered_ids = set()
        self._task_rendered_ids = set()
        # 任务表缓存：任务写入路径经 _emit_tasks_changed / 生命周期定时器刷新并清脏；
        # 切回任务页只在脏时重建（没有任务变化就不重查重画）。
        self._tasks_dirty = True
        # 加载态（转圈遮罩）协调：装载期间暂停 drain / 任务表防抖定时器，避免泵事件
        # 让后台消息在「清空重建」中途插入；重入的重载请求合并为 pending 稍后补跑。
        self._ui_load_depth = 0
        self._log_reload_busy = False
        self._log_reload_pending = False
        self._log_reload_pending_force = False
        self._refill_busy = False
        self._refill_pending = False

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # 顶部：标签页 + 暂停按钮（原型 11 的 tabbar actions）
        top = QWidget(central)
        top.setObjectName("navTabs")      # 借用 QSS 的 navTabs 底边线（与内层同一条线）
        top.setAttribute(Qt.WA_StyledBackground, True)
        top_lay = QHBoxLayout(top)
        top_lay.setContentsMargins(0, 0, 12, 0)
        top_lay.setSpacing(8)
        self.nav_tabs = NavTabs(top)
        self.nav_tabs.set_tabs([("tasks", "任务"), ("log", "运行日志"),
                                ("password", "密码本"), ("trail", "删除回溯"),
                                ("settings", "设置")])
        self.nav_tabs.currentChanged.connect(self._on_nav_changed)
        top_lay.addWidget(self.nav_tabs, 1)
        self.pause_btn = QPushButton("暂停", top)
        self.pause_btn.setObjectName("pause")
        self.pause_btn.setFixedWidth(52)
        self.pause_btn.setCursor(Qt.PointingHandCursor)
        self.pause_btn.clicked.connect(self._toggle_pause)
        top_lay.addWidget(self.pause_btn, 0, Qt.AlignVCenter)
        # 完整界面 → 精简界面的入口（规格 §6.1/§7）：切过去后本窗隐藏、小窗显示。
        # 不设 FixedWidth：「精简界面」比「暂停」宽；样式复用 #pause 那条规则。
        # 必须用 lambda：clicked 会回传 checked(bool)，直接绑会被当成 on=False。
        self.compact_btn = QPushButton("精简界面", top)
        self.compact_btn.setObjectName("compact")
        self.compact_btn.clicked.connect(lambda *_: self._toggle_compact(True))
        top_lay.addWidget(self.compact_btn, 0, Qt.AlignVCenter)
        # 问题反馈：走「系统邮件客户端 / 复制到剪贴板」，不建任何自建接口
        # （客户端里的提交地址必被挖出，直连接口只会变成刷垃圾的入口）。
        self.feedback_btn = QPushButton("! 问题反馈", top)
        self.feedback_btn.setObjectName("feedback")
        self.feedback_btn.setCursor(Qt.PointingHandCursor)
        self.feedback_btn.setToolTip("遇到问题？点这里反馈（发送邮件 / 复制反馈信息）")
        self.feedback_btn.clicked.connect(self._open_feedback)
        top_lay.addWidget(self.feedback_btn, 0, Qt.AlignVCenter)
        root.addWidget(top)

        # 目录胶囊条（三个页面常显）
        self.chip_strip = DirChipStrip(central)
        self.chip_strip.dirActivated.connect(self._on_chip_dir_activated)
        self.chip_strip.addRequested.connect(self._add_path)
        self.chip_strip.orderChanged.connect(self._on_chip_order_changed)
        self.chip_strip.dragBehaviorRequested.connect(
            self._open_drag_behavior_dialog)
        self.add_btn = self.chip_strip.add_btn     # 兼容旧属性（见 _update_rainbow）
        root.addWidget(self.chip_strip)

        # 页面栈
        self.pages = QStackedWidget(central)

        # 该任务日志视图：沿用既有 _append_log 管线（着色 / 可点链接 / 静默复制）
        self.log_box = QPlainTextEdit()
        self.log_box.setMaximumBlockCount(3000)
        self.log_box.setReadOnly(True)
        self.log_box.setMinimumHeight(60)
        self.log_box.viewport().installEventFilter(self)
        self.log_box.viewport().setMouseTracking(True)
        # 该任务日志同款折叠（与运行日志页共用 FoldController 一套实现）：
        # 块内原始行先攒着，收尾行到达折成一行、点击展开；视图外一行不动。
        self.log_box_folds = FoldController(self.log_box,
                                            render=self._append_log_to,
                                            parent=self)

        self.task_page = TaskPage(self.log_box, self.pages)
        self.task_page.taskActivated.connect(self._on_task_activated)
        self.task_page.taskDoubleClicked.connect(self._on_task_double_clicked)
        self.task_page.taskDeselected.connect(lambda: self._select_task(None))
        self.task_page.actionTriggered.connect(self._on_task_action)
        self.task_page.bulkIgnoreRequested.connect(self._ignore_tasks)
        self.task_page.copyRequested.connect(self._copy_task_log)
        self.task_page.scopeChanged.connect(self._on_task_scope_changed)
        self.task_page.resultFilterChanged.connect(self._set_failed_filter)
        self.task_page.logScopeChanged.connect(lambda _s: self._refill_task_log())
        self.task_page.refreshRequested.connect(self._refresh_all)
        # 任务页「该任务日志」头部的「清除日志」：与运行日志页同一个宿主入口
        self.task_page.clearLogRequested.connect(self._on_clear_logs_requested)
        self.pages.addWidget(_make_scrollable_page(self.task_page))

        self.log_page = LogPage(self._append_log_to, self.pages)
        self.log_page.filtersChanged.connect(self._reload_log_page)
        self.log_page.taskActivated.connect(self._on_need_task_activated)
        self.log_page.actionTriggered.connect(self._on_needs_action)
        self.log_page.notice.connect(self._append_log)
        # 「清除日志」：旧「清空」接线保留（下一次切回日志页仍会重查一次，兼容既有
        # 行为）；真正清空走确认框 -> clear_logs()（两个按钮共用同一个宿主入口）。
        # 两个 clicked 槽按顺序接线：_mark_log_dirty 先跑、确认链路后跑——clear_logs()
        # 总在最后执行，缓存标记收尾一致，切页不会再用旧行重画。
        try:
            self.log_page.clear_btn.clicked.connect(self._mark_log_dirty)
        except Exception:
            pass
        try:
            self.log_page.clear_btn.clicked.connect(self.log_page.clearRequested.emit)
            self.log_page.clearRequested.connect(self._on_clear_logs_requested)
        except Exception:
            pass
        # 运行日志页也接入同一套悬停/点击管线（渲染器已共用，事件过滤在这里补齐）
        try:
            self.log_page.log_view.viewport().installEventFilter(self)
            self.log_page.log_view.viewport().setMouseTracking(True)
        except Exception:
            pass
        self.pages.addWidget(_make_scrollable_page(self.log_page))

        # M4：三个正式页常驻标签壳（构造一次复用）；过渡占位页与「打开旧弹窗」按钮已移除。
        # notice 一律走日志页同款既有通道（_append_log），不新造提示机制。
        self.password_page = PasswordBookPage(self.state, self.pages)
        self.password_page.notice.connect(self._append_log)
        self.password_page.changed.connect(self._refresh_badges)
        self.trail_page = TrailPage(self.pages)
        self.trail_page.notice.connect(self._append_log)
        self.settings_page = SettingsPage(
            self.state, self.hub, self.pages,
            on_hotkey_change=self._register_hotkey,
            on_theme_change=self.on_theme_changed)
        self.settings_page.notice.connect(self._append_log)
        self.settings_page.watchPathsChanged.connect(self.rebuild_cards)
        self.settings_page.hotkeyChanged.connect(
            lambda _hk: self._sync_hotkey_display())
        self.settings_page.settingsSaved.connect(self._on_settings_saved)
        try:
            self.settings_page.ucWindowRequested.connect(
                lambda: self._open_uc_window())
        except Exception:
            # 测试里的 StubSettingsPage 没有该信号：缺了也不影响其它功能。
            pass
        for page in (self.password_page, self.trail_page, self.settings_page):
            self.pages.addWidget(_make_scrollable_page(page))
        root.addWidget(self.pages, 1)

        # 底栏：左状态区 + 右纵向播报
        self.statusbar = StatusBar(central)
        self.statusbar.failRequested.connect(self._on_fail_requested)
        root.addWidget(self.statusbar)

        # 进度一律走 StatusBar（细进度 + 百分比）与目录胶囊，不再保留无父级的
        # 兼容进度条：父级为空的 QWidget 一旦 show() 就会变成独立浮窗（旧 _drain
        # 分支曾如此，用户可见）。此处已彻底移除，杜绝浮窗复现。

        # 初始显示（设置弹窗可能改配置，打开时再同步）
        try:
            self.statusbar.set_poll_interval(
                self.state.snapshot().get("poll_interval", 2))
        except Exception:
            pass
        self._sync_hotkey_display()
        # 底栏滚动提示组（ticker + 「使用提示」 + bolt 图标）与响应式、设置保存
        # 共用同一应用路径；构造期先按配置与当前宽度落位。
        self._apply_status_tips()

    # ---------- 拖放临时解压 ----------
    @staticmethod
    def _drop_http_urls(mime):
        """拖入内容里的 http(s) 链接（浏览器拖图片元素给的是远端地址，不是本地文件）。"""
        out = []
        try:
            for u in mime.urls():
                s = str(u.toString() or "")
                low = s.lower()
                if low.startswith("http://") or low.startswith("https://"):
                    out.append(s)
        except Exception:
            pass
        return out

    def dragEnterEvent(self, e):
        """接受：本地文件（含多个）、浏览器拖来的图片数据、http(s) 图片链接。

        仍**拒绝**纯文本 mime 与非 http(s) 的远端链接（如 ftp）：那是既有契约
        （只处理文件与可抓取的 http(s) 图片），不是遗漏。"""
        mime = e.mimeData()
        try:
            if mime.hasUrls() and any(u.isLocalFile() for u in mime.urls()):
                e.acceptProposedAction()
                return
            if mime.hasImage() or self._drop_http_urls(mime):
                e.acceptProposedAction()
                return
        except Exception:
            pass
        e.ignore()

    def dropEvent(self, e):
        """拖入落地：本地文件走智能解压；图片数据 / http(s) 链接走二维码识别。

        - 只处理拖入的文件本身；同目录其他文件不处理（除非是它自己的分卷兄弟）
        - 输出到文件所在目录（default_output_dir 自动建同名目录）
        - 分卷：拖入首卷（.001）正常处理；拖入非首卷（.002）提示跳过，
          等待首卷；伪装分卷名的完整包正常处理
        - 图片数据与链接都指向「识别二维码」（不解压、不落任务行）；两者同时存在时
          优先用本地图片数据（不联网、不重复解码）。
        """
        mime = e.mimeData()
        paths = []
        try:
            for u in mime.urls():
                if u.isLocalFile():
                    from pathlib import Path
                    p = Path(u.toLocalFile())
                    if p.is_file():
                        paths.append(p)
        except Exception:
            pass
        urls = self._drop_http_urls(mime)
        image = None
        try:
            if mime.hasImage():
                image = mime.imageData()
        except Exception:
            image = None
        if not paths and not urls and image is None:
            e.ignore()
            return
        e.acceptProposedAction()
        for p in paths:
            self._handle_drop_file(p)
        if image is not None:
            if urls:
                # 用户反馈「元素在浏览器里已加载好，程序为何还联网」：图片数据与
                # 网址链接同时存在时只用本地图片数据，明确记一行；宿主桩没有
                # 日志能力（如既有拖放单测）时跳过，绝不因此影响落地处理。
                log = getattr(self, "_append_log", None)
                if callable(log):
                    log("[拖放] 同时收到图片数据与网址链接：使用本地图片数据，不发起网络请求")
            self._handle_drop_image(image)
        elif urls:
            for u in urls:
                self._handle_drop_url(u)

    def _drop_qr_allowed(self):
        """拖入的网址 / 图片是否允许做二维码识别（与拖入图片文件同一组开关）。"""
        try:
            cfg = self.state.snapshot()
        except Exception:
            return False
        return bool(cfg.get("drop_enabled", True)
                    and cfg.get("drop_qr_recognize", True))

    def _handle_drop_url(self, url):
        """拖入的 http(s) 图片链接：交给二维码管线抓取解码（不落任务、不解压）。

        复用剪贴板那条链路（QRMonitor._maybe_process_url）：自带「下载识别」信任门、
        16MB 上限、魔数判图片、子进程解码。force=True：这是用户显式拖入的动作。"""
        if not self._drop_qr_allowed():
            self._append_log("[拖放] 二维码识别已在「拖拽行为」中关闭，忽略拖入的网址")
            return
        mon = getattr(self.hub, "qr_monitor", None)
        if mon is None:
            self._append_log("[拖放] 二维码识别不可用（依赖缺失），忽略拖入的网址")
            return
        self._append_log(f"[拖放] 识别拖入网址的二维码: {url}")

        def _work():
            # A：与「队列输入」同口径登记一次「分享输入在途」——拖入的网址此前直接
            # 调 _maybe_process_url（绕过 _enqueue），手势（Alt+2/Alt+3）便判定不出
            # 「正在解析」→ 立刻回退上一条旧记录（正是「按了手势却拉起上一条」的根因）。
            # 用 monitor 既有的防御性包装；桩 / 缺依赖（无此方法）按「无能力」跳过，
            # 绝不抛异常——这条路径的历史宿主不一定具备该方法。
            _begin = getattr(mon, "_share_input_begin", None)
            _end = getattr(mon, "_share_input_end", None)
            _begun = False
            if callable(_begin):
                try:
                    _begin()
                    _begun = True
                except Exception:
                    _begun = False
            try:
                mon._maybe_process_url(str(url), force=True)
            except Exception as ex:
                self._append_log(f"[拖放] 网址二维码识别出错: {ex}")
            finally:
                if _begun and callable(_end):
                    try:
                        _end()
                    except Exception:
                        pass

        import threading
        threading.Thread(target=_work, daemon=True).start()

    def _handle_drop_image(self, image):
        """拖入的原始图片数据（浏览器图片元素）：存临时 PNG 后走同一条识别链路。"""
        if not self._drop_qr_allowed():
            self._append_log("[拖放] 二维码识别已在「拖拽行为」中关闭，忽略拖入的图片")
            return
        mon = getattr(self.hub, "qr_monitor", None)
        if mon is None:
            self._append_log("[拖放] 二维码识别不可用（依赖缺失），忽略拖入的图片")
            return
        import tempfile
        from pathlib import Path
        tmp = Path(tempfile.gettempdir()) / ("autounpacker_drop_qr_%d.png"
                                             % int(time.time() * 1000))
        try:
            saved = bool(hasattr(image, "save") and image.save(str(tmp), "PNG"))
        except Exception as ex:
            saved = False
            self._append_log(f"[拖放] 拖入图片保存失败: {ex}")
        if not saved:
            return
        self._append_log("[拖放] 识别拖入图片的二维码")

        def _work():
            try:
                mon.feed_image_file(str(tmp), force=True)
            except Exception as ex:
                self._append_log(f"[拖放] 图片二维码识别出错: {ex}")

        import threading
        threading.Thread(target=_work, daemon=True).start()

    def _handle_drop_file(self, path, task_id=0):
        """后台线程处理单个拖入文件（不阻塞界面）。

        队列「重试」也复用本入口（见 _retry_task）：重试是用户显式动作，不受
        「拖拽行为」总开关约束（`_drop_from_retry` 为真时跳过总开关判定，其余
        行为设置照常生效）。

        `task_id`：重试时由调用方传入**用户点的那一行**，整个解压过程直接改这一行
        的状态。不传（拖入）才按「目录 + 文件名」找/建行 —— 否则重试会另建一行，
        原行永远停在 need_password，用户再点一次就报「源文件已不在」（2026-11-10）。
        """
        import os as _os
        from pathlib import Path
        path = Path(path)

        # 「拖拽行为」设置（缺键一律按默认 True/True/True/False，与旧版逐字一致）
        try:
            drop_cfg = self.state.snapshot() or {}
        except Exception:
            drop_cfg = {}
        if (not getattr(self, "_drop_from_retry", False)
                and not bool(drop_cfg.get("drop_enabled", True))):
            self.hub.log(f"拖放: 已在「拖拽行为」中关闭，不处理: {path.name}")
            return
        drop_qr = bool(drop_cfg.get("drop_qr_recognize", True))
        drop_nested = bool(drop_cfg.get("drop_nested", True))
        drop_delete_source = bool(drop_cfg.get("drop_delete_source", False))

        # 目录：不支持，跳过
        if path.is_dir():
            self.hub.log(f"拖放: 目录不可解压，跳过: {path.name}")
            return

        # 下载未完成：跳过
        if smart_extract.is_incomplete_download(path):
            self.hub.log(f"拖放: 文件未下载完成，暂不解压: {path.name}")
            return

        # 非首卷分卷：等待首卷，不单独解压
        if smart_extract.is_non_first_volume(path.name):
            self.hub.log(f"拖放: 这是非首卷分卷，请拖入首卷（如 .001）统一处理: {path.name}")
            return

        # 移动安装包等不自动解压
        if smart_extract.is_do_not_extract(path.name):
            self.hub.log(f"拖放: 移动安装包/交付物，保持原样: {path.name}")
            return

        # 二维码图片：拖入即识别。廉价前置过滤——先只认图片扩展名，再读前 32 字节
        # 魔数；这样「一眼就是图片」的文件绝不进入昂贵的多格式归档扫描。
        # 「拖拽行为」关闭二维码识别时整段跳过，图片按普通文件回落（非压缩包即跳过）。
        if drop_qr and path.suffix.lower().lstrip(".") in IMAGE_EXTS:
            header = b""
            try:
                with open(path, "rb") as _fh:
                    header = _fh.read(32)
            except OSError:
                header = b""
            # 伪装成图片扩展名的压缩包：回落既有归档路径，既有能力不破。
            if not any(header.startswith(m) for m in _QR_ARCHIVE_MAGICS):
                try:
                    _size = path.stat().st_size
                except OSError:
                    _size = 0
                if _size > _QR_DROP_MAX_BYTES:
                    self.hub.log(
                        f"拖放: 图片过大，未做二维码识别（上限 16MB）: {path.name}")
                    return
                qr_monitor = getattr(self.hub, "qr_monitor", None)
                try:
                    from ..monitors import QRMonitor
                    # 契约：QRMonitor.is_image_bytes 为公开静态方法；旧版本仅有
                    # 私有同名实现，取其回落以免拖入真实二维码图片时崩溃。
                    _img_check = (getattr(QRMonitor, "is_image_bytes", None)
                                  or getattr(QRMonitor, "_is_image_bytes", None))
                except Exception:
                    _img_check = None
                if callable(_img_check) and _img_check(header):
                    if qr_monitor is None:
                        self.hub.log(
                            f"拖放: 二维码监控不可用，跳过图片识别: {path.name}")
                        return
                    # PIL 读盘 + PNG 编码可能阻塞：放入短命守护线程，绝不卡 UI。
                    # 此路径绝不做解压、绝不建任务行（二维码解码不是解压任务，
                    # 与剪贴板二维码路径同一语义）。
                    def _feed_qr(p=path, m=qr_monitor):
                        try:
                            ok = m.feed_image_file(str(p), force=True)
                        except Exception as e:
                            self.hub.log(f"拖放: 二维码图片处理出错: {p.name}: {e}")
                            return
                        if ok:
                            self.hub.notify("识别二维码图片", f"拖入的图片: {p.name}")
                            self.hub.log(f"拖放: 已识别二维码图片: {p.name}")
                    threading.Thread(target=_feed_qr, daemon=True).start()
                    return

        # 非压缩包且不是分卷：跳过。分卷判定额外走「同目录干净兄弟卷反推」兜底，
        # 应对上传者用任意脏字符插进分卷名（如 xxx.删除7z.删除001）的情况。
        _vol_by_sibling = False
        try:
            _vol_by_sibling = bool(
                smart_extract.infer_volume_name_from_siblings(path))
        except Exception:
            _vol_by_sibling = False
        if (not smart_extract.is_archive_file(path)
                and not smart_extract.is_volume_name(path.name)
                and not _vol_by_sibling):
            self.hub.log(f"拖放: 不是压缩包，跳过: {path.name}")
            return

        # 在途去重：同一文件（真实身份 = 绝对路径 + 大小 + mtime）正在解压时忽略
        # 重复拖入 / 连点重试，避免并发解压进同一输出目录、互相抢占任务行终态。
        # 键在起线程前置位，worker 的 finally 必定移除（异常路径也不漏）。
        try:
            _st = path.stat()
            inflight_key = f"{path.resolve()}|{_st.st_size}|{int(_st.st_mtime)}"
        except Exception:
            inflight_key = str(path)
        with self._drop_inflight_lock:
            if inflight_key in self._drop_inflight:
                self.hub.log(f"拖放: 该文件正在解压中，忽略重复拖入: {path.name}")
                return
            self._drop_inflight[inflight_key] = int(time.time())

        self.hub.notify("发现压缩包", f"拖放解压: {path.name}")

        # 与监听路径同一套任务行语义：拖入即建行（queued），让队列无需任何操作
        # 就能立刻看到它；source_dir 取文件所在目录（与 find_open_task 的重试复用键
        # 对齐），失败时 tid=0 也不影响解压本身。
        tid = 0
        try:
            tid = int(task_id or 0)
        except Exception:
            tid = 0
        if tid:
            try:
                if not db.get_task(tid):
                    tid = 0        # 记录已被删：退回拖放语义（新建行）
            except Exception:
                tid = 0
        if not tid:
            try:
                tid = (db.find_open_task(str(path.parent), path.name)
                       or db.add_task(
                           file_name=path.name,
                           file_size=(path.stat().st_size if path.exists() else None),
                           source_dir=str(path.parent), output_dir=None,
                           mode="drop", state="queued"))
            except Exception:
                tid = 0
        if tid:
            self._emit_tasks_changed()

        def _run():
            # 线程级日志上下文：拖放任务也挂到「该任务日志」下（与监听路径同一套
            # set/clear 语义），否则解压全程日志无处归档、任务日志页空白。桩 hub
            # 没有此能力时静默跳过，既有测试不受影响。
            _set_ctx = getattr(self.hub, "set_log_context", None)
            _clr_ctx = getattr(self.hub, "clear_log_context", None)
            if callable(_set_ctx):
                try:
                    _set_ctx(source_dir=str(path.parent), task_id=tid)
                except Exception:
                    pass
            try:
                # 源文件已不在（同批次的分卷已被成功解压并回收 / 用户自己删了）：
                # 直接按「已了结」收尾，不再排队、不再解压、更不报失败。
                if not path.exists():
                    self.hub.log(f"拖放: 源文件已不存在（可能已被同批次的解压回收），"
                                 f"跳过: {path.name}")
                    if tid:
                        try:
                            db.update_task_state(
                                tid, "done", finished_at=int(time.time()),
                                error="源文件已被同批次处理（已回收），跳过")
                        except Exception:
                            pass
                        self._emit_tasks_changed()
                    return
                # 跨名分卷链配对（与监听路径同一套）：验证通过即把改名兄弟卷改成首卷系列名，
                # 让 7-Zip 能正确重拼；失败/无链则原样继续。
                if smart_extract.is_volume_name(path.name):
                    try:
                        from ..monitors import FolderWatcher as _FolderWatcher
                        _FolderWatcher(self.state, self.hub, self.pauser).pair_split_for_drop(path)
                    except Exception:
                        pass
                try:
                    engine = smart_extract.create_engine("auto")
                except BaseException as e:
                    try:
                        engine = smart_extract.create_engine("zip")
                    except BaseException:
                        self.hub.log(f"拖放: {path.name} 无法初始化解压引擎: {e}")
                        self.hub.notify("智能解压失败", f"{path.name}\n7-Zip 不可用")
                        if tid:
                            try:
                                db.update_task_state(
                                    tid, "failed", error="7-Zip 不可用",
                                    finished_at=int(time.time()))
                            except Exception:
                                pass
                            self._emit_tasks_changed()
                        return
                passwords = self.state.all_passwords()
                options = {
                    # 防 zip bomb 阈值统一由配置抽取（含 max_size_ratio），不再硬编码；
                    # 设置页的 6 项防 zip bomb 设置据此真实作用于拖放解压链路。
                    **bomb_options_from_cfg(self.state.snapshot()),
                    # 「拖拽行为」：智能穿透关 = 只解第一层（最深 1 层）
                    "enable_nested": bool(drop_nested),
                    "max_depth": (10 if drop_nested else 1),
                    "use_dict": False,
                    "default_password": None,
                    "mode": "direct",
                }
                args = types.SimpleNamespace(
                    move_to=None,
                    # 删除源文件由「拖拽行为」决定（默认关：拖放不删除源文件）
                    delete_source=bool(drop_delete_source),
                    run_script=None, script_args=[],
                    promote_to=None,
                    # 拖放不把不同名顶层文件夹抬到源文件旁；只让后处理在
                    # output_dir 内消除「包内顶层与输出目录完全同名」的多余嵌套
                    # （X.zip 里是 X\... → X\... 而非 X\X\...）。
                    promote_to_output_dir=True,
                    promote_merge=bool(self.state.snapshot().get("promote_merge", True)),
                )
                self.hub.q.put({"type": "progress_start"})
                if tid:
                    try:
                        db.update_task_state(tid, "extracting",
                                             started_at=int(time.time()))
                    except Exception:
                        pass
                    self._emit_tasks_changed()
                try:
                    result = None
                    _try = 0
                    while True:
                        if not path.exists():
                            # 排队期间源文件被同批次任务回收：按已了结处理，
                            # 不再尝试解压（否则 extract_one 只会返回 None）。
                            self.hub.log(
                                f"拖放: 排队期间源文件已被同批次处理并回收，"
                                f"跳过: {path.name}")
                            break
                        _lock = getattr(self, "_drop_extract_lock", None)
                        if _lock is not None:
                            if _lock.locked():
                                self.hub.log(
                                    f"拖放: 另一个拖放任务正在解压，排队等待: {path.name}")
                            with _lock:
                                result = smart_extract.extract_one(
                                    engine, str(path), None, passwords, options,
                                    args, progress_cb=self._progress_cb,
                                    pauser=self.pauser, task_id=tid)
                        else:
                            result = smart_extract.extract_one(
                                engine, str(path), None, passwords, options,
                                args, progress_cb=self._progress_cb,
                                pauser=self.pauser, task_id=tid)
                        if result and result.get("success"):
                            break
                        # 分卷未到齐（缺兄弟卷）→ 松开门闸后等一下再整包重试：
                        # 同批拖入的其它文件可能正在产出所缺的卷（见 _drop_extract_lock
                        # 注释）。只对「缺卷类」错误重试，密码错误/格式不对不重试。
                        _err = str((result or {}).get("error") or "")
                        if _try >= 2 or not _is_split_gap_text(_err):
                            break
                        _try += 1
                        _wait = 6 * _try
                        self.hub.log(
                            f"拖放: {path.name} 分卷未到齐（{_err[:60]}），"
                            f"{_wait}s 后自动重试（第 {_try}/2 次）")
                        time.sleep(_wait)
                finally:
                    self.hub.q.put({"type": "progress_done"})
                # C2：后处理（删除源/提升/移动/脚本）的日志与失败对用户可见。
                # 失败只补记一行日志，绝不改变「解压成功」的既有判定与状态流转。
                if result:
                    for _post_line in (result.get("post_logs") or []):
                        self.hub.log(str(_post_line))
                    if result.get("post_error"):
                        self.hub.log(f"[后处理] 失败: {result['post_error']}")
                if result and result["success"]:
                    msg = (f"拖放解压完成: {path.name} 穿透 "
                           f"{result['depth_reached']} 层，共 "
                           f"{len(result['extracted_files'])} 个文件")
                    self.hub.log(msg)
                    self.hub.notify("智能解压完成", msg)
                    if tid:
                        try:
                            db.update_task_state(
                                tid, "done", finished_at=int(time.time()),
                                output_dir=(result.get("promoted_dir") or None),
                                layer=result.get("depth_reached"))
                        except Exception:
                            pass
                        self._emit_tasks_changed()
                else:
                    err = (result or {}).get("error") or "未知错误"
                    # 源文件已经不在：最常见的原因是**同批次另一条拖入任务**（同一套
                    # 分卷的另一个卷）刚刚成功解压、把整套源卷一起回收了
                    # （真机 2026-11-22 20:50：先拖入的 Sayumi7.zip 成功并回收了
                    # z01/z02/zip；队列里排着的 Sayumi7.z01 随后启动，源文件已没了
                    # → extract_one 返回 None → 旧文案报「未知错误」并弹失败通知）。
                    # 这属于「已了结」，不是失败：静默记一行 + 任务记完成，绝不回档。
                    if not path.exists():
                        msg = (f"拖放: 源文件已不存在（同批次的分卷可能已被成功解压并"
                               f"回收），跳过: {path.name}")
                        self.hub.log(msg)
                        if tid:
                            try:
                                db.update_task_state(
                                    tid, "done", finished_at=int(time.time()),
                                    error="源文件已被同批次处理（已回收），跳过")
                            except Exception:
                                pass
                            self._emit_tasks_changed()
                    else:
                        self.hub.log(f"拖放解压失败: {path.name} ({err})")
                        self.hub.notify("智能解压失败", f"{path.name}\n{err}")
                        if tid:
                            try:
                                db.update_task_state(
                                    tid, ("need_password" if "密码" in err else "failed"),
                                    error=err, finished_at=int(time.time()))
                            except Exception:
                                pass
                        self._emit_tasks_changed()
            except Exception as ex:
                self.hub.log(f"拖放处理出错: {path.name}: {ex}")
                self.hub.notify("智能解压出错", f"{path.name}\n{ex}")
                if tid:
                    try:
                        db.update_task_state(
                            tid, ("need_password" if "密码" in str(ex) else "failed"),
                            error=str(ex), finished_at=int(time.time()))
                    except Exception:
                        pass
                    self._emit_tasks_changed()
            finally:
                # 终态处理完毕才清上下文（成功/失败/差错/早退全覆盖），绝不让陈旧
                # 上下文污染本线程后续日志；在途键同理必须移除，异常路径也不漏。
                if callable(_clr_ctx):
                    try:
                        _clr_ctx()
                    except Exception:
                        pass
                try:
                    with self._drop_inflight_lock:
                        self._drop_inflight.pop(inflight_key, None)
                except Exception:
                    pass

        threading.Thread(target=_run, daemon=True).start()

    def _taskbar_window(self):
        """当前在任务栏上有按钮的顶层窗口：精简小窗优先，其次主窗；都藏着= None。"""
        try:
            cw = getattr(self, "_compact_window", None)
            if cw is not None and cw.isVisible():
                return cw
            if self.isVisible():
                return self
        except Exception:
            pass
        return None

    def _taskbar_progress_set(self, ratio):
        """任务栏按钮进度：ratio 0..1；None=不确定（忙碌）。绝不抛。"""
        tp = getattr(self, "_taskbar_progress", None)
        if tp is None:
            return
        try:
            tp.set(self._taskbar_window(), ratio)
        except Exception:
            pass

    def _taskbar_progress_clear(self):
        """清掉任务栏按钮进度，绝不抛。"""
        tp = getattr(self, "_taskbar_progress", None)
        if tp is None:
            return
        try:
            tp.clear()
        except Exception:
            pass

    def _taskbar_progress_reapply(self):
        """窗口刚显示：把上次的解压进度补到这个窗口的任务栏按钮上，绝不抛。"""
        tp = getattr(self, "_taskbar_progress", None)
        if tp is None:
            return
        try:
            tp.reapply(self._taskbar_window())
        except Exception:
            pass

    def _progress_cb(self, ratio, layer, name):
        """解压引擎进度回调 → GUI 队列（_drain 更新进度条）。ratio=None=忙碌。"""
        try:
            self.hub.q.put({"type": "progress", "ratio": ratio,
                            "layer": layer, "name": name})
        except Exception:
            pass

    def _setup_tray(self):
        self.tray = QSystemTrayIcon(make_tray_icon(), self)
        self.tray.setToolTip("AutoUnpacker")
        menu = QMenu()
        self.tray_menu = menu          # 存下来：_refresh_share_menu 要按模式改可见性
        show = menu.addAction("显示主界面")
        show.triggered.connect(self._show_window)
        hide = menu.addAction("隐藏到托盘")
        hide.triggered.connect(self._hide_window)
        # 精简模式专用：一键回到完整界面（仅精简模式下可见，见 _refresh_share_menu）
        self._return_full_action = menu.addAction("返回完整界面")
        self._return_full_action.triggered.connect(
            lambda *_: self._toggle_compact(False))
        # 完整界面专用：一键切到精简小窗（仅完整模式下可见，见 _refresh_share_menu；
        # 与顶部「⤡ 精简界面」按钮同一入口 _toggle_compact(True)）。
        self._to_compact_action = menu.addAction("使用精简界面")
        self._to_compact_action.triggered.connect(
            lambda *_: self._toggle_compact(True))
        # 2.F「用客户端下载最近分享」：整条链路属实验性功能，未开启时整项隐藏。
        self._open_share_action = menu.addAction("用客户端打开最近分享")
        self._open_share_action.triggered.connect(self._open_recent_share)
        # Alt+3：下载最近分享前先打开文件挑选窗（同为实验性，未开启时整项隐藏）。
        self._open_share_pick_action = menu.addAction("挑选文件下载最近分享")
        self._open_share_pick_action.triggered.connect(self._open_recent_share_with_code)
        # 菜单每次展开前刷新一次可见性（配置可能刚被改过，无需额外的变更通知）
        menu.aboutToShow.connect(self._refresh_share_menu)
        menu.addSeparator()
        quit_ = menu.addAction("退出")
        quit_.triggered.connect(self._quit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    def _on_tray_activated(self, reason):
        if reason == QSystemTrayIcon.DoubleClick:
            self._toggle_window()

    def _toggle_window(self):
        if self.isVisible():
            self._hide_window()
        else:
            self._show_window()

    def _show_window(self):
        if self.is_compact():
            # 精简模式（规格 §9）：热键/托盘要唤起的是**小窗**，不是主窗。
            # 主窗此刻是隐藏的，若照原样 showNormal() 就会出现「点托盘跳出大程序」
            # 这种与「同时只显示一个界面」相矛盾的行为。
            cw = self._ensure_compact_window()
            if cw is not None:
                try:
                    cw.show_home(raise_=True)
                    self._taskbar_progress_reapply()
                    return
                except Exception:
                    pass
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self._taskbar_progress_reapply()
        self._process_pending_trust()

    def _hide_window(self):
        """隐藏到托盘。**精简模式下要藏的是小窗**：主窗本来就是隐藏的，照原样
        `self.hide()` 会退化成空操作——这正是「小窗模式点托盘-隐藏到托盘没反应」的原因
        （`_show_window` 早已有 `is_compact()` 分支，这里是漏掉的另一半）。"""
        if self.is_compact():
            cw = getattr(self, "_compact_window", None)
            if cw is not None:
                try:
                    if cw.isVisible():
                        cw.hide()
                        return
                except Exception:
                    pass
        self.hide()

    def _quit(self):
        self.tray.hide()
        QApplication.instance().quit()

    def _check_show_request(self):
        if self.show_event is None:
            return
        try:
            import win32event
            if win32event.WaitForSingleObject(self.show_event, 0) == win32event.WAIT_OBJECT_0:
                win32event.ResetEvent(self.show_event)
                self._show_window()
                snap = self.state.snapshot()
                if (hasattr(self, "tray") and snap.get("notify_enabled", True)
                        and snap.get("notify_success", True)):
                    self.tray.showMessage(
                        "AutoUnpacker", "程序已在运行，已打开主界面。",
                        QSystemTrayIcon.Information, 2000)
        except Exception:
            pass

    def closeEvent(self, event):
        # 先落盘几何：无论关闭动作是 exit / tray / ask（含取消），最终几何都写
        # 一次；防抖计时器已停，之后不会再写第二次（拖拽可能还没到 500ms 到点）。
        self._flush_geometry_save()
        action = self.state.snapshot().get("close_action", "ask")
        if action == "tray":
            event.ignore()
            self._hide_window()
            self._notify_trayed()
            return
        if action == "exit":
            event.accept()
            self._quit()
            return
        # 每次询问：弹二选一（关闭程序 / 隐藏到托盘）+「不再提示」勾选
        action, remember = self._ask_close_action()
        if action is None:
            # 用户取消（按弹窗 X / Esc）：中止关闭，主界面保持原样
            event.ignore()
            return
        if remember:
            self.state.set("close_action", action)
        if action == "exit":
            event.accept()
            self._quit()
        else:
            event.ignore()
            self._hide_window()
            self._notify_trayed()

    def _ask_close_action(self):
        """关闭主界面时弹窗：二选一 +「不再提示」勾选（可取消）。

        返回 (action, remember)：
        - action: "exit" 关闭程序 / "tray" 隐藏到托盘（本次立即执行）；
                  None = 用户按标题栏 X / Esc 取消，调用方应中止关闭；
        - remember: 是否勾选「不再提示」（勾选则把 action 同步进设置，
          以后关闭默认照此执行；不勾选则本次执行后下次仍询问）。"""
        return CloseActionDialog.ask(self)

    def _notify_trayed(self):
        cfg = self.state.snapshot()
        if cfg.get("notify_enabled", True) and cfg.get("notify_success", True):
            self.tray.showMessage(
                "AutoUnpacker", "已最小化到托盘，右键托盘图标可退出。",
                QSystemTrayIcon.Information, 2500)

    # ---------- 控制 ----------
    def _on_settings_saved(self):
        """设置保存后的主窗同步：轮询间隔 / 底栏热键文案（旧弹窗与设置页共用）。"""
        # 设置里可能改了轮询间隔 / 快捷键：回到主界面立刻同步到底栏显示
        try:
            self.statusbar.set_poll_interval(
                self.state.snapshot().get("poll_interval", 2))
        except Exception:
            pass
        self._sync_hotkey_display()
        # 底栏滚动提示开关可能刚被切换：立即生效（ticker + 「使用提示」 + 图标）。
        # try 包裹与相邻 set_poll_interval/_refresh_share_menu 同口径（宿主替身可能
        # 未实现该方法；_apply_status_tips 自身已吞内部异常）。
        try:
            self._apply_status_tips()
        except Exception:
            pass
        # 实验性总开关可能刚被切换：分享菜单项可见性立即跟随
        try:
            self._refresh_share_menu()
        except Exception:
            pass

    def _add_path(self):
        """「添加目录」：新建空条目并直接打开目录设置弹窗；取消/关闭则回收空条目。"""
        cfg = self.state.snapshot()
        # 新目录默认 quarantine：与监听目录弹窗的推荐一致，避免无回收站卷上被永久删除
        entry = {"path": "", "enabled": True, "output_dir": "",
                 "delete_source": False, "delete_policy": "quarantine",
                 "mode": "surface"}
        cfg["watch_paths"].append(entry)
        self.state.set("watch_paths", cfg["watch_paths"])
        idx = len(cfg["watch_paths"]) - 1
        self.rebuild_cards()
        code = self._open_watchdir_dialog(idx)
        if code != QDialog.Accepted:
            # 取消/关闭：回收刚才的空条目（用户若在弹窗里已移除，条目已不存在）
            try:
                paths = self._watch_paths()
                if (0 <= idx < len(paths)
                        and not str(paths[idx].get("path") or "").strip()):
                    self._remove_path(idx)
            except Exception:
                pass

    def _remove_path(self, idx):
        cfg = self.state.snapshot()
        if 0 <= idx < len(cfg["watch_paths"]):
            cfg["watch_paths"].pop(idx)
        self.state.set("watch_paths", cfg["watch_paths"])
        self.rebuild_cards()

    # ---------- 目录胶囊条 / 任务页 / 日志页（M3 工作台） ----------
    def _watch_paths(self):
        """当前监听路径条目（永远返回 list[dict]，异常退化为空表）。"""
        try:
            paths = self.state.snapshot().get("watch_paths") or []
        except Exception:
            paths = []
        return [p for p in paths if isinstance(p, dict)]

    def _dir_entries(self):
        """监听路径 + 缓存的目录状态 -> DirChipStrip / 筛选 chip 用的 entries。"""
        entries = []
        for e in self._watch_paths():
            ent = dict(e)
            key = _norm_path_for_cfg(str(e.get("path") or ""))
            cached = self._dir_states.get(key)
            if not e.get("enabled", True):
                # 关闭监听的目录一律显示「已暂停」：运行时缓存（可能仍是旧的
                # listening/extracting）不得覆盖 enabled=False 的配置事实。
                ent["state"] = "paused"
            elif not str(e.get("path") or "").strip():
                # 刚「添加目录」的空条目还在弹窗里配置：绝不能冒充「监听中」。
                # 弹窗保存把 path 写回后本分支自然失效，状态转为 listening/paused。
                ent["state"] = "configuring"
            elif cached is not None:
                ent["state"] = cached[0]
                if cached[1] is not None:
                    ent["progress"] = cached[1]
                if cached[2]:
                    ent["name"] = cached[2]
            else:
                ent["state"] = "listening"
            entries.append(ent)
        return entries

    def _update_rainbow(self):
        """引导态：没有任何监听路径条目时驱动「添加目录」按钮彩虹（§9 允许保留）。

        M3-QA 修复：胶囊条的添加按钮改为 RainbowLayoutButton（保留虚线 add 样式），
        这里继续走同一开关；有路径时 set_rainbow(False) 即停表，平时零后台开销。"""
        try:
            entries = [w for w in self.state.snapshot().get("watch_paths", [])
                       if isinstance(w, dict)]
            fn = getattr(self.add_btn, "set_rainbow", None)
            if callable(fn):
                fn(not entries)
        except Exception:
            pass

    def rebuild_cards(self):
        """兼容旧入口（_add_path/_remove_path/主题切换都会调）：

        M3 起不再创建 WatchCard 卡列表，改为刷新目录胶囊条与日志页筛选 chips；
        只有路径集合变化时才重建 chips（主题切换等场景不丢用户的选择）。"""
        entries = self._dir_entries()
        sig = tuple(str(e.get("path") or "") for e in entries)
        try:
            self.chip_strip.set_dirs(entries)
        except Exception:
            pass
        try:
            self.chip_strip.set_drag_state(
                self.state.snapshot().get("drop_enabled", True))
        except Exception:
            pass
        if sig != self._strip_sig:
            self._strip_sig = sig
            try:
                self.log_page.set_paths(entries)
            except Exception:
                pass
            self._reload_log_page(force=True)   # 路径集合变了：强制重查一次
        else:
            for e in entries:
                raw = str(e.get("path") or "")
                if raw:
                    try:
                        self.log_page.update_dir_state(raw, e.get("state"))
                    except Exception:
                        pass
        self._update_rainbow()

    # ---------- 工作台刷新 / 联动 ----------
    def _ui_load_enter(self):
        self._ui_load_depth = int(getattr(self, "_ui_load_depth", 0) or 0) + 1

    def _ui_load_exit(self):
        self._ui_load_depth = max(0, int(getattr(self, "_ui_load_depth", 0) or 0) - 1)

    def _task_limit(self):
        """任务查询上限：config.task_history_limit（缺省 500，钳到 1..5000）。"""
        try:
            n = int(self.state.snapshot().get("task_history_limit", 500) or 500)
        except Exception:
            n = 500
        return max(1, min(5000, n))

    def _log_limit(self):
        """日志视图查询上限：与 QPlainTextEdit 的 3000 行上限一致。"""
        return 3000

    def _refresh_all(self):
        """一次性刷新：任务表 + 统计/需要处理/徽标 + 日志页 + 该任务日志。

        显式刷新一律绕过缓存重查（force=True）。"""
        self._refresh_tasks()
        self._refresh_meta(force=True)
        self._reload_log_page(force=True)
        self._refill_task_log()

    def _refresh_tasks(self, preserve_view=False):
        """按「范围 + 失败过滤（唯一状态）」装载任务表，并同步底栏失败块。

        preserve_view=True：生命周期刷新（事件驱动）专用——保留用户选中与滚动位置；
        默认 False 保持既有「显式刷新 / 换范围后回到顶部」的行为。

        装载慢（超过转圈遮罩的延迟）时载入期间遮罩覆盖旧行并转圈，不再定格旧表。
        """
        tp = getattr(self, "task_page", None)
        overlay = getattr(tp, "table_loading", None) if tp is not None else None
        self._ui_load_enter()
        try:
            if overlay is not None:
                try:
                    overlay.begin_loading()
                except Exception:
                    overlay = None
            try:
                counts = db.count_tasks() or {}
            except Exception:
                counts = {}
            try:
                rows = db.list_tasks(
                    scope=self.task_page.scope(),
                    result_filter=("failed" if self._failed_filter else None),
                    limit=self._task_limit()) or []
            except Exception:
                rows = []
            if overlay is not None:
                try:
                    overlay.pump()
                except Exception:
                    pass
            try:
                self.task_page.set_tasks(rows, counts, preserve_view=preserve_view)
            except Exception:
                pass
            self._tasks_dirty = False      # 本次装载即为最新：清脏（切页不再重复重建）
            try:
                self.statusbar.set_failed_count(int(counts.get("failed", 0) or 0))
            except Exception:
                pass
        finally:
            if overlay is not None:
                try:
                    overlay.end_loading()
                except Exception:
                    pass
            self._ui_load_exit()

    def _on_tasks_refresh_timer(self):
        """防抖定时器到点：执行一次保留视图的任务表刷新（并清脏）。

        加载转圈期间（泵事件）不重入任务表刷新：稍后重新计时，装载结束下一拍再刷。
        """
        if getattr(self, "_ui_load_depth", 0) > 0:
            try:
                self._tasks_refresh_timer.start()
            except Exception:
                pass
            return
        try:
            self._refresh_tasks(preserve_view=True)
        except Exception:
            pass

    def _schedule_tasks_refresh(self):
        """请求一次任务表刷新（合并突发事件）。

        若定时器已在计时则不重启——保证连续事件流下刷新率有上界（约每 250ms 一次），
        且首个事件后 250ms 必刷一次（不会因事件连绵而饿死）。
        置脏：定时器到点前若用户切回任务页，也必须看到最新行（见 _on_nav_changed）。
        """
        self._tasks_dirty = True
        t = getattr(self, "_tasks_refresh_timer", None)
        if t is None:
            return
        try:
            if not t.isActive():
                t.start()
        except Exception:
            pass

    def _emit_tasks_changed(self):
        """上报任务生命周期事件（尽力而为）：Hub 实现 tasks_changed 才投递。

        供主窗口自身的任务写路径（拖放解压 / 忽略任务）复用；测试桩 Hub 未实现时静默跳过。
        无论 Hub 是否实现，任务数据已变 -> 置脏（切回任务页必重建）。"""
        self._tasks_dirty = True
        try:
            cb = getattr(self.hub, "tasks_changed", None)
            if cb is not None:
                cb()
        except Exception:
            pass

    def _refresh_meta(self, force=False):
        """刷新右栏「今日统计」+「需要处理」+ NavTabs 徽标（全部取真实数据）。

        M3-QA：结果带缓存——没有新日志（_append_log 置脏）时重复切页不再重查
        这三块 DB/文件数据；force=True 供 _refresh_all 等显式刷新使用。"""
        if not force and not getattr(self, "_meta_cache_dirty", True):
            return
        self._meta_cache_dirty = False
        try:
            self.log_page.set_stats(ui_pages.today_stats())
        except Exception:
            pass
        try:
            self.log_page.set_needs(self._need_items())
        except Exception:
            pass
        self._refresh_badges()

    def _need_items(self):
        """failed + need_password 两类任务 -> NeedsAttentionCard 行（各取最近若干条）。"""
        items = []
        try:
            failed = db.list_tasks(scope="history", result_filter="failed",
                                   limit=20) or []
        except Exception:
            failed = []
        for t in failed:
            items.append(ui_pages.needs_item(t))
        try:
            queue = db.list_tasks(scope="queue", limit=100) or []
        except Exception:
            queue = []
        n_pw = 0
        for t in queue:
            if str(t.get("state")) == "need_password" and n_pw < 20:
                items.append(ui_pages.needs_item(t))
                n_pw += 1
        return items

    def _refresh_badges(self):
        """标签徽标：运行日志（今日日志数）/ 密码本（长期密码数）/ 删除回溯（记录数）。"""
        try:
            self.nav_tabs.set_badge("log", ui_pages.count_today_logs())
        except Exception:
            pass
        try:
            self.nav_tabs.set_badge("password", len(self.state.passwords() or []))
        except Exception:
            pass
        try:
            self.nav_tabs.set_badge("trail", len(deletion_trail.load_records() or []))
        except Exception:
            pass

    def _reload_log_page(self, force=False):
        """按日志页当前三滤镜重查 db 并整页重载（全局行永不被路径挡住由 db/页面保证）。

        缓存分两级（视图与计数各一份脏标记）：
        - 滤镜签名未变且无整页脏（_log_cache_dirty=False）时，重复切回日志页绝不重画：
          视图已由 _append_log 的实时追加保持最新（append_line 与重载走同一分支规则），
          新日志只把 _log_counts_dirty 置真——此时只重查基础集算级别分段计数
          （recount_levels），不 clear / 不 re-feed；计数也干净则直接返回。
        - 整页重建只在 _log_cache_dirty 为真（滤镜变化 / 清空 / _mark_log_dirty）或
          force=True（_refresh_all / 路径集合变化）时发生。绝不丢数据、绝不换显示口径。
        """
        lp = getattr(self, "log_page", None)
        if lp is None:
            return
        if getattr(self, "_log_reload_busy", False):
            # 装载期间（泵事件）又来一次重载请求：合并成 pending，当前这次结束补跑
            self._log_reload_pending = True
            if force:
                self._log_reload_pending_force = True
            return
        try:
            sig = (lp.levels(), frozenset(lp.sources() or ()), lp.keyword(),
                   self._log_limit())
        except Exception:
            sig = None
        if (not force and sig is not None
                and not getattr(self, "_log_cache_dirty", True)
                and sig == getattr(self, "_log_cache_sig", None)):
            if not getattr(self, "_log_counts_dirty", False):
                return
            # 视图无需重画：只重算级别分段计数（基础集口径与 reload 完全一致）。
            try:
                rows = db.query_logs(levels=None, sources=(lp.sources() or None),
                                     keyword=(lp.keyword() or None),
                                     limit=self._log_limit()) or []
            except Exception:
                rows = []
            try:
                lp.recount_levels(rows)
            except Exception:
                pass
            self._log_counts_dirty = False
            return
        # ---- 整页重建（装载慢时转圈遮罩盖住旧内容，分块泵事件让动画跑起来）----
        self._log_reload_busy = True
        self._log_reload_pending = False
        self._log_reload_pending_force = False
        self._ui_load_enter()
        overlay = getattr(lp, "loading_overlay", None)
        try:
            if overlay is not None:
                try:
                    overlay.begin_loading()
                except Exception:
                    overlay = None
            try:
                rows = db.query_logs(levels=None, sources=(lp.sources() or None),
                                     keyword=(lp.keyword() or None),
                                     limit=self._log_limit()) or []
            except Exception:
                rows = []
            if overlay is not None:
                try:
                    overlay.pump()          # 查询慢已超延迟：立刻盖住旧内容开转
                except Exception:
                    pass
            try:
                lp.reload(rows)
            except Exception:
                pass
            # 记下本次整页快照已画的 log_index 行 id：_drain 把启动期积压的同类
            # 队列项交回来追加时据此跳过（否则同一行上屏两遍）。
            try:
                self._log_rendered_ids = {int(r.get("id") or 0) for r in rows
                                          if isinstance(r, dict)}
            except Exception:
                self._log_rendered_ids = set()
            self._log_cache_sig = sig
            self._log_cache_dirty = False
            self._log_counts_dirty = False
        finally:
            if overlay is not None:
                try:
                    overlay.end_loading()
                except Exception:
                    pass
            self._ui_load_exit()
            self._log_reload_busy = False
            if getattr(self, "_log_reload_pending", False):
                pf = bool(getattr(self, "_log_reload_pending_force", False))
                self._log_reload_pending = False
                self._log_reload_pending_force = False
                QTimer.singleShot(0, lambda _pf=pf: self._reload_log_page(force=_pf))

    def _mark_log_dirty(self):
        """置脏：下一次切回日志页时重查一次（清空按钮等显式动作调用）。"""
        self._log_cache_dirty = True
        self._log_counts_dirty = True

    def _refill_task_log(self):
        """重装「该任务日志」视图：当前任务 -> db.task_logs；全部 -> 全局日志流。

        装载慢时转圈遮罩盖住旧日志 + 分块泵事件让动画跑；装载期间暂停 drain，
        避免新日志行插进「清空重建」中途被覆盖。
        """
        tp = getattr(self, "task_page", None)
        box = getattr(self, "log_box", None)
        if tp is None or box is None:
            return
        if getattr(self, "_refill_busy", False):
            self._refill_pending = True
            return
        self._refill_busy = True
        self._refill_pending = False
        self._ui_load_enter()
        overlay = getattr(tp, "log_loading", None)
        try:
            if overlay is not None:
                try:
                    overlay.begin_loading()
                except Exception:
                    overlay = None
            rows = []
            try:
                if tp.log_scope() == "all":
                    rows = list(reversed(db.query_logs(limit=self._log_limit()) or []))
                else:
                    tid = tp.current_task_id()
                    if tid is not None:
                        rows = db.task_logs(tid, limit=2000) or []
            except Exception:
                rows = []
            if overlay is not None:
                try:
                    overlay.pump()
                except Exception:
                    pass
            try:
                self.log_box_folds.reset()      # 重装视图 = 新的一份快照：折叠重新计算
            except Exception:
                pass
            try:
                box.clear()
            except Exception:
                pass
            chunking = bool(overlay is not None and overlay.chunking_active())
            for idx, r in enumerate(rows):
                try:
                    self.log_box_folds.feed(ui_pages.task_log_line(r))
                except Exception:
                    pass
                if chunking and (idx + 1) % 50 == 0:
                    try:
                        overlay.pump()
                    except Exception:
                        pass
            # 有限快照收尾：未收尾的块立即按原始行吐出（尾巴绝不藏着等 10 秒超时）。
            try:
                self.log_box_folds.finish()
            except Exception:
                pass
            # 记下本次任务视图快照已画的行 id（与日志页同一理由：drain 的积压项
            # 不许把快照里已有的行再追加一遍）。
            try:
                self._task_rendered_ids = {int(r.get("id") or 0) for r in rows
                                           if isinstance(r, dict)}
            except Exception:
                self._task_rendered_ids = set()
            try:
                tp.set_log_empty(not rows, tp.log_empty_copy())
            except Exception:
                pass
        finally:
            if overlay is not None:
                try:
                    overlay.end_loading()
                except Exception:
                    pass
            self._ui_load_exit()
            self._refill_busy = False
            if getattr(self, "_refill_pending", False):
                self._refill_pending = False
                QTimer.singleShot(0, self._refill_task_log)

    def _on_clear_logs_requested(self):
        """两个「清除日志」按钮的唯一宿主入口：先自绘确认，确认后才真正清空。

        确认框只在这一层；`clear_logs()` 自身不弹窗（可被脚本/托盘路径直接调用）。"""
        if getattr(self, "_logs_clearing", False):
            return
        if _ClearLogsConfirmBox.ask(self):
            self.clear_logs()

    def clear_logs(self):
        """真正清空日志（不经确认框，可独立调用）：两处视图 + 折叠态 + 库 + 落盘文件。

        清空范围（只动日志，其他一律不碰）：
        - 运行日志页：复用 `LogPage._on_clear()`（视图 + 折叠 + `_records` + 空态），
          并把级别分段计数立即归零；
        - 「该任务日志」：`log_box_folds.reset()` + `log_box.clear()` + 空态文案
          （按当前范围取 `log_empty_copy()`，与 `_refill_task_log` 同口径）；
        - 数据库：`db.clear_logs()`（仅 log_index；tasks / passwords 一律不动）；
        - 文件：`Hub.clear_log_files()`（仅 logs/*.log；目录、crash.log 等不动）；
        - 缓存：`_log_cache_dirty` / `_log_counts_dirty` 清为 False 并把签名对齐当前
          滤镜——下一次切回日志页不会用旧行重画；`_meta_cache_dirty` 置脏后立即重算，
          统计 / 「需要处理」/ 徽标按清空后的库刷新；
        - 回执：`hub.log("日志已清除")` 恰好一行（两处视图都经既有管线看到）。
        """
        if getattr(self, "_logs_clearing", False):   # 防重入（确认框回调/连点）
            return
        self._logs_clearing = True
        try:
            lp = getattr(self, "log_page", None)
            # 1) 运行日志页：复用本页唯一清空路径，绝不复制其逻辑
            if lp is not None:
                try:
                    lp._on_clear()
                except Exception:
                    pass
                try:
                    lp.set_level_counts([])          # 级别分段计数立即归零
                except Exception:
                    pass
            # 2) 「该任务日志」：折叠先复位（event filter 已装在 viewport 上，不可重建）
            try:
                self.log_box_folds.reset()
            except Exception:
                pass
            try:
                self.log_box.clear()
            except Exception:
                pass
            try:
                self.task_page.set_log_empty(True, self.task_page.log_empty_copy())
            except Exception:
                pass
            # 3) 数据库：仅删 log_index 全表
            try:
                db.clear_logs()
            except Exception:
                pass
            # 4) 落盘日志文件：仅删 logs/*.log（在 hub 写锁内，幂等）
            try:
                clearer = getattr(self.hub, "clear_log_files", None)
                if callable(clearer):
                    clearer()
            except Exception:
                pass
            # 5) 缓存标记收尾：视图 == 清空后的库快照；下次访问按真实数据重算
            try:
                self._log_cache_dirty = False
                self._log_counts_dirty = False
                self._meta_cache_dirty = True
                if lp is not None:
                    self._log_cache_sig = (lp.levels(), frozenset(lp.sources() or ()),
                                           lp.keyword(), self._log_limit())
            except Exception:
                pass
            # 6) 恰好一行用户可见回执（走 Hub 正常管线：落盘 + 入队 + 写 log_index）
            try:
                log = getattr(self.hub, "log", None)
                if callable(log):
                    log("日志已清除")
            except Exception:
                pass
            # 7) 立即重算统计 / 「需要处理」/ 徽标（今日日志数已随清空归零）
            try:
                self._refresh_meta(force=True)
            except Exception:
                pass
        finally:
            self._logs_clearing = False

    def _select_task(self, task_id, name=None):
        """选中任务（None = 清空）：更新徽标 + 重装该任务日志。"""
        if task_id is None:
            try:
                self.task_page.set_current_task(None)
            except Exception:
                pass
            self._refill_task_log()
            return
        if name is None:
            try:
                task = db.get_task(task_id) or {}
            except Exception:
                task = {}
            name = task.get("file_name")
        try:
            self.task_page.set_current_task(
                {"id": int(task_id), "file_name": name}, name)
        except Exception:
            pass
        self._refill_task_log()

    def _on_task_activated(self, task_id):
        self._select_task(task_id)

    def _on_task_double_clicked(self, task_id):
        """双击队列行：打开任务详情弹窗（与行内「详细信息」按钮同一入口）。"""
        self._open_task_details(task_id)

    def _on_task_action(self, task_id, kind):
        kind = str(kind)
        if kind == "details":
            self._open_task_details(task_id)
        elif kind in ("retry", "open_dir", "input_password", "ignore"):
            self._on_needs_action(task_id, kind)
        elif kind == "delete":
            self._delete_task(task_id)
        elif kind == "mark_done":
            self._mark_task_done(task_id)

    def _on_need_task_activated(self, task_id):
        """「需要处理」整行点击：跳到任务页并选中该任务（只看它自己的日志）。"""
        self._goto_page("tasks")
        try:
            if self.task_page.table.select_task(task_id):
                return
        except Exception:
            pass
        self._select_task(task_id)

    def _on_needs_action(self, task_id, kind):
        kind = str(kind)
        if kind == "retry":
            self._retry_task(task_id)
        elif kind == "open_dir":
            self._open_task_dir(task_id)
        elif kind == "input_password":
            self._input_password_for_task(task_id)
        elif kind == "ignore":
            self._ignore_task(task_id)
        elif kind == "mark_done":
            # 「需要处理」侧栏与任务详情弹窗共用同一套动作（用户 2026-09-29 统一）：
            # mark_done =「忽略」= 手动转为完成，必须能从这里直达。
            self._mark_task_done(task_id)

    def _open_task_details(self, task_id):
        """打开任务详情弹窗：遮罩（Scrim）当模态窗口、弹窗当它的子窗。"""
        scrim = None
        try:
            scrim = Scrim(self)
            dlg = TaskDetailsDialog(task_id, scrim)
        except Exception as e:
            if scrim is not None:      # 弹窗构造失败时绝不留下一个吃满模态的遮罩
                try:
                    scrim.hide()
                    scrim.deleteLater()
                except Exception:
                    pass
            self._append_log(f"[任务] 打开详情失败: {e}")
            return
        scrim.set_dismiss(dlg.reject)
        # 只有真的动过手（点了动作）或留下过提示，关闭后才需要整页刷新；单纯
        # 「双击打开看一眼再关掉」不做任何落库改动，却会触发一次全量刷新
        # （任务表 + 日志页 + 该任务日志，各自最多 3000 行的着色重渲染）——这正是
        # 「打开/关闭详情就卡、多点几次点不动」的代价。用一个共享标记跳过白刷新。
        changed = {"v": False}

        def _route(tid, kind):
            changed["v"] = True
            self._on_task_action(tid, kind)

        def _note(msg):
            changed["v"] = True
            self._append_log(msg)

        dlg.actionRequested.connect(_route)
        dlg.notice.connect(_note)
        self._task_details_dlg = dlg          # 防被 GC；关闭时清

        def _done(*_a):
            self._task_details_dlg = None
            dlg.hide()
            scrim.hide()          # 顶层窗口，隐藏是 OS 级、不等父窗重绘
            dlg.deleteLater()
            scrim.deleteLater()
            try:
                self.activateWindow()
            except Exception:
                pass
            if changed["v"]:
                QTimer.singleShot(0, self._refresh_all)   # 重活延后到暴露重绘之后

        dlg.finished.connect(_done)
        scrim.show()
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _retry_task(self, task_id):
        """重试 failed / need_password / canceled 任务。

        监听线程对「文件身份未变」的文件有去重表（FolderWatcher.traced），主界面
        无法安全地把它重新排队；这里复用**现有拖放入口** `_handle_drop_file` 做真
        重试：源文件仍在监听目录 -> 立即后台重新解压（会用上新加入密码本的密码）；
        源文件已不在 -> 记一行明确提示。绝不新造 worker、绝不假报「已排队」。"""
        try:
            task = db.get_task(task_id) or {}
        except Exception:
            task = {}
        state = str(task.get("state") or "")
        name = str(task.get("file_name") or "该任务")
        if state not in ("failed", "need_password", "canceled"):
            self._append_log(f"[任务] {name} 当前不需要重试（状态：{state or '未知'}）")
            return
        # 定位源文件：直系 + **一级子目录**（百度清单模式把包下到子目录里，
        # 历史任务行的 source_dir 却是监听根 → 之前在这里误判"已不在监听目录"）。
        try:
            from .task_actions import resolve_source_path
            path = resolve_source_path(task)
        except Exception:
            path = None
        if path is None:
            # 文件确实没了：若同名文件已被另一条任务处理完成（典型：此前重试走
            # 拖放入口另建了一行并成功），把线索说出来，别让用户以为是坏账。
            hint = ""
            try:
                for row in (db.list_tasks(scope="history", limit=200) or []):
                    # 只认**真正 done 的其它行**：list_tasks 的 scope 语义会混进
                    # 其它状态，自己再筛一遍，且不能把自己算成「同名已完成」。
                    if str(row.get("state") or "") != "done":
                        continue
                    if int(row.get("id") or 0) == int(task_id or 0):
                        continue
                    if str(row.get("file_name") or "") != name:
                        continue
                    hint = (f"；同名文件已由任务 #{row.get('id')} 处理完成"
                            f"（输出：{row.get('output_dir') or '—'}），"
                            f"可以把本行「忽略」")
                    break
            except Exception:
                hint = ""
            self._append_log(
                f"[任务] 重试失败：源文件已不在该目录（{name}）；"
                f"请重新下载或把文件拖进窗口{hint}")
            return
        self._append_log(f"[任务] 重试：已把 {name} 重新交给解压引擎（拖放入口）")
        # 重试是用户显式动作：不受「拖拽行为」总开关约束（用一次性标记跳过该
        # 判定，其余行为设置仍照常生效）；异常路径也必定清标记，绝不残留。
        self._drop_from_retry = True
        try:
            # 传 task_id：让这次解压直接驱动**用户点的那一行**（不再另建一行，
            # 避免原行永远停在 need_password、再点一次就报「源文件已不在」）。
            self._handle_drop_file(path, task_id=task_id)
        except Exception as e:
            self._append_log(f"[任务] 重试出错: {e}")
        finally:
            self._drop_from_retry = False

    def _open_task_dir(self, task_id):
        """打开该任务的输出目录；不可用时退化到源目录，再退化为一行日志提示。"""
        try:
            task = db.get_task(task_id) or {}
        except Exception:
            task = {}
        import os
        for key, label in (("output_dir", "输出目录"), ("source_dir", "源目录")):
            path = str(task.get(key) or "").strip()
            if not path:
                continue
            try:
                if os.path.isdir(path):
                    os.startfile(path)          # 仅 Windows；本程序只支持 Windows
                    return
            except Exception as e:
                self._append_log(f"[任务] 打开{label}失败: {e}")
                return
        self._append_log("[任务] 该任务还没有可打开的目录（输出目录未生成）")

    def _copy_task_log(self):
        """复制该任务日志到剪贴板；日志为空时退化为复制文件名。

        折叠块按原始行完整展开后再复制（与日志页导出同一口径）：复制出去的内容
        绝不因为视图里折起来了就少行。"""
        try:
            ctl = getattr(self, "log_box_folds", None)
            if ctl is not None:
                text = ctl.export_text()
            else:
                text = self.log_box.toPlainText() if self.log_box is not None else ""
        except Exception:
            try:
                text = self.log_box.toPlainText()
            except Exception:
                text = ""
        if not text.strip():
            cur = self.task_page.current_task() or {}
            text = str(cur.get("file_name") or "")
        if not text.strip():
            self._append_log("[任务] 没有可复制的内容")
            return
        try:
            QApplication.clipboard().setText(text)
            self._append_log("[任务] 已复制该任务日志到剪贴板")
        except Exception as e:
            self._append_log(f"[任务] 复制失败: {e}")

    def _input_password_for_task(self, task_id):
        """待密码任务的「输入密码」：跳到「密码本」页补码（不再弹旧密码本弹窗）。"""
        self._append_log(
            "缺少解压密码：已在所有来源（固定密码本 · 临时密码 · 分享提取码）中查找，"
            "均无匹配密码；请到「密码本」页补充后点「重试」。")
        self._goto_page("password")

    def _cancel_task_row(self, task_id):
        """软取消单个任务（不刷新、不记日志）：置 canceled 终态；解压中先请求中止。

        返回 (是否命中记录, 显示名)。`_ignore_task`（单行）与 `_ignore_tasks`
        （批量）共用这一份语义，绝不复制两套。abort_task 是可选能力，测试桩
        pauser 未实现时静默跳过，绝不因此崩溃。"""
        try:
            task = db.get_task(task_id) or {}
        except Exception:
            task = {}
        if not task:
            return False, str(task_id)
        # 手动「从队列移除」= 用户要人工干预：**无条件**请求中止该任务的解压子进程。
        # 不再依赖「数据库状态恰好是 extracting」——状态与子进程可能不同步，漏杀的
        # 7z/WinRAR 会继续咬住文件句柄，让用户删不掉目录（abort_task 幂等，安全）。
        abort = getattr(self.pauser, "abort_task", None)
        if callable(abort):
            try:
                abort(task_id)
            except Exception:
                pass
        try:
            db.update_task_state(int(task_id), "canceled",
                                 finished_at=int(time.time()))
        except Exception:
            pass
        return True, str(task.get("file_name") or task_id)

    def _ignore_task(self, task_id):
        """「从队列移除」（软取消）：标记为已取消（终态），任何状态都可执行。

        待密码/失败之外的状态（queued/extracting/done/canceled）同样可被用户主动
        清出队列——卡在 need_password 且源文件已删除的任务因此不会永远留在队列里。
        批量入口见 `_ignore_tasks`（共用同一份 `_cancel_task_row` 语义）。"""
        ok, name = self._cancel_task_row(task_id)
        if not ok:
            self._append_log(f"[任务] 忽略失败：记录已不存在（{task_id}）")
            return
        self._emit_tasks_changed()
        self._append_log(f"[任务] 已忽略: {name}")
        # 只刷任务表 + 统计/徽标，**绝不 _refresh_all()**：软取消保留记录与日志，
        # 日志内容没变，新那一行也已由上面的 _append_log 实时追加；而 _refresh_all
        # 会 force 整页重载两个日志视图（各最多 3000 行富文本），实测 ~550ms（真机
        # 757 任务 / 10901 日志行），低配设备更久——正是「点从队列移除卡一下」的成因。
        self._refresh_tasks()
        self._refresh_meta(force=True)

    def _ignore_tasks(self, task_ids):
        """批量「从队列移除」：逐个软取消，但**收尾只刷新一次**。

        若照单行入口逐条调用，N 行会触发 N 次任务表 + 统计重载（每次数十 ms），
        选中较多时叠加成明显卡顿（与刚修掉的「点一下卡 0.5s」同类）。这里把 N 次
        状态写入合并，收尾只 _refresh_tasks + _refresh_meta 各一次；日志仍只记
        一条汇总，绝不整页重载日志视图。"""
        ids = []
        for tid in (task_ids or []):
            try:
                ids.append(int(tid))
            except Exception:
                pass
        if not ids:
            return
        done = 0
        for tid in ids:
            ok, _name = self._cancel_task_row(tid)
            if ok:
                done += 1
        self._emit_tasks_changed()
        self._append_log(f"[任务] 已从队列移除 {done} 项（批量）")
        self._refresh_tasks()
        self._refresh_meta(force=True)

    def _mark_task_done(self, task_id):
        """「忽略」：把失败 / 队列中的条目**手动转为完成**（done 终态）。

        与「从队列移除」的软取消（canceled）不同：这里用户明确认定该条目无需再
        处理，直接以**完成**收尾。既然是人工判定、并非真解压产出，必须在**该任务
        的日志**里补一条注明「人工转换」的记录（按 task_id 归属，见 hub.log），
        绝不冒充真实解压结果——将来翻日志能一眼分辨。

        正在解压的条目先请求中止其子进程（与 _ignore_task 同口径），否则解压线程
        随后写回的终态会与这次人工判定打架。"""
        try:
            task = db.get_task(task_id) or {}
        except Exception:
            task = {}
        if not task:
            self._append_log(f"[任务] 忽略失败：记录已不存在（{task_id}）")
            return
        # 同「从队列移除」：手动判定即为人工干预，无条件打断该任务卡住的
        # 7z / WinRAR（否则解压线程随后写回的终态会与人为判定打架，文件句柄也不放）。
        abort = getattr(self.pauser, "abort_task", None)
        if callable(abort):
            try:
                abort(task_id)
            except Exception:
                pass
        name = str(task.get("file_name") or task_id)
        try:
            db.update_task_state(int(task_id), "done",
                                 finished_at=int(time.time()))
        except Exception:
            pass
        try:
            self.hub.log(
                f"[任务] 手动转为完成（忽略）：{name}（人工转换，非解压产出）",
                task_id=int(task_id))
        except Exception:
            pass
        self._emit_tasks_changed()
        self._append_log(f"[任务] 已忽略（转为完成）: {name}")
        # 与 _ignore_task 同口径：只刷任务表 + 统计/徽标，不整页重载日志视图
        # （人工转换只改任务状态，日志行由 hub.log 落库后经 drain 实时追加）。
        self._refresh_tasks()
        self._refresh_meta(force=True)

    def _delete_task(self, task_id):
        """「删除记录」（硬删除）：删 tasks 行 + 该任务日志行，刷新队列/徽标。

        与「从队列移除」的软取消不同：删除后该任务永久消失（含日志行），绝不
        复活——这是「任务不可不朽」的最后保证。"""
        try:
            task = db.get_task(task_id) or {}
        except Exception:
            task = {}
        name = str(task.get("file_name") or task_id)
        ok = db.delete_task(task_id)
        if ok:
            self._emit_tasks_changed()
            self._append_log(f"[任务] 已删除记录: {name}")
        else:
            self._append_log(f"[任务] 删除失败或记录已不存在: {name}")
        self._refresh_all()

    # ---------- 失败过滤（唯一状态，双向同步） ----------
    def _on_task_scope_changed(self, _scope=None):
        """任务页切到队列/历史：失败过滤仍开着时不在这里刷（清失败会紧接着发
        resultFilterChanged(False)，由 _set_failed_filter 按新范围统一刷一次）。"""
        if self._failed_filter:
            return
        self._refresh_tasks()

    def _set_failed_filter(self, failed):
        """任务页「失败」视图与底栏「N 个失败」共用的唯一翻转点。"""
        self._failed_filter = bool(failed)
        try:
            self.task_page.set_result_filter(self._failed_filter)
        except Exception:
            pass
        if self._failed_filter:
            self._goto_page("tasks")
            try:
                self.task_page.table.scroll_to_top()
            except Exception:
                pass
        self._refresh_tasks()

    def _on_fail_requested(self):
        """底栏失败块点击：与分段一样翻转同一状态（开启时跳任务页 + 滚到顶）。"""
        self._set_failed_filter(not self._failed_filter)

    # ---------- 页面切换 ----------
    def _cycle_page(self, step):
        """Ctrl+PgDn / Ctrl+PgUp：按标签顺序循环切页（末页->首页 / 首页->末页）。"""
        try:
            keys = [t.key for t in self.nav_tabs.tabs()]
            cur = self.nav_tabs.current()
        except Exception:
            return
        self._goto_page(_cycle_key(keys, cur, step))

    def _goto_page(self, key):
        """程序化跳页：set_current 不发信号，这里显式同步 NavTabs 与页面栈。"""
        try:
            self.nav_tabs.set_current(key)
        except Exception:
            pass
        self._on_nav_changed(key)

    def _on_nav_changed(self, key):
        try:
            idx = _PAGE_KEYS.index(str(key))
        except ValueError:
            idx = 0
        try:
            self.pages.setCurrentIndex(idx)
        except Exception:
            pass
        if str(key) == "tasks":
            # 任务表由生命周期事件/写入路径保持最新并清脏：脏了才重建（无变化不重查重画）。
            if getattr(self, "_tasks_dirty", True):
                self._refresh_tasks()
        elif str(key) == "log":
            self._refresh_meta()
            self._reload_log_page()
        elif str(key) == "password":
            self._refresh_badges()
            try:
                # 数据签名变了才重查（与页内 2s 实时刷新共用同一判定，不造第二份真相）
                self.password_page.refresh_if_changed()
            except Exception:
                pass
        elif str(key) == "trail":
            self._refresh_badges()
            try:
                # 回溯记录文件变了才重读（add/restore/clear 后由页内 reload 对齐签名）
                self.trail_page.refresh_if_changed()
            except Exception:
                pass

    # ---------- 目录胶囊 / 目录设置弹窗 ----------
    def _on_chip_dir_activated(self, idx):
        """点击目录胶囊：打开目录设置弹窗（不跳页、不展开）。"""
        if not (0 <= int(idx) < len(self._watch_paths())):
            return
        self._open_watchdir_dialog(int(idx))

    def _on_chip_order_changed(self, order):
        """目录胶囊拖拽重排：order = 新槽位 -> 原条目索引（胶囊条保证是排列）。

        校验失败一律静默忽略（一次异常拖拽绝不动配置）；顺序没变则不写盘、
        不重建。成功后 watch_paths 的列表顺序即新显示顺序（_sanitize_cfg 保序），
        重建让每个胶囊的 idx 重新对齐槽位。"""
        try:
            paths = self._watch_paths()
            n = len(paths)
            seq = [int(i) for i in (order or [])]
        except Exception:
            return
        if n < 2 or len(seq) != n or sorted(seq) != list(range(n)):
            return
        if seq == list(range(n)):
            return
        try:
            self.state.set("watch_paths", [dict(paths[i]) for i in seq])
        except Exception:
            return
        self.rebuild_cards()
        try:
            self.hub.log("监听目录顺序已按拖拽更新")
        except Exception:
            pass

    def _open_drag_behavior_dialog(self):
        """「拖拽行为」固定胶囊：打开设置弹窗，保存后写回 4 个 drop_* 键。

        配置缺失/异常一律按默认（开 / 识别二维码 / 智能穿透 / 不删源），
        保证默认拖放行为与旧版完全一致。"""
        try:
            snap = self.state.snapshot() or {}
        except Exception:
            snap = {}
        current = {
            "drop_enabled": bool(snap.get("drop_enabled", True)),
            "drop_qr_recognize": bool(snap.get("drop_qr_recognize", True)),
            "drop_nested": bool(snap.get("drop_nested", True)),
            "drop_delete_source": bool(snap.get("drop_delete_source", False)),
        }
        dlg = DragBehaviorDialog(current, self)
        # 弹窗内的提示走既有日志通道（notice 未连接时其提示会被丢弃）
        try:
            dlg.notice.connect(self.hub.log)
        except Exception:
            pass
        if dlg.exec_() != QDialog.Accepted:
            return
        values = dlg.values()
        for key in ("drop_enabled", "drop_qr_recognize", "drop_nested",
                    "drop_delete_source"):
            try:
                self.state.set(key, bool(values.get(key)))
            except Exception:
                pass
        try:
            self.chip_strip.set_drag_state(values.get("drop_enabled", True))
        except Exception:
            pass
        try:
            self.hub.log("拖拽行为设置已更新：%s" % (
                "已开启" if values.get("drop_enabled", True) else "已关闭"))
        except Exception:
            pass

    def _open_watchdir_dialog(self, idx):
        """打开 WatchDirDialog 并接线保存/移除；返回 exec_ 的返回码。

        传入 _dir_entries() 解析后的条目（含 _dir_states 运行时缓存的真实状态），
        弹窗状态徽标与目录胶囊同一口径；配置条目本身没有 state 键，不能再拿它
        冒充「监听中」。"""
        try:
            entry = self._dir_entries()[int(idx)]
        except Exception:
            entry = None
        dlg = WatchDirDialog(self.state, int(idx), self, entry=entry)
        self._watchdir_dlg = dlg
        dlg.saved.connect(self._on_watchdir_saved)
        dlg.removeRequested.connect(self._on_watchdir_remove_requested)
        try:
            self.chip_strip.set_highlight(int(idx))
        except Exception:
            pass
        try:
            code = dlg.exec_()
        finally:
            self._watchdir_dlg = None
            try:
                self.chip_strip.set_highlight(-1)
            except Exception:
                pass
        return code

    def _on_watchdir_saved(self, idx):
        """目录设置保存：立即刷新胶囊条与筛选 chips（state.update_path 已写回配置）。"""
        self.rebuild_cards()

    def _on_watchdir_remove_requested(self, idx):
        """弹窗「移除目录」：二次确认后移除（弹窗自身只发信号，确认由宿主负责）。"""
        paths = self._watch_paths()
        label = ""
        if 0 <= int(idx) < len(paths):
            label = str(paths[int(idx)].get("path") or "")
        ret = QMessageBox.question(
            self, "移除目录",
            "确定移除该监听目录？\n%s" % (label or "（空路径）"),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if ret != QMessageBox.Yes:
            return
        self._remove_path(int(idx))
        dlg = self._watchdir_dlg
        if dlg is not None:
            try:
                dlg.reject()               # 条目已移除：关闭弹窗，避免继续编辑已删条目
            except Exception:
                pass

    def _on_dir_state(self, item):
        """dir_state 消息 -> 对应胶囊 + 日志页筛选灯（规范化路径回映射到条目索引）。"""
        try:
            key = str(item.get("dir") or "")
            state = item.get("state") or "listening"
            progress = item.get("progress")
            name = item.get("name")
            self._dir_states[key] = (state, progress, name)
            for i, entry in enumerate(self._watch_paths()):
                raw = str(entry.get("path") or "")
                if raw and _norm_path_for_cfg(raw) == key:
                    self.chip_strip.update_dir_state(i, state, progress, name)
                    self.log_page.update_dir_state(raw, state)
                    return
        except Exception:
            pass

    def _append_log_to(self, box, msg):
        """把一行按既定「着色 + 可点链接」管线写入指定视图（薄包装，见 _append_log_html）。

        「该任务日志」与「运行日志页」两处共用本方法（渲染器只有一份，绝不复制）。"""
        _append_log_html(self, box, msg)

    def _task_view_accepts(self, record):
        """该任务日志视图是否接收（薄包装，见 _accepts_in_task_view）。"""
        return _accepts_in_task_view(self, record)

    def _sync_hotkey_display(self):
        """把配置里的主热键同步到底栏「快捷键 <config>」与播报末句。

        不谎报：配置了组合键但**注册失败**（如已被其他程序占用）时，追加
        「（未生效）」标记，并把原因放进 tooltip；注册成功或尚未尝试时保持
        原文案（只用配置值）。"""
        try:
            combo = str(self.state.snapshot().get("hotkey", "")).strip()
        except Exception:
            combo = ""
        ok = getattr(self, "_hotkey_ok", {}).get("main")
        display = combo
        tip = ""
        if combo and ok is False:
            # 短标记优先：底栏横向空间有限，失败原因放 tooltip，避免长文案被挤压。
            display = combo + "（未生效）"
            tip = "快捷键 %s 注册失败（可能已被其他程序占用），当前不可用。" % combo
        try:
            self.statusbar.set_hotkey(display)
        except Exception:
            pass
        try:
            self.statusbar.hotkey_label.setToolTip(tip)
        except Exception:
            pass
        # 三个热键的注册状态就地贴到设置页对应行（失败原因显示 / 成功即隐藏）
        page = getattr(self, "settings_page", None)
        if page is not None:
            states = getattr(self, "_hotkey_state", {})
            for key in ("hotkey", "hotkey_share", "hotkey_share_pick"):
                state, msg = states.get(key) or ("skipped", "")
                try:
                    page.set_hotkey_status(key, state, msg)
                except Exception:
                    pass

    def _repolish_dynamic(self):
        """主题切换后重算动态属性选择器（Qt 不会自动重算，必须显式 repolish）。"""
        try:
            self.nav_tabs.set_current(self.nav_tabs.current())
        except Exception:
            pass
        try:
            for chip in self.chip_strip.chips():
                chip.set_selected(chip.is_selected())
        except Exception:
            pass
        try:
            for seg in (self.task_page.seg_view,
                        self.task_page.seg_logscope, self.log_page.seg_level):
                seg.set_current(seg.current())
        except Exception:
            pass
        try:
            for chip in self.log_page.filters.chips():
                chip.set_active(chip.is_active())
        except Exception:
            pass

    def _log_color_for(self, msg):
        """关键词 → 日志行颜色（_append_log 与链接降级共用，保证降级后与原行同色）。

        UX-3 颜色角色：蓝色只属于**可交互**的链接（log_link），行文字不再用蓝色——
        info 类关键词一律落到中性默认色，避免「蓝字看着也能点」的误导。"""
        m = msg
        if "失败" in m or "出错" in m or "错误" in m:
            return PALETTE["log_error"]      # 错误：红
        if "完成" in m or "成功" in m or "开始监听" in m:
            return PALETTE["log_success"]    # 成功：绿
        if ("发现压缩包" in m or "开始智能解压" in m or "已捕获临时密码" in m
                or "识别到二维码" in m or "正在打开" in m or "归位" in m
                or "翻译" in m or "网址" in m):
            return PALETTE["log_default"]    # 信息：中性（蓝色留给可点链接）
        if ("分卷" in m or "下载未完成" in m or "密码" in m
                or "超时" in m or "监控" in m or "等待" in m):
            return PALETTE["log_wait"]       # 等待/提示：黄
        return PALETTE["log_default"]        # 默认

    def _append_log(self, msg, record=None, shown=None):
        """按事件类型着色追加日志，并按视图规则分流（M3）。

        - record 为 None：主线程直接调用（分享/密码本/托盘等），按全局日志处理；
        - record 为 dict：来自 hub 队列（text/level/source_dir/task_id）或 db 行。
        - shown：仅当「落库正文」与「显示文本」需要不同时给出（分享记录行显示补
          "[HH:MM:SS] " 前缀、落库保持原正文；见 _drain 的 share_link 分支）。
        分流目标：
        - 「该任务日志」：当前任务模式只收同 task_id；「全部」模式收全量（与日志页同源）；
        - 「运行日志页」：按级别+路径+搜索三滤镜判定（全局行永不被路径挡住）。
        两处复用同一个 _append_log_to 渲染器，绝不复制着色/链接管线。
        """
        # 主线程独有的日志行（未经 Hub.log 路由）也写入 log_index；已由 Hub.log
        # 落库的行带 "[HH:MM:SS] " 前缀（_drain 转发），跳过以免重复计数。
        # 新日志 = 右栏统计/级别计数都会变，但**视图**已由下面的实时追加保持最新：
        # 只置计数脏（下次切页只重算级别分段计数、不整页重画）；整页缓存不置脏。
        self._log_counts_dirty = True
        self._meta_cache_dirty = True
        if record is None and not _HUB_LOG_PREFIX.match(msg):
            try:
                db.add_log_index(int(time.time()), hub.guess_level(msg), msg)
            except Exception:
                pass
        view_msg = msg if shown is None else shown
        # 行 id（Hub 队列带的 log_index 行 id）：该行若已由「整页快照」画进对应
        # 视图，这里就不再追加一次。启动期后台线程（探测/监听）先写日志、窗口稍后
        # 才 drain 队列 —— 否则同一批启动行会在两个视图里各上屏两遍（真机现象：
        # 日志页出现「两组重复的日志」；落盘文件只有一遍，重复纯在视图）。
        _rid = 0
        if isinstance(record, dict):
            try:
                _rid = int(record.get("id") or 0)
            except Exception:
                _rid = 0
        if _accepts_in_task_view(self, record):
            if _rid and _rid in getattr(self, "_task_rendered_ids", ()):
                pass                         # 任务视图快照里已有这一行
            else:
                ctl = getattr(self, "log_box_folds", None)
                _written = False
                try:
                    if ctl is not None:
                        ctl.feed(view_msg)   # 该任务日志同样折叠（与日志页共用一套）
                        _written = True
                    else:
                        box = getattr(self, "log_box", None)
                        if box is not None:
                            _append_log_html(self, box, view_msg)
                            _written = True
                except Exception:
                    _written = False
                # 追加即收起空态（与 LogPage.append_line 同口径）：clear_logs() 是
                # 「先置空态、再由回执行实时追加」的次序，不在这里同步，那句
                # 「暂无日志」就一直盖在那行上，必须切页重载才消（真机现象）。
                if _written:
                    try:
                        _tp = getattr(self, "task_page", None)
                        if _tp is not None:
                            _tp.set_log_empty(False)
                    except Exception:
                        pass
        lp = getattr(self, "log_page", None)
        if lp is not None:
            try:
                if _rid and _rid in getattr(self, "_log_rendered_ids", ()):
                    pass                     # 日志页快照里已有这一行
                elif lp.accepts_record(record, msg):
                    lp.append_line(view_msg)
            except Exception:
                pass

    # ---------- 日志链接：悬停手型 + 单击静默复制 + 降级 ----------
    def _log_view_for(self, obj):
        """obj 属于哪个日志视图的 viewport（薄包装，见 module 级 _log_view_for）。"""
        return _log_view_for(self, obj)

    def _hit_log_link(self, pos, box=None):
        """定位点击处「尚未使用过」的链接：返回 (block, start, end, url) 或 None。

        坐标系：pos 为目标视图 viewport 坐标（cursorForPosition 所需）。命中判定用
        「点击那一刻」该 block 的 position() + block 内偏移现场构造，不缓存绝对位置
        或 block 号——3000 行上限会裁掉旧 block 使编号整体位移，任何持久映射都会错位。
        box 缺省为 self.log_box（该任务日志），运行日志页由 eventFilter 显式传入。
        """
        if box is None:
            box = self.log_box
        cursor = box.cursorForPosition(pos)
        block = cursor.block()
        offset = cursor.positionInBlock()
        app_hit = _app_anchor_of_block(block, offset)
        if app_hit is not None:
            return block, app_hit[0], app_hit[1], app_hit[2]
        for s, e, url in _find_log_urls(block.text()):
            if s <= offset < e:
                if self._block_span_has_anchor(block, s, e):
                    return block, s, e, url
                return None   # 已降级的链接：不再触发
        return None

    @staticmethod
    def _block_span_has_anchor(block, start, end):
        """该 block 上 [start, end) 区间是否仍带 anchorHref（即尚未被点过而降级）。

        注意：QPlainTextEdit 的富文本格式**不在** `block.layout().formats()` 里
        （实测恒为空），而在该 block 的文本 fragment（`block.begin()` 迭代出的
        QTextFragment.charFormat()）上。因此这里遍历 fragment 判定，语义与「span 在
        layout formats 里带 anchorHref」完全一致：只有**还没被点过**的链接才带 href。
        """
        try:
            it = block.begin()
            while not it.atEnd():
                fr = it.fragment()
                it += 1
                if not fr.isValid():
                    continue
                fs = fr.position() - block.position()
                fe = fs + fr.length()
                if fs <= start and fe >= end:
                    return bool(fr.charFormat().anchorHref())
        except Exception:
            pass
        return False

    def eventFilter(self, obj, event):
        """日志视图事件过滤器：悬停手型光标 + 单击未使用链接静默复制。

        该任务日志与运行日志页共用同一套命中/降级/回滚管线（见 _hit_log_link）。
        折叠行（整行点击展开/收起）与置顶折叠条由 FoldController 自己的事件过滤器
        处理——它只消费折叠相关事件，其余一律放行到这里，链接行为完全不变。"""
        try:
            box = _log_view_for(self, obj)
            if box is not None:
                et = event.type()
                if et == QEvent.MouseMove:
                    hit = self._hit_log_link(event.pos(), box)
                    box.viewport().setCursor(
                        Qt.PointingHandCursor if hit else Qt.IBeamCursor)
                elif et == QEvent.MouseButtonRelease:
                    # 用户正在拖选大段日志时绝不干扰：存在选区直接放过。
                    if (event.button() == Qt.LeftButton
                            and not box.textCursor().hasSelection()):
                        hit = self._hit_log_link(event.pos(), box)
                        if hit is not None:
                            # 传点击的全局坐标：气泡要弹在点击附近（QMouseEvent 必有）
                            try:
                                gpos = event.globalPos()
                            except Exception:
                                gpos = None
                            self._on_log_link_clicked(*hit, pos=gpos, box=box)
                            return True
        except Exception:
            pass
        return False

    def _on_log_action(self, url):
        """日志里的应用内动作链接。

        - `app://settings/<domain>` -> 跳转设置页对应领域；
        - `app://sevenzip/manage`   -> 直接开「7-Zip 管理」引导（解压报错现场的
          一键安装入口，与设置页「7-Zip 管理…」共用同一个公开入口）。

        动作链接只跳转/只开窗：不复制、不降级（它永远可再点，与 http 链接「点一次
        即复制并灰掉」的语义不同）。"""
        target = str(url or "")[len(_APP_LINK_PREFIX):]
        if target.startswith("sevenzip"):
            # 报错现场一键安装：复用设置页同一入口，不在这里重复一份构造逻辑
            try:
                from .dialogs.sevenzip import open_sevenzip_manage
                open_sevenzip_manage(self.state, self.hub, self)
            except Exception:
                pass
            return
        if not target.startswith("settings"):
            return
        try:
            self._goto_page("settings")
        except Exception:
            pass
        dom = target.split("/", 1)[1] if "/" in target else ""
        if not dom:
            return
        try:
            self.settings_page.show_domain(dom)
        except Exception:
            pass

    def _on_log_link_clicked(self, block, start, end, url, pos=None, box=None):
        """点击未使用链接：立即降级为普通文本色（即时反馈）并请求监控线程静默复制。

        pos：点击处的**全局**坐标（eventFilter 传 event.globalPos()；缺省用
        QCursor.pos()），用于在点击附近弹「已复制」小气泡。box：点击所在的日志
        视图（eventFilter 传入；旧调用可不传，只影响重载后保持降级与失败精确恢复）。
        复制本身是异步的（worker 线程写剪贴板，避免被本程序当成新输入）：投递成功
        即弹「已复制」，连请求都投不出去则弹「复制失败」并回滚链接；异步失败的回执
        同样会弹「复制失败」并恢复可点样式（见 _drain 的 clip_done 分支）。"""
        if str(url or "").startswith(_APP_LINK_PREFIX):
            # 动作链接（如打开设置页）：只跳转，不复制、不降级——永远可再点。
            self._on_log_action(url)
            return
        self._degrade_log_link(block, start, end, url)
        rec = _record_degraded_link(self, box, (block, start, end, url))
        try:
            self._last_link_toast_pos = pos if pos is not None else QCursor.pos()
        except Exception:
            self._last_link_toast_pos = None
        queued = False
        try:
            self.hub.clip_echo_q.put(url)
            queued = True
        except Exception:
            # hub 桩可能没有该属性：回滚链接，让用户能再点一次
            queued = False
        if queued:
            toast = _copy_toast(self, "已复制", pos)
            if isinstance(rec, dict):
                # 失败回执时先撤下这条气泡，避免与「复制失败」同屏出现
                rec["toast"] = toast
        else:
            self._restore_log_link(url)
            _copy_toast(self, "复制失败", pos)

    def _degrade_log_link(self, block, start, end, url):
        """就地去掉 [start,end) 的 anchor，并按「蓝色 = 仅可交互」降级。

        降级后的片段：无 anchorHref（_hit_log_link 不再命中、悬停恢复 IBeam）、
        无下划线、用 PALETTE['log_ts'] 暗灰（与时间戳同一色）。位置用「当前
        block.position() + block 内偏移」现场计算，随 block 移动自动跟随，不依赖
        任何跨 block 的绝对位置缓存。
        """
        fmt = QTextCharFormat()
        fmt.setAnchor(False)
        fmt.setAnchorHref("")
        fmt.setFontUnderline(False)
        fmt.setForeground(QColor(PALETTE["log_ts"]))
        base = block.position()
        cursor = QTextCursor(block)
        cursor.setPosition(base + start)
        cursor.setPosition(base + end, QTextCursor.KeepAnchor)
        cursor.setCharFormat(fmt)

    def _restore_log_link(self, url):
        """复制失败时恢复可点样式：优先精确恢复「被点击的那一行」。

        回执只带 URL，不带来源视图/行。若本进程记得该 URL 的降级记录（点击时登记：
        视图 + 行正文 + 区间），就按记录恢复并且顺带撤下可能还在屏上的「已复制」
        气泡；找不到记录才退回旧兜底（两个视图里第一个已无 anchor 的片段）。"""
        if not url:
            return
        rec = _pop_degraded_link(self, url)
        if rec is not None:
            # 先撤下可能还在屏上的「已复制」气泡（幂等；已自关时静默）
            try:
                toast = rec.get("toast")
                if toast is not None:
                    toast.close_toast()
            except Exception:
                pass
            _restore_degraded_in_view(rec)
            return
        targets = []
        lb = getattr(self, "log_box", None)
        if lb is not None:
            targets.append(lb)
        lp = getattr(self, "log_page", None)
        try:
            if lp is not None:
                targets.append(lp.log_view)
        except Exception:
            pass
        for box in targets:
            _restore_link_in_view(box, url)

    # ---------- 主题（深浅色）----------
    def _on_system_theme_changed(self):
        """系统深浅色切换（WM_SETTINGCHANGE）→ 仅当偏好为 auto 时跟随。"""
        try:
            pref = str(self.state.snapshot().get("ui_theme", "auto")).lower()
            if pref != "auto":
                return
            want = ui_style.detect_system_theme()
            if want == ui_style.current_theme():
                return
            ui_style.apply_theme(QApplication.instance(), want)
            self.on_theme_changed(want)
            self.state.set("ui_theme_cached", want)
        except Exception:
            pass

    def on_theme_changed(self, theme):
        """主题已切换：刷新胶囊/筛选 chips + 重算动态属性 + 重设标题栏 + 记一条日志。"""
        # 样式表整树重贴后，重跑共享文本高度兜底（幂等；单行/多行同一规则）。
        # 放在最前：后续 rebuild_cards / 各页 refresh_theme 里的尺寸测量都吃新高度。
        fit_text_heights(self)
        try:
            self.rebuild_cards()
        except Exception:
            pass
        try:
            self._repolish_dynamic()
        except Exception:
            pass
        try:
            self.statusbar.refresh_theme()
        except Exception:
            pass
        try:
            self.log_page.refresh_theme()
        except Exception:
            pass
        try:
            self.log_box_folds.refresh_theme()   # 该任务日志的置顶折叠条同款重贴
        except Exception:
            pass
        # M4：三个正式页的内联色也在同一条主题切换路径里重贴（不另造机制）
        for page in (getattr(self, "password_page", None),
                     getattr(self, "trail_page", None),
                     getattr(self, "settings_page", None)):
            try:
                refresh = getattr(page, "refresh_theme", None)
                if callable(refresh):
                    refresh()
            except Exception:
                pass
        # 已画出的日志行内联色是渲染时写死的：按新调色板逐块重画（保留已复制
        # 链接的降级状态），否则切主题后旧行仍是旧色（F3e）。逐块重画最多 3000 行
        # ×2 个视图，实测约 100ms/视图；改为 singleShot(0) 延后，让上面的 QSS 重套
        # 先完成、窗口立即以新主题重绘，再补这一遍文字着色（完成后视觉与原来一致）。
        def _deferred_rerender_logs():
            try:
                _rerender_log_view(self, getattr(self, "log_box", None))
            except Exception:
                pass
            try:
                _rerender_log_view(self, self.log_page.log_view)
            except Exception:
                pass
        try:
            QTimer.singleShot(0, _deferred_rerender_logs)
        except Exception:
            pass
        try:
            QTimer.singleShot(0, self._apply_titlebar)
        except Exception:
            pass
        try:
            self.hub.log(f"界面主题已切换: {theme}")
        except Exception:
            pass

    # ---------- 精简模式（定稿·方案 E：互斥显示；主窗尺寸/布局不变） ----------
    def is_compact(self):
        """当前是否处于精简界面（以 config 的 ui_compact 为准）。"""
        try:
            return bool(self.state.get("ui_compact", False))
        except Exception:
            return False

    def _open_feedback(self):
        """打开问题反馈窗口。

        任何异常都只弹提示，绝不影响主界面 —— 反馈入口不能成为崩溃点。
        渠道走「系统邮件客户端 / 复制到剪贴板」，不带任何自建接口。
        """
        try:
            from .feedback import FeedbackDialog
            FeedbackDialog(self, db_file=db.DB_FILE).exec_()
        except Exception as e:
            QMessageBox.warning(self, "问题反馈", "打开反馈窗口失败：%s" % e)

    def _toggle_compact(self, on=None):
        """完整界面 ⇄ 精简小窗（互斥显示，规格 §6.1/§7）。

        `on=None` 表示翻转；头部按钮入口显式传 True。切换只做「隐藏一方、
        显示另一方」——**不改动主窗尺寸/布局**（规格 §11.8），所以退出精简时
        主窗天然回到它原来的尺寸与位置，无需任何快照/还原。
        `ui_compact` 落 config；启动时由 `start_interface()` 按它决定初始界面。
        """
        want = (not self.is_compact()) if on is None else bool(on)
        # 取码小窗的跨模式交接必须**先快照再切**：`is_compact()` 读的就是 ui_compact，
        # 一旦落盘就分不清「切换前活动的是哪套表面」了（见 _carry_ask_across_mode）。
        _was_compact = self.is_compact()
        _ask_pending = _pending_ask(self)
        try:
            self.state.set("ui_compact", bool(want))
        except Exception:
            pass
        if want:
            cw = self._ensure_compact_window()
            if cw is None:
                return
            try:
                self.hide()
            except Exception:
                pass
            try:
                cw.show_home()
            except Exception:
                pass
            self._taskbar_progress_reapply()
        else:
            cw = getattr(self, "_compact_window", None)
            if cw is not None:
                try:
                    cw.hide()
                except Exception:
                    pass
            try:
                self.showNormal()
                self.raise_()
                self.activateWindow()
            except Exception:
                pass
            self._taskbar_progress_reapply()
            # 精简模式下启动时跳过了首批装载：切回完整界面后再补（放到事件循环空闲，
            # 先让窗口出来再缓缓填，与启动时 defer_initial_load 同一思路；幂等）。
            try:
                QTimer.singleShot(0, self._do_initial_load)
            except Exception:
                pass
        # 未结束的取码请求交接到新模式的表面（倒计时连续）：切换**绝不丢失**取码小窗。
        if _ask_pending:
            try:
                _carry_ask_across_mode(self, bool(want), ask=_ask_pending,
                                       from_compact=_was_compact)
            except Exception:
                pass
        # 托盘菜单里「返回完整界面」只在精简模式有意义：切完立刻同步一次可见性
        try:
            self._refresh_share_menu()
        except Exception:
            pass

    def _ensure_compact_window(self):
        """懒建精简小窗（规格 §12：`ui/compact/window.py` 的 CompactWindow）。"""
        cw = getattr(self, "_compact_window", None)
        if cw is not None:
            return cw
        try:
            from .compact import CompactWindow
        except Exception as e:
            self._append_log(f"[精简] 精简界面组件加载失败: {e}")
            return None
        try:
            cw = CompactWindow(self)
        except Exception as e:
            self._append_log(f"[精简] 精简界面创建失败: {e}")
            return None
        self._compact_window = cw
        return cw

    def start_interface(self):
        """按 `ui_compact` 决定启动时显示哪个界面（规格 §6.1）。"""
        if self.is_compact():
            cw = self._ensure_compact_window()
            if cw is not None:
                try:
                    cw.show_home()
                except Exception:
                    pass
                self._taskbar_progress_reapply()
                return
        self.show()
        self._taskbar_progress_reapply()

    # ---------- 屏幕自适应：初始几何 / 最小尺寸 / 跨屏守卫 ----------
    def _available_geometry(self, screen=None):
        """（指定/主）屏可用区域（逻辑像素）；取不到时退化 1280x720，绝不抛异常。"""
        try:
            if screen is None:
                app = QApplication.instance()
                screen = app.primaryScreen() if app is not None else None
            if screen is not None:
                g = screen.availableGeometry()
                return max(1, g.width()), max(1, g.height())
        except Exception:
            pass
        return 1280, 720

    def _apply_screen_limits(self, screen=None):
        """把最小尺寸收敛到（指定/主）屏可用区（规则见 fit_min_size）。

        跨屏时必须传目标屏：否则最小尺寸会继续按主屏算，窗口换到小屏后
        连缩都缩不下去（resize 被旧的最小尺寸挡住）。
        """
        try:
            aw, ah = self._available_geometry(screen)
            hint = self.minimumSizeHint()
            mw_, mh_ = fit_min_size(hint.width(), hint.height(), aw, ah)
            self.setMinimumSize(mw_, mh_)
            return mw_, mh_
        except Exception:
            return None

    # ---------- 主窗几何记忆（saveGeometry/restoreGeometry，2026-09-28） ----------
    def _restore_geometry(self, aw, ah):
        """恢复 `main_geometry` 的 saveGeometry base64；坏值/越界回退默认尺寸。

        与精简小窗同款口径：`restoreGeometry` 自带屏幕越界钳制，但各平台并不
        总可靠——恢复结果零尺寸、或与所有屏幕可用区都不相交时一律视为坏数据，
        回退 `fit_window_size(1280, 800, aw, ah)`（新默认；旧默认 1440×880 因
        用户反馈过大而收小）。返回是否采用了已存几何。
        """
        ok = False
        restored = False
        raw = None
        try:
            raw = self.state.get("main_geometry", "")
        except Exception:
            raw = None
        if raw:
            try:
                ba = QByteArray.fromBase64(str(raw).encode("ascii"))
                if not ba.isEmpty():
                    restored = bool(self.restoreGeometry(ba))
                    ok = restored
            except Exception:
                ok = False
        if ok:
            # 兜底守卫：恢复结果必须落在某块屏幕可用区内且尺寸为正（Qt 钳制
            # 失效的平台/坏数据不能让窗口永远开在屏外或缩成 0）。
            try:
                if int(self.width()) < 1 or int(self.height()) < 1:
                    ok = False
                else:
                    g = self.frameGeometry()
                    app = QApplication.instance()
                    screens = app.screens() if app is not None else []
                    if not any(s.availableGeometry().intersects(g) for s in screens):
                        ok = False
            except Exception:
                pass
        if not ok:
            try:
                self.resize(*fit_window_size(1280, 800, aw, ah))
            except Exception:
                pass
            if restored:
                # 已存几何被守卫拒绝（全屏外/零尺寸）：restoreGeometry 可能已把
                # 窗口挪到屏外坐标——必须拉回主屏可见落点，否则「回退默认」仍
                # 开在屏外。未成功恢复过（空/坏值）时不动位置，保持原默认落点。
                self._move_default_position()
        return ok

    def _move_default_position(self):
        """几何回退落点：主屏可用区左上角 + 边距（把屏外窗口拉回可见区）。"""
        try:
            app = QApplication.instance()
            scr = app.primaryScreen() if app is not None else None
            if scr is None:
                return
            g = scr.availableGeometry()
            self.move(g.x() + _SCREEN_MARGIN, g.y() + _SCREEN_MARGIN)
        except Exception:
            pass

    def _queue_geometry_save(self):
        """把一次几何变化并入 500ms 防抖窗口（构造期 `_geo_ready` 未置真则忽略）。"""
        if not getattr(self, "_geo_ready", False):
            return
        try:
            self._geo_timer.start()
        except Exception:
            pass

    def _save_geometry(self):
        """持久化主窗几何（base64 字符串；Qt 自带越界钳制）。异常安全。"""
        try:
            data = bytes(self.saveGeometry().toBase64()).decode("ascii")
            if data:
                self.state.set("main_geometry", data)
        except Exception:
            pass

    def _flush_geometry_save(self):
        """关闭路径：停掉防抖计时器并立即写一次——最终几何恰好写一次（不多写）。"""
        try:
            self._geo_timer.stop()
        except Exception:
            pass
        self._save_geometry()

    def _sync_page_min_heights(self):
        """把五个页面的最小高度对齐其首选高度（窗口显示后执行一次）。

        页面装在纵向 QScrollArea 里（见 _make_scrollable_page），但默认最小
        高度仍只有内部控件的 min（任务页 ≈223）——窗口再矮时表格会被压到
        一行都显示不全。抬高到 sizeHint 后，窗口装不下时由滚动条兜底：
        表格保持「表头 + 完整行」，而不是被压成一条线。
        （页面首次显示的补算在 _PageScroll.showEvent 里，二者互补。）
        """
        for page in (self.task_page, self.log_page, self.password_page,
                     self.trail_page, self.settings_page):
            try:
                h = int(page.sizeHint().height())
                if h > 0:
                    page.setMinimumHeight(h)
            except Exception:
                pass
        # 页面最小高度变了：窗口最小尺寸需要按新 hint 重算一次
        self._apply_screen_limits()

    def _apply_status_tips(self):
        """底栏滚动提示组（ticker + 「使用提示」 + bolt 图标）可见性的唯一真源。

        enabled = 配置 show_status_tips 为真；紧凑窗口（宽度 < _CHROME_COMPACT_W）
        时即使开启也收起（响应式），即 visible = enabled and not compact。
        不可见时 pause() 播报定时器避免隐藏空转；恢复可见时 resume()（pause()
        置的是宿主意图标志，只 setVisible 不会自动恢复）。任何异常吞掉。
        """
        try:
            sb = getattr(self, "statusbar", None)
            if sb is None:
                return
            enabled = bool(self.state.snapshot().get("show_status_tips", True))
            visible = enabled and int(self.width()) >= _CHROME_COMPACT_W
            for name in ("ticker", "tip_icon", "tip_label"):
                obj = getattr(sb, name, None)
                if obj is not None:
                    obj.setVisible(visible)
            ticker = getattr(sb, "ticker", None)
            if ticker is not None:
                if visible:
                    ticker.resume()
                else:
                    ticker.pause()
        except Exception:
            pass

    def _apply_chrome_compact(self):
        """窗口过窄时收起次要装饰（响应式），保证常显控件一个都不被裁切。

        阈值 _CHROME_COMPACT_W 来自两条常显栏的自然宽度（胶囊条、底栏含
        336px 播报 ≈853）。窄于该量级时收起「底栏播报 + 使用提示标签」这类
        装饰；真实控件（添加目录 / 胶囊 / 状态 / 进度 / 失败 / 快捷键）永不隐藏。
        可见性判定统一收敛到 _apply_status_tips()（配置开关 + 紧凑宽度一致）。
        """
        self._apply_status_tips()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._apply_chrome_compact()
        self._queue_geometry_save()

    def moveEvent(self, event):
        super().moveEvent(event)
        self._queue_geometry_save()

    def _install_screen_watch(self):
        """窗口显示后挂上「屏 / 缩放变化」监视；Qt5 无法自动重排时至少留日志。"""
        try:
            wh = self.windowHandle()
        except Exception:
            wh = None
        if wh is not None:
            sig = getattr(wh, "screenChanged", None)
            if sig is not None:
                try:
                    sig.connect(self._on_screen_changed)
                except Exception:
                    pass
        try:
            getter = getattr(self, "screen", None)
            scr = getter() if getter is not None else None
            if scr is None:
                app = QApplication.instance()
                scr = app.primaryScreen() if app is not None else None
        except Exception:
            scr = None
        if scr is not None:
            sig = getattr(scr, "logicalDotsPerInchChanged", None)
            if sig is not None:
                try:
                    sig.connect(self._on_screen_dpi_changed)
                except Exception:
                    pass

    def _on_screen_changed(self, screen):
        """窗口被拖到另一块屏时：先记日志，再在超屏时收敛回该屏可用区。

        Qt5 的 HiDPI 缩放只在启动时确定：多显示器不同缩放比例时，跨屏后
        **不会**自动重排（Windows 平台仅部分支持）。这里不假装自适应成功——
        写一行明确日志提示可能需要重启，并把大于新屏的窗口收回来，避免窗口
        大半在屏外。
        """
        try:
            g = screen.availableGeometry()
            dpr = float(screen.devicePixelRatio())
            self._append_log(
                "[界面] 检测到窗口跨屏：可用区 %dx%d 逻辑像素、缩放 %.0f%%；"
                "Qt5 跨屏不会自动重排缩放，若界面比例不对请重启程序"
                % (g.width(), g.height(), dpr * 100.0))
            # 新屏缩放可能与旧屏不同：运行时图标（勾/点/箭头 PNG）按新 DPR 重建
            self._refresh_theme_assets()
            # 顺序：先按新屏放宽最小尺寸，否则超屏窗口 resize 不动
            self._apply_screen_limits(screen)
            w, h = fit_window_size(self.width(), self.height(),
                                   g.width(), g.height())
            if (w, h) != (self.width(), self.height()):
                self.resize(w, h)
        except Exception:
            pass

    def _on_screen_dpi_changed(self, dpi):
        """同一块屏上系统文本缩放变化（WM_DPICHANGED）：重建图标、记日志、防溢出。"""
        try:
            now = time.time()
            if now - float(getattr(self, "_dpi_log_ts", 0.0)) < 1.0:
                return
            # 时间戳在**处理完成后**再记（见本函数末尾）：处理本身（运行时图标重建 +
            # 主题重排）可能耗时接近或超过 1 秒；若在开头记，1 秒静默期会在处理期间
            # 就过期，紧随其后的重复信号会被再记一次（刷屏）。
            # 缩放比例变了：勾选框/单选圈/下拉箭头的运行时 PNG 是按 devicePixelRatio
            # 生成的，必须重套主题（apply_theme → _theme_extra_qss）按新 DPR 重建。
            # 同 DPR 命中 (theme, dpr) 缓存，重复信号不会重复生成。
            self._refresh_theme_assets()
            self._append_log(
                "[界面] 检测到系统文本缩放变化（逻辑 DPI %.0f）；"
                "Qt5 不会自动重排已有窗口，界面若有错位请重启程序" % float(dpi))
            try:
                getter = getattr(self, "screen", None)
                scr = getter() if getter is not None else None
            except Exception:
                scr = None
            self._apply_screen_limits(scr)
            # 去重窗口从「本次处理完成」起算，保证处理耗时不会吃掉 1 秒静默期。
            self._dpi_log_ts = time.time()
        except Exception:
            pass

    def _refresh_theme_assets(self):
        """按当前主屏 DPR 重建主题 QSS 的运行时图标（勾/点/箭头 PNG）。

        幂等：`_theme_extra_qss` 以 (theme, dpr) 为缓存键，同 DPR 直接命中；
        无 QApplication / 无屏幕时静默跳过。这里**只**调 apply_theme，不触碰
        任何 QScreen/QWindow API，因此不会反过来再触发 DPI 变化信号（无回环）。
        """
        try:
            app = QApplication.instance()
            if app is not None:
                ui_style.apply_theme(app, ui_style.current_theme())
        except Exception:
            pass

    def _apply_titlebar(self):
        """深色主题时把 Windows 原生标题栏也变深。

        DWMWA_USE_IMMERSIVE_DARK_MODE：新系统属性号 20，旧版 Win10 用 19（两个都试）。

        设完属性**必须强制重画非客户区**：只调 DwmSetWindowAttribute 时，标题栏
        经验上会偶发保持白底、三个窗口按钮（最小化/最大化/关闭）不绘制，直到切走
        焦点或改变窗口高度才恢复 —— 暗色主题下整条发白，用户看起来像「程序无响应」。
        SetWindowPos(SWP_FRAMECHANGED) + RedrawWindow(RDW_FRAME) 会立刻让
        DWM 重画标题栏，消除这个竞态。
        """
        try:
            import ctypes
            from ctypes import wintypes
            dark = 1 if ui_style.current_theme() == "devtool" else 0
            hwnd = wintypes.HWND(int(self.winId()))
            v = ctypes.c_int(dark)
            dwm = ctypes.windll.dwmapi
            applied = False
            for attr in (20, 19):
                try:
                    if dwm.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(v),
                                                 ctypes.sizeof(v)) == 0:
                        applied = True
                        break
                except Exception:
                    continue
            if not applied:
                return
            user32 = ctypes.windll.user32
            # 只改外观，不动位置/大小/Z 序，也不激活窗口
            flags = (0x0001  # SWP_NOSIZE
                     | 0x0002  # SWP_NOMOVE
                     | 0x0004  # SWP_NOZORDER
                     | 0x0010  # SWP_NOACTIVATE
                     | 0x0020)  # SWP_FRAMECHANGED
            try:
                user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, flags)
            except Exception:
                pass
            try:
                user32.RedrawWindow(hwnd, None, None, 0x0001 | 0x0400)  # INVALIDATE|FRAME
            except Exception:
                pass
        except Exception:
            pass

    def showEvent(self, event):
        super().showEvent(event)
        # 共享文本高度兜底（单行/多行同一字体级规则）：在 QSS polish 后、页面
        # 最小高度重算（_sync_page_min_heights）**之前**抬好，保证页面的
        # min == sizeHint 契约仍成立（sizeHint 已含新最小高度）。
        fit_text_heights(self)
        if not getattr(self, "_titlebar_done", False):
            self._titlebar_done = True
            QTimer.singleShot(0, self._apply_titlebar)
        if not getattr(self, "_page_min_done", False):
            self._page_min_done = True   # 显示后 QSS 字体才定型：页面最小高度此时才准
            QTimer.singleShot(0, self._sync_page_min_heights)
        if not getattr(self, "_screen_watch_done", False):
            self._screen_watch_done = True
            QTimer.singleShot(0, self._install_screen_watch)
        # 重启恢复的挂起信任请求：窗口可见后按既有队列路径弹出（隐藏到托盘时不弹）。
        if self._pending_trust:
            QTimer.singleShot(0, self._process_pending_trust)

    # ------------------------------------------------------------------
    # UC 网盘网页端（实验性，与百度链路完全独立）
    # ------------------------------------------------------------------
    def _open_uc_window(self, url=""):
        """打开内嵌 UC 浏览器窗口（缺可选组件时只提示，绝不影响其它功能）。"""
        try:
            from ..uc import capability
        except Exception as e:
            self._append_log("[UC] 组件探测失败：%s" % e)
            return
        if not capability.web_engine_available():
            self._append_log("[UC] " + capability.INSTALL_HINT)
            try:
                QMessageBox.information(self, "UC 网盘通路不可用",
                                        capability.INSTALL_DETAIL)
            except Exception:
                pass
            return
        try:
            from .uc_window import UcBrowserWindow as _UcBrowserWindow
        except Exception as e:
            self._append_log("[UC] 加载浏览器窗口失败：%s" % e)
            return

        win = getattr(self, "_uc_window", None)
        try:
            cfg = self.state.snapshot()
        except Exception:
            cfg = {}
        headless = bool(cfg.get("uc_headless", False))
        try:
            alive = win is not None and (
                win.isVisible() or bool(getattr(win, "_headless_mode", False))
                or headless)
        except Exception:
            alive = False
        if not alive:
            try:
                win = _UcBrowserWindow(
                    self, phone=str(self.state.snapshot().get("uc_phone") or ""))
            except Exception as e:
                self._append_log("[UC] 创建窗口失败：%s" % e)
                return
            try:
                win.download_ready.connect(self._on_uc_download)
                win.status.connect(lambda s: self._append_log("[UC] %s" % s))
                win.phone_changed.connect(
                    lambda p: self.state.set("uc_phone", str(p or "").strip()))
                win.code_required.connect(self._on_uc_code_required)
                win.code_result.connect(self._on_uc_code_result)
            except Exception:
                pass
            self._uc_window = win
        try:
            win._headless_mode = headless
        except Exception:
            pass
        try:
            win.set_download_dir(
                str(self.state.snapshot().get("uc_download_dir") or "").strip())
        except Exception:
            pass
        try:
            if headless:
                win.hide()
                self._append_log(
                    "[UC] 无头模式：UC 窗口不显示（设置里可关闭无头）")
            else:
                win.showMaximized()
                win.raise_()
                win.activateWindow()
        except Exception:
            pass
        if url:
            try:
                win.load_share(url)
            except Exception as e:
                self._append_log("[UC] 加载分享页失败：%s" % e)

    def _recent_uc_code_hint(self):
        """「UC 提取码」默认值：剪贴板最近复制的 4 位字母/数字（120 秒内）。

        用户口径（2026-12-14）：像百度链路一样，优先用刚复制过的提取码，
        不再预填密码本第一条（密码本会变，且与当前分享无关）。
        """
        try:
            from ..uc.codehint import pick_recent_code
            return pick_recent_code(self.state.temp_password_entries())
        except Exception:
            return ""

    def _show_uc_code_dialog(self, hint=""):
        """打开/复用提取码小窗，并预填 hint。"""
        try:
            if bool(self.state.snapshot().get("uc_headless")):
                self._append_log(
                    "[UC] 无头模式：需要提取码但没有可自动填入的最近 4 位码；"
                    "已跳过弹窗")
                return
        except Exception:
            pass
        win = getattr(self, "_uc_window", None)
        if win is None:
            return
        try:
            from .uc_window import UcCodeDialog
        except Exception as e:
            self._append_log("[UC] 提取码小窗不可用：%s" % e)
            return
        try:
            dlg = getattr(self, "_uc_code_dialog", None)
            if dlg is None:
                dlg = UcCodeDialog(self, win.current_share_url(), hint)
                dlg.submitted.connect(lambda code: win.apply_code(code))
                self._uc_code_dialog = dlg
            else:
                dlg.reset(win.current_share_url(), hint)
            dlg.show()
            dlg.raise_()
            dlg.activateWindow()
            self._append_log("[UC] 该分享需要提取码，已弹出小窗")
        except Exception as e:
            self._append_log("[UC] 提取码小窗打开失败：%s" % e)

    def _on_uc_code_required(self):
        """分享页要求提取码：先用最近复制的 4 位码自动填，失败才弹小窗。"""
        win = getattr(self, "_uc_window", None)
        if win is None:
            return
        hint = self._recent_uc_code_hint()
        if hint:
            self._append_log("[UC] 使用最近复制的提取码自动填入：%s" % hint)
            self._uc_code_auto = True
            self._uc_code_auto_hint = hint
            try:
                win.apply_code(hint)
            except Exception as e:
                self._uc_code_auto = False
                self._append_log("[UC] 自动填入失败：%s" % e)
                self._show_uc_code_dialog(hint)
            return
        self._append_log("[UC] 最近没有复制过 4 位提取码，请手动输入")
        self._show_uc_code_dialog("")

    def _on_uc_code_result(self, ok, msg):
        dlg = getattr(self, "_uc_code_dialog", None)
        if dlg is not None:
            try:
                dlg.set_status(msg)
            except Exception:
                pass
        self._append_log("[UC] 提取码%s：%s" % ("通过" if ok else "失败", msg))
        if getattr(self, "_uc_code_auto", False):
            self._uc_code_auto = False
            if not ok:
                self._append_log("[UC] 自动填入的提取码未通过，改为手动输入")
                self._show_uc_code_dialog(
                    getattr(self, "_uc_code_auto_hint", "") or "")

    def _on_uc_download(self, url, filename=""):
        """浏览器拦截到下载直链 → 按配置交给 IDM / 默认浏览器 / 剪贴板。"""
        try:
            from ..uc import handoff as uc_handoff
        except Exception as e:
            self._append_log("[UC] 交接模块加载失败：%s" % e)
            return
        cfg = self.state.snapshot()
        mode = str(cfg.get("uc_downloader") or "auto")
        save_dir = str(cfg.get("uc_download_dir") or "").strip()
        ok, detail, used = uc_handoff.handoff(
            url, mode=mode, save_dir=save_dir, filename=filename or "")
        self._append_log("[UC] %s%s" % (detail, "" if ok else "（失败）"))
        try:
            self.hub.notify("UC 网盘下载" if ok else "UC 网盘下载失败",
                            "%s\n%s" % (filename or url[:80], detail))
        except Exception:
            pass

    def _drain(self):
        # 加载转圈期间（泵事件）不处理后台队列：避免新日志行插进日志视图
        # 「清空 → 分块重建」中途被覆盖；定时器 200ms 后会自然再试。
        if getattr(self, "_ui_load_depth", 0) > 0:
            return
        # 二维码「预定任务」过期清理：每轮 tick（200ms）一次；无任务时 O(1) 早退。
        # 超时仍未见 share_link 事件 → 作废 + 记一行 + 一条托盘通知；**绝不**回退到
        # 缓存的旧记录（那正是「拉错链接」的根源）。等待秒数读 config 的
        # share_gesture_wait_sec（缺省 60，clamp 5..600）。
        _pend0 = getattr(self, "_pending_share_gesture", None)
        if _pend0 and (time.time() - _pend0.get("at", 0)) > _share_gesture_wait_sec(self):
            self._pending_share_gesture = None
            _pend_kind = _pend0.get("kind") or "share"
            self._append_log(
                "[分享] 手势等待超时，已取消（未解析出新链接，避免拉错）；"
                f"二维码预定任务已超时作废（{PENDING_SHARE_TAG.get(_pend_kind, _pend_kind)}）")
            self._share_notify(
                "分享手势超时",
                "手势等待超时，已取消（未解析出新链接，避免拉错）")
        # 忙标志看门狗：worker 卡死超过 SHARE_INVOKE_BUSY_MAX_SEC → 强制复位并记一行，
        # 避免后续所有手势被永久挡住（复位只在超时后发生，正常的 finally 复位不受影响）。
        if _share_invoke_busy_stale(self):
            try:
                self._share_invoke_busy = False
            except Exception:
                pass
            self._append_log(
                f"[分享] 上一个拉起已超时（>{SHARE_INVOKE_BUSY_MAX_SEC}s），已强制复位")
        # 忙标志释放后按序补执行排队的手动拉起意图（Alt+2/Alt+3 忙时不再丢弃）：
        # 重放会再次置位 _share_invoke_busy，下一 tick（200ms 后）自然不会再取第二条
        # ——同一时刻只保留一条分享管线，FIFO 顺序。
        if not getattr(self, "_share_invoke_busy", False):
            _qi = _pop_queued_share_intent(self)
            if isinstance(_qi, dict):
                try:
                    if _qi.get("kind") == "pick":
                        _call_start_share_pick(
                            self, _qi.get("url"), _qi.get("surl"),
                            _qi.get("pwd") or "", manual=True,
                            item=_qi.get("item"),
                            force_pick=bool(_qi.get("force_pick")))
                    else:
                        self._start_share_invoke(_qi.get("url"),
                                                 _qi.get("pwd") or "",
                                                 manual=True)
                except Exception as e:
                    self._append_log(f"[分享] 排队的手动拉起补执行出错: {e}")
            else:
                # 手动队列空了才轮到**自动**队列（复制链接即自动拉起那一路）：连点
                # 复制两条链接时，第二条排在上一条之后，且两条之间插 3~7s 抖动（真机
                # 事故 2026-11-18 10:22:38 里第二条被直接丢弃）。到点才 pop，未到点
                # 只是空转一次 tick，绝不打断在跑的管线。
                _qa = _pop_due_auto_share_intent(self)
                if isinstance(_qa, dict):
                    # 重放期间关掉「已有自动排队就再排队」那条判断：本条的兄弟可能
                    # 还排在后头，不关的话它会把自己又塞回队尾（死循环）。
                    self._auto_share_replaying = True
                    try:
                        if _qa.get("kind") == "pick":
                            _call_start_share_pick(
                                self, _qa.get("url"), _qa.get("surl"),
                                _qa.get("pwd") or "", manual=False,
                                item=_qa.get("item"),
                                force_pick=bool(_qa.get("force_pick")))
                        else:
                            self._start_share_invoke(_qa.get("url"),
                                                     _qa.get("pwd") or "",
                                                     manual=False)
                    except Exception as e:
                        self._append_log(f"[分享] 排队的自动拉起补执行出错: {e}")
                    finally:
                        self._auto_share_replaying = False
        while True:
            try:
                item = self.hub.q.get_nowait()
            except queue.Empty:
                break
            if item["type"] == "log":
                # 记录与文本都交给 _append_log：它按「该任务日志 / 运行日志页」规则分流
                # （Hub.log 已写过 log_index，带 "[HH:MM:SS] " 前缀的行不再重复入库）。
                try:
                    self._append_log(item.get("msg", ""), item)
                except TypeError:
                    # 兼容只接受单个 msg 的旧日志桩（新签名多一个 record 参数）
                    self._append_log(item.get("msg", ""))
            elif item["type"] == "notify":
                if hasattr(self, "tray"):
                    self.tray.showMessage(
                        item["title"], item["msg"], QSystemTrayIcon.Information, 4000)
                # 通知行已由 Hub.notify 直写 log_index（没有对应的 log 队列事件）：
                # 这里按同一实时追加管线补一次，让「视图 == 库快照」始终成立——
                # 否则日志页跳过整页重建后，该行要等显式重建才上屏（与切页契约不符）。
                # 文本按落库行的 ts 组成 "[HH:MM:SS] [通知] ..."，与 task_log_line 完全同形。
                try:
                    _n_text = "[通知] %s: %s" % (item.get("title", ""),
                                                 item.get("msg", ""))
                    _n_ts = item.get("ts")
                    _n_ts = int(_n_ts) if _n_ts is not None else int(time.time())
                    _n_msg = (time.strftime("[%H:%M:%S] ", time.localtime(_n_ts))
                              + _n_text)
                    self._append_log(_n_msg, {"text": _n_text, "level": "info",
                                              "source_dir": None, "task_id": None,
                                              "link": None, "ts": _n_ts,
                                              "id": item.get("id")})
                except Exception:
                    pass
            elif item["type"] == "dir_state":
                # 监听线程的目录状态：映射到胶囊 / 筛选灯（规范化路径回查条目索引）
                try:
                    self._on_dir_state(item)
                except Exception:
                    pass
            elif item["type"] == "progress_start":
                # 进度只在 StatusBar 呈现；不再有兼容进度条可 show()（防浮窗）
                try:
                    self.statusbar.set_progress(None)
                except Exception:
                    pass
                # 任务栏按钮上也显示进度（Windows 任务栏按钮进度的不确定态）
                self._taskbar_progress_set(None)
            elif item["type"] == "progress":
                try:
                    self.statusbar.set_progress(item.get("ratio"))
                except Exception:
                    pass
                self._taskbar_progress_set(item.get("ratio"))
            elif item["type"] == "progress_done":
                try:
                    self.statusbar.clear_progress()
                except Exception:
                    pass
                self._taskbar_progress_clear()
            elif item["type"] == "task":
                # 任务生命周期变化（后台线程写 tasks 表后投递）：合并为一次任务表
                # 刷新（防抖定时器），无需切页即可看到新增/状态迁移；刷新保选中/滚动。
                self._schedule_tasks_refresh()
            elif item["type"] == "clip_done":
                # 日志链接静默复制回执：成功什么都不做（点击时链接已降级、气泡已弹）；
                # 失败则提示一句 + 弹「复制失败」气泡 + 尽力恢复可点样式，让用户能再点一次。
                if not item.get("ok"):
                    self._append_log("[日志] 复制链接失败，可再点一次")
                    self._restore_log_link(item.get("url"))
                    _copy_toast(self, "复制失败")
            elif item["type"] == "url_trust_ask":
                self._handle_trust_ask(item)
            elif item["type"] == "uc_share":
                # 实验性：识别到 UC 分享链接。只记一行 + 打开内嵌窗口，
                # **不自动下载、不发任何网络请求**（登录与下载都由用户在窗口内完成）。
                _uc_url = item.get("canonical") or item.get("url") or ""
                self._append_log("[UC] 已识别 UC 分享链接: %s"
                                 % (item.get("canonical") or _uc_url))
                if self.state.snapshot().get("uc_web_enabled"):
                    self._open_uc_window(_uc_url)
            elif item["type"] == "share_link":
                # 分享记录行：显示补 "[HH:MM:SS] " 前缀（与重载后 task_log_line 的形态
                # 一致：同一逻辑行不再因刷新而变形），落库仍是原正文（存储格式不变）。
                # 旧日志桩只接受单参数 → TypeError 兜底退回单参数调用。
                _share_body = (
                    f"[分享] 已记录: {item.get('url')}"
                    f"（托盘菜单「用客户端打开最近分享」可拉起客户端）")
                _share_shown = time.strftime("[%H:%M:%S] ") + _share_body
                try:
                    self._append_log(_share_body, None, _share_shown)
                except TypeError:
                    self._append_log(_share_shown)
                # 预定任务优先：手势曾在二维码解码期落空，此刻记录已入库 → 按登记
                # 时的 kind 派发（唯一分派点，等价于用户此刻按下对应热键）。命中即
                # 消费该任务，并跳过本事件的 baidu_auto_invoke 分支（否则重复拉起）。
                _pend = getattr(self, "_pending_share_gesture", None)
                if (_pend
                        and time.time() - _pend.get("at", 0)
                        <= _share_gesture_wait_sec(self)):
                    self._pending_share_gesture = None
                    self._dispatch_pending_share(_pend)
                    continue
                # 实验性：只有「链路门 + 自动拉起」都开着才真的自动派发（默认关）。
                # 2026-11-10 拆键后：只开链路门（挪到 baidu_link_enabled）时，复制到
                # 分享链接**只记录 + 提示**（下方小窗 / Alt+2 / Alt+3 接管），绝不自动
                # 下载；要恢复"复制即下载"必须再单独勾「复制链接后自动拉起下载」。
                # 链路含网络 IO，禁止阻塞 Qt 事件循环 → 交给后台线程。
                _cfg_ev = self.state.snapshot()
                if (_cfg_ev.get("experimental_enabled")
                        and baidu_link_on(_cfg_ev)
                        and _cfg_ev.get("baidu_auto_invoke")):
                    url = item.get("url")
                    pwd = item.get("pwd") or ""
                    surl = item.get("surl") or url   # d7 去重键：surl（缺失时退回 url）
                    if _gesture_launched_recently(self, surl):
                        # 同一次用户意图刚经手势（含预定派发）拉起：管线再报同链接时
                        # 不再重复拉起，也不弹「重复分享」确认（那就是意图的回声）。
                        self._append_log(
                            f"[分享] 该分享刚由手势拉起，已跳过本次自动拉起: {surl}")
                    elif not pwd:
                        # d3：空提取码绝不自动拉起。起后台线程先 prepare_share(url, "")
                        # 探测是否根本不需要提取码，确需提取码才把「询问」请求投回 Qt 线程。
                        self._start_share_pick(url, surl, "", manual=False,
                                               item=item)
                    elif self._share_needs_consent(surl):
                        # d7：同一分享本次运行已拉起过 → 未经用户同意不再自动拉起
                        self._confirm_share_reinvoke(surl, url, pwd)
                    else:
                        self._start_share_pick(url, surl, pwd, manual=False)
                # 触发小窗（三触发之一）：链接本身无码 → 弹/聚焦提取码小窗（**不管**
                # baidu_auto_invoke 开关、不管是否手势）。有码则不弹；未知分享者顺手
                # 开一次浏览器探针（已在弹小窗时不重复开）。
                # 刻意放在 baidu_auto_invoke 分支之后：不改变其既有顺序与语义。
                try:
                    if self.state.snapshot().get("experimental_enabled"):
                        _pwd = str(item.get("pwd") or "").strip()
                        if not _pwd:
                            self._share_ask_force_pick = False
                            _show_share_code_window(
                                self, item.get("surl"), item.get("url"),
                                item.get("share_uk"), open_browser=True)
                except Exception:
                    pass
            elif item["type"] == "share_pick":
                # 后台 worker 请求挑选文件：在 Qt 线程构造挑选窗（worker 绝不碰控件）
                self._show_share_pick(item)
            elif item["type"] == "share_ask":
                # 后台探测发现该分享需要提取码：在 Qt 线程弹询问面板（worker 绝不碰控件）
                self._share_ask_code(item.get("item") or {}, item.get("url"),
                                     item.get("surl"))
            elif item["type"] == "share_vcode":
                # 验证码自动识别用尽：在 Qt 线程弹手动输入窗（worker 阻塞等待结果）
                self._show_share_vcode(item)
            elif item["type"] == "share_used":
                # 成功拉起回执（worker 线程投递）：该分享已成功提取，关闭同分享的
                # 缺码小窗——它只为填写提取码而生，绝不让它赖到 120s 超时。
                _close_share_ask_dlg(self, item.get("surl"), item.get("uk"),
                                     item.get("url"))
            elif item["type"] == "share_dead":
                # 抓页即判定的「链接已失效」（最早的判定点，monitor 线程投递）：
                # 1) 当场弹一条托盘通知——不盯着日志的人也能立刻知道链接死了；
                # 2) 核销相关待办：作废等待中的手势预定任务（否则会空等到超时，
                #    只报一句「手势超时」），并关闭/作废同分享的填写提取码小窗
                #    （它注定填了也没用）。
                if getattr(self, "_pending_share_gesture", None):
                    self._pending_share_gesture = None
                    self._append_log(
                        "[分享] 链接已失效，等待中的手势预定任务已作废（不再事后补拉）")
                _close_share_ask_dlg(
                    self, item.get("surl"), None, item.get("url"),
                    note="[分享] 链接已失效，提取码小窗已关闭并作废")
                _share_notify_via(self, "分享链接已失效",
                                  f"{item.get('url')}\n{item.get('reason')}")

    def _refresh_share_menu(self):
        """按「实验性功能」总开关刷新分享菜单项可见性（整条 2.F 属实验性）。"""
        try:
            visible = bool(self.state.snapshot().get("experimental_enabled"))
            if hasattr(self, "_open_share_action"):
                self._open_share_action.setVisible(visible)
            if hasattr(self, "_open_share_pick_action"):
                self._open_share_pick_action.setVisible(visible)
            # 「返回完整界面」只在精简模式下有意义（完整模式下点了等于原地不动）
            if hasattr(self, "_return_full_action"):
                self._return_full_action.setVisible(self.is_compact())
            # 「使用精简界面」只在完整模式下有意义（精简模式下点它同样原地不动）
            if hasattr(self, "_to_compact_action"):
                self._to_compact_action.setVisible(not self.is_compact())
        except Exception:
            pass

    def _register_pending_share(self, kind, inflight=False):
        """二维码解码期/分享输入在途「预定任务」共享登记助手（Alt+2 / Alt+3 共用，勿复制粘贴）。

        返回 True 表示已登记或已刷新（调用方应立即 return，不再走各自的原提示）；
        返回 False 表示当前既无在途输入也不在解码期、或实验性功能已关 → 调用方保持
        各自原文案逐字不变。
        `inflight=True`：本次来自「分享输入在途」判定（覆盖整条解析链，含抓页/记录
        写入），日志/通知使用等待解析的文案；默认 False 保持原二维码文案逐字不变。
        防御性调用：hub 桩可能没有 qr_decoding_active / share_input_pending 方法，
        不可用或抛异常一律按 False，绝不让主界面因这条增强分支崩溃。"""
        try:
            if not self.state.snapshot().get("experimental_enabled"):
                return False
        except Exception:
            return False
        inflight_busy = _share_input_inflight(self)
        decoding = False
        try:
            _fn = getattr(self.hub, "qr_decoding_active", None)
            if callable(_fn):
                decoding = bool(_fn())
        except Exception:
            decoding = False
        if not (inflight_busy or decoding):
            return False
        now = time.time()
        pending = getattr(self, "_pending_share_gesture", None)
        if pending and now - pending.get("at", 0) <= _share_gesture_wait_sec(self):
            # 同一时刻只保留一个预定任务：后按的手势为准，刷新 kind 与 at；
            # 只记一行说明现在记的是哪一路，不重复弹托盘通知。
            pending["kind"] = kind
            pending["at"] = now
            if inflight:
                self._append_log(
                    f"[分享] 已刷新手势意图（{PENDING_SHARE_TAG.get(kind, kind)}）")
            else:
                self._append_log(
                    f"[分享] 已刷新二维码预定任务（{PENDING_SHARE_TAG.get(kind, kind)}）")
            return True
        self._pending_share_gesture = {"kind": kind, "at": now}
        if inflight:
            self._append_log("[分享] 已记住手势：等待当前解析完成后再拉起")
            self._share_notify(
                "分享链接正在解析",
                "检测到分享链接正在解析，解析完成后将自动拉起客户端（无需再按）")
            return True
        reg_log, notify_msg = PENDING_SHARE_TEXT.get(
            kind, PENDING_SHARE_TEXT["share"])
        self._append_log(reg_log)
        self._share_notify("二维码正在解析", notify_msg)
        return True

    def _dispatch_pending_share(self, pend):
        """按 kind 派发预定任务（唯一分派点）：完全等价于此刻按下对应热键。

        Alt+2 → `_open_recent_share()`；Alt+3 → `_open_recent_share_with_code()`（与
        `_on_share_code_hotkey` 调用的同一入口，参数由入口内部从当前记录现算，绝不
        在此自行拼参数语义）。将来合并 Alt+2/Alt+3 只需改这个 if/elif 的一行。"""
        kind = pend.get("kind") or "share"
        # 派发期标记：剪贴板/在途判定都不该再把这次「已确定的派发」重新压回等待，
        # 否则 worker 的 finally 尚未归还计数时会再次登记、最终等成超时。
        # try/finally 保证无论桩替身是否清理标记，标记都不会泄漏到下一次手势。
        try:
            self._share_dispatch_pending = True
        except Exception:
            pass
        try:
            if kind == "share_code":
                self._append_log(
                    "[分享] 二维码解析完成，按预定任务（打开文件挑选窗）自动拉起…（Alt+3）")
                self._open_recent_share_with_code()
            else:
                self._append_log("[分享] 二维码解析完成，按预定任务自动拉起…（Alt+2）")
                self._open_recent_share()
        finally:
            try:
                self._share_dispatch_pending = False
            except Exception:
                pass

    def _launch_clipboard_share(self, url, surl, pwd):
        """A 快路径（Alt+2）：用剪贴板同一段文本解析出的链接+码直接拉起。

        码为空时只允许用「收紧口径」的历史码补齐（晚于上一条分享记录、或根本
        没有更早的分享记录）；仍无码则诚实放弃并把提取码小窗摆到用户面前，
        绝不把来源不明的猜测码发给 /share/verify（errno=-9 的根因）。"""
        try:
            self._append_log(f"[分享] 剪贴板内已有分享链接，直接拉起: {url}")
            code, _src = _effective_share_code(
                self, surl, None, pwd, "text" if pwd else "")
            if not code:
                self._append_log(
                    "[分享] 缺少可确认的提取码，已放弃拉起（避免拉错链接）")
                if _share_parent_usable(self):
                    self._share_notify(
                        "分享缺少提取码",
                        f"{url}\n该分享需要提取码：请在右侧小窗填写提取码。")
                else:
                    # 主窗不可用：小窗弹不出来，绝不承诺「右侧小窗」——走统一诚实
                    # 文案（三种方式）并置去重标记，随后 _show_share_code_window
                    # 的兜底提示静默，一次用户动作只有一条气泡。
                    _announce_ask_code_hidden(self, url)
                self._share_ask_force_pick = False
                _show_share_code_window(self, surl, url, None)
                return
            if _src == "recent":
                self._append_log(
                    f"[分享] 剪贴板链接缺提取码：已按最近复制的提取码补上 -> {code}")
            # 手势成功拉到：清掉可能残留的预定任务，避免事后重复拉起。
            self._pending_share_gesture = None
            # 重复拉起拦截（Alt+2）：本次运行已拉起过 → 第一次只提醒，需再按一次
            if _manual_reinvoke_guard(self, surl, url):
                return
            _mark_gesture_launch(self, surl)
            self._bump_share_launch(surl)
            # 记下「本轮计数是谁计入的」：worker 里若最终**没有真正发起到客户端**
            # （客户端预检拦下 / 提取码错误 / 链接失效 / 用户取消挑选 / 提交前失败），
            # 要能把这次计数撤回 —— 否则一次失败尝试会被当成「已拉起过」，用户改好
            # 提取码再复制一次还得再按一次 Alt+2 才放行（真机 2026-11-20 22:10）。
            try:
                self._share_launch_bumped_surl = str(surl or "")
            except Exception:
                pass
            self._start_share_invoke(url, code, manual=True)
        except Exception as e:
            self._append_log(f"拉起客户端出错: {e}")

    def _launch_clipboard_share_code(self, url, surl, pwd):
        """A 快路径（Alt+3）：剪贴板同一段文本的链接，取值后走「准备→挑选→提交」。

        取值顺序：小窗码 > 文本自带码 > 收紧历史。仍无码 → 诚实放弃并摆出提取码
        小窗。取到码后**强制打开文件挑选窗**（force_pick=True）。"""
        try:
            self._append_log(
                f"[分享] 剪贴板内已有分享链接，按挑选手势处理: {url}")
            _uk = _share_uk_for_surl(surl)
            code, _src = _effective_share_code(
                self, surl, _uk, pwd, "text" if pwd else "")
            if not code:
                self._append_log(
                    "[分享] 缺少可确认的提取码，已放弃拉起（避免拉错链接）")
                if _share_parent_usable(self):
                    self._share_notify(
                        "分享缺少提取码",
                        f"{url}\n该分享需要提取码：请在右侧小窗填写提取码。")
                else:
                    # 主窗不可用：与 Alt+2 快路径同一口径——诚实三方式文案 + 去重，
                    # 绝不先发一条承诺「右侧小窗」的气泡。
                    _announce_ask_code_hidden(self, url)
                self._share_ask_force_pick = True
                _show_share_code_window(self, surl, url, _uk or None)
                return
            # 手势成功拉到：清掉可能残留的预定任务，避免事后重复拉起（与 Alt+2 一致）。
            self._pending_share_gesture = None
            # C：重复拉起拦截（Alt+3）——与 Alt+2 快路径同口径：本次运行已拉起过该
            # 分享时，第一次只提醒不拉起，30 秒内再按一次 Alt+3 才强制再下载。
            if _manual_reinvoke_guard(self, surl, url, hotkey="Alt+3"):
                return
            _mark_gesture_launch(self, surl)
            _call_start_share_pick(self, url, surl, code, manual=True,
                                   force_pick=True)
        except Exception as e:
            self._append_log(f"按挑选手势下载出错: {e}")

    def _open_recent_share(self):
        """托盘动作：把最近捕获的分享链接交给网盘客户端下载（2.F『拉起』全链路）。

        按压时先就地读剪贴板（A 快路径，零等待）：是 pan.baidu 分享链接就用
        **同一段文本**里的码拉起该链接；否则若当前有分享输入正在解析（B，覆盖
        入队→抓页→解码→记录写入整条链）则登记意图、等解析完成后再拉起；两者
        皆无才回退最近记录（C）。
        走完整分享下载令牌链路后，用 `baiduyunguanjia://evoked-download/…` 唤起
        客户端，由客户端自己完成下载（不下载、不登录、不开网页）。
        链路约 20s（含轮询），必须后台执行，否则会冻住整个界面。"""
        try:
            # 整条 2.F 属实验性功能：全局热键也可能被按下，这里必须再校验一次。
            if not self.state.snapshot().get("experimental_enabled"):
                self._append_log("实验性功能未开启，「用客户端下载分享」不可用")
                return
            # 实验性总开关只是**总闸**；这条链路本身还要「启用百度网盘链路」开着
            # （2026-11-09 用户要求：没开链路时 Alt+2 不应生效）。
            # 2026-11-10：链路门独立成 baidu_link_enabled（此前与「自动拉起」共用
            # baidu_auto_invoke，导致想用手势就必须连"复制即下载"一起打开）。
            # 有效值统一由 config.baidu_link_on 解析（保留旧键回落）。
            if not baidu_link_on(self.state.snapshot()):
                self._append_log(
                    "「百度网盘链路」未开启，Alt+2 已忽略（设置 › 实验性 › 百度网盘链路）")
                return
            # 剪贴板监听总开关关闭：本功能按压时要就地读剪贴板（A 快路径）——
            # 绝不读取，明确提示后放弃（与上面的实验性开关同一「记一行」发声口径）。
            if not self.state.snapshot().get("clipboard_enabled", True):
                self._append_log(
                    "剪贴板监听已关闭，「用客户端下载分享」需要读取剪贴板，已跳过")
                return
            # A. 按压时刻的剪贴板：命中分享链接就从该文本就地解析（零等待）。
            #    绝不把文本再交给 QRMonitor 管线（避免重复抓页/记录/双拉起）。
            _fresh = _clipboard_share_target(self)
            if _fresh:
                self._launch_clipboard_share(*_fresh)
                return
            # B. 有分享输入正在解析（图片/网址/解码/记录写入任一环节）→ 记住手势，
            #    绝不立刻拉起旧记录（正是「拉错上一条」的根因）；解析出链接后由
            #    share_link 事件按 kind 自动补按一次。派发期不重复压回等待。
            if (not getattr(self, "_share_dispatch_pending", False)
                    and _share_input_inflight(self)):
                if self._register_pending_share("share", inflight=True):
                    return
            from .. import baidu_task as bt
            rec = bt.last_share()
            # B：解码期补登记移到 `if not rec` **之外**——拖入网址 / 图片正在解码时，
            # 即便已存在上一条分享记录，也绝不回退到它（与上面的在途分支同一条防线；
            # 拖入网址走的特殊路径曾绕过在途计数，只靠解码期计数兜住）。
            # 无在途输入、不在解码期时返回 False，与原先行为逐字一致。
            # getattr 守卫：既有轻量宿主桩不绑定该增强助手，缺它就按「无此能力」
            # 跳过（与 module 级助手的既有防御口径一致），绝不因这条增强分支抛错。
            _reg = getattr(self, "_register_pending_share", None)
            if callable(_reg) and _reg("share"):
                return
            if not rec:
                self._append_log("还没有记录到百度分享链接（复制一下分享链接即可）")
                return
            # 时效拦截：最近记录也可能是很久以前分享的文件（跨重启依旧在），超时不再
            # 沿用，避免剪贴板无分享链接时误拉陈年旧链接（须重新复制分享链接）。
            if rec and bt.is_share_record_stale(rec, SHARE_RECENT_MAX_AGE_SEC):
                self._append_log(
                    f"[分享] 最近记录的分享链接距今超过 "
                    f"{int(SHARE_RECENT_MAX_AGE_SEC)} 秒，已不再沿用"
                    "（请重新复制分享链接）")
                return
            self._append_log(
                f"[分享] 剪贴板无分享链接，沿用最近记录: {rec.get('url')}")
            # 失效短路：该分享已在本进程被标记失效（抓页/探测/提交任一环节命中）→
            # 零网络请求、**绝不**唤起客户端，直接日志 + 托盘通知。用户手势唤起时
            # 最需要这条：不盯着日志的人也立刻知道链接已失效。
            try:
                dead = bm.share_dead(rec.get("surl") or rec.get("url"))
            except Exception:
                dead = ""
            if dead:
                self._append_log(f"[分享] 该分享链接已失效，已跳过拉起：{dead}")
                self._share_notify("分享链接已失效", f"{rec.get('url')}\n{dead}")
                return
            # 统一取值助手（优先级冻结）：小窗码 > 权威记录码 > 重新取 120s 内最近码。
            # 关键修复：`code_source == "recent"`（抓取时按历史猜的码）不再被黏死——
            # 手势时重新取值，取到更新的剪贴板码就覆盖旧猜测并写回记录（记录自愈），
            # 避免几天前/几分钟前的旧猜测覆盖用户后来复制的正确码。
            _code, _src = _effective_share_code(
                self, rec.get("surl") or rec.get("url"),
                rec.get("share_uk"), rec.get("pwd"), rec.get("code_source"))
            _rec_src = "" if rec.get("code_source") is None else str(rec.get("code_source"))
            _rec_authoritative = (bool((rec.get("pwd") or "").strip())
                                  and _rec_src in ("url", "text", "window",
                                                   "paired", ""))
            # 回写守卫：权威记录码绝不被「recent」猜测覆盖（这正是旧猜测码污染记录
            # 的来源之一）；仅当新值不是猜测、或记录本无权威码时才回写。
            if (_code and _code != (rec.get("pwd") or "").strip()
                    and not (_src == "recent" and _rec_authoritative)):
                rec["pwd"] = _code
                rec["code_source"] = _src
                _srcname = {"window": "小窗中填写", "recent": "最近捕获",
                            "url": "链接自带", "text": "文本内嵌",
                            "paired": "顺序配对"}.get(
                                _src, _src or "未知来源")
                self._append_log(
                    f"分享缺提取码：已按{_srcname}的提取码补上 -> {_code}"
                    f"（来源 {_src or '未知'}）")
            # 补码后仍无提取码：新版分享提取码必填，空码提交必然失败 —— 不再死胡同：
            # 弹/聚焦提取码小窗并保留可操作提示。零网络请求、绝不唤起客户端、也不
            # 累加 d7 拉起计数（否则之后真正成功的那次会被"重复拉起"误挡）。
            if not (rec.get("pwd") or "").strip():
                # D：收紧后仍拿不到「可确认与当前链接同源」的码 → 诚实放弃，绝不
                # 把来源不明的猜测码发给 /share/verify（errno=-9 的根因）。
                self._append_log(
                    "[分享] 缺少可确认的提取码，已放弃拉起（避免拉错链接）")
                if _share_parent_usable(self):
                    self._append_log(
                        "[分享] 该分享缺少提取码，已跳过拉起（请在右侧小窗填写提取码，"
                        "或按 Alt+2 用临时码）")
                    self._share_notify(
                        "分享缺少提取码",
                        f"{rec.get('url')}\n该分享需要提取码：请在右侧小窗填写提取码"
                        f"（或按 Alt+2 用临时码）。")
                else:
                    # 主窗不可用：小窗弹不出来 —— 提示改为诚实文案（唯一发声点）
                    _announce_ask_code_hidden(self, rec.get("url"))
                self._share_ask_force_pick = False
                _show_share_code_window(
                    self, rec.get("surl") or rec.get("url"), rec.get("url"),
                    rec.get("share_uk"))
                return
            # 手势成功拉到：清掉可能残留的预定任务，避免事后重复拉起。
            self._pending_share_gesture = None
            _surl = rec.get("surl") or rec.get("url")
            # 重复拉起拦截（Alt+2）：本次运行已拉起过 → 第一次只提醒，需再按一次
            # 同一手势才真正再下载（旧行为「手动即明确同意、直接再下载」正是误触重下的根因）。
            if _manual_reinvoke_guard(self, _surl, rec.get("url")):
                return
            # 手势时间戳：管线随后再报到同一链接时静默去重（见 _drain 自动分支）。
            _mark_gesture_launch(self, _surl)
            # 手动路径即用户明确同意：直接拉起，同时计数（与自动路径共用 d7 计数）
            self._bump_share_launch(_surl)
            try:
                self._share_launch_bumped_surl = str(_surl or "")
            except Exception:
                pass
            self._start_share_invoke(rec.get("url"), rec.get("pwd") or "", manual=True)
        except Exception as e:
            self._append_log(f"拉起客户端出错: {e}")

    def _on_share_hotkey(self):
        """全局热键：用客户端下载最近分享（等价托盘菜单那项）。"""
        self._open_recent_share()

    def _open_recent_share_with_code(self):
        """托盘动作/热键（Alt+3）：下载最近分享前**始终打开文件挑选窗**。

        与「用客户端打开最近分享」并列，走「准备 → 挑选 → 提交」管线；
        按压时同样先就地读剪贴板（A 快路径）：命中分享链接即按该链接取值，否则在
        有输入解析在途时登记意图等解析完成，最后才回退最近记录。
        取值顺序：小窗码 > 文本自带码/权威记录码（收紧历史）。
        仍无码时**不再死胡同**：弹/聚焦提取码小窗，等用户填完走「本次使用」。
        取到码后一律以 `force_pick=True` 进管线，worker 无条件打开挑选窗。"""
        try:
            # 整条 2.F 属实验性功能：全局热键也可能被按下，这里必须再校验一次。
            if not self.state.snapshot().get("experimental_enabled"):
                self._append_log("实验性功能未开启，「挑选文件下载分享」不可用")
                return
            if not baidu_link_on(self.state.snapshot()):
                self._append_log(
                    "「百度网盘链路」未开启，Alt+3 已忽略（设置 › 实验性 › 百度网盘链路）")
                return
            # 剪贴板监听总开关关闭：本功能按压时要就地读剪贴板（A 快路径）——
            # 绝不读取，明确提示后放弃（与上面的实验性开关同一「记一行」发声口径）。
            if not self.state.snapshot().get("clipboard_enabled", True):
                self._append_log(
                    "剪贴板监听已关闭，「挑选文件下载分享」需要读取剪贴板，已跳过")
                return
            # A. 按压时刻的剪贴板：命中分享链接就从该文本就地解析（零等待）。
            _fresh = _clipboard_share_target(self)
            if _fresh:
                self._launch_clipboard_share_code(*_fresh)
                return
            # B. 有分享输入正在解析 → 记住手势（kind=share_code，绝不与 Alt+2 混用）。
            if (not getattr(self, "_share_dispatch_pending", False)
                    and _share_input_inflight(self)):
                if self._register_pending_share("share_code", inflight=True):
                    return
            from .. import baidu_task as bt
            rec = bt.last_share()
            # B：解码期补登记移到 `if not rec` **之外**——拖入网址 / 图片正在解码时，
            # 即便已存在上一条分享记录，也绝不回退到它（与上面的在途分支同一条防线；
            # 拖入网址走的特殊路径曾绕过在途计数，只靠解码期计数兜住）。
            # 无在途输入、不在解码期时返回 False，与原先行为逐字一致。
            # getattr 守卫：既有轻量宿主桩不绑定该增强助手，缺它就按「无此能力」
            # 跳过（与 module 级助手的既有防御口径一致），绝不因这条增强分支抛错。
            _reg = getattr(self, "_register_pending_share", None)
            if callable(_reg) and _reg("share_code"):
                return
            if not rec:
                self._append_log("还没有记录到百度分享链接（复制一下分享链接即可）")
                return
            # 时效拦截：最近记录也可能是很久以前分享的文件（跨重启依旧在），超时不再
            # 沿用，避免剪贴板无分享链接时误拉陈年旧链接（须重新复制分享链接）。
            if rec and bt.is_share_record_stale(rec, SHARE_RECENT_MAX_AGE_SEC):
                self._append_log(
                    f"[分享] 最近记录的分享链接距今超过 "
                    f"{int(SHARE_RECENT_MAX_AGE_SEC)} 秒，已不再沿用"
                    "（请重新复制分享链接）")
                return
            self._append_log(
                f"[分享] 剪贴板无分享链接，沿用最近记录: {rec.get('url')}")
            # 失效短路：失效链接救不活 → 零网络请求、绝不唤起客户端，日志 + 托盘通知。
            try:
                dead = bm.share_dead(rec.get("surl") or rec.get("url"))
            except Exception:
                dead = ""
            if dead:
                self._append_log(
                    f"[分享] 该分享链接已失效，已跳过：{dead}")
                self._share_notify(
                    "分享链接已失效",
                    f"{rec.get('url')}\n{dead}")
                return
            # 取值顺序（冻结）：小窗码 > 取值助手。
            code, _src = _effective_share_code(
                self, rec.get("surl") or rec.get("url"),
                rec.get("share_uk"), rec.get("pwd"), rec.get("code_source"))
            if not code:
                # 不再死胡同：弹/聚焦提取码小窗，给出可操作提示。
                # D：先诚实标注「没有可确认与当前链接同源的码」。
                self._append_log(
                    "[分享] 缺少可确认的提取码，已放弃拉起（避免拉错链接）")
                if _share_parent_usable(self):
                    self._append_log(
                        "[分享] 该分享需要提取码：请在右侧小窗填写"
                        "（或按 Alt+2 用临时码）")
                    self._share_notify(
                        "分享缺少提取码",
                        f"{rec.get('url')}\n该分享需要提取码：请在右侧小窗填写提取码"
                        f"（或按 Alt+2 用临时码）。")
                else:
                    # 主窗不可用：小窗弹不出来 —— 提示改为诚实文案（唯一发声点）
                    _announce_ask_code_hidden(self, rec.get("url"))
                self._share_ask_force_pick = True
                _show_share_code_window(
                    self, rec.get("surl") or rec.get("url"), rec.get("url"),
                    rec.get("share_uk"))
                return
            # 手势成功拉到：清掉可能残留的预定任务，避免事后重复拉起（与 Alt+2 一致）。
            self._pending_share_gesture = None
            _rec_surl = rec.get("surl") or rec.get("url")
            # C：重复拉起拦截（Alt+3）——「沿用最近记录」这一路此前完全没有这层，
            # 于是按了手势就再次拉起上一条旧分享（本次运行已拉过也不拦）。与 Alt+2
            # 的沿用记录路径同口径：第一次只提醒，30 秒内再按一次 Alt+3 才强制再下载。
            if _manual_reinvoke_guard(self, _rec_surl, rec.get("url"),
                                      hotkey="Alt+3"):
                return
            _mark_gesture_launch(self, _rec_surl)
            # 计数已移入 _start_share_pick：手动路径同样计入（明确同意）。
            # Alt+3 = 挑选手势：强制进管线打开文件挑选窗（force_pick=True）。
            _call_start_share_pick(self, rec.get("url"), rec.get("surl"), code,
                                   manual=True, force_pick=True)
        except Exception as e:
            self._append_log(f"按挑选手势下载出错: {e}")

    def _on_share_code_hotkey(self):
        """全局热键：下载最近分享前始终打开文件挑选窗（等价托盘菜单那项）。"""
        self._open_recent_share_with_code()

    def _share_gate_blocked(self, manual, where=""):
        """后台线程预检：百度网盘客户端未在运行时，立即中断本次分享下载。

        只读检查 `baidu_share.client_ready()`（`tasklist` 进程检查约数百毫秒，**只能在
        后台线程**调用）；不碰任何 Qt 控件，日志走线程安全的 `self.hub.log`，托盘提醒
        走 `_share_notify`（hub 队列）。客户端未运行 → 记日志 + 提醒后返回 True，调用方
        据此直接结束，后续网络请求与弹窗一概不再发生。预检自身任何异常都按「放行」
        处理（返回 False），绝不因预检逻辑打断流程——提交时 `commit_download` 内
        仍有最终安全网兜底。"""
        try:
            from .. import baidu_share as bs
            if bs.client_ready():
                return False
        except Exception as e:
            tag = ("手动" if manual else "自动") + (f"·{where}" if where else "")
            self.hub.log(f"[分享] 客户端预检异常（{tag}），继续按原流程尝试: {e}")
            return False
        self.hub.log("[分享] 客户端未在运行，已中断本次分享下载（先打开百度网盘客户端再重试）")
        self._share_notify(
            "分享下载已中断",
            "百度网盘客户端未在运行，已中断本次分享下载：客户端未运行时拉起会进入"
            "未登录态、可能需重新登录。请先打开客户端后重试。")
        return True

    def _start_share_invoke(self, url, pwd, manual=False):
        """统一的分享拉起入口：**手动**意图忙时排队（由 `_drain` 在忙标志释放后按序
        补执行，绝不丢弃本次按压），自动意图忙时**排队**（其间插入几秒抖动，见
        `_pop_due_auto_share_intent`）；不忙则起后台 daemon 线程
        （不阻塞界面）。

        `invoke_download` 的复核轮询最多约 4.5s，但**绝不能**在 UI 线程调用。
        忙标志带看门狗：超过 SHARE_INVOKE_BUSY_MAX_SEC 仍未复位（worker 卡死）
        则强制复位并记一行，避免后续手势被永久挡住。"""
        if self._share_invoke_busy and _share_invoke_busy_stale(self):
            self._share_invoke_busy = False
            self._append_log(
                f"[分享] 上一个拉起已超时（>{SHARE_INVOKE_BUSY_MAX_SEC}s），已强制复位")
        if self._share_invoke_busy:
            if manual:
                # 手动意图绝不丢弃：排进队列，忙标志释放后由 _drain 按序补执行
                # （旧行为是记一行「请稍候」后直接丢弃，本次按压永久丢失）。
                _queue_share_intent(self, {
                    "kind": "invoke", "tag": "share", "url": url, "surl": url,
                    "pwd": pwd, "manual": True, "item": None,
                    "force_pick": False, "at": time.time()})
                return
            # 自动意图（复制链接即拉起）忙时也排队，不再丢弃；间隔抖动见
            # _pop_due_auto_share_intent。排队失败（超限/异常）回落老行为。
            if _queue_auto_share_intent(self, {
                    "kind": "invoke", "tag": "auto", "url": url, "surl": url,
                    "pwd": pwd, "item": None, "force_pick": False}):
                return
            self._append_log("[分享] 上一个拉起尚未结束，已跳过")
            return
        if (not manual
                and not getattr(self, "_auto_share_replaying", False)
                and _auto_share_queue_len(self) > 0):
            # 不忙、但已有自动排队：保持先来后到，后到者同样排队（否则抖动白设）
            if _queue_auto_share_intent(self, {
                    "kind": "invoke", "tag": "auto", "url": url, "surl": url,
                    "pwd": pwd, "item": None, "force_pick": False}):
                return
        self._share_invoke_busy = True
        try:
            self._share_invoke_started_ts = time.time()
        except Exception:
            pass
        # 看门狗提速：真实拉起已开始，让随后 30s 内即使空闲也按 active 间隔轮询，
        # 客户端接单的新任务能更快被读到（失败静默，绝不影响拉起本身）。位置在
        # 忙检查通过之后、线程启动之前：被忙标志跳过的请求不该提速，提速窗口也要
        # 覆盖整条链路的复核期。导入沿用文件内既有的 `from .. import …` 局部风格。
        try:
            from .. import baidu_watch
            baidu_watch.boost_interval(30)
        except Exception:
            pass
        threading.Thread(target=self._invoke_share_worker,
                         args=(url, pwd, manual), daemon=True).start()

    def _invoke_share_worker(self, url, pwd, manual):
        """后台线程：跑完整拉起链路（唤醒一发出即通知，复核轮询最多约 4.5s）。

        线程内**不碰 UI**：日志走线程安全的 `self.hub.log`，托盘提示走 `hub.q`
        队列（由 `_drain()` 在主线程消费）。异常一律吞掉，忙标志在 finally 复位。"""
        try:
            if self._share_gate_blocked(manual, where="拉起客户端"):
                # 预检拦下＝本次没有发出任何唤醒：撤回调用方已同步计入的 d7 计数，
                # 免得之后真拉起时被误判「已拉起过」而逼用户再按一次确认。
                _revoke = getattr(self, "_revoke_share_launch", None)
                if callable(_revoke):
                    _revoke(url)
                return
            self.hub.log(f"[分享] {'手动' if manual else '自动'}拉起客户端下载…: {url}")
            from .. import baidu_task as bt
            from .. import baidu_share as bs
            # 唤醒即通知：链路一发出唤醒就告知「已请求客户端下载」，不等复核轮询。
            # 一次性守卫保证最多触发一次（on_wake 本就被链路只回调一次，这里再兜一层，
            # 避免将来链路变化导致重复通知）。
            fired = {"done": False}

            def on_wake(detail):
                if fired["done"]:
                    return
                fired["done"] = True
                try:
                    self.hub.log(f"[分享] 已请求客户端下载（{detail}）")
                    _share_notify_via(self, "用客户端下载分享", str(url))
                except Exception:
                    pass

            ok, detail = bt.invoke_download(
                url, pwd=pwd, on_wake=on_wake,
                captcha_hook=getattr(self, "_on_baidu_vcode_event", None),
                captcha_manual=getattr(self, "_ask_vcode_manual", None))
            if ok:
                # 通知已在唤醒那一刻发出，这里只补一行链路完成日志（不再重复通知）。
                self.hub.log(f"[分享] 链路完成: {detail}")
                # 已确认唤起客户端：该分享的缺码小窗任务完成，转交 Qt 线程关闭。
                _notify_share_used(self, url=url)
            else:
                self.hub.log(f"[分享] 拉起失败: {detail}")
                # 失效判定优先：标记 + 「已失效」通知（用户手势后不该一片安静）。
                try:
                    dead = bm.is_dead_share_reason(detail)
                except Exception:
                    dead = False
                if dead:
                    try:
                        bm.mark_share_dead(url, detail)
                    except Exception:
                        pass
                    self._share_notify("分享链接已失效", f"{url}\n{detail}")
                else:
                    # 失败分流顺序：唤醒后校验失败（对已发通知的纠正）→ 缺码（空码
                    # 闸门）→ 手动失败兜底。两个判定助手都在 baidu_share（bt 未转发），
                    # 故直接引用本地已导入的 bs；异常一律按「否」处理。
                    try:
                        check_failed = str(detail or "").startswith(bs.CHECK_FAIL_PREFIX)
                    except Exception:
                        check_failed = False
                    try:
                        need_code = bs.is_need_code_reason(detail)
                    except Exception:
                        need_code = False
                    if check_failed:
                        # 唤醒已发出、通知已发，但客户端未确认接单：补一条纠正通知。
                        # 无论手动/自动都发——它是对已发通知的纠正，不是新的噪音。
                        self._share_notify(
                            "拉起后校验失败",
                            f"{url}\n{detail}\n（客户端未确认接单，可在看板确认）")
                    elif need_code:
                        # 空码闸门：不是"拉起失败"，而是"缺提取码"——给可操作的提示。
                        self._share_notify(
                            "分享缺少提取码",
                            f"{url}\n该分享需要提取码：把「链接 + 提取码」整段复制到剪贴板后"
                            f"再试。")
                    elif manual:
                        # 用户明确按了手势却毫无反馈是最糟的体验：手动失败必须通知。
                        # 自动路径（manual=False）保持只有日志，避免噪音。
                        try:
                            net_timeout = bs.is_network_timeout_reason(detail)
                        except Exception:
                            net_timeout = False
                        if net_timeout:
                            # 偶发网络超时/连接失败：链接本身没坏，给可操作的友好提示
                            # （区别于「链接失效」「缺提取码」等确定性失败）。**不重试**——
                            # 分享链路维持「一次失败即停」的防反爬口径，只把文案说清楚。
                            self.hub.log("[分享] 疑似偶发网络超时（非死链/非缺码），稍后重试即可")
                            self._share_notify(
                                "分享网络超时",
                                f"{url}\n网络一时没连上百度（链接本身没问题）。"
                                f"稍等几秒再按一次即可；提取码已记住。")
                        else:
                            self._share_notify("分享拉起失败", f"{url}\n{detail}")
        except Exception as e:
            self.hub.log(f"[分享] 拉取出错: {e}")
        finally:
            # 全程没发出过唤醒（预检拦下 / 拉起失败）→ 撤回本轮「已拉起」计数：
            # 只有调用方确实为**这个 surl** 计入过（`_share_launch_bumped_surl`）
            # 才动手，避免误伤同一分享此前真正成功的拉起。没发出唤醒就谈不上
            # 重复下载，用户改好提取码重新复制后应直接生效，不必再按一次 Alt+2。
            try:
                # 本入口只拿到 url：本轮计入的 surl 记在 `_share_launch_bumped_surl`，
                # 并用「surl 出现在 url 里」确认它确实属于本次拉起（防陈旧标记误撤）。
                _mk = str(getattr(self, "_share_launch_bumped_surl", "") or "")
                if not fired["done"] and _mk and _mk in str(url or ""):
                    self._share_launch_bumped_surl = ""
                    _rev = getattr(self, "_revoke_share_launch", None)
                    if callable(_rev):
                        _rev(url, _mk, "拉起失败，未发出唤醒")
            except Exception:
                pass
            self._share_invoke_busy = False

    # ---------- d3：分享「准备 →（可选）挑选 → 提交」管线 ----------
    def _start_share_pick(self, url, surl, pwd, manual=False, item=None,
                          force_pick=False):
        """统一的分享管线入口：**手动**意图忙时排队（由 `_drain` 在忙标志释放后按序
        补执行，`force_pick` 原样保留），自动意图忙时同样排队（两条自动拉起之间
        插几秒抖动）；不忙则起后台 daemon 线程
        （不阻塞界面）。

        `prepare_share` / `commit_download` / `list_share_dir` 均含网络 IO，**绝不能**
        在 UI 线程调用。与旧的 `_start_share_invoke` 共用同一个忙标志：同一时刻只允许
        一个分享管线。`item` 仅用于空提取码探测：确认需要提取码时把它回传给 Qt 线程弹
        询问面板（不传则询问面板按未知分享者处理）。

        `force_pick=True`（Alt+3 挑选手势）：worker 无条件打开文件挑选窗（旧版的
        按分享者「需挑选」标记与全局挑选开关已随该功能一并退场，无需再判断）。

        d7 计数在**忙检查通过之后**才计入（被忙标志跳过的自动启动不计；手动意图排队后
        在补执行通过忙检查时才计入一次），询问路径最终也汇入本入口，故同样计入一次。
        忙标志带看门狗：超过 SHARE_INVOKE_BUSY_MAX_SEC 仍未复位（worker 卡死）
        则强制复位并记一行，避免后续手势被永久挡住。"""
        if self._share_invoke_busy and _share_invoke_busy_stale(self):
            self._share_invoke_busy = False
            self._append_log(
                f"[分享] 上一个拉起已超时（>{SHARE_INVOKE_BUSY_MAX_SEC}s），已强制复位")
        if self._share_invoke_busy:
            if manual:
                # 手动意图绝不丢弃：排进队列，忙标志释放后由 _drain 按序补执行
                # （force_pick 原样保留，重放仍按挑选手势打开挑选窗）。
                _queue_share_intent(self, {
                    "kind": "pick", "tag": "share_code", "url": url,
                    "surl": surl, "pwd": pwd, "manual": True, "item": item,
                    "force_pick": force_pick, "at": time.time()})
                return
            # 自动意图忙时也排队（真机 2026-11-18 10:22:38：连点复制两条链接，
            # 第二条被旧行为直接丢弃）。item/force_pick 原样保留，重放口径一致。
            if _queue_auto_share_intent(self, {
                    "kind": "pick", "tag": "auto", "url": url, "surl": surl,
                    "pwd": pwd, "item": item, "force_pick": force_pick}):
                return
            self._append_log("[分享] 上一个拉起尚未结束，已跳过")
            return
        if (not manual
                and not getattr(self, "_auto_share_replaying", False)
                and _auto_share_queue_len(self) > 0):
            # 不忙、但已有自动排队：保持先来后到（抖动窗口内后到的链接不许插队）
            if _queue_auto_share_intent(self, {
                    "kind": "pick", "tag": "auto", "url": url, "surl": surl,
                    "pwd": pwd, "item": item, "force_pick": force_pick}):
                return
        # 小窗统一取值：属于该分享的小窗里若有校验通过的码，覆盖本次 pwd（覆盖
        # Alt+3 / 询问 / 自动三条路）。此处**只**读小窗，不重算 recent——自动路径的
        # 码由调用方决定，绝不在此改口径。
        try:
            _w_uk = ""
            try:
                _w_uk = (item or {}).get("share_uk") or ""
            except Exception:
                _w_uk = ""
            # Alt 路径 item=None：与 `_effective_share_code`（用 rec.share_uk）同口径，
            # 补取记录里的 share_uk，让「同 surl **或** 同 share_uk 即视为同窗」全部
            # 由 `_share_code_in_window` 一处判定，不再出现两套归属判据。
            if not _w_uk:
                try:
                    from .. import baidu_task as _bt
                    _w_uk = (_bt.last_share() or {}).get("share_uk") or ""
                except Exception:
                    _w_uk = ""
            _wcode, _ = _share_code_in_window(self, surl, _w_uk)
            if _wcode:
                pwd = _wcode
        except Exception:
            pass
        # 一次性提醒（本进程内只发一次；手动路径绝不提醒）：自动链路不携带浏览器
        # 登录态，客户端未运行时被唤起会进入未登录状态、可能被迫重新登录。
        if not manual and not self._share_nologin_warned:
            self._share_nologin_warned = True
            self.hub.log(
                "[分享] 实验性自动拉起不携带登录态：若客户端未运行可能需重新登录")
            try:
                _share_notify_via(
                    self, "实验性自动拉起",
                    "实验性自动拉起不携带登录态：若客户端未运行可能需重新登录")
            except Exception:
                pass
        self._share_invoke_busy = True
        try:
            self._share_invoke_started_ts = time.time()
        except Exception:
            pass
        self._bump_share_launch(surl)
        # 记下「本轮计数是谁计入的」：worker 里若最终**没有真正发起到客户端**，
        # 要把这次计数撤回（详见 _pick_share_worker 的 _revoke_once）。
        try:
            self._share_launch_bumped_surl = str(surl or "")
        except Exception:
            pass
        threading.Thread(target=self._pick_share_worker,
                         args=(url, surl, pwd, manual, item, force_pick),
                         daemon=True).start()

    def _pick_share_worker(self, url, surl, pwd, manual, item=None,
                           force_pick=False):
        """后台线程：跑「准备 →（可选）挑选 → 提交」管线（网络 IO，绝不阻塞界面）。

        线程内**不碰 UI**：日志走线程安全的 `self.hub.log`，托盘提示与挑选窗/询问窗
        请求都走 `hub.q`（由 `_drain()` 在 Qt 线程消费/构造）。需要挑选时本线程阻塞
        等待用户在 Qt 线程做出的选择。空提取码时先探测该分享是否根本不需要提取码，
        确需提取码才把「询问」请求投回 Qt 线程。异常一律吞掉，忙标志在 finally 复位。

        `force_pick=True`：无条件打开挑选窗（Alt+3 挑选手势）。"""
        # 唤醒是否真的发出去了（on_wake 只回调一次）；没发出 = 本次没有真正拉起。
        fired = {"done": False}
        # 撤回只做一次（预检分支与 finally 都可能触发）。
        _revoked = {"done": False}

        def _revoke_once(reason=""):
            """本次没真正发起到客户端 → 撤回「已拉起」计数（下次无需再按一次）。

            只撤回**本轮**计入的那一次（`_share_launch_bumped_surl` 对得上才动手），
            避免误伤同一分享此前真正成功的拉起。绝不抛异常。"""
            if _revoked["done"]:
                return
            _revoked["done"] = True
            try:
                if str(getattr(self, "_share_launch_bumped_surl", "")) != str(surl or ""):
                    return
                self._share_launch_bumped_surl = ""
            except Exception:
                return
            _rev = getattr(self, "_revoke_share_launch", None)
            if callable(_rev):
                try:
                    _rev(url, surl, reason)
                except Exception:
                    pass

        try:
            if self._share_gate_blocked(manual, where="准备管线"):
                # 与 _invoke_share_worker 同一口径：预检拦下＝什么都没拉起，
                # 撤回本次计数（本入口已在起线程前同步计入）。
                _revoke_once("客户端未运行")
                return
            from .. import baidu_share as bs
            # 唤醒即通知：与 `_invoke_share_worker` 同一策略——链路一发出唤醒就
            # 告知「已请求客户端下载」，不等复核轮询。通知标题/正文与原先成功分支
            # 保持逐字一致，只把时机提前；一次性守卫保证最多触发一次。
            def on_wake(detail):
                if fired["done"]:
                    return
                fired["done"] = True
                try:
                    self.hub.log(f"[分享] 提交成功: 已请求客户端下载（{detail}）")
                    _share_notify_via(self, "分享下载", str(url))
                    # 提交成功（已请求客户端下载）：该分享的小窗任务完成。
                    _notify_share_used(self, surl=surl, url=url)
                except Exception:
                    pass

            if not pwd:
                # 空提取码：先在后台线程探测是否根本不需要提取码（网络 IO）。
                self.hub.log(f"[分享] 自动探测分享是否需要提取码…: {url}")
                ok, prep = bs.prepare_share(url, "")
                if not ok:
                    # 失效分流：探测失败若是「链接已失效」，问提取码毫无意义 →
                    # 标记 + 通知 + 直接结束，绝不投递 share_ask 去询问提取码。
                    try:
                        dead = bm.is_dead_share_reason(prep)
                    except Exception:
                        dead = False
                    if dead:
                        self.hub.log(f"[分享] {prep}")
                        try:
                            bm.mark_share_dead(surl, prep)
                        except Exception:
                            pass      # 标记失败绝不影响本次分流
                        self._share_notify("分享链接已失效", f"{url}\n{prep}")
                        return
                    self.hub.log("[分享] 该分享需要提取码，改为询问用户")
                    try:
                        self.hub.q.put({"type": "share_ask", "item": item or {},
                                        "url": url, "surl": surl})
                    except Exception as e:
                        self.hub.log(f"[分享] 无法请求提取码询问: {e}")
                    return
                self.hub.log("[分享] 该分享无需提取码，继续下载")
            else:
                self.hub.log(f"[分享] {'手动' if manual else '自动'}准备分享下载…: {url}")
                ok, prep = bs.prepare_share(url, pwd)
                if not ok:
                    # 失效链接即便带了提取码也失败：标记后以「分享链接已失效」通知，
                    # 与普通「准备失败」区分开（用户一眼知道不是码的问题）。
                    try:
                        dead = bm.is_dead_share_reason(prep)
                    except Exception:
                        dead = False
                    if dead:
                        self.hub.log(f"[分享] {prep}")
                        try:
                            bm.mark_share_dead(surl, prep)
                        except Exception:
                            pass
                        self._share_notify("分享链接已失效", f"{url}\n{prep}")
                        return
                    self.hub.log(f"[分享] 准备失败: {prep}")
                    self._share_notify("分享下载失败", f"{url}\n{prep}")
                    return
            prep_ts = time.time()
            if force_pick:
                # 挑选手势（Alt+3）：把 prep 交给 Qt 线程弹挑选窗，阻塞等待用户选择。
                req = {"type": "share_pick", "prep": prep, "url": url,
                       "pwd": pwd, "surl": surl, "ts": prep_ts,
                       "event": threading.Event(), "pairs": None,
                       "cancelled": True, "answered": False}
                self.hub.log("[分享] 打开文件挑选窗，等待用户选择…")
                try:
                    self.hub.q.put(req)
                except Exception as e:
                    self.hub.log(f"[分享] 无法请求挑选窗: {e}")
                    return
                req["event"].wait(SHARE_PICK_WAIT_SEC)
                if req.get("cancelled"):
                    self.hub.log("[分享] 未选择任何文件，已取消本次下载")
                    return
                pairs = req.get("pairs") or []
                # 陈旧检测：挑选可能耗时很久，sekey 寿命未知 → 提交前重新 prepare，
                # 并按 fs_id 把选择重映射到新 prep 的条目上。
                try:
                    if time.time() - prep_ts > SHARE_PREP_STALE_SEC:
                        self.hub.log("[分享] 挑选耗时较长，提交前重新准备分享…")
                        ok2, prep = bs.prepare_share(url, pwd)
                        if not ok2:
                            self.hub.log(f"[分享] 重新准备失败: {prep}")
                            self._share_notify("分享下载失败", f"{url}\n{prep}")
                            return
                        pairs = self._remap_share_pairs(pairs, prep)
                        if not pairs:
                            self.hub.log(
                                "[分享] 重新准备后已选文件全部失效，已取消本次下载")
                            self._share_notify(
                                "分享下载失败",
                                f"{url}\n重新准备后已选文件全部失效，已取消")
                            return
                except Exception as e:
                    self.hub.log(f"[分享] 重新准备出错: {e}")
                    return
                ok3, detail = bs.commit_download(
                    prep, pairs=pairs, on_wake=on_wake,
                    captcha_hook=getattr(self, "_on_baidu_vcode_event", None),
                    captcha_manual=getattr(self, "_ask_vcode_manual", None))
            else:
                ok3, detail = bs.commit_download(
                    prep, None, on_wake=on_wake,
                    captcha_hook=getattr(self, "_on_baidu_vcode_event", None),
                    captcha_manual=getattr(self, "_ask_vcode_manual", None))
            if ok3:
                # 通知已在唤醒那一刻发出，这里只补一行链路完成日志（不再重复通知）；
                # 子集选择相关的既有日志信息一律保留。
                self.hub.log(f"[分享] 链路完成: {detail}")
                # 确认完成：关闭同分享小窗（on_wake 已投过一次，重复投递为幂等空操作）。
                _notify_share_used(self, surl=surl, url=url)
            else:
                self.hub.log(f"[分享] 提交失败: {detail}")
                self._share_notify("分享下载失败", f"{url}\n{detail}")
        except Exception as e:
            self.hub.log(f"[分享] 准备出错: {e}")
        finally:
            # 全程没发出过唤醒（预检拦下 / 提取码错误 / 链接失效 / 用户取消挑选 /
            # 准备阶段异常）→ 收回本次「已拉起」计数：这不是一次真正的拉起，
            # 用户改好提取码重新复制后应直接生效，不必再按一次 Alt+2。
            if not fired["done"]:
                _revoke_once("准备阶段未完成（提取码/链接/客户端）")
            self._share_invoke_busy = False

    def _share_notify(self, title, msg):
        """托盘气泡（线程安全）：走 `hub.notify`（受通知总开关/分组开关过滤），
        由 `_drain()` 在 Qt 线程消费；轻量宿主无 notify 时回退直接投队列。
        回退同样受 `notify_enabled` + `NOTIFY_KEYS` 门控，避免绕过开关刷气泡。"""
        try:
            self.hub.notify(title, msg)
            return
        except Exception:
            pass
        if not _notify_fallback_allowed(self.hub, title):
            return
        try:
            self.hub.q.put({"type": "notify", "title": title, "msg": msg})
        except Exception:
            pass

    # ---------- 百度分享图形验证码（vcode）：事件通知 + 手动输入兜底 ----------
    def _on_baidu_vcode_event(self, ev):
        """百度验证码事件（worker 线程）：一律记日志；调试开关开启时再弹托盘通知。

        事件来自 share.commit_download 的重试循环（kind: skip/try/manual）。
        用户明确要求**即使自动成功也必须通知**（观察成功率），故通知门控只看
        `vcode_debug_notify` 一个键；日志则无条件记录。绝不抛异常。"""
        try:
            if not isinstance(ev, dict):
                return
            kind = str(ev.get("kind") or "")
            try:
                attempt = int(ev.get("attempt") or 0)
            except Exception:
                attempt = 0
            text = str(ev.get("text") or "")
            try:
                conf = float(ev.get("confidence") or 0.0)
            except Exception:
                conf = 0.0
            msg = None
            if kind == "skip":
                reason = str(ev.get("reason") or "")
                if reason == "ambiguous":
                    try:
                        from ..baidu import captcha as _bdc
                        amb = "/".join(_bdc.ambiguous_chars(text)) or "?"
                    except Exception:
                        amb = "?"
                    msg = (f"百度验证码 第{attempt}次：跳过"
                           f"（字符易混 {amb}，不硬猜），换一张")
                elif reason == "no_ocr":
                    msg = (f"百度验证码 第{attempt}次：跳过"
                           f"（OCR 不可用/识别失败），换一张")
                else:
                    msg = f"百度验证码 第{attempt}次：跳过（取图失败），换一张"
            elif kind == "try":
                if ev.get("ok"):
                    msg = (f"百度验证码 第{attempt}次：识别 {text}"
                           f"（置信度 {conf:.2f}）→ 通过")
                else:
                    msg = (f"百度验证码 第{attempt}次：识别 {text}"
                           f"（置信度 {conf:.2f}）→ 识别错误，换一张")
            elif kind == "manual":
                if ev.get("cancelled"):
                    msg = "百度验证码 手动输入：已取消"
                elif ev.get("ok"):
                    msg = "百度验证码 手动输入：通过"
                else:
                    msg = "百度验证码 手动输入：仍未通过"
            if not msg:
                return
            self.hub.log(f"[分享] {msg}")
            try:
                debug_on = bool((self.state.snapshot() or {}).get(
                    "vcode_debug_notify", False))
            except Exception:
                debug_on = False
            if debug_on:
                self._share_notify("百度验证码", msg)
        except Exception:
            pass

    def _ask_vcode_manual(self, img, attempt):
        """worker 线程：把验证码图投回 Qt 线程弹输入窗，阻塞等待结果。

        与文件挑选窗同一套「hub.q 请求 + threading.Event 等待」模式：worker
        绝不碰 Qt 控件。返回用户输入的 4 位文本 / ""（换一张）/ None（取消
        或超时）。绝不抛异常。"""
        try:
            req = {"type": "share_vcode", "img": bytes(img or b""),
                   "attempt": int(attempt or 1),
                   "event": threading.Event(), "result": None}
            self.hub.q.put(req)
            req["event"].wait(SHARE_VCODE_WAIT_SEC)
            r = req.get("result")
            return r if isinstance(r, str) else None
        except Exception:
            return None

    def _show_share_vcode(self, req):
        """Qt 线程：弹验证码输入窗并把结果回写给等待中的 worker（绝不遗漏 set）。"""
        try:
            from .vcode_dialog import ask_vcode
            req["result"] = ask_vcode(self, req.get("img") or b"",
                                      req.get("attempt") or 1, refetch=None)
        except Exception:
            req["result"] = None
        finally:
            try:
                req["event"].set()
            except Exception:
                pass

    def _show_share_pick(self, req):
        """Qt 线程：按 worker 准备好的 prep 弹出文件挑选窗（惰性导入）。

        `on_expand` 交给挑选窗按需调用（由挑选窗自行后台执行），`on_commit` 回传用户
        选择并唤醒等待中的 worker；真正的提交仍在 worker 线程完成。隐藏到托盘时绝不
        弹窗（非置顶窗弹在托盘里没有意义，且会把 worker 卡满等待），直接按取消唤醒并
        投递一条托盘提示。挑选组件缺失时退化为整包提交，不让用户干等、也不改变既有
        行为。`finished`（接受/取消/×/Esc 都会触发）兜底唤醒，避免用户关闭挑选窗后
        worker 一直阻塞。"""
        # 精简模式：挑选也必须在**本窗内**完成（规格 D2：不弹任何子窗）。把 req 直接交给
        # 小窗的 PICK 页，并绕开下面「主窗不可见就取消」的分支——小窗开着时主窗本就是隐藏的。
        _cw = getattr(self, "_compact_window", None)
        if _cw is not None and self.is_compact():
            try:
                _cw.enter_pick(req)
            except Exception as e:
                try:
                    self._abort_share_pick(req, f"精简窗挑选页打开失败: {e}")
                except Exception:
                    pass
            return
        if not self.isVisible():
            self._abort_share_pick(req, "需要你选择文件：请打开主界面后重试")
            self._share_notify("分享需要选择文件",
                               "该分享需要你选择文件，请打开主界面后重试。\n"
                               + str(req.get("url") or ""))
            return
        try:
            from .. import baidu_share as bs
            from .share_files import ShareFilesDialog
        except Exception:
            self.hub.log("[分享] 缺少文件挑选组件，改为整包提交")
            req["pairs"] = None
            req["cancelled"] = False
            self._wake_share_pick(req)
            return
        prep = req.get("prep") or {}
        entries = prep.get("entries") or []
        try:
            dlg = ShareFilesDialog(
                self, entries,
                (lambda path: bs.list_share_dir(prep, path)),
                (lambda pairs: self._on_share_pick_commit(req, pairs)),
                title="选择要下载的文件",
                subtitle=req.get("url") or "")
        except TypeError:
            # 兼容旧签名（无 title/subtitle 关键字）
            try:
                dlg = ShareFilesDialog(
                    self, entries,
                    (lambda path: bs.list_share_dir(prep, path)),
                    (lambda pairs: self._on_share_pick_commit(req, pairs)))
            except Exception as e:
                self._abort_share_pick(req, f"挑选窗创建失败: {e}")
                return
        except Exception as e:
            self._abort_share_pick(req, f"挑选窗创建失败: {e}")
            return
        self._share_pick_dlg = dlg
        try:
            # QDialog.finished 覆盖「下载选中 / 取消 / × / Esc」所有关闭方式；
            # 未提交就关闭时按取消唤醒 worker，已提交时只做收尾、不覆盖选择。
            dlg.finished.connect(lambda _code, r=req: self._on_share_pick_closed(r))
        except Exception:
            pass
        try:
            dlg.show()
        except Exception:
            self._share_pick_dlg = None
            self._abort_share_pick(req, "挑选窗无法显示")

    def _on_share_pick_commit(self, req, pairs):
        """挑选窗提交回调（Qt 线程）：记录选择并唤醒 worker（提交仍在 worker 线程）。"""
        self._share_pick_dlg = None
        try:
            req["answered"] = True
            req["pairs"] = list(pairs or [])
            req["cancelled"] = not req["pairs"]
        except Exception:
            req["answered"] = True
            req["pairs"] = None
            req["cancelled"] = True
        self._wake_share_pick(req)

    def _abort_share_pick(self, req, reason):
        """挑选窗不可用：记一行日志并唤醒 worker 按「取消」处理。"""
        try:
            self.hub.log(f"[分享] {reason}")
        except Exception:
            pass
        try:
            req["answered"] = True
        except Exception:
            pass
        req["pairs"] = None
        req["cancelled"] = True
        self._wake_share_pick(req)

    def _wake_share_pick(self, req):
        """唤醒等待挑选结果的 worker（只对 threading.Event 置位，异常一律吞掉）。"""
        ev = req.get("event")
        if ev is not None:
            try:
                ev.set()
            except Exception:
                pass

    def _on_share_pick_closed(self, req):
        """挑选窗关闭（QDialog.finished）：未提交时按取消唤醒 worker。

        finished 覆盖「下载选中 / 取消 / × / Esc」全部关闭方式。用户未点「下载选中」
        就关闭时 worker 仍在等待，必须按取消唤醒，否则会把忙标志占满整个等待窗口；
        已提交（req["answered"]，由提交回调置位并已清空面板指针）时只返回，绝不覆盖
        已提交的选择、也不在真实提交之后再动面板指针。"""
        try:
            if req.get("answered"):
                return
            self._share_pick_dlg = None
            self._abort_share_pick(req, "挑选窗已关闭")
        except Exception:
            pass

    def _remap_share_pairs(self, pairs, prep):
        """把挑选结果 (fs_id, path) 按 fs_id 重映射到新 prep 的根清单条目上。

        重新 prepare 后根层条目的 path 可能变化；根清单里查不到 fs_id 的选择
        （含无法核实是否仍存在的嵌套条目）一律**丢弃**并计数，避免提交已消失的
        条目。全部被丢弃时返回空列表，由调用方中止本次下载。记一行日志说明丢弃
        了多少个。"""
        try:
            index = {}
            for e in (prep.get("entries") or []):
                if isinstance(e, dict) and e.get("fs_id") is not None:
                    index[str(e.get("fs_id"))] = e.get("path")
            out = []
            dropped = 0
            for it in (pairs or []):
                try:
                    fid, pth = it[0], it[1]
                except Exception:
                    dropped += 1
                    continue
                new_path = index.get(str(fid))
                if new_path:
                    out.append((fid, new_path))
                else:
                    dropped += 1
            if dropped:
                self.hub.log(f"[分享] 重新准备后有 {dropped} 个已选条目未在根清单中，"
                             f"已丢弃")
            return out
        except Exception:
            return pairs

    # ---------- d3：空提取码处理（弹/聚焦提取码小窗） ----------
    def _share_ask_code(self, item, url, surl):
        """空提取码处理（Qt 线程）：弹/聚焦顶层提取码小窗（主窗隐藏时同样弹）。

        额外用浏览器打开分享页做「探针」，方便用户查看；已在弹小窗（或复用）时不再
        重复开浏览器。主窗隐藏在托盘时额外补一条托盘气泡：新小窗会弹出来，气泡仅
        作补充提醒。任何异常都不向外抛。"""
        try:
            share_uk = item.get("share_uk")
            visible = True
            try:
                visible = bool(self.isVisible())
            except Exception:
                visible = True
            if not visible:
                # 小窗弹不出来：以本处为唯一发声点（诚实文案：打开主界面后才能弹，
                # 不再谎称「已在提取码小窗等待填写」）；兜底提示看到标记会静默。
                _announce_ask_code_hidden(self, url)
            self._share_ask_force_pick = False
            _show_share_code_window(self, surl, url, share_uk,
                                    open_browser=True)
        except Exception as e:
            self._append_log(f"[分享] 处理缺少提取码的分享出错: {e}")

    def _on_share_code_decision(self, kind, code, url, surl, share_uk):
        """提取码询问回调（Qt 线程）：once=全部下载；pick=先挑文件再下载；ignore=忽略。"""
        try:
            self._share_ask_dlg = None
            if kind == "ignore" or not code:
                self._append_log(f"[分享] 已忽略缺少提取码的分享: {surl}")
                return
            # manual=True：本回调只由小窗按钮触发，用户明确点击 = 手动，
            # 绝不吃「实验性自动拉起不携带登录态」托盘提示（与 Alt+2/Alt+3 一致）。
            # 强制挑文件有两个来源，任一成立即走挑选路径：
            #   kind == "pick"（完整模式小窗的「挑选文件下载」按钮）；
            #   _share_ask_force_pick（全局 Alt+3 手势先经缺码小窗，敲定码后仍要挑）。
            _fp = (kind == "pick") or bool(getattr(self, "_share_ask_force_pick", False))
            self._share_ask_force_pick = False
            _call_start_share_pick(self, url, surl, code, manual=True,
                                   force_pick=_fp)
        except Exception as e:
            self._append_log(f"[分享] 处理提取码选择出错: {e}")

    def _effective_share_code(self, surl, share_uk, rec_pwd, code_source):
        """正式取值助手（module 级 `_effective_share_code` 的薄包装，见其文档）。

        优先级冻结：小窗码 > 权威记录码 > 重新取 120s 内最近码 > 空。"""
        return _effective_share_code(self, surl, share_uk, rec_pwd, code_source)

    def _show_share_code_window(self, surl, url, share_uk):
        """正式缺码小窗入口（module 级 `_show_share_code_window` 的薄包装）。

        同一时刻只允许一个小窗：同分享复用、异分享关旧换新；主窗隐藏也弹。"""
        return _show_share_code_window(self, surl, url, share_uk)

    # ---------- 分享重复拉起（d7）：同一 surl 本次运行再次拉起需用户同意 ----------
    def _share_needs_consent(self, surl):
        """该分享本次运行是否已拉起过？是 → 再次自动拉起前必须征得用户同意。

        计数优先读 baidu_manifest 的进程内计数器（跨模块可见、重启即忘）；
        计数器不可用时退回本对象的进程内集合（口径一致：只在首见自动）。"""
        key = str(surl or "")
        try:
            return int(bm.share_launch_count(key)) > 0
        except Exception:
            return key in getattr(self, "_share_launched_surls", ())

    def _bump_share_launch(self, surl):
        """记录「该分享已被拉起一次」。仅在拉起真正开始时调用（自动/同意/手动）。

        优先写 baidu_manifest 计数器；写失败不影响拉起本身，进程内集合
        始终同步更新，作为计数器不可用时的兜底。"""
        key = str(surl or "")
        try:
            bm.bump_share_launch(key)
        except Exception:
            pass
        try:
            self._share_launched_surls.add(key)
        except Exception:
            pass

    def _revoke_share_launch(self, url, surl=None, reason=""):
        """撤回本次「已拉起」计数：没真正发起到客户端＝不算「已拉起过」。

        d7 计数由调用方在起 worker **之前**同步计入（保住「再按一次确认」的时序），
        而真正的失败点在 worker 内（客户端预检拦下、提取码校验失败、链接失效、
        用户取消挑选、准备阶段异常）。这些情形都没有发出任何唤醒、不存在重复下载
        风险 → 撤回该计数与进程内兜底，用户之后重试无需再按一次 Alt+2
        （真机 2026-11-20 22:10：先填错提取码失败，改好后还得再按一次）。
        `reason` 只影响日志文案（默认＝客户端未运行，保持既有文案逐字不变）。
        键优先用 surl，其次从 url 解析；解析不出则静默放弃。绝不抛异常。"""
        try:
            key = str(surl or "").strip()
            if not key:
                try:
                    _p = bm.parse_share_url(url)
                    key = str((_p or {}).get("surl") or "").strip()
                except Exception:
                    key = ""
            if not key:
                return
            try:
                bm.unbump_share_launch(key)
            except Exception:
                pass
            try:
                _seen = getattr(self, "_share_launched_surls", None)
                if _seen is not None:
                    _seen.discard(key)
            except Exception:
                pass
            # 「该分享刚由手势拉起」的 30s 静默去重也要一并清掉，否则改好提取码
            # 重新复制后，自动拉起会被这条回声当成重复而跳过。
            try:
                _ts = getattr(self, "_share_gesture_launch_ts", None)
                if isinstance(_ts, dict):
                    _ts.pop(key, None)
            except Exception:
                pass
            # 「待确认」布防同样作废：下次按压应是清爽的第一次。
            try:
                _armed = getattr(self, "_manual_reinvoke_armed", None)
                if isinstance(_armed, dict) and _armed.get("surl") == key:
                    self._manual_reinvoke_armed = None
            except Exception:
                pass
            _why = str(reason or "").strip() or "客户端未运行"
            self.hub.log(
                f"[分享] 本次未真正拉起：{_why}；已撤回「已拉起」计数，"
                "重试无需再按一次 Alt+2")
        except Exception:
            pass

    def _confirm_share_reinvoke(self, surl, url, pwd):
        """同一分享本次运行重复出现：先征得同意，用户点「是」才再次拉起（d7）。

        主界面可见：弹模态确认（默认「否」）；隐藏到托盘时不弹任何窗口
        （模态框不能凭空出现在托盘里），改为记日志 + 托盘气泡走队列提醒，
        等用户主动打开主界面后自行走托盘菜单/热键。两条路径都不自动拉起。"""
        if self.isVisible():
            ret = QMessageBox.question(
                self, "重复的分享链接",
                f"本次运行已拉起过该分享（{surl}），是否再次用客户端下载？",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if ret == QMessageBox.Yes:
                # 计数已移入 _start_share_pick：同意后同样计入
                self._start_share_pick(url, surl, pwd, manual=False)
            else:
                self._append_log(f"[分享] 用户取消了重复拉起: {surl}")
            return
        self._append_log(f"[分享] 该分享本次运行已拉起过，需确认后才会再次拉起: {surl}")
        try:
            _share_notify_via(self, "重复的分享链接",
                              f"本次运行已拉起过该分享（{surl}），"
                              f"如需再次下载请打开主界面确认。")
        except Exception:
            pass

    # ---------- 网址信任：挂起队列 / 非置顶询问弹窗 / 决策回写 ----------
    def _handle_trust_ask(self, req):
        """主窗口收到待确认网址：可见则弹非置顶询问窗，隐藏则挂起+托盘提示。"""
        if self.isVisible():
            if not self._show_trust_dialog(req):
                self._queue_pending_trust(req)   # 已有弹窗打开，排队等下一个
        else:
            self._queue_pending_trust(req)
            snap = self.state.snapshot()
            if (snap.get("notify_enabled", True) and hasattr(self, "tray")
                    and snap.get("notify_reminder", True)):
                try:
                    self.tray.showMessage(
                        "网址信任确认", "有新的网址等待确认，打开主界面后处理。",
                        QSystemTrayIcon.Information, 3000)
                except Exception:
                    pass

    def _show_trust_dialog(self, req):
        """弹非置顶询问窗（不 raise/activate，不打断用户当前操作）。
        已有弹窗打开时返回 False（请求留在挂起队列）。"""
        if getattr(self, "_trust_dlg", None) is not None:
            return False
        dlg = TrustAskDialog(self, req.get("url", ""), req.get("host"),
                             req.get("category"), req.get("purpose", "open"))
        dlg.on_decision = lambda dec, r=req: self._on_trust_decision(r, dec)
        self._trust_dlg = dlg
        dlg.show()
        return True

    def _queue_pending_trust(self, req):
        """把待确认请求加入挂起队列：超上限丢最旧并如实记一行，随后立即落盘。"""
        self._pending_trust, dropped = push_pending_trust(self._pending_trust, req)
        if dropped:
            try:
                self.hub.log(
                    f"待确认网址队列已满（上限 {PENDING_TRUST_MAX} 条），"
                    f"已丢弃最早的 {dropped} 条请求")
            except Exception:
                pass
        save_pending_trust(self._pending_trust)

    def _process_pending_trust(self):
        """主界面变为可见时处理挂起的信任询问（超出上限时只丢最旧，其余不丢）。"""
        while self._pending_trust and getattr(self, "_trust_dlg", None) is None:
            req = self._pending_trust.pop(0)
            if not self._show_trust_dialog(req):
                self._pending_trust.insert(0, req)
                break
        save_pending_trust(self._pending_trust)

    def _on_trust_decision(self, req, decision):
        """用户对信任询问做出选择：持久化黑白名单 + 放行或跳过。"""
        self._trust_dlg = None
        host = req.get("host") or ""
        purpose = req.get("purpose", "open") or "open"
        if decision in ("trust", "block") and host:
            try:
                key = "whitelist" if decision == "trust" else "blacklist"
                ut = add_trust_entry(self.state.snapshot(), host, key, purpose)
                self.state.set("url_trust", ut)
                kind = "已永久信任" if decision == "trust" else "已永久拒绝"
                label = "自动打开" if purpose == "open" else "下载识别"
                self.hub.log(f"{kind}[{label}]域名: {host}")
            except Exception as e:
                self.hub.log(f"信任名单保存失败: {e}")
        if decision in ("open_once", "trust"):
            # 放行：投递给 QRMonitor 执行（避免在 UI 线程做网络操作）
            try:
                self.hub.url_grant_q.put((req.get("url", ""), req.get("purpose", "open")))
            except Exception:
                pass
        self._process_pending_trust()

    # ---------- 解压暂停（唯一的总开关，涵盖原「停止监听」） ----------
    def _toggle_pause(self):
        if self.pauser is None:
            return
        pausing = not self.pauser.is_paused()
        self.pauser.set_paused(pausing)
        if pausing:
            self.pause_btn.setText("继续")
            self.pause_btn.setProperty("paused", True)
            self.hub.log("已暂停：停止监听与剪贴板监控，正在解压的任务已挂起")
        else:
            self.pause_btn.setText("暂停")
            self.pause_btn.setProperty("paused", False)
            self.hub.log("已恢复：继续监听与解压")
        self.pause_btn.style().unpolish(self.pause_btn)
        self.pause_btn.style().polish(self.pause_btn)
        # 底栏运行状态与暂停按钮同步（灯色/文案）
        try:
            self.statusbar.set_paused(pausing)
        except Exception:
            pass

    # ---------- 全局快捷键 ----------
    def _hotkey_reason_exc(self, e):
        """把 RegisterHotKey 异常翻译成 (状态, 原因文案)。

        1409 = 该组合键已被其他程序占用；1400 = 窗口句柄尚未就绪（启动瞬间偶发）。
        其余异常按 error 原样带出。"""
        try:
            code = int(e.args[0])
        except Exception:
            code = None
        if code == 1409:
            return ("busy", "该组合键已被其他程序占用")
        if code == 1400:
            return ("badhandle", "窗口尚未就绪（无效句柄）")
        return ("error", str(e))

    def _register_hotkey(self, _retry=0):
        if not isinstance(_retry, int):
            _retry = 0
        self._unregister_hotkey()
        self._hotkey_ok["main"] = None   # 本轮结果未知：未配置/未启用都按「不适用」处理
        self._hotkey_state["main"] = ("skipped", "")
        if win32gui is None:
            return
        try:
            if not self.state.snapshot().get("hotkey_enabled", True):
                self._hotkey_state["main"] = ("disabled", "")
                return
            combo = str(self.state.snapshot().get("hotkey", "")).strip()
            if not combo or combo.lower() in ("无", "none", "null"):
                self._hotkey_state["main"] = ("unset", "")
                return
            parsed = parse_hotkey(combo)
            if parsed is None:
                self.hub.log(f"快捷键配置无效，未注册: {combo}")
                self._hotkey_ok["main"] = False
                self._hotkey_state["main"] = ("invalid", "快捷键配置无效")
                return
            mods, vk = parsed
            hwnd = int(self.winId())
            if not hwnd:
                self._hotkey_ok["main"] = False
                self._hotkey_state["main"] = ("badhandle", "窗口尚未就绪（无效句柄）")
                return
            # pywin32 的 RegisterHotKey 成功时返回 None（不是 True），
            # 所以不依赖返回值：没有抛异常即注册成功。
            win32gui.RegisterHotKey(hwnd, HOTKEY_ID, mods | MOD_NOREPEAT, vk)
            self._hotkey_ok["main"] = True
            self._hotkey_state["main"] = ("ok", "")
            self.hub.log(f"全局快捷键已注册: {combo}")
        except Exception as e:
            self._hotkey_ok["main"] = False
            self._hotkey_state["main"] = self._hotkey_reason_exc(e)
            # 启动瞬间偶发失败（例如窗口句柄尚未就绪，error 1400 "无效的窗口句柄"）。
            # 稍后重试：最多 3 次，避免「偶发注册不上」让热键长期失效。
            if _retry < 3:
                self.hub.log(f"全局快捷键注册失败，稍后重试({_retry + 1}/3): {e}")
                QTimer.singleShot(1200, lambda: self._register_hotkey(_retry + 1))
            else:
                self.hub.log(
                    f"全局快捷键注册失败: {e}。{_APP_LINK_SETTINGS_LABEL}")
        finally:
            # 主热键无论走哪条分支（含上面的提前 return），都顺带注册两个分享热键
            self._register_share_hotkey()
            self._register_share_pick_hotkey()
            # 底栏「快捷键 <config>」与播报末句按**真实注册结果**显示：
            # 注册失败追加「（未生效）」，成功/未尝试保持原配置值文案。
            self._sync_hotkey_display()

    def _register_share_hotkey(self):
        """注册「用客户端下载最近分享」的全局热键（可选，默认不设置）。

        与主热键不同：分享热键是可选功能，注册失败不重试、不打扰；未启用
        全局热键、未配置（空 / 无 / none / null）时静默跳过。异常一律吞掉。
        实验性总开关关闭时整条链路不注册（状态 skipped，不显示错误）。"""
        if win32gui is None:
            self._hotkey_state["share"] = ("skipped", "")
            return
        self._hotkey_ok["share"] = None
        self._hotkey_state["share"] = ("skipped", "")
        try:
            if not self.state.snapshot().get("hotkey_enabled", True):
                self._hotkey_state["share"] = ("disabled", "")
                return
            if not self.state.snapshot().get("experimental_enabled"):
                # 实验性总开关关闭：分享热键属实验性功能，不注册、不报错
                self._hotkey_ok["share"] = None
                self._hotkey_state["share"] = ("skipped", "")
                return
            combo = str(self.state.snapshot().get("hotkey_share", "")).strip()
            if not combo or combo.lower() in ("无", "none", "null"):
                self._hotkey_state["share"] = ("unset", "")
                return
            parsed = parse_hotkey(combo)
            if parsed is None:
                self.hub.log(f"分享快捷键配置无效，未注册: {combo}")
                self._hotkey_ok["share"] = False
                self._hotkey_state["share"] = ("invalid", "快捷键配置无效")
                return
            mods, vk = parsed
            hwnd = int(self.winId())
            if not hwnd:
                self._hotkey_ok["share"] = False
                self._hotkey_state["share"] = ("badhandle", "窗口尚未就绪（无效句柄）")
                return
            win32gui.RegisterHotKey(hwnd, HOTKEY_ID_SHARE, mods | MOD_NOREPEAT, vk)
            self._hotkey_ok["share"] = True
            self._hotkey_state["share"] = ("ok", "")
            self.hub.log(f"分享快捷键已注册: {combo}")
        except Exception as e:
            self._hotkey_ok["share"] = False
            self._hotkey_state["share"] = self._hotkey_reason_exc(e)
            self.hub.log(
                f"分享快捷键注册失败: {e}。{_APP_LINK_SETTINGS_LABEL}")

    def _register_share_pick_hotkey(self):
        """注册「挑选文件下载最近分享」的全局热键（可选，默认不设置）。

        与分享热键同口径：可选功能，注册失败不重试、不打扰；未启用全局热键、
        未配置（空 / 无 / none / null）时静默跳过。异常一律吞掉。
        实验性总开关关闭时整条链路不注册（状态 skipped，不显示错误）。"""
        if win32gui is None:
            self._hotkey_state["share_pick"] = ("skipped", "")
            return
        self._hotkey_ok["share_pick"] = None
        self._hotkey_state["share_pick"] = ("skipped", "")
        try:
            if not self.state.snapshot().get("hotkey_enabled", True):
                self._hotkey_state["share_pick"] = ("disabled", "")
                return
            if not self.state.snapshot().get("experimental_enabled"):
                # 实验性总开关关闭：挑选下载热键属实验性功能，不注册、不报错
                self._hotkey_ok["share_pick"] = None
                self._hotkey_state["share_pick"] = ("skipped", "")
                return
            combo = str(self.state.snapshot().get("hotkey_share_pick", "")).strip()
            if not combo or combo.lower() in ("无", "none", "null"):
                self._hotkey_state["share_pick"] = ("unset", "")
                return
            parsed = parse_hotkey(combo)
            if parsed is None:
                self.hub.log(f"挑选手势快捷键配置无效，未注册: {combo}")
                self._hotkey_ok["share_pick"] = False
                self._hotkey_state["share_pick"] = ("invalid", "快捷键配置无效")
                return
            mods, vk = parsed
            hwnd = int(self.winId())
            if not hwnd:
                self._hotkey_ok["share_pick"] = False
                self._hotkey_state["share_pick"] = ("badhandle", "窗口尚未就绪（无效句柄）")
                return
            win32gui.RegisterHotKey(hwnd, HOTKEY_ID_SHARE_PICK, mods | MOD_NOREPEAT, vk)
            self._hotkey_ok["share_pick"] = True
            self._hotkey_state["share_pick"] = ("ok", "")
            self.hub.log(f"挑选手势快捷键已注册: {combo}")
        except Exception as e:
            self._hotkey_ok["share_pick"] = False
            self._hotkey_state["share_pick"] = self._hotkey_reason_exc(e)
            self.hub.log(
                f"挑选手势快捷键注册失败: {e}。{_APP_LINK_SETTINGS_LABEL}")

    def _unregister_hotkey(self):
        if win32gui is None:
            return
        try:
            hwnd = int(self.winId())
            win32gui.UnregisterHotKey(hwnd, HOTKEY_ID)
        except Exception:
            pass
        try:
            hwnd = int(self.winId())
            win32gui.UnregisterHotKey(hwnd, HOTKEY_ID_SHARE)
        except Exception:
            pass
        try:
            hwnd = int(self.winId())
            win32gui.UnregisterHotKey(hwnd, HOTKEY_ID_SHARE_PICK)
        except Exception:
            pass


def _sevenzip_should_mark_done(status, outcome):
    """首次 7-Zip 引导结束后是否可把 sevenzip_check_done 置 True（纯函数，便于离线测试）。

    产品确认语义：「跳过不再问，失败下次再问」。判定：
      - 探测状态已 ok：无需引导，任何 outcome 都算完成；
      - 用户显式点了「跳过」（outcome="skipped"）：完成，下次不再问；
      - 用户直接关闭对话框、且没有失败安装（outcome="closed"）：完成；
      - 安装成功（outcome="installed"）：完成；
      - 有安装尝试且失败（outcome="failed"）：**保持 False**，下次启动再问。

    status 取 check_environment() 的 status（ok/low/none）；outcome 取对话框的
    .outcome（installed/skipped/closed/failed）。"""
    if status == "ok":
        return True
    return outcome in ("installed", "skipped", "closed")


class _SevenZipCheckBridge(QObject):
    """首次 7-Zip 检测的「工作线程 -> 主线程」桥：信号跨线程是队列投递，可靠。

    为什么必须有它：绝不在工作线程里用 QTimer.singleShot —— 那个线程没有事件
    循环，定时器永远不触发、回调不执行（同 page_settings 更新任务的旧坑）。
    首次运行的 7-Zip 引导曾因此在**真实干净机器上根本不弹**：客户机实测日志有
    「首次启动检测: 7-Zip none」，但对话框从未出现。"""

    checked = pyqtSignal(object)        # payload：check_environment() 结果 dict

    def __init__(self, state, hub, parent):
        super().__init__()              # 在主线程创建 → 槽也在主线程执行
        self.state = state
        self.hub = hub
        self.parent = parent
        self.checked.connect(self._on_checked)

    def _on_checked(self, info):
        """在主线程处理检测结果：ok/探测失败直接标记完成；否则弹安装引导。

        三条分支收尾都问一次「要不要用推荐配置」（见 _maybe_ask_recommended）——
        客户口径：首次打开时 7-Zip 引导**之后**问；已装 7-Zip 就直接问。"""
        try:
            if info is None:
                # 探测本身失败（纯本地读取失败）：这次既不引导也不标记完成，
                # 下次启动再试一次；7-Zip 引导不弹，推荐配置照问（仍是首次运行）。
                self._maybe_ask_recommended()
                return
            if info.get("status") == "ok":
                # 无需引导；直接标记完成（state.set 持锁，线程安全）
                try:
                    self.state.set("sevenzip_check_done", True)
                except Exception:
                    pass
                self._maybe_ask_recommended()
                return
            self.hub.log(f"首次启动检测: 7-Zip {info.get('status')}"
                         + (f"（{info['version_str']}）"
                            if info.get("version_str") else ""))
            host = self.parent
            try:
                # 精简模式下主窗隐藏：模态窗改挂可见的小窗，避免孤立/不可见
                if getattr(self.parent, "is_compact", lambda: False)():
                    host = getattr(self.parent, "_compact_window", None) or self.parent
            except Exception:
                host = self.parent
            dlg = SevenZipSetupDialog(self.state, self.hub, info, host,
                                      mode="first_run")
            dlg.exec_()
            if _sevenzip_should_mark_done(info.get("status"),
                                          getattr(dlg, "outcome", "closed")):
                self.state.set("sevenzip_check_done", True)
            self._maybe_ask_recommended()
        except Exception as e:
            try:
                self.hub.log(f"7-Zip 引导异常: {e}")
            except Exception:
                pass

    def _dialog_host(self):
        """模态窗宿主：精简模式下主窗是隐藏的，改挂可见的小窗，避免孤立/不可见。"""
        try:
            if getattr(self.parent, "is_compact", lambda: False)():
                return getattr(self.parent, "_compact_window", None) or self.parent
        except Exception:
            pass
        return self.parent

    def _maybe_ask_recommended(self):
        """首次运行问一次「要不要用推荐配置」，选「使用推荐配置」则写那四项。

        只认「首次运行」这一个时机：本桥只由 app.main 在 sevenzip_check_done=False 时
        调起（见 app.py 的 1200ms 定时器），所以不另加配置键；用户选哪边都只影响
        apply_recommended_config 写的那四项，其余键一律不动。全程异常安全，绝不因为
        这个弹窗打断首次启动。"""
        try:
            if RecommendConfigDialog.ask(self._dialog_host()):
                written = apply_recommended_config(self.state)
                try:
                    self.hub.log("已按推荐配置调整设置：" + "、".join(written))
                except Exception:
                    pass
        except Exception as e:
            try:
                self.hub.log(f"推荐配置询问异常: {e}")
            except Exception:
                pass


def _first_run_7z_check(state, hub, parent):
    """首次启动的 7-Zip 检查：缺失/过低时弹窗询问安装方式。

    在后台线程检测（7z 未装时纯文件系统判断，装了时一次 7z i），不阻塞启动；
    结果经 `_SevenZipCheckBridge` 的信号投递回主线程后才弹窗（绝不跨线程碰 UI，
    也不用 QTimer.singleShot —— 那在工作线程里永不触发）。精简（compact）模式下
    主窗是隐藏的，模态对话框改挂到可见的小窗（_compact_window）。
    `sevenzip_check_done` 只在「探测 ok / 显式跳过 / 直接关闭 / 安装成功」时
    写入 True；安装尝试失败时保持 False，下次启动再问（见
    _sevenzip_should_mark_done）。全程异常安全，绝不阻断启动。"""
    # 桥必须在主线程创建（本函数由 app.main 的主线程定时器调用），其槽才会在主
    # 线程执行；引用挂到主窗上，避免本函数返回后桥被回收导致信号连接失效。
    bridge = _SevenZipCheckBridge(state, hub, parent)
    try:
        parent._sevenzip_check_bridge = bridge
    except Exception:
        pass

    def worker():
        info = None
        try:
            info = sevenzip_manager.check_environment()
        except Exception as e:
            try:
                hub.log(f"首次 7-Zip 检查失败: {e}")
            except Exception:
                pass
        bridge.checked.emit(info)       # 跨线程 emit：队列投递到主线程

    threading.Thread(target=worker, daemon=True).start()


# ---------------------------------------------------------------------------
# Stage 6f 兼容层（模式同 trail.py / monitors.py）：
# 1) 把 MainWindow 注入 logview——`_restore_link_in_view` 里的
#    `MainWindow._block_span_has_anchor` 判定需要它；logview 不能 import 本模块，
#    否则导入图成环（见 test_import_graph_acyclic）。
# 2) 旧模块属性被赋值时同步转发到新归属模块，保证「打桩旧路径 = 打桩真实读取方」。
# ---------------------------------------------------------------------------
_logview_home.MainWindow = MainWindow

# 名字 → 归属模块列表：同一名字被多个新模块共读时（如 _share_log / bm / time /
# 共享常量）写入所有归属模块，与拆分前「一个模块一份全局」的可见性保持一致。
_OWNERS_BY_NAME = {}
for _mod in (_consts_home, _logview_home, _share_flow_home, _chrome_home):
    for _name in dir(_mod):
        if _name.startswith("__"):
            continue
        _OWNERS_BY_NAME.setdefault(_name, []).append(_mod)
del _mod, _name


class _MainWindowShimModule(_ModuleType):
    """旧 main_window 模块：属性赋值转发到新归属模块，读写永远指向同一份状态。"""

    def __setattr__(self, name, value):
        owners = _OWNERS_BY_NAME.get(name)
        if owners:
            for owner in owners:
                setattr(owner, name, value)
        super().__setattr__(name, value)


_sys.modules[__name__].__class__ = _MainWindowShimModule
