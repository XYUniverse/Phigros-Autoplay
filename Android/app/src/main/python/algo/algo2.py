"""激进的指针规划算法
这种算法把hold拆分成一个tap和若干个drag，各自规划
"""
import math
from sys import stdout
from typing import Optional, Iterator

from chart import Chart
from note import Note
from block_area import any_covers
from utils import STATS, drag_duration, flick_positions, flick_swipe, hold_positions, place_touch, recalc_pos
from .algo_base import DRAG_HOLD_MS, MAX_POINTERS, TouchAction, TouchEvent


class SimpleNote:
    note_type: int
    timestamp: int
    pos: tuple[float, float]
    angle: float

    def __init__(self, note_type: int, timestamp: int, pos: tuple[float, float], angle: float,
                 standalone_drag: bool = False, flick_path=None, source=None):
        self.note_type = note_type
        self.timestamp = timestamp
        self.pos = pos
        self.angle = angle
        self.standalone_drag = standalone_drag
        self.flick_path = flick_path
        self.source = source


class Frame:
    timestamp: int

    unallocated: list[list[SimpleNote]]
    allocated: list[list[SimpleNote]]

    def __init__(self, timestamp: int):
        self.timestamp = timestamp

        self.unallocated = [[] for _ in range(4)]
        self.allocated = [[] for _ in range(4)]

    def add(self, note_type: int, pos: tuple[float, float], angle: float,
            block_areas=None, *, standalone_drag: bool = False, flick_path=None, source=None):
        if flick_path is not None:
            pos = flick_path[0]
        elif block_areas:
            pos = place_touch(pos, angle, self.timestamp, block_areas,
                              duration=DRAG_HOLD_MS if standalone_drag else 0)[0]
        else:
            pos = recalc_pos(pos, math.sin(angle), math.cos(angle))
        self.unallocated[note_type - 1].append(
            SimpleNote(note_type, self.timestamp, pos, angle, standalone_drag, flick_path, source))

    def taps(self) -> Iterator[SimpleNote]:
        taps = self.unallocated[Note.TAP - 1]
        while taps:
            yield taps.pop(0)

    def drags(self) -> Iterator[SimpleNote]:
        drags = self.unallocated[Note.DRAG - 1]
        while drags:
            yield drags.pop(0)

    def flicks(self) -> Iterator[SimpleNote]:
        flicks = self.unallocated[Note.FLICK - 1]
        while flicks:
            yield flicks.pop(0)


class Frames:
    frames: dict[int, Frame]

    def __init__(self):
        self.frames = {}

    def __getitem__(self, timestamp: int) -> Frame:
        if timestamp not in self.frames:
            self.frames[timestamp] = Frame(timestamp)
        return self.frames[timestamp]

    def __iter__(self) -> Iterator[Frame]:
        return iter(sorted(self.frames.values(), key=lambda f: f.timestamp))

    def __len__(self) -> int:
        return len(self.frames)


class Pointer:
    id: int
    note: Optional[SimpleNote]
    age: int

    def __init__(self, pid: int, note: Optional[SimpleNote] = None, age: int = 0):
        self.id = pid
        self.note = note
        self.age = age


def distance_of(note1: Optional[SimpleNote], note2: SimpleNote) -> float:
    if note1 is None:
        return math.inf
    x1, y1 = note1.pos
    x2, y2 = note2.pos
    return (x2 - x1) ** 2 + (y2 - y1) ** 2


flick_start = -50
flick_end = 50
flick_scale_factor = 100


def flick_trajectory(pos, angle, first=flick_start, end=flick_end):
    """生成相对于判定时刻的原始红键划动。"""
    sa, ca = math.sin(angle), math.cos(angle)
    for offset in range(first, end):
        wave = math.sin(offset * math.pi / 10) * flick_scale_factor
        yield pos[0] + wave * sa, pos[1] + wave * ca


