# -*- coding: utf-8 -*-
"""后处理与回收站委托（阶段6c 自 extract.py 纯搬移，函数体未做任何拆分）。

职责：输出时间戳校准（_set_created_time / stamp_output_now / _stamp_output_times）、
--move-to 与提升内容（promote_extracted_content）、删除源（delete_source）、
中间产物 staging（RAR 分卷规范化 / 假分卷改名 / 内嵌 ZIP 剥离）、空目录清理、
_recycle_paths 薄委托 deletion.engine（失败路径 permanent_fallback=False 绝不永久删除）。
依赖：..config（删除策略回退）、..deletion.engine（回收站实现）、formats（分卷判定）、
      engines（CREATE_NO_WINDOW）。
"""
import ctypes
import os
import re
import shutil
import subprocess
import time
import uuid
import zipfile
from pathlib import Path

from ..config import delete_policy_permanent_fallback
from ..deletion import engine as deletion_engine
from .engines import CREATE_NO_WINDOW
from .formats import (
    PART_RE, _part_info, _volume_base, _volume_final_name, _volume_number,
    find_renamed_final_volume, is_incomplete_download, is_volume_file,
    is_volume_name, normalize_volume_name, series_key, zip_eocd_layout)


def strip_embedded_zip(path, dest_dir):
    """把多段伪装文件内嵌的 ZIP 部分剥离成独立 zip 文件（7-Zip 对超大/越界偏移的
    内嵌 ZIP64 打不开，剥离后可正常处理，含 AES 加密）。失败返回 None。

    起点算法（**权威**，别再改回 min(header_offset)）：多段伪装文件 = 前导数据 +
    内嵌 ZIP。`ZipInfo.header_offset` 是**相对归档起点**的偏移（不含前导），而
    `min(header_offset)` 常落在前导区里的**伪 local header** 上 ⇒ 从它起切会**少切
    一截**头部，副本被 7-Zip 判 `Unavailable start of archive`（rc=2）而必然失败，
    于是白掉进「改用 Python zipfile 重试」的长尾（实测 1.79GB 包 CPU 空转 25 分钟）。
    正确起点由 EOCD 反推：`起点 = EOCD绝对位置 - (中央目录偏移 + 中央目录大小)`
    —— 中央目录偏移同样是相对归档起点的，两者相减即得归档在文件中的真实位置。

    ZIP64：经典 EOCD 的 cd_size/cd_off 是 0xFFFFFFFF 占位符（5GiB 级伪装包必现），
    按占位符算 `start = eocd_abs - 8.5GB` 必为负 ⇒ 返回 None ⇒ 整个包无法剥离。
    真实值改由 `formats.zip_eocd_layout` 统一解析（与漏检护栏共用一份逻辑），
    且 ZIP64 时起点基准取 `PK\\x06\\x06` 记录的位置（不是经典 EOCD）：两者差 76
    字节，用错基准会让副本前面多一截 junk、条目 header_offset 变负。
    """
    try:
        path = Path(path)
        layout = zip_eocd_layout(path)
        if not layout:
            return None
        anchor_abs, cd_size, cd_off, size = layout
        if size <= 22:
            return None
        # 权威起点：锚点绝对位置 − (中央目录偏移 + 中央目录大小)
        start = int(anchor_abs) - (int(cd_off) + int(cd_size))
        if start < 0 or start >= size:
            return None
        if size - start <= 0:
            return None
        dest_dir = Path(dest_dir)
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / f"poly_{path.stem[:20]}_{uuid.uuid4().hex[:6]}.zip"
        with open(path, "rb") as src, open(dest, "wb") as out:
            src.seek(start)
            remaining = size - start
            while remaining > 0:
                chunk = src.read(min(8 * 1024 * 1024, remaining))
                if not chunk:
                    break
                out.write(chunk)
                remaining -= len(chunk)
        if remaining > 0:
            # 重新组装中断的临时 zip 是失败中间产物：移入回收站，绝不永久删除
            _recycle_paths([dest], permanent_fallback=False)
            return None
        return dest
    except Exception:
        return None


def _stage_rar_volumes(source):
    """规范化 RAR 分卷命名：分卷组里只要有一个卷后缀非标准（如 .part1.除rar
    或 part3.删除rar 而其余是 .rar），7-Zip 就会按首卷命名去找兄弟卷而报
    Missing volume（例如找 MBM717.part3.rar 但实际是 .part3.删除rar）。

    把同基础名的所有分卷硬链接到源目录下的临时子目录，统一命名为
    .partN.rar 供 7-Zip 识别。返回 (规范后的首卷路径, 临时目录) 或 None。
    """
    source = Path(source)
    pinfo = _part_info(source.name)
    if not pinfo:
        return None
    base, num = pinfo
    if num != 1:
        return None  # 只从首卷进入
    vols = []
    try:
        for entry in source.parent.iterdir():
            if entry.is_file():
                pi = _part_info(entry.name)
                if pi and pi[0] == base:
                    vols.append((pi[1], entry))
    except OSError:
        return None
    if not vols:
        return None
    # 全套卷都是标准 .partN.rar 命名时无需处理（7-Zip 可直接识别为同套分卷）；
    # 任一卷非标准（如 .part1.除rar、part3.删除rar、feal.part01(2).rar 这类
    # 带括号/多余标记的命名）就整体规范化——否则 7-Zip 会按字面名去找
    # "feal.part01(3).rar" 这类不存在的兄弟卷而报 Missing volume。
    def _standard_name(n):
        return bool(PART_RE.match(n))
    if all(_standard_name(v.name) for _, v in vols):
        return None
    # 临时文件名用「去掉批次标记」的基础名（feal(1) → feal），交给 7-Zip
    # 的仍是干净的 .partN.rar 命名；集合标识 base 含标记仅用于分组。
    plain_base = re.sub(r"\.part\d+(?:\([^)]*\))?\.[^.]+$", "", source.name, flags=re.I)
    stage = source.parent / f".stage_{uuid.uuid4().hex[:6]}"
    try:
        stage.mkdir(exist_ok=True)
        for pn, entry in vols:
            dest = stage / f"{plain_base}.part{pn}.rar"
            try:
                os.link(str(entry), str(dest))
            except OSError:
                shutil.copy2(str(entry), str(dest))
        master = stage / f"{plain_base}.part1.rar"
        if not master.exists():
            raise OSError("staging master missing")
        return master, stage
    except Exception:
        # staging 构造失败：半成品临时目录移入回收站（绝不永久删除）
        _recycle_paths([stage], permanent_fallback=False)
        return None


