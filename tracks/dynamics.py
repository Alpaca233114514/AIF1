"""Guided racing dynamics in track coordinates. SI, kW and kJ."""
from math import atan, hypot, sqrt
from race_control import VSC_SPEED
from steering import FRONT, WHEELBASE, reset_turn, turn
from suspension import Suspension, road_height

CAPACITY = 800.
SUBSTEPS = 4


def clamp(x, lo, hi):
    return max(lo, min(hi, x))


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


def control(game, i, previous, active, target, request, yellow):
    c = game.cars[i]
    v = c["v"]
    p = game.index(c["s"])
    straight = not yellow and v >= 34 and game.straights[p] and target >= v-.1
    draft = 0.
    close = False
    if not yellow:
        for j in active:
            if i == j:
                continue
            other = previous[j]
            gap = other["s"]-c["s"]
            if game.multi:
                gap %= game.length
            if gap <= 0 or gap > 100:
                continue
            if gap <= v and other["v"] > 20 and other["s"] > c["s"]:
                close = True
            alignment = max(0., 1-abs(c["left"]-other["left"])/2.8)
            draft = max(draft, alignment*clamp((55-gap)/42, 0., 1.))
    # 出弯追近后保留短暂窗口，允许抽头。 Latch eligibility for the pull-out.
    ticks = max(0,c["attack_ticks"]-1) if straight else 0
    if straight and close:
        ticks = 15
    c.update(straight=straight, attack_ticks=ticks)
    return draft, bool(request and not yellow and target > v and c["energy_kj"] > 0)


