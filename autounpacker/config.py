# -*- coding: utf-8 -*-
"""配置中心：默认值、净化、读取、原子保存、全局快捷键解析。

职责：- 维护 DEFAULT_CONFIG 全部配置项（通知/二维码/信任/实验性等开关）
- get_int()/get_bool()/get_str() 读配置的唯一强制转换口径（与 _sanitize_cfg 容错一致）
- _sanitize_cfg() 净化与迁移旧版配置（旧路径密码并入全局密码本、补默认值）
- load_config() 读取合并、损坏时备份回退默认；save_config() 原子写入
- parse_hotkey() 把 'Ctrl+Alt+W' 解析为 (mods, vk)，供全局快捷键注册
关键入口：get_int() / get_bool() / get_str() / bomb_options_from_cfg() /
          load_config() / save_config() / parse_hotkey() / _sanitize_cfg()
依赖：paths（配置文件路径）、utils._norm_path_for_cfg、
      extraction.formats.INCOMPLETE_DOWNLOAD_SUFFIXES（未完成下载后缀内置默认值，
      单一真源；formats 本身不反向依赖 config）
注意：保存必须走 save_config()（先写 .tmp 再 os.replace），半截 JSON 会导致下次启动整个配置被静默重置
"""
import json
import os
import time

from . import paths
from .extraction.formats import INCOMPLETE_DOWNLOAD_SUFFIXES
from .utils import _norm_path_for_cfg

# 源文件删除策略（每监听目录一项）。取值只在此处定义一处，新增取值（如未来的
# quarantine）只需往下面这张表加一条，合法值校验与回退映射会自动跟随。
#   auto       —— 默认：优先回收站，回收站不可用时永久删除（历史行为）
#   permanent  —— 回收站不可用时永久删除（用户已显式同意）
#   keep       —— 回收站不可用时保留源文件，绝不永久删除
#   quarantine —— 回收站不可用时移入监听目录内的隔离区 _已删除（可还原），绝不永久删除
# 表值 = 「回收站不可用时的回退」：True=永久删除 / False=保留源文件。
DELETE_POLICY_FALLBACK = {
    "auto": True,
    "permanent": True,
    "keep": False,
    "quarantine": False,
}
DELETE_POLICIES = tuple(DELETE_POLICY_FALLBACK)
DELETE_POLICY_DEFAULT = "auto"


def normalize_delete_policy(value):
    """把任意输入钳到合法删除策略；未知 / 空值一律回退 auto。"""
    v = str(value or "").strip().lower()
    return v if v in DELETE_POLICY_FALLBACK else DELETE_POLICY_DEFAULT


def delete_policy_permanent_fallback(policy):
    """删除策略 -> 回收站不可用时的回退：True=永久删除，False=保留源文件。"""
    return bool(DELETE_POLICY_FALLBACK.get(
        normalize_delete_policy(policy), True))


# 「复制网址去识别二维码」的默认黑名单：常见网盘 / 文件分享页（只挑常见的，不求穷尽）。
# 复制进剪贴板的网址会先被抓一次、判断是不是二维码图片；而网盘 / 文件分享链接指向的是
# **文件页（分享页）**，不会挂二维码。不预先拉黑的话，每粘一次这类链接都白摸一次对方的
# 服务器 —— 多一次无谓请求，还把本机 IP 暴露给站点的风控。所以默认写进「自动识别 · 黑名单」
# （设置页：复制网址去识别二维码时，遇到新网站 → 自动识别 · 黑名单）。
# 口径：
#   - 匹配走后缀（trust._host_matches）：条目既是它自己，也含其全部子域；
#   - 只影响 fetch（下载识别）用途，open（二维码解出的链接要不要打开）另有名单，互不影响；
#   - 门户站只写「文件页子域」（pan./drive./pan.xunlei. 等），绝不写 baidu.com 这类父域
#     —— 否则会连累同域的图片 CDN；
#   - 用户可在设置里自行增删；要放行某个域名时，加进该用途的白名单即可（白名单只在
#     用户黑名单之后判定，所以默认名单不会硬锁死任何域名）。
DEFAULT_FETCH_BLACKLIST = (
    "pan.baidu.com",      # 百度网盘（分享页 /s/…）
    "uc.cn",              # UC 网盘（含 drive./fast. 等全部子域）
    "aliyundrive.com",    # 阿里云盘
    "alipan.com",         # 阿里云盘（新域名）
    "pan.quark.cn",       # 夸克网盘
    "pan.xunlei.com",     # 迅雷云盘
    "115.com",            # 115 网盘
    "anxia.com",          # 115 网盘（新分享域）
    "123pan.com",         # 123 云盘
    "lanzou.com",         # 蓝奏云
    "lanzoux.com",        # 蓝奏云（常见镜像）
    "lanzoui.com",        # 蓝奏云（常见镜像）
    "lanzoup.com",        # 蓝奏云（常见镜像）
    "cloud.189.cn",       # 天翼云盘（电信）
    "caiyun.139.com",     # 和彩云 / 移动云盘
    "weiyun.com",         # 腾讯微云
    "jianguoyun.com",     # 坚果云
    "ctfile.com",         # 城通网盘
    "wenshushu.cn",       # 文叔叔
    "quqi.com",           # 曲奇云盘
)