def _stage_fake_volume(source, fmt):
    """假分卷名的完整压缩包：把文件硬链接/复制到临时子目录并改名为标准后缀。

    打包方把完整 zip 改名为 .z11/.111/.partN.rar 等分卷样式的后缀迷惑，
    7-Zip 会因后缀误判为 split 分卷而报 Missing volume。在临时目录把
    文件改名为对应格式的标准后缀（.zip/.rar/.7z）再交给 7-Zip 即可正常解压。
    返回 (规范后的路径, 临时目录) 或 None。"""
    source = Path(source)
    if not source.is_file():
        return None
    ext_map = {"zip": ".zip", "rar": ".rar", "7z": ".7z",
               "gz": ".gz", "bz2": ".bz2", "xz": ".xz", "tar": ".tar"}
    ext = ext_map.get((fmt or "").lower())
    if not ext:
        return None
    stage = source.parent / f".stage_{uuid.uuid4().hex[:6]}"
    try:
        stage.mkdir(exist_ok=True)
        dest = stage / (source.stem + ext)
        try:
            os.link(str(source), str(dest))  # 同卷硬链接，瞬时完成不占空间
        except OSError:
            shutil.copy2(str(source), str(dest))
        if not dest.exists():
            raise OSError("staging fake volume missing")
        return dest, stage
    except Exception:
        # staging 构造失败：半成品临时目录移入回收站（绝不永久删除）
        _recycle_paths([stage], permanent_fallback=False)
        return None


def _stage_final_volume_set(source):
    """split-zip 首卷：末卷被改名上传时，把整套分卷硬链接到源目录下的临时子目录，
    并按标准名（base.z01/.z02/… 或 base.001/.002/… + base.zip）统一命名，
    末卷用「改名兄弟」硬链接成标准末卷名 —— 7-Zip 因此能按真实格式解开整条链。

    零拷贝：只 `os.link`，同卷瞬时完成、不占额外空间；跨盘/硬链接失败一律返回
    None（**绝不退化成复制多 GB 文件**），源文件与分卷永远只读、绝不动原文件。
    仅当「标准末卷名缺失、但存在改名末卷（尾部含 zip EOCD）」时才装配。
    返回 (规范后的首卷路径, 临时目录) 或 None。绝不抛异常。
    """
    try:
        source = Path(source)
        first_name = source.name
        if not source.is_file():
            return None
        base = _volume_base(first_name)
        final_name = _volume_final_name(first_name)
        if not base or not final_name:
            return None
        if _volume_number(first_name) != 1:
            return None
        # 标准末卷名已在：无需装配，交既有流程
        if (source.parent / final_name).exists():
            return None
        renamed = find_renamed_final_volume(source)
        if renamed is None:
            return None
        # 命名模板：沿用首卷编号风格（.z01 → .zNN；.001 → .NNN）
        norm = normalize_volume_name(first_name)
        if re.search(r"\.z\d{2}$", norm, re.I):
            def _vname(n):
                return f"{base}.z{n:02d}"
        elif re.search(r"\.\d{3}$", norm):
            def _vname(n):
                return f"{base}.{n:03d}"
        else:
            return None
        # 收集同套编号分卷（含首卷），必须从 1 起连续；有缺口/下载中 → None
        vols = {}
        try:
            entries = list(source.parent.iterdir())
        except OSError:
            return None
        for e in entries:
            try:
                if e.name == first_name or not e.is_file():
                    continue
                if is_incomplete_download(e):
                    continue
                if not is_volume_file(first_name, e.name, source.stem):
                    continue
                n = _volume_number(e.name)
                if n is not None:
                    vols[n] = e
            except OSError:
                continue
        vols[1] = source
        maxn = max(vols)
        if set(vols) != set(range(1, maxn + 1)):
            return None     # 编号不连续：留给既有等待/重试逻辑
        stage = source.parent / f".stage_{uuid.uuid4().hex[:6]}"
        try:
            stage.mkdir(exist_ok=True)
            for n in range(1, maxn + 1):
                os.link(str(vols[n]), str(stage / _vname(n)))
            os.link(str(renamed), str(stage / final_name))
        except OSError:
            shutil.rmtree(stage, ignore_errors=True)
            return None
        master = stage / _vname(1)
        if not master.exists():
            shutil.rmtree(stage, ignore_errors=True)
            return None
        return master, stage
    except Exception:
        return None


def long_path(p):
    """返回 Windows 长路径形式（`\\\\?\\` 前缀），让 260 字符限制失效。

    Windows 的 MAX_PATH=260 是 API 层限制，**与注册表 LongPathsEnabled 无关**；
    `\\\\?\\` 是 NT 命名空间入口，任何现代 Windows 都支持（无需改注册表/重启）。
    真机 2026-12-03：PIXIV FANBOX 那套 rar 解出 2472 个文件，其中一个 txt 的
    目标路径 267 字符 → `shutil.move` 报 `[Errno 2] No such file or directory`，
    整包被判定「解压出错」（其实除这个 txt 外全解出来了）。

    - 已是 `\\\\?\\`：原样返回；
    - UNC（`\\\\\\\\server\\share`）：`\\\\?\\UNC\\server\\share...`；
    - 其它：`\\\\?\\` + 绝对路径（abspath 顺带规范化 `..`/分隔符）；
    - 非 Windows / 无法绝对化：原样返回（POSIX 无此限制）。"""
    s = str(p)
    if os.name != "nt" or s.startswith("\\\\?\\"):
        return s
    try:
        s = os.path.abspath(s)
    except (OSError, ValueError):
        return s
    if s.startswith("\\\\"):
        return "\\\\?\\UNC\\" + s[2:]
    return "\\\\?\\" + s


