"""Android 1.5.7 的 AppTheme、AppUi、StudyPlot 与触点配色。"""

from functools import lru_cache

BACKGROUND = '#101a20'
HEADER = '#172830'
SURFACE = '#17262d'
BORDER = '#34505a'
TEXT = '#f2f8f6'
MUTED = '#abc0c2'
ACCENT = '#adebcf'
ACCENT_TEXT = '#12261e'
CONTROL = '#22353d'
DISABLED_BACKGROUND = '#202f35'
DISABLED_TEXT = '#93a8a9'
DISABLED_INDICATOR = '#758487'
SELECTED = '#25483d'
DIFFICULTY = '#23483c'
PREVIEW_BUTTON = '#25444a'
MARKER_PREVIEW = '#102027'
OVERLAY_BUTTON = '#233b43'
OVERLAY_READY = '#24443a'
OVERLAY_STOP = '#493039'
OVERLAY_STOP_TEXT = '#ffd6d9'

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

TEST_BACKGROUND = '#111820'
TEST_TEXT = '#e8f2f5'
TEST_STATUS = '#a6e6d3'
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
        ('Main.TButton', ACCENT, ACCENT_TEXT),
        ('Preview.TButton', PREVIEW_BUTTON, ACCENT),
        ('Difficulty.TButton', DIFFICULTY, ACCENT),
        ('Overlay.TButton', blend(OVERLAY_BUTTON, BACKGROUND, 243), TEXT),
        ('Ready.TButton', blend(OVERLAY_READY, BACKGROUND, 243), ACCENT),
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
    style.configure('Accent.TLabel', foreground=ACCENT)
    style.configure('Disabled.TLabel', foreground=DISABLED_INDICATOR)
    style.configure(
        'TLabelframe', background=SURFACE, bordercolor=BORDER, lightcolor=SURFACE, darkcolor=SURFACE
    )
    style.configure('TLabelframe.Label', background=SURFACE, foreground=TEXT)
    for widget in ('TFrame', 'TLabel', 'TCheckbutton', 'TRadiobutton'):
        style.configure(f'Card.{widget}', background=SURFACE)
    style.configure('Card.Accent.TLabel', background=SURFACE, foreground=ACCENT)
    for widget in ('TCheckbutton', 'TRadiobutton', 'Card.TCheckbutton', 'Card.TRadiobutton'):
        style.map(widget, foreground=[('disabled', DISABLED_TEXT), ('!disabled', TEXT)])
    style.configure('Treeview.Heading', background=CONTROL, foreground=TEXT)
    style.configure('Treeview', bordercolor=BORDER)
    style.map(
        'Treeview',
        bordercolor=[('focus', ACCENT), ('!focus', BORDER)],
        foreground=[('disabled', DISABLED_TEXT), ('selected', ACCENT)],
    )
    for widget in ('TEntry', 'TCombobox', 'TSpinbox'):
        style.configure(
            widget, insertcolor=TEXT, bordercolor=BORDER, selectbackground=SELECTED, selectforeground=ACCENT
        )
        style.map(widget, foreground=[('disabled', DISABLED_TEXT), ('!disabled', TEXT)])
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
        track = ImageTk.PhotoImage(Image.new('RGB', (1, 4), BORDER), master=root)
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
