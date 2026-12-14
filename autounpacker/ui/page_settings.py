# -*- coding: utf-8 -*-
"""设置页（正式页面）：A 方案「左栏领域」——9 个领域 + 顶部常驻搜索。

职责：
- SettingsPage：9 个领域（解压与整理 / 解压安全 / 通知与提醒 / 剪贴板与二维码 /
  链接与网盘 / 外观与快捷键 / 系统与维护 ／ 实验性、监听目录）覆盖
  config.DEFAULT_CONFIG 的全部键；
- 列表默认极简：每行只有「名称 + 控件」；描述 / 风险说明一律**悬停满 700ms
  或点击名称**后由浮层气泡给出（只显示标题 + 描述；点击可固定并跟随窗口，
  点气泡外任意处 / Esc 收起）；
- 「改即存」：每个控件变更即走 AppState.set()（config.save_config 原子写），
  文本 / 多行编辑 400ms 防抖、失焦立即落盘；写后回读磁盘校验，失败如实回报；
- 「恢复默认」：**底部唯一入口**，先选范围（整个程序 / 本页）→ 警告 → 再次确认；
  正在搜索时该按钮不出现；
- 风险项（4 项）常驻红色「风险」徽章；往更高风险方向改动时徽章呼吸 10s（不弹窗）；
- 搜索：跨全部项按 名称 / 描述 / 同义词 / 配置键 过滤，按领域分组并标命中数；
- 目录（领域导航）：左侧 QListWidget#settingsCat，宽 236px；点选即整页换成该领域
  （不是长滚动 + 定位）；切领域视口回到顶部；
- 监听目录不再在本页增删改（页头胶囊条 → WatchDirDialog 已覆盖），本页把
  watch_paths 逐条原样写回，绝不丢字段；每张目录卡固定 6 个字段，
  「打开目录设置」就在该卡的虚线页脚里（按卡片绑定 idx，不再共用按钮）；
- #stripHint 描述行：11px CJK 墨迹几乎顶满 em 框，QLabel 折行高度按
  fontMetrics().height() 算、绘制按 lineSpacing() 排，默认上下各裁 1px；
  由 QSS padding + show / 主题切换后的 textfit.fit_text_heights() 兜底
  （单行/多行同一字体级规则，见 ui/textfit.py）；
- 主题：走既有 ui_style.resolve_theme + apply_theme + ui_theme_cached + 回调
  路径，绝不手写 QSS、绝不新增主题 token（风险徽章 / 呼吸灯 / 气泡都在
  refresh_theme() 里重贴）。

关键入口：SettingsPage
依赖：PyQt5、config（DEFAULT_CONFIG/_sanitize_cfg/load_config）、style（PALETTE）、
      widgets（Glyph/HotkeyEdit）
注意：本页是「改即存」模型：没有底部「保存」按钮，任何控件变更都立即写入配置；
      文本类编辑 400ms 防抖（失焦立即落盘），写后回读磁盘校验、失败如实提示。
注意：集成（把本页装进主窗口标签壳）由集成步骤完成；本模块只提供页面与信号：
      settingsSaved / settingsReset / watchPathsChanged / hotkeyChanged(str) /
      themeChanged(str) / notice(str)。
注意：本模块**只有「版本与更新」的手动「检查更新」会联网**（用户点一次才触发，
      后台线程查询、结果经 QTimer 回主线程，绝不自动轮询）；发现新版时可「立即更新」
      一键自更新（新版启动成功后由更新执行器提交，失败自动回滚并重启旧版）；
      其余一切仍不联网、不起线程；所有异常都转成页内提示。
注意（allow: SIZE_OK）：按任务要求「单文件承载全部设置表单、不得新建兄弟模块」，
      9 个领域 + 全部顶层键覆盖 + 全部私有助手必然内聚于此；不拆分是为了让
      「键 -> 控件 -> 即时保存」的覆盖契约在一个文件里可直接审计。
"""
import json
import threading

from PyQt5.QtCore import (QEvent, QObject, QPoint, QPropertyAnimation, QRect,
                          QRectF, QSize, QTimer, Qt, pyqtSignal)
from PyQt5.QtGui import QBrush, QColor, QPainter, QPainterPath, QPen
from PyQt5.QtWidgets import (QAbstractSpinBox, QApplication, QButtonGroup,
                             QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog,
                             QFrame, QGraphicsDropShadowEffect,
                             QGraphicsOpacityEffect, QGridLayout, QHBoxLayout,
                             QLabel, QLineEdit, QListWidget, QMessageBox,
                             QPlainTextEdit, QPushButton, QRadioButton,
                             QScrollArea, QSizePolicy, QSpinBox, QStyle,
                             QStyledItemDelegate, QVBoxLayout, QWidget)

from ..config import DEFAULT_CONFIG, _sanitize_cfg
from ..config import load_config
from ..config import baidu_link_on
from .. import sevenzip as sz
from ..winrar import find_winrar
from . import style as ui_style
from .style import METRICS, PALETTE
from .textfit import ensure_min_height, fit_text_heights
from .widgets import Glyph, HotkeyEdit, _Switch, repolish_tree

# 主题偏好与显示名（设置页主题下拉的唯一真源）
_THEME_ITEMS = (("跟随系统", "auto"), ("浅色", "fluent"), ("深色", "devtool"))
_THEME_NAMES = {"auto": "跟随系统", "fluent": "浅色（Fluent）",
                "devtool": "深色（DevTool）"}

# 二维码打开网页后的剪贴板联动（group id 必须与 state 的取值顺序一致）
_CLIP_ACTIONS = ((0, "none"), (1, "code"), (2, "url"))

# 落盘回读校验时跳过的复合键（列表/字典无法逐值比对，另有专门断言）
_VERIFY_SKIP = ("watch_paths", "url_trust", "url_redirect_rules")


def _current_version():
    """当前程序版本号（延迟 import，避免模块级循环依赖）。"""
    try:
        from .. import __version__
        return str(__version__)
    except Exception:
        return "0.0.0"

# 文本 / 多行编辑的防抖间隔（停止输入多久后落盘；失焦立即落盘）
_TEXT_DEBOUNCE_MS = 400

# #stripHint 类说明标签（折行高度兜底 + 气泡正文）：见 _fit_all_hints / eventFilter
_HINT_NAMES = ("stripHint", "bubbleHint", "bubbleDesc", "bubbleRiskBody")

# 实验性门控提示（气泡补充说明；实验性总开关关闭时这些行整行置灰 + 控件禁用）
_EXP_NOTE = "该功能需开启「实验性」后方可使用。"
# 实验性门控行名旁的常驻小标文案（比悬停气泡更早可见；显隐由 _apply_gates 控制）
_EXP_BADGE_TEXT = "该功能需要开启实验性"
# 「监听剪贴板」门控行名旁的常驻小标文案（关闭剪贴板读取时这些行整行置灰；
# 显隐由 _apply_clip_gate 控制，独立于实验性 / 通知两套门控）
_CLIP_BADGE_TEXT = "需开启剪贴板监听"

# UC 网盘通路（实验性）：两行说明文案。缺可选组件时用 MISSING 文案，避免用户
# 开了开关却「点了没反应」。
# ★ 2026-11-09（用户要求就地标注）：这条链路**功能不完善**，只做到「打开页面 →
# 手动点下载」，自动识别 / 自动下载都没做完；已知把直链交给 IDM 会被 CDN 拒
# （403，直链要校验 UC cookie）。默认关闭，且「推荐配置」也不会打开它。
# 接口层面的完整调研结论见 `.omo/HANDOFF-2026-11-09-uc-protocol.md`。
_UC_HINT_READY = (
    "【功能不完善】UC 网盘走「内嵌浏览器 + 登录态」，目前只到「打开页面 → 手动点下载」，"
    "自动识别与自动下载尚未完成；已知把直链交给 IDM 会被拒（CDN 校验 cookie，返回 403）。"
    "本功能默认关闭，「推荐配置」也不会开启 —— 不建议日常使用。"
    "登录一次可复用约 2~4 周；过期后再点一次「全部下载」重新登录即可。")
_UC_HINT_MISSING = (
    "【功能不完善】UC 网盘通路需要可选组件 PyQtWebEngine（未安装）。该功能本身也尚未完善"
    "（默认关闭、推荐配置不开）。未安装不影响其它任何功能；"
    "需要时执行：pip install PyQtWebEngine==5.15.7")

# 风险行左侧 danger 竖条宽度（与 style.py `QWidget#setRow[risk="true"]` 的
# `border-left: 3px` 一致；QSS border 不改变布局 contentsRect，行内容左侧必须
# 让出同宽内边距，否则竖条会压住行名，见 _row / _manual_row）
_RISK_BAR_W = 3

# 设置向导入口开关（2026-09-30）：向导**尚未施工完成**，先把顶部工具条的入口按钮
# **隐藏**起来。注意：只隐藏按钮 —— 点击处理、配置键 `settings_wizard_done` 的持久化
# 与「跳过后不再显示」的规则**一字未动**（该控件仍是这个配置键的归属控件，覆盖契约
# 不受影响）。施工完成后把本开关改回 True 即可恢复入口。
_WIZARD_ENTRY_ENABLED = False

# 补充信息气泡：悬停延迟（对齐现有设置页的 Qt 原生 tooltip 唤醒延迟 = 700ms）
_BUBBLE_DELAY_MS = 700
# 补充信息气泡目标宽度（§7：宽 380，上限 屏宽-24）
_BUBBLE_W = 380
# 风险徽章呼吸时长（往更高风险方向改动时；10 秒后停回常态色）
_BREATH_TOTAL_MS = 10000
_BREATH_STEP_MS = 500

# 领域顺序（7 个领域 → 分隔 → 实验性、监听目录）。分隔线用 None 表示。
_DOMAIN_ORDER = ("unzip", "safety", "notify", "clipboard", "links", "ui",
                 "system", None, "lab", "dirs")

# 领域元信息：id -> (显示名, 图标, 一句话说明)
_DOMAIN_META = {
    "unzip": ("解压与整理", "archive", "压缩包怎么解、产物怎么摆"),
    "safety": ("解压安全", "shield", "会不会丢文件、会不会被压缩包撑爆"),
    "notify": ("通知与提醒", "alert", "什么时候弹提示"),
    "clipboard": ("剪贴板与二维码", "search", "复制粘贴与扫码识别"),
    "links": ("链接与网盘", "bolt", "打开 / 下载外部链接、网址信任、网盘"),
    "ui": ("外观与快捷键", "dashboard", "主题、日志着色、全局快捷键、关闭行为"),
    "system": ("系统与维护", "gear", "扫描频率、7-Zip 检测、历史保留"),
    "lab": ("实验性", "queue", "默认关闭、可能不稳定"),
    "dirs": ("监听目录", "folder", "每个目录自己的解压位置与删除策略"),
}


def _deepcopy(value):
    """深拷贝配置值（配置里只有 JSON 可序列化类型，json 往返最省事）。"""
    return json.loads(json.dumps(value))


_DEFAULTS_CACHE = None


def _defaults():
    """默认值真源：净化后的 DEFAULT_CONFIG（含净化期补齐的 drop_* 等键）。惰性缓存。"""
    global _DEFAULTS_CACHE
    if _DEFAULTS_CACHE is None:
        try:
            _DEFAULTS_CACHE = _sanitize_cfg(_deepcopy(DEFAULT_CONFIG))
        except Exception:
            _DEFAULTS_CACHE = dict(DEFAULT_CONFIG)
    return _DEFAULTS_CACHE


def _glyph_icon(name, size=16):
    """把内置线性图标渲染成 QIcon（左栏领域导航用；随主题取 muted 色）。

    复用 widgets.common._draw_glyph，绝不自己画路径、也不硬编码颜色。"""
    try:
        from PyQt5.QtGui import QIcon, QPainter, QPixmap
        from .widgets.common import _draw_glyph
        pm = QPixmap(size, size)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        _draw_glyph(p, name, pm.rect(), PALETTE.get("muted", "#666666"), 1.6)
        p.end()
        return QIcon(pm)
    except Exception:
        return QIcon()


def _parse_domain_lines(text):
    """域名编辑框文本 -> 去重小写列表（与 config._sanitize_cfg 同口径）。"""
    out = []
    for line in str(text or "").splitlines():
        line = line.strip().lower()
        if line and line not in out:
            out.append(line)
    return out


def _parse_suffix_lines(text):
    """未完成下载后缀编辑框文本 -> 去重小写列表（自动补前导点；与 config 净化同口径）。"""
    out = []
    for line in str(text or "").splitlines():
        line = line.strip().lower()
        if not line:
            continue
        if not line.startswith("."):
            line = "." + line
        if line not in out:
            out.append(line)
    return out


def _format_suffix_lines(suffixes):
    """未完成后缀列表 -> 编辑框文本（每行一个，落盘与回填的互逆表示）。"""
    return "\n".join(str(s) for s in (suffixes or []))


def _parse_redirect_rules(text):
    """重定向编辑框文本 -> [{'from','to'}]：每行一条「源域名 -> 目标域名」。"""
    rules = []
    for line in str(text or "").splitlines():
        line = line.strip()
        if not line:
            continue
        a = b = ""
        for sep in ("->", "=>", "="):
            if sep in line:
                a, b = line.split(sep, 1)
                break
        else:
            parts = line.split()
            if len(parts) == 2:
                a, b = parts
        a, b = a.strip().lower(), b.strip()
        if a and b:
            rules.append({"from": a, "to": b})
    return rules


def _format_redirect_rules(rules):
    """[{'from','to'}] -> 编辑框文本（落盘与回填的互逆表示）。"""
    lines = []
    for r in rules or []:
        if isinstance(r, dict) and r.get("from") and r.get("to"):
            lines.append("%s -> %s" % (r["from"], r["to"]))
    return "\n".join(lines)


class _SettingRow:
    """一行设置的元数据（名称 / 描述 / 同义词 / 配置键 / 控件 / 风险）。

    仅作为轻量容器：真正的控件（QCheckBox 等）由 _make_row 系列构造并登记到
    SettingsPage._controls；本对象负责搜索索引与气泡内容。"""

    __slots__ = ("label", "desc", "syn", "key", "widget", "domain", "group",
                 "risk", "default_key", "default_value", "unit", "host", "note",
                 "bubble")

    def __init__(self, label, desc, key, widget, domain, group,
                 syn=(), risk=False, default_key=None, default_value=None,
                 unit=None, bubble=True):
        self.label = label
        self.desc = desc
        self.key = key
        self.widget = widget
        self.domain = domain
        self.group = group
        self.syn = tuple(syn or ())
        self.risk = bool(risk)
        self.default_key = default_key
        self.default_value = default_value
        self.unit = unit
        self.host = None   # 承载本行的 #setRow（实验性门控整行置灰用）
        self.note = None   # 气泡补充说明（实验性门控提示；不参与搜索）
        # False = 本行不出气泡：_make_name / _dir_label 不登记到 _name_labels，
        # 悬停计时器、点击固定与 _show_bubble_for 因成员判断失败而整体关闭。
        self.bubble = bool(bubble)

    def search_blob(self):
        """搜索用的小写文本（名称 + 描述 + 同义词 + 键名）。"""
        parts = [self.label, self.desc, self.key]
        parts.extend(self.syn)
        return " ".join(str(p).lower() for p in parts if p)


def _apply_card_shadow(widget, kind="card"):
    """给卡片挂 QGraphicsDropShadowEffect（§6.2；QSS 无 box-shadow）。

    只给「领域卡片 / 目录卡片 / 气泡 / 模态」这类少量容器挂，**不给每一行挂**
    （每行一个 effect 会走 pixmap 缓存，页内几十张卡就卡）。
    一个 widget 只能有一个 QGraphicsEffect；主题切换后由 refresh_theme() 重建
    （暗色阴影更重，颜色不同）。返回创建的 effect。
    """
    spec = ui_style.shadow_spec(kind)
    eff = QGraphicsDropShadowEffect(widget)
    eff.setBlurRadius(float(spec["blur"]))
    eff.setOffset(0.0, float(spec["dy"]))
    eff.setColor(QColor(0, 0, 0, int(spec["alpha"])))
    widget.setGraphicsEffect(eff)
    return eff


class _CardFrame(QFrame):
    """设置页卡片框（#groupCard / #dirCard，均挂 QGraphicsDropShadowEffect）。

    QSS 圆角只裁背景，**圆角外的四个方角保持透明**；卡片挂
    QGraphicsDropShadowEffect（§6.2）后，下移（dy>0）的阴影会从这两个底角
    透出——浅色下一小块深灰、深色下一小块黑（顶角因阴影下移不可见）。
    这里在 QSS 背景**之下**再垫一层页面底色（window_bg token，与
    #settingsPage / #paneHost 同色）：DestinationOver 只落在透明像素上，
    卡面与边框不受影响，圆角外露出的就是页面底色而非阴影。
    """

    def paintEvent(self, event):
        try:
            painter = QPainter(self)
            painter.setCompositionMode(QPainter.CompositionMode_DestinationOver)
            painter.fillRect(self.rect(),
                             QColor(ui_style.tokens()["window_bg"]))
            painter.end()
        except Exception:
            pass
        super().paintEvent(event)


class _RailDelegate(QStyledItemDelegate):
    """左栏选中项：在 QSS 底色/粗体之上，再画一条左侧 3px 主色竖条（§6.1）。

    QSS 在 `::item` 上画 `border-left` 不可靠，故用委托自绘：颜色每次 paint 现取
    `ui_style.tokens()["primary_bg"]`，主题切换只需重绘（不缓存颜色）。竖条上下
    各内缩 7px、圆角 2px（radius_bar），与设计稿 `.nav-item.is-on::before` 一致。
    """

    _INSET = 7
    _WIDTH = 3

    def paint(self, painter, option, index):
        super().paint(painter, option, index)
        if option.state & QStyle.State_Selected:
            tk = ui_style.tokens()
            bar = QRect(int(option.rect.left()), int(option.rect.top()) + self._INSET,
                        self._WIDTH,
                        max(0, int(option.rect.height()) - self._INSET * 2))
            path = QPainterPath()
            path.addRoundedRect(QRectF(bar), 2.0, 2.0)
            painter.save()
            painter.setRenderHint(QPainter.Antialiasing, True)
            painter.fillPath(path, QColor(tk["primary_bg"]))
            painter.restore()


class _ResetScopeBox(QMessageBox):
    """恢复默认 · 第一步「选范围」：样式化模态（§7：头 / 警告块 / 范围卡 / 页脚）。

    为什么仍是 QMessageBox：离线验收把这一步锁定为 `QMessageBox.exec_()` 与按钮
    文案（`整个程序` / `本页（…）` / `取消`，见 test_page_settings.py F1/F3）。
    所以做法是——保留三个隐藏的标准按钮（供测试 `buttons()` / `clickedButton()`
    契约与假 exec_ 点击），把系统图标 / 文本 / 按钮盒藏起来，自建卡片式内容：
    头（标题 + ✕）/ 警告块（#warnBox）/ 范围卡（QRadioButton#scopeItem，含副标题）
    / 页脚（取消 + 下一步 #primary）。真实使用时点自建按钮走 `_scope`；
    测试路径下 `_scope` 为空，回退到 `clickedButton()`（`chosen()`）。
    """

    def __init__(self, parent, dname, n_page):
        super().__init__(parent)
        self.setObjectName("modalCard")
        self.setWindowTitle("恢复默认")
        self.setIcon(QMessageBox.NoIcon)
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setModal(True)
        self._scope = None
        # 隐藏标准按钮：测试按文案点击 / 读取，真实界面不可见
        self._all_btn = self.addButton("整个程序", QMessageBox.AcceptRole)
        self._page_btn = self.addButton("本页（%s · %d 项）" % (dname, n_page),
                                        QMessageBox.AcceptRole)
        self._cancel_btn = self.addButton("取消", QMessageBox.RejectRole)
        for b in (self._all_btn, self._page_btn, self._cancel_btn):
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
        title = QLabel("恢复默认", head)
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

        # 体：警告块 + 范围卡 + 明细
        body = QWidget(host)
        bl = QVBoxLayout(body)
        bl.setContentsMargins(16, 16, 16, 16)
        bl.setSpacing(14)
        warn = QFrame(body)
        warn.setObjectName("warnBox")
        wl = QHBoxLayout(warn)
        wl.setContentsMargins(12, 10, 12, 10)
        wl.setSpacing(10)
        wicon = Glyph("alert", warn, 16, role="muted")
        wl.addWidget(wicon, 0, Qt.AlignTop)
        wtext = QLabel("恢复默认会覆盖你当前的设置，且不能撤销。请先选择要恢复的范围。",
                       warn)
        wtext.setObjectName("warnText")
        wtext.setWordWrap(True)
        wl.addWidget(wtext, 1)
        bl.addWidget(warn)

        self._group = QButtonGroup(self)
        self._radios = {}
        for value, name, sub in (
                ("all", "整个程序",
                 "全部 %d 项设置恢复为出厂默认" % len(DEFAULT_CONFIG)),
                ("page", "本页",
                 "只恢复「%s」这一页的 %d 项" % (dname, n_page))):
            rb = QRadioButton(body)
            rb.setObjectName("scopeItem")
            rb.setCursor(Qt.PointingHandCursor)
            rl = QVBoxLayout(rb)
            rl.setContentsMargins(26, 0, 0, 0)   # 让开左侧指示器
            rl.setSpacing(2)
            nm = QLabel(name, rb)
            nm.setObjectName("scopeName")
            nm.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            rl.addWidget(nm)
            sb = QLabel(sub, rb)
            sb.setObjectName("scopeSub")
            sb.setWordWrap(True)
            sb.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            rl.addWidget(sb)
            # QRadioButton.sizeHint 不含子布局 → 手动给足卡片高度（上下 padding + 两行）
            rb.setMinimumHeight(int(rl.sizeHint().height()) + 24)
            self._group.addButton(rb)
            self._radios[value] = rb
            bl.addWidget(rb)
        self._radios["all"].setChecked(True)
        v.addWidget(body)

        # 脚：取消 + 下一步（右对齐）
        foot = QFrame(host)
        foot.setObjectName("modalFoot")
        fl = QHBoxLayout(foot)
        fl.setContentsMargins(16, 12, 16, 12)
        fl.setSpacing(10)
        fl.addStretch(1)
        cancel_btn = QPushButton("取消", foot)
        cancel_btn.clicked.connect(self.reject)
        fl.addWidget(cancel_btn)
        next_btn = QPushButton("下一步", foot)
        next_btn.setObjectName("primary")
        next_btn.setCursor(Qt.PointingHandCursor)
        next_btn.clicked.connect(self._on_next)
        fl.addWidget(next_btn)
        v.addWidget(foot)

        # 自建内容占据原「按钮盒」那一行（隐藏项不参与布局）
        try:
            self.layout().addWidget(host, 3, 0, 1, 2)
        except Exception:
            pass
        # QMessageBox 在 showEvent 里会按（被隐藏的）文本标签把宽度钉死，
        # 故内容自身给足最小宽度，并在 showEvent 之后再锁 480（§7）。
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

    def _on_next(self):
        for value, rb in self._radios.items():
            if rb.isChecked():
                self._scope = value
                break
        self.accept()

    def chosen(self):
        """返回 'all' / 'page'；取消（含 Esc / ✕）返回 None。"""
        if self._scope is not None:
            return self._scope
        clicked = self.clickedButton()
        if clicked is None or clicked is self._cancel_btn:
            return None
        return "page" if clicked is self._page_btn else "all"


# 共享胶囊开关（class _Switch）已移至 ui/widgets/inputs.py：设置页与目录设置
# 弹窗共用同一实现；顶部 import 重导出，保持 `from .page_settings import
# _Switch` 与 refresh_theme() 的 findChildren(_Switch) 继续可用。


class _InfoBubble(QFrame):
    """补充信息气泡：无边框浮层，定位到名称下方（不就地展开、不阻塞）。

    内容只保留用户可见的两段：名称（+ 风险徽章）/ 描述；风险项追加风险说明块。
    「默认：<值> / 配置键：<key>」与底部操作提示属**内部信息**，已按评审移除。
    同一时刻只允许一个（由 SettingsPage 统一持有并复用）。"""

    def __init__(self, parent=None):
        # 非 Qt.Popup：Popup 会抓鼠标，第二次点击（取消固定）会被弹窗吞掉，
        # 导致点击固定只能开不能关。改用 Qt.Tool + 不激活显示：
        # 不抢键盘焦点（WA_ShowWithoutActivating + NoFocus），点击照常落到名称标签，
        # 页面空白处点击（SettingsPage.mousePressEvent）与 Esc 仍可收起。
        super().__init__(parent, Qt.Tool | Qt.FramelessWindowHint)
        # 顶层无边框窗默认自带不透明窗口底色：QSS 只把 #settingsBubble 的背景
        # 画成圆角，圆角外的四个方角仍是窗口底色（真机上就是黑角）。必须在
        # 首次 show 之前置半透明，圆角外才真正透明（桌面透出），阴影照常绘制。
        #
        # 重要（真机缺陷根因）：`WA_TranslucentBackground` 会**隐含**
        # `WA_NoSystemBackground`，而 Qt 正是靠后者这个开关**跳过整个
        # paintBackground()** —— 顶层窗的 QSS `background`/`border` 恰好只在
        # 那里绘制。于是置半透明后，卡面与边框不再由 QSS 画出，真机上只剩文字。
        # 故本类改为在 **paintEvent 里自绘**圆角卡面（见 paintEvent 注释）：
        # 自绘属于「控件自己的绘制」，在半透明 backing store 与阴影 effect 的
        # 源 pixmap 里都会被渲染，圆角路径外的像素保持 alpha=0（真机无黑角）。
        # 不再需要 WA_StyledBackground（QSS 顶层背景规则已随之移除）。
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setFocusPolicy(Qt.NoFocus)
        self.setObjectName("settingsBubble")
        self._shadow = None
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(14, 12, 14, 12)
        self._lay.setSpacing(8)
        self._title = QLabel(self)
        self._title.setObjectName("bubbleTitle")
        self._title.setWordWrap(True)
        self._lay.addWidget(self._title)
        self._desc = QLabel(self)
        self._desc.setObjectName("bubbleDesc")
        self._desc.setWordWrap(True)
        self._lay.addWidget(self._desc)
        self._risk_box = QFrame(self)
        self._risk_box.setObjectName("bubbleRisk")
        rb = QVBoxLayout(self._risk_box)
        rb.setContentsMargins(11, 9, 11, 9)
        rb.setSpacing(6)
        self._risk_title = QLabel("风险提示", self._risk_box)
        self._risk_title.setObjectName("bubbleRiskTitle")
        rb.addWidget(self._risk_title)
        self._risk_lbl = QLabel(self._risk_box)
        self._risk_lbl.setObjectName("bubbleRiskBody")
        self._risk_lbl.setWordWrap(True)
        rb.addWidget(self._risk_lbl)
        self._lay.addWidget(self._risk_box)
        # 气泡阴影（pop；只挂一次，主题切换时重建颜色）
        try:
            self._shadow = _apply_card_shadow(self, "pop")
        except Exception:
            self._shadow = None

    def move_to(self, anchor_global_pos):
        """把气泡贴到锚点下方（含屏幕边界兜底；固定态跟随窗口时复用）。"""
        x = int(anchor_global_pos.x())
        y = int(anchor_global_pos.y()) + 22
        try:
            screen = QApplication.desktop().availableGeometry(self)
        except Exception:
            screen = None
        if screen is not None:
            if x + self.width() > screen.right():
                x = max(screen.left(), screen.right() - self.width())
            if y + self.height() > screen.bottom():
                y = max(screen.top(),
                        int(anchor_global_pos.y()) - self.height() - 6)
        self.move(QPoint(int(x), int(y)))

    def paintEvent(self, event):   # noqa: N802（Qt 命名）
        """自绘圆角卡面（真机缺陷修复：半透明顶层窗下 QSS 背景不绘制）。

        为什么必须自绘：`WA_TranslucentBackground` 隐含 `WA_NoSystemBackground`，
        Qt 因此在绘制顶层窗时**跳过 paintBackground()** —— 顶层窗 QSS 的
        `background`/`border` 只在该处生效，于是卡面/边框整个消失（真机上「只有字、
        没有底」）。自绘属于控件自身绘制：在半透明 backing store 与
        QGraphicsDropShadowEffect 的源 pixmap 里都会被渲染，而圆角路径**之外**的
        像素从不被触碰、保持 alpha=0，故真机上圆角外真正透明（不回到黑角）。

        颜色/圆角全部取自既有主题 token（绝不新增颜色 / 硬编码色）；`pinned`
        动态属性为真时边框用 `ctl_focus`（与 QSS 旧规则同义）。任何异常吞掉。
        """
        try:
            tk = ui_style.tokens()
            radius = float(str(tk.get("radius_card", "8px")).rstrip("px") or 8)
            border = tk["ctl_focus"] if self.property("pinned") else tk["card_border"]
            painter = QPainter(self)
            painter.setRenderHint(QPainter.Antialiasing, True)
            # 内缩半像素：1px 描边落在像素中心，边缘不发虚、四角不留残边。
            rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
            path = QPainterPath()
            path.addRoundedRect(rect, radius, radius)
            painter.fillPath(path, QColor(tk["card_bg"]))
            pen = QPen(QColor(border))
            pen.setWidth(1)
            painter.setPen(pen)
            painter.drawPath(path)
            painter.end()
        except Exception:
            pass
        super().paintEvent(event)

    def show_for(self, row, anchor_global_pos, pinned=False):
        """按行元数据填充内容（标题 / 描述 / 补充说明 / 风险说明）并显示到 anchor 下方。

        `pinned=True`（点击固定态）时给自身打 `pinned` 动态属性：paintEvent 据此
        把边框画成 `ctl_focus`（与 QSS 旧 `[pinned="true"]` 规则同义）。"""
        self.setProperty("pinned", bool(pinned))
        self._title.setText(row.label)
        # 补充说明（如实验性门控提示）追加在描述之后；非门控行 note 为 None，正文不变
        self._desc.setText(
            (row.desc or "")
            + (("\n\n" + row.note) if getattr(row, "note", None) else ""))
        if row.risk:
            self._risk_box.setVisible(True)
            self._risk_lbl.setText(
                "影响范围：会改变磁盘上的文件或降低连接安全性\n"
                "后果：重则丢失源文件 / 被中间人攻击，且不可撤销\n"
                "如何改回：把本项改回「默认」即可（可在底部「恢复默认」一键还原本页）")
        else:
            self._risk_box.setVisible(False)
        # 宽度 380（上限 屏宽-24）：先定宽再尺寸适配，避免长描述把气泡撑宽
        try:
            avail = int(QApplication.desktop().availableGeometry(self).width()) - 24
        except Exception:
            avail = _BUBBLE_W
        self.setFixedWidth(max(260, min(_BUBBLE_W, avail)))
        self.adjustSize()
        self.move_to(anchor_global_pos)
        self.show()
        self.raise_()


