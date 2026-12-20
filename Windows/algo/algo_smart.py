'''智能规划：连续黄键与红键使用同一触点，无法接续时沿用激进规划器。'''

from bisect import bisect_left, bisect_right
from collections import defaultdict
from dataclasses import dataclass, field
from itertools import groupby
from math import ceil, cos, dist, radians, sin
from block_area import DEFAULT_MARGIN, any_covers
from judge_line import JudgeLine
from note import Note
from utils import drag_duration, flick_positions, place_touch, recalc_pos
from . import algo2
from .algo_base import MAX_POINTERS, TouchAction, TouchEvent

MOVE_INTERVAL = 4
KEY_WIDTH = 128
CHAIN_REACH = 3 * KEY_WIDTH
TAP_SETTLE_MS = 4
SWIPE_SPEED = 11.0
FLICK_RUN_MS = 8
FLICK_SAMPLE_MS = 1
FLICK_STROKES = (12, (80,)), (10, (64,)), (FLICK_RUN_MS, (48, 32))
FLICK_PAUSE_MS = 20
FLICK_TURN_MS = 12
DRAG_TAIL_MS = 20
FLICK_HALF_MS = 16
TAP_GUARD_MS = 180
SLIDE_GUARD_MS = 80
LANE_GUARD_PX = 112


@dataclass(frozen=True)
class Hit:
    note: Note
    line: JudgeLine
    time: int
    pos: tuple[float, float]
    angle: float


@dataclass
class Gesture:
    last: Hit
    path: list[tuple[int, tuple[float, float]]]
    notes: set[Note] = field(default_factory=set)
    release: int = 0
    tap_led: bool = False
    paired_start: int | None = None
    arrivals: tuple[tuple[Note, int], ...] = ()

    @property
    def start(self):
        return self.path[0][0]

    def events(self, pointer):
        previous = None
        for index, (timestamp, pos) in enumerate(self.path):
            if pos != previous:
                yield (
                    timestamp,
                    TouchEvent(pos, TouchAction.DOWN if index == 0 else TouchAction.MOVE, pointer),
                )
            previous = pos
        yield (self.release, TouchEvent(self.path[-1][1], TouchAction.UP, pointer))


def _offset(point, direction, distance):
    return tuple((origin + component * distance for origin, component in zip(point, direction)))


def _within_screen(pos):
    return 0 <= pos[0] <= 1279 and 0 <= pos[1] <= 719


def _blocked(areas, pos, time):
    return areas and any_covers(areas, *pos, time / 1000, DEFAULT_MARGIN)


def _segment(left, right, areas, speed, step=MOVE_INTERVAL):
    '''按 step 发出移动，逐毫秒检查噪域和指针在两次移动之间的停留点。'''

    start, begin = left
    end, finish = right
    duration = end - start
    if duration <= 0 or dist(begin, finish) > speed * duration:
        return

    def at(time):
        return _offset(begin, (finish[0] - begin[0], finish[1] - begin[1]), (time - start) / duration)

    path = []
    current = begin
    stride = 1 if areas else step
    for time in range(start, end, stride):
        point = at(time)
        if (time - start) % step == 0:
            current = point
            path.append((time, current))
        if not _blocked(areas, current, time):
            if point == current:
                continue
            if not _blocked(areas, point, time):
                continue
        return
    if _blocked(areas, finish, end):
        return
    path.append(right)
    return path


def _bridge(left, right, areas, speed):
    path = _segment(left, right, areas, speed)
    if path is not None or not areas or right[0] - left[0] < 20:
        return path
    start, begin = left
    end, finish = right
    midpoint = (begin[0] + finish[0]) / 2, (begin[1] + finish[1]) / 2
    dx, dy = finish[0] - begin[0], finish[1] - begin[1]
    length = dist(begin, finish)
    normal = (-dy / length, dx / length) if length > 1 else (0, 1)
    for distance in (32, -32, 64, -64, 96, -96):
        via = (start + end) // 2, _offset(midpoint, normal, distance)
        if _within_screen(via[1]):
            first = _segment(left, via, areas, speed)
            if first is not None:
                second = _segment(via, right, areas, speed)
                if second is not None:
                    return first + second[1:]


