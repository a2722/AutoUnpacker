# -*- coding: utf-8 -*-
"""剪贴板/二维码监控（Stage 6b 从 autounpacker.monitors 拆出）。

QRMonitor：剪贴板二维码识别 + 短文本临时密码捕获 + 网址信任门卫（黑白名单判定）；
轮询线程只负责「检测 + 入队」，单独的守护工作线程串行执行网络/子进程/浏览器等阻塞
I/O。本文件持有 QRMonitor 及其独占的探测状态/正则/过滤器；FolderWatcher 见
monitor/watcher.py；旧导入路径由 autounpacker.monitors 兼容 shim 保持可用。
"""
import os
import queue
import re
import sys
import threading
import time
import webbrowser
from collections import deque
from pathlib import Path

from .. import paths
from ..config import get_bool
from ..workers import worker_command
from ..trust import (_host_of, decide_host, remember_auto_domain)
# 网址边界识别统一走 utils（正向字符集 + 尾部标点规则只有一份）：剪贴板文本
# 「网址 + 中文说明/提取码」的截断见 utils.split_urls 的文档。
from ..utils import (split_urls, is_url_like, is_baidu_pan_url)


# 剪贴板/二维码可用性：改为惰性探测（首次用到时才 import 并缓存结果）。
# 目的：win32clipboard/PIL 在启动路径上不再加载，缩短冷启动时间；
# 依赖缺失时首轮轮询探测一次即记入标志，后续不再重复尝试。
#
# 为什么是对象不是 bool：monitors.py 的闸门（if cfg.get("qr_enabled") and
# QR_AVAILABLE and CLIPBOARD_AVAILABLE:）与 app.py 都是**按值导入**——模块里再
# `global QR_AVAILABLE = False` 传不到它们手里，快照永远是 True。用 _LiveFlag +
# __bool__ 让所有已导入的引用共享同一个对象：set() 即刻生效，而标识符名字与
# 「and QR_AVAILABLE and ...」的用法保持完全不变（源码扫描测试依赖原文）。
class _LiveFlag:
    """可刷新的可用性标记：bool(QR_AVAILABLE) 始终反映最新探测结果。

    之所以用对象而不是 bool：monitors.py 里那行闸门（if cfg.get("qr_enabled")
    and QR_AVAILABLE and CLIPBOARD_AVAILABLE:）是按源码文本被测试断言的，
    名字与用法必须保持不变；而 app.py / monitors.py 都是按值导入，直接把
    模块级名字重新赋值（global X = False）传不到它们手里。用对象 + __bool__
    即可让所有已导入的引用看到最新值。
    """
    __slots__ = ("_ok",)

    def __init__(self, ok=True):
        self._ok = bool(ok)

    def set(self, ok):
        self._ok = bool(ok)

    def __bool__(self):
        return self._ok

    def __repr__(self):
        return f"<LiveFlag {self._ok}>"


QR_AVAILABLE = _LiveFlag(True)
CLIPBOARD_AVAILABLE = _LiveFlag(True)
# 真正的解码引擎（cv2 / pyzbar）：惰性探测结果缓存在这个标记里（见 ensure_qr_deps）。
QR_DEPS_AVAILABLE = _LiveFlag(True)
_QR_PROBED = False
_CLIP_PROBED = False
_QR_DEPS_PROBED = False
# 「每进程只记一条」日志节流的共享锁：轮询线程（引擎探测）与工作线程
# （解码失败 / 未识别到内容）都可能走到 _mark_once。
_ONCE_LOCK = threading.Lock()
_QR_DEPS_LOGGED = False       # 「未安装 cv2 / pyzbar」提示只记一次
_DECODE_ERROR_LOGGED = False  # __DECODE_ERROR__ 逐图刷屏节流
_NO_QR_LOGGED = False         # 「解码成功但未识别到二维码内容」提示只记一次
_clipboard_mod = None   # 探测成功后缓存的 win32clipboard 模块
_imagegrab_mod = None   # 探测成功后缓存的 PIL.ImageGrab 模块
# 同一网址抓取失败的托盘提示去重窗口（秒）：force=True 重试会绕过 last_url 去重，
# 短时间反复复制同一网址也不该把托盘气泡刷屏；窗口内重复失败不再提示，首次必提示。
_URL_FAIL_NOTIFY_TTL = 120


class _ClipboardRace(OSError):
    """Win32 剪贴板竞态（良性）：可用性检查与读取之间剪贴板换了主人。

    别的进程 EmptyClipboard / 复制了别的格式 / 来源窗口销毁，都会让
    `GetClipboardData(CF_UNICODETEXT)` 在「刚才明明有文本」的前提下失败
    （典型文案 "Specified clipboard format is not available"，或 1418
    ERROR_CLIPBOARD_NOT_OPEN）。下一轮轮询自然就恢复了，因此：
      - 捕获路径**静默跳过本轮**，绝不记成用户可见的「临时密码捕获出错」；
      - 基线路径照旧按「读取失败」处理（置 _baseline_unread，吸收一次即可）。
    单独成一类，就是为了让这两条路径各自按上面对待，互不牵连。"""


# 良性竞态的错误码：0 = GetClipboardData 时格式已不在；1418 = 剪贴板已不在本线程手里
_CLIPBOARD_RACE_CODES = (0, 1418)
# 良性竞态的文案（系统语言不同，pywin32 给的是本地化文案 → 中英都认）
_CLIPBOARD_RACE_HINTS = ("format is not available",
                         "thread does not have a clipboard open",
                         "剪贴板格式", "没有打开的剪贴板")


def _is_clipboard_race_error(exc):
    """判定「Win32 剪贴板竞态」的唯一口径（pywin32 error / OSError 都适用）。"""
    try:
        args = getattr(exc, "args", None) or ()
        if args and args[0] in _CLIPBOARD_RACE_CODES:
            return True
    except Exception:
        pass
    text = str(exc)
    low = text.lower()
    for hint in _CLIPBOARD_RACE_HINTS:
        if hint.isascii():
            if hint in low:
                return True
        elif hint in text:
            return True
    return False


def _ensure_clipboard():
    """首次调用时探测剪贴板依赖；结果缓存到模块级标志。返回 (win32clipboard, ImageGrab)。

    可用性标记是 _LiveFlag 对象：这里 set() 置否，可被 monitors.py / app.py 那些
    按值导入的引用实时看到（它们在导入时拿到的是同一个对象）。"""
    global _QR_PROBED, _CLIP_PROBED, _clipboard_mod, _imagegrab_mod
    if not _CLIP_PROBED:
        _CLIP_PROBED = True
        try:
            import win32clipboard
            _clipboard_mod = win32clipboard
        except ImportError:
            CLIPBOARD_AVAILABLE.set(False)
            QR_AVAILABLE.set(False)
    if not _QR_PROBED:
        _QR_PROBED = True
        try:
            from PIL import ImageGrab
            _imagegrab_mod = ImageGrab
        except ImportError:
            QR_AVAILABLE.set(False)
    return _clipboard_mod, _imagegrab_mod


def _mark_once(flag_name):
    """把模块级「每进程只记一条」布尔标志置位；返回 True 表示本次是第一条。

    读改写用 _ONCE_LOCK 保护：轮询线程与工作线程都可能并发走到这里。
    flag_name 是模块级名字（如 "_QR_DEPS_LOGGED"），调用方按字面量传。"""
    with _ONCE_LOCK:
        if globals().get(flag_name):
            return False
        globals()[flag_name] = True
        return True


def ensure_qr_deps(hub=None):
    """惰性探测真正的解码引擎依赖（cv2 / pyzbar）；返回是否可用。

    与 _ensure_clipboard 同款惰性：首次调用才探测，结果缓存在 QR_DEPS_AVAILABLE
    （_LiveFlag）里，后续调用直接读缓存。

    只做 importlib.util.find_spec 查找，**绝不 import**：cv2/pyzbar 的原生库在
    极端输入下可能段错误/写坏堆（见 qr_decode 模块文档），只能在解码子进程里加载；
    主进程 import 它们等于把崩溃面带回常驻进程，也违背启动路径零加载的约定。

    缺依赖时把 QR_AVAILABLE 一并置否（monitors 的闸门随即停掉整条二维码链路），
    并在给了 hub 时记**一条**「未安装 …」日志（每进程至多一条），绝不逐图刷屏。
    传入 hub（或传 self.hub）由调用方决定；探测本身不依赖 hub。"""
    global _QR_DEPS_PROBED
    if not _QR_DEPS_PROBED:
        _QR_DEPS_PROBED = True
        from importlib.util import find_spec
        missing = []
        for name in ("cv2", "pyzbar"):
            try:
                if find_spec(name) is None:
                    missing.append(name)
            except Exception:
                missing.append(name)
        if missing:
            QR_DEPS_AVAILABLE.set(False)
            QR_AVAILABLE.set(False)
    if (not QR_DEPS_AVAILABLE and hub is not None
            and _mark_once("_QR_DEPS_LOGGED")):
        try:
            hub.log("未安装 cv2 / pyzbar，二维码识别已关闭"
                    "（pip install opencv-python pyzbar）")
        except Exception:
            pass
    return bool(QR_DEPS_AVAILABLE)


def _clipboard():
    """已探测到剪贴板依赖时返回 win32clipboard 模块，否则 None。"""
    if CLIPBOARD_AVAILABLE:
        return _clipboard_mod
    return None


def _imagegrab():
    """已探测到 PIL 时返回 ImageGrab 模块，否则 None。"""
    if QR_AVAILABLE:
        return _imagegrab_mod
    return None


# ==================== 剪贴板二维码识别 ====================
# 带这些扩展名的文本基本是文件名（如 示例图片.jpg / 画面.png），不是提取码
_FILE_EXT_RE = re.compile(
    r"\.(png|jpe?g|gif|bmp|webp|tiff?|svg|mp4|mkv|avi|mov|wmv|flv|"
    r"rar|zip|7z|tar|gz|txt|json|xml|lnk|exe|dll|msi|pdf|db|log|"
    r"vmd|pmx|pmd|fx|fxsub|dds)$", re.I)

# 一眼不是提取码的字符（用 \x22/\x27 写引号，避免转义地狱）：
# 中英文引号/括号。引号/括号包着的整段文本（如「"自动在浏览器中打开（二维码解出
# 的链接）"」）一律不是密码；CJK 表意文字与全角字符**不再**拦截——密码可以是
# 中文（「中文密码」「ＡＢＣ１２３」），有无中文/全角不证明它不是密码。
_NON_PASSWORD_CHARS_RE = re.compile(
    r"[\x22\x27()\[\]{}<>“”‘’（）【】〔〕《》「」『』]")
# 域名样文本（可带路径/查询）：pan.baidu / pan.baidu.com/s/1abc。
# 末段必须是字母 TLD（或 punycode）才像域名，否则 pass1.2 / v1.2.3 这类
# 「点号密码」会被误判成域名；另保留 IPv4 样文本（地址也不是密码）。
_DOMAIN_LIKE_RE = re.compile(
    r"^(?:[A-Za-z0-9_-]+(\.[A-Za-z0-9_-]+)*\.(?:[A-Za-z]{2,}|xn--[A-Za-z0-9-]+)"
    r"|\d{1,3}(?:\.\d{1,3}){3})([/?#].*)?$")
