"""噪域 (blockArea) 解析与触摸点查询 —— 按官方（Phira-Pro 所移植的）判定语义实现。

语义要点（依据 ziheng18/block-area-edit 对 Phira-Pro 噪域规则的整理，代码为本项目自行实现）：
1. 缓动：官方 easeType 0..14。1..12 是幂函数 p^n（n=(type-1)//3+2）的 In / Out / InOut，
   13=Zero（整段保持起始值，到下一关键帧才跳变），14=One（立即跳到终值）。段内使用"起点关键帧"的缓动。
2. 位置：中心 = 移动轨求值 + 锚点位移链。锚点位移链依次重放"已完成的缩放段 → 当前缩放段 →
   已完成的旋转段 → 当前旋转段"，每段绕各自事件的 anchor 缩放/旋转（anchor 相对基准矩形中心）。
3. 生效：显示区间与启停区间有交集时才阻挡触摸。
4. 触摸判定：每侧按屏幕高度的 5% 缩小普通块，扩大减算块，普通块的半尺寸最低为零。
5. 反透规则：奇数个减算块反转判定。原尺寸和调整后的尺寸都判定遮挡时，触点才被挡住。
坐标：chart 空间 x∈[-1,1]、y 向上；对外接口一律用 1280x720 像素（y 向下），换算是各向同性的。
"""

from __future__ import annotations

import bisect
import math
from collections import OrderedDict
from typing import List, Optional, Tuple

ASPECT = 16 / 9
# 触摸内缩（chart 空间）：屏幕高度的 5%，720px 高时约 36px
TOUCH_INSET = 0.05 * 2 / ASPECT
# 额外安全余量（像素）：检查点本身及其上下左右 margin 像素处，避免恰好踩在判定边界上
DEFAULT_MARGIN = 6.0


def official_ease(t: int, p: float) -> float:
    p = 0.0 if p < 0 else 1.0 if p > 1 else p
    if t == 13:
        return 0.0
    if t == 14:
        return 1.0
    if t <= 0 or t > 12:
        return p
    n = (t - 1) // 3 + 2
    minor = (t - 1) % 3
    if minor == 0:
        return p ** n
    if minor == 1:
        return 1 - (1 - p) ** n
    y = p * 2
    return (y ** n) / 2 if y < 1 else 1 - ((2 - y) ** n) / 2


def _eval_keys(times: list, vals: list, eases: list, t: float, default: float) -> float:
    """首个关键帧之前取默认值；段内用起点关键帧的缓动；最后一个关键帧之后保持末值。"""
    if not times or t < times[0]:
        return default
    i = bisect.bisect_right(times, t) - 1
    if i >= len(times) - 1:
        return vals[i]
    span = times[i + 1] - times[i]
    p = 1.0 if span <= 0 else (t - times[i]) / span
    return vals[i] + (vals[i + 1] - vals[i]) * official_ease(eases[i], p)


def _safe_div(a: float, b: float) -> float:
    return 1.0 if abs(b) < 1e-30 else a / b


def _pct_to_chart(p: dict) -> Tuple[float, float]:
    return 2 * p['x'] - 1, (2 * p['y'] - 1) / ASPECT