DEFAULT_CONFIG = {
    "qr_enabled": True,
    "clipboard_enabled": True,   # 剪贴板监听总开关：关闭后本程序完全不读取剪贴板（拖入文件/图片不受影响）
    # 通知开关（2026-09-29 按「类型」归并）：15 个子开关合并为 3 个类型开关（+ 总开关）。
    # 归并只改「哪个键管哪条标题」，不改任何事件是否通知；旧键由 _sanitize_cfg
    # 以 OR 语义迁移后静默丢弃（任一为真即为真）。
    "notify_enabled": True,            # 通知总开关（关闭后不再弹任何提示，日志仍照记）
    "notify_success": False,           # 成功与完成提示（发现压缩包、解压/下载完成、识别二维码等）
    "notify_error": True,              # 报错提示（解压失败/出错、分享/网盘/网址失败、磁盘不足等）
    "notify_reminder": True,           # 必要提醒（解析中/超时、缺少提取码、未完成下载、待确认等）
    "qr_clipboard_action": "code",   # none=不处理 code=恢复最近非图片内容 url=写回二维码内容
    "qr_url_redirect": True,
    "promote_merge": True,           # 提升时同名文件夹无文件冲突则合并
    "output_time_now": True,         # 解压成功后把产物顶层时间戳校准为现在（避免旧日期在大目录里沉底）
    "qr_url_enabled": True,          # 复制 http(s) 网址时尝试访问并识别二维码图片
    "url_exclude_temp_password": True,  # 带 :// 的网址不记录为临时密码（xxxx.com 域名形式仍记录）
    "temp_password_filter": True,       # 临时密码智能过滤（默认开；只挡多行/句读/引号括号/路径/文件名/时间日期/域名/≥8分词/超长>128 等明显不是密码的文本）
    "temp_password_max": 50,            # 临时密码最多保留条数（超出丢最旧）
    "temp_password_ttl_hours": 24,      # 临时密码有效期（小时），超时自动清理
    "translation_move_enabled": True,   # 翻译 JSON 自动归位（<10MB 单 json 移入同名大文件夹）
    "log_colors_enabled": True,         # 运行日志按事件类型着色
    "hotkey_enabled": True,             # 全局快捷键唤起主界面
    "hotkey": "Alt+1",                  # 快捷键组合（空/无 表示禁用）
    "hotkey_share": "Alt+2",            # 「用客户端下载最近分享」全局快捷键（空=不设置）
    "hotkey_share_pick": "Alt+3",       # 「挑选文件下载最近分享」全局快捷键（空=不设置）
    "url_redirect_rules": [
        {"from": "example1.com", "to": "example2.com"},
    ],
    "sevenzip_check_done": False,   # 首次启动的 7-Zip 检测已完成（避免每次启动都检查/弹窗）
    # WinRAR 兜底（可选，绝不作为硬依赖）：7-Zip 打不开某些合法 Zip64/大偏移加密
    # ZIP 时，若本机有 WinRAR 则用它解（快）；没有则回退 Python zipfile（慢）。
    # winrar_path 为空 = 自动探测；显式指定可支持绿色版任意位置。
    "winrar_enabled": True,
    "winrar_path": "",
    "poll_interval": 2,
    "task_history_limit": 500,     # 任务历史保留条数（只清理终态任务，非终态永不删）
    # 未完成下载后缀（小写 + 前导点）：命中则暂不解压，等下载器改名后再处理。
    # 默认取 formats 内置表（.aria2/.!ut/.partial 等已含）；用户可在设置页增删。
    "incomplete_download_suffixes": list(INCOMPLETE_DOWNLOAD_SUFFIXES),
    "passwords": [],
    "auto_add_clipboard_password": False,
    "watch_paths": [
        {"path": "", "enabled": True, "output_dir": "",
         "delete_source": False, "delete_policy": DELETE_POLICY_DEFAULT},
    ],
    "close_action": "ask",   # 点右上角关闭时的行为：ask=每次询问 / tray=隐藏到托盘 / exit=关闭程序
    # 网址信任机制：按用途拆两套，各自独立的新域名默认行为 + 白/黑名单
    #   open  —— 二维码解出的链接「自动在浏览器打开」
    #   fetch —— 复制的网址「下载以识别是否二维码图片」
    # builtin_blacklist 两用途共享（内置敏感地址拦截）。
    "url_trust": {
        "builtin_blacklist": True,    # 内置类别黑名单（私网/回环/链路本地/元数据/保留地址）
        "open": {
            "new_domain_action": "ask",  # none=无操作 / ask=弹窗询问 / auto_whitelist=自动信任 / auto_blacklist=自动拒绝
            "whitelist": [],              # 信任域名（含全部子域），可覆盖内置黑名单类别
            "blacklist": [],              # 拒绝域名（含全部子域），最高优先级
        },
        "fetch": {
            "new_domain_action": "ask",  # 同上；两用途互不影响
            "whitelist": [],
            # 默认拉黑常见网盘 / 文件分享页（逐条理由见上方 DEFAULT_FETCH_BLACKLIST）；
            # 用户可增删，或加进白名单覆盖。
            "blacklist": list(DEFAULT_FETCH_BLACKLIST),
        },
    },
    "tls_skip_verify": False,   # 允许不验证 HTTPS 证书（默认关，开启有 MITM 风险）
    "experimental_enabled": False,  # 实验性功能总开关（默认关；开启后可只读探测百度任务库）
    "baidu_task_db": "",            # 实验性：BaiduYunGuanjia.db 路径（留空自动探测）
    "baidu_link_enabled": False,    # 实验性：百度网盘链路总门（Alt+2/Alt+3 与分组是否可用；默认关）
    "baidu_auto_invoke": False,     # 实验性：复制到分享链接后自动拉起客户端下载（默认关；需链路门开着）
    # 实验性：取 filelist 令牌的通道。直连被风控（errno=-20）时才升级到浏览器桥：
    #   "off"      = 只用直连（老行为）
    #   "headless" = 静默拉起独立 profile 的 Edge，在页面里重放请求（默认，无窗口）
    #   "visible"  = 同上但显示真窗口（指纹 100% 真，适合静默仍被拦时）
    "baidu_bridge_mode": "headless",
    # 实验性：优先用 IPv4 访问百度（默认开）。
    # 百度对 IPv6 出站的分享下载几乎必弹图形验证码（社区长期反馈；本机实测直连
    # 3/3 次走 240e: 段 v6，而 Edge 走 36.110.192.x 就没有验证码）。原先靠改 hosts
    # 强制 v4，但改 hosts 要管理员权限、重装即丢，不适合分发 —— 这里改为进程内做：
    # 只影响百度域名的解析（直连只取 A 记录；浏览器桥用 MAP 规则钉到 A 记录），
    # 其它网站、其它线程完全不受影响。
    "baidu_force_ipv4": True,
    "vcode_debug_notify": False,    # 实验性：验证码调试通知（每次识别都通知，含成功，观察成功率；默认关）
    # 实验性：客户端进程映像名（半角/全角逗号分隔；留空 = 使用内置默认 3 个）。
    # 百度更换客户端进程名后无需改代码，两个「客户端是否在运行」检测点共用
    # （解析与回退见 baidu/share.py 的 _effective_client_proc_names）。
    "baidu_client_proc_names": "BaiduNetdisk.exe,YunDetectService.exe,BaiduNetdiskHost.exe",
    # ---------- 实验性：UC 网盘网页端（fast.uc.cn）通路 ----------
    # 与百度链路完全独立：百度走客户端协议，UC 走内嵌浏览器 + 登录态。
    # 依赖可选组件 PyQtWebEngine；未安装时该通路自动降级为「不可用」，其余功能不受影响。
    "uc_web_enabled": False,        # 实验性：启用 UC 网页端下载通路（默认关）
    "uc_headless": False,           # 实验性：无头运行（不显示 UC 窗口，仅后台登录/接口/下载）
    "uc_phone": "",                 # 实验性：记住的 UC 登录手机号（仅本地明文，方便下次预填；可清空）
    "uc_downloader": "auto",        # 直链交接方式：auto=有 IDM 用 IDM 否则默认浏览器 / idm / browser / clipboard
    "uc_download_dir": "",          # IDM 保存目录（留空 = 用 IDM 默认目录）
    "share_gesture_wait_sec": 120,  # 分享手势等待「解析中链接」的秒数（超时取消，绝不回退旧链接；5~600）
    # pair_split_auto 已退场（2026-09-18）：「7z 验证通过即配对」已并入基础解压逻辑、
    # 强制开启；旧 config.json 里的该陈旧键会被 _sanitize_cfg 静默丢弃，不影响任何行为。
    "pair_split_enabled": True,     # 跨名分卷链配对唯一总闸（验证通过即改名为首卷系列；无 auto 开关）
    # ---------- 解压前安全检查（防 zip bomb）+ 磁盘空间守护（P1-14） ----------
    # 软告警只提示、不拦；硬拒绝则拒绝解压并提示。比例类规则的单位是
    # 「解压后体积 / 归档体积」的膨胀倍数；判定语义由解压链路解释，本处只存阈值。
    # 任一阈值 <= 0 = 关闭该条规则（0 为哨兵值，None/缺键仍回退各自默认）。
    "bomb_guard_enabled": True,     # 解压前安全检查（防 zip bomb）总开关
    "bomb_soft_ratio": 100,         # 软告警：解压后体积膨胀倍数上限（只提示，不拦；0=关闭）
    "bomb_soft_entries": 50000,     # 软告警：归档条目数上限（只提示，不拦；0=关闭）
    "bomb_hard_ratio": 200,         # 硬拒绝：膨胀倍数上限（需同时达到 bomb_hard_min_gb；0=关闭该规则）
    "bomb_hard_min_gb": 1.0,        # 硬拒绝：比例规则适用的最小解压后体积（GB；0=无最小体积门槛）
    "bomb_hard_size_gb": 0.0,       # 硬拒绝：解压后声明总体积的绝对上限（GB；0=不限制）
    "min_free_space_gb": 5.0,       # 目标盘剩余空间低于此值(GB)时暂停一切自动解压；0=关闭
    "ui_theme": "auto",             # 界面主题：auto=跟随系统深浅色 / fluent=浅色 / devtool=深色
    "ui_theme_cached": "",          # 上次实际应用的主题（自动维护：启动时零检测先出首屏用）
    "show_status_tips": False,      # 底栏滚动提示（使用提示条）；关掉不再轮播。原「幽灵键」转正
    # ---------- 精简界面（E 方案，2026-09-26：独立小窗，与完整界面互斥） ----------
    "ui_compact": False,            # 是否以精简界面启动 / 当前是否精简
    "compact_on_top": False,        # 精简小窗是否置顶（D6：默认关，置顶后始终浮在最前）
    "compact_geometry": "",         # 精简小窗 saveGeometry() 的 base64 串（位置+尺寸记忆；空=默认位置）
    "main_geometry": "",            # 主窗 saveGeometry() 的 base64 串（位置+尺寸+最大化记忆；空=默认尺寸）
    "settings_wizard_done": False,  # 设置向导已跳过/已完成；True 时设置页不再显示「设置向导」入口
    # 开机自启（静默：登录后隐藏到托盘启动，不弹主界面）。真源是 HKCU\...\Run
    # 注册表项；本键只是「期望状态」的缓存 + 首屏勾选回填（见 autostart.py）。
    "autostart_enabled": False,
}

