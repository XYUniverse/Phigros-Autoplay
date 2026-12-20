"""把桌面版规划器生成的事件转换成手机播放用的二进制时间轴。"""
import os
import struct
import json
from collections import defaultdict
from pathlib import Path

from algo import algo1, algo2, algo_smart
from algo.algo_base import TouchAction, TouchEvent
from chart_input import load_document, parse_document
from note import Note

_MAGIC = 0x50484931
_EVENT = struct.Struct('>iiffB')
_PLAYFIELD_WIDTH = 1280
_ALGORITHMS = {'algo1': algo1, 'algo2': algo2, 'smart': algo_smart}
_PLAYABLE = (Note.TAP, Note.DRAG, Note.HOLD, Note.FLICK)


def _write(output_path, first_note_ms, events, mirrored=False):
    temporary = str(output_path) + '.tmp'
    try:
        with open(temporary, 'wb') as stream:
            stream.write(struct.pack('>iii', _MAGIC, first_note_ms, sum(map(len, events.values()))))
            for time, batch in sorted(events.items()):
                for event in batch:
                    x, y = event.pos
                    # 翻转完整轨迹，保留规划器对噪域的避让和全部触摸时序。
                    if mirrored:
                        x = _PLAYFIELD_WIDTH - x
                    stream.write(_EVENT.pack(time, event.pointer, x, y, event.action.value))
        os.replace(temporary, output_path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _write_json(path, payload):
    temporary = path.with_suffix(path.suffix + '.tmp')
    try:
        with temporary.open('w', encoding='utf-8') as stream:
            json.dump(payload, stream, ensure_ascii=False, separators=(',', ':'))
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def chart_note_rows(chart):
    rows = [(line.seconds(note.time), index, line, note)
            for index, line in enumerate(chart.judge_lines, 1)
            for note in line.notes if note.typ in _PLAYABLE]
    rows.sort(key=lambda row: row[0])
    return rows


def _plan(chart, output_path, algorithm, mirrored, notes_path=None):
    rows = chart_note_rows(chart)
    if not rows:
        raise ValueError('谱面没有可播放的音符')
    # 手机第一版只做手动同步，点击时刻已经对齐到游戏内的首音符。
    first_note = round(rows[0][0] * 1000)
    planner = _ALGORITHMS[algorithm]
    if notes_path is None:
        _write(output_path, first_note, planner.solve(chart), mirrored)
        return

    assignments, issues = {}, defaultdict(set)
    extra = {'issues': issues} if algorithm == 'smart' else {}
    events = planner.solve(chart, assignments=assignments, **extra)
    notes = []
    for seconds, line_number, line, note in rows:
        x, y = line.pos_of(note)
        time = round(seconds * 1000)
        pointer, anchor, mode = assignments.get(note, (None, time, 'unknown'))
        reasons = sorted(issues[note]) if mode not in ('chain', 'flick') else []
        notes.append([time, note.typ, round(_PLAYFIELD_WIDTH - x if mirrored else x, 2),
                      round(y, 2), line_number, pointer, anchor, mode, reasons])
    _write(output_path, first_note, events, mirrored)
    _write_json(notes_path, {'algorithm': algorithm, 'mirrored': mirrored, 'notes': notes})


def prepare(chart_path, output_path, algorithm, mirrored=False, study_dir=None):
    document = load_document(chart_path)
    chart = parse_document(*document)
    if study_dir is None:
        _plan(chart, output_path, algorithm, mirrored)
        return
    directory = Path(study_dir)
    directory.mkdir(parents=True, exist_ok=True)
    # 缓存谱面数据和噪域，后续可离线对照 PEZ，包内的音乐和曲绘无需保留。
    _write_json(directory / 'source.json', document)
    _plan(chart, output_path, algorithm, mirrored, directory / 'notes.json')


def comparison(study_dir, algorithm, mirrored):
    if algorithm not in ('algo1', 'smart'):
        raise ValueError('无法识别对照算法')
    directory = Path(study_dir)
    plan = directory / (algorithm + '.bin')
    notes = directory / (algorithm + '.json')
    if not (plan.is_file() and notes.is_file()):
        with (directory / 'source.json').open(encoding='utf-8') as stream:
            chart = parse_document(*json.load(stream))
        _plan(chart, plan, algorithm, mirrored, notes)


def demo(output_path, count):
    if not 1 <= count <= 10:
        raise ValueError('触控自检支持 1 到 10 个触点')
    # 两行触点依次按下，保持全部触点后按相反次序抬起。
    first_note = 600
    interval = 60
    first_release = first_note + interval * (count - 1) + 800
    events = {}
    for index in range(count):
        position = (240 + 200 * (index % 5), 330 + 170 * (index // 5))
        pointer_id = 1000 + index
        events[first_note + interval * index] = [TouchEvent(position, TouchAction.DOWN, pointer_id)]
        events[first_release + interval * (count - 1 - index)] = [TouchEvent(position, TouchAction.UP, pointer_id)]
    _write(output_path, first_note, events)
