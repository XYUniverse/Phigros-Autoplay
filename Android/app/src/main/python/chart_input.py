"""从本地谱面或 PEZ 包中读取谱面数据。"""
import json
from collections import defaultdict
from pathlib import Path, PurePosixPath
from posixpath import normpath
from zipfile import BadZipFile, ZipFile, is_zipfile
from zlib import error as ZlibError

from chart import Chart

_MAX_CHART = 64 * 1024 * 1024
_MAX_METADATA = 64 * 1024
_CHART_EXTENSIONS = {'.json', '.pec'}


def _read(stream, limit):
    data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError('谱面或元数据文件过大')
    return data


def _text(data):
    if data.startswith((b'\xff\xfe', b'\xfe\xff')):
        return data.decode('utf-16')
    try:
        return data.decode('utf-8-sig')
    except UnicodeDecodeError:
        return data.decode('gb18030')


def _document(data):
    source = _text(data)
    first = source.lstrip()
    if first.startswith('{'):
        chart = json.loads(source)
        if 'judgeLineList' in chart:
            if 'BPMList' in chart:
                return 'rpe', chart
            if 'formatVersion' in chart:
                return 'official', chart
    else:
        lines = [line.strip() for line in source.splitlines() if line.strip()]
        if lines:
            try:
                float(lines[0])
            except ValueError:
                return None
            if any(line.split()[0] in ('n1', 'n2', 'n3', 'n4') for line in lines[1:]):
                return 'pec', source
    return None


def _member_path(name):
    return normpath(name.replace('\\', '/'))


def _archive_chart(archive):
    by_path = defaultdict(list)
    for entry in archive.infolist():
        if entry.is_dir():
            continue
        path = _member_path(entry.filename)
        if not path.startswith(('/', '../', '__MACOSX/')) and path != '..':
            by_path[path.casefold()].append(entry)

    def read_entry(entry, limit):
        if entry.file_size > limit:
            raise ValueError('PEZ 中的谱面或元数据文件过大')
        with archive.open(entry) as stream:
            return _read(stream, limit)

    def reference(path, value):
        for target in (_member_path(str(PurePosixPath(path).parent / value)), _member_path(value)):
            found = by_path.get(target.casefold(), ())
            if len(found) > 1:
                raise ValueError('PEZ 中有重名的谱面文件')
            if found:
                return found[0]
        raise ValueError('PEZ 元数据指定的 Chart 文件不存在')

    selected = {}
    for path, entries in by_path.items():
        if PurePosixPath(path).name not in ('info.txt', 'info.yml', 'info.yaml'):
            continue
        for entry in entries:
            for line in _text(read_entry(entry, _MAX_METADATA)).splitlines():
                key, _, value = line.partition(':')
                if key.strip().casefold() != 'chart' or not value.strip():
                    continue
                value = value.strip()
                if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                    value = value[1:-1]
                member = reference(path, value.replace('\\', '/'))
                selected[member.header_offset] = member
    if len(selected) > 1:
        raise ValueError('PEZ 包含多张谱面，请选择只含一个难度的谱面包')

    budget = _MAX_CHART * 2
    match = None
    for path, entries in by_path.items():
        if selected or PurePosixPath(path).suffix not in _CHART_EXTENSIONS:
            continue
        if path.endswith('blockarealist.json'):
            continue
        for entry in entries:
            budget -= entry.file_size
            if budget < 0:
                raise ValueError('未能定位谱面，请在 PEZ 的 info.txt 中指定 Chart')
            try:
                doc = _document(read_entry(entry, _MAX_CHART))
            except (ValueError, UnicodeError):
                continue
            if doc is None:
                continue
            if match is not None:
                raise ValueError('PEZ 包含多张谱面，请在 info.txt 中指定 Chart')
            match = (entry, doc)
    if selected:
        member = next(iter(selected.values()))
        match = (member, _document(read_entry(member, _MAX_CHART)))
    if match is None or match[1] is None:
        raise ValueError('PEZ 中没有找到官谱 JSON、RPE JSON 或 PEC 谱面')

    member, (kind, chart) = match
    if kind != 'pec' and 'blockAreaList' not in chart and 'BlockAreaList' not in chart:
        chart_path = PurePosixPath(_member_path(member.filename).casefold())
        names = (chart_path.stem + '.blockarealist.json', 'blockarealist.json')
        candidates = dict.fromkeys([str(chart_path.with_name(name)) for name in names] + list(names))
        sidecar = (by_path.get(path, ()) for path in candidates)
        for entries in sidecar:
            if entries:
                if len(entries) != 1:
                    raise ValueError('PEZ 中有重名的噪域文件')
                extra = json.loads(_text(read_entry(entries[0], _MAX_CHART)))
                chart['blockAreaList'] = extra.get('blockAreaList', extra.get('BlockAreaList', []))
                break
    return kind, chart


def load_document(path):
    path = Path(path)
    try:
        if is_zipfile(path):
            with ZipFile(path) as archive:
                kind, payload = _archive_chart(archive)
        else:
            with path.open('rb') as stream:
                if stream.read(2) == b'PK':
                    raise ValueError('PEZ 压缩包损坏')
                stream.seek(0)
                document = _document(_read(stream, _MAX_CHART))
            if document is None:
                raise ValueError('无法识别谱面格式。请选择 JSON、PEC 或 PEZ')
            kind, payload = document
    except (BadZipFile, EOFError, NotImplementedError, RuntimeError, ZlibError) as exc:
        raise ValueError('无法解读 PEZ 压缩包，文件可能损坏或已加密') from exc
    return kind, payload


def parse_document(kind, payload, *, visuals=False):
    if kind == 'official':
        return Chart.from_dict(payload)

    from fan_chart import parse_pec, parse_rpe
    try:
        return (parse_rpe if kind == 'rpe' else parse_pec)(payload, visuals=visuals)
    except (KeyError, TypeError, IndexError, ZeroDivisionError, OverflowError) as exc:
        raise ValueError(f'{kind.upper()} 谱面数据不完整或格式无效') from exc


def load_chart(path):
    return parse_document(*load_document(path))