def _on_lane(pos, hit, ms):
    time = hit.line.time(ms / 1000)
    x, y = hit.line.pos_of(hit.note, time)
    angle = -radians(hit.line.angle(time))
    return abs((pos[0] - x) * cos(angle) + (pos[1] - y) * sin(angle)) <= LANE_GUARD_PX


def _flick(hit, areas):
    first, end = -FLICK_HALF_MS, FLICK_HALF_MS + 1
    if areas:
        path = flick_positions(
            hit.pos, hit.angle, hit.time, first, end - 1, areas, algo2.flick_scale_factor
        )
    else:
        center = recalc_pos(hit.pos, sin(hit.angle), cos(hit.angle))
        path = algo2.flick_trajectory(center, hit.angle, first, end)
    timed = [(hit.time + offset, point) for offset, point in enumerate(path, first)]
    if all((_within_screen(point) and not _blocked(areas, point, ms) for ms, point in timed)):
        return timed


def _tap_position(hit, areas):
    if areas:
        return place_touch(hit.pos, hit.angle, hit.time, areas)[0]
    return recalc_pos(hit.pos, sin(hit.angle), cos(hit.angle))


def _flick_approach(left, entry, direction, pause, areas):
    arrival = entry[0] - pause, entry[1]
    path = [left] if arrival == left else _bridge(left, arrival, areas, SWIPE_SPEED)
    if path is None:
        return
    if pause:
        stopped = _segment(arrival, entry, areas, SWIPE_SPEED)
        if stopped is not None:
            return path + stopped[1:]
        return
    before = next((point for time, point in reversed(path) if time <= entry[0] - FLICK_TURN_MS), left[1])
    dx, dy = entry[1][0] - before[0], entry[1][1] - before[1]
    travel = dist(entry[1], before)
    projection = dx * direction[0] + dy * direction[1]
    if travel >= 24 and projection <= -0.25 * travel:
        return path


def _swipe_to_flick(left, center, due, angle, areas):
    '''过渡结束后先停顿或折向，再用同一触点独立划过红键。'''

    previous = left[1]
    length = dist(previous, center)
    normal = -sin(angle), cos(angle)
    along = (
        ((center[0] - previous[0]) / length, (center[1] - previous[1]) / length) if length > 8 else normal
    )
    directions = normal, (-normal[0], -normal[1]), along, (-along[0], -along[1])
    for pause in FLICK_PAUSE_MS, 0:
        for half_ms, radii in FLICK_STROKES:
            entry_time = due - half_ms
            if entry_time - pause < left[0]:
                continue
            for direction in directions:
                for radius in radii:
                    entry = entry_time, _offset(center, direction, -radius)
                    exit = due + half_ms, _offset(center, direction, radius)
                    if not (_within_screen(entry[1]) and _within_screen(exit[1])):
                        continue
                    approach = _flick_approach(left, entry, direction, pause, areas)
                    if approach is not None:
                        into = _segment(entry, (due, center), areas, SWIPE_SPEED, step=FLICK_SAMPLE_MS)
                        out = _segment((due, center), exit, areas, SWIPE_SPEED, step=FLICK_SAMPLE_MS)
                        if into is not None:
                            if out is not None:
                                return approach + into[1:] + out[1:]


def _issue(issues, note, reason):
    if issues is not None:
        issues[note].add(reason)