# 纯时间 / ISO-ish 日期：18:56:42 / 2026-09-18 / 2026/09/18
_TIME_LIKE_RE = re.compile(r"^\d{1,2}:\d{2}(:\d{2})?$")
_DATE_LIKE_RE = re.compile(r"^\d{4}[-/.]\d{1,2}[-/.]\d{1,2}$")
# 纯字母/下划线标识符形态（如 First_Project_）。
# 注意：该规则自 2026-09-19 起**不再**参与 _looks_like_non_password 判定
#（MyPassword 是合法密码）；常量保留只为兼容 monitors shim 的再导出面。
_IDENTIFIER_LIKE_RE = re.compile(r"^[A-Za-z_]+$")
# _extract_pwd_code 用：提取码在空白与句读标点处终止（「提取码：abcd。下一句」
# 只取 abcd）；首尾/内侧的中英文引号括号会被剥掉（「提取码："abcd"」→ abcd）。
_PWD_CODE_STOP = r"\s，。！？；：、…"
_PWD_CODE_WRAP = "\"'()[]{}<>“”‘’（）【】〔〕《》「」『』"
_PWD_CODE_RE = re.compile(
    r"(?:提取码|访问码|密\s*码|pwd|passcode|password|pass)"
    r"\s*[:：=]?\s*"
    r"([^" + _PWD_CODE_STOP + r"]{1,32})", re.I)
_PWD_CODE_WRAP_SPLIT_RE = re.compile("[" + re.escape(_PWD_CODE_WRAP) + "]")


def _looks_like_non_password(text):
    """宽松过滤（对应「智能过滤」子项）：只挡「明显不是密码」的文本。

    不含网址判断——网址由更宽松的父项「网址排除」负责。
    保留的判据（每一条都只拦「看着就不像密码」的形态）：
    - 空 / 多行（提取码都是单行）；
    - 含句读标点（，。！？；：、…）→ 是句子不是密码：中文句子必有标点，
      中文密码没有；
    - 含中英文引号/括号 → 引号/括号包着的整段文本一律不是密码；
    - 盘符 / UNC / // 网络路径、含反斜杠的路径样文本；
    - 带常见扩展名的文件名；
    - ≥8 个空白分词 → 标题/长句（真多词口令如「correct horse battery
      staple」只有 4 个词，必须存活）；
    - 去首尾空白后 >128 字符 → 超长文本（全模块唯一的长度上限）；
    - 纯时间（18:56:42）/ ISO-ish 日期（2026-09-18、2026/09/18）；
    - 域名样（pan.baidu、pan.baidu.com/s/1abc，含带路径）。

    刻意**不再**拦截（旧策略会误杀真密码）：CJK 表意文字与全角字符
    （「中文密码」「ＡＢＣ１２３」）、含点号样式（pass1.2）、纯字母下划线串
    （MyPassword）。

    本函数绝不抛异常：任何内部错误一律返回 True（保守地按「不是密码」处理，
    宁可漏记也不把垃圾写进临时密码/密码本）。"""
    try:
        t = "" if text is None else str(text)
        t = t.strip()
        # 引号/括号在「去首尾引号」之前判：带引号的整段文本
        #（如「"自动在浏览器中打开（二维码解出的链接）"」）一律不是密码。
        if _NON_PASSWORD_CHARS_RE.search(t):
            return True
        t = t.strip('"').strip("'").strip()
        if not t:
            return True
        if "\n" in t or "\r" in t:
            return True                                       # 提取码都是单行
        if any(c in t for c in "，。！？；：、…"):
            return True                                       # 含句读标点 → 是句子不是提取码
        if (re.match(r"^[A-Za-z]:[\\/]", t) or t.startswith("\\\\")
                or t.startswith("//")):
            return True                                       # 盘符 / UNC / 网络路径
        if "\\" in t and re.search(r"[A-Za-z]", t):
            return True                                       # 含反斜杠的路径样文本
        if _FILE_EXT_RE.search(t):
            return True                                       # 带常见扩展名的文件名
        if len([w for w in re.split(r"\s+", t) if w]) >= 8:
            return True                                       # ≥8 个空白分词 → 标题/长句
        if len(t) > 128:
            return True                                       # 超长文本不是密码（统一上限 128）
        if _TIME_LIKE_RE.match(t) or _DATE_LIKE_RE.match(t):
            return True                                       # 纯时间 / ISO 日期
        if _DOMAIN_LIKE_RE.match(t):
            return True                                       # 域名样（含带路径的链接文本）
        return False
    except Exception:
        return True


def _should_capture_temp_password(text, cfg):
    """剪贴板文本是否记为临时密码（父子两级过滤）。

    - 父（宽松）url_exclude_temp_password：带 :// 的网址不记；关闭则照单全收。
    - 子（宽松）temp_password_filter：在父级基础上再按 _looks_like_non_password
      排除多行/句读/引号括号/路径/文件名/时间日期/域名/≥8 分词/超长等「明显不是
      密码」的文本；长度上限只有 _looks_like_non_password 里那一处（去首尾空白
      后 >128），不再另设 <60 的旧上限。
    子项默认关（配置默认 False）：默认照单全收，只有用户显式开启才过滤。
    本函数绝不抛异常：内部错误按「不记」处理（宁可不捕获，也不污染密码本）。
    """
    try:
        t = "" if text is None else str(text)
        if not get_bool(cfg, "url_exclude_temp_password", True):
            return True                                   # 父关 → 照单全收
        if "://" in t.strip():
            return False                                  # 父级：网址不记
        if get_bool(cfg, "temp_password_filter", False):
            return not _looks_like_non_password(t)        # 子开才过滤（长度上限在 looks 内）
        return True
    except Exception:
        return False


def _state_get(state, key, default=None):
    """读单个配置键：优先用 State.get（只取该键，不做整份深拷贝）；仅对只实现
    snapshot() 的轻量 state 替身（测试桩）回退到整份快照。生产环境的 State 始终
    走前一分支，因此轮询热路径不再每 tick 深拷贝整份配置。"""
    getter = getattr(state, "get", None)
    if callable(getter):
        return getter(key, default)
    return state.snapshot().get(key, default)


