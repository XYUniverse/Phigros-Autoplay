"""Miuix-inspired native Tk theme. UI palette only; playback and planning are unchanged."""

from functools import lru_cache

BACKGROUND = '#111113'
HEADER = '#111113'
SURFACE = '#1e1e23'
BORDER = '#36363e'
TEXT = '#f5f5f7'
MUTED = '#a4a4ae'
ACCENT = '#3985ff'
ACCENT_TEXT = '#ffffff'
CONTROL = '#303038'
DISABLED_BACKGROUND = '#29292f'
DISABLED_TEXT = '#7f7f89'
DISABLED_INDICATOR = '#696972'
SELECTED = '#253a5a'
DIFFICULTY = '#253a5a'
PREVIEW_BUTTON = '#253a5a'
MARKER_PREVIEW = '#28282f'
OVERLAY_BUTTON = '#303038'
OVERLAY_READY = '#3985ff'
OVERLAY_STOP = '#512933'
OVERLAY_STOP_TEXT = '#ffd6d9'

SOFT_ACCENT = '#a9caff'
PLOT_MARGIN = '#0b141b'
PLOT_BACKGROUND = '#14242d'
PLOT_GRID = '#223640'
PLOT_LINE = '#f1f5f7'
NOISE = '#ec7578'
SUBTRACT = '#7ed7c1'
CHORD = '#ffd678'
SELECTED_NOTE = '#eaf5ee'
NOTE_COLORS = {1: '#83ccff', 2: '#ffd56c', 3: '#83d9fc', 4: '#ff9096'}
POINTER_COLORS = (
    '#9ce6cb',
    '#c9a6f6',
    '#93cdfe',
    '#ffb19f',
    '#eac683',
    '#9cbbf6',
    '#e9aed2',
    '#a4e29c',
)

TEST_BACKGROUND = '#111113'
TEST_TEXT = '#f5f5f7'
TEST_STATUS = '#a9caff'
TEST_PRIMARY = '#83ddd1'
TEST_ADDITIONAL = '#fccd88'


@lru_cache(maxsize=1024)
def blend(color, background, alpha):
    """用 0–255 的不透明度在 Tk 画布底色上合成 Android 颜色。"""
    rgb = (
        round((int(color[i : i + 2], 16) * alpha + int(background[i : i + 2], 16) * (255 - alpha)) / 255)
        for i in (1, 3, 5)
    )
    return '#{:02x}{:02x}{:02x}'.format(*rgb)


