import math
from typing import IO, List, Optional, Tuple


# 诊断统计：规划时有多少个触点位置找不到避开噪域的地方（仍按原位置发送，仅用于提示）
STATS = {'no_safe_point': 0}


def distance_of(p1: tuple[float, float], p2: tuple[float, float]):
    p1x, p1y = p1
    p2x, p2y = p2
    return math.sqrt((p2x - p1x) ** 2 + (p2y - p1y) ** 2)


def read_string_end_with_nil(f: IO) -> str:
    res = bytearray()
    while (c := f.read(1)) != b'\0':
        res += c
    return res.decode()


def div(x: float, y: float) -> float:
    """自动处理除零异常"""
    try:
        return x / y
    except ZeroDivisionError:
        return math.nan


def recalc_pos(position: tuple[float, float], sa: float, ca: float) -> tuple[float, float]:
    """重新计算坐标（垂直判定拉回屏幕）。"""
    px, py = position

    if px < 0 or px > 1280 or py < 0 or py > 720:
        sumx = sumy = 0
        x1 = px + py * div(sa, ca)
        y1 = py + px * div(ca, sa)
        x2 = px - (720 - py) * div(sa, ca)
        y2 = py - (1280 - px) * div(ca, sa)
        if 0 < x1 < 1280:
            sumx += x1
        if 0 < y1 < 720:
            sumy += y1
        if 0 < x2 < 1280:
            sumx += x2
            sumy += 720
        if 0 < y2 < 720:
            sumy += y2
            sumx += 1280
        return sumx / 2, sumy / 2
    else:
        return px, py


def _sample_offsets(max_offset: float, step: float) -> List[float]:
    """0, ±step, ±2step, ... 按距离排序（0 优先）。"""
    offsets = [0.0]
    d = step
    while d <= max_offset:
        offsets.append(d)
        offsets.append(-d)
        d += step
    return offsets


def _is_safe_point(
    x: float, y: float, t: float, areas: list, sa: float, ca: float,
    half_width: float = 0.0,
) -> Optional[Tuple[float, float]]:
    """点是否安全；half_width>0 时还要求沿判定线方向 ±half_width 也干净。"""
    from block_area import any_covers

    fx, fy = recalc_pos((x, y), sa, ca)
    if any_covers(areas, x, y, t) or any_covers(areas, fx, fy, t):
        return None
    if half_width > 0:
        # 判定线方向 (ca, sa)
        for s in (-half_width, half_width):
            wx, wy = fx + s * ca, fy + s * sa
            if any_covers(areas, wx, wy, t):
                return None
    return (fx, fy)


def _is_safe_span(
    x: float, y: float, t0: float, t1: float, areas: list, sa: float, ca: float,
    dense_step: float = 0.1, half_width: float = 0.0,
) -> Optional[Tuple[float, float]]:
    """点在 [t0,t1] 内密采全部安全。"""
    from block_area import any_covers

    fx, fy = recalc_pos((x, y), sa, ca)
    t = t0
    while t <= t1 + 1e-9:
        if any_covers(areas, x, y, t) or any_covers(areas, fx, fy, t):
            return None
        if half_width > 0:
            for s in (-half_width, half_width):
                wx, wy = fx + s * ca, fy + s * sa
                if any_covers(areas, wx, wy, t):
                    return None
        t += dense_step
    return (fx, fy)


