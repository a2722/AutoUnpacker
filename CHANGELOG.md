# Changelog

本项目所有重要变更都记录在此文件。

格式基于 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，
版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## [2.2.103] - 2026-12-27

> 本次小版本按「改动文件数」累加：v2.2.96 + 7 个源文件
> （`ui/style.py`、`ui/widgets/inputs.py`、`ui/widgets/nav.py`、`ui/widgets/tasks.py`、
> `ui/page_pwbook/data.py`、`ui/page_pwbook/page.py`、`ui/page_pwbook/table.py`）。

### 界面动效修正

- `SegControl`（任务页队列/历史/失败、日志全部/当前任务、日志级别、回溯筛选、密码本筛选）：
  选中蓝框切换动画改为 **320ms OutCubic**（起步快、后段慢慢收住）；动画途中
  字重/计数文案/窗口宽度变化只更新终点，不再被布局事件打断成瞬间跳变。
- `NavTabs`（顶部任务/运行日志/密码本/删除回溯/设置）：激活下划线改为独立
  `navIndicator` 蓝色横线滑动（320ms OutCubic，仅横线做动画），文字/图标的
  激活色仍瞬间切换；移除 `navTab` 激活态的静态 `border-bottom`。
- 离线回归：新增 `test_nav_underline_animation.py`（27 项，含宿主同项回写场景）；
  `test_seg_animation_spinner.py` 同步更新 320ms 与 retarget 断言。
- 修复动画被「同项回写」瞬间打断：`_on_view` / `set_result_filter` / `set_log_scope`
  在点击后对同一项再调 `SegControl.set_current` 时，若正在滑动不再重刷对齐——
  任务页队列/历史/失败切换、日志范围「全部 ↔ 当前任务」双向都能完整滑动。
- 历史视图（500 行）切换卡顿优化：`TaskTable` 大表（> 60 行）行内动作按钮改为
  只建可视区 ± 8 行、滚动/缩放按需补建；`done` / `queued` / `extracting` 行
  不再无谓做源文件存在性探测。合成 500 行 `set_tasks` 由约 238ms 降到约 12ms
  （行内按钮控件约 3700 → 160 个）；新增 `test_tasktable_lazy_actions.py`（9 项）。
- 密码本默认顺序改为「剪贴板临时优先」：切换到密码本页时，最近进入剪贴板的
  临时口令按捕获时间新→旧排在最前（同口令已在长期密码本时也按最近捕获优先，
  行属性仍保持长期）；其余行沿用命中次数降序。默认不显示列头排序箭头，点任一
  列头才切为显式列排序；实时刷新签名纳入捕获时间，重复复制同一临时口令也会
  刷新到最前。新增 `test_pwbook_temp_priority.py`（10 项），并同步更新相关
  默认排序旧断言。

## [2.2.96] - 2026-12-20

> 本次小版本按「改动文件数」累加：v2.2.87 + 9 个源文件
> （`ui/main_window.py`、`ui/pages.py`、`ui/style.py`、`ui/widgets/__init__.py`、
> `ui/widgets/inputs.py`、`ui/widgets/spinner.py`（新增）、`extraction/post.py`、
> `monitor/watcher.py`、`extract.py`）。

### 新界面 A：任务页顶栏合并为单一互斥视图（`ui/pages.py`、`ui/main_window.py`、`ui/widgets/inputs.py`）

- `TaskPage` 移除「范围」「结果」两排分段，合并为一排互斥视图：
  `队列 N | 历史 N | 失败 N`（`seg_view`）；新增 `view()`、`empty_copy()`、
  `EMPTY_HISTORY_TASKS` / `EMPTY_FAILED_TASKS`。
- `SegControl` 增加 `set_tone`：失败数 > 0 时整块标 danger 红；`main_window`
  新增 `_on_task_scope_changed`，失败过滤开启时切换视图不重复刷新。
- 同步更新 `test_pages_m3.py`、`test_round2_tasktable_sig.py`；新增
  `test_task_view_merge.py`（43 项）。

### 新界面 B：分段控件滑动动画 + 加载转圈遮罩（`ui/widgets/inputs.py`、`ui/widgets/spinner.py`、`ui/style.py`、`ui/pages.py`、`ui/main_window.py`）

- `SegControl` 选中底块改为独立 `segIndicator`（`WA_StyledBackground`、鼠标穿透、
  位于按钮下层），用 `QPropertyAnimation(..., b"geometry")` 190ms `OutCubic` 滑动；
  布局/缩放/首次显示静默对齐；重复当前项不启动动画；待机零动画。
- 新增 `ui/widgets/spinner.py`：`SpinnerOverlay`（延迟 80ms 显示、16ms 转圈、
  不透明表面底避免内容透底、`pump()` 约 14ms 节流、不可见宿主不启用）与
  `pump_ui_events()`（`ExcludeUserInputEvents`）。
- 任务表/任务日志/日志页加载时显示遮罩；`main_window` 新增 `_ui_load_depth`、
  日志重载与任务日志回填的 busy/pending 合并；分块回填每 50 行泵事件；加载期间
  暂停 `_drain` 与任务刷新定时器；`LogPage.reload` 在遮罩分块启用时每 50 行泵事件。
- 新增 `test_seg_animation_spinner.py`（41 项）。

### 修复 C：提升目标与包内顶层同名时的第二类冗余嵌套（`extraction/post.py`）

- 真机 2026-12-18：源 `X\X.7z.001`（下载目录与包内顶层都叫 `X`），默认中间输出
  `X\X.7z`，提升目标 `promote_to = X`；普通提升把包内顶层搬到 `X\X`。上一版
  `_collapse_same_name_nesting` 只覆盖 `same_place`（`dest == output_dir`），这类
  `dest != output_dir` 没被消掉。
- 修法：`delete_src=True` 正常回收源文件/分卷、清掉空中间输出目录之后，若提升
  出来的目录是 `promote_to` 的直接子目录、名称与 `promote_to` 完全同名（不分
  大小写），且 `promote_to` 顶层只剩这一个文件夹 → 调同一套
  `_collapse_same_name_nesting(promote_to)` 把内容搬回 `promote_to` 顶层，
  `promoted` 指回 `promote_to`，备注追加「（已消除同名多余嵌套 N 层）」；多层
  同名一并消。`promote_to` 里还有其它文件 / 源文件回收失败 / 不同名 / 冲突改名
  `name(N)` / `delete_src=False` 一律不动。
- 新增 `test_promote_parent_same_name.py`（15 项）。

### 修复 D：跨目录分卷归拢搬走等待任务锚点后原任务误判失败 + 合体分卷无人续解（`monitor/watcher.py`）

- 真机 2026-12-20（任务 #1931/#1932）：两个伪装 mp4 各装一半跨卷 zip，分别解出
  `A_out\X.zip`（末卷）与 `B_out\X.z01`（首卷）。A 先进入等待（`_split_pending`
  锚点 `A_out\X.zip`）；B 解出首卷后追溯处理，在 `_volume_ready` 里把
  `A_out\X.zip` 归拢到 `B_out\`，合体分卷齐了，但旧实现三处叠加导致永远解不出：
  - A 的 `pending.anchor` 仍指旧路径 → 下一轮 `_split_recheck` 见锚点消失，把 A
    标 failed（“跨目录分卷等待中源文件或分卷锚点已消失，已中止自动归拢”）；
  - `_trace_produced` 先 `_traced_put` 再 `_handle` → `_handle` 的 traced 去重
    守卫直接 `return "done"`（先写后查），defer 后也没人再调；
  - `_handle` 的 volume_ready 归拢后只 defer，追溯产生的压缩包不在监听表层，
    没有下一轮轮询复判到齐。
- 修法：
  - 新增 `_retarget_split_pending_on_move`：`_gather_and_consolidate`（及百度清单
    `_consolidate_cross_dir_volumes`）每搬一个文件，把 `_split_pending` 里指向该
    旧路径的 anchor 改到新路径、清 `last_check`、置 `retry_pending`，让原等待任务
    下一轮直接在新位置重试；成功照常落终态 done + 写 `output_dir` + 回收原源文件。
  - 新增 `_split_pending_adopts_series`：追溯首卷缺末卷时若有等待任务锚点已归拢
    到同目录同系列，则 defer 交给该任务，避免重复解压；无等待任务接手时，本轮
    归拢后立即复判一次 `volume_ready`，到齐就继续解压。
  - `_split_recheck` 成功时 `error=""` 清掉等待期旧错误文案（`update_task_state`
    对 None 字段不落库，必须空串覆盖）。
  - `_trace_produced` 不再提前写 `traced`，交给 `_handle` 进入解压前自己
    `_traced_put`。
- 新增 `test_split_crossdir_adopt.py`（21 项）；真实 33GB 两段伪装文件按事故
  顺序复现：自动归拢续解成功，最终 44 个文件 33.17GB，源文件正常回收，任务终态
  done 无错误文案。

### 修复 E：拖放解压同名多余嵌套（`ui/main_window.py`、`extraction/post.py`、`extract.py`）

- 真机 2026-12-20：拖放合体后的 `X.zip` + `X.z01` 进程序，拖放路径 `promote_to=None`
  （有意不把不同名顶层文件夹抬到源文件旁），后处理只删源不提升；拖放
  `output_dir` 按源文件名去扩展名 = `...\X`，包内顶层也是 `X` → 解出
  `...\X\X\...`，多一层无效外壳。
- 修法：拖放 `args` 增加 `promote_to_output_dir=True`；`build_post_actions(args,
  output_dir=None)` 在该标志且 `promote_to` 为空时把 `promote_to` 设为
  `output_dir` 本身，复用 `promote_extracted_content` 的 `same_place` 分支：只消
  「输出目录顶层唯一文件夹与输出目录完全同名」的嵌套（多层一并消），不同名顶层 /
  多条目 / 有顶层文件保持原样；`extract_one` 调 `build_post_actions(args, out_dir)`
  传入实际输出目录；拖放默认不删源的行为不变。
- 新增 `test_drop_same_name_collapse.py`（14 项）。

### 测试

- 全量离线套件：**243** 个测试文件，4 个已知失败（`test_dead_share_flow`、
  `test_need_code_gate`、`test_pyzip_subprocess`、`test_ui_widgets_m2`）。
- 相关 promote / split / volume / traced / drop 测试全部通过；真实 33GB 复现与
  拖放同名包真实 7z 用例通过。

## [2.2.87] - 2026-12-18

> 本次小版本按「改动文件数」累加：v2.2.80 + 7 个源文件
> （`monitor/watcher.py`、`baidu/manifest.py`、`baidu/task.py`、`monitor/clipboard.py`、
> `ui/window/share_flow.py`、`ui/main_window.py`、`ui/dialogs/common.py`）。

### 修复 A：Chrome 保存对话框直写文件时的「落盘空窗」半截文件被解（`monitor/watcher.py`）

真机 2026-12-17：`合集8698_1217_231729.rar`（Chrome 保存对话框下载，直接写目标
文件名、没有 `.crdownload` 同伴）出现时是 0 字节，程序立刻开工 → 7z/WinRAR 对着
0 字节报「不是压缩包或已损坏」→ failed + 回退中间目录；5 秒后 Chrome 才写出 526
字节（RAR5 加密头）。失败兜底 `_download_warm` 首调 `prev=None`、size≠0、无同伴
→ 判不热 → 当终态失败。

- 新增落盘稳定闸门 `_settle_gate`：新出现文件 0 字节 / 比上次变大 / 稳定不足
  `SETTLE_SEC`(3s) → 静默 defer（不解压、不建任务、不记日志、不发通知、不发队列
  消息、不进 seen）；稳定够久才交给 `_handle`；首次见到即非 0 的文件不拖延；
  任何异常一律放行。`_poll` 初次扫描与新出现文件两条路径接线。
- `_handle`：0 字节文件静默返回 `"defer"`（拖入等其它入口也兜住）。
- `_handle`：解压尝试开始时把源文件身份（size+mtime）写进 `_hot_sig` —— 失败
  兜底 `_download_warm` 据此判断「解压期间又长大了」→ 有界热重试（修掉
  `prev=None` 首见盲区，不改其「不看 mtime」的原取舍）。

### 修复 B：连续复制「提取码 ↔ 链接」按复制顺序配对 + 提取码小窗智能粘贴

真机 2026-12-18 19:00：复制顺序 `tqnq` → 图床链接1 → `2ptq` → 图床链接2（间隔
很短）。抓图床/解码/抓分享页耗几十秒：链接1 处理时按「最近 120s 内最新 4 位文本」
套上了后面才复制的 `2ptq` → verify `errno=-9`；链接2 处理时 `since_ts=上一条记录
时刻` 又把更早复制的 `2ptq` 排除 → 「未找到可用候选」→ 无码探测 → 弹提取码小窗；
小窗里带杂文本的剪贴板被 4 位校验器整条拒掉，Ctrl+V 没反应。

- `baidu/manifest.py` 新增 `fresh_code_for_link(history, link_ts, used_ts, ttl, now)`：
  以「链接被复制那一刻」为锚点，按复制顺序配对、一个码只用一次——先码后链取
  link_ts 之前最近的未用码；否则取之后最早的未用码。两种复制习惯都各归各位，
  处理延迟多久都不影响。
- `monitor/clipboard.py`：worker 记当前项的复制时刻（`text`=该文本捕获 ts；
  `image` 队列项改为 `("image", image, ts)`）→ `_dispatch_baidu_share` 把 ts 随
  raw 存进 `_share_link_ts[raw]`（签名不变，旧单参替身兼容）→ `_handle_baidu_share`
  有锚点走 `_ordered_code_for_link`（`code_source="paired"`），无锚点（拖入/直接
  调用/旧路径）仍走旧 `since_ts` 口径（`code_source="recent"`）。
- `ui/window/share_flow.py` / `ui/main_window.py`：`paired` 视为权威来源（手动
  Alt+2/Alt+3 不再把配对好的码当猜测重查丢弃/覆盖）。
- `ui/dialogs/common.py`：`_CodeLineEdit` 智能粘贴（Ctrl+V / Shift+Insert / 右键
  「粘贴提取码」）用 `extract_share_code_from_text` 从任意剪贴板文本抠 4 位码
  （整段 4 位、「提取码/密码/pwd/code…」后 4 位、含中文文本里唯一 4 位独立
  token；纯英文不猜）。

### 测试

- 新增 `test_settle_gate.py`（37 项：闸门单元 / 假钟 `_poll` 集成断言等待期零
  日志零通知零队列消息 / `_handle` 0 字节静默 defer / 解压开始记录身份 / 源码
  接线）。
- 新增 `test_code_link_pairing.py`（63 项：配对矩阵含两种顺序/已用码/TTL/畸形、
  `_handle_baidu_share` 两条链接配对与第三条无候选、无锚点旧口径回归、文本内嵌
  码优先、`_effective_share_code` 认 paired、`_CodeLineEdit` 智能粘贴全分支）。
- `test_download_warm_retry.py` 保持原样全过；`test_long_path_output_count.py`
  的 A1「复现」检查改为按本机 `LongPathsEnabled` 自适应。
- 全量离线套件：**238** 个测试文件，4 个已知失败（`test_dead_share_flow`、
  `test_need_code_gate`、`test_pyzip_subprocess`、`test_ui_widgets_m2`）。

## [2.2.80] - 2026-12-16

> 本次小版本按「改动文件数」累加：v2.2.79 + 1 个源文件。

### 修复：提升阶段消除「完全同名的多余嵌套」（a/a/...）

- 真机案例：源 `341.5.mp4` 解到 `E:\test\341.5`（输出目录 = 源去扩展名同名），
  包内顶层文件夹也叫 `341.5` → 解完是 `E:\test\341.5\341.5\<内容>`。提升阶段
  `promote_to` 拼出的 `dest` 正好就是 output_dir 自己 → 判成 `same_place`（内容
  已到位）→ 原样保留，多出一层永远没用的同名外壳。
- 新增 `_collapse_same_name_nesting(output_dir)`（`extraction/post.py`）：
  - output_dir 顶层**恰好只有 1 个文件夹**、且与 output_dir **完全同名**（不分
    大小写）→ 把它当多余外壳：外壳先改名让出原路径（多层同名时里层子目录也叫同名，
    改名后里层才能落回原路径），把内容逐个搬上来，删掉临时空壳；
  - 搬完若又是「唯一 + 同名」继续，多层同名一并消（最多 32 层）；
  - 某层除了同名里层还有别的东西 → 停手，不冒险搬；
  - 任何异常不外抛（搬一半时尽量收回空壳 / 改名回原名）。
- `promote_extracted_content`：`same_place` 分支命中上述条件时调用它，消除了就把
  `promoted` 指回 output_dir 本身，备注追加「（已消除同名多余嵌套 N 层）」。
- 不同名 / 不止一个条目 / 顶层还有文件：行为与旧完全一致。

### 测试

- 新增 `test_promote_same_name_nest.py`（25 项：单层 / 三层同名、`delete_src=True`
  只回收源文件不回收 output_dir 且 hook 被调、不同名回归、同名但里层还有别的东西
  只消一层、同名但顶层有文件不提升、`Foo/foo` 大小写视为同名、空壳与停手边界）。
- 既有 7 个 promote 相关测试全过；全量离线套件：**236** 个测试文件，4 个已知失败
  （`test_dead_share_flow`、`test_need_code_gate`、`test_pyzip_subprocess`、
  `test_ui_widgets_m2`）。

## [2.2.79] - 2026-12-16

> 本次小版本按「改动文件数」累加：v2.2.77 + 2 个源文件。

### 修复：WinRAR 兜底只对 zip 生效（7-Zip 打不开的 RAR 直接失败）

- `service.py`：WinRAR 兜底的条件去掉 `detected_format == "zip"` —— 7-Zip 打不开
  的 RAR（例如带 64KiB 前缀的 RAR）过去会直接失败退出，不会尝试 WinRAR；现在任何
  格式只要 7-Zip 报「打不开归档」类错误都会走 WinRAR 兜底（仍受开关 / 本机安装门控）。
- 多段伪装 ZIP 的 `strip_embedded_zip` 剥离收窄为仅 `is_polyglot` 且格式为 zip 时
  执行；后续纯 Python zipfile 兜底仍由 `_python_can_open` 把关（RAR 不会误进）。

### 修复：WinRAR 进度卡在「进行中」/ 0%

- `_total_bytes`：zipfile 打不开后（RAR 必然打不开）用同目录 `Rar.exe l -p- -c-`
  汇总行取未压缩总大小（中文 / 英文本地化输出都已适配），拿到总量后 WinRAR 解压
  期间按输出目录增长映射真实百分比；`Rar.exe` 缺失、调用失败、解析失败一律返回
  None（保持旧的忙碌态，不外抛）。zip 仍走 zipfile、不启动子进程。
- `extract` 进度循环：只有真正暂停过（`pauser.is_paused()`）才重置进度计时——旧代码
  每轮 0.1 秒都把 `last_progress_t` 刷成 now，`now - last_progress_t >= 0.5` 永远
  不成立，带 pauser 时 ratio 一次都不计算、进度条卡 0%。

### 测试

- 新增 `test_winrar_total_and_progress.py`（16 项：service 门控 3 查 / `_total_bytes`
  中文与英文 Rar 输出样例 / 缺 Rar.exe / 异常 / 无汇总行 / zip 不调 Rar /
  带 pauser 时仍上报 0.25 进度且单调 / pauser 注册注销成对 / 真 Rar.exe 冒烟）。
- 全量离线套件：**235** 个测试文件，4 个已知失败（`test_dead_share_flow`、
  `test_need_code_gate`、`test_pyzip_subprocess`、`test_ui_widgets_m2`）。

## [2.2.77] - 2026-12-14

> 本次小版本按「改动文件数」累加：v2.2.76 + 1 个源文件。

### 修复：解压进度条很僵硬（只有 0% → 50% → 99% 几档）

不是 7-Zip 进度机制的问题，也不是算力被解压占满，而是进度**量错了东西**：

- 旧实现 `ratio = _dir_size(输出目录 st_size 之和) / 未压缩总量`；
- 7-Zip 建输出文件时**先把文件长度设成最终大小（预分配）再写数据**，`st_size`
  一开文件就是满的 → 500MB 两文件包实测轨迹 0% → 50.0% → 100%（每开一个文件
  跳一次）；`min(0.999, …)` 让最后一档显示成 99%~100%。

修法：

- 7z 解压参数加 `-bsp1`：用 7-Zip 自己按「已处理字节」算的百分比（同一 300MB
  LZMA2 包实测每 ~0.2s 一档：0/10/25/41/58/75/90/99，跨文件连续）；
- 读 stdout 改 `read1()` + 按 `\r` / `\n` 字节切片段（原 `for raw in proc.stdout`
  按 `\n` 切行，而 7z 进度只用 `\r` 分隔、大文件中途可以几秒没有 `\n`，会攒到
  结束才一起吐）；只可迭代的测试替身仍退回逐行；
- 百分比片段只喂进度、不进日志（失败时原始输出不再夹百分比碎片，
  `Wrong password` 等匹配照旧）；
- 轮询 0.25s → 0.1s；有 7z 百分比后不再每轮扫输出目录（大目录反复 stat 也省了）；
  还没收到进度行时仍退回目录体积估算。

备注：WinRAR 引擎后台模式无 stdout 进度可读，仍是目录体积估算（WinRAR 流式写、
不预分配，不会出现台阶）；Python zipfile 引擎同理不预分配。

### 测试

- 新增 `test_7z_progress_bsp1.py`（15 项：源码接线 / 百分比推进 0.25→0.55 /
  单调不回退 / argv 带 `-bsp1` / 进度在进程结束前实时上报 / 失败时密码错误仍
  识别且日志无百分比碎片 / 无进度行退回目录体积估算）。
- 真机引擎实跑 300MB LZMA2 包：0 → 11 → 26 → 42 → 59 → 76 → 91 → 100。
- 全量离线套件：**234** 个测试文件，4 个已知失败（`test_dead_share_flow`、
  `test_need_code_gate`、`test_pyzip_subprocess`、`test_ui_widgets_m2`）。

## [2.2.76] - 2026-12-14

> 本次小版本按「改动文件数」累加：v2.2.73 + 3 个源文件。

### 新增：解压时在任务栏按钮上显示进度

任务栏里的 AutoUnpacker 按钮显示 Windows 原生进度覆盖（`ITaskbarList3` 的
`SetProgressState` / `SetProgressValue`），与下载软件一样，解压结束自动消失。

- 新增 `ui/taskbar_progress.py`：`TaskbarProgress` 封装 `QWinTaskbarButton`
  （Qt 5.15 自带，无新依赖）。
  - `ratio` 0..1 → 进度条 + 百分比；`ratio=None` → 不确定进度（忙碌）；
  - 主窗 / 精简小窗都藏在托盘时只记状态，窗口重新显示时 `reapply` 补上
    （藏在托盘再唤出来、主窗 ⇄ 精简小窗切换，进度不丢）；
  - 每个顶层窗口各自一个按钮；QtWinExtras 不可用 / 句柄未建 / 内部异常
    一律静默 no-op，绝不影响解压主流程。
- `main_window.py`：`_drain` 的三个进度分支（`progress_start` / `progress` /
  `progress_done`）在更新状态栏的同时更新任务栏进度；显示窗口后补一次 `reapply`。
- `ui/compact/window.py`：精简小窗 `showEvent` 补一次 `reapply`。
- `AutoUnpacker.spec`：`hiddenimports` 加 `PyQt5.QtWinExtras`（惰性 import，静态
  分析看不到；不加进 exe 后会静默没有任务栏进度）。

### 测试

- 新增 `test_taskbar_progress.py`（29 项：百分比 / 不确定态 / 越界钳制 / clear /
  隐藏只记状态 + reapply / 同窗复用 / 异常吞掉 / 缺模块降级 / 句柄懒创建 /
  主窗接线 / 选窗逻辑 / spec hiddenimports / 精简小窗 showEvent /
  真实 QWinTaskbarButton 冒烟）。
- 全量离线套件：**233** 个测试文件，4 个已知失败（`test_dead_share_flow`、
  `test_need_code_gate`、`test_pyzip_subprocess`、`test_ui_widgets_m2`）。

## [2.2.73] - 2026-12-14

> 本次小版本按「改动文件数」累加：v2.2.62 + 11 个源文件。

### 修复：二维码解码「一个引擎抛异常，整条链路就放弃」

粘一张二维码截图后日志只有「解码失败: '0.0' is 0」+「未识别到内容」。原因不是图
不能解，而是 cv2 的 QRCodeDetector 排在第一位、且整个函数只有最外层一个 try：
cv2 内部抛一次（OpenCV 4.13 新版检测器的类型/参数校验异常），后面的 pyzbar 与
二值化兜底根本没跑。

- 每次「引擎 × 尺度 × 变体」各自 try/except，失败只记录、继续下一个；
- 引擎顺序改为 pyzbar 优先（对截图/模糊/圆角模块更稳），cv2 单码 + 多码后置；
- 变体扩充：原图按大小自适应放大 1~4 倍、Otsu、Otsu 反色、自适应二值（31/51）、
  反色、中值去噪；超大截图先缩到 1600 再处理（避免 20s 解码超时）；
- 子进程把「哪个引擎炸了」带回主进程（每进程记一条「部分引擎异常（已自动改用
  其它引擎）」）；
- 全部引擎都失败时把图留一份到 `logs/qr_fail_last.png`（只留最近一张）。

### 实验性 UC 链路（无头运行 / 站点内登录 / 接口下载）

- **登录 ticket 交换**：CAS 登录成功后站点把 service ticket 交给父页面，顶层打开时
  会丢。现在在登录页接管 `window.postMessage` 截获 ticket，再在 fast.uc.cn 里
  `POST /api/info {"st":...}` 换网页端会话，登录成功率与体验都正常了。
- **站点内登录侧边栏**：移除旧的顶层手机号/验证码助手（它过不去），改为在分享页
  里打开站点自己的登录弹层，并提供「手机登录」标签自动切换（异步渲染，带一次重试）。
- **接口下载**：`② 全部下载` 改为直接调 `transfer/download` 接口拿直链，不再模拟
  页面点击；需要提取码时自动弹窗、填码通过后自动续跑。
- **站内下载与进度**：直链交给 QWebEngine 自己的会话下载（带 Cookie），支持
  保存目录、进度百分比、完成/中断提示；未登录时直接取消并引导登录。
- **提取码自动填**：像百度链路一样，优先用「最近 120 秒内复制的 4 位码」，
  取不到才弹小窗；自动填错会提示并转手动。
- **无头运行开关**（实验性 → UC → 「UC 无头运行」）：勾选后不显示 UC 窗口，只在
  后台跑登录态/接口/下载；窗口打开默认最大化，并传递下载目录。

### 修复：开机时长被截断导致临时密码被判成「上次开机」

`GetTickCount64` 没声明返回类型时 ctypes 按 32 位有符号 int 处理，开机超过 24.8
天后 tick 被截断，算出来的「开机时间点」每次差 49.7 天，临时密码被误判为上次
开机、全部丢弃。补上 `restype = c_ulonglong`。

### 新增：UC 独立调试器（uc_debug/，不含抓包产物）

复用主程序真实模块的独立调试入口，含手动登录抓包（Playwright 版 / CDP 旁听版）
与说明文档。抓包产物（含 Cookie/短信验证码）不进仓库。

### 测试

- 新增 `test_qr_engine_isolation.py`（21 项：引擎抛异常仍由下一个引擎解出 / 抛一次
  不打断后续变体 / 全异常不抛 / 引擎顺序 / 异常摘要 / 子进程诊断 / 失败图留档 /
  真实引擎冒烟）。
- 实验性登记项新增一行（无头开关），两处「实验性登记数量」断言同步 8 → 9。
- 全量离线套件：**232** 个测试文件，4 个已知失败（`test_dead_share_flow`、
  `test_need_code_gate`、`test_pyzip_subprocess`、`test_ui_widgets_m2`）。

## [2.2.62] - 2026-12-07

> 本次小版本按「改动文件数」累加：v2.2.55 + 7 个源文件。共 7 组修复。

### 修复：输出路径超过 260 字符（MAX_PATH）导致整包报「解压出错」

深层嵌套包解出后，目标文件路径可能超过 Windows 的 260 字符上限：
目录 247 字符 + 文件名 19 = 267 → `shutil.move` 报 `[Errno 2]`，整包被判失败
（其余文件其实都搬成功了）。

- 新增 `post.long_path()`：`\\?\` 前缀（NT 命名空间入口，无需改注册表/重启；
  UNC 走 `\\?\UNC\...`），`exists_long()` 做长路径安全的存在性判断。
- `move_to_output` / `move_file` / `move_result_dir` / `_merge_dir` / 提升移动
  全部改走 `long_path`；`unique_dest_path` 用 `exists_long`（避免选到已占用名字）。
- 单文件 `OSError` 改为「记日志、跳过、继续」，只有全部失败才抛出。
- `remove_empty_dirs` / `stamp_output_now` / `_check_size` 对长路径容错。

### 修复：输出子路径超长时统计不出产出（明明解出来了却判「未产出」）

输出目录本身 241 字符、里面的文件 297/309 字符时，`rglob` 能列出条目但
`p.is_file()`（裸路径 `os.stat`）返回 False → 产出数成 0 → 回退 + 保留源文件。

- 新增 `post.walk_files()`：`os.scandir(long_path(...))` 递归 + DirEntry 句柄判定；
  `service` 的 `final_files` / `_check_size`、`post` 的 `remove_empty_dirs` /
  `_dir_has_files` 全部改用它。

### 修复：零产出被记成「完成」（文件原样躺着、再也不会重试）

整条链路跑完但输出目录 0 个文件（典型：内层 zip 需要密码没解开）时，
`success=True` + `extracted_files=[]` + `error=None`，watcher 的完成闸门没走
`is_clean_success`，于是任务记为 done、文件保留、不再重试。

- `service`：零产出 → `success=False`、`incomplete=True`、带可读原因。
- `watcher`：完成闸门改用 `is_clean_success(result)`；失败分支缺原因时补文案。

### 修复：下载器「先建文件后写内容」空窗导致的假失败（失败记录还会一直留着）

下载器（Chrome「另存为」直接写目标文件名）会先建出 0 字节文件、随后才写入，
此间解压必然「不是压缩包或已损坏」；失败行 file_size=0，几秒后同名文件其实能解。

- 新增 `_download_warm()`：0 字节 / 与上轮相比变大 / 同目录有
  `.crdownload/.part/.downloading` 同伴 → 判定「还在写」，错误按有界重试处理
  （不落失败记录、不弹通知）；刻意不看 mtime（杀软碰时间戳不该触发重试）。
- 成功后 `db.clear_failed_siblings()` 删掉同目录同名的 failed/canceled 历史行
  （连同日志索引），队列里不再出现「明明解开了却显示失败」。

### 优化：分享链路阻塞 UC 链接 + 百度拉起尾部白等 4.5 秒

连粘两条百度链接再粘一条 UC 链接时，UC 的网页要等半分钟才开：剪贴板只有
一个工作线程，`_handle_baidu_share` 的抓页（timeout 8s）同步阻塞在后面。

- 新增 `_dispatch_baidu_share()`：只做本地判定，抓页交给独立单线程队列，
  立即返回；同链接去重，解析在途仍计入「分享输入在途」。
- `_maybe_process_url` / `_handle_decoded_texts`：**UC 先判**（零网络）再派发百度。
- `commit_download` 复核循环：首轮立刻查、其后最多 2×0.5s（旧为固定 4.5s）。

### 修复：网址本身是二维码图片时，日志不记来源网址

IPFS/CDN 图片链接里是二维码时，日志只有「网址是二维码图片，解码: …」，看不到
来源网址，用户误以为程序没收到。

- 日志改为「网址是二维码图片（<来源网址>），解码: <内容>」，超长截断。

### 修复：同一文件被并发解压两次 → 两个 7-Zip 抢输出文件

手动重试与监听重扫同时触发同一个 8.4GB 包，第二个 7-Zip 想覆盖第一个正在读的
7.7GB zip → `Cannot delete output file`，重试只隔 2 秒，整包判失败。

- `ExtractService` 增加进程内「同一源文件在途」集合 + `extraction_in_flight()`；
  重复触发直接返回 busy，不再开第二个 7-Zip。
- `watcher` 在建任务行之前预检，命中即 defer；busy 结果进失败分支也只记一行、
  任务标 canceled。
- 大文件（≥256MB）输出文件被占用改为 15s/60s/180s 退避，退避期间直接 defer；
  小文件保持原节奏。

### 测试

- 新增：`test_polyglot_zip64_detect`（20）、`test_baidu_reseen_same_path`（11）、
  `test_download_warm_retry`（21）、`test_share_async_dispatch`（11）、
  `test_qr_url_source_log`（5）、`test_long_path_move`（12）、
  `test_zero_output_not_success`（13）、`test_long_path_output_count`（9）、
  `test_no_duplicate_extract`（10）。
- 全量离线套件：**231** 个测试文件，4 个已知失败（`test_dead_share_flow`、
  `test_need_code_gate`、`test_pyzip_subprocess`、`test_ui_widgets_m2`）。

## [2.2.55] - 2026-12-01

### 修复：ZIP64 多段伪装包漏检 / 无法剥离（5GiB 级 mp4 伪装包全不处理）

同一上传者的三套「真 MP4 头 + 尾部内嵌 ZIP」（不是新加密，就是老伪装手法）：

| 文件 | 大小 | 内含 |
|---|---|---|
| `2.mp4` | 4.51 GiB | `26.11 魂魄妖梦.jpg`（4.66 GB） |
| `0.1.mp4` | 4.90 GiB | `0.1.jpg`（5.13 GB） |
| `0.2.mp4` | 4.82 GiB | `0.2.jpg` |

`zipfile` 都能正常列出条目，程序却连「发现压缩包」都不打。根因是 **ZIP64**：
归档超过 4 GiB 时，经典 EOCD 把 `cd_size` / `cd_off` 写成 `0xFFFFFFFF` 占位符：

- `formats._zip_eocd_within_file`（`_confirm_polyglot` 的廉价护栏）按占位符算
  `0xFFFFFFFF + 0xFFFFFFFF = 8.59 GB > 文件 5 GB` → 判「越界」→ 整包漏检；
- `post.strip_embedded_zip` 同样按占位符算起点 → 负数 → 返回 `None`。

修复：

- 新增 `formats.zip_eocd_layout()`：统一解析 EOCD 布局，占位符时改读
  `PK\x06\x06` 记录；**ZIP64 时锚点取 ZIP64 EOCD 的位置**（不是经典 EOCD）——
  两者差 76 字节（记录 56 + 定位符 20），用错基准会多切 76 字节 junk、条目
  `header_offset` 变负（实测 -76）、7-Zip 直接 `rc=2`。与 CPython `zipfile`
  内部 `concat = 定位点 - size_cd - offset_cd` 完全一致。
- `_zip_eocd_within_file` / `strip_embedded_zip` 共用该布局，逻辑只此一份。
- 占位符且找不到 ZIP64 记录的仍 fail-open，不误伤正常文件。

真机验证：`2.mp4` / `0.1.mp4` 剥离后 7z `rc=0`、解出内层 jpg；内层 jpg 自身
又是多段伪装 ZIP，继续按新逻辑穿透。

### 修复：同名文件重新下载到同一路径后被永久跳过（既不报错也不解压）

真机（同日 22:04~22:05）：`E:\test\1\261201.7z.001`（491,782,144 B）与
`261201.7z.002`（327,183,106 B）下完后原样躺着，日志里连「发现压缩包」都没有，
任务表也没有记录。这对文件名在 21:48/21:51 已经下载过一次（另一套内容，
`.001` 为 444,596,224 B）并解压回收；22:04 重新下载到**同样的路径**后，
百度清单模式（Tier-2）的 `_bt_seen` 只记路径、整个会话期不清 →
`key in seen` → 静默 `continue`，永远不再看。

修复（`watcher._baidu_poll`）：

- 新增 `_bt_seen_ident`：`{watch_key: {norm_path: (size, mtime)}}`。
- seen 命中时比身份：**大小变了**（同名重下/替换）→ 撤销记录，重新走稳定观察
  后正常解压；**大小不变、只有 mtime 变**（索引器/杀软/`copy /b` 碰过）→ 只
  更新记录的 mtime，绝不重走（与 Tier-1 的 `_size_changed` 同口径）。
- 身份读不到（文件消失/被占）或从未记录过身份的：沿用旧语义跳过并补记身份，
  使将来的大小变化仍能触发重走。

### 测试

- 新增 `test_polyglot_zip64_detect.py`（20 项）：ZIP64 占位符伪造、锚点必须是
  `PK\x06\x06` 位置、副本逐字节等于真起点切片、`header_offset` 非负、假 EOCD
  不产生坏副本、普通 ZIP64 与旧护栏不回归。
- 新增 `test_baidu_reseen_same_path.py`（11 项）：首现观察一轮 / 已处理不重复 /
  同路径大小变化必须重走 / 稳定后不重复 / 仅 mtime 变化不重走 / 旧内存态兼容。
- 全量离线套件：**224** 个测试文件，4 个已知失败（`test_dead_share_flow`、
  `test_need_code_gate`、`test_pyzip_subprocess`、`test_ui_widgets_m2`）。

## [2.2.54] - 2026-11-26

### 修复：嵌套层解压把目录层级摊平（79 个文件散在输出根，靠 `(1)(2)` 区分）

真机（穿透 16 层的那套）：外层 7z → `202603-04\<角色>\<多个 zip>`，每个 zip 里都是
`1.jpg … 18.jpg`。旧逻辑把每个嵌套归档解到独立临时目录后，按「相对该临时目录」的
路径并入输出根 —— 归档自己在输出树里的位置（`202603-04\庄方宜\`）被丢掉：

```
[输出] 目标同名已存在，另存为: 1 (1).jpg
[输出] 目标同名已存在，另存为: 1 (2).jpg   …（共 79 个散件）
[后处理] 顶层文件夹数≠1 或存在顶层文件，未提升
```

修复（`extraction/service._extract_inner`）：

- 队列项新增 `dest_base`：该归档的内容应落在输出目录的哪个子目录。首层为输出根；
  每往下一层累加「归档在本层解压目录里的相对目录」。`move_to_output` / `move_file`
  的目标改为 `输出目录 / dest_base`。
- **同一目录并列多个独立归档**时整组各自套 `<归档名>/` 子目录，避免同名互撞：

  ```
  202603-04\庄方宜\小动画\1.jpg
  202603-04\庄方宜\庄方宜\1.jpg
  202603-04\绯英\小动画\1.jpg
  ```

- 单个归档仍按旧行为直接落位（不多套一层）；同一套分卷的兄弟卷
  （`base.z02` 之于 `base.z01` / `base.zip`）不算「并列」，payload 照旧落平。

### 测试

- 新增 `test_nested_keep_hierarchy.py`（14 项，真 7z 造包跑完整流水线）：
  子目录层级保留 / 并列归档各自成目录且零 `(1)` 重命名 / 单归档不变 /
  分卷兄弟不触发套目录 / 源码接线。
- 全量离线套件：**222** 个测试文件，3 个已知失败（`test_dead_share_flow`、
  `test_need_code_gate`、`test_ui_widgets_m2`）。

## [2.2.53] - 2026-11-23

### 修复

- **同一归档被解出两份**（真机 21:35，10GB 游戏 `Hilichurl's Ambition` 出现两处拷贝）
  WinRAR 只认扩展名，遇到 `.mp4` 里装着 zip 时会拒收，程序为此在**源文件同目录**
  建一条硬链接 `xxx.mp4.au_winrar_xxxx.zip` 给它「换个名字」—— 而那个目录正是
  监听目录。监听线程把这条临时硬链接当成**新压缩包**，另起一条流水线再解了一遍：
  原 mp4 解到 `输出目录\<成品>`，临时 `.zip` 那条还「提升」到了监听根，于是同一
  份内容出现两份。
  - `_winrar_friendly_path` 的临时硬链接改放与源同盘的 `<盘符>:\ExtractTemp`
    （与解压服务临时根同口径），绝不再落进用户 / 监听目录；跨盘或建链失败仍退回
    系统临时目录复制。
  - 监听侧加「内部临时产物」闸门：文件名含 `.au_winrar_` 的一律跳过（兜住历史残留
    与将来同类产物），日志记一行「跳过本程序的临时解压产物（避免同一内容被解两份）」。