def apply_theme(root):
    from ttkbootstrap import Style
    from ttkbootstrap.style import ThemeDefinition

    style = Style()
    style.register_theme(
        ThemeDefinition(
            'phigros',
            {
                'primary': ACCENT,
                'secondary': CONTROL,
                'success': SELECTED,
                'info': PREVIEW_BUTTON,
                'warning': TEST_ADDITIONAL,
                'danger': OVERLAY_STOP,
                'light': TEXT,
                'dark': PLOT_MARGIN,
                'bg': BACKGROUND,
                'fg': TEXT,
                'selectbg': SELECTED,
                'selectfg': ACCENT_TEXT,
                'border': BORDER,
                'inputbg': SURFACE,
                'inputfg': TEXT,
                'active': CONTROL,
            },
            themetype='dark',
        )
    )
    style.theme_use('phigros')

    # 保留 Tk 的控件行为，使用 APK 的按钮、焦点和不可用状态配色。
    for name, background, foreground in (
        ('TButton', CONTROL, TEXT),
        ('Row.TButton', SURFACE, TEXT),
        ('Main.TButton', ACCENT, ACCENT_TEXT),
        ('Preview.TButton', PREVIEW_BUTTON, SOFT_ACCENT),
        ('Difficulty.TButton', DIFFICULTY, SOFT_ACCENT),
        ('Overlay.TButton', blend(OVERLAY_BUTTON, BACKGROUND, 243), TEXT),
        ('Ready.TButton', blend(OVERLAY_READY, BACKGROUND, 243), ACCENT_TEXT),
        ('Stop.TButton', blend(OVERLAY_STOP, BACKGROUND, 243), OVERLAY_STOP_TEXT),
    ):
        style.configure(
            name,
            background=background,
            foreground=foreground,
            bordercolor=BORDER,
            lightcolor=background,
            darkcolor=background,
            focuscolor=foreground,
        )
        states = [
            ('disabled', DISABLED_BACKGROUND),
            ('pressed', blend(TEXT, background, 51)),
            ('active', blend(TEXT, background, 25)),
            ('hover', blend(TEXT, background, 25)),
        ]
        style.map(
            name,
            foreground=[('disabled', DISABLED_TEXT)],
            background=states,
            lightcolor=states,
            darkcolor=states,
            bordercolor=[('disabled', BORDER), ('focus', ACCENT)],
        )
    style.configure('Muted.TLabel', foreground=MUTED)
    style.configure('Accent.TLabel', foreground=SOFT_ACCENT)
    style.configure('Title.TLabel', font=('Segoe UI', 23, 'bold'), foreground=TEXT)
    style.configure('Section.TLabel', font=('Segoe UI', 10, 'bold'), foreground=MUTED)
    style.configure('TLabelframe', borderwidth=0, relief='flat')
    style.configure('TLabel', font=('Segoe UI', 10))
    style.configure('Treeview', rowheight=max(32, round(root.winfo_fpixels('25p'))), font=('Segoe UI', 10))
    style.configure('TEntry', padding=8)
    style.configure('TCombobox', padding=6)
    style.configure('TSpinbox', padding=5)
    style.configure('Disabled.TLabel', foreground=DISABLED_INDICATOR)
    style.configure(
        'TLabelframe', background=SURFACE, bordercolor=BORDER, lightcolor=SURFACE, darkcolor=SURFACE
    )
    style.configure('TLabelframe.Label', background=SURFACE, foreground=TEXT)
    for widget in ('TFrame', 'TLabel', 'TCheckbutton', 'TRadiobutton'):
        style.configure(f'Card.{widget}', background=SURFACE)
    style.configure('Card.Accent.TLabel', background=SURFACE, foreground=SOFT_ACCENT)
    style.configure('Card.Muted.TLabel', background=SURFACE, foreground=MUTED)
    for widget in ('TCheckbutton', 'TRadiobutton', 'Card.TCheckbutton', 'Card.TRadiobutton'):
        style.map(widget, foreground=[('disabled', DISABLED_TEXT), ('!disabled', TEXT)])
    style.configure('Treeview.Heading', background=CONTROL, foreground=TEXT)
    style.configure('Treeview', bordercolor=BORDER)
    style.map(
        'Treeview',
        bordercolor=[('focus', ACCENT), ('!focus', BORDER)],
        foreground=[('disabled', DISABLED_TEXT), ('selected', SOFT_ACCENT)],
    )
    for widget in ('TEntry', 'TCombobox', 'TSpinbox'):
        style.configure(
            widget, insertcolor=TEXT, bordercolor=BORDER, selectbackground=SELECTED, selectforeground=SOFT_ACCENT
        )
        style.map(widget, foreground=[('disabled', DISABLED_TEXT), ('!disabled', TEXT)])
    _rounded_controls(root, style)
    _scale_style(root, style)

    # 覆盖 Tk 原生下拉列表和简单输入框的默认颜色。
    root.configure(background=BACKGROUND)
    for pattern, color in (
        ('*Toplevel.background', BACKGROUND),
        ('*Frame.background', BACKGROUND),
        ('*Label.background', BACKGROUND),
        ('*Label.foreground', TEXT),
        ('*Listbox.background', SURFACE),
        ('*Listbox.foreground', TEXT),
        ('*Listbox.selectBackground', SELECTED),
        ('*Listbox.selectForeground', ACCENT),
        ('*Entry.background', SURFACE),
        ('*Entry.foreground', TEXT),
        ('*Entry.insertBackground', TEXT),
        ('*Entry.selectBackground', SELECTED),
        ('*Entry.selectForeground', ACCENT),
        ('*Button.background', CONTROL),
        ('*Button.foreground', TEXT),
        ('*Button.activeBackground', SELECTED),
        ('*Button.activeForeground', ACCENT),
    ):
        root.option_add(pattern, color)
    return style


