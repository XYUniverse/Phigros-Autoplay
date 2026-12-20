"""
基于 scrcpy-server 的触摸注入控制器（适配 scrcpy-server v3.x）。

为什么要 v3.x：v1.22 依赖的 SurfaceControl.createDisplay 在 Android 14+ 已被系统移除，
在 Android 14/15 的手机上 server 会直接崩溃（表现为 WinError 10053）。

- 连接前检查 adb / 设备
- 自动选用目录里版本号最高的 scrcpy-server-v*
- 关闭音频；视频流只读取并丢弃（server 需要有人消费视频流）
- 持续读取 server 输出，崩溃时给出原因
- 提供 close() / 上下文管理器，保证资源释放
"""

from __future__ import annotations

import os
import re
import secrets
import socket
import struct
import subprocess
import threading
import time
from collections import deque
from typing import Optional


def _run_adb(args: list[str], timeout: float = 15, check: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run(
        ['adb', *args],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=check,
        encoding='utf-8',
        errors='replace',
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
    )


def list_devices() -> list[str]:
    """返回已授权的设备序列号列表。"""
    try:
        r = _run_adb(['devices'], timeout=8)
    except FileNotFoundError:
        raise RuntimeError('找不到 adb：请确认 Android Platform Tools 已安装，并把 adb 加入 PATH')
    except subprocess.TimeoutExpired:
        raise RuntimeError('adb devices 超时，请检查 adb 是否卡死（可试 adb kill-server）')

    if r.returncode != 0:
        raise RuntimeError(f'adb devices 失败：{r.stderr.strip() or r.stdout.strip()}')
    devices = []
    for line in r.stdout.splitlines()[1:]:
        line = line.strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) >= 2 and parts[1] == 'device':
            devices.append(parts[0])
    return devices