class PointerAllocator:
    pointers: list[Pointer]
    events: dict[int, list[TouchEvent]]
    last_timestamp: Optional[int]
    now: int

    def __init__(self, max_pointers_count: int = MAX_POINTERS, begin_at: int = 1000, block_areas=None,
                 slide_starts=None, assignments=None):
        self.pointers = [Pointer(i + begin_at) for i in range(max_pointers_count)]
        self.events = {}
        self.last_timestamp = None
        self.block_areas = block_areas or None
        self.slide_starts = slide_starts
        self.assignments = assignments
        self.dropped = 0  # 因触点不足而放弃的音符数
        self._noise_cache: dict = {}  # pointer.id -> (毫秒, 是否被噪域覆盖, 对应的 note)

    def _in_noise(self, pointer: Pointer) -> bool:
        """检查当前这一帧及紧随其后的噪域变化。"""
        if not self.block_areas:
            return False
        cached = self._noise_cache.get(pointer.id)
        if cached and cached[0] == self.now and cached[2] is pointer.note:
            return cached[1]
        px, py = pointer.note.pos
        blocked = (any_covers(self.block_areas, px, py, self.now / 1000) or
                   any_covers(self.block_areas, px, py, (self.now + 4) / 1000))
        self._noise_cache[pointer.id] = (self.now, blocked, pointer.note)
        return blocked

    def alloc(self, note: SimpleNote) -> Optional[Pointer]:
        usable_pointers = [p for p in self.pointers if p.note is None or p.age > 0]
        if usable_pointers:
            return min(usable_pointers, key=lambda p: distance_of(p.note, note))
        return None if note.standalone_drag else self._reclaim_drag()

    def _reclaim_drag(self) -> Optional[Pointer]:
        # 触点用满时允许接管较早的黄键，优先选已保持最久的触点。
        reusable = (p for p in self.pointers
                    if p.note is not None and p.note.standalone_drag and p.note.timestamp < self.now)
        pointer = max(reusable, key=lambda p: p.age, default=None)
        if pointer is not None:
            pointer.age = 1  # 如果要抬起旧触点，在本帧抬起，避免把黄键的抬起时间提前到上一帧。
        return pointer

    def check(self, note: SimpleNote) -> Optional[Pointer]:
        ox, oy = note.pos
        ca, sa = math.cos(note.angle), math.sin(note.angle)
        for pointer in self.pointers:
            if pointer.note is None:  # 闲置指针
                continue
            if self.block_areas and pointer.age > 1:
                continue  # 旧触点可能已被噪域锁住，不能只凭当前坐标恢复使用。
            if pointer.age < 0 and not (note.standalone_drag and pointer.note.standalone_drag):
                # 滑动中的 Flick 不可复用。仍在保持的黄键只可覆盖同位置附近的另一颗黄键。
                continue
            if self._in_noise(pointer):  # 手指被噪域盖住了，不能再拿它"续"drag，需要挪到安全处
                continue
            # TODO: 考虑flick在移动时的影响
            px, py = pointer.note.pos
            if abs((px - ox) * ca + (py - oy) * sa) < 100:
                return pointer
        return None

    def _insert(self, timestamp: int, event: TouchEvent):
        if timestamp not in self.events:
            self.events[timestamp] = []
        self.events[timestamp].append(event)

    def _down(self, pointer: Pointer, note: SimpleNote):
        event = TouchEvent(note.pos, TouchAction.DOWN, pointer.id)
        self._insert(self.now, event)
        if self.slide_starts is not None and (note.standalone_drag or note.note_type == Note.FLICK):
            self.slide_starts.add((self.now, event))

    def _press(self, pointer: Pointer, note: SimpleNote):
        if pointer.note is not None:
            self._insert(self.now - pointer.age + 1, TouchEvent(pointer.note.pos, TouchAction.UP, pointer.id))
        pointer.note = note
        pointer.age = 0
        self._down(pointer, note)

    def _record(self, note, pointer, mode):
        if self.assignments is not None and note.source is not None:
            self.assignments[note.source] = (pointer.id if pointer else None, self.now, mode)

    def _press_or_move(self, pointer: Pointer, note: SimpleNote):
        """含噪域时，拿闲置触点接下一个音符前清除可能的锁定。"""
        if pointer.note is None:
            self._down(pointer, note)
        elif pointer.age > 0 and self.block_areas:
            self._insert(self.now - pointer.age + 1, TouchEvent(pointer.note.pos, TouchAction.UP, pointer.id))
            self._down(pointer, note)
        else:
            self._insert(self.now, TouchEvent(note.pos, TouchAction.MOVE, pointer.id))

    def _flick(self, pointer: Pointer, note: SimpleNote):
        self._press_or_move(pointer, note)
        path = note.flick_path
        if path is None:
            path = flick_trajectory(note.pos, note.angle)
        previous = note.pos
        for offset, point in enumerate(path):
            if point != previous:
                self._insert(self.now + offset, TouchEvent(point, TouchAction.MOVE, pointer.id))
                previous = point
        note.pos = previous
        pointer.note = note
        pointer.age = flick_start - flick_end

    def _drag(self, pointer: Pointer, note: SimpleNote):
        self._press_or_move(pointer, note)
        self._insert(self.now, TouchEvent(note.pos, TouchAction.MOVE, pointer.id))
        pointer.note = note
        pointer.age = 0

    def allocate(self, frame: Frame):

        # 更新pointer age
        self.now = frame.timestamp
        if self.last_timestamp is not None:
            for pointer in self.pointers:
                pointer.age += self.now - self.last_timestamp

        # 步骤0：先让已有的手指续上本帧的 Hold，独立黄键另行分配触点。
        # 否则这些手指在本帧还处于"age>0"的可抢占状态，会被同一毫秒的tap/flick抢走。
        pending_drags = []
        standalone_drags = []
        for note in frame.drags():
            if note.standalone_drag:
                standalone_drags.append(note)
                continue
            pointer = self.check(note)
            if pointer:
                pointer.age = 0
            else:
                pending_drags.append(note)

        # 步骤1：分配tap
        for note in frame.taps():
            pointer = self.alloc(note)
            self._record(note, pointer, 'base' if pointer else 'dropped')
            if pointer is None:
                self.dropped += 1
                continue
            self._press(pointer, note)

        # 步骤2: 分配flick
        for note in frame.flicks():
            pointer = self.alloc(note)
            self._record(note, pointer, 'base' if pointer else 'dropped')
            if pointer is None:
                self.dropped += 1
                continue
            self._flick(pointer, note)

        # 步骤3：分配尚未接上的 Hold。
        for note in pending_drags:
            pointer = self.check(note)
            if pointer:
                pointer.age = 0
                continue
            pointer = self.alloc(note)
            if pointer is None:
                self.dropped += 1
                continue
            self._drag(pointer, note)

        # 步骤4：独立黄键在目标位置单独按下，并保持一小段时间，避免被下一颗蓝键立即拿走。
        for note in standalone_drags:
            pointer = next((p for p in self.pointers if p.note is None), None) or self.alloc(note)
            if pointer is None:
                pointer = self.check(note)
                if pointer is not None:
                    self._record(note, pointer, 'reuse')
                    pointer.age = min(pointer.age, 0)  # 优先沿用已经覆盖这个位置的触点。
                    continue
                pointer = self._reclaim_drag()
            self._record(note, pointer, 'base' if pointer else 'dropped')
            if pointer is None:
                self.dropped += 1
                continue
            self._press(pointer, note)
            pointer.age = 1 - drag_duration(note.pos, self.now, self.block_areas, DRAG_HOLD_MS)

        self.last_timestamp = frame.timestamp

    def done(self):
        # 谱面结束时，把仍按在屏幕上的手指全部抬起（否则最后一个触点会一直按着）
        if self.last_timestamp is not None:
            for pointer in self.pointers:
                if pointer.note is not None:
                    self._insert(self.last_timestamp - pointer.age + 1,
                                 TouchEvent(pointer.note.pos, TouchAction.UP, pointer.id))
                    pointer.note = None
        return self.events


