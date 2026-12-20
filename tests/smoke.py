"""Offline planner smoke test. Run from any directory: python tests/smoke.py.

Uses a synthetic four-note chart, not a distributed game chart.
"""
import json
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]


def sample_chart():
    def event(value, value2=0.0):
        return dict(startTime=-1000, endTime=4096, start=value, end=value,
                    start2=value2, end2=value2)

    notes = [
        dict(type=typ, time=t, positionX=x, holdTime=hold, speed=1.0,
             floorPosition=t / 64.0)
        for typ, t, x, hold in [(1, 64, -2, 0), (2, 72, -1, 0),
                               (4, 80, 0, 0), (3, 128, 2, 32)]
    ]
    return dict(formatVersion=3, offset=0, numOfNotes=len(notes), judgeLineList=[
        dict(bpm=120, notesAbove=notes, notesBelow=[],
             speedEvents=[dict(startTime=-1000, endTime=4096, value=1.0,
                               floorPosition=-1000 / 64.0)],
             judgeLineDisappearEvents=[event(1.0)],
             judgeLineMoveEvents=[event(0.5, 0.5)],
             judgeLineRotateEvents=[event(0.0)])
    ])


def android_test():
    sys.path.insert(0, str(ROOT / 'Android/app/src/main/python'))
    import android_plan
    record = struct.Struct('>iiffB')

    with TemporaryDirectory() as tmp:
        p = Path(tmp)
        chart = p / 'sample.json'
        chart.write_text(json.dumps(sample_chart()), encoding='utf-8')
        for algo in ('algo1', 'algo2', 'smart'):
            out = p / f'{algo}.bin'
            study = p / algo
            android_plan.prepare(str(chart), str(out), algo, False, str(study))
            magic, first, count = struct.unpack_from('>iii', out.read_bytes())
            assert magic == 0x50484931 and first == 1000 and count > 0
            original = list(record.iter_unpack(out.read_bytes()[12:]))
            assert len(original) == count
            assert len(json.loads((study / 'notes.json').read_text())['notes']) == 4
            mirrored = p / f'{algo}-mirror.bin'
            android_plan.prepare(str(chart), str(mirrored), algo, True)
            mirror = list(record.iter_unpack(mirrored.read_bytes()[12:]))
            assert len(mirror) == count
            for a, b in zip(original, mirror):
                assert (a[0], a[1], a[4]) == (b[0], b[1], b[4])
                assert abs(a[2] + b[2] - 1280) < 0.001
                assert abs(a[3] - b[3]) < 0.001
            print(f'Android: {algo}, {count} events, diagnostic and mirroring OK')
        for count in (1, 3, 10):
            demo = p / 'demo.bin'
            android_plan.demo(str(demo), count)
            assert struct.unpack_from('>iii', demo.read_bytes())[2] == count * 2


def windows_test():
    sys.path.insert(0, str(ROOT / 'Windows'))
    import planning
    from study_scene import Scene

    with TemporaryDirectory() as tmp:
        p = Path(tmp)
        planning.PLAN_DIR = p / 'plans'
        chart = p / 'sample.json'
        chart.write_text(json.dumps(sample_chart()), encoding='utf-8')
        for algo in ('algo1', 'algo2', 'smart'):
            path = planning.prepare(chart, algo, False)
            original, study = planning.read_study(path)
            mirror, _ = planning.read_study(planning.prepare(chart, algo, True))
            assert planning.prepare(chart, algo, False) == path
            assert len(study['notes']) == 4
            scene = Scene(study['document'], False)
            lines, notes, noise = scene.frame(1000, 1)
            assert len(lines) == 1 and notes and not noise
            assert original.first_note_ms == mirror.first_note_ms == 1000
            assert original.events.keys() == mirror.events.keys()
            for t, events in original.events.items():
                assert len(events) == len(mirror.events[t])
                for a, b in zip(events, mirror.events[t]):
                    assert (a.pointer, a.action) == (b.pointer, b.action)
                    assert abs(a.pos[0] + b.pos[0] - 1280) < 0.001
                    assert abs(a.pos[1] - b.pos[1]) < 0.001
            print(f'Windows: {algo}, diagnostic, cache and mirroring OK')
        for count in (1, 3, 10):
            assert len(planning.test_plan(count).events) == count * 2
    online_catalog_test()


def online_catalog_test():
    from io import BytesIO
    from unittest.mock import patch
    from urllib.parse import urlsplit
    import online_charts

    requests = []
    version = 'test-1'
    title = 'Synthetic A'
    offline = False
    broken = False

    def fake_open(request, timeout):
        parsed = urlsplit(request.full_url)
        requests.append((parsed, request.get_header('Cache-control')))
        if offline:
            raise OSError('test: offline')
        filename = parsed.path.rsplit('/', 1)[-1]
        if filename == 'version.txt':
            return BytesIO(version.encode())
        if filename == 'info.tsv':
            return BytesIO(f'sample\t{title}\tTest composer\n'.encode())
        if filename == 'difficulty.tsv':
            return BytesIO(b'' if broken else b'sample\t5.0\t9.5\t15.8\n')
        if filename == 'IN.json':
            return BytesIO(json.dumps(sample_chart()).encode())
        raise AssertionError(parsed.path)

    with TemporaryDirectory() as tmp, \
            patch.object(online_charts, 'DIRECTORY', Path(tmp)), \
            patch.object(online_charts, 'urlopen', fake_open):
        first = online_charts.load_catalog()
        assert first.version == 'test-1' and not first.from_cache
        assert first.songs[0].matching(('IN',), 15, 16) == (('IN', '15.8'),)
        assert not first.songs[0].matching(('AT',), None, None)
        older_chart = online_charts.download_chart(first.version, first.songs[0], 'IN')
        version, title = 'test-2', 'Synthetic B'
        requests.clear()
        second = online_charts.load_catalog()
        assert second.version == 'test-2' and second.songs[0].title == title and not second.from_cache
        assert len(requests) == 3
        assert all(url.query.startswith('_=') and header == 'no-cache' for url, header in requests)
        newer_chart = online_charts.download_chart(second.version, second.songs[0], 'IN')
        assert newer_chart != older_chart
        requests.clear()
        assert online_charts.download_chart(second.version, second.songs[0], 'IN') == newer_chart
        assert not requests
        before = (Path(tmp) / 'catalog.json').read_bytes()
        broken = True
        fallback = online_charts.load_catalog()
        assert fallback.from_cache and fallback.version == 'test-2'
        assert (Path(tmp) / 'catalog.json').read_bytes() == before
        offline = True
        fallback = online_charts.load_catalog()
        assert fallback.from_cache and fallback.songs == second.songs
        (Path(tmp) / 'catalog.json').write_text('["invalid"]', encoding='utf-8')
        try:
            online_charts.load_catalog()
        except OSError:
            pass
        else:
            raise AssertionError('A corrupt cache must not mask a network error')
    print('Windows: online refresh, difficulty filters, versioned chart cache, invalid/offline fallback OK')


if __name__ == '__main__':
    if len(sys.argv) == 1:
        for file in [*ROOT.glob('Android/**/*.py'), *ROOT.glob('Windows/**/*.py')]:
            compile(file.read_bytes(), str(file), 'exec')
        print('Python syntax OK', flush=True)
        for platform in ('android', 'windows'):
            subprocess.run([sys.executable, '-B', __file__, platform], check=True)
    elif sys.argv[1] == 'android':
        android_test()
    elif sys.argv[1] == 'windows':
        windows_test()
    else:
        raise SystemExit('Unknown platform')