class _SevenZipOp(QObject):
    """7-Zip 后台操作信号（worker 线程 → GUI 主线程）。

    与 ui/dialogs/sevenzip.py 的 _SevenZipOp 同一模式（跨线程发信号是队列投递，
    可靠）；设置页内联组自己持有一份，不 import 对话框的私有类。"""

    progress = pyqtSignal(str)
    done = pyqtSignal(str, bool)   # (消息, 是否成功)


# 7-Zip 动作行的气泡短描述（按动作行名称索引；内容与 sevenzip.py 的能力说明同源：
# 隔离版零 UAC（失败才回退官方安装器）/ 全局版装 Program Files 需一次 UAC /
# 卸载只删隔离副本且仅在副本存在时可用 / 状态行只读）。_sevenzip_name 用它在
# _name_labels 里登记动作行名称 -> 这些行可悬停 / 点击出气泡；动作行仍**不进
# _rows**（没有配置键，与旧版「7-Zip 管理」入口同一规矩，不污染搜索索引）。
_SEVENZIP_ACTION_DESC = {
    "当前状态": "显示当前实际使用的 7-Zip（隔离版优先，否则系统版）与版本号；只读。",
    "安装隔离版": ("免管理员解压到 %APPDATA%\\AutoUnpacker\\7z，不写系统目录；"
                   "失败才回退到会弹一次 UAC 的官方安装器。"),
    "安装全局版": "装到系统 Program Files，供全机使用；会弹一次 UAC。",
    "卸载隔离版": "只删隔离副本，不影响系统已装的 7-Zip；仅隔离版存在时可用。",
}


def _sevenzip_status_text(info):
    """状态文案：复用引导对话框的 _status_text（唯一真源，避免两处措辞漂移）。

    dialogs 按项目惯例延迟 import（模块级 import 会连带整个 dialogs 包）。"""
    try:
        from .dialogs.sevenzip import _status_text
        return _status_text(info)
    except Exception:
        return "未安装" if not info else "检测中…"


