"""AIF1 local ladder statistics and scheduling. No driver execution or I/O."""
from collections import Counter, defaultdict
from itertools import combinations
from math import comb
from statistics import mean
import random
from arena import bt
from race_control import adjusted_time
from race_formats import race_format

MODES = ("near","near","cross","near","placement","near","near","cross","near","near")
GRID = 8
LADDER_GRID = 22
PLACEMENT_RACES = 4
PLACEMENT_SEATS = 3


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


def fit(rows, roster, *, official_teams=None):
    """None preserves the local 1500 ladder. A set selects the pairwise, AI-anchored ladder."""
    counts = Counter(r["kind"] for r in rows)
    pairs = defaultdict(lambda:[0.,0.])
    played = set()
    for r in rows:
        # 两种模式均保留赛道类别系数。 Only the local ladder splits one unit across the grid.
        divisor = comb(r["size"],2) if official_teams is None else 1
        weight = len(rows)/(len(counts)*counts[r["kind"]]*divisor)
        played.update(c["team"] for c in r["cars"])
        for a,b in combinations(sorted(r["cars"],key=lambda c:c["team"]),2):
            p = pairs[a["team"],b["team"]]
            x,y = a["place"] or 99,b["place"] or 99
            p[0] += weight
            p[1] += weight*(.5 if x==y else int(x<y))
    for team in roster:
        pairs[team,""] = (1.,.5)
    result = bt.solve(pairs,[*roster,""],"") if roster else {}
    if official_teams is None:
        return {t:1500+result[t] for t in roster}
    # 未出赛版本不移动锚点。 Unrated versions start at zero and stay out of the reference.
    anchors = played.intersection(official_teams) or played
    origin = sum(result[t] for t in sorted(anchors))/len(anchors) if anchors else 0.
    return {t:result[t]-origin if t in played else 0. for t in roster}


def board(events, roster, catalog, detail=True, samples=0, *, official_teams=None):
    rows = list(active_rows(events,roster))
    def estimate(batch):
        return fit(batch,roster,official_teams=official_teams)
    rating = estimate(rows)
    tracks = sorted({r["track"] for r in rows})
    probes = []
    if detail and len(tracks)>=3:
        probes = [estimate([r for r in rows if r["track"]!=track]) for track in tracks]
    # 同场比较相关，按整条赛道重抽。 Resample circuit blocks, never individual pairs.
    draws = defaultdict(list)
    if samples and len(tracks)>=4:
        rng = random.Random(613)
        groups = {k:[r for r in rows if r["track"]==k] for k in tracks}
        for _ in range(samples):
            batch = [r for k in rng.choices(tracks,k=len(tracks)) for r in groups[k]]
            for t,value in estimate(batch).items():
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
                    and set(catalog.values())<=kinds and sum(freq.values())>=PLACEMENT_RACES)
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
    assign_ranks(out)
    return out


def assign_ranks(rows):
    """Assign competition ranks to rows already sorted by descending score."""
    last = None
    for i,r in enumerate(rows,1):
        if r["rating"] != last:
            rank = i
        r["rank"] = rank
        last = r["rating"]


def gp_awards(cars):
    """Keep actual finish positions and split the occupied slots across ties."""
    gp = race_format("gp").points
    ties = Counter(c["place"] for c in cars if c["place"])
    for c in cars:
        p = c["place"]
        yield sum(gp[p-1:p-1+ties[p]]) / ties[p] if p else 0.


def apply_gp_points(cars):
    for car,award in zip(cars,gp_awards(cars)):
        car["points"] = award


def placed(runs, kinds, opponents, required, size):
    return (runs >= PLACEMENT_RACES and required <= kinds
            and len(opponents) >= min(GRID-1, size-1))


