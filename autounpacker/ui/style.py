# -*- coding: utf-8 -*-
"""主题系统：两套配色（fluent 浅色 / devtool 深色）+ 系统深浅色检测 + 应用/切换。

职责：
- 定义两套主题 token（颜色 + 圆角 + 间距 / 字号），由**同一个 QSS 模板**渲染出
  对应样式表（v1 视觉规格 §2：颜色只改值、不新增名字；间距 / 字号 / 胶囊圆角
  为本轮新增）；
- `METRICS`：布局用尺寸常量（左栏宽 / 行高 / 控件尺寸；v1 视觉规格 §2）；
- `shadow_spec()`：QGraphicsDropShadowEffect 用的阴影常量（QSS 无 box-shadow，
  v1 视觉规格 §2 / §6.2）；
- `PALETTE`：散落在各 UI 文件里的「内联颜色」集中在此，随主题就地更新；
- `detect_system_theme()`：读注册表判断系统深浅色（单次约 0.03ms，无 COM/无子进程）；
- `resolve_theme(pref)`：把配置偏好 auto/fluent/devtool 解析成具体主题；
- `apply_theme(app, theme)`：套用样式表；深色额外套 Fusion + 深色 QPalette
  （否则下拉箭头/勾选/微调按钮等「原生绘制件」会残留浅色）。

关键入口：build_style() / detect_system_theme() / resolve_theme() / apply_theme() /
          PALETTE / STYLE（兼容旧引用，等价 fluent）

依赖：仅标准库 string/winreg；PyQt5 仅在 apply_theme 内惰性导入。

注意（启动性能）：**检测很快，慢的是「应用」**。启动时不要检测——用上次记住的主题
先出首屏，等窗口显示后再 `detect_system_theme()` 纠正（见 app.py）。系统切换深浅色时
Windows 会广播 WM_SETTINGCHANGE(lParam="ImmersiveColorSet")，主窗口据此重套主题，
零轮询。

注意（QSS 限制）：QSS 无 box-shadow / 变量 / 亚克力；QFileDialog 为系统原生对话框，
永远浅色，无法随主题变化。
"""
from string import Template

THEMES = ("fluent", "devtool")
DEFAULT_THEME = "fluent"

# ---------------------------------------------------------------------------
# 主题 token：颜色 + 圆角（两套主题只差这些值，QSS 模板只有一份）
# ---------------------------------------------------------------------------
_FLUENT = {
    "window_bg": "#f3f3f3", "window_fg": "#1b1b1b",
    "card_bg": "#ffffff", "card_border": "#e5e5e5", "radius_card": "8px",
    "title_fg": "#0067c0", "section_fg": "#5b5b5b",
    "ctl_bg": "#ffffff", "ctl_border": "#d1d1d1", "ctl_focus": "#0067c0",
    "ctl_fg": "#1b1b1b", "radius_ctl": "4px",
    "sel_bg": "#0067c0", "sel_fg": "#ffffff",
    "item_sel_bg": "#e5f1fb", "item_sel_fg": "#005a9e",
    "btn_bg": "#fbfbfb", "btn_border": "#d1d1d1", "btn_fg": "#1b1b1b",
    "btn_hover": "#f2f2f2", "btn_pressed": "#ebebeb",
    "btn_dis_bg": "#f5f5f5", "btn_dis_fg": "#9a9a9a", "btn_dis_border": "#e5e5e5",
    "primary_bg": "#0067c0", "primary_hover": "#1a76c9", "primary_pressed": "#005ba3",
    "primary_fg": "#ffffff",
    "danger_bg": "#fdf3f4", "danger_fg": "#c42b1c", "danger_border": "#f1c0c4",
    "danger_hover": "#fbe6e8",
    "pause_bg": "#fff4ce", "pause_border": "#e8d07a", "pause_fg": "#6b5200",
    "pause_hover": "#ffe9a8",
    "paused_bg": "#0067c0", "paused_hover": "#1a76c9", "paused_fg": "#ffffff",
    "prog_bg": "#e5e5e5", "prog_chunk": "#0067c0",
    "table_bg": "#ffffff", "table_border": "#e5e5e5", "table_grid": "#f0f0f0",
    "table_alt": "#fafafa", "table_sel_bg": "#cce4f7", "table_sel_fg": "#0f3d5c",
    "head_bg": "#f7f7f7", "head_fg": "#616161", "head_border": "#e5e5e5",
    "log_bg": "#191919", "log_fg": "#d4d4d4", "log_border": "#e5e5e5",
    "cat_bg": "#ffffff", "cat_border": "#e5e5e5", "cat_fg": "#1b1b1b",
    "cat_hover": "#f5f5f5",
    "group_border": "#e5e5e5", "group_title": "#5b5b5b",
    "menu_bg": "#ffffff", "menu_border": "#e5e5e5", "menu_sel_bg": "#e5f1fb",
    "menu_sel_fg": "#1b1b1b", "menu_sep": "#e5e5e5",
    "tip_bg": "#ffffff", "tip_fg": "#1b1b1b", "tip_border": "#d1d1d1",
    "sb_handle": "#c8c8c8", "sb_hover": "#b0b0b0",
    "ind_bg": "#ffffff", "ind_border": "#8a8a8a",
    # M2 新增：目录胶囊/日志筛选文字、需要处理竖条、底栏播报、模式卡浅底
    # （值取自 mockups/assets/base.css，两套主题键集必须完全一致）
    "chip_off_fg": "#6b7688", "nbar_err": "#c0392b", "nbar_warn": "#e8d07a",
    "ticker_fg": "#6b7688", "accent_soft": "rgba(0,103,192,0.08)",
    # M2 追加：成功绿（模式卡「推荐」徽标文字 = base.css --success）、
    # 中性计数徽标文字（标签页徽标 = base.css --muted2）
    "success_fg": "#2e7d32", "badge_fg": "#3d4756",
    # --- v1 视觉规格 §2：间距 / 字号 / 圆角（两套主题同值；只新增，不改名） ---
    "space_xs": "4px", "space_sm": "8px", "space_md": "12px",
    "space_lg": "16px", "space_xl": "24px",
    "fs_h1": "20px",        # 页面大标题
    "fs_h2": "14px",        # 对话框标题
    "fs_title": "13.5px",   # 目录卡片路径
    "fs_row": "13px",       # 设置项名称
    "fs_body": "12.5px",    # 按钮 / 搜索 / 下拉 / 说明
    "fs_section": "11.5px",  # 分组标题 / 单位
    "fs_hint": "11px",      # 行内备注 / 次要说明
    "fs_tag": "10px",       # 角标 / 风险标签
    "radius_pill": "10px",  # 胶囊开关
    "radius_bar": "2px",    # 左栏选中竖条
    "radius_tag": "2px",    # 角标圆角：两套主题同值（角标不能随主题变形状）
}

_DEVTOOL = {
    "window_bg": "#1e1e1e", "window_fg": "#e0e0e0",
    "card_bg": "#252526", "card_border": "#3c3c3c", "radius_card": "4px",
    "title_fg": "#4daafc", "section_fg": "#a0a0a0",
    "ctl_bg": "#2d2d30", "ctl_border": "#3c3c3c", "ctl_focus": "#0e639c",
    "ctl_fg": "#e0e0e0", "radius_ctl": "2px",
    "sel_bg": "#094771", "sel_fg": "#ffffff",
    "item_sel_bg": "rgba(14,99,156,0.32)", "item_sel_fg": "#cfe6ff",
    "btn_bg": "#2d2d30", "btn_border": "#3c3c3c", "btn_fg": "#e0e0e0",
    "btn_hover": "#37373d", "btn_pressed": "#2f3236",
    "btn_dis_bg": "#2a2a2a", "btn_dis_fg": "#6b6b6b", "btn_dis_border": "#3c3c3c",
    "primary_bg": "#0e639c", "primary_hover": "#1177bb", "primary_pressed": "#0a4d7a",
    "primary_fg": "#ffffff",
    "danger_bg": "rgba(244,135,113,0.12)", "danger_fg": "#f48771",
    "danger_border": "rgba(244,135,113,0.45)",
    "danger_hover": "rgba(244,135,113,0.22)",
    "pause_bg": "#4a3b12", "pause_border": "#6b5518", "pause_fg": "#e8b454",
    "pause_hover": "#5a4818",
    "paused_bg": "#0e639c", "paused_hover": "#1177bb", "paused_fg": "#ffffff",
    "prog_bg": "#3c3c3c", "prog_chunk": "#007acc",
    "table_bg": "#252526", "table_border": "#3c3c3c", "table_grid": "#333333",
    "table_alt": "#2d2d30", "table_sel_bg": "#094771", "table_sel_fg": "#ffffff",
    "head_bg": "#2d2d30", "head_fg": "#cccccc", "head_border": "#3c3c3c",
    "log_bg": "#1b1b1b", "log_fg": "#d4d4d4", "log_border": "#3c3c3c",
    "cat_bg": "#252526", "cat_border": "#3c3c3c", "cat_fg": "#e0e0e0",
    "cat_hover": "#2d2d30",
    "group_border": "#3c3c3c", "group_title": "#a0a0a0",
    "menu_bg": "#252526", "menu_border": "#454545", "menu_sel_bg": "#094771",
    "menu_sel_fg": "#ffffff", "menu_sep": "#454545",
    "tip_bg": "#252526", "tip_fg": "#cccccc", "tip_border": "#454545",
    "sb_handle": "#4a4a4a", "sb_hover": "#4f4f4f",
    "ind_bg": "#2d2d30", "ind_border": "#9a9a9a",
    # M2 新增（键集与 _FLUENT 完全一致）：chip_off_fg/nbar_err/nbar_warn/ticker_fg/accent_soft
    "chip_off_fg": "#9aa4b2", "nbar_err": "#ff6b6b", "nbar_warn": "#6b5518",
    "ticker_fg": "#9aa4b2", "accent_soft": "rgba(14,99,156,0.16)",
    # M2 追加：与 _FLUENT 同键（base.css devtool --success / --muted2）
    "success_fg": "#6fcf7f", "badge_fg": "#b8c0cc",
    # --- v1 视觉规格 §2：间距 / 字号 / 圆角（与 _FLUENT 完全同值） ---
    "space_xs": "4px", "space_sm": "8px", "space_md": "12px",
    "space_lg": "16px", "space_xl": "24px",
    "fs_h1": "20px", "fs_h2": "14px", "fs_title": "13.5px", "fs_row": "13px",
    "fs_body": "12.5px", "fs_section": "11.5px", "fs_hint": "11px", "fs_tag": "10px",
    "radius_pill": "10px", "radius_bar": "2px",
    "radius_tag": "2px",    # 角标圆角：两套主题同值（角标不能随主题变形状）
}