def _append_hit(gesture, hit, areas, issues=None):
    left = gesture.path[-1]
    kind = hit.note.typ
    estimate = ceil(dist(left[1], hit.pos) / SWIPE_SPEED)
    if kind == Note.FLICK:
        estimate = max(FLICK_RUN_MS, estimate)
    earliest = max(hit.time, left[0] + max(1, estimate))
    latest = hit.time + (38 if kind == Note.FLICK else 34)
    if earliest > latest:
        _issue(issues, hit.note, '移动时间不够，无法在允许的时段内到达')
        return
    failures = set() if issues is not None else None
    for due in sorted({*range(earliest, latest + 1, 8), latest}):
        time = hit.note.time if due == hit.time else hit.line.time(due / 1000)
        angle = -radians(hit.line.angle(time))
        pos = hit.line.pos_of(hit.note, time)
        center = (
            place_touch(pos, angle, due, areas)[0] if areas else recalc_pos(pos, sin(angle), cos(angle))
        )
        if not _within_screen(center) or _blocked(areas, center, due):
            if failures is not None:
                failures.add('目标位置出界或被噪域遮挡')
            continue
        if kind == Note.FLICK:
            path = _swipe_to_flick(left, center, due, angle, areas)
            release = path[-1][0] + 1 if path is not None else 0
            if path is None and failures is not None:
                failures.add('找不到能停顿或折返后再划红键的轨迹')
        else:
            hold = drag_duration(center, due, areas, DRAG_TAIL_MS)
            if hold < 8:
                if failures is not None:
                    failures.add('目标位置被噪域遮挡，无法保持黄键')
                continue
            path = _bridge(left, (due, center), areas, SWIPE_SPEED)
            release = due + hold
            if path is None and failures is not None:
                failures.add('连接路线超出移动限制或经过噪域')
        if path is None:
            continue
        arrivals = ()
        if issues is not None:
            arrivals = gesture.arrivals or ((gesture.last.note, gesture.last.time),)
            arrivals += ((hit.note, due),)
        return Gesture(
            hit,
            gesture.path + path[1:],
            gesture.notes | {hit.note},
            release,
            gesture.tap_led,
            arrivals=arrivals,
        ), due - hit.time
    if failures:
        issues[hit.note].update(failures)


def _overlaps_other_notes(gesture, hits, times, first_note, companion_slides=frozenset()):
    '''沿完整手势检查附近窗口，包含起手和最后一次 MOVE 后仍然按着的时间。'''

    path = gesture.path
    path_times = [ms for ms, _ in path]
    start, start_pos = path[0]
    first = bisect_left(times, start - TAP_GUARD_MS)
    last = bisect_right(times, gesture.release + TAP_GUARD_MS)
    presses = [(start, start_pos)]
    if start < first_note < gesture.release:
        index = bisect_left(path_times, first_note) - 1
        presses.append((first_note, path[index][1]))
    for other in hits[first:last]:
        if other.note in gesture.notes or other.note in companion_slides:
            continue
        if other.note.typ in (Note.TAP, Note.HOLD):
            if gesture.tap_led and other.time != start:
                continue
            window = TAP_GUARD_MS if other.note.typ == Note.TAP else 160
            if any((abs(ms - other.time) <= window and _on_lane(pos, other, ms) for ms, pos in presses)):
                return True
            continue
        lo = max(start, other.time - SLIDE_GUARD_MS)
        hi = min(gesture.release - 1, other.time + SLIDE_GUARD_MS)
        if lo > hi:
            continue
        cursor = bisect_right(path_times, lo) - 1
        knots = path_times[cursor + 1 : bisect_right(path_times, hi)]
        for ms in sorted({lo, hi, other.time, *range(lo, hi, MOVE_INTERVAL), *knots}):
            if not lo <= ms <= hi:
                continue
            while cursor + 1 < len(path) and path_times[cursor + 1] <= ms:
                cursor += 1
            if _on_lane(path[cursor][1], other, ms):
                return True
        continue
    return False


def _start_gesture(hit, areas):
    kind = hit.note.typ
    if kind == Note.FLICK:
        stroke = _flick(hit, areas)
        if stroke is None:
            return
        return Gesture(hit, stroke, {hit.note}, release=stroke[-1][0] + 1)
    pos = _tap_position(hit, areas)
    if not _within_screen(pos) or _blocked(areas, pos, hit.time):
        return
    if kind == Note.TAP:
        end = hit.time + TAP_SETTLE_MS
        if any((_blocked(areas, pos, t) for t in range(hit.time + 1, end + 1))):
            return
        return Gesture(hit, [(hit.time, pos), (end, pos)], {hit.note}, tap_led=True)
    release = hit.time + drag_duration(pos, hit.time, areas, DRAG_TAIL_MS)
    if release - hit.time < 8:
        return
    return Gesture(hit, [(hit.time, pos)], {hit.note}, release)


