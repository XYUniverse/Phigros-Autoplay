from judge_line import JudgeLine
from block_area import load_block_areas, BlockArea
from typing import List


class Chart:
    version: int
    offset: float
    notes_count: int
    judge_lines: list[JudgeLine]
    block_areas: List[BlockArea]
    has_block_areas: bool

    def __init__(self, version: int, offset: float, notes_count: int, judge_lines: list[JudgeLine],
                 block_areas: List[BlockArea] | None = None):
        self.version = version
        self.offset = offset
        self.notes_count = notes_count
        self.judge_lines = judge_lines
        self.block_areas = block_areas or []
        self.has_block_areas = bool(self.block_areas)

    @classmethod
    def from_dict(cls, d: dict):
        version = d['formatVersion']
        # formatVersion 1: move 事件坐标打包；2/3: 标准结构（3 的 speedEvents 常无 floorPosition）
        if version == 1:
            parse = JudgeLine.from_dict_v1
        elif version in (2, 3):
            parse = JudgeLine.from_dict
        else:
            # 未知版本按 3 的结构尝试，避免直接崩溃
            parse = JudgeLine.from_dict
        lines = [*map(parse, d['judgeLineList'])]
        # 部分来源的谱面 json 不含 numOfNotes，自行统计
        notes_count = d.get('numOfNotes') or sum(len(l.notes) for l in lines)
        block_areas = load_block_areas(d.get('blockAreaList', d.get('BlockAreaList')))
        return cls(version, d.get('offset', 0.), notes_count, lines, block_areas)


__all__ = ['Chart']