class QRMonitor(threading.Thread):
    """剪贴板监控：轮询线程只「检测 + 入队」，单独工作线程串行执行阻塞 I/O。

    两线程模型（D8 option C）：
    - 轮询线程（run/_poll_once，每 0.5s 一次）：快照配置、排空信任放行队列、
      捕获剪贴板文本、按 md5 去重检测剪贴板图片，全部只做轻量操作并转为工作项
      入队；不发起任何网络/子进程/浏览器调用。这样检测循环始终快速返回，
      _recent_texts 得以连续喂入（依赖它的「最近提取码回退」功能才不会被卡住）。
    - 工作线程（_worker_loop，单个守护线程）：从 task_q 串行取任务，执行
      _maybe_process_url/_decode_qr/_set_clipboard/_open_browser 等阻塞 I/O。
      工作项严格 FIFO，处理顺序与旧单线程实现一致。

    task_q 工作项格式：
      ("text", text)            -> _maybe_process_url(text)
      ("image", image)          -> _decode_qr(image) + _handle_decoded_texts(texts)
      ("grant", url, purpose)   -> purpose=="fetch" 时强制拉取，否则打开浏览器
    """
    def __init__(self, state, hub, pauser=None):
        super().__init__(daemon=True)
        self.state = state
        self.hub = hub
        self.pauser = pauser
        self.last_hash = None
        self.last_text = None
        self.last_url = None  # 最近尝试访问的网址（避免同一网址重复拉取）
        # 网址抓取失败托盘提示的去重表：normalized url -> 上次提示时间戳。
        # 仅用于「不要对同一失败网址刷屏」，首次失败一定提示（见 _report_url_failed）。
        self._url_fail_notify_at = {}
        self.qr_worker_path = paths.WORKERS_DIR / "qr_worker.py"          # 解码子进程脚本
        self.clipboard_worker_path = paths.WORKERS_DIR / "clipboard_worker.py"  # 剪贴板写入子进程脚本
        # 最近捕获的非图片剪贴板内容（如用户复制二维码前复制的提取码）
        self._recent_texts = deque(maxlen=20)
        # 连续复制「码 ↔ 链接」配对（真机 2026-12-18 19:00）：当前工作项对应的
        # 「链接被复制那一刻」时间戳（worker 置 → _dispatch_baidu_share 取），
        # 以及已经配给某条链接的码时间戳（一个码只用一次）。
        self._cur_link_ts = None
        self._share_link_ts = {}
        self._used_code_ts = set()
        # 工作队列：轮询线程只负责「检测 + 入队」，工作线程串行执行阻塞 I/O。
        # maxsize=8 用于限制内存；满队列由 _enqueue 淘汰最旧一项处理，绝不阻塞/抛异常。
        self.task_q = queue.Queue(maxsize=8)
        self._hist_lock = threading.Lock()   # 保护 last_text/_recent_texts（轮询线程与工作线程共享）
        self._queue_full_logged = False      # 满队列日志节流标志（每段溢出只记一次）
        # 「静默复制」正在写入剪贴板的文本：写入成功前置位，防止自写内容被轮询
        # 线程当成用户输入（详见 _copy_silently）。None=当前无静默写入。
        self._silent_write = None
        # 启动基线（用户规则：程序启动那一次摸到的剪贴板内容必须忽略，只有启动
        # **之后**复制的内容才处理）：start() 一次性把现有文本/图片记为已见值，
        # 零副作用。剪贴板读不到时 _baseline_unread 置位，由 _poll_once 在成功
        # 吸收一次之前跳过捕获（见 _read_baseline_now）。
        self._baseline_primed = False
        self._baseline_unread = False
        self._baseline_fail_logged = False
        # 百度分享链接的解析队列 + 独立线程：抓分享页（单次最长 8s、失败还重试）
        # 绝不能挡在 task_q 前面。真机 2026-12-04：连粘两条百度再粘一条 UC，
        # UC 的「正在打开」等了半分钟——因为它排在百度抓页后面串行执行。
        # 单 worker 串行消费，天然保留「先复制的先解析」顺序；UC/其它链接走
        # task_q 里的快路径，立刻处理。
        self._share_q = queue.Queue()
        self._share_pending = set()      # 已在队列/解析中的链接（去重）
        self._share_lock = threading.Lock()
        self._share_worker_started = False

    def start(self):
        """启动轮询线程；启动前先把当前剪贴板内容记为「已见基线」（一次性）。

        用户规则：程序启动那一次摸到的剪贴板内容必须忽略——只有启动**之后**
        复制的内容才处理。基线读取放在 start() 而不是 run() 里的原因：必须保证
        读取**先于**轮询线程的第一次捕获完成，否则「start() 返回后立刻复制」会
        与基线读取赛跑。读取失败绝不阻断启动（见 _read_baseline_now）。"""
        self._prime_baseline_once()
        super().start()

    def _prime_baseline_once(self):
        """一次性启动基线：无论成功失败都只执行一次；失败置 _baseline_unread。

        监听总开关关闭（clipboard_enabled=False）时同样只执行一次但不读剪贴板：
        置 _baseline_unread。代价：关闭期间复制的内容会在用户重新打开监听后的
        第一轮被吸收为基线（不处理）——宁可漏掉那一次，也绝不在关闭状态下读取。"""
        if getattr(self, "_baseline_primed", False):
            return
        self._baseline_primed = True
        if not _state_get(self.state, "clipboard_enabled", True):
            # 监听关闭：启动这次不读剪贴板（隐私）。置 _baseline_unread，等用户真正
            # 打开监听后的第一轮把当时剪贴板内容吸收为基线，而不是当成新复制去处理。
            self._baseline_unread = True
            return
        if not self._read_baseline_now():
            self._baseline_unread = True

    def _read_baseline_now(self):
        """读一次剪贴板并写入启动基线（last_text / last_url / last_hash），零副作用。

        只读、只记「已见」：不写剪贴板、不入队、不记临时密码、不 append
        _recent_texts、不记「已捕获」日志。剪贴板没有文本也没有图片时不设任何
        基线值（启动后第一次真实复制照常处理）。读取失败返回 False 并最多记
        一行日志；调用方在成功吸收一次之前跳过捕获，读不到也绝不把旧内容当新。"""
        try:
            wc, ig = _ensure_clipboard()
            if wc is None:
                return True    # 剪贴板依赖不可用：捕获路径本身也会短路
            try:
                text = self._read_clipboard_text(wc)
            except Exception as e:
                self._log_baseline_failure(e)
                return False
            if text:
                with self._hist_lock:
                    self.last_text = text
                    self.last_url = text
            if ig is not None and wc.IsClipboardFormatAvailable(wc.CF_DIB):
                try:
                    image = ig.grabclipboard()
                    # 仅处理真实 PIL 图片（CF_HDROP 时返回路径列表），与 _process 同判据
                    if image is not None and hasattr(image, "save"):
                        self.last_hash = self._image_md5(image)
                except Exception:
                    pass   # 图片侧基线失败不阻断文本基线；捕获路径自带去重与错误日志
            return True
        except Exception as e:
            self._log_baseline_failure(e)
            return False

    def _log_baseline_failure(self, err):
        """启动基线读取失败的日志：每个实例至多一行，绝不抛异常。"""
        if getattr(self, "_baseline_fail_logged", False):
            return
        self._baseline_fail_logged = True
        try:
            self.hub.log("剪贴板初始基线读取失败，启动前的剪贴板内容将不被处理: "
                         f"{err}")
        except Exception:
            pass

    def run(self):
        # 工作线程只启动一次：所有阻塞 I/O（网络/子进程/浏览器）都在它里面串行
        # 执行，保证本轮询循环每 0.5s 都能持续检测剪贴板变化。
        threading.Thread(target=self._worker_loop, daemon=True).start()
        while True:
            # 只读本轮真正用到的两个开关，不再对整份配置做深拷贝
            # （旧实现每 0.5s 走一次 snapshot 的 JSON round-trip）。
            # 缺键时 state.get 返回 None，与 snapshot().get(key) 的取值一致。
            cfg = {
                "qr_url_enabled": _state_get(self.state, "qr_url_enabled"),
                "qr_enabled": _state_get(self.state, "qr_enabled"),
            }
            self._poll_once(cfg)
            time.sleep(0.5)

    def _poll_once(self, cfg):
        """执行一轮轮询：只做「检测 + 入队」，绝不发起网络/子进程/浏览器 I/O。

        轮询线程职责：
        - 排空 url_grant_q，把用户的信任放行请求转为工作项入队（不受暂停影响）
        - 暂停门控下：捕获剪贴板文本、按 md5 去重检测剪贴板图片，命中即入队
        真正的耗时操作交给 _worker_loop 串行执行，因此本方法始终快速返回，
        _recent_texts 得以连续喂入（最近提取码回退功能依赖它）。"""
        # 处理用户信任确认后的放行请求（主窗口决策回调写入 url_grant_q）
        while True:
            try:
                gurl, gpurpose = self.hub.url_grant_q.get_nowait()
            except queue.Empty:
                break
            self._enqueue(("grant", gurl, gpurpose))
        # 排空「静默复制」请求（主窗口点击日志链接后写入 hub.clip_echo_q）。写法与
        # url_grant_q 同款；getattr 兼容没有该属性的测试桩 hub。
        clip_q = getattr(self.hub, "clip_echo_q", None)
        if clip_q is not None:
            while True:
                try:
                    curl = clip_q.get_nowait()
                except queue.Empty:
                    break
                self._enqueue(("clipcopy", curl))
        # 暂停 = 原「停止监听」：剪贴板/二维码监控一并停止
        # 总开关 clipboard_enabled=False 时同样整块短路：本程序完全不读取剪贴板
        # （隐私）；上面 url_grant_q / clip_echo_q 的排空保持无条件执行——剪贴板
        # **写入**（如日志链接静默复制）绝不受监听开关影响。
        if (self.state.running and not (self.pauser is not None
                                        and self.pauser.is_paused())
                and _state_get(self.state, "clipboard_enabled", True)):
            try:
                if getattr(self, "_baseline_unread", False):
                    if self._read_baseline_now():
                        self._baseline_unread = False
                    else:
                        # 启动基线还没读到（剪贴板被占用）：本轮不进入捕获，
                        # 宁可延后，也不把启动前就在剪贴板里的内容当新复制。
                        return
                new_text = self._capture_text_password()
                if cfg.get("qr_url_enabled") and QR_AVAILABLE and new_text:
                    self._enqueue(("text", new_text))
                if cfg.get("qr_enabled") and QR_AVAILABLE and CLIPBOARD_AVAILABLE:
                    wc, ig = _ensure_clipboard()
                    # 引擎依赖（cv2/pyzbar）缺失时不再检测剪贴板图片：
                    # ensure_qr_deps 已把 QR_AVAILABLE 置否，下一轮闸门直接短路；
                    # 「未安装 …」日志由探测处每进程只记一条。
                    if (wc is not None and ig is not None
                            and self._qr_deps_ready()):
                        if wc.IsClipboardFormatAvailable(wc.CF_DIB):
                            image = ig.grabclipboard()
                            # 仅处理真实 PIL 图片：CF_HDROP（如资源管理器复制文件）时
                            # grabclipboard() 返回文件路径字符串列表而非图像，直接跳过。
                            if image is not None and hasattr(image, "save"):
                                self._process(image)
            except Exception as e:
                self.hub.log(f"剪贴板监控出错: {e}")

    def _worker_loop(self):
        """工作线程：串行消费 task_q，执行所有阻塞 I/O。

        与轮询线程分离的原因见类文档。broad try/except 保证任何单个任务失败都
        不会让工作线程退出（否则后续任务将永远无人处理）。工作项严格 FIFO。"""
        while True:
            item = self.task_q.get()
            try:
                kind = item[0]
                if kind == "text":
                    # 该文本被复制那一刻的时间戳（连续复制码↔链接的配对锚点）
                    self._cur_link_ts = self._text_copy_ts(item[1])
                    self._maybe_process_url(item[1])
                elif kind == "image":
                    # 剪贴板图片的复制时刻（_process 入队时带上；旧 2 元组无 ts）
                    self._cur_link_ts = (item[2] if len(item) > 2 else None)
                    texts = self._decode_qr(item[1])
                    self._handle_decoded_texts(texts)
                elif kind == "grant":
                    try:
                        if item[2] == "fetch":
                            self._maybe_process_url(item[1], force=True)
                        else:
                            self._open_browser(item[1])
                    except Exception as e:
                        self.hub.log(f"信任放行执行失败: {e}")
                elif kind == "clipcopy":
                    # 日志链接的「静默复制」：写剪贴板但绝不被本程序当成新输入
                    self._copy_silently(item[1])
            except Exception as e:
                self.hub.log(f"剪贴板监控出错: {e}")
            finally:
                self._cur_link_ts = None
                # 分享输入在途计数：处理完（含分享记录写入）才归还；clipcopy 等
                # 不可能产出 share_link 的项不计，见 _share_input_counted。
                if self._share_input_counted(item):
                    self._share_input_end()
                self.task_q.task_done()

    def _enqueue(self, item):
        """把工作项放入 task_q；队列满时淘汰**最旧**的一项，绝不抛异常给调用者。

        队列满时必须在「丢最旧」与「丢最新」之间选。丢最新会掐死用户刚触发的
        操作（刚复制的分享链接、刚确认的信任放行）；而且 last_text/last_hash 是
        在入队之前就推进的，被丢掉之后「再复制一遍」也会被去重跳过、无法补救。
        因此这里淘汰最旧的一项，保证最新的用户操作一定被处理。

        满队列日志只在一次「溢出连续段」里记一条，恢复正常入队后复位标志。"""
        counted = self._share_input_counted(item)
        if counted:
            self._share_input_begin()
        try:
            self.task_q.put_nowait(item)
            self._queue_full_logged = False
            return
        except queue.Full:
            pass
        evicted = False
        try:
            old = self.task_q.get_nowait()   # 淘汰最旧的一项
            self.task_q.task_done()          # 与被淘汰项配平 unfinished_tasks
            if self._share_input_counted(old):
                self._share_input_end()      # 被淘汰项不会再经 worker → 就地归还计数
            self.task_q.put_nowait(item)     # 单消费者只出不进，此处不会再 Full
            evicted = True
        except (queue.Empty, queue.Full):
            if counted:
                self._share_input_end()      # 本项未能入队 → 归还计数（绝不悬空）
        if not self._queue_full_logged:
            self._queue_full_logged = True
            self.hub.log("剪贴板处理队列已满，已淘汰最旧的一项" if evicted
                         else "剪贴板处理队列已满，本次任务已丢弃")

    @staticmethod
    def _share_input_counted(item):
        """该工作项是否计入「分享输入在途」：text / image / 信任放行的抓取。

        clipcopy（日志链接静默复制）不可能产出 share_link，刻意不计——否则一次
        复制就会让手势误以为「有解析在途」而白白等待。绝不抛异常。"""
        try:
            kind = item[0]
            if kind in ("text", "image"):
                return True
            return kind == "grant" and len(item) > 2 and item[2] == "fetch"
        except Exception:
            return False

    def _share_input_begin(self):
        """把「分享输入在途」+1（hub 桩没有该能力时静默跳过）。绝不抛异常。"""
        try:
            fn = getattr(self.hub, "share_input_begin", None)
            if callable(fn):
                fn()
        except Exception:
            pass

    def _share_input_end(self):
        """把「分享输入在途」-1（hub 桩没有该能力时静默跳过）。绝不抛异常。"""
        try:
            fn = getattr(self.hub, "share_input_end", None)
            if callable(fn):
                fn()
        except Exception:
            pass

    def _capture_text_password(self):
        """监控剪贴板文本：按过滤策略存入临时密码；同时记录最近的非图片内容
        到 _recent_texts（供二维码触发后恢复提取码到剪贴板用）。

        长度策略：去首尾空白后 >128 字符一律不捕获（见 _looks_like_non_password）；
        「智能过滤」默认关，开启后按 _should_capture_temp_password 判定。

        返回本次新出现的文本（供网址二维码识别用），无新文本返回 None。"""
        if not CLIPBOARD_AVAILABLE:
            return None
        wc, _ = _ensure_clipboard()
        if wc is None:
            return None
        try:
            text = self._read_clipboard_text(wc)
            if not text:
                return None
            # last_text / _recent_texts 由轮询线程（此处）与工作线程
            # （_restore_last_text）共享，统一用 _hist_lock 保护；临界区内不做任何
            # 耗时操作，避免卡住另一线程。
            with self._hist_lock:
                # text == _silent_write：这是本程序刚静默写入剪贴板的内容，绝不当
                # 成用户输入（写剪贴板与置位 last_text 之间的瞬时窗口也由它兜住）。
                if (not text or text == self.last_text
                        or text == getattr(self, "_silent_write", None)):
                    return None
                self.last_text = text
                self._recent_texts.append((time.time(), text[:200]))
            # 只读本判定用到的两个开关，避免整份配置深拷贝（见 State.get）。
            # bool(...) 与 get_bool 语义一致：缺省分别取 True / False。
            cfg = {
                "url_exclude_temp_password":
                    bool(_state_get(self.state, "url_exclude_temp_password", True)),
                "temp_password_filter":
                    bool(_state_get(self.state, "temp_password_filter", False)),
            }
            # 是否记录为临时密码：受「智能过滤」「网址排除」两个开关控制
            if _should_capture_temp_password(text, cfg):
                added = self.state.add_temp_password(text)
                if added:
                    self.hub.log(f"已捕获临时密码: {text}")
                    if self.state.auto_add():
                        self.state.add_long_password(text)
                        self.hub.log(f"已自动加入长期密码本: {text}")
            return text
        except _ClipboardRace:
            # 良性竞态（剪贴板在读取瞬间换了主人）：本轮没有文本可捕获，直接跳过。
            # 绝不记「临时密码捕获出错」—— 那不是错，下一轮轮询就恢复；真机见过的
            # 误报：「临时密码捕获出错: Specified clipboard format is not available」。
            return None
        except Exception as e:
            self.hub.log(f"临时密码捕获出错: {e}")
            return None

    @staticmethod
    def _read_clipboard_text(wc):
        """从 win32clipboard 读剪贴板文本（strip 后）；无文本返回 None，读取失败抛异常。

        启动基线（_read_baseline_now）与捕获路径（_capture_text_password）共用
        同一份读取步骤：CF_UNICODETEXT 判定 → OpenClipboard 重试（其他进程短暂
        占用剪贴板时报"拒绝访问"error 5，重试几次通常能成功；全部失败才会放弃
        本轮，下次轮询再试）→ GetClipboardData → strip。异常语义交给调用方：
        捕获路径记「临时密码捕获出错」并跳过本轮；基线路径据此进入
        _baseline_unread 吸收模式。"""
        if not wc.IsClipboardFormatAvailable(wc.CF_UNICODETEXT):
            return None
        opened = False
        for _ in range(4):
            try:
                wc.OpenClipboard()
                opened = True
                break
            except Exception:
                time.sleep(0.15)
        if not opened:
            raise OSError("OpenClipboard 重试失败（剪贴板被其他进程占用）")
        try:
            text = wc.GetClipboardData(wc.CF_UNICODETEXT)
        except Exception as e:
            # 读取这一步也会撞竞态：上面 IsClipboardFormatAvailable 到真正取数据之间，
            # 剪贴板所有者换了（别的进程 EmptyClipboard / 复制了别的格式 / 来源窗口
            # 销毁）—— Win32 报「Specified clipboard format is not available」或 1418。
            # 良性竞态：本轮没文本可读，下一轮轮询自然恢复；单独立类，交给调用方
            # 各自处置（捕获路径静默跳过；基线路径照旧进入吸收模式）。
            if _is_clipboard_race_error(e):
                raise _ClipboardRace(str(e)) from e
            raise
        finally:
            try:
                wc.CloseClipboard()
            except Exception as e:
                # 1418 ERROR_CLIPBOARD_NOT_OPEN：OpenClipboard 明明成功、关的时候
                # 剪贴板却已不在（来源程序退出 / 其它进程 EmptyClipboard / 剪贴板
                # 所有者销毁窗口都会这样），属于 Win32 上的良性竞态。此时数据已经
                # 读到了，绝不能因此把本轮结果丢掉、更不能记成「临时密码捕获出错」。
                # 只放过 1418：其它关闭失败可能意味着「真的没关掉」，绝不能吞——
                # 吞了会让本线程（长期存活）一直占着剪贴板，才是真的霸占。
                if (getattr(e, "args", None) or (None,))[0] != 1418:
                    raise
        if not text:
            return None
        return text.strip()

    def _set_clipboard(self, text):
        """把文本写入剪贴板（替换当前内容）。失败返回 False。

        在独立子进程执行：win32clipboard.SetClipboardData 的原生层在
        并发/特殊输入下可能堆损坏（0xc0000374）导致整个程序闪退，
        隔离后崩溃只影响子进程，主程序不受影响。"""
        if not CLIPBOARD_AVAILABLE or not text:
            return False
        import subprocess
        try:
            proc = subprocess.run(
                worker_command("clipboard"),
                timeout=8, input=text.encode("utf-8"),
                capture_output=True, creationflags=0x08000000,  # CREATE_NO_WINDOW
            )
            return proc.returncode == 0
        except Exception:
            return False

    def _copy_silently(self, text):
        """日志链接点击的「静默复制」：写剪贴板但**绝不**被本程序当作新输入处理。

        关键在本次自写期间 `_silent_write` 的置位（见下方失败语义）：轮询线程
        _capture_text_password 读到同一内容时，`text == self.last_text` 或
        `text == self._silent_write` 都会直接 return None —— 因此这次自写**不会**：
          ① 被记录为临时密码；② append 进 _recent_texts（最近提取码候选）；
          ③ 由 _poll_once 入队走 _maybe_process_url（网址信任询问/抓取/百度分享）。
        不要把它 append 进 _recent_texts，也不要加其它副作用。

        失败语义（本轮修复）：先写剪贴板，**成功才**推进 last_text/last_url；
        失败则不推进——否则用户之后真的手动复制同一个 URL 会被静默忽略，旧剪贴板
        内容也可能被重处理一次。自写内容不会被当成用户输入的保证：
          - 写之前先在 _hist_lock 内把 text 放进 `_silent_write`；轮询线程的
            `_capture_text_password` 在同一把锁内同时检查 last_text 与 `_silent_write`，
            命中任一即 return None；
          - 写成功后，在**同一次持锁**内先置 last_text/last_url、再把 `_silent_write`
            清空。轮询线程要么在清空前看到 `_silent_write`、要么在清空后看到
            last_text，两态都被同一把锁串起来，不存在「既未置位、又未标记」的窗口；
          - 写失败时剪贴板内容未变（仍是旧内容），`_silent_write` 清空、last_text 保持
            不变，旧内容仍由 last_text 去重抑制，且用户真的再复制该 URL 时不会被漏掉。
        """
        with self._hist_lock:
            self._silent_write = text
        ok = self._set_clipboard(text)
        with self._hist_lock:
            if ok:
                self.last_text = text
                self.last_url = text
            self._silent_write = None
        try:
            self.hub.q.put({"type": "clip_done", "url": text, "ok": bool(ok)})
        except Exception:
            pass

    def _restore_last_text(self):
        """把最近捕获的非图片剪贴板内容（如提取码）写回剪贴板，方便直接 Ctrl+V。

        _recent_texts / last_text 与轮询线程共享，用 _hist_lock 保护；锁只包住
        「取队尾 + 出队」这一步，_set_clipboard 的阻塞调用留在锁外，避免轮询
        线程被卡住。

        迭代次数以进入时的条数为上限：轮询线程在循环期间仍会持续 append，不设
        上限时（旧实现同线程读写，不会发生）写剪贴板持续失败 + 持续复制会让这里
        迟迟不退出，饿死队列里的其它任务。"""
        with self._hist_lock:
            pending = len(self._recent_texts)
        while pending > 0:
            pending -= 1
            with self._hist_lock:
                if not self._recent_texts:
                    break
                _, text = self._recent_texts[-1]
                self._recent_texts.pop()
                if text:
                    self.last_text = text  # 避免下一轮把它当新内容重复记录
            if not text:
                continue
            if self._set_clipboard(text):
                self.hub.log(f"已把最近的非图片复制内容写回剪贴板: {text[:40]}")
                return
        self.hub.log("没有可恢复的最近文本")

    def _history(self):
        """返回最近的非图片剪贴板文本快照 [(t, text), ...]（临时密码回退用，需持锁取副本）。"""
        with self._hist_lock:
            return list(self._recent_texts)

    def _text_copy_ts(self, text):
        """该文本被复制/捕获那一刻的时间戳（_recent_texts 里最近一条同文）；找不到 None。

        连续复制「码 ↔ 链接」配对的锚点：取链接（或图床 URL）在剪贴板里被捕获的
        时刻，而不是 QR 解码/抓分享页完成（可能晚几十秒）的时刻。"""
        try:
            sample = str(text or "")[:200]
            if not sample:
                return None
            for ent in reversed(self._history()):
                try:
                    ts, t = ent[0], ent[1]
                except Exception:
                    continue
                if t == sample:
                    return float(ts)
        except Exception:
            pass
        return None

    def _ordered_code_for_link(self, link_ts):
        """按复制顺序给 link_ts 这条链接配提取码（一个码只用一次）。失败返回 None。"""
        try:
            from .. import baidu_task as _bt
            used = getattr(self, "_used_code_ts", None)
            if not isinstance(used, set):
                used = set()
                self._used_code_ts = used
            now = time.time()
            try:
                ttl = float(getattr(_bt, "CODE_CANDIDATE_TTL", 120.0))
            except Exception:
                ttl = 120.0
            for u in list(used):
                try:
                    if (now - float(u)) > ttl or float(u) > now + 1.0:
                        used.discard(u)
                except Exception:
                    used.discard(u)
            fn = getattr(_bt, "fresh_code_for_link", None)
            if not callable(fn):
                return None
            code, cts = fn(self._history(), link_ts, used_ts=used, now=now)
            if code and cts is not None:
                used.add(float(cts))
            return code
        except Exception:
            return None

    @staticmethod
    def _image_md5(image):
        """按 _process 同款方式（PNG 编码后 md5）算图片指纹；异常向上抛。

        启动基线（_read_baseline_now）与 _process 共用：保证「启动时已存在的
        图片」与后续轮询看到的同一张图得到同一个哈希，从而被去重跳过。"""
        import hashlib
        from io import BytesIO
        buf = BytesIO()
        image.save(buf, format="PNG")
        return hashlib.md5(buf.getvalue()).hexdigest()

    def _process(self, image, track=True):
        """轮询线程侧：剪贴板图片按 md5 去重后入队，解码交给工作线程。

        去重必须留在轮询线程：否则未变化的剪贴板图片会每 0.5s 重复入队，很快
        淹没 task_q。仅在图片确实变化（哈希不同）时入队一次。

        `track=False`：**不**参与剪贴板去重（既不比对 `last_hash`、也不更新它），
        直接入队。专供「用户主动拖入的图片文件」这类显式意图使用——拖入的图片
        与剪贴板里的图片是两条独立来源，绝不能共用同一个去重键。否则：拖入一张
        新图会把 `last_hash` 覆盖成拖入图的 md5，导致剪贴板里**未变化**的旧图
        在下一轮被误判为「新图」重新入队、再打开一次浏览器（真机已复现：
        复制一张二维码图后拖入另一张，会多打开一次旧图的网页）。

        防御性收口：Pillow 的 grabclipboard() 在 Windows 上返回
        Image.Image | list[str] | None；剪贴板为文件引用（CF_HDROP，如资源管理器
        复制文件）时返回文件路径字符串列表（它同时通告了 CF_DIB 缩略图，故能绕过
        调用点的 CF_DIB 判断）。非真实图片（None / list 等无 save 方法者）直接返回，
        避免 image.save 抛 'list' object has no attribute 'save'。"""
        if image is None or not hasattr(image, "save"):
            return
        if not track:
            # 拖入图片：显式意图，直接入队，绝不触碰剪贴板去重键（带时间戳供配对）
            self._enqueue(("image", image, time.time()))
            return
        h = self._image_md5(image)
        if h == self.last_hash:
            return
        self.last_hash = h
        self._enqueue(("image", image, time.time()))

    def feed_image_file(self, path, force=False):
        """把磁盘上的图片文件按「剪贴板图片」同款链路送入二维码识别（公共接口）。

        供外部（主窗口的二维码图片拖放 / 文件投放）调用：只做「读配置 → PIL 打开
        → 复用 _process（md5 去重 + _enqueue(("image", image))）」，不触碰 UI，可在
        非 UI 线程安全调用。默认受 qr_enabled 总开关约束；force=True 时**豁免**该
        总开关（拖入二维码图片专用：用户主动拖进图片即视为明确意图，不受仅针对
        剪贴板/链接识别的开关限制）。路径缺失 / 不可读 / PIL 打不开时记一行日志并
        返回 False。返回值只表示「已受理并交给解码链路」，不代表一定解码出内容。
        任何异常都吞成一行日志，绝不抛出。
        """
        try:
            cfg = self.state.snapshot()
            if not force and not cfg.get("qr_enabled"):
                self.hub.log(
                    "二维码图片投放已忽略：二维码识别开关未开启（qr_enabled=False）")
                return False
        except Exception as e:
            self.hub.log(f"二维码图片投放失败：读取配置出错: {e}")
            return False
        try:
            p = Path(path)
            if not p.is_file():
                self.hub.log(f"二维码图片投放失败：文件不存在或不可读: {path}")
                return False
            from PIL import Image
            image = Image.open(str(p))
            image.load()          # 强制解码，非图片会在此抛出并被下面捕获
        except Exception as e:
            self.hub.log(f"二维码图片投放失败：无法打开图片 {path}: {e}")
            return False
        try:
            # 与剪贴板图片同为「解码入队」链路，但**不参与剪贴板去重**（track=False）：
            # 拖入图片是用户显式意图，与剪贴板里的图是两条独立来源；若共用 last_hash，
            # 拖入新图会覆盖去重键、让剪贴板里未变的旧图被误判为新图再打开一次。
            # 解码仍由工作线程 _decode_qr + _handle_decoded_texts 统一完成。
            self._process(image, track=False)
        except Exception as e:
            self.hub.log(f"二维码图片投放失败：入队出错: {e}")
            return False
        return True

    def _handle_decoded_texts(self, texts):
        """对解码出的文本做统一处理。

        三种情况：
        A. 无 URL（普通内容 / 单二维码多个链接无法唯一确定）：
           → 按设置写剪贴板：action=code 且内容含提取码时只抬升提取码，
             否则写回全部内容 + 记日志
        B. 纯链接（解码文本本身就是 URL）：
           → 信任判定 → 打开浏览器 → 按设置做剪贴板联动（含提取码抬升）
        C. 含链接但不是纯链接（链接夹杂其他内容）：
           → 截取 URL 打开（走黑白名单）+ 按设置写剪贴板：
             action=code 且文本内含提取码 → 抬升该提取码；否则写回全部内容

        信任判定（decide_host）在重定向之后执行：未信任的域名不自动打开
        浏览器，投递到主窗口询问；黑名单/内置敏感地址直接静默拒绝。

        UX-4（实验性）：开总开关后 pan.baidu（含 yun/eyun 子域）一律静默跳过
        （不进信任询问、不在浏览器打开），只记一行说明。"""
        try:
            cfg = self.state.snapshot()
            redirect = cfg.get("qr_url_redirect", True)
            rules = cfg.get("url_redirect_rules") or []
            action = cfg.get("qr_clipboard_action", "none")
            if not texts:
                # 「解码成功但没识别到二维码内容」过去完全静默（空列表进不了 for
                # 循环、也不记任何日志）。这里每进程只记一条，避免逐图刷屏。
                # 用默认级别（hub.log 的 level=None → guess_level → "info"）：
                # hub.LogRecord 只认 error/success/wait/info/link，UI 的级别分段
                # （ui/pages.LOG_LEVEL_BUCKETS）也没有 debug，传 "debug" 会被
                # 「信息」过滤排除、反而不显眼。
                if _mark_once("_NO_QR_LOGGED"):
                    self.hub.log("二维码图片未识别到内容")
                return
            for text in texts:
                # d1/d2：二维码内容若解析为百度分享链接，只走「分享」链路
                # （记录 + 投递 share_link，由主窗口按 experimental_enabled 与
                # baidu_auto_invoke 决定是否拉起客户端），绝不打开浏览器；分享
                # 链接是给网盘客户端下载整包用的，不是给浏览器看的网页。
                # 实验性：UC 分享页（与百度链路完全独立）。同样必须**先于**打开
                # 浏览器判定：二维码/截图里解出的 fast/drive.uc.cn 分享页要交给
                # 内嵌窗口，绝不能丢给默认浏览器（这正是 2.2.34 漏掉的一条入口）。
                # 双开关门控，任一关闭时行为与改动前逐字节一致。
                # 也排在百度之前：UC 零网络，百度要抓页（见 _dispatch_baidu_share）。
                if (cfg.get("experimental_enabled") and cfg.get("uc_web_enabled")
                        and self._handle_uc_share(text)):
                    continue
                if cfg.get("experimental_enabled") and self._dispatch_baidu_share(text):
                    continue
                url = self._extract_url(text)
                if not url:
                    # 情况A：无链接（普通内容 / 多链接）。内容里若含提取码，
                    # 同样按设置抬升，否则整段写回。
                    self.hub.log(f"识别到二维码（非 URL）: {text[:60]}")
                    self._write_qr_result(text, action)
                    continue
                # UX-4（实验性）：pan.baidu（含 yun/eyun 子域）一律走静默通道
                # （分享链路 / 客户端）——不进信任询问、不在浏览器打开。
                # 未开实验性或非百度网址时行为完全不变。
                if cfg.get("experimental_enabled") and is_baidu_pan_url(url):
                    self.hub.log(
                        "已开启实验性：pan.baidu 网址改走静默通道，不在浏览器打开")
                    continue
                is_pure_url = is_url_like(text)
                if redirect:
                    new_url = self._redirect_url(url, rules)
                    if new_url != url:
                        self.hub.log(f"二维码链接域名重定向: {url} -> {new_url}")
                        url = new_url
                # 检查点B：打开浏览器前的信任判定
                host = _host_of(url)
                decision, cat = decide_host(cfg, host, "open")
                self._remember_auto_trust(cfg, host, "open")
                if decision == "deny":
                    self.hub.log(f"已阻止打开未信任的网址: {url[:80]}")
                    # 链接被阻止不代表内容无用：非纯链接仍把全部内容写剪贴板
                    if not is_pure_url:
                        self._copy_all_to_clipboard(text)
                    continue
                if decision == "ask":
                    self.hub.log(f"新网址等待确认，暂不打开: {url[:80]}")
                    self._queue_trust_ask(url, host, cat, "open")
                    if not is_pure_url:
                        self._copy_all_to_clipboard(text)
                    continue
                self._open_browser(url)
                if is_pure_url:
                    # 情况B：纯链接 → 按设置做剪贴板联动（含提取码抬升）
                    if action == "code":
                        self._restore_last_text()
                    elif action == "url":
                        if self._set_clipboard(text):
                            self.hub.log(f"已把二维码解码内容写回剪贴板: {text[:40]}")
                else:
                    # 情况C：含链接但不是纯链接。文本里常内嵌提取码
                    #（如「…链接 提取码：Zdjn」）：按设置优先把提取码单独抬升
                    # 到剪贴板（整段文本没法直接粘进网盘密码框），取不到再整段
                    # 写回。
                    self._write_qr_result(text, action)
                break
        except Exception as e:
            self.hub.log(f"二维码解码失败: {e}")

    def _copy_all_to_clipboard(self, text):
        """把二维码全部解码内容写回剪贴板 + 记日志（不做提取码抬升）。

        适用：无链接的普通内容、单二维码多个链接、含链接的混合内容。
        """
        if self._set_clipboard(text):
            self.hub.log(f"已把二维码内容写回剪贴板: {text[:60]}")
        else:
            self.hub.log(f"二维码内容写回剪贴板失败: {text[:60]}")

    def _write_qr_result(self, text, action):
        """按设置把解码文本写回剪贴板。

        action=code 且文本内含提取码 → 只写回提取码（抬升，便于直接粘进网盘
        密码框）；否则整段写回。"""
        code = self._extract_pwd_code(text)
        if action == "code" and code:
            if self._set_clipboard(code):
                self.hub.log(f"已提取并写回提取码: {code}")
                return
        self._copy_all_to_clipboard(text)

    @staticmethod
    def _extract_pwd_code(text):
        """从二维码解码文本里提取内嵌的提取码/密码（如「提取码：Zdjn」→ Zdjn）。

        取不到返回 None。关键字后取一段连续文本：在空白与句读标点
        （，。！？；：、…）处终止，长度限 1~32；首尾及内侧的中英文引号/括号
        与尾部 ASCII 标点会被去掉（如「提取码："abcd"」「提取码：abcd（备注）」
        → abcd），绝不把标点或下一句吞进提取码。ASCII 提取码（Zdjn / 4a9u）
        与中文/全角提取码（中文密码 / ＡＢＣ１２３）都支持。"""
        if not text:
            return None
        m = _PWD_CODE_RE.search(text)
        if not m:
            return None
        code = m.group(1).strip(_PWD_CODE_WRAP)
        code = _PWD_CODE_WRAP_SPLIT_RE.split(code, maxsplit=1)[0]
        code = code.rstrip(".,;:!?").rstrip(_PWD_CODE_WRAP)
        return code or None

    def _queue_trust_ask(self, url, host, category, purpose):
        """把待用户确认的网址投递给主窗口（可见则弹窗，隐藏则挂起）。"""
        try:
            self.hub.q.put({"type": "url_trust_ask", "url": url,
                            "host": host, "category": category,
                            "purpose": purpose})
        except Exception:
            pass

    def _remember_auto_trust(self, cfg, host, purpose="open"):
        """auto_whitelist / auto_blacklist：把新公网域名写入**该用途**的名单并持久化。

        purpose="open" 写「自动打开」的白/黑名单；purpose="fetch" 写「下载识别」的。"""
        try:
            ut2 = remember_auto_domain(cfg, host, purpose)
        except Exception:
            return
        if ut2 is None:
            return
        try:
            self.state.set("url_trust", ut2)
            sub = ut2.get(purpose)
            mode = sub.get("new_domain_action") if isinstance(sub, dict) else None
            kind = "白名单" if mode == "auto_whitelist" else "黑名单"
            label = "自动打开" if purpose == "open" else "下载识别"
            self.hub.log(f"已自动把新域名加入[{label}]的{kind}: {host}")
        except Exception as e:
            self.hub.log(f"自动信任名单保存失败: {e}")

    def _baidu_open_blocked(self, url):
        """实验性模式下的「显式打开 pan.baidu」封禁判定（True=已拦截并记一行）。

        这是总开关授予的第二条：静默权限换显式打开封禁。与信任流程无关；
        配置/状态读不到或异常时一律按「不拦截」处理，绝不打断既有流程。"""
        try:
            if not is_baidu_pan_url(url):
                return False
            if not self.state.snapshot().get("experimental_enabled"):
                return False
        except Exception:
            return False
        self.hub.log("已开启实验性：pan.baidu 网址改走静默通道，不在浏览器打开")
        return True

    def _uc_open_blocked(self, url):
        """实验性 UC 链路开启时，UC 分享页一律改投内嵌窗口（True=已接管）。

        与 `_baidu_open_blocked` 同构的兜底：任何残余路径（信任放行、以后的
        新调用点）走到 `_open_browser` 时都不会把 UC 分享页交给默认浏览器。
        配置/状态读不到或异常时一律按「不接管」处理，绝不打断既有流程。"""
        try:
            cfg = self.state.snapshot()
            if not cfg.get("experimental_enabled"):
                return False
            if not cfg.get("uc_web_enabled"):
                return False
            from ..uc import detect as _uc_detect
            if not _uc_detect.is_uc_share_url(url):
                return False
        except Exception:
            return False
        return self._handle_uc_share(url)

    def _open_browser(self, url):
        """在默认浏览器打开网址（供信任放行后执行）。

        UX-4：实验性开启时 pan.baidu 显式打开被总开关封禁（静默通道），
        只记一行说明、绝不调用 webbrowser。"""
        try:
            if self._uc_open_blocked(url):
                return
            if self._baidu_open_blocked(url):
                return
            self.hub.log(f"识别到二维码 URL: {url}，正在打开...")
            webbrowser.open(url, new=2, autoraise=True)
        except Exception as e:
            self.hub.log(f"打开网址失败: {e}")

    def _decode_qr(self, image):
        """把剪贴板图片暂存后交给子进程解码（原生库崩溃不影响主程序）。"""
        import tempfile
        tmp = None
        try:
            with tempfile.NamedTemporaryFile(
                    suffix=".png", delete=False, dir=tempfile.gettempdir()) as f:
                tmp = f.name
            image.save(tmp, format="PNG")
        except Exception as e:
            self.hub.log(f"二维码图片暂存失败: {e}")
            return []
        try:
            texts = self._decode_qr_file(tmp)
            if not texts:
                # 全引擎都没解出来：把这张图留一份到最后一次失败的位置，下次排查
                # 不用靠复现（真机 2026-12-12 19:58 的图随临时文件一起被删了，
                # 只能靠猜）。只保留最近一张，覆盖写，不累积。
                self._keep_qr_fail_image(tmp)
            return texts
        finally:
            if tmp:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass

    def _keep_qr_fail_image(self, path):
        """解码全失败时留一份图片副本（logs/qr_fail_last.png），供排查用。

        刻意不记日志：剪贴板里每张「不含二维码的截图」都会走到这里，记日志会
        刷屏。只保留最近一张（覆盖写），需要时去 logs 目录拿。"""
        try:
            import shutil
            logs = str(paths.LOGS_DIR)
            os.makedirs(logs, exist_ok=True)
            shutil.copyfile(path, os.path.join(logs, "qr_fail_last.png"))
        except Exception:
            pass

    def _qr_deps_ready(self):
        """解码引擎（cv2 / pyzbar）依赖是否可用；缺失时关闸并「只记一条」日志。

        惰性探测只做 find_spec（不 import 原生库，见 ensure_qr_deps）；缺依赖时
        ensure_qr_deps 会把 QR_AVAILABLE 置否，闸门随后停掉整条二维码链路。"""
        return ensure_qr_deps(self.hub)

    def _decode_qr_file(self, path):
        """把解码工作放到独立子进程执行：cv2/pyzbar/PIL 原生崩溃只杀子进程。"""
        # 引擎依赖缺失时绝不拉起子进程、也绝不逐图记日志：探测缺失本身已在
        # ensure_qr_deps 里记过唯一一条「未安装 cv2 / pyzbar」。
        if not self._qr_deps_ready():
            return []
        import subprocess
        # 解码期计数只覆盖「子进程运行期」：这里是「图片/路径 → 文本」唯一的公共
        # 瓶颈，剪贴板图片链接与二维码分享两条路径都经此。放这一层而非调用方，是因为
        # 解码完成的信号就在紧随其后的 _handle_decoded_texts/_handle_baidu_share，
        # 把手势落空判定窗口与真正的解码窗口对齐，避免把「解码已结束、记录尚未入库」
        # 误判为「还在解码」。begin/end 成对，finally 保证异常/超时/早退都归还计数。
        self.hub.qr_begin_decode()
        try:
            try:
                proc = subprocess.run(
                    worker_command("qr", path),
                    timeout=20, capture_output=True,
                    creationflags=0x08000000,  # CREATE_NO_WINDOW
                )
            except subprocess.TimeoutExpired:
                self.hub.log("二维码解码超时（已终止）")
                return []
            except Exception as e:
                self.hub.log(f"二维码解码子进程启动失败: {e}")
                return []
            if proc.returncode != 0:
                stderr = proc.stderr or b""
                try:
                    err = stderr.decode("utf-8", "replace").strip().splitlines()
                except Exception:
                    err = []
                detail = err[-1] if err else f"退出码 {proc.returncode}"
                # qr_worker.py 实际输出 __OPEN_ERROR__（图片打开失败，退出码 3）与
                # __DECODE_ERROR__（解码失败，退出码 4）；二者都不含子串 __ERROR__，
                # 旧判定会把两种真实原因都误报成「进程异常退出」。这里按真实标记区分，
                # 并把标记前缀从用户可见文案里去掉（保留子进程的原始错误详情）。
                if b"__OPEN_ERROR__" in stderr:
                    kind, marker = "图片打开失败", "__OPEN_ERROR__"
                elif b"__DECODE_ERROR__" in stderr:
                    kind, marker = "解码失败", "__DECODE_ERROR__"
                else:
                    kind, marker = "解码进程异常退出（已隔离）", ""
                if marker:
                    detail = detail.replace(marker, "", 1).strip() or detail
                if kind == "解码失败" and not _mark_once("_DECODE_ERROR_LOGGED"):
                    # 「解码失败」逐图刷屏的节流：同一原因每进程只记一条。真缺
                    # 依赖已由 ensure_qr_deps 记过唯一一条；这里兜住「包装了但
                    # 环境损坏」等其它原因（如 libzbar DLL 缺失）。
                    return []
                self.hub.log(f"二维码{kind}: {detail[:80]}")
                return []
            try:
                out = proc.stdout.decode("utf-8", "replace")
            except Exception:
                out = ""
            # 引擎级诊断：某个引擎内部抛异常时子进程会带 __DIAG_ERR__ 回来。每进程
            # 只记一条（真机 2026-12-12 19:58 只看到一句「解码失败: '0.0' is 0」，
            # 分不清是哪个引擎炸的，也看不出其它引擎其实没跑）。
            try:
                err_lines = (proc.stderr or b"").decode(
                    "utf-8", "replace").splitlines()
            except Exception:
                err_lines = []
            diag = [ln.replace("__DIAG_ERR__", "").strip()
                    for ln in err_lines if "__DIAG_ERR__" in ln]
            if diag and not _mark_once("_QR_ENGINE_ERR_LOGGED"):
                self.hub.log("二维码部分引擎异常（已自动改用其它引擎）: "
                             + " ; ".join(diag)[:300])
            return [ln.strip() for ln in out.splitlines() if ln.strip()]
        finally:
            self.hub.qr_end_decode()

    @staticmethod
    def _redirect_url(url, rules):
        """按配置把二维码链接里的域名重定向（如 drive.uc.cn -> fast.uc.cn）。

        只替换主机名，路径 / 查询 / 锚点（#/list/share）原样保留。"""
        if not rules:
            return url
        try:
            from urllib.parse import urlsplit, urlunsplit
            parts = urlsplit(url)
            host = (parts.hostname or "").lower()
            if not host:
                return url
            for rule in rules:
                frm = (rule.get("from") or "").strip().lower()
                to = (rule.get("to") or "").strip()
                if not frm or not to:
                    continue
                if host == frm or host.endswith("." + frm):
                    netloc = to
                    if parts.port:
                        netloc = f"{netloc}:{parts.port}"
                    return urlunsplit(
                        (parts.scheme, netloc, parts.path, parts.query, parts.fragment))
        except Exception:
            pass
        return url

    @staticmethod
    def _extract_url(text):
        """从任意文本里截出第一个真正可用的网址（统一走 utils.split_urls 边界）。

        关键是**在首个非法字符处截断**：复制「链接 + 空格 + 码：XXXX」或
        「链接（中文说明）」时，空格与中文都不属于 URL 字符集，因此不会把
        说明文字吞进网址。语义冻结：优先 http(s) 链接；只有 www. 开头时
        补 "http://" 前缀后返回。只在此返回 None 表示没有网址。"""
        if not text:
            return None
        spans = split_urls(text)
        for _s, _e, url in spans:
            if url.lower().startswith("http"):
                return url
        for _s, _e, url in spans:
            if url.lower().startswith("www."):
                return "http://" + url
        return None

    # ---------- 网址形式的二维码图片识别 ----------
    def _handle_uc_share(self, text):
        """实验性：UC 网盘分享链接的识别入口（与百度链路完全独立）。

        **只识别 + 记日志 + 投递事件**，不做任何网络请求、不自动下载：
        真正的登录/下载由主窗口打开的内嵌浏览器窗口完成（用户手动登录）。
        命中返回 True（不再走二维码/信任链路），非 UC 分享页返回 False。
        """
        try:
            from ..uc import detect as _uc_detect
            rec = _uc_detect.parse_uc_share_url(self._extract_url(text) or text)
            if not rec:
                return False
            self.hub.log("已识别 UC 分享链接: %s（实验性通路，不自动下载）"
                         % rec.get("canonical"))
            try:
                self.hub.q.put({"type": "uc_share",
                                # url 固定用 canonical（fast 域）：drive.uc.cn 是
                                # 「UC 客户端」引导页，登录面板与网页端不同，交给
                                # 内嵌窗口只会卡在「没找到手机登录标签」。
                                "url": rec.get("canonical"),
                                "canonical": rec.get("canonical"),
                                "raw_url": rec.get("url"),
                                "share_id": rec.get("share_id")})
            except Exception:
                pass
            return True
        except Exception:
            return False

    # ---------- 百度分享解析的异步派发（不阻塞剪贴板任务队列） ----------
    def _share_state(self):
        """惰性补齐分享解析所需的属性（兼容 __new__ 手工构造的测试桩）。"""
        if not hasattr(self, "_share_q"):
            self._share_q = queue.Queue()
            self._share_pending = set()
            self._share_lock = threading.Lock()
            self._share_worker_started = False
        return self._share_q

    def _ensure_share_worker(self):
        """惰性启动分享解析线程（只启动一次）。"""
        self._share_state()
        if self._share_worker_started:
            return
        with self._share_lock:
            if self._share_worker_started:
                return
            self._share_worker_started = True
        threading.Thread(target=self._share_worker_loop, daemon=True,
                         name="share-resolve").start()

    def _dispatch_baidu_share(self, raw):
        """快速判定 + 入队解析百度分享链接；命中返回 True（非百度返回 False）。

        只做**本地解析**（parse_share_url）判定，抓页（最长 8s、含重试）交给
        独立线程。这样紧随其后复制的 UC 链接不会被百度抓页堵住。
        """
        try:
            from .. import baidu_task as _bt
            self._share_state()
            url = self._extract_url(raw) or raw
            if not _bt.parse_share_url(url):
                return False
            # 把「链接被复制那一刻」的时间戳随 raw 交给分享 worker（_handle_baidu_share
            # 用 pop(raw) 取）——保持函数签名不变（既有替身是单参 lambda）。
            try:
                _lts = getattr(self, "_cur_link_ts", None)
                if _lts is not None:
                    _m = getattr(self, "_share_link_ts", None)
                    if not isinstance(_m, dict):
                        _m = {}
                        self._share_link_ts = _m
                    if raw not in _m:
                        _m[raw] = float(_lts)   # 同一链接重复派发：保留首次复制时刻
            except Exception:
                pass
            key = url
            with self._share_lock:
                if key in self._share_pending:
                    return True
                self._share_pending.add(key)
            # 解析在途期间也算「分享输入在途」：与同步实现保持同一语义，
            # 免得 Windows 通知那条路以为已经处理完、又拉起一次。
            self._share_input_begin()
            self._ensure_share_worker()
            try:
                self._share_q.put((key, raw))
            except Exception:
                with self._share_lock:
                    self._share_pending.discard(key)
                self._share_input_end()
                return True
            return True
        except Exception:
            return False

    def _share_worker_loop(self):
        """串行解析百度分享链接（保留「先复制先解析」的顺序）。"""
        while True:
            key, raw = self._share_q.get()
            try:
                self._handle_baidu_share(raw)
            except Exception as e:
                try:
                    self.hub.log(f"分享链接解析出错: {e}")
                except Exception:
                    pass
            finally:
                try:
                    with self._share_lock:
                        self._share_pending.discard(key)
                    self._share_input_end()
                finally:
                    self._share_q.task_done()

    def _handle_baidu_share(self, text):
        """2.F：百度分享链接的独立处理入口（**不受**「网址信任」限制）。

        分享链接的用途是「记录 + 把整包交给网盘客户端下载」，而不是「下载该网址
        识别是否二维码图片」，因此**先于**网址信任判定执行：命中即返回 True，
        由本函数负责抓公开分享页（无需登录，含 shareid/share_uk）、记录链接、
        并向主窗口投递 `share_link` 事件（主窗口据 `baidu_auto_invoke` 决定是否
        自动拉起）。非分享链接返回 False，交回原有二维码链路。
        """
        try:
            from .. import baidu_task as _bt
            # 剪贴板/二维码里常见「链接 + 空格 + 提取码：XXXX」整段文本。必须**先把
            # 真 URL 截出来**再抓页与记录，原因有二：
            #   1) 直接拿整段去 fetch 会因空格/中文失败 → 拿不到 shareid/share_uk；
            #   2) 整段会被写进 rec["url"]，后续拉起时 prepare_share 把它当 Referer，
            #      请求头里带中文会直接炸。
            # 而提取码必须仍从**整段原文**里找（见下方 _extract_pwd_code(raw)）。
            raw = text or ""
            url = self._extract_url(raw) or raw
            p_share = _bt.parse_share_url(url)
            if not p_share:
                return False
            # 原子配对（D）：本链接入库**之前**先取「最近一条分享记录」的时间戳，
            # 作为本轮补码的下界——比它还早的提取码一律不再参与，避免把旧码
            # 套到新链接上（errno=-9 的根因之一）。排除**本 surl**（同一链接被
            # 用户重新复制/再次解析时，旧记录正是在被本次解析覆盖的那条，不能
            # 拿它当「上一条」——否则同一时刻抓到的码会被同刻时间戳误拒）。
            try:
                prev_share_ts = _bt.latest_share_ts(
                    exclude_surl=p_share.get("surl"))
            except Exception:
                prev_share_ts = 0.0
            link_ts = None
            try:
                _lm = getattr(self, "_share_link_ts", None)
                if isinstance(_lm, dict):
                    link_ts = _lm.pop(raw, None)
            except Exception:
                link_ts = None
            html = ""
            try:
                # for_share=True：分享抓页不受网址信任名单约束（见 _fetch_url /
                # _handle_baidu_share），自身跳转绝不弹信任询问。
                data = self._fetch_url(url, for_share=True)
                if data:
                    html = data.decode("utf-8", "replace")
            except Exception:
                html = ""      # 抓页失败也继续：拉起本身不需要 shareid/share_uk
            rec = _bt.remember_share_link(url, html)
            if not rec:
                return True    # 已确认是分享链接：按分享处理，不再走二维码
            # 2.F：抓页即判定「链接已失效」——最早的判定点，**零额外请求**。命中即
            # 按分享处理（return True，不再走二维码），但**不**投递 `share_link`
            # 事件：既然已判定失效，就不该再让自动路径去 prepare_share 白白请求一次。
            # 用户手势那条路由 main_window 的失效短路负责（弹 Windows 通知）。
            # 探测器缺失/异常一律按「未失效」处理，绝不打断主流程。
            try:
                dead = _bt.detect_dead_share_page(html)
            except Exception:
                dead = None
            if dead:
                _dead_key = rec.get("surl") or url
                _was_dead = ""
                try:
                    _was_dead = _bt.share_dead(_dead_key)
                except Exception:
                    _was_dead = ""
                try:
                    _bt.mark_share_dead(_dead_key, dead)
                except Exception:
                    pass      # 标记失败只丢失缓存，绝不打断主流程
                self.hub.log(f"{dead}，已跳过：{url}")
                if not _was_dead:
                    # 首次判定失效：让用户**当场**看得见。原来这里只记日志，通知
                    # 只在用户手势路径上发，静默抓页时界面一片安静（用户只能靠翻
                    # 日志才知道链接死了）。同时核销相关待办（等待中的 Alt+2/Alt+3
                    # 预定任务、填写提取码小窗），避免事后空等到超时、或弹出一个
                    # 注定失败的填码窗。统一交给 Qt 线程的 `_drain` 处理。
                    try:
                        self.hub.q.put({"type": "share_dead", "surl": _dead_key,
                                        "url": url, "reason": dead})
                    except Exception:
                        pass
                return True
            # d3（收紧）：URL 未带 ?pwd= 时按顺序自动回退解析提取码，命中即原地写
            # 回 rec["pwd"]（remember_share_link 存的正是同一个 dict，其它消费者立即
            # 可见）：1) 文本内嵌（如「…链接 提取码：Zdjn」）→ 2) 仅采用**最近 120 秒内**
            # 复制过的文本（严格时效；拿旧码去 verify 只会白烧唯一一次配额）。
            # fresh_code_from_history 缺失或异常时按无码处理。
            # 此处只做快速只读查询，绝不发起网络请求。
            code_source = "url" if rec.get("pwd") else ""
            if not rec.get("pwd"):
                code = self._extract_pwd_code(raw)
                if code:
                    rec["pwd"] = code
                    code_source = "text"
                    self.hub.log(f"分享缺提取码：已按文本内嵌提取码补上 -> {code}")
                else:
                    code = None
                    try:
                        if link_ts is not None:
                            # 有「链接被复制那一刻」的锚点：按复制顺序配对（码↔链接
                            # 交替复制都能各归各位、一个码只用一次；见
                            # manifest.fresh_code_for_link）。不用「记录时刻」下界
                            # ——抓页/解码慢几十秒时那会把正确的码排除掉。
                            code = self._ordered_code_for_link(link_ts)
                        else:
                            try:
                                # 无锚点（拖入/直接调用/旧路径）：沿用旧口径
                                # 「晚于上一条分享记录」的码（since_ts）。
                                code, _ = _bt.fresh_code_from_history(
                                    self._history(), since_ts=prev_share_ts)
                            except TypeError:
                                # 兼容只接受旧签名 (history[, ttl, now]) 的替身：
                                # 退回旧调用，语义不变（since_ts 是可选增强）。
                                code, _ = _bt.fresh_code_from_history(self._history())
                    except Exception:
                        code = None
                    if code:
                        rec["pwd"] = code
                        code_source = "paired" if link_ts is not None else "recent"
                        self.hub.log(f"分享缺提取码：已按最近复制的文本补上 -> {code}")
                    else:
                        self.hub.log("分享缺提取码：未找到可用候选，按无码尝试")
            # 唯一取值 bug 修复（配合 main_window._effective_share_code）：把码的
            # 「来源」落到记录上——"url"/"text" 是权威来源，"recent" 是抓取时按
            # 120s 历史猜的。下游（手动拉起）据此判断是否需要在手势时重新取值，
            # 避免猜测码被黏死后覆盖后来更准的剪贴板码。
            rec["code_source"] = code_source
            self.hub.log(f"已记录分享链接: surl={rec.get('surl')} "
                         f"shareid={rec.get('shareid')} pwd={rec.get('pwd')}")
            try:
                self.hub.q.put({"type": "share_link", "url": rec.get("url"),
                                "surl": rec.get("surl"), "pwd": rec.get("pwd"),
                                "share_uk": rec.get("share_uk"),
                                "code_source": code_source})
            except Exception:
                pass
            sid = str(rec.get("shareid") or "")
            if sid:
                for info in (_bt._TRACK.get("files") or {}).values():
                    if str((info.get("share") or {}).get("shareid") or "") == sid:
                        self.hub.log(f"  ↳ 该分享对应正在下载: {info.get('local_path')}")
                        break
            return True
        except Exception:
            return False

    def _maybe_process_url(self, text, force=False):
        """复制的是 http(s) 网址时，尝试访问：若返回的是二维码图片则下载解码并打开
        （效果等同直接复制二维码图片）。同一网址只尝试一次（force=True 跳过
        去重，供用户信任确认后的放行重试）。

        检查点A：访问前先做信任判定——未信任的网址不发起任何请求，
        黑名单/内置敏感地址静默拒绝，公网新域名投递主窗口询问。

        UX-4（实验性）：开总开关后 pan.baidu 一律静默（不询问信任、不抓页、
        不在浏览器打开），只记一行说明。"""
        # 剪贴板里复制的往往是「链接 + 空格 + 码：XXXX」整段文本，先截出真正
        # 的网址再访问，否则空格/中文会让 urllib 抛 "URL can't contain control
        # characters"（用户反馈的 drive.uc.cn 提取码场景）。
        if not (text or "").strip().lower().startswith(("http://", "https://")):
            # 实验性 UC：真实复制的内容常带前缀（「26.11.01：https://… 码：abcd」），
            # 链接不在开头 → 老逻辑直接 return，UC 通路根本看不到这条文本。这里在
            # 双开关都开时给 UC 一次机会；_handle_uc_share 内部自行截 URL，非 UC
            # 文本一律返回 False，因此非 UC 行为与改动前完全一致。
            try:
                _cfg0 = self.state.snapshot()
                if (_cfg0.get("experimental_enabled")
                        and _cfg0.get("uc_web_enabled")
                        and self._handle_uc_share(text)):
                    return
            except Exception:
                pass
            return
        raw = text            # 整段原文（可能含「提取码：XXXX」，分享链路要用）
        url = self._extract_url(text)
        if not url:
            return
        text = url
        if not force and text == self.last_url:
            return
        self.last_url = text
        cfg = self.state.snapshot()
        # 2.F（实验性）：百度分享链接走**独立**链路，先于网址信任判定处理（不受其
        # 限制）。分享链接的用途是「记录并把整包交给网盘客户端下载」，不是「下载来
        # 识别是否二维码图片」，因此不该被 url_trust.fetch 的默认拒绝策略挡住。
        # 整条 2.F 都藏在「实验性功能」总开关之后：没开就完全不捕获分享链接。
        # 传**整段原文**（raw）而非截断后的 url：分享链路要从整段里提取
        # 「提取码：XXXX」，其内部会再自行截出干净 URL 用于抓页与记录
        # （见 _handle_baidu_share）。原先传 text=url 会把提取码整段丢掉。
        # 实验性：UC 网盘分享链接（与百度链路完全独立的两条通路，互不影响）。
        # 必须挂在「实验性总开关 + uc_web_enabled」双开关之后：任一关闭都完全
        # 不捕获，行为与改动前逐字节一致。
        # **必须排在百度之前**：UC 只是本地解析 + 投递事件（零网络），百度要
        # 抓分享页（8s/次）。旧顺序让 UC 排在百度抓页后面，真机 2026-12-04
        # 连粘两条百度 + 一条 UC，UC 的开页等了半分钟。
        if (cfg.get("experimental_enabled") and cfg.get("uc_web_enabled")
                and self._handle_uc_share(raw)):
            return
        if cfg.get("experimental_enabled") and self._dispatch_baidu_share(raw):
            return
        # UX-4（实验性）：pan.baidu（含 yun/eyun 子域）一律静默——不进信任询问、
        # 不抓页、不在浏览器打开。未开实验性或非百度网址时行为完全不变。
        if cfg.get("experimental_enabled") and is_baidu_pan_url(text):
            self.hub.log("已开启实验性：pan.baidu 网址改走静默通道，不在浏览器打开")
            return
        host = _host_of(text)
        decision, cat = decide_host(cfg, host, "fetch")
        self._remember_auto_trust(cfg, host, "fetch")
        if decision == "deny":
            self.hub.log(f"已阻止访问未信任的网址: {text[:60]}")
            return
        if decision == "ask":
            self.hub.log(f"新网址等待确认，暂不访问: {text[:60]}")
            self._queue_trust_ask(text, host, cat, "fetch")
            return
        try:
            data = self._fetch_url(text)
        except Exception as e:
            self._report_url_failed(text, e)
            return
        if not data:
            self.hub.log(f"网址内容过大或为空（跳过）: {text[:60]}")
            return
        if not self._is_image_bytes(data):
            self.hub.log(f"网址内容不是图片（跳过）: {text[:60]}")
            return
        import tempfile
        tmp = None
        try:
            with tempfile.NamedTemporaryFile(
                    suffix=".img", delete=False, dir=tempfile.gettempdir()) as f:
                f.write(data)
                tmp = f.name
            texts = self._decode_qr_file(tmp)
            if texts:
                # 必须把**来源网址**一起记下来：旧日志只有解码结果，用户复制
                # IPFS/CDN 图片链接时（真机 2026-12-05 00:18:53：
                # gateway.pinata.cloud/ipfs/... 里是二维码图，解出百度分享链接）
                # 日志里根本看不到那条原始链接，会误以为程序没收到/没处理。
                _src = text if len(text) <= 120 else text[:117] + "..."
                self.hub.log(f"网址是二维码图片（{_src}），解码: {texts[0][:60]}")
            self._handle_decoded_texts(texts)
        except Exception as e:
            self.hub.log(f"网址图片解码失败: {e}")
        finally:
            if tmp:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass

    def _report_url_failed(self, url, err, log_line=None):
        """网址抓取失败：记一行日志 + 发一条托盘通知（开关见 config.notify_url_failed）。

        连接重置 / TLS 握手被拒这类错误无法在 Python 侧绕过（用户已确认），本方法
        只负责「让用户知道」：多数时候主界面没打开，托盘气泡是唯一可见的失败提醒。
        恒常调用 hub.notify()——是否弹气泡由 Hub 按 notify_enabled 总开关 +
        NOTIFY_KEYS[title]（notify_url_failed）统一过滤，日志始终记录。

        同一网址的失败提示按 _URL_FAIL_NOTIFY_TTL 去重，避免 force=True 重试或短时间
        反复复制同一网址把气泡刷屏；**首次失败一定提示**。

        log_line：调用点带有专属文案（HTTP 状态码 / 证书校验失败）时传入，按原样
        记录该行；不传则记录默认的连接失败行。通知与节流行为、通知文案完全不变。"""
        if log_line is not None:
            self.hub.log(log_line)
        else:
            self.hub.log(f"网址访问失败（跳过）: {url[:60]} ... {err} —— "
                         "可右键「复制图片」由剪贴板识别，或另存为文件后拖入")
        try:
            key = str(url or "").strip()
            now = time.time()
            last = self._url_fail_notify_at.get(key)
            if last is not None and (now - last) < _URL_FAIL_NOTIFY_TTL:
                return
            self._url_fail_notify_at[key] = now
            # 顺手清理过期项，避免字典随历史失败网址无限增长（不动本次这一条）。
            if len(self._url_fail_notify_at) > 1:
                for k in [k for k, t in self._url_fail_notify_at.items()
                          if k != key and (now - t) >= _URL_FAIL_NOTIFY_TTL]:
                    self._url_fail_notify_at.pop(k, None)
            # 托盘气泡会截断，只放 host + 一句可操作建议，绝不塞整段异常。
            host = _host_of(url) or str(url or "")
            self.hub.notify("网址访问失败",
                            f"{host} 抓取失败，可右键「复制图片」识别或另存后拖入")
        except Exception:
            pass

    def _fetch_url(self, url, timeout=8, max_bytes=16 << 20, for_share=False):
        """拉取网址内容（限制大小，超时/超限返回 None）。

        安全措施：
        - HTTPS 证书默认验证（仅当设置开启 tls_skip_verify 才跳过校验）
        - 重定向逐跳校验目标 host：落入用户黑名单/内置敏感类别（内网、
          回环、元数据等）即中止跳转，防止 302 逃逸进内网/云元数据

        for_share=True：本次抓取是「分享链路拿 shareid/share_uk」用途。分享链路
        本就**不受网址信任名单限制**（见 _handle_baidu_share），故其跳转**绝不弹
        信任询问**——只保留内置敏感类别（SSRF/内网）拦截。

        两条放行规则（都只为消除「自身跳转被误判成新第三方域名」的假询问）：
        1. 同一主域内的跳转（如 pan.baidu.com/s/x -> pan.baidu.com/share/init）
           直接跟随：目标仍是用户已同意访问的那一个站点。
        2. for_share（分享抓页）时，非内置敏感类别一律静默跟随、不弹询问。
        用户黑名单与内置敏感类别**始终**拦截，两条规则都不会放行它们。"""
        import ssl
        from urllib.request import (Request, HTTPRedirectHandler,
                                    build_opener, HTTPSHandler)
        from urllib.error import HTTPError, URLError
        from ..trust import same_site
        cfg = self.state.snapshot()
        hub = self.hub
        origin_host = _host_of(url)

        class _RedirectGuard(HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):
                new_host = _host_of(newurl)
                # 规则 1：同一主域的自身跳转，放行（不询问、不记拒绝）。
                if same_site(origin_host, new_host):
                    return super().redirect_request(
                        req, fp, code, msg, headers, newurl)
                d, _cat = decide_host(cfg, new_host, "fetch")
                # 规则 2：分享抓页用途，非 deny 的询问=静默跟随（分享链路不受名单约束）。
                if for_share and d != "deny":
                    return super().redirect_request(
                        req, fp, code, msg, headers, newurl)
                try:
                    ut2 = remember_auto_domain(cfg, new_host, "fetch")
                    if ut2 is not None and hub.state is not None:
                        hub.state.set("url_trust", ut2)
                except Exception:
                    pass
                if d == "deny":
                    try:
                        hub.log(f"已拦截重定向到未信任地址: {newurl[:80]}")
                    except Exception:
                        pass
                    return None
                return super().redirect_request(
                    req, fp, code, msg, headers, newurl)

        req = Request(url, headers={
            "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                           "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"),
            "Accept": "image/*,*/*;q=0.8",
        })
        if cfg.get("tls_skip_verify", False):
            ctx = ssl._create_unverified_context()
        else:
            ctx = ssl.create_default_context()
        opener = build_opener(_RedirectGuard(),
                              HTTPSHandler(context=ctx))
        data = None
        # 连接失败**不重试**（用户 2026-09-28 决定）：同一瞬间的快速重试对「策略型
        # RST」无效——对面按 TLS 指纹 / ALPN / IP 信誉拦在握手层，实测换栈（Schannel
        # 与 OpenSSL）换请求头都是同样结果，重试必然同样失败；却会多送一次握手、累积
        # 成该 IP 的风控记录，最终可能连浏览器都打不开。失败一律直接上抛：由
        # _maybe_process_url 记一条带「可右键复制图片 / 另存为文件拖入」建议的日志。
        try:
            with opener.open(req, timeout=timeout) as resp:
                data = resp.read(max_bytes + 1)
        except ssl.SSLError as e:
            self._report_url_failed(
                url, e,
                log_line=("HTTPS 证书校验失败（如确需访问可在设置中允许"
                          f"不验证证书）: {e}"))
            return None
        except HTTPError as e:
            # 3xx 被信任拦截（guard 已记录日志）；其余 HTTP 错误按访问失败跳过
            if not (300 <= e.code < 400):
                self._report_url_failed(
                    url, e,
                    log_line=f"网址访问失败（HTTP {e.code}）: {url[:60]} —— "
                             "可右键「复制图片」由剪贴板识别，或另存为文件后拖入")
            return None
        except OSError as e:
            # URLError 也是 OSError 子类：连接重置/超时/域名解析失败都走这里
            root = (e.reason if isinstance(e, URLError) and e.reason is not None
                    else e)
            if isinstance(root, ssl.SSLError):
                self._report_url_failed(
                    url, root,
                    log_line="HTTPS 证书校验失败（如确需访问可在设置中允许"
                             f"不验证证书）: {root}")
                return None
            raise
        if len(data) > max_bytes:
            return None
        return data

    @staticmethod
    def _is_image_bytes(data):
        """按魔数判断数据是否为常见图片格式（PNG/JPEG/GIF/WebP/BMP/ICO）。"""
        if len(data) < 12:
            return False
        if data[:8] == b"\x89PNG\r\n\x1a\n":
            return True
        if data[:3] == b"\xff\xd8\xff":
            return True
        if data[:4] == b"GIF8":
            return True
        if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            return True
        if data[:2] == b"BM":
            return True
        if data[:4] == b"\x00\x00\x01\x00":
            return True  # ICO
        return False

    # 公共别名（契约冻结）：外部按 QRMonitor.is_image_bytes(bytes) 调用；旧私有名
    # _is_image_bytes 继续可用（内部与既有测试依赖），保持原实现不动。
    is_image_bytes = _is_image_bytes