def _extend_gesture(initial, adjacent, claimed, nearby, times, areas, issues):
    frontier = [(0, initial)]
    best = None
    while frontier:
        next_steps = []
        for delay, gesture in frontier:
            for hit in adjacent[gesture.last.note]:
                if hit.note in claimed or hit.note in gesture.notes:
                    continue
                extension = _append_hit(gesture, hit, areas, issues)
                if extension is not None:
                    extended, late = extension
                    cost = delay + late
                    next_steps.append((cost, extended))
                    score = -len(extended.notes), cost, extended.release
                    if best is None or score < best[0]:
                        if _overlaps_other_notes(extended, nearby, times, times[0]):
                            _issue(issues, hit.note, '连过去可能提前碰到其他音符')
                        else:
                            best = score, extended
        frontier = sorted(next_steps, key=(lambda item: (item[0], item[1].release)))[:4]
    if best is not None:
        return best[1]


def _chart_hits(chart):
    nearby = []
    for line in chart.judge_lines:
        for note in line.notes:
            if note.typ not in (Note.TAP, Note.DRAG, Note.HOLD, Note.FLICK):
                continue
            timestamp = round(line.seconds(note.time) * 1000)
            nearby.append(Hit(note, line, timestamp, line.pos_of(note), -radians(line.angle(note.time))))
    nearby.sort(key=(lambda hit: hit.time))
    return nearby


def _stay_separate(left, right):
    '''两条轨迹的实际触点至少隔一个键宽，包括其中一指暂时原地停留时。'''

    left_pos, right_pos = left.path[0][1], right.path[0][1]
    left_index = right_index = 0
    while left_index < len(left.path) or right_index < len(right.path):
        left_time = left.path[left_index][0] if left_index < len(left.path) else left.release
        right_time = right.path[right_index][0] if right_index < len(right.path) else right.release
        timestamp = min(left_time, right_time)
        if timestamp >= min(left.release, right.release):
            return True
        if left_time == timestamp:
            left_pos = left.path[left_index][1]
            left_index += 1
        if right_time == timestamp:
            right_pos = right.path[right_index][1]
            right_index += 1
        if dist(left_pos, right_pos) < KEY_WIDTH:
            return False
    return True


def _parallel_gestures(groups, nearby, times, areas, issues):
    '''先为同步的双线蓝红黄规划两指，再核对两条轨迹是否都安全。'''

    result = []
    for index, group in enumerate(groups):
        if len(group) != 2 or any(hit.note.typ != Note.TAP for hit in group):
            continue
        if group[0].line is group[1].line or dist(group[0].pos, group[1].pos) < KEY_WIDTH:
            continue
        pair = [_start_gesture(hit, areas) for hit in group]
        if any((gesture is None for gesture in pair)):
            continue
        approved = None
        for step in range(index + 1, len(groups)):
            chord = groups[step]
            if len(chord) != 2 or chord[0].note.typ != chord[1].note.typ:
                break
            if chord[0].note.typ not in (Note.DRAG, Note.FLICK):
                break
            by_line = {hit.line: hit for hit in chord}
            extended = []
            for gesture in pair:
                hit = by_line.get(gesture.last.line)
                if hit is None or dist(gesture.last.pos, hit.pos) >= CHAIN_REACH:
                    break
                continuation = _append_hit(gesture, hit, areas, issues)
                if continuation is None or continuation[1] != 0:
                    if continuation is not None:
                        _issue(issues, hit.note, '双指连划需要同拍到达，这一指未能按时到达')
                    break
                extended.append(continuation[0])
            if len(extended) != 2:
                break
            pair = extended
            if not _stay_separate(*pair):
                for gesture in pair:
                    _issue(issues, gesture.last.note, '双指轨迹的间距小于一个键宽')
                break
            checked = all(
                (
                    not _overlaps_other_notes(
                        gesture,
                        nearby,
                        times,
                        times[0],
                        {note for note in other.notes if note.typ != Note.TAP},
                    )
                    for gesture, other in (pair, pair[::-1])
                )
            )
            if checked:
                approved = pair
                continue
            for gesture in pair:
                _issue(issues, gesture.last.note, '双指连划可能提前碰到其他音符')
            continue
        if approved is None:
            continue
        for gesture in approved:
            gesture.paired_start = group[0].time
            result.append(gesture)
        continue
    return result