_TOKENS = {"fluent": _FLUENT, "devtool": _DEVTOOL}

# ---------------------------------------------------------------------------
# 布局尺寸常量（v1 视觉规格 §2；供页面在**布局 margins** 里使用——
# QSS 的 padding 对普通 QWidget 常被忽略，见 §10）
# ---------------------------------------------------------------------------
METRICS = {
    "rail_w": 236,            # 左栏宽度
    "nav_item_h": 36,         # 左栏项高（QSS 里另有同名规则）
    "search_w": 320,          # 搜索框宽
    "search_h": 34,           # 搜索框高
    "row_pad_y": 12,          # 行上下留白（分组卡片内行 12px，§4）
    "card_pad": (6, 16, 12),  # 卡片 padding (top, x, bottom)
    "pane_pad": (16, 18, 24),  # 滚动主区 padding (top, x, bottom)
    "gblock_gap": 16,         # 组 ↔ 组间距（上；首组给小值，见 _group）
    "topbar_h": 58,           # 顶部工具条高（约）
    "actionbar_pad": (12, 18),  # 底部操作条 padding (y, x)
}

# 阴影（QSS 无 box-shadow → QGraphicsDropShadowEffect 用 Python 常量；§6.2）
SHADOWS = {
    "card": {"blur": 34, "dy": 10, "a_light": 26, "a_dark": 128},
    "pop": {"blur": 28, "dy": 8, "a_light": 46, "a_dark": 153},
}


def shadow_spec(kind="card", theme=None):
    """返回 QGraphicsDropShadowEffect 的 (blur, dy, alpha)；暗色更重（§6.2）。"""
    cfg = SHADOWS.get(str(kind), SHADOWS["card"])
    dark = str(theme or current_theme()).lower() == "devtool"
    return {"blur": cfg["blur"], "dy": cfg["dy"],
            "alpha": cfg["a_dark"] if dark else cfg["a_light"]}

# ---------------------------------------------------------------------------
# 内联颜色调色板：各 UI 文件 `from .style import PALETTE`，随主题**就地更新**
# ---------------------------------------------------------------------------
_PALETTES = {
    "fluent": {
        "accent": "#0067c0", "accent_text": "#0067c0",
        "danger": "#c0392b", "muted": "#6b7688", "muted2": "#3d4756",
        "info": "#2e86c1", "success": "#2e7d32",
        "log_error": "#ff8080", "log_success": "#8be28b",
        "log_info": "#7fb6ff", "log_wait": "#f2c97d", "log_default": "#d8e0ea",
        # 日志里的可点链接：比 log_info(#7fb6ff) 更浓/更饱和的天蓝，便于区分
        "log_link": "#2d7dff",
        # UX-3 颜色角色：蓝色 = 仅可交互。时间戳恒为暗灰；捕获到的密码「值」
        # 用等宽 + 淡底 chip（控制台恒为深色底，两套主题共用同一组值）。
        "log_ts": "#6b7688",
        "log_value_bg": "rgba(255,255,255,0.10)",
        "log_value_fg": "#e8eef7",
        "warn_text": "#c0392b", "warn_bg": "#ffe4e4", "warn_border": "#f2c2c2",
        "tray_icon": "#1f6feb",
        # M2：模式卡/日志筛选 chip 的「主色浅底」（QSS token 同值；内联样式也会用到）
        "accent_soft": "rgba(0,103,192,0.08)",
        "trail": {"recorded": "#8a94a6", "kept": "#2e7d32", "deleted": "#c0392b",
                  "restored": "#1f6feb", "failed": "#ad1457"},
    },
    "devtool": {
        "accent": "#0e639c", "accent_text": "#4daafc",
        "danger": "#ff6b6b", "muted": "#9aa4b2", "muted2": "#b8c0cc",
        "info": "#5aa9ff", "success": "#6fcf7f",
        "log_error": "#f44747", "log_success": "#4ec9b0",
        "log_info": "#569cd6", "log_wait": "#dcdcaa", "log_default": "#cccccc",
        # 日志里的可点链接：比 log_info(#569cd6) 更亮更饱和的链接蓝
        "log_link": "#3794ff",
        # UX-3 键集与 fluent 完全一致（见上）：时间戳暗灰 / 值 chip 淡底。
        "log_ts": "#9aa4b2",
        "log_value_bg": "rgba(255,255,255,0.10)",
        "log_value_fg": "#e8eef7",
        "warn_text": "#ff9a9a", "warn_bg": "#3a1f22", "warn_border": "#7a3b40",
        "tray_icon": "#4daafc",
        # M2：模式卡/日志筛选 chip 的「主色浅底」（QSS token 同值）
        "accent_soft": "rgba(14,99,156,0.16)",
        "trail": {"recorded": "#9aa4b2", "kept": "#6fcf7f", "deleted": "#ff6b6b",
                  "restored": "#5aa9ff", "failed": "#ff6fa5"},
    },
}

# 就地可变的全局调色板（import 到别处也能看到主题切换后的新值；
# 嵌套的 "trail" 子字典也保持同一对象，切换时就地更新）
PALETTE = {k: (dict(v) if isinstance(v, dict) else v)
           for k, v in _PALETTES[DEFAULT_THEME].items()}

