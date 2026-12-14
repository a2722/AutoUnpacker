# -*- coding: utf-8 -*-
"""UC 网盘内嵌浏览器窗口（UI 层；依赖可选组件 PyQtWebEngine）。

放在 ui/ 而不是 uc/ 的原因：分层守卫要求「非 ui 模块不得顶层导入 PyQt5」，
而本模块必须顶层导入 QtWebEngine（软导入失败也要能 import）。uc/ 包因此保持
纯逻辑（detect / capability / login / handoff），核心层零 Qt 依赖。

**软依赖契约**：本模块在 import 时先用 try 包住 QtWebEngine 导入：
- 可用 → `WEB_OK = True`，正常提供 `UcBrowserWindow`
- 不可用 → `WEB_OK = False`，`UcBrowserWindow` 退化成一个「一构造就抛
  RuntimeError」的占位类。调用方应先查 `capability.web_engine_available()`，
  这样即使误导入本模块也不会把主程序带崩。

实现要点（都是踩过坑的）：
1. 用 `QWebEngineProfile.defaultProfile()`，**不新建具名 Profile** —— 具名 Profile
   在进程退出析构时会导致 0xC0000409 崩溃；默认 Profile 的生命周期由 Qt 管。
2. UA 覆盖成普通 Chrome，避免站点识别到 QtWebEngine 后降级或拦截。
3. 下载由 `downloadRequested` 拦截：拿到 URL 后 `cancel()`，再把 URL 交出去
   （交给 IDM / 默认浏览器 / 剪贴板），不让浏览器自己落盘。
4. 滑块一律由用户手动拖；本模块只负责「填号、点获取验证码、填码、点登录、点全部下载」。
"""
import json
import time
from pathlib import Path

from PyQt5.QtCore import QStandardPaths, Qt, QTimer, QUrl, pyqtSignal  # noqa: E402
from PyQt5.QtWidgets import (QComboBox, QDialog, QHBoxLayout, QLabel,  # noqa: E402
                             QLineEdit, QPushButton, QVBoxLayout, QWidget)

from ..uc import detect, download_api, login

_WEB_IMPORT_ERROR = None
try:  # 软依赖：没装 PyQtWebEngine 时这里失败，但不影响模块可导入
    from PyQt5.QtWebEngineWidgets import (QWebEngineDownloadItem,
                                          QWebEnginePage, QWebEngineProfile,
                                          QWebEngineView)

    WEB_OK = True
except Exception as _exc:  # pragma: no cover - 只在缺组件时走
    QWebEnginePage = None
    QWebEngineProfile = None
    QWebEngineView = None
    WEB_OK = False
    _WEB_IMPORT_ERROR = _exc

CHROME_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
             "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

# 网页端登录交换接口（fast.uc.cn 自己的登录回调）：把 CAS 登录成功后的
# service ticket 换成 fast.uc.cn 的会话 Cookie。真机抓包见 2026-12-09 17:25:56：
#   POST https://fast.uc.cn/api/info?fr=pc&pr=UCBrowser  {"st":"sta..."}
UC_INFO_URL = "https://fast.uc.cn/api/info?fr=pc&pr=UCBrowser"
# 换会话成功后回到这里的兜底地址（没有分享页时）
UC_HOME_URL = "https://fast.uc.cn/"

# 登录方式（后三个是占位符，见用户要求：先只打通手机号）
_LOGIN_METHODS = (
    ("phone", "手机号登录", True),
    ("wechat", "微信扫码（暂未支持）", False),
    ("uc_scan", "UC 扫码（暂未支持）", False),
    ("password", "密码登录（暂未支持）", False),
)