def avoid_noise_pos(
    position: tuple[float, float],
    angle: float,
    time_sec: float,
    block_areas: list,
    max_offset: float = 600.0,
    step: float = 4.0,
    half_width: float = 24.0,
) -> tuple[float, float]:
    """沿垂直判定轴找安全触点：最长连续安全区间中点，并检查 note 半宽。"""
    from block_area import any_covers

    sa, ca = math.sin(angle), math.cos(angle)
    px, py = recalc_pos(position, sa, ca)

    if not block_areas:
        return px, py
    if not any_covers(block_areas, px, py, time_sec):
        # 原点附近半宽也干净则直接用
        ok = _is_safe_point(px, py, time_sec, block_areas, sa, ca, half_width)
        if ok is not None:
            return ok

    nx, ny = -sa, ca

    samples: List[Tuple[float, float, float]] = []
    for off in _sample_offsets(max_offset, step):
        cx = px + off * nx
        cy = py + off * ny
        safe = _is_safe_point(cx, cy, time_sec, block_areas, sa, ca, half_width)
        if safe is not None:
            samples.append((off, safe[0], safe[1]))

    if not samples:
        # 放宽半宽再试一次
        if half_width > 0:
            return avoid_noise_pos(position, angle, time_sec, block_areas,
                                   max_offset, step, half_width=0.0)
        STATS['no_safe_point'] += 1
        return px, py

    samples.sort(key=lambda s: s[0])
    best_seg = (samples[0], samples[0])
    seg_start = samples[0]
    prev = samples[0]
    longest = 0.0
    for s in samples[1:]:
        if abs(s[0] - prev[0]) <= step * 1.5:
            prev = s
            length = prev[0] - seg_start[0]
            if length > longest:
                longest = length
                best_seg = (seg_start, prev)
        else:
            seg_start = s
            prev = s

    a, b = best_seg
    mid_off = (a[0] + b[0]) / 2
    mx = px + mid_off * nx
    my = py + mid_off * ny
    result = _is_safe_point(mx, my, time_sec, block_areas, sa, ca, half_width)
    if result is not None:
        return result
    return (a[1], a[2])


def avoid_noise_pos_span(
    position: tuple[float, float],
    angle: float,
    time_start: float,
    time_end: float,
    block_areas: list,
    max_offset: float = 600.0,
    step: float = 4.0,
    half_width: float = 24.0,
) -> Optional[Tuple[float, float]]:
    """找 [time_start, time_end] 全程安全的固定触点。找不到返回 None。"""
    if not block_areas:
        sa, ca = math.sin(angle), math.cos(angle)
        return recalc_pos(position, sa, ca)

    sa, ca = math.sin(angle), math.cos(angle)
    px, py = recalc_pos(position, sa, ca)
    nx, ny = -sa, ca

    safe_samples: List[Tuple[float, float, float]] = []
    for off in _sample_offsets(max_offset, step):
        cx = px + off * nx
        cy = py + off * ny
        result = _is_safe_span(cx, cy, time_start, time_end, block_areas, sa, ca,
                              half_width=half_width)
        if result is not None:
            safe_samples.append((off, result[0], result[1]))

    if not safe_samples:
        if half_width > 0:
            return avoid_noise_pos_span(position, angle, time_start, time_end,
                                       block_areas, max_offset, step, half_width=0.0)
        return None

    safe_samples.sort(key=lambda s: s[0])
    best_seg = (safe_samples[0], safe_samples[0])
    seg_start = safe_samples[0]
    prev = safe_samples[0]
    longest = 0.0
    for s in safe_samples[1:]:
        if abs(s[0] - prev[0]) <= step * 1.5:
            prev = s
            length = prev[0] - seg_start[0]
            if length > longest:
                longest = length
                best_seg = (seg_start, prev)
        else:
            seg_start = s
            prev = s

    a, b = best_seg
    mid_off = (a[0] + b[0]) / 2
    mx = px + mid_off * nx
    my = py + mid_off * ny
    result = _is_safe_span(mx, my, time_start, time_end, block_areas, sa, ca,
                          half_width=half_width)
    if result is not None:
        return result
    mid = (a[0] + b[0]) / 2
    best = min(safe_samples, key=lambda s: abs(s[0] - mid))
    return (best[1], best[2])