# ---------------------------------------------------------------------------
# QSS 模板（$token 占位，用 string.Template 渲染；避免 f-string 的花括号转义）
# ---------------------------------------------------------------------------
_QSS = Template("""
/* 只给顶层窗口上底色；普通 QWidget 不画底色（否则卡片/页面内部会出现
   「一块异色底」——浅色下不明显，深色下一眼可见） */
QMainWindow, QDialog { background: $window_bg; }
QWidget { color: $window_fg; font-size: 13px; }
/* 注意：QCheckBox / QRadioButton **不要**放进来设 background: transparent。
   一旦给它们设了背景，QStyleSheetStyle 会把绘制指示器（勾选框/单选圈）时所用
   的调色板 Base 一并变成透明/黑，深色下 Fusion 画出来的方框/圆圈就与背景同色
   → 完全看不见（浅色用原生 windowsvista 画指示器，不受影响）。不设背景时它们
   本就不绘制底色（非 WA_StyledBackground），无需透明。 */
QLabel, QGroupBox, QStackedWidget, QScrollArea, QFrame {
    background: transparent;
}

/* 卡片 + 统计条（#statcard 不带类型：修掉「选择器类型对不上、样式从未生效」的老 bug） */
QFrame#card, #statcard {
    background: $card_bg; border: 1px solid $card_border; border-radius: $radius_card;
}
QLabel#appTitle { font-size: 18px; font-weight: bold; color: $title_fg; }
QLabel#sectionTitle { font-size: 13px; font-weight: 600; color: $section_fg; }

/* 注意（不许再犯）：QSpinBox 与 QDoubleSpinBox 必须**成对**出现在每一条
   「输入框盒模型」规则里（本条 / :focus / :disabled / 设置页尺寸规则）。
   历史缺陷：本条只列 QSpinBox，浮点框从未拿到 background / border / radius /
   padding，于是本体走原生框绘制、尺寸又由 QSS 叠加 → 与整数框形状不同、
   底缘被裁（解压安全的三只 GB 框）。新增输入类控件时，两款 spin 一起列。 */
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {
    background: $ctl_bg; border: 1px solid $ctl_border; border-radius: $radius_ctl;
    padding: 5px 8px; min-height: 22px; color: $ctl_fg;
    selection-background-color: $sel_bg; selection-color: $sel_fg;
}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus, QComboBox:on {
    border: 1px solid $ctl_focus;
}
QComboBox::drop-down { border: none; width: 22px; }
QComboBox QAbstractItemView {
    background: $menu_bg; border: 1px solid $menu_border; color: $ctl_fg;
    selection-background-color: $item_sel_bg; selection-color: $item_sel_fg;
    outline: none;
}
/* 弹出列表行高：给每项加内边距，避免行高塌成「字高」。注意原生样式
   （windowsvista）的委托不认这条 QSS，需配合 _ensure_combo_popup_fix()
   换成 QStyledItemDelegate 才生效；Fusion 下同样受用，保证两套主题的
   弹出高度一致。 */
QComboBox QAbstractItemView::item { padding: 4px 8px; }

QPushButton {
    background: $btn_bg; border: 1px solid $btn_border; border-radius: $radius_ctl;
    padding: 5px 12px; color: $btn_fg;
}
QPushButton:hover { background: $btn_hover; }
QPushButton:pressed { background: $btn_pressed; }
QPushButton:disabled {
    background: $btn_dis_bg; color: $btn_dis_fg; border-color: $btn_dis_border;
}
/* 通用禁用输入：深色主题下原生禁用态几乎不可辨，统一取 btn_dis_* token
   （实验性门控 / 通知门控禁用输入框时，禁用态必须一眼可见） */
QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled {
    color: $btn_dis_fg; background: $btn_dis_bg; border-color: $btn_dis_border;
}
QPushButton#primary { background: $primary_bg; color: $primary_fg; border: none; }
QPushButton#primary:hover { background: $primary_hover; }
QPushButton#primary:pressed { background: $primary_pressed; }
QPushButton#danger {
    background: $danger_bg; color: $danger_fg; border: 1px solid $danger_border;
}
QPushButton#danger:hover { background: $danger_hover; }
/* 状态栏失败药丸（StatusBar.fail_btn 是定高 20px 的紧凑药丸）：#danger 的
   通用纵向内边距（5px）是给对话框常规按钮的，塞进 20px 药丸只会把 13px
   字号挤到只露中间 8px（DPI 矩阵实测 clip_h=True）。给状态栏实例把纵向
   内边距清零，20px 药丸才真正装得下文字（墨迹 13px，上下各余 3~4px）；
   横向沿用 12px，药丸宽度与底栏总高（30px）都不动。 */
QWidget#statusBar QPushButton#danger { padding: 0 12px; }
QPushButton#pause, QPushButton#compact, QPushButton#feedback {
    background: $pause_bg; border: 1px solid $pause_border; border-radius: $radius_ctl;
    padding: 3px 8px; color: $pause_fg; font-weight: bold;
}
QPushButton#pause:hover, QPushButton#compact:hover, QPushButton#feedback:hover { background: $pause_hover; }
QPushButton#pause[paused="true"] { background: $paused_bg; border: none; color: $paused_fg; }
QPushButton#pause[paused="true"]:hover { background: $paused_hover; }

QProgressBar { background: $prog_bg; border: none; border-radius: 4px; max-height: 8px; }
QProgressBar::chunk { background: $prog_chunk; border-radius: 4px; }

QCheckBox, QRadioButton { spacing: 6px; color: $window_fg; }
/* 「未选中」框：只用 QSS 补一条可见描边。不给 :checked 设规则，
   以免盖掉样式原生绘制的对勾 / 圆点（选中态仍是原生外观，清晰可见）。
   不这样做的话，深色下原生描边由调色板推导、颜色≈背景，框会「隐形」。 */
QCheckBox::indicator:unchecked {
    width: 15px; height: 15px; border: 1px solid $ind_border;
    background: $ind_bg; border-radius: 3px;
}
QRadioButton::indicator:unchecked {
    width: 15px; height: 15px; border: 1px solid $ind_border;
    background: $ind_bg; border-radius: 8px;
}

QTableWidget {
    background: $table_bg; border: 1px solid $table_border;
    border-radius: $radius_card; gridline-color: $table_grid;
    alternate-background-color: $table_alt; color: $window_fg;
    selection-background-color: $table_sel_bg; selection-color: $table_sel_fg;
}
QTableWidget::item { padding: 3px 6px; }
QHeaderView::section {
    background: $head_bg; color: $head_fg; font-weight: bold;
    border: none; border-bottom: 1px solid $head_border; padding: 6px 8px;
}
QTableCornerButton::section { background: $head_bg; border: none; }

QPlainTextEdit {
    background: $log_bg; color: $log_fg; border: 1px solid $log_border;
    border-radius: $radius_card; padding: 6px;
    font-family: Consolas, monospace; font-size: 12px;
}
/* 设置页里的多行输入（后缀表 / 重定向规则 / 名单）：按输入框样式，不用日志控制台的黑底 */
QPlainTextEdit#settingsTextEdit {
    background: $ctl_bg; color: $ctl_fg; border: 1px solid $ctl_border;
    border-radius: $radius_ctl; padding: 4px 6px;
    font-family: inherit; font-size: 12px;
}
QPlainTextEdit#settingsTextEdit:focus { border: 1px solid $ctl_focus; }

QScrollArea { border: none; background: transparent; }

/* ==========================================================================
   设置页 A 方案 · v1 视觉规格（2026-09-25）
   直落 §5 QSS 草案：左栏 / 顶部工具条 / 页头 / 卡片 / 分组 / 行 / 控件 /
   搜索命中 / 监听目录 / 恢复默认模态 / 底部操作条。
   颜色全部复用既有 token（只改值，不新增名字）；新增的只有间距 / 字号 /
   圆角三类 token。作用域：能撞到其它页面的控件尺寸一律收在
   `QWidget#settingsPage` 之下。
   ========================================================================== */
QWidget#settingsPage { background: $window_bg; }
QWidget#settingsDomain { background: transparent; }
QWidget#paneHost { background: $window_bg; }
QScrollArea#settingsScroll { background: $window_bg; border: none; }

/* ---- 左栏（236 固定宽；padding 12/10；item 高 36） ---- */
QListWidget#settingsCat {
    background: $cat_bg; border: none; border-right: 1px solid $cat_border;
    padding: $space_md $space_sm; outline: 0; color: $cat_fg;
}
QListWidget#settingsCat::item {
    height: 36px;                     /* METRICS["nav_item_h"] */
    padding: 0 10px; margin: 1px 0;
    border-radius: $radius_ctl;
    color: $cat_fg; font-size: $fs_body;
}
QListWidget#settingsCat::item:hover { background: $cat_hover; }
QListWidget#settingsCat::item:selected {
    background: $item_sel_bg; color: $item_sel_fg; font-weight: 700;
}
/* 选中左侧 3px 主色竖条：QSS 在 ::item 上不可靠 → _RailDelegate 自绘（§6.1） */
QWidget#navSepHost { background: $cat_bg; }
QFrame#navSep { background: $cat_border; border: none; max-height: 1px; }

/* ---- 顶部工具条（高 ≈58；底部 1px 线；搜索 320×34） ---- */
QFrame#settingsTop {
    background: $cat_bg; border: none; border-bottom: 1px solid $cat_border;
}
QLineEdit#settingsSearch {
    min-width: 320px; max-width: 320px; height: 34px;
    padding: 0 11px; background: $ctl_bg; border: 1px solid $ctl_border;
    border-radius: $radius_ctl; color: $ctl_fg; font-size: $fs_body;
}
QLineEdit#settingsSearch:focus { border-color: $ctl_focus; }
QLabel#btnSub { color: $chip_off_fg; font-size: $fs_tag; }

/* ---- 页面头（新增：大标题 + 描述 + 命中数右对齐） ---- */
QLabel#pageTitle { font-size: $fs_h1; font-weight: 800; color: $title_fg; }
QLabel#pageDesc  { font-size: $fs_body; color: $section_fg; }
QLabel#hitTotal  { font-size: $fs_body; color: $chip_off_fg; }
/* 领域描述仍用 #stripHint（离线验收按该 objectName 度量折行高度），
   视觉上按页头描述取 section_fg / 12.5px */
QWidget#settingsPage QLabel#stripHint[role="pageDesc"] {
    font-size: $fs_body; color: $section_fg;
}

/* ---- 卡片 / 分组（方案三 · 三1 基线：每组一张独立白卡，卡内零分隔线） ---- */
QFrame#card {
    background: $card_bg; border: 1px solid $card_border;
    border-radius: $radius_card;
}
/* 分组排布容器（#groupsHost）：只排布，不画边框 / 底色（卡片在每组里） */
QWidget#groupsHost { background: transparent; border: none; }
/* 每组一张独立白卡；组名在卡外上方（见 page_settings._group） */
QFrame#groupCard {
    background: $card_bg; border: 1px solid $card_border;
    border-radius: $radius_card;
}

/* ---- 标题层级（方案A）：组名 14/700；行名 12.5/600（作用域收在本页） ---- */
QWidget#settingsPage QLabel#groupTitle {
    font-size: 14px; font-weight: 700; color: $window_fg;
}
QWidget#settingsPage QLabel#setName {
    /* 左右各 1px 余量：CJK 墨迹盒可顶满 content rect，无余量时左缘/右缘会蹭边。
       纵向余量不靠 padding（sizeHint 会同步增大、content 区仍等于 height()），
       由 textfit.fit_text_heights 统一 setMinimumHeight(lineSpacing + 3) 兜底。 */
    font-size: 12.5px; font-weight: 600; color: $window_fg; padding: 0 1px;
}

/* ---- 行（无分隔线；hover = 整行圆角高亮带；风险行 = 左侧 3px danger 竖条） ---- */
QWidget#setRow { background: transparent; }
QWidget#setRow:hover { background: $accent_soft; border-radius: $radius_card; }
/* hover 高亮带严格到卡边：卡内左右内边距为 0、16px 由每行自己让出（见
   page_settings._row / _manual_row），行宿主因此占满整卡宽。圆角按行在卡内的
   位置区分：首/末行跟随卡片圆角，中间行严格直角（左/右到卡边）。rowPos 由
   page_settings._finalize_group_cards 标注——不能用 `pos`：QWidget 自带几何
   属性 pos（QPoint），动态属性会被 Qt 拒绝、选择器永远匹配不到。 */
QWidget#setRow[rowPos="first"]:hover { border-radius: $radius_card; }
QWidget#setRow[rowPos="mid"]:hover { border-radius: 0; }
QWidget#setRow[rowPos="last"]:hover { border-radius: $radius_card; }
/* 风险行：整行 danger 底 → 左侧 3px danger 竖条（§7 选定变体）。竖条圆角固定用
   $radius_tag（2px），不让 hover 的 $radius_card 把 3px 竖条弯成弧线 */
QWidget#setRow[risk="true"] {
    border-left: 3px solid $danger_fg; border-radius: $radius_tag;
}
QWidget#setRow[flash="true"] { background: $accent_soft; }
QLabel#rowNote { font-size: $fs_hint; color: $chip_off_fg; }
QLabel#unit    { font-size: $fs_section; color: $chip_off_fg; }
/* 实验性总开关关闭：整行置灰（名称 / 单位 / 行内备注），控件簇由 setEnabled 禁用 */
QWidget#setRow[off="true"] QLabel#setName { color: $chip_off_fg; }
QWidget#setRow[off="true"] QLabel#unit,
QWidget#setRow[off="true"] QLabel#rowNote { color: $chip_off_fg; }
QLabel#riskBadge {
    font-size: $fs_tag; font-weight: 700; color: $danger_fg; background: $danger_bg;
    border: 1px solid $danger_border; border-radius: $radius_tag; padding: 1px 7px;
}
/* 实验性门控行名旁的小标（#expBadge）：中性提示，不用 riskBadge 的红色。
   只在实验性总开关关闭时可见（显隐由 page_settings._apply_gates 统一控制）；
   不参与 [off="true"] 的置灰规则（那几条只作用 #setName / #unit / #rowNote），
   所以关闭态下仍清晰可读。 */
QLabel#expBadge {
    font-size: $fs_tag; font-weight: 700; color: $chip_off_fg;
    background: $cat_hover; border: 1px solid $ctl_border;
    border-radius: $radius_tag; padding: 1px 7px;
}
/* 「监听剪贴板」门控行名旁的小标（#clipBadge）：与 #expBadge 同一套中性 token
   （不新增颜色 / 圆角；入口显眼但仍是次要信息，不用 riskBadge 的红色）。
   只在剪贴板总开关关闭时可见（显隐由 page_settings._apply_clip_gate 统一控制）；
   同样不参与 [off="true"] 的置灰规则（那几条只作用 #setName / #unit / #rowNote），
   所以关闭态下仍清晰可读。 */
QLabel#clipBadge {
    font-size: $fs_tag; font-weight: 700; color: $chip_off_fg;
    background: $cat_hover; border: 1px solid $ctl_border;
    border-radius: $radius_tag; padding: 1px 7px;
}

/* ---- 控件尺寸（对齐设计稿；作用域限定本页，避免影响其它页面） ---- */
QWidget#settingsPage QSpinBox, QWidget#settingsPage QDoubleSpinBox {
    min-width: 96px; max-width: 96px; min-height: 28px; max-height: 28px;
    text-align: right; padding: 0 9px;
}
QWidget#settingsPage QPushButton {
    min-height: 28px; max-height: 28px; padding: 0 12px;
    border-radius: $radius_ctl; border: 1px solid $btn_border;
    background: $btn_bg; color: $btn_fg; font-size: $fs_body;
}
QWidget#settingsPage QPushButton:hover { background: $btn_hover; }
QWidget#settingsPage QPushButton#primary {
    background: $primary_bg; border-color: $primary_bg; color: $primary_fg;
    font-weight: 700;
}
QWidget#settingsPage QPushButton#primary:hover { background: $primary_hover; }
QWidget#settingsPage QPushButton#danger {
    min-height: 30px; max-height: 30px; padding: 0 16px; color: $danger_fg;
    background: $danger_bg; border: 1px solid $danger_border; font-weight: 700;
}
QWidget#settingsPage QPushButton#danger:hover { background: $danger_hover; }
QWidget#settingsPage QPushButton#ghost,
QWidget#settingsPage QPushButton#ghostSm {
    background: transparent; border: 1px solid transparent; color: $window_fg;
}
QWidget#settingsPage QPushButton#ghostSm {
    min-height: 22px; max-height: 22px; padding: 0 8px; font-size: $fs_section;
}
QWidget#settingsPage QPushButton#ghost:hover,
QWidget#settingsPage QPushButton#ghostSm:hover { background: $btn_hover; }
QWidget#settingsPage QPushButton#hitRow {
    min-height: 30px; max-height: 30px; padding: 0 10px;
    background: transparent; border: none; border-radius: $radius_ctl;
    text-align: left; color: $window_fg; font-size: $fs_body;
}
QWidget#settingsPage QPushButton#hitRow:hover { background: $accent_soft; }
QWidget#settingsPage QComboBox {
    min-width: 180px; min-height: 28px; max-height: 28px; padding: 0 8px;
    font-size: $fs_body;
}
QWidget#settingsPage QPlainTextEdit#settingsTextEdit {
    min-width: 280px; max-width: 280px; min-height: 58px; max-height: 58px;
    padding: 7px 9px; border: 1px solid $ctl_border; border-radius: $radius_ctl;
}
QWidget#settingsPage QPlainTextEdit#settingsTextEdit:focus { border-color: $ctl_focus; }
QWidget#settingsPage QLabel#roval {
    font-size: $fs_body; color: $chip_off_fg; background: $window_bg;
    border: 1px solid $ctl_border; border-radius: $radius_ctl; padding: 6px 11px;
}
QWidget#settingsPage QLabel#stripHint { color: $chip_off_fg; }

/* ---- 搜索命中 / 空状态（命中项可点击） ---- */
QFrame#hitCard {
    background: $card_bg; border: 1px solid $card_border; border-radius: $radius_card;
}
QLabel#emptyState {
    padding: 26px 14px; color: $chip_off_fg; font-size: $fs_body;
    background: $card_bg; border: 1px dashed $card_border; border-radius: $radius_card;
}

/* ---- 监听目录卡片（2 列 grid + 状态胶囊 + 虚线页脚） ---- */
QFrame#dirCard {
    background: $card_bg; border: 1px solid $card_border; border-radius: $radius_card;
}
/* 目录路径标签 objectName 仍是 sectionTitle（离线验收计数用），视觉走 [role=dirPath] */
QWidget#settingsPage QLabel#sectionTitle[role="dirPath"] {
    font-size: $fs_title; font-weight: 700; color: $window_fg;
}
QLabel#dirPath { font-size: $fs_title; font-weight: 700; color: $window_fg; }
QLabel#statusPill {
    font-size: $fs_tag; font-weight: 700; border-radius: $radius_tag; padding: 2px 9px;
}
QLabel#statusPill[on="true"]  { color: $success_fg; border: 1px solid $success_fg; }
QLabel#statusPill[off="true"] {
    color: $chip_off_fg; background: $window_bg; border: 1px solid $ctl_border;
}
QFrame#dirFoot {
    background: $window_bg; border: 1px dashed $card_border;
    border-radius: $radius_card;
}
QFrame#dirFieldRisk { background: $danger_bg; border-radius: $radius_card; }
/* chipState 独立规则，不再依赖 #dirChip 父级（§8 #10）；角标圆角用
   主题不变 token $radius_tag（角标不能随主题变形状） */
QLabel#chipState {
    font-size: $fs_tag; font-weight: 700; color: $chip_off_fg;
    border: 1px solid $ctl_border; border-radius: $radius_tag; padding: 1px 7px;
}
/* 胶囊内说明文字（说明性文案，不是状态角标；故无描边、无内边距、无圆角） */
QLabel#chipText { font-size: $fs_tag; color: $chip_off_fg; }

/* ---- 补充信息气泡（只留用户可见两段：标题 + 描述；风险项追加风险块） ----
   注意：#settingsBubble 是**半透明顶层窗**（WA_TranslucentBackground 隐含
   WA_NoSystemBackground），Qt 会因此**跳过 paintBackground()** —— 顶层窗 QSS
   的 background/border 恰好只在那里绘制，写了也不生效（真机缺陷：只剩文字、
   没有卡面）。卡面与边框改由 `_InfoBubble.paintEvent` **自绘**（见
   page_settings.py），圆角外的像素保持 alpha=0（真机不露黑角）。
   下方 #bubbleTitle/#bubbleDesc/#bubbleRisk 是**子控件**，不受该开关影响，
   仍照常走 QSS。 */
QLabel#bubbleTitle { font-size: $fs_title; font-weight: 800; color: $window_fg; }
QLabel#bubbleDesc  { font-size: $fs_body; color: $section_fg; }
QFrame#bubbleRisk {
    background: $danger_bg; border: 1px dashed $danger_border;
    border-radius: $radius_card;
}
QLabel#bubbleRiskTitle { font-size: $fs_tag; font-weight: 800; color: $danger_fg; }
QLabel#bubbleRiskBody  { font-size: $fs_section; color: $window_fg; }

/* ---- 恢复默认：自绘模态（QMessageBox#modalCard + 自建卡内容；见 page_settings） ---- */
QMessageBox { background: $card_bg; }
QMessageBox QLabel { color: $window_fg; font-size: $fs_body; }
QMessageBox#modalCard { background: $card_bg; }
QMessageBox#modalCard QFrame#modalHead { border: none; border-bottom: 1px solid $group_border; }
QMessageBox#modalCard QFrame#modalFoot { border: none; border-top: 1px solid $group_border; }
QMessageBox#modalCard QLabel#modalTitle { font-size: $fs_h2; font-weight: 800; color: $window_fg; }
QMessageBox#modalCard QPushButton#modalClose {
    background: transparent; border: none; border-radius: $radius_ctl; padding: 0;
}
QMessageBox#modalCard QPushButton#modalClose:hover { background: $cat_hover; }
QMessageBox#modalCard QFrame#warnBox {
    background: $danger_bg; border: 1px solid $danger_border; border-radius: $radius_card;
}
QMessageBox#modalCard QLabel#warnText { color: $danger_fg; font-size: $fs_body; }
QMessageBox#modalCard QRadioButton#scopeItem {
    border: 1px solid $ctl_border; border-radius: $radius_card;
    padding: 11px 12px; font-size: $fs_body; color: $window_fg;
    background: $card_bg;
}
QMessageBox#modalCard QRadioButton#scopeItem:hover { border-color: $ctl_focus; }
QMessageBox#modalCard QRadioButton#scopeItem:checked {
    border-color: $title_fg; background: $accent_soft;
}
QMessageBox#modalCard QLabel#scopeName { font-weight: 700; color: $window_fg; }
QMessageBox#modalCard QLabel#scopeSub { font-size: $fs_hint; color: $chip_off_fg; }
QMessageBox#modalCard QPushButton {
    min-height: 28px; padding: 0 12px; border-radius: $radius_ctl;
    border: 1px solid $btn_border; background: $btn_bg; color: $btn_fg;
    font-size: $fs_body;
}
QMessageBox#modalCard QPushButton:hover { background: $btn_hover; }
QMessageBox#modalCard QPushButton#primary {
    background: $primary_bg; border-color: $primary_bg; color: $primary_fg;
    font-weight: 700; min-height: 30px;
}
QMessageBox#modalCard QPushButton#primary:hover { background: $primary_hover; }

/* ---- 底部操作条 ---- */
QFrame#actionbar {
    background: $cat_bg; border: none; border-top: 1px solid $cat_border;
}
QLabel#notice { font-size: $fs_hint; color: $chip_off_fg; }

QGroupBox {
    border: 1px solid $group_border; border-radius: $radius_card;
    margin-top: 12px; padding: 10px 10px 8px 10px;
}
QGroupBox::title {
    subcontrol-origin: margin; left: 10px; padding: 0 4px; color: $group_title;
}
QStackedWidget { background: transparent; }

QMenu { background: $menu_bg; border: 1px solid $menu_border; padding: 4px; }
QMenu::item { padding: 6px 18px; border-radius: $radius_ctl; }
QMenu::item:selected { background: $menu_sel_bg; color: $menu_sel_fg; }
QMenu::separator { height: 1px; background: $menu_sep; margin: 4px 6px; }

/* QToolTip：圆角必须走 token；QTipLabel 顶层窗的半透明由
   `_ensure_combo_popup_fix` 的 polish 过滤器统一置位（圆角外真正透明，
   不再露不透明原生窗的底色/黑角）。圆角值与其它小气泡一致走 $radius_ctl。 */
QToolTip {
    background: $tip_bg; color: $tip_fg; border: 1px solid $tip_border;
    border-radius: $radius_ctl; padding: 4px;
}

/* 点击日志链接后的「已复制 / 复制失败」小气泡（§7：底 window_fg / 字 window_bg，
   12px、padding 9/16、圆角 4） */
QLabel#toastBubble {
    background: $window_fg; color: $window_bg;
    border-radius: $radius_ctl; padding: 9px 16px; font-size: $fs_body;
}

/* 滚动条：每个子控件都必须显式覆盖，否则非 100% DPI 下 Qt 会对未覆盖的
   子控件回退到原生 windowsvista 绘制（浅色主题下是一层白格花纹）。 */
QScrollBar:vertical {
    background: transparent; border: none; margin: 0; width: 11px;
}
QScrollBar::handle:vertical { background: $sb_handle; border-radius: 5px; min-height: 24px; }
QScrollBar::handle:vertical:hover { background: $sb_hover; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0; background: transparent; border: none;
}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QScrollBar:horizontal {
    background: transparent; border: none; margin: 0; height: 11px;
}
QScrollBar::handle:horizontal { background: $sb_handle; border-radius: 5px; min-width: 24px; }
QScrollBar::handle:horizontal:hover { background: $sb_hover; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    width: 0; background: transparent; border: none;
}
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal { background: transparent; }

/* =======================================================================
   M2 新组件：目录胶囊 / 标签页 / 分段 / 日志筛选 / 模式卡 / 任务表 /
   播报 / 需要处理 / 目录设置弹窗
   （动态属性选择器必须配合 widgets.repolish() 使用；状态灯是自绘控件，
     其颜色只由目录状态决定，不参与以下任何选中/激活规则）
   ======================================================================= */

/* ---- 目录胶囊条 ---- */
QWidget#dirStrip { background: transparent; border-bottom: 1px solid $card_border; }
QWidget#navTabs { background: transparent; border-bottom: 1px solid $card_border; }
QPushButton#dirChip {
    background: $ctl_bg; border: 1px solid $ctl_border; border-radius: 999px;
    color: $ctl_fg; padding: 0; font-size: 12.5px;
}
QPushButton#dirChip[selected="true"] {
    background: $item_sel_bg; color: $item_sel_fg; border: 1px solid $ctl_focus;
}
QPushButton#dirChip[selected="false"] {
    background: $ctl_bg; color: $ctl_fg; border: 1px solid $ctl_border;
}
QPushButton#dirChip:hover { background: $btn_hover; }
QPushButton#dirChip[selected="true"] QLabel { color: $item_sel_fg; }
QPushButton#dirChip[selected="false"] QLabel { color: $ctl_fg; }
QPushButton#dirChip QLabel#chipState { color: $chip_off_fg; font-size: 11.5px; }
QPushButton#dirChip QLabel#chipPath { font-family: Consolas, "Cascadia Mono", monospace; }
QPushButton#dirChip[add="true"] {
    background: $ctl_bg; border: 1px dashed $ctl_border; color: $chip_off_fg;
}
QPushButton#dirChip[add="true"] QLabel { color: $chip_off_fg; }
QProgressBar#chipProg {
    background: $prog_bg; border: none; border-radius: 2px;
    max-height: 4px; min-height: 4px;
}
QProgressBar#chipProg::chunk { background: $prog_chunk; border-radius: 2px; }
/* 说明文字（#stripHint）：字号 11px 的 CJK 墨迹几乎顶满 em 框，QLabel 折行
   高度按 fontMetrics().height()（11）算、绘制却按 lineSpacing()（13）排线，
   于是上下各被裁 1px；左缘也无余量。给左右各 1px padding（纵向 padding 无效：
   sizeHint 会同步增大、内容区仍等于 height()），纵向余量由 textfit.fit_text_heights
   （单行/多行统一，show / 主题切换后调用）按 fontMetrics().lineSpacing()+3 兜底。 */
QLabel#stripHint { color: $chip_off_fg; font-size: 11px; padding: 0 1px; }

/* ---- 顶部标签页（激活态用 2px 滑动下划线，禁止用背景块；
        下划线由 NavTabs 的 navIndicator 子控件绘制并做滑动动画） ---- */
QPushButton#navTab {
    background: transparent; border: none;
    border-radius: 0; padding: 0; color: $section_fg; font-size: 13px;
}
QPushButton#navTab:hover { background: transparent; color: $window_fg; }
QPushButton#navTab[active="true"] {
    color: $title_fg; font-weight: 600;
}
QPushButton#navTab[active="false"] {
    color: $section_fg;
}
QPushButton#navTab[active="true"] QLabel { color: $title_fg; font-weight: 600; }
QPushButton#navTab[active="false"] QLabel { color: $section_fg; }
QPushButton#navTab QLabel#navBadge {
    background: $cat_hover; color: $badge_fg; border: 1px solid $card_border;
    border-radius: 999px; padding: 1px 7px; font-size: 11px; font-weight: 600;
}
QWidget#navIndicator { background: $title_fg; border-radius: 1px; }

QFrame#segBox { background: $ctl_bg; border: 1px solid $ctl_border; border-radius: $radius_ctl; }
QPushButton#segItem {
    background: transparent; border: none; border-radius: 0;
    padding: 4px 11px; color: $section_fg; font-size: 12px;
}
QPushButton#segItem[active="false"]:hover { background: $btn_hover; }
QPushButton#segItem[active="true"] { color: $item_sel_fg; font-weight: 600; }
/* 滑动选中底块：由 SegControl 的 QPropertyAnimation 移动（切换时 320ms OutCubic
   滑过去，起步快、后段缓出，停稳零动画）。蓝底常色，danger 语气（失败项）红底。 */
QWidget#segIndicator { background: $item_sel_bg; border-radius: 2px; }
/* 语气：失败视图项（有失败数时由 SegControl.set_tone 标 danger） */
QPushButton#segItem[tone="danger"] { color: $danger_fg; }
QPushButton#segItem[tone="danger"][active="true"] {
    color: $danger_fg; font-weight: 600;
}
QWidget#segIndicator[tone="danger"] { background: $danger_bg; }

/* ---- 运行日志页：按路径筛选 chip（点击切换选中；与目录胶囊故意不同） ---- */
QFrame#logChip { background: transparent; border: 1px solid $card_border; border-radius: 999px; }
QFrame#logChip[active="true"] {
    border: 1px solid $ctl_focus; background: $accent_soft; color: $ctl_fg;
}
QFrame#logChip[active="false"] {
    background: transparent; border: 1px solid $card_border; color: $chip_off_fg;
}
QFrame#logChip[active="true"] QLabel { color: $ctl_fg; }
QFrame#logChip[active="false"] QLabel { color: $chip_off_fg; }

/* ---- 目录设置弹窗：监听模式 = 两张平铺卡（严禁 QComboBox） ---- */
QPushButton#modeCard {
    background: $ctl_bg; border: 1px solid $ctl_border; border-radius: $radius_card;
    padding: 0; text-align: left;
}
QPushButton#modeCard[checked="true"] { border: 1px solid $ctl_focus; background: $accent_soft; }
QPushButton#modeCard[checked="false"] { border: 1px solid $ctl_border; background: $ctl_bg; }
QPushButton#modeCard:hover { border: 1px solid $ctl_focus; }
QFrame#modeCheck { background: $ind_bg; border: 1px solid $ind_border; border-radius: 3px; }
QPushButton#modeCard[checked="true"] QFrame#modeCheck { background: $sel_bg; border: 1px solid $sel_bg; }
/* 降级态（如「按网盘清单」在实验性关闭时）：用禁用态底色/边框，一眼看出「现在
   只有表层能力」，但**仍可点选**（不 setEnabled(False)），语义由旁边那行提示说明。 */
QPushButton#modeCard[dim="true"] { background: $btn_dis_bg; border: 1px solid $btn_dis_border; }
QPushButton#modeCard[dim="true"] QLabel#modeTitle { color: $chip_off_fg; }
QLabel#modeTitle { font-size: 13px; font-weight: 600; color: $ctl_fg; }
QLabel#modeDesc { font-size: 11.5px; color: $chip_off_fg; }
QLabel#modeBadge {
    background: $accent_soft; color: $success_fg; border: 1px solid $card_border;
    border-radius: 999px; padding: 1px 7px; font-size: 11px; font-weight: 600;
}

/* ---- 任务表（QTableView + TaskModel；状态列胶囊由委托自绘） ---- */
QTableView#taskTable {
    background: $table_bg; border: 1px solid $table_border; border-radius: $radius_card;
    gridline-color: $table_grid; alternate-background-color: $table_alt;
    color: $window_fg; selection-background-color: $table_sel_bg;
    selection-color: $table_sel_fg; outline: none; font-size: 12.5px;
}
QTableView#taskTable::item { padding: 3px 6px; border-bottom: 1px solid $table_grid; }
QTableView#taskTable::item:selected {
    background: $table_sel_bg; color: $table_sel_fg;
}
QTableView#taskTable QHeaderView::section {
    background: $head_bg; color: $head_fg; font-weight: bold; font-size: 11.5px;
    border: none; border-bottom: 1px solid $head_border; padding: 7px 8px;
}
QPushButton#rowAct { background: transparent; border: none; padding: 0; }
QPushButton#rowAct:hover { background: $btn_hover; border-radius: $radius_ctl; }

/* ---- 底栏纵向播报（一次一句，禁止截断/横滚） ---- */
QLabel#tipRow { color: $ticker_fg; font-size: 11px; }

/* ---- 通用 ghost 按钮（行内小按钮 / 清除筛选） ---- */
QPushButton#ghost { background: transparent; border: 1px solid transparent; color: $window_fg; }
QPushButton#ghost:hover { background: $btn_hover; }
QPushButton#ghostSm {
    background: transparent; border: 1px solid transparent; color: $window_fg;
    padding: 1px 8px; font-size: 11.5px; min-height: 20px;
}
QPushButton#ghostSm:hover { background: $btn_hover; }

/* ---- 「需要处理」列表行：3px 竖条 + 纯文本（禁止胶囊包文字） ---- */
QFrame#needBar[urgency="err"] { background: $nbar_err; border: none; border-radius: 2px; }
QFrame#needBar[urgency="warn"] { background: $nbar_warn; border: none; border-radius: 2px; }
QFrame#needSep { background: $table_grid; border: none; }
QFrame#needSepLast { background: $card_border; border: none; }
QLabel#needTitle { font-size: 12px; color: $chip_off_fg; }
QLabel#needName { font-family: Consolas, "Cascadia Mono", monospace; font-size: 11px; color: $chip_off_fg; }
QLabel#needNote { font-size: 11px; color: $chip_off_fg; }
QLabel#needTs { font-size: 11px; color: $chip_off_fg; }
QLabel#needCount { font-weight: bold; color: $window_fg; }

/* ---- 目录设置弹窗 ---- */
QFrame#dlgHead { border-bottom: 1px solid $card_border; }
QLabel#dTitle { font-size: 15px; font-weight: 700; color: $window_fg; }
QLabel#dlgPath { font-family: Consolas, "Cascadia Mono", monospace; font-size: 12px; color: $chip_off_fg; }
QLabel#dlgState {
    background: $accent_soft; border: 1px solid $card_border; border-radius: 9px;
    padding: 1px 8px; font-size: 11px; font-weight: 600; color: $chip_off_fg;
}
QLabel#fLabel { font-size: 12px; color: $chip_off_fg; }
QLabel#dlgHint { font-size: 11.5px; color: $chip_off_fg; }
QFrame#dlgCurrent { background: $cat_hover; border: 1px solid $card_border; border-radius: $radius_card; }
QPushButton#iconBtn {
    background: transparent; border: 1px solid transparent; border-radius: $radius_ctl; padding: 0;
}
QPushButton#iconBtn:hover { background: $btn_hover; }
QPushButton#danger QLabel { color: $danger_fg; }
QFrame#dlgFoot { border-top: 1px solid $card_border; }
QProgressBar#thinProg {
    background: $prog_bg; border: none; border-radius: 2px;
    max-height: 4px; min-height: 4px;
}
QProgressBar#thinProg::chunk { background: $prog_chunk; border-radius: 2px; }
""")


