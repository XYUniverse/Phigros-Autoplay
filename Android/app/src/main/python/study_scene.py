"""为规划诊断计算指定时刻的谱面几何。"""
import json
import math
from bisect import bisect_left, bisect_right
from collections import Counter

from android_plan import chart_note_rows
from chart_input import parse_document
from note import Note

_VIEW_WIDTH = 1280
_LOOK_AHEAD_MS = 1600
_HIT_TRAIL_MS = 110
_OFFICIAL_FLOOR_PX = 0.6 * 720
_FAN_FLOOR_PX = 420


def _safe_floor(line, time):
    try:
        return line.floor(time)
    except RuntimeError:
        if not line.speed_events:
            return line.seconds(time)
        events = line.speed_events
        first = events[0]
        if time < first.start_time:
            return first.floor
        previous = next((event for event in reversed(events) if event.end_time <= time), first)
        return previous.floor + line.seconds((previous.end_time - previous.start_time) * previous.value)


def _note_geometry(line, note, side, t, angle, passed, at_hit, official):
    x, y = line.pos_of(note, t)
    base = _safe_floor(line, t)
    hold = note.typ == Note.HOLD
    head_speed = 1 if official and hold else note.speed
    head = 0 if at_hit or (passed and hold) else (_safe_floor(line, note.time) - base) * head_speed
    tail = head
    if hold:
        end = note.time + note.hold
        if official:
            # 官谱长按头随判定线流速移动，条身按长按时长和音符速度绘制。
            remaining = end - max(t, note.time)
            tail = head + line.seconds(max(0, remaining)) * note.speed
        else:
            tail = (_safe_floor(line, end) - base) * note.speed

    # y 轴向下，判定线上侧为 -y。把长度铺在旋转后的法向上。
    radians = math.radians(angle)
    pixels = side * (_OFFICIAL_FLOOR_PX if official else _FAN_FLOOR_PX)
    dx, dy = math.sin(radians) * pixels, -math.cos(radians) * pixels
    return (x + dx * head, y + dy * head), (x + dx * tail, y + dy * tail)


class Scene:
    def __init__(self, source_path, mirrored):
        with open(source_path, encoding='utf-8') as stream:
            kind, document = json.load(stream)
        self.chart = parse_document(kind, document, visuals=True)
        self.official = kind == 'official'
        self.mirrored = mirrored
        self.rows = chart_note_rows(self.chart)
        self.timestamps = [round(row[0] * 1000) for row in self.rows]
        counts = Counter(ms for ms, (_, _, _, note) in zip(self.timestamps, self.rows)
                         if note.typ != Note.HOLD or note.hold > 0)
        self.chords = {ms for ms, size in counts.items() if size >= 2}
        above = [set(line.notes_above) for line in self.chart.judge_lines]
        self.sides = [1 if note in above[line - 1] else -1 for _, line, _, note in self.rows]
        self.holds = [(index, seconds + line.seconds(note.hold))
                      for index, (seconds, _, line, note) in enumerate(self.rows)
                      if note.typ == Note.HOLD]

    def end_ms(self):
        # 曲目音频可能未导入，时间条以最后一个判定或长按结束为准。
        end = max((until for _, until in self.holds), default=0)
        last_note = self.timestamps[-1] if self.timestamps else 0
        return max(last_note, round(end * 1000))

    def _x(self, x):
        return _VIEW_WIDTH - x if self.mirrored else x

    def _angle(self, angle):
        return -angle if self.mirrored else angle

    def _points(self, points):
        if not points:
            return []
        return [round(value, 3) for x, y in points for value in (self._x(x), y)]

    def frame(self, ms, combo):
        seconds = ms / 1000
        selected = combo - 1
        # Combo 跳转时使用精确谱面时刻，避免边界上的移动事件因毫秒舍入而错位。
        if 0 <= selected < len(self.rows) and ms == self.timestamps[selected]:
            seconds = self.rows[selected][0]
        else:
            selected = -1
        lines, poses = [], []
        for line in self.chart.judge_lines:
            t = line.time(seconds)
            x, y = line.pos(t)
            angle = -line.angle(t)
            opacity = max(0.0, min(1.0, line.opacity(t)))
            lines.append([self._x(x), y, self._angle(angle), opacity])
            poses.append((t, angle))

        start = bisect_left(self.timestamps, ms - _HIT_TRAIL_MS)
        end = bisect_right(self.timestamps, ms + _LOOK_AHEAD_MS)
        notes = []
        indexes = [index for index, until in self.holds if index < start and until >= seconds]
        indexes.extend(range(start, end))
        for index in indexes:
            when, line_number, line, note = self.rows[index]
            at_hit = ms == self.timestamps[index]
            passed = when < seconds and not at_hit
            t, angle = poses[line_number - 1]
            if note.typ == Note.HOLD and (note.hold <= 0 or (passed and t >= note.time + note.hold)):
                continue
            (x, y), (tx, ty) = _note_geometry(line, note, self.sides[index], t, angle,
                                             passed, at_hit, self.official)
            fade = 1.0
            if passed and note.typ != Note.HOLD:
                fade = 0.64 * (1 - (ms - self.timestamps[index]) / _HIT_TRAIL_MS)
            if not all(math.isfinite(value) for value in (x, y, tx, ty)):
                continue
            notes.append([index + 1, note.typ, self._x(x), y, self._angle(angle),
                          self._x(tx), ty, fade, self.timestamps[index] in self.chords])

        areas = self.chart.block_areas
        candidates = areas.candidates(seconds) if hasattr(areas, 'candidates') else areas
        noise = []
        for area in candidates:
            transform = area.transform(seconds)
            if transform is None:
                continue
            outline = self._points(area.corners_at(seconds, transform=transform))
            inset = self._points(area.corners_at(seconds, inset=True, transform=transform))
            if outline:
                noise.append([area.subtract, outline, inset])
        return json.dumps([lines, notes, noise], separators=(',', ':'), allow_nan=False)