# ---------- 开机自启注册表位置（纯 stdlib winreg；供 autostart.py 与设置页共用） ----------
AUTOSTART_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
AUTOSTART_VALUE_NAME = "AutoUnpacker"


# ---------- 配置取值访问器（全包唯一强制转换口径，与 _sanitize_cfg 容错一致） ----------
def get_int(cfg, key, default, lo=None, hi=None):
    """读整数配置：坏值（int() 抛异常，含 None / 坏字符串 / 列表）回退 default，
    再钳到 [lo, hi]（给定时；default 同样参与钳位）。

    容错与 _sanitize_cfg 的 poll_interval / temp_password_max /
    task_history_limit / share_gesture_wait_sec 分支完全一致：bool 是 int 的
    子类（True→1 / False→0），钳位用 min(hi)/max(lo) 两步，等价于
    max(lo, min(hi, v))。绝不抛异常。
    """
    try:
        v = int(cfg.get(key, default))
    except Exception:
        v = default
    if hi is not None:
        v = min(hi, v)
    if lo is not None:
        v = max(lo, v)
    return v


def get_bool(cfg, key, default):
    """读布尔配置：与 _sanitize_cfg 的 bool(cfg.get(key, default)) 口径完全
    一致——键缺失取 default；键存在时按 bool() 判定（None→False、非空字符串
    →True）。不额外加容错/回退策略（加 try 会改变异常行为）。"""
    return bool(cfg.get(key, default))


