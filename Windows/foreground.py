"""从 ADB 查询手机的前台 Activity，和播放线程分开运行。"""

import re
from subprocess import TimeoutExpired
from threading import Event, Lock, Thread
from time import perf_counter

from control import _run_adb

_INTERVAL = 0.18
MAX_SAMPLE_AGE = 0.8
_COMPONENT = r'[\w.$]+/[\w.$]+'
_FOCUSED = re.compile(r'^\s*(mTopResumedActivity|topResumedActivity|mResumedActivity|ResumedActivity)[:=]\s*(.*)$',
                      re.MULTILINE)
_COMPONENT_RE = re.compile(r'(?<![\w.])(' + _COMPONENT + r')(?=\s|\}|$)')


def foreground_activity(output):
    matches = _FOCUSED.findall(output)
    # topResumedActivity 优先，即使明确为 null 也不要回退到别的任务。
    for names in ({'mTopResumedActivity', 'topResumedActivity'}, {'mResumedActivity', 'ResumedActivity'}):
        rows = [value for label, value in matches if label in names]
        if rows:
            components = {match.group() for row in rows if (match := _COMPONENT_RE.search(row))}
            return next(iter(components)) if len(components) == 1 else None
    return None


class ForegroundMonitor:
    def __init__(self, serial):
        self.serial = serial
        self.snapshot = (None, 0.0)
        self.left_target = Event()
        self.target = None
        self.lock = Lock()
        self.stop = Event()
        home = _run_adb(['-s', serial, 'shell', 'cmd', 'package', 'resolve-activity', '--brief',
                         '--user', 'current', '-a', 'android.intent.action.MAIN',
                         '-c', 'android.intent.category.HOME'], timeout=3)
        self.home = {row.strip().split('/')[0] for row in home.stdout.splitlines()
                     if re.fullmatch(_COMPONENT, row.strip())}
        self.thread = Thread(target=self._watch, name='phone-foreground', daemon=True)
        self.thread.start()

    def _watch(self):
        while not self.stop.is_set():
            component = None
            try:
                result = _run_adb(['-s', self.serial, 'shell', 'dumpsys activity activities '
                                   '| grep -E "(topResumedActivity|mTopResumedActivity|mResumedActivity|ResumedActivity)[:=]"'],
                                  timeout=MAX_SAMPLE_AGE)
                if result.returncode == 0:
                    component = foreground_activity(result.stdout)
                    if component and component.split('/')[0] in self.home:
                        component = None
            except (OSError, TimeoutExpired):
                pass
            with self.lock:
                self.snapshot = (component, perf_counter())
                target = self.target
                if target is not None and self.token(component, target[0]) != target[1]:
                    self.left_target.set()
            self.stop.wait(_INTERVAL)

    @staticmethod
    def token(component, exact):
        return component if exact or not component else component.split('/')[0]

    def current(self):
        component, timestamp = self.snapshot
        return component if perf_counter() - timestamp <= MAX_SAMPLE_AGE else None

    def track(self, target):
        with self.lock:
            if target is not None and self.token(self.current(), target[0]) != target[1]:
                return False
            self.target = target
            self.left_target.clear()
            return True

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.stop.set()
        self.thread.join(timeout=MAX_SAMPLE_AGE + 0.1)