def walk_files(root):
    """长路径安全的递归文件枚举（MAX_PATH 不生效）。

    为什么需要：Path.rglob("*") 在**父目录本身没超长、但子路径超长**时，
    scandir 能列出条目，随后 p.is_file() 走的是裸路径 os.stat → 返回 False，
    文件被静默漏掉。真机 2026-12-07 16:29：输出目录 241 字符、里面两个 mp4 的
    路径 297 字符，rglob 数出 0 个文件 → 整包被判「未产出任何文件」→ 回退 +
    源文件保留（其实两个文件已经成功搬进去了）。
    这里改用 os.scandir(long_path(...))，用 DirEntry 句柄判断类型，并对每个
    子目录同样加前缀递归。返回的是普通（未加前缀）Path 列表，调用方按需再
    long_path 包裹；异常一律跳过，绝不抛。"""
    out = []
    stack = [str(root)]
    while stack:
        cur = stack.pop()
        try:
            it = os.scandir(long_path(cur))
        except (OSError, ValueError):
            continue
        try:
            for e in it:
                try:
                    if e.is_dir(follow_symlinks=False):
                        stack.append(str(e.path))
                    elif e.is_file(follow_symlinks=False):
                        out.append(Path(e.path))
                except OSError:
                    continue
        finally:
            try:
                it.close()
            except Exception:
                pass
    return out


def exists_long(p):
    """`Path.exists()` 的长路径安全版（超过 260 字符也能正确判断）。"""
    try:
        return os.path.exists(long_path(p))
    except (OSError, ValueError):
        return False


def unique_dest_path(dest):
    """返回不覆盖已有文件的落点路径：已存在时按 `name (1).ext` 递增找空位。

    与提升内容（promote_extracted_content）用的 name(N) 约定一致（文件带空格
    的形式，避免与目录提升的 name(N) 混淆）。已存在同名文件时绝不 shutil.move
    覆盖——用户放在输出目录里的同名文件必须原样保留。
    存在性判断走 `exists_long`：长路径下 `Path.exists()` 会误报 False，
    进而选到已被占用的名字（真机 PIXIV FANBOX：267 字符的目标路径）。"""
    dest = Path(dest)
    if not exists_long(dest):
        return dest
    parent, stem, suffix = dest.parent, dest.stem, dest.suffix
    i = 1
    while True:
        cand = parent / f"{stem} ({i}){suffix}"
        if not exists_long(cand):
            return cand
        i += 1


def is_clean_success(result):
    """结果是否为「干净的整体成功」：success 且无失败层/不完整/分卷缺卷标记，
    且（仅当结果显式携带产出清单时）产出非空。

    后处理（提升内容、删除源文件）与「完成」报告的唯一闸门：任何一层失败
    （引擎失败、打不开、错误跳过、CRC/大小不符）或分卷未到齐都不算成功。
    另加零产出防线：结果显式带 `extracted_files` 键且为空 = 本次什么都没产出，
    同样不算成功——否则共享输出目录里预存的旧文件会掩盖零产出，让「成功」
    闸门放行并误删源文件。无 `extracted_files` 键的裸结果（如手写
    {"success": True}）不据此判定，仍按原语义返回 True。"""
    if not result or not result.get("success"):
        return False
    if (result.get("incomplete")
            or result.get("failed_layers")
            or result.get("split_incomplete")):
        return False
    if "extracted_files" in result and not result.get("extracted_files"):
        return False
    return True


def build_post_actions(args, output_dir=None):
    actions = []
    if args.move_to:
        actions.append({"action_type": "move_to_dir", "target_dir": args.move_to})
    promote_to = getattr(args, "promote_to", None)
    # 拖放解压不指定 promote_to（不想把不同名的顶层文件夹抬到源文件旁），但
    # output_dir 本身按「源文件名去扩展名」命名；若包内顶层文件夹同名（X.zip 里
    # 是 X\...），默认会得到 X\X\... 的多余嵌套。promote_to_output_dir=True 时
    # 把提升目标设为 output_dir 本身 → promote_extracted_content 的 same_place
    # 分支只消同名多余嵌套，不同名/多条目保持原样（真机 2026-12-20 拖放复现）。
    if (not promote_to and output_dir is not None
            and getattr(args, "promote_to_output_dir", False)):
        promote_to = str(output_dir)
    # 删除前意图钩子（pre_hook(targets)，在真正回收/删除之前回调）：随动作下传，
    # 用于先落盘「正在删除…」，避免删除与结果记录之间的崩溃窗口丢失还原明细。
    pre_hook = getattr(args, "pre_hook", None)
    # 源文件删除策略：随动作下传，最终驱动回收站不可用时的回退（keep=保留源文件）。
    delete_policy = getattr(args, "delete_policy", None)
    # quarantine 策略的隔离区根（空串=按源文件所在目录补 _已删除）；其它策略为 None。
    quarantine_root = getattr(args, "quarantine_root", None)
    if promote_to:
        actions.append({"action_type": "promote_content",
                        "promote_to": promote_to,
                        "merge": bool(getattr(args, "promote_merge", False)),
                        "delete_source": bool(getattr(args, "delete_source", False)),
                        "delete_policy": delete_policy,
                        "quarantine_root": quarantine_root,
                        "delete_hook": getattr(args, "delete_hook", None),
                        "pre_hook": pre_hook})
    elif args.delete_source:
        actions.append({"action_type": "delete_source",
                        "delete_policy": delete_policy,
                        "quarantine_root": quarantine_root,
                        "delete_hook": getattr(args, "delete_hook", None),
                        "pre_hook": pre_hook})
    if args.run_script:
        actions.append({"action_type": "run_script",
                        "script_path": args.run_script,
                        "script_args": args.script_args or []})
    return actions


def apply_post_actions(result, source, output_dir, actions):
    if not is_clean_success(result):
        return
    for action in actions:
        try:
            if action["action_type"] == "move_to_dir":
                moved = move_result_dir(output_dir, action["target_dir"])
                result["extracted_files"] = moved
                result["logs"].append(f"已移动 {len(moved)} 个文件到 {action['target_dir']}")
            elif action["action_type"] == "delete_source":
                summary = delete_source(source, action.get("delete_hook"),
                              permanent_fallback=delete_policy_permanent_fallback(
                                  action.get("delete_policy")),
                              quarantine_root=action.get("quarantine_root"),
                              pre_hook=action.get("pre_hook"))
                if summary:
                    result["logs"].append(f"[后处理] {summary}")
            elif action["action_type"] == "promote_content":
                res = promote_extracted_content(
                    output_dir, action["promote_to"], source,
                    action.get("delete_hook"), merge=action.get("merge", False),
                    delete_src=action.get("delete_source", False),
                    permanent_fallback=delete_policy_permanent_fallback(
                        action.get("delete_policy")),
                    quarantine_root=action.get("quarantine_root"),
                    pre_hook=action.get("pre_hook"),
                    extra_targets=result.get("consumed_span_volumes"))
                result["logs"].append(f"[后处理] {res['note']}")
                if res["promoted"]:
                    result["promoted_dir"] = res["promoted"]
            elif action["action_type"] == "run_script":
                run_script(action["script_path"], action["script_args"],
                           source, output_dir, result)
        except Exception as e:
            result["logs"].append(f"[后处理] 失败: {e}")
            result["post_error"] = str(e)


