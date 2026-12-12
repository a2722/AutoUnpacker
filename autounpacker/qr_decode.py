# -*- coding: utf-8 -*-
"""二维码图片解码（多引擎），独立模块供子进程隔离调用。

职责：- decode_qr_image() 依次用 pyzbar、cv2.QRCodeDetector（单/多码）、
        二值化/反色变体等多条路径解码，返回去重后的文本列表
- 任一引擎抛异常只跳过该引擎/该尺度，绝不打断整条链路
关键入口：decode_qr_image(image, diag=None)
依赖：numpy、cv2、pyzbar、PIL（惰性导入）
注意：cv2 / pyzbar / PIL 在极端输入下可能段错误或写坏堆（0xc0000374），本模块应在独立子进程执行，避免拖垮常驻主程序

真机教训（2026-12-12 19:58:39）：一张二维码截图里 cv2 引擎内部抛了异常
（日志末行 `'0.0' is 0`），旧实现只在整个函数外面兜了一次异常 —— 于是
「引擎1 抛一次」直接跳过了 pyzbar 与二值化兜底，用户看到的是「解码失败」，
实际只是第一个引擎自己炸了。现在每次尝试各自隔离。
"""
import numpy as np

# 放大的上限：截图可能很大，3~4 倍放大太吃内存/时间（子进程 20s 超时）
MAX_SIDE = 1600


def _brief(exc):
    """异常的一句话摘要（cv2 的异常是多行，最后一行才是根因）。"""
    s = str(exc).strip()
    if not s:
        return exc.__class__.__name__
    return s.splitlines()[-1].strip()[:160]


def _scale_plan(shape):
    """按图大小决定放大倍数：小图放大找模块，大图直接原尺寸。"""
    long_side = max(shape[0], shape[1])
    if long_side <= 400:
        return (1.0, 2.0, 3.0, 4.0)
    if long_side <= MAX_SIDE:
        return (1.0, 2.0)
    return (1.0,)


def _collect(symbols, push):
    """把 pyzbar 的符号结果转成文本（utf-8 → gbk 兜底）。"""
    for obj in symbols:
        try:
            if getattr(obj, "type", "") != "QRCODE":
                continue
            raw = obj.data
        except Exception:
            continue
        for enc in ("utf-8", "gbk"):
            try:
                push(raw.decode(enc))
                break
            except Exception:
                continue


def decode_qr_image(image, diag=None):
    """对 PIL Image 解码，返回去重后的文本列表。

    diag: 可选 dict，回填 {"engine": 成功的引擎标签, "errors": [(标签, 摘要)]}，
          供子进程把「哪个引擎炸了」带回父进程记日志（排查用，不影响结果）。
    """
    results = []
    seen = set()
    errors = []
    if diag is not None:
        diag["engine"] = None
        diag["errors"] = errors

    def push(text):
        text = (text or "").strip()
        if text and text not in seen:
            seen.add(text)
            results.append(text)

    def mark(engine):
        if diag is not None and not diag.get("engine"):
            diag["engine"] = engine

    # ---- 载入：PIL → numpy（RGB/BGR + 灰度） ----
    try:
        rgb = image.convert("RGB")
        bgr = np.array(rgb)[:, :, ::-1].copy()
        gray = np.array(image.convert("L"))
        if gray.ndim != 2 or gray.size == 0:
            raise ValueError("空图/非 2D")
    except Exception as e:
        errors.append(("load", _brief(e)))
        return []

    try:
        import cv2
    except Exception as e:  # pragma: no cover - 依赖缺失由上层闸门处理
        cv2 = None
        errors.append(("cv2-import", _brief(e)))
    try:
        import pyzbar.pyzbar as pyzbar
    except Exception as e:  # pragma: no cover
        pyzbar = None
        errors.append(("pyzbar-import", _brief(e)))

    # ---- 变体：多尺度原图 + 二值化/反色/去噪 ----
    variants = []          # [(标签, 灰度图)]
    extras = []            # 从放大图派生的二值化变体

    def add_variant(tag, fn, bucket, engine_tag):
        try:
            arr = fn()
            if arr is None or getattr(arr, "size", 0) == 0:
                return
            bucket.append((engine_tag, arr))
        except Exception as e:
            errors.append((tag, _brief(e)))

    for s in _scale_plan(gray.shape):
        add_variant(
            "scale x%g" % s,
            lambda s=s: (gray if s == 1.0 else cv2.resize(
                gray, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)),
            variants, "x%g" % s)

    if variants and cv2 is not None:
        mid = variants[-1][1]
        # 超大截图（> MAX_SIDE）先缩一版再做二值化：6 个变体跑原尺寸太慢，
        # 子进程 20s 超时会直接把「能解」拖成「超时」。
        try:
            if max(mid.shape[:2]) > MAX_SIDE:
                scale = float(MAX_SIDE) / max(mid.shape[:2])
                shrunk = cv2.resize(mid, None, fx=scale, fy=scale,
                                    interpolation=cv2.INTER_AREA)
                if getattr(shrunk, "size", 0):
                    mid = shrunk
        except Exception as e:
            errors.append(("prep/shrink", _brief(e)))
        add_variant("otsu", lambda: cv2.threshold(
            mid, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1], extras, "otsu")
        add_variant("otsu-inv", lambda: cv2.threshold(
            mid, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)[1],
                    extras, "otsu-inv")
        add_variant("adapt31", lambda: cv2.adaptiveThreshold(
            mid, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY, 31, 5), extras, "adapt31")
        add_variant("adapt51", lambda: cv2.adaptiveThreshold(
            mid, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY, 51, 9), extras, "adapt51")
        add_variant("invert", lambda: 255 - mid, extras, "invert")
        add_variant("median3", lambda: cv2.medianBlur(mid, 3), extras, "median3")

    # ---- 引擎 1：pyzbar（对模糊/轻微形变/圆角模块最稳，先跑） ----
    def run_pyzbar(bucket, tag_prefix):
        for tag, arr in bucket:
            label = "pyzbar:%s%s" % (tag_prefix, tag)
            try:
                _collect(pyzbar.decode(arr), push)
            except Exception as e:
                errors.append((label, _brief(e)))
            if results:
                mark(label)
                return True
        return False

    if pyzbar is not None:
        if run_pyzbar(variants, ""):
            return results
        if run_pyzbar(extras, "prep/"):
            return results

    # ---- 引擎 2/3：cv2 单码 + 多码（对清晰大图更准） ----
    def run_cv2(bucket, tag_prefix):
        for tag, arr in bucket:
            label = "cv2:%s%s" % (tag_prefix, tag)
            for multi in (False, True):
                try:
                    det = cv2.QRCodeDetector()
                    if multi:
                        ok, texts, _pts, _ = det.detectAndDecodeMulti(arr)
                        if ok:
                            for t in (texts or []):
                                push(t)
                    else:
                        data, _pts, _ = det.detectAndDecode(arr)
                        push(data)
                except Exception as e:
                    errors.append(("%s%s" % (label, "/multi" if multi else ""),
                                   _brief(e)))
                if results:
                    mark(label)
                    return True
        return False

    if cv2 is not None:
        if run_cv2(variants, ""):
            return results
        if run_cv2(extras, "prep/"):
            return results

    return results
