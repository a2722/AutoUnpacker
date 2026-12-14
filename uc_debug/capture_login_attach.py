# -*- coding: utf-8 -*-
"""手动登录 UC 的「只旁听」抓包器（不驱动页面，不截图，不会闪屏）。

和 capture_login.py 的区别：
- **不**用 Playwright 启动/控制浏览器，而是我们自己启动一个真实 Chrome
  （独立临时 profile、`--remote-debugging-port`），再用 CDP 连上去旁听；
- **不**定时截图、**不**开 tracing —— 上一版每 3 秒 `page.screenshot()` 会强制
  重绘，在 headed Chrome 上表现为窗口闪烁，滑块验证时尤其难受；
- 只旁听：网络请求（含 XHR/Fetch 请求体与响应体）、WebSocket、console、
  页面跳转、Cookie/localStorage/sessionStorage、低频 DOM 快照。
  这些操作都不会让页面重绘或抢焦点。

用法：
    python uc_debug/capture_login_attach.py
然后在这个 Chrome 窗口里手动完成登录（GeeTest v4 滑块也手动拖），
确认登录成功后**关闭整个 Chrome 窗口**，脚本自动收尾。

产物目录：uc_debug/captures/attach_<时间>/
"""
import asyncio
import json
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from playwright.async_api import async_playwright

CHROME_CANDIDATES = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
]
START_URL = "https://fast.uc.cn/s/<换成你要抓的分享 share_id>"
MAX_SECONDS = 30 * 60
STORAGE_EVERY = 5.0
HTML_EVERY = 20.0

CAP_DIR = Path(__file__).resolve().parent / "captures" / time.strftime("attach_%Y%m%d_%H%M%S")
(CAP_DIR / "html").mkdir(parents=True, exist_ok=True)


def now():
    return time.strftime("%H:%M:%S") + f".{int(time.time() * 1000) % 1000:03d}"


def append(name, obj):
    try:
        with open(CAP_DIR / name, "a", encoding="utf-8") as f:
            f.write(json.dumps(obj, ensure_ascii=False, default=str) + "\n")
    except Exception:
        pass


def dump(name, obj):
    try:
        with open(CAP_DIR / name, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=2, default=str)
    except Exception:
        pass


def find_free_port(start=9333, end=9400):
    for port in range(start, end):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    return start


def wait_cdp(port, timeout=30.0):
    end = time.time() + timeout
    while time.time() < end:
        try:
            with urllib.request.urlopen(
                    f"http://127.0.0.1:{port}/json/version", timeout=1) as r:
                return json.loads(r.read().decode("utf-8", "replace"))
        except Exception:
            time.sleep(0.3)
    return None


