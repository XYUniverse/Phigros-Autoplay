"""用手机浏览器实测经 scrcpy 注入的并发触点数。"""

import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock, Thread

import appearance
from control import _run_adb

_PAGE = '''<!doctype html>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1">
<title>Phigros Autoplay · 触控自检</title>
<style>
html, body { margin: 0; width: 100%; height: 100%; touch-action: none; overflow: hidden }
body { background: __TEST_BG__; color: __TEST_TEXT__; font: 18px system-ui; display: grid; place-items: center }
main { text-align: center; pointer-events: none }
main p { color: __TEST_STATUS__ }
i { position: fixed; width: 24px; height: 24px; border-radius: 50%;
    background: __TEST_ADDITIONAL__; transform: translate(-50%, -50%); pointer-events: none }
i.primary { background: __TEST_PRIMARY__ }
</style>
<main><h2>触控自检</h2><p>目标 __COUNT__ 个触点</p>
<p>当前 <span id="current">0</span> · 实测峰值 <span id="peak">0</span></p></main>
<script>
const contacts = new Map();
const current = document.querySelector('#current');
const peak = document.querySelector('#peak');
const report = path => fetch(location.pathname + '/' + path, {
    method: 'POST', cache: 'no-store', keepalive: true
}).catch(() => {});
function refresh() {
    current.textContent = contacts.size;
    if (contacts.size > Number(peak.textContent)) {
        peak.textContent = contacts.size;
        report('peak/' + contacts.size);
    }
}
function position(dot, event) {
    dot.style.left = event.clientX + 'px';
    dot.style.top = event.clientY + 'px';
}
addEventListener('pointerdown', event => {
    if (event.pointerType !== 'touch' || contacts.has(event.pointerId)) return;
    event.target.setPointerCapture(event.pointerId);
    const dot = document.createElement('i');
    if (event.isPrimary) dot.className = 'primary';
    contacts.set(event.pointerId, dot);
    position(dot, event);
    document.body.append(dot);
    refresh();
});
addEventListener('pointermove', event => {
    const dot = contacts.get(event.pointerId);
    if (dot) position(dot, event);
});
function remove(event) {
    contacts.get(event.pointerId)?.remove();
    contacts.delete(event.pointerId);
    refresh();
}
addEventListener('pointerup', remove);
addEventListener('pointercancel', remove);
addEventListener('visibilitychange', () => report(document.hidden ? 'hidden' : 'ready'));
addEventListener('pagehide', () => report('hidden'));
report(document.hidden ? 'hidden' : 'ready');
</script>
'''.replace('__TEST_BG__', appearance.TEST_BACKGROUND).replace(
    '__TEST_TEXT__', appearance.TEST_TEXT,
).replace('__TEST_STATUS__', appearance.TEST_STATUS).replace(
    '__TEST_PRIMARY__', appearance.TEST_PRIMARY,
).replace('__TEST_ADDITIONAL__', appearance.TEST_ADDITIONAL)


class TouchTestPage:
    def __init__(self, serial, count):
        self.serial = serial
        self.count = count
        self.visible = False
        self.peak = 0
        self.generation = 0
        self.lock = Lock()
        self.route = '/' + secrets.token_hex(16)
        self.server = None
        self.thread = None
        self.reverse = None

    def __enter__(self):
        page = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                if self.path != page.route:
                    self.send_error(404)
                    return
                data = _PAGE.replace('__COUNT__', str(page.count)).encode('utf-8')
                self.send_response(200)
                self.send_header('Content-Type', 'text/html; charset=utf-8')
                self.send_header('Content-Length', str(len(data)))
                self.send_header('Cache-Control', 'no-store')
                self.end_headers()
                self.wfile.write(data)

            def do_POST(self):
                if not self.path.startswith(page.route + '/'):
                    self.send_error(404)
                    return
                action = self.path[len(page.route) + 1:]
                if action == 'ready':
                    page.visible = True
                elif action == 'hidden':
                    page.visible = False
                    page.generation += 1
                elif action.startswith('peak/') and action[5:] in {str(i) for i in range(1, 33)}:
                    with page.lock:
                        page.peak = max(page.peak, int(action[5:]))
                else:
                    self.send_error(404)
                    return
                self.send_response(204)
                self.end_headers()

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.thread = Thread(target=self.server.serve_forever, name='touch-test-page', daemon=True)
        try:
            self.thread.start()
            port = self.server.server_port
            remote = f'tcp:{port}'
            self._adb('reverse', '--no-rebind', remote, remote)
            self.reverse = remote
            self._adb('shell', 'am', 'start', '-a', 'android.intent.action.VIEW', '-d',
                      f'http://127.0.0.1:{port}{self.route}')
        except Exception:
            self.__exit__()
            raise
        return self

    def _adb(self, *args):
        result = _run_adb(['-s', self.serial, *args], timeout=5)
        output = result.stderr.strip() or result.stdout.strip()
        if result.returncode or 'Error:' in output:
            raise RuntimeError(f'无法打开手机的触控自检页面。{output}')

    def __exit__(self, *_):
        if self.reverse:
            try:
                self._adb('reverse', '--remove', self.reverse)
            except Exception:
                pass
        if self.thread and self.thread.is_alive():
            self.server.shutdown()
        if self.server:
            self.server.server_close()
