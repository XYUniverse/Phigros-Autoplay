"""Construct the real Tk UI, exercise settings and verify widget states without ADB."""
from pathlib import Path
import sys
import tempfile
import tkinter as tk
from tkinter import ttk

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Windows"))
import appearance
import main
import planning

def descendants(widget):
    for child in widget.winfo_children():
        yield child
        yield from descendants(child)

with tempfile.TemporaryDirectory() as tmp:
    main.CACHE_FILE = Path(tmp) / "cache"
    main.PLAN_DIR = planning.PLAN_DIR = Path(tmp) / "plans"
    root = tk.Tk()
    try:
        app = main.App(root)
        root.update()
        assert app.plan_button.instate(["disabled"])
        assert app.start_button.instate(["disabled"])
        assert app.settings_button.instate(["!disabled"])
        style = ttk.Style(root)
        assert "Miuix." in str(style.layout("Main.TButton"))
        app._settings()
        root.update()
        windows = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]
        assert windows
        settings = windows[-1]
        controls = list(descendants(settings))
        toggle = next(w for w in controls if isinstance(w, ttk.Checkbutton) and w.cget("text") == "显示触点")
        spin = next(w for w in controls if isinstance(w, ttk.Spinbox) and str(w.cget("textvariable")) == str(app.marker_radius))
        assert spin.instate(["disabled"])
        toggle.invoke()
        root.update()
        assert app.show_markers.get() and spin.instate(["!disabled"])
        toggle.invoke()
        assert spin.instate(["disabled"])
        settings.destroy()
        print("Windows main and settings UI constructed; rounded theme, disabled states and switch callbacks OK")
    finally:
        root.destroy()
