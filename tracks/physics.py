"""Current track-space simulator. Units are metres, seconds, radians, N, kW and kJ."""
from dataclasses import dataclass
from math import atan, ceil, floor, sqrt

from contacts import Contacts, Motion
import gearbox
from dynamics import CAPACITY, SUBSTEPS, battery_draw, motor_limit, clamp, control, power_limit, settle
from race_control import running
from steering import FRONT, WHEELBASE, reset_turn, turn
from suspension import TRACK, road_height
from tyres import Tyres
import pit


@dataclass(frozen=True)
class TyreWork:
    loads: tuple
    slip: tuple
    lateral: float
    braking: float
    drive: float
    patch_work: tuple = None
    thermal: tuple = None
    disc_transfer: tuple = None


def attitude(c):
    fl,fr,rl,rr = c["stroke_mm"]
    c.update(heave=(fl+fr+rl+rr)/4000, pitch=atan((fl+fr-rl-rr)/(2000*WHEELBASE)),
             roll=atan((fr+rr-fl-rl)/(2000*TRACK)))


def reset(c, suspension):
    reset_turn(c)
    suspension.reset(c)
    c.update(lateral_v=0.,ay=0.)
    attitude(c)


def aero(c, machine, v, bump, draft, relief=0., *, wake=True):
    drag, down = machine.forces(v,bump) if machine else (.84*v*v,1.44*v*v)
    front = machine.front_load(down,.6*v*v) if machine else FRONT*down
    loss = .65*c["aero_damage"]
    scale = (1-loss)*(1-.12*draft)*(.70 if c["straight"] else 1.)
    if wake and draft and down:
        # 脏空气使前轴损失更多，保持总下压力不变。 Redistribute the wake loss toward the front.
        front *= 1-.12*draft*(1-front/down)
    c["aero_front"] = front*scale
    c["aero_rear"] = down*scale-c["aero_front"]
    return drag*(1+loss)*(1-.14*draft)*(1-.025*relief)*(.78 if c["straight"] else 1.), down*scale