class SettingsPage(QWidget):
    """设置页：9 领域左栏导航 + 改即存 / 恢复默认；覆盖 DEFAULT_CONFIG 全部键。

    宿主接入（集成步骤）：`SettingsPage(state, hub, parent,
    on_hotkey_change=..., on_theme_change=...)`——两个回调分别是「重新注册全局
    快捷键」「主题已切换」，可原样传入
    MainWindow._register_hotkey / MainWindow.on_theme_changed。

    信号：settingsSaved() / settingsReset() / watchPathsChanged() /
          hotkeyChanged(str) / themeChanged(str) / notice(str)
          （另有 _updateChecked/_updateProgress/_updateApplied 三个内部信号，
            只用于把更新任务的工作线程结果投递回主线程）。
    """

    settingsSaved = pyqtSignal()
    settingsReset = pyqtSignal()
    watchPathsChanged = pyqtSignal()
    hotkeyChanged = pyqtSignal(str)
    themeChanged = pyqtSignal(str)
    notice = pyqtSignal(str)
    # UC 网盘通路：用户在设置页点「打开 UC 窗口」时抛给主窗口（主窗口负责窗口
    # 生命周期与下载交接；设置页不直接依赖 uc.window / QtWebEngine）。
    ucWindowRequested = pyqtSignal()
    # 更新任务的「工作线程 -> 主线程」桥：跨线程发信号是队列投递，可靠。
    # 绝不在工作线程里用 QTimer.singleShot —— 那个线程没有事件循环，定时器
    # 永远不触发、回调不执行（旧表现：一直卡在「正在检查更新…」且不报错）。
    _updateChecked = pyqtSignal(str, object, object, str)
    _updateProgress = pyqtSignal(str)
    _updateApplied = pyqtSignal(str, str)

    def __init__(self, state, hub=None, parent=None, on_hotkey_change=None,
                 on_theme_change=None):
        super().__init__(parent)
        self.state = state
        self.hub = hub
        self._hotkey_cb = on_hotkey_change
        self._theme_cb = on_theme_change
        self._controls = {}        # 配置键 -> [控件]（含 url_trust.* / watch_paths.* 点号路径）
        self._sections = []        # 领域标题（保持插入顺序，与左栏一一对应）
        self._section_cards = {}   # 领域 id -> 承载该领域行的 QWidget
        self._rows = []            # _SettingRow 列表（搜索索引 + 气泡内容）
        self._exp_gate = []        # [(host, 控件簇)] 实验性行：整行置灰 + 只禁用控件簇
        self._exp_badges = []      # [(host, #expBadge)] 实验性行名旁小标（显隐随总开关）
        self._qr_gate = []         # [(host, 控件簇)] 二维码重定向关闭时置灰的规则行
        # 「监听剪贴板」总开关门控（独立注册表，绝不并入 _exp_gate / _exp_badges /
        # _exp_subs——那三张表被离线验收锁定为 5 / 5 / 4）。
        # 条目 = (host, 控件簇, 额外父条件 None|callable)：
        #   整行置灰只随总开关；控件可用性 = 总开关关 ? False : 额外父条件。
        self._clip_gate = []       # [(host, 控件簇, 父条件)] 剪贴板监听关闭时置灰的行
        self._clip_badges = []     # [(host, #clipBadge)] 剪贴板门控行名旁小标（显隐随总开关）
        # 门控目标列表：懒建后「实验性 / 通知」领域可能尚未物化，先给空元组兜底，
        # 使 _apply_gates() 在任意物化顺序下都不会因缺少列表而抛异常。
        # _exp_subs 仍是原来那 4 个（离线验收锁定）：链路门那一行改走
        # _exp_extra_gate + _baidu_link_subs（见 _build_lab_baidu）。
        self._notify_subs = ()
        self._notify_labels = ()
        self._exp_subs = ()
        # 后加的实验性行（离线验收把 _exp_gate / _exp_badges / _exp_subs 锁定为
        # 5 / 5 / 4，新增行一律走这两张独立登记表——与 _clip_gate 同一约定，
        # 门控效果与 _exp_gate 完全一致）。
        self._exp_extra_gate = []    # [(host, 控件簇)] 整行置灰 + 禁用控件簇
        self._exp_extra_badges = []  # [(host, #expBadge)] 小标显隐随总开关
        # 百度链路**内部**的二级门（2026-11-10 拆键）：链路门 baidu_link_enabled
        # 关着时，「复制链接后自动拉起下载」这类子项必须一起置灰 + 禁用，否则
        # 用户勾了也无效、还以为是 bug。条目 = (host, 控件簇)。
        self._baidu_link_subs = []
        self._hotkey_reason_labels = {}  # 热键配置键 -> 行内失败原因 QLabel
        self._hotkey_states = {}   # 热键配置键 -> (state, msg)（测试 / 重贴用）
        self._warn_labels = []     # 需要随主题重贴 warn 色的说明文字
        self._theme_pref = "auto"
        self._notice_failed = False
        self._loading = True       # 回填 / 构造期间抑制「改即存」监听
        self._text_timers = {}     # 文本控件 -> (单发 QTimer, flush 可调用)
        self._hotkeys_at_load = (None, None, None, None)  # 热键变更检测基线
        self._current_domain = "unzip"
        self._query = ""           # 当前搜索词（非空则显示结果列表、隐藏恢复默认）
        self._search_shown = ""    # 当前结果卡对应的搜索词（防抖尾随去重用）
        self._bubble = None        # 当前唯一气泡（惰性创建、复用）
        self._bubble_pinned = False
        self._bubble_row = None
        self._bubble_timer = None  # 悬停 700ms 单发计时器
        self._breath_timers = {}   # 徽章 -> (QTimer, 剩余步数)
        self._risk_badges = {}     # 配置键 -> 徽章 QLabel（呼吸 / 重贴用）
        self._name_labels = {}     # id(名称标签) -> (标签, _SettingRow)
        self._pending_name = None  # 悬停中的名称标签（700ms 计时器用）
        self._result_card = None   # 搜索结果容器（搜索态用）
        self._domain_box = None
        self._domain_id = "unzip"
        self._group_open = False   # 当前领域是否已经开过分组（首组上边距给小值用）
        self._shadow_widgets = []  # 挂了 QGraphicsDropShadowEffect 的卡片（主题切换重建）
        self._search_icon_act = None
        self._flash_timer = None
        self._hit_labels = {}      # 领域 id -> 页头命中数标签（#hitTotal）
        self._bubble_anchor = None       # 气泡锚点（名称标签）；固定态跟随重定位用
        self._outside_filter_on = False  # app 级「点外部收起」过滤器是否挂着
        self._follow_target = None       # 已挂事件过滤器的顶层窗口（跟随移动/缩放）

        self._build_ui()
        self._load_from_cfg()

    # ------------------------------------------------------------------
    # 构建
    # ------------------------------------------------------------------
    def _build_ui(self):
        self._sections = []
        self._section_cards = {}
        self._shadow_widgets = []
        # 页面根：窗口底色由 QSS（QWidget#settingsPage）+ WA_StyledBackground 提供
        self.setObjectName("settingsPage")
        self.setAttribute(Qt.WA_StyledBackground, True)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # 左右两栏：[领域导航 | 右侧内容]；导航不随内容滚动；两栏之间无额外缝（§4）。
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        self.cat_list = QListWidget(self)
        self.cat_list.setObjectName("settingsCat")
        self.cat_list.setFixedWidth(METRICS["rail_w"])
        self.cat_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.cat_list.setToolTip("选择一个领域查看该领域的设置。")
        # 选中左侧 3px 主色竖条：QSS 在 ::item 上不可靠 → 委托自绘（§6.1）
        self.cat_list.setItemDelegate(_RailDelegate(self.cat_list))
        self.cat_list.currentRowChanged.connect(self._on_cat_row_changed)
        body.addWidget(self.cat_list)

        # 右侧：顶部工具条（搜索 + 向导 + 导入/导出）+ 领域内容滚动区。
        right = QWidget(self)
        rlay = QVBoxLayout(right)
        rlay.setContentsMargins(0, 0, 0, 0)
        rlay.setSpacing(0)

        top = QFrame(right)
        top.setObjectName("settingsTop")
        top.setMinimumHeight(METRICS["topbar_h"])
        t = QHBoxLayout(top)
        t.setContentsMargins(16, 9, 16, 9)
        t.setSpacing(12)
        self.search_edit = QLineEdit(top)
        self.search_edit.setObjectName("settingsSearch")
        self.search_edit.setPlaceholderText("搜索设置项（名称 / 说明 / 配置键）")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setFixedSize(METRICS["search_w"], METRICS["search_h"])
        # 内嵌搜索图标：QSS 无法内嵌图标 → QLineEdit.addAction（§11 决定：做）。
        # 装饰性 action 不抢焦点；主题切换时在 refresh_theme() 里重贴图标色。
        try:
            self._search_icon_act = self.search_edit.addAction(
                _glyph_icon("search", 15), QLineEdit.LeadingPosition)
        except Exception:
            self._search_icon_act = None
        # 搜索防抖：键盘连续输入停顿 250ms 后只重建一次结果卡（与日志页
        # _search_timer 同规格）；程序性 setText / clear 仍同步立即出结果。
        self._search_user_edit = False
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(250)
        self._search_timer.timeout.connect(self._flush_search)
        self.search_edit.textEdited.connect(self._on_search_edited)
        self.search_edit.textChanged.connect(self._on_search_changed)
        t.addWidget(self.search_edit)
        t.addStretch(1)
        self.wizard_btn = QPushButton("设置向导", top)
        self.wizard_btn.setObjectName("primary")
        self.wizard_btn.setCursor(Qt.PointingHandCursor)
        self.wizard_btn.setToolTip("跳过后不再显示")
        self.wizard_btn.clicked.connect(self._on_wizard_clicked)
        # 向导未施工完成：入口先不显示（首帧就不显示，避免未及刷新时闪一下）。
        # 功能与配置键保留，见 _WIZARD_ENTRY_ENABLED。
        self.wizard_btn.setVisible(_WIZARD_ENTRY_ENABLED)
        # 副标题留空（不显示「可跳过」），但仍占一行，保证与右侧「导入 / 导出」
        # 按钮纵向对齐。
        t.addLayout(self._btn_with_sub(top, self.wizard_btn, ""))
        # 登记向导键（覆盖契约：settings_wizard_done 必须有归属控件）
        self._reg("settings_wizard_done", self.wizard_btn)
        self.import_btn = QPushButton("导入 / 导出", top)
        self.import_btn.setEnabled(True)
        self.import_btn.setCursor(Qt.PointingHandCursor)
        self.import_btn.setToolTip("把设置导出为 JSON 文件，或从 JSON 文件导入。")
        self.import_btn.clicked.connect(self._on_config_io)
        t.addLayout(self._btn_with_sub(top, self.import_btn, "偏好设置"))
        rlay.addWidget(top)

        scroll = QScrollArea(right)
        scroll.setObjectName("settingsScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.scroll = scroll
        inner = QWidget(scroll)
        inner.setObjectName("paneHost")
        self._lay = QVBoxLayout(inner)
        # pane_pad=(16,18,24)：左右 18 给卡片阴影留白（§6.2 坑 2）
        self._lay.setContentsMargins(18, 16, 18, 24)
        self._lay.setSpacing(12)
        scroll.setWidget(inner)
        rlay.addWidget(scroll, 1)
        body.addWidget(right, 1)
        root.addLayout(body, 1)
        # 固定气泡跟随：本页滚动时锚点标签的全局位置会变（valueChanged 里重定位）
        try:
            scroll.verticalScrollBar().valueChanged.connect(self._reposition_bubble)
            scroll.horizontalScrollBar().valueChanged.connect(self._reposition_bubble)
        except Exception:
            pass

        # 领域目录元数据（_sections）立即就位：左栏、搜索分组、恢复默认范围都读它；
        # 但领域的**控件卡延迟到首次显示**才构建（_ensure_domain），避免构造时把
        # 9 个领域 ~500 个控件全建出来（那是主题切换 app.setStyleSheet 重抛光
        # 的主要成本来源）。初始只物化当前领域（默认「解压与整理」）。
        for did in _DOMAIN_ORDER:
            if did is None:
                self._sections.append(None)   # 左栏分隔线占位（无对应领域容器）
                continue
            self._sections.append(did)

        # 内容顶对齐：stretch 常驻末尾（卡片以 insertWidget(count-1) 插在它之前）
        self._lay.addStretch(1)
        self._ensure_domain(self._current_domain)

        # 默认选中第一个领域
        self._refresh_catalog(select=0)

        # 底部动作条（固定在滚动区之外）：唯一「恢复默认」+ 即时保存提示。
        foot = QFrame(self)
        foot.setObjectName("actionbar")
        f = QHBoxLayout(foot)
        f.setContentsMargins(18, 12, 18, 12)
        f.setSpacing(12)
        self.notice_label = QLabel("", foot)
        self.notice_label.setObjectName("notice")
        self.notice_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        f.addWidget(self.notice_label, 1)
        self.reset_btn = QPushButton("恢复默认", foot)
        self.reset_btn.setObjectName("danger")
        self.reset_btn.setCursor(Qt.PointingHandCursor)
        self.reset_btn.setToolTip("选择范围后把所有设置恢复为程序默认值（需再次确认）。")
        self.reset_btn.clicked.connect(self._on_reset)
        f.addWidget(self.reset_btn, 0, Qt.AlignRight)
        root.addWidget(foot)

        # 惰性气泡 + 悬停计时器
        self._bubble_timer = QTimer(self)
        self._bubble_timer.setSingleShot(True)
        self._bubble_timer.setInterval(_BUBBLE_DELAY_MS)
        self._bubble_timer.timeout.connect(self._on_bubble_due)

    def _btn_with_sub(self, parent, button, sub_text):
        """把按钮 + 一行小字副标题装进竖排（设计稿 .btnwrap / .btn-sub）。"""
        wrap = QVBoxLayout()
        wrap.setContentsMargins(0, 0, 0, 0)
        wrap.setSpacing(1)
        wrap.addWidget(button)
        sub = QLabel(str(sub_text), parent)
        sub.setObjectName("btnSub")
        sub.setAlignment(Qt.AlignHCenter)
        wrap.addWidget(sub)
        return wrap

    def _build_domain(self, did):
        """建一个领域容器：页头（大标题 + 描述 + 命中数）+ 分组卡片。

        #settingsDomain 保留为透明容器；常规领域的行宿主是透明 #groupsHost，
        真正的卡片是每组一张 QFrame#groupCard（含阴影）；监听目录领域用透明的
        #dirsHost（每张目录卡自己就是卡片）。"""
        if did in self._section_cards:
            return self._section_cards[did]   # 已物化：幂等，重复调用不重建
        name, _icon, desc = _DOMAIN_META[did]
        card = QWidget(self)
        card.setObjectName("settingsDomain")
        box = QVBoxLayout(card)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(12)

        # 页头（§4：新增 #pageHead；#hitTotal 搜索态显示「共 N 项命中」）
        head = QWidget(card)
        head.setObjectName("pageHead")
        hl = QHBoxLayout(head)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(12)
        title = QLabel(name, head)
        title.setObjectName("pageTitle")
        hl.addWidget(title)
        # 描述仍用 #stripHint（离线验收按该 objectName 度量折行高度），
        # 视觉上由 [role="pageDesc"] 规则取 section_fg / 12.5px（§5）
        d = QLabel(desc, head)
        d.setObjectName("stripHint")
        d.setProperty("role", "pageDesc")
        hl.addWidget(d)
        hl.addStretch(1)
        hit = QLabel("", head)
        hit.setObjectName("hitTotal")
        hit.setVisible(False)
        hl.addWidget(hit)
        self._hit_labels[did] = hit
        box.addWidget(head)

        # 行宿主：常规领域是透明 #groupsHost（真正的卡片是每组一张 #groupCard，
        # 阴影挂在各组的卡上）；监听目录领域是透明 #dirsHost（每张目录卡自己就是卡片）
        is_dirs = (did == "dirs")
        rows_card = QWidget(card)
        rows_card.setObjectName("dirsHost" if is_dirs else "groupsHost")
        rbox = QVBoxLayout(rows_card)
        rbox.setContentsMargins(0, 0, 0, 0)
        # 目录卡之间已有 12px 间距；常规领域的组间距由各组块自身（gblock_gap）提供
        rbox.setSpacing(12 if is_dirs else 0)

        # 插在末尾「内容顶对齐」stretch 之前（懒建时逐个插入，顺序不影响视觉：
        # 同一时刻只显示一个领域卡，隐藏卡不占布局）；stretch 尚未加入时直接追加。
        try:
            self._lay.insertWidget(max(0, self._lay.count() - 1), card)
        except Exception:
            self._lay.addWidget(card)
        self._section_cards[did] = card
        self._domain_box = rbox            # 后续 _group/_row 追加到这里
        self._domain_id = did
        self._group_open = False

        if did == "unzip":
            self._build_unzip(rbox)
        elif did == "safety":
            self._build_safety(rbox)
        elif did == "notify":
            self._build_notify(rbox)
        elif did == "clipboard":
            self._build_clipboard(rbox)
        elif did == "links":
            self._build_links(rbox)
        elif did == "ui":
            self._build_ui_domain(rbox)
        elif did == "system":
            self._build_system(rbox)
        elif did == "lab":
            self._build_lab(rbox)
        elif did == "dirs":
            self._build_dirs(rbox)
        box.addWidget(rows_card)
        # 领域构建收口：行位置标注（hover 圆角）+ 卡内非行内容的 16px 内边距
        self._finalize_group_cards(did)

    def _ensure_domain(self, did):
        """物化某领域的控件卡（首次需要时调用；幂等）。

        只负责「建控件 + 回填该领域 + 重贴内联色 + 门控」；可见性切换交给
        _show_domain()。未物化领域不会在这里被误显示（刚建的卡按当前领域设可见性）。"""
        if did in self._section_cards:
            return self._section_cards[did]
        # 物化即回填：必须在 _loading=True 下进行，抑制「改即存」监听——否则
        # setChecked/setValue 的 toggled/valueChanged 会误写配置（旧版整页回填都在
        # _load_from_cfg 的 _loading=True 下发生，语义必须一致）。
        prev_loading = self._loading
        self._loading = True
        try:
            self._build_domain(did)
            self._load_domain(did)
        finally:
            self._loading = prev_loading
        # 刚建的卡默认可见：保持「同一时刻仅当前领域可见」不变量
        try:
            self._section_cards[did].setVisible(did == self._current_domain)
        except Exception:
            pass
        # 新控件上的内联色（风险徽章 / warn 说明 / 卡片阴影）随当前主题重贴
        try:
            self.refresh_theme()
        except Exception:
            pass
        # 新领域里的门控目标（实验性 / 通知）立即按当前开关状态应用
        try:
            self._apply_gates()
        except Exception:
            pass
        return self._section_cards.get(did)

    def ensure_all_domains(self):
        """物化全部领域（测试与确需完整控件树的代码路径用；幂等）。

        用户正常使用只会物化被显示过的领域；本入口保证一次拿到 9 个领域的完整
        控件树（覆盖 / 搜索 / 恢复默认等跨领域契约仍与旧版逐字一致）。物化后
        只保留当前领域可见，并让说明行折行高度兜底覆盖到新领域。"""
        for did in _DOMAIN_ORDER:
            if did is not None:
                self._ensure_domain(did)
        self._show_domain(self._current_domain)

    # ---- 分组标题 / 行骨架 ----
    def _group(self, lay, title):
        """分组块（QWidget#groupBlock）：组名在卡外上方 + 一张独立白卡（#groupCard）。

        组名相对卡内容左缩进 16px（标题行布局的左边距）；组名与卡间距 6px；组间距
        16 走上外边距（QSS padding/margin 对普通容器不可靠，§10.1），首组给小值。
        卡内左右各 16 也走布局 margins；卡片阴影每组建一张（不给每行挂）。返回
        #groupCard 的内部 QVBoxLayout——调用方 `g = self._group(box, "…")` 后
        直接追加行的契约不变。"""
        host = lay.parentWidget()
        block = QWidget(host)
        block.setObjectName("groupBlock")
        first = not bool(self._group_open)
        self._group_open = True
        gap = int(METRICS["gblock_gap"])
        box = QVBoxLayout(block)
        box.setContentsMargins(0, 6 if first else gap, 0, 0)
        box.setSpacing(6)                      # 组名 ↔ 本组卡
        head = QHBoxLayout()
        head.setContentsMargins(16, 0, 0, 0)   # 组名左缩进 = 卡内内容左缘
        head.setSpacing(0)
        lbl = QLabel(str(title), block)
        lbl.setObjectName("groupTitle")
        head.addWidget(lbl)
        head.addStretch(1)
        box.addLayout(head)

        card = _CardFrame(block)
        card.setObjectName("groupCard")
        cbox = QVBoxLayout(card)
        # 卡内左右内边距为 0：行（#setRow）必须**整卡宽**，hover 高亮带才能严格
        # 到卡边（左右无白条）。原来的 16px 内边距改由每行自己让出（_row /
        # _manual_row），行内文字/控件仍缩进 16px；卡内非行内容（说明标签 /
        # 单选组宿主等）由 _finalize_group_cards 统一补回同样的 16px。
        cbox.setContentsMargins(0, 0, 0, 0)
        cbox.setSpacing(0)
        box.addWidget(card)
        try:
            _apply_card_shadow(card, "card")
            self._shadow_widgets.append(card)
        except Exception:
            pass
        lay.addWidget(block)
        return cbox

    def _manual_row(self, lay, risk=False):
        """手工行（不走 _row 的复合控件）：仍是 #setRow，享受整行 hover。

        返回 (host, QHBoxLayout)；调用方把控件加进这个布局。

        行宿主占满卡宽（卡的左右内边距已为 0），行**自己**让出 16px 水平内边距：
        hover 高亮带因此从卡左缘画到卡右缘，而文字/控件仍与改动前逐像素对齐。"""
        host = QWidget(lay.parentWidget())
        host.setObjectName("setRow")
        host.setAttribute(Qt.WA_StyledBackground, True)   # QSS 背景/边框需要
        host.setAttribute(Qt.WA_Hover, True)              # QSS :hover 需要（§10.2）
        host.setProperty("risk", bool(risk))
        h = QHBoxLayout(host)
        # 风险行左侧 3px danger 竖条由 QSS 画在行的左缘（= 卡左缘）；行内容让出
        # 竖条宽度 + 16px，右缘同样 16px —— 与非风险行的文字左缘逐像素对齐。
        h.setContentsMargins((_RISK_BAR_W + 16) if risk else 16,
                             int(METRICS["row_pad_y"]), 16,
                             int(METRICS["row_pad_y"]))
        h.setSpacing(10)
        if risk:
            try:
                lay.addSpacing(6)
            except Exception:
                pass
        lay.addWidget(host)
        if risk:
            try:
                lay.addSpacing(6)
            except Exception:
                pass
        return host, h

    def _finalize_group_cards(self, did):
        """领域构建收口（每个领域构建完调用一次）：

        1) 给每张 #groupCard 里的 #setRow 标 `rowPos` = first / mid / last —— hover
           高亮带的圆角只在首/末行跟随卡圆角，中间行严格直角（见 style.py）。
           **用 rowPos 而不是 pos**：QWidget 自带几何属性 `pos`（QPoint），
           setProperty("pos", "first") 会被 Qt 拒绝（类型不可转换），QSS 选择器
           永远匹配不到。
        2) 卡内**非行**内容（说明标签 / 单选组宿主等）补回 16px 水平内边距 ——
           卡的左右内边距已改为 0（见 _group），不补的话这些内容会贴到卡边。

        只做动态属性 + 布局内边距，不新增任何包裹控件：#setRow 的父链契约
        （标签的 parentWidget() 仍是 #setRow）保持不变。"""
        card = self._section_cards.get(did)
        if card is None:
            return
        try:
            cards = card.findChildren(QFrame, "groupCard")
        except Exception:
            return
        for gc in cards:
            try:
                kids = [w for w in gc.children() if isinstance(w, QWidget)]
            except Exception:
                continue
            rows = [w for w in kids if w.objectName() == "setRow"]
            for idx, row in enumerate(rows):
                pos = ("first" if idx == 0
                       else ("last" if idx == len(rows) - 1 else "mid"))
                try:
                    if row.property("rowPos") != pos:
                        row.setProperty("rowPos", pos)
                        repolish_tree(row)
                except Exception:
                    pass
            # 卡底留白（统一规则）：卡内布局的下边距 = METRICS["card_pad"][2]
            # (12px，与行内 row_pad_y 同一节奏) **减去**末子项自带的底部内边距：
            #   - 末子项是 #setRow：行自身已让出 12px（risk 行后还有 6px addSpacing）
            #     → 卡底下边距补 0，绝不出现「12+12」双份空隙；
            #   - 末子项是说明标签 / 单选组宿主等：自带内边距为 0 → 卡底补足 12px，
            #     卡片不再贴住最后一行文字（原「网址信任 / 网盘与分享 / 关闭行为」
            #     等组的卡底空隙为 0~2px）。
            try:
                lay = gc.layout()
                if lay is not None and lay.count():
                    base = int(METRICS["card_pad"][2])
                    inset, last_child = 0, None
                    for i in range(lay.count() - 1, -1, -1):
                        item = lay.itemAt(i)
                        w = item.widget()
                        if w is not None:
                            last_child = w
                            break
                        si = item.spacerItem()
                        if si is not None:
                            inset += si.sizeHint().height()
                    if last_child is not None and last_child.layout() is not None:
                        inset += last_child.layout().contentsMargins().bottom()
                    lay.setContentsMargins(0, 0, 0, max(0, base - inset))
            except Exception:
                pass
            # 非行内容：补回与改动前一致的 16px 水平内边距（顶/底边距原样保留）
            for w in kids:
                if w.objectName() == "setRow":
                    continue
                try:
                    lay = w.layout()
                    if lay is not None:
                        m = lay.contentsMargins()
                        lay.setContentsMargins(16, m.top(), 16, m.bottom())
                    else:
                        m = w.contentsMargins()
                        w.setContentsMargins(16, m.top(), 16, m.bottom())
                except Exception:
                    pass

    def _reg(self, key, widget):
        """登记某配置键对应的控件（同一键可多个控件）。"""
        self._controls.setdefault(str(key), []).append(widget)
        return widget

    def _hint(self, text, parent=None, warn=False):
        lbl = QLabel(str(text), parent if parent is not None else self)
        lbl.setObjectName("stripHint")
        lbl.setWordWrap(True)
        if warn:
            lbl.setStyleSheet("color: %s;" % PALETTE["warn_text"])
            self._warn_labels.append(lbl)
        return self._watch_hint(lbl)

    # ---- #stripHint 折行高度兜底（修 CJK 描述行裁切） ----
    def _watch_hint(self, lbl):
        """让页面在标签 polish / 样式变化后重算其最小高度（返回同一标签）。"""
        try:
            lbl.installEventFilter(self)
        except Exception:
            pass
        return lbl

    def _fit_hint(self, lbl):
        """把单个标签/气泡框的最小高度抬到 lineSpacing() + 3（CJK 兜底）。

        实现收敛到 ui.textfit.ensure_min_height（规则唯一真源）；本方法保留为
        页内兼容入口（eventFilter / 气泡等既有调用点不变）。"""
        ensure_min_height(lbl)

    def _fit_all_hints(self):
        """页面内所有会绘制文本的标签都抬到 fontMetrics().lineSpacing() + 3。

        单行标签不再豁免：共享的字体级兜底由 ui.textfit.fit_text_heights
        统一实现（探针实测单行 #setName rect 12px < CJK 墨迹 13~14px，顶缘
        越界 -1px，「单行不裁切」的旧假设为假）。幂等、异常安全、空文本标签
        不触碰；只在 show / 切领域 / 主题切换后调用，绝不进逐帧/逐行路径。"""
        fit_text_heights(self)

    def eventFilter(self, obj, event):
        handled = False
        try:
            etype = event.type()
            if (obj.objectName() in _HINT_NAMES
                    and etype in (QEvent.Polish, QEvent.StyleChange)):
                self._fit_hint(obj)
            if etype == QEvent.FocusOut and obj in self._text_timers:
                self._flush_text(obj)   # 失焦立即落盘（不等防抖）
            # 固定气泡：跟随顶层窗口移动 / 缩放（事件源是 window()，见 _attach_follow）
            if etype in (QEvent.Move, QEvent.Resize, QEvent.WindowStateChange):
                if self._bubble_pinned:
                    self._reposition_bubble()
            # 固定气泡：任意「气泡外」的鼠标按下 / 应用（或窗口）失活即收起。
            # app 级过滤器只在固定期间挂着（见 _install_outside_filter）。
            if etype == QEvent.MouseButtonPress:
                if self._bubble_pinned and not self._press_on_bubble_or_name(obj):
                    self._dismiss_bubble()
            elif etype in (QEvent.ApplicationDeactivate, QEvent.WindowDeactivate):
                if self._bubble_pinned:
                    self._dismiss_bubble()
            # 设置名称：悬停 700ms 出气泡；左键点击名称立即固定 / 再点收起。
            # 注意：_name_labels 的键是 id(标签)（int），obj 是 QWidget；必须用
            # id(obj) 做成员判断（历史缺陷：直接 `obj in dict` 恒为 False → 悬停/点击全死）。
            if etype == QEvent.Enter and id(obj) in self._name_labels:
                self._arm_bubble(obj)
            elif etype == QEvent.Leave and id(obj) in self._name_labels:
                self._on_name_leave(obj)
            elif (etype == QEvent.MouseButtonRelease
                  and event.button() == Qt.LeftButton
                  and id(obj) in self._name_labels):
                self._toggle_pinned_bubble(obj)
                # 固定期间 app 级过滤器与控件过滤器都会看到同一次 release；
                # 返回 True 终止本次派发，避免「app 收起 + 控件再打开」的二次切换。
                handled = True
        except Exception:
            pass
        if handled:
            return True
        return super().eventFilter(obj, event)

    def showEvent(self, event):
        super().showEvent(event)
        self._fit_all_hints()
        self._attach_follow_target()

    def hideEvent(self, event):
        # 页面隐藏（切页 / 关窗）时固定气泡必须一起走，别留一个浮层和一个 app 过滤器
        if self._bubble_pinned or self._outside_filter_on:
            self._dismiss_bubble()
        self._detach_follow_target()
        super().hideEvent(event)

    def moveEvent(self, event):
        # 本页在窗口 / 外层滚动区里被移动时（含外层 QScrollArea 滚动），气泡跟随
        super().moveEvent(event)
        if self._bubble_pinned:
            self._reposition_bubble()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._bubble_pinned:
            self._reposition_bubble()

    # ------------------------------------------------------------------
    # 设置行（默认极简：名称 + 控件；名称可悬停/点击出气泡）
    # ------------------------------------------------------------------
    def _make_name(self, parent, text, row_meta):
        """建「设置名称」标签：只改鼠标指针（PointingHandCursor），可悬停/点击。

        名称**不折行**（单行显示）：默认窗口宽度下横向空间充足，折行会让
        「产物时间戳改为当前时间」这类 10 字出头的名称被切到两行；布局按
        sizeHint 给足自然宽度即可（描述行 _hint 才是该折行的那种文本）。"""
        lbl = QLabel(str(text), parent)
        lbl.setObjectName("setName")
        lbl.setWordWrap(False)
        lbl.setCursor(Qt.PointingHandCursor)
        lbl.installEventFilter(self)
        # 唯一的气泡登记点之一：row_meta.bubble=False 的行**不登记**。
        # eventFilter / _arm_bubble / _show_bubble_for 全都以 _name_labels 成员
        # 判断为准，所以不登记就同时关掉了悬停计时器、点击固定与显示。
        if getattr(row_meta, "bubble", True):
            self._name_labels[id(lbl)] = (lbl, row_meta)
        return lbl

    def _exp_badge(self, parent, host):
        """实验性门控行名旁的常驻小标（#expBadge）：不用悬停也知道为什么灰。

        只建控件 + 登记；显隐由 _apply_gates() 按**实验性总开关**统一决定
        （与 host 的 off 属性同源；通知总开关不参与）。"""
        badge = QLabel(_EXP_BADGE_TEXT, parent)
        badge.setObjectName("expBadge")
        badge.setAlignment(Qt.AlignCenter)
        self._exp_badges.append((host, badge))
        return badge

    def _exp_extra_badge(self, parent, host):
        """后加实验性行名旁的常驻小标（同 #expBadge，走独立登记表）。

        离线验收把 _exp_badges 锁定为 5 条，后加行不得扩它；显隐仍由
        _apply_gates() 按实验性总开关统一决定（见 __init__ 的登记表说明）。"""
        badge = QLabel(_EXP_BADGE_TEXT, parent)
        badge.setObjectName("expBadge")
        badge.setAlignment(Qt.AlignCenter)
        self._exp_extra_badges.append((host, badge))
        return badge

    def _clip_badge(self, parent, host):
        """「监听剪贴板」门控行名旁的常驻小标（#clipBadge）：文案见 _CLIP_BADGE_TEXT。

        只建控件 + 登记；显隐由 _apply_clip_gate() 按**剪贴板总开关**统一决定
        （与 host 的 off 属性同源；实验性 / 通知总开关不参与）。独立于 #expBadge
        的注册表，避免把两套门控的可见性绑在同一张表上。"""
        badge = QLabel(_CLIP_BADGE_TEXT, parent)
        badge.setObjectName("clipBadge")
        badge.setAlignment(Qt.AlignCenter)
        self._clip_badges.append((host, badge))
        return badge

    def _row(self, lay, row_meta, make_control, risk=False, key=None,
             clip_gated=False):
        """通用行：左侧只有名称（+风险徽章），右侧控件，整行较高。

        make_control(host) -> 控件；返回该控件。风险行上下各留 6px（左侧 danger
        竖条 / 徽章不与相邻行贴住，§评审 #8）。

        行宿主占满卡宽（卡的左右内边距已为 0），行自己让出 16px 水平内边距：
        hover 高亮带严格到卡边，文字/控件仍与改动前逐像素对齐。

        row_meta.note == _EXP_NOTE 时，名称右侧再挂 #expBadge（实验性门控可见提示）。
        clip_gated=True 时再挂 #clipBadge（「监听剪贴板」门控可见提示）。"""
        host = QWidget(lay.parentWidget())
        host.setObjectName("setRow")
        host.setAttribute(Qt.WA_StyledBackground, True)   # QSS 背景/边框需要
        host.setAttribute(Qt.WA_Hover, True)              # QSS :hover 需要（§10.2）
        host.setProperty("risk", bool(risk))
        h = QHBoxLayout(host)
        # 风险行左侧 3px danger 竖条由 QSS 画在行的左缘（= 卡左缘）；行内容让出
        # 竖条宽度 + 16px，右缘同样 16px —— 与非风险行的文字左缘逐像素对齐。
        h.setContentsMargins((_RISK_BAR_W + 16) if risk else 16,
                             int(METRICS["row_pad_y"]), 16,
                             int(METRICS["row_pad_y"]))
        h.setSpacing(10)
        left = QWidget(host)
        l = QHBoxLayout(left)
        l.setContentsMargins(0, 0, 0, 0)
        l.setSpacing(6)
        name = self._make_name(left, row_meta.label, row_meta)
        l.addWidget(name, 0, Qt.AlignVCenter)
        if row_meta.note == _EXP_NOTE:
            # 紧贴名称右侧（风险徽章之前、stretch 之前）
            l.addWidget(self._exp_badge(left, host), 0, Qt.AlignVCenter)
        if clip_gated:
            # 同上：紧贴名称右侧（实验性小标之后、风险徽章之前）
            l.addWidget(self._clip_badge(left, host), 0, Qt.AlignVCenter)
        if risk:
            badge = QLabel("风险", left)
            badge.setObjectName("riskBadge")
            badge.setAlignment(Qt.AlignCenter)
            l.addWidget(badge)
            if key:
                self._risk_badges[key] = badge
        l.addStretch(1)
        h.addWidget(left, 1)
        ctl = make_control(host)
        h.addWidget(ctl, 0, Qt.AlignVCenter)
        if risk:
            # 风险行与相邻行留 6px（QSS margin 对普通 QWidget 不可靠，
            # 用布局 spacing 实现，见 style.py 的 §10.1 说明）
            try:
                lay.addSpacing(6)
            except Exception:
                pass
        lay.addWidget(host)
        if risk:
            try:
                lay.addSpacing(6)
            except Exception:
                pass
        row_meta.widget = ctl
        row_meta.host = host
        self._rows.append(row_meta)
        return ctl

    def _mark_dirty(self, key):
        """（已按评审移除「偏离默认」小圆点；保留入口为 no-op，兼容既有调用点。）"""
        return None

    def _check(self, lay, label, key, desc, syn=(), risk=False,
               extra_keys=None, commit=None, default=True, experimental=False,
               clip_gated=False, clip_parent=None, bubble=True):
        """一行复选框（默认极简）。experimental=True 时纳入实验性门控。

        clip_gated=True 时纳入「监听剪贴板」门控（整行置灰 + 名称旁 #clipBadge）；
        clip_parent 是可调用时，控件可用性再与「剪贴板监听开 AND 父条件」取 AND
        （temp_password_filter 用它绑定自己的父项 url_exclude_temp_password）。
        bubble=False 时本行不出气泡（描述只是名称的复述时使用，见 bubble 政策）。"""
        meta = _SettingRow(label, desc, key, None, self._domain_id,
                           "一般", syn=syn, risk=risk, default_key=key,
                           default_value=default, bubble=bubble)
        if experimental:
            # 先落 note：_row 依 row_meta.note 挂 #expBadge
            meta.note = _EXP_NOTE

        def mk(host):
            cb = _Switch(host)
            cb.toggled.connect(
                commit or (lambda checked, k=key: self._commit(k, bool(checked))))
            self._reg(key, cb)
            for k in (extra_keys or []):
                self._reg(k, cb)
            return cb

        cb = self._row(lay, meta, mk, risk=risk, key=key,
                       clip_gated=clip_gated)
        meta.widget = cb
        if experimental:
            self._exp_gate.append((meta.host, cb))
        if clip_gated:
            self._clip_gate.append((meta.host, (cb,), clip_parent))
        return cb

    def _spin(self, minimum, maximum):
        spin = QSpinBox(self)
        spin.setRange(int(minimum), int(maximum))
        spin.setButtonSymbols(QAbstractSpinBox.NoButtons)
        return spin

    def _dspin(self, minimum, maximum):
        """浮点数值框（GB 类阈值需要小数，如 1.0 / 50.0）。"""
        spin = QDoubleSpinBox(self)
        spin.setRange(float(minimum), float(maximum))
        spin.setDecimals(1)
        spin.setButtonSymbols(QAbstractSpinBox.NoButtons)
        return spin

    def _spin_row(self, lay, label, key, desc, minimum, maximum, syn=(),
                  unit=None, risk=False, default=0, dbl=False, experimental=False,
                  empty_ok=False, bubble=True):
        """一行「名称 + 数值框 [+ 单位]」。返回内部 spinbox（dbl=True 时是浮点框）。

        experimental=True 时纳入实验性门控（禁用整个控件簇，名称标签保持可用）。
        empty_ok=True 时最小值归 0 且 0 显示为空白（specialValueText）——
        「空白 = 该项不启用」；输入 / 步进仍照常提交数值（0）落盘。
        bubble=False 时本行不出气泡（描述只是名称的复述时使用）。"""
        meta = _SettingRow(label, desc, key, None, self._domain_id, "一般",
                           syn=syn, risk=risk, default_key=key,
                           default_value=default, unit=unit, bubble=bubble)
        if experimental:
            meta.note = _EXP_NOTE      # 先落 note：_row 依它挂 #expBadge
        holder = {}

        def mk(host):
            box = QWidget(host)
            b = QHBoxLayout(box)
            b.setContentsMargins(0, 0, 0, 0)
            b.setSpacing(6)
            lo = 0 if empty_ok else minimum
            spin = self._dspin(lo, maximum) if dbl else self._spin(lo, maximum)
            if empty_ok:
                # Qt 把「空字符串的 specialValueText」当作未设置（值 0 仍显示
                # "0"/"0.0"），故用一个空格：最小值 0 显示为空白 = 该项不启用。
                spin.setSpecialValueText(" ")
            if dbl:
                spin.valueChanged.connect(lambda v, k=key: self._commit(k, float(v)))
            else:
                spin.valueChanged.connect(lambda v, k=key: self._commit(k, int(v)))
            self._reg(key, spin)
            holder["spin"] = spin
            b.addWidget(spin)
            if unit:
                u = QLabel(unit, box)
                u.setObjectName("unit")      # 单位在框外、右邻（§7）
                b.addWidget(u)
            return box

        box = self._row(lay, meta, mk, risk=risk, key=key)
        spin = holder.get("spin")
        meta.widget = spin
        if experimental:
            self._exp_gate.append((meta.host, box))
        return spin

    def _text_row(self, lay, label, key, desc, parse, syn=(), rows=4,
                  placeholder="", risk=False, commit_key=None):
        """一行「名称 + 多行文本」；compose 由 parse 提供（400ms 防抖即存）。

        key 用于覆盖登记（可能是点号叶子键）；commit_key 指定真正写盘的键
        （信任名单等复合键：叶子只用于登记，写入走顶层 url_trust）。"""
        write_key = commit_key or key
        meta = _SettingRow(label, desc, key, None, self._domain_id, "一般",
                           syn=syn, risk=risk, default_key=key)

        def mk(host):
            edit = QPlainTextEdit(host)
            edit.setObjectName("settingsTextEdit")   # 走输入框样式（非日志控制台样式）
            # 设计稿 .ta：280×58 固定（§7）；多行内容超出时框内滚动
            edit.setFixedSize(280, 58)
            edit.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            if placeholder:
                edit.setPlaceholderText(placeholder)
            self._reg(key, edit)
            self._bind_text(edit, write_key, lambda: parse(edit.toPlainText()))
            return edit

        edit = self._row(lay, meta, mk, risk=risk, key=key)
        meta.widget = edit
        return edit

    def _radio_row(self, lay, label, key, desc, options, value_of, syn=(),
                   risk=False, default="", on_change=None, bubble=True):
        """一行「名称 + 竖排单选组」。value_of() 返回当前选中值。

        on_change 给定则任一单选被选中时触发（用于改即存）。
        bubble=False 时本行不出气泡（描述只是名称的复述时使用）。"""
        meta = _SettingRow(label, desc, key, None, self._domain_id, "一般",
                           syn=syn, risk=risk, default_key=key,
                           default_value=default, bubble=bubble)

        def mk(host):
            box = QWidget(host)
            b = QVBoxLayout(box)
            # 选项列表与标题之间留垂直间距（评审 #7：所有单选行统一）
            b.setContentsMargins(0, 6, 0, 0)
            b.setSpacing(3)
            grp = QButtonGroup(box)
            for value, text in options:
                rb = QRadioButton(text, box)
                grp.addButton(rb)
                b.addWidget(rb)
                if on_change is not None:
                    rb.toggled.connect(
                        lambda checked, cb=on_change: cb() if checked else None)
            self._reg(key, box)
            return box

        self._row(lay, meta, mk, risk=risk, key=key)
        return meta.widget

    # ---- 复合键（信任 / 单选组）辅助：控件查找 ----
    def _find_check(self, key):
        for w in self._controls.get(key, []):
            if isinstance(w, QCheckBox):
                return w
        return None

    # ------------------------------------------------------------------
    # 各领域构建
    # ------------------------------------------------------------------
    def _build_unzip(self, box):
        g = self._group(box, "产物整理")
        self.output_time_cb = self._check(
            g, "产物时间戳改为当前时间", "output_time_now",
            "解压完成后，把产物最外层文件夹的时间改成现在，免得旧日期沉在目录列表底部。",
            syn=("时间戳", "日期", "排序", "沉底", "修改时间"))
        self.promote_merge_cb = self._check(
            g, "同名文件夹自动合并", "promote_merge",
            "解压提升时，同名文件夹里没有同名文件就合并成一个；真有冲突的仍会重命名成 (N)。",
            syn=("合并", "同名", "冲突", "重命名", "提升"))
        self.translate_cb = self._check(
            g, "翻译文件自动归位", "translation_move_enabled",
            "小于 10MB 的单个 json（多半是翻译文件）自动移进同名的那个大文件夹。",
            syn=("翻译", "json", "归位", "字幕", "小文件"))

        g = self._group(box, "分卷与完整性")
        self.pair_split_cb = self._check(
            g, "分卷压缩包自动配对", "pair_split_enabled",
            "把 xxx.7z.001 / 002… 这类分卷认出来并接上；改了名的尾卷在验证通过后也会配对。"
            "这是唯一总闸，关掉即完全停用。",
            syn=("分卷", "跨名", "尾卷", "配对", "7z.001", "001", "合并"))
        self.dl_suffix_edit = self._text_row(
            g, "没下完的文件后缀", "incomplete_download_suffixes",
            "带这些后缀的文件先不解压，等下载器改完名再处理。每行一个，不写前导点会自动补。",
            _parse_suffix_lines, syn=("未完成", "下载中", "后缀", "part",
                                      "crdownload", "aria2", "临时文件"),
            rows=3, placeholder="每行一个后缀，如 .part")

    def _build_safety(self, box):
        # 评审：#6「删除源文件」组退场（与「监听目录」逐目录删源重复）。顶层
        # watch_paths 的覆盖归属改到「监听目录」领域容器（见 _build_dirs），
        # 覆盖契约 covered_top_keys() == set(DEFAULT_CONFIG) 保持不变。
        g = self._group(box, "防炸弹与防爆盘")
        self.bomb_guard_cb = self._check(
            g, "解压前安全检查", "bomb_guard_enabled",
            "解压前先看一眼压缩包，疑似 zip 炸弹就拒绝解压并提示。",
            syn=("zip bomb", "炸弹", "安全检查", "预检", "膨胀"))
        self.bomb_entries_spin = self._spin_row(
            g, "文件数量预警", "bomb_soft_entries",
            "压缩包里文件数超过这个值只提醒、不拦截；留空 / 0 = 关闭。",
            0, 1000000, syn=("条目数", "文件数", "数量", "告警", "预警"),
            default=50000, empty_ok=True)
        self.bomb_soft_ratio_spin = self._spin_row(
            g, "体积膨胀预警倍数", "bomb_soft_ratio",
            "解压后体积超过压缩包的这个倍数时，只提醒、不拦截；留空 / 0 = 关闭。",
            0, 100000, syn=("软告警", "膨胀", "倍数", "比例", "预警"), default=100,
            empty_ok=True)
        self.bomb_hard_ratio_spin = self._spin_row(
            g, "体积膨胀拦截倍数", "bomb_hard_ratio",
            "解压后体积超过压缩包的这个倍数、且达到下面的最小体积时，直接拒绝解压；"
            "留空 / 0 = 关闭。",
            0, 100000, syn=("硬拒绝", "膨胀", "倍数", "拦截", "拒绝"), default=200,
            empty_ok=True)
        self.bomb_min_gb_spin = self._spin_row(
            g, "膨胀拦截的最小体积", "bomb_hard_min_gb",
            "只有解压后体积达到这个大小，上面的倍数规则才生效——避免误伤小文件；"
            "留空 / 0 = 不设最小体积。",
            0, 100000, syn=("最小体积", "门槛", "比例规则", "误伤"),
            unit="GB", default=1.0, dbl=True, empty_ok=True)
        self.bomb_size_gb_spin = self._spin_row(
            g, "解压后体积上限", "bomb_hard_size_gb",
            "解压后声明的总体积超过这个值就直接拒绝；留空 / 0 = 关闭。",
            0, 1000000, syn=("绝对上限", "总体积", "硬上限", "体积上限"),
            unit="GB", default=0.0, dbl=True, empty_ok=True)
        self.free_space_spin = self._spin_row(
            g, "磁盘剩余空间下限", "min_free_space_gb",
            "目标盘剩余空间低于这个值就暂停自动解压，空间够了自动继续；留空 / 0 = 关闭。",
            0, 100000, syn=("磁盘", "空间", "剩余", "暂停", "爆盘", "守护"),
            unit="GB", default=5.0, dbl=True, empty_ok=True)

    def _build_notify(self, box):
        g = self._group(box, "总开关")
        self.notify_cb = self._check(
            g, "通知总开关", "notify_enabled",
            "关掉后不再弹任何提示（日志仍照记），下面各项一并变灰。",
            syn=("通知", "总开关", "静音", "关闭提示"))
        g = self._group(box, "按类型")
        # 按「类型」归并（2026-09-29）：成功 / 报错 / 必要提醒三条轴，各自覆盖
        # 跨领域的一批事件；均不属实验性门控（类型轴横跨实验性与非实验性事件）。
        self.notify_success_cb = self._check(
            g, "成功与完成提示", "notify_success",
            "发现压缩包、智能解压完成、网盘下载完成、识别二维码图片、已最小化到托盘、"
            "程序已在运行时提示等成功与完成类提示。",
            syn=("成功", "完成", "发现", "压缩包", "下载完成", "二维码", "托盘"),
            default=False)
        self.notify_error_cb = self._check(
            g, "报错提示", "notify_error",
            "智能解压失败 / 出错 / 部分完成、分享链接已失效、分享或网盘下载失败、"
            "拉起失败、网址访问失败、监听目录不可用、磁盘空间不足、分卷等待放弃等报错类提示。",
            syn=("失败", "出错", "错误", "中断", "失效", "磁盘", "空间"))
        self.notify_reminder_cb = self._check(
            g, "必要提醒", "notify_reminder",
            "分享手势超时、链接 / 二维码正在解析、分享缺少提取码、需要选择文件、重复的分享"
            "链接、用客户端下载分享、实验性自动拉起、发现未完成下载、疑似改名分卷、网盘任务"
            "未完成 / 重复下载、有新的网址等待确认等必要提醒。",
            syn=("提醒", "超时", "解析", "提取码", "选择文件", "重复", "未完成",
                 "分卷", "待确认"))

        self._notify_subs = (self.notify_success_cb, self.notify_error_cb,
                             self.notify_reminder_cb)
        self._notify_labels = ()
        self.notify_cb.toggled.connect(lambda _s: self._sync_notify_enabled())

    def _build_clipboard(self, box):
        g = self._group(box, "剪贴板监听")
        # 隐私总开关：关闭后本页凡「需要读剪贴板才有输入」的行全部置灰（见
        # _apply_clip_gate）。开关自身绝不能被门控，也不标 experimental。
        self.clipboard_cb = self._check(
            g, "监听剪贴板", "clipboard_enabled",
            "关闭后本程序完全不读取剪贴板：不再捕获临时密码、不再识别剪贴板里的"
            "二维码或复制的网址；拖入文件 / 图片仍照常处理。",
            syn=("监听", "剪贴板", "隐私", "关闭", "不读取"))

        g = self._group(box, "二维码识别")
        self.qr_cb = self._check(
            g, "识别剪贴板图片里的二维码", "qr_enabled",
            "复制到剪贴板的截图里有二维码就自动识别；手动拖进来的图片不受这个开关限制。",
            syn=("二维码", "扫码", "剪贴板", "截图", "识别"), clip_gated=True)
        self.clip_host = self._radio_row(
            g, "打开二维码网页后，剪贴板怎么办", "qr_clipboard_action",
            "不处理 / 恢复刚复制的提取码 / 把二维码原文写回剪贴板。",
            (("none", "不处理"), ("code", "恢复刚复制的提取码"),
             ("url", "把二维码原文写回剪贴板")),
            self._clip_value, syn=("剪贴板联动", "提取码", "恢复", "写回"),
            default="code", on_change=self._commit_clip,
            # 气泡政策：描述就是下方三个选项的逐字罗列，纯复述 -> 整行不出气泡。
            bubble=False)
        g = self._group(box, "密码识别")
        self.auto_add_cb = self._check(
            g, "识别到新密码就自动存进密码本", "auto_add_clipboard_password",
            "剪贴板里识别出口令时自动收进长期密码本（与「密码本」页里的开关是同一项）。",
            syn=("密码本", "自动收录", "长期密码", "口令"), default=False,
            clip_gated=True)
        ph, pl = self._manual_row(g)
        pl.addWidget(self._make_name(
            ph, "密码本条目",
            _SettingRow("密码本条目",
                        "长期密码本在「密码本」页管理，这里只显示条数。",
                        "passwords", None, "clipboard", "密码识别")))
        self.passwords_label = QLabel("", ph)
        self.passwords_label.setObjectName("stripHint")
        pl.addWidget(self.passwords_label)
        pl.addStretch(1)
        self._reg("passwords", self.passwords_label)
        self._rows.append(_SettingRow(
            "密码本条目", "长期密码本在「密码本」页管理，这里只显示条数。",
            "passwords", self.passwords_label, "clipboard", "密码识别",
            syn=("密码本", "条目", "数量")))

        g = self._group(box, "临时密码")
        self.url_exclude_cb = self._check(
            g, "网址不当密码记录", "url_exclude_temp_password",
            "带 :// 的完整网址不记成临时密码；xxxx.com 这种没带协议的仍会记录。关掉就连网址也照收。",
            syn=("网址排除", "临时密码", "过滤", "协议"), clip_gated=True)
        self.temp_filter_cb = self._check(
            g, "更严格的密码过滤", "temp_password_filter",
            "在上一项基础上，再挡掉多行文本、文件路径、文件名、句子、超长串等明显不是口令的内容。",
            syn=("智能过滤", "严格", "误报", "口令"), default=True,
            clip_gated=True,
            # 父项条件：父项（网址不当密码记录）未勾选时本项也不可用。与
            # url_exclude_cb 的 toggled 走同一出口 _apply_clip_gate 统一重算，
            # 保证「总开关关 → 两者全灰 → 再打开」时按自己的父项状态恢复，
            # 绝不无条件启用（原来的直接 setEnabled(bool(s)) 会绕过总开关）。
            clip_parent=lambda: bool(self.url_exclude_cb.isChecked()))
        self.url_exclude_cb.toggled.connect(
            lambda _s: self._apply_clip_gate())
        self.ttl_spin = self._spin_row(
            g, "临时密码有效期", "temp_password_ttl_hours",
            "超过这个小时数自动清理。", 1, 24 * 365,
            syn=("有效期", "过期", "清理", "小时"), unit="小时", default=24,
            bubble=False)
        self.temp_max_spin = self._spin_row(
            g, "临时密码保留上限", "temp_password_max",
            "超过这个条数就丢掉最旧的。", 1, 100000,
            syn=("上限", "条数", "丢最旧"), unit="条", default=50)
        # 「监听剪贴板」总开关：构建时先按当前状态贴一次门控（回填 / 切换后由
        # 同一个 _apply_clip_gate 收敛）；跨领域的行（links 的 qr_url_enabled）
        # 由 _ensure_domain → _apply_gates 收口，与 _qr_gate 同一套机制。
        self.clipboard_cb.toggled.connect(lambda _s: self._apply_clip_gate())
        self._apply_clip_gate()

    def _build_links(self, box):
        g = self._group(box, "打开二维码链接")
        self.qr_url_cb = self._check(
            g, "复制网址时自动识别二维码", "qr_url_enabled",
            "复制 http(s) 网址时自动访问一次；如果返回的是二维码图片，就解码后按设置打开。",
            syn=("复制网址", "识别二维码", "http", "自动访问"), clip_gated=True)
        self.qr_redirect_cb = self._check(
            g, "二维码链接域名重定向", "qr_url_redirect",
            "打开前按下面的重定向规则改写域名，例如 drive.uc.cn → fast.uc.cn。",
            syn=("重定向", "改写域名", "加速域名", "跳转"))
        self.rules_edit = self._text_row(
            g, "域名重定向规则", "url_redirect_rules",
            "每行一条「源域名 -> 目标域名」；只换主机名，路径和参数原样保留。",
            _parse_redirect_rules, syn=("重定向规则", "域名替换", "映射"),
            rows=3, placeholder="每行一条，如 example1.com -> example2.com")
        # 重定向总开关关闭时，规则行整行置灰（构建 + 每次切换都应用；与实验性
        # 门控同一套 off 机制，见 _apply_qr_gate）。
        self._qr_gate.append((self.rules_edit.parentWidget(), (self.rules_edit,)))
        self.qr_redirect_cb.toggled.connect(lambda _s: self._apply_qr_gate())
        self._apply_qr_gate()

        g = self._group(box, "网址信任")
        self.trust_builtin_cb = self._check(
            g, "拦截内网与本机地址", "url_trust.builtin_blacklist",
            "私网 / 回环 / 链路本地 / 云元数据等地址一律拒绝，防 SSRF；两种用途共享。",
            syn=("SSRF", "内网", "回环", "本机", "元数据", "敏感地址", "安全"),
            extra_keys=["url_trust"], commit=lambda _c: self._commit_trust())
        self.tls_cb = self._check(
            g, "不验证 HTTPS 证书", "tls_skip_verify",
            "只在这类网站证书有问题时才需要。开启后可能被中间人攻击，默认关。",
            syn=("HTTPS", "证书", "TLS", "中间人", "MITM", "SSL"),
            risk=True, default=False)
        self._trust_radios = {}
        self.trust_editors = {}
        self._build_trust_purpose(
            g, "open", "把二维码里的链接打开时，遇到新网站",
            "二维码解出来的网址要打开浏览器时；这一步遇到没见过的网站时怎么办。"
            "两种用途互不影响。")
        self._build_trust_purpose(
            g, "fetch", "复制网址去识别二维码时，遇到新网站",
            "复制网址后会自动访问一次，用来判断它是不是二维码图片；"
            "这一步遇到没见过的网站时怎么办。两种用途互不影响。")
        # 既有说明（两条）随信任分区保留：一条讲内置敏感地址 + 两套名单关系，
        # 一条讲分享链路例外（实验性开启后不受两套名单限制，必须与旧行为逐字一致）。
        self.trust_note = self._hint(
            "说明：私网 / 回环 / 链路本地 / 元数据等内置敏感地址默认拒绝，"
            "即使选择「自动信任」也不会放行，只有手动加入白名单才会信任。"
            "两套名单互不影响：同一域名可「自动打开」放行、同时「下载识别」拒绝。",
            self)
        self.trust_note.setStyleSheet("color: %s;" % PALETTE["danger"])
        g.addWidget(self.trust_note)
        g.addWidget(self._hint(
            "⚠ 分享链路例外：开启「实验性功能」后，分享链路抓取公开分享页时不受上述"
            "两套名单限制（必须先抓一次分享页才能拿到 shareid/share_uk）。"
            "把 pan.baidu.com 加进「下载识别」的黑名单，拦不住分享链路的这次抓取。",
            self, warn=True))

        # 「网盘与分享」整组已整体搬到「实验性」页（2026-11）：
        # 实验性总开关之下分「百度网盘（客户端）」与「UC 网盘网页端」两条并列通路，
        # 各自带子开关与细项。这里不再重复渲染，避免同一开关出现两处。

    def _build_trust_purpose(self, lay, purpose, title, tip):
        """某用途的信任分区：新域名默认行为单选 + 白/黑名单编辑框。

        tip（本用途「遇到新网站怎么办」的悬停说明）逐字挂在标题子标签上：
        行内不放说明文字，悬停该行标题才显示；四个选项各自的 tooltip 不变
        （见 _build_trust_radios）。"""
        lbl = self._sub_label(lay, title)
        if tip:
            lbl.setToolTip(str(tip))
        self._build_trust_radios(lay, purpose)
        hosts = {}
        for key, label, hint in (
                ("whitelist", "自动%s · 白名单" % ("打开" if purpose == "open" else "识别"),
                 "每行一个域名，含全部子域；命中即信任。"),
                ("blacklist", "自动%s · 黑名单" % ("打开" if purpose == "open" else "识别"),
                 "每行一个域名，优先级最高；命中即静默拒绝。")):
            edit = self._text_row(
                lay, label, "url_trust.%s.%s" % (purpose, key), hint,
                lambda t: self._collect_trust(), syn=("白名单" if key == "whitelist"
                                                      else "黑名单", "域名"),
                rows=3, placeholder="每行一个域名", commit_key="url_trust")
            hosts[key] = edit
        self.trust_editors[purpose] = hosts

    def _build_trust_radios(self, lay, purpose):
        """信任用途的单选组（独立于通用 _radio_row，需按用途登记）。

        说明文字由 _build_trust_purpose 挂在该用途标题子标签的 tooltip 上，
        本方法只建四个带各自 tooltip 的选项。"""
        host = QWidget(lay.parentWidget())
        b = QVBoxLayout(host)
        # 选项列表与上方标题（#sectionTitle）之间留垂直间距（评审 #7）
        b.setContentsMargins(0, 6, 0, 0)
        b.setSpacing(3)
        grp = QButtonGroup(host)
        radios = {}
        for value, text, t in (
                ("none", "无操作", "不打开、不询问、也不记录，静默跳过。"),
                ("ask", "弹窗询问（默认）", "每次遇到本用途下未信任的新域名都弹窗询问。"),
                ("auto_whitelist", "自动信任", "公网新域名自动放行并加入本用途白名单。"),
                ("auto_blacklist", "自动拒绝", "公网新域名自动拒绝并加入本用途黑名单。")):
            rb = QRadioButton(text, host)
            rb.setToolTip(t)
            grp.addButton(rb)
            radios[value] = rb
            b.addWidget(rb)
        self._reg("url_trust.%s.new_domain_action" % purpose, host)
        for rb in radios.values():
            rb.toggled.connect(lambda c: self._commit_trust() if c else None)
        lay.addWidget(host)
        self._trust_radios[purpose] = radios

    def _build_ui_domain(self, box):
        g = self._group(box, "外观")
        self.theme_combo = QComboBox(self)
        for label, value in _THEME_ITEMS:
            self.theme_combo.addItem(label, value)
        self.theme_combo.setMinimumWidth(150)
        self.theme_combo.currentIndexChanged.connect(self._on_theme_selected)
        self._reg("ui_theme", self.theme_combo)
        th, tl = self._manual_row(g)
        tl.addWidget(self._make_name(
            th, "主题",
            _SettingRow("主题", "跟随系统 / 浅色 / 深色；切换后立即生效。",
                        "ui_theme", None, "ui", "外观")))
        tl.addWidget(self.theme_combo)
        tl.addStretch(1)
        self._rows.append(_SettingRow(
            "主题", "跟随系统 / 浅色 / 深色；切换后立即生效。", "ui_theme",
            self.theme_combo, "ui", "外观",
            syn=("主题", "深色", "浅色", "暗色", "配色", "跟随系统"),
            default_key="ui_theme"))

        self.logcolor_cb = self._check(
            g, "日志按类型着色", "log_colors_enabled",
            "运行日志按成功 / 失败 / 等待等类型着色。",
            syn=("日志", "着色", "颜色", "高亮"), bubble=False)
        self.show_tips_cb = self._check(
            g, "底栏滚动提示", "show_status_tips",
            "底栏每次滚动显示一句使用提示（如「拖入压缩包即可直接解压」）；关掉就不再轮播。",
            syn=("状态栏", "底栏", "提示", "滚动", "使用提示", "轮播"), default=False)
        # 只读行：上次实际应用的主题（自动维护；覆盖契约要求有归属控件）
        self.theme_cached_label = QLabel("", self)
        self.theme_cached_label.setObjectName("stripHint")
        self.theme_cached_label.setToolTip(
            "自动维护：启动时先用上次实际应用的主题出首屏，显示后再按「主题」偏好纠正。")
        self._reg("ui_theme_cached", self.theme_cached_label)
        ch, chl = self._manual_row(g)
        chl.addWidget(self._make_name(
            ch, "上次实际应用的主题",
            _SettingRow("上次实际应用的主题",
                        "程序自动维护：启动时先用它出首屏，显示后再按「主题」偏好纠正。",
                        "ui_theme_cached", None, "ui", "外观")))
        chl.addWidget(self.theme_cached_label)
        chl.addStretch(1)
        self._rows.append(_SettingRow(
            "上次实际应用的主题",
            "程序自动维护：启动时先用它出首屏，显示后再按「主题」偏好纠正。",
            "ui_theme_cached", self.theme_cached_label, "ui", "外观",
            syn=("缓存主题", "首屏", "启动")))

        g = self._group(box, "精简界面")
        self.compact_cb = self._check(
            g, "以精简界面启动", "ui_compact",
            "下次启动直接进精简小窗；也可在主界面右上角一键切换。",
            syn=("精简", "小窗", "精简界面", "精简模式", "紧凑", "切换"))
        self.compact_on_top_cb = self._check(
            g, "精简小窗置顶", "compact_on_top",
            "默认关闭；置顶后小窗始终浮在最前。",
            syn=("置顶", "浮在最前", "精简小窗", "小窗"),
            default=False, extra_keys=["compact_geometry"])
        # compact_geometry 是窗口位置/尺寸记忆串，不单独发明编辑控件：登记在上面
        # 的开关行（extra_keys）完成覆盖契约；另给一个按钮作为显式回退入口。
        ch, chl = self._manual_row(g)
        chl.addWidget(self._make_name(
            ch, "精简窗位置记忆",
            _SettingRow("精简窗位置记忆",
                        "程序自动记住小窗的位置和尺寸；点右侧按钮清空，下次改用默认位置。",
                        "compact_geometry", None, "ui", "精简界面")))
        chl.addStretch(1)
        self.compact_reset_btn = QPushButton("重置精简窗位置", ch)
        self.compact_reset_btn.setObjectName("ghostSm")
        self.compact_reset_btn.setCursor(Qt.PointingHandCursor)
        self.compact_reset_btn.setToolTip("清空记住的小窗位置与尺寸，下次打开回到默认位置。")
        self.compact_reset_btn.clicked.connect(
            lambda: self._commit("compact_geometry", ""))
        chl.addWidget(self.compact_reset_btn)
        self._reg("compact_geometry", self.compact_reset_btn)
        self._rows.append(_SettingRow(
            "精简窗位置记忆",
            "程序自动记住小窗的位置和尺寸；点右侧按钮清空，下次改用默认位置。",
            "compact_geometry", self.compact_reset_btn, "ui", "精简界面",
            syn=("位置", "尺寸", "记忆", "小窗", "重置")))

        g = self._group(box, "主界面")
        # main_geometry 是主窗位置/尺寸/最大化记忆串（2026-09-28），与 compact_geometry
        # 完全同款：不单独发明编辑控件——登记一个重置按钮完成覆盖契约，并作为显式
        # 回退入口（清空后下次启动回到默认 1280×800，仍按屏幕可用区收敛）。
        ch, chl = self._manual_row(g)
        chl.addWidget(self._make_name(
            ch, "主窗位置记忆",
            _SettingRow("主窗位置记忆",
                        "程序自动记住主窗的位置、尺寸和最大化状态；点右侧按钮清空，"
                        "下次启动改用默认大小。",
                        "main_geometry", None, "ui", "主界面")))
        chl.addStretch(1)
        self.main_reset_btn = QPushButton("重置主窗位置", ch)
        self.main_reset_btn.setObjectName("ghostSm")
        self.main_reset_btn.setCursor(Qt.PointingHandCursor)
        self.main_reset_btn.setToolTip("清空记住的主窗位置与尺寸，下次启动回到默认大小。")
        self.main_reset_btn.clicked.connect(
            lambda: self._commit("main_geometry", ""))
        chl.addWidget(self.main_reset_btn)
        self._reg("main_geometry", self.main_reset_btn)
        self._rows.append(_SettingRow(
            "主窗位置记忆",
            "程序自动记住主窗的位置、尺寸和最大化状态；点右侧按钮清空，下次启动改用默认大小。",
            "main_geometry", self.main_reset_btn, "ui", "主界面",
            syn=("位置", "尺寸", "记忆", "主窗", "主界面", "最大化", "重置")))

        g = self._group(box, "全局快捷键")
        self.hotkey_enable_cb = self._check(
            g, "启用全局快捷键", "hotkey_enabled",
            "主界面隐藏到托盘时也能用它唤起。", syn=("快捷键", "热键", "全局", "唤起"))
        self.hotkey_edit = self._hotkey_row(
            g, "唤起主界面", "hotkey", "快捷键组合；留空 = 不设置。",
            syn=("唤起", "主界面", "显示窗口", "热键"))
        self.hotkey_share_edit = self._hotkey_row(
            g, "分享下载", "hotkey_share", "用客户端下载最近一次分享；留空 = 不设置。",
            syn=("分享", "下载", "热键", "最近分享"), experimental=True)
        self.hotkey_share_pick_edit = self._hotkey_row(
            g, "挑选文件下载", "hotkey_share_pick",
            "用「先挑选文件」的方式下载最近一次分享；留空 = 不设置。",
            syn=("挑选", "选择文件", "分享", "热键"), experimental=True)

        g = self._group(box, "关闭行为")
        self._close_rbs = {}
        self._build_close_radios(g)

    def _hotkey_row(self, lay, label, key, desc, syn=(), experimental=False):
        meta = _SettingRow(label, desc, key, None, "ui", "全局快捷键", syn=syn,
                           default_key=key)
        if experimental:
            meta.note = _EXP_NOTE      # 先落 note：_row 依它挂 #expBadge

        def mk(host):
            box = QWidget(host)
            b = QHBoxLayout(box)
            b.setContentsMargins(0, 0, 0, 0)
            b.setSpacing(6)
            edit = HotkeyEdit(box)
            clear = QPushButton("清除", box)
            clear.setObjectName("ghostSm")
            clear.setCursor(Qt.PointingHandCursor)
            clear.clicked.connect(lambda: self._clear_hotkey(edit, key))
            edit.comboChanged.connect(
                lambda combo, k=key: self._commit(k, str(combo).strip()))
            self._reg(key, edit)
            b.addWidget(edit, 1)
            b.addWidget(clear)
            # 注册失败原因就地显示（默认隐藏：隐藏控件不占布局，行高不变）
            reason = QLabel("", box)
            reason.setObjectName("rowNote")
            reason.hide()
            b.addWidget(reason)
            self._hotkey_reason_labels[key] = reason
            return box

        box = self._row(lay, meta, mk, key=key)
        # 抓回 HotkeyEdit（回填 / 读取用）
        edit = None
        for w in self._controls.get(key, []):
            if isinstance(w, HotkeyEdit):
                edit = w
        meta.widget = edit
        if experimental:
            # 禁用目标取整个 box（HotkeyEdit + 清除按钮）；meta.widget 随后只留 HotkeyEdit
            self._exp_gate.append((meta.host, box))
        return edit

    def _build_close_radios(self, lay):
        host = QWidget(lay.parentWidget())
        b = QVBoxLayout(host)
        # 选项列表与分组标题之间留垂直间距（评审 #7）
        b.setContentsMargins(0, 6, 0, 0)
        b.setSpacing(3)
        grp = QButtonGroup(host)
        for value, text, tip in (("ask", "每次询问", "每次关闭都弹出选择。"),
                                 ("tray", "隐藏到托盘", "程序继续在后台运行。"),
                                 ("exit", "关闭程序", "停止所有监听与剪贴板监控。")):
            rb = QRadioButton(text, host)
            rb.setToolTip(tip)
            grp.addButton(rb)
            rb.toggled.connect(lambda c: self._commit_close() if c else None)
            b.addWidget(rb)
            self._close_rbs[value] = rb
        self._reg("close_action", host)
        lay.addWidget(host)

    def _build_system(self, box):
        g = self._group(box, "启动")
        # 开机自启：静默（登录后隐藏到托盘，不弹主界面）。真源是 HKCU Run 注册表项；
        # 勾选即写、取消即删，config 的 autostart_enabled 只作期望状态缓存。
        self.autostart_cb = self._check(
            g, "开机自启", "autostart_enabled",
            "登录 Windows 后自动启动，**静默隐藏到托盘、不弹主界面**（右键托盘图标"
            "或双击小图标可随时唤出）。写入当前用户的启动项（HKCU\\...\\Run），"
            "无需管理员权限。",
            syn=("开机", "自启", "启动", "登录", "开机启动", "开机自启动", "自启动"),
            default=False)
        self.autostart_cb.toggled.connect(self._on_autostart_toggled)
        g = self._group(box, "监听")
        self.interval_spin = self._spin_row(
            g, "目录扫描间隔", "poll_interval",
            "每隔多少秒扫一次监听目录；改完下一轮即生效。", 1, 30,
            syn=("轮询", "扫描", "间隔", "频率", "性能"), unit="秒", default=2)
        g = self._group(box, "历史")
        self.task_limit_spin = self._spin_row(
            g, "任务历史保留条数", "task_history_limit",
            "只清理已结束的任务，进行中的永不删除；磁盘上的旧数据在下次启动时清理。",
            1, 100000, syn=("历史", "记录", "条数", "上限", "清理"),
            unit="条", default=500)
        # 「7-Zip」一等设置组：原「解压引擎」组的开关行 + 原「7-Zip 管理…」弹窗
        # 的全部动作，现内联成一组，位置在「历史」与「版本与更新」之间。
        self._build_sevenzip_group(box)
        self._build_winrar_group(box)
        self._build_update_group(box)
        self._build_support_group(box)

    def _build_sevenzip_group(self, box):
        """7-Zip 组（内联）：状态 + 安装隔离版 / 安装全局版 / 卸载隔离版 + 开关行。

        原「解压引擎」组解散：sevenzip_check_done 开关行原样搬入本组（键义不变，
        「勾选 = 下次启动重新检测」的语义反转保持），原「7-Zip 管理…」弹窗入口
        改为内联动作行。本组**不登记任何配置键**（覆盖契约要求 covered_top_keys()
        恰为 DEFAULT_CONFIG 顶层键），引擎操作全部在后台线程（_SevenZipOp 桥回
        主线程），UI 线程绝不直接跑安装器；忙碌时所有动作按钮统一禁用。"""
        # 工作线程 -> 主线程的桥：本组只建一次（_build_domain 幂等），只连一次
        self._sz_sig = _SevenZipOp(self)
        self._sz_sig.progress.connect(self._on_sevenzip_progress)
        self._sz_sig.done.connect(self._on_sevenzip_done)
        self._sz_busy = False
        self._sz_pending = None
        self._sz_info = None

        g = self._group(box, "7-Zip")

        # 状态行：当前引擎状态（只读展示）+ 重新检测
        self.sevenzip_status_lbl = QLabel("检测中…", self)
        self.sevenzip_status_lbl.setObjectName("roval")
        self.sevenzip_recheck_btn = QPushButton("重新检测", self)
        self.sevenzip_recheck_btn.setObjectName("ghost")
        self.sevenzip_recheck_btn.setCursor(Qt.PointingHandCursor)
        self.sevenzip_recheck_btn.setToolTip(
            "重新探测本机 7-Zip：隔离版优先，其次系统版。")
        self.sevenzip_recheck_btn.clicked.connect(
            lambda _c=False: self._sevenzip_start("recheck"))
        sh, sl = self._manual_row(g)
        sl.addWidget(self._sevenzip_name(sh, "当前状态"))
        sl.addStretch(1)
        sl.addWidget(self.sevenzip_status_lbl)
        sl.addWidget(self.sevenzip_recheck_btn)

        # 安装隔离版（免管理员）/ 安装全局版（一次 UAC）/ 卸载隔离版
        self.sevenzip_install_iso_btn = self._sevenzip_action_row(
            g, "安装隔离版", "免管理员 · 不弹 UAC", "安装",
            "下载官方免安装包，解到 %APPDATA%\\AutoUnpacker\\7z（不污染系统）。",
            lambda: self._sevenzip_start("install_isolated"))
        self.sevenzip_install_global_btn = self._sevenzip_action_row(
            g, "安装全局版", "需要一次 UAC", "安装",
            "装到系统（会弹一次管理员授权），供全机所有程序使用。",
            lambda: self._sevenzip_start("install_global"))
        self.sevenzip_uninstall_btn = self._sevenzip_action_row(
            g, "卸载隔离版", "仅删隔离副本", "卸载",
            "只删 %APPDATA% 下的隔离版，不影响系统安装的 7-Zip。",
            lambda: self._sevenzip_start("uninstall_isolated"))

        # 下次启动重新检测 7-Zip（原「解压引擎」组的开关行原样搬入；键义不变）
        # sevenzip_check_done 的界面语义与键值相反：勾选 = 下次启动重新检测 = 写 False
        self.sevenzip_cb = _Switch(self)   # 名称由左侧标签承担，选框不带文字
        self._reg("sevenzip_check_done", self.sevenzip_cb)
        sh, sl = self._manual_row(g)
        sl.addWidget(self._make_name(
            sh, "下次启动重新检测 7-Zip",
            _SettingRow("下次启动重新检测 7-Zip",
                        "勾上就表示「已检测过」；取消勾选 = 下次启动重新检测，"
                        "缺失或版本过低时会弹安装引导。",
                        "sevenzip_check_done", None, "system", "7-Zip")))
        sl.addStretch(1)
        sl.addWidget(self.sevenzip_cb)
        self._rows.append(_SettingRow(
            "下次启动重新检测 7-Zip",
            "勾上就表示「已检测过」；取消勾选 = 下次启动重新检测，缺失或版本过低时会弹安装引导。",
            "sevenzip_check_done", self.sevenzip_cb, "system", "7-Zip",
            syn=("7-Zip", "7z", "检测", "重新检测", "引擎", "安装"),
            default_key="sevenzip_check_done"))
        # 语义反转：勾选 -> False（重检）；不勾 -> True（已检测）
        self.sevenzip_cb.toggled.connect(
            lambda checked: self._commit("sevenzip_check_done", not bool(checked)))

        # 首屏状态：先给不跑子进程的占位，真状态由后台检测填充（UI 线程不跑 7z）
        self._update_sevenzip_uninstall_enabled()
        self._sevenzip_start("recheck")

    def _build_winrar_group(self, box):
        """WinRAR 兜底组（可选引擎，绝不作为硬依赖）。

        两个配置键都必须经 _reg 登记（覆盖契约：covered_top_keys() 恰为
        DEFAULT_CONFIG 顶层键）：winrar_enabled 走 _check（内部已 _reg +
        _rows），winrar_path 走手工行（QLineEdit + 浏览…），与「网盘任务库
        路径」同一套结构。find_winrar 只查文件系统 / 注册表、不跑子进程，
        可在 UI 线程直接调用；本组绝不启动 WinRAR。"""
        g = self._group(box, "WinRAR 兜底")

        self.winrar_enabled_cb = self._check(
            g, "启用 WinRAR 兜底解压", "winrar_enabled",
            "7-Zip 打不开某些合法的加密 Zip64 ZIP 时，交给 WinRAR 解（更快）；"
            "关闭本项或本机没有 WinRAR 时回退内置解压。WinRAR 是可选的，"
            "缺失不影响程序运行，也不会自动安装。",
            syn=("winrar", "WinRAR", "rar", "兜底", "解压", "引擎",
                 "Zip64", "备用"),
            default=True)

        # 路径行：手工行（QLineEdit + 浏览…），与「网盘任务库路径」逐字同构
        wh, wl = self._manual_row(g)
        path_meta = _SettingRow(
            "WinRAR 路径（留空=自动探测）",
            "WinRAR.exe 的完整路径；留空 = 自动探测注册表 / 常见安装目录 / PATH，"
            "支持绿色版放在任意位置。",
            "winrar_path", None, "system", "WinRAR 兜底")
        path_meta.host = wh
        wl.addWidget(self._make_name(
            wh, "WinRAR 路径（留空=自动探测）", path_meta))
        self.winrar_path_edit = QLineEdit(wh)
        self.winrar_path_edit.setPlaceholderText("留空 = 自动探测 WinRAR.exe")
        self.winrar_path_edit.setToolTip(
            "WinRAR.exe 的完整路径（指向 exe 本身，不是安装目录）；"
            "留空自动探测（支持绿色版任意位置）。")
        wl.addWidget(self.winrar_path_edit, 1)
        self.winrar_browse_btn = QPushButton("浏览…", wh)
        self.winrar_browse_btn.setCursor(Qt.PointingHandCursor)
        self.winrar_browse_btn.clicked.connect(self._browse_winrar)
        wl.addWidget(self.winrar_browse_btn)
        self._reg("winrar_path", self.winrar_path_edit)
        self._bind_text(self.winrar_path_edit, "winrar_path",
                        lambda: str(self.winrar_path_edit.text()).strip())
        path_row = _SettingRow(
            "WinRAR 路径（留空=自动探测）",
            "WinRAR.exe 的完整路径；留空 = 自动探测注册表 / 常见安装目录 / PATH，"
            "支持绿色版放在任意位置。",
            "winrar_path", self.winrar_path_edit, "system", "WinRAR 兜底",
            syn=("winrar", "WinRAR", "rar", "路径", "绿色版", "便携版",
                 "兜底", "解压"),
            default_key="winrar_path")
        path_row.host = wh
        self._rows.append(path_row)
        # 路径变更（含回填）即重算检测状态：find_winrar 纯文件系统 + 注册表
        self.winrar_path_edit.textChanged.connect(
            lambda *_a: self._refresh_winrar_status())

        # 只读检测状态行（没有配置键，不进 _rows —— 同 7-Zip 状态行的规矩）
        sh, sl = self._manual_row(g)
        sl.addWidget(self._make_name(
            sh, "检测状态",
            _SettingRow("检测状态",
                        "当前是否能在本机找到可用的 WinRAR.exe（只读）。",
                        "", None, "system", "WinRAR 兜底")))
        sl.addStretch(1)
        self.winrar_status_lbl = QLabel("", sh)
        self.winrar_status_lbl.setObjectName("roval")
        sl.addWidget(self.winrar_status_lbl)
        self._refresh_winrar_status()

    def _refresh_winrar_status(self):
        """重算 WinRAR 检测状态（只读展示）。

        find_winrar 只做文件系统 / 注册表查询，不跑子进程，故可在 UI 线程直接
        调用；异常一律退回「未检测到」，绝不因探测失败打断设置页。"""
        try:
            path = str(self.winrar_path_edit.text()).strip()
        except Exception:
            path = ""
        try:
            found = find_winrar(path)
        except Exception:
            found = None
        try:
            if found:
                self.winrar_status_lbl.setText("已找到: %s" % found)
            else:
                self.winrar_status_lbl.setText("未检测到（留空自动探测）")
        except Exception:
            pass

    def _browse_winrar(self):
        """选 WinRAR.exe（绿色版任意位置）；选中即回填并立即提交。"""
        try:
            path, _flt = QFileDialog.getOpenFileName(
                self, "选择 WinRAR.exe", "",
                "WinRAR (WinRAR.exe);;可执行文件 (*.exe);;所有文件 (*)")
        except Exception:
            path = ""
        if path:
            self.winrar_path_edit.setText(path)
            self._flush_text(self.winrar_path_edit)   # 不等 400ms 防抖

    def _sevenzip_name(self, parent, text):
        """7-Zip 动作行的名称标签（objectName=setName，与其它行同名样式）。

        描述见 _SEVENZIP_ACTION_DESC；经 _make_name 登记到 _name_labels ->
        可悬停 / 点击出气泡。仍**不进 _rows**：这些行没有配置键，与旧版
        「7-Zip 管理」入口同一规矩——不污染搜索索引（test_sevenzip_guide.py
        D3 断言动作行不在 _rows）。"""
        return self._make_name(
            parent, text,
            _SettingRow(str(text), _SEVENZIP_ACTION_DESC.get(str(text), ""),
                        "", None, "system", "7-Zip"))

    def _sevenzip_action_row(self, lay, name, note, btn_text, tip, on_click):
        """7-Zip 动作行：名称 + 短备注 + 右侧按钮；返回按钮（不登记配置键）。"""
        host, h = self._manual_row(lay)
        h.addWidget(self._sevenzip_name(host, name))
        note_lbl = QLabel(str(note), host)
        note_lbl.setObjectName("rowNote")
        h.addWidget(note_lbl)
        h.addStretch(1)
        btn = QPushButton(str(btn_text), host)
        btn.setObjectName("ghost")
        btn.setCursor(Qt.PointingHandCursor)
        btn.setToolTip(str(tip))
        btn.clicked.connect(lambda _c=False: on_click())
        h.addWidget(btn)
        return btn

    # ---- 7-Zip 后台操作（worker 线程 -> 主线程；UI 线程绝不直接跑安装器） ----
    def _sevenzip_buttons(self):
        return [b for b in (getattr(self, "sevenzip_recheck_btn", None),
                            getattr(self, "sevenzip_install_iso_btn", None),
                            getattr(self, "sevenzip_install_global_btn", None),
                            getattr(self, "sevenzip_uninstall_btn", None))
                if b is not None]

    def _set_sevenzip_busy(self, busy):
        """忙碌时统一禁用本组所有动作按钮（完成后按文件系统状态恢复卸载按钮）。"""
        self._sz_busy = bool(busy)
        for b in self._sevenzip_buttons():
            try:
                b.setEnabled(not self._sz_busy)
            except Exception:
                pass
        if not self._sz_busy:
            self._update_sevenzip_uninstall_enabled()

    def _update_sevenzip_uninstall_enabled(self):
        """「卸载隔离版」仅在隔离版副本存在时可用（文件系统判定，不跑子进程）。"""
        btn = getattr(self, "sevenzip_uninstall_btn", None)
        if btn is None:
            return
        try:
            exists = bool(sz.ISOLATED_BIN.exists())
        except Exception:
            exists = False
        try:
            btn.setEnabled((not self._sz_busy) and exists)
        except Exception:
            pass

    def _sevenzip_set_status(self, text):
        lbl = getattr(self, "sevenzip_status_lbl", None)
        if lbl is not None:
            try:
                lbl.setText(str(text))
            except Exception:
                pass

    def _sevenzip_start(self, kind):
        """启动一次 7-Zip 后台操作。

        kind: recheck / install_isolated / install_global / uninstall_isolated。
        安装器只在这里被 worker 线程调用；完成信号由 _on_sevenzip_done 处理。"""
        if getattr(self, "_sz_busy", False):
            return
        self._sz_pending = kind
        self._set_sevenzip_busy(True)
        self._sevenzip_set_status("检测中…" if kind == "recheck" else "处理中…")
        if kind == "recheck":
            # 重新检测必须先作废版本缓存，否则拿到的还是旧版本号
            try:
                sz.invalidate_cache()
            except Exception:
                pass
        sig = self._sz_sig

        def _prog(s):
            try:
                sig.progress.emit(str(s))
            except Exception:
                pass

        def worker():
            ok = False
            msg = ""
            info = None
            try:
                if kind == "install_isolated":
                    p = sz.install_isolated(progress=_prog)
                    msg = "隔离版安装完成：%s" % p
                    ok = True
                elif kind == "install_global":
                    p = sz.install_global(progress=_prog)
                    msg = "全局版安装完成：%s" % p
                    ok = True
                elif kind == "uninstall_isolated":
                    res = sz.uninstall_isolated(progress=_prog)
                    if isinstance(res, (tuple, list)):
                        ok = bool(res[0])
                        msg = str(res[1]) if len(res) > 1 else str(res[0])
                    else:
                        ok = bool(res)
                        msg = str(res)
                else:
                    info = sz.check_environment()
                    msg = _sevenzip_status_text(info)
                    ok = True
            except Exception as e:
                msg = "操作失败：%s" % e
            try:
                if info is not None:
                    self._sz_info = info
                sig.done.emit(msg, ok)
            except Exception:
                pass

        threading.Thread(target=worker, daemon=True).start()

    def _on_sevenzip_progress(self, s):
        self._sevenzip_set_status(s)

    def _on_sevenzip_done(self, msg, ok):
        op = self._sz_pending
        self._sz_pending = None
        try:
            if self.hub:
                self.hub.log("7-Zip %s: %s" % (op, msg))
        except Exception:
            pass
        if op == "recheck":
            # 检测结束（无论成败）：状态行显示结果，不再二次重检（防死循环）
            if ok:
                self._sevenzip_apply_info(self._sz_info)
            else:
                self._sevenzip_set_status(msg)
            self._set_sevenzip_busy(False)
            return
        # 任何动作完成后：作废版本缓存 + 重新检测真实状态（刷新状态行 / 卸载可用性）
        try:
            sz.invalidate_cache()
        except Exception:
            pass
        self._set_sevenzip_busy(False)
        self._sevenzip_start("recheck")

    def _sevenzip_apply_info(self, info):
        self._sevenzip_set_status(_sevenzip_status_text(info))
        self._update_sevenzip_uninstall_enabled()

    def _build_update_group(self, box):
        """版本与更新：当前版本 + 手动「检查更新」（本页唯一联网点）+ 更新动作，**同一排**。

        不再单起一行「检查更新」标题（与按钮文字重复）；版本号、检查按钮、
        更新动作与状态并排。本组**不登记任何配置键**：覆盖契约要求
        covered_top_keys() 恰为 DEFAULT_CONFIG 顶层键（不多不少），而版本 /
        检查结果都是只读展示与一次性动作，不落配置。"""
        # 工作线程 -> 主线程的桥（见类顶信号说明）：只连一次
        self._updateChecked.connect(self._on_check_update_done)
        self._updateProgress.connect(self._set_update_status)
        self._updateApplied.connect(self._on_apply_update_done)

        g = self._group(box, "版本与更新")
        self.version_label = QLabel(_current_version(), self)
        self.version_label.setObjectName("roval")
        self.check_update_btn = QPushButton("检查更新", self)
        self.check_update_btn.setObjectName("ghost")
        self.check_update_btn.setCursor(Qt.PointingHandCursor)
        self.check_update_btn.setToolTip("手动点一次才联网查询 GitHub 最新版本。")
        self.check_update_btn.clicked.connect(self._on_check_update)
        self.open_release_btn = QPushButton("前往下载更新", self)
        self.open_release_btn.setObjectName("primary")
        self.open_release_btn.setCursor(Qt.PointingHandCursor)
        self.open_release_btn.setToolTip("在浏览器打开 GitHub 发布页，下载最新版。")
        self.open_release_btn.clicked.connect(self._open_release_page)
        self.open_release_btn.hide()
        self.install_update_btn = QPushButton("立即更新", self)
        self.install_update_btn.setObjectName("primary")
        self.install_update_btn.setCursor(Qt.PointingHandCursor)
        self.install_update_btn.setToolTip(
            "一键下载并安装新版本；新版启动失败会自动回滚并重启旧版。")
        self.install_update_btn.clicked.connect(self._on_apply_update)
        self.install_update_btn.hide()
        self._update_latest = ""
        self.update_status = QLabel("", self)
        self.update_status.setObjectName("rowNote")
        # 同一排：名称 + 当前版本号 + 检查更新 + (立即更新) + (前往下载更新) + 状态
        rh, rl = self._manual_row(g)
        rl.addWidget(self._make_name(
            rh, "当前版本",
            _SettingRow("当前版本",
                        "程序当前安装的版本号；「检查更新」手动联网查询最新版本。",
                        "", None, "system", "版本与更新")))
        rl.addWidget(self.version_label)
        rl.addWidget(self.check_update_btn)
        rl.addWidget(self.install_update_btn)
        rl.addWidget(self.open_release_btn)
        rl.addWidget(self.update_status)
        rl.addStretch(1)
        self._rows.append(_SettingRow(
            "当前版本",
            "程序当前安装的版本号；「检查更新」手动联网查询最新版本，发现新版本时"
            "可一键更新或前往发布页下载。",
            "", self.check_update_btn, "system", "版本与更新",
            syn=("版本", "版本号", "当前版本", "更新", "检查更新", "升级",
                 "新版", "下载")))

    def _build_support_group(self, box):
        """支持作者（页尾）：一行说明 + 「打开 GitHub 仓库」按钮。

        放在「版本与更新」之后：都属「关于本程序」的收尾区，页尾是这类入口的惯例
        位置。本组**不登记任何配置键**（覆盖契约要求 covered_top_keys() 恰为
        DEFAULT_CONFIG 顶层键，不多不少）；按钮只在默认浏览器打开仓库首页，
        绝不联网检查更新、绝不改动本机任何文件。"""
        g = self._group(box, "支持作者")
        self.star_repo_btn = QPushButton("打开 GitHub 仓库", self)
        self.star_repo_btn.setObjectName("primary")
        self.star_repo_btn.setCursor(Qt.PointingHandCursor)
        self.star_repo_btn.setToolTip("在默认浏览器打开项目仓库，点个 Star 支持作者。")
        self.star_repo_btn.clicked.connect(self._open_repo_page)
        # 文案口径：点 Star 的对象是**仓库**（GitHub 的概念），软件本体用「程序」；
        # 「项目」偏工程管理，二者混用才别扭。
        self.support_hint = QLabel(
            "如果这个小工具帮到了你，欢迎到 GitHub 仓库点个 Star 支持一下。", self)
        self.support_hint.setObjectName("rowNote")
        rh, rl = self._manual_row(g)
        rl.addWidget(self._make_name(
            rh, "支持作者",
            _SettingRow("支持作者",
                        "在默认浏览器打开项目仓库，点个 Star 支持作者"
                        "（本程序完全免费、无广告，Star 是最好的鼓励）。",
                        "", None, "system", "支持作者")))
        rl.addWidget(self.support_hint)
        rl.addStretch(1)
        rl.addWidget(self.star_repo_btn)
        self._rows.append(_SettingRow(
            "支持作者",
            "如果这个小工具帮到了你，欢迎到 GitHub 仓库点个 Star 支持一下。",
            "", self.star_repo_btn, "system", "支持作者",
            syn=("支持", "支持作者", "star", "星标", "收藏", "点赞",
                 "仓库", "github", "作者", "打赏", "赞助")))

    def _build_lab(self, box):
        """实验性：一个总开关 + 两条**并列**的网盘通路（百度 / UC 网页端）。

        结构（2026-11 按用户要求重排）：
            总开关
              └─ 百度网盘（客户端拉起）   ← 子开关 + 自己的细项
              └─ UC 网盘网页端（fast）    ← 子开关 + 自己的细项
        两条通路互不影响：关掉其中一条，另一条照常工作。
        """
        g = self._group(box, "总开关")
        self.experimental_cb = self._check(
            g, "开启实验性功能", "experimental_enabled",
            "默认关闭、可能不稳定。开启后解锁下面两条独立的网盘通路，"
            "它们各自还有自己的子开关，互不影响。",
            syn=("实验性", "总开关", "不稳定", "测试", "网盘"), default=False)
        self.experimental_cb.toggled.connect(lambda _s: self._sync_experimental())
        # 常驻一句话：说清开启后最容易被注意到的行为差异。#stripHint 由
        # _finalize_group_cards 统一补 16px 缩进，与卡内其它说明文字对齐。
        self.experimental_hint = QLabel(
            "开启后，二维码解析出的百度网盘链接不再自动用浏览器打开，"
            "并按下面两条通路各自的开关决定行为。",
            g.parentWidget())
        self.experimental_hint.setObjectName("stripHint")
        self.experimental_hint.setWordWrap(True)
        g.addWidget(self.experimental_hint)

        self._build_lab_baidu(box)
        self._build_lab_uc(box)

    def _build_lab_baidu(self, box):
        """百度网盘通路（实验性子开关 + 细项）。

        原来在「链接与网盘」页的「网盘与分享」组，2026-11 整体搬到这里，
        与 UC 通路并列。2026-11-10 拆键：链路门 baidu_link_enabled 与
        「复制链接后自动拉起下载」baidu_auto_invoke 分家（此前共用一个键，
        想用 Alt+2 就必须连自动下载一起打开）。
        """
        g = self._group(box, "百度网盘链路")
        # 分组卡的实体控件（_group 返回的是卡内布局，其 parentWidget 才是整块卡）：
        # 实验性总开关关闭时整块隐藏，见 _apply_gates。
        self._baidu_group_block = g.parentWidget()
        # ①② 两行（2026-11-10 拆键，用户口径 A）：
        #   ①「启用百度网盘链路」→ baidu_link_enabled：**只是链路门**（Alt+2/Alt+3
        #     是否生效）。以前它和「自动拉起」共用 baidu_auto_invoke，导致想用手势
        #     就必须连「复制即下载」一起打开 —— 现在拆开，进门不等于自动下载。
        #   ②「复制链接后自动拉起下载」→ baidu_auto_invoke：真正的自动下载，默认关，
        #     且只在①开着时可勾（二级门控见 _apply_gates 的 _baidu_link_subs）。
        # ①沿用 _check(experimental=True)：它顶替的正是原来那行（_exp_gate/_exp_badges
        # 因此仍是 5 条，离线验收锁定值不变，只换了键与文案）。②是**新增**行，走
        # 手工行 + _exp_extra_gate/_exp_extra_badge（后加行不得扩锁定表）。
        self.baidu_link_cb = self._check(
            g, "启用百度网盘链路", "baidu_link_enabled",
            "开启后：Alt+2 / Alt+3 才能把剪贴板里的百度分享链接交给网盘客户端下载；"
            "本组细项也才可用。**本项不会自动下载** —— 复制到分享链接只记录，"
            "要自动下载请再开下一项「复制链接后自动拉起下载」。",
            syn=("网盘", "链路", "百度", "启用", "Alt+2", "Alt+3", "手势"),
            default=False, experimental=True)
        # 链路门一变，②那一行的可用性要立刻跟着变（否则勾了也无效）。
        self.baidu_link_cb.toggled.connect(lambda _c: self._apply_gates())

        ah, al = self._manual_row(g)
        auto_meta = _SettingRow(
            "复制链接后自动拉起下载",
            "开启后：复制到百度网盘分享链接时**自动**交给网盘客户端下载（整包）。"
            "默认关 —— 关着时只记录链接，用 Alt+2 / Alt+3 手动拉起。"
            "会自动触发下载，请确认来源可信；本项需要「启用百度网盘链路」开着。",
            "baidu_auto_invoke", None, "lab", "百度网盘链路",
            syn=("自动拉起", "复制", "自动", "客户端", "下载", "百度"))
        auto_meta.host = ah
        auto_meta.note = _EXP_NOTE
        al.addWidget(self._make_name(ah, "复制链接后自动拉起下载", auto_meta))
        al.addWidget(self._exp_extra_badge(ah, ah), 0, Qt.AlignVCenter)
        al.addStretch(1)
        self.baidu_auto_invoke_cb = _Switch(ah)
        self.baidu_auto_invoke_cb.toggled.connect(
            lambda checked: self._commit("baidu_auto_invoke", bool(checked)))
        self._reg("baidu_auto_invoke", self.baidu_auto_invoke_cb)
        al.addWidget(self.baidu_auto_invoke_cb)
        auto_meta.widget = self.baidu_auto_invoke_cb
        self._rows.append(auto_meta)
        self._exp_extra_gate.append((ah, (self.baidu_auto_invoke_cb,)))
        self._baidu_link_subs = [(ah, (self.baidu_auto_invoke_cb,))]
        self.share_wait_spin = self._spin_row(
            g, "分享等待时长", "share_gesture_wait_sec",
            "分享手势最多等「解析中链接」多少秒；超时取消、不回退旧链接（5~600）。",
            5, 600, syn=("分享", "手势", "等待", "超时", "解析中"),
            unit="秒", default=120, experimental=True)
        # 验证码调试通知：观察自动识别成功率用（含成功也通知）。
        # 刻意**不**走实验性门控登记表（_exp_gate/_exp_extra_gate 的计数被
        # 离线验收锁定，后加行不得扩它）；它只是日志/通知开关，不影响链路行为。
        self.vcode_debug_cb = self._check(
            g, "验证码调试通知", "vcode_debug_notify",
            "每次识别都通知我，观察成功率（含自动成功；仅在分享链路命中"
            "百度图形验证码时才有事件）。",
            syn=("验证码", "vcode", "调试", "通知", "识别", "分享"),
            default=False)
        # 注意：方案 §5.5 的「分享下载前先让我挑选文件」(baidu_pick_before_download)
        # 在本机 config 里已被 _sanitize_cfg 显式 pop（该功能 v2.1.6 退场）。若在此
        # 放一个活控件，用户一勾就写一个「加载即被丢弃」的键 → 回读校验必失败、
        # 界面报「保存失败」。故按落地纪律「冲突项先搁置」不渲染该项（见交回清单）。
        bah, bal = self._manual_row(g)
        db_meta = _SettingRow("网盘任务库路径",
                              "BaiduYunGuanjia.db 的位置；留空自动探测。",
                              "baidu_task_db", None, "lab", "百度网盘链路")
        db_meta.host = bah
        db_meta.note = _EXP_NOTE
        bal.addWidget(self._make_name(bah, "网盘任务库路径", db_meta))
        bal.addWidget(self._exp_badge(bah, bah), 0, Qt.AlignVCenter)
        self.baidu_db_edit = QLineEdit(bah)
        self.baidu_db_edit.setPlaceholderText("留空 = 自动探测网盘客户端任务库")
        self.baidu_db_edit.setToolTip("BaiduYunGuanjia.db 路径；留空自动探测。")
        bal.addWidget(self.baidu_db_edit, 1)
        self.baidu_db_browse_btn = QPushButton("浏览", bah)
        self.baidu_db_browse_btn.setCursor(Qt.PointingHandCursor)
        self.baidu_db_browse_btn.clicked.connect(self._browse_baidu_db)
        bal.addWidget(self.baidu_db_browse_btn)
        self._reg("baidu_task_db", self.baidu_db_edit)
        self._bind_text(self.baidu_db_edit, "baidu_task_db",
                        lambda: str(self.baidu_db_edit.text()).strip())
        db_row = _SettingRow(
            "网盘任务库路径", "BaiduYunGuanjia.db 的位置；留空自动探测。",
            "baidu_task_db", self.baidu_db_edit, "lab", "百度网盘链路",
            syn=("任务库", "数据库", "路径", "探测", "百度"))
        db_row.host = bah
        db_row.note = _EXP_NOTE
        self._rows.append(db_row)
        # 与搬家前一致：仍走 _exp_gate（离线验收把该表锁定为 5 条，只换展示位置）。
        self._exp_gate.append(
            (bah, (self.baidu_db_edit, self.baidu_db_browse_btn)))
        # 网盘客户端进程名（两个「客户端是否在运行」检测点共用）：同一套手工行结构。
        pah, pal = self._manual_row(g)
        proc_meta = _SettingRow(
            "网盘客户端进程名",
            "逗号分隔的客户端进程名；留空 = 使用内置默认。百度更换客户端进程名后在此补充。",
            "baidu_client_proc_names", None, "lab", "百度网盘链路")
        proc_meta.host = pah
        proc_meta.note = _EXP_NOTE
        pal.addWidget(self._make_name(pah, "网盘客户端进程名", proc_meta))
        pal.addWidget(self._exp_extra_badge(pah, pah), 0, Qt.AlignVCenter)
        self.baidu_proc_edit = QLineEdit(pah)
        self.baidu_proc_edit.setPlaceholderText(
            "留空 = 使用内置默认（BaiduNetdisk.exe 等 3 个）")
        self.baidu_proc_edit.setToolTip(
            "逗号分隔的客户端进程名（半角 / 全角逗号都行）；留空 = 使用内置默认；"
            "百度更换客户端进程名后在此补充。")
        pal.addWidget(self.baidu_proc_edit, 1)
        self._reg("baidu_client_proc_names", self.baidu_proc_edit)
        self._bind_text(self.baidu_proc_edit, "baidu_client_proc_names",
                        lambda: str(self.baidu_proc_edit.text()).strip())
        proc_row = _SettingRow(
            "网盘客户端进程名",
            "逗号分隔的客户端进程名；留空 = 使用内置默认。百度更换客户端进程名后在此补充。",
            "baidu_client_proc_names", self.baidu_proc_edit, "lab", "百度网盘链路",
            syn=("客户端", "进程名", "进程", "百度", "网盘", "BaiduNetdisk"))
        proc_row.host = pah
        proc_row.note = _EXP_NOTE
        self._rows.append(proc_row)
        self._exp_extra_gate.append((pah, (self.baidu_proc_edit,)))
        # 下载请求通道（2026-11-10）：直连拿不到令牌时，是否借本机 Edge 的手在
        # **页面上下文里**重放请求（页面自带 ab_sr/ndut_fmt/jsToken）。
        # 走 _exp_extra_gate —— _exp_gate/_exp_badges 的计数被离线验收锁定，
        # 后加行不得扩它。
        dh, dl = self._manual_row(g)
        bridge_meta = _SettingRow(
            "下载请求通道",
            "直连被百度风控（要求图形验证码）时，是否借本机 Edge 在页面里重发请求。"
            "静默模式不显示任何窗口；可见模式会开一个浏览器窗口但指纹最真；"
            "只用直连 = 不使用浏览器。",
            "baidu_bridge_mode", None, "lab", "百度网盘链路",
            syn=("百度", "验证码", "风控", "浏览器", "通道", "Edge", "静默", "headless"))
        bridge_meta.host = dh
        bridge_meta.note = _EXP_NOTE
        dl.addWidget(self._make_name(dh, "下载请求通道", bridge_meta))
        dl.addWidget(self._exp_extra_badge(dh, dh), 0, Qt.AlignVCenter)
        dl.addStretch(1)
        self.baidu_bridge_combo = QComboBox(dh)
        for _label, _val in (
                ("静默浏览器（推荐，不显示窗口）", "headless"),
                ("可见浏览器（指纹最真，会开窗口）", "visible"),
                ("只用直连（不用浏览器）", "off"),):
            self.baidu_bridge_combo.addItem(_label, _val)
        self.baidu_bridge_combo.setMinimumWidth(280)
        self.baidu_bridge_combo.currentIndexChanged.connect(
            lambda _i: self._commit(
                "baidu_bridge_mode",
                str(self.baidu_bridge_combo.currentData() or "headless")))
        self._reg("baidu_bridge_mode", self.baidu_bridge_combo)
        dl.addWidget(self.baidu_bridge_combo)
        bridge_meta.widget = self.baidu_bridge_combo
        self._rows.append(bridge_meta)
        self._exp_extra_gate.append((dh, (self.baidu_bridge_combo,)))
        # 优先 IPv4（2026-11-10）：百度对 v6 出站的分享下载几乎必弹验证码。
        # 只影响百度域名的解析（进程内做，不需要改 hosts / 管理员权限）。
        vh, vl = self._manual_row(g)
        v4_meta = _SettingRow(
            "优先用 IPv4",
            "百度对 IPv6 出站的分享下载几乎必弹验证码（社区长期反馈）。开启后"
            "只影响百度域名的解析：直连只取 A 记录，浏览器桥也钉到 A 记录；"
            "其它网站、其它功能完全不受影响。不需要改 hosts、不需要管理员权限。",
            "baidu_force_ipv4", None, "lab", "百度网盘链路",
            syn=("百度", "IPv6", "IPv4", "验证码", "hosts", "网络", "解析"))
        v4_meta.host = vh
        v4_meta.note = _EXP_NOTE
        vl.addWidget(self._make_name(vh, "优先用 IPv4", v4_meta))
        vl.addWidget(self._exp_extra_badge(vh, vh), 0, Qt.AlignVCenter)
        self.baidu_v4_cb = _Switch(vh)
        self.baidu_v4_cb.toggled.connect(
            lambda checked: self._commit("baidu_force_ipv4", bool(checked)))
        self._reg("baidu_force_ipv4", self.baidu_v4_cb)
        vl.addWidget(self.baidu_v4_cb)
        vl.addStretch(1)
        v4_meta.widget = self.baidu_v4_cb
        self._rows.append(v4_meta)
        self._exp_extra_gate.append((vh, (self.baidu_v4_cb,)))
        self.share_nologin_hint = self._hint(
            "⚠ 实验性提示：该链路不携带浏览器登录态，也不使用浏览器 cookie。"
            "若百度网盘客户端未在运行，唤起可能让客户端进入未登录状态；"
            "因此自动拉起前会先检查客户端进程，未运行时跳过并提示。", self, warn=True)
        g.addWidget(self.share_nologin_hint)
        self._share_nologin_hint = self.share_nologin_hint

        self._exp_subs = (self.baidu_auto_invoke_cb,
                          self.baidu_db_edit, self.baidu_db_browse_btn,
                          self.share_nologin_hint)

    def _build_lab_uc(self, box):
        """UC 网盘网页端（实验性）：子开关 + 细项。

        与百度链路**并列但完全独立**：用自己的键（uc_web_enabled / uc_downloader /
        uc_download_dir / uc_phone），百度那条链路的任何配置与逻辑都不动。
        门控走独立登记表 _exp_extra_gate/_exp_extra_badges（_exp_gate 的计数被离线
        验收锁定，后加行不得扩它）。
        """
        g = self._group(box, "UC 网页端链路（功能不完善）")
        self._uc_group_block = g.parentWidget()
        self.uc_hint = self._hint(_UC_HINT_READY, g.parentWidget(), warn=True)
        g.addWidget(self.uc_hint)

        # ---- 行1：总开关 ----
        uh, ul = self._manual_row(g)
        uc_meta = _SettingRow(
            "启用 UC 网盘网页端",
            "开启后：识别到 UC 分享链接时打开内嵌浏览器下载；与百度链路互不影响。"
            "（功能不完善，默认关闭，不建议日常使用）",
            "uc_web_enabled", None, "lab", "UC 网页端链路",
            syn=("UC", "uc", "网盘", "uc网盘", "fast.uc.cn", "网页端", "实验性", "浏览器"))
        uc_meta.host = uh
        uc_meta.note = _EXP_NOTE
        ul.addWidget(self._make_name(uh, "启用 UC 网页端链路（fast.uc.cn）", uc_meta))
        ul.addWidget(self._exp_extra_badge(uh, uh), 0, Qt.AlignVCenter)
        ul.addStretch(1)
        self.uc_web_cb = _Switch(uh)
        self.uc_web_cb.toggled.connect(
            lambda checked: self._commit("uc_web_enabled", bool(checked)))
        self._reg("uc_web_enabled", self.uc_web_cb)
        ul.addWidget(self.uc_web_cb)
        self.uc_open_btn = QPushButton("打开 UC 窗口", uh)
        self.uc_open_btn.setToolTip("立即打开内嵌浏览器（也可直接粘贴 UC 分享链接自动触发）")
        self.uc_open_btn.clicked.connect(lambda: self.ucWindowRequested.emit())
        ul.addWidget(self.uc_open_btn)
        uc_meta.widget = self.uc_web_cb
        self._rows.append(uc_meta)

        # ---- 行1b：无头运行（只后台，不显示 UC 窗口）----
        hh, hl = self._manual_row(g)
        headless_meta = _SettingRow(
            "UC 无头运行",
            "勾选后不显示 UC 窗口，只在后台跑登录态/接口/下载（下次打开/触发时生效）。"
            "登录本身仍需有头手动完成一次（登录态保存在 uc_profile）。",
            "uc_headless", None, "lab", "UC 网页端链路",
            syn=("UC", "无头", "headless", "后台", "不显示", "窗口"))
        headless_meta.host = hh
        headless_meta.note = _EXP_NOTE
        hl.addWidget(self._make_name(hh, "无头运行（不显示 UC 窗口）", headless_meta))
        hl.addWidget(self._exp_extra_badge(hh, hh), 0, Qt.AlignVCenter)
        hl.addStretch(1)
        self.uc_headless_cb = _Switch(hh)
        self.uc_headless_cb.toggled.connect(
            lambda checked: self._commit("uc_headless", bool(checked)))
        self._reg("uc_headless", self.uc_headless_cb)
        hl.addWidget(self.uc_headless_cb)
        headless_meta.widget = self.uc_headless_cb
        self._rows.append(headless_meta)

        # ---- 行2：记住的登录手机号（仅本地，可清空）----
        nh, nl = self._manual_row(g)
        phone_meta = _SettingRow(
            "UC 登录手机号",
            "记住登录用的手机号，下次打开 UC 窗口时自动预填；只保存在本地配置里。",
            "uc_phone", None, "lab", "UC 网页端链路",
            syn=("UC", "手机号", "登录", "记住", "账号", "预填"))
        phone_meta.host = nh
        phone_meta.note = _EXP_NOTE
        nl.addWidget(self._make_name(nh, "UC 登录手机号", phone_meta))
        nl.addWidget(self._exp_extra_badge(nh, nh), 0, Qt.AlignVCenter)
        self.uc_phone_edit = QLineEdit(nh)
        self.uc_phone_edit.setPlaceholderText("留空 = 不预填")
        self.uc_phone_edit.setMaximumWidth(200)
        self.uc_phone_edit.setMaxLength(11)
        self._reg("uc_phone", self.uc_phone_edit)
        self._bind_text(self.uc_phone_edit, "uc_phone",
                        lambda: str(self.uc_phone_edit.text()).strip())
        nl.addWidget(self.uc_phone_edit)
        nl.addStretch(1)
        phone_meta.widget = self.uc_phone_edit
        self._rows.append(phone_meta)

        # ---- 行2：下载链接交给谁 ----
        dh, dl = self._manual_row(g)
        dl_meta = _SettingRow(
            "UC 下载链接交给",
            "自动：装了 IDM 就用 IDM，否则交给默认浏览器。也可以只复制链接，"
            "让迅雷 / FDM 等「监视剪贴板」的下载器自己接管。",
            "uc_downloader", None, "lab", "UC 网页端链路",
            syn=("UC", "下载器", "IDM", "迅雷", "剪贴板", "浏览器", "接管"))
        dl_meta.host = dh
        dl_meta.note = _EXP_NOTE
        dl.addWidget(self._make_name(dh, "UC 下载链接交给", dl_meta))
        dl.addWidget(self._exp_extra_badge(dh, dh), 0, Qt.AlignVCenter)
        dl.addStretch(1)
        self.uc_dl_combo = QComboBox(dh)
        for label, value in (
            ("自动（有 IDM 用 IDM，否则浏览器）", "auto"),
            ("始终用 IDM", "idm"),
            ("总是交给默认浏览器", "browser"),
            ("只复制链接（迅雷 / FDM 自动接管）", "clipboard"),
        ):
            self.uc_dl_combo.addItem(label, value)
        self.uc_dl_combo.setMinimumWidth(260)
        self.uc_dl_combo.currentIndexChanged.connect(
            lambda _i: self._commit("uc_downloader",
                                    str(self.uc_dl_combo.currentData() or "auto")))
        self._reg("uc_downloader", self.uc_dl_combo)
        dl.addWidget(self.uc_dl_combo)
        dl_meta.widget = self.uc_dl_combo
        self._rows.append(dl_meta)

        # ---- 行3：IDM 保存目录（留空 = IDM 默认）----
        ph, pl = self._manual_row(g)
        dir_meta = _SettingRow(
            "UC 下载保存目录",
            "仅「用 IDM 下载」时生效；留空 = 用 IDM 自己的默认目录。",
            "uc_download_dir", None, "lab", "UC 网页端链路",
            syn=("UC", "保存目录", "下载目录", "IDM", "文件夹"))
        dir_meta.host = ph
        dir_meta.note = _EXP_NOTE
        pl.addWidget(self._make_name(ph, "UC 下载保存目录", dir_meta))
        pl.addWidget(self._exp_extra_badge(ph, ph), 0, Qt.AlignVCenter)
        self.uc_dir_edit = QLineEdit(ph)
        self.uc_dir_edit.setPlaceholderText("留空 = 使用 IDM 默认下载目录")
        self._reg("uc_download_dir", self.uc_dir_edit)
        self._bind_text(self.uc_dir_edit, "uc_download_dir",
                        lambda: str(self.uc_dir_edit.text()).strip())
        pl.addWidget(self.uc_dir_edit, 1)
        self.uc_dir_btn = QPushButton("浏览…", ph)
        self.uc_dir_btn.clicked.connect(self._pick_uc_dir)
        pl.addWidget(self.uc_dir_btn)
        dir_meta.widget = self.uc_dir_edit
        self._rows.append(dir_meta)

        cluster = (self.uc_web_cb, self.uc_open_btn, self.uc_headless_cb,
                   self.uc_phone_edit, self.uc_dl_combo,
                   self.uc_dir_edit, self.uc_dir_btn)
        for host in (uh, hh, nh, dh, ph):
            host.setProperty("off", False)
        self._exp_extra_gate.append((uh, (self.uc_web_cb, self.uc_open_btn)))
        self._exp_extra_gate.append((hh, (self.uc_headless_cb,)))
        self._exp_extra_gate.append((nh, (self.uc_phone_edit,)))
        self._exp_extra_gate.append((dh, (self.uc_dl_combo,)))
        self._exp_extra_gate.append((ph, (self.uc_dir_edit, self.uc_dir_btn)))
        self._uc_cluster = cluster

    def _pick_uc_dir(self):
        start = str(self.uc_dir_edit.text() or "").strip()
        path = QFileDialog.getExistingDirectory(self, "选择 UC 下载保存目录", start)
        if path:
            self.uc_dir_edit.setText(path)

    def _build_dirs(self, box):
        self.dirs_box = box
        self._dir_card_widgets = []
        # 覆盖契约：顶层 watch_paths 的归属控件 = 本领域容器（「删除源文件」总控
        # 退场后落这里；逐目录删源由每张卡的 dir.delete_source 承载）。
        self._reg("watch_paths", box.parentWidget())
        self.rebuild_dirs()

    def rebuild_dirs(self):
        """按 watch_paths 重建目录卡（2 列 grid + 状态胶囊 + 虚线页脚；§7/§8 #9）。

        旧卡必须**先注销**再销毁：卡内控件登记在 `_controls`（dir.* 键）与
        `_text_timers` 里，若只 setParent(None) 丢引用，QFrame 会被 C++ 析构、
        其子控件随之被删，但登记表仍持有野指针 → 之后任何遍历 `_controls` 的
        代码都会 RuntimeError。这里先把旧卡下的控件从登记表里摘掉。"""
        if not hasattr(self, "dirs_box"):
            return                       # 「监听目录」领域尚未物化：无可重建
        box = self.dirs_box
        old_cards = list(getattr(self, "_dir_card_widgets", []))
        # 清空旧的目录卡（先注销登记，再销毁）
        for w in old_cards:
            try:
                stale = w.findChildren(QWidget)
            except Exception:
                stale = []
            for child in stale:
                for store in (self._controls, self._text_timers):
                    for k, lst in list(store.items()):
                        if isinstance(lst, list):
                            store[k] = [x for x in lst if x is not child]
                        elif lst is child:
                            store.pop(k, None)
                self._name_labels.pop(id(child), None)
            try:
                w.setParent(None)
                w.deleteLater()
            except Exception:
                pass
        self._dir_card_widgets = []
        # 旧卡的阴影引用同步摘掉（避免主题切换时重贴到已销毁对象）
        self._shadow_widgets = [w for w in self._shadow_widgets if w not in old_cards]
        try:
            entries = [e for e in (self._snapshot().get("watch_paths") or [])
                       if isinstance(e, dict)]
        except Exception:
            entries = []
        for idx, entry in enumerate(entries):
            card = _CardFrame(box.parentWidget())
            card.setObjectName("dirCard")
            cv = QVBoxLayout(card)
            cv.setContentsMargins(16, 14, 16, 14)   # dircard padding 14/16
            cv.setSpacing(12)

            head = QHBoxLayout()
            head.setSpacing(9)
            head.addWidget(Glyph("folder", card, 16, role="muted"))
            path = str(entry.get("path") or "（未设置路径）")
            hlbl = QLabel(path, card)
            # objectName 保持 sectionTitle（离线验收按 2 + 目录卡数 计数），
            # 视觉上由 [role="dirPath"] 规则取 13.5px/700（§7）
            hlbl.setObjectName("sectionTitle")
            hlbl.setProperty("role", "dirPath")
            head.addWidget(hlbl)
            on = bool(entry.get("enabled", True))
            pill = QLabel("已启用" if on else "已停用", card)
            pill.setObjectName("statusPill")
            pill.setProperty("on", on)
            pill.setProperty("off", not on)
            head.addWidget(pill)
            head.addStretch(1)
            cv.addLayout(head)

            # 2 列 QGridLayout（列距 24 / 行距 16）：左列 路径 / 解压到 / 删除源，
            # 右列 启用 / 监听模式 / 回收站策略（与设计稿 thumbs 一致）
            grid = QGridLayout()
            grid.setContentsMargins(0, 0, 0, 0)
            grid.setHorizontalSpacing(24)
            grid.setVerticalSpacing(16)
            grid.addWidget(self._dir_field_path(card, idx, entry), 0, 0, Qt.AlignTop)
            grid.addWidget(self._dir_field_enabled(card, idx, entry), 0, 1, Qt.AlignTop)
            grid.addWidget(self._dir_field_output(card, idx, entry), 1, 0, Qt.AlignTop)
            grid.addWidget(self._dir_field_mode(card, idx, entry), 1, 1, Qt.AlignTop)
            grid.addWidget(self._dir_field_delete(card, idx, entry), 2, 0, Qt.AlignTop)
            grid.addWidget(self._dir_field_policy(card, idx, entry), 2, 1, Qt.AlignTop)
            cv.addLayout(grid)

            foot = QFrame(card)
            foot.setObjectName("dirFoot")
            fl = QHBoxLayout(foot)
            fl.setContentsMargins(12, 10, 12, 10)
            fl.setSpacing(8)
            note = QLabel("字段改动立即保存；增删目录请在右侧弹窗里完成。", foot)
            note.setObjectName("stripHint")
            note.setWordWrap(True)
            fl.addWidget(note, 1)
            # 「打开目录设置」放进本卡虚线页脚：归属明确（多目录时不会歧义）
            open_btn = QPushButton("打开目录设置", foot)
            open_btn.setCursor(Qt.PointingHandCursor)
            open_btn.setToolTip("打开「%s」的目录设置弹窗" % path)
            open_btn.clicked.connect(
                lambda _c=False, i=idx, e=dict(entry): self._open_dir_dialog(i, e))
            fl.addWidget(open_btn, 0)
            cv.addWidget(foot)

            try:
                _apply_card_shadow(card, "card")
                self._shadow_widgets.append(card)
            except Exception:
                pass
            box.addWidget(card)
            self._dir_card_widgets.append(card)
            repolish_tree(card)

    def _dir_set(self, idx, field, value):
        """就地改某目录某字段（整段 watch_paths 写回，绝不丢其它字段）。"""
        entries = [dict(e) for e in (self._snapshot().get("watch_paths") or [])
                   if isinstance(e, dict)]
        if not (0 <= idx < len(entries)):
            return
        entries[idx][field] = value
        self._commit("watch_paths", entries)

    def _dir_label(self, card, text, key=None, desc="", bubble=True):
        lbl = QLabel(text, card)
        lbl.setObjectName("setName")
        lbl.setCursor(Qt.PointingHandCursor)
        lbl.installEventFilter(self)
        meta = _SettingRow(text, desc, key or "watch_paths", None, "dirs", "目录",
                           bubble=bubble)
        # 与 _make_name 同一约定：bubble=False 的目录字段不登记 -> 无气泡。
        if meta.bubble:
            self._name_labels[id(lbl)] = (lbl, meta)
        return lbl, meta

    def _dir_cell(self, card, label, key, badge_key=None, risk=False,
                  desc="", bubble=True):
        """目录卡字段格：标签行（可带风险徽章）+ 控件区（调用方追加）；返回 (cell, v)。"""
        cell = QFrame(card)
        cell.setObjectName("dirFieldRisk" if risk else "dirField")
        cell.setAttribute(Qt.WA_StyledBackground, True)
        v = QVBoxLayout(cell)
        if risk:
            v.setContentsMargins(10, 8, 10, 8)
        else:
            v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(5)
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(6)
        lbl, meta = self._dir_label(cell, label, key, desc=desc, bubble=bubble)
        meta.risk = bool(risk)
        self._rows.append(meta)
        top.addWidget(lbl)
        if risk:
            badge = QLabel("风险", cell)
            badge.setObjectName("riskBadge")
            top.addWidget(badge)
            if badge_key:
                self._risk_badges[badge_key] = badge
        top.addStretch(1)
        v.addLayout(top)
        return cell, v

    def _dir_field_path(self, card, idx, entry):
        # 气泡政策：监听路径名称已自解释且无副作用 -> 不出气泡。
        cell, v = self._dir_cell(card, "监听路径", "dir.path", bubble=False)
        h = QHBoxLayout()
        h.setSpacing(6)
        edit = QLineEdit(cell)
        edit.setText(str(entry.get("path") or ""))
        edit.setPlaceholderText("要盯着的文件夹")
        self._reg("dir.path", edit)
        self._bind_text(edit, "watch_paths",
                        lambda i=idx, e=edit: self._dir_collect(i, "path", e.text()))
        h.addWidget(edit, 1)
        browse = QPushButton("浏览", cell)
        browse.setCursor(Qt.PointingHandCursor)
        browse.clicked.connect(lambda: self._browse_dir(idx, edit, "path"))
        h.addWidget(browse)
        v.addLayout(h)
        return cell

    def _dir_field_output(self, card, idx, entry):
        # 气泡政策：解压路径名称已自解释且无副作用 -> 不出气泡。
        cell, v = self._dir_cell(card, "解压到", "dir.output_dir", bubble=False)
        h = QHBoxLayout()
        h.setSpacing(6)
        edit = QLineEdit(cell)
        edit.setText(str(entry.get("output_dir") or ""))
        edit.setPlaceholderText("留空 = 同目录下建同名文件夹")
        self._reg("dir.output_dir", edit)
        self._bind_text(edit, "watch_paths",
                        lambda i=idx, e=edit: self._dir_collect(i, "output_dir", e.text()))
        h.addWidget(edit, 1)
        browse = QPushButton("浏览", cell)
        browse.setCursor(Qt.PointingHandCursor)
        browse.clicked.connect(lambda: self._browse_dir(idx, edit, "output_dir"))
        h.addWidget(browse)
        v.addLayout(h)
        return cell

    def _dir_field_enabled(self, card, idx, entry):
        # 气泡政策：启用开关名称已自解释且无副作用 -> 不出气泡。
        cell, v = self._dir_cell(card, "启用这个目录", "dir.enabled", bubble=False)
        cb = _Switch(cell)
        cb.setChecked(bool(entry.get("enabled", True)))
        cb.toggled.connect(lambda c, i=idx: self._dir_set(i, "enabled", bool(c)))
        self._reg("dir.enabled", cb)
        v.addWidget(cb, 0, Qt.AlignLeft)     # 与设计稿一致：开关在标签下方、左对齐
        return cell

    def _dir_field_mode(self, card, idx, entry):
        cell, v = self._dir_cell(
            card, "监听模式", "dir.mode",
            # 气泡政策：两个选项名的含义需要一句解释（含实验性依赖）-> 保留气泡。
            desc="只扫表层 = 只处理本层；按网盘清单 = 处理下载到子目录里的包"
                 "（需开启实验性功能）。")
        cur = str(entry.get("mode") or "surface")
        grp = QButtonGroup(cell)
        host = QWidget(cell)
        b = QVBoxLayout(host)
        b.setContentsMargins(0, 4, 0, 0)   # 选项与上方标签留垂直间距（评审 #7）
        b.setSpacing(3)
        for value, text in (("surface", "只扫表层"), ("baidu", "按网盘清单处理子目录")):
            rb = QRadioButton(text, host)
            grp.addButton(rb)
            rb.setChecked(value == cur)
            rb.toggled.connect(
                lambda c, i=idx, v=value: self._dir_set(i, "mode", v) if c else None)
            b.addWidget(rb)
        self._reg("dir.mode", host)
        v.addWidget(host)
        return cell

    def _dir_field_delete(self, card, idx, entry):
        cell, v = self._dir_cell(
            card, "本目录解压后删除源文件", "dir.delete_source",
            # 气泡政策：删源是危险副作用，补一句范围与分卷行为 -> 保留气泡。
            desc="解压成功后删掉本目录的源压缩包（分卷一起删）；"
                 "回收站不可用时按右侧策略处理。",
            badge_key="dir.delete_source.%d" % idx, risk=True)
        cb = _Switch(cell)
        cb.setChecked(bool(entry.get("delete_source", False)))
        cb.toggled.connect(lambda c, i=idx: self._dir_set(i, "delete_source", bool(c)))
        self._reg("dir.delete_source", cb)
        v.addWidget(cb, 0, Qt.AlignLeft)     # 与设计稿一致：开关在标签下方、左对齐
        return cell

    def _dir_field_policy(self, card, idx, entry):
        cell, v = self._dir_cell(
            card, "回收站不可用时", "dir.delete_policy",
            # 气泡政策：名称是半句话，需说明它是「删源兜底」及其作用范围 -> 保留气泡。
            desc="删除源文件时回收站不可用的兜底方式（选项见下方）；"
                 "只影响这一张目录卡。",
            badge_key="dir.delete_policy.%d" % idx, risk=True)
        cur = str(entry.get("delete_policy") or "auto")
        host = QWidget(cell)
        b = QVBoxLayout(host)
        b.setContentsMargins(0, 4, 0, 0)   # 选项与上方标签留垂直间距（评审 #7）
        b.setSpacing(3)
        for value, text in (("auto", "自动判断"), ("permanent", "永久删除"),
                            ("keep", "保留不删"), ("quarantine", "移入隔离区")):
            rb = QRadioButton(text, host)
            rb.setChecked(value == cur)
            rb.toggled.connect(
                lambda c, i=idx, v=value: self._dir_set(i, "delete_policy", v) if c else None)
            b.addWidget(rb)
        self._reg("dir.delete_policy", host)
        # 点号路径叶子别名：本页以整表写回 watch_paths，但「回收站策略」确实是
        # watch_paths[i].delete_policy 的叶子 → 同时登记，保证 covered_keys() 仍含
        # watch_paths.* 家族（既有验收 P18b；顶层键归属仍由「监听目录」容器持有）。
        self._reg("watch_paths.delete_policy", host)
        v.addWidget(host)
        return cell

    def _dir_collect(self, idx, field, value):
        return value

    def _browse_dir(self, idx, edit, field):
        try:
            if field == "output_dir":
                path = QFileDialog.getExistingDirectory(self, "选择解压目录")
            else:
                path = QFileDialog.getExistingDirectory(self, "选择监听目录")
        except Exception:
            path = ""
        if path:
            edit.setText(path)

    def _open_dir_dialog(self, idx=None, entry=None):
        """打开某个监听目录的设置弹窗：`WatchDirDialog(state, idx, parent, entry)`。

        历史缺陷：把 `self` 当 idx 传 → `int(idx)` 抛
        「int() argument must be …, not 'SettingsPage'」。按钮按卡片绑定 idx（+entry），
        这里再兜底校验一次 idx。"""
        try:
            from .dialogs import WatchDirDialog
        except Exception:
            self._notice("目录设置弹窗不可用", ok=False)
            return
        if idx is None:
            self._notice("请从目录卡片打开目录设置", ok=False)
            return
        try:
            # 弹窗必须挂在**顶层窗口**上，不能挂在设置页本身：Qt 样式表沿父子链
            # 下传，挂在 #settingsPage 下会让弹窗内的 QPushButton 命中
            # `QWidget#settingsPage QPushButton { min/max-height:28px }`，把监听模式
            # 的两张平铺卡压成 28px（文字被裁光，实测 30px vs 58px）；挂顶层窗口
            # 同时让遮罩覆盖整窗，而不是只盖住设置页。
            dlg = WatchDirDialog(self.state, int(idx), self.window(), entry=entry)
            if dlg.exec_():
                self.rebuild_dirs()
                self.watchPathsChanged.emit()
        except Exception as e:
            self._notice("打开目录设置失败：%s" % e, ok=False)

    def _browse_baidu_db(self):
        try:
            path, _flt = QFileDialog.getOpenFileName(
                self, "选择网盘任务库", "", "数据库 (*.db);;所有文件 (*)")
        except Exception:
            path = ""
        if path:
            self.baidu_db_edit.setText(path)

    # ------------------------------------------------------------------
    # 领域导航
    # ------------------------------------------------------------------
    def _refresh_catalog(self, select=None):
        """按 _sections 顺序重建左栏（领域名或分隔线），恢复选中项。"""
        from PyQt5.QtWidgets import QListWidgetItem
        self.cat_list.blockSignals(True)
        self.cat_list.clear()
        first_row = 0
        for did in self._sections:
            if did is None:
                # 分隔线：保留占位文本（既有验收读取 item.text()），显示用
                # 样式化 QFrame#navSep 覆盖（§8 #7：不再是文字行）
                item = QListWidgetItem("──────────")
                item.setFlags(Qt.NoItemFlags)
                item.setSizeHint(QSize(0, 21))
                self.cat_list.addItem(item)
                holder = QWidget(self.cat_list)
                holder.setObjectName("navSepHost")
                holder.setAttribute(Qt.WA_StyledBackground, True)
                hl = QVBoxLayout(holder)
                hl.setContentsMargins(0, 10, 0, 10)
                hl.setSpacing(0)
                line = QFrame(holder)
                line.setObjectName("navSep")
                line.setFixedHeight(1)
                line.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
                hl.addWidget(line)
                self.cat_list.setItemWidget(item, holder)
                continue
            name, icon, _desc = _DOMAIN_META[did]
            item = QListWidgetItem(_glyph_icon(icon), name)
            item.setData(Qt.UserRole, did)
            self.cat_list.addItem(item)
        if self._sections:
            target = select if isinstance(select, int) else 0
            target = max(0, min(target, self.cat_list.count() - 1))
            self.cat_list.setCurrentRow(target)
        self.cat_list.blockSignals(False)
        self.cat_list.setVisible(bool(self._sections))
        if self._sections:
            self._show_domain(self._current_domain)

    def _on_cat_row_changed(self, row):
        """点左栏 → 右侧整页换成该领域（不是长滚动定位）；视口回顶部。"""
        if row < 0 or row >= self.cat_list.count():
            return
        item = self.cat_list.item(row)
        did = item.data(Qt.UserRole)
        if not did:
            return
        self._current_domain = did
        if self._query:
            return                       # 搜索态下切换领域无意义（结果列表优先）
        self._show_domain(did)

    def _show_domain(self, did):
        """只显示该领域容器，其余隐藏；滚动回顶部。首次显示即物化该领域。"""
        self._ensure_domain(did)          # 懒建：首次显示才构建（幂等）
        for d, card in self._section_cards.items():
            card.setVisible(d == did)
        try:
            self.scroll.verticalScrollBar().setValue(0)
        except Exception:
            pass
        self._fit_all_hints()

    def _sub_label(self, lay, text):
        lbl = QLabel(str(text), self)
        lbl.setObjectName("sectionTitle")
        lay.addWidget(lbl)
        return lbl

    # ------------------------------------------------------------------
    # 搜索
    # ------------------------------------------------------------------
    def _on_search_changed(self, text):
        self._query = str(text or "").strip().lower()
        # 搜索时隐藏「恢复默认」（D3-1）
        self.reset_btn.setVisible(not self._query)
        if not self._query:
            self._search_timer.stop()
            self._hide_search_results()
            self._show_domain(self._current_domain)
            return
        if self._search_user_edit:
            # 键盘连续输入：只更新搜索词，停顿 250ms 后由 _flush_search 重建一次结果卡
            self._search_user_edit = False
            self._search_timer.start()
            return
        # 程序性变更（setText / clear / 回填）：保持同步立即出结果，语义不变
        self._search_timer.stop()
        self._show_search_results(self._query)

    def _on_search_edited(self, _text):
        """记录「本次变更来自键盘输入」：textEdited 先于 textChanged 触发，且
        程序性 setText 不发 textEdited（Qt 文档语义），据此合并输入突发。"""
        self._search_user_edit = True

    def _flush_search(self):
        """防抖窗口结束：关键词在窗口内又变过才重建结果卡（避免重复重建）。"""
        if self._query and self._query != self._search_shown:
            self._show_search_results(self._query)

    def _show_search_results(self, q):
        """把右侧换成搜索结果：#hitCard 卡片 + 可点击命中项 + 空状态（§8 #5）。

        搜索是跨全部领域的契约：先物化全部领域，保证 _rows 搜索索引覆盖每个
        领域（含用户从未打开过的），命中跳转时目标行控件也一定存在。"""
        self.ensure_all_domains()
        self._search_shown = str(q or "")   # 防抖尾随去重：当前结果卡对应的词
        if getattr(self, "_result_card", None) is not None:
            self._result_card.setParent(None)
            self._result_card = None
        for d, card in self._section_cards.items():
            card.setVisible(False)
        hits = [r for r in self._rows if q in r.search_blob()]
        card = QFrame(self.scroll.widget())
        card.setObjectName("hitCard")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(16, 12, 16, 14)
        cl.setSpacing(2)

        head = QWidget(card)
        hl = QHBoxLayout(head)
        hl.setContentsMargins(0, 0, 0, 6)
        hl.setSpacing(12)
        title = QLabel("搜索结果", head)
        title.setObjectName("pageTitle")
        hl.addWidget(title)
        desc = QLabel("「%s」" % q, head)
        desc.setObjectName("pageDesc")
        hl.addWidget(desc)
        hl.addStretch(1)
        total = QLabel("共 %d 项命中" % len(hits), head)
        total.setObjectName("hitTotal")
        hl.addWidget(total)
        cl.addWidget(head)

        if not hits:
            empty = QLabel("没有匹配的设置项。换个关键词，或清空搜索回到领域视图。", card)
            empty.setObjectName("emptyState")
            empty.setAlignment(Qt.AlignCenter)
            empty.setWordWrap(True)
            cl.addWidget(empty)
        else:
            by_domain = {}
            for r in hits:
                by_domain.setdefault(r.domain, []).append(r)
            for d in _DOMAIN_ORDER:
                if d is None or d not in by_domain:
                    continue
                dname = _DOMAIN_META[d][0]
                grp = QLabel("%s（%d 项）" % (dname, len(by_domain[d])), card)
                grp.setObjectName("groupTitle")
                cl.addSpacing(8)
                cl.addWidget(grp)
                for r in by_domain[d]:
                    btn = QPushButton("•  %s" % r.label, card)
                    btn.setObjectName("hitRow")
                    btn.setCursor(Qt.PointingHandCursor)
                    btn.setToolTip((r.desc or "") + "\n\n点击跳到该设置项。")
                    btn.clicked.connect(lambda _c=False, rr=r: self._goto_hit(rr))
                    cl.addWidget(btn)
        cl.addStretch(1)
        # 插在末尾的顶对齐 stretch 之前（保持内容顶对齐）
        self._lay.insertWidget(self._lay.count() - 1, card)
        self._result_card = card
        try:
            self.scroll.verticalScrollBar().setValue(0)
        except Exception:
            pass

    def show_domain(self, did):
        """公开入口：切到某个领域（供宿主从日志动作链接跳转，如 app://settings/ui）。

        落点逻辑与 _goto_hit 一致：选中左栏对应项（触发 _on_cat_row_changed 完成
        域切换）并清空搜索；找不到该领域返回 False。"""
        did = str(did or "").strip()
        if not did:
            return False
        row = -1
        try:
            for i in range(self.cat_list.count()):
                if self.cat_list.item(i).data(Qt.UserRole) == did:
                    row = i
                    break
        except Exception:
            return False
        if row < 0:
            return False
        try:
            self._current_domain = did
            self.cat_list.setCurrentRow(row)
            if self.search_edit.text():
                self.search_edit.clear()      # 触发 _on_search_changed('') → 回领域视图
        except Exception:
            return False
        try:
            self._show_domain(did)
        except Exception:
            pass
        return True

    def _goto_hit(self, row):
        """搜索命中项点击：切到所属领域、清空搜索、滚动并高亮该行（§11 #3 决定）。"""
        did = getattr(row, "domain", "") or self._current_domain
        try:
            for i in range(self.cat_list.count()):
                if self.cat_list.item(i).data(Qt.UserRole) == did:
                    self._current_domain = did
                    self.cat_list.setCurrentRow(i)
                    break
            if self.search_edit.text():
                self.search_edit.clear()          # 触发 _on_search_changed('') → 回领域视图
        except Exception:
            pass
        try:
            self._show_domain(did)
        except Exception:
            pass
        widget = getattr(row, "widget", None)
        if widget is None:
            return
        host = widget
        try:
            while host is not None and host.objectName() != "setRow":
                host = host.parentWidget()
            if host is not None:
                y = host.mapTo(self.scroll.widget(), QPoint(0, 0)).y()
                self.scroll.verticalScrollBar().setValue(max(0, y - 40))
                widget.setFocus(Qt.OtherFocusReason)
                self._flash_row(host)
        except Exception:
            pass

    def _flash_row(self, host):
        """命中定位后的短暂高亮（QSS [flash="true"]；600ms 后清除）。"""
        try:
            host.setProperty("flash", True)
            repolish_tree(host)
        except Exception:
            return
        if self._flash_timer is not None:
            try:
                self._flash_timer.stop()
            except Exception:
                pass
        self._flash_timer = QTimer(self)
        self._flash_timer.setSingleShot(True)
        self._flash_timer.setInterval(600)
        self._flash_timer.timeout.connect(lambda w=host: self._clear_flash(w))
        self._flash_timer.start()

    def _clear_flash(self, host):
        try:
            host.setProperty("flash", False)
            repolish_tree(host)
        except Exception:
            pass

    def _hide_search_results(self):
        if getattr(self, "_result_card", None) is not None:
            self._result_card.setParent(None)
            self._result_card = None

    # ------------------------------------------------------------------
    # 补充信息气泡（悬停 700ms / 点击固定）
    # ------------------------------------------------------------------
    def _arm_bubble(self, obj):
        tup = self._name_labels.get(id(obj))
        if not tup:
            return
        self._pending_name = obj
        if self._bubble_pinned:
            return
        self._bubble_timer.start()

    def _on_name_leave(self, obj):
        if self._bubble_pinned:
            return
        if getattr(self, "_pending_name", None) is obj:
            self._bubble_timer.stop()
        if self._bubble is not None and self._bubble.isVisible() and not self._bubble_pinned:
            self._bubble.hide()

    def _on_bubble_due(self):
        obj = getattr(self, "_pending_name", None)
        if obj is None or not obj.underMouse():
            return
        self._show_bubble_for(obj, pinned=False)

    def _show_bubble_for(self, obj, pinned):
        tup = self._name_labels.get(id(obj))
        if not tup:
            return
        lbl, row = tup
        if self._bubble is None:
            self._bubble = _InfoBubble(self)
        self._bubble_pinned = bool(pinned)
        self._bubble_row = row
        self._bubble_anchor = lbl          # 固定态跟随窗口 / 滚动的锚点
        self._bubble.show_for(
            row, lbl.mapToGlobal(QPoint(0, lbl.height())),
            pinned=bool(pinned))
        self._fit_hint(self._bubble)
        if self._bubble_pinned:
            self._install_outside_filter()
        else:
            self._remove_outside_filter()

    def _toggle_pinned_bubble(self, obj):
        if self._bubble_pinned and self._bubble is not None and self._bubble.isVisible():
            self._dismiss_bubble()
            return
        self._show_bubble_for(obj, pinned=True)

    def _dismiss_bubble(self):
        """收起气泡（含固定态）：隐藏 + 清固定 + 摘 app 级「点外部收起」过滤器。

        所有收起路径（再点名称 / Esc / 点空白 / 点气泡外 / 失活 / 页面隐藏）都走这里，
        避免 app 级过滤器残留到退出期（Qt 终结阶段带 Python 回调的过滤器会崩）。"""
        self._bubble_pinned = False
        self._bubble_anchor = None
        self._remove_outside_filter()
        if self._bubble is not None:
            try:
                self._bubble.hide()
            except Exception:
                pass

    def _press_on_bubble_or_name(self, obj):
        """这次鼠标按下是否落在气泡（或其子树）/ 设置名称上——是则不收起。"""
        b = self._bubble
        if b is not None:
            try:
                if obj is b or (isinstance(obj, QWidget) and b.isAncestorOf(obj)):
                    return True
            except Exception:
                pass
        return id(obj) in self._name_labels

    def _reposition_bubble(self):
        """把已固定的气泡重新贴到锚点标签下方（窗口移动 / 缩放 / 本页滚动时）。"""
        b = self._bubble
        lbl = self._bubble_anchor
        if b is None or lbl is None or not b.isVisible():
            return
        try:
            b.move_to(lbl.mapToGlobal(QPoint(0, lbl.height())))
        except Exception:
            pass

    def _install_outside_filter(self):
        """固定期间给 app 挂事件过滤器：任意「气泡外」按下 / 失活即收起。"""
        if self._outside_filter_on:
            return
        app = QApplication.instance()
        if app is None:
            return
        try:
            app.installEventFilter(self)
            self._outside_filter_on = True
        except Exception:
            self._outside_filter_on = False

    def _remove_outside_filter(self):
        """摘掉 app 级过滤器（幂等；失败一律忽略，绝不影响退出）。"""
        if not self._outside_filter_on:
            return
        self._outside_filter_on = False
        app = QApplication.instance()
        if app is None:
            return
        try:
            app.removeEventFilter(self)
        except Exception:
            pass

    def _attach_follow_target(self):
        """给顶层窗口挂事件过滤器：窗口移动 / 缩放时固定气泡跟随（幂等）。"""
        try:
            win = self.window()
        except Exception:
            win = None
        if win is None or win is self._follow_target:
            return
        self._detach_follow_target()
        try:
            win.installEventFilter(self)
            self._follow_target = win
        except Exception:
            self._follow_target = None

    def _detach_follow_target(self):
        target = self._follow_target
        self._follow_target = None
        if target is None:
            return
        try:
            target.removeEventFilter(self)
        except Exception:
            pass

    def mousePressEvent(self, event):
        # 点空白处收起已固定气泡；按在「设置名称」上的点击不算空白——该次点击
        # 由 eventFilter 的 MouseButtonRelease 负责切换固定状态。
        if (self._bubble is not None and self._bubble.isVisible()
                and self._bubble_pinned):
            child = self.childAt(event.pos())
            if child is None or id(child) not in self._name_labels:
                self._dismiss_bubble()
        super().mousePressEvent(event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape and self._bubble is not None:
            self._dismiss_bubble()
        super().keyPressEvent(event)

    # ------------------------------------------------------------------
    # 回填（构造 / 恢复默认共用）
    # ------------------------------------------------------------------
    def _snapshot(self):
        try:
            return self.state.snapshot() or {}
        except Exception:
            return {}

    def _load_from_cfg(self):
        """把 state.snapshot() 的当前配置回填到**已物化**的控件。

        本页改为按领域懒建：这里只回填已经建好的领域；未物化的领域会在
        _ensure_domain() 里首次构建后立刻用同一个 _load_domain() 回填，所以从
        用户视角看到的行为与「构造时全建」逐字一致，不会漏回填任何键。

        与控件解耦的标量（主题偏好 / 热键基线）**始终**从配置读取：否则用户从
        未打开过「外观与快捷键」时，恢复默认的「主题 / 热键是否变化」判定会因为
        读不到控件而漏报（漏了就不会重贴主题 / 重注册热键）。"""
        self._loading = True
        try:
            self._cancel_text_timers()
            cfg = self._snapshot()
            for did in list(self._section_cards.keys()):
                self._load_domain(did, cfg)
            # 与控件解耦的标量基线（未物化「外观与快捷键」也保持一致）
            self._theme_pref = self._cfg_theme_pref(cfg)
            self._hotkeys_at_load = self._cfg_hotkey_tuple(cfg)
            # 偏离默认小圆点 + 向导入口可见性 + 恢复默认可见性（搜索态）
            self._refresh_dirty_dots()
            self._refresh_wizard_visibility()
            self.reset_btn.setVisible(not self._query)
            self._clear_notice()
            # 已物化领域统一重贴一次门控（懒建顺序不定，这里收口）
            self._apply_gates()
        finally:
            self._loading = False
        # 回填完成后按当前领域渲染一次（初始只显示一个领域）
        if self._query:
            self._show_search_results(self._query)
        else:
            self._show_domain(self._current_domain)

    @staticmethod
    def _cfg_str(cfg, key, default=""):
        v = cfg.get(key, default)
        return str(v if v is not None else default)

    @staticmethod
    def _cfg_int(cfg, key, default=0):
        try:
            return int(cfg.get(key, default))
        except Exception:
            return default

    @staticmethod
    def _cfg_float(cfg, key, default=0.0):
        try:
            return float(cfg.get(key, default))
        except Exception:
            return default

    def _cfg_theme_pref(self, cfg):
        pref = self._cfg_str(cfg, "ui_theme", "auto").lower()
        return pref if pref in ("auto", "fluent", "devtool") else "auto"

    def _cfg_hotkey_tuple(self, cfg):
        return (self._cfg_str(cfg, "hotkey").strip(),
                self._cfg_str(cfg, "hotkey_share").strip(),
                self._cfg_str(cfg, "hotkey_share_pick").strip(),
                bool(cfg.get("hotkey_enabled", True)))

    def _load_domain(self, did, cfg=None):
        """把配置回填到某一个**已物化**领域的控件（改懒建后按领域拆分）。

        未物化的领域不会进入这里：_ensure_domain() 把控件建好后会立即调用本
        方法，因此「回填」与「控件是否存在」始终同步，绝不会静默跳过任何键。"""
        if did not in self._section_cards:
            return
        if cfg is None:
            cfg = self._snapshot()

        def b(key, default=False):
            return bool(cfg.get(key, default))

        def s(key, default=""):
            return self._cfg_str(cfg, key, default)

        def i(key, default=0):
            return self._cfg_int(cfg, key, default)

        def fl(key, default=0.0):
            return self._cfg_float(cfg, key, default)

        if did == "unzip":
            # 解压与整理
            self.output_time_cb.setChecked(b("output_time_now", True))
            self.promote_merge_cb.setChecked(b("promote_merge", True))
            self.translate_cb.setChecked(b("translation_move_enabled", True))
            self.pair_split_cb.setChecked(b("pair_split_enabled", True))
            suffixes = cfg.get("incomplete_download_suffixes")
            if not isinstance(suffixes, list):
                suffixes = DEFAULT_CONFIG.get("incomplete_download_suffixes")
            self.dl_suffix_edit.setPlainText(_format_suffix_lines(suffixes))

        if did == "safety":
            # 删除与安全（「删除源文件」总控已退场；逐目录删源在「监听目录」里改）
            self.bomb_guard_cb.setChecked(b("bomb_guard_enabled", True))
            self.bomb_entries_spin.setValue(max(0, min(1000000, i("bomb_soft_entries", 50000))))
            self.bomb_soft_ratio_spin.setValue(max(0, min(100000, i("bomb_soft_ratio", 100))))
            self.bomb_hard_ratio_spin.setValue(max(0, min(100000, i("bomb_hard_ratio", 200))))
            # GB 三个框都是 QDoubleSpinBox：必须用 fl()（i() 会把小数截成整数）
            self.bomb_min_gb_spin.setValue(max(0.0, min(100000.0, fl("bomb_hard_min_gb", 1.0))))
            self.bomb_size_gb_spin.setValue(max(0.0, min(1000000.0, fl("bomb_hard_size_gb", 0.0))))
            self.free_space_spin.setValue(max(0.0, min(100000.0, fl("min_free_space_gb", 5.0))))

        if did == "notify":
            # 通知与提醒（按类型：成功 / 报错 / 必要提醒）
            self.notify_cb.setChecked(b("notify_enabled", True))
            self.notify_success_cb.setChecked(b("notify_success", False))
            self.notify_error_cb.setChecked(b("notify_error", True))
            self.notify_reminder_cb.setChecked(b("notify_reminder", True))
            self._sync_notify_enabled()

        if did == "clipboard":
            # 剪贴板与二维码
            self.clipboard_cb.setChecked(b("clipboard_enabled", True))
            self.qr_cb.setChecked(b("qr_enabled", True))
            cur_clip = s("qr_clipboard_action", "none") or "none"
            for rb in self.clip_host.findChildren(QRadioButton):
                pass
            self._set_radio_in_host(self.clip_host, _CLIP_LABELS, cur_clip)
            self.auto_add_cb.setChecked(b("auto_add_clipboard_password", False))
            self.url_exclude_cb.setChecked(b("url_exclude_temp_password", True))
            self.temp_filter_cb.setChecked(b("temp_password_filter", False))
            # 有效可用性 = 剪贴板监听开 AND 父项勾选（不是只看父项）；
            # 走门控统一出口，避免「总开关关 + 父项勾选」时误启用。
            self._apply_clip_gate()
            self.ttl_spin.setValue(max(1, min(24 * 365, i("temp_password_ttl_hours", 24))))
            self.temp_max_spin.setValue(max(1, min(100000, i("temp_password_max", 200))))
            self._refresh_passwords_label()

        if did == "links":
            # 链接与网盘
            self.qr_url_cb.setChecked(b("qr_url_enabled", True))
            self.qr_redirect_cb.setChecked(b("qr_url_redirect", True))
            self.rules_edit.setPlainText(
                _format_redirect_rules(cfg.get("url_redirect_rules")))
            self._load_trust(cfg)
            self.tls_cb.setChecked(b("tls_skip_verify", False))

        if did == "ui":
            # 外观与快捷键
            pref = s("ui_theme", "auto").lower()
            index = 0
            for n, (_label, value) in enumerate(_THEME_ITEMS):
                if value == pref:
                    index = n
                    break
            self.theme_combo.setCurrentIndex(index)
            self._theme_pref = pref if pref in ("auto", "fluent", "devtool") else "auto"
            self.logcolor_cb.setChecked(b("log_colors_enabled", True))
            self.show_tips_cb.setChecked(b("show_status_tips", True))
            self.compact_cb.setChecked(b("ui_compact", False))
            self.compact_on_top_cb.setChecked(b("compact_on_top", False))
            cached = s("ui_theme_cached").lower()
            self.theme_cached_label.setText(
                "上次实际应用：%s" % _THEME_NAMES.get(cached, "（未记录）"))
            self.hotkey_enable_cb.setChecked(b("hotkey_enabled", True))
            self.hotkey_edit.setText(s("hotkey"))
            self.hotkey_share_edit.setText(s("hotkey_share"))
            self.hotkey_share_pick_edit.setText(s("hotkey_share_pick"))
            self._hotkeys_at_load = (s("hotkey").strip(), s("hotkey_share").strip(),
                                     s("hotkey_share_pick").strip(),
                                     b("hotkey_enabled", True))
            cur_close = s("close_action", "ask") or "ask"
            if cur_close not in self._close_rbs:
                cur_close = "ask"
            self._close_rbs[cur_close].setChecked(True)

        if did == "system":
            # 系统与维护
            self.interval_spin.setValue(max(1, min(30, i("poll_interval", 2))))
            # 语义反转：已检测过(True) => 界面不勾选；否则勾选（下次重检）
            self.sevenzip_cb.setChecked(not b("sevenzip_check_done", False))
            # WinRAR 兜底（可选引擎）：勾选状态 + 显式路径（空 = 自动探测）；
            # setText 触发 textChanged -> 重算只读检测状态
            self.winrar_enabled_cb.setChecked(b("winrar_enabled", True))
            self.winrar_path_edit.setText(s("winrar_path"))
            self._refresh_winrar_status()
            self.task_limit_spin.setValue(max(1, min(100000, i("task_history_limit", 500))))
            # 开机自启：以注册表实际状态为准回填（config 缓存可能被手工改注册表搞脏）
            self.autostart_cb.setChecked(self._autostart_actual())

        if did == "lab":
            # 实验性
            self.experimental_cb.setChecked(b("experimental_enabled", False))
            self._sync_experimental()
            # 百度网盘通路（子开关 + 细项）
            if hasattr(self, "share_wait_spin"):
                self.share_wait_spin.setValue(
                    max(5, min(600, i("share_gesture_wait_sec", 60))))
                self.baidu_link_cb.setChecked(baidu_link_on(self._snapshot()))
                self.baidu_auto_invoke_cb.setChecked(b("baidu_auto_invoke", False))
                self.vcode_debug_cb.setChecked(b("vcode_debug_notify", False))
                self.baidu_db_edit.setText(s("baidu_task_db"))
                self.baidu_proc_edit.setText(s("baidu_client_proc_names"))
                if hasattr(self, "baidu_bridge_combo"):
                    _bmv = s("baidu_bridge_mode", "headless") or "headless"
                    _bmi = self.baidu_bridge_combo.findData(_bmv)
                    self.baidu_bridge_combo.setCurrentIndex(_bmi if _bmi >= 0 else 0)
                if hasattr(self, "baidu_v4_cb"):
                    self.baidu_v4_cb.setChecked(b("baidu_force_ipv4", True))
            # UC 网盘网页端（与百度链路完全独立的实验性通路）
            if hasattr(self, "uc_web_cb"):
                self.uc_web_cb.setChecked(b("uc_web_enabled", False))
                self.uc_headless_cb.setChecked(b("uc_headless", False))
                self.uc_phone_edit.setText(s("uc_phone"))
                _ucdl = s("uc_downloader", "auto") or "auto"
                _uci = self.uc_dl_combo.findData(_ucdl)
                self.uc_dl_combo.setCurrentIndex(_uci if _uci >= 0 else 0)
                self.uc_dir_edit.setText(s("uc_download_dir"))

        if did == "dirs":
            # 监听目录
            self.rebuild_dirs()

    def _set_radio_in_host(self, host, labels, value):
        for rb in host.findChildren(QRadioButton):
            if rb.text() in labels.get(value, ()):
                rb.setChecked(True)
                return

    def _load_trust(self, cfg):
        ut = cfg.get("url_trust") or {}
        if not isinstance(ut, dict):
            ut = {}
        self.trust_builtin_cb.setChecked(bool(ut.get("builtin_blacklist", True)))
        for purpose in ("open", "fetch"):
            sub = ut.get(purpose) if isinstance(ut.get(purpose), dict) else {}
            action = str((sub or {}).get("new_domain_action", "ask"))
            radios = self._trust_radios.get(purpose) or {}
            if action not in radios:
                action = "ask"
            radios[action].setChecked(True)
            for key in ("whitelist", "blacklist"):
                edit = (self.trust_editors.get(purpose) or {}).get(key)
                if edit is not None:
                    values = (sub or {}).get(key) or []
                    edit.setPlainText("\n".join(str(x) for x in values))

    def _refresh_passwords_label(self):
        try:
            n = len(self.state.passwords() or [])
            self.passwords_label.setText("%d 条（在「密码本」页管理）" % n)
        except Exception:
            self.passwords_label.setText("（读取失败 · 在「密码本」页管理）")

    def _refresh_dirty_dots(self):
        """（「偏离默认」小圆点已按评审移除；保留入口为 no-op，兼容既有调用点。）"""
        return None

    def _refresh_wizard_visibility(self):
        """向导入口可见性：**向导未施工完成 -> 恒不显示**（_WIZARD_ENTRY_ENABLED）。

        开关为 True 时恢复原有规则：「跳过/完成过」就永久收起入口。这里只是把开关
        与旧规则**与**起来，规格本身未改。
        """
        try:
            done = bool(self._snapshot().get("settings_wizard_done", False))
            self.wizard_btn.setVisible(_WIZARD_ENTRY_ENABLED and not done)
        except Exception:
            pass

    # ------------------------------------------------------------------
    # 改即存（唯一写入口）
    # ------------------------------------------------------------------
    def _commit(self, key, value):
        """把单个配置键立即写入（改即存的唯一出口）：落盘 → 回读 → 副作用。"""
        if self._loading:
            return False
        if key == "ui_theme":
            err = self._apply_theme_path(value)
            if err:
                self._notice("已保存，但%s" % err, ok=False)
                self.settingsSaved.emit()
                return False
            value = self._theme_pref
        else:
            try:
                self.state.set(key, value)
            except Exception as e:
                self._notice("保存失败：%s" % e, ok=False)
                return False
        return self._after_commit(key, value)

    def _after_commit(self, key, value):
        """写入后的既有副作用：热键变更检测 → 回读校验 → 提示 / 信号。"""
        hotkey_error = ""
        if key in ("hotkey", "hotkey_share", "hotkey_share_pick", "hotkey_enabled"):
            hotkey_error = self._apply_hotkey_change()
        if key == "experimental_enabled":
            # 实验性总开关是这些功能的**主开关**：立即重贴门控（置灰 / 禁用），
            # 并直接重注册全局热键——不能走 _apply_hotkey_change()（热键元组没变时
            # 它会提前返回，实验性单独变化就不会重新注册）。
            self._sync_experimental()
            if self._hotkey_cb is not None:
                try:
                    self._hotkey_cb()
                except Exception:
                    pass
        if key == "incomplete_download_suffixes":
            self._apply_incomplete_suffixes()
        if not self._verify_saved({key: value}):
            self._notice("保存失败：配置写入未生效（config.json 是否可写？）", ok=False)
            return False
        if key == "watch_paths":
            self.watchPathsChanged.emit()
        if key == "settings_wizard_done":
            self._refresh_wizard_visibility()
        if hotkey_error:
            self._notice("已保存，但%s" % hotkey_error, ok=False)
        else:
            self._notice("已保存", announce=False)
        self._mark_dirty(key)
        self.settingsSaved.emit()
        return True

    def _apply_incomplete_suffixes(self):
        try:
            from ..extraction.formats import set_incomplete_suffixes
            set_incomplete_suffixes(
                self._snapshot().get("incomplete_download_suffixes"))
        except Exception:
            pass

    # ---- 开机自启（真源 = HKCU Run 注册表；勾选即写 / 取消即删） ----
    def _autostart_actual(self):
        """注册表里开机自启的**实际**状态（读不到一律 False）。"""
        try:
            from .. import autostart
            return bool(autostart.is_enabled())
        except Exception:
            return False

    def _on_autostart_toggled(self, checked):
        """勾选/取消开机自启：写/删注册表项，并按回读的实际状态校正 config 与控件。

        绝不「谎报」：写失败（无权限等）时回滚勾选到实际状态并提示。
        `_loading` 期间（批量回填）不触发写入——避免 _load_domain 的 setChecked
        被当成用户操作而误写注册表。"""
        if self._loading:
            return
        try:
            from .. import autostart
        except Exception:
            return
        want = bool(checked)
        try:
            _ok, actual = autostart.apply(want)
        except Exception:
            actual = self._autostart_actual()
        # config 缓存对齐实际状态（不经过 _commit 的通用提示，避免"已保存"误导）
        try:
            self.state.set("autostart_enabled", bool(actual))
        except Exception:
            pass
        # 回读标尺：控件勾选强制等于实际状态（写失败时把勾选弹回去）
        try:
            if self.autostart_cb.isChecked() != bool(actual):
                self.autostart_cb.blockSignals(True)
                self.autostart_cb.setChecked(bool(actual))
                self.autostart_cb.blockSignals(False)
        except Exception:
            pass
        if bool(actual) == want:
            self._notice("已开启开机自启（登录后静默启动，不弹主界面）"
                         if actual else "已关闭开机自启")
        else:
            self._notice("开机自启设置失败（注册表只读或权限不足）", ok=False)

    # ---- 版本与更新（唯一联网点：用户手动点击才查） ----
    def _set_update_status(self, text, ok=True):
        """更新状态行：成功用中性色，失败复用既有 PALETTE danger（不新增 token）。"""
        try:
            self.update_status.setText(str(text or ""))
        except Exception:
            return
        try:
            self.update_status.setStyleSheet(
                "" if ok else "color: %s;" % PALETTE["danger"])
        except Exception:
            pass

    def _on_check_update(self):
        """手动检查更新：后台线程联网查询，结果经 QTimer 回主线程（绝不阻塞界面）。"""
        if getattr(self, "_update_busy", False):
            return
        self._update_busy = True
        try:
            self.check_update_btn.setEnabled(False)
        except Exception:
            pass
        try:
            self.open_release_btn.hide()
            self.install_update_btn.hide()
        except Exception:
            pass
        self._set_update_status("正在检查更新…")
        import threading
        try:
            threading.Thread(target=self._check_update_worker,
                             daemon=True).start()
        except Exception as e:
            self._update_busy = False
            try:
                self.check_update_btn.setEnabled(True)
            except Exception:
                pass
            self._set_update_status("检查更新失败：%s" % e, ok=False)

    def _check_update_worker(self):
        """后台线程体：只调 updater，绝不触碰任何控件；结果经信号回主线程。"""
        try:
            from .. import updater
            status, latest = updater.check_latest_version()
            cmp = (updater.compare_versions(_current_version(), latest)
                   if latest else None)
            err = ""
        except Exception as e:
            status, latest, cmp, err = "failed", None, None, str(e)
        self._updateChecked.emit(status, latest, cmp, err)

    def _on_check_update_done(self, status, latest, cmp, err=""):
        """主线程：按查询结果更新状态文案与「前往下载更新」按钮。

        按钮可见性严格跟随**本次**结果：只有「确实更新」时才出现，其余结局
        （失败 / 已最新 / 线上更旧）一律收起，避免上次的结果残留误导。"""
        self._update_busy = False
        try:
            self.check_update_btn.setEnabled(True)
        except Exception:
            pass
        has_update = (status == "ok" and bool(latest) and cmp == 1)
        self._update_latest = str(latest) if has_update else ""
        try:
            self.open_release_btn.setVisible(bool(has_update))
            self.install_update_btn.setVisible(bool(has_update))
        except Exception:
            pass
        if has_update:
            self._set_update_status(
                "发现新版本 %s（当前 %s）" % (latest, _current_version()))
            return
        if status != "ok" or not latest:
            self._set_update_status("无法连接 GitHub，请检查网络后重试", ok=False)
            return
        cur = _current_version()
        if cmp == 0:
            self._set_update_status("当前已是最新版本（%s）" % cur)
        else:
            self._set_update_status("当前版本 %s 比线上 %s 更新" % (cur, latest))

    def _open_release_page(self):
        """在浏览器打开 GitHub 发布页（只下载，绝不自动改动本机文件）。"""
        try:
            from .. import updater
            url = str(updater.releases_url() or "")
        except Exception:
            url = ""
        if not url:
            self._set_update_status("无法获取发布页地址", ok=False)
            return
        try:
            from PyQt5.QtCore import QUrl
            from PyQt5.QtGui import QDesktopServices
            QDesktopServices.openUrl(QUrl(url))
        except Exception as e:
            self._set_update_status("打开浏览器失败：%s" % e, ok=False)

    def _open_repo_page(self):
        """在默认浏览器打开项目仓库首页（点 Star 支持作者）。

        只打开浏览器：不联网检查更新、绝不改动本机任何文件。与「前往下载更新」
        同一 QDesktopServices 入口，不另起 webbrowser 依赖。"""
        try:
            from .. import updater
            url = str(updater.repo_url() or "")
        except Exception:
            url = ""
        if not url:
            self.notice.emit("无法获取仓库地址")
            return
        ok = False
        try:
            from PyQt5.QtCore import QUrl
            from PyQt5.QtGui import QDesktopServices
            ok = bool(QDesktopServices.openUrl(QUrl(url)))
        except Exception:
            ok = False
        if not ok:
            self.notice.emit("打开浏览器失败，请手动访问 " + url)

    def _on_apply_update(self):
        """一键自更新：后台线程下载/校验/启动执行器；成功后本进程退出交给执行器。"""
        if getattr(self, "_update_busy", False):
            return
        tag = str(getattr(self, "_update_latest", "") or "")
        if not tag:
            self._set_update_status("请先点击「检查更新」", ok=False)
            return
        self._update_busy = True
        try:
            self.check_update_btn.setEnabled(False)
            self.install_update_btn.setEnabled(False)
            self.open_release_btn.setEnabled(False)
        except Exception:
            pass
        self._set_update_status("正在下载更新包…")
        import threading
        try:
            threading.Thread(target=self._apply_update_worker, args=(tag,),
                             daemon=True).start()
        except Exception as e:
            self._update_busy = False
            try:
                self.check_update_btn.setEnabled(True)
                self.install_update_btn.setEnabled(True)
                self.open_release_btn.setEnabled(True)
            except Exception:
                pass
            self._set_update_status("更新失败：%s" % e, ok=False)

    def _apply_update_worker(self, tag):
        """后台线程体：只调 updater.apply_update，进度/结果经信号回主线程。"""
        try:
            from .. import updater
            status, msg = updater.apply_update(
                tag, progress_cb=lambda text: self._updateProgress.emit(str(text)))
        except Exception as e:
            status, msg = "failed", str(e)
        self._updateApplied.emit(status, msg)

    def _on_apply_update_done(self, status, msg):
        """主线程：成功提示并退出（执行器接管重启）；失败恢复按钮并如实提示。"""
        if status == "ok":
            self._set_update_status(msg or "更新已开始，程序即将重启")
            try:
                QApplication.instance().quit()
            except Exception:
                pass
            return
        self._update_busy = False
        try:
            self.check_update_btn.setEnabled(True)
            self.install_update_btn.setEnabled(True)
            self.open_release_btn.setEnabled(True)
        except Exception:
            pass
        self._set_update_status(msg or "更新失败", ok=False)

    def _apply_hotkey_change(self):
        cfg = self._snapshot()
        now = (str(cfg.get("hotkey") or "").strip(),
               str(cfg.get("hotkey_share") or "").strip(),
               str(cfg.get("hotkey_share_pick") or "").strip(),
               bool(cfg.get("hotkey_enabled", True)))
        if now == self._hotkeys_at_load:
            return ""
        self._hotkeys_at_load = now
        error = ""
        if self._hotkey_cb is not None:
            try:
                self._hotkey_cb()
            except Exception as e:
                error = "快捷键重新注册失败：%s" % e
        self.hotkeyChanged.emit(now[0])
        return error

    def _verify_saved(self, values):
        """回读校验：save_config 自己吞异常，必须读回磁盘才能确认真的写成功。"""
        try:
            disk = load_config()
        except Exception:
            return False
        for key, want in values.items():
            if key in _VERIFY_SKIP:
                continue
            got = disk.get(key, "<缺失>")
            if isinstance(want, bool):
                if bool(got) != want:
                    return False
            elif isinstance(want, int):
                try:
                    if int(got) != want:
                        return False
                except Exception:
                    return False
            elif isinstance(want, float):
                try:
                    if float(got) != want:
                        return False
                except Exception:
                    return False
            elif str(got) != str(want):
                return False
        return True

    # ---- 复合键的即时提交 ----
    def _commit_trust(self):
        self._commit("url_trust", self._collect_trust())

    def _commit_clip(self):
        self._commit("qr_clipboard_action", self._clip_value())

    def _commit_close(self):
        self._commit("close_action", self._close_value())

    def _on_theme_selected(self, _index):
        self._commit("ui_theme", self._theme_value())

    def _clear_hotkey(self, edit, key):
        edit.clear()
        self._commit(key, "")

    def _clip_value(self):
        for rb in getattr(self, "clip_host", None).findChildren(QRadioButton) \
                if getattr(self, "clip_host", None) is not None else []:
            if rb.isChecked():
                return _CLIP_LABELS_REV.get(rb.text(), "none")
        return "none"

    def _theme_value(self):
        try:
            return str(self.theme_combo.currentData() or "auto")
        except Exception:
            return "auto"

    def _close_value(self):
        for value, rb in self._close_rbs.items():
            if rb.isChecked():
                return value
        return "ask"

    def _collect_trust(self):
        ut = {"builtin_blacklist": bool(self.trust_builtin_cb.isChecked())}
        for purpose in ("open", "fetch"):
            action = "ask"
            for value, rb in (self._trust_radios.get(purpose) or {}).items():
                if rb.isChecked():
                    action = value
                    break
            hosts = self.trust_editors.get(purpose) or {}
            ut[purpose] = {
                "new_domain_action": action,
                "whitelist": _parse_domain_lines(
                    hosts["whitelist"].toPlainText() if hosts.get("whitelist") else ""),
                "blacklist": _parse_domain_lines(
                    hosts["blacklist"].toPlainText() if hosts.get("blacklist") else ""),
            }
        return ut

    # ---- 文本编辑防抖 ----
    def _bind_text(self, widget, key, compose):
        def _commit_now():
            if self._loading:
                return
            self._commit(key, compose())

        def _flush():
            timer.stop()
            _commit_now()

        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.setInterval(_TEXT_DEBOUNCE_MS)
        timer.timeout.connect(_commit_now)
        widget.textChanged.connect(lambda *_a: self._arm_text_timer(widget))
        widget.installEventFilter(self)
        self._text_timers[widget] = (timer, _flush)

    def _arm_text_timer(self, widget):
        if self._loading:
            return
        item = self._text_timers.get(widget)
        if item is not None:
            item[0].start()

    def _flush_text(self, widget):
        item = self._text_timers.get(widget)
        if item is not None:
            item[0].stop()
            item[1]()

    def _cancel_text_timers(self):
        for timer, _flush in self._text_timers.values():
            timer.stop()

    # ------------------------------------------------------------------
    # 联动禁用
    # ------------------------------------------------------------------
    def _apply_gates(self):
        """统一门控：实验性总开关 + 通知总开关（两套开关互不干扰，交集行取 AND）。

        实验性行：整行打 [off] 动态属性置灰（名称标签保持可用，悬停气泡可达），
        只禁用控件簇。按类型归并后通知子开关不再是实验性行，两个总开关的交集为空
        （通知主开关只经 _notify_subs 禁用三条类型行）。"""
        # 懒建：两个总开关所在领域可能尚未物化 → 缺控件时退化为读配置，保证对
        # 已建子项的门控状态仍正确（不会把已建的实验性 / 通知子项误启用或误禁用）。
        if hasattr(self, "experimental_cb"):
            exp = bool(self.experimental_cb.isChecked())
        else:
            try:
                exp = bool(self._snapshot().get("experimental_enabled", False))
            except Exception:
                exp = False
        if hasattr(self, "notify_cb"):
            ntf = bool(self.notify_cb.isChecked())
        else:
            try:
                ntf = bool(self._snapshot().get("notify_enabled", True))
            except Exception:
                ntf = True
        # 两条链路（百度网盘链路 / UC 网页端链路）是总开关**下面**的分组：
        # 总开关关闭时整块隐藏（不是只置灰）——2026-11-09 用户要求「关了底下俩都要
        # 隐藏」。分组卡实体由 _build_lab_baidu / _build_lab_uc 登记。
        for _ga in ("_baidu_group_block", "_uc_group_block"):
            _blk = getattr(self, _ga, None)
            if _blk is not None:
                try:
                    _blk.setVisible(exp)
                except Exception:
                    pass
        for w in self._exp_subs:
            w.setEnabled(exp)
        for _host, badge in self._exp_badges:
            # 常驻小标只随实验性总开关显隐（通知总开关不参与）
            badge.setVisible(not exp)
        for w in self._notify_subs + tuple(self._notify_labels):
            w.setEnabled(ntf)
        notify_ids = {id(w) for w in self._notify_subs}
        for host, cluster in self._exp_gate:
            if host is not None:
                host.setProperty("off", not exp)
                repolish_tree(host)
            widgets = cluster if isinstance(cluster, (tuple, list)) else (cluster,)
            for w in widgets:
                if w is None:
                    continue
                w.setEnabled(exp and ntf if id(w) in notify_ids else exp)
        # 后加的实验性行（独立登记表，见 __init__）：与 _exp_gate 同一套整行
        # 置灰语义；这些控件不在通知门控交集里，可用性只随实验性总开关。
        for _host, badge in self._exp_extra_badges:
            badge.setVisible(not exp)
        for host, cluster in self._exp_extra_gate:
            if host is not None:
                host.setProperty("off", not exp)
                repolish_tree(host)
            widgets = cluster if isinstance(cluster, (tuple, list)) else (cluster,)
            for w in widgets:
                if w is not None:
                    w.setEnabled(exp)
        # 百度链路内部的二级门（2026-11-10 拆键）：链路门关着时，子项（复制链接后
        # 自动拉起下载）一并置灰 + 禁用。顺序必须在上面 _exp_extra_gate 之后 ——
        # 那里只按实验性总开关给 exp，这里再与「链路门」取 AND，最终状态才对。
        # 懒建时链路开关可能还没物化 → 退化为读配置（baidu_link_on 保留旧键回落）。
        if hasattr(self, "baidu_link_cb"):
            _lnk = bool(self.baidu_link_cb.isChecked())
        else:
            try:
                _lnk = baidu_link_on(self._snapshot())
            except Exception:
                _lnk = False
        for host, cluster in getattr(self, "_baidu_link_subs", ()):
            if host is not None:
                host.setProperty("off", (not exp) or (not _lnk))
                repolish_tree(host)
            widgets = cluster if isinstance(cluster, (tuple, list)) else (cluster,)
            for w in widgets:
                if w is not None:
                    w.setEnabled(exp and _lnk)
        # 浏览器桥：本机找不到 Edge 时禁用下拉并说明（开着也用不了，别让人干瞪眼）。
        if hasattr(self, "baidu_bridge_combo"):
            try:
                from ..baidu import browser_bridge as _bb
                _has_edge = bool(_bb.available())
            except Exception:
                _has_edge = False
            if not _has_edge:
                self.baidu_bridge_combo.setEnabled(False)
                self.baidu_bridge_combo.setToolTip(
                    "本机没有找到 Edge（msedge.exe），浏览器桥不可用；"
                    "链路会自动只用直连。")
        # UC 网盘通路：除实验性总开关外，还要求可选组件 PyQtWebEngine 存在。
        # 缺组件时开关仍可见（解释得清），但一律禁用并换成「去装组件」的说明，
        # 避免用户开了开关却「点了没反应」。
        if hasattr(self, "uc_web_cb"):
            try:
                from ..uc import capability
                uc_ready = capability.web_engine_available()
            except Exception:
                uc_ready = False
            for w in getattr(self, "_uc_cluster", ()) or ():
                try:
                    w.setEnabled(exp and uc_ready)
                except Exception:
                    pass
            try:
                self.uc_hint.setText(_UC_HINT_READY if uc_ready else _UC_HINT_MISSING)
            except Exception:
                pass
        # 「监听剪贴板」门控在这里一并收口：懒建领域（clipboard / links 的物化
        # 顺序不定）与既有重贴路径（通知 / 实验性切换、_ensure_domain、
        # _load_from_cfg）都会经过 _apply_gates，门控状态因此始终一致。
        self._apply_clip_gate()

    def _apply_qr_gate(self):
        """「二维码链接域名重定向」关闭 → 「域名重定向规则」行整行置灰 + 编辑框禁用。

        与 _apply_gates 同一套 off 动态属性 + repolish_tree 机制；开关切换即生效
        （构建时也调用一次，懒建领域同样覆盖）。"""
        on = True
        try:
            on = bool(self.qr_redirect_cb.isChecked())
        except Exception:
            pass
        for host, cluster in self._qr_gate:
            if host is not None:
                host.setProperty("off", not on)
                repolish_tree(host)
            for w in cluster:
                if w is not None:
                    w.setEnabled(on)

    def _apply_clip_gate(self):
        """「监听剪贴板」关闭 → 依赖剪贴板读取的 5 行整行置灰 + 控件簇禁用。

        独立注册表 _clip_gate / _clip_badges（绝不并入 _exp_gate / _exp_badges /
        _exp_subs——那三张表被离线验收锁定为 5 / 5 / 4）。被门控的 5 行：
        识别剪贴板图片里的二维码（clipboard）、复制网址时自动识别二维码（links，
        跨领域）、识别到新密码就自动存进密码本、网址不当密码记录、更严格的密码
        过滤。拖入的文件 / 图片与临时密码的清理 / 上限不受影响，故不在表内。

        可用性规则：整行 [off] 属性与 #clipBadge 显隐只随总开关；控件可用性 =
        总开关开 AND 条目自带父条件（目前只有 temp_password_filter：
        url_exclude_temp_password 勾选）。父项关 / 总开关关都禁用，两者都恢复
        才重新可用——绝不无条件 setEnabled(True)。懒建 / 未物化时读配置回退，
        保证任意物化顺序下状态正确；与 _apply_qr_gate 同一套 off + repolish 机制。"""
        if hasattr(self, "clipboard_cb"):
            on = bool(self.clipboard_cb.isChecked())
        else:
            try:
                on = bool(self._snapshot().get("clipboard_enabled", True))
            except Exception:
                on = True
        for host, cluster, parent_ok in self._clip_gate:
            eff = on
            if eff and callable(parent_ok):
                try:
                    eff = bool(parent_ok())
                except Exception:
                    eff = False
            if host is not None:
                # 整行置灰只看总开关（父项关掉仍保留正常行名，仅控件禁用，
                # 与改动前「子项随父项直接 setEnabled」的视觉语义一致）。
                host.setProperty("off", not on)
                repolish_tree(host)
            widgets = cluster if isinstance(cluster, (tuple, list)) else (cluster,)
            for w in widgets:
                if w is not None:
                    w.setEnabled(eff)
        for _host, badge in self._clip_badges:
            badge.setVisible(not on)

    def _sync_notify_enabled(self):
        self._apply_gates()

    def _sync_experimental(self):
        self._apply_gates()

    def set_hotkey_status(self, key, state, msg=""):
        """把某个全局热键的注册状态贴到对应行（失败原因就地显示；其余状态隐藏）。

        state: ok / unset / disabled / skipped / busy / badhandle / invalid / error。
        只有错误态（busy / badhandle / invalid / error）显示原因；成功 / 未配置 /
        未启用 / 跳过一律清空隐藏。未知键 / 标签缺失静默忽略，绝不抛异常。"""
        key = str(key)
        self._hotkey_states[key] = (state, msg)
        lbl = self._hotkey_reason_labels.get(key)
        if lbl is None:
            return
        try:
            if state in ("busy", "badhandle", "invalid", "error"):
                lbl.setText(str(msg or ""))
                lbl.show()
            else:
                lbl.setText("")
                lbl.hide()
        except Exception:
            pass

    # ------------------------------------------------------------------
    # 删源总控 / 向导
    # ------------------------------------------------------------------
    def _on_wizard_clicked(self):
        """设置向导入口：**只有**明确「跳过」才置位并隐藏入口（向导尚未实现）。"""
        ret = QMessageBox.question(
            self, "设置向导",
            "设置向导会带你过一遍最常用的几项。\n"
            "暂时不想看，可以点「跳过」——跳过后这个入口不再显示。",
            QMessageBox.Ok | QMessageBox.Cancel, QMessageBox.Ok)
        if ret != QMessageBox.Ok:
            if self._commit("settings_wizard_done", True):
                self._notice("已跳过设置向导（入口不再显示）")
            return
        # 点「开始 / OK」但向导尚在规划中：不置位、不隐藏入口，用户之后仍可再来。
        self._notice("设置向导尚在规划中；入口保留，随时可以再进来。")

    def _on_config_io(self, _checked=False):
        """导入 / 导出：先让用户选方向，再选文件。"""
        box = QMessageBox(self)
        box.setWindowTitle("导入 / 导出")
        box.setIcon(QMessageBox.Question)
        box.setText("把当前设置导出为 JSON 文件，或从 JSON 文件导入并覆盖当前设置。")
        export_btn = box.addButton("导出设置", QMessageBox.AcceptRole)
        import_btn = box.addButton("导入设置", QMessageBox.AcceptRole)
        cancel = box.addButton("取消", QMessageBox.RejectRole)
        box.setDefaultButton(cancel)
        box.exec_()
        clicked = box.clickedButton()
        if clicked is export_btn:
            self._export_config()
        elif clicked is import_btn:
            self._import_config()

    def _export_config(self):
        """把当前配置写成一份 JSON（用户取消选择文件则不做事）。"""
        try:
            path, _selected = QFileDialog.getSaveFileName(
                self, "导出设置", "autounpacker_settings.json",
                "JSON 文件 (*.json)")
        except Exception as e:
            self._notice("导出失败：%s" % e, ok=False)
            return
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(json.dumps(self._snapshot(),
                                    ensure_ascii=False, indent=2))
        except Exception as e:
            self._notice("导出失败：%s" % e, ok=False)
            return
        self._notice("已导出设置：%s" % path)

    def _import_config(self):
        """从 JSON 导入配置：解析 / 校验全部先于改动 state；任一步失败都
        整体回滚到导入前快照，保证「导入失败」时配置不被破坏。"""
        try:
            path, _selected = QFileDialog.getOpenFileName(
                self, "导入设置", "", "JSON 文件 (*.json)")
        except Exception as e:
            self._notice("导入失败：%s" % e, ok=False)
            return
        if not path:
            return
        before = self._snapshot()
        try:
            with open(path, "r", encoding="utf-8") as fh:
                raw = json.load(fh)
            if not isinstance(raw, dict):
                raise ValueError("配置文件的顶层必须是对象")
            clean = _sanitize_cfg(raw)
            for key, value in clean.items():
                self.state.set(key, value, save=False)
            self.state._persist()
            if not getattr(self.state, "last_persist_ok", True):
                raise RuntimeError(
                    self.state.last_persist_error or "配置写入未生效")
        except Exception as e:
            # 回滚内存与磁盘：尽力而为，绝不因回滚失败再抛。
            try:
                for key, value in before.items():
                    self.state.set(key, value, save=False)
                self.state._persist()
            except Exception:
                pass
            self._notice("导入失败：%s" % e, ok=False)
            return
        self._load_from_cfg()
        self._notice("已导入设置：%s" % path)
        self.settingsSaved.emit()

    # ------------------------------------------------------------------
    # 恢复默认（两步：选范围 → 再次确认）
    # ------------------------------------------------------------------
    def _page_keys(self, did):
        """某领域页渲染的顶层键集合（「本页」范围取数口径）。"""
        keys = set()
        for r in self._rows:
            k = r.key
            if not k:
                continue
            if did == "dirs":
                if k.startswith("dir."):
                    keys.add(k)
            elif did == "safety":
                if r.domain == "safety" and not k.startswith("dir."):
                    keys.add(k)
            elif r.domain == did:
                keys.add(k)
        return keys

    def _on_reset(self):
        """恢复默认：先选范围 → 警告 → 再次确认（底部唯一入口）。"""
        did = self._current_domain
        dname = _DOMAIN_META.get(did, ("本页",))[0]
        page_keys = self._page_keys(did)
        scope, ok = self._ask_reset_scope(dname, len(page_keys))
        if not ok:
            self._notice("已取消恢复默认")
            return
        if not self._confirm_reset(scope, dname, len(page_keys)):
            self._notice("已取消恢复默认")
            return
        self._do_reset(scope, page_keys)

    def _ask_reset_scope(self, dname, n_page):
        """第一步：选范围 + 警告（样式化模态：#modalCard + 警告块 + 范围卡 + 页脚）。

        返回 (scope, ok)；scope ∈ {'all','page'}。见 `_ResetScopeBox`：
        保留 QMessageBox 语义（离线验收锁定 exec_ 与按钮文案），外观自建（§7）。
        """
        box = _ResetScopeBox(self, dname, n_page)
        box.exec_()
        scope = box.chosen()
        if scope is None:
            return "all", False
        return scope, True

    def _confirm_reset(self, scope, dname, n_page):
        """第二步：再次确认（QMessageBox.question 为既有验收锁定路径，保持）。"""
        if scope == "page":
            detail = "将要恢复的范围：本页「%s」（%d 项）" % (dname, n_page)
        else:
            detail = "将要恢复的范围：整个程序（全部 %d 项）" % len(DEFAULT_CONFIG)
        ret = QMessageBox.question(
            self, "再次确认",
            "即将恢复默认，你在这部分里的改动会全部丢失，且不能撤销。\n\n" + detail,
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        return ret == QMessageBox.Yes

    def _do_reset(self, scope, page_keys):
        old_pref = self._theme_pref
        old_hotkeys = self._hotkeys_at_load
        try:
            defaults = _sanitize_cfg(_deepcopy(DEFAULT_CONFIG))
            if scope == "page":
                # 只写本页涉及的顶层键（点号路径按键首段/整键处理）
                for k in page_keys:
                    if "." in k and not k.startswith("dir."):
                        top = k.split(".")[0]
                        self.state.set(top, _deepcopy(defaults.get(top)), save=False)
                    elif k.startswith("dir."):
                        top = "watch_paths"
                        self.state.set(top, _deepcopy(defaults.get(top)), save=False)
                    else:
                        self.state.set(k, _deepcopy(defaults.get(k)), save=False)
            else:
                for key, value in defaults.items():
                    self.state.set(key, _deepcopy(value), save=False)
            # 全部键先只改内存，最后统一落盘一次（磁盘结果与逐键写一致）
            self.state._persist()
        except Exception as e:
            self._notice("恢复默认失败：%s" % e, ok=False)
            return
        self._load_from_cfg()
        self._apply_incomplete_suffixes()
        if self._theme_pref != old_pref:
            self._apply_theme_path(self._theme_pref)
        if old_hotkeys != self._hotkeys_at_load:
            if self._hotkey_cb is not None:
                try:
                    self._hotkey_cb()
                except Exception as e:
                    self._notice("已恢复默认，但快捷键重新注册失败：%s" % e, ok=False)
                    return
            self.hotkeyChanged.emit(str(self._snapshot().get("hotkey") or "").strip())
        self._notice("已恢复默认设置")
        self.settingsReset.emit()

    # ------------------------------------------------------------------
    # 主题（既有路径）
    # ------------------------------------------------------------------
    def _apply_theme_path(self, pref):
        pref = str(pref or "auto").lower()
        if pref not in ("auto", "fluent", "devtool"):
            pref = "auto"
        try:
            # 两次 set 合并为一次落盘：ui_theme 先只改内存（save=False，现有能力），
            # 随后的 ui_theme_cached 写入把两个键一并原子落盘；成功路径最终磁盘内容
            # 与原来的「写两次」逐字节一致，只是少一次 json.dumps + os.replace。
            self.state.set("ui_theme", pref, save=False)
            want = ui_style.resolve_theme(pref)
            ui_style.apply_theme(QApplication.instance(), want)
            self.state.set("ui_theme_cached", want)
            self._theme_pref = pref
            try:
                self.theme_cached_label.setText(
                    "上次实际应用：%s" % _THEME_NAMES.get(want, want))
            except Exception:
                pass
            if callable(self._theme_cb):
                self._theme_cb(want)
            self.themeChanged.emit(want)
            return ""
        except Exception as e:
            try:
                if self.hub is not None:
                    self.hub.log("切换主题失败: %s" % e)
            except Exception:
                pass
            return "主题切换失败：%s" % e

    # ------------------------------------------------------------------
    # 提示 / 主题刷新 / 供宿主调用的读取入口
    # ------------------------------------------------------------------
    def _clear_notice(self):
        self._notice_failed = False
        self.notice_label.setText("")
        self.notice_label.setToolTip("")
        try:
            self.notice_label.setStyleSheet("")
        except Exception:
            pass

    def _notice(self, text, ok=True, announce=True):
        text = str(text)
        self._notice_failed = not ok
        self.notice_label.setText(text)
        self.notice_label.setToolTip(text)
        try:
            self.notice_label.setStyleSheet(
                "" if ok else "color: %s;" % PALETTE["danger"])
        except Exception:
            pass
        if announce:
            self.notice.emit(text)

    def refresh_theme(self):
        """主题切换后重贴内联色（warn 说明 / 风险徽章 / 阴影 / 气泡）。"""
        for lbl in self._warn_labels:
            try:
                lbl.setStyleSheet("color: %s;" % PALETTE["warn_text"])
            except Exception:
                pass
        for badge in self._risk_badges.values():
            try:
                badge.setStyleSheet(self._badge_qss())
            except Exception:
                pass
        if self._notice_failed:
            try:
                self.notice_label.setStyleSheet("color: %s;" % PALETTE["danger"])
            except Exception:
                pass
        # 卡片 / 气泡阴影：颜色随主题变（浅 26 / 深 128 等），必须重建（§10.7）
        for w in list(self._shadow_widgets):
            try:
                _apply_card_shadow(w, "card")
            except Exception:
                pass
        if self._bubble is not None:
            try:
                _apply_card_shadow(self._bubble, "pop")
            except Exception:
                pass
        # 搜索框内嵌图标：图标是按旧主题色生成的，重贴一次
        if self._search_icon_act is not None:
            try:
                self._search_icon_act.setIcon(_glyph_icon("search", 15))
            except Exception:
                pass
        for glyph in self.findChildren(Glyph):
            try:
                glyph.update()
            except Exception:
                pass
        for sw in self.findChildren(_Switch):
            try:
                sw.update()     # 胶囊开关在 paint 时读 tokens()，主题变了要重绘
            except Exception:
                pass
        try:
            self.cat_list.viewport().update()   # 左栏竖条颜色（委托 paint 现取 token）
        except Exception:
            pass
        # 主题切换后**重跑**共享文本兜底：apply_theme → setStyleSheet 会对整棵树
        # 重套 QSS / 重新 polish，字体几何虽两套主题同值，但本方法契约要求
        # 「样式表重贴后立即重贴兜底高度」；fit_text_heights 幂等、只抬不降，
        # 只在 show / 主题切换调用，不进逐帧路径（成本 = 一次 findChildren(QLabel)）。
        self._fit_all_hints()

    def _badge_qss(self):
        """风险徽章内联样式：取 QSS token 真值（与新 QSS 规则同色值）。

        圆角用主题不变的 radius_tag——角标不能随主题变形状。"""
        tk = ui_style.tokens()
        return ("QLabel#riskBadge { color: %s; background: %s; border: 1px solid %s;"
                " border-radius: %s; padding: 1px 7px; }"
                % (tk["danger_fg"], tk["danger_bg"], tk["danger_border"],
                   tk["radius_tag"]))

    # ---- 风险徽章呼吸（往更高风险方向改动时；10s 后停回常态） ----
    def _breathe_badge(self, key):
        badge = self._risk_badges.get(key)
        if badge is None:
            return
        # 清理旧动画
        old = self._breath_timers.pop(key, None)
        if old is not None:
            old[0].stop()
        effect = badge.graphicsEffect()
        if not isinstance(effect, QGraphicsOpacityEffect):
            effect = QGraphicsOpacityEffect(badge)
            badge.setGraphicsEffect(effect)
        anim = QPropertyAnimation(effect, b"opacity", badge)
        anim.setDuration(2000)
        anim.setStartValue(1.0)
        anim.setKeyValueAt(0.5, 0.25)
        anim.setEndValue(1.0)
        anim.setLoopCount(5)          # 5 × 2s = 10s
        anim.start()
        self._breath_timers[key] = (anim, 0)

    def reload(self):
        """宿主外部改过配置（如「密码本」页）后，重新回填本页控件。"""
        self._load_from_cfg()

    def covered_keys(self):
        """已登记控件的配置键全集（含 url_trust.* / watch_paths.* 点号路径）。

        覆盖契约是跨全部领域的：懒建下先物化全部领域，保证从未打开过的领域
        的配置键也在集合里（与「构造时全建」的行为逐字一致）。"""
        self.ensure_all_domains()
        return set(self._controls.keys())

    def covered_top_keys(self):
        """顶层配置键（不含点号路径）。懒建下先物化全部领域（见 covered_keys）。"""
        self.ensure_all_domains()
        return {k for k in self._controls.keys() if "." not in k}

    def control_for(self, key):
        self.ensure_all_domains()
        return list(self._controls.get(str(key)) or [])

    def section_titles(self):
        """领域显示名列表（左栏顺序，与领域一一对应；不含分隔线）。"""
        return [_DOMAIN_META[d][0] for d in self._sections if d is not None]


# 剪贴板联动的界面文案 -> 取值（_clip_value 反查用）
_CLIP_LABELS = {
    "none": ("不处理",),
    "code": ("恢复刚复制的提取码",),
    "url": ("把二维码原文写回剪贴板",),
}
_CLIP_LABELS_REV = {
    "不处理": "none",
    "恢复刚复制的提取码": "code",
    "把二维码原文写回剪贴板": "url",
}