def solve(chart: Chart, *, excluded=frozenset(), slide_starts=None,
          extend_flicks=False, assignments=None) -> dict[int, list[TouchEvent]]:
    frames = Frames()
    STATS['no_safe_point'] = 0

    print('正在统计帧...', end='')
    stdout.flush()
    # 统计frames
    for line in chart.judge_lines:
        for note in line.notes:
            if note in excluded:
                continue
            ms = round(line.seconds(note.time) * 1000)
            off_x = note.x * 72
            x, y = line.pos(note.time)
            alpha = - line.angle(note.time) * math.pi / 180
            pos = x + off_x * math.cos(alpha), y + off_x * math.sin(alpha)
            areas = chart.block_areas if chart.has_block_areas else None
            source = note if assignments is not None else None
            if note.typ == Note.HOLD:
                hold_ms = math.ceil(line.seconds(note.hold) * 1000)
                if areas:
                    # 有噪域：每毫秒的 DRAG 位置跟随判定线，只在落入噪域时才挪开。
                    # path 已经做过噪域避让，所以下面 add() 的 block_areas 传 None（只做屏幕边界修正，不会重复避让）。
                    path = hold_positions(line, note, ms, hold_ms, areas)
                    frames[ms].add(Note.TAP, path[0], alpha, source=source)
                    for offset in range(1, hold_ms + 1):
                        t2 = (ms + offset) / 1000
                        a2 = - line.angle(line.time(t2)) * math.pi / 180
                        frames[ms + offset].add(Note.DRAG, path[offset], a2)
                else:
                    frames[ms].add(Note.TAP, pos, alpha, source=source)
                    for offset in range(1, hold_ms + 1):
                        t2 = (ms + offset) / 1000
                        a2 = - line.angle(line.time(t2)) * math.pi / 180
                        frames[ms + offset].add(Note.DRAG,
                                                line.pos_of(note, line.time(t2)),
                                                a2)
            elif note.typ == Note.FLICK:
                path = None
                if extend_flicks:
                    path = flick_swipe(pos, alpha, ms, flick_start, flick_end - 1, areas or (),
                                      motion=(-10, 38, 2), lengths=(216.0, 176.0, 144.0))
                if path is None:
                    path = flick_swipe(pos, alpha, ms, flick_start, flick_end - 1, areas or ())
                if path is None and areas:
                    path = flick_positions(pos, alpha, ms, flick_start, flick_end - 1, areas, flick_scale_factor)
                frames[ms + flick_start].add(Note.FLICK, pos, alpha, flick_path=path, source=source)
            else:
                frames[ms].add(note.typ, pos, alpha, areas, standalone_drag=note.typ == Note.DRAG, source=source)

    print(f'统计完毕，当前谱面共计{len(frames)}帧')
    if STATS['no_safe_point']:
        print(f"⚠ 有 {STATS['no_safe_point']} 处触点位置找不到避开噪域的地方（已按原位置发送）")

    allocator = PointerAllocator(block_areas=chart.block_areas if chart.has_block_areas else None,
                                 slide_starts=slide_starts, assignments=assignments)

    print('正在规划触控事件...', end='')
    stdout.flush()

    for frame in frames:
        allocator.allocate(frame)

    print('规划完毕.')
    if allocator.dropped:
        print(f'⚠ 有 {allocator.dropped} 个音符因同一时刻需要超过 {MAX_POINTERS} 个触点而被放弃')
    return allocator.done()