# build_style 的渲染结果缓存：token 两套在运行期只读、恒定不变（没有任何代码
# 会改 _FLUENT / _DEVTOOL 的值），故同一主题名渲染出的 QSS 必然逐字相同，可安全
# 按主题名缓存——切主题时省掉每次重跑 ~550 行 Template.substitute。键与取值都是
# 字符串，绝不存放任何随运行期变化的状态。
_STYLE_CACHE = {}


def build_style(theme=DEFAULT_THEME):
    """按主题名渲染 QSS；未知主题回退 fluent（结果按主题名缓存）。"""
    key = str(theme or "").lower()
    cached = _STYLE_CACHE.get(key)
    if cached is not None:
        return cached
    tk = _TOKENS.get(key, _FLUENT)
    try:
        out = _QSS.substitute(**tk)
    except Exception:
        out = _QSS.substitute(**_FLUENT)
    _STYLE_CACHE[key] = out
    return out


# 兼容旧引用（app.py 等）：等价于浅色主题
STYLE = build_style(DEFAULT_THEME)


# ---------------------------------------------------------------------------
# 系统深浅色检测 / 偏好解析 / 应用
# ---------------------------------------------------------------------------
def detect_system_theme():
    """读注册表判断系统「应用」深浅色，返回 'fluent'(浅) / 'devtool'(深)。

    只读 HKCU，单次约 0.03ms，无 COM、无子进程、无依赖；任何异常回退浅色。
    AppsUseLightTheme: 1=浅色，0=深色。
    """
    try:
        import winreg
        with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
            v, _ = winreg.QueryValueEx(k, "AppsUseLightTheme")
        return "fluent" if int(v) else "devtool"
    except Exception:
        return DEFAULT_THEME


