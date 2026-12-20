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

    with TemporaryDirectory() as tmp:
        p = Path(tmp)
        planning.PLAN_DIR = p / 'plans'
        chart = p / 'sample.json'
        chart.write_text(json.dumps(sample_chart()), encoding='utf-8')
        for algo in ('algo1', 'algo2'):
            original = planning.read_plan(planning.prepare(chart, algo, False))
            mirror = planning.read_plan(planning.prepare(chart, algo, True))
            assert original.first_note_ms == mirror.first_note_ms == 1000
            assert original.events.keys() == mirror.events.keys()
            for t, events in original.events.items():
                assert len(events) == len(mirror.events[t])
                for a, b in zip(events, mirror.events[t]):
                    assert (a.pointer, a.action) == (b.pointer, b.action)
                    assert abs(a.pos[0] + b.pos[0] - 1280) < 0.001
                    assert abs(a.pos[1] - b.pos[1]) < 0.001
            print(f'Windows: {algo}, cache and mirroring OK')
        for count in (1, 3, 10):
            assert len(planning.test_plan(count).events) == count * 2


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