def _plan_gestures(chart, nearby=None, issues=None):
    areas = chart.block_areas
    if nearby is None:
        nearby = _chart_hits(chart)
    times = [hit.time for hit in nearby]
    groups = [list(group) for _, group in groupby(nearby, key=(lambda hit: hit.time))]
    adjacent = {}
    for group, next_group in zip(groups, groups[1:] + [[]]):
        slides = [hit for hit in group + next_group if hit.note.typ in (Note.DRAG, Note.FLICK)]
        for hit in group:
            adjacent[hit.note] = [
                other
                for other in slides
                if other.note is not hit.note
                if dist(hit.pos, other.pos) < CHAIN_REACH
            ]
    if issues is not None:
        previous = []
        for group in groups:
            for hit in group:
                if hit.note.typ not in (Note.DRAG, Note.FLICK):
                    continue
                sources = [
                    other for other in previous + group if other is not hit if other.note.typ != Note.HOLD
                ]
                if sources:
                    if all((dist(other.pos, hit.pos) >= CHAIN_REACH for other in sources)):
                        _issue(issues, hit.note, '上一组和同拍的可接续键都相距至少三个键宽')
            previous = group
    gestures = _parallel_gestures(groups, nearby, times, areas, issues)
    claimed = {note for gesture in gestures for note in gesture.notes}
    starts = sorted(nearby, key=(lambda hit: hit.note.typ != Note.TAP))
    for hit in starts:
        if hit.note.typ == Note.HOLD or hit.note in claimed or not adjacent[hit.note]:
            continue
        initial = _start_gesture(hit, areas)
        if initial is None:
            _issue(issues, hit.note, '找不到满足屏幕边界和噪域限制的连划起手')
            continue
        gesture = _extend_gesture(initial, adjacent, claimed, nearby, times, areas, issues)
        if gesture is not None:
            gestures.append(gesture)
            claimed.update(gesture.notes)
    return gestures


def _over_capacity(base, gestures):
    starts, releases = defaultdict(list), defaultdict(list)
    for index, gesture in enumerate(gestures):
        starts[gesture.start].append(index)
        releases[gesture.release].append(index)
    contacts, reserved, rejected = set(), set(), set()
    for ms in sorted(base.keys() | starts.keys() | releases.keys()):
        reserved.difference_update(releases.get(ms, ()))
        peak = len(contacts)
        for event in base.get(ms, ()):
            if event.action == TouchAction.UP:
                contacts.discard(event.pointer)
            else:
                if event.action != TouchAction.DOWN:
                    continue
                contacts.add(event.pointer)
                peak = max(peak, len(contacts))
        reserved.update(starts.get(ms, ()))
        excess = len(reserved) + peak - MAX_POINTERS
        if not excess > 0:
            continue
        candidates = sorted(
            reserved, key=(lambda i: (gestures[i].tap_led, len(gestures[i].notes), -gestures[i].start, i))
        )
        abandoned = candidates[:excess]
        reserved.difference_update(abandoned)
        rejected.update(abandoned)
        continue
    return rejected


def _safe_slide_start(ms, point, first_free, heads, head_times, nearby, times, areas, room):
    future = heads[bisect_right(head_times, ms + 72) : bisect_right(head_times, ms + TAP_GUARD_MS)]
    if not any((_on_lane(point, hit, ms) for hit in future)):
        return
    for duration in (8, 12, 16, 20):
        start = ms - duration
        if start < first_free or not room(start, ms):
            continue
        targets = heads[
            bisect_left(head_times, start - 20) : bisect_right(head_times, start + TAP_GUARD_MS)
        ]
        slides = [
            hit
            for hit in nearby[bisect_left(times, start - 18) : bisect_right(times, ms + 18)]
            if hit.note.typ in (Note.DRAG, Note.FLICK)
        ]
        for distance in (64, 96, 128, 160, 192, 224):
            if distance > duration * 18:
                break
            for direction in range(8):
                angle = direction * radians(45)
                origin = _offset(point, (cos(angle), sin(angle)), distance)
                if _within_screen(origin):
                    if any((_on_lane(origin, hit, start) for hit in targets)):
                        continue
                path = _segment((start, origin), (ms, point), areas, 18.0)
                if path is not None:
                    if any(
                        (
                            abs(t - other.time) <= 18
                            and _on_lane(pos, other, t)
                            and not _on_lane(point, other, t)
                            for t, pos in path[:-1]
                            for other in slides
                        )
                    ):
                        continue
                    return path
        continue