def integrate(game, i, c, command, draft, boost, dt, trace, route=None, *, relief=0.):
    machine = game.machines[i] if game.machines else None
    tyre, suspension = game.rubber[i], game.suspensions[i]
    mass = suspension.mass
    target, offset = command.get("v",0.), command.get("left",c["left"])
    direct = route is None and getattr(game,"direct",False) and running(c)
    pedal = command.get("pedal",0.) if direct else command.get("pedal")
    if direct:
        # 只用于动力释放与制动标记。 Pedal overrides longitudinal demand below.
        target = 96. if pedal>0 else 0.
        wheel = command.get("steer",0.)
    last = c.get("line_target",offset)
    v, left, side = c["v"], c["left"], c["lateral_v"]
    # 滚动起步先匹配车速。 Match the initial ratio for a rolling start.
    if "gear" in c and not game.turn and c["gear"] == 1 and v >= gearbox.SPEEDS[0]:
        c["gear"] = 1+sum(v >= limit for limit in gearbox.SPEEDS[:-1])
    base_kw = machine.engine_kw if machine else 620.
    normal = machine.motor*machine.deploy if machine else 100.
    motor = normal*(1.65 if c["attack_ticks"] else 1.)
    efficiency = 1.
    if game.strategy:
        # 普通模式高速削减，攻防窗口保留电机功率。 High speed taper outside the attack window.
        if not c["attack_ticks"]:
            motor *= clamp((96-v)/24,0.,1.)
        # 低荷电时限制峰值电流。 Restrict discharge current at low state of charge.
        reserve = min(1.,c["energy_kj"]/200.)
        motor *= .35+.65*reserve
        efficiency -= .15*(1-reserve)**2
    derate = clamp((c.get("temperature",80.)-108)*.018,0.,.45)
    heat_work = 0.
    dist = work = electric = recovery = ay = 0.
    gas = pressure = drag_loss = scrub_loss = 0.
    lateral_work = braking_work = drive_work = slide_f = slide_r = 0.
    loads = [0.]*4
    reasons = trace["reasons"]
    slide = False
    output = 0.
    road = game.balanced and route is None
    neutral = game.balanced and game.control and game.control.vsc
    motor_scale = machine.motor/100 if road and machine else 1.
    regen_cap = 1.25*machine.motor if road and machine else 125.
    half_width = c.get("width",1.88)*.5
    updated = getattr(game,"aero_energy",False)
    steward = getattr(game,"stewards",None)
    pitting = steward and route is None and game.pits[i]["phase"] in ("CLEARED","COMMITTED")
    if pitting:
        entry = (c["completed"]+1)*game.length+game.entry
        if game.legacy_guidance:
            trace["controller"] = "LATERAL_GUIDE"
    h = dt/SUBSTEPS
    step_ms = round(h*1000)
    has_gears = "gear" in c
    rows, spacing = game.rows, game.ds
    count = len(rows)
    for step in range(SUBSTEPS):
        s = c["s"]+dist
        sample = s/spacing
        p = game.index(s)
        row = rows[p]
        k = row[8]+(sample%1)*(rows[(p+1)%count][8]-row[8])
        ratio = clamp(1-left*k,.8,2.5 if road else 1.2)
        bump = game.bumps[p] if machine else 0.
        drag, down = aero(c,machine,v,bump,draft,relief,wake=updated)
        resist = (drag+120)/mass+9.81*row[5]
        mu = machine.grip(bump) if machine else 2.
        front,rear = suspension.step(c,h,mu,tyre.grip,road_height(game,s,left,suspension.geometry) if route is None else (0.,)*4)
        front,rear = max(.001,front),max(.001,rear)
        for j,load in enumerate(suspension.loads):
            loads[j] += load/SUBSTEPS

        braking = min(46.,mu*(9.81+down/mass))*tyre.brake
        if (pitting and s>=entry and steward.legal(i,left) and
                (game.legacy_guidance or s<=entry+steward.geometry["entry_depth"])):
            target,pedal = game.cap,None
        requested = (target-v)/((SUBSTEPS-step)*h)
        deployment = 0.
        if boost and requested>0:
            budget = c["energy_kj"]/h
            if "allowance_kj" in c:
                budget = min(budget,c["allowance_kj"]/h)
            budget *= efficiency
            deployment = min(motor,motor_scale*motor_limit(budget/motor_scale) if updated else budget)
        engine_kw = base_kw
        if has_gears:
            power,coupling = gearbox.advance(c,v,step_ms,pedal<0 if pedal is not None else requested+resist<0)
            engine_kw *= power*coupling
            deployment *= coupling
            if coupling < 1:
                trace["shift"] = True
        kw,thrust = power_limit(v,mass,down,engine_kw,deployment,derate,tyre)
        thrust = min(rear,thrust*(1-.72*c["slip"]))
        if game.progressive_grip and route is None:
            # 外轮越过路肩后牵引渐降。 Reduce drive progressively as the outside tyres leave the kerb.
            outside = clamp((abs(left)-game.bounds[p]-.16)/.8,0.,1.)
            thrust *= 1-.32*outside*clamp((v-12.)/14.,0.,1.)
        # 零速指令允许坡道驻车，松开踏板时仍能溜车。 Hold on a grade only with a stop or brake request.
        demand = requested+resist if target else min(0.,requested+resist)
        if pedal is not None:
            demand = (thrust if pedal>0 else braking)*pedal
        stop = max(0.,v/h-resist)
        longitudinal = clamp(demand,-min(braking,stop,front+rear),thrust)
        if game.progressive_grip and longitudinal>0.:
            # 给已经建立的后轴侧向力留出余量。 Preserve the existing rear cornering force before applying torque.
            reserve = sqrt(max(0.,rear*rear-c["fy_rear"]**2))
            if reserve<longitudinal:
                reasons.add("grip")
                longitudinal = reserve
        look = (s+.105*v)/spacing
        j = floor(look)%count
        ahead = rows[j][8]+(look%1)*(rows[(j+1)%count][8]-rows[j][8])
        goal = last+(offset-last)*(step+1)/SUBSTEPS
        if pitting and game.legacy_guidance:
            goal = offset = steward.guide(i,s)

        guidance = None
        if route is not None:
            goal,guidance = route.sample(s,v,ratio)
            offset = goal
        side1,lateral,sf,sr,loss = turn(c,v,side,goal-left,k/ratio,ahead/ratio,front,rear,h,
                                       combined=True,longitudinal=longitudinal,guidance=guidance,
                                       geometry=suspension.geometry,limit_gain=road,direct_steer=wheel if direct else None)
        force = clamp(longitudinal,-front*sf-rear*sr,rear*sr)
        suspension.drive = force
        if abs(force-longitudinal)>1e-6:
            reasons.add("grip")
        ay += lateral/SUBSTEPS
        lateral_work += abs(lateral)/SUBSTEPS
        braking_force = -force if force < 0 else 0.
        drive_force = force if force > 0 else 0.
        braking_work += braking_force/SUBSTEPS
        drive_work += drive_force/SUBSTEPS
        if route is None and abs(left)+.94>row[7] and game.bounds[p]>row[7]-1.1 and abs(left)-.94<row[7]+.94:
            trace["kerb"] = True
        off = route is None and abs(left)>game.bounds[p]+1e-8
        if off:
            reasons.add("off")
        overload = max(c["slip_front"],c["slip_rear"])
        slide |= overload>.08 or (off and v>0.)
        slide_f += (1. if off and v else c["slip_front"])/SUBSTEPS
        slide_r += (1. if off and v else c["slip_rear"])/SUBSTEPS
        if game.progressive_grip:
            # 护栏冲击的恢复独立于轮胎瞬态侧偏。 Wall impacts recover separately from tyre saturation.
            if c.get("wall_slip",0.)>0.:
                c["wall_slip"] = max(0.,c["wall_slip"]-h/3)
            c["slip"] = max(overload,c["slip"]-h/.65,c.get("wall_slip",0.))
            if overload>.08:
                reasons.add("slip")
            elif c["slip"]>.08 and demand>0:
                reasons.add("traction_recovery")
        else:
            c["slip"] = max(overload,c["slip"]-h/3)
            if c["slip"] and demand>0:
                reasons.add("slip")
        scrub = min(36.,loss)+(min(6.,.6*v) if off else 0.)
        v1 = clamp(v+h*(force-resist-scrub),0.,96.)
        if route is not None:
            route.peak = max(route.peak,v,v1)
        if v1<1e-10:
            v1 = 0.
        throttle = drive_force/max(.01,thrust)
        gas += throttle
        pressure += braking_force/braking
        drag_loss += resist
        scrub_loss += scrub
        delivered = deployment*throttle
        output += delivered*h
        used = (motor_scale*battery_draw(delivered/motor_scale) if updated else delivered)*h/efficiency
        recovered = min(CAPACITY-c["energy_kj"],h*min(regen_cap,max(0.,-force)*mass*(v+v1)*.00024))
        if neutral:
            recovered = 0.
        if "recharge_left_kj" in c:
            # 仅实际入电池的回收计入本圈限额。 Meter only energy stored in the battery.
            recovered = min(recovered,c["recharge_left_kj"])
            c["recharge_left_kj"] -= recovered
        c["energy_kj"] = clamp(c["energy_kj"]-used+recovered,0.,CAPACITY)
        # 只扣实际放电，制动回收只充电池。 Charge actual draw, never replenish the sporting budget.
        if "allowance_kj" in c:
            c["allowance_kj"] = max(0.,c["allowance_kj"]-used)
        work += kw*throttle*h
        if machine and game.balanced:
            heat_work += max(0.,kw-deployment*(1-derate))*throttle*h
        electric += used
        recovery += recovered
        side1 = clamp(side1*v1/v,-v1,v1) if v else 0.
        lateral_step = .5*(side+side1)*h
        left += lateral_step
        if road:
            # Sample each free trajectory before the pair solver moves a car.
            if abs(left)-half_width>row[7]:
                reasons.add("track_limits")
                trace["outside_free"] = True
            edge = clamp(left,-game.right_walls[p],game.walls[p])
            if edge!=left:
                reasons.update(("wall","edge"))
                trace["impact_mps"] = max(trace.get("impact_mps",0.),abs(side1),abs(lateral_step)/h)
                left = edge
                side1 = 0.
        dist += sqrt(max(0.,(.5*(v+v1)*h)**2-lateral_step**2))/(max(1.,ratio) if off else ratio)
        if pitting and "at_line" not in game.pits[i]:
            delta = c["s"]+dist-s
            if game.current_pits and s<entry<=s+delta:
                game.pits[i]["speed_start"] = v+(v1-v)*(entry-s)/delta
            if game.legacy_guidance:
                fraction = (entry-s)/delta if s<entry<=s+delta else None
            else:
                fraction = steward.entry_fraction(s,left-lateral_step,delta,left,entry-game.entry)
            if fraction is not None:
                game.pits[i]["at_line"] = v+(v1-v)*fraction
        v,side = v1,side1

    if "slip" in reasons:
        reasons.discard("traction_recovery")
    suspension.publish(c)
    attitude(c)
    if updated:
        trace.update(motor_kw=round(output/dt,3),drag_n=round(drag,2),draft=round(draft,5),relief=round(relief,5))
    forces = TyreWork(tuple(loads),(slide_f,slide_r),lateral_work,braking_work,drive_work)
    trace.update(throttle=round(gas/SUBSTEPS,4),brake=round(pressure/SUBSTEPS,4),
                 brake_n=round(braking_work*mass),resist=round(drag_loss/SUBSTEPS,4),
                 scrub=round(scrub_loss/SUBSTEPS,4))
    if pressure and target<c["v"]:
        reasons.add("driver" if route is None else "pit_brake")
    if machine:
        airspeed = c["v"]*(1-.32*draft) if game.strategy else c["v"]
        thermal_kw = (heat_work if game.balanced else work)/dt
        c.update(power_kw=work/dt,derate=derate,temperature=machine.heat(airspeed,c["temperature"],thermal_kw,dt))
    if direct:
        offset = left
    c.update(lateral_v=side,ay=ay,line_target=offset,slip_front=slide_f,slip_rear=slide_r,
             boost=round(c["energy_kj"]/((machine.draw if machine else normal)*dt),5),regen_kw=recovery/dt,
             deployment_kw=electric/dt,overtake=bool(electric and c["attack_ticks"]))
    return Motion(v,left,dist,slide,int(electric>0)),forces


