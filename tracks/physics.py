"""Current track-space simulator. Units are metres, seconds, radians, N, kW and kJ."""
from dataclasses import dataclass
from math import atan, ceil, floor, sqrt

from contacts import Contacts, Motion
from dynamics import CAPACITY, SUBSTEPS, clamp, control, power_limit, settle
from race_control import running
from steering import FRONT, WHEELBASE, reset_turn, turn
from suspension import TRACK, road_height
from tyres import Tyres


@dataclass(frozen=True)
class TyreWork:
    loads: tuple
    slip: tuple
    lateral: float
    braking: float
    drive: float


def attitude(c):
    fl,fr,rl,rr = c["stroke_mm"]
    c.update(heave=(fl+fr+rl+rr)/4000, pitch=atan((fl+fr-rl-rr)/(2000*WHEELBASE)),
             roll=atan((fr+rr-fl-rl)/(2000*TRACK)))


def reset(c, suspension):
    reset_turn(c)
    suspension.reset(c)
    c.update(lateral_v=0.,ay=0.)
    attitude(c)


def aero(c, machine, v, bump, draft):
    drag, down = machine.forces(v,bump) if machine else (.84*v*v,1.44*v*v)
    bias = .6*v*v*machine.aero_bias if machine else 0.
    loss = .65*c["aero_damage"]
    scale = (1-loss)*(1-.12*draft)*(.70 if c["straight"] else 1.)
    c["aero_front"] = clamp(FRONT*down+bias,0.,down)*scale
    c["aero_rear"] = down*scale-c["aero_front"]
    return drag*(1+loss)*(1-.14*draft)*(.78 if c["straight"] else 1.), down*scale


def integrate(game, i, c, command, draft, boost, dt, trace):
    machine = game.machines[i] if game.machines else None
    tyre, suspension = game.rubber[i], game.suspensions[i]
    mass = suspension.mass
    target, offset = command.get("v",0.), command.get("left",c["left"])
    pedal = command.get("pedal")
    last = c.get("line_target",offset)
    v, left, side = c["v"], c["left"], c["lateral_v"]
    base_kw = machine.power-machine.motor if machine else 620.
    normal = machine.motor*machine.deploy if machine else 100.
    motor = normal*(1.65 if c["attack_ticks"] else 1.)
    derate = clamp((c.get("temperature",80.)-108)*.018,0.,.45)
    dist = work = electric = recovery = ay = 0.
    gas = pressure = drag_loss = scrub_loss = 0.
    lateral_work = braking_work = drive_work = slide_f = slide_r = 0.
    loads = [0.]*4
    reasons = trace["reasons"]
    slide = False
    h = dt/SUBSTEPS
    for step in range(SUBSTEPS):
        s = c["s"]+dist
        p = game.index(s)
        row = game.rows[p]
        k = row[8]+(s/game.ds%1)*(game.rows[(p+1)%len(game.rows)][8]-row[8])
        ratio = clamp(1-left*k,.8,1.2)
        bump = game.bumps[p] if machine else 0.
        drag, down = aero(c,machine,v,bump,draft)
        resist = (drag+120)/mass+9.81*row[5]
        mu = machine.grip(bump) if machine else 2.
        front,rear = suspension.step(c,h,mu,tyre.grip,road_height(game,s,left))
        front,rear = max(.001,front),max(.001,rear)
        for j,load in enumerate(suspension.loads):
            loads[j] += load/SUBSTEPS

        braking = min(46.,mu*(9.81+down/mass))*tyre.brake
        requested = (target-v)/((SUBSTEPS-step)*h)
        deployment = min(motor,c["energy_kj"]/h) if boost and requested>0 else 0.
        kw,thrust = power_limit(v,mass,down,base_kw,deployment,derate,tyre)
        thrust = min(rear,thrust*(1-.72*c["slip"]))
        # 零速指令允许坡道驻车，松开踏板时仍能溜车。 Hold on a grade only with a stop or brake request.
        demand = requested+resist if target else min(0.,requested+resist)
        if pedal is not None:
            demand = (thrust if pedal>0 else braking)*pedal
        stop = max(0.,v/h-resist)
        longitudinal = clamp(demand,-min(braking,stop,front+rear),thrust)
        look = (s+.105*v)/game.ds
        j = floor(look)%len(game.rows)
        ahead = game.rows[j][8]+(look%1)*(game.rows[(j+1)%len(game.rows)][8]-game.rows[j][8])
        goal = last+(offset-last)*(step+1)/SUBSTEPS
        side1,lateral,sf,sr,loss = turn(c,v,side,goal-left,k/ratio,ahead/ratio,front,rear,h,
                                       combined=True,longitudinal=longitudinal)
        force = clamp(longitudinal,-front*sf-rear*sr,rear*sr)
        suspension.drive = force
        if abs(force-longitudinal)>1e-6:
            reasons.add("grip")
        ay += lateral/SUBSTEPS
        lateral_work += abs(lateral)/SUBSTEPS
        braking_work += max(0.,-force)/SUBSTEPS
        drive_work += max(0.,force)/SUBSTEPS
        if abs(left)+.94>row[7] and game.bounds[p]>row[7]-1.1 and abs(left)-.94<row[7]+.94:
            trace["kerb"] = True
        off = abs(left)>game.bounds[p]+1e-8
        if off:
            reasons.add("off")
        overload = max(c["slip_front"],c["slip_rear"])
        slide |= overload>.08 or (off and v>0.)
        slide_f += (1. if off and v else c["slip_front"])/SUBSTEPS
        slide_r += (1. if off and v else c["slip_rear"])/SUBSTEPS
        c["slip"] = max(overload,c["slip"]-h/3)
        if c["slip"] and demand>0:
            reasons.add("slip")
        scrub = min(36.,loss)+(min(6.,.6*v) if off else 0.)
        v1 = clamp(v+h*(force-resist-scrub),0.,96.)
        if v1<1e-10:
            v1 = 0.
        throttle = max(0.,force)/max(.01,thrust)
        gas += throttle
        pressure += max(0.,-force)/braking
        drag_loss += resist
        scrub_loss += scrub
        used = deployment*throttle*h
        recovered = min(CAPACITY-c["energy_kj"],h*min(125.,max(0.,-force)*mass*(v+v1)*.00024))
        c["energy_kj"] = clamp(c["energy_kj"]-used+recovered,0.,CAPACITY)
        work += kw*throttle*h
        electric += used
        recovery += recovered
        side1 = clamp(side1*v1/v,-v1,v1) if v else 0.
        lateral_step = .5*(side+side1)*h
        left += lateral_step
        dist += sqrt(max(0.,(.5*(v+v1)*h)**2-lateral_step**2))/(max(1.,ratio) if off else ratio)
        v,side = v1,side1

    suspension.publish(c)
    attitude(c)
    forces = TyreWork(tuple(loads),(slide_f,slide_r),lateral_work,braking_work,drive_work)
    trace.update(throttle=round(gas/SUBSTEPS,4),brake=round(pressure/SUBSTEPS,4),
                 brake_n=round(braking_work*mass),resist=round(drag_loss/SUBSTEPS,4),
                 scrub=round(scrub_loss/SUBSTEPS,4))
    if pressure and target<c["v"]:
        reasons.add("driver")
    if machine:
        c.update(power_kw=work/dt,derate=derate,temperature=machine.heat(c["v"],c["temperature"],work/dt,dt))
    c.update(lateral_v=side,ay=ay,line_target=offset,slip_front=slide_f,slip_rear=slide_r,
             boost=round(c["energy_kj"]/(normal*dt),5),regen_kw=recovery/dt,
             deployment_kw=electric/dt,overtake=bool(electric and c["attack_ticks"]))
    return Motion(v,left,dist,slide,int(electric>0)),forces


