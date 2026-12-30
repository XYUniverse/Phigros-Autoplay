"""Phigros Autoplay Windows。"""

import configparser
import ctypes
import math
import sys
import traceback
from pathlib import Path
from queue import Empty, SimpleQueue
from tempfile import NamedTemporaryFile
from threading import Thread
from time import perf_counter
from tkinter import (
    BooleanVar, Canvas, DoubleVar, IntVar, Listbox, PhotoImage, StringVar, Tk, Toplevel,
    TclError, filedialog, messagebox, simpledialog, ttk,
)

from PIL import Image, ImageColor, ImageDraw, ImageTk

import appearance

from online_picker import online_picker, run_job
from planning import PLAN_NAME, PLANNERS, PLAN_DIR, ROOT, VERSION, describe_cache, prepare, read_plan, test_plan
from study_view import StudyView, load_preview
from playback import PlaybackOptions, PlaybackSession

CACHE_FILE = ROOT / 'cache'


def _space_down():
    return sys.platform == 'win32' and bool(ctypes.windll.user32.GetAsyncKeyState(0x20) & 0x8000)


class App:
    def __init__(self, root):
        self.root = root
        appearance.apply_theme(root)
        appearance.style_window(root)
        root.title(f'Phigros Autoplay · Windows V{VERSION}')
        root.minsize(520, 415)
        self.icon = PhotoImage(master=root, file=ROOT / 'app_icon.png')
        self.credits_icon = self.icon.subsample(max(1, self.icon.width() // 78))
        root.iconphoto(True, self.credits_icon)
        self.chart_title = ''
        self.last_plan_name = ''
        self.chart = None
        self.planned = None
        self.planning = False
        self.closing = False
        self.session = None
        self.overlay = None
        self.is_playing = False
        self.space_was_down = _space_down()
        self.last_toggle = 0.0
        self.results = SimpleQueue()

        self.algorithm = StringVar(root, 'smart')
        self.mirror = BooleanVar(root, False)
        self.manual_first = BooleanVar(root, False)
        self.show_name = BooleanVar(root, True)
        self.show_markers = BooleanVar(root, False)
        self.marker_opacity = IntVar(root, 55)
        self.marker_radius = IntVar(root, 30)
        self.study_options = {'chords': True, 'markers': '圈 + 叉', 'speed': 100}
        self.delay_sync = BooleanVar(root, False)
        self.delay = DoubleVar(root, 1.95)
        self._load_settings()

        body = ttk.Frame(root, padding=20)
        body.pack(fill='both', expand=True)
        header = ttk.Frame(body)
        header.pack(fill='x')
        ttk.Label(header, text='Phigros Autoplay', style='Title.TLabel').pack(side='left')
        self.settings_button = ttk.Button(header, text='设置', command=self._settings)
        self.settings_button.pack(side='right')
        ttk.Label(body, text='谱面规划', style='Section.TLabel').pack(anchor='w', pady=(19, 5))
        form = ttk.Frame(body, padding=14, style='Card.TFrame')
        form.pack(fill='x', pady=(0, 14))
        sources = ttk.Frame(form, style='Card.TFrame')
        sources.pack(fill='x')
        self.planning_controls = []
        for label, command in (
            ('在线选择谱面', self._choose_online), ('选择本地谱面', self._choose),
            ('打开已规划谱面', lambda: self._manage_plans(self.root, select_plan=True)),
        ):
            button = ttk.Button(sources, text=label, command=command, style='Row.TButton')
            button.pack(fill='x', pady=2)
            self.planning_controls.append(button)
        self.selection = ttk.Label(form, text='尚未选择谱面', wraplength=450, style='Card.Accent.TLabel')
        self.selection.pack(fill='x', pady=(8, 8))
        ttk.Separator(form).pack(fill='x', pady=(0, 9))
        ttk.Label(form, text='规划算法', style='Card.Muted.TLabel').pack(anchor='w', pady=(0, 4))
        choices = ttk.Frame(form, style='Card.TFrame')
        choices.pack(fill='x', pady=(0, 6))
        for algorithm, (label, _) in PLANNERS.items():
            item = ttk.Radiobutton(choices, text=label, value=algorithm, variable=self.algorithm,
                                   command=self._invalidate, style='Card.TRadiobutton')
            item.pack(side='left', padx=(0, 14))
            self.planning_controls.append(item)
        mirror = ttk.Checkbutton(form, text='镜像模式', variable=self.mirror, command=self._invalidate,
                                 style='Card.Switch.TCheckbutton')
        mirror.pack(fill='x', pady=(0, 8))
        self.planning_controls.append(mirror)
        self.plan_button = ttk.Button(form, text='规划谱面', command=self._prepare, style='Main.TButton')
        self.plan_button.pack(fill='x')

        commands = ttk.Frame(body)
        commands.pack(fill='x')
        self.start_button = ttk.Button(commands, text='开始', command=self._start_chart, style='Main.TButton')
        self.start_button.pack(side='left', fill='x', expand=True)
        self.study_button = ttk.Button(commands, text='查看规划诊断', command=self._study)
        self.study_button.pack(side='left', padx=(8, 0), fill='x', expand=True)
        self.status = ttk.Label(body, text='选择谱面后，确认镜像选项，再点击「规划谱面」。',
                                wraplength=450, justify='left', style='Muted.TLabel')
        self.status.pack(fill='x', pady=(10, 0))
        root.protocol('WM_DELETE_WINDOW', self._close)
        root.bind_all('<space>', self._space_key)
        if self.last_plan_name and (PLAN_DIR / self.last_plan_name).is_file():
            self._use_cached(PLAN_DIR / self.last_plan_name)
        else:
            self.last_plan_name = ''
            self._refresh_controls()
        root.after(16, self._poll)

    def _load_settings(self):
        cfg = configparser.ConfigParser(interpolation=None)
        try:
            cfg.read(CACHE_FILE, encoding='utf-8')
        except (OSError, UnicodeError, configparser.Error):
            return
        saved = cfg.get('cache', 'last_plan', fallback='')
        if saved == Path(saved).name and saved.endswith('.ans.json'):
            self.last_plan_name = saved
        algorithm = cfg.get('cache', 'algo', fallback='smart')
        if algorithm in PLANNERS:
            self.algorithm.set(algorithm)
        for key, variable in (
            ('start_manual', self.manual_first), ('show_chart', self.show_name),
            ('show_markers', self.show_markers), ('delay_sync', self.delay_sync),
        ):
            try:
                variable.set(cfg.getboolean('cache', key, fallback=variable.get()))
            except ValueError:
                continue
        try:
            offset = cfg.getfloat('cache', 'offset', fallback=self.delay.get())
            if math.isfinite(offset):
                self.delay.set(offset)
        except ValueError:
            pass
        for key, variable, low, high in (
            ('marker_opacity', self.marker_opacity, 0, 100),
            ('marker_radius', self.marker_radius, 5, 50),
        ):
            try:
                variable.set(min(high, max(low, cfg.getint('cache', key, fallback=variable.get()))))
            except ValueError:
                continue
        try:
            self.study_options['chords'] = cfg.getboolean('cache', 'study_chords', fallback=True)
        except ValueError:
            pass
        try:
            speed = cfg.getint('cache', 'study_speed', fallback=100)
            if speed in range(50, 101, 5):
                self.study_options['speed'] = speed
        except ValueError:
            pass
        markers = cfg.get('cache', 'study_markers', fallback='圈 + 叉')
        if markers in ('圈 + 叉', '半透明圆点'):
            self.study_options['markers'] = markers

    def _save_settings(self):
        cfg = configparser.ConfigParser(interpolation=None)
        try:
            offset = self.delay.get()
            if not math.isfinite(offset):
                raise ValueError
        except (TclError, ValueError):
            offset = 1.95
            self.delay.set(offset)
        cfg['cache'] = {
            'offset': str(offset), 'algo': self.algorithm.get(),
            'start_manual': str(self.manual_first.get()), 'show_chart': str(self.show_name.get()),
            'show_markers': str(self.show_markers.get()), 'delay_sync': str(self.delay_sync.get()),
            'marker_opacity': str(self.marker_opacity.get()), 'marker_radius': str(self.marker_radius.get()),
            'study_chords': str(self.study_options['chords']), 'study_speed': str(self.study_options['speed']),
            'study_markers': self.study_options['markers'],
            'last_plan': self.last_plan_name,
        }
        tmp = None
        try:
            with NamedTemporaryFile(mode='w', encoding='utf-8', delete=False, dir=CACHE_FILE.parent) as stream:
                tmp = Path(stream.name)
                cfg.write(stream)
            tmp.replace(CACHE_FILE)
        except OSError as exc:
            print(f'无法保存设置：{exc}', file=sys.stderr)
        finally:
            if tmp:
                tmp.unlink(missing_ok=True)

    def _refresh_controls(self):
        busy = self.planning or self.session is not None or self.closing
        for control in self.planning_controls:
            control.configure(state='disabled' if busy else 'normal')
        self.plan_button.configure(state='normal' if self.chart and not busy else 'disabled')
        self.start_button.configure(state='normal' if self.planned and not busy else 'disabled')
        self.study_button.configure(state='normal' if self.planned and not busy else 'disabled')
        self.settings_button.configure(state='disabled' if busy else 'normal')

    def _invalidate(self):
        self.planned = None
        if self.chart:
            self.status.configure(text='点「规划谱面」应用当前选项。')
        else:
            self.selection.configure(text='尚未选择谱面')
            self.status.configure(text='选择在线或本地谱面，或打开已规划谱面。')
        self._refresh_controls()

    def _choose(self):
        filename = filedialog.askopenfilename(
            parent=self.root, filetypes=[('谱面文件', ('*.json', '*.pec', '*.pez', '*.zip')), ('所有文件', '*.*')],
        )
        if filename:
            self._select_chart(Path(filename))

    def _choose_online(self):
        online_picker(self._dialog('在线选择谱面'), self._select_chart)

    def _select_chart(self, path):
        self.chart = path
        self.chart_title = path.stem
        self.selection.configure(text=f'已选择 {path.name}')
        self._invalidate()
        self.status.configure(text='确认镜像模式后，点「规划谱面」。')

    def _use_cached(self, path):
        self.chart = None
        self.planned = path
        parts = PLAN_NAME.fullmatch(path.name)
        self.chart_title = parts[1] if parts else path.name.removesuffix('.ans.json')
        if parts:
            self.algorithm.set(parts[3])
            self.mirror.set(parts[4] == 'mirror')
        self.selection.configure(text=describe_cache(path))
        self.status.configure(text='已保存的规划已就绪。')
        if self.last_plan_name != path.name:
            self.last_plan_name = path.name
            self._save_settings()
        self._refresh_controls()

    def _study(self):
        if not self.planned:
            return
        path = self.planned
        window = self._dialog('规划诊断')
        status = ttk.Label(window, text='正在读取规划…', padding=15, wraplength=420, style='Muted.TLabel')
        status.pack(fill='both', expand=True)
        run_job(window, lambda: load_preview(path),
                lambda preview: StudyView(window, preview, status, self.study_options, self._save_settings),
                lambda exc: status.configure(text=f'无法查看规划诊断。{exc}'))

    def _prepare(self):
        if self.planning or self.session or not self.chart:
            return
        self.planned = None
        self.planning = True
        self.status.configure(text='正在规划谱面…')
        self._refresh_controls()
        chart, algorithm, mirror = self.chart, self.algorithm.get(), self.mirror.get()
        self._save_settings()

        def work():
            try:
                self.results.put((prepare(chart, algorithm, mirror), None))
            except Exception as exc:
                traceback.print_exc()
                self.results.put((None, str(exc)))

        Thread(target=work, name='phigros-planner', daemon=True).start()

    def _start_chart(self):
        if not self.planned or self.session:
            return
        if not self.planned.is_file():
            self._invalidate()
            self.status.configure(text='当前规划已删除。点「规划谱面」可重新生成。')
            return
        self._save_settings()
        options = PlaybackOptions(
            manual_first=self.manual_first.get(),
            show_markers=self.show_markers.get(),
            resume_delay=self.delay.get() if self.delay_sync.get() else None,
        )
        self._open_overlay(self.planned, options)

    def _open_overlay(self, plan, options):
        window = self.overlay = Toplevel(self.root, padx=12, pady=10)
        appearance.style_window(window)
        window.title('Phigros Autoplay · ' + ('触控自检' if options.test_count else '控制窗'))
        window.attributes('-topmost', True)
        window.protocol('WM_DELETE_WINDOW', self._stop)
        window.resizable(False, False)
        buttons = ttk.Frame(window)
        buttons.pack(fill='x')
        self.overlay_start = ttk.Button(buttons, text='开始', state='disabled', command=self._start_playback,
                                        style='Ready.TButton')
        self.overlay_start.pack(side='left')
        self.overlay_mode = ttk.Button(buttons, command=self._toggle_manual, style='Overlay.TButton')
        ttk.Button(buttons, text='关闭', command=self._stop).pack(side='right', padx=(10, 0))
        if self.show_name.get() and not options.test_count:
            name = self.chart_title + (' · 镜像' if self.mirror.get() else '')
            ttk.Label(window, text=name, wraplength=352).pack(fill='x', pady=(8, 0))
        self.overlay_status = ttk.Label(window, text='正在连接手机…', wraplength=352, style='Muted.TLabel')
        self.overlay_status.pack(fill='x', pady=(8, 0))
        self.preview = None
        if options.show_markers:
            self.marker_icon = self._marker_image()
            self.preview = Canvas(window, width=352, height=184, background=appearance.MARKER_PREVIEW, autostyle=False,
                                  highlightthickness=0)
            self.preview.pack(pady=(8, 0))
        self.nudge_row = ttk.Frame(window)
        if not options.test_count:
            ttk.Label(self.nudge_row, text='时序微调').pack(side='left', padx=(0, 6))
            for label, delta in (('提前 10 ms', -0.01), ('延后 10 ms', 0.01)):
                ttk.Button(self.nudge_row, text=label,
                           command=lambda value=delta: self.session.command('nudge', value)).pack(side='left', padx=3)
        self.marker_frame = None
        self.space_was_down = _space_down()
        self.session = PlaybackSession(plan, options)
        self._refresh_controls()

    def _start_playback(self):
        if self.session and not self.is_playing:
            self.overlay_start.configure(state='disabled')
            self.session.command('start', perf_counter())

    def _toggle_manual(self):
        now = perf_counter()
        if self.session and self.is_playing and not self.session.options.test_count and now - self.last_toggle >= 0.25:
            self.last_toggle = now
            self.session.command('manual')

    def _space_key(self, _):
        if not self.is_playing:
            return None
        if sys.platform != 'win32':
            self._toggle_manual()
        return 'break'

    def _show_mode(self, manual):
        self.overlay_mode.configure(text='切换程序' if manual else '切换手动')
        self.overlay_status.configure(text='手动击打中' if manual else '程序击打中')

    def _stop(self):
        if self.session:
            self.session.cancel()
            self.overlay.withdraw()
            self.status.configure(text='正在停止并清理触点…')

    def _draw_preview(self):
        if not self.preview or self.marker_frame == self.session.preview:
            return
        self.marker_frame = self.session.preview
        size, contacts = self.marker_frame
        width, height = size
        self.preview.delete('all')
        if not width or not height:
            return
        scale = min(352 / width, 184 / height)
        left, top = (352 - width * scale) / 2, (184 - height * scale) / 2
        self.preview.create_rectangle(left, top, left + width * scale, top + height * scale,
                                      outline=appearance.BORDER)
        for x, y in contacts:
            x, y = left + x * scale, top + y * scale
            self.preview.create_image(x, y, image=self.marker_icon)

    def _poll(self):
        try:
            self.planned, error = self.results.get_nowait()
        except Empty:
            pass
        else:
            self.planning = False
            if self.planned:
                self.last_plan_name = self.planned.name
                self._save_settings()
            self.status.configure(text=f'规划失败：{error}' if error is not None else
                                  ('镜像谱面已就绪。' if self.mirror.get() else '谱面已就绪。'))
            self._refresh_controls()

        while self.session:
            try:
                event, value = self.session.messages.get_nowait()
            except Empty:
                break
            if event == 'ready':
                self.overlay_start.configure(state='normal' if value and not self.session.stop.is_set() else 'disabled')
                if self.session.options.test_count:
                    text = '手机自检页面已就绪。' if value else '请在手机浏览器打开触控自检页面。'
                elif self.session.options.resume_delay is not None:
                    text = '请在游戏中暂停，再点「开始」恢复演奏。' if value else '请切到手机上的 Phigros。'
                else:
                    text = '首个音符到判定线时，点「开始」。' if value else '请切到手机上的 Phigros。'
                if not value and self.status.cget('text').startswith('已停止：'):
                    text = f"{self.status.cget('text')}。切回原应用后可重新开始。"
                self.overlay_status.configure(text=text)
            elif event == 'start_rejected':
                self.overlay_start.configure(state='normal' if value else 'disabled')
            elif event == 'playing':
                self.is_playing = True
                self.overlay_start.configure(text='停止', state='normal', command=self.session.halt,
                                             style='Stop.TButton')
                if self.session.options.test_count:
                    self.overlay_status.configure(text='自检进行中，请勿触碰手机屏幕。')
                else:
                    self.overlay_mode.pack(side='left')
                    self.nudge_row.pack(fill='x', pady=(8, 0))
                    self._show_mode(value)
            elif event == 'stopped':
                self.is_playing = False
                self.overlay_start.configure(text='开始', state='disabled', command=self._start_playback,
                                             style='Ready.TButton')
                self.overlay_mode.pack_forget()
                self.nudge_row.pack_forget()
                self.status.configure(text=value)
            elif event == 'mode':
                self._show_mode(value)
            elif event == 'finished':
                self.overlay.destroy()
                self.overlay = self.session = self.preview = None
                self.is_playing = False
                self.status.configure(text=value)
                self._refresh_controls()

        if self.session:
            down = _space_down()
            if down and not self.space_was_down:
                self._toggle_manual()
            self.space_was_down = down
            self._draw_preview()
        elif self.closing:
            self.root.destroy()
            return
        self.root.after(16, self._poll)

    def _marker_image(self):
        radius = max(1, round(self.marker_radius.get() * 0.27))
        opacity = round(255 * self.marker_opacity.get() / 100)
        size = radius * 2 + 1
        dot = Image.new('RGBA', (size, size))
        rim = max(1, round(radius / 8))
        draw = ImageDraw.Draw(dot)
        draw.ellipse((0, 0, size - 1, size - 1), fill=(*ImageColor.getrgb(appearance.SURFACE), opacity))
        draw.ellipse((rim, rim, size - 1 - rim, size - 1 - rim),
                     fill=(*ImageColor.getrgb(appearance.TEXT), opacity))
        return ImageTk.PhotoImage(dot, master=self.root)

    def _settings(self):
        win = self._dialog('设置', align_to_parent=True)
        body = ttk.Frame(win, padding=16)
        body.pack(fill='both', expand=True)
        ttk.Label(body, text='显示与触点', style='Section.TLabel').pack(anchor='w', pady=(0, 5))
        ttk.Checkbutton(body, text='显示谱面名称', variable=self.show_name,
                        command=self._save_settings, style='Switch.TCheckbutton').pack(fill='x', pady=4)
        markers = ttk.LabelFrame(body, text='触点显示', padding=8)
        markers.pack(fill='x', pady=4)
        ttk.Checkbutton(markers, text='显示触点', variable=self.show_markers,
                        command=lambda: marker_changed(), style='Card.Switch.TCheckbutton').grid(row=0, column=0, columnspan=2, sticky='w')
        preview = Canvas(markers, width=85, height=55, background=appearance.MARKER_PREVIEW, autostyle=False, highlightthickness=0)
        preview.grid(row=0, column=3, rowspan=3, padx=(8, 0))
        marker_controls = []

        def marker_changed(save=True):
            enabled = self.show_markers.get()
            for control in marker_controls:
                control.state(['!disabled'] if enabled else ['disabled'])
            preview.delete('all')
            preview.create_line(10, 27, 75, 27, fill=appearance.BORDER)
            if enabled:
                preview.image = self._marker_image()
                preview.create_image(42, 27, image=preview.image)
            if save:
                self._save_settings()

        def defaults():
            self.marker_opacity.set(55)
            self.marker_radius.set(30)
            marker_changed()

        for row, (title, variable, values) in enumerate((
            ('触点大小', self.marker_radius, tuple(range(5, 51))),
            ('触点透明度 %', self.marker_opacity, tuple(range(101))),
        ), 1):
            ttk.Label(markers, text=title, style='Card.TLabel').grid(row=row, column=0, sticky='w', padx=(0, 5), pady=2)
            spin = ttk.Spinbox(markers, width=5, values=values, textvariable=variable,
                               command=marker_changed, state='readonly')
            spin.grid(row=row, column=1, sticky='w', pady=2)
            marker_controls.append(spin)
        reset = ttk.Button(markers, text='恢复默认值', command=defaults)
        reset.grid(row=1, column=2, rowspan=2, padx=(6, 0))
        marker_controls.append(reset)
        marker_changed(save=False)
        ttk.Label(body, text='播放', style='Section.TLabel').pack(anchor='w', pady=(12, 4))
        ttk.Label(body, text='初始击打者').pack(anchor='w')
        first = ttk.Frame(body)
        first.pack(fill='x', pady=(4, 8))
        for label, manual in (('程序', False), ('手', True)):
            ttk.Radiobutton(first, text=label, value=manual, variable=self.manual_first,
                            command=self._save_settings).pack(side='left', padx=(0, 16))

        sync = ttk.LabelFrame(body, text='计时器同步', padding=8)
        sync.pack(fill='x', pady=4)
        adjustment = ttk.Frame(sync, style='Card.TFrame')
        offset = ttk.Spinbox(adjustment, textvariable=self.delay, from_=-100, to=100, increment=0.01, width=7)

        def switch_sync():
            offset.configure(state='normal' if self.delay_sync.get() else 'disabled')
            self._save_settings()

        for label, delayed in (('手动同步', False), ('延时同步', True)):
            ttk.Radiobutton(sync, text=label, value=delayed, variable=self.delay_sync,
                            command=switch_sync, style='Card.TRadiobutton').pack(side='left', padx=(0, 8))
        adjustment.pack(side='left')
        offset.pack(side='left')
        ttk.Label(adjustment, text='秒', style='Card.TLabel').pack(side='left', padx=4)
        switch_sync()

        def close():
            self._save_settings()
            win.destroy()

        ttk.Label(body, text='工具', style='Section.TLabel').pack(anchor='w', pady=(14, 4))
        ttk.Button(body, text='管理规划', command=lambda: self._manage_plans(win), style='Row.TButton').pack(fill='x', pady=2)
        ttk.Button(body, text='打开触控自检', command=lambda: self._open_test(win), style='Row.TButton').pack(fill='x', pady=4)
        ttk.Button(body, text='制作名单', command=lambda: self._credits(win), style='Row.TButton').pack(fill='x', pady=4)
        ttk.Button(body, text='完成', command=close, style='Main.TButton').pack(anchor='e', pady=(10, 0))
        win.protocol('WM_DELETE_WINDOW', close)

    def _dialog(self, title, parent=None, *, align_to_parent=False):
        parent = parent or self.root
        window = Toplevel(parent)
        appearance.style_window(window)
        window.title(title)
        window.transient(parent)
        window.resizable(False, False)
        if align_to_parent:
            window.geometry(f'+{parent.winfo_x()}+{parent.winfo_y()}')
        window.update_idletasks()
        window.grab_set()
        if parent is not self.root:
            def restore_grab(event):
                if event.widget == window and parent.winfo_exists():
                    parent.grab_set()
            window.bind('<Destroy>', restore_grab)
        return window

    def _manage_plans(self, parent, *, select_plan=False):
        try:
            files = sorted((path for path in PLAN_DIR.glob('*.ans.json') if path.is_file()),
                           key=lambda path: path.stat().st_mtime, reverse=True)
        except OSError as exc:
            messagebox.showerror('管理规划', str(exc), parent=parent)
            return
        if not files:
            messagebox.showinfo('管理规划', '还没有已缓存的谱面规划。', parent=parent)
            return
        win = self._dialog('打开已规划谱面' if select_plan else '管理规划', parent)
        body = ttk.Frame(win, padding=12)
        body.pack()
        row = ttk.Frame(body)
        row.pack(fill='both')
        cache_list = Listbox(row, width=58, height=min(len(files), 12),
                             selectmode='browse' if select_plan else 'extended',
                             background=appearance.SURFACE, foreground=appearance.TEXT, autostyle=False,
                             selectbackground=appearance.SELECTED, selectforeground=appearance.ACCENT,
                             highlightbackground=appearance.BORDER, highlightcolor=appearance.ACCENT)
        cache_list.pack(side='left', fill='both')
        vertical = ttk.Scrollbar(row, orient='vertical', command=cache_list.yview)
        vertical.pack(side='right', fill='y')
        cache_list.configure(yscrollcommand=vertical.set)
        for path in files:
            cache_list.insert('end', describe_cache(path))

        if select_plan:
            def open_plan(_=None):
                selection = cache_list.curselection()
                if not selection or open_button.instate(['disabled']):
                    return
                path = files[selection[0]]
                open_button.state(['disabled'])

                def loaded(_):
                    win.destroy()
                    self._use_cached(path)

                def failed(exc):
                    open_button.state(['!disabled'])
                    messagebox.showerror('打开已规划谱面', str(exc), parent=win)

                run_job(win, lambda: read_plan(path), loaded, failed)

            open_button = ttk.Button(body, text='打开', command=open_plan)
            open_button.pack(anchor='e', pady=(8, 0))
            cache_list.bind('<Double-1>', open_plan)
            cache_list.bind('<Return>', open_plan)
            return

        def delete():
            selection = cache_list.curselection()
            if not selection or not messagebox.askyesno('管理规划', f'删除所选 {len(selection)} 条规划？', parent=win):
                return
            errors = []
            for index in reversed(selection):
                path = files[index]
                try:
                    path.unlink(missing_ok=True)
                except OSError as exc:
                    errors.append(str(exc))
                    continue
                if path.name == self.last_plan_name:
                    self.last_plan_name = ''
                    self._save_settings()
                if path == self.planned:
                    self._invalidate()
                    self.status.configure(text='当前规划已删除。点「规划谱面」可重新生成。')
                files.pop(index)
                cache_list.delete(index)
            if errors:
                messagebox.showerror('有规划未能删除', '\n'.join(errors), parent=win)
            if not files:
                win.destroy()

        ttk.Button(body, text='删除所选规划', command=delete).pack(anchor='e', pady=(8, 0))

    def _open_test(self, parent):
        count = simpledialog.askinteger('触控自检', '选择触点数（1–10）', initialvalue=2,
                                        minvalue=1, maxvalue=10, parent=parent)
        if count is None:
            return
        self._save_settings()
        parent.destroy()
        self._open_overlay(test_plan(count), PlaybackOptions(test_count=count, show_markers=self.show_markers.get()))

    def _credits(self, parent):
        win = self._dialog('制作名单', parent)
        body = ttk.Frame(win, padding=20)
        body.pack()
        ttk.Label(body, image=self.credits_icon).pack()
        ttk.Label(body, text=f'Phigros Autoplay - V{VERSION}', font=('Segoe UI', 15, 'bold')).pack(pady=(8, 12))
        ttk.Label(body, text='原作者　昕辰丶\n上游 Phisap　kvarenzn\n项目维护　XYUniverse\nWindows 版协作　ChatGPT',
                  justify='center', style='Muted.TLabel').pack()
        ttk.Button(body, text='关闭', command=win.destroy).pack(pady=(12, 0))

    def _close(self):
        self._save_settings()
        self.closing = True
        if self.session:
            self._stop()
        else:
            self.root.destroy()


if __name__ == '__main__':
    root = Tk()
    App(root)
    root.mainloop()
