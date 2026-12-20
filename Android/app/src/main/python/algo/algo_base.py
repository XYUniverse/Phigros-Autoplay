from enum import Enum
from typing import NamedTuple

MAX_POINTERS = 10
DRAG_HOLD_MS = 32


class TouchAction(Enum):
    DOWN = 0
    UP = 1
    MOVE = 2

    @classmethod
    def from_str(cls, string: str) -> 'TouchAction':
        return cls._member_map_[string]


class TouchEvent(NamedTuple):
    pos: tuple[float, float]
    action: TouchAction
    pointer: int

    def __str__(self):
        x, y = self.pos
        return f'''TouchEvent<{self.pointer} {self.action.name} @ ({x:4.2f}, {y:4.2f})>'''

    def to_serializable(self):
        return {
            'pos': self.pos,
            'action': self.action.name,
            'pointer': self.pointer
        }

    @classmethod
    def from_serializable(cls, obj: dict) -> 'TouchEvent':
        x, y = obj['pos']
        return TouchEvent((x, y), TouchAction.from_str(obj['action']), obj['pointer'])