class PhysicsEngine:
    def __init__(self, game):
        self.game = game
        self.parking = {}
        self.parked = []
        self.grid = None
        if getattr(game,"rigid",False):
            from grip20 import Grid
            self.grid = Grid(game)
        game.rubber = [Tyres(2,balanced=game.balanced,range_top=game.range_top) for _ in game.cars]
        for c,t in zip(game.cars,game.rubber):
            attitude(c)
            if not game.multi and c.get("wear"):
                t.life = [1-c["wear"]]*4
                t.refresh()

    def transitions(self,active,moves,previous,rollovers):
        if not rollovers:
            return self.game.ghost_times(active,moves,previous)
        # An inverted ground strike terminates this tick before timing or pit entry.
        eligible = [i for i in active if i not in rollovers]
        return self.game.ghost_times(eligible,moves,previous) | rollovers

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
            target = cmd.get("v",0.)
            if getattr(g,"direct",False):
                target = 96. if cmd.get("pedal",0.)>0 else 0.
            draft,boost,relief = control(g,i,previous,active,target,cmd.get("ers",cmd.get("boost")),False,c)
            if self.grid:
                self.grid.prepare(g,i,c,cmd,draft,boost,relief)
                continue
            moves[i],work[i] = integrate(g,i,c,cmd,draft,boost,dt,traces[i],relief=relief)
            if getattr(g,"stewards",None):
                traces[i].setdefault("controller","DRIVER")
                traces[i]["target_left"] = c["line_target"]
        rollovers = None
        if self.grid and states:
            rollovers = self.grid.run(g,states,traces,moves,work,dt)
        events = []
        transitions = self.transitions(active,moves,previous,rollovers) if rc and g.current_physics else None
        if rc and self.grid and self.grid.refined:
            from grip20.contacts3d import RigidContacts
            contacts = RigidContacts(rc,events,transitions)
        else:
            contacts = Contacts(rc,events,transitions) if rc else None
        bounds = {i:self.constrain(previous[i],states[i],moves[i],traces[i]) for i in active}
        if contacts and g.balanced and rc.duels:
            free_moves = self.grid.free_moves if self.grid and self.grid.free_moves else moves
            rc.free_left = {i:m.left for i,m in free_moves.items()}
            rc.free_reasons = [t["reasons"].copy() for t in traces]
            rc.duels.commands(traces,moves)
        if contacts:
            contacts.sides(moves,traces,states,bounds)
        if self.grid and self.grid.refined:
            for i,c in states.items():
                self.grid.impacts_done(g,i,c,traces[i])
                if self.grid.outputs[i].terminal:
                    rollovers[i] = self.grid.outputs[i].terminal
        if contacts:
            if g.balanced and transitions:
                contacts.ghost_at = transitions = self.transitions(active,moves,previous,rollovers)
        for pos,i in enumerate(active):
            ds = self.commit(i,previous[i],states[i],moves[i],work[i],contacts,active[:pos],traces,dt)
            if transitions and ds!=moves[i].distance:
                # 受阻可能取消本步冲线，后车须使用实际轨迹。 A blocked leader may no longer cross this tick.
                moves[i].distance = ds
                transitions = contacts.ghost_at = self.transitions(active,moves,previous,rollovers)
        if rc and g.separate_reviews:
            for i,t in enumerate(traces):
                pushing = t.get("throttle",0)>=.8 and not t.get("brake")
                rc.accelerating[i] = rc.accelerating[i]+1 if pushing else 0
        if getattr(g,"stewards",None):
            g.stewards.crossings(previous,traces,events)
        for event in events:
            rc.contact(*event)
        provisional = g.complete_tick(previous,False,traces) if g.multi else None
        if rc:
            rc.review(traces,orders)
            if provisional:
                g.confirm_finish(*provisional)
            if getattr(g,"stewards",None):
                for i,c in enumerate(g.cars):
                    if not running(c) and running(previous[i]):
                        g.stewards.finish(i)
        for i,c in enumerate(g.cars):
            if getattr(g,"current_physics",False) and not running(c):
                c["ghost"] = True
                if not running(previous[i]) and i not in self.parking:
                    c.update(straight=False,attack_ticks=0,overtake=False,deployment_kw=0.,regen_kw=0.,ax=0.)
                    if "power_kw" in c:
                        c["power_kw"] = 0.
                if c["finish"] is not None:
                    if previous[i]["finish"] is None:
                        self.parking[i] = g.turn
                    elif i in self.parking:
                        self.park(i,traces[i],dt)
                    continue
            if self.grid and not running(c) and (self.grid.outputs[i].rollover or self.grid.outputs[i].terminal):
                continue  # keep the terminal body and wheel pose in subsequent frames
            if not running(c) or (not c["v"] and not self.grid):
                c["v"] = 0.
                reset(c,g.suspensions[i])
                if self.grid:
                    self.grid.handoff(i,c)

    def constrain(self,old,c,motion,trace):
        g = self.game
        # The native solver already tests the actual hull at each substep.
        # Clipping its centre to a second, nominal width creates phantom hits.
        if self.grid and g.coupled and old.get("lane","TRACK")=="TRACK":
            return None
        s = old["s"]
        span = range(floor(s/g.ds),ceil((s+motion.distance)/g.ds)+1)
        lo = -min(g.right_walls[j%len(g.rows)] for j in span)
        hi = min(g.walls[j%len(g.rows)] for j in span)
        if old.get("lane","TRACK")!="TRACK":
            lo,hi = pit.walls(g,old,motion.distance,lo,hi)
        if not lo<=motion.left<=hi:
            motion.left = clamp(motion.left,lo,hi)
            trace["reasons"].update(("wall","edge"))
            trace["impact_mps"] = max(trace.get("impact_mps",0.),abs(c["lateral_v"]))
        return lo,hi

    def impact(self,i,c,v,trace):
        normal = trace["impact_mps"]
        c["slip"] = max(c["slip"],min(1.,normal/4.))
        if self.game.progressive_grip:
            c["wall_slip"] = max(c.get("wall_slip",0.),min(1.,normal/4.))
        trace["impact_mps"] = round(normal,3)
        if self.grid and self.grid.refined and self.grid.outputs[i].impact>=0.:
            return v  # resolved at the actual barrier contact point
        if self.game.balanced and c.get("lane","TRACK")=="TRACK":
            # Wall friction scales with tangential speed even at grazing incidence.
            damage = .055*min(1.,(v/30.)**2)+(normal/20.)**2
            c["aero_damage"] = min(1.,c["aero_damage"]+damage)
            c["lateral_v"] = 0.
            c["yaw_rate"] *= .5
            # At walking speed the barrier straightens a stranded nose gradually.
            if v<12.:
                damping = .45+v*.55/12.
                for field in ("yaw","steer","fy_front","fy_rear"):
                    c[field] *= damping
            c.pop("line_target",None)
            if not self.grid:
                self.game.suspensions[i].reset(c)
                attitude(c)
            friction = .09*min(1.,v/25.)
            return max(0.,(1-friction)*sqrt(max(0.,v*v-normal**2))-.7*normal)
        c["aero_damage"] = min(1.,c["aero_damage"]+(max(0.,normal-3.)/35.)**2)
        reset(c,self.game.suspensions[i])
        return max(0.,sqrt(max(0.,v*v-normal**2))-.4*normal)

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
                contacts.report(i,None,s,"wall",trace["impact_mps"])
            v = self.impact(i,c,v,trace)
        if contacts:
            speed,left,ds = contacts.resolve(i,front,v,left,ds,traces)
            if speed<v:
                for key in ("lateral_v","yaw_rate","fy_front","fy_rear"):
                    c[key] *= speed/v
                v = speed
        width = g.half_width(s+ds) if self.grid and g.geometric_progress else g.rows[g.index(s+ds)][7]
        if abs(left)-(.5*c["width"] if g.balanced else .94)>width:
            reasons.add("track_limits")
        count = g._crossings(c,ds,left)
        if count is None:
            reasons.add("gate")
            c["misses"] += 1
            ds,v,left = 0.,0.,old["left"]
        else:
            c["passed"] = count
        c.update(v=v,left=left)
        if g.multi and g.live_pit_penalties:
            # A car committed earlier in this tick can confirm a deferred
            # crossing against this one. Keep the steward's live ledger
            # when publishing the motion predicted from the old snapshot.
            for key in ("penalty_s","strikes","reason","finish_adjustment_s"):
                c.pop(key,None)
        self.publish(i,old,c,motion,work,ds,trace,dt)
        c = g.cars[i]
        if "rollover" in reasons or "wheel_loss" in reasons:
            c.update(s=s+ds,flag="RETIRED",reason="wheel_loss" if "wheel_loss" in reasons else "rollover",ghost=True,
                     v=0.,vertical_v=0.,lateral_v=0.,yaw_rate=0.,ay=0.,
                     straight=False,attack_ticks=0,overtake=False)
            return ds
        if g.multi:
            if g.stewards and not g.balanced and "contact" in reasons:
                g.pits[i]["source"] = "CONTACT"
            g.check_entry(i,ds,old["v"],old["left"])
            if g.stewards:
                g.pits[i].pop("source",None)
                g.pits[i].pop("at_line",None)
                g.pits[i].pop("speed_start",None)
            if c["lane"]=="IN":
                c.update(straight=False,attack_ticks=0,overtake=False)
            g.peak[i] = max(g.peak[i],v)
        g.advance(i,ds)
        return ds

    def publish(self,i,old,c,motion,work,ds,trace,dt):
        g = self.game
        v,reasons = c["v"],trace["reasons"]
        racing = self.grid and work.patch_work is not None
        if racing and ds==motion.distance and c["left"]==self.grid.bodies[i].left and "wall" not in reasons:
            travel = self.grid.outputs[i].travel_m
            c.update(travel=old["travel"]+travel,ax=(v-old["v"])/dt)
        else:
            travel = settle(c,old,ds,g.rows[g.index(old["s"])][8],dt,
                            balanced=g.balanced and old.get("lane","TRACK")=="TRACK",preserve_pose=racing)
            if self.grid and not racing:
                self.grid.handoff(i,c,travel)
        # 轮胎按碰撞前实际做功结算一次。 Charge tyre work once, independently of impact resets.
        t = g.rubber[i]
        scrub = g.machines[i].scrub if g.machines else 1.
        if g.strategy and t.compound:
            # 轮胎承受的气动载荷也会增加磨耗。 Include vertical aero load in tyre work.
            mass = g.machines[i].mass if g.machines else 800.
            scrub *= 1+.12*max(0.,sum(work.loads)/(mass*9.81)-1)
        t.update(travel,motion.speed,0.,0.,work.slip,motion.boost,scrub,getattr(g,"scale",1.),
                 work.loads,forces=work,progressive=g.progressive_grip)
        if "wall" in reasons or "contact" in reasons or not v:
            trace.update(tyre_slip=list(work.slip),tyre_load=[round(x,2) for x in work.loads])
        if g.multi or g.machines:
            c["wear"] = min(1. if g.multi else .12,1-min(t.life))
        if "line_target" not in c:
            g.cars[i].pop("line_target",None)
        g.cars[i].update(c)

    def park(self,i,trace,dt):
        g = self.game
        old = g.cars[i]
        c = old.copy()
        c.update(straight=False,attack_ticks=0,overtake=False)
        # 靠向维修区对侧，留出路宽收窄的余量。 Aim away from the pit exit, allowing for a narrowing.
        side = -getattr(g,"side",-1)
        edge = min(g.bounds[g.index(c["s"]+d)] for d in range(0,25,3))-.65
        near = side*c["left"]>=edge-.35
        # 幽灵车共用路肩，驶过已占用的停车位置。 Roll past occupied shoulder positions.
        along = c["s"]%g.length
        clear = all(not -11.<along-x<6.5 for x in self.parked)
        timeout = g.turn-self.parking[i]>110+12*len(self.parked)
        target = 0. if (near and clear) or timeout else 10.
        command = dict(v=target,left=side*edge)
        route = None
        if c.get("lane","TRACK")!="TRACK":
            # 在维修区冲线的赛车留在隔离带内。 Finish in the pit lane without crossing the divider.
            route = pit.Route(g,i)
            route.start = route.end = pit.offset(g)
            route.tangent = None
            target = command["v"] = 0.
        motion,work = integrate(g,i,c,command,0.,False,dt,trace,route)
        speed = motion.speed
        self.constrain(old,c,motion,trace)
        if "wall" in trace["reasons"]:
            speed = self.impact(i,c,speed,trace)
        c.update(v=speed,left=motion.left,s=old["s"]+motion.distance)
        trace["reasons"].discard("driver")
        trace["reasons"].add("cooldown")
        self.publish(i,old,c,motion,work,motion.distance,trace,dt)
        if not speed and not target:
            self.parked.append(c["s"]%g.length)
            reset(g.cars[i],g.suspensions[i])
            del self.parking[i]

    def pit_step(self,i,trace,dt):
        g = self.game
        old = g.cars[i]
        c = old.copy()
        c.update(straight=False,attack_ticks=0,overtake=False)
        route = pit.Route(g,i)
        command = route.command(c,dt)
        trace["reasons"].add("pit")
        trace["pit_target"] = round(command["v"],4)
        motion,work = integrate(g,i,c,command,0.,False,dt,trace,route)
        self.constrain(old,c,motion,trace)
        if g.stewards:
            trace.update(controller="CONTROLLER",target_left=c["line_target"])
        speed = self.impact(i,c,motion.speed,trace) if "wall" in trace["reasons"] else motion.speed
        c.update(v=speed,left=motion.left)
        if motion.slide:
            c["slides"] += 1
        if g.track.get("pitUnderpass") and c["lane"]=="OUT" and c["s"]<g.pits[i]["line"]+g.exit:
            # 仅托管出站车在下层按里程过 T1 三道门。 Only controlled cars cross T1 gates below grade.
            x = c["s"]-g.pits[i]["line"]
            for gate in g.checkpoints[:3]:
                if x < gate["s"] <= x+motion.distance:
                    c["passed"] += 1
        elif g.guided_exit and c["lane"]=="OUT" and c["s"]+(motion.distance if g.balanced else 0.)>=g.pits[i]["line"]+g.exit:
            # 放行延迟时仍按实际里程过门。 Count gates even during a delayed handoff.
            c["passed"] = g._crossings(old,motion.distance,c["left"])
        self.publish(i,old,c,motion,work,motion.distance,trace,dt)
        g.advance(i,motion.distance)
        return route.peak
