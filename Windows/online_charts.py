"""通过 Android 版使用的在线资源源加载曲目与官谱。"""

import hashlib
import json
import math
import re
import time
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.error import URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from planning import ROOT

DIFFICULTIES = ('EZ', 'HD', 'IN', 'AT')
SOURCES = (
    'https://raw.githubusercontent.com/7aGiven/Phigros_Resource/refs/heads/',
    'https://cdn.jsdelivr.net/gh/7aGiven/Phigros_Resource@',
)
DIRECTORY = ROOT / 'online-charts'
MAX_CATALOG = 1024 * 1024
MAX_CHART = 32 * MAX_CATALOG


@dataclass(frozen=True)
class Song:
    id: str
    title: str
    composer: str
    levels: tuple[str, ...]

    def matching(self, difficulties, minimum, maximum):
        result = []
        for name, level in zip(DIFFICULTIES, self.levels):
            if not level or (difficulties and name not in difficulties):
                continue
            if minimum is not None or maximum is not None:
                try:
                    rating = float(level)
                except ValueError:
                    continue
                if (
                    not math.isfinite(rating)
                    or (minimum is not None and rating < minimum)
                    or (maximum is not None and rating > maximum)
                ):
                    continue
            result.append((name, level))
        return tuple(result)


@dataclass(frozen=True)
class Catalog:
    version: str
    songs: tuple[Song, ...]
    from_cache: bool = False


def _fetch(relative, limit, decode, *, refresh=False):
    last_error = None
    headers = {'User-Agent': 'Phigros-Autoplay-Windows'}
    if refresh:
        # 与 Android 1.5.8 一致：曲库请求不复用 CDN 中的旧响应。
        relative += f'?_={time.time_ns()}'
        headers.update({'Cache-Control': 'no-cache', 'Pragma': 'no-cache'})
    for origin in SOURCES:
        try:
            request = Request(origin + relative, headers=headers)
            with urlopen(request, timeout=8) as response:
                data = response.read(limit + 1)
            if len(data) > limit:
                raise ValueError('线上文件超过大小限制')
            return decode(data)
        except (OSError, URLError, ValueError) as exc:
            last_error = exc
    raise OSError(f'无法下载 {relative}') from last_error


def _save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(data)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _catalog(version, info, difficulty):
    version = version.strip()
    if not 0 < len(version) <= 80:
        raise ValueError('在线曲库版本无效')
    levels = {}
    for line in difficulty.splitlines():
        song_id, *ratings = map(str.strip, line.split('\t'))
        levels[song_id] = tuple((ratings + [''] * 4)[:4])
    songs = []
    for line in info.splitlines():
        fields = [field.strip() for field in line.split('\t')]
        if len(fields) < 2:
            continue
        song_id, title = fields[:2]
        ratings = levels.get(song_id, ())
        if song_id and title and not re.search(r'[/\\\x00-\x1f]', song_id) and any(ratings):
            songs.append(Song(song_id, title, fields[2] if len(fields) > 2 else '', ratings))
    if not songs:
        raise ValueError('在线曲库为空')
    return version, tuple(sorted(songs, key=lambda song: song.title.casefold()))


def load_catalog():
    path = DIRECTORY / 'catalog.json'
    try:
        files = [
            _fetch('info/' + name, MAX_CATALOG, lambda data: data.decode('utf-8-sig'), refresh=True)
            for name in ('version.txt', 'info.tsv', 'difficulty.tsv')
        ]
        version, songs = _catalog(*files)
    except (OSError, ValueError) as refresh_error:
        # 只有网络或数据校验失败才使用本地缓存，缓存新鲜程度不再阻止刷新。
        try:
            cached = json.loads(path.read_text(encoding='utf-8'))
            if not isinstance(cached, list) or len(cached) != 3 or not all(isinstance(x, str) for x in cached):
                raise ValueError('曲库缓存无效')
            version, songs = _catalog(*cached)
        except (OSError, TypeError, ValueError):
            raise refresh_error from None
        return Catalog(version, songs, from_cache=True)
    try:
        _save(path, json.dumps(files, ensure_ascii=False).encode('utf-8'))
    except OSError:
        # 缓存目录不可写时仍可浏览本次已成功获取的曲库。
        pass
    return Catalog(version, songs)


def _check_chart(data):
    chart = json.loads(data)
    if (
        not isinstance(chart, dict)
        or chart.get('formatVersion') not in (1, 2, 3)
        or not isinstance(chart.get('judgeLineList'), list)
        or not chart['judgeLineList']
    ):
        raise ValueError('在线文件不是可用的官谱 JSON')
    return data


def download_chart(version, song, difficulty):
    if difficulty not in {name for name, _ in song.matching((), None, None)}:
        raise ValueError('该曲目没有这一难度')
    token = hashlib.sha256(f'{version}\n{song.id}\n{difficulty}'.encode()).hexdigest()[:24]
    title = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', song.title).strip(' .')[:40] or '谱面'
    path = DIRECTORY / token / f'{title} [{difficulty}].json'
    try:
        if path.stat().st_size <= MAX_CHART:
            _check_chart(path.read_bytes())
            return path
    except (OSError, ValueError):
        pass
    relative = f'chart/{quote(song.id + ".0", safe="")}/{difficulty}.json'
    _save(path, _fetch(relative, MAX_CHART, _check_chart))
    return path