def composite_board(events, roster, catalog, *, official_teams):
    """Tokyo standings for one scoring period. Scheduling still uses board()."""
    gp = race_format("gp").points
    results = {t: defaultdict(list) for t in roster}
    opponents = defaultdict(set)
    required = set(catalog.values())
    races = []
    for e in events:
        cars = [c for c in e["cars"] if not c.get("reserve")]
        races.append(dict(track=e["track"], kind=e["kind"], cars=cars))
        field = {c["team"] for c in cars}
        for c,pts in zip(e["cars"],gp_awards(e["cars"])):
            t, p = c["team"], c["place"]
            if c.get("reserve") or t not in roster or roster[t]["version"] != c["version"]:
                continue
            # 对手换版不撤销定位进度。 Count actual starts independently of active BT pairs.
            opponents[t].update(field - {t})
            results[t][e["kind"]].append((e["track"], p, pts))

    rows = board(races, roster, catalog, False, official_teams=official_teams)
    pool = {r["team"]:r["rating"] for r in rows if r["races"]}
    for r in rows:
        team, bt_score = r["team"], r["rating"]
        kinds = results[team]
        finishes = [race for group in kinds.values() for race in group]
        n = len(finishes)
        avg = mean(mean(x[2] for x in group) for group in kinds.values()) if n else 0.
        expected = 0.
        if team in pool and len(pool)>1:
            expected = 100*mean(1/(1+10**((other-bt_score)/400))
                                for key,other in pool.items() if key!=team)
        wins = sum(p==1 for _,p,_ in finishes)
        podiums = sum(bool(p and p<=3) for _,p,_ in finishes)
        r.update(races=n, tracks=dict(Counter(x[0] for x in finishes)), types=sorted(kinds),
                 gp_by_kind={k:dict(points=sum(x[2] for x in group), races=len(group))
                             for k,group in kinds.items()},
                 provisional=not placed(n, kinds.keys(), opponents[team], required, len(roster)),
                 opponents=len(opponents[team]),
                 bt_rating=bt_score, bt_expected=round(expected,6), gp_average=round(avg,6),
                 wins=wins, podiums=podiums, win_rate=wins/n if n else 0.,
                 podium_rate=podiums/n if n else 0., rating=round(.4*expected+60*avg/gp[0],2))
    rows.sort(key=lambda r:(r["provisional"],-r["rating"],r["team"]))
    assign_ranks([r for r in rows if not r["provisional"]])
    for r in rows:
        if r["provisional"]:
            r["rank"] = 0
    return rows


def signature(track, teams, roster):
    return (track,tuple(sorted((t,roster[t]["version"]) for t in teams)))


