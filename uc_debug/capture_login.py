# -*- coding: utf-8 -*-
"""手动登录一次 UC，把浏览器侧能观测到的东西全部落盘（用于和主程序对比）。

用途：你在我打开的真实 Chrome（无痕上下文）里手动走完登录（手机号 → 验证码 →
滑块 → 登录），本脚本把期间的信息实时写到 `uc_debug/captures/login_<时间>/`：

    network.ndjson     所有请求/响应（含 XHR/Fetch 的 postData 与响应体）
    console.log        页面 console / JS 报错
    frames.ndjson      页面跳转（URL / 标题）
    ws.ndjson          WebSocket 收发帧
    storage_*.json     Cookie + localStorage（每 5 秒一份，含结束时那份）
    session_*.json     sessionStorage（每 5 秒）
    screenshots/       每 3 秒一张截图
    html/              每 15 秒一份 DOM 快照
    trace.zip          Playwright trace（截图 + DOM 快照，可在 trace viewer 看）
    meta.json          UA / 浏览器版本 / 视口等

结束方式：**手动关闭浏览器窗口**（或 25 分钟自动超时）。
关闭后脚本会把最后的 storage / trace / 截图补写完整再退出。
"""
import asyncio
import argparse
import json
import sys
import time
from pathlib import Path

from playwright.async_api import async_playwright

HERE = Path(__file__).resolve().parent
START_URL = "https://fast.uc.cn/s/<换成你要抓的分享 share_id>"
MAX_SECONDS = 25 * 60
SHOT_EVERY = 3.0
HTML_EVERY = 15.0
STORAGE_EVERY = 5.0