def split_hold_segments(
    position: tuple[float, float],
    angle: float,
    time_start: float,
    time_end: float,
    block_areas: list,
    window: float = 0.12,
    max_offset: float = 600.0,
    step: float = 4.0,
) -> List[Tuple[float, float, Tuple[float, float]]]:
    """将 Hold 按噪域切成若干「固定安全点」时间段。

    策略：按 window 采样 avoid_noise_pos，相邻采样点位置接近则合并为一段。
    比逐段 span 搜索快得多，适合谱面规划阶段。
    """
    if not block_areas:
        sa, ca = math.sin(angle), math.cos(angle)
        pos = recalc_pos(position, sa, ca)
        return [(time_start, time_end, pos)]

    duration = time_end - time_start
    if duration <= 0:
        p = avoid_noise_pos(position, angle, time_start, block_areas, max_offset, step)
        return [(time_start, time_end, p)]

    # 先试整段（粗步长 + 无半宽，加速）
    full = avoid_noise_pos_span(position, angle, time_start, time_end,
                               block_areas, max_offset, step=12.0, half_width=0.0)
    if full is not None:
        return [(time_start, time_end, full)]

    # 按 window 采样安全点
    samples = []
    t = time_start
    while t < time_end - 1e-9:
        pos = avoid_noise_pos(position, angle, t, block_areas, max_offset, step)
        samples.append((t, pos))
        t += window
    # 终点
    pos = avoid_noise_pos(position, angle, time_end, block_areas, max_offset, step)
    samples.append((time_end, pos))

    # 合并位置接近的相邻采样
    segments = []
    seg_t0, seg_pos = samples[0][0], samples[0][1]
    for i in range(1, len(samples)):
        t, pos = samples[i]
        if abs(pos[0] - seg_pos[0]) < 6 and abs(pos[1] - seg_pos[1]) < 6:
            continue  # 同段，延伸
        # 切段
        prev_t = samples[i - 1][0]
        segments.append((seg_t0, prev_t, seg_pos))
        seg_t0, seg_pos = t, pos
    segments.append((seg_t0, time_end, seg_pos))

    # 去掉零长度
    segments = [(a, b, p) for a, b, p in segments if b > a + 1e-6]
    if not segments:
        p = avoid_noise_pos(position, angle, time_start, block_areas, max_offset, step)
        return [(time_start, time_end, p)]
    return segments


def _screen_range(position, normal):
    """沿判定线法向保留真正落在屏幕内的区间。"""
    lo, hi = -math.inf, math.inf
    for origin, direction, limit in zip(position, normal, (1279, 719)):
        if abs(direction) < 1e-12:
            if not 0 <= origin <= limit:
                return None
        else:
            a, b = -origin / direction, (limit - origin) / direction
            lo, hi = max(lo, min(a, b)), min(hi, max(a, b))
    return (lo, hi) if lo <= hi else None


def _shifted(position, normal, shift):
    return position[0] + normal[0] * shift, position[1] + normal[1] * shift


def place_touch(position, angle, ms, areas, *, duration=0, pad=4, preferred=0.0):
    """返回触点和法向位移。优先在整个触点存续窗口内找到同一个安全位置。"""
    from block_area import DEFAULT_MARGIN, any_covers, line_cut_points

    sa, ca = math.sin(angle), math.cos(angle)
    normal = (-sa, ca)
    bounds = _screen_range(position, normal)
    if bounds is None:
        px, py = recalc_pos(position, sa, ca)
        return (min(max(px, 0), 1279), min(max(py, 0), 719)), 0.0
    lo, hi = bounds
    base = min(hi, max(lo, preferred))
    start, end = ms - pad, ms + duration + pad
    stride = 1 if duration else 4
    guarded = tuple(t / 1000 for t in sorted({ms, end, *range(start, end, stride)}))
    current = (ms / 1000,)
    checks = [(guarded, DEFAULT_MARGIN)]
    if guarded != current:
        checks.append((current, DEFAULT_MARGIN))
    checks.append((current, 0))

    for times, margin in checks:
        point = _shifted(position, normal, base)
        if all(not any_covers(areas, *point, t, margin) for t in times):
            return point, base
        cuts = {lo, hi}
        for t in times:
            cuts.update(cut for cut in line_cut_points(areas, position, normal, t, margin) if lo < cut < hi)
        cuts = sorted(cuts)
        # 只有在边界之间才会改变遮挡状态。优先选择有足够余量的区间。
        intervals = sorted(zip(cuts, cuts[1:]), key=lambda band: (band[0] - band[1], abs(sum(band) / 2 - base)))
        for a, b in intervals:
            offset = (a + b) / 2
            candidate = _shifted(position, normal, offset)
            if all(not any_covers(areas, *candidate, t, margin) for t in times):
                return candidate, offset

    STATS['no_safe_point'] += 1
    return _shifted(position, normal, base), base


