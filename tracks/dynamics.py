"""Guided racing dynamics in track coordinates. SI, kW and kJ."""
from math import atan, hypot, sqrt
from race_control import VSC_SPEED
from steering import WHEELBASE, clamp, reset_turn
from suspension import Suspension

CAPACITY = 800.
SUBSTEPS = 4


def setup(game):
    if game.suspended:
        game.suspensions = [Suspension(c,game.machines[i] if game.machines else None)
                            for i,c in enumerate(game.cars)]
    if not game.machines:
        game.limits = [min(96., sqrt(19.6/max(.0001, abs(r[8])-.0036))) for r in game.rows]
        game.by_seat = [game.limits]*len(game.cars)
    game.straights = []
    n = len(game.rows)
    for i in range(n):
        game.straights.append(all(abs(game.rows[j%n][8]) < .0018 for j in range(i-4,i+26)))
    game.guards = []
    # 反向推算紧急制动距离，跨过起终点。 Backward brake envelope across the lap seam.
    for limits in ([] if game.sporting else game.by_seat if game.machines else [game.limits]):
        profile = [0.]*n
        speed = 96.
        for j in range(2*n-1,-1,-1):
            speed = min(limits[j%n], sqrt(speed*speed+2*game.ds*(22 if game.recovery else 26)))
            profile[j%n] = speed
        game.guards.append(profile)
    if not game.machines:
        game.guards *= len(game.cars)
    for c in game.cars:
        c.setdefault("energy_kj", CAPACITY)
        if game.recovery:
            c["slip"] = 0.
        if game.sporting:
            c["aero_damage"]=0.
        if game.combined:
            c.update(slip_front=0.,slip_rear=0.)
        if game.axles:
            reset_turn(c)
        c.update(lateral_v=0., ax=0., ay=0., steer=0., travel=0., straight=False,
                 attack_ticks=0, deployment_kw=0., regen_kw=0., overtake=False)


def brake_limit(v):
    return min(46., 20.+.0045*v*v)


def battery_draw(kw):
    # 大功率放电的额外损耗。 Extra losses only above the standard 100 kW.
    return kw*(1+.0025*max(0.,kw-100.))


def motor_limit(budget):
    # 反解放电曲线，最后一个子步也不能透支。 Invert the curve for a nearly empty pack.
    return budget if budget<=100. else 2*budget/(.75+sqrt(.5625+.01*budget))


def power_limit(v, mass, down, base_kw, deployment, derate, tyre):
    kw = (base_kw+deployment)*(1-derate)
    traction = (.89+kw/1800+deployment/1000)*(9.81+.42*down/mass)
    return kw, min(kw*1000/(mass*max(35,v)),traction*(tyre.drive if tyre else 1.))


def brake_capacity(game, i):
    c = game.cars[i]
    v = c["v"]
    if not game.axles:
        return brake_limit(v)
    if game.machines:
        m = game.machines[i]
        bump = game.bumps[game.index(c["s"])]
        load = m.forces(v,bump)[1]/m.mass
        mu = m.grip(bump)
    else:
        load = 1.44*v*v/800
        mu = 2.
    return min(46.,mu*(9.81+load*(1-.65*c["aero_damage"])))


def wake_strength(gap, offset, speed):
    # 车心相距一车长才形成完整尾流。 Fade the wake for overlapping cars and low speeds.
    alignment = max(0., 1-abs(offset)/2.8)
    strength = alignment*min(1.,abs(gap)/5.394)*(min(speed,40.)/40.)**2
    if gap > 0:
        return strength*clamp((55-gap)/42,0.,1.), 0.
    return 0., strength*clamp((18+gap)/12,0.,1.)


def control(game, i, previous, active, target, request, yellow, state=None):
    c = game.cars[i] if state is None else state
    v = c["v"]
    p = game.index(c["s"])
    straight = not yellow and v >= 34 and game.straights[p] and target >= v-.1
    draft = relief = 0.
    wake = getattr(game,"aero_energy",False)
    native_wake = getattr(game,"refined",False)
    close = False
    if not yellow:
        for j in active:
            if i == j:
                continue
            other = previous[j]
            gap = other["s"]-c["s"]
            if game.multi:
                gap %= game.length
            if wake and not native_wake:
                signed = gap-game.length if game.multi and gap>game.length/2 else gap
                if -18 < signed < 55:
                    tow, push = wake_strength(signed,c["left"]-other["left"],min(v,other["v"]))
                    draft, relief = max(draft,tow),max(relief,push)
            if gap <= 0 or gap > 100:
                continue
            if gap <= v and other["v"] > 20 and other["s"] > c["s"] and (
                    not game.balanced or abs(c["left"]-other["left"])<=4.):
                close = True
            if not wake and not native_wake:
                alignment = max(0., 1-abs(c["left"]-other["left"])/2.8)
                draft = max(draft, alignment*clamp((55-gap)/42, 0., 1.))
    # 出弯追近后保留短暂窗口，允许抽头。 Latch eligibility for the pull-out.
    ticks = max(0,c["attack_ticks"]-1) if straight else 0
    if straight and close:
        ticks = 15
    c.update(straight=straight, attack_ticks=ticks)
    return draft, bool(request and not yellow and target > v and c["energy_kj"] > 0), relief


def settle(c, old, distance, k, dt, *, balanced=False, preserve_pose=False):
    v = c["v"]
    delta = c["left"]-old["left"]
    travel = hypot(distance*clamp(1-k*(c["left"]+old["left"])*.5,.8,2.5 if balanced else 1.2),delta)
    c.update(travel=old["travel"]+travel,ax=(v-old["v"])/dt)
    if preserve_pose:
        return travel
    if not v or not distance:
        c.update(lateral_v=0.,ay=0.,steer=0.)
        if "yaw" in c:
            reset_turn(c)
    elif "yaw" not in c:
        desired = atan(WHEELBASE*c["ay"]/max(25.,v*v))
        c["steer"] = old["steer"]+clamp(desired-old["steer"],-.10,.10)
    return travel
