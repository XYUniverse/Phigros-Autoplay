# Phigros Autoplay Windows V1.1

Windows 版采用 Android V1.1 的保守与激进规划器，包含相同的噪域回避和镜像触摸轨迹。手机仍通过 ADB 与另行下载的 scrcpy-server 接收触摸。

## 安装与连接

1. 安装带 Tcl/Tk 的 Python 3.10 或更新版本，以及 Android Platform Tools。把包含 `adb.exe` 的目录加入 PATH。
2. 在手机上开启 USB 调试，连接后允许电脑调试。也可先通过无线调试配对，再用 `adb connect IP:端口` 连接。运行 `adb devices` 确认手机状态是 `device`。
3. 从 [scrcpy 官方发布页](https://github.com/Genymobile/scrcpy/releases/tag/v3.3.4) 下载 `scrcpy-server-v3.3.4`（保持原文件名），放到本目录，也就是与 `main.py` 同级。
4. 在项目目录打开命令提示符，运行以下命令。之后可以双击「运行.bat」。

```bat
py -3 -m venv venv
venv\Scripts\python.exe -m pip install -r requirements.txt
```

## 规划与演奏

1. 选择「激进（推荐）」或「保守」，再点「选择谱面 JSON」。根据手机游戏里的设置勾选「镜像模式」，然后点「规划谱面」。换谱面、算法或镜像选项后需要再点一次规划。
2. 打开手机上的横屏 Phigros。在 Windows 主界面点「开始」打开置顶控制窗。等控制窗就绪后，在首个音符抵达判定线时点控制窗的「开始」。
3. 打歌期间可点「切换手动」「切换程序」，或按空格键。手动期间谱面计时继续，切回程序会恢复当前应按住的触点。可在控制窗以 10 ms 为单位微调时序。
4. 按「停止」、手机返回桌面或切换应用时，播放停止并释放程序触点。切回原应用后，可以用同一个控制窗再次开始。关闭控制窗会断开这次 ADB 播放连接。
5. 旧 Windows 版的「延时同步」仍可在设置里选择。使用它时，先暂停游戏。控制窗的「开始」会点手机画面中央恢复游戏，并按设定延时与谱面 offset 同步。

## 设置

- **显示谱面名称**默认开启，名称显示在置顶控制窗。
- **显示触点**默认关闭。开启后，控制窗里的小画布会显示程序正在注入的触点及短按留下的半透明圆点。
- **初始击打者**默认选「程序」。选「手」会保持计时并等待切换到程序。
- **管理规划**可以删除已缓存的计划。镜像和普通规划分开存储，旧版缓存仍可查看和删除。
- **打开触控自检**支持 1–10 个触点。它会在手机的浏览器里打开本机测试页，控制窗就绪后点「开始」。结果显示目标点数和手机浏览器实际收到的并发触点峰值。
- **制作名单**显示应用图标、版本和作者。

项目源于 [Phigros Autoplay Script](https://github.com/ClankySun10936/Phigros-Autoplay-Script) 与 [Phisap](https://github.com/kvarenzn/phisap)。

## 许可证

项目新增与修改部分及整体发行采用 [GPL-3.0-only](../LICENSE)。保留 [原上游 MIT 许可](LICENSE.upstream-MIT)，详见 [第三方许可](../THIRD_PARTY_NOTICES.md)。
