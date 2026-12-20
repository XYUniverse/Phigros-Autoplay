"""切换击打者时，分开跟踪谱面触点和已注入的触点。"""

from collections import deque
from time import perf_counter

from algo.algo_base import TouchAction


class TouchGate:
    def __init__(self, ctl, manual=False, show_markers=False):
        self.ctl = ctl
        self.manual = manual
        self.plan_down = {}
        self.phys_down = {}
        self.show_markers = show_markers
        self.pressed_at = {}
        self.recent = deque(maxlen=24)

    def _press(self, pointer, pos):
        self.ctl.touch(*pos, TouchAction.DOWN.value, pointer_id=pointer)
        self.phys_down[pointer] = pos
        if self.show_markers:
            self.pressed_at[pointer] = perf_counter()

    def send(self, event):
        pointer, action, pos = event.pointer, event.action, event.pos
        if action == TouchAction.UP:
            self.plan_down.pop(pointer, None)
        else:
            self.plan_down[pointer] = pos
        if self.manual:
            return
        if action == TouchAction.UP:
            if pointer in self.phys_down:
                self.ctl.touch(*pos, action.value, pointer_id=pointer)
                self.phys_down.pop(pointer)
                if self.show_markers:
                    now = perf_counter()
                    if now - self.pressed_at.pop(pointer) < 0.07:
                        self.recent.append((now + 0.07, pos))
        elif pointer not in self.phys_down:
            self._press(pointer, pos)
        else:
            self.ctl.touch(*pos, TouchAction.MOVE.value, pointer_id=pointer)
            self.phys_down[pointer] = pos

    def to_manual(self):
        self.manual = True
        self.release_all()

    def to_script(self):
        if self.manual:
            self.manual = False
            for pointer, pos in self.plan_down.items():
                self._press(pointer, pos)

    def release_all(self):
        # 单个抬手失败也继续清理剩余触点。连接随后由播放线程关闭。
        error = None
        for pointer, pos in self.phys_down.items():
            try:
                self.ctl.touch(*pos, TouchAction.UP.value, pointer_id=pointer)
            except Exception as exc:
                if error is None:
                    error = exc
        self.phys_down.clear()
        self.pressed_at.clear()
        self.recent.clear()
        if error is not None:
            raise error

    def markers(self):
        if not self.show_markers or self.manual:
            return ()
        now = perf_counter()
        while self.recent and self.recent[0][0] <= now:
            self.recent.popleft()
        return tuple(self.phys_down.values()) + tuple(pos for _, pos in self.recent)