if WEB_OK:

    class _UcPage(QWebEnginePage):
        """带 JS 控制台转发的页面：站点报错/风控提示能直接进运行日志。"""

        def __init__(self, profile, parent=None, on_console=None):
            super().__init__(profile, parent)
            self._on_console = on_console

        def javaScriptConsoleMessage(self, level, message, line, source):  # noqa: N802
            try:
                if self._on_console is not None:
                    self._on_console(level, message, line, source)
            except Exception:
                pass

    class UcBrowserWindow(QDialog):
        """内嵌浏览器 + 登录助手 + 下载拦截。"""

        # URL, 建议文件名
        download_ready = pyqtSignal(str, str)
        # 一行状态（给主窗口写日志/状态栏）
        status = pyqtSignal(str)
        # 手机号变更（用于记住手机号）
        phone_changed = pyqtSignal(str)
        # 当前分享需要提取码（主窗口据此弹小窗；同一链接只发一次）
        code_required = pyqtSignal()
        # 提取码填入结果：成功与否 + 一句说明
        code_result = pyqtSignal(bool, str)

        def __init__(self, parent=None, phone=""):
            super().__init__(parent)
            self.setWindowTitle("UC 网盘（实验性）")
            # 站点登录侧边栏较宽：最小尺寸别卡到 1024x768 屏幕（任务栏会吃掉高度），
            # 主窗口打开时会直接最大化。
            self.setMinimumSize(860, 600)
            self.resize(1280, 860)
            self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)

            self._logged_in = False
            self._last_code = ""
            self._pending_downloads = 0
            self._download_dir = ""
            self._share_url = ""
            self._code_asked = ""

            prof = QWebEngineProfile.defaultProfile()
            try:
                prof.setHttpUserAgent(CHROME_UA)
            except Exception:
                pass
            # 默认 Profile 是「off-the-record」：不落盘 Cookie/缓存（用 loadAllCookies
            # 读出来是 0 条）。UC 的登录/风控需要会话 Cookie 在页面跳转间保持，
            # 调试阶段显式打开持久化，顺带能让登录态跨重启复用（少登录=少风控）。
            try:
                from .. import paths
                store = Path(paths.DATA_DIR) / "uc_profile"
                (store / "cache").mkdir(parents=True, exist_ok=True)
                prof.setPersistentStoragePath(str(store))
                prof.setCachePath(str(store / "cache"))
                prof.setPersistentCookiesPolicy(
                    QWebEngineProfile.ForcePersistentCookies)
                prof.setHttpCacheType(QWebEngineProfile.DiskHttpCache)
            except Exception as e:
                self._profile_err = str(e)

            self.view = QWebEngineView(self)
            self.view.loadFinished.connect(self._on_load_finished)
            if getattr(self.view, "page", None):
                try:
                    self.view.page().profile().downloadRequested.connect(
                        self._on_download_requested)
                except Exception:
                    pass
                # 自定义页面：把网页控制台输出转发到运行日志（排查用）
                try:
                    self._page = _UcPage(self.view.page().profile(), self.view,
                                         self._on_js_console)
                    self.view.setPage(self._page)
                except Exception as e:
                    self._page = None
                    self._js_console_error = str(e)
                try:
                    self.view.page().profile().cookieStore().cookieAdded.connect(
                        self._on_cookie_added)
                except Exception as e:
                    self._js_console_error = str(e)

            self._build_ui(phone)
            self._timer = QTimer(self)
            self._timer.setInterval(2000)
            self._timer.timeout.connect(self.refresh_state)

        # ---------------- UI ----------------
        def _build_ui(self, phone):
            root = QVBoxLayout(self)
            root.setContentsMargins(10, 10, 10, 10)
            root.setSpacing(8)

            # 旧版登录助手（手机号/验证码/登录）已移除：它只能驱动顶层 CAS 登录页，
            # 而那个页面在我们这种顶层打开方式下过不去（ticket 交给父页面）。
            # 现在统一走分享页自己的登录侧边栏（站点内 iframe，手动完成）。
            hint = QLabel("登录：点「① 打开登录面板」，在页面右侧弹出的站点登录栏里"
                          "手动完成（不再跳转旧版登录页）。")
            hint.setWordWrap(True)
            hint.setStyleSheet("color:#7f8a93;")
            root.addWidget(hint)

            # 页面操作
            row2 = QHBoxLayout()
            self.btn_open_login = QPushButton("① 打开登录面板（站点内）")
            self.btn_open_login.setToolTip("打开 fast.uc.cn 自己的登录侧边栏（手机登录）")
            self.btn_open_login.clicked.connect(self.do_open_site_login)
            row2.addWidget(self.btn_open_login)

            self.btn_download = QPushButton("② 全部下载")
            self.btn_download.clicked.connect(self.do_download_all)
            self.btn_download.setEnabled(False)
            row2.addWidget(self.btn_download)

            self.btn_reload = QPushButton("刷新页面")
            self.btn_reload.clicked.connect(self.reload)
            row2.addWidget(self.btn_reload)

            self.btn_snap = QPushButton("诊断快照")
            self.btn_snap.setToolTip("把当前页面截图 + HTML + 元素状态存到日志目录，排查用")
            self.btn_snap.clicked.connect(lambda: self.snapshot("手动"))
            row2.addWidget(self.btn_snap)

            row2.addStretch(1)
            root.addLayout(row2)

            self._helper_row = None
            self._helper_widgets = []

            root.addWidget(self.view, 1)

            self.status_label = QLabel("准备就绪")
            self.status_label.setWordWrap(True)
            root.addWidget(self.status_label)

        # ---------------- 状态 ----------------
        def _set_status(self, text):
            """更新状态行。**同一句不重复 emit**——2 秒一次的状态轮询否则会把
            「已就绪：可以点全部下载」刷满日志（真机见过重复 32 次）。"""
            text = str(text or "")
            self.status_label.setText(text)
            if text == getattr(self, "_last_status", None):
                return
            self._last_status = text
            try:
                self.status.emit(text)
            except Exception:
                pass

        def _run(self, js, cb):
            try:
                self.view.page().runJavaScript(js, cb)
            except Exception as e:
                self._set_status("脚本执行失败：%s" % e)

        @staticmethod
        def _parse(res):
            import json
            try:
                return json.loads(res) if isinstance(res, str) else {}
            except Exception:
                return {}

        def _on_load_finished(self, ok):
            self._set_status("页面已加载" if ok else "页面加载失败（检查网络）")
            if not ok:
                self.snapshot("加载失败")
            if not getattr(self, "_profile_logged", False):
                self._profile_logged = True
                self._log_profile_state()
            # 登录成功后为了换会话会跳到 fast.uc.cn：此时不要走分享页状态轮询。
            if getattr(self, "_login_stage", "") == "exchange":
                if ok:
                    QTimer.singleShot(200, self._exchange_ticket)
                else:
                    self._login_stage = ""
                    self._set_status("打开 UC 网页端失败，登录会话未完成")
                return
            if ok and self._on_login_page():
                # 进登录页就把「已阅读并同意」勾上（不勾的话点登录只弹红字）；
                # 同时截获登录成功后的 service ticket（见 _hook_login_ticket）。
                self._hook_login_ticket()
                QTimer.singleShot(600, self._ensure_agreement)
            QTimer.singleShot(1500, self.refresh_state)

        def _dbg(self, msg):
            """诊断日志：直接走 status 信号（主窗口会加 [UC] 前缀写进运行日志）。

            与 _set_status 的区别：不做去重、不改状态行文本，专门用来观察
            「点登录后到底发生了什么」。
            """
            try:
                self.status.emit("DBG " + str(msg)[:400])
            except Exception:
                pass

        def _dump(self, tag, cb=None):
            """把页面当前输入框/按钮状态打进日志，再执行后续动作。"""
            def got(res):
                self._dbg("%s | %s" % (tag, res))
                if cb is not None:
                    cb(res)
            self._run(login.js_debug_dump(), got)

        def _on_js_console(self, level, message, line, source):
            """网页控制台输出 → 运行日志（JS 报错、风控提示都能看见）。"""
            try:
                lv = {0: "info", 1: "warn", 2: "error"}.get(int(level), str(level))
            except Exception:
                lv = str(level)
            self._dbg("JS[%s] %s (%s:%s)" % (lv, str(message)[:200], source, line))

        def _on_cookie_added(self, cookie):
            """实时记录新写入的 Cookie（只记域名/名字/是否会话，不记值）。"""
            try:
                self._cookie_count = getattr(self, "_cookie_count", 0) + 1
                if self._cookie_count <= 40:
                    self._dbg("Cookie+ %s/%s%s" % (
                        cookie.domain(), cookie.name(),
                        " (会话)" if cookie.isSessionCookie() else ""))
            except Exception:
                pass

        def _log_profile_state(self):
            """记录 WebEngine Profile 的关键状态（是否 OTR / Cookie 是否落盘）。"""
            try:
                pr = self.view.page().profile()
                self._dbg("Profile: offTheRecord=%s cookiePolicy=%s storage=%s cache=%s" % (
                    pr.isOffTheRecord(), int(pr.persistentCookiesPolicy()),
                    pr.persistentStoragePath(), pr.cachePath()))
            except Exception as e:
                self._dbg("Profile 信息读取失败: %s" % e)
            if getattr(self, "_profile_err", ""):
                self._dbg("Profile 配置异常: %s" % self._profile_err)

        def _debug_dir(self):
            try:
                from .. import paths
                d = paths.LOGS_DIR / "uc_debug"
                d.mkdir(parents=True, exist_ok=True)
                return d
            except Exception:
                return None

        def snapshot(self, tag="snap"):
            """调试快照：页面截图 + HTML + 元素状态，全部落盘并写路径到日志。"""
            d = self._debug_dir()
            if d is None:
                self._dbg("快照失败：拿不到日志目录")
                return None
            ts = time.strftime("%Y%m%d-%H%M%S")
            safe = "".join(ch if (ch.isalnum() or ch in "-_") else "_"
                           for ch in str(tag))[:24]
            base = "%s_%s" % (ts, safe or "snap")
            try:
                pm = self.view.grab()
                png = d / (base + ".png")
                ok = pm.save(str(png), "PNG")
                self._dbg("快照: %s (%dx%d, save=%s)"
                          % (png.name, pm.width(), pm.height(), ok))
            except Exception as e:
                self._dbg("截图失败: %s" % e)
            try:
                html_path = d / (base + ".html")

                def got_html(html):
                    try:
                        html_path.write_text(html or "", encoding="utf-8")
                        self._dbg("HTML: %s (%d 字符)"
                                  % (html_path.name, len(html or "")))
                    except Exception as e:
                        self._dbg("HTML 保存失败: %s" % e)
                self.view.page().toHtml(got_html)
            except Exception as e:
                self._dbg("取 HTML 失败: %s" % e)
            self._dump("快照上下文")
            self._log_cookies()
            return base

        def _log_cookies(self):
            """把当前 Cookie 的 域名/名字 打进日志（**不打值**，只用于判断登录态）。"""
            try:
                store = self.view.page().profile().cookieStore()
                got = []

                def on_cookie(c):
                    try:
                        got.append("%s/%s" % (c.domain(), c.name()))
                    except Exception:
                        pass
                store.cookieAdded.connect(on_cookie)
                store.loadAllCookies()
                QTimer.singleShot(
                    800, lambda: self._dbg(
                        "Cookie(域名/名) %d 条: %s"
                        % (len(set(got)), ", ".join(sorted(set(got))[:25]))))
            except Exception as e:
                self._dbg("读 Cookie 失败: %s" % e)

        def _ensure_agreement(self, then=None):
            """自动勾选同意协议；失败时把原因显示出来（用户可手动勾）。"""
            def got(res):
                st = self._parse(res)
                if st.get("checked"):
                    self._set_status("已自动勾选「已阅读并同意」")
                elif st.get("msg"):
                    self._set_status(st.get("msg"))
                if then is not None:
                    then()
            self._run(login.js_ensure_agreement(), got)

        def set_download_dir(self, path):
            """站点/接口下载的保存目录（空 = 系统「下载」目录）。"""
            self._download_dir = str(path or "").strip()

        def _on_download_requested(self, item):
            """站点/接口触发的下载：用 QWebEngine 自己的会话下载到本地（带进度）。

            不能用外部浏览器：UC 的直链绑定当前登录会话，外部浏览器没有 Cookie，
            会返回 `RequestDeniedByCallback / require login [auth miss]`。
            """
            try:
                url = item.url().toString()
                name = item.suggestedFileName() or ""
            except Exception:
                url, name = "", ""
            if not getattr(self, "_logged_in", False):
                # 未登录时站点也会给出下载直链，但 CDN 会返回
                # RequestDeniedByCallback / require login；直接取消并引导登录。
                try:
                    item.cancel()
                except Exception:
                    pass
                self._set_status("下载需要登录：请先在站点侧边栏完成登录")
                if not getattr(self, "_headless_mode", False):
                    self.do_open_site_login()
                return
            target = self._download_dir
            if not target:
                try:
                    target = QStandardPaths.writableLocation(
                        QStandardPaths.DownloadLocation)
                except Exception:
                    target = ""
            if target:
                try:
                    Path(target).mkdir(parents=True, exist_ok=True)
                    item.setDownloadDirectory(target)
                except Exception as e:
                    self._dbg("设置下载目录失败：%s" % e)
            if name:
                try:
                    item.setDownloadFileName(name)
                except Exception:
                    pass
            label = name or (url.rsplit("/", 1)[-1][:60] if url else "文件")
            self._dl_last_report = 0

            def on_progress(received, total):
                # downloadProgress 是 (已收字节, 总字节)，不是百分比；
                # 进度只改状态栏文字，不 emit（否则主窗口日志会被 1% 一行刷屏）
                try:
                    pct = int(received * 100 / total) if total else 0
                    self.status_label.setText(
                        "下载中 %s：%d%%" % (label[:40], pct))
                    # 窗口被关掉/隐藏时，仍每 10% 往主窗口日志报一次进度
                    if not self.isVisible():
                        last = int(getattr(self, "_dl_last_report", -10))
                        if pct - last >= 10 or pct >= 100:
                            self._dl_last_report = pct
                            self.status.emit(
                                "下载中 %s：%d%%" % (label[:40], pct))
                except Exception:
                    pass

            def on_state(state):
                try:
                    self._pending_downloads = max(
                        0, int(getattr(self, "_pending_downloads", 0)) - 1)
                    if state == QWebEngineDownloadItem.DownloadCompleted:
                        path = ""
                        try:
                            path = item.path()
                        except Exception:
                            path = ""
                        self._set_status("下载完成：%s%s" % (
                            label[:40], (" -> " + path) if path else ""))
                    elif state == QWebEngineDownloadItem.DownloadInterrupted:
                        reason = ""
                        try:
                            reason = item.interruptReasonString()
                        except Exception:
                            reason = ""
                        self._set_status("下载失败：%s%s" % (
                            label[:40], ("（%s）" % reason) if reason else ""))
                except Exception:
                    pass

            try:
                item.downloadProgress.connect(on_progress)
                item.stateChanged.connect(on_state)
            except Exception:
                pass
            try:
                item.accept()
                self._pending_downloads += 1
                self._set_status("开始下载：%s（保存到 %s）"
                                 % (label[:40], target or "默认目录"))
            except Exception as e:
                self._set_status("启动下载失败：%s" % e)
            if url:
                self._dbg("in-app download: %s" % url[:160])

        def refresh_state(self):
            # 换会话阶段：页面是 fast.uc.cn，别让常规状态轮询覆盖进度提示
            if getattr(self, "_login_stage", "") == "exchange":
                return
            # 登录页上没有「全部下载」，别让 2 秒轮询去读分享页状态
            if self._on_login_page():
                self.btn_download.setEnabled(False)
                self._set_status("登录页：填手机号 → 获取验证码（拖滑块）→ 登录")
                # 登录成功后页面会 postMessage service ticket；顶层打开时父页面
                # 就是自己，ticket 会丢——这里主动取走并去换网页端会话。
                self._check_login_ticket()
                return
            # 有下载在跑：状态栏交给 downloadProgress，别被 2 秒轮询覆盖
            if getattr(self, "_pending_downloads", 0) > 0:
                return

            def cb_code(res):
                st = self._parse(res)
                pwd_id, passcode = self._share_ids()
                nav_login = bool(st.get("nav_login"))
                if st.get("need_code"):
                    # 提取码页是否登录都能填：这一步只是把分享密码交给页面，
                    # 不需要 UC 登录（登录只影响后续下载）。所以自动填码/弹小窗
                    # 不能因为 nav_login 而被跳过。
                    self._logged_in = not nav_login
                    self.btn_download.setEnabled(bool(pwd_id))
                    if passcode:
                        self._set_status("该分享需要提取码：已记住提取码，"
                                         "可点「② 全部下载」走接口")
                    elif nav_login:
                        self._set_status("该分享需要提取码（填码即可进入文件页，"
                                         "不需要登录）")
                    else:
                        self._set_status("该分享需要提取码（在上方小窗输入）")
                    url = self.current_share_url()
                    if url and getattr(self, "_code_asked", "") != url:
                        self._code_asked = url
                        self._dbg("提取码页：need_code=true, nav_login=%s, url=%s"
                                  % (nav_login, url))
                        self.code_required.emit()
                    return
                self._run(login.js_state(), cb)

            def cb(res):
                st = self._parse(res)
                if not st.get("ok"):
                    self._set_status(st.get("msg") or "无法读取页面状态")
                    return
                nav_login = bool(st.get("nav_login"))
                pwd_id, _pass = self._share_ids()
                self._logged_in = not nav_login
                # 接口下载不依赖页面上的「全部下载」按钮是否存在（分享需要提取码
                # 时页面只有密码框，按钮不会出现）；只要当前是分享页就允许点，
                # 未登录会在点击时明确提示并拉起站点登录面板。
                self.btn_download.setEnabled(bool(pwd_id))
                if st.get("download_btn"):
                    self._set_status("已就绪：可以点「② 全部下载」")
                elif nav_login:
                    self._set_status("未登录：点「① 打开登录面板」，或用上方助手登录")
                elif pwd_id:
                    self._set_status("已登录：可点「② 全部下载」走接口下载"
                                     "（需要提取码时会弹窗）")
                else:
                    self._set_status("页面还在加载…")
            self._run(login.js_share_code_state(), cb_code)

        # ---------------- 动作 ----------------
        def load_share(self, url):
            """加载分享页（一律改写成 fast.uc.cn 网页端）。

            drive.uc.cn 是「UC 客户端」引导页：它的登录面板与网页端不同，
            没有「手机登录」标签，助手点「填入并获取验证码」必然失败。
            这里统一改写成 canonical（fast 域），任何来源的链接都不会漏。
            """
            target = str(url or "").strip()
            self._share_passcode = ""
            try:
                rec = detect.parse_uc_share_url(target)
                if rec and rec.get("canonical"):
                    self._share_passcode = str(rec.get("pwd") or "").strip()
                    target = rec["canonical"]
            except Exception:
                pass
            self._share_url = target
            self._dl_active = False
            self._dl_waiting_code = False
            self.view.load(QUrl(target))
            self._timer.start()

        def reload(self):
            self.view.reload()

        # ---------------- 登录：直接导航到账号中心登录页 ----------------
        # 分享页上的登录表单在跨域 iframe 里，主文档脚本够不到；而同一条 URL
        # 单独打开时 #login_name / #sms_code / #send_sms_code / #submit_btn
        # 全在主文档、可直接驱动（真实 Edge 验证过）。所以登录时把整页导航过去，
        # 登录完成后再回到分享页（cookie 落在 .uc.cn，分享页随之变成已登录）。
        def _on_login_page(self):
            try:
                return login.is_login_url(self.view.url().toString())
            except Exception:
                return False

        def _back_to_share(self):
            url = getattr(self, "_share_url", "") or ""
            if url:
                self.view.load(QUrl(url))
                self._set_status("已返回分享页")
                self._timer.start()

        def do_open_site_login(self):
            """打开分享页自己的登录侧边栏（站点内 iframe），不再跳旧版登录页。"""
            self._phone_tab_retried = False
            if self._on_login_page() or not self._on_share_page():
                self._back_to_share()
                QTimer.singleShot(2500, self.do_open_site_login)
                return

            def opened(res):
                st = self._parse(res)
                self._dbg("open site login: %s"
                          % (res[:200] if isinstance(res, str) else res))
                if not st.get("ok"):
                    self._set_status("打开站点登录面板失败：%s"
                                     % (st.get("msg") or "未知原因"))
                    return
                self._set_status("已打开站点登录侧边栏："
                                 "请在弹层里手动完成手机号登录")
                # 侧边栏是异步渲染的：太快找「手机登录」标签会找不到（真机约 1.5~2s）
                QTimer.singleShot(2000, self._pick_phone_tab)

            self._run(login.js_open_login(), opened)

        def _pick_phone_tab(self):
            def got(res):
                st = self._parse(res)
                self._dbg("pick phone tab: %s"
                          % (res[:200] if isinstance(res, str) else res))
                if st.get("ok"):
                    self._set_status("已切到「手机登录」："
                                     "请在页面侧边栏里填写手机号/验证码")
                    return
                # 面板还没渲染完：再等一次（只重试一次，避免死循环）
                if not getattr(self, "_phone_tab_retried", False):
                    self._phone_tab_retried = True
                    QTimer.singleShot(1200, self._pick_phone_tab)
                    return
                self._phone_tab_retried = False
                self._set_status("请手动点登录弹层里的「手机登录」标签")
            self._run(login.js_pick_phone_tab(), got)

        def do_open_login(self):
            # 兼容旧调用点：一律走站点内登录侧边栏
            self.do_open_site_login()

        def do_send_code(self):
            # 旧版顶层登录助手已废弃：站点登录表单在跨域 iframe 里，主文档填不进去。
            self.do_open_site_login()
            self._set_status("请在站点登录侧边栏里手动填手机号并获取验证码")

        def do_login(self):
            self.do_open_site_login()
            self._set_status("请在站点登录侧边栏里手动完成登录")

        def _check_submit_called(self, code):
            """点击后看 submitForm 有没有真的被调到（QtWebEngine 里踩到过没进处理器）。"""
            def got(res):
                st = self._parse(res)
                calls = 0
                try:
                    calls = int(st.get("calls") or 0)
                except Exception:
                    calls = 0
                self._dbg("submitForm calls=%d args=%s err=%s"
                          % (calls, st.get("args"), st.get("err")))
                if calls > 0:
                    self._dump("提交后",
                               lambda _r: QTimer.singleShot(
                                   800, lambda: self._poll_login_result(3, code)))
                    return
                # 点击没进页面处理器 → 直接调用按钮的 onclick（等价于页面自己提交）
                self._set_status("点击没进页面处理器，改为直接调用页面提交…")
                self._run(login.js_submit_inline(),
                          lambda _r: QTimer.singleShot(
                              900, lambda: self._check_inline(code)))
            self._run(login.js_submit_count(), got)

        def _check_inline(self, code):
            def got(res):
                st = self._parse(res)
                calls = 0
                try:
                    calls = int(st.get("calls") or 0)
                except Exception:
                    calls = 0
                self._dbg("inline 后 submitForm calls=%d" % calls)
                if calls > 0:
                    self._dump("内联提交后",
                               lambda _r: QTimer.singleShot(
                                   800, lambda: self._poll_login_result(3, code)))
                    return
                self._set_status("自动提交无效：验证码已填好，"
                                 "请手动点页面上的「登录/注册」")
                self.snapshot("提交无效")
            self._run(login.js_submit_count(), got)

        def _poll_login_result(self, left, code="", captcha_wait=0):
            """提交后读页面：报错就明说，跳走了就回分享页，都不行才等下一轮。

            额外兜底：
            - 出现安全验证滑块（连点太多次会被风控）→ 提示用户手动拖，继续等；
            - 验证码**还留在输入框里**且没有滑块 → 说明提交没触发，用 Enter 再试一次。
            """
            if getattr(self, "_login_stage", ""):
                return
            if not self._on_login_page():
                self._back_to_share()
                return

            def got(res):
                self._dbg("poll(%d) | %s" % (left, res))
                st = self._parse(res)
                # 先看有没有 service ticket：页面 commit 成功后会把 ticket
                # postMessage 给「父页面」，顶层打开时父页面是自己（见
                # _hook_login_ticket）。有 ticket 就说明服务端已经登录成功，
                # 绝不能再走下面的「验证码还在框里 → Enter 重试」——那会拿已经
                # 被消费的短信码再提交一次，服务端返回「短信验证码无效或过期」，
                # 把真正的成功覆盖成报错。
                ticket = str(st.get("ticket") or "").strip()
                if ticket:
                    self._complete_login(ticket)
                    return
                if st.get("captcha"):
                    self._set_status("检测到安全验证：请把滑块拖到最右边（拖完会自动继续）")
                    if captcha_wait < 30:
                        QTimer.singleShot(
                            2000, lambda: self._poll_login_result(
                                left, code, captcha_wait + 1))
                    else:
                        self._set_status("安全验证一直未完成：请手动拖滑块后再点「登录」")
                        self.snapshot("安全验证超时")
                    return
                err = (st.get("error") or "").strip()
                if err:
                    self._set_status("登录未成功：%s（可重新获取验证码再试）" % err)
                    self.refresh_state()
                    return
                still_there = (st.get("code_value") or "").strip()
                if left == 3 and still_there:
                    self._set_status("提交似乎没触发（验证码仍在框里），改用 Enter 重试…")
                    self._dbg("验证码仍在框里 → 改用 Enter/兜底点击")
                    self._run(
                        login.js_submit_alt(),
                        lambda _r: QTimer.singleShot(
                            1200, lambda: self._poll_login_result(2, code)))
                    return
                if left <= 0:
                    self._set_status("已提交但页面既没报错也没跳转，"
                                     "请手动点页面上的「登录/注册」")
                    self.snapshot("登录无响应")
                    self.refresh_state()
                    return
                QTimer.singleShot(1200, lambda: self._poll_login_result(left - 1, code))

            # 把 ticket 与错误状态放在同一次读取里，避免两个异步回调竞态：
            # 先判断 ticket，再判断错误/滑块/验证码是否还在。
            js = ("(function(){var t='';try{t=window.__ucTicket||''}catch(e){};"
                  "var r=%s;try{var o=JSON.parse(r);o.ticket=t;return JSON.stringify(o)}"
                  "catch(e){return JSON.stringify({ok:false,ticket:t,msg:String(e)})}})()"
                  % login.js_login_error())
            self._run(js, got)

        # ---------------- 登录 ticket → fast.uc.cn 会话 ----------------
        # 背景（2026-12-09 真机抓包，Charles + CDP 双份）：
        #   CAS 登录页 commit 成功后返回 {"status":20000,...,"data":"sta<...>"}，
        #   页面执行 window.parent.postMessage(ticket, origin)。站点正常用法是把它
        #   嵌在 fast.uc.cn 的 iframe 里，由父页面 POST /api/info {"st":ticket}
        #   换取 fast.uc.cn 的登录 Cookie。我们顶层打开登录页时 window.parent
        #   就是自己，ticket 直接丢失 → 看起来「第一次点登录没反应」，第二次再点
        #   同一个短信码已被消费 → 「短信验证码无效或过期」。
        # 这里在登录页加载完成后覆盖 window.postMessage 截获 ticket，再自己完成
        # /api/info 交换，保留现有顶层登录面板的便利（手机号/验证码助手照旧）。
        def _hook_login_ticket(self):
            """在登录页里接管 window.postMessage，把 service ticket 存进 window。"""
            js = r"""
            (function(){
              if (window.__ucTicketHooked) return "already";
              window.__ucTicketHooked = true;
              var orig = window.postMessage;
              window.postMessage = function(data, target){
                  try {
                      var t = (typeof data === "string") ? data
                              : (data && data.ticket) || "";
                      if (t) window.__ucTicket = String(t);
                  } catch (e) {}
                  try { return orig.apply(window, arguments); } catch (e) {}
              };
              return "hooked";
            })()
            """
            self._run(js, lambda r: self._dbg("ticket hook: %s" % r))

        def _check_login_ticket(self):
            """读一次 window.__ucTicket；有就进入换会话流程。绝不抛异常。"""
            if getattr(self, "_login_stage", ""):
                return True

            def got(res):
                ticket = str(res or "").strip()
                if not ticket:
                    return
                self._dbg("截获 service ticket: %s…" % ticket[:20])
                self._complete_login(ticket)

            self._run("window.__ucTicket || ''", got)
            return False

        def _complete_login(self, ticket):
            """拿到 ticket 后：先打开 fast.uc.cn，再在它的源里调 /api/info 换会话。"""
            t = str(ticket or "").strip()
            if not t or getattr(self, "_login_stage", ""):
                return
            self._ticket = t
            self._login_stage = "exchange"
            self._set_status("登录成功，正在换取网页端会话…")
            try:
                self.view.load(QUrl(UC_HOME_URL))
            except Exception as e:
                self._login_stage = ""
                self._set_status("打开 UC 网页端失败：%s" % e)

        def _exchange_ticket(self):
            """在 fast.uc.cn 页面里用 fetch 完成 ticket → 会话 Cookie 的交换。"""
            ticket = str(getattr(self, "_ticket", "") or "")
            if not ticket or getattr(self, "_login_stage", "") != "exchange":
                return
            js = """
            (function(){
              if (window.__ucExchangeStarted) return "already";
              window.__ucExchangeStarted = true;
              window.__ucExchangeResult = null;
              fetch(%s, {
                method: "POST",
                credentials: "include",
                headers: {"Content-Type": "application/json"},
                body: JSON.stringify({st: %s})
              }).then(function(r){ return r.json(); })
                .then(function(j){ window.__ucExchangeResult = j; })
                .catch(function(e){ window.__ucExchangeResult = {error: String(e)}; });
              return "started";
            })()
            """ % (json.dumps(UC_INFO_URL), json.dumps(ticket))
            self._run(js, lambda r: self._dbg("exchange start: %s" % r))
            QTimer.singleShot(700, lambda: self._poll_exchange(12))

        def _poll_exchange(self, left):
            """轮询 /api/info 的结果；成功则回分享页。"""
            if getattr(self, "_login_stage", "") != "exchange":
                return

            def got(res):
                st = self._parse(res) if isinstance(res, str) else {}
                if not st:
                    if left <= 0:
                        self._login_stage = ""
                        self._set_status("换取网页端会话超时，请重新登录再试")
                        self.snapshot("换会话超时")
                        return
                    QTimer.singleShot(700, lambda: self._poll_exchange(left - 1))
                    return
                status = st.get("status")
                err = st.get("error")
                success = (st.get("success") is True) or (status in (20000, 200))
                if err or not success:
                    self._login_stage = ""
                    msg = (err or st.get("message") or st.get("msg")
                           or st.get("code") or ("status=%s" % status))
                    self._set_status("换取网页端会话失败：%s（可重新登录再试）" % msg)
                    self._dbg("exchange 结果: %s" % (res[:400] if isinstance(res, str) else res))
                    self.snapshot("换会话失败")
                    QTimer.singleShot(1200, self.refresh_state)
                    return
                self._dbg("换会话成功: %s" % (res[:300] if isinstance(res, str) else res))
                self._login_stage = ""
                self._logged_in = True
                self._set_status("登录成功，正在返回分享页…")
                url = str(getattr(self, "_share_url", "") or "") or UC_HOME_URL
                try:
                    self.view.load(QUrl(url))
                except Exception as e:
                    self._set_status("返回分享页失败：%s" % e)

            self._run(
                "window.__ucExchangeResult ? JSON.stringify(window.__ucExchangeResult) : ''",
                got)

        # ---------------- 提取码（小窗映射） ----------------
        def current_share_url(self):
            return getattr(self, "_share_url", "") or ""

        def _share_ids(self):
            """返回 (pwd_id, passcode)：接口下载用。取不到 pwd_id 时返回空串。"""
            url = str(getattr(self, "_share_url", "") or "").strip()
            if not url:
                return "", ""
            try:
                rec = detect.parse_uc_share_url(url)
            except Exception:
                rec = None
            if not rec:
                return "", ""
            return (str(rec.get("share_id") or ""),
                    str(getattr(self, "_share_passcode", "") or "").strip())

        def _after_code_ok(self):
            """提取码校验通过后：如果是「点全部下载才弹码」的流程，自动续跑接口下载。"""
            if getattr(self, "_dl_waiting_code", False):
                self._dl_waiting_code = False
                QTimer.singleShot(1500, self.do_download_all)

        def apply_code(self, code, _retry=True):
            """把提取码填进分享页。

            真机行为：填满正确位数后站点**自动校验**（错误码 2 秒内出现
            「文件密码有误」），所以不需要点「查看文件」；点击只作兜底。
            """
            code = str(code or "").strip()
            if not code:
                self.code_result.emit(False, "提取码为空")
                return
            # 接口下载也要用这个提取码（不再依赖页面是否已接受）
            self._share_passcode = code
            if self._on_login_page() or not self._on_share_page():
                if _retry:
                    self._back_to_share()
                    QTimer.singleShot(2500, lambda: self.apply_code(code, False))
                else:
                    self.code_result.emit(False, "分享页未就绪，请稍后重试")
                return

            def check2():
                def got(res):
                    st = self._parse(res)
                    if st.get("error"):
                        self._set_status("提取码错误，请重新输入")
                        self.code_result.emit(False, "提取码错误")
                    elif not st.get("need_code"):
                        self._set_status("已进入文件页")
                        self.code_result.emit(True, "已进入文件页")
                        self.refresh_state()
                    else:
                        self._set_status("提取码似乎不对，请重试")
                        self.code_result.emit(False, "未通过：请检查提取码")
                        self.snapshot("提取码未通过")
                self._run(login.js_share_code_state(), got)

            def check1():
                def got(res):
                    st = self._parse(res)
                    if st.get("error"):
                        self._set_status("提取码错误，请重新输入")
                        self.code_result.emit(False, "提取码错误")
                        return
                    if not st.get("need_code"):
                        self._set_status("已进入文件页")
                        self.code_result.emit(True, "已进入文件页")
                        self._after_code_ok()
                        self.refresh_state()
                        return
                    # 还在提取码页且没报错：兜底点一次「查看文件」再判
                    self._run(login.js_click_view(),
                              lambda _r: QTimer.singleShot(1500, check2))
                self._run(login.js_share_code_state(), got)

            def step_fill(res):
                st = self._parse(res)
                if not st.get("ok"):
                    msg = st.get("msg") or "填入提取码失败"
                    self._set_status(msg)
                    self.code_result.emit(False, msg)
                    return
                QTimer.singleShot(1800, check1)

            self._run(login.js_fill_share_code(code), step_fill)

        def _on_share_page(self):
            try:
                u = self.view.url().toString()
            except Exception:
                return False
            return bool(u) and not login.is_login_url(u)

        def do_download_all(self):
            """「全部下载」：优先走 pc-api 接口，不模拟页面点击。

            站点自己的按钮最终也是 POST /1/clouddrive/transfer/download，
            拿到 download_urls 后逐条交给下载器；这里直接调接口，Cookie 由当前
            fast.uc.cn 页面自动带上。接口失败不自动回退点击（避免重复建任务）。
            """
            if self._on_login_page():
                self._set_status("请先完成 UC 登录，再点「全部下载」")
                return
            pwd_id, passcode = self._share_ids()
            if not pwd_id:
                self._set_status("当前不是 UC 分享页，无法通过接口下载")
                return
            if not getattr(self, "_logged_in", False):
                if getattr(self, "_headless_mode", False):
                    self._set_status("无头模式未登录：请先关闭无头，有头登录一次")
                    return
                self._set_status("请先登录：点「① 打开登录面板（站点内）」")
                self.do_open_site_login()
                return
            if getattr(self, "_dl_active", False):
                self._set_status("接口下载任务进行中，请稍候…")
                return
            self._dl_active = True
            self._dl_waiting_code = False
            self._dl_pid = pwd_id
            self._dl_pass = passcode
            self._dl_poll_times = 1
            self._pending_downloads = 0
            self._set_status("正在通过接口创建下载任务…")
            self._download_api_request()
            QTimer.singleShot(700, lambda: self._poll_download_api(40))

        def _download_api_request(self):
            """在分享页里发起（或继续轮询）下载任务。"""
            try:
                js = download_api.build_js(self._dl_pid, self._dl_pass,
                                           self._dl_poll_times)
            except Exception as e:
                self._dl_active = False
                self._set_status("接口下载参数错误：%s" % e)
                return
            self._run(js, lambda r: self._dbg(
                "download api #%d: %s" % (self._dl_poll_times, r)))

        def _poll_download_api(self, left):
            if not getattr(self, "_dl_active", False):
                return

            def got(res):
                payload = self._parse(res) if isinstance(res, str) else {}
                if not payload:
                    if left <= 0:
                        self._dl_active = False
                        self._set_status("接口下载超时：没有拿到结果")
                        self.snapshot("接口下载超时")
                        return
                    QTimer.singleShot(
                        500, lambda: self._poll_download_api(left - 1))
                    return
                r = download_api.parse_result(payload)
                if r.get("need_login"):
                    self._dl_active = False
                    self._set_status("登录已过期或未登录，请重新登录后再试")
                    self.refresh_state()
                    return
                if r.get("need_code"):
                    self._dl_active = False
                    self._dl_waiting_code = True
                    self._set_status("该分享需要提取码，正在弹出输入框…")
                    try:
                        self.code_required.emit()
                    except Exception:
                        pass
                    return
                if r.get("pending"):
                    if left <= 0:
                        self._dl_active = False
                        self._set_status("接口下载任务超时：服务器一直未给出直链")
                        self.snapshot("接口下载任务超时")
                        return
                    self._dl_poll_times += 1
                    gap = int(r.get("gap") or 1000)
                    QTimer.singleShot(
                        gap, lambda: self._download_api_next(left - 1))
                    return
                if r.get("error") or not r.get("urls"):
                    self._dl_active = False
                    self._set_status("接口下载失败：%s"
                                     % (r.get("error") or "没有下载地址"))
                    self.snapshot("接口下载失败")
                    return
                urls = r["urls"]
                self._dl_active = False
                self._set_status("接口已返回 %d 个下载直链，开始站内下载…"
                                 % len(urls))
                for u in urls:
                    try:
                        self.view.page().download(QUrl(str(u)))
                    except Exception as e:
                        self._set_status("启动下载失败：%s" % e)
                QTimer.singleShot(1200, self.refresh_state)

            self._run("window.__ucDl ? JSON.stringify(window.__ucDl) : ''", got)

        def _download_api_next(self, left):
            """按 tq_gap 等待后，用 poll_times+1 再查一次任务状态。"""
            self._download_api_request()
            QTimer.singleShot(700, lambda: self._poll_download_api(left))

        def _warn_if_no_download(self):
            if self._pending_downloads:
                return

            def got(res):
                st = self._parse(res)
                if st.get("login_panel") or st.get("nav_login"):
                    self._set_status("没有捕获到下载：登录已过期或未登录——"
                                     "请点「① 打开登录面板」重新登录")
                else:
                    self._set_status("没有捕获到下载请求：请确认页面已加载完、"
                                     "并已点过「② 全部下载」")
                    self.snapshot("未捕获下载")
            self._run(login.js_state(), got)

        def _toggle_helper(self):
            if not getattr(self, "_helper_widgets", None):
                return
            visible = self.method_box.isVisible()
            for w in self._helper_widgets:
                w.setVisible(not visible)

        def _after(self, st, extra=""):
            msg = st.get("msg") or ("完成" if st.get("ok") else "操作失败")
            self._set_status(msg + (extra or ""))
            QTimer.singleShot(700, self.refresh_state)

        def closeEvent(self, ev):
            try:
                self._timer.stop()
            except Exception:
                pass
            super().closeEvent(ev)