def get_str(cfg, key, default):
    """读字符串配置：与 _sanitize_cfg 的 str(cfg.get(key, default)) 口径完全
    一致——键缺失取 default；键存在时一律 str()（None→"None"）。不含 strip /
    合法性校验，那些属于各键的额外策略，由调用方按需自行处理。"""
    return str(cfg.get(key, default))


def baidu_link_on(cfg):
    """百度网盘链路门（**有效值**）：Alt+2/Alt+3 是否生效只看它。

    历史：2026-11-09 之前这个门就是 `baidu_auto_invoke`（同一个键既管链路又管
    "复制即下载"），2026-11-10 拆成两键后本函数负责兼容：
      - 有 `baidu_link_enabled` → 以它为准（运行期配置经 _sanitize_cfg 一定有）；
      - 没有这个键（旧配置 / 外部注入的快照 / 老测试桩）→ 回落到
        `baidu_auto_invoke`，保持"只带旧键也表示链路开着"的老语义。
    绝不抛异常；任何异常都当作"链路没开"（宁可不动作）。
    """
    try:
        if "baidu_link_enabled" in cfg:
            return bool(cfg.get("baidu_link_enabled"))
        return bool(cfg.get("baidu_auto_invoke", False))
    except Exception:
        return False


# 防 zip bomb 配置键（冻结契约的一部分：bomb_options_from_cfg 只抽这几项）。
_BOMB_CFG_KEYS = ("bomb_guard_enabled", "bomb_soft_ratio", "bomb_soft_entries",
                  "bomb_hard_ratio", "bomb_hard_min_gb", "bomb_hard_size_gb")


def bomb_options_from_cfg(cfg):
    """把防 zip bomb 配置归一后抽成解压链路 options 的冻结字典。

    先经 _sanitize_cfg 归一（缺失/畸形回退默认、负数钳到 0、bool 稳定），
    再取固定 7 键。max_size_ratio = float(bomb_soft_ratio)（软阈值 <= 0 即
    关闭该规则时取 0.0），与旧有提取选项同名，供后续波次直接 spread 进
    extraction options。键名与语义为冻结契约，不要改名/增删键。

    只为抽取这几个纯标量键而调用 _sanitize_cfg，故传入的是这几键的子字典，
    避免 _sanitize_cfg 对入参做就地规整而反过来改动调用方的 cfg。"""
    subset = {}
    if isinstance(cfg, dict):
        for k in _BOMB_CFG_KEYS:
            if k in cfg:
                subset[k] = cfg[k]
    c = _sanitize_cfg(subset)
    soft_ratio = c.get("bomb_soft_ratio", 100)
    return {
        "bomb_guard_enabled": bool(c.get("bomb_guard_enabled", True)),
        "bomb_soft_ratio": soft_ratio,
        "bomb_soft_entries": c.get("bomb_soft_entries", 50000),
        "bomb_hard_ratio": c.get("bomb_hard_ratio", 200),
        "bomb_hard_min_gb": c.get("bomb_hard_min_gb", 1.0),
        "bomb_hard_size_gb": c.get("bomb_hard_size_gb", 0.0),
        "max_size_ratio": float(soft_ratio) if soft_ratio > 0 else 0.0,
    }