class BlockArea:
    subtract: bool
    enable: float
    disable: float

    def __init__(self, d: dict):
        self.subtract = bool(d.get('isSubtract', False))
        self.enable = max(float(d['enableTime']), float(d.get('appearTime', -math.inf)))
        self.disable = min(float(d['disableTime']), float(d.get('disappearTime', math.inf)))
        bl, tr = d['bottomLeftPercentage'], d['topRightPercentage']
        self.bc = ((bl['x'] + tr['x']) - 1, ((bl['y'] + tr['y']) - 1) / ASPECT)  # 基准矩形中心
        self.w0 = abs(tr['x'] - bl['x']) * 2
        self.h0 = abs(tr['y'] - bl['y']) * 2 / ASPECT

        mv = sorted(d.get('moveEvents') or [], key=lambda e: e['time'])
        sc = sorted(d.get('scaleEvents') or [], key=lambda e: e['time'])
        rt = sorted(d.get('rotateEvents') or [], key=lambda e: e['time'])
        self.mt = [float(e['time']) for e in mv]
        mpos = [_pct_to_chart(e['endPosition']) for e in mv]
        self.mx = [p[0] for p in mpos]
        self.my = [p[1] for p in mpos]
        self.mex = [int(e.get('easeTypeX', 0)) for e in mv]
        self.mey = [int(e.get('easeTypeY', 0)) for e in mv]

        self.st = [float(e['time']) for e in sc]
        self.sx = [float(e['scale']['x']) for e in sc]
        self.sy = [float(e['scale']['y']) for e in sc]
        self.widths = [self.w0 * v for v in self.sx]
        self.heights = [self.h0 * v for v in self.sy]
        self.sex = [int(e.get('easeTypeX', 0)) for e in sc]
        self.sey = [int(e.get('easeTypeY', 0)) for e in sc]
        self.sa = [self._anchor_offset(e) for e in sc]

        self.rtm = [float(e['time']) for e in rt]
        self.rv = [float(e['rotation']) for e in rt]
        self.rez = [int(e.get('easeType', 0)) for e in rt]
        self.ra = [self._anchor_offset(e) for e in rt]

    def _anchor_offset(self, e: dict) -> Tuple[float, float]:
        a = e.get('anchor')
        if not a:
            return 0.0, 0.0
        ax, ay = _pct_to_chart(a)
        return ax - self.bc[0], ay - self.bc[1]

    def is_active(self, t: float) -> bool:
        return self.enable <= t < self.disable

    def _displacement(self, t: float) -> Tuple[float, float]:
        """锚点位移链（相对基准中心的净位移，chart 空间）。"""
        px = py = 0.0
        if self.st and t >= self.st[0]:
            i = bisect.bisect_right(self.st, t) - 1
            for k in range(i):
                ax, ay = self.sa[k]
                rx = _safe_div(self.sx[k + 1], self.sx[k])
                ry = _safe_div(self.sy[k + 1], self.sy[k])
                px, py = ax + rx * (px - ax), ay + ry * (py - ay)
            cur_sx = _eval_keys(self.st, self.sx, self.sex, t, self.sx[0])
            cur_sy = _eval_keys(self.st, self.sy, self.sey, t, self.sy[0])
            ax, ay = self.sa[i]
            rx, ry = _safe_div(cur_sx, self.sx[i]), _safe_div(cur_sy, self.sy[i])
            px, py = ax + rx * (px - ax), ay + ry * (py - ay)
        if self.rtm and t >= self.rtm[0]:
            i = bisect.bisect_right(self.rtm, t) - 1
            for k in range(i):
                px, py = self._rotate_about(px, py, self.ra[k], self.rv[k + 1] - self.rv[k])
            cur = _eval_keys(self.rtm, self.rv, self.rez, t, 0.0)
            px, py = self._rotate_about(px, py, self.ra[i], cur - self.rv[i])
        return px, py

    @staticmethod
    def _rotate_about(px: float, py: float, anchor: Tuple[float, float], deg: float) -> Tuple[float, float]:
        r = math.radians(deg)
        c, s = math.cos(r), math.sin(r)
        dx, dy = px - anchor[0], py - anchor[1]
        return anchor[0] + c * dx - s * dy, anchor[1] + s * dx + c * dy

    def transform(self, t: float) -> Optional[Tuple[float, float, float, float, float]]:
        """t 时刻的 (中心x, 中心y, 宽, 高, 旋转角°)（chart 空间）；不生效返回 None。"""
        if not self.is_active(t):
            return None
        dx, dy = self._displacement(t)
        cx = _eval_keys(self.mt, self.mx, self.mex, t, self.bc[0]) + dx
        cy = _eval_keys(self.mt, self.my, self.mey, t, self.bc[1]) + dy
        if self.st:
            w = abs(_eval_keys(self.st, self.widths, self.sex, t, self.w0))
            h = abs(_eval_keys(self.st, self.heights, self.sey, t, self.h0))
        else:
            w, h = self.w0, self.h0
        rot = _eval_keys(self.rtm, self.rv, self.rez, t, 0.0)
        return cx, cy, w, h, rot

    def corners_at(self, t: float, *, inset=False, transform=None) -> Optional[List[Tuple[float, float]]]:
        """t 时刻四个角的像素坐标（1280x720，y 向下），调试/可视化用。"""
        tr = self.transform(t) if transform is None else transform
        if tr is None:
            return None
        cx, cy, w, h, rot = tr
        if inset:
            inset_delta = 2 * TOUCH_INSET * (1 if self.subtract else -1)
            w, h = w + inset_delta, h + inset_delta
        if w <= 1e-9 or h <= 1e-9:
            return None
        r = math.radians(rot)
        c, s = math.cos(r), math.sin(r)
        out = []
        for ux, uy in ((-0.5, -0.5), (0.5, -0.5), (0.5, 0.5), (-0.5, 0.5)):
            lx, ly = ux * w, uy * h
            wx, wy = cx + c * lx - s * ly, cy + s * lx + c * ly
            out.append(((wx + 1) / 2 * 1280, (1 - (wy * ASPECT + 1) / 2) * 720))
        return out