def hold_positions(line, note, ms, hold_ms, block_areas):
    """逐毫秒验证实际发送的触点，并尽量延续上一次安全位移。"""
    path = {}
    shift = 0.0
    for offset in range(hold_ms + 1):
        time = note.time if offset == 0 else line.time((ms + offset) / 1000)
        point = line.pos_of(note, time)
        angle = -math.radians(line.angle(time))
        path[offset], shift = place_touch(point, angle, ms + offset, block_areas, pad=4, preferred=shift)
    return path


def drag_duration(position, ms, areas, duration):
    """找不到能停够整段的黄键位置时，在噪域覆盖该触点前抬起。"""
    from block_area import any_covers

    if not areas:
        return duration
    for offset in range(1, duration):
        if any_covers(areas, *position, (ms + offset) / 1000, margin=0):
            return offset
    return duration


def flick_swipe(position, angle, ms, first, last, areas, *,
                motion=(-8, 32, 4), lengths=(160.0, 128.0, 96.0)):
    """在判定线法向上构建单向划动，并在画面边缘优先往里划。"""
    from block_area import DEFAULT_MARGIN, any_covers

    normal = (-math.sin(angle), math.cos(angle))
    bounds = _screen_range(position, normal)
    if bounds is None:
        return None

    # 移动只在 motion 指定的区间内发生，期间按采样间隔更新位置。
    # 首键同步会跳过预备事件，保留判定时刻后的大部分位移。
    motion_start, motion_end, step = motion
    duration = motion_end - motion_start
    offsets = [min(1.0, max(0.0, (offset - motion_start) // step * step / duration))
               for offset in range(first, last + 1)]
    for length in lengths:
        if bounds[1] - bounds[0] < length:
            continue
        before = length * -motion_start / duration
        candidates = set()
        for direction in (1, -1):
            lo, hi = bounds if direction > 0 else (-bounds[1], -bounds[0])
            shifts = _sample_offsets(128, 16) if areas else (0,)
            for shift in shifts:
                start = min(hi - length, max(lo, shift - before))
                candidates.add((abs(start + before), direction, start))
        for _, direction, start in sorted(candidates):
            path = [_shifted(position, normal, direction * (start + length * offset))
                    for offset in offsets]
            if all(not any_covers(areas, *point, (ms + tick) / 1000, DEFAULT_MARGIN)
                   for tick, point in enumerate(path, first)):
                return path
    return None


def flick_positions(position, angle, ms, first, last, areas, amplitude):
    """将整个 Flick 放到可用轨道上。空间不足时，先缩短振幅，再逐帧避让。"""
    from block_area import DEFAULT_MARGIN, any_covers

    normal = (-math.sin(angle), math.cos(angle))
    bounds = _screen_range(position, normal)
    ticks = range(first, last + 1)
    phases = [math.sin(offset * math.pi / 10) for offset in ticks]
    times = [(ms + offset) / 1000 for offset in ticks]
    if bounds is not None:
        for scale in (1.0, 0.72, 0.48, 0.32):
            size = amplitude * scale
            lo, hi = bounds[0] + size, bounds[1] - size
            if hi < lo:
                continue
            base = min(hi, max(lo, 0))
            candidates = {lo, hi, base, *range(math.ceil(lo), math.floor(hi) + 1, 12)}
            for center in sorted(candidates, key=lambda offset: abs(offset - base)):
                def safe(index):
                    point = _shifted(position, normal, center + size * phases[index])
                    return not any_covers(areas, *point, times[index], DEFAULT_MARGIN)

                if all(safe(i) for i in range(0, len(phases), 5)) and all(safe(i) for i in range(len(phases))):
                    return [_shifted(position, normal, center + size * phase) for phase in phases]
    return [place_touch(_shifted(position, normal, amplitude * phase), angle, ms + offset, areas, pad=0)[0]
            for offset, phase in zip(ticks, phases)]