def placement_state(events, roster, catalog, official_teams, size, busy=()):
    """Use actual starts for eligibility, even when old BT comparisons expire."""
    runs, kinds, opponents, last = Counter(), defaultdict(set), defaultdict(set), {}
    for i, event in enumerate(events):
        field = {c["team"]:c for c in event["cars"] if not c.get("reserve")}
        for team, car in field.items():
            if team not in roster or car["version"] != roster[team]["version"]:
                continue
            # 对手换版不撤销已跑的定位场。 Count completed starts even after opponents update.
            runs[team] += 1
            kinds[team].add(catalog[event["track"]])
            if len(opponents[team]) < GRID-1:
                opponents[team].update(field.keys() - {team})
            last[team] = i
    required = set(catalog.values())
    settled = {t for t in roster if placed(runs[t], kinds[t], opponents[t], required, len(roster))}
    fresh = {t for t in settled if t not in official_teams and runs[t] < 2 * PLACEMENT_RACES}
    pending = [t for t in roster if t not in official_teams and t not in settled and t not in busy]
    pending.sort(key=lambda t: (runs[t], last.get(t, -1), t))
    seats = {t:required - kinds[t] for t in pending[:min(PLACEMENT_SEATS, size // 4)]}
    return seats, settled, fresh


def placement_seats(events, roster, catalog, official_teams, size):
    return placement_state(events, roster, catalog, official_teams, size)[0]


def placement_order(order, size, stats, state, met, last, sequence):
    """Reorder free candidates only. Keep the waiting seat and all fallback options."""
    seats, settled, fresh = state
    if len(order) <= size or not (seats or fresh.intersection(order[:size])):
        return order

    # 在途车只参与划档，不可补位。 Use the full rated field for consistent band boundaries.
    rated = sorted((t for t in settled if stats[t]["races"]), key=lambda t:(-stats[t]["rating"],t))
    if len(rated) < 6 or stats[rated[0]]["rating"] == stats[rated[-1]]["rating"]:
        return order
    band = {t:i*6//len(rated) for i,t in enumerate(rated)}
    if not seats:
        # 转正后不保送出场。 Only strengthen a thin field already drawn for a new front-runner.
        grid = order[:size]
        if not any(t in fresh and band.get(t)==0 for t in grid):
            return order
        for limit, target in ((1,4),(3,7)):
            missing = target - sum(band.get(t,6)<limit for t in grid)
            if missing <= 0:
                continue
            extras = (t for t in order[size:] if band.get(t,6)<limit and t not in grid)
            for i in range(size-1,0,-1):
                if band.get(grid[i],6)<limit:
                    continue
                replacement = next(extras,None)
                if replacement is None:
                    break
                grid[i] = replacement
                missing -= 1
                if not missing:
                    break
        return grid + [t for t in order if t not in grid]

    chosen = [order[0], *(t for t in seats if t!=order[0])]
    cycle = (len(stats)+size-1)//size
    def rotation(t):
        counts = [met[tuple(sorted((p,t)))] for p in seats]
        wait = sequence-last.get(t,-1)
        return (wait<=1, -max(0,wait-cycle), max(counts), sum(counts), -wait)
    buckets = defaultdict(list)
    for t in order:
        if t in band and t not in chosen:
            buckets[band[t]].append(t)
    for bucket in buckets.values():
        bucket.sort(key=rotation)
    # 先扫全档，再补上半区。 Count the waiting car toward the first pass.
    def take(b):
        if len(chosen)<size and buckets[b]:
            chosen.append(buckets[b].pop(0))
    for b in range(6):
        if band.get(order[0])!=b:
            take(b)
    # 前档两席尽量分取前后半段。 Rotate within the top band without pinning the leader.
    front = set(rated[:(len(rated)+11)//12])
    buckets[0].sort(key=lambda t:(t in front)==bool(front.intersection(chosen)))
    for b in range(3):
        take(b)
    cutoff = stats[rated[(len(rated)-1)//6]]["rating"]
    if any((t in seats or t in fresh) and stats[t]["races"] and stats[t]["rating"]>=cutoff
           for t in chosen):
        take(0)
    # 余位在下半区轮换，避免固定少选末档。 Rotate the spare places by wait.
    for b in sorted((b for b in range(3,6) if buckets[b]), key=lambda b:rotation(buckets[b][0])):
        take(b)
    return chosen + [t for t in order if t not in chosen]


def schedule(events, roster, catalog, *, classic=False, new_only=False, deferred=(), official_teams=None):
    if len(roster)<2:
        return None
    table = board(events,roster,catalog,False,official_teams=official_teams)
    stats = {r["team"]:r for r in table}
    initial = 1500 if official_teams is None else 0
    order = sorted(stats,key=lambda t:-(stats[t]["rating"] if stats[t]["races"] else roster[t].get("hint",initial)))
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
    state = None
    priority_seats = {}
    if official_teams is not None and not classic and not new_only:
        state = placement_state(events, roster, catalog, official_teams, size)
        priority_seats = state[0]
        if priority_seats:
            # 普通轮换仍有一个按等待时间选择的席位。 Keep an oldest-waiting seat outside the reserves.
            waiting.sort(key=lambda t:(t in priority_seats, last.get(t,-1), stats[t]["races"],t))
    for pivot in waiting:
        if new_only and pivot in last:
            continue
        pool = [t for t in order if t!=pivot]
        def weight(t):
            distance = abs(pos[t]-pos[pivot])
            # 定位期间，常规席位优先补给久未出场的车。 Rotate established entries during a submission burst.
            recent = (bool(priority_seats) and stats[t]["races"] >= PLACEMENT_RACES
                      and len(events) - last.get(t,-1) <= PLACEMENT_RACES)
            return (recent, mode=="near" and distance>10,met[tuple(sorted((pivot,t)))],
                    last.get(t,-1),-distance if mode=="cross" else distance,t)
        pool.sort(key=weight)
        if mode=="placement":
            picks = sorted(order,key=pos.get)
            slots = [picks[round(j*(len(picks)-1)/(size-1))] for j in range(size)]
            pool = list(dict.fromkeys([t for t in slots if t!=pivot]+pool))
        if priority_seats:
            # 仅调候选顺序，保留重复车阵和延迟重试的回退路径。 Keep all legal fallback combinations.
            pool = list(dict.fromkeys([t for t in priority_seats if t != pivot] + pool))
        if state is not None:
            pool = placement_order([pivot,*pool], size, stats, state, met, last, len(events))[1:]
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
            missing = [needs for t,needs in priority_seats.items() if t in group and needs]
            def priority(k):
                by_kind = [counts[t][catalog[k]] for t in group]
                return (bool(missing) and catalog[k] not in missing[0],
                        -sum(catalog[k] in needs for needs in missing),
                        sum(n>0 for n in by_kind),sum(by_kind),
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