def drive(game, i, previous, active, target, offset, request, yellow, dt, trace, pedal_input=None):
    c = game.cars[i]
    machine = game.machines[i] if game.machines else None
    tyre = game.rubber[i] if game.multi else None
    draft, boost = control(game,i,previous,active,target,request,yellow)
    v, left, side = c["v"], c["left"], c["lateral_v"]
    dist = work = electric = recovery = ay = 0.
    gas = pedal = drag_loss = scrub_loss = wheel_brake = 0.
    reasons = trace["reasons"]
    guided = game.kerbs
    slide = False
    slide_f = slide_r = 0.
    h = dt/SUBSTEPS
    mass = machine.mass if machine else 800.
    base_kw = machine.power-machine.motor if machine else 620.
    normal = machine.motor*machine.deploy if machine else 100.
    derate = clamp((c.get("temperature",80.)-108)*.018,0.,.45)
    motor = normal*(1.65 if c["attack_ticks"] else 1.)
    grip = tyre.brake if tyre else (1-c.get("wear",0.))**2
    suspension = game.suspensions[i] if game.suspended else None
    wheel_grip = tyre.grip if tyre else (grip,)*4
    for step in range(SUBSTEPS):
        s = c["s"]+dist
        p = game.index(s)
        row = game.rows[p]
        u = (s/game.ds)%1
        k = row[8]+u*(game.rows[(p+1)%len(game.rows)][8]-row[8])
        ratio = clamp(1-left*k,.8,1.2)
        speed2 = v*v
        bump = game.bumps[p] if game.axles and machine else 0.
        drag, down = machine.forces(v,bump) if machine else (.84*speed2,1.44*speed2)
        bias = .6*speed2*machine.aero_bias if game.axles and machine else 0.
        if game.sporting:
            drag *= 1+.65*c["aero_damage"]
            down *= 1-.65*c["aero_damage"]
            bias *= 1-.65*c["aero_damage"]
        if c["straight"]:
            drag *= .78
            down *= .70
            bias *= .70
        if game.axles:
            down *= 1-.12*draft
            bias *= 1-.12*draft
        air = (drag*(1-.14*draft)+120)/mass
        resist = air+9.81*row[5]
        corner = tyre.corner[k>0]**2 if tyre else grip
        available = (2.08 if machine else 2.)*(9.81+down/mass)*corner
        bend = (speed2-side*side if guided else speed2)*k/ratio
        requested = (target-v)/((SUBSTEPS-step)*h if guided else h)
        longitudinal = 0.
        if game.axles:
            c["aero_front"] = clamp(FRONT*down+bias,0.,down)
            c["aero_rear"] = down-c["aero_front"]
            mu = machine.grip(bump) if machine else 2.
            if suspension:
                front,rear = suspension.step(c,h,mu,wheel_grip,road_height(game,s,left))
                front,rear = max(.001,front),max(.001,rear)
            else:
                gf = gr = grip
                if tyre:
                    outside = 1 if k>0 else 0
                    gf = .68*tyre.grip[outside]+.32*tyre.grip[1-outside]
                    gr = .68*tyre.grip[2+outside]+.32*tyre.grip[3-outside]
                front = mu*(FRONT*9.81+c["aero_front"]/mass)*gf
                rear = mu*((1-FRONT)*9.81+c["aero_rear"]/mass)*gr
            # 单轴卸载影响转向，整车过载按合计容量判定。 Axle unloading changes yaw, not total slip by itself.
            available = front+rear if suspension else min(front/FRONT,rear/(1-FRONT))
            look = (s+.105*v)/game.ds
            j = int(look//1)%len(game.rows)
            ahead = game.rows[j][8]+(look%1)*(game.rows[(j+1)%len(game.rows)][8]-game.rows[j][8])
            # 连续走线按子步插值。 Interpolate moving line targets between driver ticks.
            last = c.get("line_target",offset)
            goal = last+(offset-last)*(step+1)/SUBSTEPS
            if game.combined:
                braking = min(46.,mu*(9.81+down/mass))*grip
                deployment = min(motor,c["energy_kj"]/h) if boost and requested>0 else 0.
                kw,thrust = power_limit(v,mass,down,base_kw,deployment,derate,tyre)
                thrust = min(rear,thrust*(1-.72*c["slip"]))
                if pedal_input is not None:
                    requested = (thrust if pedal_input>0 else braking)*pedal_input-resist
                elif not v and not target:
                    requested = -resist
                longitudinal = clamp(requested+resist,-min(braking,v/h,front+rear),thrust)
            side1,lateral,sf,sr,loss = turn(c,v,side,goal-left,k/ratio,ahead/ratio,front,rear,h,
                                           combined=game.combined,longitudinal=longitudinal)
        else:
            want = clamp(19*(offset-left)-8*side,-11.,11.)
            if game.sporting:
                response = min(5.5,.24*v)
                want = (clamp(side+h*want,-response,response)-side)/h
                change = clamp(want,-available-bend,available-bend)
                side1 = clamp(side+h*change,-v,v)
            else:
                change = clamp(want,-max(0.,available+bend),max(0.,available-bend))
                side1 = clamp(side+h*change,-min(5.5,.24*v),min(5.5,.24*v))
            lateral = bend+(side1-side)/h
        ay += lateral/SUBSTEPS
        # 摩擦椭圆限制出弯牵引和拖刹。 Combined lateral and longitudinal tyre demand.
        usage = abs(lateral)/available
        spare = sqrt(max(0.,1-min(1.,usage)**2))
        if not game.combined:
            braking = brake_limit(v)*grip
        if not game.sporting:
            guard = game.guards[i][p]*sqrt(grip)
        if game.recovery and not game.sporting:
            # 直道极速由动力决定，胎况只缩短可用制动距离。 Avoid tyre-limiting straight speed.
            cap = game.guards[i][(p+1)%len(game.rows)]
            guard = cap*sqrt(grip) if cap<96 else 96.
        if game.physics=="grip-3":
            # 在能量域插值制动曲线，按实际偏移修正当前弯道半径。 Interpolate squared speed on the driven radius.
            a=game.guards[i][p]
            cap=sqrt(a*a+u*(cap*cap-a*a))
            guard=min(96.,cap*sqrt(grip*ratio)) if cap<96 else 96.
        if guided and abs(left)+.94>row[7] and game.bounds[p]>row[7]-1.1 and abs(left)-.94<row[7]+.94:
            trace["kerb"]=True
        off = abs(left)>game.bounds[p]+1e-8
        if game.combined:
            overload = max(c["slip_front"],c["slip_rear"])
            slide_f += 1. if off else c["slip_front"]
            slide_r += 1. if off else c["slip_rear"]
        else:
            overload = max(0.,abs(bend)/available-1.)
        late = overload>.08 if game.sporting else v > guard+1.8 or usage > 1.08
        slide |= late or off
        if late and not game.sporting:
            if requested > -braking:
                reasons.add("guard" if v > guard+1.8 else "saturation")
            requested = min(requested,-braking)
        if game.sporting:
            c["slip"]=clamp(max(overload,c["slip"]-h/3),0.,1.)
            if c["slip"] and requested>0:
                reasons.add("slip")
        elif game.recovery:
            # 错过制动点后需要重新建立抓地。 A missed braking point delays traction recovery.
            if late and target>guard+2:
                c["slip"] = min(1.,c["slip"]+h*8)
            else:
                c["slip"] = max(0.,c["slip"]-h/3)
            if c["slip"]:
                if guard*(1-.34*c["slip"]) < v+h*requested or requested > 0:
                    reasons.add("recovery")
                requested = min(requested,(guard*(1-.34*c["slip"])-v)/h)
        if off:
            reasons.add("off")
            if not game.sporting:
                requested = min(requested, (12-v)/h)
        if game.combined:
            force = clamp(longitudinal,-front*sf-rear*sr,rear*sr)
            suspension.drive = force
            spare = min(1.,abs(force/longitudinal)) if longitudinal else 1.
        else:
            deployment = min(motor,c["energy_kj"]/h) if boost and requested>0 else 0.
            kw,thrust = power_limit(v,mass,down,base_kw,deployment,derate,tyre)
            if game.recovery:
                thrust *= 1-.72*c["slip"]
            force = clamp(requested+resist,-braking*spare,thrust*spare)
        if game.axles and not game.combined:
            # 前后轴共同制动，后轴驱动。 Both axles brake, only the rear drives.
            braking = min(46.,mu*(9.81+down/mass))*grip
            brake_room = min(1.,(front*sf+rear*sr)/braking)
            thrust = min(thrust,rear)
            if suspension:
                sr = min(1.,rear*sr/max(.001,thrust))
            # 玩家踏板指定轮上力比例，AI 仍指定目标速度。 Human pedals request wheel force, AI targets speed.
            if pedal_input is not None:
                wheel_force = (thrust if pedal_input>0 else braking)*pedal_input
                requested = max(wheel_force,-v/h)-resist
            elif suspension and not v and not target:
                requested = -resist
            force = clamp(requested+resist,-braking*brake_room,thrust*sr)
            if suspension:
                suspension.drive = force
            spare = brake_room if force<0 else sr
        # 饱和时轮胎擦滑消能，不允许瞬间切速。 Scrub dissipates speed at saturation.
        if game.axles:
            scrub = min(36.,loss if game.combined else loss+overload*32) + (min(6.,.6*v) if off else 0.)
        elif game.sporting:
            scrub = min(36.,max(0.,usage-.97,overload)*32) + (6. if off else 0.)
        else:
            scrub = min(19., max(0.,usage-.97)*32) + (6. if off else 0.)
        v1 = clamp(v+h*(force-resist-scrub),0.,96.)
        throttle = max(0.,force)/max(.01,thrust)
        # 按实际轮上力折算，保留同一步内先刹后加的两段。 Integrate both pedals across substeps.
        gas += throttle
        pedal += max(0.,-force)/braking
        wheel_brake += max(0.,-force)*mass
        drag_loss += resist
        scrub_loss += scrub
        if spare < .99 and (requested+resist > thrust*spare or requested+resist < -braking*spare):
            reasons.add("grip")
        used = deployment*throttle*h
        recovered = min(CAPACITY-c["energy_kj"],h*min(125.,max(0.,-force)*mass*(v+v1)*.00024))
        c["energy_kj"] = clamp(c["energy_kj"]-used+recovered,0.,CAPACITY)
        work += kw*throttle*h
        electric += used
        recovery += recovered
        if game.axles and v:
            side1 *= v1/v
        side1 = clamp(side1,-v1,v1) if game.sporting else clamp(side1,-.24*v1,.24*v1)
        lateral_step = .5*(side+side1)*h
        left += lateral_step
        dist += sqrt(max(0.,(.5*(v+v1)*h)**2-lateral_step**2))/(max(1.,ratio) if game.sporting and off else ratio)
        v,side = v1,side1
    if suspension:
        suspension.publish(c)
    if game.combined:
        c.update(slip_front=slide_f/SUBSTEPS,slip_rear=slide_r/SUBSTEPS)
    if game.axles:
        c["line_target"] = offset
    trace.update(throttle=round(gas/SUBSTEPS,4),brake=round(pedal/SUBSTEPS,4),
                 brake_n=round(wheel_brake/SUBSTEPS),resist=round(drag_loss/SUBSTEPS,4),
                 scrub=round(scrub_loss/SUBSTEPS,4))
    if machine:
        c.update(power_kw=work/dt,derate=derate,
                 temperature=machine.heat(c["v"],c["temperature"],work/dt,dt))
    c.update(lateral_v=side,ay=ay,boost=round(c["energy_kj"]/(normal*dt),5),
             regen_kw=recovery/dt,deployment_kw=electric/dt,
             overtake=bool(electric and c["attack_ticks"]))
    if yellow:
        v = min(VSC_SPEED,v)
    return v,left,dist,slide,int(electric>0)


def settle(c, old, distance, k, dt):
    v = c["v"]
    delta = c["left"]-old["left"]
    travel = hypot(distance*clamp(1-k*(c["left"]+old["left"])*.5,.8,1.2),delta)
    c.update(travel=old["travel"]+travel,ax=(v-old["v"])/dt)
    if not v or not distance:
        c.update(lateral_v=0.,ay=0.,steer=0.)
        if "yaw" in c:
            reset_turn(c)
    elif "yaw" not in c:
        desired = atan(WHEELBASE*c["ay"]/max(25.,v*v))
        c["steer"] = old["steer"]+clamp(desired-old["steer"],-.10,.10)
    return travel
