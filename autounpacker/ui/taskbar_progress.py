# -*- coding: utf-8 -*-
"""Windows 任务栏按钮进度条（下载软件那种盖在任务栏图标上的进度）。

对应 Win32 `ITaskbarList3::SetProgressState / SetProgressValue`；PyQt5 的
`QtWinExtras.QWinTaskbarButton` 就是它的薄封装（Qt 5.15 自带，无新依赖）。

行为约定：
- `set(window, ratio)`：ratio 为 0..1 浮点 → 绿色进度条 + 百分比；
  ratio=None → 不确定进度（忙碌，任务栏按钮上是一条来回滚动的进度）；
  window=None（主窗/小窗都藏在托盘里）→ 只记状态，等窗口重新可见再补上。
- `clear()`：移除所有窗口上的进度。
- `reapply(window)`：窗口刚显示时调用，把「上次 set 的状态」补到这个窗口上
  （解压中把主窗藏到托盘再唤出来、或在主窗/精简小窗之间切换时进度不丢）。
- QtWinExtras 不可用（非 Windows / 缺模块 / 句柄还没建好）时全部静默 no-op，
  绝不影响解压主流程。
"""
_UNSET = object()      # 没有待办状态（clear 之后）
_INDETERMINATE = None  # set(window, None) 的「忙碌」


class TaskbarProgress:
    """每个顶层窗口一个 QWinTaskbarButton；记住最近一次状态用于窗口重新显示时补上。"""

    def __init__(self):
        # id(window) -> (window, QWinTaskbarButton)
        #   存 window 强引用防 id 复用；窗口销毁后由 Qt 父子关系收掉，条目留着无妨
        #   （同一 id 再来时校验 is 身份，不是同一个就重建）。
        self._buttons = {}
        self._pending = _UNSET
        self._failed = False      # QtWinExtras 导入失败一次就不再重试

    # ------------------------------------------------------------------ 内部
    def _progress_for(self, window):
        """取/建 window 对应的进度对象；不可用返回 None。"""
        if window is None or self._failed:
            return None
        try:
            entry = self._buttons.get(id(window))
            if entry is not None and entry[0] is window:
                return entry[1].progress()
            from PyQt5.QtWinExtras import QWinTaskbarButton
            try:
                handle = window.windowHandle()
                if handle is None:
                    window.winId()      # 原生窗口还没建：强制建出来再取
                    handle = window.windowHandle()
                if handle is None:
                    return None
            except Exception:
                return None
            btn = QWinTaskbarButton(window)
            btn.setWindow(handle)
            self._buttons[id(window)] = (window, btn)
            return btn.progress()
        except ImportError:
            self._failed = True
            return None
        except Exception:
            return None

    @staticmethod
    def _apply(prog, state):
        """把状态写到 QWinTaskbarProgress。绝不抛。"""
        try:
            if state is _UNSET:
                prog.hide()
            elif state is _INDETERMINATE:
                prog.setRange(0, 0)     # 0..0 = 不确定进度（TBPF_INDETERMINATE）
                prog.show()
            else:
                try:
                    pct = max(0, min(100, int(round(float(state) * 100))))
                except Exception:
                    pct = 0
                prog.setRange(0, 100)
                prog.setValue(pct)
                prog.show()
        except Exception:
            pass

    # ------------------------------------------------------------------ 对外
    def set(self, window, ratio):
        """显示/更新进度。ratio：0..1，或 None=不确定（忙碌）；window=None 只记状态。"""
        self._pending = _INDETERMINATE if ratio is None else ratio
        prog = self._progress_for(window)
        if prog is not None:
            self._apply(prog, self._pending)

    def clear(self):
        """移除进度（所有已挂过的窗口）。"""
        self._pending = _UNSET
        for window, btn in list(self._buttons.values()):
            try:
                self._apply(btn.progress(), _UNSET)
            except Exception:
                pass

    def reapply(self, window):
        """窗口刚显示：把最近一次状态补到这个窗口上（没有待办状态就什么都不做）。"""
        if self._pending is _UNSET:
            return
        prog = self._progress_for(window)
        if prog is not None:
            self._apply(prog, self._pending)

    def pending(self):
        """当前状态（测试用）：_UNSET / None / 浮点。"""
        return self._pending
