# -*- coding: utf-8 -*-
"""UC 网盘链路独立调试器（独立进程，不启动解压 / 目录监听）。

只跑这一段：
    剪贴板复制 → UC 分享链接识别 → 内嵌浏览器窗口 → 登录 / 提取码 / 下载交接

为什么要单独拆：整包启动会带上目录监听、解压、二维码、百度链路，调试 UC 时噪音大。
本调试器**复用主程序的真实模块**（不是复制一份代码），所以：
- 这里看到的行为就是主程序的行为；
- 改了 `autounpacker/uc/`、`ui/uc_window.py`、`monitor/clipboard.py` 后，
  重启本调试器即可生效；
- 登录态（`uc_profile/`）、配置、依赖探测与主程序共享。

启动：
    python uc_debug/main.py        # 或双击 run.bat

调试专用的「强制开关」只改内存，**绝不写回 config.json**：
    experimental_enabled / uc_web_enabled / qr_url_enabled / clipboard_enabled
"""
import html
import json
import os
import queue
import sys
import threading
import time
import traceback
from pathlib import Path

DEBUG_DIR = Path(__file__).resolve().parent
ROOT = DEBUG_DIR.parent
for _p in (str(ROOT), str(DEBUG_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

# Qt 环境准备必须早于任何 PyQt5 导入（与主程序共用同一套逻辑：
# HiDPI、Qt 平台插件路径、QtWebEngine 需要的 AA_ShareOpenGLContexts）。
from autounpacker.app import _ensure_qt_platform_plugins, _setup_high_dpi  # noqa: E402

_setup_high_dpi()
_ensure_qt_platform_plugins()

import autounpacker  # noqa: E402
from autounpacker import paths  # noqa: E402
from autounpacker.config import load_config  # noqa: E402
from autounpacker.hub import guess_level  # noqa: E402
from autounpacker.monitor.clipboard import (  # noqa: E402
    CLIPBOARD_AVAILABLE, QR_AVAILABLE, QRMonitor, _ensure_clipboard,
    ensure_qr_deps)
from autounpacker.state import AppState  # noqa: E402

from PyQt5.QtCore import Qt, QTimer  # noqa: E402
from PyQt5.QtGui import QFont, QTextCursor  # noqa: E402
from PyQt5.QtWidgets import (QApplication, QCheckBox, QGroupBox, QHBoxLayout,  # noqa: E402
                             QLabel, QLineEdit, QMessageBox, QPushButton,
                             QTextEdit, QVBoxLayout, QWidget)

LOG_DIR = DEBUG_DIR / "logs"

_LEVEL_COLOR = {
    "error": "#e05252",
    "success": "#3fa45b",
    "wait": "#d19a3a",
    "link": "#4a90d9",
    "info": "#9aa4ad",
}


class DebugState(AppState):
    """内存态 AppState：`set()` 只改内存，不写 config.json。

    调试器会强制打开实验性 / UC / 剪贴板开关；若沿用真实落盘，会把用户配置永久
    改成调试值（也可能把信任名单写进去）。这里只屏蔽 `_persist()`，其余语义不变。
    """

    def _persist(self):
        self.last_persist_ok = True
        self.last_persist_error = None


class DebugHub:
    """极简 Hub：日志进 GUI 队列 + 自己的日志文件，不写 toolbox.db。

    只实现 QRMonitor 实际用到的接口（log / notify / q / url_grant_q /
    clip_echo_q / qr_begin_decode / qr_end_decode）。这样调试日志不会混进主程序
    的日志页和 log_index，但流程与真实 Hub 一致（同样是队列 + 定时 drain）。
    """

    def __init__(self, state):
        self.state = state
        self.q = queue.Queue()
        self.url_grant_q = queue.Queue()
        self.clip_echo_q = queue.Queue()
        self._qr_lock = threading.Lock()
        self._qr_decoding = 0
        self._file_lock = threading.Lock()
        try:
            LOG_DIR.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass

    def _write_file(self, line):
        try:
            fp = LOG_DIR / f"{time.strftime('%Y-%m-%d')}.log"
            with self._file_lock:
                with open(fp, "a", encoding="utf-8") as f:
                    f.write(line + "\n")
        except Exception:
            pass

    def log(self, msg, source_dir=None, task_id=None, level=None, link=None):
        text = str(msg)
        now = int(time.time())
        lv = level or guess_level(text)
        self._write_file(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] [{lv}] {text}")
        try:
            print(f"[{time.strftime('%H:%M:%S')}] {text}", flush=True)
        except Exception:
            pass
        try:
            self.q.put({"type": "log", "msg": f"[{time.strftime('%H:%M:%S')}] {text}",
                        "text": text, "ts": now, "level": lv, "id": 0,
                        "source_dir": source_dir, "task_id": task_id, "link": link})
        except Exception:
            pass

    def notify(self, title, msg):
        self._write_file(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] [通知] {title}: {msg}")
        try:
            self.q.put({"type": "notify", "title": str(title), "msg": str(msg),
                        "ts": int(time.time()), "id": 0})
        except Exception:
            pass

    def qr_begin_decode(self):
        with self._qr_lock:
            self._qr_decoding += 1

    def qr_end_decode(self):
        with self._qr_lock:
            self._qr_decoding = max(0, self._qr_decoding - 1)

    def qr_decoding_active(self):
        with self._qr_lock:
            return self._qr_decoding > 0

    def tasks_changed(self):
        pass


class DebugWindow(QWidget):
    """调试面板 + UC 内嵌窗口的宿主（信号接线与主窗口保持一致）。"""

    def __init__(self, state, hub, monitor):
        super().__init__()
        self.state = state
        self.hub = hub
        self.monitor = monitor
        self._uc_window = None
        self._uc_code_dialog = None
        self._phone = str(state.snapshot().get("uc_phone") or "")

        self.setWindowTitle(
            f"UC 链路调试器 · AutoUnpacker {autounpacker.__version__}（仅 UC + 剪贴板）")
        self.resize(1040, 720)
        self._build_ui()
        self._refresh_info()

        self._drain_timer = QTimer(self)
        self._drain_timer.setInterval(200)
        self._drain_timer.timeout.connect(self._drain)
        self._drain_timer.start()

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------
    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 8)
        root.setSpacing(8)

        self.info_label = QLabel("")
        self.info_label.setWordWrap(True)
        self.info_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        root.addWidget(self.info_label)

        box = QGroupBox("UC 分享链接")
        box_lay = QVBoxLayout(box)
        row = QHBoxLayout()
        row.addWidget(QLabel("链接"))
        self.url_edit = QLineEdit()
        self.url_edit.setPlaceholderText(
            "https://fast.uc.cn/s/xxxxxxxxxxxx  或带提取码 / 前后缀的整段文本")
        self.url_edit.returnPressed.connect(self._on_open_share)
        row.addWidget(self.url_edit, 1)
        self.btn_parse = QPushButton("只解析")
        self.btn_parse.setToolTip("跑 uc.detect.parse_uc_share_url，只打印解析结果，不打开窗口")
        self.btn_parse.clicked.connect(self._on_parse)
        row.addWidget(self.btn_parse)
        self.btn_open_share = QPushButton("解析并打开分享页")
        self.btn_open_share.clicked.connect(self._on_open_share)
        row.addWidget(self.btn_open_share)
        self.btn_open_plain = QPushButton("打开 UC 窗口")
        self.btn_open_plain.clicked.connect(lambda: self._open_uc(""))
        row.addWidget(self.btn_open_plain)
        box_lay.addLayout(row)

        opts = QHBoxLayout()
        self.chk_monitor = QCheckBox("剪贴板监控")
        self.chk_monitor.setChecked(True)
        self.chk_monitor.setToolTip(
            "等价于主程序「监听剪贴板」开关；启动前已在剪贴板里的内容会被忽略（与主程序一致）")
        self.chk_monitor.toggled.connect(self._on_toggle_monitor)
        opts.addWidget(self.chk_monitor)

        self.chk_auto_open = QCheckBox("识别到 UC 链接后自动打开窗口")
        self.chk_auto_open.setChecked(True)
        opts.addWidget(self.chk_auto_open)

        self.chk_simulate = QCheckBox("模拟下载交接（不真的拉起下载器）")
        self.chk_simulate.setChecked(True)
        self.chk_simulate.setToolTip(
            "勾选时只打印捕获到的直链；取消勾选才按 config 的 uc_downloader 真交接")
        opts.addWidget(self.chk_simulate)
        opts.addStretch(1)
        box_lay.addLayout(opts)

        acts = QHBoxLayout()
        self.btn_clip = QPushButton("读取并处理当前剪贴板")
        self.btn_clip.setToolTip("绕过启动基线，立即按「复制了一条链接」处理一次")
        self.btn_clip.clicked.connect(self._on_read_clipboard)
        acts.addWidget(self.btn_clip)

        self.btn_clear = QPushButton("清空日志")
        self.btn_clear.clicked.connect(lambda: self.log_view.clear())
        acts.addWidget(self.btn_clear)

        self.btn_open_logs = QPushButton("打开调试日志目录")
        self.btn_open_logs.clicked.connect(lambda: self._open_dir(LOG_DIR))
        acts.addWidget(self.btn_open_logs)

        self.btn_open_profile = QPushButton("打开登录态目录")
        self.btn_open_profile.setToolTip("uc_profile：Cookie / 缓存，与主程序共用")
        self.btn_open_profile.clicked.connect(
            lambda: self._open_dir(Path(paths.DATA_DIR) / "uc_profile"))
        acts.addWidget(self.btn_open_profile)

        self.btn_snap = QPushButton("UC 窗口诊断快照")
        self.btn_snap.setToolTip("截图 + HTML + 元素状态，落盘到 logs/uc_debug")
        self.btn_snap.clicked.connect(self._on_snapshot)
        acts.addWidget(self.btn_snap)
        acts.addStretch(1)
        box_lay.addLayout(acts)
        root.addWidget(box)

        self.status_label = QLabel("")
        root.addWidget(self.status_label)

        self.log_view = QTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setFont(QFont("Consolas", 10))
        self.log_view.document().setMaximumBlockCount(5000)
        # 固定深色控制台：日志按级别用浅色系着色，浅色主题下也要看得清
        self.log_view.setStyleSheet(
            "QTextEdit { background:#1b1f24; color:#c8d0d8;"
            " border:1px solid #2c333a; }")
        root.addWidget(self.log_view, 1)

        hint = QLabel(
            "用法：复制一条 UC 分享链接（fast.uc.cn/s/…）即可触发完整链路；"
            "日志同时写到 uc_debug/logs/ 下。")
        hint.setStyleSheet("color:#7f8a93;")
        root.addWidget(hint)

    def _refresh_info(self):
        from autounpacker.uc import capability

        web_ok = capability.web_engine_available()
        cfg = self.state.snapshot()
        parts = [
            f"版本 <b>{html.escape(autounpacker.__version__)}</b>",
            f"PyQtWebEngine：<b style='color:{'#3fa45b' if web_ok else '#e05252'}'>"
            f"{'可用' if web_ok else '缺失'}</b>",
            f"剪贴板依赖：{'可用' if CLIPBOARD_AVAILABLE else '缺失'}",
            f"二维码依赖：{'可用' if QR_AVAILABLE else '缺失'}",
            f"数据目录：{html.escape(str(paths.DATA_DIR))}",
        ]
        if not web_ok:
            parts.append("<span style='color:#e05252'>缺 PyQtWebEngine："
                         "pip install PyQtWebEngine==5.15.7</span>")
        parts.append(f"<span style='color:#7f8a93'>config：uc_web_enabled="
                     f"{bool(cfg.get('uc_web_enabled'))}，uc_downloader="
                     f"{html.escape(str(cfg.get('uc_downloader') or 'auto'))}"
                     f"（调试器已强制实验性/UC/剪贴板开关，仅内存）</span>")
        self.info_label.setText(" ｜ ".join(parts))
        self.status_label.setText(
            "剪贴板监控：运行中（复制一条 UC 链接试试）" if self.chk_monitor.isChecked()
            else "剪贴板监控：已暂停")
        self.status_label.setStyleSheet(
            "color:#3fa45b;" if self.chk_monitor.isChecked() else "color:#d19a3a;")

    def _open_dir(self, path):
        try:
            os.startfile(str(path))
        except Exception as e:
            self._log(f"打开目录失败: {path} -> {e}", "error")

    # ------------------------------------------------------------------
    # 日志 / 事件
    # ------------------------------------------------------------------
    def _log(self, text, level=None):
        lv = level or guess_level(str(text))
        color = _LEVEL_COLOR.get(lv, "#c8d0d8")
        line = html.escape(str(text))
        self.log_view.append(f"<span style='color:{color}'>{line}</span>")
        try:
            self.log_view.moveCursor(QTextCursor.End)
        except Exception:
            pass

    def _drain(self):
        while True:
            try:
                item = self.hub.q.get_nowait()
            except queue.Empty:
                break
            except Exception:
                break
            try:
                self._handle_event(item)
            except Exception:
                self._log("事件处理失败: " + traceback.format_exc(limit=2), "error")

    def _handle_event(self, item):
        kind = item.get("type")
        if kind == "log":
            self._log(item.get("text") or item.get("msg") or "", item.get("level"))
        elif kind == "notify":
            self._log(f"[通知] {item.get('title')}: {item.get('msg')}", "info")
        elif kind == "uc_share":
            url = item.get("canonical") or item.get("url") or ""
            self._log(f"[UC] 识别到 UC 分享链接: {url}", "link")
            if self.chk_auto_open.isChecked():
                self._open_uc(url)
            else:
                self._log("[UC] 自动打开已关闭（事件已收到）", "wait")
        elif kind == "url_trust_ask":
            self._log(f"[信任询问] {item.get('url')}（调试器不处理，忽略）", "wait")
        elif kind == "clip_done":
            self._log(f"[剪贴板写入] ok={item.get('ok')} {item.get('url') or ''}", "info")
        elif kind == "task":
            pass
        else:
            self._log(f"[事件] {kind}: {json.dumps(item, ensure_ascii=False)[:300]}", "info")

    # ------------------------------------------------------------------
    # 开关
    # ------------------------------------------------------------------
    def _on_toggle_monitor(self, checked):
        try:
            self.state.set("clipboard_enabled", bool(checked))
        except Exception:
            pass
        self._refresh_info()
        self._log("[监控] 剪贴板监控已" + ("开启" if checked else "暂停"), "info")

    # ------------------------------------------------------------------
    # UC 窗口（与 MainWindow._open_uc_window 同一套接线）
    # ------------------------------------------------------------------
    def _open_uc(self, url=""):
        from autounpacker.uc import capability

        if not capability.web_engine_available():
            self._log("[UC] " + capability.INSTALL_HINT, "error")
            QMessageBox.information(self, "UC 网盘通路不可用", capability.INSTALL_DETAIL)
            return

        try:
            from autounpacker.ui.uc_window import UcBrowserWindow
        except Exception as e:
            self._log(f"[UC] 加载浏览器窗口失败：{e}", "error")
            return

        win = self._uc_window
        try:
            alive = win is not None and win.isVisible()
        except Exception:
            alive = False
        if not alive:
            try:
                win = UcBrowserWindow(self, phone=self._phone)
            except Exception as e:
                self._log(f"[UC] 创建窗口失败：{e}", "error")
                return
            win.download_ready.connect(self._on_download)
            win.status.connect(lambda s: self._log("[UC] " + str(s)))
            win.phone_changed.connect(self._on_phone)
            win.code_required.connect(self._on_code_required)
            win.code_result.connect(self._on_code_result)
            self._uc_window = win
        try:
            win.set_download_dir(
                str(self.state.snapshot().get("uc_download_dir") or "").strip())
        except Exception:
            pass
        try:
            win.showMaximized()
            win.raise_()
            win.activateWindow()
        except Exception:
            pass
        if url:
            try:
                win.load_share(url)
                self._log(f"[UC] 已加载分享页: {url}", "link")
            except Exception as e:
                self._log(f"[UC] 加载分享页失败：{e}", "error")

    def _on_phone(self, phone):
        self._phone = str(phone or "").strip()
        # 调试器不落盘（避免把内存里强制过的配置写回 config.json）
        self._log(f"[UC] 手机号已记录（仅本次运行）: {self._phone}", "info")

    def _on_download(self, url, filename=""):
        if self.chk_simulate.isChecked():
            self._log(f"[UC] 捕获下载直链（模拟，不交接）: {url}"
                      + (f"  文件名={filename}" if filename else ""), "link")
            return
        try:
            from autounpacker.uc import handoff
        except Exception as e:
            self._log(f"[UC] 交接模块加载失败：{e}", "error")
            return
        cfg = self.state.snapshot()
        ok, detail, used = handoff.handoff(
            url,
            mode=str(cfg.get("uc_downloader") or "auto"),
            save_dir=str(cfg.get("uc_download_dir") or "").strip(),
            filename=filename or "")
        self._log(f"[UC] {detail}（方式={used}）" + ("" if ok else "（失败）"),
                  "success" if ok else "error")
        try:
            self.hub.notify("UC 网盘下载" if ok else "UC 网盘下载失败",
                            "%s\n%s" % (filename or url[:80], detail))
        except Exception:
            pass

    def _recent_code_hint(self):
        """与主程序同口径：剪贴板最近复制的 4 位字母/数字（120 秒内），否则空。

        绝不读密码本（旧实现的 `all_passwords()[0]` 会永远预填第一条，误导人）。
        规则在 `autounpacker/uc/codehint.py`，主程序与调试器共用同一份。
        """
        try:
            from autounpacker.uc.codehint import pick_recent_code
            return pick_recent_code(self.state.temp_password_entries())
        except Exception:
            return ""

    def _on_code_required(self):
        win = self._uc_window
        if win is None:
            return
        try:
            from autounpacker.ui.uc_window import UcCodeDialog
        except Exception as e:
            self._log(f"[UC] 提取码小窗不可用：{e}", "error")
            return
        try:
            hint = self._recent_code_hint()
            self._log("[UC] 提取码小窗默认值：" + (f"最近复制的 4 位码（{hint}）"
                                                  if hint else "留空（120 秒内没复制过 4 位码）"),
                      "info")
            dlg = self._uc_code_dialog
            if dlg is None:
                dlg = UcCodeDialog(self, win.current_share_url(), hint)
                dlg.submitted.connect(lambda code: win.apply_code(code))
                self._uc_code_dialog = dlg
            else:
                dlg.reset(win.current_share_url(), hint)
            dlg.show()
            dlg.raise_()
            dlg.activateWindow()
            self._log("[UC] 该分享需要提取码，已弹出小窗", "wait")
        except Exception as e:
            self._log(f"[UC] 提取码小窗打开失败：{e}", "error")

    def _on_code_result(self, ok, msg):
        dlg = self._uc_code_dialog
        if dlg is not None:
            try:
                dlg.set_status(msg)
            except Exception:
                pass
        self._log(f"[UC] 提取码{'通过' if ok else '失败'}：{msg}",
                  "success" if ok else "error")

    def _on_snapshot(self):
        win = self._uc_window
        if win is None or not win.isVisible():
            self._log("[UC] 还没有打开的 UC 窗口", "wait")
            return
        try:
            win.snapshot("调试器")
            self._log(f"[UC] 诊断快照已写入: {paths.LOGS_DIR / 'uc_debug'}", "success")
        except Exception as e:
            self._log(f"[UC] 诊断快照失败：{e}", "error")

    # ------------------------------------------------------------------
    # 手动动作
    # ------------------------------------------------------------------
    def _parse_input(self):
        from autounpacker.uc import detect

        raw = self.url_edit.text().strip()
        if not raw:
            self._log("请输入或粘贴一条 UC 分享链接", "wait")
            return None
        # 与剪贴板链路同口径：整段文本（带日期前缀 / 提取码）先截出真正的网址，
        # 直接 parse_uc_share_url 只认「干净 URL 或纯主机」。
        candidate = self.monitor._extract_url(raw) or raw
        rec = detect.parse_uc_share_url(candidate)
        if not rec:
            self._log(f"不是可识别的 UC 分享页: {raw[:120]}", "error")
            return None
        self._log("[解析] " + json.dumps(rec, ensure_ascii=False), "success")
        try:
            self.url_edit.setText(rec.get("canonical") or raw)
        except Exception:
            pass
        return rec

    def _on_parse(self):
        self._parse_input()

    def _on_open_share(self):
        rec = self._parse_input()
        if rec:
            self._open_uc(rec.get("canonical") or rec.get("url") or "")

    def _on_read_clipboard(self):
        from autounpacker.uc import detect

        wc, _ig = _ensure_clipboard()
        if wc is None:
            self._log("剪贴板依赖不可用（win32clipboard）", "error")
            return
        try:
            text = self.monitor._read_clipboard_text(wc)
        except Exception as e:
            self._log(f"读取剪贴板失败：{e}", "error")
            return
        if not text:
            self._log("当前剪贴板没有文本", "wait")
            return
        self._log(f"[剪贴板] {text[:200]}", "info")
        rec = detect.parse_uc_share_url(text)
        if not rec:
            self._log("剪贴板内容不是 UC 分享链接（调试器只处理 UC）", "wait")
            return
        # 直接走真实识别入口：它会记日志 + 投递 uc_share 事件，再由 _drain 开窗
        handled = self.monitor._handle_uc_share(text)
        self._log(f"[剪贴板] _handle_uc_share -> {handled}", "info")


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("AutoUnpacker UC Debug")

    cfg = load_config()
    # 调试用强制值：只影响本进程内存（DebugState._persist 是空操作）
    for key in ("experimental_enabled", "uc_web_enabled", "qr_url_enabled",
                "clipboard_enabled"):
        cfg[key] = True
    state = DebugState(cfg)
    hub = DebugHub(state)

    # 与主程序一致：先探测二维码引擎（缺依赖只提示，不影响文本链路）
    ensure_qr_deps(hub)

    monitor = QRMonitor(state, hub)
    win = DebugWindow(state, hub, monitor)

    # 主题跟随主程序配置（取不到就用默认）
    try:
        from autounpacker.ui import style as ui_style
        pref = str(cfg.get("ui_theme", "auto") or "auto").lower()
        theme = ui_style.resolve_theme(pref) if pref not in ui_style.THEMES else pref
        ui_style.apply_theme(app, theme)
    except Exception:
        pass

    win.show()
    try:
        monitor.start()
        win._log(f"[监控] 剪贴板监控已启动（基线：启动前的剪贴板内容会被忽略）", "info")
    except Exception as e:
        win._log(f"[监控] 启动失败：{e}", "error")
        win._log(traceback.format_exc(), "error")

    win._log(f"[调试器] 已就绪：{autounpacker.__version__}，数据目录 {paths.DATA_DIR}",
             "info")
    win._log("[调试器] 复制一条 fast.uc.cn/s/… 分享链接即可触发；"
             "窗口里的操作会实时映射到真实 UC 代码", "info")

    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
