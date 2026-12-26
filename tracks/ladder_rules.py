"""AIF1 local ladder statistics and scheduling. No driver execution or I/O."""
from collections import Counter, defaultdict
from itertools import combinations
from math import comb
import random
from arena import bt
from race_control import adjusted_time
from race_formats import race_format

MODES = ("near","near","cross","near","placement","near","near","cross","near","near")
GRID = 8
LADDER_GRID = 22


def qualifying_grid(results,track_index):
    if not results:
        return []
    # 先轮换全部报名队，排位失败者仍占轮换位置。 Rotate before dropping non-starters.
    teams = sorted(results)
    offset = track_index%len(teams)
    order = teams[offset:]+teams[:offset]
    def key(team):
        row = results[team]
        return row.get("adjusted_time",row["finish"]),row["splits"][1],row["splits"][0]
    return sorted((t for t in order if results[t]["finish"] is not None),key=key)


def classification_key(car, ruleset, *, legacy_classification=False):
    if not ruleset.multi and (car.get("classified") or "lap_start" in car):
        raise ValueError("单圈成绩不能包含多圈分类或过线记录")
    if car.get("retired") or car.get("status") in ("DSQ", "DNS"):
        return None
    if ruleset.multi:
        if not legacy_classification and (car.get("status")=="DNF" or car.get("flag")=="RETIRED"
                                          or ("finish" in car and car["finish"] is None)):
            return None
        return (-car["completed"], adjusted_time(car)) if car.get("classified") else None
    return adjusted_time(car)


def points(cars,mode="sprint",*,legacy_classification=False):
    ruleset = race_format(mode)
    keys = [classification_key(c, ruleset, legacy_classification=legacy_classification) for c in cars]
    counts = Counter(k for k in keys if k is not None)
    awards = {}
    pos = 0
    for key in sorted(counts):
        ties = counts[key]
        # 并列跨过积分区末位时，区外名次按零分参与平分。 Split occupied places including zero-point slots.
        awards[key] = pos+1, sum(ruleset.points[pos:pos+ties])/ties
        pos += ties
    for car,key in zip(cars,keys):
        if key is None:
            car.update(place=None, points=0)
        else:
            car["place"], car["points"] = awards[key]
    return sorted(cars,key=lambda c:c["place"] or len(cars)+1)


def championship(events):
    slots = max([GRID]+[len(e["cars"]) for e in events])
    totals = defaultdict(lambda: [0]*(slots+1))
    for e in events:
        for c in e["cars"]:
            record = totals[c["team"]]
            record[0] += c["points"]
            if c["place"]:
                record[c["place"]] += 1
    out = []
    previous = None
    for t in sorted(sorted(totals),key=totals.get, reverse=True):
        if previous != totals[t]:
            rank = len(out)+1
        out.append(dict(team=t,rank=rank,points=totals[t][0],places=totals[t][1:]))
        previous = totals[t]
    return out


def active_rows(events, roster):
    # 只撤下涉及旧版的对比，保留仍在役的对手之间的结果。 Keep unaffected pairs.
    for e in events:
        cars = [c for c in e["cars"] if c["team"] in roster and
                c["version"] == roster[c["team"]]["version"]]
        if len(cars)>=2:
            yield dict(track=e["track"],kind=e["kind"],cars=cars,size=len(e["cars"]))


def fit(rows, roster):
    counts = Counter(r["kind"] for r in rows)
    pairs = defaultdict(lambda:[0.,0.])
    for r in rows:
        # 类别等权，按原参赛数分摊，避免退役使剩余对比涨权。 Preserve the original pair share.
        weight = len(rows)/(len(counts)*counts[r["kind"]]*comb(r["size"],2))
        for a,b in combinations(sorted(r["cars"],key=lambda c:c["team"]),2):
            p = pairs[a["team"],b["team"]]
            x,y = a["place"] or 99,b["place"] or 99
            p[0] += weight
            p[1] += weight*(.5 if x==y else int(x<y))
    for team in roster:
        pairs[team,""] = (1.,.5)
    result = bt.solve(pairs,[*roster,""],"") if roster else {}
    return {t:1500+result[t] for t in roster}


def board(events, roster, catalog, detail=True, samples=0):
    rows = list(active_rows(events,roster))
    rating = fit(rows,roster)
    tracks = sorted({r["track"] for r in rows})
    probes = []
    if detail and len(tracks)>=3:
        probes = [fit([r for r in rows if r["track"]!=track],roster) for track in tracks]
    # 同场比较相关，按整条赛道重抽。 Resample circuit blocks, never individual pairs.
    draws = defaultdict(list)
    if samples and len(tracks)>=4:
        rng = random.Random(613)
        groups = {k:[r for r in rows if r["track"]==k] for k in tracks}
        for _ in range(samples):
            batch = [r for k in rng.choices(tracks,k=len(tracks)) for r in groups[k]]
            for t,value in fit(batch,roster).items():
                draws[t].append(value)
    stats = {t: (Counter(),set(),set()) for t in roster}
    for r in rows:
        group = {c["team"] for c in r["cars"]}
        for t in group:
            freq,kinds,opponents = stats[t]
            freq[r["track"]] += 1
            kinds.add(r["kind"])
            opponents.update(group-{t})
    out = []
    for t in sorted(sorted(roster),key=lambda t:round(rating[t],8),reverse=True):
        freq,kinds,opponents = stats[t]
        eligible = (len(roster)>1 and len(opponents)>=min(GRID-1,len(roster)-1)
                    and set(catalog.values())<=kinds and sum(freq.values())>=4)
        sensitivity = None
        if probes and len(freq)>=3:
            sensitivity = round(max(abs(p[t]-rating[t]) for p in probes),2)
        interval = None
        if draws[t] and len(freq)>=4:
            values = sorted(draws[t])
            interval = [round(values[round(q*(samples-1))],2) for q in (.025,.975)]
        out.append(dict(team=t,version=roster[t]["version"],rating=round(rating[t],2),
                        provisional=not eligible, races=sum(freq.values()),opponents=len(opponents),
                        tracks=dict(freq),types=sorted(kinds),leave_one_track_delta=sensitivity,
                        bootstrap_95=interval))
    last = None
    for i,r in enumerate(out,1):
        if r["rating"] != last:
            rank = i
        r["rank"] = rank
        last = r["rating"]
    return out