- **拖入多个「同一套分卷的不同段」时并发抢文件**（真机 19:33：三个 mp4 分别装着
  同一套 span-zip 的 `.z01` / `.z02` / 末卷 `.zip`）
  拖放原本「一个文件一个线程」，三条流水线并行去解同一套卷，互相占用 / 移动：
  一条报「输出时间戳部分校准失败（WinError 32 另一个程序正在使用此文件）」，
  另一条因那一刻缺卷被 7-Zip 报成「密码错误」。
  - 新增拖放解压串行闸（同一时刻只跑一条拖放流水线，其余记「排队等待」）。
  - 缺卷类失败（`Missing volume` / `Unexpected end of archive` /
    `Cannot open the file as`）自动延后重试 2 次（6s、12s），等兄弟卷产出后整包重解。
  - 时间戳校准遇占用（WinError 32/33）短重试 3 次；仍失败时措辞改为
    「输出时间戳未校准（不影响解压；文件可能正被其他程序占用）」，不再记 error。
- **排队中的分卷误报「未知错误」失败**（真机 20:50）
  先跑的那条成功并回收了整套源卷，队列里排着的另一卷随后启动、源文件已不存在，
  `extract_one` 返回 None → 旧文案一律报「未知错误」并弹失败通知，看起来像把已经
  解出来的东西又回档了。
  - 拖放路径在「开始前」「排队取得门闸后」各查一次源文件存在性：不存在就记一行
    「源文件已不存在（可能已被同批次的解压回收），跳过」并把任务记为完成；
    失败分支同样区分，只有真失败才报错。

### 测试

- 新增 `test_baidu_gone_revive.py`（23 项，gone 不再终态）。
- 全量离线套件：**221** 个测试文件，4 个已知失败（与之前相同）。

## [2.2.52] - 2026-11-22

### 修复：「网盘任务从列表移除但历史未确认」把任务永久判死（下完也不解压）

真机现场（`E:\test\新建文件夹_20261120_172536`，三个 17~18GB 的文件）：

```
18:00:19 [实验性] 网盘任务出错（error_code=1000001）：…（用户手动暂停过下载，
          error_code 只是客户端的「上次错误」留存标记，不影响跟踪）
18:12:48 [实验性] 网盘任务从列表移除但历史未确认：…-3.mp4
          ← 这一拍历史行还没落库 → 判成 gone（终态）
之后：-3.mp4 已经完整（17.47GB）躺在盘上，但再也没人处理
```

两层原因：

1. **gone 被当成终态**：`observe_tasks` 只在「任务消失的那一拍」查一次历史；客户端
   写历史行有延迟（暂停/续传后的历史口径也不同），一次没查到就永远不再复查。
   而 `_baidu_poll` 只处理 `state=="done"`，历史补录又因为「同路径已跟踪」被跳过 ——
   这个文件从此完全脱离视野。
2. **只看客户端库，不看磁盘**：文件是否下完，磁盘本身是权威事实（无
   `.baiduyun.p.downloading` 后缀 + 大小与清单一致）。

修复：

- 新增 `_disk_complete(local_path, size)`：无未完成下载后缀、非 0 字节、大小
  ≥ 期望的 99% ⇒ 已下完（也兼容「记录里是 `.downloading` 名字、正式文件已改名」）。
- `observe_tasks` 判定「消失即完成」时：先查历史，**查不到再看磁盘**；
- **gone 不再是终态**：每一拍对 `state=="gone"` 的条目复查一次（历史命中或磁盘完整
  就复活成 `done`），日志重写为「网盘任务完成（历史未记录，按磁盘文件确认）」。
- gone 的日志补一句「每轮会再按历史/磁盘复查，下完即补处理」，不再让人以为是死局。

### 测试

- 新增 `test_baidu_gone_revive.py`（23 项）：`_disk_complete` 口径（完整/半截/带
  下载后缀/改名后）/ 消失时磁盘兜底 / 还在写就继续等、写完自动复活 / 历史迟到也复活 /
  半截文件绝不误判完成 / 正常完成路径不变 / None 与空列不崩。
- 全量离线套件：**221** 个测试文件，4 个已知失败（与之前相同）。

## [2.2.51] - 2026-11-20

### 修复：填错提取码后重新复制，仍被迫再按一次 Alt+2

真机现场（22:09–22:10）：

```
22:10:08 [分享] 自动准备分享下载…: .../s/1h7daqysk7ZLD2yBxO8srDw
22:10:10 [通知] 分享下载失败: 提取码校验失败（errno=-9）：提取码可能不正确
22:10:29 [通知] 重复的分享链接: 本次运行已拉起过该分享，已拦下…
         （用户改好提取码重新复制，第一次 Alt+2 被当成「重复」拦下）
22:10:34 [分享] 已确认（第二次 Alt+2），强制再次拉起      ← 白按了一次
```

根因：d7「本次运行已拉起过」计数在起 worker **之前**同步计入，而提取码错误是
worker 里 `prepare_share` 才发现的；失败路径没有撤回这次计数 —— 于是一次**根本
没发出去**的尝试被当成「已拉起过」。

修复：**只要全程没真正发出唤醒，就撤回本轮计数**。

- `_pick_share_worker`：`fired` 守卫 + `_revoke_once()`；预检拦下、提取码错误、
  链接失效、用户取消挑选、准备/提交前失败都会撤回（日志写明原因）。
- `_invoke_share_worker`：同样在 finally 里撤回，用「本轮计入的 surl 出现在 url 里」
  确认归属，绝不误伤同一分享此前真正成功的拉起。
- `_revoke_share_launch(url, surl=None, reason="")`：支持原因文案，并**连带清掉**
  「该分享刚由手势拉起」的 30s 静默窗口与「待确认」布防 —— 否则改好提取码重新复制
  后，自动拉起会被当成上次意图的回声而跳过。
- 已发出唤醒后再失败（客户端未确认接单）**照旧保留**计数，避免重复下载。

### 测试

- 新增 `test_share_wrong_code_revoke.py`（18 项）：错码失败即撤回 / 改好后一次
  Alt+2 直接放行 / 死链与提交前失败同样撤回 / 已发唤醒的失败保留计数 /
  连带清理手势静默与布防 / 源码接线。
- 全量离线套件：**220** 个测试文件，4 个已知失败（与之前相同）。

## [2.2.50] - 2026-11-18

### 修复：`xxx.part1/2/3`（**无 `.rar` 结尾**）的 RAR5 分卷被拆开解压

真机现场（`[醉春楼汉化组]poko●●●`，10GB）：

```
xxx_rar.part1.baiduyun.p.downloading   ← 首卷还在下
xxx_rar.part2                          ← 已下完 → 19:49:43 报「密码错误」失败
xxx_rar.part3                          ← 已下完 → 19:50:59 再报一次
（19:58 part1 下完 → 被当独立 RAR 解 → 只回收 part1，part2/part3 变 6GB 孤儿）
```

`rar a -v4g xxx.part1 …` 造出来的卷名就是 `xxx.part1` / `xxx.part2` / …（**扩展名
本身就是 `.partN`**）。旧判据只认 `.partN.rar` / `.001` / `.z01` / `.r00`，于是每个
编号卷都被当成独立压缩包 → 中间卷报错刷屏、首卷也只按「单卷」消费。

修复分五层：

1. **命名判据**（`formats.py`）：`_is_volume_suffix` 认 `.partN$`；`_part_info`
   允许**没有结尾扩展名**；`detect_volumes_quick` 对这类名字返回
   「首卷 master=自己、其余 master=首卷」。顺带补齐 `.r00/.r01` 的
   `is_volume_name`（此前只有 `_volume_number` 认得）。
2. **不再误判为「改后缀的完整包」**：`is_fake_volume_name` 对 `.partN` 直接返回
   False —— 否则缺首卷时 part2/part3 会被当成「内容其实是完整包」而真的去解。
3. **解压层硬闸门**：`extract_one` 的「非首卷不解析」从 `is_non_first_rar_part`
   扩到 `is_non_first_volume`（覆盖 `.002` / `.z02` / `.r01` / `.part2` …，
   「改后缀迷惑」仍放行）。任何一层误传都不会再单独解开中间卷。
4. **回收不留孤儿**（`post.delete_source`）：除 `is_volume_file` 外，再按
   **系列键**兜一层 —— 同系列且本身是分卷名的文件一起回收；`xxx.rar` 与
   `xxx.7z` 这种「同基础名但不是分卷」的绝不牵连。
5. **同系列仍在下载就先不解压**（`formats.series_key` /
   `downloading_series_sibling` + `_handle` 闸门）：同目录里有同系列
   `.baiduyun.p.downloading` 时 defer（日志 60s 节流，不刷屏）；**试探解压失败
   但同系列仍在下载时不报「失败」**，只记「已保留源文件、下完再试」。

### 测试

- 新增 `test_volume_part_noext.py`（36 项）：命名判据 / 系列键 / 监听层两道闸门 /
  `extract_one` 硬闸门 / **真 RAR5 多卷端到端**（Rar.exe 造卷 → 去 `.rar` 尾巴 →
  从 part1 一次解开、全部卷被回收、无失败通知）/ 回收不过度。
- 全量离线套件：**219** 个测试文件，4 个已知失败（与之前相同）。

## [2.2.49] - 2026-11-18

### 改进

- **连续复制多条分享链接：后续链接不再被丢弃，改为排队 + 几秒抖动后自动拉起**
  （真机 10:22:38：连续复制两条链接，第二条落在第一条拉起的忙窗口里，旧行为只记
  一行「上一个拉起尚未结束，已跳过」就丢弃 —— 用户必须再按一次快捷键或翻日志才
  知道要手动补）。
  - 新增**自动队列** `_queued_auto_share_intents`（与手动队列分开存放）：
    `_queue_auto_share_intent()` 入队（按 surl 幂等去重、上限
    `QUEUED_AUTO_SHARE_INTENT_MAX`=8），`_pop_due_auto_share_intent()` 到点出队，
    `_drain` 在每个 200ms tick 里补执行。
  - **抖动**：队首第一次被问到时才定 `due_at = now + rand(3,7)s`（
    `AUTO_SHARE_GAP_MIN_SEC` / `AUTO_SHARE_GAP_MAX_SEC`），所以间隔是从上一条真正
    结束起算的几秒钟，而不是从复制那一刻起算 —— 两条链路不会挤在同一瞬间抢客户端。
  - **手动永远优先**：`_drain` 先补手动队列（用户的显式按压不吃抖动、也绝不排在
    自动之后），手动队列空了才轮到自动队列。
  - **不插队**：忙标志空闲但自动队列非空时，新到的自动链接同样排队（否则抖动白设）；
    重放期间用 `_auto_share_replaying` 关掉这条判断，避免把自己又塞回队尾。
  - 排队等候超过 `AUTO_SHARE_INTENT_TTL_SEC`（600s，防忙标志异常）的意图作废并记一行；
    入队/超限/作废都有明确日志，且照旧在真正唤起客户端时弹「用客户端下载分享」通知。
  - `item` / `force_pick` / `kind`（pick / invoke）原样保留，重放与首次调用的口径一致。

### 测试

- 新增 `test_auto_share_queue.py`（26 项）：忙时排队（不再丢弃）、抖动区间与到点才拉、
  幂等去重、上限封顶、手动优先于自动、重放不复塞 + FIFO 顺序、超时作废、源码接线。
- 更新 `test_share_busy_queue.py` 第 3 组：自动路径从「已跳过」改为「排进自动队列」。
- 全量离线套件：**218** 个测试文件，4 个已知失败（与之前相同）。

## [2.2.48] - 2026-11-17

### 修复

- **跨目录分卷：非首卷到达时也会回头找首卷并归拢**
  （真机：一套 29.9 GB 的 zip 跨卷被上传者放进 **3 个不同子目录**，z01 在 A、
  z02 在 B、z03 在 C。旧实现只在「首卷在等缺末卷」那一次归拢过一回；之后
  z02/z03 落地时只记一句「非首卷分卷，等待首卷处理整个分卷」就进了 seen ——
  那套卷再也没人处理，一直等到现在）。
  - 新增 `_find_first_volume()` / `_consolidate_to_first_volume()`；`_handle` 的
    「非首卷」分支改为**先尝试归拢**：在监听范围内按同一分卷系列找到首卷 →
    把整套卷搬到首卷目录 → 立即让首卷接单。找不到首卷才回落到原来的
    「等待首卷」语义（行为与日志文案都不变）。
  - 与 `_gather_and_consolidate` 同口径：只有实验性（百度清单）模式才递归子目录，
    否则只看各根表层 —— 两处范围必须一致，否则会出现「找到了首卷却搬不动」。
  - 触发带 15 秒冷却（同一系列不反复 rglob 整个监听根）。
- **归拢「边遍历边搬」会漏卷**：`rglob` 是惰性遍历，一边遍历一边 `shutil.move`
  会把正被枚举的目录搬空，真机复现「一次调用只搬了 z02，z03 要等下一轮补」。
  改为**先收集候选、再统一搬**。
- **源文件已被同批次回收的陈旧事件不再报失败**
  （真机：`.z01` 那套解压成功后 4 个源卷立刻进回收站，而扫描队列里还压着一条
  `.zip` 的旧事件，轮到它时文件已不存在 → 被当成「解压失败: 未知错误」并弹了
  失败通知）。现在 `_handle` 入口先查存在性（静默按已了结处理）；解压中途发现
  `文件不存在` 且源确实不在了，也按已了结处理，不弹失败通知。

### 测试

- 新增 `test_split_crossdir_gather.py`（18 项）：跨子目录找首卷、无首卷返回 None、
  归拢搬齐 + 让首卷接单、15s 冷却、无可搬返回 False、`_handle` 非首卷分支接线、
  回退语义、存在性守卫与「已回收」分支。
- 全量离线套件：**217** 个测试文件，4 个已知失败（与之前相同）。

## [2.2.47] - 2026-11-15

### 改进

- **密码本「该口令已在密码本中」不再弹模态框**（真机反馈：重复添加/重命名时弹
  `QMessageBox`，必须点 OK 才能继续，打断操作）。
  现在改成**应用内顶部居中的临时气泡**：不抢焦点、鼠标穿透、1.8 秒自动淡出，
  用户可以完全无视它继续干活。
  - 新增 `ui/widgets/toast.py: show_toast_top(anchor, text, msec)`：以锚点所在
    **顶层窗口**为准水平居中、顶部下移 12px；气泡宽度只有构造后才知道，所以先按
    中线建、再按实际宽度回正；窗口隐藏/最小化时退回气泡自带的屏幕钳制。
  - `ui/page_pwbook/page.py`：新增 `_toast_top()`，重复新增 / 重复重命名两处改用它；
    气泡建不出来时退回页脚 `notice`，任何情况下都不再弹模态框。
  - 破坏性操作（删除 / 清空字典等）仍保留 `QMessageBox.question/warning` 二次确认
    —— 那些**必须**阻塞。

### 测试

- 新增 `test_pwbook_dup_toast.py`（22 项）：源码接线（无 `QMessageBox.information(`）、
  气泡非模态/不抢焦点/鼠标穿透/计时器 1.8s、水平居中与顶部偏移、注销、
  非 QWidget 锚点静默返回、页面重复新增只弹气泡且不弹模态框。
- 同步 `test_page_pwbook.py` 的 F4 / F7：断言从"弹了 information"改成
  "弹了气泡 + **没**弹 information"。
- 全量离线套件：**216** 个测试文件，4 个已知失败（与之前相同）。

## [2.2.46] - 2026-11-10

### 修复

- **开启实验性百度链路后，剪贴板里有分享链接就直接自动下载，不用 Alt+2**
  （真机反馈；此前是「必须有 Alt+2 手势才准拉起」）。
  根因：2026-11-09 那次改动把两种语义焊在同一个键 `baidu_auto_invoke` 上 ——
  ① 链路门（Alt+2/Alt+3 是否生效）② 复制链接后自动拉起。于是"想用手势就必须
  连复制即下载一起打开"，进门即自动下载。

### 改动：拆成两个键

| 键 | 设置页名称 | 作用 | 默认 |
|---|---|---|---|
| `baidu_link_enabled` | 启用百度网盘链路 | 只是链路门：Alt+2/Alt+3 与分组细项是否可用 | 关 |
| `baidu_auto_invoke` | 复制链接后自动拉起下载 | 复制到分享链接后**自动**下载 | 关 |

- 自动拉起项**只在链路门开着时可勾**（二级门控；链路门关 → 该行置灰禁用）。
- **迁移口径 A**（用户 2026-11-10 定）：老配置没有新键时，用老的
  `baidu_auto_invoke` 值继承"链路门"，同时把自动拉起降级为关 —— 升级后回到
  "手势才下载"，绝不让人被动下载。迁移在 `load_config` 合并默认值**之前**判断
  （否则默认键会让迁移永不触发），且幂等。
- `config.baidu_link_on(cfg)` 统一解析有效值：优先新键；旧配置 / 外部注入的快照
  没有新键时回落到旧键，保持老语义（不破坏任何既有调用方与测试桩）。

### 测试

- 新增 `test_baidu_link_gate_split.py`（29 项）：迁移三态与幂等、`baidu_link_on`
  回退与异常安全、main_window 三处接线、UI 两行顺序、链路门↔自动拉起联动、
  实验性总开关联动、覆盖契约。
- 同步旧用例（键语义变化）：`test_baidu_resilience`（extra 表 8/8）、
  `test_exp_switch_layout`（G6~G10 改指链路门）、`test_experimental_page`、
  `test_clipboard_master_switch_ui`、`test_page_settings`、`test_share_pick_gesture`、
  `test_u4_consent`、`test_w4_flow`。
- 全量离线套件：**215** 个测试文件，4 个已知失败（与前几版相同）。

## [2.2.45] - 2026-11-10

### 修复

- **设置页「WinRAR 兜底 → 检测状态」的数值被压成叠字**（真机反馈）。
  该行显示的是只读值芯片（`#roval`：背景 + 1px 边框 + 上下各 6px 内边距），
  自然高度 27px。但共享文本兜底 `ui.textfit.ensure_min_height` 只按字体把它
  抬到 `lineSpacing()+3`（18px）—— **最小高度低于自然高度**，于是当上游布局
  欠 9px 时（页面内容高度在 QSS 把芯片垫高之前就已同步过一次，滚动区此后不再
  重算），行就合法地把芯片压到 18px，文字上下各被裁掉约 4px，观感就是
  「叠字 / 糊字」，而不是干净的截断。
- 修法（`ui/textfit.py`）：新增 `ensure_natural_height()`；`fit_text_heights()`
  对**不折行**标签额外把最小高度钉到 `sizeHint().height()`（含 QSS padding 与
  边框）。不折行标签的 sizeHint 高度与宽度无关，钉死不会引起布局抖动；
  折行标签（`#hint` / `#stripHint`）仍只走字体级兜底，行为不变。
  幂等（只抬不降）、异常安全，仍只在 show / 主题切换时整树跑一次。
- 覆盖范围：不止 WinRAR 检测状态 —— 7-Zip「当前状态」芯片、版本号芯片、
  以及今后任何「不折行的只读值芯片」同批受益（真机扫描：修复前 2 个芯片
  被压到 18px，修复后全部达标）。

### 测试

- 新增 `test_textfit_chip_height.py`（17 项）：芯片自然高度 > 字体级兜底、
  `ensure_natural_height` 行为与幂等、普通标签不变胖、异常兜底、
  42px 欠额行的复现与修复对照、整树兜底只钉不折行标签、源码接线。
- 全量离线套件：**214** 个测试文件，4 个已知失败（与前几版同）。

## [2.2.44] - 2026-11-10

> **本轮重点**：**优先用 IPv4**。百度对 IPv6 出站的分享下载几乎必弹验证码，
> 而之前靠改 hosts 强制 v4 的办法要管理员权限、重装即丢 —— 现在改成进程内做。

### 新增

- **优先用 IPv4（实验性，默认开）**
  - 现场数据：程序直连 **3/3 次都走 240e:...（IPv6）**；同一时间用户的 Edge
    走的却是 36.110.192.103（IPv4），全程没有验证码。这解释了「手动没验证码、
    程序老验证码」的一大半差异。
  - 实现（不需要 hosts、不需要管理员权限）：
    - 
etpref.ipv4_only()：**线程局部**地把 socket.getaddrinfo 过滤成只返回
      A 记录，于是 urllib / ssl / http.client 全部自动走 v4；
    - 浏览器桥：实测 --disable-ipv6 **无效**（仍走 v6），改用
      --host-resolver-rules=MAP pan.baidu.com <A记录> 把域名钉死到 v4；
      启动前先做一次 TCP 探测，挑一个真能连上的 A 记录，拿不到就不加规则。
  - 影响面：只影响**百度域名**的解析；其他线程、其他网站、显式要 AF_INET6 的
    调用完全不受影响；没有任何 A 记录时原样退回系统解析。
  - 开关：设置 → 实验性 → 百度网盘链路 →「优先用 IPv4」（默认开）。

### 修复

- 验证码取图（/api/getvcode 与图片下载）也纳入 IPv4 优先 —— 之前只有
  tplconfig/verify/list/sharedownload 走 v4，取图仍可能走 v6。

### 技术

- 新增 utounpacker/baidu/netpref.py（IPv4 优先 + A 记录探测，零依赖）。
- 浏览器桥启动参数抽成纯函数 _launch_args()，便于离线断言。
- 新增配置 aidu_force_ipv4（默认 True）。

### 测试

- 新增 	est_netpref_ipv4.py（29 项）：解析过滤/恢复/线程隔离/显式 v6 不受影响/
  无 A 记录时退回/配置缓存与异常兜底/MAP 启动参数/UI 接线。
- 	est_baidu_resilience.py C2 期望 6/6 → 7/7。
- 全量离线套件：**213** 个测试文件，4 个已知失败（与上一版同）。

## [2.2.43] - 2026-11-10

> **本轮重点**：给百度链路加一个「浏览器桥」—— 直连被风控（errno=-20 验证码）时，
> 借本机真 Edge 的手**在页面上下文里**重发请求。用户零操作、不需要登录。

### 新增

- **浏览器桥（实验性）：下载请求通道**
  - 现场证据：-20 只出现在裸 HTTP 客户端；同一分享用 Edge 打开就没有。抓包对比发现
    页面每次请求都带 b_sr(306B) / 
