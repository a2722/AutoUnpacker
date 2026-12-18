# -*- coding: utf-8 -*-
"""对话框共享模块级名字：回溯状态词表/回收站文案/取码小窗常量、_call_decision、_CodeLineEdit。"""
import inspect
import math
import re
import time

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QKeySequence
from PyQt5.QtWidgets import QApplication, QLineEdit, QMenu


TRAIL_STATUS_TEXT = {
    "recorded": "已记录（处理中）",
    "kept": "未删除",
    "deleted": "已删除（回收站）",
    "restored": "已还原",
    "failed": "解压失败",
}

# 状态颜色统一由 widgets/style 提供（TRAIL_STATUS_COLORS = PALETTE["trail"]，
# 与主题同一对象，切换主题后就地更新），此处不再重复定义。

TRAIL_STATUS_ORDER = ["deleted", "restored", "kept", "failed", "recorded"]

# 「回收站说明」两种文案：有回收站的目录 vs 无回收站（删除按策略执行，可能是隔离区）
TRASH_HINT_NORMAL = "删除是把源文件移入回收站，可在「删除回溯」标签页一键还原，不会永久丢失。"
TRASH_HINT_NO_BIN = ("该磁盘没有可用回收站：删除源文件按下方「删除策略」执行，"
                     "可在「删除回溯」标签页还原或彻底删除。")

# 分享缺提取码取码小窗的超时（秒）：到点自动关闭并丢弃框内内容（不回调）。
SHARE_ASK_TIMEOUT_SEC = 120

# 取码小窗几何常量（px）：
# SHARE_ASK_EDGE_MARGIN —— 与**主窗右缘**的间隙（贴着主窗、略向外一点）；
#   主窗不可用（无父 / 测试桩直接构造）时，退回旧行为「距屏幕可用区右边距」。
# SHARE_ASK_WINDOW_WIDTH —— 小窗固定宽度。
SHARE_ASK_EDGE_MARGIN = 16
SHARE_ASK_WINDOW_WIDTH = 300


def ask_deadline(remain_sec):
    """由「剩余秒数」算出**绝对截止时刻**（epoch 秒）。

    取码请求的倒计时在两套表面之间交接（完整模式浮窗 ⇄ 精简模式 CODE 页），
    必须有一个与界面无关的真值：绝对截止时刻。交接时传它，**倒计时连续、绝不重置**。
    """
    try:
        return time.time() + max(1, int(remain_sec))
    except Exception:
        return time.time() + SHARE_ASK_TIMEOUT_SEC


def remain_from_deadline(deadline, fallback=SHARE_ASK_TIMEOUT_SEC):
    """由绝对截止时刻算剩余秒（向上取整，至少 1）；deadline 无效时回退 fallback。

    与 `ask_deadline()` 成对：这是倒计时数学的唯一真源，浮窗与 CODE 页共用，
    避免两处各写一份「怎么算剩余」而漂移。
    """
    try:
        return max(1, int(math.ceil(float(deadline) - time.time())))
    except Exception:
        try:
            return max(1, int(fallback))
        except Exception:
            return SHARE_ASK_TIMEOUT_SEC


def _call_decision(cb, kind, code, url, surl, share_uk):
    """按注入 callable 可接受的位置参数个数回调 on_decision，兼容旧/新签名。

    冻结词表：kind ∈ {"mapped", "once", "pick", "ignore"}（ignore 时 code 为空串）。
    "once" = 全部下载；"pick" = 先挑文件再下载（完整模式小窗的第二个动作按钮）。
    - 新接线：cb(kind, code, url, surl, share_uk)
    - 旧接线（仍闭包 url/surl/uk 的 2 参 lambda）：cb(kind, code)
    """
    try:
        params = list(inspect.signature(cb).parameters.values())
        positional = sum(1 for p in params if p.kind in (
            p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD))
        var = any(p.kind == p.VAR_POSITIONAL for p in params)
        use5 = var or positional >= 5
    except (TypeError, ValueError):
        use5 = True
    if use5:
        cb(kind, code, url, surl, share_uk)
    else:
        cb(kind, code)


# 提取码粘贴容错（_CodeLineEdit 的智能粘贴）：从剪贴板文本里抠 4 位码
_CODE_EXACT_RE = re.compile(r"[A-Za-z0-9]{4}\Z")
_CODE_LABEL_RE = re.compile(
    r"(?:提取码|提取碼|访问码|访问碼|密码|密碼|口令|pwd|code|password)"
    r"\s*[:：=]?\s*([A-Za-z0-9]{4})(?![A-Za-z0-9])", re.I)