else:  # pragma: no cover - 缺组件时的占位

    class UcBrowserWindow(QDialog):  # type: ignore[no-redef]
        """缺 PyQtWebEngine 时的占位：构造即报错，提示去装可选组件。"""

        def __init__(self, *a, **k):
            raise RuntimeError(
                "未安装可选组件 PyQtWebEngine，UC 网盘窗口不可用（%s）"
                % (_WEB_IMPORT_ERROR,))

class UcCodeDialog(QDialog):
    """UC 分享提取码小窗（与百度那套完全独立，只做「收码 → 交给页面」）。

    不依赖 PyQtWebEngine：没有浏览器组件时也能单独弹出（只是提交无处可去）。
    真机行为：UC 的提取码页填满正确位数后会**自动校验**，不需要再点「查看文件」，
    所以这里只负责收码，校验结果由 UcBrowserWindow 回写。
    """

    submitted = pyqtSignal(str)

    def __init__(self, parent=None, url="", hint=""):
        super().__init__(parent)
        self.setWindowTitle("UC 提取码")
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self.setFixedSize(460, 150)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 10)
        lay.setSpacing(8)

        self.url_label = QLabel(str(url or ""))
        self.url_label.setStyleSheet("color:#888;")
        self.url_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(self.url_label)

        row = QHBoxLayout()
        self.edit = QLineEdit(str(hint or ""))
        self.edit.setPlaceholderText("输入提取码（4 位字母/数字）")
        self.edit.setMaxLength(32)
        self.edit.returnPressed.connect(self._ok)
        row.addWidget(self.edit, 1)
        self.btn_ok = QPushButton("填入")
        self.btn_ok.clicked.connect(self._ok)
        row.addWidget(self.btn_ok)
        lay.addLayout(row)

        self.status_label = QLabel("")
        self.status_label.setWordWrap(True)
        lay.addWidget(self.status_label)

    def reset(self, url="", hint=""):
        self.url_label.setText(str(url or ""))
        self.edit.setText(str(hint or ""))
        self.edit.selectAll()
        self.status_label.setText("")

    def set_status(self, text):
        self.status_label.setText(str(text or ""))

    def _ok(self):
        code = self.edit.text().strip()
        if not code:
            self.set_status("请先输入提取码")
            return
        self.set_status("正在填入…")
        try:
            self.submitted.emit(code)
        except Exception as e:
            self.set_status("提交失败：%s" % e)
