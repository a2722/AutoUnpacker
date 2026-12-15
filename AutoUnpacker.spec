# -*- mode: python ; coding: utf-8 -*-
"""AutoUnpacker 的 PyInstaller 打包配置（onedir，不是 onefile）。

为什么必须 onedir：
- 数据目录 `paths.DATA_DIR` 在冻结态取「exe 所在目录（可写时），否则 %APPDATA%\\AutoUnpacker」。
  onefile 会把程序解到 %TEMP%\\_MEIxxxx 且**退出即删** —— 配置 / 密码本 / 日志 / 缓存会每次丢失；
- 主程序用子进程跑 workers（qr_worker / clipboard_worker），onefile 每次都要重新解包，
  启动更慢、更容易被安全软件盯上；
- onedir 启动更快、体积可控，用户把整个文件夹拷走即用（绿色版），也便于以后做增量更新。

产物：dist\\AutoUnpacker\\AutoUnpacker.exe  +  dist\\AutoUnpacker\\_internal\\

用法：python tools\\build_exe.py（会先生成图标与版本信息，再调本文件）
"""
import os
from pathlib import Path

ROOT = Path(SPECPATH)
ASSETS = ROOT / "build_assets"

# 运行时被 import 但静态分析看不到的模块
hiddenimports = [
    "autounpacker.qr_decode",
    "autounpacker.workers",
    "autounpacker.workers.qr_worker",
    "autounpacker.workers.clipboard_worker",
    "autounpacker.workers.zip_worker",
    "PIL",
    "PIL.Image",
    "PIL.ImageFile",
    "PIL.PngImagePlugin",
    "cv2",
    "pyzbar",
    "pyzbar.pyzbar",
    "pyzbar.wrapper",
    "win32clipboard",
    "win32event",
    "win32api",
    "winerror",
    "pythoncom",
    "pywintypes",
    # 任务栏按钮进度条（ITaskbarList3 的 Qt 封装）。运行时在函数里惰性 import，
    # 静态分析看不到：不写进这里打包后会静默退化成「没有任务栏进度」。
    "PyQt5.QtWinExtras",
]

# 仓库根目录就摆着这两颗原生库：pyzbar 靠它解码二维码、libiconv 是它的依赖。
# 目标 "." = 打包根（PyInstaller 6 里就是 _internal\\，与 sys._MEIPASS 一致），
# 正好是 paths.dll_dirs() 在冻结态会加进 DLL 搜索路径的地方。
binaries = [
    (str(ROOT / "libzbar-64.dll"), "."),
    (str(ROOT / "libiconv.dll"), "."),
]

# 运行时数据文件（目标 "." = 打包根，PyInstaller 6 中即 _internal\ = sys._MEIPASS）：
#  - AutoUnpacker-7zip.zip：7-Zip 免安装包（tools\make_7zip_bundle.py 产出），
#    干净机器首次运行可直接离线取用，不再必须联网；
#  - cacert.pem：打包时从本机 ROOT/CA 存储导出的根证书（tools\gen_ca_bundle.py 产出），
#    系统根证书不全时 netca.open_url() 用它重试 HTTPS，避免 "unable to get local issuer"；
#  - autounpacker\assets\：应用图标（onion-arrow.ico 成品多尺寸 + 矢量源 .svg）。
#    冻结态下 inputs.app_icon_path() 会从 sys._MEIPASS\assets\ 取（打进包才能用真图标）。
# 前两个文件都可能尚未生成（干净 checkout / 维护者还没产出）：缺失即跳过，绝不让打包失败。
datas = []
_assets_dir = ROOT / "autounpacker" / "assets"
if _assets_dir.is_dir():
    datas.append((str(_assets_dir), "assets"))
_bundle_zip = ROOT / "dist" / "AutoUnpacker-7zip.zip"
if _bundle_zip.exists():
    datas.append((str(_bundle_zip), "."))
_ca_pem = ASSETS / "cacert.pem"
if _ca_pem.exists():
    datas.append((str(_ca_pem), "."))

# 明确排掉不用的重家伙（Qt 的多媒体/QML 等绝无引用）
excludes = [
    "tkinter",
    "matplotlib",
    "scipy",
    "pandas",
    "IPython",
    "notebook",
    "PyQt5.QtQuick",
    "PyQt5.QtQml",
    "PyQt5.QtMultimedia",
    "PyQt5.QtMultimediaWidgets",
    "PyQt5.QtDesigner",
    "PyQt5.QtSql",
    "PyQt5.QtTest",
    "PyQt5.QtBluetooth",
    "PyQt5.QtNfc",
    "PyQt5.QtPositioning",
]

# UC 网盘通路（实验性）的可选组件：PyQtWebEngine。
#   默认**不打进主包**（+约 100~150MB），主程序检测不到就当「该功能不可用」，
#   其余功能完全不受影响（见 autounpacker/uc/capability.py 的软依赖契约）。
#   需要出「带 UC 通路」的构建时，设环境变量 AU_WITH_WEBENGINE=1 再打包：
#       set AU_WITH_WEBENGINE=1 && pyinstaller AutoUnpacker.spec
#   QtWebEngine 的 QtWebEngineProcess.exe / resources / translations 由
#   PyInstaller 的 PyQt5 hook 自动收集；这里只负责「不排掉」。
_WITH_WEBENGINE = os.environ.get("AU_WITH_WEBENGINE", "").strip() in ("1", "true", "yes", "on")
if _WITH_WEBENGINE:
    hiddenimports += [
        "PyQt5.QtWebEngineWidgets",
        "PyQt5.QtWebEngineCore",
        "PyQt5.QtWebChannel",
        "PyQt5.QtNetwork",
        "PyQt5.QtPrintSupport",
    ]
else:
    excludes += [
        "PyQt5.QtWebEngineWidgets",
        "PyQt5.QtWebEngineCore",
    ]

a = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)

pyz = PYZ(a.pure)

_exe_kw = dict(
    name="AutoUnpacker",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,       # GUI 程序：不要黑框
    disable_windowed_traceback=False,
)
_ico = ASSETS / "AutoUnpacker.ico"
if _ico.exists():
    _exe_kw["icon"] = str(_ico)
_ver = ASSETS / "version_info.txt"
if _ver.exists():
    _exe_kw["version"] = str(_ver)

exe = EXE(pyz, a.scripts, [], exclude_binaries=True, **_exe_kw)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="AutoUnpacker",
)
