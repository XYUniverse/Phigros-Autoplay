"""谱面规划、Windows 播放缓存和诊断数据。"""

import hashlib
import json
import math
import re
from collections import defaultdict
from pathlib import Path
from tempfile import NamedTemporaryFile

from algo import algo1, algo2, algo_smart
from algo.algo_base import MAX_POINTERS, TouchAction, TouchEvent
from chart_input import load_document, parse_document
from note import Note
from solve import TouchPlan, export_to_json, load_from_json, plan_from_dict

VERSION = '1.5.8'
PLAN_VERSION = 6
PLANNERS = {'smart': ('智能（推荐）', algo_smart), 'algo2': ('激进', algo2), 'algo1': ('保守', algo1)}
ROOT = Path(__file__).resolve().parent
PLAN_DIR = ROOT / 'plans'
PLAN_NAME = re.compile(r'^(.+)\.([0-9a-f]{8,64})\.(smart|algo[12])\.(noise|nonoise|normal|mirror)\.v(\d+)\.ans\.json$')
PLAYABLE = (Note.TAP, Note.DRAG, Note.HOLD, Note.FLICK)


def plan_file(path: Path, source: bytes, algorithm: str, mirror: bool) -> Path:
    digest = hashlib.sha256(source).hexdigest()
    mode = 'mirror' if mirror else 'normal'
    # Windows 的路径长度受限，截短显示名称，完整内容哈希仍保留。
    return PLAN_DIR / f'{path.stem[:44]}.{digest}.{algorithm}.{mode}.v{PLAN_VERSION}.ans.json'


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


def chart_note_rows(chart):
    rows = [(line.seconds(note.time), index, line, note)
            for index, line in enumerate(chart.judge_lines, 1)
            for note in line.notes if note.typ in PLAYABLE]
    rows.sort(key=lambda row: row[0])
    return rows


def plan_document(document, algorithm, mirror):
    chart = parse_document(*document)
    rows = chart_note_rows(chart)
    if not rows:
        raise ValueError('谱面没有可播放的音符')
    offset = float(chart.offset or 0.0)
    if not math.isfinite(offset):
        raise ValueError('谱面的 offset 无效')
    assignments, issues = {}, defaultdict(set)
    planner = PLANNERS[algorithm][1]
    extra = {'issues': issues} if algorithm == 'smart' else {}
    events = planner.solve(chart, assignments=assignments, **extra)
    if not events:
        raise ValueError('规划器未生成触摸事件')
    if mirror:
        events = {
            timestamp: [event._replace(pos=(1280 - event.pos[0], event.pos[1])) for event in batch]
            for timestamp, batch in events.items()
        }
    notes = []
    for seconds, line_number, line, note in rows:
        time = round(seconds * 1000)
        x, y = line.pos_of(note)
        pointer, anchor, mode = assignments.get(note, (None, time, 'unknown'))
        reasons = sorted(issues[note]) if mode not in ('chain', 'flick') else []
        notes.append([time, note.typ, round(1280 - x if mirror else x, 2), round(y, 2),
                      line_number, pointer, anchor, mode, reasons])
    return TouchPlan(events, round(rows[0][0] * 1000), offset), notes


def prepare(path: Path, algorithm: str, mirror: bool) -> Path:
    document = load_document(path)
    source = json.dumps(document, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    target = plan_file(path, source, algorithm, mirror)
    try:
        read_study(target)
        return target
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        pass

    plan, notes = plan_document(document, algorithm, mirror)
    PLAN_DIR.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(mode='w', encoding='utf-8', dir=PLAN_DIR, delete=False) as stream:
            temporary = Path(stream.name)
            export_to_json(plan, stream, study={
                'title': path.stem, 'algorithm': algorithm, 'mirrored': mirror,
                'document': document, 'notes': notes,
            })
        try:
            temporary.replace(target)
        except PermissionError:
            # 两个实例可能同时写入同一份缓存。
            read_study(target)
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


def read_study(path: Path):
    with path.open(encoding='utf-8') as stream:
        payload = json.load(stream)
    plan = plan_from_dict(payload)
    study = payload.get('study')
    if study is None:
        raise ValueError('这份规划尚无诊断数据。重新选择原谱面并规划即可生成。')
    if (not plan.events or not isinstance(study, dict) or study.get('algorithm') not in PLANNERS
            or not isinstance(study.get('title'), str) or type(study.get('mirrored')) is not bool
            or not isinstance(study.get('document'), list) or len(study['document']) != 2
            or not isinstance(study.get('notes'), list) or not study['notes']
            or any(not isinstance(row, list) or len(row) != 9 for row in study['notes'])):
        raise ValueError('规划诊断缓存无效，请重新规划。')
    return plan, study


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