dut_fmt(64B) / 被标记时还有 jsToken ——
    这三个都由页面 JS 生成，urllib 永远拿不到。
  - 做法：起一个**独立 profile 的 Edge**（不碰用户自己的浏览器、不读它的 cookie、
    不需要登录），打开分享页，在页面里 etch tplconfig → verify → sharedownload，
    拿回 filelist 令牌；只替换「取令牌」这一步，invoker/* 与唤起客户端仍走原链路。
  - 三种模式（实验性页 →「百度网盘链路」→「下载请求通道」）：
    - **静默浏览器（默认）**：--headless=new，实测 **0 个可见窗口**、任务栏无图标；
      并补掉 headless 的三个破绽：UA 里的 HeadlessChrome、screen 800×600、
      缺失的 
avigator.userAgentData。
    - **可见浏览器**：普通窗口（会看见），指纹 100% 真实，适合静默仍被拦时。
    - **只用直连**：等于关闭本功能（老行为）。
  - 纪律：只在 errno=-20 时升级；桥失败**完全不改后续行为**（照旧 OCR 兜底）；
    本机没有 Edge 时下拉自动禁用并说明；进程常驻复用（冷启 ~6.9s，暖机 2.4s），
    闲置 180s 自动关掉，不长期占内存。
- **验证码重试间隔 0.8~1.5s → 2.0~3.5s**
  - 实测：同一分享 40 秒内连发 3 次 sharedownload 必吃 -20，隔 2 分钟单发又恢复正常
    —— 拦截主要看**频率**，不是像不像浏览器。

### 技术

- 新增 utounpacker/baidu/cdp.py：**零依赖**的最小 WebSocket + CDP 客户端
  （运行期 Python 是 3.10，环境里没有 websockets / playwright；只实现握手、掩码帧、
  ping/pong，分片帧明确报错而不是挂死）。
- 新增 utounpacker/baidu/browser_bridge.py：Edge 定位（注册表 App Paths → 常见路径 →
  AUTOUNPACKER_EDGE 环境变量）、进程常驻与闲置回收、失败一律返回原因绝不抛。
- 新增配置 aidu_bridge_mode（off/headless/isible，默认 headless）。

### 测试

- 新增 	est_browser_bridge.py（40 项）：拒绝路径 / 成功路径 / 验证码翻盘与「易混不硬猜」/
  CDP 异常不外泄 / share.py 接入契约 / WebSocket 帧编解码（3 种长度 + 分片拒绝 + error 转异常）。
- 	est_baidu_resilience.py C2 期望 5/5 → 6/6（多了一行「下载请求通道」）。
- 全量离线套件：**212** 个测试文件，4 个已知失败（与上一版同）。

## [2.2.42] - 2026-11-10

> **本轮重点**：按抓包对比结果，把百度网盘实验性链路「对齐浏览器」（A 档 + B 档）。
> 起因：最近 /api/sharedownload 频繁回 errno=-20（验证码），而同一时间在 Edge
> 里手动打开同一类分享完全没有验证码。

### 修复

- **请求太干净，被风控一眼认出**
  - 抓包事实：浏览器从页面到 sharedownload 只有 6 秒，但这 6 秒里发了 40+ 个请求，
    每个都带一整套浏览器请求头；我们只带 UA/Referer/Content-Type，urllib 还会
    自动补上 Accept-Encoding: identity、Connection: close —— 这两项是管道机器人招牌。
  - 补齐 Origin / X-Requested-With / Accept / Accept-Language /
    Accept-Encoding: gzip, deflate / Sec-Fetch-Site|Mode|Dest / sec-ch-ua* /
    Connection: keep-alive；UA 换成与抓包一致的 Edge 157；并自行按
    Content-Encoding 解 gzip/deflate（声明了就得自己解）。
- **cookie 不落地 → 每次都是「全新设备首次访问」**
  - 新增 DATA_DIR/baidu_cookies.txt（MozillaCookieJar），跨运行复用
    BAIDUID / PANWEB / BDCLND / csrfToken；文件损坏、目录不可写时静默
    退化为进程内 jar，绝不影响链路。
- **sharedownload 少了客户端通道标记**
  - body 补 ct=pcygj&cv=<探测到的客户端版本，回落 7.14.1.6>（浏览器固定带这两项）。
- **tplconfig 没问 jsToken**
  - 改问 ields=sign,timestamp,jsToken；服务端下发时原样带进 sharedownload
    （只有被风控盯上的会话才会下发）。
- **风控标记预检（B 档）**
  - verify 之后、sharedownload 之前补 /share/risklabel → /share/taskquery?scene=risk_label；
    hit_risklabel=1 直接失败并提示「先在浏览器里手动打开一次」，不再白撞三次验证码。
  - /share/list 返回 hitrisk=1 同样提前止损。接口异常 / 字段缺失一律放行，绝不误挡。
- **验证码重试节奏**
  - 自动 OCR 与手动兜底的重试之间加 0.8~1.5s 随机抖动：实测日志里「1 秒内连发 3 张图」
    是教科书级机器人特征，只会把风控分越推越高。

### 测试

- 新增 	est_baidu_browser_parity.py（25 项）：请求头全套、UA、cookie 落盘/读回/损坏降级、
  gzip 解码、ct/cv、jsToken 透传、risklabel 命中与放行、异常放行、hitrisk、重试抖动。
- 全量离线套件：**211** 个测试文件，4 个已知失败（与上一版同）。

## [2.2.41] - 2026-11-10

> **本轮重点**：分卷末段的识别**不再依赖文件名**——上传者把末卷改成什么名字
> （.jpg / .tnt / .00x2 / 纯随机名）都能按内容认出来。

### 改进

- **按内容认 split 末卷**（ormats.find_split_last_part_by_content）
  - 依据：分卷 zip 的**最后一段**末尾一定有 EOCD（PK\\x05\\x06），而它的**开头**不是
    归档起始标记（中间段/末段都是上一段的原始续写数据）。完整包两者都有，故排除。
  - 触发条件很保守：**本系列目前只有首卷一个编号分卷**、目标名不存在、候选唯一；
    候选不唯一 / 像完整包 → 一律零动作（绝不乱猜、绝不覆盖）。
  - 改名后写一行「分卷名已规范（7-Zip 只认文件名，可手动改回）」。
- 与 2.2.40 的「编号里夹非 ASCII 脏字符」归一叠加：两类命名破坏（.00删掉2、
  .00x2、.删掉02、.jpg）都能自愈；监听线程与拖放/重试两条路径均生效。

### 测试

- 	est_dirty_volume_suffix.py 扩到 **30** 项：新增按内容识别末卷、完整包排除、
  候选不唯一不猜、编号链已完整时零动作。
- 全量离线套件：**210** 个测试文件，4 个已知失败（与上一版同）。

## [2.2.40] - 2026-11-10

> **本轮重点**：分卷编号被插了脏字符（xxx.zip.00删掉2 其实是 .002）时，程序认不出
> → 判定「缺兄弟卷」→ 永远等「跨目录归拢」，看起来像卡死。

### 修复

- **脏编号分卷导致永远等待**
  - 现场：东方鬼畜音MAD.zip 里是 …-1.zip.001 + …-1.zip.00删掉2（上传者把
    「删掉」二字塞进编号防直链检测，真实名是 .002）。程序不认 → 判「缺卷」→ 一直
    等；即使认出来，**7-Zip 拼分卷只看磁盘文件名**，也照样 Unexpected end of archive。
  - 
ormalize_volume_name 新增「编号里夹非 ASCII 脏字符」的候选：.00删掉2 → .002、
    .001删 → .001。只接受**纯非 ASCII** 脏字符，1of2.zip / 干净 .002 /
    .part1.rar 一律原样返回。
  - 新增 ormats.canonicalize_sibling_names()：把同系列脏名兄弟卷改回标准名
    （目标名已存在 → 整组零动作，绝不覆盖），每次改名写一行「分卷名已规范（可手动改回）」。
  - 监听线程 _volume_ready 与拖放/重试的分卷配对入口都先规范再判到齐。

### 测试

- 新增 	est_dirty_volume_suffix.py（23 项）：归一、负例、同系列判定、实际改名/幂等/
  不覆盖、两条路径接入。
- 全量离线套件：**210** 个测试文件，4 个已知失败（与上一版同）。

## [2.2.39] - 2026-11-10

> **本轮重点**：重试要驱动「用户点的那一行」—— 之前重试走拖放入口会**另建一行**，
> 用户点的那行永远停在 need_password，再点一次就报「源文件已不在」。

### 修复

- **「重试」另建任务行，原行永远不结束**
  - 现场：详情页对一个 
eed_password 行点「重试」→ 拖放入口按 (文件所在目录, 文件名)
    找不到未完成任务行 → 新建一行并解压成功；原行仍是 
eed_password。用户以为
    「重试没生效」再点一次，此时源文件已被按删除策略回收 → 「重试失败：源文件已不在」。
  - _retry_task 现在把**用户点的那一行的 id** 传给 _handle_drop_file(path, task_id=…)，
    整个解压过程（queued → extracting → done/failed）改的都是这一行；只有记录已被删除
    才退回「按目录 + 文件名找/建行」的拖放语义。
- **源文件确实没了时给出线索**：日志补一句「同名文件已由任务 #N 处理完成（输出：…），
  可以把本行「忽略」」——只在真正的 done 行、且不是自己那一行时命中，避免误导。

### 测试

- 新增 	est_retry_reuses_row.py（9 项）：task_id 透传、真实路径解析、
  「同名已完成」提示、源码契约。
- 	est_need_retry_action.py 的拖放桩签名跟着带 	ask_id（并断言透传值）。
- 全量离线套件：**209** 个测试文件，4 个已知失败（与上一版同）。

## [2.2.38] - 2026-11-10

> **本轮重点**：网盘批量下载到**子目录**的包，任务行记错了源目录，导致补好密码后
> 「重试」找不到源文件、详情页也没有重试按钮 —— 已修，并让详情页在不能重试时说明原因。

### 修复

- **任务行 source_dir 记的是监听根，包其实在子目录**
  - 现场：百度清单模式把分享下到 E:\\test\\1031\\{中,无字幕,日}.z7，任务行却记
    source_dir=E:/test。补好密码去重试时，source_dir/文件名 不存在 → 日志报
    「源文件已不在监听目录」、详情页不给「重试」按钮（实际上文件就在一级子目录里）。
  - 监控线程建任务行改为记**文件真实父目录**；并兼容旧行：先按真实父目录找未完成任务
    行、再按监听根找（否则旧行会被当成不存在而新建一行，旧行永远停在 queued）。
  - 新增 ui/task_actions.resolve_source_path()：直系命中优先，其次**下探一级子目录**
    （跳过 _/. 前缀、最多 800 个目录）；source_exists()、_retry_task()、
    详情页「复制文件路径」统一走它。两层及更深的目录不猜，绝不乱猜路径。
- **详情页不能重试时不再「静默」**：源文件确实找不到时仍然不给「重试」（不假报「已排队」），
  但页脚会写一行「源文件已不在该目录（含一级子目录），无法重试；请重新下载，或把文件拖进窗口」。
- **点「重试」后自动刷新状态**：解压是异步的，点完 700ms 再重读一次任务，
  能看到「正在解压」，不必关窗重开。

### 测试

- 新增 	est_retry_subdir_source.py（12 项）：一级子目录定位、直系优先、深层不猜、
  _/. 目录跳过、动作集合给出「重试」、宿主/监控/详情页三处源码契约。
- 全量离线套件：**208** 个测试文件，4 个已知失败（与上一版同）。

## [2.2.37] - 2026-11-09

> **本轮重点**：跨卷归拢「借走」的原始分卷，在整体解压成功后一并回收 —— 不再让
> 16GB 的 .z01 孤零零留在上一个任务的输出目录里。

### 修复

- **借来归拢的分卷没被回收**：_stage_spanned_zip 会用硬链接把散落的 .z01…
  借到暂存目录凑成 7-Zip 认得的跨卷 zip，整体解压成功后只回收了源文件与输出目录，
  借走的原始分卷（真机：…第一部_1\MMDsyosinsya.z01，16GB）留在原地，看起来像
  解压残渣。
  - ExtractService 现在记录 consumed_span_volumes，成功路径交给
    promote_extracted_content(extra_targets=…) 一并回收，并把腾空的原目录原地
    删除（不进回收站、不记回溯，避免回溯页凭空多出空文件夹）。
  - 安全边界：delete_source=False（拖放解压）绝不回收；落在成品目录 / 提升目标
    内的路径一律跳过；与源文件重复的先去重；只在「整体成功（is_clean_success）」
    后才走到这段。
- **随包根证书又混进第三方私有根**：本机装了游戏加速器 / 抓包工具后，
  gen_ca_bundle.py 会把它们的自签根一起导出（本轮逮到 UU Game Booster CA、
  Leigod CA，此前还有 Charles Proxy CA）。过滤名单已扩充到加速器与安全软件的
  常见根（uu / leigod / xunyou / 雷神 / 奇游 / clash / v2ray / kaspersky / eset 等），
  重新导出后随包根证书 99 → **98 张、无任何私有根**。

### 测试

- 新增 	est_span_volume_cleanup.py（15 项）：归拢记账、成功后回收 + 空目录清理、
  拖放不删、成品内路径保护、pply_post_actions 的清单透传。
- 全量离线套件：**207** 个测试文件，4 个已知失败（与上一版同）。

### 其它

- 修复 2.2.36 发版脚本把本文件清空的问题（空文件由 e5da5c4 恢复并补回这两节）。

## [2.2.36] - 2026-11-09

> **本轮重点**：把「实验性」页的层级关系改对 —— 总开关是**总闸**（关掉时下面两条链路
> 整块隐藏）、链路开关回到分类**第一行**、Alt+2/Alt+3 受链路开关门控。

### 修复

- **实验性总开关改为真正的总闸**：关闭时「百度网盘链路」「UC 网页端链路」两个分组
  **整块隐藏**（此前只是把行置灰、分组标题仍留在页面上）。
- **「启用百度网盘链路」移到该分组第一行**（此前排在「分享等待时长」下面）。
- **Alt+2 / Alt+3 现在要求「启用百度网盘链路」开着才生效**：此前只校验实验性总开关，
  链路关着也能拉起。忽略时在日志里写明原因与设置位置。

### 测试

- 新增 	est_exp_switch_layout.py（12 项）：总闸关闭时两块隐藏、开启后恢复、
  链路开关是分组第一行、Alt+2/Alt+3 源码层门控与提示文案。
- 	est_experimental_gate.py 的 B7 按新语义改写（关闭时徽标随分组一起不可见）。
- 全量离线套件：206 个测试文件 / 4 个已知失败。

## [2.2.35] - 2026-11-09

> **本轮重点**：百度分享的**图形验证码自动识别**（易混字符换图，绝不硬猜）、
> **图片头 + 加密 7z 多段伪装**的识别修复，以及解压后处理里 _detect_nested
> 的 13 倍提速（28,431 文件 147s → 11s）。UC 网页端链路就地标注「功能不完善」。

### 新增

- **百度分享：验证码 OCR 自动识别 + 调试通知开关**（实验性）
  - 新增 aidu/captcha.py / aidu/_ocr_worker.py：errno=-20 判定为触发验证码 →
    取 getvcode 图 → **子进程**调 ddddocr 识别（ddddocr 只装在 Python 3.11 环境，
    主进程不 import，不污染运行时）→ 按 code_input / code_str 重发 sharedownload。
  - 易混字符（v/y、m/rn、8/b、0/o 等）置信度不足时**换一张图重试**而不是硬猜；
    重试仍不行就转人工小窗（ui/vcode_dialog.py，可「换一张」/「取消」）。
  - 设置 › 实验性 › 百度网盘链路 新增「**验证码调试通知**」（默认关）：开启后每次
    触发验证码都通知，**自动识别成功也通知**，方便观察真实成功率。
  - 失败的请求现在会带上 errno / show_msg / 
equest_id，便于定位。

### 修复

- **图片头 + 加密 7z 伪装被误判为「不是压缩包」**：_verify_polyglot_7z_rar 原来只认
  7z l 返回 0，而**头部加密**的包会返回 255（输出 Enter password），于是被判失败。
  现在识别「需要密码」类输出并放行，随后按密码本正常解密。
  新增 	est_polyglot_encrypted_7z.py（11 项）。

### 改进

- **解压后处理提速（_detect_nested 逐文件嗅探）**
  - 根因：_scan_front_for_archive 无条件 .read(32MB)（CPython 先按长度分配），
    2.8 万个小文件每个白付 ~3.5ms。
  - 改为按 min(文件大小, 32MB) 分块读、命中即停；并跳过「尾部扫描已经覆盖整个文件」
    的小文件（≤64KB）。
  - 实机 28,431 文件：**147.4s → 11.1s**（判定语义不变，命中结果逐项一致）。
- **设置 › 实验性 › UC 网页端链路：就地标注「功能不完善」**
  - 说明文案与分组标题都标出「功能不完善」，并说明：默认关闭、**推荐配置也不会开启**、
    已知把直链交给 IDM 会因 CDN 校验 cookie 而 403。
  - 仅文案与配色（warn），开关默认值与门控逻辑一字未改。

### 测试

- 新增 	est_polyglot_encrypted_7z.py（11 项）、	est_uc_lab_note.py（12 项，
  含「推荐配置不写 uc_web_enabled」「除推荐项外其它键逐字不变」）。
- 全量离线套件：**205** 个测试文件，4 个已知失败（	est_dead_share_flow、
  	est_need_code_gate、	est_pyzip_subprocess、	est_ui_widgets_m2）。

## [2.2.34] - 2026-11-05

> **本轮重点**：新增**实验性 UC 网盘网页端通路**（与百度链路完全独立、互不影响），
> 并把「设置 › 实验性」重排成「总开关 + 百度网盘链路 / UC 网页端链路」两条并列通路。
> 顺带给百度分享唤起补了诊断日志。

### 新增

- **实验性：UC 网盘网页端（fast.uc.cn）通路**
  - 设置 › 实验性 › **UC 网页端链路**：启用开关、登录手机号（仅本地保存、可清空）、
    「下载链接交给」（自动 / 始终 IDM / 默认浏览器 / 只复制链接）、IDM 保存目录。
  - 点「打开 UC 窗口」弹出**内嵌浏览器**：可直接浏览分享页、点「全部下载」。
    登录助手支持**四种登录方式选择**，当前打通「手机号登录」（微信扫码 / UC 扫码 /
    密码登录为占位项）。
  - **滑块验证一律由用户手动拖动**：阿里 NC 滑块带轨迹风控，程序模拟拖动既不可靠
    也容易把账号推向风险，因此程序只负责填手机号、点「获取验证码」、填验证码、点登录。
  - 登录态可复用约 **2~4 周**；过期后再点「全部下载」会明确提示重新登录。
  - 拿到下载直链后按设置交接：**IDM**（自动检测：注册表 `ExePath` / App Paths /
    默认安装路径 / 桌面快捷方式，绿色版也能识别）、**默认浏览器**、或**只复制链接**
    （迅雷 / FDM / IDM 等「监视剪贴板」的下载器会自动接管）。IDM 调用失败会自动退回
    默认浏览器，不会把用户卡住。
  - 识别 UC 分享链接（`fast.uc.cn/s/*`、`drive.uc.cn/s/*`）时**只提示并打开窗口，
    不自动下载**；该行为需要「实验性总开关」和「UC 网页端链路」两个开关同时开启。
  - 内嵌浏览器是**软依赖**：组件缺失时该通路自动显示为不可用并给出安装提示，
    其余功能完全不受影响。

### 修改

- **设置 › 实验性重排**：总开关之下改为两条并列通路 ——「百度网盘链路」与
  「UC 网页端链路」。原先散落在「链接与网盘」里的百度实验项（自动拉起、任务库路径、
  客户端进程名、分享等待时长）整组搬到这里，**配置键与行为均未改变**。
- 发布包**内置浏览器内核**（PyQtWebEngine），安装后即可使用 UC 通路，无需额外安装。

### 改进

- **百度分享唤起**：唤起前用 `AssocQueryStringW` 只读探测协议关联，把结果写进日志
  （关联到哪个处理器 / 处理器文件已不存在 / 完全没有关联）。**纯诊断，不拦截、不改
  主流程** —— 成功路径与旧版完全一致，专治「点了没反应或弹出应用商店」时日志无迹可查。

## [2.2.33] - 2026-10-30

> **本轮重点**：新增「问题反馈」入口（复制为主，网页邮箱即可发送），顺带修好暗色主题下
> 标题栏偶发变白的问题。

### 新增

- **问题反馈入口**：顶部栏「精简界面」右侧新增「! 问题反馈」。窗口里是
  **复制为主**的三条路：
  - **复制全部（默认）**：整段反馈（首行带「请发送到: 邮箱」）进剪贴板，粘到网页邮箱
    即可发送 —— 不依赖系统邮件客户端，也不需要 GitHub 账号；
  - **在 GitHub 提 Issue**：打开已预填标题的新建 Issue 页，全文同时复制好，登录后
    粘贴提交即可（正文过长时不预填，避免 GitHub 因 URL 超长报错）；
  - **用邮件客户端**：给确实装了 Outlook 等的用户留的兜底，找不到处理器时自动改为复制。
  - 反馈窗口顶部的邮箱地址**可点击**，点一下只复制地址本身；运行信息为
    **最近 3 个失败任务的完整记录**（含 7-Zip 原始输出），显示在窗口内且**可编辑删除**
    （含本地路径的行可自行删掉），绝不静默附带任何内容。

### 修复

- **暗色主题下标题栏偶发整条变白、最小化/最大化/关闭按钮不绘制**：设完
  `DWMWA_USE_IMMERSIVE_DARK_MODE` 后没有强制重绘非客户区，窗口刚显示时 DWM 有时保留
  白底状态，需切换焦点或改变窗口高度才恢复（看起来像无响应）。现在设置成功后追加
  `SetWindowPos(SWP_FRAMECHANGED)` + `RedrawWindow(RDW_FRAME)` 立即重画标题栏。

### 修改

- **设置 › 实验性**：总开关下新增一句常驻说明「开启后，二维码解析出的百度网盘链接
  不再自动用浏览器打开。」，让用户开启前就知道行为差异。

## [2.2.32] - 2026-10-29

> **本轮重点**：修掉 2.2.31 引入的回归 —— 「7-Zip 打不开的文件」被误判成「头部加密」，
> 导致正确密码被判「密码错误」，并使本来就有的多段伪装剥离兜底失效。

### 修复

- **修复（打不开的文件被误报成密码错误）**：无密码列不出清单时，2.2.31 一律按「头部
  加密」处理。但**文件根本不是归档**时同样列不出清单（真机：视频头 + 内嵌 ZIP，尾部的
  `PK\x05\x06` 是视频数据里的偶然命中；Python `zipfile` 能读、7-Zip 报
  `Cannot open the file as archive`，因为内嵌 ZIP 的中央目录偏移是相对归档起点写的，
  7-Zip 不做换算）。此时每个候选密码都先做一次带密码清单、全部失败，并把原始错误覆盖
  成 `Wrong password` —— 既误报「密码错误」，又让 `is_zip_open_error` 判据失效，使
  `strip_embedded_zip` 剥离兜底永远不触发。
  修法：新增 `_listing_is_unopenable()`，清单失败文案为 `Cannot open the file as
  archive` 时不进入头部加密分支，让真实错误透传，交给剥离兜底；其余失败仍按旧口径保守
  处理（不误伤真正的头部加密包）。`_listing_ok_with_pwd()` 改为回传真实错误文本，绝不
  再臆造 `Wrong password`。新增回归 F1~F3。

## [2.2.31] - 2026-10-28

> **本轮重点**：多候选密码的验证方式改成「先只解最小一条」，把"试密码"从数分钟压到
> 十几秒，且错误候选不再往输出目录落文件。

### 修改

- **改进（多候选密码改为廉价预验）**：解压引擎此前对**每个候选密码都整包解压一遍**。
  遇到「只加密数据、条目数极多」的包时代价极高——7-Zip 在密码错误时会**先把整套
  文件树创建成 0 字节**再报错（真机：1.83 GB / 9,970 文件的 RAR、62 个候选，单次约
  13 秒，合计约 **14 分钟**才轮到正确密码；而真正解压只用了 32 秒）。现在按包的形态
  选最便宜的验证方式：
  - 头部未加密（能无密码列清单）且条目数 ≥ 200：**只解最小的一条文件**到临时目录
    验证（毫秒级），通过后才整包解压；
  - 头部加密（无密码列不出清单）：用**带密码的清单**（`7z l`）验证（亚秒级，
    不创建任何文件）；
  - 小包 / 单候选 / 列不出清单：不做预验，行为与旧版一致。
  另外补了两处正确性：预验必须**确认文件真的解出来**（条目名不存在时 7-Zip 也返回 0，
  只看退出码会把任何密码判成正确）；临时目录无论成败都清理，**错误候选不会再往输出
  目录写任何文件**。

### 测试

- 新增 `test_password_probe_fast.py`（12 项：全错候选时输出目录 **0 文件**、正确密码
  仍解出全部 250 条、预验确实被调用、临时目录不残留、探针为最小条目、头部加密走
  清单验证）。
- 串行全量 **198 项 / FAILCOUNT=2**（两个既有环境性失败）。

## [2.2.30] - 2026-10-28

> **本轮重点**：手动「忽略」现在会**真的打断**该任务的解压进程（不再只是改状态）；
> 另外清理了随包发布的根证书清单里混入的**本机私有根证书**。

### 修改

- **修复（手动「忽略 / 标记完成」不打断解压）**：解压内部用的是随机任务 id，而 UI
  中止时用的是数据库任务 id，两者永远匹配不上 → `abort_task()` 一个子进程都没杀，
  「忽略」只把状态写成 canceled，卡住的 7z 继续咬住文件句柄、目录删不掉。现改为：
  解压以**数据库任务 id** 登记子进程、中止按 `"<id>-layer-N"` **前缀匹配**连带杀掉
  各层 7z / WinRAR；拖放解压路径同样传入任务 id；两条手动路径**无条件**请求中止
  （不再依赖「状态恰好是 extracting」）；并新增 `clear_abort()`，避免"中止过的任务
  重试即被秒杀"。**解压与后处理行为本身不变。**
- **修复（随包根证书混入本机私有根）**：`build_assets/cacert.pem` 由本机 Windows 根
  证书库导出，原先会把**本机自建 / MITM / 设备唯一 ID** 之类的根证书一起随包发布
  （真机实测含第三方加速工具自建的 MITM 根与带设备唯一标识的根证书）。现已在生成
  脚本中加入过滤（按 subject 标记 + 占位符特征剔除），并清理了现有清单。

### 测试

- 新增 `test_ignore_kills_extract_proc.py`（12 项：含**真起子进程**验证"忽略确实
  杀死"、层 id 前缀匹配、任务间隔离、`clear_abort`、拖放与 UI 无条件中止）。
- 串行全量 **197 项 / FAILCOUNT=2**（两个既有环境性失败）。

## [2.2.29] - 2026-10-16

> **本轮重点**：实验性「网盘任务出错」在任务出错、之后续传成功后，仍**每 3 秒刷一条**
> 日志，一次能刷出上百条，看着像满屏报错。

### 修改

- **修复（实验性「网盘任务出错」刷屏）**：百度客户端 `download_file` 里的 `error_code`
  是「**上次错误**」的**留存标记**——任务出错后即使续传成功也**不清零**（真机：任务
  10-15 出错、10-16 续传成功并正常完成，该字段全程非 0；而健康下载时它恒为 0，此前
  连续多日 98 个新任务零报错）。程序此前**每一拍**（约 3 秒）都把 `error_code != 0`
  的任务当成一次新失败上报，日志被刷爆（实测单次场景 **94 条**，另一场景 **3248 条**）。
  现在记住每个任务最近一次的错误码，只在「首次出现 / 数值变化」时提示一次（归 0 后
  再次出错会重新提示），并在文案里带上具体错误码、说明这是「上次错误」留存标记。
  **任务跟踪、完成判定与解压行为完全不变。**

### 测试

- 新增 `test_baidu_error_spam_dedup.py`（14 项，含端到端「连喂 5 拍只写 1 条」核心断言）。
- 串行全量 **196 项 / FAILCOUNT=2**（两个既有环境性失败）。

## [2.2.28] - 2026-10-14

> **本轮重点**：两个真机问题 —— 视频/图片里的**假 ZIP 签名**把整包误判成「解压失败」，
> 以及分享链路**偶发网络超时**时的提示过于技术化。

### 修改

- **修复（假 ZIP EOCD 让整包误报失败）**：普通视频/图片数据里可能**偶然**出现 4 字节
  ZIP EOCD 签名（`PK\x05\x06`），其后字节若恰好构成「看似合法」的 EOCD，
  `zipfile.is_zipfile()` 会返回 True（它只校验签名 + 注释长度，**不解析中央目录**）
  → 该视频被判成「嵌套 zip」→ 下一层解压必然失败 → **整包被判「解压失败」**：
  真机里外层明明已成功解出全部视频，程序却报失败、不提升、不回收源文件，并反复重试。
  现在 `_confirm_polyglot` 对 zip 追加两道真实校验：① EOCD 声明的中央目录
  （`cd_off + cd_size`）不得越过文件末尾；② 真正解析一次中央目录（`zipfile.ZipFile`），
  能打开才认作 zip。多盘分卷 zip（Python 不支持、7-Zip 能解）与读失败一律放行，
  维持既有行为；真·多段伪装（图片头 + 真 zip）照旧识别。
- **改进（分享偶发网络超时的提示）**：分享链路某次 `urlopen` 超时时，失败原因原样是
  `<urlopen error timed out>`，通知照搬原始异常串，容易被误读成「链接坏了 / IP 被风控」。
  现在识别「超时 / 连接重置·拒绝 / DNS 失败」这类**偶发网络问题**，改弹更友好、可操作
  的提示：标题「分享网络超时」，正文「网络一时没连上百度（链接本身没问题）。稍等几秒
  再按一次即可；提取码已记住。」；并归入「必要提醒」类通知。**重试行为不变**——分享
  链路仍维持「一次失败即停」的防反爬口径；自动路径（二维码 / 手势触发）仍只写日志不打扰。

### 测试

- 新增 `test_zip_eocd_false_positive.py`（19 项，含真机文件只读复验）、
  `test_share_network_friendly.py`（32 项，含「泛化『网络错误』不得判成超时」关键回归）。
- 「权威通知标题表」同步 32 → 33。
- 串行全量 **195 项 / FAILCOUNT=2**（两个既有环境性失败）。

## [2.2.27] - 2026-10-12

> **本轮重点**：一次收掉五个真机问题 —— 分卷等待的**死循环**、点「从队列移除」的**界面卡顿**、
> 网盘「封面图 + 压缩包」把末卷**改名**后整套解不出来、解压成功后**改名末卷成孤儿**被反复重试，
> 以及失败页新增**多选批量移除**。

### 修改

- **修复（分卷等待死循环）**：`_volume_ready` 的「网盘清单已到齐」捷径（`volume_hint()` 返回 True）
  在退避闸门之前就 `return True`，绕开了 300→900→1800s 有界退避与「放弃」→ 每 ~3s 重解、报缺卷、
  回退，连刷 42 分钟（源文件与分卷安全，只是停不下来）。现在曾报过「分卷链不完整」就不再采信该
  捷径，让位给闸门；新分卷到达会改变目录签名 → 闸门重新武装 → 捷径自然恢复。
- **修复（点「从队列移除」界面卡 ~0.5s）**：`_ignore_task` / `_mark_task_done` 收尾调用
  `_refresh_all()`，它会 force 整页重载**两个**日志视图（各最多 3000 行富文本）。真机实测
  `_refresh_all` ≈ 537ms、`_ignore_task` ≈ 572ms（757 任务 / 10901 日志行）。现在只刷任务表 +
  统计/徽标：**572ms → 38ms**。
- **修复（改名末卷的 split-zip 整套解不出）**：末卷被上传者改名（如 `base.zip` → `base.tnt`）后，
  程序按名字找不到末卷 → 永远「缺末卷」；单独解该文件只是一片 → 全引擎打不开。新增
  `find_renamed_final_volume()`（同集合标识 + 尾部含 zip EOCD 的**唯一**兄弟即末卷）判到齐，
  并由 `_stage_final_volume_set()` 把整套分卷 **os.link 零拷贝**装配到临时子目录、末卷以标准名
  呈现后再交给 7-Zip；跨盘 / 硬链接失败一律放弃，**绝不复制大文件、绝不动原文件**。
- **修复（改名末卷成孤儿、被反复当独立包重试）**：`delete_source` 回收源文件时分卷是**按名字**
  匹配的，收不到改名末卷 → 解压成功后它留在监听目录里被反复重试（必失败、刷失败通知）。
  现在按内容认出的改名末卷也一并回收（回收站 / 隔离区，可还原）。
- **新增（失败页多选 + 批量移除）**：任务表支持多选（Ctrl / Shift / Ctrl+A），失败列表上方新增
  「从队列移除」按钮——**默认隐藏**，选中 ≥2 行才出现；点它一次批量软取消（保留记录与日志），
  且**只刷新一次**（逐条派发 N 行会 N 次重载任务表 + 统计）。

### 测试

- 新增 `test_db_ready_no_bypass_loop.py`（7 项）、`test_ignore_task_no_full_log_reload.py`（10 项）、
  `test_renamed_final_volume.py`（42 项，含 WinRAR 真·spanned 端到端解压 + 回收防孤儿）、
  `test_failed_multiselect_bulk_remove.py`（15 项，含「批量只刷一次」）。
- **反证**：四项各自回退后对应测试失败、恢复后全过。
- 串行全量 **193 项 / FAILCOUNT=2**（`test_dead_share_flow` / `test_need_code_gate` 两个既有环境性失败）。

## [2.2.26] - 2026-10-10

> **本轮重点**：修「伪装成图片的 RAR5 整包不被识别」—— 多段伪装扫描里的 RAR 判定写死了 **RAR4** 的 7 字节签名
> （`Rar!\x1a\x07\x00`），于是「文件头 + 偏移处紧跟 RAR5（`Rar!\x1a\x07\x01\x00`）」的包被判「非压缩包」，
> watcher 零日志静默跳过；而 7-Zip 自动模式本就能按偏移解出。

### 修改

- **修复（偏移 RAR5 多段伪装不被识别）**：`_scan_chunk_for_archive()`（尾部 / 前部 / 全量三路扫描共用的签名判定）
  此前只匹配 RAR4 签名 `Rar!\x1a\x07\x00`，漏掉 RAR5 的 `Rar!\x1a\x07\x01\x00`（第 5 字节 `00` vs `01`）。
  现场形态：网盘「封面图 + 压缩包」合并包 —— 一个 343MB 的文件 = 54KB JPEG 头 + 偏移 54,198 处的 RAR5
  （`7z l` 报 `Type=Rar5, Offset=54198`），RAR5 里装的才是真正要解出的文件。改用 RAR4/RAR5 共同前缀
  `Rar!\x1a\x07`（与 `_scan_sfx_for_archive` 口径一致）；签名巧合仍由 `_verify_polyglot_7z_rar` 的真实
  7-Zip 列表复核兜底，不会误报。zip（尾部 EOCD）与 7z（`7z\xbc\xaf\x27\x1c`，任意偏移）判定不受影响。

### 测试

- 扩展 `test_disguise_recognize.py`（40 → **45**）：新增 I 段锁定 RAR5 —— 单元验 `_scan_chunk_for_archive` 对
  RAR4/RAR5 签名均返回 `"rar"`；本机有 `Rar.exe` 时端到端验「JPEG 前缀 + 真 RAR5」→ `("rar", True)` 且
  `is_archive_file()=True`。
- **反证**：回退 `extraction/formats.py` 后新增的 I1/I3b/I3c **FAILED 3/45**，恢复后全过。
- 串行全量 **189 项 / FAILCOUNT=2**（`test_dead_share_flow` / `test_need_code_gate` 两个既有环境性失败）。

## [2.2.25] - 2026-10-09

> **本轮重点**：修「分卷套装明明都在、却永远解不出来」—— 尾卷被程序自己解压到**子目录**后，等待尾卷的判定只看首卷所在目录，
> 能把它搬过来的跨目录归拢又只挂在「解压后才发现缺兄弟卷」那条路上，于是整套永远「缺末卷」→ 超时强解 →
> `Unexpected end of archive` → 保留源文件循环等待。

### 修改

- **修复（等待尾卷时不找跨目录兄弟卷）**：`_volume_ready()` 判定「到齐」只扫**首卷所在目录**（`fp.parent.iterdir()`）；
  而 `_gather_and_consolidate()`（会把同系列分卷从子目录**搬**到首卷旁，隔离区 / 未完成下载 / 同名冲突 / 可写性等
  安全规则齐全）此前**只挂在解压后的 `split_gap_archive` 路径**。真实故障：一套 `x.7z.001` + `x.7z.002` 在监听目录、
  尾卷 `x.7z.003` 是程序解压另一个压缩包后**落在子目录**里的 → 首卷判「缺末卷」直接 `defer`，永远走不到归拢 →
  超时强解报 `Unexpected end of archive` → 保留源文件循环等待（**源文件与分卷全程安全，只是解不出来**）。
  现在把归拢接进等待尾卷的共用出口 `_pair_probe_or_timeout`（按 `SPLIT_RECHECK_INTERVAL` **每文件最多一次**；
  仅监听配置可用且是首卷时执行；异常一律吞掉；归拢到即返回、继续等下一轮复判到齐），并把监听配置从 `_handle`
  透传到 `_volume_ready`。
- **加固（对测试替身向后兼容）**：`_volume_ready` 新增 `wc` 形参后，既有测试里 `lambda fp: False` 形状的桩会因
  `unexpected keyword argument` 抛错。新增 `_call_volume_ready` / `_call_pair_probe_or_timeout` 两个**按签名容忍**的
  调用助手（口径同 `share_flow._call_start_share_pick`：不接受新形参且无 `**kwargs` 时退回旧调用式），真实实现行为不变。

### 测试

- 扩展 `test_volume_pair_wait.py`（28 → **43**）：用户形态（首卷两卷在监听目录、尾卷在子目录 → 自动归拢并解压）、
  护栏（未完成下载 / 隔离区 / 同名冲突都不搬）、限速（每文件每间隔最多一次）、监听配置缺失或实验性关闭时行为不变。
- **反证**：回退 `monitor/watcher.py` 后该测试 **FAILED 6/43**，恢复后全过。
- 回归点 `test_dir_state_missing.py` **36/36**（曾因未设防的 `wc=` 调用回归，已修）。
- 串行全量 **189 项 / FAILCOUNT=2**（`test_dead_share_flow` / `test_need_code_gate` 两个既有环境性失败；
  另 `test_tab_shortcuts` 一次 Qt 退出期偶发崩溃，单独连跑 3 次全过，与本轮改动无关）。

## [2.2.24] - 2026-10-08

> **本轮重点**：把「下载进来的压缩包没被解压」这一类问题连根拔掉三处 —— ① 只认扩展名的识别门把**改名 / 超大的伪装包**
> 挡在门外（一行日志都没有）；② 观察期预算耗尽后「size 未变 → 绝不重走」让**预分配下载**的大文件永久失联（"监控被释放了"）；
> ③ 百度清单只认**本次运行观察到的活动任务**、从不读下载历史，重启后下载到子目录里的包整轮早退。另按独立复核加固 4 项，
> 并给 SFX 的 7z/rar 签名加真校验。

### 修改

- **修复（识别：改名 / 超大的伪装包被扩展名白名单挡在门外）**：`is_archive_file()` 此前只认「压缩包后缀」与「伪装载体后缀」两张表，
  其余一律 `return False`；而 `watcher._handle()` 在 `if not self._is_archive(fp)` 时直接 `return "skip"`，**一行日志都不打**。
  实测把纯 zip（头 `PK\x03\x04`、尾部带 zip 结尾记录）改名成 `.txt`、以及把 7z 的名字插进「删除」两个字（`xxx.7删除z`）之后，
  文件从此不被考虑。现在判定顺序改为：压缩包后缀 → **分卷名**（`.001/.002/.z01/.r00/.partN.rar` 进既有分卷分支）→
  **8 字节头部魔数**（不看扩展名）→ 伪装载体后缀**或体积 ≥ 16MB**（正常的图片/文档/文本不可能这么大，且是运行期间被下载进
  监听目录的 → 体积本身即强嫌疑）才做深层探测。新增 `head_archive_format()`（自 `detect_archive_format` 抽出复用，行为逐字不变）、
  `SUSPECT_BIG_FILE_BYTES`；文本族（`txt/csv/log/md`）并入伪装载体表。
- **修复（大文件被"监控释放"：预分配下载后 size 不再变，永不复查）**：下载器预分配 / 多段并行写入时，size 很早就到终值、
  之后只改 mtime；而旧规则明写「size 未变（可能仅 mtime 变了）→ 绝不重走」，于是观察期 / churn 预算耗尽后文件**永久失联**
  （此后一行日志都没有），即便下载完成、`is_archive_file()` 已能认出它。新增 `_slow_recheck_step()`：≥16MB 的文件在
  **观察期耗尽或 mtime 推进**时排入慢速复查（每文件每 `RECHECK_MIN_INTERVAL_SEC=60s` 最多一次 `_handle`，跨尺寸纪元总预算
  `RECHECK_LIFETIME_MAX=30` 次封顶；文件稳定一个完整间隔后给最后一次机会，仍不是压缩包才记一条放弃日志并停止）。小文件绝不进入
  本路径，行为一字不变。
- **修复（百度清单只认本次运行的活动任务，从不读下载历史）**：`expected_files()` 此前只从本次运行观察到的活动任务（`_TRACK`）
  取清单，跟踪器为空时只回退活动表 —— **从不读客户端下载历史**；重启后清单一空，`_baidu_poll` 直接整轮早退，因此
  **下载到子目录里的压缩包从未被处理**。现在补录客户端**下载历史**里「本机在盘、`HISTORY_PICKUP_DAYS=30` 天内、非未完成下载」
  的行（`state="done"`，批次按 `server_path` 首段归并），`HISTORY_CACHE_SEC=30` 短缓存 + 单次最多 `HISTORY_READ_LIMIT=300` 行；
  分卷组、程序目录、已处理（粘性记忆 / deletion_trail）等判定仍全部交给下游既有闸门，不在补录处重复。
- **加固（按独立复核结论）**：① 慢速复查补上「mtime 一直不动」的入口（`probe_expired`）——否则预分配后 mtime 冻结的文件仍会失联；
  ② 慢速复查的**总预算跨尺寸纪元封顶**，避免持续增长的 >16MB 非压缩包（大 log / 数据库 / 虚拟机盘）每 60s 被完整扫一次直到天荒地老；
  ③ 历史补录缓存改成**单个不可变快照**（整体原子替换，杜绝并发读到「新 key + 旧 rows」）；④ `detect_archive_format` 的全量扫描加
  成本护栏：**非伪装载体后缀且头部不是 MZ** 时只做前 32MB 扫描（尾部 EOCD / 前部 / SFX 照旧），避免 16–64MB 的非压缩包被整读
  （最坏时一次 `_handle` 会读两遍）。
- **加固（SFX 的 7z/rar 签名加真校验）**：多段 / SFX 扫描只做几字节签名匹配，安装包等二进制里恰好内嵌 `7z\xbc\xaf'\x1c` /
  `Rar!\x1a\x07` 就可能被误判成「头部伪装 + 内嵌压缩包」，随后真的解压并把用户文件当结果隔离。zip 早已由 `zipfile.is_zipfile`
  真校验，现在 7z/rar 也过一次 `7z l -t#`（parser 模式），**退出码为 0 才接受**；找不到 7-Zip 时 fail-open、维持旧行为。
  *如实说明*：**加密头（header-encrypted）的 7z/rar 多段伪装包**会因此被判为签名巧合而不再自动解压（无密码时 `7z l` 返回非 0）
  —— 失败安全、不动文件；**纯改名**（签名在偏移 0）的加密包不受影响。

### 测试

- 新增 `test_disguise_recognize.py`（40）：改名 `.txt`/`.dat`/脏名 7z 的头部魔数识别、分卷名准入、体积强嫌疑、普通文本与
  小图片仍为否、**全量扫描成本护栏**（非载体后缀不整读、载体后缀仍整读）、SFX 的 7z/rar **真校验**（假签名被拒、无 7-Zip 时
  fail-open、zip 与真 SFX 不受影响）。
- 新增 `test_watch_recheck_after_download.py`（36）：用户原始场景（预分配、size 不变只推进 mtime → 稳定后必须补处理）、
  **mtime 完全不推进**的失联口、重试**有界**（改前实测 200 轮里 195 次 `_handle`，改后有界且文件稳定后归零）、小文件不进入慢速复查、节流。
- 新增 `test_manifest_history_pickup.py`（20）：历史行「在盘 / 较新 / 非未完成」才补录、不在盘与超窗排除、活动任务路径回归不变、
  缓存原子快照（并发不串 key）。
- 三个用例都做过**反证**：回退修复后分别 FAILED 6 / 9 / 2 项，恢复后全过。
- 串行全量 **189 项 / FAILCOUNT=2**（`test_dead_share_flow` / `test_need_code_gate` 两个既有环境性失败；另有 `test_log_fold_raw`
  一次 Qt 退出期偶发崩溃，单独连跑 3 次全过、套件复跑干净，与本轮改动无关）。

## [2.2.23] - 2026-10-08

> **本轮重点**：修「"请稍候"是空头支票」——拉起链路在忙（忙标志覆盖整条链路，含唤醒客户端后的复核轮询，
> 实测约 11 秒）时按下第二个链接，**手动意图被直接丢弃且从不重试**。现在改为**排队**：前一条链路一结束
> 就自动补拉，无需再按。

### 修改

- **修复（忙时手动拉起意图被静默丢弃）**：同一时刻只允许一条分享管线，`_share_invoke_busy` 覆盖整条拉起链路
  （`invoke_download` 在**唤醒客户端之后**仍要复核轮询最多约 4.5s）。此前 `_start_share_invoke` /
  `_start_share_pick` 撞上忙标志只记一行「上一个拉起尚未结束，请稍候」便 `return` —— 提示承诺"稍候"，
  实际**没有任何重试**，这一次按压永久丢失：连按两次拉两条链接时第二条永远拉不起来，而随后属于第一条的
  「链路完成: 已唤起客户端下载（…seq=…）」**不带链接**、又正好紧跟其后，极易被误读成"第二次成功了"。
  修复：手动意图（Alt+2 / Alt+3，含「二维码解码期预定任务」派发那一路）忙时**排进队列**
  （FIFO，上限 `QUEUED_SHARE_INTENT_MAX = 8`），由 `_drain`（每 200ms、Qt 线程）在忙标志释放后按序补执行
  **一条**（补执行立刻重新置位忙标志 → 一次只补一条，仍保持「同一时刻一条管线」）。日志改为诚实文案
  「上一个拉起尚未结束，已排到其后自动拉起（Alt+2/Alt+3）: <链接>」。
  **自动拉起（`manual=False`）忙时保持原「已跳过」不排队**，避免刷屏。
  排队顺带修掉一个次生问题：被丢弃的那次原本**已经**累加了 d7「本次运行已拉起过」计数（`_start_share_invoke`
  的两个调用点在忙检查**之前**就 `_bump_share_launch` + `_mark_gesture_launch`），导致之后再按 Alt+2 会被
  「重复拉起拦截」挡下、必须再按一次才强制；现在意图真的会执行，计数不再冤枉（Alt+3 一路本就没有此问题）。
  **同一条链接**的重复拉起仍走既有防误触拦截（第一次只提醒、30 秒内再按一次才强制），本次不改。
- `ui/window/share_flow.py` 新增防御式模块级助手 `_queue_share_intent` / `_pop_queued_share_intent`
  （列表惰性创建、超限记一行、绝不抛异常，轻量宿主桩可用）；`_start_share_invoke` / `_start_share_pick`
  的 docstring 同步改为排队语义（原写「忙则跳过」）。

### 测试

- 新增 `test_share_busy_queue.py`（21）：用户原始场景（忙时手动请求入队 → 忙标志释放后自动补执行）、
  两条链接 FIFO（一次 tick 只补一条、忙标志重新置位）、自动路径忙时不排队且仍记「已跳过」、
  Alt+3 排队并原样保留 `force_pick`、超限不排队并记一行。
- 更新 `test_invoke_notify_early.py` 的 D4 忙分支断言（旧断言钉住的是「已跳过/请稍候」，现改为
  「已排到其后自动拉起」+ 断言恰排队 1 条意图）。
- 做**反证**：回退修复后 `test_share_busy_queue.py` FAILED 15/21，恢复后全过。
- 串行全量 **186 项 / FAILCOUNT=2**（`test_dead_share_flow` / `test_need_code_gate` 两个既有环境性失败）。

## [2.2.22] - 2026-10-06

> **本轮重点**：修两处「中间产物被自己清掉」的缺陷——① 分卷**末卷**（`base.zip` 之于 `base.z01`）解压后兄弟卷没被回收，
> 留下 10 GiB 级残留还挡住「提升」；② 同一层解出多个归档时，**后一条目会把前一条目留给下一层的嵌套包一并抹掉**，
> 导致深层穿透报「系统找不到指定的文件」（7-Zip 退出码 2）。

### 修改

- **修复（分卷末卷的兄弟卷漏删）**：被解压的可能不是「带编号的卷」，而是 zip/rar 系列的**末卷**（`base.zip` 之于 `base.z01`、
  `base.rar` 之于 `base.r00`）——这类名字 `is_volume_name()` 判否，于是「清理本层源包及其分卷兄弟」那步被整个跳过 →
  兄弟卷（实测 10 GiB）留在输出目录；且因顶层多出一个文件，「顶层文件夹数≠1 或存在顶层文件」把**提升**也挡住了。
  修复：清理条件由 `is_volume_name(name)` 扩为 `is_volume_name(name) or _series_base(name) is not None`；兄弟判定仍交给严格的
  `is_volume_file()`（基础名一致才命中），普通压缩包（如 `xx.mp4`）内层的嵌套分卷不会被误删。
  实测：`base.zip` + `base.z01` → 兄弟一并回收；`xx.mp4` 内层 `.002`、不同系列 `other.z01` 均不受影响。
- **修复（同层多条目共用临时目录 → 互相清场）**：`_make_temp` 的目录名只有「任务 + 层号」（`extract_<任务>_<层号>`），
  且**每处理一个队列条目就先 rmtree 再重建**。同一层解出多个归档时，后一条目会把前一条目解出、仍在排队等下一层处理的
  嵌套包一并抹掉（真机：一层 8 个 `.flv` 各解出一组 `NO.*.7z.001` → 前 7 组被后来者清掉 → 下一层 7-Zip 报
  「系统找不到指定的文件」/退出码 2，只有最后一组幸免）。
  修复：目录名加自增序号（**每个队列条目一个**独立目录）；并在任务开跑前只清扫**本任务**上一次中断运行残留的
  `extract_<任务>_*`（不碰共享临时根里的 `poly_*.zip` 与并发任务的目录），既不再互相清场、又保住「重跑时干净开跑」。

### 测试

- 新增 `test_volume_final_sibling_cleanup.py`（33）：末卷兄弟回收 e2e + 反向护栏（普通包内层分卷不误删、不同系列
  `other.z01` 保住、带编号卷行为不变、解出内容不受影响）。
- 新增 `test_temp_dir_per_item.py`（21）：同层两个嵌套包各留一个 `NO.*.7z.001` 给下一层 → 两个都在、都能解开、
  同层目录互不相同；桩引擎会检查输入是否真的存在（就是这一点让用例能抓住该缺陷）。
  两个用例都做过**反证**：临时回退修复时分别 FAILED 7/33、13/21，恢复后全过。
- 清理 8 个「测已删除 API」的陈旧用例（`test_f2_switch` / `test_pwbook_share_codes` / `test_qt_smoke` /
  `test_u2_share_code_map` / `test_u5_dialog` / `test_u5_parse` / `test_v2_manifest_split` / `test_v3_pick` ——
  它们测的都是 v2.1.6 已移除的「固定提取码」API，长期只产出假红线）。
- 串行全量 **185 项 / FAILCOUNT=2**（`test_dead_share_flow` / `test_need_code_gate` 两个既有环境性失败）。

## [2.2.21] - 2026-10-03

> **本轮重点**：让「跨名分卷兜底」（volume_pair：看包头 + 硬链接装配后丢给 7z 验证）对**脏名首卷**也能生效。

### 修改
- **修复（跨名分卷兜底对脏名首卷失效）**：`volume_pair` 是「同目录里各分卷被改成互不相同随机名」时的内容兜底——按**包头**（首卷有魔数、续卷没有）打分，再硬链接装配整链丢给 `7z l` 验证。但它的入口**也按名**：经 `_base_of`(=`_volume_base`) 取基础名，而 `_volume_base` 没做脏字符归一 → 返回 `None` → `best_chain` 直接 `no_candidates`，整条内容兜底被名判挡在门外。
  修复：`_volume_base` 先做脏字符归一再取基础名（`xxx.删除7z.删除001` → 基础名 `xxx.7z`，与干净兄弟同基础名）；`volume_pair._assembly_names` 用归一后的名字判分卷后缀（否则脏名原名不以 `.NNN` 结尾，装配名生成不出、`verify` 只会 `inconclusive`）；`extract.py` 补 `normalize_volume_name` 的 import（此前只进了 `__all__`）。
  实测：脏名首卷 + 改名续卷（跨名）→ `best_chain` 找到链、`7z` 验证 → **`verified`**。

### 测试
- 新增 `test_volume_pair_dirty.py`（5）：`_volume_base` 归一反证 + 跨名分卷兜底 e2e（脏首卷 + 改名续卷 → 7z `verified`）。
- 串行全量 **182 项 / FAILCOUNT=3**（`test_dead_share_flow` / `test_need_code_gate` / `test_polish_three` 三个既有环境性失败）。

## [2.2.20] - 2026-10-03

> **本轮重点**：①分卷名脏字符改用「同目录干净兄弟卷反推」的通用兜底（不枚举标记字符）；②网盘残留任务（僵尸行）不再误报「未完成」。

### 修改
- **修复（分卷名带任意脏字符识别不到）**：上传者常往分卷名里插任意字符（本次见到「删除」二字，如 `xxx.删除7z.删除001`）。程序原有分卷判定全按「名尾是否为 `.001`」，脏名一进来就匹配不上 → 不认分卷 → 单文件交给 7-Zip → `Cannot open`。**仅枚举「删除/删/除」不可维护**（上传者随时换字符），故新增通用兜底 `infer_volume_name_from_siblings`：用同目录里「干净的标准分卷兄弟」（如 `xxx.7z.002`）的系列基名 + 本文件末尾 3 位卷号，反推出正确名（`xxx.删除7z.删除001` → `xxx.7z.001`），**不依赖任何具体标记字符**；接入 `analyze_file`（→ `perform_sanitization` 改名）与拖放门槛。另保留快速的「名字式归一」（`删`/`除`/末尾非 ASCII 段）作首通道，`is_volume_name` / `is_first_volume` / `_volume_number` 先归一再判。
- **修复（网盘残留任务误报「未完成」）**：启动探测读客户端 `download_file` 表，只要有行就弹「网盘任务未完成」。但客户端会残留「任务实际已结束、文件已删」的僵尸行（真机：一条 6 小时前的记录，目标文件已不在磁盘）→ 误报。`leftover_tasks` 增补 `local_exists`（目标文件是否还在磁盘）；`probe_and_log` 只对「文件还在」的任务弹通知，文件不在的记为「疑似客户端残留，不提醒」。

### 测试
- 新增 `test_volume_sibling_infer.py`（8）：用任意脏字符（`删除` / `★`）经兄弟卷反推正确名 + 不误伤反证（标准名/无兄弟卷/不存在路径均返回 None）。
- `test_volume_name_normalize.py` 更新 C3 断言（脏名现被认作分卷）+ 新增 `删除7z.删除001` 用例，共 20。
- 串行全量 **182 项 / FAILCOUNT=3**（`test_dead_share_flow` / `test_need_code_gate` / `test_polish_three` 三个既有环境性失败；另 `test_log_page_defects` / `test_tab_shortcuts` 为既有偶发崩溃/时序，复跑即过，与本轮无关）。

## [2.2.19] - 2026-10-03

> **本轮重点**：修复 2.2.18 引入的 WinRAR 兜底密码迭代失效（严重），并归一「首卷名带脏字符」的分卷名。

### 修改
- **修复（WinRAR 兜底密码迭代失效，2.2.18 回归）**：上一版把「等待子进程 + 判退出码 + 返回」整块代码错误地放到了密码循环**外面**，导致 `for` 循环只用异步 `Popen` 瞬间启动全部候选（最多上百个 WinRAR 并发抢同一输出目录），却只等最后一个、只判最后一个的退出码 —— 只要正确密码不是最后一个候选就必然误判失败（真机：密码本 120+ 条、正确码在第 29 位，直接失败）。现改为**严格串行**：每次启动后立刻等待、判码、命中即返回。
- **修复（首卷文件名带脏字符时分卷集识别不到）**：形如 `xxx.7z.除001`（`001` 前被插了非 ASCII 防和谐字符）不是标准分卷名（`.001` 恰 4 字符），`is_volume_name` 判否 → 程序不认它是分卷 → 把单个文件交给 7-Zip → `Cannot open`，整个分卷集卡死不能解。新增 `normalize_volume_name`：仅当「去掉 `NNN` 前的 1~4 个纯非 ASCII 字符后能得到合法分卷名」时才归一（`xxx.7z.除001` → `xxx.7z.001`），**绝不误伤普通文件名**；`sanitize_filename` 一并调用它（原有「删」清理保留）。
- 内层「分卷被拆到不同目录」（`.001` 在顶层、`.002+` 在子目录）由既有跨目录归拢逻辑处理，本轮补端到端用例锁定。

### 测试
- `test_winrar_engine.py` 新增 C2b：正确密码**在中间**（其后还有错误候选）仍应命中——旧回归（只判最后一个）会被此用例抓住；已用旧版代码反向验证该用例确能抓到 bug。
- 新增 `test_volume_name_normalize.py`（18）：归一用例 + 不误伤反证 + 跨目录归拢判定。
- 新增 `test_nested_crossdir_volume.py`（5）：脏名首卷 + 内层跨目录分卷，走 `extract_one` 全链穿透 2 层解出内容。
- 串行全量 **181 项 / FAILCOUNT=3**（`test_dead_share_flow` / `test_need_code_gate` / `test_polish_three` 三个既有环境性失败，与本轮无关）。

## [2.2.18] - 2026-10-03

> **本轮重点**：解压大文件的体验整改 —— ①内置 zipfile 引擎改为**独立子进程**执行（解压大 zip 不再冻结界面）；②新增**可选 WinRAR 兜底**，解 7-Zip 打不开的合法加密 Zip64 ZIP。

### 修改
- **解压大 zip 不再冻结界面**：内置 Python zipfile 引擎原先在主进程线程里跑，其纯 Python 解密循环会长时间持有 GIL，把界面线程饿死（真机案：解一个大 zip 时切任何页面都卡死，CPU 跑满一个核）。现在把 zipfile 解压放到**独立子进程**（新增 `workers/zip_worker.py`），GIL 与原生崩溃都被隔离；密码绝不进命令行（写进临时请求文件）。实测 120MB 加密包解压期间主线程存活率 34% → 93%。同时**收紧回退条件**：7-Zip 与 Python 都打不开时不再做注定失败的纯 Python 长尾解压。
- **新增可选 WinRAR 兜底**：7-Zip 对某些**合法**的 Zip64 加密 ZIP 无能为力（真机案：伪装成 MP4 的 Zip64 加密 ZIP，内含两个 7z 分卷，7z 三个版本全部打不开）。回退链现为 `7-Zip → 剥头 → WinRAR（装了才试）→ Python zipfile`。WinRAR **绝不作为硬依赖**，缺失/关闭时静默走原有回退。密码经 `-p` 传（WinRAR 无 stdin 传密码能力），故只作末位兜底且绝不把命令行写进日志。伪装后缀（如 `.mp4` 实为 ZIP）自动建**同盘硬链接**造 `.zip` 等效路径（零拷贝）再喂给 WinRAR。设置页新增「WinRAR 兜底」组（开关 + 路径，支持绿色版）。实测同个 6.67GB 文件：WinRAR 81.8s 解出两个分卷（原 Python 路径 20+ 分钟且冻结界面）。

### 测试
- 新增 `test_pyzip_subprocess.py`（17，含反证：内联版主线程存活率明显更低）。
- 新增 `test_winrar_engine.py`（18，含反证：关闭开关即禁用、失败结果不含密码、硬链接可清理）。
- 串行全量 **179 项 / FAILCOUNT=3**（`test_dead_share_flow` / `test_need_code_gate` / `test_polish_three` 三个既有环境性失败，与本轮无关）。

## [2.2.16] - 2026-10-01

> **本轮重点**：修掉一个「多打开一次网页」的重复触发 —— 复制/截图一张二维码图后紧接着**拖入另一张**二维码图，会连剪贴板里那张旧图也一起再打开一次。

### 修改
- **修复（拖拽二维码图片会重复打开剪贴板里的旧图）**：先把一张二维码图复制（或截图）到剪贴板、让它正常打开一次，随后**拖入另一张**二维码图 —— 除了打开拖入图自己的网页，还会**多打开一次剪贴板里那张旧图的网页**（三次操作开了四个网页）。根因：扫码图去重用的是**单个**「上一张图的指纹」，而拖拽图片与剪贴板图片**共用这条去重键**；拖入一张新图会把去重键覆盖成拖入图的指纹，于是剪贴板里**没有变化**的旧图，在下一轮轮询里被误判成「新图」重新入队，就又打开了一次。现在拖拽改为**不参与剪贴板去重**（拖拽是用户显式意图，与剪贴板来源独立）；剪贴板路径的去重语义**一字不变**。顺带把「同一张图被复制两次」与「拖入图」两种情形都锁进用例。

### 测试
- 新增 `test_drop_image_no_clip_retrigger.py`（9）：核心断言「拖拽后剪贴板旧图不再被重复入队」，并含**反证**（旧的共用去重键行为会让旧图被重复入队）；另锁「拖拽以 track=False 调用」「剪贴板路径同图仍去重」两条不变量。
- 既有 `test_qr_drop.py` / `test_qr_drop_api.py` 的桩随新签名更新（意图不变），全过；`test_qr_drop_api` 新增「拖拽以 track=False 调用」断言。
- 串行全量 **177 项 / FAILCOUNT=3**（`test_dead_share_flow` / `test_need_code_gate` / `test_polish_three` 三个既有环境性失败，与本轮无关）。

## [2.2.15] - 2026-10-01

> **本轮重点**：三处界面/流程修复 + 一处误报修复 —— ①「添加目录」切换监听模式时，勾背后的蓝底不再留在旧卡片上；②关闭实验性后「百度清单 · 含子目录」改用禁用态外观（仍可点选）并给出降级提示；③首次打开新增一次「推荐配置」询问（选它就在默认值基础上改四项）；④修掉日志里误报的「临时密码捕获出错」。

### 修改
- **修复（监听模式蓝底不跟手）**：「添加目录」弹窗切换「监听模式」时，勾和大框都换了，勾背后那块**选中底色却留在上一次选中的卡片上**。根因：底色来自后代选择器 `#modeCard[checked="true"] QFrame#modeCheck`，而切换时只重算了 QLabel 子控件，那个 QFrame 从来没重算。现在切换时一并重算它。验证用**像素级**断言（蓝底在两卡之间是「搬过去」而不是「复制过去」，按主题 token 核对、不写死色值），并做了**反证**：停掉这次重算即复现真机现象。
- **修复（实验性关闭时的降级显示）**：实验性功能关闭时，「百度清单 · 含子目录」实际只能降级按表层处理，外观却与「表层」一样。现在那张卡改用**主题禁用态底色 + 灰字**（**不**置灰禁用，仍可点选；真正的降级在引擎侧），并在卡片正下方给出一行提示说明；重新开启实验性后提示自动消失。
- **新增（首次运行「推荐配置」询问）**：首次打开时问一次 —— 7-Zip 引导**之后**；已装 7-Zip（不弹引导）则直接问。两个选项：「继续使用默认配置」（一个键都不动）与「**使用推荐配置**」（主题蓝 `#primary`，醒目）。选推荐后在**默认值基础上只改四项**：`temp_password_max`=200、`url_trust.open.new_domain_action`=`auto_whitelist`、`url_trust.fetch.new_domain_action`=`auto_whitelist`、`experimental_enabled`=True。沿用既有首次运行闸门，不新增配置键。
- **修复（剪贴板竞态误报）**：日志里会冒出 `临时密码捕获出错: Specified clipboard format is not available`。这是 Win32 剪贴板的**良性竞态**（可用性检查与取数据之间剪贴板换了主人 —— 清空剪贴板那一刻最容易撞上），下一轮轮询自然恢复。现在把它单独归为一类：**捕获路径静默跳过、不记任何日志**；其它真错误照旧记录；基线路径语义不变（启动前的旧内容绝不当新）。

### 测试
- 新增 `test_recommend_and_mode.py`（30）：像素级验证蓝底搬家（含反证）、灰卡的底色/标题色按 token 核对且仍可点选、「只改那四条路径、其余键逐字不变」、「先 7z 引导、后推荐配置」的顺序。
- 新增 `test_clipboard_race_silent.py`（18）：判定口径（英文/1418/中文都认、真错误不误判）、捕获路径零日志、真错误仍记一行、基线路径语义不变。
- 串行全量 **176 项 / FAILCOUNT=3**（`test_dead_share_flow` / `test_need_code_gate` / `test_polish_three` 三个既有环境性失败，与本轮无关）。

## [2.2.14] - 2026-09-30

> **本轮重点**：两件事 —— ①「复制网址去识别二维码」的**默认黑名单**补上常见网盘（不再白白去摸网盘分享页：少一次无谓请求，也少一分 IP 风控风险）；②修掉「**清除日志**」后空态不收的缺陷（那句「暂无日志 / 暂无任务」以前会一直盖着，必须切页才消）。

### 修改
- **默认设置（自动识别 · 黑名单）**：「复制网址去识别二维码时，遇到新网站 → 自动识别 · 黑名单」默认填入 **20 条常见网盘 / 文件分享页**：`pan.baidu.com`、`uc.cn`、`aliyundrive.com`、`alipan.com`、`pan.quark.cn`、`pan.xunlei.com`、`115.com`、`anxia.com`、`123pan.com`、`lanzou.com`、`lanzoux.com`、`lanzoui.com`、`lanzoup.com`、`cloud.189.cn`、`caiyun.139.com`、`weiyun.com`、`jianguoyun.com`、`ctfile.com`、`wenshushu.cn`、`quqi.com`。这些链接指向的是**文件页（分享页）**，不会挂二维码，预置拉黑可以省掉那次无谓请求、也少一分站点风控风险。口径：只影响「识别」用途（`url_trust.fetch`），「自动打开」那套名单**一字未动**；门户站只写文件页子域（不写 `baidu.com` 这类父域，避免连累同域图片 CDN）；匹配含全部子域；**既有 `config.json` 里用户自己的名单一个字符都不动**（默认值只在「没写过」时生效），要放行某个域名加进白名单即可。
- **修复（清除日志后的空态）**：点「清除日志」后，回执行「日志已清除」会正常上屏，但日志区那句「暂无日志」**不消失**，之后再来多少条日志都不消，必须切页重载才消。根因：空态覆盖层只在**整页重载**时重算，而**实时追加**这条路径不重算，偏偏「清除日志」是「先置空态、再由回执行实时追加」的次序。现改为「**追加即收起**」（只影响真的写进了内容的那个视图）：运行日志页 `append_line`、任务页 `_append_log` 追加成功后立即收起对应空态；启动时那条直写日志框的提示同样补上；`TaskPage.set_tasks` 的空态重算移进 `try/finally`，表格装载即便抛错也不会把「暂无任务」留在错误状态上。

### 测试
- 新增 `test_netdisk_fetch_blacklist.py`（18）：单一真源 / 只影响「识别」用途 / 子域命中 / 形近域名不误伤 / `config.example.json` 同值。
- 新增 `test_clear_log_empty_sync.py`（13）：修前 3 项红（正是「回执行上屏后空态不消」「后续日志也不消」），修后全过；含不误伤项（范围=「当前任务」且未选中时，全局行按规则不进该视图，空态该保持可见）。
- 串行全量 **174 项 / FAILCOUNT=3**（`test_dead_share_flow` / `test_need_code_gate` / `test_polish_three` 三个既有环境性失败，与本轮无关）。

## [2.2.13] - 2026-09-30

> **本轮重点**：应用图标换成「**发际线平滑**」版 —— **只重画了发际线那条曲线**，6 条竖向层线的端点随曲线重算；其它元素、配色、规格（7 帧 16/24/32/48/64/128/256、32bpp、PNG 载荷）**一字未动**。

### 修改
- **应用 / 托盘图标（onion-arrow）**：原版发际线是「均匀 Catmull-Rom 过 14 个手放锚点」——切线其实 G1 连续，问题在**曲率在接缝处跳变**（跳变/均值 0.762）；加上锚点间距差 4.7 倍，均匀参数化在疏处发直、密处突然收紧，视觉上就是拐点上一个尖。换参数化只会更差（向心 2.589 / 弦长 5.984），均匀重算则内段控制点与原版完全一致 —— 等于没改，所以**重画曲线**：密集采样后用 **8 个控制点的三次钳位 B 样条做最小二乘拟合**（B 样条天然 C2 连续 → 接缝曲率跳变 0.762 → 0.000），再逐节点区间精确转成三次贝塞尔（SVG 里仍是纯 `<path>`、无任何新依赖）。最大偏差 5.96 单位（画布 400，即 **1.49%**），且集中在原来那个尖角处。
- 三处同步：`autounpacker/assets/onion-arrow.ico`（运行时：托盘 / 主窗 / 精简小窗 / Alt-Tab）、`autounpacker/assets/onion-arrow.svg`（矢量源）、`build_assets/AutoUnpacker.ico`（exe 图标，与前者逐字节相同）。体积 50120 → 51006 字节。

### 测试
- `test_app_icon.py`（既有契约用例，未改）：**18 项全过** —— 含「exe 图标产物与交付 .ico 逐字节一致」「assets 恰好两件（成品 .ico + 矢量源 .svg）」「七帧齐全」「≤80 KB」。
- 串行全量 **172 项 / FAILCOUNT=3**（`test_dead_share_flow` / `test_need_code_gate` / `test_polish_three` 三个既有环境性失败，与本轮无关）。

## [2.2.12] - 2026-09-30

> **本轮重点**：把设置页顶部工具条的「**设置向导**」入口**收起来**（向导尚未施工完成）。**只隐藏按钮** —— 点击处理、配置键 `settings_wizard_done` 的持久化、以及「跳过 / 完成后入口永久收起」的原规则**全部保留**；该控件仍是这个配置键的归属控件（设置页的覆盖契约不受影响）。

### 变更
- **设置页「设置向导」入口暂时隐藏**：新增页面级开关 `_WIZARD_ENTRY_ENABLED`（当前 `False`），按钮不再显示在工作条上。原可见性规则（`settings_wizard_done` 为真时收起）与开关**与**运算后写在同一处，因此施工完成后把开关改回 `True` 即**逐字恢复**原行为；按钮在首帧就按开关隐藏，避免未及刷新时闪一下。顺带确认顶栏副标题（`QLabel#btnSub`）样式只有颜色与字号、无背景与边框，空副标题**不会显形**、不留可见空块。

### 测试
- `test_settings_topbar_and_update_rows.py`：A3 改为断言「入口已隐藏」，并**新增 A3b** 断言「控件与配置键保留」（覆盖契约仍含 `settings_wizard_done`），防止日后有人顺手把控件也删掉。
- `test_page_settings_io.py`：A4b 改为断言「点 OK 后入口仍隐藏」；A4a / A4c / A4d / A4e / A4f 原样通过，**证明点击逻辑与置位规则未变**（Cancel 仍会置位、OK 仍不烧入口）。
- 串行全量 **172 项 / FAILCOUNT=3**（`test_dead_share_flow` / `test_need_code_gate` / `test_polish_three`，环境依赖的既有失败，与本次无关）。

## [2.2.11] - 2026-09-30

> **本轮重点**：修「还原**老**记录时凭空多出一个空文件夹」。先把结论说清：这**不是还原豁免失效**（日志明确「跳过再次解压」），也**不是重复解压** —— 而是 2.2.9 之前在删除回溯里留下的**中间输出目录**（形如 `<源目录>/<源文件去扩展名>`）在还原时被**一起还了回来**。本轮在**还原侧**兜住：这类「程序自建的中间目录」一律跳过，且**不计入失败**。

### 修复
- **还原老记录时凭空多出一个空文件夹（真机）**。现象：从删除回溯还原源文件后，形如 `<源文件名去扩展名>` 的那个**空目录**又出现了。根因：2.2.9 之前产生的记录把「提升后已空的输出目录」也写进了 `deleted_paths`，还原时被一起还原回来（2.2.9 只保证**今后**不再写进记录，**老记录仍在**——本机 118 条里共 37 条带这种无扩展名条目）。
  - **修复**：新增 `recycle._intermediate_dirs()`，用回收站条目的 **`IsFolder`** 精确判定 —— **记录里除「原路径」之外的目录**一律视为解压中间产物、**跳过还原**；且**不计入失败**（回执如实说「已还原 1 个文件」，不再谎报 2 个）。判不出（打不开回收站 / 取不到该属性）时退回旧行为，**绝不误伤**；记录的原路径即使本身是目录也照常还原。
  - **不修改任何历史记录**（不动 `deletion_trail.json`）：老记录原样保留，只是还原时不再还原其间的中间目录。**已经被带回的空文件夹需要手动删一次**（本修复只能防今后）。

### 测试
- 新增离线用例 `test_restore_skips_intermediate.py`（12 项）：老记录 `[源文件, 空输出目录]` 只还原源文件、**空目录的回收站条目一次都没被 `InvokeVerb`**（证明不是「还原了再删」）、回执如实「已还原 1 个文件」；记录里只有中间目录时**不谎报成功**；原路径即使本身是目录也照常还原；替身取不到 `IsFolder` 时不跳过、不崩（退化旧行为）。
- 回归未破：`test_restore_dir_fast.py` 19 项、`test_p03_restore_guard.py` 20 项、`test_restored_exempt_path.py` 16 项、`test_restore_identity_exempt.py` 28 项、`test_promote_empty_intermediate.py` 14 项。
- 串行全量 **172 项 / FAILCOUNT=3**（`test_dead_share_flow` / `test_need_code_gate` / `test_polish_three`，环境依赖的既有失败，与本次无关）。

## [2.2.10] - 2026-09-29

> **本轮重点**：把「队列」这一块**三处口径不一致**的毛病一次理清 —— ① 任务动作集合收敛到**唯一真源**，详情窗 / 行内按钮 / 右栏「需要处理」三处一致；② **行内按钮随状态变化**（已完成行不再出现「重试」，失败 / 待密码行能直接在行内「忽略 / 从队列移除」）；③ 两个**互相打架的旧名字**统一（`ignore` → 「从队列移除」、`mark_done` → 「忽略」，此前侧栏与详情窗正好相反）。另修三个真机 bug：**解压中被「忽略 / 从队列移除」的终态会被解压线程覆盖成「失败」**（并弹一条假失败通知）、**精简窗在主界面清空队列后仍残留一条「已取消」**、以及**「今日统计」被最近 500 条封顶导致少报**。

### 变更
- **任务动作可用性统一（三处同一真源）**：动作集合收敛到新模块 `ui/task_actions.py`（`task_action_set`），任务详情窗、队列行内按钮、右栏「需要处理」共用。规则：**非终态**（排队 / 解压中 / 待密码 / 失败）= 「忽略」+「从队列移除」都给；**终态**（已完成 / 已取消）= 只给「从队列移除」（终态已无可「忽略」者，但任何条目都该能从界面清出队列）。补齐旧缺口：**待密码漏了「忽略」**；**已完成 / 已取消（源文件还在时）漏了「从队列移除」**，那时这两类条目在详情窗里其实无路可走。
- **队列行内按钮随状态变化**：行内不再写死「详细信息 / 打开输出目录 / 重试」三个，而是与详情窗同源；动作列宽度按本屏最宽的一行自适应。已完成行不再出现无意义的「重试」；失败 / 待密码行**可直接在行内**「忽略 / 从队列移除」，不必双击进详情窗。
- **「需要处理」侧栏与详情窗对齐 + 消歧命名**：`ignore`（**软取消**：置「已取消」终态、保留记录与日志）统一叫「**从队列移除**」；`mark_done`（**人工转为完成**：置「已完成」终态并在该任务日志补一条注明「人工转换」的记录）统一叫「**忽略**」。此前侧栏把 `ignore` 叫「忽略」、详情窗把 `mark_done` 叫「忽略」——**同名指相反动作**，极易误操作。宿主侧补上从侧栏触发 `mark_done` 的处理路径（此前即使发出也会被静默吞掉）。
- **收尾类动作点完即关闭任务详情窗**：「从队列移除」与「忽略」都会让该条目离开待处理范围，窗口随之关闭（记录仍在，软取消语义不变）；「跳转到密码本」同样交棒关窗。其余动作（重试 / 打开输出目录 / 复制…）留在窗内，以便看到执行后的新状态。

### 修复
- **解压进行中被「忽略 / 从队列移除」，终态被解压线程覆盖成「失败」**（真机竞态）。现象：点了「忽略 / 从队列移除」（任务已是「已完成 / 已取消」），随后却看到它变成「失败」，还弹一条假的「智能解压失败」。根因：解压线程拿到中止结果后**无条件**再写一次 `failed`，把用户的人工判定覆盖掉。修复：新增 `db.update_task_state_if_open()`，把「任务是否仍在排队 / 解压中」做成 **SQL 原子条件**（`WHERE state IN ('queued','extracting')`），与解压线程的写入天然互斥——用户先写终态则线程**写不进去**：保持你的终态、不报假失败、把目录状态收回「监听中」（不留卡住的进度），并撤销本次刚建的删除回溯记录（避免留下永远停在「已记录」的僵尸记录）。**真失败路径语义一字未改**。
- **精简窗残留「已取消」**（真机：完整界面把队列全忽略 / 全移除后，精简小窗仍显示一条「已取消」）。根因：精简任务列表把「队列 + 历史」并起来、只滤掉「已完成」，于是留在历史里的「已取消」一直显示，与完整界面「队列」口径不一致。修复：行集合收敛为**待处理白名单**（排队 / 解压中 / 待密码 / 失败），与小窗小标题的统计口径完全一致——**主界面没有待处理条目，小窗必空**。
- **「今日统计」被最近 500 条封顶而少报**：原实现取最近 500 条历史任务再按当天过滤，**更早创建、当天才跑完**的那批会被漏掉（漏的是「旧的」，今天新增的反而不会漏；只有当"今天发生的事"自身超过 500 条时才会连今天一起少算）。修复：新增 `db.count_history_since(今天零点)`，按时间条件（`finished_at` 为准，为 0 回退 `created_at`）**直接聚合、不带 LIMIT**，今天多少就是多少。

### 测试
- 新增离线用例 `test_task_abort_keeps_state.py`（16 项）：中止后终态保持用户设定的「已取消」（**不被改成失败**）、无假失败日志、目录状态收回「监听中」、僵尸回溯记录被撤销；**对照**非中止的真失败仍写失败并记日志、回溯标失败；原子守卫本身（未终态可写 / 终态写不进 / 非法 id 安全返回）。
- 新增离线用例 `test_today_stats_no_cap.py`（13 项）：造 620 条「三天前创建、今天完成」——旧口径（limit=500）确实只拿得到 500 条（这就是漏算来源），新计数 620 不封顶、密码命中与失败同口径、昨天的条目不混入；`finished_at=0` 回退 `created_at` 的**真回退**验证；非法 since 不抛。
- 新增叶子模块 `ui/task_actions.py`：项目有 `test_import_graph_acyclic` 硬闸门，共享动作真源必须落在**无环的叶子模块**（首版放在 `dialogs/task_details.py` 里用惰性导入，被它抓出 4 个导入环，遂下沉）。
- 既有契约用例随**有意的行为变更**同步（非弱化断言）：`test_task_details_dialog.py` 133 项、`test_ui_widgets_m2.py` 139 项、`test_need_retry_action.py` 11 项、`test_compact_window.py` 114 项。
- 串行全量 **171 项 / FAILCOUNT=3**（`test_dead_share_flow` / `test_need_code_gate` / `test_polish_three`，环境依赖的既有失败，与本次无关）。

## [2.2.9] - 2026-09-29

> **本轮重点**：把「删除回溯 → 还原」整条链路的三处真机毛病一次修清 —— ① 还原**又慢、进度框还一直转**（其实文件早就回来了）；② 还原**豁免**虽已生效，却**凭空多出一个同名空文件夹**；③ 还原豁免的判定**不再依赖本程序登记**（用资源管理器还原同样生效）。另外把通知开关按**类型**从 7 个精简为 **4 个**（成功 / 报错 / 必要提醒 + 总开关，**成功类默认关**），并在设置页新增「支持作者」入口。

### 变更
- **通知开关按「类型」归并（7 → 4）**：`notify_extract_ok` / `notify_extract_bad` / `notify_share` / `notify_watch` / `notify_url_failed` / `notify_tray` 六个**功能**开关合并为三个**类型**开关 —— **成功与完成提示**、**报错提示**、**必要提醒**（+ 总开关 `notify_enabled`）：**成功类默认关闭**，报错 / 必要提醒默认开启。归并只改「哪个键管哪条标题」，**不改任何事件是否通知**；旧键（含更早的功能键）由 `_sanitize_cfg` 按「任一为真即为真」的 **OR 语义**迁移后静默丢弃，**天然幂等**。注意 `notify_success` / `notify_error` 既是旧键名也是新键名：迁移先把三类结果算进局部变量再统一写回、最后 pop 的旧键清单**不含**这 3 个新键，故迁移值绝不会被误删。通知行不再受「实验性」总开关门控（类型轴横跨实验性与非实验性事件），设置页通知行数随之下调。
- **设置页新增「支持作者」**（页尾，紧随「版本与更新」）：一行说明 + 「打开 GitHub 仓库」按钮，点击在**默认浏览器**打开项目仓库（地址取 `updater.GITHUB_REPO` 单一真源，新增 `updater.repo_url()`）。**纯跳转**：不联网检查更新、不改动本机任何文件、不落任何配置键（覆盖契约仍恰为 `DEFAULT_CONFIG` 顶层键）。

### 修复
- **删除回溯还原「很慢 + 进度框不停」（真机：文件其实已经回来了，进度框还在转）**。根因：记录的 `deleted_paths` 里除源文件外还混进了**提升后已空的输出目录**（中间目录），而单目标还原 `_restore_one` **只认文件身份** —— 目录**实际还原成功**却归属不上，于是白轮询满 `60 × 0.5s = 30 秒`才报「失败」；并且**每个**目标都重新**全量枚举回收站**、对**每个条目**都读一次 `System.Recycle.DeletedFrom`（Shell 慢调用），整体非常慢。修复：① **名称先筛** —— 只对名字命中的条目读 `DeletedFrom`，剪掉最贵的那批慢调用；② **一条记录只枚举一次**回收站，多目标共用同一份快照；③ 原位置「本轮由空变有」即认定为落点（**文件与目录都算**，不再要求必须是文件），目录目标不再白轮询；④ 回收站里找不到的目标**立即失败**、绝不空转。（「删了再还原就秒成功」是因为新删项排在枚举最前面、且只有 1 个目标。）
- **还原之后凭空多出一个同名空文件夹（真机：豁免已生效，仍冒出一个 `<源文件名去扩展名>` 的空目录）**。根因：伪装文件的解压输出目录就是 `<源目录>/<去扩展名同名>`；`promote_extracted_content(delete_src=True)` 在内容提升出去、输出目录变空之后**无条件把它送进回收站**，它因此被记进 `deleted_paths`（可还原），用户之后在回溯页还原源文件时就被**一起还原回来**。（`delete_src=False` 分支一直是「原地清理」，只有 `True` 分支漏了这一手。）修复：输出目录**已空**时改为**原地 rmdir**（复用 `remove_empty_dirs`），**不进回收站、不记回溯**；只有目录树里**仍有文件残留**（提升没搬干净）时才回收 —— `_dir_has_files` 判空，异常一律按「有文件」保守处理，**绝不丢内容**。
- **还原豁免不再依赖本程序登记**：只要回溯记录里存在一条路径相同（大小写归一，`resolve` + `normcase`）、状态为 `deleted/restored`、且身份 `(size, mtime 容差 2.0s)` 与磁盘上文件一致的记录，就认定「这是从删除回溯还原回来的源文件」并跳过再次解压 —— 因此**用资源管理器还原**（本程序没机会登记豁免）同样生效，这正是真机「还原回来的文件又被解压、再被删」的根因。身份变化（重新下载 / 替换）后自动失效，**绝不误挡真正要处理的新文件**；记录缺身份信息时该条不算命中。

### 测试
- 新增离线用例 `test_restore_dir_fast.py`（19 项）：名字不匹配的回收站条目**零** `ExtendedProperty` 调用（名称先筛）/ 一条记录只枚举一次回收站 / **目录目标可还原且一次轮询内返回** / 原位置本就有同名目录时**绝不误报成功** / 找不到目标时**零轮询**即失败 / 文件目标旧契约保持。
- 新增离线用例 `test_promote_empty_intermediate.py`（14 项）：已空的输出目录**不进回收站**（因而不可能进 `deleted_paths`）、确已**原地清理**、提升内容完整、删除意图里不含该目录；**有文件残留时照旧回收**（绝不丢内容）；输出目录不存在时提升早退并**绝不删源**。
- 新增离线用例 `test_settings_support_author.py`（17 项）：文案逐字（用「仓库」而非「项目仓库」）/ 按钮打开仓库首页 / 打开失败**如实回执** / 点击**不写配置** / 搜索同义词能命中。
- 既有承重用例未破：`test_p03_restore_guard.py` 20/20（「绝不谎报成功」契约）、`test_restored_exempt_path.py` 16/16、`test_delete_source_flag.py` 40/40（**真 7-Zip** 跑完整删源/提升链路）、`test_page_settings.py` 108/108。
- 串行全量 **169 项 / FAILCOUNT=3**（`test_dead_share_flow` / `test_need_code_gate` / `test_polish_three`，环境依赖的既有失败，与本次无关）。另有两项已知偶发（Qt offscreen `0xC0000005`）在本次全量里出现，**隔离重跑 2/2 全绿**，非本次引入。

## [2.2.8] - 2026-09-29

> **本轮重点**：① 取码小窗补齐动作按钮——完整模式**两个**（「全部下载（Alt+2）」/「挑选文件下载（Alt+3）」）、精简模式**一个**，旧文案「本次使用」改为「全部下载」；② **取码小窗在精简 ⇄ 完整切换时不再丢失**（两套表面交接请求、**倒计时连续**）；③ **还原豁免修好了**——从删除回溯还原回来的源文件不再被重复解压（真机根因是身份比较漏了 mtime 容差）；④ 应用图标换成交付的**洋葱-箭**（精简到 `.ico` + 矢量源两个文件）；⑤ 修一个「以前能解、现在卡」的真机回归——多段伪装 ZIP 的**剥离起点偏移算错**，导致 7-Zip 被喂了坏副本、白掉进纯 Python 兜底（实测 1.79GB 包空转约 25 分钟）。另外把 `.gitignore` 补上「交付物里的内部交流材料」守门（这类文档绝不入库）。

### 新增
- **应用图标（洋葱-箭）**：交付的多尺寸图标随包放进 `autounpacker/assets/`，**精简到只留成品 `onion-arrow.ico`（内含 16/24/32/48/64/128/256 七帧）+ 矢量源 `onion-arrow.svg`**（原 17 个文件 268.9 KB → 2 个 51.8 KB；散装各尺寸 PNG 与透明底版全删——代码只用 `.ico`，多尺寸由 ico 自带，SVG 留作矢量母版）。`make_tray_icon()` 改为**优先加载真 .ico**、取不到时**回落旧绘图**（行为不变、绝不返回空）；新增 `app_icon_path()` 同时覆盖**源码运行**与 **PyInstaller 冻结运行**（`sys._MEIPASS/assets`）两种定位。接入点：托盘图标 / 主窗 / 精简小窗 / **`QApplication.setWindowIcon()`（此前未设，任务栏与 Alt-Tab 用的是默认图标）**。打包侧：`tools/build_exe.py` 的 exe 图标改为**直接用交付 .ico**（不再"渲染 64×64 再放大"，避免糊），`AutoUnpacker.spec` 的 `datas` 增加 `autounpacker/assets/` 以便冻结态取到图标。
- **`.gitignore` 增加「交付物里的内部交流材料」守门**：`autounpacker/assets/*.txt`、`assets/*.md`、`assets/README*` 一律不入库。图标/素材包常夹带交付说明、设计稿说明等**内部交流文档**（如原 `ICON-README.txt`），按仓库既有约定（见 `.gitignore` 的「本地排查/笔记文件」「内部维护笔记」两段）绝不公开；`assets/` 只允许成品资源（`.ico/.png/.svg` 等）。已核对：**已跟踪文件里没有任何内部交流材料**（历史上也从未上传过）。

### 修复
- **取码小窗在「精简 ⇄ 完整」切换时丢失（真机：无提取码链接的填码窗一切界面就没了）**。现象：实验性开启、复制一个**无提取码**的分享链接弹出的填码窗，一切换「精简界面 / 返回完整界面」就整个消失，用户再也没法填码。根因：这条流程有**两套互不相识的表面**——完整模式是贴主窗右缘的 `ShareCodeAskDialog` 浮窗（主窗 hide 时被一起隐藏），精简模式是 `CompactWindow` 的 CODE 页；`_toggle_compact` 只做「隐藏一方、显示另一方」，**没有任何交接**，`ui_compact` 一变另一边完全不知道有未完成的取码请求。
  - **修复**：给取码请求引入**与界面无关的绝对截止时刻（deadline）**，切换时把未结束的请求**交接**到目标模式的表面：`_pending_ask()` 在切换**前**快照（surl/url/share_uk/force_pick/deadline），`_carry_ask_across_mode()` 先静默收掉来源表面（`leave_code()` / 摘掉 `on_decision` 再 close，**绝不产生决策回调**，避免两份同屏），再在目标表面重建。倒计时数学收敛到 `dialogs/common.ask_deadline()` / `remain_from_deadline()` **唯一真源**，浮窗与 CODE 页共用 ⇒ **切换后倒计时连续、绝不重置为满额**。没有未结束请求时是 no-op（绝不凭空弹窗）。
  - 回归用例 `test_share_ask_carry.py`（19 项）：两方向交接、字段一致、旧表面静默收掉、**决策回调一次都不触发**、no-op；并用**真实等待**量化倒计时共用（显式「只剩 30 秒」的 deadline → 交接后仍 ~30 且真在走 → 再切回仍是同一个 deadline）。
- **还原豁免失效（真机：从删除回溯还原的源文件又被解压、再被删）**。现象：用户还原的某个**伪装成视频的压缩包**回到监听目录后，监听线程**又完整解压了一遍**（日志 `18:01:57 === 处理 ===` → `18:02:18 === 完成，穿透 1 层，共 8 个文件 ===`），豁免完全没生效；查 `deletion_trail.json` 该记录 `restored_exempt = None`（**登记已被清掉**）。
  - **根因**：`records.is_restored_exempt` 用 `list(e.get("ident")) == ident` 做**精确浮点相等**比较 mtime；而回收站往返后 mtime 常有**亚秒级偏差** ⇒ 判成「已被替换」⇒ 不豁免、**并把登记顺手清掉**（所以事后看是 `None`，日志里连豁免那行都没有）。仓库自己的口径 `deletion/recycle._same_identity` 明明是「大小相等 + **mtime 容差 2.0s**」——同一份「文件身份」语义在两处各说各话。既有用例 `test_p03_restore_guard` 之所以没抓到：它用 `os.utime` 把 mtime **精确设回**记录值，恰好掩盖了这个缺陷。
  - **修复**：抽出 `records._ident_matches(stored, now, mtime_tol=2.0)`，与 `recycle._same_identity` **同源同容差**（大小必须相等；mtime 容差 2.0s）；`is_restored_exempt` 改用它。真实替换（偏差远超容差）仍照旧失效并清登记。
  - 回归用例 `test_restored_exempt_path.py`（16 项）：**改前 F1/F2 必失败**（亚秒偏差 ⇒ 判不豁免且登记被清空），改后全绿；`test_p03_restore_guard.py` 20/20 未破。
- **多段伪装 ZIP 剥离起点偏移（真机：一个伪装成视频的多段文件，1.79GB）**。现象：文件 = MP4 前导 + 内嵌 ZIP；7-Zip 打不开原文件 → 程序「剥离伪装头后重试」→ **副本 7-Zip 仍 rc=2 / `Unavailable start of archive`** → 掉进「改用 Python zipfile 重试」（纯 Python 逐字节解压 1.79GB ZipCrypto 流，**约 25 分钟且期间零输出**），看起来像卡死。
  - **根因**：`strip_embedded_zip` 用 `min(i.header_offset for i in entries)` 当归档起点。但 `header_offset` 是**相对归档起点**的偏移（不含前导数据），多段伪装时它会落在前导区里的**伪 local header** 上 ⇒ 从它起切**少切一截头**（实测少 39 字节），副本头被截断，7-Zip 必然判 `Unavailable start of archive`。
  - **修复**：起点改用**权威算法**（由 EOCD 反推）：`起点 = EOCD绝对位置 − (中央目录偏移 + 中央目录大小)`；`end` 直接用文件尾（归档尾部即文件尾），不再自行推算注释长度。真机样本实测：剥离产物由 `1907155491` → **`1907155530`** 字节（= 7-Zip 报告的期望值），`7z l` 由 **rc=2 → rc=0**，**7-Zip 直接就能解**，Python 兜底不再触发。
  - **附带**：顺手核实「错密码假命中」不成立（ZipCrypto 判据正确：真密码命中、错密码与空密码实测全部返回 `None`），故未改动 `_test_password_any`；仅在 Python 兜底入口对 ≥200MB 归档**提前如实告知**「纯 Python 解压可能需较长时间、期间无进度输出」，避免再次被误判为卡死。
  - 回归用例 `test_polyglot_strip_offset.py`（12 项，含结构复现 + 真机同构的 39 字节偏移）：**改前 3 项必失败**（`EOCD` 反推起点为 `-41`，与真机 7-Zip 报的 `Offset = -39` 同构），改后全绿。
- **顺带修掉一个新用例的偶发死锁**：`test_autostart_and_tray.py` 先 `ensure_all_domains()` 触发 7-Zip 后台探测线程 lazily import `dialogs.sevenzip`、同时主线程 import `MainWindow`，会在模块锁上撞出 `_DeadlockError(ModuleLock('autounpacker.ui.dialogs.sevenzip'))`（真机表现为偶发失败）。固定为先 import `MainWindow` 再建 `SettingsPage`，消除该竞态。

### 测试
- 新增离线用例 `test_polyglot_strip_offset.py`（12 项断言：权威起点复现 / 产物逐字节一致 / 头部齐整 / 条目齐全 / 普通 ZIP 不回归 / 非 ZIP 与空档案返回 None）。
- 新增离线用例 `test_app_icon.py`（18 项断言：资源已精简为「.ico 七帧 + 矢量源」/ 真 .ico 加载覆盖多档 / 内部交流文档不进包 / 旧绘图兜底仍可用 / 冻结态优先 `_MEIPASS` / 打包产物与交付 .ico 逐字节一致）。
- 新增离线用例 `test_restored_exempt_path.py`（16 项断言：还原登记的路径写法归一、mtime 容差内仍豁免且登记不被清、超容差才失效）。
- 新增离线用例 `test_share_ask_carry.py`（19 项断言：取码请求跨模式交接两方向 / 字段一致 / 旧表面静默收掉 / 绝不触发决策回调 / 无请求时不凭空弹窗 / 真实计时验证倒计时共用）。
- 新增离线用例 `test_share_ask_buttons.py`（22 项断言：完整模式两个动作按钮与文案 / 码空都置灰 / 两按钮分别产出 `once` 与 `pick` / 宿主 `pick` 与标记都强制挑选 / **精简模式恰好一个**动作按钮 / 精简模式下 Alt+3 确实进入小窗 PICK 页且完整模式才用独立挑选窗）。
- 既有文案类断言随「本次使用 → 全部下载」同步更新（`test_w1_ask` / `test_ux_fixes` / `test_compact_window` 仅改按钮文案，断言强度不变）。
- 串行全量 **160 项 / FAILCOUNT=3**（`test_dead_share_flow` / `test_need_code_gate` / `test_polish_three`，环境依赖的既有失败，与本次无关）。

## [2.2.7] - 2026-09-29

> **本轮重点**：把百度网盘客户端集成从「一处硬编码 + 零版本概念」变成**可配置 + 可探测**——客户端**进程名可由用户在设置页配置**（默认与历史硬编码逐字一致），并新增**客户端版本探测**（只记录 / 展示，**绝不阻断**）；新增**开机自启**（静默启动，不弹主界面）与托盘「使用精简界面」一键入口。修复方面：**设置项气泡只剩文字没有背景**、以及**启动期日志重复上屏**（真机「两组重复的日志」）。百度相关结论由一次抓包复盘驱动，见下方「调查记录」。

### 新增
- **开机自启（静默启动，不弹主界面）**：设置 →「系统与维护」新增「开机自启」一项。勾选即在**当前用户**的启动项 `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` 写入 `AutoUnpacker` 值（无需管理员 / 免 UAC），取消即删除。命令行 `<启动命令> --autostart`：冻结运行用 `"<exe>"`，源码运行用 `"<pythonw.exe>" "<main.py>"`（优先 pythonw，避免留控制台黑窗）。`--autostart` 复用既有语义——**隐藏到托盘启动、不调用 `start_interface()`**（不弹主界面），发现已有实例时不唤醒、静默退出。真源是**注册表**：`autostart_enabled` 仅作期望状态缓存，启动时 `sync_from_registry()` 以注册表实际状态双向校正，勾选/取消后按读回的实际状态回填控件（写失败不撒谎、把勾选弹回去并提示）。新增模块 `autounpacker/autostart.py`（纯 stdlib `winreg`，非 win32 安全 no-op，依赖可注入故可离线测）。
- **托盘菜单「使用精简界面」**：完整界面下右键托盘图标，新增一项一键切到精简小窗（与右上角「⤡ 精简界面」同一入口 `_toggle_compact(True)`）；仅在**完整模式**下可见，精简模式下改由既有「返回完整界面」承担，两者互斥不重复出现。

### 变更
- **取码小窗的动作按钮（完整模式两个 / 精简模式一个）**：完整模式的「分享缺提取码」浮窗改为**两个动作按钮**——「**全部下载（Alt+2）**」整包提交、「**挑选文件下载（Alt+3）**」先挑文件再下载；**精简模式的 CODE 页刻意保持一个动作按钮**（「全部下载」），挑文件走全局 Alt+3 手势。Alt+2 在该小窗上的旧文案「本次使用」已按新语义改为「**全部下载**」（Alt+3 的功能此前改过，旧名已不达意）。决策词表新增 `kind="pick"`（`{"mapped","once","pick","ignore"}`）：宿主任一命中 `kind == "pick"` **或** `_share_ask_force_pick` 标记即强制走挑选路径，两条来源互不干扰。
- **客户端进程名可配置**：新增 `baidu_client_proc_names`（逗号分隔字符串，默认 `BaiduNetdisk.exe,YunDetectService.exe,BaiduNetdiskHost.exe`）；设置 → 链接与网盘 新增同名文本行（实验性组，随总开关置灰）。解析口径：半角 / 全角逗号分隔、逐项去空白、大小写不敏感去重、单项截 64 字符、最多 32 项；**留空 / 全是分隔符 / 键缺失一律回落到内置三进程名**（绝不返回空表）。`share._client_running()`（`tasklist` 子串匹配）与 `watch._baidu_running()`（Toolhelp32 按映像名精确匹配）**共用同一个解析器**，避免两处口径漂移——百度若改名 `BaiduNetdisk.exe`，用户改配置即可，不必等发版。
- **客户端版本探测（只报不拦）**：`baidu/db.py` 新增 `_registry_client_exe()`（从协议关联命令解析 exe 路径，`_registry_install_dir()` 改为复用）、`parse_version()` / `version_below()`、`client_version()`——优先读 exe 的文件版本资源（纯 stdlib `ctypes`：离线、失败返回 `None`、成功后缓存），回落卸载项注册表的 `DisplayVersion`。唤起时 info 记一行；**已知**版本低于软阈值 `MIN_WAKE_VERSION = (4, 8, 0)`（取自百度网页端 `GUANJIA_VERSION_COMPARE`）时**只多一条 warning**，**不阻断、不延迟、不重试**。成功文案仅在探测到版本时追加「（客户端 X.Y.Z.W）」，探测不到则**逐字保持旧文案**。

### 调查记录（百度网页下载策略 / 调端，供日后回查）
原始抓包在 `backup\20260928  charles-------\`（含 Charles `.chlz`，未改动）。

1. **「点下载不拉起客户端、反而走浏览器 / IDM」不是故障，是网页有意的 `browser-direct` 策略**。老分享页控件 `function-widget-1/pkg/download-all_28d4802.js`（`config.js` 模块）的策略函数：
   `if(!experimentEnabled || !valid) return "legacy"; if(isdir) return "folder-dialog"; if(total >= 3GiB) return "over-3g-dialog"; var n = (50MiB > total); return (1===count && n) ? "browser-direct" : isSvip ? "browser-direct" : …`
   实测代入：单文件 + `size=1918389818`（1.79 GiB ⇒ `n=false`）+ **`is_svip=1`**（页面 locals / `user_tag`）⇒ 只剩 `isSvip` 分支 ⇒ **`browser-direct`**。调用栈实证：`newPolicyPromise.then` → `startNewPolicy(H)` → `"browser-direct"` → `E()` → `downloadDirect.start` → `ajaxGetDlinkShare`；`/api/sharedownload` 请求体为 **`encrypt=0`**（明文 `list`），dlink 带 **`bid=websviplargefile`**、`vip=2`、`resvsflag=1-0-0-1-1-1`。该分支是 `return void E();`，**结构上永不触达客户端**——所以整份抓包里 `baiduyunguanjia://`、`/api/invoker/*`、本地端口探测**零出现**。
2. **网站上两个「看起来一样」的按钮其实是两种动作，老客户端只认其中一种**：
   - 「**打开客户端**」（首页头部，`jumpDir:false`、`route:"allFile"`、`btn=top_invoke_btn`）→ 埋点 `invoke_method:"schema"` ⇒ **成功**；
   - 「**打开电脑端**」（我的文件 / 操作区，`jumpDir:true`、`btn=operate_invoke_btn`、desc「web页面的文件打开电脑端」）→ `invoke_method:""`（两种方式都没成功）⇒ 随后按 `jumpToDownloadOnFail` **去下载 `BaiduNetdisk_8.8.8.101.exe` 安装包**。
   两者共用同一调端器 `invokeApp(…, {invokers:["schema","local-service"]})`，且**本地服务端口 `10000…10005` 在两次里全部被拒**——**探测结果完全相同、结果却一成一败**，故差异只在「动作 / 参数」（`jumpDir` 是否带目标）而不在环境 ⇒ **schema 通道本身可用，缺的是老客户端对该动作的支持**。
3. **调端通道与阈值（新版分享页实测）**：`GET /api/invoker/get`（取 `browserId`，缓存进 localStorage）→ `GET /api/invoker/online?browserId=`（`online`：`1`=带版本、`2`=版本未知）→ `POST /api/sharedownload`（客户端通道带 **`encrypt=1` + `extra.sekey`**；已知版本时再带 **`ct=pcygj&cv=<版本>`**）→ `POST /api/invoker/send`（`{"method":"DownloadShareItems",…}`）→ **`status=0` 即服务器长连接成功**；`status=1/2/3` 回退本地 HTTPS（`https://localhost.pan.baidu.com:10000..10005/guanjia?method=getversion` → `/downloadpc`）→ 再退 **`baiduyunguanjia://evoked-download/?browserId=&seq=`**（schema）→ `/api/invoker/check` 轮询收尾。阈值：网页 `GUANJIA_VERSION_COMPARE="4.8.0"`（**只决定用哪种调端方法，不拦截**）、本地连接器 `minVersion="5.3.4.5"`、网页黑名单区间 `[7.37.0.0, 7.37.1.0)`。
4. **已排除的三条**：① **客户端版本过低** —— 同机同版本换干净浏览器即成功，且实测旧客户端为 **`7.44.0.5`**，远高于 `4.8.0`；② **去广告插件** —— 单变量对照的两份抓包均 **0 个 `ERR_BLOCKED_BY_CLIENT`**，而失败那份的全部拦截都落在埋点上（关键请求全 200）；更早那份的 84 个拦截**推测**是 **IDM 集成扩展**取消浏览器下载所致；③ **本地服务** —— 见第 2 条，两边探测结果相同。
5. **对本程序的意义**：本程序走 `/api/invoker/*` + `baiduyunguanjia://evoked-download/?browserId=&seq=`，**恰好是网页自己失败时的最后兜底**（同机实测可用）。但**该协议的「动作名」敏感**：`baiduyunguanjia://<动作>`（`evoked-download` / `evoked-common` / `open-wangpan` …）决定老客户端认不认——**不要随意改动动作名**；将来扩展先按此口径抓包验证。

### 修复
- **设置项「补充信息气泡」只剩文字、没有背景（真机）**。根因：`WA_TranslucentBackground`（先前为修「圆角黑角」而加）会**隐含 `WA_NoSystemBackground`**，Qt 因此**跳过整个 `paintBackground()`** —— 而顶层窗的 QSS `background`/`border` 恰好只在那里绘制，于是 `#settingsBubble` 的卡面与边框整个不再绘制，真机上只剩文字。修复：`_InfoBubble` 改为在 `paintEvent` **自绘**圆角卡面（颜色/圆角全取自既有主题 token，不新增颜色）；自绘属于控件自身绘制，在半透明 backing store 与阴影 effect 源 pixmap 里都会被渲染，圆角路径**之外**的像素保持 `alpha=0`，**圆角外仍真正透明（不回到黑角）**。同时移除已失效的 QSS 背景规则（避免双写）、并给固定态打 `pinned` 动态属性使 `ctl_focus` 边框真正生效（此前该属性从未被设置，是既有小缺陷）。回归用例 `test_bubble_corners.py` 的 P 组口径随「自绘」更新为更贴近真机诉求的断言（四角未被卡面填满 + 中心确为卡面）。
- **启动期日志重复上屏（真机现象：启动后出现「两组完全相同的启动日志」）**。根因：`Hub.log()` 一次调用做三件事 —— 落盘、写 `log_index`、入 GUI 队列；而 GUI 有**两条**上屏路径：① 装载 / 整页重载按 `log_index` 渲染快照（`clear` + 重建）；② `_drain()`（构造期 200ms 定时器）把队列项交给 `_append_log()` **实时追加**。启动期后台线程（实验性探测 / 监听器）**先**写日志，窗口随后才装载 —— 路径①把这几行画上屏，200ms 后路径②又把队列里同一批积压项追加一遍 ⇒ 同几行上屏两次。**落盘文件与 `log_index` 只有一遍**（源头没重复，重复纯在视图）；「该任务日志」视图（「全部」模式）同一 bug。
  - 修复：`hub.log()` / `emit_record()` / `notify()` **先落库拿到行 id、再入队**，队列项带该 id；`_reload_log_page()` / `_refill_task_log()` 记下本次快照已画的行 id 集；`_append_log()` 对两个视图**按行 id 精确跳过**「快照里已有」的队列项。装载**之后**写入的行（含与旧行**完全同文本**的新行）照常上屏 —— 按 id 去重，绝不做文本启发式吞并。
  - 回归用例 `test_log_startup_dedup.py`（25 项断言）：改前 **12 项失败**且逐条复现真机「各 2 次」，改后全绿。

### 测试
- 新增离线用例 `test_baidu_resilience.py`（261 行）：进程名解析 / 回落 / 上限与截断、`parse_version`、`version_below`、`client_version()` 对不存在路径返回 `None` 且不抛、探测失败不污染成功缓存。
- 新增离线用例 `test_log_startup_dedup.py`（25 项断言，见「修复」）：启动行在日志页 / 「该任务日志」视图各恰好 1 行，落盘与 `log_index` 各 1 行，且新行（含同文本新行）照常上屏。
- 新增离线用例 `test_autostart_and_tray.py`（28 项断言，注入假 `winreg`，绝不写真实注册表）：`entry_command` 冻结/源码两形态、`enable`/`disable`/`is_enabled` 幂等与读回、`apply()` 写失败不撒谎、`sync_from_registry` 双向校正、config 键契约与覆盖、托盘「使用精简界面」在完整/精简两模式下的可见性与触发、气泡自绘卡面（中心=card_bg、四角未填满、边框随 `pinned` 取 `card_border`/`ctl_focus`）、QSS 已无 `#settingsBubble` 背景规则。
- 串行全量 **155 项 / FAILCOUNT=3**（`test_dead_share_flow` / `test_need_code_gate` / `test_polish_three`，环境依赖的既有失败，与本次无关）。
- 默认行为零漂移已核对：`_effective_client_proc_names({})` 与历史硬编码三进程名**逐字一致**；版本探测走软告警，异常与未知版本都不改变原文案。

## [2.2.6] - 2026-09-28

> **本轮重点**：隐私总开关——新增「监听剪贴板」，关闭后本程序**完全不读取剪贴板**（轮询 / 启动基线 / Alt+2·Alt+3 的 Qt 级读三处全部短路，**写**剪贴板不受影响）；同时把一批默认值按实际使用收敛（通知类多数默认关、快捷键改 Alt+1/2/3、解压后体积上限默认改成「不限制」），并修掉底栏提示关不掉、补充信息气泡四角黑角、拖拽行为弹窗文字被裁等一批看得见的毛病。

### 新增
- **「监听剪贴板」总开关**（设置 → 剪贴板与二维码）：关闭后本程序完全不读取剪贴板——轮询捕获、启动基线（`QRMonitor.start()` 的一次性基线）、Alt+2/Alt+3 按压时的 Qt 级快路径读取，三处全部短路；**写入剪贴板**（日志链接的静默复制等）不受影响。关闭时依赖剪贴板读取的 5 行（二维码识别 / 复制网址自动识别 / 自动存进密码本 / 网址不当密码记录 / 更严格的密码过滤）整行置灰，行名旁常驻「需开启剪贴板监听」小标。
- **主窗位置 / 尺寸 / 最大化记忆**：`saveGeometry()` 落 `main_geometry`（与精简窗同款 base64、同款坏值回退与限长），拖动 / 缩放期间 500ms 防抖合并写盘、关闭时恰好落盘一次；设置页「外观与快捷键 → 主界面」新增「主窗位置记忆」行与「重置主窗位置」按钮。默认尺寸由 1440×880 收小为 **1280×800**（仍按屏幕可用区自适应）。

### 变更
- **默认值收敛**：
  - 安全检查组**六个数值行全部支持留空**（留空 / 0 = 该条规则关闭）：解压后体积上限默认由 50 GB 改为**留空 = 忽略**；其余五项（文件数量预警、体积膨胀预警 / 拦截倍数、膨胀拦截的最小体积、磁盘剩余空间下限）也统一「留空 = 关闭」语义（0 为哨兵值，空白显示）。
  - 通知类默认关闭「发现压缩包 / 解压完成 / 已最小化到托盘 / 程序已在运行 / 网盘批次完成」，**新任务与历史重复默认开启**。
  - 二维码识别默认动作改为**「恢复刚复制的提取码」**；更严格的密码过滤默认开启，临时密码保留上限 200 → **50**；域名重定向规则改为中性示例（example1.com → example2.com）。
  - 分享等待 60 → **120 秒**；底栏滚动提示默认关闭；全局快捷键默认改为 **Alt+1 / Alt+2 / Alt+3**（后两个仍属实验性功能，实验性总开关关闭时不注册）。
- **删除回溯去向实时化**：状态文案由固定的「已删除（回收站）」改为「**已删除 · 回收站**」/「**已删除 · 已清空**」——按记录内每个删除路径所在卷查询回收站计数（按卷一次查询 + 45s 短 TTL 缓存，一次渲染同一卷最多查一次）；只有**全部所在卷计数可查且为 0** 才断言「已清空」，计数 > 0 或不可判定一律回退「已删除 · 回收站」（绝不做当前位置的承诺）。

### 修复
- **底栏滚动提示关闭后不消失**：响应式代码按宽度无条件把 ticker / 「使用提示」重新显示，把用户的开关盖掉了；现收敛为统一入口 `_apply_status_tips()`（配置开关 + 紧凑宽度同一判定），改设置即时生效。
- **补充信息气泡四角黑色直角**：自造气泡窗（`_InfoBubble` 与 `ToastBubble`）是顶层无边框窗，QSS 只把背景画成圆角、圆角外的方角仍是窗口不透明底色；现于首次 show 前置 `WA_TranslucentBackground`，圆角外真正透明（QToolTip 的同类黑角一并由 polish 过滤器处置）。
- **「拖拽行为设置」对话框中文文字上缘被裁**：该对话框此前未接入全局文字高度兜底；现构造与 show 各兜一次（幂等、只抬不降）。
- **文字高度兜底由 `lineSpacing()+2` 提升为 `+3`**：+2 曾被实测为「恰好贴边」（探针判据 FLUSH：不越界但零余量），字体 / DPI / 回退 / 文案任一变化 1px 就会掉成真裁切；+3 给所有文本行留 1px 余量，离线探针全目标判定由 FLUSH 收敛为 OK。
- **添加目录时不再立即显示「监听中」**：刚创建、仍在弹窗里配置的空条目现在显示「正在配置」（中性灰），保存写回路径后才转为监听中 / 已暂停。
- **网盘下载目录日志文案修正**：原先指向已删除的「网盘下载目录」按钮，现改为提示用主界面「添加目录」（已有同目录条目则直接启用）；同时移除孤儿方法 `_add_baidu_download_dir`，离线用例改为直接验证重叠检测。
- **URL 抓取不再快速重试**：策略型连接重置（对面按 TLS 指纹 / IP 信誉拦在握手层）重试必然同样失败，还多送一次握手、累积 IP 风控；失败一律直接给出「复制图片 / 另存为文件后拖入」的可操作提示（HTTPS 证书校验失败另有单独提示）。
- **`CloseClipboard` 报 1418 的良性竞态噪音**：OpenClipboard 成功后、关闭时剪贴板已被来源进程退出 / 清空会报 1418；数据已经读到，现只放过 1418（其余关闭失败照旧上抛，绝不吞掉真正的「没关掉」）。写剪贴板子进程同步处理：已写入成功不再因关闭竞态被误判为失败。
- **设置页补充信息气泡政策**：描述只是复述标题的行不再弹提示（悬停 / 点击均无反应，统一走 `bubble=False` 不登记）；此前误注册空描述的 6 行（主题 / 上次实际应用的主题 / 精简窗位置记忆 / 网盘任务库路径 / 密码本条目 / 下次启动重新检测 7-Zip）接回真实描述；7-Zip 四个动作行补上说明并可悬停；新增「留气泡的行必须有真内容」不变量测试。

### 测试
- 串行全量 **152 项 / FAILCOUNT=3**（`test_dead_share_flow` / `test_need_code_gate` / `test_polish_three`，环境依赖的既有失败，与本次无关）；离线探针 `probe_text_clipping.py` 全目标 OK、无 FLUSH。
- 版本号 `2.2.5` → **`2.2.6`**（README 顶部徽章与 `build_assets/version_info.txt` 同步）。

## [2.2.5] - 2026-09-28

> **本轮重点**：让"干净机器 / 根证书不全的机器"首次运行也能零 UAC 装好 7-Zip；把设置页从表格感换成分组卡片，并根治反复出现的中文文本被裁切一类毛病。

### 新增
- **7-Zip 免安装包随包内置**：`AutoUnpacker-7zip.zip` 现在既进 `_internal\` 也复制到 exe 旁；自动探测扩到 隔离目录 / 程序目录 / `_internal` / `sys._MEIPASS` 四处 → 首次运行安装隔离版不再必须联网（仍保持零 UAC、不弹 UAC）。
- **HTTPS 证书兜底**：新增 `autounpacker/netca.py`，默认根证书校验失败时用构建期从本机 ROOT/CA 导出的 `build_assets/cacert.pem` 重试一次（**绝不关闭校验**）；7-Zip 下载与自动更新统一走它。
- **设置页「分组卡片」**：每组一张独立白卡（圆角/边框/柔和阴影），卡内零分隔线，组名移到卡外上方；标题层级＝组名 14/700、行名 12.5/600。
- **7-Zip 常驻大项**：设置页新增「7-Zip」组（位于「历史」与「版本与更新」之间），内联显示当前状态并提供 安装隔离版 / 安装全局版 / 卸载隔离版 / 重新检测（全部后台线程，不冻界面）；原「7-Zip 管理…」按钮移除（首次运行引导对话框保留）。
- **文字高度守卫 `autounpacker/ui/textfit.py`**：对所有含文字的标签（**含单行**）统一 `最小高度 = ceil(lineSpacing()) + 2`，在主窗 / 设置页 / 精简窗 / 任务详情对话框的 show·换主题后执行；另新增离线门禁测试 `test_text_fit_gate.py`。

### 修复
- **中文单行文本顶部被裁**：单行标签此前拿到"刚好等于墨迹盒"的矩形，中文（如「里」「膨胀」）顶部 1~2px 被吃掉；探针实测矩形 12px → 15px 后溢出消失。
- **设置页行悬停左右留白**：16px 内边距从卡片下移到每一行，高亮带严格贴到卡片左右边缘。
- **`QDoubleSpinBox` 缺基础盒模型**：基础选择器只列了 `QSpinBox`，导致「膨胀拦截的最小体积 / 解压后体积上限 / 磁盘剩余空间下限」三个框形状异常、底边被裁；现与 `QSpinBox` 成对出现在每一条相关规则里。
- **精简界面**：去掉标题栏「● 运行中 · 队列 N」状态文本；「返回完整界面」左侧新增**自绘图钉**置顶按钮（与右键菜单共用同一 `compact_on_top`，改用 Win32 `SetWindowPos` 切换，**不再闪烁**）；队列上限 4→2 行、落区 52→44、底栏 40→36、边距 10/8→8/6，整窗自然高 293→229px、默认高 320→256。

### 测试
- 新增 `test_text_fit_gate.py`（27 项，含 125% DPI 子进程）；`test_settings_switch_and_bubble` 的单行高度锁改为**更强**契约（断言高度能容下中文墨迹盒）。
- 全量离线回归 **143 项 / 仅 3 项环境性失败**（`test_dead_share_flow` / `test_need_code_gate` / `test_polish_three`，与本次改动无关）。

## [2.2.4] - 2026-09-28

> **本轮重点**：把**深浅色切换从 ~2.5 秒压到 ~0.25 秒**。切主题的耗时几乎全是 Qt 对整棵控件树做
> app 级样式表重刷，成本与「活着的控件数」成正比，所以三刀都在砍控件：设置页 9 个领域由「全部提前建好」
> 改为**首次显示才建**；密码本 / 删除回溯两页**隐藏时释放行内按钮控件、显示时原样造回**（滚动位置与
> 选中都保留）；切换后的日志重着色**只重画可见行**、其余滚到眼前时补上。另修一个**已出厂回归**：
> 折叠展开后头部项**不置顶**。

### 修复

- **折叠「展开后向下滚动，头部项不置顶」（2.2.3 引入的回归）**：置顶的判断原本是「`folds` 里真的有展开项吗」
  （真值判断），2.2.3 被我换成一个整数计数器做 O(1) 短路；该计数器在长会话里会失准（偏低），一旦归零
  置顶就**永久失效**——这正是「之前好的、现在又不行」的原因。现改回**真值判断**、**整个删除该计数器**
  （不留第二个真相来源），并给「展开触发 3000 行裁剪、头句柄被丢弃」那条路补了一次兜底解析。
  验收：人为把计数器弄坏的探针改前精确 FAIL、改后 ALL PASS；折叠契约测试 115/115 全过。
- **释放行内控件后重建会踩失效指针**：`QAbstractItemView` 以裸指针跟踪 index widget，旧清理只清
  `setParent(None)+deleteLater()`（原本靠 model reset 兜底）；新的「隐藏时释放」路径不 reset 模型，
  于是重建时 use-after-free（可复现 0xC0000005）。改为逐个 `setIndexWidget(index, None)` 注销。

### 性能

- **主题切换（真平台 + 真实数据副本实测）**：控件数 **1605 → 431**；`apply_theme`（Qt 整树重刷）
  **1237~1813 ms → 224~280 ms**；`on_theme_changed` 14~80 ms → 5.6~9.5 ms；切换后那波延迟
  **310~615 ms → 15~21 ms**；合计 **1638~2508 ms → 246~307 ms（约 6~8 倍）**。
- **设置页懒建**：9 个领域不再在构造期全部建好，改为 `_show_domain` 首次显示时物化（`_build_domain` 幂等）；
  控件 598 → 64，该页贡献的重刷耗时 577~820 ms → 122~143 ms。
- **隐藏页释放行内控件**：密码本 397 / 回溯 370 个按钮控件不再在不可见时陪跑；少 **677 个控件（-61%）**，
  重刷 659.7 ms → 243.0 ms。
- **日志重着色只画可见区**：切换后不再把两个日志视图各 3000 行全部重画，改为只重画可见区 + 上下余量，
  其余行滚入视口时（滚动/尺寸变化事件里，绘制前）立刻补色；248~300 ms → **17~20 ms**。
  小文档（≤400 行）仍走原来的整遍路径，行为与旧版逐字节一致。

### 内部

- 新增公开入口 `SettingsPage.ensure_all_domains()`（一次性物化全部领域，幂等）；`_load_from_cfg` 改为只填
  已物化领域（新 `_load_domain`），但**主题偏好/热键等与控件无关的量始终从 config 读**，`_apply_gates`
  对未物化领域回退读 config —— 保证「保存 / 恢复默认 / 覆盖校验」不会因为懒建而漏键；搜索、覆盖校验
  入口先物化全部领域。
- 冻结测试改动共 **10 个文件**：一律**只改断言时机**（先 `ensure_all_domains()` 再断言），
  **断言内容与阈值一个未动**，并新增「懒建确实生效」的更严断言。涉及：`test_page_settings.py`、
  `test_settings_switch_and_bubble.py`、`test_p14_config_ui.py`、`test_page_settings_io.py`、
  `test_settings_toc.py`、`test_experimental_gate.py`、`test_notify_gate.py`、`test_experimental_page.py`、
  `test_trust_note.py`、`test_hotkey_inline_reason.py`。
- 串行全量 **141 项，FAILCOUNT=3**（3 项为依赖历史素材的既有用例，与本次无关）。
- 版本号 `2.2.3` → **`2.2.4`**（README 顶部徽章同步）。

## [2.2.3] - 2026-09-27

> **本轮重点**：把「看得见的毛病」清一遍——**深浅两色视觉统一**（角标与说明文字不再随主题变形状、两条日志
> 滚动条在非 100% 显示缩放下不再冒出白色底纹）、**修掉一批「小操作却全量重建 / 全档扫描」**（最热的一条是
> 日志满 3000 行后**每追加一行**都要扫全表）、**新增「清除日志」**（真正清 DB + 磁盘 + 视图，不再被
> `log_index` 复活），以及**剪贴板监控每 0.5s 刷屏的崩溃**（`'list' object has no attribute 'save'`）。
> 另：让程序能在「无 Python 环境」下运行的一整套冻结兼容改造已就位（exe 包本轮**不发布**）。

### 新增

- **「清除日志」按钮**（「该任务日志」区头部 + 运行日志页；原「清空」改名）：点击 → 应用自带确认弹窗 → 一次清掉
  两个视图与折叠缓冲、`log_index` 全部行、`logs\*.log`；**不动**任务表/历史、密码本、`config.json`、`crash.log`、`cache`。
  旧按钮只清运行日志页的视图，且下次翻页会被 `log_index` 重新灌满，等于没清。
- **新增与主题无关的圆角 token `radius_tag`（2px，两套主题同值）**：角标/状态标签形状不再随主题变化。

### 修复

- **深浅色不一致**：`⚡ 拖拽行为`/`开` 那一排在浅色下变成圆角方框、深色下近乎方框——根因是**说明文字复用了角标样式**
  `chipState`（其 `border-radius:$radius_ctl` 为浅色 4px / 深色 2px，是设计稿里有意的两套圆角）。现将说明文字改为
  `chipText`（无描边纯文字），角标统一走 `radius_tag`；同款处理覆盖 `statusPill` / `riskBadge` / 设置页风险徽章。
  目录胶囊自身的状态角标（「等待中」等，即「拖拽行为旁边那个路径」）同因同治。
- **浅色下日志区滚动条出现密密麻麻的白色花纹**：QSS 只写了 `QScrollBar` 的 `background/width/handle`，没写
  `::add-page/::sub-page/border`；在非 100% 显示缩放下 Qt 对未被覆盖的子控件**回退到原生 windowsvista 滚动条**
  （自带白色底纹），表格等浅底看不见、深底日志区格外刺眼。现已补全所有子控件（实测 100%/125%/150% 三档白纹像素 **0**）。
- **剪贴板监控崩溃刷屏**（`剪贴板监控出错: 'list' object has no attribute 'save'`，实测一分钟 119 条）：Pillow 的
  `ImageGrab.grabclipboard()` 在剪贴板含**文件引用**（CF_HDROP，如资源管理器里复制文件）时返回**文件路径列表**，
  而调用点只判断了 CF_DIB。现于 `_process` 与调用点**双重拦截非图片返回值**（拖放图片的同类隐患一并加守卫）。
- **折叠「点击展开」卡顿**：旧实现每次都 `view.clear()` 后整页重放（≤3000 行、每行一次独立的文档编辑），展开时还要
  再逐行插入折叠体（7-Zip 折叠≤2000 行、「重复 N 次」折叠≤20000 行），最后再做一次≤3000 块的向上扫描定位。
  现改为**定点编辑**（头块句柄 + 单个 `QTextCursor` 编辑块），并用展开态计数器做 O(1) 判定。
- **深浅色切换偏慢**：按主题缓存渲染好的 QSS；目录胶囊在路径未变时改为**原地更新**（顺带修好「切主题会清掉
  『在这里』高亮」）；设置页切主题不再重算提示行高；主题写入由两次落盘变一次；日志重着色（约 194ms × 2 视图）
  改为事件循环空闲后延后执行，切换瞬间先变主题。

### 内部

- 治理一批「小操作 → 全量重建 / 全档扫描」：日志折叠的**每行**热路径改为增量淘汰（扫描量 5100 万次迭代 → **79.5 万次**，
  并修掉「最多漏 20 个折叠引用」的隐藏缺陷）；剪贴板(0.5s) / 目录监控(2s) 轮询不再每 tick 深拷贝整份配置（**42~105×**）；
  密码本与设置页搜索加 250ms 防抖（连打 10 个字符由 10 次重建降为 **1 次**，程序化 `setText` 仍同步）；目录设置保存与
  「恢复默认」由 N 次落盘降为 1 次（后者 **63 → 1**）；精简小窗 1s 聚合查询改为跟随宿主任任务事件（空闲 10 次 → **0 次**）；
  `find_open_task` 补 `(file_name, state)` 索引。
- **冻结（exe）兼容改造就位**：`paths`/`app`/`workers`/`updater` 支持 `sys.frozen`、`--run-worker` 子进程分发、`os.add_dll_directory`；
  新增 `AutoUnpacker.spec` 与 `tools/build_exe.py`（本轮**不发布** exe 包）。
- 目录胶囊条移除「网盘下载目录」按钮与其左侧提示文案（判定无用）。
- 串行全量 **141 项，FAILCOUNT=3**（3 项为依赖历史素材的既有用例，与本次无关）。
- 版本号 `2.2.2` → **`2.2.3`**（README 顶部徽章同步）。

## [2.2.2] - 2026-09-27

> **本轮重点**：把精简小窗打磨到「可以长期挂机」——**队列只列未完成**（已完成不再越积越顶满小窗）、
> **键盘行为与大窗一致**（HOME 的 Esc 完全跟随 `close_action`）、**提取码页只在真的缺码时出现**
> （去掉会诱导手填的手动入口）、**Alt+3 挑选文件也搬进小窗**（不再另开窗；长名一律截断、悬停看全名）。
> 同时修掉三个**已出厂**的问题：`⤢` 与 `—`/`✕` 不在同一条水平线、**小窗模式启动白跑约 0.9 秒**、
> **小窗模式下托盘「隐藏到托盘」没反应**；托盘右键新增「返回完整界面」。

### 新增

- **Alt+3「挑选要下载的文件」实装进精简小窗**（新增 `ui/compact/pages_pick.py`，替代独立的 `ShareFilesDialog`）：整条挑选在**本窗内**完成、**不再另开窗**；目录**点开才加载**（工作线程 + 信号回投，绝不阻塞界面）、已加载过不重复拉取、失败可原地重试；**只提交勾选的文件**（勾目录 = 勾其已加载子孙，目录本身绝不提交）；提交 / 取消一律复用宿主既有回调，**绝不另开下载管线**。文件名过长一律 `ElideMiddle` **截断、绝不换行**，完整路径留在悬停提示里（紧凑任务列表同样如此）。
- **托盘右键新增「返回完整界面」**：仅精简模式下可见（完整模式下点了等于原地不动），点击即切回大窗。
- **精简小窗启动瘦身**：启动时**不再跑主窗那套首批装载**（目录胶囊 / 任务全表 / 元信息 / **日志页整页渲染**）——那些在小窗里一行都不显示，却要点掉约两秒；现在只补小窗真正要看的队列与状态。实测小窗启动 **2242ms → 1331ms**（约省 0.9s），且**窗口本身照旧先出来**，剩余填充放到事件循环空闲再缓缓补上；切回完整界面时再补跑那套装载（幂等）。
- **小窗队列只列「未完成」**：已完成的任务不再进入小窗列表（越积越多会把轻量小窗顶成一片臃肿历史），保留 失败 / 已取消 / 排队 / 缺码 / 进行中；小标题同步改为「N 进行 / N 待处理 / M 失败」，不再报「完成」，避免与列表自相矛盾。
- **HOME 去掉手动「提取码」入口**：提取码页只应在**真的需要填码**时出现（复制的、二维码指向的 pan.baidu 缺码，或分享链接带的码不对……都由分享流程自动路由进去）；常驻一个按钮等于诱导用户去手填一个与当前分享无关的码。

### 修复

- **小窗标题栏 `⤢` 与 `—`/`✕` 不在同一条水平线**：根因是字符 `⤢`(U+2922) 在默认 UI 字体（Segoe UI）里**缺字**，Qt 回退到符号字体，其 ascent/descent 与相邻两枚字符不同 → 视觉基线漂移（三个按钮的构造与样式本已**逐字节相同**）。改用仓库自绘的 `Glyph("external")` 图标（QPainter 画），**与字体度量完全无关**。
- **小窗模式下托盘「隐藏到托盘」没反应**：`_hide_window` 只会隐藏**主窗**，而小窗模式下主窗本就已隐藏 → 退化成空操作。现在精简模式下藏的是小窗。
- **小窗 `close_action=ask` 时，在询问里点「取消」会被当成「隐藏到托盘」**：`_ask_close_action()` 返回的是 `(结果, 是否记住)` **二元组**，取消时 `(None, False)` 本身是**真值**，原先的 `if not result` 拦不住它，于是掉进 tray 分支。现在显式判 `None`——取消就是**中止关闭**，与大窗一致。
- **小窗 HOME 的 Esc 现在与大窗一致**：走同一条 `close_action` 路径（隐藏到托盘 / 关闭整个程序 / 每次询问），不再是「什么都不做」；CODE / PW / PICK 页的 Esc 仍只退出该页（否则在小窗里会回不去）。

### 内部

- 新增 `autounpacker/ui/compact/pages_pick.py`；`ui/compact/window.py` 增 PICK 页接线（**懒建**：缺页也绝不让小窗起不来、更不让等待挑选的 worker 静默挂死）；`ui/main_window.py` 增精简路由（`_show_share_pick` 在小窗模式下把请求交给 PICK 页）、托盘新项与精简模式的隐藏分支。
- 扩充离线测试 `test_compact_window.py`（**106 项**）：窗口规格 / 三页导航 / CODE 单例与决策回调 / PW 判重 / 拖放高亮 / §9 键盘路径 / 与主窗互斥集成 / 整包无 QDialog / 几何记忆 / 队列表过滤 / 入口克制 / **HOME 的 Esc 跟 `close_action`（tray·exit·ask 含取消的正向对照）** / PICK 页惰性展开与提交 / 托盘隐藏与「返回完整界面」/ 启动瘦身的跳过与补跑。
- 串行全量 **136 项，FAILCOUNT=3**（3 项为依赖历史素材的既有用例，与本次无关）。
- 版本号 `2.2.1` → **`2.2.2`**（README 顶部徽章同步）。

## [2.2.1] - 2026-09-27

> **本轮重点**：让**一键更新的完整性校验真正可用**。此前更新包取自 GitHub 的
> `/archive/refs/tags/<tag>.zip`——那是**服务端即时生成**的，同一 tag 的字节不保证永久不变，
> 所以发布方公布 SHA256 也没有意义（哈希迟早对不上）。现在改为**优先下载发布方冻结的资产**
> `AutoUnpacker-<版本号>.zip`（发版时用 `git archive` 生成、上传一次就不再改动），缺失或下载
> 失败则**自动回退**源码归档；并加了一道**安全阀**：只有确认下载物就是被哈希的那个资产时才
> 强制校验，回退路径明确跳过并告知——否则「资产哈希 vs 源码包内容」必然不符，会把更新从
> 「跳过校验」变成「硬失败」而把升级锁死。

### 新增

- **一键更新优先使用发布方冻结资产**：`download_release_zip()` 先查 Release 里有没有与我们
  约定的 `AutoUnpacker-<版本号>.zip`（名称**逐字匹配**、大小写不敏感，绝不误取 SHA256SUMS
  之类的旁挂文件），有就先下它；没有、或下载失败，则**自动回退** GitHub 源码归档。实际来源
  会被记录（`last_download_source()`），供是否校验使用。
- **完整性校验安全阀**：`apply_update()` 只在下载来源确为「冻结资产」时才拿发布方公布的
  SHA256 做**强制校验**；回退到源码归档时**明确跳过**并写进进度文案。这样既拿到了真正的
  防篡改/防损坏能力，又不会让「尚未附带资产的版本」或「下载偶发失败」变成无法升级。
- **发版工具 `tools/make_release_asset.py`**：给定 tag，用 `git archive` 生成形状与源码包
  **完全一致**的冻结资产（单顶层目录、含 `autounpacker` 包，脚本内置形状自检），算出与它
  **逐字对应**的 `SHA256SUMS.txt`，并可 `--upload` 直接上传到对应 Release。

### 内部

- 新增离线测试 `test_update_asset_source.py`（**23 项**）：资产名匹配规则（含大小写、以及
  「绝不误取 SHA256SUMS」）、来源判定与回退链、**安全阀正反向对照**、返回值形状 / 失败文案 /
  「内容过小」判定等老行为回归。
- 实测校验：用脚本为 v2.2.0 生成的冻结资产与 GitHub 源码包**文件清单 98 vs 98 完全一致**，
  更新器自身的 `verify_release_zip()` 可直接接受；故意给错哈希则明确失败（证明校验真生效）。
- 串行全量 **136 项，FAILCOUNT=3**（3 项为依赖历史素材的既有用例，与本次无关）。
- ⚠️ **本次发布只上传 `AutoUnpacker-2.2.1.zip`，刻意**不上传** `SHA256SUMS.txt`**：已安装的
  ≤2.2.0 更新器不认识冻结资产，只会下源码归档、**却仍会取 SHA256SUMS 做强制校验**——那份
  校验和只对应冻结资产，必然不符，会把老用户的「一键更新」挡死。等旧版本基本退场后再补传
  校验和（`tools/make_release_asset.py <tag> --upload`，**不带** `--asset-only`），届时校验
  才真正开始生效。
- 版本号 `2.2.0` → **`2.2.1`**（README 顶部徽章同步）。

## [2.2.0] - 2026-09-27

> **本轮重点**：新增**精简模式（方案 E）**——整个程序可以缩成一个**常驻小窗**，日常挂机只开它：
> 看队列、**拖文件进去就解压**、**填提取码**、**加永久口令**四件事全在这一个窗里办完，**不再弹任何子窗**；
> 标题栏 `⤢` 一键回到完整界面，两者**互斥**显示。顺带把**首屏时间从 2262ms 砍到 764ms**
> （首批数据装载延后到事件循环空闲），并修掉目录启用态撒谎、折行中文标签被裁 1px、弹窗重复关闭钮、任务详情动作语义等一批交互问题。

### 新增

- **精简模式（方案 E）：一个常驻小窗 = 整个程序**。新增 `autounpacker/ui/compact/`：
  - **独立顶层小窗** `CompactWindow`（无边框自绘 32px 标题栏；默认 360×360、可拖边调整；**保留任务栏按钮**——刻意不用 `Qt.Tool`，否则被别的窗盖住就找不回来）；`—` 最小化到任务栏、`✕` 沿用既有 `close_action` 语义。
  - **三页 + 浏览器式导航**：`HOME`（队列 / 拖拽落区 / 底部三按钮）、`CODE`（提取码）、`PW`（新增永久口令）；维护 history + index，`‹`/`›` 有历史才可用，`Alt+←` / `Alt+→` 前进后退，`Esc` 按页语义（CODE = 忽略回 HOME、PW = 取消回 HOME、HOME = 不做任何事）。
  - **提取码：本窗换页，不再弹浮窗**。分享流程需要码时（`_show_share_code_window` 增精简分支）不再创建 `ShareCodeAskDialog`，改为把本窗切到 `CODE` 页——**字段、校验、文案、`Alt+2`、120 秒超时、单例复用全部与现浮窗逐条一致**；提交 / 忽略 / 倒计时归零**一律回 `HOME` 并把历史重置为 `[HOME]`**。`force_pick`（Alt+3 挑文件）原样转交，填完码仍能继续到「选择要下载的文件」。
  - **新增永久口令：本窗换页**。口令（必填、全库唯一）+ 备注（选填）两栏；**空口令禁用保存**；**重复口令行内警示「该口令已在密码本中」并停留本页**（不弹窗）；成功走既有 `state.add_password_row(...)`（`source='manual'`）。
  - **小窗自己收文件**：**整窗**接收拖放（停在任意页都能收），落下后逐路径调**现有** `MainWindow._handle_drop_file(path)`——`drop_*` 开关、去重、建任务、起解压线程全部复用，**不另写入队管线**；`＋ 添加文件` 走文件选择框，等效。
  - **新增拖拽高亮（本仓原本零反馈）**：`dragMoveEvent` 给落区加强调色虚线 + 浅强调底（动态属性 `drag="true"/"false"` + repolish），`dragLeave` / `drop` 还原。
  - **互斥显隐**：开启精简则主窗隐藏、小窗显示；`⤢` 反向。完整界面**头部新增「精简界面」按钮**，设置页新增「以精简界面启动」开关；`Ctrl+Alt+W` 与托盘在精简模式下**唤起小窗**（不再弹出大程序）；启动时按 `ui_compact` 决定显示哪个界面。
  - **置顶与位置记忆**：**置顶默认关**（可手动开、可持久化）；位置/尺寸用 `saveGeometry()` 记忆，越界自动回落；另给一个「重置精简窗位置」按钮。
  - **新增配置键 `ui_compact` / `compact_on_top` / `compact_geometry`**，三者都在设置页「精简界面」分组有对应控件（满足设置页全覆盖校验）。
  - 红线遵守：**不加**「同时存入永久口令本」；提取码**不写**口令本（提取码 ≠ 压缩包口令）；**不恢复**已删除的「固定百度网盘提取码」。

### 修复

- **目录取消勾选「启用监听」后仍显示「监听中」**：`_dir_entries` 原先**先读运行时状态缓存**、`enabled` 只在无缓存时才看；现在关闭一律显示「已暂停」（`enabled` 优先于旧缓存），监听器本身的开关判定不变。
- **折行中文标签上方被裁 1px**：真实字体度量下 12px 中文 `lineSpacing()` 比 `height()` 大 2px，折行 QLabel 上下各裁 1px。任务详情新增 `_fit_cjk()`，设置页 `_fit_all_hints()` 从白名单扩到所有可折行标签（**单行标签不抬**，避免破坏既有高度契约）。
- **目录设置 / 拖拽行为弹窗出现两个关闭按钮**：这两个窗是带系统边框的 `QDialog`，自建关闭钮与系统 `×` 重复——去掉自建的那个（无边框弹窗的 `×` 按原样保留）。
- **任务详情动作语义**：删掉「查看该任务日志」（双击行已选中，冗余）；删掉「删除记录」（弹窗不再暴露硬删除入口，宿主能力保留）；新增**「忽略」——把失败 / 队列中的条目手动转为完成**，并在**该任务日志**里留一条「手动转为完成（忽略）……人工转换，非解压产出」的记录（按 `task_id` 归属，绝不冒充真实产出）；正在解压的先中止，防线程写回打架。
- **分享手势重复拉起**：拖入网址也登记「分享输入在途」（原先绕过队列，导致在途判定为假）；解码期补登记移出「无记录」分支；**`Alt+3` 接上「重复拉起」拦截**（此前 `Alt+2` 有、`Alt+3` 没有）。

### 内部

- 新增包 `autounpacker/ui/compact/`：`window.py` / `nav.py` / `tasklist.py` / `pages_home.py` / `pages_code.py` / `pages_pw.py`。
- 新增离线测试 `test_compact_window.py`（**64 项**）：窗口规格 / 导航 / CODE 单例与决策回调 / PW 判重 / 拖放高亮（含防空过的前置基线）/ §9 键盘路径 / 与主窗互斥集成 / 整包无 QDialog / 几何记忆。
- 启动性能：`MainWindow(defer_initial_load=...)` + `_do_initial_load()` / `_deferred_initial_load()`，首批数据装载延后到事件循环空闲；构造期同一份日志不再整页渲染两遍；新增 `AppState.get()` 单键读取，日志热路径不再每行深拷贝整份配置。实测**到窗口 2262ms → 764ms**（真机端到端 `app.main()` 763.6ms）。
- 串行全量 **135 项，FAILCOUNT=3**（3 项为依赖历史素材的既有用例，与本次无关）。
- 版本号 `2.1.8` → **`2.2.0`**（README 顶部徽章同步）。

## [2.1.8] - 2026-09-26

> **本轮重点**：把「更新」从**赌博**变成**可回滚的事务**——新增独立看门狗，覆盖新代码后**必须等新版真正跑起事件循环并写下带随机 token 的握手**
> 才撤掉兜底；起不来 / 超时 / 中途退出**自动回滚并重启旧版**，且始终保留上一版的整份备份。
> 同时让「实验性」真正成为总开关（关闭即整行禁用 + 运行时强制），并支持把**浏览器里的图片 / 链接直接拖进来识别二维码**。

### 新增

- **安全自更新（带兜底与回滚）**：设置页新增 **「立即更新」**。
  - 独立执行器 `autounpacker/_update_runner.py`（自包含、**不 import 本包**，新代码树损坏时仍能回滚）在**旧进程退出后**才动手：快照当前代码 → 覆盖新版（顺手清理陈旧文件）→ 启动新版 → **等 `handshake.json` 里的随机 token**。
  - **成功判定 = 新版真正启动**：新版在导入完成、主窗构建、**事件循环存活 ≥2 秒**后才落握手；token 不符的残留标记一律忽略。
  - **失败即回滚**：导入即崩 / 起不来 / 45 秒无握手 / 进程中途退出 → 按 PID 结束新进程（**绝不** `taskkill /IM`）→ 用快照覆盖回去 → 重启旧版；回滚本身失败则两份备份都保留并弹窗给出路径。
  - **备份轮换**：`backup\previous\`（更早的保底）+ `backup\rollback_<tag>_<token>\`（本次回滚目标）；**V1→V2 成功留 V1，V2→V3 确认成功后才删 V1、把 V2 提升为保底**；首次更新即以当前版本作为第一份保底。只触碰这三类目录，绝不批量删 `backup\*`，绝不覆盖用户数据（含两个 DLL）。
  - **磁盘空间不足**会在动 live 之前放弃并原样重启旧版。
- **设置页「版本与更新」入口**（系统与维护域）：显示当前版本，并排给出「检查更新」（手动点击才联网；后台线程查询、结果经信号回主线程）/「立即更新」/「前往下载更新」。此前该功能的界面在 2.1.6 随旧设置弹窗被删、后端一直闲置，本次接回。
- **浏览器图片 / 链接拖入识别二维码**：拖入图片数据（`hasImage`）或 http(s) 图片链接即走二维码识别（复用既有信任门 / 16MB 上限 / 魔数判定 / 子进程解码）；两者同时存在时**优先本地图片**（不联网、不重复解码）。纯文本 mime 与非 http(s) 远端链接仍拒绝。
- **「实验性」真正成为总开关**：关闭时相关设置**整行**灰显（名称 + 控件），悬停补充信息注明「需开启实验性」；并**运行时强制**——分享热键不再注册、托盘分享项隐藏，重新开启后立即恢复。
- **日志里的动作链接**：热键注册失败时日志给出可点的「打开设置-外观与快捷键」，点击直达该设置域（只跳转、不复制、不降级，主题重绘后仍在）。
- **日志重复串折叠**：连续 ≥3 条正文相同的行（如「文件仍被占用…」轮询）折成一行；日志文件与生产出来的行**一行不动**。
- **切页不再整页重建**：任务 / 运行日志 / 密码本 / 删除回溯在数据未变时切页**零重建**（日志页只重算级别分段计数），实测任务页 82ms → 个位数毫秒。
- **任务详情弹窗**改为独立 scrim 承载模态：点弹窗外即关闭，且不再拖累主界面。

### 修复

- **全局快捷键注册失败现在会就地说原因**：在对应快捷键那一行显示「已被其他程序占用 / 窗口尚未就绪」等，改好即消失；此前只在底栏打个「（未生效）」。
- **「检查更新」点击后一直卡在「正在检查更新…」且不报错**：工作线程此前用 `QTimer.singleShot` 把结果送回主线程——该线程没有事件循环，回调永不执行；改为线程安全的信号投递（进度与结果一并修）。
- **分享链接 `?surl=` 形式被误判为无效**（如 `pan.baidu.com/share/init?surl=…&pwd=…`）：补上该形式的解析。
- **主界面队列未选中时仍显示三个点不动的按钮**（重试 / 打开输出目录 / 复制）：未选中即隐藏，选中才出现。
- **点「全部」不取消选中**：现在点「全部」会清空队列表选中、收起文件名与那三个按钮，日志回到全量视图。
- **反复开关队列详情弹窗会越来越卡**：折叠重算与重绘改为只回收尾部块，且无动作时不重刷。
- **通知行（直写库、不走日志队列）在跳过重绘后不上屏**：改为经同一实时管线补屏，只补屏、不重复写库。
- **设置页文案**：「删除与安全」→「解压安全」；设置向导副标题去掉「可跳过」；「导入 / 导出」下方副标题「JSON 文件」→「偏好设置」。

### 内部

- 新增 `autounpacker/_update_runner.py`（自包含执行器）与 `autounpacker/ui/dialogs/scrim.py`；`updater.py` 重写更新流程（**删除 `update.bat` 生成**与无上限的 `backup\update_before_*`，新增 `_interpreter` / `write_update_handshake` / 状态目录 `backup\.update`）；`app.py` 增启动握手定时器。
- 新增 / 扩写离线测试：`test_update_rotation`、`test_update_handshake`、`test_update_interpreter`、`test_update_apply_no_bat`、`test_app_handshake_write`、`test_update_runner_restore`、`test_update_entry`、`test_settings_topbar_and_update_rows`、`test_qr_drop_ext`、`test_log_action_link`、`test_task_log_scope_deselect`、`test_experimental_gate`、`test_hotkey_inline_reason`、`test_page_switch_perf`、`test_share_url_forms`、`test_log_fold_raw`；串行全量 **132 项，FAILCOUNT=3**（3 项为依赖历史素材的既有用例，与本次无关）。
- 版本号 `2.1.7` → **`2.1.8`**（README 顶部徽章同步）。

## [2.1.7] - 2026-09-26

> **本轮重点**：**设置页按 A 方案整页重写**并补上视觉规格（间距/字号 token、目录卡内按钮、样式化模态、搜索命中卡、卡片阴影、窗口放宽到 1440×880）；
> 同时修掉一批「改了没用 / 静默失败 / 卡死」的真实缺陷——**防 zip bomb 的 6 项设置此前从未生效**、**监听模式与删除策略两处枚举打架**、
> **还原删除文件会卡死界面**、**重试成功后旧任务仍留在队列**。

### 新增

- **设置页 A 方案全量重写**：9 领域左栏 + 全局搜索 + 悬停/点击补充信息气泡 + 胶囊开关 + 单一「恢复默认」；目录改为卡片式管理。
- **拖拽行为固定胶囊**（主界面顶部）：拖入文件总开关 / 二维码识别 / 智能穿透 / 删除源文件，写回 `drop_*`。
- **目录胶囊条拖拽排序**（顺序持久化）。
- **队列 / 日志可调分屏**。
- **配置导入 / 导出**：设置页可把整份配置导出为 JSON，也可导入（校验 + 失败回滚）。
- **「解压前安全检查」真正生效**：`bomb_guard_enabled` 与 5 个阈值从配置接入解压引擎；无 7-Zip 时的 `PythonZipEngine` 补同等「声明体积 / 条目数」预检。
- **设置页视觉规格落地**：新增间距 / 字号 / 圆角 token（不新增颜色名），补齐 `#settingsDomain` / `#setRow` / `#settingsScroll` 等此前「零样式」的容器；页头、左栏选中竖条、目录卡 2 列 + 状态胶囊 + 虚线页脚、卡片阴影（`QGraphicsDropShadowEffect`）。**窗口默认尺寸 1180×760 → 1440×880**。

### 修复

- **防 zip bomb 的 6 项设置此前全部无效**（配置从未传给解压引擎）——现已接通；`max_size_ratio` 跟随「体积膨胀预警倍数」。
- **监听目录「按网盘清单处理子目录」选不中 / 选完回弹**：设置页写 `manifest`、后端只认 `baidu`，统一为 `baidu`（与目录弹窗一致）。
- **监听目录「永久删除」选完变回「自动判断」**：统一为后端值 `permanent`。
- **「设置向导」点一次就永久消失**：点 OK 不再误写 `settings_wizard_done`（仅「跳过」写）。
- **还原删除文件时界面卡死**（最长 30s×N）：还原移入后台线程 + 非模态进度条 + 可取消。
- **后处理失败（脚本 / 移动 / 提升）用户看不到**：后处理日志与失败现经 `post_logs` / `post_error` 外显到运行日志。
- **设置保存失败静默丢失**：`save_config` / `state._persist` 返回并记录结果（磁盘满 / 只读时不再假报成功）。
- **DB 出错时列表显示为空**：新增 `db.last_error()`，可区分「读取失败」与「无数据」。
- **信任弹窗在 UI 线程做 DNS 解析**（偶发冻结）：改用 `resolve=False`，弹窗不再阻塞。
- **卡住的 7-Zip 无法中止**：新增 `PauseController.abort_task`，忽略任务时可杀掉卡住的进程。
- **直接模式解压失败、残留在非空目录时无标识**：写入 `.autounpacker_incomplete` 标记（不误回收用户已有文件）。
- **回收站不可用时永久删除源文件不告知**：`delete_source` 返回「回收站 / 隔离区 / 永久删除 / 保留」摘要并外显。
- **重试成功后旧任务仍留在队列**：`find_open_task` 的路径比较改为归一化（`\` 与 `/`、大小写、尾斜杠），重试复用同一行、成功后正常离开队列。
- **设置页复检 9 项**：胶囊开关全宽可点（右半边此前无效）；补充信息气泡删掉内部调试行；点气泡外即收起、固定气泡随窗口移动；去掉无用的蓝点；删除与「目录设置」重复的「删除源文件」总控；单选组与风险行间距；修「打开目录设置」`int()` 崩溃并把按钮移入各目录卡内。
- **任务详情弹窗**：点击弹窗以外区域即关闭（保持模态）；「输入密码…并重试」改为「跳转到密码本」，且点击后弹窗随之关闭。

### 变更

- 分享抓页遇**同一主域**跳转不再弹「未信任新域名」（仅放行同主域；黑名单与内置敏感类别仍拦截）。
- 移除死代码 `DeleteTrailDialog`（`TrailPage` 为唯一入口）；`DragBehaviorDialog` 的通知接回运行日志。
- `config.example.json` 与 `DEFAULT_CONFIG` 对齐（补 36 项、修正 `hotkey`、补目录 `mode` / `delete_policy`）。
- 版本号 `2.1.6` → **`2.1.7`**（README 顶部徽章同步）。

### 内部

- 新增 `config.bomb_options_from_cfg()`（冻结契约）；`extraction/post.py` 增 `result["post_error"]`；`extraction/engines.py` 增 abort 与 Python 引擎预检；`db.last_error()`；`trust_entry_categories(resolve=)`。
- 新增 / 更新离线测试：`test_a1_bomb_wiring`、`test_d3_zip_precheck`、`test_c6_abort`、`test_post_error_and_size_guard`、`test_c4_c5_db_error_trust_resolve`、`test_page_settings_io`、`test_wave2_a1_c2_c8`、`test_retry_reuse_slash`，并扩写 `test_page_settings` / `test_settings_switch_and_bubble` / `test_task_details_dialog`；串行全量 **117 项，FAILCOUNT=3**（3 项为依赖历史 HTML 素材的既有用例，与本次改动无关）。

## [2.1.6] - 2026-09-25

> **本轮重点**：把「固定提取码」这条会误导操作的历史功能**整条删掉**，让 Alt+3 回归它该有的语义——**每次都能挑具体文件**；
> 并让「分卷还没到齐」在**真正解压之前**就被认出来，不再白跑一次注定失败的大解压、也不再往日志里灌几百行 7-Zip 噪声。

### 变更

- **删除「特殊作者固定提取码」功能**：该功能按作者预先绑定提取码并记住「分享码 → 提取码」映射，实际使用中容易被过期映射
  误导、也让操作语义含糊。现已整条移除，口令一律走**当次输入 / 密码本 / 字典**。
- **Alt+3 语义收敛为「挑选下载」**：按 Alt+3 **始终**弹出「挑选要下载的文件」窗口；**Alt+2 保持下载整个链接的文件**（不变）。
- 密码本移除「固定提取码」视图与对应设置项；托盘「挑选文件下载最近分享」沿用同一手势。
- 配置项 `hotkey_share_code` → **`hotkey_share_pick`**（旧配置**自动迁移**，自定义快捷键不丢）；移除 `baidu_pick_before_download`。

### 修复

- **Alt+3 经「先弹提取码小窗」路径时不再退化为整包下载**：分享缺提取码时会先弹小窗填写，此前点「本次使用」按整包处理；
  现在该路径同样**强制进入挑选文件**，与直接按 Alt+3 完全一致。

### 新增

- **解压前「分卷缺卷」预检**：只读 7-Zip 清单时若发现兄弟分卷缺失——WinZip 跨卷的 `Missing volume`、或 `-v` 分卷缺卷的
  `Unexpected end of archive`——**在解压前**即判为「分卷未到齐」，保留源文件等待补齐，跳过那次注定失败的大解压与随之而来的
  数百行 7-Zip 原始输出。复用现有 zip bomb 预检的**同一次清单**，几乎零额外开销；归档完整、或只是单个损坏/截断的
  非分卷文件，均**不受影响**（仍走原有兜底）。

### 内部

- 归档内嵌映射表 `share_code_map` 在建库时清除（含历史失效映射）。
- `extraction/service.py`：`_bomb_precheck` 归并为 `_precheck`（返回「炸弹原因 + 缺卷证据」），新增 `_list_archive_raw`、
  `_listing_gap_evidence`；缺卷命中时复用既有失败归类（嵌套层保留缺卷锚点、首层记 `split_incomplete`），语义与原「真跑完引擎再失败」一致。
- 版本号 `2.1.5` → **`2.1.6`**（README 顶部徽章同步）。
- 新增/更新回归测试：`test_split_prescan.py`、`test_share_pick_gesture.py`、`test_share_ask_pick_fallback.py`；
  串行离线回归本次改动相关用例全过（3 项依赖历史 HTML 素材的既有用例在本机缺素材，与本次改动无关）。

## [2.1.5] - 2026-09-23

> **本轮重点**：让"解压失败"不再**误伤已经拿到的成果**，并让日志里那一大坨 7-Zip 原始输出**能被折起来**。
> 具体是：① 第 1 层已成功解出内容、只是更深的嵌套层没解开时，**不再把整个输出目录回退进回收站**；
> ② 跨目录分卷恢复成功后，队列里那行不再**永远停在「排队」**；③ 日志视图把 7-Zip 原始输出块**折成一行、点击展开**，
> 长块展开后**折叠头置顶**，随时点一下就能重新折起来 —— 而**日志文件本身一行不动**。

### 修复

- **主层成功、只是嵌套层失败时不再回退输出目录**：此前第 1 层已经把用户要的文件解出来了，却因为第 3 层一个加密的
  垃圾嵌套包失败，把**整个输出目录**移入回收站（实测丢过用户已解出的二维码，得手动去回收站还原）。现在按
  「**第 1 层是否成功产出**」判断：成功则**不回退**、通知从「智能解压失败」改为「**智能解压部分完成**」；
  第 1 层自己失败仍照旧回退。**安全拦截例外**：zip bomb 预检命中仍按旧口径整体回退（半成品不留在输出目录）。
- **跨目录分卷恢复成功后任务行永远停在「排队」**：原任务被置成非终态的 `queued`（"分卷缺兄弟卷，等待跨目录归拢"）后，
  恢复走的是**锚点**（另一个文件名）的解压路径，成功只更新了锚点自己那行，回收源文件的那步一次任务状态都没写 →
  原任务行永远 `queued`（队列页读的正是 `queued/extracting/need_password`）。同一类漏口还有"超时放弃归拢"和
  "源文件/锚点已消失"两处。现在把原任务 id 存进等待记录，三个出口各补一次终态（成功 `done` / 超时 `failed` / 消失 `failed`）。
- **日志折叠会把后面所有行吞掉**：旧格式的原始输出块（只有起始标记、没有收尾标记）一旦开始缓冲，就会一路吞到撞上
  某个收尾标记 / 2000 行上限 / 10 秒超时为止。实测 1620 行输入只渲染出 370 行 + 4 个折叠，其中第一个折叠**藏了 1163 行
  却标着"27 行"**、时间戳还是别的块的。现在：**遇到新的起始标记即收尾上一块**、**有限快照（重载 / 该任务日志重建）
  结束必须收尾**、**折叠行行数一律写"实际藏了多少行"**（守恒校验：普通行 + 被折叠行 + 起止标记行 == 输入行数）。
- **原始 7-Zip 输出块补收尾标记**（`--- 7-Zip 原始输出结束（共 N 行）---`）：给界面折叠提供可靠的块边界。
  日志文件内容**一字不删**（没有任何截断/省略）。

### 新增

- **日志折叠**：7-Zip 原始输出块在日志视图里折成一行
  （`[时间] [第N层] 7-Zip 原始输出（N 行）—— 点击展开`），**点击整行**展开/收起。
- **长块展开后折叠头置顶**：往下浏览一个很长的展开块时，折叠头**固定在视图顶部**，随时点一下就能重新折起来，
  不必再一路划回顶部（屏幕小的场景尤其省事）。
- **两个视图都生效**：运行日志页与「该任务日志」区都折叠。
- **搜索/级别过滤时整块强制展开**：折叠**绝不藏住命中的行**（那种状态下也不提供"收起"入口）。
- **导出/复制按原始行展开**：导出出去的诊断材料绝不因为折叠而少行。

### 变更

- 版本号 `2.1.4` → **`2.1.5`**（README 顶部徽章同步）。

### 内部

- `engines.py`：原始输出块首尾各加显式标记（供折叠定位；文件内容不变）。
- 新增 `LogFold`（纯 Python 折叠缓冲，含"行数上限 / 超时"两个安全阀，保证**绝不吞行**）与 `FoldController`
  （可复用折叠控制器：视图模型、id 映射、定时器、点击/悬停命中、置顶条）。
- `service.py` 新增 `_primary_layer_ok()`；zip bomb 失败层记录带 `safety_block` 标记；
  `watcher.py` 的 `_split_pending` 增存原任务 `tid`。
- 新增/更新回归测试：`test_nested_keep_and_split_state.py`、`test_log_fold_raw.py`；全量离线回归 **111/111** 通过。

## [2.1.4] - 2026-09-23

> **本轮重点**：修掉一处会**逼用户重复操作**的判定错误——因为**客户端没开**而导致拉起失败的那次，此前仍被算作
> 「本次运行已拉起过」，于是等客户端开好后再按 Alt+2 会被当成重复下载而拦下，必须再按一次才能真拉起。
> 现在这种「什么都没拉起」的失败**不再计入**，重试一次即可；**客户端是否在运行照旧每次检测**，
> 成功拉起也照旧计数、照旧保留二次确认防误触。

### 修复

- **客户端未运行导致的拉起失败被误算作「已拉起」**：「已拉起」计数由调用方在**后台客户端预检之前**同步记入，
  而预检在 worker 内；被预检拦下时本次**并未向客户端发出任何唤醒**，不存在重复下载风险，却已计入 →
  之后真的重试（客户端已开）会被判为「本次运行已拉起过，已拦下（不重复下载）」，用户必须在 30 秒内再按一次 Alt+2。
  现改为：预检拦下时**撤回本次计数**（含进程内集合兜底），重试**一次即拉起**；预检照旧执行、拦下照旧提示，
  成功拉起照旧计数并保留二次确认防误触。

### 变更

- **密码字典行不再显示灰色「编辑」按钮**：字典口令本身不可编辑，该按钮此前恒为禁用（点了没反应）却占位误导；
  现只保留「复制 / 删除」（删除仍逐条生效，Delete 键同样可用）。
- 版本号 `2.1.3` → **`2.1.4`**（README 顶部徽章同步）。

### 内部

- 新增 `bm.unbump_share_launch()`（-1、下限 0、减到 0 删键、空值忽略、绝不抛）与 `MainWindow._revoke_share_launch()`；
  两个拉起入口的预检拦下分支各接一处撤回，**提交路径的同步计数时序未变**（二次确认窗口不受影响）。
- 新增回归测试 40 项（含反向护栏：成功拉起后的重试**仍须**二次确认）；全量离线回归 109/109 通过。

## [2.1.3] - 2026-09-23

> **本轮重点**：把「密码字典」从**不可管理**变成**可删可清**（此前它只增不减、删除按钮禁用、Delete 键也拒，
> 却在后台悄悄累积每一次成功解密用到的口令）；并修掉一个显示 bug：临时口令的「设为永久」按钮被挤到
> 只露出中段字，显示成「为永」。

### 新增

- **密码字典可管理**：密码本页的「字典口令」行现在可以**逐条删除**（行内「删除」按钮与 Delete 键都生效），
  并提供**「清空密码字典」**（两步强确认）。删除只动密码字典里那一条记录，**不影响密码本与临时口令**。
  清空时会**明确警告**：所有口令的「命中次数 / 最近命中」统计会一并归零且无法恢复
  （那两列的统计口径正是来自密码字典）。

### 修复

- **「设为永久」按钮显示不全**：临时口令行换成 4 字按钮后，动作列宽仍是写死的 158px，中间那个按钮被挤到
  只露出中段字，显示成「为永」。现改为**按各行行内控件的实际需求自适应**（`sizeHint` + 单元格内缩，
  只增不减），随主题 / 字号自动跟随；实测列宽 186px 时完整显示、182px 仍被中间截断。

### 变更

- 版本号 `2.1.2` → **`2.1.3`**（README 顶部徽章同步）。

### 内部

- 新增 `db.delete_dict_password()` / `db.clear_password_dict()`（参数化 SQL，失败如实返回，绝不抛）。
- 密码字典仍**只用于「命中统计」与命令行兜底候选**，其**累积规则未变**（本轮不加哈希、不加过期、不加开关）。
- 全量离线回归通过；改动期间未触碰任何真实用户数据。

## [2.1.2] - 2026-09-22

> **本轮重点**：一批界面与交互修正——日志默认看全部、设置页把「通知」与「实验性」拆开并加上通知总开关联动、
> 密码本临时口令改为「设为永久」、备注列双击直接改备注；并修掉一处**状态撒谎**：目录不存在时不再显示
> 「等待中」，点开的弹窗也不再冒充「监听中」。

### 新增

- **密码本临时口令「设为永久」**：临时（剪贴板）行原本的「编辑」按钮点不动，现改为**可用的「设为永久」**——
  先写入长期密码本、成功后再移出临时记录；任一步失败都如实回执，**绝不在写库失败时误删临时记录**。
- **永久口令：双击备注列直接改备注**：双击**备注**列会打开编辑框并把**键盘焦点锁进备注栏**（光标停在末尾），
  打开即可输入；双击**其他列**仍是复制口令（原行为不变）。
- **目录「不存在」的独立状态**：目录不存在 / 不可枚举时状态为 **「目录不存在」**（沿用原警示灯色），
  不再冒充「等待中」；点开目录弹窗也显示**真实状态**（此前它读配置里根本不存在的状态键、默认显示「监听中」）。
  「等待中」现在只表示**忙碌等待**（下载未完成 / 分卷未齐 / 磁盘空间不足）。

### 修复

- **设置页「通知」与「实验性」黏在同一分区**（不符合逻辑）：拆为两张独立卡片（分区数 9 → 10，顺序不变）。
- **通知总开关不联动**：关闭总开关后，下方**全部通知子项（含子分组标题）一并变灰禁用**，重新打开立即恢复
  （无需重启）；实验性开关不受影响。
- **主界面日志未选中任务时空白**：日志范围**默认「全部」**；清空选中会回到「全部」，不再出现空视图。

### 变更

- 主界面日志上方的分段按钮顺序对调为 **「全部」→「当前任务」**。
- 版本号 `2.1.1` → **`2.1.2`**（README 顶部徽章同步）。

### 内部

- 新增 `missing` 目录状态（状态文案 / 灯色映射 / 弹窗状态徽标三处同口径）；目录弹窗新增可选 `entry`
  参数（宿主传入解析后的条目，弹窗据此显示真实状态，不再拿配置里不存在的键冒充「监听中」）。
- 日志范围随选中联动：清空选中 → 全部；换选任务（id 变化）→ 当前任务。
- 同步更新 5 个既有测试里被本次**需求变更**钉死的旧期望（分区 9→10、临时行按钮、弹窗桩签名、日志范围默认值），
  并新增 4 个测试文件；全量离线回归通过；改动期间未触碰任何真实用户数据。

## [2.1.1] - 2026-09-22

> **本轮重点**：把第二轮缺陷审查里点名要做的 6 条修掉（其中 3 条属**数据安全级**：还原「假成功」、
> 重启即清空回溯窗口、超最大深度静默丢弃），并新增**解压前 zip bomb 预检**与**磁盘剩余空间守护**。
> 另有 1 条（剪贴板去重）经确认**属设计预期，保持原状**，见「变更」。

### 新增

- **解压前 zip bomb 预检**：不再等解压完才事后提醒。现在**解压每一层之前**先用只读清单
  （`7z l -slt`，不解压、不写盘）取「声明解压后总体积」与「条目数」，命中硬阈值即**拒绝该层**
  （按失败层留痕 → 不删源、中间产物进回收站）：
  - 硬拒绝·绝对体积：声明总体积超过上限（默认 **50 GB**）；
  - 硬拒绝·极端比例：膨胀比 ≥ **200:1** 且解压后体积 ≥ **1 GB**；
  - 软告警：膨胀比 > **100:1** 或条目数 > **5 万**（只提示、不拦截）。
  四个高级阈值可在配置文件里调整；**加密 / 头部加密归档列不出清单时一律放行**（未知不拦，
  回退到解压后检查），绝不因探测不到而误拦正常包。
- **磁盘剩余空间守护**：目标盘剩余空间低于阈值（默认 **5 GB**，`0` = 关闭）时**暂停一切自动解压**，
  空间恢复后自动继续；每个监听目录只提醒一次。查的是「输出实际落盘的那个盘」——配了输出目录
  就查它，否则查源文件所在盘；**读不到空间一律放行**，绝不反过来卡住解压。
- **未完成下载后缀可配置**：后缀表由硬编码改为配置项（设置页可增删），默认表补齐
  `.aria2` / `.!ut` / `.partial`；命令行模式仍用内置默认。
- **未完成下载可见化**：带「下载中后缀」的文件现在会被统计并提示（数量变化记一行 + 每个文件
  首次出现通知一次），让「同名且大小不变就永不再查」的盲区可见——**仅可见化，不重扫、不重试**。
- **网址信任默认改为「弹窗询问」**：新公网域名此前默认「无操作（静默丢弃）」，现默认**询问一次**
  （安全默认不静默拒绝）；挂起中的询问队列**上限 50 条**（超限丢最旧并如实记一行）并**落盘**，
  重启后自动恢复弹出。

### 修复

- **还原「假成功」**：此前只凭「原路径存在」判成功，原位置若本来就有同名文件会**立刻谎报还原成功**。
  现在先快照原位置与目录清单，按记录的（大小 / 时间）身份认领**真正落地的文件**；原位置被占用时
  绝不覆盖、如实回报实际落点（如「已另存为 xxx (1).ext」）；失败原因按「回收站找不到 / 调用失败 /
  被占用 / 未生效」四种如实区分。
- **重启即清空回溯窗口**：回溯记录此前按「本次开机」裁剪——真重启就全丢（已处理文件因此被重复解压），
  快速启动又不裁剪（记录跨会话累积）。现改为按删除时间 **TTL（30 天）** 清理；**「保留型」记录只要
  源文件还在原位就永不按龄清理**；「正在删除…」中间态无论多旧一律保留。
- **超最大深度静默丢弃**：超出 `max_depth` 的归档此前**只记一行日志就停止**，整体结果仍被当成
  「干净成功」→ 源文件被删除策略回收、未处理的深层归档随临时目录被**永久删除**。现在置显式标记，
  结果按「未完成」上报（不删源），中间产物改为进回收站。

### 变更

- 版本号 `2.1.0` → **`2.1.1`**（README 顶部徽章同步）。
- **剪贴板去重保持原状（属设计预期）**：它是**单值防抖**而非「去重历史」，只抑制「紧邻的上一次」
  同一内容；显式入口（菜单 / 手势 / 拖入图片）不受影响。本次刻意不改。已知代价：「连着复制同一
  链接两次」时第二次不会重新处理，需先复制别的内容再复制它。

### 内部

- 解压链路新增 `_bomb_precheck` / `_list_declared_size` / `_parse_declared_listing`（与引擎的清单
  解析同口径），预检在引擎调用之前、按层执行。
- 监听线程新增 `_disk_space_ok` / `_free_space_gb`（读不到一律放行）与未完成下载可见化状态。
- 新增配置项：`bomb_guard_enabled` / `bomb_soft_ratio` / `bomb_soft_entries` / `bomb_hard_ratio` /
  `bomb_hard_min_gb` / `bomb_hard_size_gb` / `min_free_space_gb` / `incomplete_download_suffixes`；
  挂起信任队列持久化到数据目录（该文件含用户访问过的网址，已加入忽略清单，绝不入库）。
- 全部改动经离线全量回归验证通过；改动期间未触碰任何真实用户数据。

## [2.1.0] - 2026-09-22

> **本轮重点**：把一次专项缺陷审查提出的 11 条问题**逐条查证并修掉**——其中几条会**误删源文件**，
> 且已造成实际损失（零产出仍判成功、并把源文件删掉）。另新增「链接失效**当场**提醒」、
> 「重复拉起**需再按一次**确认」、**还原后豁免再次解压**，并为自动更新加上 **SHA256 校验**。

### 新增

- **链接失效当场提醒**：抓取分享页一旦判定「链接已失效」（最早的判定点），立即弹一条托盘通知，
  并**当场核销**相关待办（等待中的拉起手势、注定失败的填写提取码小窗），不再等超时后才报一句
  「手势超时」。设置页新增独立开关 **「分享链接已失效」**，叠加在「分享 / 网盘分享类通知」之上
  （两者都开才弹）；同一条链接只提醒一次。
- **重复拉起需再按一次确认**：手动拉起（Alt+2）同一个**本次运行已拉起过**的分享时，不再直接
  再下载一遍（这正是误触导致重复下载的根因），改为提示「重复」并进入**待确认**；
  在 30 秒内**再按一次 Alt+2** 才真正强制拉起。
- **还原豁免（不再被立刻重新解压）**：从删除回溯页**还原**源文件成功后，登记一条
  「路径 + 文件身份（大小/时间）」豁免；监听线程再扫到它就**跳过解压**——用户还原的意图本来就是
  完整保留这份源文件（否则解压成功后又会被删除策略删掉）。文件被重新下载/替换（身份变化）后
  豁免**自动失效并清除**。该豁免**不再只在启动扫描时生效**，程序运行中还原同样有效。
- **自动更新增加 SHA256 校验**：若该版本在 Release 里提供了 `SHA256SUMS` 资产，下载后强制校验，
  **不匹配即中止更新**（不会再生成或运行更新脚本）；该版本未提供校验和时明确提示
  「跳过完整性校验」，**不阻断**更新（否则从尚未附带校验和的旧版本就再也升不上来）。
- **密码本读取失败不再静默**：字典口令 / 长期密码读取异常时各记一条可见提示（每进程一次），
  用户可区分「密码本没读到」与「密码真的不对」。
- **离线监听盘不再假装正常**：目录不存在或无法枚举时状态转为「等待中」并记一行；连续离线超过
  5 分钟发一次通知；盘恢复后自动回到「监听中」。
- **回溯页显示「仍保留的文件」**：混合结果（部分进回收站、部分保留）下记录新增 `kept_paths`，
  原因列显示「另有 N 个文件已保留在原位」。

### 修复

- **零产出仍判「成功」并删除源文件**：删除源文件的闸门此前只检查「没抛异常」，**从不检查是否真的
  产出过文件**；审查确认这已造成实际损失。现在结果显式携带产出清单且为空时**不算成功**，
  源文件不会被删。
- **删除先于「还原明细」落盘**：删除动作在回溯记录之前执行，中途崩溃会丢失可还原信息。
  现在删除**前**先写一条「正在删除…」中间态（含待处理路径），删除后再更新为结果；
  记录写入失败也会记一条可见告警。
- **删源日志文案与事实不符**：此前无论实际是「移入回收站 / 永久删除 / 原样保留 / 移入隔离区」，
  一律打印「（移入回收站）」。现按真实去向分句打印。
- **`--force` 启动后，后续正常启动静默退出**：强制实例没有把单实例事件交给窗口，导致它无法被
  唤醒，而后续正常启动只会**静默退出**（双击无反应）。现已修正。
- **缺 cv2 / pyzbar 时每张图片刷一条「解码失败」**：改为惰性一次性探测（探测本身**不导入**原生库，
  不让原生崩溃面回到常驻进程）、缺失即关闭整条解码路径并只提示一次；
  「解码成功但没识别到二维码」由完全静默改为**记一次**。
- **二维码可用性标记刷新不到**：原先是按值导入的**快照**，运行时探测结果传不到使用点；改为
  可刷新的活标记（对外用法与源码形态保持不变）。
- **`default_output_dir` 派生目录名可能以空格/点结尾**：若源文件名在扩展名前带空格，
  去扩展名后会派生出**结尾带空格**的目录名，而 Windows 会静默裁掉路径分量结尾的空格/点 →
  派生名与磁盘真实名字对不上：产出计数为 0、目录访问失败、删除记录里记的是错名，
  还会留下**资源管理器删不掉**（报「目录不存在」）的空目录。现按 Windows 同一规则预先规范化。
- **更新脚本失败后仍无条件重启**：`robocopy` 的返回值此前被丢弃、也**没有** `errorlevel` 判断，
  覆盖失败照常重启（半更新）。现在 `>= 8` 即判失败，并**从更新前的备份快照自动回滚**；
  回滚本身失败时保留备份与更新包，并明确提示需要手动恢复。
- 删源/回溯相关的日志与记录口径统一（同一事实在日志与记录里不再各说各话）。

### 变更

- 版本号 `2.0.0` → **`2.1.0`**（README 顶部徽章同步）。本次含新增配置项与设置页改动，故为次版本。
- **许可证由 MIT 改为 GPL-3.0-only**。本项目以 PyQt5 作为唯一的 GUI 工具包，
  而 PyQt5 的免费版本是 **GPL v3**（传染的是 PyQt **绑定层**本身；其底层 Qt 库
  为 LGPL v3）。原先的 MIT 与该依赖存在**许可冲突**；改为 GPL-3.0-only 后两者
  一致，**将来即使打包分发二进制（PyInstaller 等）也无需额外授权或购买商业许可**。
- **已发布版本不受影响**：v2.0.0 及更早版本仍为 MIT 授权，该授权对已获得这些
  版本的人**持续有效且不可撤销**。本次变更只作用于 v2.0.0 之后的新版本。
- README 同步更正：顶部版本徽章由陈旧的 `v1.1.2` 更新为 `v2.0.0`；「第三方依赖」
  段落中关于 PyQt5 许可的旧说明**暗示适用 GPLv3 的「聚合（aggregate）」豁免，
  该推理在法律上不成立**（GPLv3 §5 明文把「与之结合成更大程序」排除在聚合之外），
  已改写为直接说明「本项目同为 GPL-3.0-only，故无冲突」这一正确依据。

### 内部

- 分享类通知统一出口（三级回退：宿主 `_share_notify` → `hub.notify` → 直接投队列），
  新增分组开关 `notify_share` 与专用开关 `notify_share_dead`；旧配置缺键自动兜底为「开」。
- 回溯记录新增中间态 `deleting` 与字段 `kept_paths` / `restored_exempt`（旧记录缺这些键仍可读）。
- 离线状态复用既有「等待中」词与灯色，不新增状态取值。
- 防御性接线：新增的监听/还原增强分支在「替身缺少该方法」时一律退回旧行为，绝不让监听线程崩溃。
- 全部改动经**离线全量回归（95 项）**验证通过；改动期间未触碰任何真实用户数据。

## [2.0.0] - 2026-09-19

> **本轮重点**：设置页从「改完再点保存」改成**改完即时生效**，并清掉一批不符合常规设计的元素；
> 修掉**高缩放显示下勾选框/单选圈/下拉箭头糊成一团**的问题（100% / 125% / 150% / 175% / 200% 逐一实测）；
> 剪贴板**不再把中文口令当成垃圾丢掉**，并放宽其它过窄判据；密码本口令列悬停可直接看到明文；
> 队列卡住的项新增**任务详情弹窗**（双击行或点行内「详细信息」），**任何状态都能移出队列或删除记录**——
> 包括此前「待密码但源文件已删」这种永远消失不了的情况。
> 同时，整个包完成**分阶段解耦重构**（旧模块路径全部保留兼容别名，行为与测试零改动），故本次为**大版本**。

### 新增

- **任务详情弹窗**：队列每一行新增「详细信息」按钮（位于「打开输出目录」**左侧**），**双击该行**
  也会打开。弹窗只读展示该任务的全部字段（状态 / 任务号 / 文件 / 大小 / 源目录 / 输出去向 /
  模式 / 密码来源 / 错误 / 创建·开始·完成时间）以及该任务的最近日志；错误与日志用可选中、
  可滚动的区域显示，超长不会把弹窗撑爆。
- **按任务状态给出的操作集**（不再只有「重试」）：
  - `待密码`：输入密码…并重试 · 重试（源文件还在时）· 打开输出目录 · **从队列移除** · **删除记录**
  - `失败`：重试（源文件还在时）· 复制错误 · 打开输出目录 · 从队列移除 · 删除记录
  - `排队中`/`解压中`：打开输出目录 · 从队列移除 · 删除记录
  - `已完成`：打开输出目录 · 复制输出去向 · 删除记录
  - `已取消`：重试（源文件还在时）· 删除记录
  - 任何状态都恒有：查看该任务日志 · 复制文件路径 · 关闭
  - **「从队列移除」**= 标记为已取消，留在历史里、退出队列；**「删除记录」**= 连任务行带该任务
    日志行一起删除，**永不再出现**。所有状态（含未知/异常状态）都保证至少有一条出路。
- **弹窗出现时主窗口虚化**：除弹窗与系统标题栏外，主窗口客户区被半透明遮罩压暗。
- `db.delete_task()`：同一事务删除任务行与其日志行。

### 修复

- **高缩放显示下勾选框 ✔ / 单选圈 · / 下拉箭头模糊**：改为按当前屏幕的 `devicePixelRatio`
  生成**正好 `round(逻辑尺寸 × dpr)` 物理像素**的字形（此前是固定小图被反复放大），并在
  DPI/屏幕变化时自动重建。**100% / 125% / 150% / 175% / 200% 实测物理尺寸分别精确等于
  15×15 / 19×19 / 23×23 / 26×26 / 30×30**；选中态的圆角底与白色对勾/圆点在同一张图上绘制，
  另补 1px padding，勾选切换时文字不再左右跳 2px。
- **剪贴板临时密码不再排除中文**：此前「含 CJK 表意文字 / 全角字符」被整块判定为"不是密码"，
  导致中文口令（如 `中文密码`）、全角口令（如 `ＡＢＣ１２３`）根本不会被捕获；现已移除该整块排除。
- **放宽其它会误杀真口令的判据**：不再因为「含小数点样式」（`pass1.2`）、「纯字母/下划线 ≥8 位」
  （`MyPassword`）而拒绝；「≥4 个空白分词」放宽到「≥8 个」（`my pass`、四词短语不再被误杀）；
  两处自相矛盾的长度上限（`<60` 与 `>64`，60–64 字符实际不可达）统一为 **128 字符**。
- **提取码识别支持中文/全角**：`提取码：中文密码`、`密码：ＡＢＣ１２３` 此前返回空，现已正确提取；
  同时不会把句末标点或下一句话吞进提取码。
- **字典口令长期静默失效**：解压层四个字典口令包装此前使用裸 `import db`（运行时 `sys.path`
  不含项目根），`ModuleNotFoundError` 被外层 `except` 吞掉，导致「字典口令」查询恒返回空。
  已改为包内相对导入，该功能恢复。
- 设置页「智能过滤」的说明文案与实际判据不符（仍写着「只收 <60 字符」），已同步更正。

### 变更

- **设置页改为即时保存**：去掉底部的「保存」按钮——任何选项一改动就立即写入配置（文本类
  400ms 防抖，失焦立即写入；「恢复默认」保留）。失败时会明确指出「配置写入未生效」。
- 设置页去掉所有「立即生效 / 需重启」右侧标签（所有项都即时生效，不再需要区分）。
- 设置分区顺序调整：「**全局快捷键**」上移到「**分享与手势**」正上方（为两者将来合并做准备，
  本次不做合并）。
- 所有数字输入框去掉右侧上下箭头按钮；**鼠标指针悬停在框内时，滚轮仍可调整数值**。
- 单位一律移到框外、不再写进框内或和标签挤在一起：分享等待=**秒**、轮询间隔=**秒**、
  有效期=**小时**、保留上限=**条**、任务历史上限=**条**（此项此前没有单位）。
- **口令列悬停提示改为「口令：<明文>  ·  双击可复制」**，不再只给一句说明；仅当口令超过
  120 字符时才做中间省略。这是**有意的隐私口径调整**（口令明文会出现在这一处悬停提示里）；
  日志、运行回执与右下角提示气泡仍然不含任何明文。
- **「智能过滤」默认关闭**（仅影响新配置；已有 `config.json` 里显式存着的值仍然优先）。

### 内部

- **全包分阶段解耦重构**（阶段 0-6）：单体文件拆分为 `deletion/`、`passwords/`、`extraction/`、
  `baidu/`、`monitor/` 等子包，`ui/` 拆出 `widgets/`、`dialogs/`、`window/`、`page_pwbook/` 子包；
  `extract.py` 2750→415 行、`main_window.py` 4382→3359 行、`monitors.py` 2986→2 个模块、
  `ui/dialogs.py` 2629→9 个模块、`ui/widgets.py` 2218→7 个模块。
- **旧模块路径全部保留为兼容别名 / 转发 shim**（含属性赋值穿透），测试无需改动；
  导入图保持 **0 环**并由守卫测试锁定；新增「核心层禁止导入 PyQt5 / UI」的分层守卫测试。
- 移除一处为迁就测试桩而加进生产代码的 `gc.collect()` 时序创可贴，改为在测试侧保活窗口。

### 测试

- 离线测试 **95 个文件全绿**（新增「任务详情弹窗」一个）。
- 测试一律**串行**运行：并行跑会因「真实 `config.json` / `toolbox.db` 被正在运行的实例写入」
  产生假阳性。

## [1.2.1] - 2026-09-19

### 新增

- **队列 / 日志可拖动分隔条**：主界面队列与「该任务日志」之间新增可拖动分隔条（细线手柄、
  不可折叠），拖动即可改变两块区域的高度；初始比例与旧版一致，位置不做持久化。
- **「待密码」任务新增「重试」**：「运行日志 → 需要处理」卡片上，待密码任务现在有三个动作
  —— 「输入密码」「重试」「忽略」。「输入密码」改为**跳转到「密码本」标签页**（不再弹出旧窗口），
  并说明密码已在「固定密码本 / 临时密码 / 分享提取码」中查找过、可先去密码本保存再重试。
- **按目录删除策略**：监听目录新增「删除策略」，**仅在该卷没有可用回收站时**才出现（普通目录
  完全不受打扰）：**移入隔离区（推荐）/ 保留源文件 / 永久删除**。设置目录时按需询问一次，
  之后可在「目录设置」弹窗内随时修改。
- **隔离区**：特殊目录上选择「移入隔离区」后，源文件（含分卷）移动到
  `<输出目录或源目录>\_已删除\<日期>\`（同卷为秒级改名、跨卷安全拷贝，**绝不覆盖同名文件**）；
  「删除回溯」页显示**隔离区占用**，并可**还原**（搬回原位）或**彻底删除**。
  跨卷搬移失败时**保留原文件**，绝不静默销毁；隔离区目录全程不参与扫描。

### 修复

- **密码本表头排序三角压字**：排序指示器不再与「命中次数」文字重叠（顺带修掉深色主题下三角
  不可见的问题）；任务表 / 固定提取码表 / 删除回溯表的表头像素级未变。
- **拖入二维码图片不再受开关限制**：把二维码图片**拖进窗口**始终识别（显式手势=同意）；
  剪贴板识别仍受「二维码识别」开关控制，相关文案已同步澄清。
- **`_recover_finish` 静默退化**：跨目录分卷归拢完成后删除源文件的那条路径，此前因调用了一个
  已被移除的内部外壳而抛错并被外层 `except` 吞掉（文件被保留、未进回收站）；已改为直接调用，
  行为与主删除路径一致。

### 变更

- **未开实验性时，监听目录只扫表层**：不再有任何路径会深入子文件夹（此前有一条跨目录归拢的
  递归不受总开关约束，已按开关收紧）；顶层的跨目录分卷配对不受影响。
- **开实验性后，添加目录会拦截嵌套 / 重叠**：新增或修改监听目录时，若与已有目录相等、互为父目录
  或子目录会被拒绝并提示具体路径（按路径段判定，`C:\a\bc` 不会被误判为在 `C:\a\b` 内）；
  未开实验性时维持原有的「完全重复才跳过」。

### 内部

- 移除两处为迁就旧测试桩而引入的生产代码外壳（`_recycle_paths_policy`、`_fire_delete_hook`），
  改为直接调用；相关测试桩同步更新，断言未削弱。

### 测试

- 测试：**92 个离线测试文件全绿**（新增删除策略与隔离区引擎、隔离区界面、递归与重叠、
  待密码重试四个文件）。
- 测试一律**串行**运行：并行跑会因「真实 `config.json` 被独立写入者重写」产生假阳性。

## [1.2.0] - 2026-09-18

> **本轮重点**：界面从「单页 + 弹窗」改成**五标签工作台**（任务 / 日志 / 密码本 / 删除回溯 /
> 设置），三个此前只有「打开旧弹窗」按钮的页面变成**真页面**；分卷处理补上**跨名分卷链配对**
> 并**强制开启**；修掉一个会**无视你的设置回收源文件**的数据安全 bug；补齐 **DPI / 系统缩放适配**。
> 分享链路与百度清单仍属**实验性**，仍藏在「实验性功能」总开关之后。

### 新增

- **五标签工作台**：主界面改为标签页工作台，点标签即显示内容（不再需要"点按钮弹旧界面"）。
- **密码本真页面**：表格（口令 / 来源 / 命中次数 / 最近命中 / 备注）+ 实时搜索 + 四段筛选
  （全部 / 命中过 / 未命中 / 有来源）+ 口令掩码与「显示口令」切换 + 行内复制 / 编辑 / 删除
  （二次确认）+ 新增口令；`Ctrl+F` 聚焦搜索，表格焦点下 `Delete` 删除选中行。
  旧弹窗入口保留（「待密码任务 → 输入密码」仍可打开）。数据库已补 `note` 列，备注可编辑，
  行级增删改按行 id 生效（重名口令也能定向删除）；旧弹窗的整体保存不再清空备注。
- **固定提取码编辑回到密码本页**：页头新增模式分段「口令 | 固定提取码」。固定提取码表格
  （分享者UK / 提取码 / 需挑选 / 备注）支持行内增删改、单条新增，以及**批量文本编辑**
  （沿用 `分享者UK 提取码 [pick] [#备注]` 行格式）；页面同时补回旧弹窗的**排序 / 查重**。
- **删除回溯真页面**：表格（时间 / 文件名 / 大小 / 来源任务 / 原因）+ 搜索 + 两级筛选
  （全部 / 按原因 / 按日期）+ 行内「打开所在文件夹」「复制路径」+ **还原选中**（走系统回收站
  还原，仅「已删除」可用）+ 导出 CSV（导出当前可见记录）+ 清空记录（强二次确认）。
- **设置真页面**：覆盖全部 **38 个配置键**（监听目录 / 输出与移动 / 解压行为 / 分享与手势 /
  界面 / 常规 / 通知与实验性 / 二维码与剪贴板 / 网址信任 / 全局快捷键 / 托盘与关闭），
  每个控件标注**立即生效**或**需重启**（仅 `sevenzip_check_done` 需重启）；保存后回读校验，
  恢复默认需二次确认。
- **标签页快捷键**：`Ctrl+PgDn` / `Ctrl+PgUp` 循环切换标签页（浏览器惯例，末页→首页 / 首页→末页）。
- **跨名分卷链配对（强制开启）**：同一个压缩包被**改名上传**成多个分享时，按卷号把同目录里
  被改名的兄弟卷连成**整条链**（不止两卷）：**硬链接装配 + 7z + 口令本验证**通过后**整链改名**
  归一（日志同时留下旧 / 新绝对路径，可手动改回）。模糊候选、证据不足、目标名已存在一律
  **零动作**、只提示。该能力已并入基础解压逻辑、**强制开启**，`pair_split_enabled` 是唯一总闸。
- **有界延长等待**：已检测到改名链但验证未通过时，不再在 300 秒强解**截断的链**，改为延长到
  600 秒，到点再按现有分卷尝试，并如实提示「仍有缺失分卷，按现有分卷尝试（不会删除源文件）」。
- **产物时间戳校准**：可选把解压产物（含提升目录 / 移动目标 / 本次新建条目）的修改时间 stamps
  到当前时刻，`output_time_now`（默认开）。
- **任务历史上限**：`task_history_limit`（默认 500）控制历史记录保留量。
- **挑选窗：勾目录＝选中整棵子树**：文件挑选窗里勾选一个目录会**自动异步展开**它的子树并
  递归勾选（深度 4 / 节点 2000 / 并发 4 上限，触顶给出提示），取消则递归取消；**展开未完成
  时下载按钮禁用**并提示「正在展开目录…」，半个选择无法提交。
- **缺码小窗用完即关**：成功拉起客户端 / 挑选窗提交成功后，**属于同一分享**的提取码小窗
  自动关闭（不再等到 120 秒倒计时到点）；只关同一分享的窗，绝不误关别的分享。

### 修复与加固

- **`delete_source=False` 不再被无视（数据安全）**：此前只要走"提升"（promote）路径，源文件与
  全部分卷都会在"干净成功"后被回收，**完全无视你的删除开关**；现在开关为假时**保留源文件与
  分卷**（只做空目录原地清理），`mark_kept` 记录可达。失败路径依旧**绝不永久删除**。
- **退出期崩溃**：`style` 里挂的 app 级 Python 事件过滤器在解释器终结阶段仍被 Qt 回调，导致
  退出时 `0xC0000005` 访问违例（真页控件树更大 + 运行期换主题时必现）；现在退出前摘除。
- **分享手势（`Alt+2` / `Alt+3`）**：按下**当场**从剪贴板取分享链接与提取码（不再等抓 URL 的
  8 秒之后才写记录）；等待改为**意图驱动**（`share_gesture_wait_sec`，默认 60 秒、钳制 5..600），
  超时或失败**只提示、绝不回退到旧链接**；提取码与分享链接**同源**（修掉 `errno=-9`
  「提取码校验失败」）；整条链路单次拉起 + 总超时 90 秒 + 忙标志看门狗。
- **日志页 7 项**：重载后"已复制"链接复活；主窗隐藏时双通知且承诺一个弹不出的窗口；切换主题
  不重绘已画出的日志行；复制失败恢复到错误的行；"已复制 / 复制失败"同屏；分享记录行时间戳不一致。
- **DPI / 系统缩放适配**：HiDPI 相关属性在**任何 Qt 对象创建之前**设置（此前顺序不对会整段
  失效）；缩放策略用 `PassThrough`；窗口与最小尺寸按可用区收敛（100%–200% × 两种分辨率共
  10 组矩阵，全部无越界、无可见裁切）。
- **状态栏失败药丸被垂直裁切 10px**（20px 定高 vs 样式要求的 30px）修复。
- **界面细节**：筛选 chip 省略化（长目录名不再撑破）、弹窗滑入方向改为从主窗右缘出入。
- **`xxx.7z.001` 这种命名会永久等待（分卷）**：带独立末卷的命名风格下，「缺末卷」分支会在
  跨名配对检查与 300 秒兜底**之前**就返回，导致被改名上传的包**既不配对、也不兜底**，只能
  人工改名。现在两条分支共用一个「链检查 + 有界延长 + 兜底」实现，语义统一。
- **改名兄弟卷在下载时不推平等待计时器（分卷）**：首卷这一组只认同名兄弟，被改名的兄弟卷
  既不算到齐、也不算「本组在下载」、更不推平计时器 —— 极端情况下首卷会**白等满 300 秒**
  再强解一次（本项目最初的原始事故正是如此：尾卷落盘 9 秒后，程序仍等满 300 秒）。现在
  「同目录里存在任何未完成下载 / 任何正在长大的文件」都会推平计时器（**不限文件名**），
  并设 **30 分钟连续活动上限**，到点仍按现有分卷诚实兜底。
- **截断分卷链的无限重试**：一次截断链失败后会**每约 300 秒重试一次且永不放弃**。现在最多
  **3 次**、间隔阶梯 **300 → 900 → 1800 秒**，之后放弃并给出一条日志 + 一条通知，**源文件与
  分卷原地保留**；文件身份或目录内容一变就重新计数（新卷到达自动复活）。
- **解压时的悬浮进度条小窗**：为兼容旧代码保留的「进度条垫子」没有父窗口，被 `show()` 后
  变成一个独立顶层小窗。垫子已整体移除，进度仍显示在底栏与目录胶囊上。
- **主窗隐藏时"承诺一个弹不出的窗"**：剪贴板快路径在托盘状态下会先发一条「请在右侧小窗
  填写提取码」（承诺一个不会出现的窗）；现在统一走诚实文案（给出**三种方式**：打开主界面
  即会弹出小窗 / `Alt+2` 用临时码 / 把「链接 + 提取码」整段复制到剪贴板），且一次动作只发
  一条气泡。
- **密码本不再遮蔽口令**：口令改为默认直接显示原文，并移除「显示口令/隐藏口令」按钮与编辑框里
  的同名复选框（该机制整体删除）。
- **拖放路径接上跨名分卷链配对**：与监听路径共用同一套「链检查 + 7z 验证 + 改名兄弟卷」
  （验证通过才改名），拖入被改名的首卷不再只拼出截断载荷。
- **命中次数与最近命中从来没真正计数过**：唯一的计数点被「是否用密码字典解压」这个开关挡住，
  而 GUI 的两处解压入口都把该开关关着 —— 计数点成了**死代码**，命中次数恒为 0、最近命中恒为空。
  现在「成功用到的口令」一律计入统计（写入只影响 `used_count` / `last_used_at`，字典内容仍只在
  开字典时作为候选，关字典的运行行为完全不变）；最近命中列显示最近一次命中的时间。
- **命中/最近命中不实时**：页面只在切页或手动刷新时才重读数据库。现在页面在可见期间每 2 秒做一次
  轻量校验（数据无变化就不重建，有变化才刷新并保留选中行与滚动位置），命中后几秒内自动更新。
- **密码本排序改为点表头（原「排序」按钮删除）**：旧按钮是"重写数据库顺序"的实现，副作用是**把所有
  口令的创建时间冲成同一时刻**，并且会连带改变解压尝试顺序。现在点列头按该列升/降序（表头带 ▼/▲
  指示），**纯显示层、绝不改写数据库**；默认按**命中次数降序**（命中越多排越前）。
- **来源=剪贴板的临时口令行删不掉**：临时口令行此前被「仅长期口令可编辑」的判断挡住，删除按钮是
  禁用状态且没有接信号。现在剪贴板（临时）行可以单独删除（`state.remove_temp_password` 同锁清理
  密码列表与时间戳并落盘）；长期口令仍按 id 精确删除。
- **新增口令窗口支持「批量导入」**：同一窗口内切换为批量模式（一行一个口令的大文本框），备注一次
  填写、附加到该批每一条；空行与批内重复会被跳过，并给出「导入 N、跳过 M」的诚实统计。
- **多选（Shift / Ctrl / Shift+Ctrl，不加复选框）**：删除回溯的「还原选中」现在能一次还原多条（先确认，
  再给「成功 X / 失败 Y / 跳过 Z」的诚实回执）；密码本在选中 **≥2 条**时，表头上方出现「复制选中」
  （按当前排序从上到下一行一个写入剪贴板）与「删除选中」（先弹警告再删），选中 ≤1 条或常态下不显示。
- **表头与单元格不对齐**：来源 / 命中次数 等列的表头文字对齐与单元格不一致，且表头内边距（10px）
  与单元格（6px）不同。现在每列表头对齐跟随该列单元格（数字列右对齐、文本列左对齐）并统一内边距，
  删除回溯页同样处理；顺带修掉最近命中列因字体度量不一致被省略号截断的问题。
- **任务队列不实时**：队列只在切页 / 换筛选 / 点刷新时才重读数据库，任务运行期间坐在队列页看不到
  任何变化；而且**拖放解压的文件压根不建任务行**，永远不会出现在队列里。现在任务生命周期的每个
  落库点都会投递一条轻量事件，界面以 250ms **合并**刷新一次（避免逐个事件重建整表的抖动），刷新
  时保留选中行与滚动位置，**拖入的压缩包也会立刻出现在队列中**。
- **设置页**：① 新增**左侧分区目录**（点一下跳到对应分区）—— 此前页面约 6 屏高却完全没有索引，
  而旧版设置弹窗本来就有此目录，新版把它弄丢了；② 删除「监听目录」分区（已集成在页面头部的目录
  条，重复）与「输出与移动」分区（"统一指定所有监听目录的输出目录"这个全局覆盖项会与每个目录的
  个性化设置冲突）；每个目录自己的输出目录 / 删除源文件仍可在头部目录条里单独设置；③ 分区重排为
  「解压行为 → 常规 → 界面 → 分享与手势 → 二维码与剪贴板 → 通知与实验性 → 网址信任 → 全局快捷键
  → 托盘与关闭」；④ 修复**所有分区标题下那行说明文字被裁切**（左边缘吃掉首个字的偏旁、顶部吃掉
  最上一横）：根因是标签分配高度用的是 `fontMetrics().height()`（11px）而绘制按 `lineSpacing()`
  （13px），且左右零余量 —— 现按行高补足并留 1px 左右余量，125% 缩放下逐标签实测上下各有 3px 余量。

- **拖入二维码图片（新增入口）**：拖入图片文件会走**与剪贴板图片完全相同**的二维码链路
  （md5 去重 → 解码 → URL 信任 / 打开浏览器 / 剪贴板联动）。前置过滤很便宜：先看扩展名，
  再读前 32 字节魔数，超过 16MB 直接跳过（不为明显的大文件白跑解码）；**伪装成图片扩展名的
  压缩包仍按压缩包解压**（回落既有归档路径）。此路径不建任务行、跑在短命线程里不卡界面。
- **命中次数不再记「假命中」**：此前只要解压成功且候选口令非空，就会把**候选列表里的第一个
  口令**记成一次命中 —— 连**未加密**的压缩包也会中招，密码本的命中统计因此严重虚高（本机密码
  本有 62 条口令，等于每次解压未加密包都会给第一条刷一次）。现在引擎如实返回「是否真的用到
  口令解锁了加密内容」，只有真命中才计数。
- **分卷链放弃后不再留下「永远排队」的任务行**：自动重试（3 次 / 300-900-1800 秒）用尽后会
  留下一条永远 `queued`、且任务页无法重试也无法清除的僵尸行。现在改为终态并给出诚实原因
  （源文件与分卷原样保留，可通过「重试」手动再试）。
- **同一文件不会被并发解压两次**：拖放路径新增「在飞」去重（按真实路径 + 大小 + 修改时间），
  重复拖入或连点「重试」只会记一条日志；此前会起两个线程同时写同一个输出目录，并互相覆盖
  任务行的终态。
- **拖放任务也能看到「该任务日志」**：拖放路径此前没有设置线程级日志上下文，任务详情里的
  该任务日志是空的；现在与监听路径同一套语义（异常路径也会清理上下文）。
- **二维码失败原因如实**：图片打开失败 / 解码失败 / 解码进程异常退出此前被混为一谈（判定用的
  标记串与实际输出不匹配），现在三者能区分并如实告知。
- **解压失败的提示不再塞整段 7-Zip 英文输出**：失败通知与队列错误列此前会把 7-Zip 的 banner、
  帮助与错误行整段塞进去（气泡根本显示不下）。现在面向用户的是简短中文原因（「分卷链不完整
  （缺少兄弟分卷）」「密码错误」「不是压缩包或已损坏」等），**原始输出仍完整保留在日志里**。
- **回溯记录改为原子写**：`deletion_trail.json` 此前是「就地截断写」，崩溃 / 断电正好落在写入
  中间会把**全部还原记录**毁掉（还原能力与「已处理」判定一起失效）。现在与配置、临时口令一致
  走「写同目录临时文件 + `os.replace`」，并容忍损坏文件优雅降级。
- **配置改动不会再被静默丢弃**：保存配置此前先释放了锁，后台线程并发改配置会让序列化抛
  `RuntimeError` 并被 `except: pass` 吞掉 —— 改动没了且毫无提示。现在在锁内取一致快照再序列化。
- **数据库建表脚本每进程只跑一次**：此前**每次开连接**（包括每写一条日志）都会重跑整段
  `CREATE TABLE/INDEX` 加两条注定失败的 `ALTER TABLE`，是全 app 最大的性能开销来源。
- **短时 7-Zip 元数据调用补上超时**：此前没有超时，挂住的 7z 会让监听线程永久卡死。同时修掉
  口令传递的一个错误写法（同时传 `input=` 与 `stdin=`，只要带口令就必然抛 `ValueError` 并被吞，
  导致头加密压缩包永远拿不到体积进度）。
- **解压产物不再静默覆盖同名文件**：输出目录里已存在同名文件时会改用不冲突的名字并记日志；
  此前 `shutil.move` 会直接把你的文件覆盖掉。
- **任务表与提取码表的表头/内容对齐**：这两张表的表头此前缺少对齐角色（单元格右对齐数字、
  表头却居中），现在与密码本、删除回溯一致；分卷「整体成功」的判定也从「只比大小」改为
  「按路径+大小」比对，避免把残缺解压误判为成功。
- **密码本与任务页的刷新更省**：密码本的 2 秒实时刷新此前在**页面从未显示**时也在查库，现在
  只在可见期间运行；任务表刷新加了「行指纹短路」，解压期间不再每次事件都重建整表控件；口令列
  补了 tooltip。watcher 的已见文件表改为有界 LRU，长会话内存不再单调增长。
- **快捷键注册失败时如实标注**：配置了全局快捷键但注册失败（例如被别的程序占用）时，状态栏
  此前照样显示「快捷键 Alt+1」，按了没反应也没有原因；现在会标注「未生效」。

### 其它——老配置里残留的这个键会被**无害丢弃**，配对行为
  不再受它影响；② `delete_source=False` 现在**真的生效**：关掉它，源文件与分卷会留在原处
  （属行为变化，请按需设置）；③ 界面首次以新工作台形态出现，旧弹窗入口基本保留；
  ④ `passwords` 表新增 `note` 列（首次启动自动补列，幂等、不动旧行）。
- **更正 1.1.3 的一句话**：1.1.3 的更新日志写「主窗藏在托盘时也能弹出」小窗，与实现不符——
  实现一直是「主窗隐藏 / 最小化时**只发一条诚实气泡、不弹独立小窗**」，避免"凭空"冒出顶层
  窗口打扰；1.2.0 起这条气泡明确给出**三种填写方式**。
- 测试：87 个离线测试文件全绿（新增链配对、拖放路径配对、分卷等待语义、重试上限、分享手势、时间戳、
  DPI 几何、数据安全闸门、三个新页面、固定提取码、挑选窗连带子树、小窗自动关闭、标签页快捷键、
  命中计数与页面实时刷新、表头排序（含「排序不改写数据库」的数据安全断言）、临时口令删除、批量
  导入、多选与「复制选中 / 删除选中」、删除回溯多项还原、队列实时与合并刷新、拖放建任务行、
  设置页目录与说明行裁切回归、**二维码拖入（含伪装归档回落与大小阈值）**、**命中统计真伪门控**、
  **分卷放弃落终态**、**拖放并发去重**、**原子写 / 配置持锁 / 建表一次 / 已见表有界**、
  **run_silent 口令传递与超时**、**同名文件不覆盖**、**失败文案简短化**、**表头对齐**等专项）。
  测试一律**串行**运行：并行跑会因「真实 `config.json` 被独立写入者重写」产生假阳性。

## [1.1.3] - 2026-09-18

> **实验性说明**：本轮新增「**填提取码小窗**」（右侧非阻塞、120 秒倒计时）并把 2.F 分享
> 链路的手势体验补齐（感知缺口与绑定时机）。整条链路**仍属实验性**，仍藏在「实验性
> 功能」总开关之后。此外修掉两处会让文件**永久静默失效**的观察层 bug。

### 新增

- **填提取码小窗（右侧、非阻塞、120 秒）**：分享链接**没有提取码**时（链接自带码就不
  打扰）在主屏右侧弹出小窗：4 位输入框（已知码会自动预填）、逐秒倒计时、两个按钮
  「本次使用（`Alt+2`）」与「绑定并下载（`Alt+3`）」。到点自动关闭并丢弃框内内容，
  **不会**擅自拿框里的码发起任何操作。主窗藏在托盘时也能弹出。
- **小窗里填的码优先级最高**：手动填的码 > 链接自带/文本内嵌（权威） > 120 秒内最新
  复制的码。顺带修掉一个"明明复制了新码却仍用旧码"的取值 bug：抓取阶段从历史里猜出来
  的码不再被**黏死**在记录上，手势按下时会重新取最新候选。
- **`Alt+3` = 把该分享者的固定提取码绑定下来**：**拉起成功后**才写入映射（失败则只本次
  生效并提示）；此后该分享者的分享可直接用固定码下载。无需再手写密码本里的
  `uk code [pick] [#备注]` 行（该格式仍保留用于批量编辑）。`Alt+2` 保持"只用本次"。
- **二维码解码期间的"预定任务"**：手势按下时若"还没有分享链接记录"且**二维码正在解码**，
  不再只提示"复制一下分享链接即可"——改为登记一次性预定任务，解码出百度分享链接后
  **自动替你补按一次**（`Alt+2` / `Alt+3` 各记各的；60 秒未等到自动作废）。
- **日志里的网址可点一次即静默复制**：日志中的 `http(s)` 链接标蓝可点，点击**只复制到
  剪贴板**（**绝不**触发网址信任、二维码抓取、临时密码捕获或分享记录），复制后该链接
  **降级为普通文本**、不再可点——方便之后整段框选复制日志。链接在点击那一刻现算，
  日志被 3000 行上限裁剪也不会错位。

### 修复与加固

- **长下载 / 重新下载不再被永久静默跳过**（核心）：观察层原先只给"暂时不像压缩包"的
  新文件 4 轮（约 8 秒）复查机会，其后文件名留在"已看过"集合里**再也不看**——下载超过
  8 秒、或下到一半被替换的文件因此永远不处理。现在"已看过"记录**带身份**（大小 + 修改
  时间）：身份变化即静默重走检查，观察期内身份持续变化则**重置观察期**；同时对"持续增长
  却始终不是压缩包"的文件加了 churn 上限（约 2 分钟）与"大小稳定后再给一次机会"的兜底。
- **翻译 JSON 监控不再死循环**：原先"5 分钟超时放弃"会删掉窗口记录、同一轮又立刻把同一
  个 JSON 当新发现重新登记（计时归零）→ 每 5 分钟无限循环。现在放弃时**按文件身份记住**，
  文件不变就不再重试（也不重复打日志），文件一变立刻恢复监控。
- **百度清单（实验性）批次不再张冠李戴**：批次原先取 `server_path` 的根目录名，而
  「我的资源」是客户端给**所有**分享下载用的通用根，导致不同分享者的文件被并成一批、
  播报出误导性的「N 项全部完成」。现在**按分享划分**（`shareid` + `share_uk`），显示名
  跳过通用根取分享层目录（如 `我的资源/<分享目录>/…` → `<分享目录>`），播报措辞改为「**本批次**
  N 项全部完成」。
- **监听根不再被误判成"程序目录"**：只要监听目录里有一个 `.exe`/`.py`（工具目录常混装），
  旧规则就会把**整个监听根**判成程序目录 → 直接落在根下的下载一律被"百度清单模式"跳过。
  现在**被监听目录自身永不算程序目录**；其它目录要求"≥2 个程序文件 且 目录内没有正在
  下载的包"才算，真程序目录依旧受保护。
- **静默复制失败不再吞掉你的手动复制**：日志链接复制失败时不再推进剪贴板去重状态，
  此后你真正手动复制同一内容不会被静默忽略。
- **mtime 单独变化不再触发整包重解压**：观察层重走判据改为只看**大小**变化，避免索引器
  / 杀软只碰修改时间就让大包被重新解压一遍。

### 其它

- README 重写：以基础能力为主，实验性部分只作一句提示（不稳定、仍在修），并补上
  `libzbar-64.dll` / `libiconv.dll` 的放置说明。

## [1.1.2] - 2026-09-17

> **实验性说明**：本轮给 2.F 分享链路补上「**失效链接识别**」与「**空码闸门**」，并把
> 捕获路径的接线断点修好。整条链路**仍属实验性**，仍藏在「实验性功能」总开关之后。

### 新增

- **失效分享链接识别（分享被取消 / 过期 / 违规无法访问 / 不存在）**：链路第一步就会
  读取分享页，命中服务器直出的失效标记即判定「链接已失效」并**立刻短路**——不再进入
  `verify`、不消耗那唯一一次试探、绝不唤起客户端。自动（剪贴板）路径**抓取即判定**
  （零额外请求，且不再发出 `share_link` 事件）；**手动手势**（托盘 / `Alt+2` / `Alt+3`）
  对已判定失效的链接**直接弹 Windows 托盘通知**「分享链接已失效」，不盯日志、常驻托盘
  的人也能立刻知道。判据只用服务器直出的信号（`<title>` 失效文案族、
  `share_page_type:"error"`），**刻意不用** `neglect`、空的 `error-reason` 与 `errno`
  数字——这些在正常分享页上也可能出现，会误杀。
- **空码闸门**：新版分享的提取码是**强制必填**，空提取码提交必然失败。现在 `pwd` 为空时
  在失效判定之后、`tplconfig` / `verify` **之前**就短路返回「该分享需要提取码」，交回
  上层提示补码——不再发注定失败的请求、不再白烧唯一一次 verify 配额。（失效判定刻意
  排在它前面：裸链接也能先拿到准确的「已失效」结论，而不是误报成缺码。）
- **补码回捞改用 120 秒严格时效**：剪贴板回捞提取码改用 `fresh_code_from_history`
  （只认最近 120 秒内复制过的内容），避免拿旧码去 `verify` 白烧配额。

### 修复与加固

- **修复 2.F 接线断点**：`baidu_task` 漏转发 `mapped_code` / `fresh_code_from_history` 等
  名字，导致剪贴板捕获路径**静默降级**（「该分享者配有固定提取码」永远判不出来、回捞
  补码永不生效——异常被 `except` 吞掉，不报错、不写日志）。现已补上，并**刻意不**转发
  无时效的 `recent_code_from_history`，防止以后又拿旧码去试探。
- **修复分享页 `share_uk` / `shareid` 解析**：真实页面里这对键是**带引号**的 JSON 写法，
  且与 `yunData` 里的变量引用写法并存；原先只认后者，导致解析失败（外在表现就是
  「该分享者未配置固定提取码」）。
- **修复「链接 + 提取码」整段文本被当成 URL**：抓取与记录改用干净 URL、提取码仍从原文
  提取（原先脏 URL 会作为 Referer 带中文而导致请求失败）。
- **空码探测不再误报**：自动路径原先把「任何准备失败」都当成「需要提取码」；现在
  「已失效」与「其它失败」分流——失效链接不会再弹「请输入提取码」，而你按下手势遇到
  失败时也不再一片安静（失效→专门通知；其它失败→托盘提示）。
- `tplconfig` 缺字段时给出明确中文原因（原先抛 `KeyError` 被兜成英文 `"'data'"`）。
- **手势缺提取码时给可操作提示**：新版分享提取码必填，手动拉起若拿不到码，现在**不发
  网络请求、也不累加拉起计数**（原先会白跑一次页面请求，并让之后真正成功的那次被
  「重复拉起需确认」误挡），直接提示「分享缺少提取码」；配固定码的分享者则提示改用
  「固定提取码」手势。
- **收紧剪贴板「临时密码」误捕**：含版本号样式（如 `… 1.30`）或 4 个以上空白分词的
  **标题 / 句子**不再被当成密码捕获（原先会把 `Some Show Title 1.30` 这类串记进
  临时密码，开着「自动加入长期密码本」时还会污染密码本）；4 位提取码与普通多词口令
  **不受影响**，设置里的「智能过滤」子项仍可放松这条判定。
- **拉起通知不再等复核轮询**：唤醒客户端**一发出就通知**「已请求客户端下载」（原先
  要等 `/api/invoker/check` 复核轮询跑完才通知，常见情况白等满 12 秒）；
  复核降级为**静默兜底**、最多 3 次（上限 4.5 秒），只有 `errno≠0` 时才补一条
  「拉起后校验失败」的纠正通知。挑选/子集那条链路（`分享下载`）同样受益。
- **手势后看门狗提速 30 秒**：分享拉起手势后，任务库轮询即使在空闲期也临时按
  active 间隔跑，客户端接单的新任务更快被读到（更快进入批次预登记），与手势日志
  落在同一时间尺度上；不影响原有的空闲/活跃切换与失败退避。

### 其它

- **启动日志瘦身**：实验性任务库的启动输出由约 24 行降到 **2 行**（「未完成任务」告警
  保留），批次 / 分卷组 / 条目明细移到设置页「立即读取网盘任务库」按钮里；界面日志框
  加 3000 行上限。另修掉探测线程与轮询线程各打一遍「任务库选中」的重复行。
- **设置页拆出独立「实验性」分区**：实验性总开关与两个分享快捷键集中一处，「全局快捷
  键」页只留主热键；「网址信任」页补一行说明（分享链路不走网址信任判定）。
- `.gitignore` 补齐：SQLite 随身文件（`toolbox.db-wal/-shm/-journal`，里面是同样的明文
  数据）、轮转的崩溃日志、工具缓存目录与打包 / 虚拟环境产物。

## [1.1.1] - 2026-09-15

> **实验性说明**：本轮把分享链路（2.F）的 d1–d9 全部补齐，**仍属实验性**，整条链路
> 依旧藏在「设置 → 常规 → 实验性功能」总开关之后。**该链路不携带浏览器登录态、
> 也不使用你的浏览器 cookie**：若网盘客户端未在运行时被唤起，冷启动出来的客户端
> 可能处于未登录状态，需要重新登录。为规避这一点，本轮加了「登录态闸门」——
> **客户端未运行时直接跳过投递**（只记日志提示你手动打开客户端）。

### 新增

- **分享内容挑选下载**：`/share/list` 的结果现在能映射到程序内的「选择要下载的文件」
  窗口——目录**懒加载展开**（点开哪层才列哪层，复用同一次会话、不重复 verify），
  勾选后**只提交勾中的文件**（支持任意层级，可只下某个子目录里的某个文件），
  同一链接可**多次挑选**不同批次。分享者映射行新增「需要挑选」标记（`pick`）；
  另加全局开关「分享下载前先让我挑选文件（实验性）」（默认关）。
- **缺提取码回退（d3/d4/d5）**：URL 的 `?pwd=` → 文本内嵌提取码 → **就近剪贴板历史**
  （带时间戳、取绝对最近；只试 1 个）。分享者的**固定提取码映射不再自动套用**，
  必须显式手势：非模态询问面板 / 托盘菜单项 / 可选全局快捷键 `hotkey_share_code`。
  询问面板 **3 分钟无操作自动按「忽略本次」** 处理。
- **特殊分享者固定提取码（`share_code_map`）**：密码本对话框新增编辑区，行格式
  `分享者UK 提取码 [pick] [#备注]`；老库启动时自动 `ALTER TABLE` 补 `pick` 列。
- **会话内重复拉起需确认（d7）**：同一 `surl` 在本次运行内第二次起，拉起前必须经你
  同意（隐藏到托盘时不弹窗、只记日志 + 托盘提示）。

### 修复与加固

- **监控线程拆分（d8）**：剪贴板轮询线程只做「检测 + 入队」，网络 / 子进程 / 浏览器
  I/O 全部交给单个 worker 线程串行执行。轮询单次停顿由最长 8~20 秒降到毫秒级，
  「就近找码」依赖的剪贴板历史不再被卡丢；历史条目改为带时间戳并加锁，队列满时
  改为**淘汰最旧**（保住你最新的操作，避免刚复制的链接被静默丢弃）。
- **登录态闸门**：`commit_download` 提交前检查网盘客户端进程，**未运行则不投递唤醒**，
  避免无登录态冷启动导致需要重新登录。
- **防验证码（§4）**：单次分享最多 1 次 `/share/verify`、失败即停不重试、两次 verify
  间隔 ≥1s、识别到图形验证码立即放弃并发出一条提示。
- 二维码解出的分享链接与文本链接**汇入同一链路、受同一开关**（d1/d2）；链接识别
  收紧为**只认 `pan.baidu.com`**（d6），其它域名回退为原来的浏览器打开。
- 挑选窗**取消 / 关闭 / Esc 也会唤醒等待中的线程**（原先会卡住 30 分钟并拒绝后续拉起）；
  主界面隐藏到托盘时不弹挑选窗。
- 设置页「实验性功能」区补一条常驻警告说明上述登录态影响；本进程内**首次自动拉起**
  时额外提醒一次。

## [1.1.0] - 2026-09-14

> **实验性说明**：本轮新增的「百度网盘分享链接 → 拉起客户端下载」全链路（2.F）
> **仍属实验性功能**，尚未广泛测试。**整条链路都藏在「设置 → 常规 → 实验性功能」
> 总开关之后**：未开启时不捕获分享链接、托盘菜单不显示该项、分享快捷键不生效；
> 开启后「自动拉起」仍需再单独打开（默认关），手动拉起（托盘菜单 / 可选快捷键）
> 也要你显式触发，不会自己乱下。

### 新增

- **「用客户端下载最近分享」可选全局快捷键**：设置页「全局快捷键」新增第二行
  `hotkey_share`（留空 = 不设置，**默认不设置**），设好后即使主界面在托盘里也能
  一键把最近捕获的分享链接交给网盘客户端下载（等价托盘菜单那项）。与主快捷键
  各自独立注册（`HOTKEY_ID_SHARE`），分享热键注册失败不重试、不打扰。
- **监听路径新增「模式」：表层（安全）/ 百度清单（含子目录）**。表层模式即原有行为
  （只处理监听目录表面一层的文件）；百度清单模式会**额外**按百度网盘任务清单，处理
  下载到子目录里的压缩包与分卷（含归档内部穿透），**清单外的路径一律不碰**。
  两种模式都不新增监听路径，从结构上避免「同目录被两个监听器抢文件」。
  - 安全兜底：未开启实验性功能 / 客户端未运行 / 历史被清 → 自动只走表层模式；
  - 只处理「任务已完成」或「此前确实处理过（粘性记忆，存 `toolbox.db`）」的路径；
  - 文件大小需连续稳定 6 秒、且不是 `.baiduyun.p.downloading` 才处理；
  - **疑似程序目录保护**：同目录含 `.exe/.dll/.bat/...` 时只记一条日志、不自动解压；
  - 「解压到」目录与监听根重叠时提示一次，避免自我循环。
- 主界面「网盘下载目录」按钮：识别到的百度下载目录会以**百度清单模式**加入监听。
- **实验性：网盘任务跟踪（下载完成即触发 / 批次预登记 / 未完成提示 / 重复检测）**：
  - **批次预登记**：下载一开始就按「分享根」归批，输出整批期望文件清单（含套层的
    `local_path`），为提前建目录、提前判断分卷齐全提供权威输入；
  - **下载完成即触发**：任务从 `download_file` 消失且能在下载历史中确认时判定完成；
    分卷组全部完成且文件落盘后，`monitors` 的「等分卷」逻辑会**提前放行**解压
    （只加速、不阻断：拿不到信息一律回退原有磁盘启发式）；
  - **未完成任务提示**：启动时若 `download_file` 非空，通知「有 N 个网盘任务未完成
    （或仍在下载）」；
  - **重复下载检测**：新任务若与历史记录「同 `server_path` + 同 `size`」，可选提示。
- 通知页新增「网盘任务（实验性）」分组与三个独立开关（完成 / 未完成 / 重复）。
- **网址信任按用途拆成两套（互不影响）**：「自动在浏览器打开」（二维码解出的链接）
  与「下载识别二维码」（复制的网址被拉取、判断是否二维码图片）此前共用同一套
  `new_domain_action` + 白/黑名单，导致「同一个域名既想自动打开、又不想被扫描」
  无法两全（加黑名单会连带禁掉自动打开）。现 `url_trust` 拆为 `open` / `fetch`
  两份独立配置，各有自己的新域名默认行为与白/黑名单；内置敏感地址拦截仍两用途共享。
  设置页「网址信任」相应拆成两个分区；询问弹窗的「永久信任 / 永久拒绝」按当前用途
  写入对应名单。**旧版扁平配置启动时自动迁移到两边**，行为不变。
  （例：网盘分享链接不可能是二维码，可把 `drive.uc.cn` 放入 `fetch` 黑名单、
  同时留在 `open` 白名单里自动打开。）
- **实验性（2.F）：分享「链接 ↔ 客户端下载任务」关联打通（链接→提取码→下载→解压）**。
  客户端分享下载时，本地库活动表 `download_file.download_url` / `param2` 里带
  `shareid` / `share_uk` / `fs_id` / `md5` / `sekey`（只在**下载进行中**才有值，完成进
  历史表就没了）；而分享页 `https://pan.baidu.com/s/<surl>` **公开可读、无需登录**，
  `window.yunData` 里有同组 `shareid` / `share_uk`。现在：
  - `baidu_db` 活动任务查询新增读 `download_url` / `param2` / `error_code` / `status_changetime`；
  - `baidu_manifest` 新增纯解析 `parse_share_download()`（从 download_url/param2 取
    shareid/share_uk/fs_id/md5/sekey）、`extract_share_ids_from_html()`（从分享页 HTML 取
    shareid/share_uk）、`parse_share_url()`、`remember_share_link()`、`share_link_for()`；
  - 剪贴板出现百度分享链接时（`qr_url_enabled`）顺手抓页并记住 `surl → shareid`；
  - `observe_tasks` 给活动任务挂 `share` 关联键，新任务日志据此输出
    「分享 shareid=… uk=… fs_id=…，链接 …」。
  于是「链接 ↔ 下载任务」可用 `shareid` 精确对齐（兜底：`server_path`+`size`+`md5`）。
  - 另新增 `baidu_share.invoke_download()`：完整复刻「分享链接 → tplconfig 取 sign →
    verify 校验提取码得 sekey → share/list 列文件 → sharedownload 转存（拿到不透明的
    `filelist` 字符串令牌）→ invoker/get + online + send 投递 → 用
    `baiduyunguanjia://evoked-download/?browserId=…&seq=…` 唤起客户端 → invoker/check
    轮询确认」这条链路，即可**用客户端下载该分享（"拉起"下载）**——不下载、不登录、
    不碰网页，绕开 IDM。
    - **整包下载**：`/share/list` 分页（每页 50，去重保序）收齐分享根目录下**全部**
      条目，一次性提交 `fid_list`/`path_list`；服务端只回一个不透明的 `list` 令牌，
      该令牌已覆盖全部条目，客户端据此**全下**（实测 2 文件分享 → 2 个文件全部落盘）。
    - **「自动拉起」实验性开关（默认关）**：设置页「实验性功能」新增
      「检测到分享链接时自动拉起客户端下载」。开启后，剪贴板捕获到分享链接即自动
      触发整包下载（后台线程执行约 20s 的轮询，不阻塞界面；同一时刻只允许一个，
      重复触发会跳过）；默认关闭，仍可用托盘菜单「用客户端打开最近分享」手动触发。

### 修复

- **点托盘「用客户端打开最近分享」后整个程序卡死**：该托盘动作在 **Qt UI 线程**上
  同步调用了 `invoke_download()`（含约 20s 的 `/api/invoker/check` 轮询），把事件
  循环整个冻住，托盘提示也要等它跑完才出现。现把手动、自动两条路径统一到
  `_start_share_invoke()`：**一律后台 daemon 线程**执行，托盘提示改走 `hub.q`
  队列由主线程消费（绝不从工作线程碰 UI），`_share_invoke_busy` 忙标志防重复。
- **设置窗口「网址信任」页内容过长，且稍微拖动窗口高度会突变**：一是该页太高，
  低分辨率屏不友好；二是窗口高度会被反复"自适应"，拖动时被最小高度弹回。
  现**每个设置页都装入滚动区**（内容过高就滚动），并且高度**只在首次自适应一次**
  （上限降到 640、最小 420），之后用户拖动多少就是多少，不再回弹。
- **复制百度分享链接被「网址信任」拦下，导致不记录、不拉起**：分享链接此前搭在
  「复制网址→下载识别二维码」这条链路里，位于 `url_trust.fetch` 的信任判定**之后**，
  于是未信任的 `pan.baidu.com` 会被判为「已阻止访问未信任的网址」而直接返回，
  分享链接既不记录也不触发 2.F 拉起。现把分享链接拆成**独立入口**
  （`monitors._handle_baidu_share()`），**先于**网址信任判定执行：命中即抓公开分享页
  （无需登录）记录 `shareid/share_uk` 并投递 `share_link` 事件，再交主窗口按
  `baidu_auto_invoke` 决定是否自动拉起；非分享链接仍走原有二维码链路，不受影响。

- **「设置 → 常规 → 主题」下拉的展开方式三套主题不一致**（浅色向下带动画、跟随
  系统向下瞬时、深色向上瞬时）：根因是 QComboBox 弹出列表的**方向 / 动画 /
  默认委托**都由同一个 style hint `SH_ComboBox_Popup` 决定——浅色 `windowsvista`
  返回 0（下拉式：在组合框下方展开 + 150ms 滚动动画），深色 `Fusion` 返回 1
  （菜单式：相对当前项定位、可能向上弹、且不播放动画）。现用 `QProxyStyle` 把
  深色样式的该 hint 也归零，三套主题统一为「在下方展开 + 展开动画」。
- **浅色主题下主题下拉展开后高度塌陷**：切换到「浅色」后再次点开主题下拉，弹出的
  选项列表只剩约一行字高，三个选项挤在一起、文字被裁；而「跟随系统 / 深色」两项
  正常。根因是下拉列表的默认委托 `QComboBoxDelegate`（继承 `QItemDelegate`）
  **不识别 QSS 的 `QComboBox QAbstractItemView::item` 行高规则**，行高于是退回
  字高（约 13px）。现：给弹出项补上 `padding` 行高规则，并在控件 polish / show 时
  把下拉列表委托统一换成 `QStyledItemDelegate`（应用级事件过滤器，可覆盖运行期才
  创建的对话框控件）；配合上一条把两套样式都归一为下拉式，两套主题的弹出高度与
  行高保持一致（浅色约 23px/行、深色 21px/行）。
- **深色主题下勾选框 / 单选框看不见**：深色下复选框的方框、单选框的圆圈几乎与
  背景同色（只剩对勾 / 圆点悬空可见）。根因是样式表给 `QCheckBox / QRadioButton`
  设了 `background: transparent`，`QStyleSheetStyle` 会连带把绘制指示器所用调色板
  的 `Base` 变成透明 / 黑，Fusion 便用「≈背景」的颜色画框；浅色用原生
  `windowsvista` 绘制指示器，不受影响。现：把 `QCheckBox / QRadioButton` 从
  transparent 规则中移除，给「未选中」态补一条主题配色的可见描边；「已选中」态
  改为**主题主色填充 + 白色对勾 / 圆点**，一并解决「选中态反而不如未选中醒目」。
- **所有主题下组合框都没有下拉箭头**：只要用 QSS 定制了 `QComboBox::drop-down`
  （本样式表为了扁平外观设了 `border: none; width: 22px`），Qt 就不再自动绘制
  `::down-arrow`——浅色 / 深色都一样；而 QSS 的 `::down-arrow` 只认 `image:`
  （CSS 三角写法在子控件上不生效）。现：运行时用 QPainter 生成主题配色的 V 形箭头
  PNG，再以 `url()` 引回样式表，既保留扁平外观，箭头也随主题取色。
- **运行时生成的主题图标散落在数据目录**：下拉箭头 / 选中对勾 / 单选圆点的 PNG
  原先直接写在数据目录（且以 `.` 开头），现统一移入 `cache/` 子目录（`paths.CACHE_DIR`），
  并把 `.gitignore` 由「逐个文件名」改为忽略整个 `cache/`。
- **实验性「百度清单模式」：同一文件被重新下载后不会被解压**。根因在任务跟踪状态机
  `observe_tasks()`：它只在**首次**看到某个 `local_path` 时记录 `task_id`；重新下载
  同一路径时复用了旧条目却不刷新 `task_id`，于是新任务结束时用旧 `task_id` 去匹配
  「消失的任务」永远匹配不上，该条目的状态就**永远停在 `active`**——而 `_baidu_poll`
  只处理 `state=="done"` 的条目，于是永不解压。现：① 重新下载（同路径再次出现）时
  刷新 `task_id` / `server_path` / `size` 等字段；② 完成判定不再依赖相邻两拍的差集，
  改为「该条目是否仍在当前 `download_file` 活动集合里」，与 `task_id` 是否陈旧无关。
- **下载目录推断在历史只有一条记录时把「根」推成文件路径**：`detect_download_root()`
  用 `os.path.commonpath()` 求公共前缀，单条记录会直接返回该文件本身，使「下载根」
  变成一个文件路径（影响主界面「网盘下载目录」按钮与日志提示）。现改为对**文件所在
  目录**求公共前缀，保证结果一定是目录。
- 开启实验性功能、但识别出的百度下载目录**未加入监听**时，日志补一句提示
  「该目录仅监控、不解压」，避免误以为「开了实验性 = 来料会被自动处理」
  （监听范围始终是显式白名单）。
- **百度清单模式：解压产物被抬升到监听根，破坏下载目录结构**。`_handle()` 里
  `promote_to` 默认取的是**监听路径根**，解压成功后把顶层文件夹「抬升」到根目录；
  表层模式下源文件本就在根、看不出来，但百度清单模式处理的是下载到**子目录**里的
  包，于是产物跑到根目录、原位留下空文件夹，也断开了「文件取自哪个下载目录」的关系。
  现默认改为**源文件所在目录**（表层模式下二者等价，子目录场景则保留原结构）。
- **实验性「百度清单模式」：同一套分卷被下载到不同子目录时无法解压**。有些分享把
  一套分卷分散在多个子目录（如 `<下载根>\1\test.7z.001`、`…\2\test.7z.002`），而
  7-Zip 只在同一目录里找兄弟卷——既有到齐判定（`_volume_ready` / `volume_hint` /
  `_stage_rar_volumes`）都是**目录局部**的，于是首卷一直判「未到齐」，等到超时才硬试、
  7-Zip 报缺卷，反复失败。现：清单侧新增 `gather_volume_set()`（同批次 + `is_volume_file`
  口径识别同套分卷、**卷号重复即判定歧义并放弃**），`_baidu_poll` 在首卷为跨目录集合
  且清单显示全部下完时，先把散落的兄弟分卷**归拢**到首卷目录（同盘 `shutil.move` 即
  瞬间改名，冲突/失败则回滚），再交回既有目录局部管线——到齐判断、解压、源文件回收
  （含分卷）与删除回溯全部复用，产物落在首卷目录。只凑清单内同批次同系列的分卷，
  清单外一律不碰。
- **剪贴板网址识别：把「链接 + 提取码」整段当网址访问，报 `URL can't contain control
  characters`**。复制分享文本（如 `https://drive.uc.cn/s/650826bca4d74 码：KKu7`）时，
  「网址形式的二维码图片识别」（`qr_url_enabled`）会把整段文本直接交给 urllib 发请求，
  其中的空格/中文触发 `URL can't contain control characters. '/s/650826... 码：KKu7'`
  而被跳过（日志「网址访问失败（跳过）」）。现在 `_extract_url()` 按 RFC 3986 的 ASCII
  URL 字符集，在**首个非法字符（空格/中文/全角标点）处截断**再返回，`_maybe_process_url()`
  只访问截出的真正网址；顺带修好了「网址后紧跟中文、中间无空格」的变体。

- **跨来源分卷：同一套分卷被拆进多个源文件时，既解不出、又被误报「完成」**。上传者把
  一套分卷切开塞进两个不同的伪装 `.mp4`，程序按源文件各自解到各自目录：末卷 `xxx.zip`
  报 `Missing volume : xxx.z01`、首卷 `xxx.z01` 单独留下，两半永不碰面。两个毛病：
  ① `extract.py` 判「嵌套缺卷」只看 `is_volume_name`（`.NNN`/`.zNN`/`.partN.rar`），
  而末卷 `base.zip`/`base.rar` 不带编号 → 落进「损坏可跳过」分支，保留失败文件后**整体
  仍报成功**（假成功）；② 到齐判断只查同一目录。现 `extract.py` 新增
  `is_split_gap_error()`（`"Missing volume"` 本身即判缺卷），缺卷时**整体判失败**并保留
  锚点分卷（`keep_output_dir`，失败回退不再清掉分卷，且不再把已就位的分卷误改名为
  `_failed`）；`monitors.py` 新增跨目录归拢：在监听范围（监听根 + 输出目录）内按系列名
  找回兄弟分卷、搬到锚点旁重试，等待期间不重复解压（`_split_pending` + 10s 节流复查），
  凑齐即恢复并回收已消费的源文件；超时（30 分钟）放弃且**分卷与源文件都保留**，可手动处理。

## [1.0.3] - 2026-09-12

### 新增

- **实验性功能开关（默认关闭）**：`设置 → 常规 → 「开启实验性功能」`。开启后，
  程序会以**只读**方式探测百度网盘客户端的本地任务库
  （`…\users\*\BaiduYunGuanjia.db`），并在启动时向运行日志输出「下载批次 /
  分卷组」汇总，用于验证按批次还原目录结构与分卷配对。安全约束：只读打开
  （`mode=ro`）+ 短连接（打开→查询→立即关闭）+ 本端 `busy_timeout` + 异常全部
  回退；不写库、不改 journal_mode、不 VACUUM、不持长事务，不影响正在运行的
  网盘客户端；且**绝不接触**运行中的 WAL 库 `BaiduYunCacheFileV0.db`。
- **实验性：百度网盘下载目录识别**：主界面新增「网盘下载目录」按钮（需先开启
  实验性功能）——只读任务库的历史 `local_path` 推断下载根目录（如 `D:\下载`）
  并一键加入监听路径；已在监听中则提示。
- **实验性：活动下载任务轮询**：后台低频（5s）只读 `download_file`，下载开始/结束
  时在运行日志输出活动任务清单（目标 `local_path`、大小），用于验证"下载即预登记"
  （文件落盘前就掌握批次/结构/分卷）。

### 修复

- **无扩展名压缩包解压后源文件不删、残留 `*_extracted` 中间目录**：当压缩包
  没有扩展名（如 `D:\下载\2022`）且其内层顶层文件夹同名（`2022`）时，提升逻辑
  的目标恰好是源文件本身；`_dirs_conflict` 把「目标是文件」误判为无冲突，进而
  尝试把文件夹「合并」进一个文件路径而抛异常，异常被后处理静默吞掉，导致
  **源文件与输出目录都没被回收**。现：合并前先确认目标是目录；若占位的正是本次
  要回收的源文件/其分卷，则先回收让出位置，提升后文件夹用回原名（不再退化成
  `名称(1)`），且删除回调只触发一次（回收/永久删除合并上报）。
- **设置页首次打开被压扁/文字被裁**：设置窗口初始尺寸写死 `640×520`，
  加了「网址信任」第 4 个单选项等之后，长页高度超出，导致首次打开控件被压缩、
  文字看不清，要拖动窗口才撑开。现改为按内容自适应初始尺寸，并把最小高度抬到
  内容下限（`minimumSizeHint`），长页首屏即完整显示。
- **长选项文案过长**：解压/网址信任/二维码与剪贴板/通知/常规/密码本等处描述过长的
  选项文案一律缩短，原详细说明移入**悬停提示**（与「临时密码」两项一致），
  避免低分辨率或默认宽度下文字被截断。

## [1.0.2] - 2026-09-11

### 新增

- **二维码内容分类处理**：解码出的文本按内容类型区分处理（纯扫描二维码
  与「复制链接→识别二维码」两条路径统一复用同一套逻辑）
  - 无链接的普通内容 / 单个二维码出现多个链接 → 写回剪贴板；`code` 设置下
    内容含提取码则只抬升提取码
  - 纯链接 → 信任判定后打开浏览器，按设置做剪贴板联动（含提取码抬升）
  - 链接夹杂其他内容 → 截取链接打开（走黑白名单，阻止时内容仍写剪贴板）
    + 按设置写剪贴板：`code` 且文本内含提取码时**抬升该提取码**
    （如「…链接 提取码：Zdjn」→ 剪贴板只留 `Zdjn`），否则写回全部内容
- **临时密码自动清理**：临时密码除「本次开机内有效」外，再叠加**有效期**
  （默认 24 小时）与**保留条数上限**（默认 200 条），超时/超量自动淘汰；
  两项均可在设置里自行调整。修复 Windows「快速启动」下每天关机不重置开机
  计时、导致临时密码长期堆积的问题。
- **临时密码捕获过滤（「设置 → 二维码与剪贴板 → 临时密码」）**：两级开关——
  - 「网址排除」（父，宽松，默认开）：带 :// 的网址不记为临时密码
  - 「智能过滤」（子，更严格，默认开；缩进、父关则禁用）：在网址排除基础上，
    再排除多行文本、文件路径/UNC、带常见扩展名的文件名、含句读标点的句子
  - 父开关关闭 → **照单全收**（连网址也收）
  - 有效期 / 保留上限同处该分组
- **密码本窗口**：长期密码区与临时密码区改为可拖动分隔条，可自行调节两区高度。
- **通知开关补全（「设置 → 通知」）**：新增 3 个**托盘提示**独立开关——「已最小化
  到托盘」「程序已在运行，已打开主界面」「有新的网址等待确认」。此前这三类托盘
  气泡只受通知总开关控制，现可各自单独关闭（总开关关闭时一并禁用）。
- **网址信任「无操作」策略（「设置 → 网址信任」）**：遇到未信任的新域名时新增
  「无操作」选项并**设为默认**——命中的新公网域名不打开、不询问、也不记录，
  静默跳过（适合只想手动白名单放行的用户）。

### 修复

- **「自动信任并打开 / 自动拒绝」不写名单**：`decide_host` 在 `auto_whitelist` /
  `auto_blacklist` 下只返回放行/拒绝，从不把域名写入白名单/黑名单，导致选「自动
  信任并打开」后白名单始终为空（同一域名每次都被当成新域名）。现命中 auto 策略
  时把新公网域名持久化进对应名单（弹窗点「信任 / 永久拒绝」的路径本来就正确）。
- **二维码文本乱码**：二维码解码子进程（`qr_worker`）的 stdout 在管道下默认
  用系统编码（中文 Windows 为 GBK）输出，父进程却按 UTF-8 解码，导致二维码里的
  中文（含「提取码」字样）变成乱码，只有 URL、提取码等 ASCII 幸存（所以链接仍能
  正常打开）。现强制子进程以 UTF-8 输出，与父进程解码对齐，混合内容里的提取码
  才能被正确识别并按设置抬升。
- **分卷「批次括号」命名**（如外层 `…part01(2).rar` → 中层 `…part01(1).rar`
  → 内层 `…part01.rar`，基础名相同）：修正分卷兄弟判定、首卷识别与嵌套层
  规范化暂存，避免把不同批次的卷误当兄弟而误删下一层源卷，或首卷不入队
  导致嵌套文件被清理丢失。
- **0 字节幽灵文件**：文件占用检测不再用会「创建文件」的 `open(path,"ab")`
  探测（文件已被消费时会原地重建 0 字节空文件）；`is_archive_file` 对不
  存在的文件返回 False。
- **进程内全局状态**：`sys.stdout` 捕获改为在进程入口幂等安装（不再由后台
  线程改进程级全局），并补齐文本流协议、加锁与防重入（避免日志自我喂入
  死锁）；未捕获异常钩子改为「先写 crash.log、再调用原钩子」，不再静默
  吞掉标准回溯。

### 其他

- README 补充「第三方依赖与致谢」：声明 PyQt5 / pywin32 / Pillow / pyzbar /
  numpy / opencv-python / 7-Zip 等依赖及各自许可（代码本体为原创，MIT）

## [1.0.1] - 2026-09-06

### 新增

- **拖放临时解压**：把文件拖入程序主界面即可解压，**无需在监控路径下**。
  - 支持单个或多个文件；解压结果输出到**文件所在目录**（自动建同名文件夹）
  - 只处理拖入的文件；同目录其他文件不处理（除非是它自己的分卷兄弟）
  - 完整智能解压：多层穿透、密码尝试、伪装格式识别
  - 分卷处理：拖入首卷（如 `.001`）自动归拢同目录所有分卷统一解压；
    拖入非首卷（`.002`）提示「请拖入首卷」；伪装分卷名的完整包正常处理
  - 拖放不删除源文件；拖入非压缩包/下载未完成的文件会提示跳过
  - 后台线程执行，不阻塞界面

- **自动更新**（设置 → 常规 → 版本与更新）：
  - 检测到新版本后，「前往下载更新」按钮可点击，执行完整自动更新流程：
    下载新版 → 校验压缩包 → 生成更新脚本 → 结束当前进程 → 备份旧代码 →
    覆盖新代码 → 自动重启
  - 更新过程**不弹窗**，进度显示在设置页文本行
  - 用户数据（config.json / toolbox.db / temp_passwords.json /
    deletion_trail.json / logs / backup）**绝不覆盖**（robocopy 显式排除 +
    代码层白名单双保险）
  - 更新前旧代码自动备份到 `backup\update_before_<时间戳>\`，可回滚
  - 下载失败自动重试 3 次（GitHub 偶发 502/超时，国内网络更常见）

- **版本与更新检查**（设置 → 常规）：
  - 显示当前版本号；「检查更新」按钮**仅在用户手动点击时**才联网查询
    GitHub Releases API（绝不主动拉取）
  - 检测到有新版本时启用「前往下载更新」按钮；已是新版本则提示已是最新
  - 网络失败（如国内无法访问 GitHub）不弹窗，仅在下方显示一行提示
    「无法连接 GitHub，请检查网络后重试」
  - 检查在后台线程执行，不阻塞界面

### 修复

- **大文件伪装格式漏检**：`is_archive_file` 只看扩展名，导致图片/视频头 + 内嵌压缩包
  的伪装文件（如 JPEG 头 + 加密 7z，签名在文件前部而非尾部）被跳过不处理。
  - `is_archive_file` 现在对常见伪装载体（图片/视频/音频/文档扩展名）做深层格式探测
  - 新增前部扫描：大文件（>64MB 跳过全量扫描时）改扫文件前 32MB 找压缩包签名，
    覆盖「媒体头 + 紧随压缩包数据」的伪装结构
  - 实测约 1GB 的 JPEG 头 + 7z 加密伪装文件，修复后自动识别并解压成功

## [1.0.0] - 2026-09-05

### 首个正式版

首个正式版发布。项目从扁平脚本重构为 `autounpacker` 包结构，
并正式命名为 **AutoUnpacker**。

### 核心功能

- **多路径监听**：轮询指定目录（如百度网盘/IDM 下载目录），新压缩包出现即自动解压
- **智能解压**：自动识别真实格式（magic bytes，识别改名后缀迷惑的伪装压缩包）
- **多层穿透**：压缩包内嵌套压缩包自动递归解压到最内层成品
- **密码管理**：
  - 长期密码本（SQLite `toolbox.db`）
  - 临时密码本（本次开机内有效，剪贴板自动捕获，跨程序重启保留）
  - 密码字典（带使用次数统计）
  - 嵌套层自动沿用上一层成功的密码
- **分卷支持**：`.7z.001/.002`、`.part1.rar`、`.z01/.002` 等
  - 自动归拢散落在子目录的分卷兄弟到首卷旁边
  - 首卷按大小判断是否到齐，未到齐自动延迟等待
  - 嵌套分卷缺卷时整体判失败待重试（不把半成品当成品）
- **下载保护**：文件被占用（IDM 多线程合并/百度网盘写入中）自动 defer 等待
- **剪贴板监控**：二维码识别（子进程隔离）、短文本临时密码捕获、提取码回写
- **网址信任门卫**：二维码/剪贴板 URL 自动访问与打开前的信任判定
  （用户黑白名单 + 内置私网/回环/链路本地拦截，防 SSRF）
- **删除回溯**：解压完成后源文件移入回收站（可一键还原），全程可追溯
- **7-Zip 管理**：版本检测、隔离版安装（`%APPDATA%\AutoUnpacker\7z`）、升级引导
- **系统集成**：全局快捷键唤起、系统托盘、单实例检测、`--autostart` 后台启动

### 修复

- **Qt 平台插件找不到（venv 闪退）**：启动时自动定位并注入
  `QT_QPA_PLATFORM_PLUGIN_PATH`，venv 部署不再闪退
- **venv 下 pythonw 启动不稳定**：修复 Qt 插件路径解析导致窗口不出现/启动极慢
- **单实例检测静默退出**：被拦截时写日志提示，新增 `--force` 强制新开
  （清理僵尸实例）
- **7z 输出中文乱码**：7z 输出按 GBK 优先解码，修复 "正在使用此文件" 等
  错误串匹配失效导致的重试逻辑失效
- **嵌套分卷错误吞掉**：分卷缺卷报 "Unexpected end of archive" 时整体判失败，
  不再误报成功
- **密码错取**：嵌套层机械按层序取密码改为优先沿用上一层成功密码

### 性能

- **启动加速**：cv2/numpy/PIL/win32clipboard 惰性导入（只在用到时加载），
  QR 解码子进程化，主进程启动不再加载重依赖

### 迁移与兼容

- 配置向后兼容：新增配置键自动用默认值补齐，旧版本配置升级不崩
- 旧版扁平结构（`smart_extract.py` 等）自动迁移到包结构
- 数据格式（config/toolbox.db/temp_passwords/deletion_trail）与旧版完全兼容
- 配置/临时密码原子写入（临时文件 + `os.replace`），崩溃不留半截 JSON
- 配置文件损坏时自动备份为 `.corrupt` 再回退默认，不静默丢失用户配置

### 安全性

- 敏感数据（config.json、toolbox.db、temp_passwords.json、deletion_trail.json、
  logs/、backup/）全部列入 `.gitignore`，开源推送零泄漏
- 网址访问内置私网/回环地址拦截（默认开启），防 SSRF
- 密码经 7-Zip stdin 传输（7-Zip ≥ 18.00），避免命令行参数被任务管理器窥探
- 原生库（cv2/pyzbar/PIL）在独立子进程运行，崩溃不拖垮主程序

### 其他

- 项目正式命名 **AutoUnpacker**（原「智能工具箱」）
- 目录结构重构：`main.py`（薄入口）+ `autounpacker/` 包
- 新增 README.md、本 CHANGELOG.md