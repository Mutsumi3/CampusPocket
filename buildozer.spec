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
# BIND_NOTIFICATION_LISTENER_SERVICE：通知监听服务必须声明的权限
android.permissions = INTERNET, BIND_NOTIFICATION_LISTENER_SERVICE
android.accept_sdk_license = True

# ---- 支付通知自动记账：Java 服务 + manifest 声明 ----
# 把自定义 Java 类打进 APK（详见 android_src/）
android.add_src = android_src
# 通知监听服务必须作为 <application> 的子元素声明：
#   <service> 属于子元素，必须用 p4a 的 --extra-manifest-application-xml 注入。
# 之前误用 android.extra_manifest_application_arguments（它只能往 <application>
# 开始标签加“属性”），把整段 <service> 塞进属性区生成了畸形 XML，导致 Gradle
# 的 processDebugMainManifest 报 “Error parsing AndroidManifest.xml” 而失败。
# buildozer 1.5.0 没有专门封装该参数，用通用的 p4a.extra_args 透传：
# 外层单引号、内部双引号，shlex 拆分后能完整保留为单个参数；
# p4a 用 parse_known_args，其它子命令会安全忽略它，只有 apk 构建会消费。
p4a.extra_args = --extra-manifest-application-xml='<service android:name="com.campus.campuspocket.NotificationListener" android:label="CampusPocket" android:permission="android.permission.BIND_NOTIFICATION_LISTENER_SERVICE" android:exported="true"><intent-filter><action android:name="android.service.notification.NotificationListenerService" /></intent-filter></service>'

# ---- 应用图标：assets/icon.png（512x512，鱼骨图案）----
icon.filename = assets/icon.png

# ---- 锁定编译工具链版本 ----
# buildozer 默认会选最新的 NDK r28c，python-for-android 对它的支持不完整，
# 容易在编译到一半时失败。NDK 25c + API 31 是经过大量验证的稳定组合。
android.ndk = 25c
android.api = 31
log_level = 2

[buildozer]
log_level = 2
warn_on_root = 1
