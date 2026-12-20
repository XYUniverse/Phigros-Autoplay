'''将 RPE / PEC 的判定时间和坐标转换为规划器的 1280×720 坐标。'''

import math
from bisect import bisect_right
from collections import defaultdict
from functools import lru_cache
from block_area import load_block_areas
from chart import Chart
from judge_line import JudgeLine
from note import Note


def _number(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError('谱面包含无效的数字')
    return number


def _beat(parts):
    whole, numerator, denominator = map(_number, parts)
    return whole + (numerator / denominator if numerator else 0)


class _Tempo:
    def __init__(self, changes):
        entries = sorted(dict(changes).items()) or [(0, 120)]
        self.beats, self.bpms = zip(*entries)
        if min(self.bpms) <= 0:
            raise ValueError('谱面包含无效的 BPM')
        self.times = [0.0]
        for index, beat in enumerate(self.beats[1:]):
            self.times.append(self.times[-1] + (beat - self.beats[index]) * 60 / self.bpms[index])
        self.origin = self._time_at(0)

    def _time_at(self, beat):
        index = max(0, bisect_right(self.beats, beat) - 1)
        return self.times[index] + (beat - self.beats[index]) * 60 / self.bpms[index]

    def seconds(self, beat, factor=1):
        seconds = (self._time_at(beat) - self.origin) * factor
        if not math.isfinite(seconds):
            raise ValueError('谱面包含无效的时间')
        return seconds


def _linear(x):
    return x


def _bounce_in(x):
    x = 1 - x
    for edge, center, base in ((1, 0, 0), (2, 1.5, 0.75), (2.5, 2.25, 0.9375), (3, 2.625, 0.984375)):
        if x < edge / 2.75:
            return 1 - (7.5625 * (x - center / 2.75) ** 2 + base)


_EASE_IN = {
    'sin': (lambda x: 1 - math.cos(x * math.pi / 2)),
    'quad': (lambda x: x**2),
    'cubic': (lambda x: x**3),
    'quart': (lambda x: x**4),
    'quint': (lambda x: x**5),
    'expo': (lambda x: 2 ** (10 * (x - 1))),
    'circ': (lambda x: 1 - math.sqrt(1 - x * x)),
    'back': (lambda x: (2.70158 * x - 1.70158) * x * x),
    'elastic': (lambda x: -(2 ** (10 * x - 10)) * math.sin((10 * x - 10.75) * 2 * math.pi / 3)),
    'bounce': _bounce_in,
}
_EASE_ORDER = (
    ('sin', 'out'),
    ('sin', 'in'),
    ('quad', 'out'),
    ('quad', 'in'),
    ('sin', 'both'),
    ('quad', 'both'),
    ('cubic', 'out'),
    ('cubic', 'in'),
    ('quart', 'out'),
    ('quart', 'in'),
    ('cubic', 'both'),
    ('quart', 'both'),
    ('quint', 'out'),
    ('quint', 'in'),
    ('expo', 'out'),
    ('expo', 'in'),
    ('circ', 'out'),
    ('circ', 'in'),
    ('back', 'out'),
    ('back', 'in'),
    ('circ', 'both'),
    ('back', 'both'),
    ('elastic', 'out'),
    ('elastic', 'in'),
    ('bounce', 'out'),
    ('bounce', 'in'),
    ('bounce', 'both'),
    ('elastic', 'both'),
)


@lru_cache(maxsize=256)
def _ease(mode, left=0.0, right=1.0):
    if not 2 <= mode < len(_EASE_ORDER) + 2:
        return _linear
    name, direction = _EASE_ORDER[mode - 2]
    ease_in = _EASE_IN[name]
    if direction == 'in':
        curve = ease_in
    elif direction == 'out':

        def curve(x):
            return 1 - ease_in(1 - x)
    else:

        def curve(x):
            if x < 0.5:
                return ease_in(x * 2) / 2
            return 1 - ease_in(2 - x * 2) / 2

    if left == 0 and right == 1 or left >= right:
        return curve
    first = curve(left)
    span = curve(right) - first
    if abs(span) < 1e-9:
        return _linear

    def clipped(x):
        return (curve(left + (right - left) * x) - first) / span

    return clipped


@lru_cache(maxsize=256)
def _bezier(x1, y1, x2, y2):
    def cubic(p1, p2, t):
        u = 1 - t
        return 3 * u * t * (u * p1 + t * p2) + t**3

    def curve(x):
        low, high = 0.0, 1.0
        for _ in range(22):
            mid = (low + high) / 2
            if cubic(x1, x2, mid) < x:
                low = mid
            else:
                high = mid
        return cubic(y1, y2, (low + high) / 2)

    return curve


class _Track:
    def __init__(self, frames):
        frames = sorted(frames, key=(lambda frame: frame[0]))
        self.times, self.values, self.curves = zip(*frames)

    def at(self, time):
        index = bisect_right(self.times, time) - 1
        if index < 0:
            return self.values[0]
        value = self.values[index]
        curve = self.curves[index]
        if curve is None or index + 1 == len(self.times) or time == self.times[index]:
            return value
        progress = (time - self.times[index]) / (self.times[index + 1] - self.times[index])
        return value + (self.values[index + 1] - value) * curve(progress)


class _Scroll:
    '''把预览的速度轨道积分成相对位置，支持变速、反向和停顿。'''

    def __init__(self, track):
        self.track = track
        self.times = tuple(sorted(set(track.times)))
        self.positions = [0.0]
        for start, end in zip(self.times, self.times[1:]):
            self.positions.append(self.positions[-1] + self._delta(start, end))

    def _delta(self, start, end):
        step = (end - start) / 8
        return step * sum((self.track.at(start + (index + 0.5) * step) for index in range(8)))

    def at(self, time):
        index = bisect_right(self.times, time) - 1
        if index < 0:
            start = self.times[0]
            return self.track.values[0] * (time - start)
        return self.positions[index] + self._delta(self.times[index], time)


class _FanLine(JudgeLine):
    def __init__(self, layers):
        super().__init__([], [], 1.875, [], [], [], [])
        self.layers = layers
        self.parent = None
        self.inherit_rotation = False
        self._last_time = None
        self._last_pose = None
        self.alpha_tracks = ()
        self.alpha_default = 1.0
        self.scroll_tracks = ()

    def _pose(self, time):
        chain = []
        line = self
        while line is not None and line._last_time != time:
            chain.append(line)
            line = line.parent
        parent_pose = line._last_pose if line is not None else (0, 0, 0)
        for line in reversed(chain):
            x, y, angle = (sum((track.at(time) for track in axis)) for axis in line.layers)
            px, py, rotation = parent_pose
            radians = math.radians(rotation)
            sine, cosine = math.sin(radians), math.cos(radians)
            parent_pose = (
                px + x * cosine - y * sine,
                py + x * sine + y * cosine,
                angle + (rotation if line.inherit_rotation else 0),
            )
            line._last_pose = parent_pose
            line._last_time = time
        return parent_pose

    def pos(self, time):
        x, y, _ = self._pose(time)
        return 640 + x, 360 + y

    def angle(self, time):
        return -self._pose(time)[2]

    def opacity(self, time):
        if self.alpha_tracks:
            return sum((track.at(time) for track in self.alpha_tracks))
        return self.alpha_default

    def floor(self, time):
        if self.scroll_tracks:
            return sum((track.at(time) for track in self.scroll_tracks))
        return time

    def add_note(self, kind, start, end, x, above, speed=1):
        if end < start or abs(start) > 2000000 or abs(end) > 2000000:
            raise ValueError('谱面包含超出可播放范围的音符时间')
        if end - start > 3600:
            raise ValueError('谱面包含超过一小时的长按音符')
        notes = self.notes_above if above else self.notes_below
        notes.append(Note(kind, start, x / 72, end - start, speed, 0))


def _rpe_track(events, seconds, scale, *, default=None):
    frames = [] if default is None else [default]
    for event in events:
        if event.get('trajectory'):
            raise ValueError('暂不支持 RPE Next 的表达式轨迹')
        start = seconds(_beat(event['startTime']))
        end = seconds(_beat(event['endTime']))
        if end < start:
            raise ValueError('RPE 判定线事件的结束早于开始')
        if event.get('bezier'):
            curve = _bezier(*map(_number, event['bezierPoints']))
        else:
            left = min(1, max(0, _number(event.get('easingLeft', 0))))
            right = min(1, max(0, _number(event.get('easingRight', 1))))
            curve = _ease(int(event.get('easingType', 1)), left, right)
        frames.extend(
            ((start, _number(event['start']) * scale, curve), (end, _number(event['end']) * scale, None))
        )
        continue
    return _Track(frames)


def _link_parents(lines, parents):
    finished = set()
    for line_index in range(len(lines)):
        path = set()
        cursor = line_index
        while cursor not in finished and cursor >= 0:
            if cursor >= len(lines) or cursor in path:
                raise ValueError('RPE 判定线的父子连接无效')
            path.add(cursor)
            cursor = parents[cursor]
        finished.update(path)
    for index, parent in enumerate(parents):
        if parent >= 0:
            lines[index].parent = lines[parent]


def parse_rpe(document, *, visuals=False):
    tempo = _Tempo(((_beat(entry['startTime']), _number(entry['bpm'])) for entry in document['BPMList']))
    raw_areas = document.get('blockAreaList', document.get('BlockAreaList')) or []
    areas = load_block_areas(raw_areas)
    if len(areas) != len(raw_areas):
        raise ValueError('RPE 谱面含有暂不支持的噪域格式')
    kinds = {1: Note.TAP, 2: Note.HOLD, 3: Note.FLICK, 4: Note.DRAG}
    axes = (('moveXEvents', 0.9481481481481482), ('moveYEvents', -0.8), ('rotateEvents', 1))
    lines, parents = [], []
    for raw in document['judgeLineList']:
        factor = _number(raw.get('bpmfactor', 1))
        if factor <= 0:
            raise ValueError('RPE 谱面包含无效的判定线 BPM 倍率')

        def seconds(beat):
            return tempo.seconds(beat, factor)

        layers = [layer for layer in raw.get('eventLayers') or [] if layer]
        line = _FanLine(
            tuple(
                (
                    [_rpe_track(layer[axis], seconds, scale) for layer in layers if layer.get(axis)]
                    for axis, scale in axes
                )
            )
        )
        if visuals:
            line.alpha_default = 0.0
            alpha_tracks = []
            for index, layer in enumerate(raw.get('eventLayers') or []):
                if layer:
                    events = layer.get('alphaEvents')
                    if events:
                        first = min((seconds(_beat(event['startTime'])) for event in events))
                        default = (0, 0, None) if index > 0 and first > 0 else None
                        alpha_tracks.append(
                            _rpe_track(events, seconds, 0.00392156862745098, default=default)
                        )
            line.alpha_tracks = alpha_tracks
            line.scroll_tracks = [
                _Scroll(_rpe_track(layer['speedEvents'], seconds, 0.2222222222222222))
                for layer in layers
                if layer.get('speedEvents')
            ]
        line.inherit_rotation = bool(raw.get('rotateWithFather', False))
        for entry in raw.get('notes') or []:
            if int(entry.get('isFake', 0)):
                continue
            if raw.get('attachUI'):
                raise ValueError('暂不支持绑定到游戏界面且带有音符的 RPE 判定线')
            kind = kinds[int(entry['type'])]
            start = seconds(_beat(entry['startTime']))
            end = seconds(_beat(entry['endTime'])) if kind == Note.HOLD else start
            x = _number(entry['positionX']) * 1280 / 1350
            speed = _number(entry.get('speed', 1)) if visuals else 1
            line.add_note(kind, start, end, x, int(entry.get('above', 1)) == 1, speed)
        lines.append(line)
        parent = raw.get('father', -1)
        parents.append(-1 if parent is None else int(parent))
        continue
    _link_parents(lines, parents)
    offset = _number((document.get('META') or {}).get('offset', 0)) / 1000
    return Chart(3, offset, sum((len(line.notes) for line in lines)), lines, areas)


def _pec_track(events):
    frames = []
    for start, end, value, curve in sorted(events, key=(lambda event: (event[1], event[0]))):
        if end < start:
            raise ValueError('PEC 判定线事件的结束早于开始')
        if frames and start < frames[-1][0]:
            start = frames[-1][0]
        if start < end:
            previous = frames[-1][1] if frames else 0
            frames.append((start, previous, curve))
        frames.append((end, value, None))
    return _Track(frames)


def parse_pec(source, *, visuals=False):
    commands = [line.split() for line in source.splitlines() if line.strip()]
    offset = _number(commands[0][0]) / 1000 - 0.15
    commands = commands[1:]
    tempo = _Tempo(((_number(args[1]), _number(args[2])) for args in commands if args[0] == 'bp'))

    def seconds(value):
        return tempo.seconds(_number(value))

    notes = defaultdict(list)
    tracks = defaultdict((lambda: ([], [], [])))
    alpha_tracks, scroll_tracks = defaultdict(list), defaultdict(list)
    kinds = {'n1': Note.TAP, 'n2': Note.HOLD, 'n3': Note.FLICK, 'n4': Note.DRAG}
    last_note = None
    for command, *args in commands:
        if command == '#' and visuals and last_note is not None and args:
            last_note[-1] = _number(args[0])
        if command in ('bp', '#', '&') or command.startswith('//'):
            continue
        if command in ('cv', 'ca', 'cf'):
            if visuals:
                line_id = int(args[0])
                start = seconds(args[1])
                if command == 'cv':
                    scroll_tracks[line_id].append((start, _number(args[2]) / 5.85, None))
                else:
                    end = start if command == 'ca' else seconds(args[2])
                    alpha_tracks[line_id].append((start, end, _number(args[-1]) / 255, _linear))
            continue
        if command not in kinds and command not in ('cp', 'cm', 'cd', 'cr'):
            raise ValueError(f'无法识别 PEC 指令 {command}')
        line_id = int(args[0])
        start = seconds(args[1])
        if command in kinds:
            kind = kinds[command]
            tail = args[2:]
            end = start
            if kind == Note.HOLD:
                end = seconds(tail[0])
                tail = tail[1:]
            last_note = None
            if not int(tail[2]):
                speed = _number(tail[4]) if visuals and len(tail) > 4 and tail[3] == '#' else 1
                last_note = [kind, start, end, _number(tail[0]) * 640 / 1024, int(tail[1]) == 1, speed]
                notes[line_id].append(last_note)
            continue
        during = command in ('cm', 'cr')
        end = seconds(args[2]) if during else start
        values = args[3:] if during else args[2:]
        curve = _ease(int(values[-1])) if during else _linear
        axes = tracks[line_id]
        if command in ('cp', 'cm'):
            axes[0].append((start, end, (_number(values[0]) / 2048 - 0.5) * 1280, curve))
            axes[1].append((start, end, (0.5 - _number(values[1]) / 1400) * 720, curve))
            continue
        axes[2].append((start, end, _number(values[0]), curve))
        continue
    lines = []
    decorative = (
        (tracks.keys() | alpha_tracks.keys() | scroll_tracks.keys()) - notes.keys() if visuals else ()
    )
    for line_id in sorted(notes) + sorted(decorative):
        line = _FanLine(tuple(([_pec_track(events)] if events else [] for events in tracks[line_id])))
        if alpha_tracks[line_id]:
            line.alpha_tracks = (_pec_track(alpha_tracks[line_id]),)
        if scroll_tracks[line_id]:
            line.scroll_tracks = (_Scroll(_Track(scroll_tracks[line_id])),)
        for note in notes[line_id]:
            line.add_note(*note)
        lines.append(line)
    return Chart(3, offset, sum((len(line.notes) for line in lines)), lines)