def _sanitize_cfg(cfg):
    try:
        # 旧版本密码放在每个监听路径里，这里统一迁移到全局密码本
        global_passwords = list(cfg.get("passwords") or [])
        if not all(isinstance(p, str) for p in global_passwords):
            global_passwords = []
        paths = cfg.get("watch_paths")
        if not isinstance(paths, list):
            paths = []
        clean = []
        seen_paths = set()
        for p in paths:
            if not isinstance(p, dict):
                continue
            old_pw = str(p.get("passwords") or "").strip()
            if old_pw:
                for item in old_pw.replace("，", ",").split(","):
                    item = item.strip()
                    if item and item not in global_passwords:
                        global_passwords.append(item)
            path = str(p.get("path") or "").strip()
            norm = _norm_path_for_cfg(path)
            if not path or norm in seen_paths:
                continue
            seen_paths.add(norm)
            clean.append({
                "path": path,
                "enabled": bool(p.get("enabled", True)),
                "output_dir": str(p.get("output_dir") or ""),
                "delete_source": bool(p.get("delete_source", False)),
                # 回收站不可用时的源文件删除策略（未知值一律钳回 auto）
                "delete_policy": normalize_delete_policy(p.get("delete_policy")),
                # 监听模式：surface=只扫表层（原有，安全）
                #          baidu  =额外按百度网盘任务清单处理子目录里的压缩包/分卷
                "mode": ("baidu" if str(p.get("mode") or "").lower() == "baidu"
                         else "surface"),
            })
        cfg["watch_paths"] = clean
        cfg["passwords"] = global_passwords
        # 未完成下载后缀（列表值，与 whitelist/blacklist 同口径）：缺失/非列表
        # 回退内置默认；列表逐项规整为「小写 + 前导点」、去空去重（保留顺序）。
        _suffixes = cfg.get("incomplete_download_suffixes")
        if not isinstance(_suffixes, list):
            _suffixes = list(INCOMPLETE_DOWNLOAD_SUFFIXES)
        else:
            _clean_suffixes = []
            for _item in _suffixes:
                _s = str(_item or "").strip().lower()
                if not _s:
                    continue
                if not _s.startswith("."):
                    _s = "." + _s
                if _s not in _clean_suffixes:
                    _clean_suffixes.append(_s)
            _suffixes = _clean_suffixes
        cfg["incomplete_download_suffixes"] = _suffixes
        try:
            cfg["poll_interval"] = max(1, int(cfg.get("poll_interval", 2)))
        except Exception:
            cfg["poll_interval"] = 2
        cfg["qr_enabled"] = bool(cfg.get("qr_enabled", True))
        cfg["clipboard_enabled"] = bool(cfg.get("clipboard_enabled", True))
        cfg["notify_enabled"] = bool(cfg.get("notify_enabled", True))
        # 通知开关归并（2026-09-29）：按「类型」重组为 成功 / 报错 / 必要提醒 三类。
        # 归并只改「哪个键管哪条标题」，不改任何事件是否通知。OR 语义：某类只要
        # 有一个「来源旧键」存在，就按「任一为真即为真」取值；全部来源键都不存在
        # 时才读该类新键自身（缺键取默认），从而二次净化（旧键已丢）保持已迁移的
        # 值、天然幂等。注意 notify_success / notify_error 既是旧键名也是新键名：
        # 先把三类结果都算进局部变量（此刻 cfg 里仍是旧值），再统一写回新键，最后
        # pop 掉的旧键里**不含**这 3 个新键，故迁移值不会被误删。全程 bool()/in
        # 不抛异常。
        _success_sources = ("notify_success", "notify_archive", "notify_baidu_done",
                            "notify_trayed", "notify_already_running",
                            "notify_extract_ok")
        _error_sources = ("notify_error", "notify_failure", "notify_share_dead",
                          "notify_url_failed", "notify_extract_bad")
        _reminder_sources = ("notify_share", "notify_baidu_leftover",
                             "notify_baidu_dup", "notify_trust_pending",
                             "notify_watch", "notify_split", "notify_tray")

        def _or_bucket(sources, new_key, default):
            present = [bool(cfg.get(k)) for k in sources if k in cfg]
            return any(present) if present else bool(cfg.get(new_key, default))

        _v_success = _or_bucket(_success_sources, "notify_success", False)
        _v_error = _or_bucket(_error_sources, "notify_error", True)
        _v_reminder = _or_bucket(_reminder_sources, "notify_reminder", True)
        cfg["notify_success"] = _v_success
        cfg["notify_error"] = _v_error
        cfg["notify_reminder"] = _v_reminder
        # 16 个旧键（不含 3 个新键 notify_success / notify_error / notify_reminder）
        # 迁移完成后静默丢弃，确保旧键不再出现在任何配置输出里。
        for _k in ("notify_extract_ok", "notify_extract_bad", "notify_share",
                   "notify_watch", "notify_url_failed", "notify_tray",
                   "notify_share_dead", "notify_archive", "notify_failure",
                   "notify_trayed", "notify_already_running",
                   "notify_trust_pending", "notify_baidu_done",
                   "notify_baidu_leftover", "notify_baidu_dup", "notify_split"):
            cfg.pop(_k, None)
        # 拖拽行为（固定胶囊「拖拽行为」）：默认值与历史行为逐一对应——缺键时
        # 拖入文件的行为与旧版完全一致（总开关开 / 识别二维码 / 智能穿透 / 不删源）。
        cfg["drop_enabled"] = bool(cfg.get("drop_enabled", True))
        cfg["drop_qr_recognize"] = bool(cfg.get("drop_qr_recognize", True))
        cfg["drop_nested"] = bool(cfg.get("drop_nested", True))
        cfg["drop_delete_source"] = bool(cfg.get("drop_delete_source", False))
        # 幽灵键转正（2026-09-25 设置页 A 方案 D2-b）：main_window 一直在读
        # show_status_tips 控制底栏滚动提示，但此前 DEFAULT_CONFIG / 界面都没有它，
        # 实际恒为「显示」。现补默认值与真控件（「外观与快捷键 · 底栏滚动提示」）。
        cfg["show_status_tips"] = bool(cfg.get("show_status_tips", False))
        # 精简界面（E 方案，2026-09-26）：开关 / 置顶（D6 默认关）/ 位置尺寸记忆。
        # compact_geometry 是 saveGeometry() 的 base64 串：坏值回退空串，并限长
        # 4096 防脏数据（正常串约几百字节）。
        cfg["ui_compact"] = bool(cfg.get("ui_compact", False))
        cfg["compact_on_top"] = bool(cfg.get("compact_on_top", False))
        cfg["compact_geometry"] = str(cfg.get("compact_geometry") or "")[:4096]
        # 主窗几何记忆（2026-09-28）：与 compact_geometry 完全同口径——saveGeometry()
        # 的 base64 串；坏值（None/列表/超长）回退空串并限长 4096 防脏数据。
        cfg["main_geometry"] = str(cfg.get("main_geometry") or "")[:4096]
        # 设置向导「跳过后不再显示」的持久化状态（2026-09-25 D1-a）。
        cfg["settings_wizard_done"] = bool(cfg.get("settings_wizard_done", False))
        action = str(cfg.get("qr_clipboard_action", "code"))
        cfg["qr_clipboard_action"] = action if action in ("code", "url", "none") else "code"
        cfg["qr_url_redirect"] = bool(cfg.get("qr_url_redirect", True))
        cfg["promote_merge"] = bool(cfg.get("promote_merge", True))
        cfg["output_time_now"] = bool(cfg.get("output_time_now", True))
        cfg["qr_url_enabled"] = bool(cfg.get("qr_url_enabled", True))
        cfg["url_exclude_temp_password"] = bool(cfg.get("url_exclude_temp_password", True))
        cfg["temp_password_filter"] = bool(cfg.get("temp_password_filter", True))
        try:
            cfg["temp_password_max"] = max(1, min(100000, int(cfg.get("temp_password_max", 50))))
        except Exception:
            cfg["temp_password_max"] = 50
        try:
            cfg["temp_password_ttl_hours"] = max(
                1, min(24 * 365, int(cfg.get("temp_password_ttl_hours", 24))))
        except Exception:
            cfg["temp_password_ttl_hours"] = 24
        try:
            cfg["task_history_limit"] = max(
                1, min(100000, int(cfg.get("task_history_limit", 500))))
        except Exception:
            cfg["task_history_limit"] = 500
        cfg["translation_move_enabled"] = bool(cfg.get("translation_move_enabled", True))
        cfg["log_colors_enabled"] = bool(cfg.get("log_colors_enabled", True))
        cfg["hotkey_enabled"] = bool(cfg.get("hotkey_enabled", True))
        cfg["hotkey"] = str(cfg.get("hotkey", "Alt+1")).strip()
        cfg["hotkey_share"] = str(cfg.get("hotkey_share", "Alt+2")).strip()
        # 旧键 hotkey_share_code（已退场的手势）已废弃：丢弃旧键，避免残留。
        # 值的迁移在 load_config() 合并默认值**之前**完成（此处 cfg 已含默认的
        # hotkey_share_pick，无法再区分用户是否显式设置过新键）。
        cfg.pop("hotkey_share_code", None)
        cfg["hotkey_share_pick"] = str(cfg.get("hotkey_share_pick", "Alt+3")).strip()
        rules = []
        for r in cfg.get("url_redirect_rules") or []:
            if isinstance(r, dict) and r.get("from") and r.get("to"):
                rules.append({"from": str(r["from"]), "to": str(r["to"])})
        cfg["url_redirect_rules"] = rules
        cfg["auto_add_clipboard_password"] = bool(cfg.get("auto_add_clipboard_password", False))
        cfg["sevenzip_check_done"] = bool(cfg.get("sevenzip_check_done", False))
        cfg["winrar_enabled"] = bool(cfg.get("winrar_enabled", True))
        cfg["winrar_path"] = str(cfg.get("winrar_path", "") or "").strip()
        close_action = str(cfg.get("close_action", "ask")).strip()
        cfg["close_action"] = close_action if close_action in ("ask", "tray", "exit") else "ask"
        # 网址信任机制（按用途 open/fetch 拆两套：默认行为 + 白/黑名单）
        ut = cfg.get("url_trust")
        if not isinstance(ut, dict):
            ut = {}
        # 旧版扁平结构（浮动在顶层、无 open/fetch 子字典）→ 迁移到两个用途，
        # 行为不变；迁移后清理扁平键，确保只有 open/fetch 两处真源。
        legacy = {k: ut.get(k) for k in
                  ("new_domain_action", "whitelist", "blacklist") if k in ut}

        def _norm_trust_sub(sub, fallback):
            d = dict(sub) if isinstance(sub, dict) else {}
            fb = fallback if isinstance(fallback, dict) else {}
            # 安全默认 = ask（弹窗询问一次），绝不静默拒绝新公网域名
            na = str(d.get("new_domain_action", fb.get("new_domain_action", "ask")))
            d["new_domain_action"] = (
                na if na in ("none", "ask", "auto_whitelist", "auto_blacklist") else "ask")
            for k in ("whitelist", "blacklist"):
                v = d.get(k, fb.get(k))
                if not isinstance(v, list):
                    v = []
                d[k] = [str(x).strip().lower() for x in v if str(x).strip()]
            return d

        for _p in ("open", "fetch"):
            _fallback = legacy if not isinstance(ut.get(_p), dict) else None
            ut[_p] = _norm_trust_sub(ut.get(_p), _fallback)
        ut["builtin_blacklist"] = bool(ut.get("builtin_blacklist", True))
        for _k in ("new_domain_action", "whitelist", "blacklist"):
            ut.pop(_k, None)
        cfg["url_trust"] = ut
        cfg["tls_skip_verify"] = bool(cfg.get("tls_skip_verify", False))
        cfg["experimental_enabled"] = bool(cfg.get("experimental_enabled", False))
        cfg["baidu_task_db"] = str(cfg.get("baidu_task_db", "") or "").strip()
        # 「启用百度网盘链路」独立成门（2026-11-10）：此前它和「自动拉起」共用
        # baidu_auto_invoke —— 想用 Alt+2 就必须连"复制即下载"一起打开，用户升级后
        # 只想要手势、却被自动拉起。现在拆成两个键：
        #   baidu_link_enabled = 链路总门（Alt+2/Alt+3 是否生效）
        #   baidu_auto_invoke  = 复制链接后自动拉起下载（默认关，且要求链路门开着）
        # 迁移口径 A（用户 2026-11-10 定）：老配置没有新键时，按老的 auto_invoke 值
        # 继承"链路门"，同时把自动拉起降级为关 —— 绝不让人升级后被动下载。
        # 新键一旦存在就按实际值走，不再触发迁移（用户此后可自由勾回自动拉起）。
        if "baidu_link_enabled" not in cfg:
            _legacy_auto = bool(cfg.get("baidu_auto_invoke", False))
            cfg["baidu_link_enabled"] = _legacy_auto
            cfg["baidu_auto_invoke"] = False
        cfg["baidu_link_enabled"] = bool(cfg.get("baidu_link_enabled", False))
        cfg["baidu_auto_invoke"] = bool(cfg.get("baidu_auto_invoke", False))
        _bm = str(cfg.get("baidu_bridge_mode", "headless") or "headless").strip().lower()
        cfg["baidu_bridge_mode"] = _bm if _bm in ("off", "headless", "visible") else "headless"
        cfg["baidu_force_ipv4"] = bool(cfg.get("baidu_force_ipv4", True))
        cfg["vcode_debug_notify"] = bool(cfg.get("vcode_debug_notify", False))
        # 客户端进程名（逗号分隔字符串）：缺键/非字符串回退内置默认字符串；
        # **空串合法**（= 用内置默认，拆分与回退在 baidu/share.py），只去首尾
        # 空白、不在此拆分/规整，保证「改即存」的回读校验逐字一致。
        _cpn = cfg.get("baidu_client_proc_names")
        if not isinstance(_cpn, str):
            _cpn = str(DEFAULT_CONFIG["baidu_client_proc_names"])
        cfg["baidu_client_proc_names"] = _cpn.strip()
        # UC 网页端通路（实验性）：缺键/畸形一律回退默认，绝不抛。
        # 手机号只做「去空白 + 长度出息」，不校验格式（换号/国际号都能存）；
        # 交接方式与保存目录是自由字符串，非法值在 uc/handoff.py 里按 auto 处理。
        cfg["uc_web_enabled"] = bool(cfg.get("uc_web_enabled", False))
        cfg["uc_headless"] = bool(cfg.get("uc_headless", False))
        _uph = cfg.get("uc_phone")
        cfg["uc_phone"] = (_uph if isinstance(_uph, str) else "").strip()[:32]
        _udl = cfg.get("uc_downloader")
        _udl = (_udl if isinstance(_udl, str) else "").strip().lower()
        cfg["uc_downloader"] = _udl if _udl in ("auto", "idm", "browser", "clipboard") else "auto"
        _udd = cfg.get("uc_download_dir")
        cfg["uc_download_dir"] = (_udd if isinstance(_udd, str) else "").strip()
        # baidu_pick_before_download 已退场：丢弃陈旧键（与 pair_split_auto 同口径）。
        cfg.pop("baidu_pick_before_download", None)
        cfg["pair_split_enabled"] = bool(cfg.get("pair_split_enabled", True))
        # pair_split_auto 已退场：丢弃陈旧键，老配置里残留也不影响行为（无害）
        cfg.pop("pair_split_auto", None)
        try:
            cfg["share_gesture_wait_sec"] = max(
                5, min(600, int(cfg.get("share_gesture_wait_sec", 120))))
        except Exception:
            cfg["share_gesture_wait_sec"] = 120
        # 解压前安全检查（防 zip bomb）/ 磁盘空间守护（P1-14）：缺失或畸形一律回退
        # 默认（绝不抛）；比例与条目数钳到 >= 0，GB 阈值钳到 >= 0.0（0 = 关闭对应规则）。
        cfg["bomb_guard_enabled"] = bool(cfg.get("bomb_guard_enabled", True))
        try:
            cfg["bomb_soft_ratio"] = max(0, int(cfg.get("bomb_soft_ratio", 100)))
        except Exception:
            cfg["bomb_soft_ratio"] = 100
        try:
            cfg["bomb_soft_entries"] = max(
                0, int(cfg.get("bomb_soft_entries", 50000)))
        except Exception:
            cfg["bomb_soft_entries"] = 50000
        try:
            cfg["bomb_hard_ratio"] = max(0, int(cfg.get("bomb_hard_ratio", 200)))
        except Exception:
            cfg["bomb_hard_ratio"] = 200
        try:
            cfg["bomb_hard_min_gb"] = max(
                0.0, float(cfg.get("bomb_hard_min_gb", 1.0)))
        except Exception:
            cfg["bomb_hard_min_gb"] = 1.0
        try:
            cfg["bomb_hard_size_gb"] = max(
                0.0, float(cfg.get("bomb_hard_size_gb", 0.0)))
        except Exception:
            cfg["bomb_hard_size_gb"] = 0.0
        try:
            cfg["min_free_space_gb"] = max(
                0.0, float(cfg.get("min_free_space_gb", 5.0)))
        except Exception:
            cfg["min_free_space_gb"] = 5.0
        _ut = str(cfg.get("ui_theme", "auto") or "auto").strip().lower()
        cfg["ui_theme"] = _ut if _ut in ("auto", "fluent", "devtool") else "auto"
        _utc = str(cfg.get("ui_theme_cached", "") or "").strip().lower()
        cfg["ui_theme_cached"] = _utc if _utc in ("fluent", "devtool") else ""
        cfg["autostart_enabled"] = bool(cfg.get("autostart_enabled", False))
    except Exception:
        pass
    return cfg


