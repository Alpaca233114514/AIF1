"""Offline AIF1 diagnostics. See ANALYSIS.md for input and comparison rules."""
import argparse
import gzip
import json
import math
import sys
from bisect import bisect_left
from pathlib import Path

from arena_export import ROOT, read


def identifier(value):
    value = str(value)
    if not value or value in ('.', '..') or any(c in value for c in '/\\:\0'):
        raise ValueError('invalid file identifier')
    return value


def trajectory(replay, seat):
    h = replay['header']
    view = replay.get('meow', {}).get('view')
    if view:
        step = h['dt'] * view['every']
        return [(i * step, row[seat][0], row[seat][2])
                for i, row in enumerate(view['frames'])]
    return [(f['turn'] * h['dt'], f['cars'][seat]['s'], f['cars'][seat]['v'])
            for f in replay['frames']]


def lap(replay, seat, car):
    length = replay['header']['length']
    points = trajectory(replay, seat)
    if not points or not math.isfinite(length) or length <= 0:
        raise ValueError('invalid trajectory')
    distance = []
    for i, (t, s, v) in enumerate(points):
        if not all(map(math.isfinite, (t, s, v))) or (i and t <= points[i-1][0]):
            raise ValueError('invalid sample')
        distance.append(max(distance[-1], s) if i else s)

    def at(s):
        j = bisect_left(distance, s)
        if j == 0:
            return points[0][0], round(points[0][2]*3.6)
        a, x, u = points[j-1]
        b, y, v = points[j]
        f = (s-x)/(y-x)
        return a+(b-a)*f, round((u+(v-u)*f)*3.6)

    first = max(1, math.ceil(distance[0]/length))
    last = min(car['completed'], math.floor(distance[-1]/length))
    if last <= first:
        raise ValueError('没有完整非起步圈')
    times = [at(i*length)[0] for i in range(first, last+1)]
    elapsed, i = min((b-a, n) for n, (a, b) in enumerate(zip(times, times[1:]), first))
    if elapsed <= 0:
        raise ValueError('无效圈时')
    if car.get('best_lap') and abs(elapsed-car['best_lap']) > .15:
        raise ValueError('最快圈与回放相差超过 0.15 s')
    samples = [at((i+k/200)*length) for k in range(201)]
    start = samples[0][0]
    return dict(number=i+1, seconds=round(elapsed, 3), speed=[v for t, v in samples],
                time=[round(t-start, 3) for t, v in samples],
                context=context(replay, seat, samples, car))


def context(replay, seat, samples, car):
    # Only use telemetry covering this lap. Never infer tyre state from final standings.
    length = replay['header']['length']
    dt = replay['header']['dt']
    bins = [dict(flags=set(), tyres=set(), ages=[], times=[]) for _ in range(20)]
    edges = [t for t, _ in samples[::10]]
    view = replay.get('meow', {}).get('view')
    if view:
        for index, row in enumerate(view['frames']):
            t = index * (dt * view['every'])
            if edges[0] <= t <= edges[-1]:
                flags = bins[max(0, bisect_left(edges, t)-1)]['flags']
                if len(row) != len(replay['names']):
                    flags.add('交通未知')
                if any(abs(math.remainder(other[0]-row[seat][0], length)) <= 40
                       for j, other in enumerate(row) if j != seat):
                    flags.add('邻车≤40m')
    for frame in replay.get('frames', []):
        t = frame['turn']*dt
        if not edges[0] <= t <= edges[-1]:
            continue
        k = max(0, bisect_left(edges, t)-1)
        b = bins[k]
        b['times'].append(t)
        flags = b['flags']
        cars = frame['cars']
        c = cars[seat]
        if len(cars) != len(replay['names']) or c.get('s') is None:
            flags.add('交通未知')
        else:
            for j, other in enumerate(cars):
                if j == seat:
                    continue
                if other.get('s') is None:
                    flags.add('交通未知')
                elif abs(math.remainder(other['s']-c['s'], length)) <= 40:
                    flags.add('邻车≤40m')
        if c.get('compound') and isinstance(c.get('age'), (float, int)):
            b['tyres'].add(c['compound'])
            b['ages'].append(c['age'])
        else:
            flags.add('胎况未知')
        if not any(k in c for k in ('lane', 'pit_phase', 'pit')):
            flags.add('进站状态未知')
        if c.get('lane') in ('IN', 'SERVICE', 'OUT') or c.get('pit_phase') or (c.get('pit') or {}).get('serving'):
            flags.add('进站')
        if frame.get('control', {}).get('flag', c.get('race_flag', 'GREEN')) != 'GREEN':
            flags.add('非绿旗')
    for k, b in enumerate(bins):
        times = [edges[k], *b['times'], edges[k+1]]
        if not b['times'] or max(y-x for x, y in zip(times, times[1:])) > .51:
            b['flags'].add('遥测不足')
        if not b['times']:
            b['flags'].add('胎况未知')
        if car.get('stops') and not b['times']:
            b['flags'].add('有停站记录')
        b['flags'] = sorted(b['flags'])
        b['tyres'] = sorted(b['tyres'])
        ages = b.pop('ages')
        b['age'] = sum(ages)/len(ages) if ages else None
        del b['times']
    return bins


