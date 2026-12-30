# Phigros Autoplay

Phigros Autoplay 是一款用于音游节奏研究、谱面分析及触控规划的非官方工具，提供 Android 独立运行版以及 Windows ADB 控制版。

使用本工具可以研究难段、检查触控轨迹、验证设备问题。请勿将程序完成的成绩冒充为个人手打成绩。

## 当前版本

| 平台 | 版本 | 环境 | 说明 |
| --- | --- | --- | --- |
| [Android](Android/README.md) | V1.6 | Android 10 及以上（64 位）；Shizuku | 智能规划、在线和本地谱面、诊断预览、倍速与触点显示 |
| [Windows](Windows/README.md) | V1.6 | Windows、Python 3.10+、ADB、scrcpy-server | 智能规划、在线选谱自动刷新、诊断预览、镜像模式、触控自检 |

两个平台均为 V1.6。Android 以 Miuix Compose 组件重做界面；Windows 保留 Python/Tk 原生行为，采用相同的中性深色、分组布局和圆角控件。规划、缓存和播放实现不变。

## Android

安装 Shizuku 并启动服务，按应用提示授予权限。支持官谱 JSON、RPE JSON、PEC 和 PEZ 文件；可以导入本地谱面或使用在线选谱。内置规划诊断可研究判定线、音符和触点轨迹。

构建：安装 JDK 21、Android SDK Platform 35 和 Build-Tools；在 Android Studio 打开 `Android/`，或进入该目录执行：

```bat
gradlew.bat :app:assembleDebug
```

Linux/macOS 使用 `./gradlew :app:assembleDebug`。调试 APK 路径为 `Android/app/build/outputs/apk/debug/app-debug.apk`。包名为 `app.phigrosautoplay.android`。调试签名与此前发布版签名不同，通常不能覆盖安装正式版。

## Windows

安装 Python（含 Tcl/Tk）及 [Android SDK Platform-Tools](https://developer.android.com/tools/releases/platform-tools)，将 ADB 加入 PATH。下载官方 [scrcpy-server v3.3.4](https://github.com/Genymobile/scrcpy/releases/tag/v3.3.4)，将文件 `scrcpy-server-v3.3.4` 放入 `Windows/`。双击 `首次准备.bat` 自动创建环境和安装依赖，或在命令提示符运行：

```bat
cd Windows
py -3 -m venv venv
venv\Scripts\python.exe -m pip install -r requirements.txt
```

连接手机并确认 `adb devices` 显示 `device`，再双击 `运行.bat`。详见 [Windows 使用说明](Windows/README.md)。

## 离线测试

在仓库根目录执行 `python tests/smoke.py`（Python 3.10+）。测试使用独立生成的四键谱面，覆盖两版规划器、镜像轨迹、两版诊断和触控自检计划、Windows 在线目录刷新与缓存回退。无需手机或任何游戏文件。此测试不代替完整构建、设备测试和实际判定验证。

## 开源协议与致谢

本项目的新增和修改部分及其整体发行采用 **GPL-3.0-only**（[GPL 第 3 版](LICENSE)）。上游原有代码仍遵循原许可证，保留其版权及许可声明，详见 [第三方许可与致谢](THIRD_PARTY_NOTICES.md)。

- 项目维护：XYUniverse
- 原作者：昕辰丶（[Phigros Autoplay Script](https://github.com/ClankySun10936/Phigros-Autoplay-Script)）
- 上游：kvarenzn（[Phisap](https://github.com/kvarenzn/phisap)）
- 开发协作：ChatGPT

本项目与 Pigeon Games 无官方关联。本仓库不分发游戏本体、官方曲绘、音频、谱面数据或应用发布签名私钥。请遵循相关游戏和内容提供者的使用条款。

## English

An unofficial Android and Windows tool for rhythm study, touch planning and diagnostics. Android V1.6 runs on-device using Shizuku; Windows V1.6 uses ADB and scrcpy-server. Both refresh the online catalog on opening; platform-specific playback implementations are preserved. See the platform READMEs for build and usage instructions. Project modifications are distributed under GPL-3.0-only; upstream notices and separate third-party licenses are preserved. Do not represent automated scores as manually achieved scores.
