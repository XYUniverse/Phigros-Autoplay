"""保守的指针规划算法"""

import math
from typing import Any, Callable

from .algo_base import DRAG_HOLD_MS, MAX_POINTERS, TouchAction, TouchEvent
from chart import Chart
from note import Note
from utils import STATS, distance_of, drag_duration, flick_positions, hold_positions, place_touch, recalc_pos


class Pointer:
    pid: int
    pos: tuple[float, float]
    timestamp: int
    release_at: int

    def __init__(self, pid: int, pos: tuple[float, float], timestamp: int):
        self.pid = pid
        self.pos = pos
        self.timestamp = timestamp
        self.release_at = timestamp + 1

    def __repr__(self):
        return f'Pointer(pid={self.pid}, pos={self.pos}, timestamp={self.timestamp})'


class Pointers:
    pointers: dict[int, Pointer]
    unused: dict[int, Pointer]
    now: int

    def __init__(self, emit: Callable[[int, TouchEvent], None]):
        self.emit = emit
        self.free = set(range(MAX_POINTERS))
        self.pointers = {}
        self.unused = {}

    def _retire(self, pointer: Pointer, timestamp: int):
        self.emit(timestamp, TouchEvent(pointer.pos, TouchAction.UP, pointer.pid))
        del self.unused[pointer.pid]
        self.free.add(pointer.pid)

    def acquire(self, note: dict[str, Any], *, reuse: bool) -> tuple[int, bool] | None:
        if reuse:
            nearest_distance = 200
            nearest = None
            for pointer in self.unused.values():
                if pointer.release_at <= self.now and (distance := distance_of(note['p'], pointer.pos)) < nearest_distance:
                    nearest = pointer
                    nearest_distance = distance
            if nearest is not None:
                del self.unused[nearest.pid]
                self.pointers[note['i']] = Pointer(nearest.pid, note['p'], self.now)
                return nearest.pid, False

        if not self.free:
            # 触点用满时可提前抬起旧黄键，同一毫秒刚演奏的触点和进行中的 Hold/Flick 保持原位。
            reclaimable = (pointer for pointer in self.unused.values() if pointer.timestamp < self.now)
            oldest = min(reclaimable, key=lambda pointer: pointer.release_at, default=None)
            if oldest is None:
                return None
            self._retire(oldest, min(oldest.release_at, self.now))

        pid = min(self.free)
        self.free.remove(pid)
        self.pointers[note['i']] = Pointer(pid, note['p'], self.now)
        return pid, True

    def follow(self, note: dict[str, Any]) -> Pointer | None:
        pointer = self.pointers.get(note['i'])
        if pointer is not None:
            pointer.timestamp = self.now
            pointer.pos = note['p']
        return pointer

    def release(self, note: dict[str, Any], duration_ms: int = 1):
        pointer = self.pointers.pop(note['i'])
        pointer.release_at = self.now + duration_ms
        self.unused[pointer.pid] = pointer

    def recycle(self, is_keyframe: bool):
        if is_keyframe or len(self.free) <= 1:
            for pointer in list(self.unused.values()):
                if pointer.release_at <= self.now:
                    self._retire(pointer, pointer.release_at)

    def finish(self):
        for pointer in self.unused.values():
            self.emit(pointer.release_at, TouchEvent(pointer.pos, TouchAction.UP, pointer.pid))
        for pointer in self.pointers.values():
            self.emit(pointer.timestamp + 1, TouchEvent(pointer.pos, TouchAction.UP, pointer.pid))