def signature(track, teams, roster):
    return (track,tuple(sorted((t,roster[t]["version"]) for t in teams)))


def schedule(events, roster, catalog, *, classic=False, new_only=False, deferred=()):
    if len(roster)<2:
        return None
    table = board(events,roster,catalog,False)
    stats = {r["team"]:r for r in table}
    order = sorted(stats,key=lambda t:-(stats[t]["rating"] if stats[t]["races"] else roster[t].get("hint",1500)))
    pos = {t:i for i,t in enumerate(order)}
    last, met, seen = {},Counter(),set()
    for i,e in enumerate(events):
        seen.add((e["track"],tuple(sorted((c["team"],c["version"]) for c in e["cars"]))))
        group = sorted(c["team"] for c in e["cars"] if c["team"] in roster
                       and c["version"]==roster[c["team"]]["version"])
        last.update(dict.fromkeys(group,i))
        met.update(combinations(group,2))
    mode = MODES[len(events)%len(MODES)]
    waiting = sorted(order,key=lambda t:(last.get(t,-1),stats[t]["races"],t))
    if mode=="placement":
        waiting.sort(key=lambda t:(not stats[t]["provisional"],stats[t]["races"]))
    size = min(GRID if classic else LADDER_GRID,len(order))
    for pivot in waiting:
        if new_only and pivot in last:
            continue
        pool = [t for t in order if t!=pivot]
        def weight(t):
            distance = abs(pos[t]-pos[pivot])
            return (mode=="near" and distance>10,met[tuple(sorted((pivot,t)))],
                    last.get(t,-1),-distance if mode=="cross" else distance,t)
        pool.sort(key=weight)
        if mode=="placement":
            picks = sorted(order,key=pos.get)
            slots = [picks[round(j*(len(picks)-1)/(size-1))] for j in range(size)]
            pool = list(dict.fromkeys([t for t in slots if t!=pivot]+pool))
        # 优先均衡整组的类别覆盖，再选择冷门赛道。 Balance categories before tracks.
        for rest in combinations(pool,size-1):
            group = [pivot,*rest]
            available = [k for k in catalog if signature(k,group,roster) not in seen]
            if deferred:
                revisions = tuple(sorted(roster[t]["revision"] for t in group))
                available = [k for k in available if (k,revisions) not in deferred]
            if not available:
                continue
            counts = {t:Counter() for t in group}
            for t in group:
                for k,n in stats[t]["tracks"].items():
                    counts[t][catalog[k]] += n
            def priority(k):
                by_kind = [counts[t][catalog[k]] for t in group]
                return (sum(n>0 for n in by_kind),sum(by_kind),
                        sum(stats[t]["tracks"].get(k,0) for t in group))
            key = min(available,key=priority)
            return dict(mode=mode,track=key,kind=catalog[key],teams=group)
    return None


def extra_tables(events, roster=None):
    poles, finished, starts, slides = Counter(),Counter(),Counter(),Counter()
    records, top, versions = {},{},defaultdict(lambda:defaultdict(list))
    for e in events:
        for c in e["cars"]:
            t,v,q = c["team"],c["version"],c["qualifying"]
            if q is not None and c["status"]!="DNS":
                versions[t,v][e["track"]].append(q)
            if roster is not None and (t not in roster or v!=roster[t]["version"]):
                continue
            starts[t]+=1
            poles[t]+=int(c["grid"]==1)
            slides[t]+=c["slides"]
            finished[t]+=int(c["finish"] is not None)
            if c["finish"] is not None:
                top[t]=max(top.get(t,0),c["peak_kmh"])
            if q is not None and (e["track"] not in records or q<records[e["track"]]["seconds"]):
                records[e["track"]] = dict(team=t,seconds=q)
    progress=[]
    for t,info in (roster or {}).items():
        v=info["version"]
        old,new=versions[t,v-1],versions[t,v]
        common=sorted(old.keys() & new.keys())
        if common:
            diffs=[min(old[k])-min(new[k]) for k in common]
            progress.append(dict(team=t,tracks=common,seconds_gained=round(sum(diffs)/len(diffs),6)))
    return dict(poles=poles.most_common(),qualifying_records=records,
                peak_kmh=sorted(top.items(),key=lambda p:-p[1]),
                reliability=sorted([dict(team=t,starts=starts[t],finishes=finished[t],slides=slides[t],
                                         rate=round(finished[t]/starts[t],4)) for t in starts],
                                   key=lambda r:(-r["rate"],r["slides"]/r["starts"])),
                improvements=sorted(progress,key=lambda r:-r["seconds_gained"]))