def resolve_theme(pref):
    """把配置偏好解析成具体主题：auto -> 跟随系统；fluent/devtool -> 强制。"""
    p = str(pref or "auto").strip().lower()
    if p in THEMES:
        return p
    return detect_system_theme()


def refresh_palette(theme):
    """把 PALETTE 就地更新为目标主题（保持对象标识与其 "trail" 子字典标识，
    这样其它模块 import 到的引用在切换主题后依然有效）。"""
    src = _PALETTES.get(str(theme or "").lower(), _PALETTES[DEFAULT_THEME])
    for k, v in src.items():
        if k == "trail":
            d = PALETTE.get("trail")
            if isinstance(d, dict):
                d.clear()
                d.update(v)
            else:
                PALETTE["trail"] = dict(v)
        else:
            PALETTE[k] = v
    return PALETTE


# 首套样式应用前捕获的「原生风格 / 调色板」，用于切回浅色时还原
_BASE = {"style": None, "palette": None}
# 当前已应用的主题（供上层判断是否需要切换）
_CURRENT = {"theme": DEFAULT_THEME}


def current_theme():
    """返回当前已应用的主题名。"""
    return _CURRENT["theme"]


def tokens(theme=None):
    """返回指定主题（默认当前主题）的 token 字典。

    只读用途：自绘控件（状态灯 / 胶囊 / 图标）需要按当前主题取 QSS token 的
    颜色值，而这些值不在 `PALETTE` 里。**不要修改返回的字典**。
    """
    return _TOKENS.get(str(theme or current_theme()).lower(), _FLUENT)


