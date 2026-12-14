# -*- coding: utf-8 -*-
"""UC 提取码小窗的默认值：剪贴板最近复制的 4 位码（纯标准库，零 Qt 依赖）。

背景（2026-12-09 真机反馈）：旧实现把**密码本第一条**（`all_passwords()[0]`）
预填进「UC 提取码」小窗，于是永远显示 `0101`。密码本会随使用变化、且与当前
分享毫无关系，这种预填会误导用户。

现在的口径：只取剪贴板**最近一次单独复制**的 4 位字母/数字（与百度提取码同形），
在时限内才采用；取不到就留空，绝不拿密码本凑数。

契约：本模块所有函数**绝不抛异常**，失败一律按「没有默认值」处理。
"""
import re
import time

# 时效：与百度链路「最近提取码」同一口径（120 秒）。超过就不算「最近复制」，
# 避免把几分钟前另一条分享的码套到当前分享上。
CODE_HINT_TTL = 120.0

# 提取码形态：整条文本必须正好是 4 位字母/数字（不做子串匹配）。
_CODE_RE = re.compile(r"^[A-Za-z0-9]{4}$")


def looks_like_code(text):
    """整条文本是否正好是 4 位字母/数字。绝不抛异常。"""
    try:
        return bool(_CODE_RE.fullmatch(str(text or "").strip()))
    except Exception:
        return False


def pick_recent_code(entries, ttl=CODE_HINT_TTL, now=None):
    """从 `state.temp_password_entries()` 的 `[(ts, text)]` 里取最新的一条 4 位码。

    规则：
    - 整条文本必须正好是 4 位字母/数字（`looks_like_code`）；
    - 时间戳必须可解析，且 `0 <= now - ts <= ttl`；
    - 多条合格时取时间戳最大的一条；
    - 没有合格条目返回 `""`。

    `entries` 允许是 None / 畸形数据；任何异常都退化为 `""`。
    """
    try:
        if now is None:
            now = time.time()
        best_ts = None
        best = ""
        for ent in entries or []:
            try:
                ts = float(ent[0])
                text = ent[1]
            except Exception:
                continue
            code = str(text or "").strip()
            if not _CODE_RE.fullmatch(code):
                continue
            age = now - ts
            if age < 0 or age > ttl:
                continue
            if best_ts is None or ts > best_ts:
                best_ts, best = ts, code
        return best
    except Exception:
        return ""