_CODE_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9])([A-Za-z0-9]{4})(?![A-Za-z0-9])")


def extract_share_code_from_text(text):
    """从剪贴板文本里提取 4 位提取码（供提取码小窗/CODE 页的智能粘贴用）。

    真机 2026-12-18 19:00：提取码小窗里 Ctrl+V 没反应 —— 剪贴板里往往不是干
    干净净的 `2ptq`（可能是「提取码：2ptq」「内嵌翻译2ptq」「 2ptq 」或带
    ?pwd= 的链接），而 `_CodeLineEdit` 的 4 位字母数字校验器会把整段粘贴整条
    拒掉。这里按优先级抠一个 4 位字母数字码：
      1) 整段（去首尾空白）正好 4 位 → 原样；
      2) 「提取码/密码/口令/pwd/code…」后跟的 4 位；
      3) 含非 ASCII 字符（如中文备注）的纯文本里唯一的 4 位独立 token
         （如「内嵌翻译2ptq」→ 2ptq）。纯英文（如「nothing here」的 here）不猜，
         避免把普通英文单词当提取码。
    抠不出返回 None（不瞎猜）。绝不抛异常。
    """
    try:
        s = str(text or "").strip()
        if not s:
            return None
        if _CODE_EXACT_RE.match(s):
            return s
        m = _CODE_LABEL_RE.search(s)
        if m:
            return m.group(1)
        if "://" in s:
            return None
        if any(ord(ch) > 127 for ch in s):
            toks = _CODE_TOKEN_RE.findall(s)
            if len(set(toks)) == 1:
                return toks[0]
    except Exception:
        pass
    return None


class _CodeLineEdit(QLineEdit):
    """4 位提取码输入框：额外记住「setText 被 maxLength 截断」的越界输入。

    QLineEdit.setText() 不经过校验器，且按 maxLength 静默截断（"abcde" ->
    "abcd"），于是越界输入在框内看起来像合法 4 位码。这里在截断发生前记录
    越界标记，供 current_code() 判为非法；用户实际键入/粘贴会清掉该标记，
    回到正常校验路径（不改变可见外观与既有控件风格）。
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._overlong = False

    def setText(self, text):
        raw = str(text or "")
        ml = self.maxLength()
        # 先置标记再 super().setText()：textChanged 监听者能立刻读到最终状态
        self._overlong = bool(ml >= 0 and len(raw) > ml)
        super().setText(raw)

    def _smart_paste(self):
        """从剪贴板抠提取码并填入；抠不出返回 False（交回原生粘贴按校验器走）。

        提取码小窗 / 精简 CODE 页的输入框带 4 位字母数字校验器：剪贴板里常是
        「提取码：2ptq」「内嵌翻译2ptq」或带空格的文本，原生 Ctrl+V 会被校验器
        整条拒绝（用户体感「没法粘贴」）。这里先抠出 4 位码整段替换。"""
        try:
            app = QApplication.instance()
            cb = app.clipboard() if app is not None else None
            raw = cb.text() if cb is not None else ""
        except Exception:
            raw = ""
        code = extract_share_code_from_text(raw)
        if not code:
            return False
        self._overlong = False
        self.setText(code)
        try:
            self.setCursorPosition(len(code))
        except Exception:
            pass
        return True

    def keyPressEvent(self, event):
        try:
            is_paste = bool(event.matches(QKeySequence.Paste)) or (
                event.key() == Qt.Key_Insert
                and int(event.modifiers()) == int(Qt.ShiftModifier))
        except Exception:
            is_paste = False
        if is_paste and self._smart_paste():
            event.accept()
            return
        self._overlong = False
        super().keyPressEvent(event)

    def contextMenuEvent(self, event):
        """右键菜单：粘贴走智能抠码（原生「粘贴」同样会被 4 位校验器整条拒掉）。"""
        try:
            menu = QMenu(self)
            clip_txt = ""
            try:
                app = QApplication.instance()
                if app is not None:
                    clip_txt = app.clipboard().text() or ""
            except Exception:
                clip_txt = ""
            act = menu.addAction("粘贴提取码")
            act.setEnabled(bool(extract_share_code_from_text(clip_txt)))
            act.triggered.connect(lambda *_: self._smart_paste())
            menu.addSeparator()
            menu.addAction("清空", self.clear)
            menu.exec_(event.globalPos())
        except Exception:
            try:
                super().contextMenuEvent(event)
            except Exception:
                pass

    def is_overlong(self):
        return self._overlong
