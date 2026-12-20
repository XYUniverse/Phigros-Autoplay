"""通过 scrcpy 播放触摸计划，所有设备 I/O 都在 Tk 主线程之外。"""

from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
from queue import Empty, SimpleQueue
from threading import Event, Thread
from time import perf_counter, sleep
import traceback

from control import DeviceController, list_devices
from foreground import ForegroundMonitor
from planning import ROOT, read_plan
from touch_gate import TouchGate
from touch_test import TouchTestPage


@dataclass(frozen=True)
class PlaybackOptions:
    manual_first: bool = False
    show_markers: bool = False
    resume_delay: float | None = None
    test_count: int = 0


def map_position(point, size):
    width, height = size
    scale = min(width / 1280, height / 720)
    x, y = point
    return (min(width - 1, max(0, round((width - 1280 * scale) / 2 + x * scale))),
            min(height - 1, max(0, round((height - 720 * scale) / 2 + y * scale))))


class PlaybackSession:
    def __init__(self, plan, options):
        self.plan = plan
        self.options = options
        self.messages = SimpleQueue()
        self.commands = SimpleQueue()
        self.stop = Event()
        self.halted = Event()
        self.wake = Event()
        self.preview = ((0, 0), ())
        self.worker = Thread(target=self._run, name='phigros-playback', daemon=True)
        self.worker.start()

    def command(self, name, value=None):
        self.commands.put((name, value))
        self.wake.set()

    def cancel(self):
        self.stop.set()
        self.wake.set()

    def halt(self):
        self.halted.set()
        self.wake.set()

    def _run(self):
        result = '已停止'
        try:
            if isinstance(self.plan, Path):
                self.plan = read_plan(self.plan)
            self.timeline = sorted(self.plan.events.items())
            with ExitStack() as resources:
                options = self.options
                test_page = None
                serial = None
                if options.test_count:
                    devices = list_devices()
                    if not devices:
                        raise RuntimeError('没有找到已授权的手机。请在手机上允许 USB 或无线调试。')
                    serial = devices[0]
                    test_page = resources.enter_context(TouchTestPage(serial, options.test_count))
                    self.messages.put(('ready', False))
                    deadline = perf_counter() + 30
                    while not test_page.visible:
                        if self.stop.wait(0.05):
                            return
                        if perf_counter() >= deadline:
                            raise RuntimeError('触控自检页面未就绪，请确认手机浏览器已打开页面。')
                if self.stop.is_set():
                    return
                controller = resources.enter_context(DeviceController(serial=serial, server_dir=str(ROOT)))
                if not options.test_count and controller.device_size[0] < controller.device_size[1]:
                    raise RuntimeError('手机当前为竖屏。请先打开横屏 Phigros，再重新连接。')
                if self.stop.is_set():
                    return
                monitor = resources.enter_context(ForegroundMonitor(controller.serial))
                result = self._arm(controller, monitor, test_page)
        except Exception as exc:
            traceback.print_exc()
            result = f'播放出错：{exc}'
        finally:
            self.preview = ((0, 0), ())
            self.messages.put(('finished', result))

    def _arm(self, controller, monitor, test_page):
        ready = None
        previous_target = None
        while not self.stop.is_set():
            if not controller.connected:
                return '已停止：手机连接已断开'
            component = monitor.current()
            can_start = bool(component and (test_page is None or test_page.visible)
                             and (previous_target is None or monitor.token(component, False) == previous_target))
            if can_start != ready:
                ready = can_start
                self.messages.put(('ready', ready))
            try:
                command, anchor = self.commands.get_nowait()
            except Empty:
                self.wake.wait(0.03)
                self.wake.clear()
                continue
            if command == 'start' and not can_start:
                self.messages.put(('start_rejected', False))
            elif command == 'start':
                target = (test_page is not None, monitor.token(component, test_page is not None))
                if not monitor.track(target):
                    self.messages.put(('start_rejected', False))
                    ready = None
                    continue
                self.halted.clear()
                self.messages.put(('playing', self.options.manual_first))
                try:
                    result = self._play(controller, monitor, target, anchor, test_page)
                finally:
                    monitor.track(None)
                if test_page:
                    if result == '播放完成':
                        # 浏览器异步提交实测峰值，结束连接前留时间接收报告。
                        if test_page.peak < test_page.count:
                            self.stop.wait(0.25)
                        verdict = '通过' if test_page.peak >= test_page.count else '触点数未达到目标'
                        return f'触控自检：{verdict}。目标 {test_page.count}，实测峰值 {test_page.peak}'
                    return result
                previous_target = target[1]
                self.messages.put(('stopped', result))
                ready = None
        return '已停止'

    def _play(self, controller, monitor, target, anchor, test_page):
        options = self.options
        size = controller.device_size
        gate = TouchGate(controller, manual=True, show_markers=options.show_markers)
        batches = iter(self.timeline)
        pending = next(batches, None)
        first_note = self.plan.first_note_ms
        test_generation = test_page.generation if test_page else 0
        next_preview = 0.0

        def interruption():
            if self.stop.is_set() or self.halted.is_set():
                return '已停止'
            if not controller.connected:
                return '已停止：手机连接已断开'
            if test_page and (not test_page.visible or test_page.generation != test_generation):
                return '已停止：已离开触控自检页面'
            if monitor.left_target.is_set() or monitor.token(monitor.current(), target[0]) != target[1]:
                return '已停止：手机已切换应用或无法确认前台'
            return None

        def send(event):
            gate.send(event._replace(pos=map_position(event.pos, size)))

        try:
            if options.resume_delay is None:
                # 手动同步前只记录 Flick 预备触点，点击开始时仅恢复其最后位置。
                while pending and pending[0] < first_note:
                    for event in pending[1]:
                        send(event)
                    pending = next(batches, None)
                start_time = anchor - first_note / 1000
            else:
                reason = interruption()
                if reason:
                    return reason
                controller.tap(size[0] // 2, size[1] // 2)
                start_time = perf_counter() + options.resume_delay + self.plan.offset_seconds

            reason = interruption()
            if reason:
                return reason
            if not options.manual_first:
                gate.to_script()

            while pending:
                self.wake.clear()
                reason = interruption()
                if reason:
                    return reason
                while True:
                    try:
                        command, value = self.commands.get_nowait()
                    except Empty:
                        break
                    if command == 'manual':
                        manual = not gate.manual if value is None else value
                        if manual:
                            gate.to_manual()
                        else:
                            reason = interruption()
                            if reason:
                                return reason
                            gate.to_script()
                        self.messages.put(('mode', gate.manual))
                    elif command == 'nudge':
                        start_time += value

                now = perf_counter()
                if options.show_markers and now >= next_preview:
                    self.preview = (size, gate.markers())
                    next_preview = now + 0.016
                wait = start_time + pending[0] / 1000 - now
                if wait > 0.0015:
                    self.wake.wait(min(wait - 0.001, 0.015))
                elif wait > 0:
                    # 最后一小段用高精度计时，避免系统定时器把毫秒级动作挤在一起。
                    deadline = start_time + pending[0] / 1000
                    while perf_counter() < deadline and not self.wake.is_set():
                        pass
                else:
                    for event in pending[1]:
                        reason = interruption()
                        if reason:
                            return reason
                        send(event)
                    pending = next(batches, None)
            return '播放完成'
        finally:
            had_contacts = bool(gate.phys_down)
            try:
                gate.release_all()
            finally:
                self.preview = ((0, 0), ())
                if had_contacts:
                    sleep(0.05)