def solve(chart: Chart, *, assignments=None) -> dict[int, list[TouchEvent]]:
    flick_start = -30
    flick_end = 30
    flick_scale_factor = 100

    frames: dict[int, list] = {}
    result: dict[int, list[TouchEvent]] = {}

    def insert(milliseconds: int, event: dict):
        if milliseconds not in frames:
            frames[milliseconds] = []
        frames[milliseconds].append(event)

    def ins(milliseconds: int, event: TouchEvent):
        if milliseconds not in result:
            result[milliseconds] = []
        result[milliseconds].append(event)

    current_event_id = 0
    source_notes = []

    def flick_pos(px: float, py: float, offset: int) -> tuple[float, float]:
        return px + math.sin(offset * math.pi / 10) * flick_scale_factor * sa, py + math.sin(
            offset * math.pi / 10) * flick_scale_factor * ca

    STATS['no_safe_point'] = 0
    print('正在统计帧...', end='')

    areas = chart.block_areas if chart.has_block_areas else None

    def fix_pos(raw_pos, alpha, timestamp, duration=0):
        if areas:
            return place_touch(raw_pos, alpha, timestamp, areas, duration=duration)[0]
        sa, ca = math.sin(alpha), math.cos(alpha)
        return recalc_pos(raw_pos, sa, ca)

    # 统计frames
    for line in chart.judge_lines:
        for note in line.notes_above + line.notes_below:
            if assignments is not None:
                source_notes.append(note)
            ms = round(line.seconds(note.time) * 1000)
            off_x = note.x * 72
            x, y = line.pos(note.time)
            alpha = - line.angle(note.time) * math.pi / 180
            sa = math.sin(alpha)
            ca = math.cos(alpha)
            px, py = x + off_x * ca, y + off_x * sa

            if note.typ == Note.TAP:
                insert(ms, {
                    'a': 'tap',
                    'p': fix_pos((px, py), alpha, ms),
                    'i': current_event_id
                })
            elif note.typ == Note.DRAG:
                insert(ms, {
                    'a': 'drag',
                    'p': fix_pos((px, py), alpha, ms, DRAG_HOLD_MS),
                    'i': current_event_id
                })
            elif note.typ == Note.FLICK:
                path = (flick_positions((px, py), alpha, ms, flick_start, flick_end, areas, flick_scale_factor)
                        if areas else None)
                def flick_point(offset):
                    return (path[offset - flick_start] if path is not None else
                            fix_pos(flick_pos(px, py, offset), alpha, ms + offset))

                insert(ms + flick_start, {
                    'a': 'flick_start',
                    'p': flick_point(flick_start),
                    'i': current_event_id
                })
                for offset in range(flick_start + 1, flick_end):
                    insert(ms + offset, {
                        'a': 'flick',
                        'p': flick_point(offset),
                        'i': current_event_id
                    })
                insert(ms + flick_end, {
                    'a': 'flick_end',
                    'p': flick_point(flick_end),
                    'i': current_event_id
                })
            elif note.typ == Note.HOLD:
                hold_ms = math.ceil(line.seconds(note.hold) * 1000)
                if areas:
                    # 有噪域：手指跟随判定位置，只在落入噪域时才挪开
                    path = hold_positions(line, note, ms, hold_ms, areas)
                    insert(ms, {'a': 'hold_start', 'p': path[0], 'i': current_event_id})
                    for offset in range(1, hold_ms):
                        insert(ms + offset, {'a': 'hold', 'p': path[offset], 'i': current_event_id})
                    insert(ms + hold_ms, {'a': 'hold_end', 'p': path[hold_ms], 'i': current_event_id})
                else:
                    insert(ms, {
                        'a': 'hold_start',
                        'p': recalc_pos((px, py), sa, ca),
                        'i': current_event_id
                    })
                    for offset in range(1, hold_ms):
                        insert(ms + offset, {
                            'a': 'hold',
                            'p': recalc_pos(line.pos_of(note, line.time((ms + offset) / 1000)), sa, ca),
                            'i': current_event_id
                        })
                    insert(ms + hold_ms, {
                        'a': 'hold_end',
                        'p': recalc_pos(line.pos_of(note, line.time((ms + hold_ms) / 1000)), sa, ca),
                        'i': current_event_id
                    })
            current_event_id += 1

    print(f'统计完毕，当前谱面共计{len(frames)}帧')
    if STATS['no_safe_point']:
        print(f"⚠ 有 {STATS['no_safe_point']} 处触点位置找不到避开噪域的地方（已按原位置发送）")

    pointers = Pointers(ins)
    dropped = 0

    print('正在规划触控事件...', end='')
    for ms, frame in sorted(frames.items()):
        pointers.now = ms
        is_keyframe = False
        for note in frame:
            action = note['a']
            if action in ('tap', 'drag', 'flick_start', 'hold_start'):
                contact = pointers.acquire(note, reuse=not areas and action in ('drag', 'flick_start'))
                if assignments is not None:
                    pointer, new_contact = contact if contact is not None else (None, False)
                    mode = ('base' if new_contact else 'reuse') if pointer is not None else 'dropped'
                    assignments[source_notes[note['i']]] = (pointer, ms, mode)
                if contact is None:
                    dropped += 1
                    continue
                pid, new = contact
                ins(ms, TouchEvent(note['p'], TouchAction.DOWN if new else TouchAction.MOVE, pid))
                if action in ('tap', 'drag'):
                    duration = drag_duration(note['p'], ms, areas, DRAG_HOLD_MS) if action == 'drag' else 1
                    pointers.release(note, duration)
                if action in ('tap', 'hold_start'):
                    is_keyframe = True
            else:
                pointer = pointers.follow(note)
                if pointer is None:
                    continue  # 超出触点上限而跳过的长按或滑键没有后续动作。
                ins(ms, TouchEvent(note['p'], TouchAction.MOVE, pointer.pid))
                if action in ('flick_end', 'hold_end'):
                    pointers.release(note)

        pointers.recycle(is_keyframe)

    pointers.finish()
    print('规划完毕.')
    if dropped:
        print(f'⚠ 有 {dropped} 个音符因同一时刻需要超过 {MAX_POINTERS} 个触点而被放弃')
    return result