def move_result_dir(output_dir, target_dir):
    target = Path(target_dir)
    os.makedirs(long_path(target), exist_ok=True)
    moved = []
    for src in output_dir.rglob("*"):
        rel = src.relative_to(output_dir)
        dest = target / rel
        try:
            if src.is_dir():
                os.makedirs(long_path(dest), exist_ok=True)
            elif src.is_file():
                os.makedirs(long_path(dest.parent), exist_ok=True)
                final = unique_dest_path(dest)
                shutil.move(long_path(src), long_path(final))
                moved.append(final)
        except OSError:
            # 单个文件搬不动（超长路径/被占用）不该拖垮整批：源仍在，下一轮可重试
            continue
    remove_empty_dirs(output_dir)
    return moved


def remove_empty_dirs(directory):
    directory = Path(directory)
    if not directory.exists():
        return
    try:
        with os.scandir(long_path(directory)) as it:
            children = [Path(e.path) for e in it if _dirent_is_dir(e)]
    except (OSError, ValueError):
        return   # 超长路径/无权限：这一层清不掉，交给下一轮或用户，绝不影响解压
    for child in children:
        remove_empty_dirs(child)
    try:
        directory.rmdir()
    except OSError:
        pass


def _dirent_is_dir(entry):
    try:
        return entry.is_dir(follow_symlinks=False)
    except OSError:
        return False


def _dir_has_files(directory):
    """目录树里是否还有文件：有返回 True。只读、短路；异常按「有文件」保守处理
    （保守=宁可把它当有内容的目录继续回收，也绝不原地删掉可能还有内容的目录）。"""
    try:
        return bool(walk_files(directory))
    except Exception:
        return True


def _set_created_time(path, ts):
    """把 Windows「创建时间」设为 ts；非 Windows 无此概念，直接视为成功。

    优先 pywin32（项目热键/托盘层已依赖，打包内已带）；不可用时退回 ctypes。
    打开目录句柄必须带 FILE_FLAG_BACKUP_SEMANTICS，否则 CreateFile 对目录失败。"""
    if os.name != "nt":
        return True
    ft = int((ts + 11644473600) * 10000000)   # 1601-01-01 起的 100ns 计数
    try:
        import pywintypes
        import win32con
        import win32file
    except ImportError:
        pywintypes = None
    if pywintypes is not None:
        handle = win32file.CreateFileW(
            str(path), win32con.GENERIC_WRITE,
            win32con.FILE_SHARE_READ | win32con.FILE_SHARE_WRITE
            | win32con.FILE_SHARE_DELETE,
            None, win32con.OPEN_EXISTING, win32con.FILE_FLAG_BACKUP_SEMANTICS, None)
        try:
            win32file.SetFileTime(handle, pywintypes.Time(ts), None, None)
        finally:
            win32file.CloseHandle(handle)
        return True
    from ctypes import wintypes
    kernel32 = ctypes.windll.kernel32
    kernel32.CreateFileW.restype = ctypes.c_void_p
    kernel32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD,
                                     wintypes.DWORD, ctypes.c_void_p,
                                     wintypes.DWORD, wintypes.DWORD,
                                     ctypes.c_void_p]
    kernel32.SetFileTime.argtypes = [ctypes.c_void_p,
                                     ctypes.POINTER(wintypes.FILETIME),
                                     ctypes.POINTER(wintypes.FILETIME),
                                     ctypes.POINTER(wintypes.FILETIME)]
    handle = kernel32.CreateFileW(str(path), 0x40000000, 0x1 | 0x2 | 0x4,
                                  None, 3, 0x02000000, None)
    if not handle or handle == ctypes.c_void_p(-1).value:
        return False
    try:
        created = wintypes.FILETIME(ft & 0xFFFFFFFF, (ft >> 32) & 0xFFFFFFFF)
        return bool(kernel32.SetFileTime(handle, ctypes.byref(created), None, None))
    finally:
        kernel32.CloseHandle(ctypes.c_void_p(handle))


def stamp_output_now(paths, retries=3, delay=0.35):
    """把产物顶层条目的 修改/访问/创建时间 校准为现在。

    7-Zip 解压目录时会还原归档里保存的目录时间戳（含创建时间），穿透/提升后的
    成品文件夹会带着压缩包里的旧日期，在大目录里按日期排序就沉到底部找不到。
    这里只校准传入的条目本身，不递归子文件；单个条目失败只记录问题、绝不抛出，
    不影响解压结果。

    **占用类错误（WinError 32/33）会短重试几次**：拖入多个属于同一套分卷的文件时，
    另一条流水线的 7-Zip 可能正好还占着这个文件（真机 2026-11-22 19:33:59：
    `Sayumi7.z02` 被另一个任务的解压进程占着 → 直接报「校准失败」）。纯占用不是
    真错误，稍等一下基本都能成功。返回 (已校准的路径列表, 失败描述列表)。"""
    now = time.time()
    stamped, problems = [], []
    for p in paths:
        p = Path(p)
        err = None
        for attempt in range(max(1, int(retries))):
            try:
                os.utime(long_path(p), (now, now))
                err = None
                break
            except OSError as e:
                err = e
                # 只对「被占用 / 共享冲突」重试；不存在、权限等一律立刻放弃
                if getattr(e, "winerror", None) not in (32, 33) and e.errno not in (13,):
                    break
                if attempt + 1 < max(1, int(retries)):
                    time.sleep(delay)
        if err is not None:
            problems.append(f"{p.name}: 被占用（{err}）")
            continue
        try:
            if not _set_created_time(long_path(p), now):
                problems.append(f"{p.name}: 创建时间未设置")
        except Exception as e:
            problems.append(f"{p.name}: {e}")
        stamped.append(p)
    return stamped, problems