def _capture_base(app):
    if _BASE["style"] is None:
        try:
            _BASE["style"] = app.style().objectName()
        except Exception:
            _BASE["style"] = "windowsvista"
        try:
            _BASE["palette"] = app.palette()
        except Exception:
            _BASE["palette"] = None


# 运行时生成的主题图标对应的 QSS 片段缓存（见 _theme_extra_qss）。
# 键 = (theme, dpr 键)：同一主题在不同 devicePixelRatio 下的图标物理尺寸不同，
# 必须分别生成——DPI 变化后绝不能复用低 DPR 的旧图 / 旧 QSS。
_EXTRA_QSS = {}


def _device_pixel_ratio():
    """当前主屏 devicePixelRatio（1.25 / 1.5 / 1.75 等小数原样返回；取不到回退 1.0）。

    运行时图标按「逻辑尺寸 × dpr」的物理像素生成，而 QSS 的 width/height 仍写
    逻辑像素：Qt 的 QIcon::paint 恰好按「逻辑尺寸 × 屏幕 dpr」请求物理尺寸，
    两边一致时是 1:1 贴图，不会被放大重采样（放大重采样正是模糊/像素化的根源）。
    """
    try:
        from PyQt5.QtWidgets import QApplication
        screen = None
        app = QApplication.instance()
        if app is not None:
            screen = app.primaryScreen()
        if screen is None:
            from PyQt5.QtGui import QGuiApplication
            screen = QGuiApplication.primaryScreen()
        if screen is not None:
            dpr = float(screen.devicePixelRatio())
            if dpr > 0:
                return dpr
    except Exception:
        pass
    return 1.0