class AreaSet(list):
    """噪域列表 + 按时间分桶的索引：同一时刻只需检查可能生效的那几十个，而不是全部几百个。"""
    BUCKET = 1.0   # 秒
    LONG = 600.0   # 生效区间超过这个长度的放进"常驻"列表

    def _build(self):
        idx: dict = {}
        always = []
        for a in self:
            if a.disable <= a.enable:
                continue
            if a.disable - a.enable > self.LONG:
                always.append(a)
                continue
            for b in range(int(a.enable // self.BUCKET), int(a.disable // self.BUCKET) + 1):
                idx.setdefault(b, []).append(a)
        self._idx, self._always, self._len = idx, always, len(self)

    def candidates(self, t: float):
        if getattr(self, '_len', -1) != len(self):
            self._build()
        near = self._idx.get(int(t // self.BUCKET))
        return (near + self._always if self._always else near) if near is not None else self._always


def load_block_areas(raw_list: list | None) -> List[BlockArea]:
    areas = AreaSet()
    for d in raw_list or []:
        try:
            areas.append(BlockArea(d))
        except (KeyError, TypeError, ValueError):
            continue
    return areas


# ---- 某一时刻的阻挡体（同一时刻的多次查询只算一遍） ----
_cached_areas = None
_cache = OrderedDict()


def _prepare(areas, t: float) -> list:
    global _cached_areas
    if _cached_areas is not areas:
        _cache.clear()
        _cached_areas = areas
    if t in _cache:
        _cache.move_to_end(t)
        return _cache[t]
    cand = areas.candidates(t) if isinstance(areas, AreaSet) else areas
    out = []
    for a in cand:
        tr = a.transform(t)
        if tr is None:
            continue
        cx, cy, sx, sy, rot = tr
        if sx <= 1e-9 or sy <= 1e-9:
            continue
        r = math.radians(rot)
        sign = 1 if a.subtract else -1  # 触摸判定：普通块内缩，减算块外扩
        hxi = max(0.0, 0.5 + sign * TOUCH_INSET / sx)
        hyi = max(0.0, 0.5 + sign * TOUCH_INSET / sy)
        out.append((math.cos(r), math.sin(r), cx, cy, sx, sy, hxi, hyi, a.subtract))
    _cache[t] = out
    if len(_cache) > 128:
        _cache.popitem(last=False)
    return out


def _blocked(prep: list, x: float, y: float) -> bool:
    wx, wy = x / 1280 * 2 - 1, ((1 - y / 720) * 2 - 1) / ASPECT
    non = sub = non_i = sub_i = 0
    for c, s, cx, cy, sx, sy, hxi, hyi, is_sub in prep:
        dx, dy = wx - cx, wy - cy
        lx = abs((c * dx + s * dy) / sx)
        ly = abs((-s * dx + c * dy) / sy)
        if lx <= 0.5 and ly <= 0.5:
            if is_sub:
                sub += 1
            else:
                non = 1
        if lx <= hxi and ly <= hyi:
            if is_sub:
                sub_i += 1
            else:
                non_i = 1
    return (non != sub % 2) and (non_i != sub_i % 2)


def any_covers(areas: List[BlockArea], x: float, y: float, t: float,
               margin: float = DEFAULT_MARGIN) -> bool:
    """像素点 (x, y) 在 t 时刻的触摸是否会被噪域挡住。margin>0 时，点周围上下左右 margin 像素内也不能被挡。"""
    if not areas:
        return False
    prep = _prepare(areas, t)
    if not prep:
        return False
    if _blocked(prep, x, y):
        return True
    if margin > 0:
        return (_blocked(prep, x + margin, y) or _blocked(prep, x - margin, y)
                or _blocked(prep, x, y + margin) or _blocked(prep, x, y - margin))
    return False


def line_cut_points(areas, origin, direction, time_sec, margin):
    """触点沿指定直线移动时，保护范围内各探针进出噪域的位置。"""
    x, y = origin
    dx, dy = direction[0] / 640, -direction[1] / 640
    probes = ((0, 0), (margin, 0), (-margin, 0), (0, margin), (0, -margin)) if margin else ((0, 0),)
    for c, s, cx, cy, sx, sy, hxi, hyi, _ in _prepare(areas, time_sec):
        vx, vy = (c * dx + s * dy) / sx, (-s * dx + c * dy) / sy
        for ox, oy in probes:
            wx, wy = (x + ox) / 640 - 1 - cx, (360 - y - oy) / 640 - cy
            lx, ly = (c * wx + s * wy) / sx, (-s * wx + c * wy) / sy
            for hx, hy in ((0.5, 0.5), (hxi, hyi)):
                lower, upper = -math.inf, math.inf
                for p, v, half in ((lx, vx, hx), (ly, vy, hy)):
                    if abs(v) < 1e-12:
                        if abs(p) > half:
                            break
                        continue
                    a, b = (-half - p) / v, (half - p) / v
                    lower, upper = max(lower, min(a, b)), min(upper, max(a, b))
                else:
                    if lower <= upper:
                        yield lower
                        yield upper


def segment_hits_noise(
    areas: List[BlockArea],
    x0: float, y0: float, t0: float,
    x1: float, y1: float, t1: float,
    samples: int = 8,
    margin: float = DEFAULT_MARGIN,
) -> bool:
    """线段 (x0,y0,t0)→(x1,y1,t1) 是否穿过噪域（时空采样）。"""
    if not areas:
        return False
    n = max(2, samples)
    for i in range(n + 1):
        u = i / n
        if any_covers(areas, x0 + (x1 - x0) * u, y0 + (y1 - y0) * u, t0 + (t1 - t0) * u, margin):
            return True
    return False