class DeviceController:
    def __init__(
        self,
        port: int = 0,
        push_server: bool = True,
        server_dir: str = '.',
        serial: Optional[str] = None,
        max_size: int = 1280,
        max_fps: int = 15,
        bit_rate: int = 1_000_000,
        connect_timeout: float = 15.0,
    ):
        self.video_socket: Optional[socket.socket] = None
        self.control_socket: Optional[socket.socket] = None
        self.server_process: Optional[subprocess.Popen] = None
        self.garbage_collector: Optional[threading.Thread] = None
        self.control_collector: Optional[threading.Thread] = None
        self.device_size: tuple[int, int] = (0, 0)
        self.collector_running = False
        self._serial = serial
        self._reverse = None
        self._disconnected = threading.Event()
        self._closed = False
        self.server_log: deque[str] = deque(maxlen=40)  # server 最近输出，用于排查崩溃
        self._log_thread: Optional[threading.Thread] = None

        try:
            self._connect(port, push_server, server_dir, serial, max_size, max_fps, bit_rate,
                          connect_timeout)
        except Exception:
            self.close()
            raise

    @property
    def serial(self) -> str:
        return self._serial

    @property
    def connected(self) -> bool:
        return (not self._closed and not self._disconnected.is_set()
                and self.server_process is not None and self.server_process.poll() is None)

    def _connect(self, port, push_server, server_dir, serial, max_size, max_fps, bit_rate,
                 connect_timeout):
        # 1) 检查设备
        devices = list_devices()
        if not devices:
            raise RuntimeError(
                '没有检测到已授权的 Android 设备。\n'
                '请确认：\n'
                '  1. USB 调试已打开并点了「允许」\n'
                '  2. 执行 adb devices 能看到 device（不是 unauthorized）\n'
                '  3. 无线调试可用 adb connect IP:端口'
            )
        if serial is None:
            if len(devices) > 1:
                # 多设备时默认用第一个，并打印提示
                print(f'[scrcpy] 检测到多台设备 {devices}，默认使用 {devices[0]}')
            self._serial = devices[0]
        elif serial not in devices:
            raise RuntimeError(f'指定设备 {serial} 不在线，当前设备：{devices}')

        # 2) 定位 server jar（取版本号最高的）
        server_name, server_version = self._find_server(server_dir)
        server_file = os.path.join(server_dir, server_name)

        adb_prefix = ['-s', self._serial]
        scid = f'{secrets.randbits(31):08x}'
        socket_name = f'localabstract:scrcpy_{scid}'
        remote_server = '/data/local/tmp/phigros-autoplay-scrcpy.jar'

        # 3) push server
        if push_server:
            r = _run_adb([*adb_prefix, 'push', server_file, remote_server], timeout=30)
            if r.returncode != 0:
                raise RuntimeError(f'adb push scrcpy-server 失败：{r.stderr.strip() or r.stdout.strip()}')

        # 每次连接只清理自己的反向隧道，允许 scrcpy 的镜像窗口同时运行。
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            listener.bind(('127.0.0.1', port))
            listener.listen(2)
            listener.settimeout(connect_timeout)
            local_port = listener.getsockname()[1]
            r = _run_adb([*adb_prefix, 'reverse', '--no-rebind', socket_name, f'tcp:{local_port}'],
                         timeout=8)
            if r.returncode != 0:
                raise RuntimeError(f'adb reverse 失败：{r.stderr.strip() or r.stdout.strip()}')
            self._reverse = socket_name

            cmd = [
                'adb', *adb_prefix, 'shell',
                f'CLASSPATH={remote_server}', 'app_process', '/',
                'com.genymobile.scrcpy.Server', server_version,
                f'scid={scid}', 'log_level=info', 'audio=false', 'video=true', 'control=true',
                'tunnel_forward=false', f'video_bit_rate={bit_rate}',
                f'max_size={max_size}', f'max_fps={max_fps}', 'clipboard_autosync=false',
            ]
            self.server_process = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
            )
            self._log_thread = threading.Thread(target=self._drain_server_output,
                                                name='scrcpy-log', daemon=True)
            self._log_thread.start()
            try:
                self.video_socket, _ = listener.accept()
                self.control_socket, _ = listener.accept()
            except socket.timeout as exc:
                detail = self.server_output() or '无'
                raise RuntimeError(f'等待 scrcpy-server 连接超时。设备日志：{detail}') from exc
        self._remove_reverse()

        for s in (self.video_socket, self.control_socket):
            s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            s.settimeout(2.0)  # 让收集线程能周期性检查 flag

        # 7) 读元数据（v3.x：64 字节设备名 + 视频头 codec_id(4) + 宽(4) + 高(4)）
        try:
            _device_name = self._recv_exact(self.video_socket, 64)
            codec_id, width, height = struct.unpack('!III', self._recv_exact(self.video_socket, 12))
            if codec_id == 0 or width == 0 or height == 0:
                raise RuntimeError(f'server 没能启动视频编码（codec={codec_id}, {width}x{height}）')
            self.device_size = (width, height)
            print(f'[scrcpy] 已连接 {self._serial}  分辨率 {width}x{height}  server={server_version}')
        except (OSError, struct.error, RuntimeError) as e:
            time.sleep(0.3)
            diag = self.diagnose()
            raise RuntimeError(f'读取设备信息失败：{e}\n{diag}') from e

        # 8) 启动垃圾收集线程（必须消费视频流，否则 server 会堵死/崩溃）
        self.collector_running = True
        self.garbage_collector = threading.Thread(target=self._video_collector, name='scrcpy-video', daemon=True)
        self.control_collector = threading.Thread(target=self._ctrl_collector, name='scrcpy-ctrl', daemon=True)
        self.garbage_collector.start()
        self.control_collector.start()

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _find_server(server_dir: str) -> tuple[str, str]:
        found = []
        for name in os.listdir(server_dir):
            m = re.fullmatch(r'scrcpy-server-v(\d+(?:\.\d+)*)', name)
            if m:
                found.append((tuple(int(x) for x in m.group(1).split('.')), name, m.group(1)))
        if not found:
            raise RuntimeError(f'在 {server_dir!r} 下找不到 scrcpy-server-v* 文件')
        _, name, version = max(found)
        if int(version.split('.')[0]) != 3:
            raise RuntimeError(
                f'当前为 {name}，需要与 Windows 客户端兼容的 3.x 版本。\n'
                '请从 https://github.com/Genymobile/scrcpy/releases 下载 scrcpy-server-v3.x.y，'
                '放进程序目录（不要改文件名），并删除旧的 scrcpy-server-v1.22'
            )
        return name, version

    def _recv_exact(self, sock: socket.socket, n: int) -> bytes:
        """读满 n 字节。已读到部分数据时遇到超时不能丢弃，否则流会错位。"""
        buf = bytearray()
        deadline = time.monotonic() + 8
        while len(buf) < n:
            try:
                chunk = sock.recv(n - len(buf))
            except socket.timeout:
                if not buf:
                    raise  # 一个字节都没读到：交给调用方决定是否继续等
                if self._closed or time.monotonic() >= deadline:
                    raise
                continue
            if not chunk:
                raise OSError('socket closed while receiving')
            buf.extend(chunk)
        return bytes(buf)

    def _drain_server_output(self):
        proc = self.server_process
        try:
            for raw in iter(proc.stdout.readline, b''):
                line = raw.decode(errors='replace').rstrip()
                if line:
                    self.server_log.append(line)
                    print(f'[scrcpy-server] {line}')
        except Exception:
            pass

    def server_output(self) -> str:
        return '\n'.join(self.server_log)

    def diagnose(self) -> str:
        """连接异常时的诊断信息：server 是否还活着、最后输出了什么"""
        code = self.server_process.poll() if self.server_process else None
        state = 'server 仍在运行' if code is None else f'server 已退出（退出码 {code}）'
        out = self.server_output()
        return f'{state}\nserver 输出：\n{out or "(无)"}'

    def _kill_server(self):
        if self.server_process and self.server_process.poll() is None:
            try:
                self.server_process.terminate()
                self.server_process.wait(timeout=2)
            except Exception:
                try:
                    self.server_process.kill()
                except Exception:
                    pass

    def _video_collector(self):
        """丢弃视频帧。使用 scrcpy 3.x 的帧头（8 字节时间戳和 4 字节长度）。"""
        sock = self.video_socket
        reason = ''
        while self.collector_running and sock:
            try:
                header = self._recv_exact(sock, 12)
                _, size = struct.unpack('!QI', header)
                if size <= 0 or size > 16 * 1024 * 1024:
                    reason = f'视频流数据异常（size={size}），协议可能不匹配'
                    break
                remaining = size
                while remaining > 0 and self.collector_running:
                    try:
                        chunk = sock.recv(min(remaining, 65536))
                    except socket.timeout:
                        continue
                    if not chunk:
                        reason = 'server 关闭了视频连接'
                        remaining = 0
                        break
                    remaining -= len(chunk)
                if reason:
                    break
            except socket.timeout:
                continue
            except OSError as e:
                reason = f'视频连接中断：{e}'
                break
        if reason and self.collector_running:
            print(f'[scrcpy] {reason}\n{self.diagnose()}')
            self._disconnected.set()
            self.collector_running = False

    def _ctrl_collector(self):
        """丢弃设备→电脑的控制消息（剪贴板等）；只需读走，不必解析。"""
        sock = self.control_socket
        while self.collector_running and sock:
            try:
                if not sock.recv(4096):
                    break
            except socket.timeout:
                continue
            except OSError:
                break

        self._disconnected.set()

    # ------------------------------------------------------------------ touch
    def touch(
        self,
        x: int,
        y: int,
        action: int,
        pressure: int = 0xFFFF,
        pointer_id: int = 0xFFFFFFFFFFFFFFFF,
    ):
        """
        发送触摸事件（scrcpy v3.x 协议，共 32 字节）：
          type(1)=2, action(1), pointer_id(8), x(4), y(4), w(2), h(2), pressure(2), action_button(4), buttons(4)
        action: 0=DOWN 1=UP 2=MOVE
        """
        if self._closed or not self.control_socket:
            return
        w, h = self.device_size
        x = max(0, min(int(x), w - 1))
        y = max(0, min(int(y), h - 1))
        pressure = 0 if action == 1 else max(0, min(int(pressure), 0xFFFF))
        try:
            self.control_socket.sendall(
                struct.pack('!bbQiiHHHII', 2, action, pointer_id & 0xFFFFFFFFFFFFFFFF, x, y, w, h, pressure, 0, 0)
            )
        except OSError as e:
            time.sleep(0.2)  # 给 server 输出崩溃日志的时间
            raise RuntimeError(
                f'发送触摸事件失败，与手机上的 scrcpy-server 的连接已断开：{e}\n{self.diagnose()}'
            ) from e

    def touch_down(self, x: int, y: int, pressure: int = 0xFFFF, pointer_id: int = 0xFFFFFFFFFFFFFFFF):
        self.touch(x, y, 0, pressure, pointer_id)

    def touch_move(self, x: int, y: int, pressure: int = 0xFFFF, pointer_id: int = 0xFFFFFFFFFFFFFFFF):
        self.touch(x, y, 2, pressure, pointer_id)

    def touch_up(self, x: int, y: int, pressure: int = 0xFFFF, pointer_id: int = 0xFFFFFFFFFFFFFFFF):
        self.touch(x, y, 1, pressure, pointer_id)

    def tap(self, x: int, y: int, pointer_id: int = 0xFFFFFFFFFFFFFFFF, pressure: int = 0xFFFF):
        self.touch_down(x, y, pressure, pointer_id)
        time.sleep(0.02)
        self.touch_up(x, y, pressure, pointer_id)

    # ------------------------------------------------------------------ lifecycle
    def close(self):
        if self._closed:
            return
        self._closed = True
        self.collector_running = False

        for sock in (self.video_socket, self.control_socket):
            if sock:
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                try:
                    sock.close()
                except OSError:
                    pass
        self.video_socket = None
        self.control_socket = None

        for t in (self.garbage_collector, self.control_collector):
            if t and t.is_alive():
                t.join(timeout=1.5)

        self._kill_server()

        self._remove_reverse()

    def _remove_reverse(self):
        if self._reverse is not None:
            try:
                result = _run_adb(['-s', self._serial, 'reverse', '--remove', self._reverse],
                                  timeout=3)
                if result.returncode == 0:
                    self._reverse = None
            except (OSError, subprocess.TimeoutExpired):
                pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass


if __name__ == '__main__':
    with DeviceController() as ctl:
        print('device_size =', ctl.device_size)
        for i in range(3):
            print(f'tap #{i}')
            ctl.tap(ctl.device_size[0] // 2, ctl.device_size[1] // 2, pointer_id=i)
            time.sleep(0.5)