def _rounded_controls(root, style):
    """Use real ttk widgets with image-backed rounded surfaces, not Canvas substitutes.
    Keyboard, focus, enabled/disabled and command semantics remain ttk-native.
    """
    from PIL import Image, ImageDraw, ImageTk

    images = []
    def button_surface(color, focus=False):
        size = 36
        img = Image.new('RGBA', (size * 3, size * 3))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((1, 1, size*3-2, size*3-2), radius=30,
                            fill=color, outline=SOFT_ACCENT if focus else color,
                            width=5 if focus else 1)
        out = ImageTk.PhotoImage(img.resize((size, size), Image.Resampling.LANCZOS), master=root)
        images.append(out)
        return out

    for name, bg in (
        ('TButton', CONTROL), ('Main.TButton', ACCENT), ('Row.TButton', SURFACE),
        ('Preview.TButton', PREVIEW_BUTTON), ('Difficulty.TButton', DIFFICULTY),
        ('Overlay.TButton', OVERLAY_BUTTON), ('Ready.TButton', OVERLAY_READY),
        ('Stop.TButton', OVERLAY_STOP),
    ):
        elem = 'Miuix.' + name + '.surface'
        if elem not in style.element_names():
            normal = button_surface(bg)
            disabled = button_surface(DISABLED_BACKGROUND)
            pressed = button_surface(blend(TEXT, bg, 45))
            active = button_surface(blend(TEXT, bg, 22))
            focus = button_surface(bg, True)
            style.element_create(elem, 'image', normal,
                                 ('disabled', disabled), ('pressed', pressed),
                                 ('active', active), ('focus', focus),
                                 border=13, sticky='nsew')
        style.layout(name, [(elem, {'sticky': 'nsew', 'children': [
            ('Button.padding', {'sticky': 'nsew', 'children': [('Button.label', {'sticky': 'nsew'})]})
        ]})])
        style.configure(name, padding=(13, 9), font=('Segoe UI', 10))

    # Native checkbuttons retain their BooleanVar and accessibility, with animated-style pill indicators.
    def switch_image(checked, disabled=False):
        width, height = 44, 25
        img = Image.new('RGBA', (width*3, height*3))
        draw = ImageDraw.Draw(img)
        track = DISABLED_BACKGROUND if disabled else (ACCENT if checked else BORDER)
        draw.rounded_rectangle((0, 1, width*3-1, height*3-2), radius=height*3//2, fill=track)
        x = 25 if checked else 4
        fill = DISABLED_TEXT if disabled else TEXT
        draw.ellipse((x*3, 4*3, (x+17)*3, 21*3), fill=fill)
        out = ImageTk.PhotoImage(img.resize((width, height), Image.Resampling.LANCZOS), master=root)
        images.append(out)
        return out

    indicator = 'Miuix.Toggle.indicator'
    if indicator not in style.element_names():
        off, on = switch_image(False), switch_image(True)
        off_disabled, on_disabled = switch_image(False, True), switch_image(True, True)
        style.element_create(indicator, 'image', off,
                             ('disabled', 'selected', on_disabled), ('disabled', off_disabled),
                             ('selected', on))
    for name, bg in (('Switch.TCheckbutton', BACKGROUND), ('Card.Switch.TCheckbutton', SURFACE)):
        style.layout(name, [('Checkbutton.padding', {'sticky': 'nsew', 'children': [
            (indicator, {'side': 'right', 'sticky': 'e'}),
            ('Checkbutton.label', {'side': 'left', 'sticky': 'w'})
        ]})])
        style.configure(name, background=bg, foreground=TEXT, padding=(4, 7), font=('Segoe UI', 10))
        style.map(name, foreground=[('disabled', DISABLED_TEXT), ('!disabled', TEXT)])
    # Keep PhotoImage objects alive for the lifetime of the root interpreter.
    root._miuix_control_images = images


def _scale_style(root, style):
    from PIL import Image, ImageDraw, ImageTk

    def circle(color):
        image = Image.new('RGBA', (52, 52))
        ImageDraw.Draw(image).ellipse((2, 2, 49, 49), fill=color)
        size = max(12, round(root.winfo_fpixels('10p')))
        return ImageTk.PhotoImage(image.resize((size, size), Image.Resampling.LANCZOS), master=root)

    style.configure('Horizontal.TScale', background=BACKGROUND)
    if 'Phigros.Horizontal.Scale.slider' not in style.element_names():
        normal, disabled = circle(ACCENT), circle(DISABLED_INDICATOR)
        track = ImageTk.PhotoImage(Image.new('RGB', (1, 9), BORDER), master=root)
        root._phigros_scale_images = (normal, disabled, track)
        style.element_create('Phigros.Horizontal.Scale.slider', 'image', normal, ('disabled', disabled))
        style.element_create('Phigros.Horizontal.Scale.track', 'image', track)
    style.layout(
        'Horizontal.TScale',
        [
            (
                'Horizontal.Scale.focus',
                {
                    'expand': True,
                    'sticky': 'nswe',
                    'children': [
                        ('Phigros.Horizontal.Scale.track', {'sticky': 'ew'}),
                        ('Phigros.Horizontal.Scale.slider', {'side': 'left'}),
                    ],
                },
            )
        ],
    )


def style_window(window):
    """系统支持时，让程序自有的标题栏采用 APK 主题色。"""
    import sys

    if sys.platform != 'win32':
        return
    from ctypes import byref, windll, wintypes

    def colorref(color):
        return wintypes.DWORD(int.from_bytes(bytes.fromhex(color[1:]), 'little'))

    def on_map(event=None):
        if event is not None and event.widget is not window:
            return
        try:
            hwnd = wintypes.HWND(int(window.wm_frame(), 0))
            set_attribute = windll.dwmapi.DwmSetWindowAttribute
            for attribute, value in (
                (20, wintypes.BOOL(True)),
                (34, colorref(BORDER)),
                (35, colorref(HEADER)),
                (36, colorref(TEXT)),
            ):
                set_attribute(hwnd, attribute, byref(value), 4)
        except OSError:
            pass

    window.bind('<Map>', on_map, add='+')
    if window.winfo_ismapped():
        on_map()
