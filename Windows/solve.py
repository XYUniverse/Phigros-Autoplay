from json import load, dump
from math import isfinite
from typing import IO, NamedTuple

from algo.algo_base import TouchEvent


class TouchPlan(NamedTuple):
    events: dict[int, list[TouchEvent]]
    first_note_ms: int | None
    offset_seconds: float


def export_to_json(plan: TouchPlan, out_file: IO):
    dump({
        'first_note_ms': plan.first_note_ms,
        'offset_seconds': plan.offset_seconds,
        'events': {ts: [event.to_serializable() for event in events] for ts, events in plan.events.items()},
    }, out_file)


def load_from_json(in_file: IO) -> TouchPlan:
    data = load(in_file)
    events = {
        int(ts): [TouchEvent.from_serializable(event) for event in events]
        for ts, events in data['events'].items()
    }
    first_note = data['first_note_ms']
    offset = data['offset_seconds']
    if type(first_note) is not int or not isfinite(offset):
        raise ValueError('规划缓存的时间无效')
    for batch in events.values():
        for event in batch:
            if type(event.pointer) is not int or event.pointer < 0 or not all(map(isfinite, event.pos)):
                raise ValueError('规划缓存含有无效的触摸事件')
    return TouchPlan(events, first_note, offset)