class PhysicsEngine:
    def __init__(self, game):
        self.game = game
        game.rubber = [Tyres(2) for _ in game.cars]
        for c,t in zip(game.cars,game.rubber):
            attitude(c)
            if not game.multi and c.get("wear"):
                t.life = [1-c["wear"]]*4
                t.refresh()

    def step(self, orders, previous, active, traces, dt):
        g = self.game
        rc = g.control
        if rc:
            rc.begin(previous,active)
        states, moves, work = {}, {}, {}
        # 所有自由轨迹从同一快照出发。 Predict every free path before resolving any contact.
        for i in active:
            c = states[i] = g.cars[i].copy()
            cmd = orders.get(i,{})
            draft,boost = control(g,i,previous,active,cmd.get("v",0.),cmd.get("boost"),False,c)
            moves[i],work[i] = integrate(g,i,c,cmd,draft,boost,dt,traces[i])
        events = []
        contacts = Contacts(rc,events) if rc else None
        bounds = {}
        for i in active:
            m = moves[i]
            s = previous[i]["s"]
            span = range(floor(s/g.ds),ceil((s+m.distance)/g.ds)+1)
            lo = -min(g.right_walls[j%len(g.rows)] for j in span)
            hi = min(g.walls[j%len(g.rows)] for j in span)
            bounds[i] = (lo,hi)
            if not lo<=m.left<=hi:
                m.left = clamp(m.left,lo,hi)
                traces[i]["reasons"].update(("wall","edge"))
                traces[i]["impact_mps"] = abs(states[i]["lateral_v"])
        if contacts:
            contacts.sides(moves,traces,states,bounds)
        for pos,i in enumerate(active):
            self.commit(i,previous[i],states[i],moves[i],work[i],contacts,active[:pos],traces,dt)
        for event in events:
            rc.contact(*event)
        if g.multi:
            g.complete_tick(previous,False)
        if rc:
            rc.review(traces)
        for i,c in enumerate(g.cars):
            if not running(c) or not c["v"]:
                c["v"] = 0.
                reset(c,g.suspensions[i])

    def commit(self,i,old,c,motion,work,contacts,front,traces,dt):
        g = self.game
        trace = traces[i]
        reasons = trace["reasons"]
        s = old["s"]
        v,left,ds = motion.speed,motion.left,motion.distance
        if motion.slide or "wall" in reasons:
            c["slides"] += 1
        if "wall" in reasons:
            if contacts:
                contacts.report(i,None,s,"wall")
            normal = trace["impact_mps"]
            c["slip"] = max(c["slip"],min(1.,normal/4.))
            trace["impact_mps"] = round(normal,3)
            c["aero_damage"] = min(1.,c["aero_damage"]+(max(0.,normal-3.)/35.)**2)
            v = max(0.,sqrt(max(0.,v*v-normal**2))-.4*normal)
            reset(c,g.suspensions[i])
        if contacts:
            speed,left,ds = contacts.resolve(i,front,v,left,ds,traces)
            if speed<v:
                for key in ("lateral_v","yaw_rate","fy_front","fy_rear"):
                    c[key] *= speed/v
                v = speed
        if abs(left)-.94>g.rows[g.index(s+ds)][7]:
            reasons.add("track_limits")
        count = g._crossings(c,ds,left)
        if count is None:
            reasons.add("gate")
            c["misses"] += 1
            ds,v,left = 0.,0.,old["left"]
        else:
            c["passed"] = count
        c.update(v=v,left=left)
        travel = settle(c,old,ds,g.rows[g.index(s)][8],dt)
        # 轮胎按碰撞前实际做功结算一次。 Charge tyre work once, independently of impact resets.
        t = g.rubber[i]
        scrub = g.machines[i].scrub if g.machines else 1.
        t.update(travel,motion.speed,0.,0.,work.slip,motion.boost,scrub,getattr(g,"scale",1.),
                 work.loads,forces=work)
        if "wall" in reasons or "contact" in reasons or not v:
            trace.update(tyre_slip=list(work.slip),tyre_load=[round(x,2) for x in work.loads])
        if g.multi or g.machines:
            c["wear"] = min(1. if g.multi else .12,1-min(t.life))
        if "line_target" not in c:
            g.cars[i].pop("line_target",None)
        g.cars[i].update(c)
        c = g.cars[i]
        if g.multi:
            g.check_entry(i,ds)
            if c["lane"]=="IN":
                c.update(straight=False,attack_ticks=0,overtake=False)
            g.peak[i] = max(g.peak[i],v)
        g.advance(i,ds)

    def service(self,i,dt):
        g = self.game
        c = g.cars[i]
        if g.machines:
            m = g.machines[i]
            c.update(temperature=m.heat(c["v"],c["temperature"],0.,dt),power_kw=0.,derate=0.)
        reset(c,g.suspensions[i])
        c.update(straight=False,attack_ticks=0,overtake=False,deployment_kw=0.,regen_kw=0.,
                 ax=0.,slip=max(0.,c["slip"]-dt/3))

    def transit(self,i,room,inbound,waiting,merge,dt):
        # 维修区为限速引导路径，受进站和放行规则约束。 Constrain motion to the prescribed pit path.
        g = self.game
        c,p = g.cars[i],g.pits[i]
        old = c.copy()
        self.service(i,dt)
        speed = old["v"]
        cap = g.transit
        if waiting and room>=24:
            room -= 24
        if inbound or waiting:
            cap = min(cap,sqrt(max(0.,1+40*room-2*speed))-1)
        v = max(0.,min(speed+1.15,cap))
        ds = min(room,.5*(speed+v)*dt)
        if (inbound or waiting) and room-ds<.001:
            ds,v = room,0.
        y = c["s"]-p["line"]+ds
        offset = g.side*(10 if g.track["id"]=="monaco" else 13)
        start = p["start"] if inbound else merge
        entry = p.get("turn_in",g.entry)
        t = clamp((y-entry)/(g.entry+48-entry) if inbound else (g.exit-y)/45,0.,1.)
        c["left"] = start+(offset-start)*t*t*(3-2*t)
        c["v"] = v
        side = clamp((c["left"]-old["left"])/dt,-v,v)
        c["lateral_v"] = 0. if not inbound and y>=g.exit-1e-7 and not waiting else side
        curve = g.rows[g.index(c["s"])][8]
        c["ay"] = v*v*curve+(c["lateral_v"]-old["lateral_v"])/dt
        travel = settle(c,old,ds,curve,dt)
        g.rubber[i].update(travel,v,0.,0.,False,False,1.,1.)
        c["wear"] = 1-min(g.rubber[i].life)
        g.advance(i,ds)
