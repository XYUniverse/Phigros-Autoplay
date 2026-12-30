"""用 Tk 查看谱面、触点轨迹与规划器对照。"""

from bisect import bisect_left, bisect_right
from collections import defaultdict
from math import cos, radians, sin
from time import perf_counter
from tkinter import BooleanVar, Canvas, DoubleVar, StringVar, ttk

import appearance
from algo.algo_base import TouchAction
from online_picker import run_job
from planning import PLANNERS, plan_document, read_study
from study_scene import Scene

NOTE_NAMES = {1: '蓝键', 2: '黄键', 3: '长按', 4: '红键'}
ASSIGNMENTS = {
    'chain_start': '连划起手',
    'chain': '沿用同一触点',
    'flick': '同一触点额外划动',
    'base': '由基础策略分配',
    'reuse': '沿用已按下的触点',
    'dropped': '触点不足，未分配',
    'unknown': '暂无触点分配记录',
}


def _time(ms):
    sign = '−' if ms < 0 else ''
    seconds, millis = divmod(abs(ms), 1000)
    return f'{sign}{seconds // 60:02d}:{seconds % 60:02d}.{millis:03d}'


class Timeline:
    def __init__(self, plan):
        self.times = sorted(plan.events)
        self.events = plan.events
        tracks = defaultdict(list)
        for ms in self.times:
            for event in self.events[ms]:
                tracks[event.pointer].append((ms, event))
        self.tracks = [(tuple(ms for ms, _ in rows), rows) for rows in tracks.values()]

    def current(self, ms):
        for times, rows in self.tracks:
            index = bisect_right(times, ms) - 1
            if index >= 0:
                t, event = rows[index]
                if event.action != TouchAction.UP or ms - t <= 90:
                    yield (
                        event.pointer,
                        event.pos,
                        1.0 if event.action != TouchAction.UP else 1 - (ms - t) / 90,
                    )

    def trails(self, ms):
        start, end = ms - 160, ms + 160
        for times, rows in self.tracks:
            left, right = bisect_left(times, start), bisect_right(times, end)
            if left == right:
                continue
            if left and rows[left - 1][1].action != TouchAction.UP:
                left -= 1
            yield rows[left:right]


def load_preview(path):
    plan, study = read_study(path)
    scene = Scene(study['document'], study['mirrored'])
    if len(study['notes']) != len(scene.rows):
        raise ValueError('诊断音符与原谱面数量不一致。请重新规划。')
    return Timeline(plan), study, scene