def _final_output_targets(result, out_dir, pre_entries, args):
    """本次解压最终产物的顶层条目：提升成功=提升出的文件夹；--move-to 搬走内容时
    =目标目录里本次搬出的顶层条目；否则=输出目录里本次新建的顶层条目（用户
    预先放进输出目录的内容不动）。"""
    promoted = result.get("promoted_dir")
    if promoted:
        p = Path(promoted)
        return [p] if p.exists() else []
    moved_to = getattr(args, "move_to", None)
    if moved_to:
        target = Path(moved_to)
        seen, tops = set(), []
        for f in result.get("extracted_files") or []:
            try:
                rel = Path(f).relative_to(target)
            except (OSError, ValueError):
                continue
            if rel.parts and rel.parts[0] not in seen:
                seen.add(rel.parts[0])
                p = target / rel.parts[0]
                if p.exists():
                    tops.append(p)
        return tops
    try:
        return [p for p in Path(out_dir).iterdir() if p not in pre_entries]
    except OSError:
        return []


def _stamp_output_times(result, out_dir, pre_entries, args):
    """干净成功后按 output_time_now 开关校准最终产物顶层时间（失败只提示不抛错）。"""
    try:
        from .. import config as app_config
        if not bool(app_config.load_config().get("output_time_now", True)):
            return
    except Exception:
        pass
    targets = _final_output_targets(result, out_dir, pre_entries, args)
    if not targets:
        return
    stamped, problems = stamp_output_now(targets)
    if stamped:
        names = [p.name for p in stamped]
        shown = "、".join(names[:3]) + (f" 等 {len(names)} 项" if len(names) > 3 else "")
        msg = f"已将输出时间戳校准到现在（避免在大目录里被旧日期淹没）: {shown}"
        print(msg)
        result["logs"].append(msg)
    if problems:
        # 只是「时间戳没校准」这一装饰性动作没做全，不影响解压结果；用不吓人的
        # 措辞（旧文案说「失败」，日志会被判成 error 级，而实际文件内容完好）。
        warn = ("输出时间戳未校准（不影响解压；文件可能正被其他程序占用）: "
                + "; ".join(problems[:2]))
        print(warn)
        result["logs"].append(warn)


def _recycle_paths(paths, permanent_fallback=True, quarantine_root=None, quarantine_out=None):
    """把存在的路径移入回收站。

    permanent_fallback=True（默认，成功路径沿用）：回收站不可用时回退永久删除。
    permanent_fallback=False（解压失败路径专用）：回收站不可用时**保留原样**，
    绝不永久删除——满足「涉及解压失败的都不能走永久删除」。

    quarantine_root 非 None 时进入隔离模式：回收站不可用时把失败路径移入隔离区
    （trail.move_to_quarantine），移入项追加到 quarantine_out（调用方传入的 list），
    仍未能移走的路径作为 failed 返回且原样留在原位；**绝不永久删除**。空字符串表示
    按每个文件自身所在目录补 _已删除（无 output_dir 的兜底）。

    返回 (recycled, failed)：recycled=已移入回收站的路径；failed=回收站不可用时
    已永久删除的路径（True）或未能回收、保留在原地的路径（False）。不存在的忽略。"""
    return deletion_engine._recycle_paths(
        paths, permanent_fallback=permanent_fallback,
        quarantine_root=quarantine_root, quarantine_out=quarantine_out)


def _failed_outcome(failed):
    """把 failed 列表按「路径是否仍在磁盘上」分成 (永久删除数, 保留数)。

    failed 语义：回收站不可用、隔离区也未接管的残留；permanent_fallback=True 时
    可能已被永久删除，False 时一定原样保留。只按存在与否判定、不猜策略，供
    delete_source 汇总与 promote 备注共用。"""
    still = 0
    for p in failed:
        try:
            if Path(p).exists():
                still += 1
        except OSError:
            pass
    return len(failed) - still, still


def delete_source(source, hook=None, permanent_fallback=True, quarantine_root=None,
                  pre_hook=None):
    """删除源文件（含分卷）。

    优先移入回收站（可撤销）；回收站不可用时按 permanent_fallback 决策：
    True（默认，auto / permanent 策略）退化为永久删除；False（keep 策略）**保留
    原文件**，绝不永久删除；quarantine_root 非 None（quarantine 策略）时移入隔离区，
    同样绝不永久删除。
    pre_hook(targets) 在真正删除前回调（targets=本次将处理的路径）：删除动作先于
    结果记录落盘，崩溃窗口里「还原明细」会丢；先落盘「正在删除…」意图记录可兜底。
    hook(recycled, failed, quarantine_map) 在删除后回调：recycled=已移入回收站，
    failed=回收站不可用时的残留（是否已永久删除取决于 permanent_fallback），
    quarantine_map=已移入隔离区、可还原的文件地图（无则 None）。
    返回汇总串「源文件处理完成：移入回收站 x，隔离区 y，永久删除 z，保留 w」，
    供后处理日志展示本次源文件的真实去向；无目标时返回全 0 汇总串。
    """
    source = Path(source)
    targets = []
    if source.exists():
        targets.append(source)
    parent = source.parent
    if parent.exists():
        for entry in parent.iterdir():
            if entry.is_file() and is_volume_file(source.name, entry.name, source.stem):
                targets.append(entry)
        # 末卷被改名上传时（如 29.zip -> 29.tnt），上面的**名字**匹配收不到它——解压
        # 成功后它就成了孤儿：留在监听目录里被反复当独立压缩包重试（必失败、刷失败
        # 通知，真机 29.z01+29.z02+29.tnt）。按内容认出的改名末卷同属本次已消费的
        # 源分卷，一并回收；源文件永远只读，绝不改名/移动原文件（回收=移入回收站/隔离区）。
        try:
            renamed = find_renamed_final_volume(source)
        except Exception:
            renamed = None
        if renamed is not None and renamed not in targets:
            targets.append(renamed)
        # 「同系列分卷」第二道网：7-Zip / WinRAR 跟随分卷只看**磁盘上的名字**，
        # 因此解压时可能已经读了 `.part2` / `.part3` 这些卷，但 `is_volume_file`
        # 若因命名怪异（无扩展名的 `.partN`、脏字符等）认不出，就会把它们留成
        # 孤儿（真机 2026-11-18：part1 解完只回收了 part1，part2/part3 6GB 白占
        # 空间）。这里按「系列键」再兜一层：**同系列且本身是分卷名**的文件才算，
        # 普通同名压缩包（xxx.rar + xxx.7z）不在此列。
        try:
            src_key = series_key(source.name)
            if src_key:
                for entry in parent.iterdir():
                    if (entry in targets or not entry.is_file()
                            or not is_volume_name(entry.name)):
                        continue
                    if series_key(entry.name) == src_key:
                        targets.append(entry)
        except Exception:
            pass
    if not targets:
        if hook:
            hook([], [], None)
        print("没有需要删除的源文件")
        return "源文件处理完成：移入回收站 0，隔离区 0，永久删除 0，保留 0"

    qmap = []
    if pre_hook:
        pre_hook(targets)
    recycled, failed = _recycle_paths(
        targets, permanent_fallback=permanent_fallback,
        quarantine_root=quarantine_root, quarantine_out=qmap)
    if hook:
        hook(recycled, failed, qmap or None)
    # 按真实去向分句打印，避免在「永久删除 / 保留 / 隔离区」场景下误报「移入回收站」。
    # 隔离区条目已从 failed 中移除（见 engine._recycle_paths），故 total 不重复计数。
    removed, kept = _failed_outcome(failed)
    parts = []
    if recycled:
        parts.append(f"移入回收站 {len(recycled)} 个")
    if qmap:
        parts.append(f"移入隔离区 {len(qmap)} 个")
    if removed:
        parts.append(f"永久删除 {removed} 个")
    if kept:
        parts.append(f"保留 {kept} 个")
    total = len(recycled) + len(failed) + len(qmap)
    print(f"已处理源文件及分卷，共 {total} 个（{'、'.join(parts)}）")
    return (f"源文件处理完成：移入回收站 {len(recycled)}，隔离区 {len(qmap)}，"
            f"永久删除 {removed}，保留 {kept}")