CAP_DIR = HERE / "captures" / time.strftime("login_%Y%m%d_%H%M%S")
(CAP_DIR / "screenshots").mkdir(parents=True, exist_ok=True)
(CAP_DIR / "html").mkdir(parents=True, exist_ok=True)
(CAP_DIR / "downloads").mkdir(parents=True, exist_ok=True)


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


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=START_URL)
    ap.add_argument("--seconds", type=float, default=MAX_SECONDS)
    ap.add_argument("--headless", action="store_true")
    args = ap.parse_args()
    start_url = args.url
    max_seconds = args.seconds
    headless = args.headless
    print(f"[capture] dir = {CAP_DIR}", flush=True)
    async with async_playwright() as pw:
        launch_kwargs = dict(
            headless=headless,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--start-maximized",
                "--window-position=80,40",
            ],
            ignore_default_args=["--enable-automation"],
        )
        try:
            browser = await pw.chromium.launch(channel="chrome", **launch_kwargs)
            engine = "chrome"
        except Exception as e:
            print(f"[capture] channel=chrome 启动失败，回退 chromium: {e}", flush=True)
            browser = await pw.chromium.launch(**launch_kwargs)
            engine = "chromium"

        context = await browser.new_context(
            viewport={"width": 1400, "height": 950},
            locale="zh-CN",
            timezone_id="Asia/Shanghai",
            accept_downloads=True,
        )
        try:
            await context.tracing.start(screenshots=True, snapshots=True, sources=False)
        except Exception:
            pass

        meta = {
            "engine": engine,
            "browser_version": browser.version,
            "start_url": start_url,
            "started_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "cap_dir": str(CAP_DIR),
        }
        dump("meta.json", meta)

        stop = asyncio.Event()
        state = {"seq": 0, "last_html": 0.0, "last_storage": 0.0, "dialog": 0}
        attached = set()

        def on_disconnected(_):
            stop.set()

        browser.on("disconnected", on_disconnected)

        def log_console(msg, page_url=""):
            try:
                append("console.log", {
                    "ts": now(), "url": page_url, "type": msg.type,
                    "text": msg.text,
                    "location": msg.location,
                })
            except Exception:
                pass

        def on_pageerror(err, page_url=""):
            append("console.log", {"ts": now(), "url": page_url,
                                   "type": "pageerror", "text": str(err)})

        async def handle_dialog(dialog):
            state["dialog"] += 1
            try:
                append("console.log", {"ts": now(), "type": "dialog",
                                       "dialog_type": dialog.type,
                                       "message": dialog.message})
            except Exception:
                pass
            try:
                await dialog.dismiss()
            except Exception:
                pass

        async def handle_download(download):
            try:
                name = f"{int(time.time())}_{download.suggested_filename}"
                path = CAP_DIR / "downloads" / name
                await download.save_as(str(path))
                append("console.log", {"ts": now(), "type": "download",
                                       "name": download.suggested_filename,
                                       "saved": str(path)})
            except Exception as e:
                append("console.log", {"ts": now(), "type": "download_error",
                                       "error": str(e)})

        async def snap_storage(context, tag):
            try:
                st = await context.storage_state()
                dump(f"storage_{tag}.json", st)
            except Exception as e:
                append("console.log", {"ts": now(), "type": "storage_error",
                                       "error": str(e)})
            session = {}
            for pg in context.pages:
                try:
                    if pg.is_closed():
                        continue
                    session[pg.url] = await pg.evaluate(
                        "() => ({local: {...localStorage},"
                        " session: {...sessionStorage}})")
                except Exception:
                    pass
            dump(f"session_{tag}.json", session)

        async def _attach(page):
            page_url_holder = {"url": page.url}

            page.on("console", lambda m: log_console(m, page_url_holder["url"]))
            page.on("pageerror", lambda e: on_pageerror(e, page_url_holder["url"]))
            page.on("dialog", lambda d: asyncio.create_task(handle_dialog(d)))
            page.on("download", lambda d: asyncio.create_task(handle_download(d)))

            def on_nav(frame):
                if frame == page.main_frame:
                    rec = {"ts": now(), "url": frame.url}
                    page_url_holder["url"] = frame.url
                    append("frames.ndjson", rec)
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

            # ---- CDP 网络抓包（含响应体） ----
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
                        "ts": now(),
                        "ev": "request",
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
                    rid = ev.get("requestId")
                    append("network.ndjson", {
                        "ts": now(),
                        "ev": "response",
                        "requestId": rid,
                        "type": ev.get("type"),
                        "status": resp.get("status"),
                        "statusText": resp.get("statusText"),
                        "mimeType": resp.get("mimeType"),
                        "url": resp.get("url"),
                        "headers": resp.get("headers"),
                        "fromDiskCache": resp.get("fromDiskCache"),
                    })

                async def on_finished(ev):
                    rid = ev.get("requestId")
                    rec = pending.get(rid)
                    if not rec:
                        return
                    typ = rec.get("type")
                    if typ not in ("XHR", "Fetch", "Document"):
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
                        "ts": now(),
                        "ev": "body",
                        "requestId": rid,
                        "type": typ,
                        "url": rec.get("url"),
                        "status": (rec.get("response") or {}).get("status"),
                        "body": text,
                    })
                    if typ == "Document":
                        fn = f"html/doc_{int(time.time())}_{state['seq']}.html"
                        try:
                            (CAP_DIR / fn).write_text(text, encoding="utf-8")
                        except Exception:
                            pass

                cdp.on("Network.requestWillBeSent", on_request)
                cdp.on("Network.responseReceived", on_response)
                cdp.on("Network.loadingFinished",
                       lambda ev: asyncio.create_task(on_finished(ev)))
            except Exception as e:
                append("console.log", {"ts": now(), "type": "cdp_error",
                                       "error": str(e)})

        attach_tasks = {}

        def ensure_attach(p):
            if p in attached:
                return
            attached.add(p)
            attach_tasks[p] = asyncio.create_task(_attach(p))

        context.on("page", ensure_attach)

        page = await context.new_page()
        ensure_attach(page)
        try:
            await attach_tasks[page]
        except Exception:
            pass
        try:
            await page.goto(start_url, wait_until="domcontentloaded", timeout=60000)
        except Exception as e:
            append("console.log", {"ts": now(), "type": "goto_error",
                                   "error": str(e)})

        try:
            env = await page.evaluate("""() => {
                const gl = document.createElement('canvas').getContext('webgl');
                const dbg = gl && gl.getExtension('WEBGL_debug_renderer_info');
                return {
                  ua: navigator.userAgent,
                  webdriver: navigator.webdriver,
                  platform: navigator.platform,
                  languages: navigator.languages,
                  hardwareConcurrency: navigator.hardwareConcurrency,
                  deviceMemory: navigator.deviceMemory,
                  screen: [screen.width, screen.height],
                  dpr: devicePixelRatio,
                  vendor: navigator.vendor,
                  webglVendor: dbg ? gl.getParameter(dbg.UNMASKED_VENDOR_WEBGL) : '',
                  webglRenderer: dbg ? gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL) : '',
                  plugins: [...navigator.plugins].map(p => p.name),
                };
            }""")
            meta["env"] = env
            dump("meta.json", meta)
        except Exception:
            pass

        print("[capture] browser ready; 请在窗口里手动登录，完成后关闭窗口。", flush=True)

        t0 = time.time()
        try:
            while not stop.is_set() and (time.time() - t0) < max_seconds:
                await asyncio.sleep(SHOT_EVERY)
                state["seq"] += 1
                seq = state["seq"]
                pages = [p for p in context.pages if not p.is_closed()]
                active = pages[-1] if pages else None
                if active is not None:
                    try:
                        await active.screenshot(
                            path=str(CAP_DIR / "screenshots" /
                                     f"{seq:04d}_{time.strftime('%H%M%S')}.jpg"),
                            type="jpeg", quality=50)
                    except Exception:
                        pass
                if time.time() - state["last_html"] >= HTML_EVERY:
                    state["last_html"] = time.time()
                    if active is not None:
                        try:
                            html = await active.content()
                            (CAP_DIR / "html" /
                             f"snap_{time.strftime('%H%M%S')}.html").write_text(
                                html, encoding="utf-8")
                        except Exception:
                            pass
                if time.time() - state["last_storage"] >= STORAGE_EVERY:
                    state["last_storage"] = time.time()
                    await snap_storage(context, time.strftime("%H%M%S"))
            if stop.is_set():
                print("[capture] browser closed by user", flush=True)
            else:
                print("[capture] timeout reached", flush=True)
        finally:
            try:
                await snap_storage(context, "end")
            except Exception:
                pass
            dump("meta.json", meta)
            try:
                await context.tracing.stop(path=str(CAP_DIR / "trace.zip"))
            except Exception:
                pass
            try:
                await context.close()
            except Exception:
                pass
            try:
                await browser.close()
            except Exception:
                pass
            print(f"[capture] done: {CAP_DIR}", flush=True)


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    asyncio.run(main())