def _protect_slide_starts(events, starts, nearby, areas):
    if not starts or not nearby:
        return events
    heads = [hit for hit in nearby if hit.note.typ in (Note.TAP, Note.HOLD)]
    head_times = [hit.time for hit in heads]
    times = [hit.time for hit in nearby]
    timestamps = sorted(events)
    active, last_up, peak, ending, eligible = set(), {}, {}, {}, []
    for ms in timestamps:
        peak[ms] = len(active)
        for index, event in enumerate(events[ms]):
            if event.action == TouchAction.DOWN:
                if (ms, event) in starts and event.pointer not in active:
                    first_free = max(times[0], last_up.get(event.pointer, times[0] - 1) + 1)
                    eligible.append((ms, index, event, first_free))
                active.add(event.pointer)
                peak[ms] = max(peak[ms], len(active))
            else:
                if event.action != TouchAction.UP:
                    continue
                active.discard(event.pointer)
                last_up[event.pointer] = ms
        ending[ms] = len(active)
        continue
    added, extra_counts = defaultdict(list), defaultdict(int)

    def room(begin, end):
        index = bisect_left(timestamps, begin) - 1
        for ms in range(begin, end + 1):
            if index + 1 < len(timestamps) and timestamps[index + 1] == ms:
                index += 1
            count = peak[ms] if ms in peak else ending[timestamps[index]] if index >= 0 else 0
            if count + extra_counts[ms] >= MAX_POINTERS:
                return False
        return True

    for ms, index, event, first_free in eligible:
        path = _safe_slide_start(ms, event.pos, first_free, heads, head_times, nearby, times, areas, room)
        if path is not None:
            for step, (t, pos) in enumerate(path[:-1]):
                action = TouchAction.DOWN if step == 0 else TouchAction.MOVE
                added[t].append(TouchEvent(pos, action, event.pointer))
            for t in range(path[0][0], ms + 1):
                extra_counts[t] += 1
            events[ms][index] = TouchEvent(event.pos, TouchAction.MOVE, event.pointer)
    for ms, batch in added.items():
        events.setdefault(ms, []).extend(batch)
    return events


def solve(chart, *, assignments=None, issues=None):
    nearby = _chart_hits(chart)
    gestures = _plan_gestures(chart, nearby, issues)
    for _ in range(3):
        if not gestures:
            break
        excluded = {note for gesture in gestures for note in gesture.notes}
        starts = set()
        if assignments is not None:
            assignments.clear()
        base = algo2.solve(
            chart, excluded=excluded, slide_starts=starts, extend_flicks=True, assignments=assignments
        )
        rejected = _over_capacity(base, gestures)
        if rejected:
            paired = {gestures[i].paired_start for i in rejected if gestures[i].paired_start is not None}
            if issues is not None:
                for index, gesture in enumerate(gestures):
                    if index in rejected or gesture.paired_start in paired:
                        for note in gesture.notes:
                            _issue(issues, note, '合并后的同时触点超过上限，这组手势回退')
            gestures = [
                g for i, g in enumerate(gestures) if i not in rejected if g.paired_start not in paired
            ]
            continue
        endings, movements = defaultdict(list), defaultdict(list)
        for pointer, gesture in enumerate(gestures, start=2000):
            if assignments is not None:
                for index, (note, due) in enumerate(gesture.arrivals):
                    mode = 'chain_start' if index == 0 else 'flick' if note.typ == Note.FLICK else 'chain'
                    assignments[note] = pointer, due, mode
            for timestamp, event in gesture.events(pointer):
                target = endings if event.action == TouchAction.UP else movements
                target[timestamp].append(event)
        events = {
            ms: endings.get(ms, []) + base.get(ms, []) + movements.get(ms, [])
            for ms in sorted(endings.keys() | base.keys() | movements.keys())
        }
        return _protect_slide_starts(events, starts, nearby, chart.block_areas)
    starts = set()
    if assignments is not None:
        assignments.clear()
    if issues is not None:
        for gesture in gestures:
            for note in gesture.notes:
                _issue(issues, note, '同时触点反复超过上限，本次规划使用单独分配')
    events = algo2.solve(chart, slide_starts=starts, extend_flicks=True, assignments=assignments)
    return _protect_slide_starts(events, starts, nearby, chart.block_areas)