def _dpr_key(dpr):
    """把 devicePixelRatio 规范成文件名 / 缓存键片段：1 / 1.25 / 1.5 / 1.75 / 2。"""
    key = ("%.2f" % float(dpr)).rstrip("0").rstrip(".")
    return key or "1"


def _raster_px(logical, dpr):
    """逻辑像素 -> 物理像素（四舍五入，与 Qt 的 QSize*dpr 取整口径一致）。"""
    return max(1, int(float(logical) * float(dpr) + 0.5))


def _glyph_pixmap(logical_w, logical_h, dpr, draw):
    """在 round(逻辑尺寸 × dpr) 的物理画布上按 dpr 缩放画笔绘制矢量字形。

    画完 setDevicePixelRatio(dpr)，QSS 里 width/height 写逻辑值即可。
    """
    from PyQt5.QtCore import Qt
    from PyQt5.QtGui import QPainter, QPixmap

    pm = QPixmap(_raster_px(logical_w, dpr), _raster_px(logical_h, dpr))
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    try:
        p.setRenderHint(QPainter.Antialiasing, True)
        p.scale(dpr, dpr)
        draw(p)
    finally:
        p.end()
    pm.setDevicePixelRatio(dpr)
    return pm


def _theme_extra_qss(theme):
    """生成主题取色的图标并返回需要**运行时注入**的 QSS 片段（按主题缓存）。

    这里放两类「QSS 天然缺口」的补丁：

    1. 下拉箭头 —— 只要用 QSS 定制了 `QComboBox::drop-down`（本样式表为了扁平
       外观设了 `border: none; width: 22px`），Qt 就**不再自动绘制**
       `::down-arrow`（浅色 windowsvista / 深色 Fusion 都一样），组合框于是
       没有任何下拉箭头。而 QSS 的 `::down-arrow` 只认 `image:`（CSS 三角色块
       写法在子控件上不生效），故用 QPainter 画一个 V 形存成 PNG 再 `url()` 引回。

    2. 「已选中」的勾选框/单选圈 —— 用 QSS 补成**主题主色填充 + 白色对勾/圆点**，
       避免原生渲染在深色下调色板取色偏暗、选中态反而不如未选中醒目（未选中的
       描边由样式表补，选中态见下）。

    HiDPI（本函数的核心约束）：三张图标一律按当前主屏 devicePixelRatio 以
    **物理像素**生成——画布取 round(逻辑尺寸 × dpr)，画笔先 scale(dpr) 再画矢量。
    文件名带 DPR（如 check_fluent_1.25.png），QSS 的 width/height 仍是逻辑像素；
    Qt 的 QIcon::paint 会按「逻辑尺寸 × 屏幕 dpr」请求物理尺寸，与生成尺寸一致
    时 1:1 贴图。旧实现把 11x8 / 8x8 的小图塞进 15x15 逻辑框，在 125%~200% 下
    被 1.25~2 倍拉伸成灰糊；选中态现在把主色底 + 白色字形合成**同一张**图
    （QSS 只留 image，不留 border/background），圆角与字形不再分两路绘制。
    """
    dpr = _device_pixel_ratio()
    cache_key = (theme, _dpr_key(dpr))
    if cache_key in _EXTRA_QSS:
        return _EXTRA_QSS[cache_key]
    rule = ""
    try:
        from PyQt5.QtCore import QPoint, QPointF, QRectF, Qt
        from PyQt5.QtGui import (QColor, QPainter, QPainterPath, QPen, QPixmap,
                                 QPolygon)
        from .. import paths
        tk = _TOKENS.get(theme, _FLUENT)
        base = paths.CACHE_DIR
        base.mkdir(parents=True, exist_ok=True)

        def _save(pm, name):
            """存 PNG：文件名带 DPR，并把 DPR 写进 PNG 文本元数据。

            注意：Qt 5.15 的 PNG 读写**不保留** QPixmap.devicePixelRatio()
            （读回恒为 1.0，实测 dotsPerMeter 也只是默认 100dpi），所以 QSS
            侧只按物理尺寸取用；元数据供校验脚本自述其 DPR。
            """
            path = base / ("%s_%s_%s.png" % (name, theme, _dpr_key(dpr)))
            try:
                img = pm.toImage()
                img.setText("AutoUnpacker-DPR", _dpr_key(dpr))
                if img.save(str(path), "PNG"):
                    return str(path).replace("\\", "/")
            except Exception:
                pass
            return ""

        # --- 下拉箭头（V 形，取控件前景色）---
        def _draw_arrow(p):
            pen = QPen(QColor(tk["ctl_fg"]))
            pen.setWidthF(1.7)
            pen.setCapStyle(Qt.RoundCap)
            pen.setJoinStyle(Qt.RoundJoin)
            p.setPen(pen)
            p.drawPolyline(QPolygon([QPoint(2, 2), QPoint(6, 6), QPoint(10, 2)]))

        arrow_url = _save(_glyph_pixmap(12, 7, dpr, _draw_arrow), "combo_arrow")

        # --- 选中勾选框：主色圆角方块 + 白勾合成一张 15x15 逻辑图 ---
        # （旧实现把主色底/边留给 QSS、白勾另存 11x8 小图，两路绘制互相牵制，
        #   且小图在非 100% 缩放下被拉伸；合成后 QSS 只留 image 一条路径。）
        def _draw_check(p):
            pill = QPainterPath()
            pill.addRoundedRect(QRectF(0.0, 0.0, 15.0, 15.0), 3.0, 3.0)
            p.fillPath(pill, QColor(tk["sel_bg"]))
            pen = QPen(QColor("#ffffff"))
            pen.setWidthF(2.0)          # 2px 逻辑宽：在 100%/200% 下恰为整数物理像素
            pen.setCapStyle(Qt.RoundCap)
            pen.setJoinStyle(Qt.RoundJoin)
            p.setPen(pen)
            # 与旧 11x8 资产等墨迹位置（旧资产居中偏移 (2,3)）——只变清晰度，不变形
            p.drawPolyline(QPolygon([QPoint(3, 7), QPoint(6, 9), QPoint(12, 4)]))

        check_url = _save(_glyph_pixmap(15, 15, dpr, _draw_check), "check")

        # --- 选中单选圈：主色圆 + 白点（同样合成一张 15x15 逻辑图）---
        def _draw_dot(p):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(tk["sel_bg"]))
            p.drawEllipse(QPointF(7.5, 7.5), 7.5, 7.5)
            p.setBrush(QColor("#ffffff"))
            p.drawEllipse(QPointF(7.5, 7.5), 3.0, 3.0)   # 白点直径与旧 8x8 图一致（6 逻辑像素）

        dot_url = _save(_glyph_pixmap(15, 15, dpr, _draw_dot), "dot")

        if arrow_url:
            rule += ("QComboBox::down-arrow { image: url(\"%s\");"
                     " width: 12px; height: 7px; }\n" % arrow_url)
        if check_url:
            # padding 1px：未选中态是「15px 内容 + 1px 边框」（总盒 17x17），
            # 选中态用 1px padding 占住同样的盒模型——勾选切换时文本不会跳 2px。
            rule += ("QCheckBox::indicator:checked { image: url(\"%s\");"
                     " width: 15px; height: 15px; padding: 1px;"
                     " border: none; background: transparent; }\n" % check_url)
        if dot_url:
            rule += ("QRadioButton::indicator:checked { image: url(\"%s\");"
                     " width: 15px; height: 15px; padding: 1px;"
                     " border: none; background: transparent; }\n" % dot_url)
    except Exception:
        rule = ""
    _EXTRA_QSS[cache_key] = rule
    return rule


