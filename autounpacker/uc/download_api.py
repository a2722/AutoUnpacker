# -*- coding: utf-8 -*-
"""UC 网盘「全部下载」接口（纯标准库，零 Qt 依赖）。

真机依据（2026-12-09 登录成功后的站点 JS `boot.js`）：

    POST https://pc-api.uc.cn/1/clouddrive/share/sharepage/token
         {"pwd_id":"<share_id>","passcode":"","share_for_transfer":true}

    POST https://pc-api.uc.cn/1/clouddrive/transfer/download
         {"pwd_id":"<share_id>","passcode":"","poll_times":1}
      -> data.status == 0 表示任务还在准备，需要按 metadata.tq_gap 毫秒继续轮询；
         data.status != 0 且 data.download_urls 非空时，里面就是可直接下载的直链。

站点页面自己的「全部下载」也是走这条接口，然后把 download_urls 逐条交给浏览器
下载。我们不需要模拟点击页面按钮，直接调用接口即可；Cookie 由 QWebEngine
页面（fast.uc.cn 源）自动带上。

本模块只负责：拼 JS、解析接口返回。绝不抛异常。
"""
import json

API_BASE = "https://pc-api.uc.cn"
TOKEN_PATH = "/1/clouddrive/share/sharepage/token"
DOWNLOAD_PATH = "/1/clouddrive/transfer/download"

DEFAULT_GAP_MS = 1000


def build_js(pwd_id, passcode="", poll_times=1, base=API_BASE):
    """返回在 fast.uc.cn 页面里执行的 JS：先取 share token，再创建下载任务。

    结果写到 `window.__ucDl = {token: {...}, dl: {...}}`（或 `{error: "..."}`），
    Python 侧用 `parse_result()` 解析。
    """
    return r"""
    (function(){
      window.__ucDl = null;
      var pid = %s, pass = %s, poll = %s;
      var base = %s;
      function post(path, body){
        return fetch(base + path, {
          method: "POST", credentials: "include",
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify(body)
        }).then(function(r){
          return r.json().then(function(j){ return {http: r.status, body: j}; })
                         .catch(function(){ return {http: r.status, body: null}; });
        });
      }
      post(%s, {pwd_id: pid, passcode: pass, share_for_transfer: true})
        .then(function(token){
          return post(%s, {pwd_id: pid, passcode: pass, poll_times: poll})
            .then(function(dl){ window.__ucDl = {token: token, dl: dl}; });
        })
        .catch(function(e){ window.__ucDl = {error: String(e)}; });
      return "started";
    })()
    """ % (
        json.dumps(str(pwd_id or "")),
        json.dumps(str(passcode or "")),
        json.dumps(int(poll_times)),
        json.dumps(str(base)),
        json.dumps(TOKEN_PATH),
        json.dumps(DOWNLOAD_PATH),
    )


def _code(body):
    try:
        return body.get("code")
    except Exception:
        return None


def parse_result(payload):
    """把 `window.__ucDl` 解析成统一结论。

    返回 dict：
        need_login  bool   登录失效 / 游客
        need_code   bool   分享需要提取码
        pending     bool   任务还在准备，按 gap 毫秒后再查
        urls        list   下载直链
        gap         int    下次轮询间隔（毫秒）
        error       str    失败原因（空 = 没失败）
        message     str    额外说明
    """
    out = {"need_login": False, "need_code": False, "pending": False,
           "urls": [], "gap": DEFAULT_GAP_MS, "error": "", "message": ""}
    try:
        if not isinstance(payload, dict):
            out["error"] = "接口返回为空"
            return out
        if payload.get("error"):
            out["error"] = str(payload.get("error"))
            return out

        token = payload.get("token") or {}
        tbody = token.get("body") or {}
        if (token.get("http") == 401 or _code(tbody) == 31001
                or tbody.get("status") == 401):
            out["need_login"] = True
            return out
        saw_need_code = False
        if _code(tbody) == 41008:
            saw_need_code = True
            out["message"] = tbody.get("message") or "该分享需要提取码"

        dl = payload.get("dl") or {}
        dbody = dl.get("body") or {}
        if (dl.get("http") == 401 or _code(dbody) == 31001
                or dbody.get("status") == 401):
            out["need_login"] = True
            return out
        if _code(dbody) == 41008:
            saw_need_code = True
            out["message"] = dbody.get("message") or out["message"]
        if saw_need_code:
            out["need_code"] = True
            return out

        data = dbody.get("data")
        root = data if isinstance(data, dict) else dbody
        status = root.get("status")
        if status is None:
            status = dbody.get("status")
        if isinstance(status, str):
            try:
                status = int(status)
            except Exception:
                pass
        urls = root.get("download_urls") or dbody.get("download_urls") or []
        meta = dbody.get("metadata") or {}
        gap = (meta.get("tq_gap") or root.get("tq_gap")
               or dbody.get("tq_gap") or DEFAULT_GAP_MS)
        try:
            out["gap"] = max(300, min(int(gap), 10000))
        except Exception:
            out["gap"] = DEFAULT_GAP_MS

        if status == 0:
            out["pending"] = True
            return out
        if status is None and urls:
            out["urls"] = [u for u in urls if isinstance(u, str) and u]
            return out

        out["urls"] = [u for u in urls if isinstance(u, str) and u]
        if out["urls"]:
            return out

        msg = (dbody.get("message") or dbody.get("msg")
               or root.get("message") or "")
        out["error"] = msg or ("接口未返回下载地址（status=%s, code=%s）"
                               % (status, _code(dbody)))
        return out
    except Exception as e:  # pragma: no cover - 防御式兜底
        out["error"] = str(e)
        return out