def _dirs_conflict(src_dir, dest):
    """合并前检查两目录是否有冲突：相同相对路径的文件对（哪怕一个），
    或文件/目录同名混排。目录对目录不算冲突（可递归合并）。"""
    def _entries(d):
        out = {}
        for p in Path(d).rglob("*"):
            out[p.relative_to(d).as_posix().lower()] = p.is_dir()
        return out
    s, d_ = _entries(src_dir), _entries(dest)
    for rel, is_dir in s.items():
        if rel in d_:
            if is_dir and d_[rel]:
                continue  # 目录对目录，可递归合并
            return True    # 文件冲突 / 类型冲突
    return False


def _merge_dir(src, dst):
    """把 src 目录的内容并入 dst（目录递归合并，文件移动），src 会被清空。"""
    for entry in src.iterdir():
        target = dst / entry.name
        if entry.is_dir():
            os.makedirs(long_path(target), exist_ok=True)
            _merge_dir(entry, target)
        else:
            shutil.move(long_path(entry), long_path(target))


def _is_within(path, root):
    """path 是否落在 root 之内（含相等）。异常一律按「在内部」处理（保守：不回收）。"""
    try:
        p = Path(path).resolve()
        r = Path(root).resolve()
        return p == r or r in p.parents
    except Exception:
        return True


def _nest_note(collapsed, err):
    """提升备注里「同名多余嵌套」的附言。"""
    if collapsed:
        return f"（已消除同名多余嵌套 {collapsed} 层）"
    if err:
        return f"（同名嵌套消除中断: {err}）"
    return ""


def _collapse_same_name_nesting(output_dir, limit=32):
    """消除「完全同名的多余嵌套」：把 output_dir/<同名>/<同名>/… 的内容一层层搬上来。

    真机 2026-12-16：E:\\test\\341.5\\341.5\\…（源 341.5.mp4 解出的包内顶层也叫
    341.5）—— 提升阶段判成 same_place（提升目标 == 输出目录）就原样留着，结果
    多了一层永远没用的同名外壳。

    只动「唯一且同名」的目录：output_dir 顶层恰好只有 1 个文件夹、它和 output_dir
    **完全同名**（不分大小写）才把它的内容搬上来并删掉那层空壳；搬完若又是
    「唯一且同名」就继续（多层同名一并消，最多 limit 层）。某层除了这个同名
    里层之外还有别的东西就立刻停手（不冒险搬）。

    多层同名（a/a/a）时，里层的同名子目录名字和外壳一样 —— 直接把外壳内容往
    上搬会撞上「目标就是外壳自己」。所以每一层先把外壳改名成临时名（让出
    原路径），再把临时目录里的条目逐个搬到 output_dir，最后删掉临时目录。
    这样「外壳内容里有同名子目录」也能正常落位成 output_dir/<同名>/（只是少
    了一层外壳，而不是把里层合并进外壳）。

    返回 (消除层数, 错误或 None)；任何异常都不外抛。
    """
    target = Path(output_dir)
    try:
        key = os.path.normcase(target.name)
    except Exception:
        return 0, None
    if not key:
        return 0, None
    collapsed = 0
    err = None
    while collapsed < limit:
        try:
            entries = list(target.iterdir())
        except OSError as e:
            err = e
            break
        if len(entries) != 1:
            break
        inner = entries[0]
        try:
            if not inner.is_dir():
                break
        except OSError:
            break
        if os.path.normcase(inner.name) != key:
            break
        # 1) 外壳改名让出原路径（多层同名时里层子目录也叫这个名字）
        temp = None
        for _ in range(50):
            cand = target / (".aunest_" + uuid.uuid4().hex[:10])
            try:
                if not exists_long(cand):
                    temp = cand
                    break
            except Exception:
                temp = cand
                break
        if temp is None:
            err = "无法生成临时目录名"
            break
        try:
            os.rename(long_path(inner), long_path(temp))
        except OSError as e:
            err = e
            break
        # 2) 把临时目录里的条目逐个搬到 output_dir（同名子目录此时能落到原路径上）
        try:
            children = list(temp.iterdir())
        except OSError as e:
            err = e
            try:
                os.rename(long_path(temp), long_path(inner))
            except OSError:
                pass
            break
        moved_all = True
        for child in children:
            dest = target / child.name
            try:
                if exists_long(dest):
                    moved_all = False
                    err = err or OSError(f"目标已存在: {dest.name}")
                    break
                shutil.move(long_path(child), long_path(dest))
            except OSError as e:
                err = e
                moved_all = False
                break
        if not moved_all:
            # 搬了一半：空的临时目录收回去；还有残留就改名回原名（内容不丢）
            try:
                temp.rmdir()
            except OSError:
                try:
                    if not exists_long(inner):
                        os.rename(long_path(temp), long_path(inner))
                except OSError:
                    pass
            break
        # 3) 删掉临时空壳
        try:
            temp.rmdir()
        except OSError as e:
            err = e
            break
        collapsed += 1
    return collapsed, err


