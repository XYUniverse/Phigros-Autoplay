"""V1.1 谱面规划与缓存。坐标保留在 1280×720 判定区内。"""

import hashlib
import json
import math
import re
from pathlib import Path
from tempfile import NamedTemporaryFile

from algo import algo1, algo2
from algo.algo_base import MAX_POINTERS, TouchAction, TouchEvent
from chart import Chart
from note import Note
from solve import TouchPlan, export_to_json, load_from_json

PLAN_VERSION = 5
PLANNERS = {'algo2': ('激进（推荐）', algo2), 'algo1': ('保守', algo1)}
ROOT = Path(__file__).resolve().parent
PLAN_DIR = ROOT / 'plans'
PLAN_NAME = re.compile(r'^(.+)\.([0-9a-f]{8,64})\.(algo[12])\.(noise|nonoise|normal|mirror)\.v(\d+)\.ans\.json$')


def plan_file(path: Path, source: bytes, algorithm: str, mirror: bool) -> Path:
    digest = hashlib.sha256(source).hexdigest()
    mode = 'mirror' if mirror else 'normal'
    # Windows 的路径长度受限，截短显示名称，完整内容哈希仍保留。
    stem = path.stem[:44]
    return PLAN_DIR / f'{stem}.{digest}.{algorithm}.{mode}.v{PLAN_VERSION}.ans.json'


def describe_cache(path: Path) -> str:
    match = PLAN_NAME.fullmatch(path.name)
    if not match:
        return path.name
    stem, _, algorithm, mode, version = match.groups()
    label = f'{stem} · {PLANNERS[algorithm][0]}'
    if mode == 'mirror':
        label += ' · 镜像'
    if int(version) != PLAN_VERSION:
        label += ' · 旧版'
    return label


def prepare(path: Path, algorithm: str, mirror: bool) -> Path:
    source = path.read_bytes()
    target = plan_file(path, source, algorithm, mirror)
    try:
        read_plan(target)
        return target
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        pass

    chart = Chart.from_dict(json.loads(source.decode('utf-8-sig')))
    first_note = min(
        (round(line.seconds(note.time) * 1000)
         for line in chart.judge_lines for note in line.notes
         if note.typ in (Note.TAP, Note.DRAG, Note.HOLD, Note.FLICK)),
        default=None,
    )
    if first_note is None:
        raise ValueError('谱面没有可播放的音符')
    events = PLANNERS[algorithm][1].solve(chart)
    if not events:
        raise ValueError('规划器未生成触摸事件')
    if mirror:
        # 和 Android V1.1 一样，翻转完整轨迹，包括 Flick 和避开噪域的位移。
        events = {
            timestamp: [event._replace(pos=(1280 - event.pos[0], event.pos[1])) for event in batch]
            for timestamp, batch in events.items()
        }
    offset = float(chart.offset or 0.0)
    if not math.isfinite(offset):
        raise ValueError('谱面的 offset 无效')
    plan = TouchPlan(events, first_note, offset)
    PLAN_DIR.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(mode='w', encoding='utf-8', dir=PLAN_DIR, delete=False) as stream:
            temporary = Path(stream.name)
            export_to_json(plan, stream)
        try:
            temporary.replace(target)
        except PermissionError:
            # 两个实例同时规划时，另一个实例可能已经写入并正在读取同一个计划。
            read_plan(target)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return target


def read_plan(path: Path) -> TouchPlan:
    with path.open(encoding='utf-8') as stream:
        plan = load_from_json(stream)
    if plan.first_note_ms is None or not plan.events:
        raise ValueError('规划缓存没有可播放的音符')
    return plan


def test_plan(count: int) -> TouchPlan:
    if not 1 <= count <= MAX_POINTERS:
        raise ValueError('触控自检支持 1 到 10 个触点')
    first_note = 600
    interval = 60
    first_release = first_note + interval * (count - 1) + 800
    events = {}
    for index in range(count):
        pos = (240 + 200 * (index % 5), 330 + 170 * (index // 5))
        pointer = 1000 + index
        events[first_note + interval * index] = [TouchEvent(pos, TouchAction.DOWN, pointer)]
        events[first_release + interval * (count - 1 - index)] = [TouchEvent(pos, TouchAction.UP, pointer)]
    return TouchPlan(events, first_note, 0.0)