def load_config():
    try:
        if paths.CONFIG_FILE.exists():
            data = json.loads(paths.CONFIG_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                # 一次性迁移：旧手势键 hotkey_share_code → 新挑选手势键。
                # 必须在合并默认值之前判断，否则默认值会让新键恒存在、
                # 无法区分用户是否显式设置过（见 _sanitize_cfg 对应注释）。
                if ("hotkey_share_code" in data
                        and "hotkey_share_pick" not in data):
                    data["hotkey_share_pick"] = data["hotkey_share_code"]
                # 一次性迁移（2026-11-10）：百度链路门与「复制链接后自动拉起下载」
                # 拆键。老配置只有 baidu_auto_invoke（它同时充当链路门与自动下载），
                # 口径 A：链路门继承老值、自动拉起降级为关 —— 绝不让人升级后被动
                # 下载。同样**必须在合并默认值之前**判断：DEFAULT_CONFIG 里已经有
                # baidu_link_enabled，合并后就永远分不清用户是否显式设过。
                if ("baidu_link_enabled" not in data
                        and "baidu_auto_invoke" in data):
                    data["baidu_link_enabled"] = bool(data["baidu_auto_invoke"])
                    data["baidu_auto_invoke"] = False
                merged = json.loads(json.dumps(DEFAULT_CONFIG))
                merged.update(data)
                return _sanitize_cfg(merged)
    except Exception:
        # 配置文件损坏（复制中断 / 写入中途被杀）：先把损坏文件备份下来，
        # 再回退默认配置，避免后续任何一次保存把"空配置"永久固化、
        # 用户原有配置无痕丢失。
        try:
            if paths.CONFIG_FILE.exists():
                bak = paths.CONFIG_FILE.with_name(
                    paths.CONFIG_FILE.name + ".corrupt" + time.strftime("%Y%m%d%H%M%S"))
                paths.CONFIG_FILE.replace(bak)
        except Exception:
            pass
    return _sanitize_cfg(json.loads(json.dumps(DEFAULT_CONFIG)))


# ---------- 全局快捷键（Win32 RegisterHotKey + WM_HOTKEY） ----------
HOTKEY_ID = 0x5354          # 自定义 id（WM_HOTKEY 的 wParam）
HOTKEY_ID_SHARE = 0x5355   # 「用客户端下载最近分享」的全局热键 id（第二个）
HOTKEY_ID_SHARE_PICK = 0x5356  # 「挑选文件下载最近分享」的全局热键 id（第三个）
WM_HOTKEY = 0x0312
MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN = 0x1, 0x2, 0x4, 0x8
MOD_NOREPEAT = 0x4000

_HK_MOD_NAMES = {"ctrl": MOD_CONTROL, "control": MOD_CONTROL, "alt": MOD_ALT,
                 "shift": MOD_SHIFT, "win": MOD_WIN, "meta": MOD_WIN,
                 "windows": MOD_WIN}
_HK_VK_BY_NAME = {  # 特殊键显示名 -> 虚拟键码
    "空格": 0x20, "space": 0x20, "tab": 0x09, "回车": 0x0D, "enter": 0x0D,
    "esc": 0x1B, "home": 0x24, "end": 0x23, "pgup": 0x21, "pgdn": 0x22,
    "insert": 0x2D, "delete": 0x2E, "←": 0x25, "↑": 0x26, "→": 0x27, "↓": 0x28,
}
_HK_NAME_BY_VK = {v: k for k, v in _HK_VK_BY_NAME.items()}


def parse_hotkey(combo):
    """'Ctrl+Alt+W' -> (mods, vk)。无法解析 / 缺少 Ctrl/Alt/Win 之一返回 None。"""
    if not combo:
        return None
    parts = [p.strip() for p in combo.split("+") if p.strip()]
    if not parts:
        return None
    mods = 0
    key = None
    for p in parts:
        m = _HK_MOD_NAMES.get(p.lower())
        if m is not None:
            mods |= m
        else:
            key = p
    if key is None:
        return None
    vk = None
    if len(key) == 1 and key.isalpha():
        vk = ord(key.upper())
    elif len(key) == 1 and key.isdigit():
        vk = ord(key)
    elif len(key) >= 2 and key[0] in "fF" and key[1:].isdigit():
        n = int(key[1:])
        if 1 <= n <= 24:
            vk = 0x70 + n - 1
    else:
        vk = _HK_VK_BY_NAME.get(key.lower())
    if vk is None:
        return None
    if not (mods & (MOD_CONTROL | MOD_ALT | MOD_WIN)):
        return None
    return mods, vk

def save_config(cfg):
    """原子写配置：先写临时文件再 os.replace，避免程序中途崩溃/被杀软
    扫描时留下半截损坏的 JSON（半截 JSON 会在下次启动把整个配置静默重置）。

    成功返回 True；失败仍吞异常（绝不抛）并返回 False，供调用方按需回报
    「保存失败」——既有调用方忽略返回值，故行为不变。"""
    try:
        data = json.dumps(cfg, ensure_ascii=False, indent=2)
        tmp = paths.CONFIG_FILE.with_name(paths.CONFIG_FILE.name + ".tmp")
        tmp.write_text(data, encoding="utf-8")
        os.replace(tmp, paths.CONFIG_FILE)
        return True
    except Exception:
        return False


