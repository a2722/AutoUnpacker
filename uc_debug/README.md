# UC 链路独立调试器

只跑 UC 网盘这一段，不启动目录监听 / 解压 / 百度链路：

```
剪贴板复制 → UC 分享链接识别 → 内嵌浏览器窗口 → 登录 / 提取码 / 下载交接
```

## 启动

双击 `run.bat`，或在项目根目录执行：

```bat
python uc_debug/main.py
```

## 它和主程序什么关系

**复用主程序的真实模块，不复制代码**：

| 功能 | 实际调用的模块 |
|---|---|
| 链接识别 / 解析 | `autounpacker/uc/detect.py` |
| 组件探测 | `autounpacker/uc/capability.py` |
| 登录脚本 / 提取码 / 页面诊断 | `autounpacker/uc/login.py` |
| 下载交接（IDM / 浏览器 / 剪贴板） | `autounpacker/uc/handoff.py` |
| 内嵌浏览器窗口、提取码小窗 | `autounpacker/ui/uc_window.py` |
| 剪贴板监控（轮询 + 工作线程） | `autounpacker/monitor/clipboard.py` → `QRMonitor` |

所以：

- 调试时看到的行为就是主程序的行为；
- 改了上面任何文件，重启调试器即生效，**不需要**再去动调试器本身；
- 主程序启动时用的 HiDPI / Qt 插件路径 / `AA_ShareOpenGLContexts` 准备也直接复用
  `autounpacker.app` 里的实现。

## 调试面板里有什么

- **只解析**：跑 `parse_uc_share_url`，打印 host / share_id / pwd / canonical，不联网、不开窗。
- **解析并打开分享页**：把 canonical（固定 `fast.uc.cn`）交给内嵌窗口。
- **打开 UC 窗口**：不加载分享页，只打开浏览器窗口，方便手工登录。
- **剪贴板监控**：等价于主程序「监听剪贴板」。启动前已在剪贴板里的内容会被忽略
  （与主程序一致）；启动后复制即触发。
- **读取并处理当前剪贴板**：绕过启动基线，立即按「刚复制了一条链接」处理一次；
  非 UC 内容只提示、不做任何操作。
- **模拟下载交接**：默认勾选，只打印捕获到的直链；取消勾选才按 `config.json` 的
  `uc_downloader` 真正交给 IDM / 浏览器 / 剪贴板。
- **UC 窗口诊断快照**：截图 + HTML + 元素状态，写到 `logs/uc_debug/`。

# UC 提取码小窗的默认值（**仅调试器**）

不预填密码本（主程序旧实现取 `all_passwords()[0]`，永远显示密码本第一条，比如 `0101`）。
调试器的口径：只取**剪贴板最近一次单独复制的 4 位字母/数字**，120 秒内有效；
没有就留空。规则实现在 `autounpacker/uc/codehint.py`（主程序与调试器共用）。

> 主程序现在也会在分享页要求提取码时，自动用这条「最近 4 位码」填入页面；
> 填错才弹小窗让用户手动改。

UC 分享链接里的 `?pwd=xxxx` 目前只做解析（`uc/detect.py` 的 `pwd` 字段），
不参与预填——真机上带 pwd 的 UC 链接网页也不会自动填提取码，仍以手动/剪贴板码为准。

## 登录链路（2026-12-09 修复，调试器同样生效）

CAS 登录页 commit 成功后返回 `{"status":20000,...,"data":"sta<32位>"}`，
页面执行 `window.parent.postMessage(ticket, origin)`；正常用法是把它嵌在
`fast.uc.cn` 的 iframe 里，由父页面 `POST https://fast.uc.cn/api/info {"st":ticket}`
换取网页端会话。顶层打开登录页时 `window.parent === window`，ticket 会直接丢失，
表现为「第一次点登录没反应，第二次提示短信验证码无效或过期」。

现在 `autounpacker/ui/uc_window.py` 在登录页加载后覆盖 `window.postMessage`
截获 ticket，自动完成 `/api/info` 交换并回到分享页。相关日志前缀：

- `[UC] DBG 截获 service ticket: …`
- `[UC] DBG exchange start: …`
- `[UC] DBG 换会话成功: …`（失败会打印 `exchange 结果` 与服务端原话）

调试器直接复用 `UcBrowserWindow`，所以在这里登录也能走完整条修复后的链路。

## 「全部下载」走接口（2026-12-14）

不再模拟点击页面按钮，`do_download_all()` 直接调用站点同款接口：

```
POST https://pc-api.uc.cn/1/clouddrive/share/sharepage/token
     {"pwd_id":"<share_id>","passcode":"","share_for_transfer":true}

POST https://pc-api.uc.cn/1/clouddrive/transfer/download
     {"pwd_id":"<share_id>","passcode":"","poll_times":1}
  -> data.status == 0   继续按 metadata.tq_gap 毫秒轮询
  -> data.download_urls 非空   逐条交给 IDM / 浏览器 / 剪贴板
```

- 接口实现在 `autounpacker/uc/download_api.py`（纯标准库，含返回解析）；
- `pwd_id` 从分享 URL 解析，`passcode` 取自「UC 提取码」小窗（`apply_code` 会记住）；
- 分享需要提取码时接口返回 `41008`，程序会自动弹提取码小窗，填对后自动续跑下载；
- 需要登录时返回 `31001 require login`，日志会提示重新登录；
- 日志前缀：`[UC] DBG download api #N: ...`、`接口已返回 N 个下载直链…`。

## 调试专用的安全约定

- `experimental_enabled` / `uc_web_enabled` / `qr_url_enabled` / `clipboard_enabled`
  会被强制为开，**仅本进程内存**；`DebugState._persist()` 是空操作，不会写回
  `config.json`，也不会把调试中产生的信任名单写进配置。
- 日志只写到 `uc_debug/logs/YYYY-MM-DD.log`，同时打到控制台，**不写** 主程序的
  `logs/` 和 `toolbox.db` 的 log_index。
- `uc_profile/`（Cookie / 缓存）与主程序共用，所以登录态可以复用。
  **调试时建议先退出主程序的 AutoUnpacker**：两个进程同时用同一个 profile 目录，
  QtWebEngine 可能报缓存/锁相关的错误。

## 常见排查路径

1. 勾选框是灰的 / 窗口弹出提示缺组件 → 说明 `PyQtWebEngine` 没装：
   `pip install PyQtWebEngine==5.15.7`。
2. 复制链接后日志里没有「已识别 UC 分享链接」→ 看是不是链接不在
   `fast.uc.cn/s/<id>` / `drive.uc.cn/s/<id>` 形态（`/s/` 才算分享页）。
3. 链接识别了但窗口没开 → 看「识别到 UC 链接后自动打开窗口」是否勾选，
   以及日志里有没有 `[UC] 创建窗口失败`。
4. 页面里点了下载但没反应 → 取消「模拟下载交接」再试；或看日志里
   「捕获下载直链」是否出现（没出现说明是页面/登录态问题，不是交接问题）。
5. 需要更细的页面状态 → 点「UC 窗口诊断快照」，文件在 `logs/uc_debug/`。