def promote_extracted_content(output_dir, promote_to, source, hook=None, merge=False,
                              delete_src=False, permanent_fallback=True,
                              quarantine_root=None, pre_hook=None, extra_targets=None):
    """解压后处理：输出目录顶层只有 1 个文件夹时，把该文件夹提升到指定地区。

    delete_src=True 时，随后把源文件（含分卷）与输出目录移入回收站并回调 hook 标记
    删除回溯；回收站不可用时按 permanent_fallback 决策（True=永久删除，
    False=保留源文件，见 delete_source）；quarantine_root 非 None（quarantine 策略）
    时移入隔离区，绝不永久删除。delete_src=False（默认，数据安全优先）时
    只做提升，绝不回收源文件/分卷，仅原地清理提升后空掉的输出目录。
    extra_targets：额外可回收的「中间文件」（跨卷归拢借走的原始分卷，可能位于
    上一个任务的输出目录）。只在 delete_src=True 且提升成功时参与回收；落在输出
    目录/提升目标内、或与源文件重复的路径一律跳过；回收后其所在空目录原地清理。
    pre_hook(targets) 与 delete_source 同义：真正删除前回调，先落盘删除意图。
    条件不满足（0 个或多于 1 个顶层文件夹）时：delete_src=True 退化为仅删除源文件，
    delete_src=False 则原样保留源文件。
    merge=True 且目标同名文件夹无文件冲突时，直接并入（不建 (N) 文件夹）；
    有同名文件冲突时仍按原逻辑重命名为 name(N)。
    """
    output_dir = Path(output_dir)
    promote_to = Path(promote_to)
    try:
        entries = list(output_dir.iterdir())
    except OSError as e:
        return {"promoted": None, "recycled": [], "hook_called": False,
                "note": f"提升失败: {e}"}
    top_dirs = [p for p in entries if p.is_dir()]
    top_files = [p for p in entries if p.is_file()]

    # 只有顶层「恰好 1 个文件夹、且没有顶层文件」时才适合提升该文件夹；
    # 否则（顶层文件 + 空文件夹并存，如压缩包里有个空目录）提升会搬错内容，
    # 把真实文件随输出目录一起回收。
    if len(top_dirs) != 1 or top_files:
        if not delete_src:
            return {"promoted": None, "recycled": [], "hook_called": False,
                    "note": "顶层文件夹数≠1 或存在顶层文件，未提升，保留源文件"}
        delete_source(source, hook, permanent_fallback=permanent_fallback,
                      quarantine_root=quarantine_root, pre_hook=pre_hook)
        return {"promoted": None, "recycled": [], "hook_called": True,
                "note": "顶层文件夹数≠1 或存在顶层文件，未提升，仅删除源文件"}

    src_dir = top_dirs[0]
    try:
        # 提升目标若与输出目录是同一位置（如 xx.mp4 内层文件夹也叫 xx，
        # output_dir 与 dest 指向同一目录），说明内容已到位，
        # 视为 same_place：不移动、不回收 output_dir（否则连内容一起回收）。
        same_place = (promote_to.resolve() == output_dir.resolve()
                      or (promote_to / src_dir.name).resolve() == output_dir.resolve())
    except OSError:
        same_place = False

    promoted = None
    collapsed_nest, nest_err = 0, None
    pre_recycled, pre_failed = [], []
    qmap = []            # 本函数累计的隔离区地图（pre + 主回收两段）
    occupies_source = False
    empty_intermediate = False   # 输出目录已空：原地清理而非回收（见下方 targets 构造）
    if not same_place:
        promote_to.mkdir(parents=True, exist_ok=True)
        dest = promote_to / src_dir.name
        # 目标名被「本次即将回收的源文件/其分卷」占用：典型为无扩展名压缩包与其
        # 内层同名文件夹撞名（源文件 D:\下载\2022 与内层文件夹 2022）。此时既不能
        # 合并进去、也不能直接 move 覆盖；先回收占位文件让出位置，提升后才能用回
        # 原名（否则会退化成 2022(1)）。
        if dest.is_file() and source.exists():
            try:
                occupies_source = os.path.samefile(dest, source)
            except OSError:
                occupies_source = False
            if not occupies_source and is_volume_name(source.name):
                occupies_source = is_volume_file(source.name, dest.name, source.stem)
        if occupies_source and delete_src:
            pre_recycled, pre_failed = _recycle_paths(
                [dest], permanent_fallback=permanent_fallback,
                quarantine_root=quarantine_root, quarantine_out=qmap)

        if dest.is_dir() and merge and not _dirs_conflict(src_dir, dest):
            # 目标同名文件夹存在但无文件冲突：直接并入，不建 (N)
            _merge_dir(src_dir, dest)
            try:
                src_dir.rmdir()
            except OSError:
                pass
            promoted = str(dest)
        else:
            if dest.exists():
                # 有同名文件冲突（哪怕一个）或未开启合并：重命名为 name(N)
                i = 1
                while (promote_to / f"{src_dir.name}({i})").exists():
                    i += 1
                dest = promote_to / f"{src_dir.name}({i})"
            try:
                shutil.move(long_path(src_dir), long_path(dest))
                promoted = str(dest)
            except OSError as e:
                if hook:
                    hook(pre_recycled, pre_failed, qmap or None)
                return {"promoted": None, "recycled": pre_recycled,
                        "hook_called": bool(pre_recycled or pre_failed),
                        "note": f"提升失败: {e}"}
    else:
        promoted = str(src_dir)
        # 「完全同名的多余嵌套」：输出目录顶层唯一文件夹与输出目录完全同名
        # （如 ...\\341.5\\341.5）→ 它就是个多余的外壳，把内容一层层搬上来、
        # 删掉里层空壳（多层同名一并消）。不同名 / 不止一个条目则保持原样。
        try:
            _same_name_nest = (os.path.normcase(src_dir.name)
                               == os.path.normcase(output_dir.name))
        except Exception:
            _same_name_nest = False
        if _same_name_nest:
            collapsed_nest, nest_err = _collapse_same_name_nesting(output_dir)
            if collapsed_nest:
                promoted = str(output_dir)

    # delete_source=False：只完成内容提升，绝不回收源文件与分卷；提升后已空掉的
    # 输出目录用原地清理（空目录）而非回收，确保源数据一定留在原位。
    if not delete_src:
        if not same_place:
            remove_empty_dirs(output_dir)
        return {"promoted": promoted, "recycled": list(pre_recycled),
                "hook_called": False,
                "note": (f"已提升 {Path(promoted).name}，保留源文件与分卷"
                         + _nest_note(collapsed_nest, nest_err))}

    # 源文件路径已被提升后的文件夹复用（occupies_source）时，该路径此刻是成品
    # 目录，不能再当源文件回收（否则会把刚提升出来的内容一起删掉）。
    reused = {str(source)} if occupies_source else set()
    targets = []
    if source.exists() and str(source) not in reused:
        targets.append(str(source))
    # 分卷源文件（如 xxx.7z.001）连同其他分卷一起回收，否则只删主卷和
    # 输出目录，分卷兄弟（xxx.7z.002...）会残留（promote 成功时才走到这里）。
    src_parent = source.parent
    if src_parent.exists():
        for entry in src_parent.iterdir():
            if (entry.is_file()
                    and is_volume_file(source.name, entry.name, source.stem)
                    and str(entry) not in targets
                    and str(entry) not in reused):
                targets.append(str(entry))
    # 跨卷归拢「借走」的原始分卷（2026-11-09 真机：第一部_1\\MMDsyosinsya.z01 16GB）：
    # 整体解压成功了它们就是纯中间文件，不留。安全边界：只在 delete_src=True 且走到
    # 这里（提升成功）时才回收；成品目录/提升目标内、以及与源文件重复的一律跳过。
    extra_used = []
    for _p in (extra_targets or ()):
        try:
            sp = str(_p)
            if not sp or sp in targets or sp in reused:
                continue
            pp = Path(sp)
            if not pp.is_file():
                continue
            if _is_within(pp, output_dir) or _is_within(pp, promote_to):
                continue
            targets.append(sp)
            extra_used.append(sp)
        except Exception:
            continue
    if same_place:
        targets.extend(str(f) for f in top_files)
    elif output_dir.exists():
        # 提升后已空掉的输出目录是**程序自建的中间目录**：原地清理（rmdir），
        # 不送回收站。送进回收站会被记进 deleted_paths（可还原），用户之后在回溯页
        # 还原源文件时，这个空目录会跟着一起被还原回来，凭空多出一个同名文件夹
        # （真机 BUG：豁免已生效、却仍冒出一个同名空文件夹）。
        # 这与 delete_source=False 分支的 remove_empty_dirs(output_dir) 处理一致。
        # 只有当目录树里**仍有文件残留**（提升没搬干净）时才回收，绝不丢内容。
        if _dir_has_files(output_dir):
            targets.append(str(output_dir))
        else:
            empty_intermediate = True

    if pre_hook:
        pre_hook(targets)
    recycled2, failed2 = _recycle_paths(
        targets, permanent_fallback=permanent_fallback,
        quarantine_root=quarantine_root, quarantine_out=qmap)
    recycled = pre_recycled + recycled2
    failed = pre_failed + failed2
    if empty_intermediate:
        remove_empty_dirs(output_dir)   # 空中间目录原地删除：不进回收站、不记回溯

    # 借来的分卷回收后，它原先所在的目录（往往是上一个任务留下的结果目录）若已空，
    # 原地 rmdir 一并清掉 —— 不进回收站、不记回溯，避免回溯页凭空多出空文件夹。
    for _sp in extra_used:
        try:
            _parent = Path(_sp).parent
            if _parent.exists():
                remove_empty_dirs(_parent)
        except Exception:
            pass

    # 正常跨目录提升后同名的第二类「多余嵌套」（真机 2026-12-18）：
    # 下载包放在与包内顶层同名的子目录里（E:\test\X\X.7z.001，包内顶层也叫 X），
    # 源目录就是提升目标 promote_to=E:\test\X，普通提升得到 E:\test\X\X。
    # 源文件/分卷已回收、中间输出目录已清掉之后，若 promote_to 顶层只剩「本次提升
    # 出来且与 promote_to 完全同名的唯一文件夹」，它同样是多余外壳 → 把内容搬回
    # promote_to 顶层（_collapse_same_name_nesting 同一套实现），promoted 指回
    # promote_to。promote_to 里还有别的东西（或还有没回收成功的源文件）则不动。
    if (not same_place and promoted):
        try:
            _inner = Path(promoted)
            _same_parent = (os.path.normcase(_inner.name)
                            == os.path.normcase(promote_to.name))
            _direct_child = (_inner.parent.resolve() == promote_to.resolve())
            if _same_parent and _direct_child and _inner.is_dir():
                _c2, _e2 = _collapse_same_name_nesting(promote_to)
                if _c2:
                    collapsed_nest += _c2
                    if _e2 and not nest_err:
                        nest_err = _e2
                    promoted = str(promote_to)
        except Exception:
            pass

    if hook:
        hook(recycled, failed, qmap or None)

    removed, kept = _failed_outcome(failed)
    note = (f"已提升 {Path(promoted).name}，回收源文件与中间文件共 "
            f"{len(recycled) + len(failed)} 个（永久删除 {removed}，保留 {kept}）"
            + _nest_note(collapsed_nest, nest_err))
    return {"promoted": promoted, "recycled": recycled, "hook_called": True, "note": note}


def run_script(script_path, args, source, output_dir, result):
    script = Path(script_path)
    if not script.exists():
        raise FileNotFoundError(f"脚本不存在: {script_path}")
    env = dict(os.environ)
    env["EXTRACT_SOURCE_PATH"] = str(source)
    env["EXTRACT_OUTPUT_DIR"] = str(output_dir)
    env["EXTRACT_SUCCESS"] = "true" if result["success"] else "false"
    env["EXTRACT_DEPTH"] = str(result["depth_reached"])
    cmd = [str(script)] + (args or [])
    r = subprocess.run(cmd, capture_output=True, text=True, env=env,
                       creationflags=CREATE_NO_WINDOW,
                       encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise RuntimeError(f"脚本返回错误: {(r.stderr or '').strip()}")
    result["logs"].append("脚本执行成功")