def _combo_dropdown_style(base_style):
    """把基础样式包一层，强制 `SH_ComboBox_Popup = 0`。

    QComboBox 弹出的「方向 / 动画 / 默认委托」都由这一个 style hint 决定
    （Qt qcombobox.cpp 对 SH_ComboBox_Popup 有三处判断）：
    - 为 0：下拉式——在组合框**下方**展开，且触发 150ms 滚动动画
      （浅色 windowsvista 就是这样，「向下有动画地展开」）；
    - 为 1：菜单式——相对**当前项**定位（可能向上弹），**无**动画
      （Fusion 默认如此，「向上瞬间出现」）。
    因此浅色/深色观感不一致。统一返回 0：让 Fusion 也走下拉式，方向与
    动画都对齐到浅色那套。（windowsvista 本就把该 hint 返回 0，无需包装。）
    """
    from PyQt5.QtWidgets import QProxyStyle, QStyle

    class _ComboDropdownStyle(QProxyStyle):
        def styleHint(self, hint, option=None, widget=None, returnData=None):
            if hint == QStyle.SH_ComboBox_Popup:
                return 0
            return super().styleHint(hint, option, widget, returnData)

    return _ComboDropdownStyle(base_style)


def _apply_dark_palette(app):
    """深色必备：Fusion + QPalette，否则原生绘制件（箭头/勾选/微调）残留浅色。"""
    from PyQt5.QtGui import QColor, QPalette
    from PyQt5.QtWidgets import QStyleFactory
    app.setStyle(_combo_dropdown_style(QStyleFactory.create("Fusion")))
    p = QPalette()
    p.setColor(QPalette.Window, QColor("#1e1e1e"))
    p.setColor(QPalette.WindowText, QColor("#cccccc"))
    p.setColor(QPalette.Base, QColor("#252526"))
    p.setColor(QPalette.AlternateBase, QColor("#2d2d30"))
    p.setColor(QPalette.Text, QColor("#cccccc"))
    p.setColor(QPalette.Button, QColor("#3a3d41"))
    p.setColor(QPalette.ButtonText, QColor("#cccccc"))
    p.setColor(QPalette.Highlight, QColor("#094771"))
    p.setColor(QPalette.HighlightedText, QColor("#ffffff"))
    p.setColor(QPalette.ToolTipBase, QColor("#252526"))
    p.setColor(QPalette.ToolTipText, QColor("#cccccc"))
    p.setColor(QPalette.Disabled, QPalette.Text, QColor("#6b6b6b"))
    p.setColor(QPalette.Disabled, QPalette.ButtonText, QColor("#6b6b6b"))
    # 边框/阴影色：Fusion 用 Mid/Dark/Light 画勾选框、单选圈、微调按钮的边框；
    # 不给亮色的话深色下这些「框」的边框≈底色，会看不见。
    p.setColor(QPalette.Light, QColor("#5a5a5a"))
    p.setColor(QPalette.Midlight, QColor("#4a4a4a"))
    p.setColor(QPalette.Mid, QColor("#6b6b6b"))
    p.setColor(QPalette.Dark, QColor("#8a8a8a"))
    p.setColor(QPalette.Shadow, QColor("#111111"))
    app.setPalette(p)


# 控件 polish 修复器的安装状态（保持引用，避免被 GC；只装一次）
_COMBO_FIX = {"installed": False, "filter": None}


def _ensure_combo_popup_fix(app):
    """应用级 polish 修复器（装一次，覆盖运行期新建的控件）：

    1) QComboBox 弹出列表行高塌成「一行字高」（三项挤不下、文字被裁）。
    根因——两套主题都把 `SH_ComboBox_Popup` 归一到 0（见
    `_combo_dropdown_style`），QComboBox 便使用默认委托 `QComboBoxDelegate`
    （继承自 `QItemDelegate`），而它**不认 QSS 的
    `QComboBox QAbstractItemView::item` 行高规则**，于是行高退回字高
    （约 13px）。浅色（windowsvista）一直如此；深色改用下拉式后亦然。
    做法——把弹出视图的委托统一换成 QStyledItemDelegate，让 QSS 行高
    规则生效。

    2) QTipLabel（QToolTip 的顶层窗）统一置 `WA_TranslucentBackground`。
    QToolTip 规则的圆角只把 QSS 画的背景/边框变圆角，而 QTipLabel 本身是
    **不透明**原生窗：圆角外的像素保持未绘制 → 真机上露出窗口底色（黑角）。
    polish 早于原生窗创建，在这里置半透明，圆角外才是真正透明（整只
    tooltip 呈现为一个干净圆角盒，见 `QToolTip` 规则）。

    两者都由事件过滤器在控件 polish / show 时惰性处理；重复安装自动跳过。
    """
    if _COMBO_FIX["installed"]:
        return
    try:
        from PyQt5.QtCore import QEvent, QObject, Qt
        from PyQt5.QtWidgets import QComboBox, QLabel, QStyledItemDelegate
    except Exception:
        return

    class _PolishFixer(QObject):
        def eventFilter(self, obj, ev):
            if ev.type() in (QEvent.Polish, QEvent.Show):
                if isinstance(obj, QComboBox):
                    try:
                        view = obj.view()
                        if view is not None and not isinstance(
                                view.itemDelegate(), QStyledItemDelegate):
                            view.setItemDelegate(QStyledItemDelegate(view))
                    except Exception:
                        pass
                elif (isinstance(obj, QLabel)
                      and obj.windowType() == Qt.ToolTip
                      and not obj.testAttribute(Qt.WA_TranslucentBackground)):
                    try:
                        obj.setAttribute(Qt.WA_TranslucentBackground, True)
                    except Exception:
                        pass
            return False

    fixer = _PolishFixer(app)
    app.installEventFilter(fixer)
    _COMBO_FIX["installed"] = True
    _COMBO_FIX["filter"] = fixer
    # 退出期防护（实测 0xC0000005）：解释器终结阶段 Qt 仍会向挂着的 app 级过滤器
    # 派发少量事件，此时 sip 已无法安全回调 Python 覆写，触发访问违例（控件树越大、
    # 运行期 setStyleSheet 后越容易命中）。atexit 先于解释器终结执行，在这里把
    # 过滤器摘掉：运行期修复完全不受影响，终结期不再有 Python 回调。
    try:
        import atexit

        atexit.register(lambda: _detach_combo_popup_fix(app))
    except Exception:
        pass


def _detach_combo_popup_fix(app):
    """退出期摘掉 app 级事件过滤器（幂等；Qt 侧失败一律忽略，绝不影响退出）。"""
    fixer = _COMBO_FIX.get("filter")
    if fixer is None:
        return
    _COMBO_FIX["filter"] = None
    try:
        app.removeEventFilter(fixer)
    except Exception:
        pass


def apply_theme(app, theme):
    """套用主题：更新 PALETTE + 样式表；（深色额外）Fusion + QPalette。返回实际主题。"""
    theme = str(theme or "").lower()
    if theme not in THEMES:
        theme = DEFAULT_THEME
    _capture_base(app)
    _ensure_combo_popup_fix(app)
    try:
        if theme == "devtool":
            _apply_dark_palette(app)
        else:
            from PyQt5.QtWidgets import QStyleFactory
            st = QStyleFactory.create(_BASE["style"] or "")
            if st is not None:
                app.setStyle(st)
            if _BASE["palette"] is not None:
                app.setPalette(_BASE["palette"])
    except Exception:
        pass
    refresh_palette(theme)
    try:
        qss = build_style(theme)
        extra = _theme_extra_qss(theme)   # 运行时图标补丁（箭头 / 选中勾点）
        if extra:
            qss = qss + "\n" + extra
        app.setStyleSheet(qss)
    except Exception:
        pass
    _CURRENT["theme"] = theme
    return theme