def diagnose(race):
    a, b = race['mine'], race['ref']
    rows = []
    for i, (x, y) in enumerate(zip(a['context'], b['context'])):
        j = i*10
        gap = round((a['time'][j+10]-a['time'][j])-(b['time'][j+10]-b['time'][j]), 3)
        flags = set(x['flags'] + y['flags'])
        if not race['weather']:
            flags.add('天气未知')
        if x['tyres'] != y['tyres'] or len(x['tyres']) > 1:
            flags.add('配方不同或换胎')
        if None not in (x['age'], y['age']) and abs(x['age']-y['age']) > 1:
            flags.add('胎龄差超过1')
        if race['baseline'] and not all(race['group']):
            flags.add('跨场条件缺失')
        label = ('疑似丢时' if flags else '可确认用时落后') if gap >= .025 else (
            '领先' if gap <= -.025 else '差距较小')
        rows.append(dict(gap=gap, label=label, flags=sorted(flags)))
    return rows


def version_of(replay, car, seat, row, doc, team, fallback):
    versions = replay['header'].get('versions') or {}
    version = versions[seat] if isinstance(versions, list) else versions.get(team)
    values = [car.get('version'), version]
    # Summary attributes belong only to the explicitly identified participant.
    if row.get('team', doc.get('team')) == team:
        values.append(row.get('version', doc.get('version')))
    known = {str(v) for v in values if v is not None}
    if len(known) > 1:
        raise ValueError('版本信息冲突')
    return next(iter(known), fallback)


def load_races(path, team, version, fallback, tracks, warnings, opponents):
    doc = read(path)
    for row in doc['races']:
        source = f"{path.name}/{row.get('id', '?')}"
        try:
            rid = identifier(row['id'])
            key = identifier(row['track'])
            with gzip.open(path.parent/'replays'/(rid+'.json.gz')) as f:
                replay = json.load(f)
            names, h = replay['names'], replay['header']
            if h.get('track', key) != key or names.count(team) != 1:
                raise ValueError('赛道不符或车手缺失、重名')
            seat = names.index(team)
            cars = replay['result']['stats']['cars']
            if len(cars) != len(names) or any(c.get('team', n) != n for c, n in zip(cars, names)):
                raise ValueError('成绩与座位不匹配')
            car = cars[seat]
            ver = version_of(replay, car, seat, row, doc, team, fallback)
            if version is not None and ver != str(version):
                if ver is None:
                    raise ValueError('缺少版本号')
                continue
            mine = lap(replay, seat, car)
            ref = None
            if opponents:
                for j in sorted((j for j in range(len(cars)) if j != seat and cars[j]['completed'] >= 2),
                                key=lambda j: cars[j].get('best_lap') or math.inf):
                    try:
                        candidate = lap(replay, j, cars[j])
                    except (KeyError, ValueError, IndexError, TypeError) as exc:
                        warnings.append(f'{source} / {names[j]}: {exc}')
                        continue
                    if ref is None or candidate['seconds'] < ref['seconds']:
                        ref = dict(candidate, name=names[j])
            if key not in tracks:
                track = read(ROOT/(key+'.json'))
                pts = track['samples']
                tracks[key] = dict(name=track.get('cn', key), length=h['length'],
                                   path=[[round(x), round(z)] for _, x, y, z, *_ in
                                         (pts[round(i*len(pts)/200)%len(pts)] for i in range(201))])
            if tracks[key]['length'] != h['length']:
                raise ValueError('赛道长度不一致')
            weather = replay.get('meow', {}).get('weather') or (h.get('surface') or {}).get('weather')
            group = [key, weather, h.get('physics'), h.get('rules'), h.get('laps')]
            yield dict(track=key, weather=weather, group=group, id=rid, version=ver,
                       grid=car.get('grid', seat+1), place=car.get('place'), status=car.get('status'),
                       stops=car.get('stops'), penalty_sec=car.get('penalty_s'), mine=mine, ref=ref)
        except (OSError, EOFError, ValueError, KeyError, IndexError, TypeError, ArithmeticError) as exc:
            warnings.append(f'{source}: {exc}')


