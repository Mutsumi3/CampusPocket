[app]

# ---- 应用基本信息 ----
title = CampusPocket
package.name = CampusPocket
package.domain = com.campus
version = 1.0.0

# ---- 入口文件：main.py 里调用 CampusPocketApp().run() ----
source.dir = .
source.include_exts = py,kv,json,ttf,otf,png,jpg
source.exclude_exts = spec
# 只打包必要的源码与资源，排除虚拟环境、IDE、缓存等无关目录
source.exclude_dirs = .venv, .idea, __pycache__, output, build, .git
# 明确把内置中文字体目录打进包里
source.include_dirs = assets

# ---- 依赖：Python 3 + Kivy ----
# 使用 Python 3.10.14 + Kivy 2.3.0 + Cython 0.29.37 稳定组合。
# 注意：python3 与 hostpython3 的版本必须完全一致，否则 python-for-android 会报错
# "python3 should have same version as hostpython3"，在下载 hostpython3 阶段就中断。
# 真正的打包失败根因是 pip 被升到 26.x 与旧版 p4a 不兼容，已在 workflow 里
# 用 PIP_CONSTRAINT 把 pip 锁到 24.0 解决（与 Python 版本无关）。
requirements = python3==3.10.14,hostpython3==3.10.14,kivy==2.3.0

# ---- 竖屏（手机记账 App）----
orientation = portrait
fullscreen = 1
android.permissions = INTERNET
android.accept_sdk_license = True

# ---- 图标（可选：放一张 512x512 的 png 到 assets/icon.png 即可启用）----
# icon.filename = assets/icon.png

# ---- 锁定编译工具链版本 ----
# buildozer 默认会选最新的 NDK r28c，python-for-android 对它的支持不完整，
# 容易在编译到一半时失败。NDK 25c + API 31 是经过大量验证的稳定组合。
android.ndk = 25c
android.api = 31
log_level = 2

[buildozer]
log_level = 2
warn_on_root = 1