async def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=START_URL)
    ap.add_argument("--seconds", type=float, default=MAX_SECONDS)
    ap.add_argument("--headless", action="store_true")
    args = ap.parse_args()
    start_url = args.url
    max_seconds = args.seconds

    chrome = next((p for p in CHROME_CANDIDATES if Path(p).is_file()), None)
    if not chrome:
        print("[attach] 找不到 Chrome", flush=True)
        return 1

    port = find_free_port()
    profile = CAP_DIR / "chrome_profile"
    profile.mkdir(parents=True, exist_ok=True)

    print(f"[attach] dir = {CAP_DIR}", flush=True)
    print(f"[attach] chrome = {chrome}  port = {port}", flush=True)

    proc = subprocess.Popen([
        chrome,
        f"--remote-debugging-port={port}",
        f"--user-data-dir={profile}",
        "--remote-allow-origins=*",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-session-crashed-bubble",
        "--window-position=80,40",
        "--start-maximized",
        *(["--headless=new"] if args.headless else []),
        "about:blank",
    ])
    version = wait_cdp(port)
    if not version:
        print("[attach] CDP 没起来，关闭 Chrome", flush=True)
        try:
            proc.terminate()
        except Exception:
            pass
        return 2

    dump("meta.json", {
        "mode": "attach-cdp",
        "chrome": chrome,
        "chrome_version": version.get("Browser"),
        "cdp_ws": version.get("webSocketDebuggerUrl"),
        "start_url": start_url,
        "started_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "cap_dir": str(CAP_DIR),
        "profile": str(profile),
    })

    async with async_playwright() as pw:
        browser = await pw.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
        contexts = browser.contexts
        context = contexts[0] if contexts else await browser.new_context()
        attached = set()

        async def snap_storage(tag):
            try:
                dump(f"cookies_{tag}.json", await context.cookies())
            except Exception as e:
                append("console.log", {"ts": now(), "type": "cookie_error",
                                       "error": str(e)})
            sessions = {}
            for pg in context.pages:
                try:
                    if pg.is_closed():
                        continue
                    sessions[pg.url] = await pg.evaluate(
                        "() => ({title: document.title, local: {...localStorage},"
                        " session: {...sessionStorage}})")
                except Exception:
                    pass
            dump(f"session_{tag}.json", sessions)

        async def _attach(page):
            page_url_holder = {"url": page.url}

            def log_console(msg):
                append("console.log", {
                    "ts": now(), "url": page_url_holder["url"],
                    "type": msg.type, "text": msg.text,
                    "location": msg.location})

            page.on("console", log_console)
            page.on("pageerror", lambda e: append(
                "console.log", {"ts": now(), "url": page_url_holder["url"],
                                "type": "pageerror", "text": str(e)}))

            def on_nav(frame):
                if frame == page.main_frame:
                    page_url_holder["url"] = frame.url
                    append("frames.ndjson", {"ts": now(), "url": frame.url})
                    try:
                        (CAP_DIR / "live.log").write_text(
                            f"{now()} {frame.url}\n", encoding="utf-8")
                    except Exception:
                        pass

            page.on("framenavigated", on_nav)

            def on_ws(ws):
                append("ws.ndjson", {"ts": now(), "event": "open", "url": ws.url})
                ws.on("framesent", lambda p: append(
                    "ws.ndjson", {"ts": now(), "event": "sent", "url": ws.url,
                                  "payload": p if isinstance(p, str) else repr(p)}))
                ws.on("framereceived", lambda p: append(
                    "ws.ndjson", {"ts": now(), "event": "recv", "url": ws.url,
                                  "payload": p if isinstance(p, str) else repr(p)}))

            page.on("websocket", on_ws)

            try:
                cdp = await context.new_cdp_session(page)
                await cdp.send("Network.enable", {
                    "maxTotalBufferSize": 200 * 1024 * 1024,
                    "maxResourceBufferSize": 20 * 1024 * 1024,
                    "maxPostDataSize": 1024 * 1024,
                })
                pending = {}

                def on_request(ev):
                    req = ev.get("request", {}) or {}
                    rec = {
                        "ts": now(), "ev": "request",
                        "requestId": ev.get("requestId"),
                        "type": ev.get("type"),
                        "url": req.get("url"),
                        "method": req.get("method"),
                        "headers": req.get("headers"),
                        "postData": req.get("postData"),
                        "initiator": ev.get("initiator"),
                    }
                    pending[ev.get("requestId")] = rec
                    append("network.ndjson", rec)

                def on_response(ev):
                    resp = ev.get("response", {}) or {}
                    append("network.ndjson", {
                        "ts": now(), "ev": "response",
                        "requestId": ev.get("requestId"),
                        "type": ev.get("type"),
                        "status": resp.get("status"),
                        "mimeType": resp.get("mimeType"),
                        "url": resp.get("url"),
                        "headers": resp.get("headers"),
                    })

                async def on_finished(ev):
                    rid = ev.get("requestId")
                    rec = pending.get(rid)
                    if not rec or rec.get("type") not in ("XHR", "Fetch", "Document"):
                        return
                    try:
                        body = await cdp.send("Network.getResponseBody",
                                              {"requestId": rid})
                    except Exception:
                        return
                    text = body.get("body") or ""
                    if body.get("base64Encoded"):
                        text = f"<base64 {len(text)} chars>"
                    if len(text) > 1024 * 1024:
                        text = text[:1024 * 1024] + "\n...<truncated>"
                    append("network.ndjson", {
                        "ts": now(), "ev": "body", "requestId": rid,
                        "type": rec.get("type"), "url": rec.get("url"),
                        "body": text})
                    if rec.get("type") == "Document":
                        try:
                            (CAP_DIR / "html" /
                             f"doc_{time.strftime('%H%M%S')}_{rid[-6:]}.html"
                             ).write_text(text, encoding="utf-8")
                        except Exception:
                            pass

                cdp.on("Network.requestWillBeSent", on_request)
                cdp.on("Network.responseReceived", on_response)
                cdp.on("Network.loadingFinished",
                       lambda ev: asyncio.create_task(on_finished(ev)))
            except Exception as e:
                append("console.log", {"ts": now(), "type": "cdp_error",
                                       "error": str(e)})

        def ensure_attach(p):
            if p in attached:
                return
            attached.add(p)
            asyncio.create_task(_attach(p))

        context.on("page", ensure_attach)
        pages = [p for p in context.pages if not p.is_closed()]
        page = pages[-1] if pages else await context.new_page()
        ensure_attach(page)
        await asyncio.sleep(1.0)   # 等 Network.enable 生效再导航

        try:
            await page.goto(start_url, wait_until="domcontentloaded", timeout=60000)
        except Exception as e:
            append("console.log", {"ts": now(), "type": "goto_error",
                                   "error": str(e)})

        try:
            env = await page.evaluate("""() => ({
                ua: navigator.userAgent,
                webdriver: navigator.webdriver,
                platform: navigator.platform,
                langs: navigator.languages,
                screen: [screen.width, screen.height],
                dpr: devicePixelRatio,
                plugins: [...navigator.plugins].map(p => p.name),
            })""")
            dump("env.json", env)
        except Exception:
            pass

        print("[attach] 已连上，请手动登录；完成后关闭 Chrome 窗口。", flush=True)

        t0 = time.time()
        last_storage = 0.0
        last_html = 0.0
        try:
            while True:
                if proc.poll() is not None or not browser.is_connected():
                    break
                if (time.time() - t0) > max_seconds:
                    print("[attach] timeout", flush=True)
                    break
                await asyncio.sleep(1.0)
                if time.time() - last_storage >= STORAGE_EVERY:
                    last_storage = time.time()
                    await snap_storage(time.strftime("%H%M%S"))
                if time.time() - last_html >= HTML_EVERY:
                    last_html = time.time()
                    try:
                        active = [p for p in context.pages if not p.is_closed()]
                        if active:
                            html = await active[-1].content()
                            (CAP_DIR / "html" /
                             f"snap_{time.strftime('%H%M%S')}.html").write_text(
                                html, encoding="utf-8")
                    except Exception:
                        pass
        finally:
            try:
                await snap_storage("end")
            except Exception:
                pass
            try:
                await browser.close()
            except Exception:
                pass
            try:
                if proc.poll() is None:
                    proc.terminate()
            except Exception:
                pass
            print(f"[attach] done: {CAP_DIR}", flush=True)
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    sys.exit(asyncio.run(main()))