def extract(summary, team, version=None, baseline=None, baseline_version=None,
            assume_version=None, assume_baseline_version=None):
    tracks, warnings, races = {}, [], []
    compare = baseline is not None or baseline_version is not None
    if compare and (version is None or baseline_version is None or str(version) == str(baseline_version)):
        raise ValueError('跨版本比较需要两个不同的版本号')
    same_file = baseline is None or baseline.resolve() == summary.resolve()
    if compare and same_file and assume_version != assume_baseline_version:
        raise ValueError('同一文件不能使用两套缺省版本，请分开提供汇总')
    bases = list(load_races(baseline or summary, team, baseline_version, assume_baseline_version,
                            tracks, warnings, False)) if compare else []
    for r in load_races(summary, team, version, assume_version, tracks, warnings, not compare):
        r['baseline'] = compare
        if compare:
            matches = [b for b in bases if b['group'] == r['group'] and r['weather']
                       and b['id'] != r['id']]
            if matches:
                best = min(matches, key=lambda b: b['mine']['seconds'])
                r['ref'] = dict(best['mine'], name=f"{team} v{best['version']} · {best['id']}")
        if not r['ref']:
            warnings.append(f"{r['id']}: 无可比基准")
            continue
        r['sectors'] = diagnose(r)
        races.append(r)
    if not races:
        raise ValueError('没有可比较的比赛\n' + '\n'.join(warnings))
    return dict(team=team, tracks={r['track']: tracks[r['track']] for r in races},
                races=races, warnings=warnings, assumptions=[assume_version, assume_baseline_version])


def build(summary, out, **options):
    if out.resolve() in (summary.resolve(), (options.get('baseline') or summary).resolve()):
        raise ValueError('输出不能覆盖输入')
    sample = extract(summary, **options)
    for warning in sample['warnings']:
        print(warning, file=sys.stderr)
    payload = json.dumps(sample, ensure_ascii=False, allow_nan=False).replace('<', r'\u003c')
    if out.suffix.lower() == '.json':
        out.write_text(payload, 'utf8')
        return
    script = (ROOT/'analysis-demo.js').read_text('utf8')
    html = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>AIF1 · 车手诊断</title><style>
body{--ink:#202522;--muted:#596560;--paper:#fff;--line:#dce3df;--soft:#eaf0ed;
--accent:#bb490d;--mono:ui-monospace,monospace;color:var(--ink);font:15px/1.6 system-ui;
max-width:1320px;margin:3vw auto;padding:0 2vw}main{container:garage / inline-size}
button{font:inherit}select{max-width:100%}details{overflow-wrap:anywhere}
</style><h1></h1><details><summary></summary><pre></pre></details><main><div class="eng"></div></main>
<script type="module">"""
    out.write_text(html + script + '\nmountDemo(' + payload + ')</script></html>', 'utf8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('summary', type=Path)
    parser.add_argument('out', type=Path, help='offline .html or machine-readable .json')
    parser.add_argument('--team', required=True, help='exact replay name')
    parser.add_argument('--version')
    parser.add_argument('--baseline', type=Path, help='reference summary (defaults to same file)')
    parser.add_argument('--baseline-version')
    parser.add_argument('--assume-version', help='fallback ONLY for unversioned target replays')
    parser.add_argument('--assume-baseline-version', help='fallback ONLY for unversioned reference replays')
    try:
        build(**vars(parser.parse_args()))
    except (ValueError, OSError, KeyError) as exc:
        parser.error(str(exc))
