"""在线选谱窗口与后台任务的界面回调。"""

from math import isfinite
from queue import Empty, SimpleQueue
from threading import Thread
from tkinter import BooleanVar, StringVar, ttk

import online_charts


def run_job(window, work, succeed, fail):
    results = SimpleQueue()

    def worker():
        try:
            results.put((True, work()))
        except Exception as exc:
            results.put((False, exc))

    def poll():
        if not window.winfo_exists():
            return
        try:
            ok, value = results.get_nowait()
        except Empty:
            root.after(60, poll)
            return
        (succeed if ok else fail)(value)

    root = window._root()
    Thread(target=worker, daemon=True).start()
    root.after(60, poll)


def online_picker(window, choose):
    window.resizable(True, True)
    window.minsize(620, 420)
    body = ttk.Frame(window, padding=18)
    body.pack(fill='both', expand=True)

    ttk.Label(body, text='在线选谱', style='Title.TLabel').pack(anchor='w', pady=(0, 12))
    filters = ttk.Frame(body)
    filters.pack(fill='x')
    query = StringVar(window)
    ttk.Label(filters, text='搜索曲名或曲师').pack(side='left')
    search = ttk.Entry(filters, textvariable=query)
    search.pack(side='left', fill='x', expand=True, padx=(8, 0))

    rating = ttk.Frame(body)
    rating.pack(fill='x', pady=(8, 10))
    difficulties = {name: BooleanVar(window) for name in online_charts.DIFFICULTIES}
    for name, flag in difficulties.items():
        ttk.Checkbutton(rating, text=name, variable=flag, command=lambda: refresh()).pack(
            side='left', padx=(0, 5)
        )
    bounds = []
    for title in ('最低定数', '最高定数'):
        text = StringVar(window)
        bounds.append(text)
        ttk.Label(rating, text=title).pack(side='left', padx=(6, 3))
        ttk.Entry(rating, textvariable=text, width=6).pack(side='left')

    table_panel = ttk.Frame(body)
    table_panel.pack(fill='both', expand=True)
    table = ttk.Treeview(
        table_panel, columns=('title', 'composer', 'levels'), show='headings', selectmode='browse'
    )
    for key, title, width in (
        ('title', '曲名', 200),
        ('composer', '曲师', 120),
        ('levels', '难度与定数', 145),
    ):
        table.heading(key, text=title)
        table.column(key, width=width)
    table.pack(side='left', fill='both', expand=True)
    scroll = ttk.Scrollbar(table_panel, orient='vertical', command=table.yview)
    scroll.pack(side='right', fill='y')
    table.configure(yscrollcommand=scroll.set)

    actions = ttk.Frame(body, style='Card.TFrame', padding=8)
    actions.pack(fill='x', pady=(8, 0))
    buttons = ttk.Frame(actions)
    buttons.pack(side='right')
    status = ttk.Label(body, wraplength=495, style='Muted.TLabel')
    status.pack(fill='x', pady=(6, 0))
    version = None
    songs = ()
    filtered = {}
    busy = False
    loading_catalog = False
    from_cache = False

    def refresh(*_):
        table.delete(*table.get_children())
        filtered.clear()
        update_buttons()
        if not songs:
            return
        try:
            low, high = (float(v.get()) if v.get().strip() else None for v in bounds)
            if any(v is not None and (not isfinite(v) or v < 0) for v in (low, high)):
                raise ValueError
        except ValueError:
            status.configure(text='请输入有效的非负定数。')
            return
        if low is not None and high is not None and low > high:
            status.configure(text='最高定数不能低于最低定数。')
            return
        selected = {name for name, flag in difficulties.items() if flag.get()}
        term = query.get().strip().casefold()
        for song in songs:
            if not any(term in value.casefold() for value in (song.title, song.composer, song.id)):
                continue
            matches = song.matching(selected, low, high)
            if matches:
                key = table.insert(
                    '',
                    'end',
                    values=(
                        song.title,
                        song.composer,
                        '  '.join(f'{name} {level}' for name, level in matches),
                    ),
                )
                filtered[key] = song, matches
        if not busy and not loading_catalog:
            summary = f'{len(filtered)} 首曲目' if filtered else '没有找到匹配的曲目。'
            if from_cache:
                summary = '无法刷新，正在使用上次缓存。' + summary
            status.configure(text=summary)

    def update_buttons(_=None):
        for child in buttons.winfo_children():
            child.destroy()
        selection = table.selection()
        if not busy and not loading_catalog and selection and selection[0] in filtered:
            song, matches = filtered[selection[0]]
            for name, level in matches:
                ttk.Button(
                    buttons, text=f'{name} {level}', style='Difficulty.TButton',
                    command=lambda name=name: download(song, name)
                ).pack(side='left', padx=(4, 0))

    def download(song, name):
        nonlocal busy
        busy = True
        retry.state(['disabled'])
        update_buttons()
        status.configure(text=f'正在下载 {song.title} · {name}…')

        def loaded(path):
            window.destroy()
            choose(path)

        def failed(exc):
            nonlocal busy
            busy = False
            retry.state(['!disabled'])
            status.configure(text=f'下载失败。{exc}。检查网络后可重试。')
            update_buttons()

        run_job(window, lambda: online_charts.download_chart(version, song, name), loaded, failed)

    retry = ttk.Button(actions, text='重试')

    def load():
        nonlocal loading_catalog
        if busy or loading_catalog:
            return
        loading_catalog = True
        retry.pack_forget()
        update_buttons()
        status.configure(text='正在刷新在线曲库…')

        def loaded(result):
            nonlocal version, songs, from_cache, loading_catalog
            loading_catalog = False
            version, songs, from_cache = result.version, result.songs, result.from_cache
            refresh()
            if from_cache:
                retry.pack(side='left')

        def failed(exc):
            nonlocal loading_catalog
            loading_catalog = False
            status.configure(text=f'无法加载在线曲库。{exc}')
            update_buttons()
            retry.pack(side='left')

        run_job(window, online_charts.load_catalog, loaded, failed)

    retry.configure(command=load)
    table.bind('<<TreeviewSelect>>', update_buttons)
    for field in (query, *bounds):
        field.trace_add('write', refresh)
    search.focus_set()
    load()
