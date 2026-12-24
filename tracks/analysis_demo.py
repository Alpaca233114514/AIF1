"""Build a private offline Arena demo from a race summary and adjacent replays/."""
import argparse
import gzip
import json
from bisect import bisect_left
from pathlib import Path

from arena_export import preview, ROOT


def lap(view, seat, length, dt, count):
    frames = [row[seat] for row in view["frames"]]
    distance = []
    for row in frames:
        distance.append(max(distance[-1] if distance else -1000, row[0]))
    step = dt * view["every"]

    def at(s):
        j = bisect_left(distance, s)
        f = (s-distance[j-1])/(distance[j]-distance[j-1])
        v = frames[j-1][2]*(1-f)+frames[j][2]*f
        return (j-1+f)*step, round(v*3.6)

    # 按距离插值过线，排除起步圈。 Interpolate crossings and skip the standing start.
    times = [at(i*length)[0] for i in range(1, count+1) if i*length <= distance[-1]]
    elapsed, i = min((b-a, i) for i,(a,b) in enumerate(zip(times,times[1:]),1))
    samples = [at((i+k/200)*length) for k in range(201)]
    return dict(number=i+1, seconds=round(elapsed,2), speed=[v for t,v in samples],
                time=[round(t-times[i-1],3) for t,v in samples])


def extract(summary):
    tracks, races = {}, []
    for row in json.loads(summary.read_text('utf8'))['races']:
        with gzip.open(summary.parent/'replays'/(row['id']+'.json.gz')) as f:
            replay = json.load(f)
        h, m = replay['header'], replay['meow']
        cars = replay['result']['stats']['cars']
        seat = row['grid']-1
        assert replay['names'][seat] == 'Slipstream'
        key = row['track']
        if key not in tracks:
            track = json.loads((ROOT/(key+'.json')).read_text('utf8'))
            pts = track['samples']
            tracks[key] = dict(name=track['cn'], length=h['length'],
                               path=[[round(x),round(z)] for _,x,y,z,*_ in
                                     (pts[round(i*len(pts)/200)%len(pts)] for i in range(201))])
        def best(j):
            car = cars[j]
            result = lap(m['view'],j,h['length'],h['dt'],car['completed'])
            if abs(result['seconds']-car['best_lap']) > .15:
                raise ValueError(f"{key} seat {j}: check replay alignment")
            return result
        other = min((j for j,c in enumerate(cars) if j!=seat and c.get('best_lap')),
                    key=lambda j:cars[j]['best_lap'])
        race = {k:row[k] for k in ('track','grid','place','penalty_sec','status','stops')}
        race.update(weather=m['weather'], mine=best(seat) if cars[seat]['completed']>=2 else None,
                    ref=best(other))
        races.append(race)
    return dict(tracks=tracks,races=races), h['designs'][seat]


def build(summary, out):
    sample, design = extract(summary)
    entry = dict(team='Slipstream', version=9, design=design, livery='bloom-into-you',
                 rating=json.loads(summary.read_text('utf8'))['rating']['rating'],races=len(sample['races']))
    data = dict(myId='Slipstream',board=dict(standings=[entry]),events=[],layouts={})
    html = preview(data).replace('view="rank"', 'view="bot" item="me"',1)
    script = (ROOT/'analysis-demo.js').read_text('utf8')
    payload = json.dumps(sample,ensure_ascii=False).replace('<',r'\u003c')
    hook = '<script type="module">\n'+script+'\nmountDemo('+payload+')</script>'
    out.write_text(html.replace('</body>',hook+'</body>'), 'utf8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('summary',type=Path)
    parser.add_argument('out',type=Path)
    args = parser.parse_args()
    build(args.summary,args.out)