class StudyView:
    def __init__(self, window, spec, status, options, save):
        self.window = window
        self.options = options
        self.save = save
        self.status = status
        self.timeline, self.study, self.scene = spec
        self.notes = self.study['notes']
        self.times = tuple(note[0] for note in self.notes)
        self.begin = min(0, self.timeline.times[0], self.times[0])
        self.end = max(self.scene.end_ms(), self.timeline.times[-1])
        self.position = self.times[0]
        self.combo = 0
        self.local_center = self.position
        self.running = False
        self.clock, self.anchor = 0, self.position
        self.after = None
        self.updating = False
        self.comparison = None

        self.status.destroy()
        window.title('规划诊断 · ' + self.study['title'])
        window.resizable(True, True)
        window.geometry('960x710')
        window.minsize(770, 510)
        body = ttk.Frame(window, padding=16)
        body.pack(fill='both', expand=True)

        ttk.Label(body, text='规划诊断', style='Title.TLabel').pack(anchor='w')
        ttk.Label(body, text=self.study['title'], style='Muted.TLabel').pack(anchor='w', pady=(0, 9))
        row = ttk.Frame(body)
        row.pack(fill='x')
        ttk.Button(row, text='上一键', command=lambda: self.select(self.combo - 1)).pack(side='left')
        ttk.Button(row, text='下一键', command=lambda: self.select(self.combo + 1)).pack(
            side='left', padx=5
        )
        self.entry = StringVar(window, '1')
        number = ttk.Entry(row, textvariable=self.entry, width=8)
        number.pack(side='left', padx=(8, 3))
        number.bind('<Return>', lambda _: self.locate())
        ttk.Button(row, text='定位 Combo', command=self.locate).pack(side='left')
        self.play = ttk.Button(row, text='播放', command=self.toggle, style='Main.TButton')
        self.play.pack(side='left', padx=9)

        alt = 'algo1' if self.study['algorithm'] == 'smart' else 'smart'
        self.comparison_name = StringVar(window, PLANNERS[alt][0])
        self.choices = {PLANNERS[key][0]: key for key in PLANNERS if key != self.study['algorithm']}
        ttk.Combobox(
            row, textvariable=self.comparison_name, values=list(self.choices), state='readonly', width=12
        ).pack(side='right')
        self.compare = ttk.Button(row, text='生成对照', command=self.compare_plan)
        self.compare.pack(side='right', padx=7)

        settings = ttk.Frame(body)
        settings.pack(fill='x', pady=(8, 5))
        self.chords = BooleanVar(window, options['chords'])
        self.markers = StringVar(window, options['markers'])
        self.speed = StringVar(window, f"{options['speed'] / 100:.2f}×")
        self.speed_factor = options['speed'] / 100
        ttk.Checkbutton(settings, text='双押提示', variable=self.chords, command=self.change_options, style='Switch.TCheckbutton').pack(
            side='left'
        )
        ttk.Label(settings, text='触点显示').pack(side='left', padx=(10, 5))
        marker_box = ttk.Combobox(
            settings,
            textvariable=self.markers,
            values=('圈 + 叉', '半透明圆点'),
            state='readonly',
            width=11,
        )
        marker_box.pack(side='left')
        marker_box.bind('<<ComboboxSelected>>', self.change_options)
        ttk.Label(settings, text='倍速').pack(side='left', padx=(12, 5))
        speed_box = ttk.Combobox(
            settings,
            textvariable=self.speed,
            values=tuple(f'{n / 100:.2f}×' for n in range(50, 101, 5)),
            state='readonly',
            width=6,
        )
        speed_box.pack(side='left')
        speed_box.bind('<<ComboboxSelected>>', self.change_options)

        self.time_label = ttk.Label(body)
        self.time_label.pack(anchor='w')
        self.song_value = DoubleVar(window)
        ttk.Scale(body, from_=self.begin, to=self.end, variable=self.song_value, command=self.seek).pack(
            fill='x'
        )
        self.local_label = ttk.Label(body, style='Muted.TLabel')
        self.local_label.pack(anchor='w')
        self.local_value = DoubleVar(window)
        self.local = ttk.Scale(body, variable=self.local_value, command=self.adjust)
        self.local.pack(fill='x')

        self.plot = ttk.Frame(body)
        self.plot.pack(fill='both', expand=True, pady=(9, 0))
        self.primary, self.detail = self.add_panel(PLANNERS[self.study['algorithm']][0])
        self.notice = ttk.Label(body, wraplength=600, style='Muted.TLabel')
        self.notice.pack(fill='x')
        window.bind('<Destroy>', self.on_close)
        self.select(0)

    def add_panel(self, title):
        panel = ttk.Frame(self.plot, padding=(0, 0, 5, 0))
        panel.pack(side='left', fill='both', expand=True)
        ttk.Label(panel, text=title, style='Section.TLabel').pack(anchor='w', pady=(0, 5))
        canvas = Canvas(
            panel, background=appearance.PLOT_MARGIN, autostyle=False, highlightthickness=0, width=285, height=174
        )
        canvas.pack(fill='both', expand=True)
        summary = ttk.Label(panel, wraplength=290, justify='left', style='Muted.TLabel')
        summary.pack(fill='x', pady=(3, 4))
        canvas.bind('<Configure>', lambda _: self.redraw())
        return canvas, summary

    def change_options(self, _=None):
        speed = round(float(self.speed.get().rstrip('×')) * 100)
        if self.running:
            self.move_clock()
            self.anchor, self.clock = self.position, perf_counter()
        self.speed_factor = speed / 100
        self.options.update(chords=self.chords.get(), markers=self.markers.get(), speed=speed)
        self.save()
        self.redraw()

    def select(self, index):
        self.pause()
        self.combo = min(len(self.notes) - 1, max(0, index))
        self.entry.set(str(self.combo + 1))
        self.position = self.local_center = self.times[self.combo]
        self.notice.configure(text='')
        self.redraw()

    def locate(self):
        try:
            combo = int(self.entry.get())
            if not 1 <= combo <= len(self.notes):
                raise ValueError
        except ValueError:
            self.notice.configure(text=f'请输入 1 至 {len(self.notes)} 的 Combo 编号。')
            return
        self.select(combo - 1)

    def seek(self, value):
        if self.updating:
            return
        self.pause()
        self.position = self.local_center = round(float(value))
        self.choose_nearest()
        self.redraw()

    def adjust(self, value):
        if self.updating or self.running:
            return
        self.position = round(float(value))
        self.redraw()

    def choose_nearest(self):
        index = min(len(self.times) - 1, bisect_left(self.times, self.position))
        if index > 0 and self.position - self.times[index - 1] < self.times[index] - self.position:
            index -= 1
        if self.times[self.combo] != self.times[index]:
            self.combo = index
            self.entry.set(str(index + 1))

    def toggle(self):
        if self.running:
            self.pause()
            self.redraw()
            return
        if self.position >= self.end:
            self.position = self.begin
        self.anchor, self.clock = self.position, perf_counter()
        self.running = True
        self.play.configure(text='暂停')
        self.local.state(['disabled'])
        self.local_label.configure(style='Disabled.TLabel')
        self.tick()

    def pause(self):
        if self.after is not None:
            self.window.after_cancel(self.after)
            self.after = None
        if self.running:
            self.running = False
            self.local_center = self.position
            self.local.state(['!disabled'])
            self.local_label.configure(style='Muted.TLabel')
            self.play.configure(text='播放')

    def on_close(self, event):
        if event.widget == self.window and self.after is not None:
            self.window.after_cancel(self.after)
            self.after = None

    def move_clock(self):
        self.position = min(
            self.end, self.anchor + round((perf_counter() - self.clock) * self.speed_factor * 1000)
        )
        self.choose_nearest()

    def tick(self):
        self.after = None
        self.move_clock()
        if self.position >= self.end:
            self.pause()
        self.redraw()
        if self.running:
            # 给鼠标与键盘事件留出时间，避免复杂画面连续占用事件循环。
            self.after = self.window.after(33, self.tick)

    def compare_plan(self):
        algorithm = self.choices[self.comparison_name.get()]
        self.compare.state(['disabled'])
        self.notice.configure(text='正在生成对照…')

        def done(result):
            self.compare.state(['!disabled'])
            alternate, notes = result
            if [row[:2] for row in notes] != [row[:2] for row in self.notes]:
                self.notice.configure(text='对照规划和当前谱面的音符不一致。')
                return
            if self.comparison:
                self.comparison[0].master.destroy()
            canvas, summary = self.add_panel('对照 · ' + PLANNERS[algorithm][0])
            self.comparison = canvas, summary, Timeline(alternate), notes
            self.notice.configure(text='')
            self.redraw()

        def failed(exc):
            self.compare.state(['!disabled'])
            self.notice.configure(text=f'无法生成算法对照。{exc}')

        run_job(
            self.window,
            lambda: plan_document(self.study['document'], algorithm, self.study['mirrored']),
            done,
            failed,
        )

    def redraw(self):
        self.updating = True
        try:
            self.song_value.set(self.position)
            self.time_label.configure(text=f'整曲时间  {_time(self.position)} / {_time(self.end)}')
            if not self.running:
                self.local.configure(
                    from_=max(self.begin, self.local_center - 420),
                    to=min(self.end, self.local_center + 420),
                )
                self.local_value.set(self.position)
                self.local_label.configure(text=f'附近微调  {self.position - self.local_center:+d} ms')
        finally:
            self.updating = False
        scene = self.scene.frame(self.position, self.combo + 1)
        self.render(self.primary, self.detail, self.timeline, self.notes, scene)
        if self.comparison:
            self.render(*self.comparison, scene)

    def render(self, canvas, detail, timeline, notes, scene):
        lines, keys, noise = scene
        width, height = canvas.winfo_width(), canvas.winfo_height()
        scale = min(width / 1280, height / 720)
        left, top = (width - 1280 * scale) / 2, (height - 720 * scale) / 2

        def point(x, y):
            return left + x * scale, top + y * scale

        canvas.delete('all')
        background = appearance.PLOT_BACKGROUND
        canvas.create_rectangle(*point(0, 0), *point(1280, 720), fill=background, outline=appearance.BORDER)
        for x in range(160, 1280, 160):
            canvas.create_line(*point(x, 0), *point(x, 720), fill=appearance.PLOT_GRID)
        for y in range(120, 720, 120):
            canvas.create_line(*point(0, y), *point(1280, y), fill=appearance.PLOT_GRID)
        for subtract, outline, inset in noise:
            color = appearance.SUBTRACT if subtract else appearance.NOISE
            edge = appearance.blend(color, background, 174 if subtract else 168)
            if len(outline) >= 6:
                polygon = [v for i in range(0, len(outline), 2) for v in point(*outline[i : i + 2])]
                canvas.create_polygon(
                    *polygon, fill='' if subtract else appearance.blend(color, background, 88), outline=edge
                )
            if len(inset) >= 6:
                border = [v for i in range(0, len(inset), 2) for v in point(*inset[i : i + 2])]
                canvas.create_polygon(*border, fill='', outline=edge, dash=(3, 3))
        for x, y, angle, opacity in lines:
            if opacity <= 0.01:
                continue
            direction = radians(angle)
            dx, dy = 585 * cos(direction), 585 * sin(direction)
            canvas.create_line(
                *point(x - dx, y - dy),
                *point(x + dx, y + dy),
                fill=appearance.blend(appearance.PLOT_LINE, background, round(opacity * 255)),
                width=2,
            )
        for combo, kind, x, y, angle, tail_x, tail_y, fade, chord in keys:
            if not (-130 <= x <= 1410 and -130 <= y <= 850):
                if kind != 3 or not (-130 <= tail_x <= 1410 and -130 <= tail_y <= 850):
                    continue
            color = appearance.NOTE_COLORS.get(kind, appearance.TEXT)
            selected = combo == self.combo + 1
            alpha = round(max(0, min(1, fade)) * (255 if selected else 215))
            direction = radians(angle)
            dx, dy = 44 * cos(direction), 44 * sin(direction)
            key_line = (*point(x - dx, y - dy), *point(x + dx, y + dy))
            if kind == 3:
                canvas.create_line(
                    *point(x, y),
                    *point(tail_x, tail_y),
                    fill=appearance.blend(color, background, alpha // 2),
                    width=max(2, 26 * scale),
                )
            if chord and self.chords.get():
                canvas.create_line(
                    *key_line,
                    fill=appearance.blend(appearance.CHORD, background, alpha),
                    width=max(4, 20 * scale),
                )
            if selected:
                canvas.create_line(*key_line, fill=appearance.SELECTED_NOTE, width=max(3, 15 * scale))
            canvas.create_line(
                *key_line, fill=appearance.blend(color, background, alpha), width=max(2, 9 * scale)
            )

        ms, kind, _, _, line, pointer, anchor, mode, reasons = notes[self.combo]
        dots = self.markers.get() == '半透明圆点'
        colors = appearance.POINTER_COLORS
        if not dots:
            for rows in timeline.trails(self.position):
                previous = None
                for time, event in rows:
                    x, y = point(*event.pos)
                    color = colors[event.pointer % len(colors)]
                    selected = event.pointer == pointer
                    future = time > self.position
                    alpha = (105 if selected else 70) if future else (255 if selected else 165)
                    if previous is not None and event.action != TouchAction.DOWN:
                        canvas.create_line(
                            *previous,
                            x,
                            y,
                            fill=appearance.blend(color, background, alpha),
                            width=2 if selected else 1,
                        )
                    mark = appearance.blend(color, background, 120 if future else 230)
                    if event.action == TouchAction.DOWN:
                        canvas.create_oval(x - 3, y - 3, x + 3, y + 3, fill=mark, outline='')
                    elif event.action == TouchAction.UP:
                        canvas.create_line(x - 3, y - 3, x + 3, y + 3, fill=mark)
                        canvas.create_line(x - 3, y + 3, x + 3, y - 3, fill=mark)
                    previous = None if event.action == TouchAction.UP else (x, y)
        for contact, pos, opacity in timeline.current(self.position):
            if not dots and opacity < 1:
                continue
            x, y = point(*pos)
            r = max(3, 14 * scale)
            color = colors[contact % len(colors)]
            fill = appearance.blend(
                color, background, round(opacity * (170 if contact == pointer else 140))
            )
            canvas.create_oval(
                x - r,
                y - r,
                x + r,
                y + r,
                outline='' if dots else color,
                fill=fill if dots else '',
                width=2,
            )

        assigned = ASSIGNMENTS.get(mode, mode)
        if pointer is not None:
            assigned += f' · 触点 {pointer} · {anchor - ms:+d} ms'
        text = (
            f'Combo {self.combo + 1}/{len(notes)} · {NOTE_NAMES.get(kind, kind)} · '
            f'{_time(ms)} · 判定线 {line}\n{assigned}'
        )
        if reasons:
            text += '\n' + '；'.join(reasons)
        if detail.cget('text') != text:
            detail.configure(text=text)
