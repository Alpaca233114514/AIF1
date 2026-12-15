"""Replay-only integration through grip-7. Keep the original arithmetic and tick order."""
import math
from math import sqrt

import dynamics
from contacts import Contacts, Motion
from dynamics import CAPACITY, SUBSTEPS, brake_limit, clamp, control, power_limit
from race_control import VSC_SPEED, running
from steering import FRONT, turn
from suspension import road_height


def step(self, orders, previous, active, traces, yellow, DT, MARGIN):
    rc = self.control
    if self.sporting and rc:
        rc.begin(previous,active)
        contacts = Contacts(rc)
        moves={}
        for i in active:
            cmd=orders.get(i,{})
            moves[i]=Motion(*drive(self,i,previous,active,cmd.get("v",0.),
                cmd.get("left",previous[i]["left"]),cmd.get("boost"),False,DT,traces[i],cmd.get("pedal")))
        contacts.sides(moves,traces,self.cars)
    for pos, i in enumerate(active):
        c = self.cars[i]
        cmd = orders.get(i, {})
        v = c["v"]
        target = cmd.get("v", 0.)
        trace = traces[i]
        reasons = trace["reasons"]
        if not self.sporting and self.multi and self.pits[i]["request"] and c["completed"]+1<self.laps:
            distance_to_lane = (c["completed"]+1)*self.length+self.entry-c["s"]
            if distance_to_lane>0:
                target = min(target,math.sqrt(self.transit**2+54*self.rubber[i].brake*max(0.,distance_to_lane-10)))
                if target < cmd.get("v",0.):
                    reasons.add("pit")
        if yellow:
            if target > VSC_SPEED or v > VSC_SPEED:
                reasons.add("vsc")
            target = min(target, VSC_SPEED)
        if self.classic:
            if self.multi:
                draft = not yellow and any(5.5 < (previous[j]["s"]-c["s"])%self.length < 35
                    and abs(previous[j]["left"]-c["left"]) < 1.6 for j in active)
            else:
                draft = not yellow and any(5.5 < other["s"]-c["s"] < 35 and abs(other["left"]-c["left"]) < 1.6
                                           and running(other) for other in previous)
            boost = int(bool(not yellow and cmd.get("boost") and c["boost"] and target > v))
            grade = self.rows[self.index(c["s"])][5]
            if self.machines:
                accel = self.machines[i].step(c, target, boost, draft, grade, DT)
            else:
                c["boost"] -= boost
                accel = 12-.00095*v*v+4*boost+1.5*draft-9.81*grade
            if self.multi:
                accel = min(accel, max(0.,accel)*self.rubber[i].drive)
                v = max(v-32*self.rubber[i].brake*DT, min(target, v+accel*DT))
            else:
                v = max(v-32*DT, min(target, v+accel*DT))
            if yellow:
                v = min(v, VSC_SPEED)
            left = c["left"]
            left += max(-4*DT, min(cmd.get("left", left)-left, 4*DT))
        else:
            offset = cmd.get("left",c["left"])
            if not self.sporting and self.multi and self.pits[i]["request"] and c["completed"]+1<self.laps and distance_to_lane>0:
                if distance_to_lane < 125:
                    offset = self.side*min(3.,self.rows[self.index(c["s"])][7]-1.6)
                    reasons.add("pit")
                cap = math.sqrt(self.cap**2+36*max(0.,distance_to_lane-8))
                if cap < target:
                    reasons.add("pit")
                    target = cap
            if self.sporting and rc:
                m=moves[i]
                v,left,distance,slide,boost=m.speed,m.left,m.distance,m.slide,m.boost
            else:
                v,left,distance,slide,boost = drive(
                    self,i,previous,active,target,offset,cmd.get("boost"),yellow,DT,trace,cmd.get("pedal"))
            if trace["brake"] and cmd.get("v",v) < c["v"]:
                reasons.add("driver")
        if rc and not self.sporting:
            proposed = left
            allowed = rc.lateral(i, previous, active, left)
            rc.squeeze[i] = rc.squeeze[i]+1 if abs(allowed-left) > 1e-8 else 0
            left = allowed
            if left != proposed:
                reasons.add("lateral")
        s = c["s"]
        # 覆盖本步扫过的每个采样点，避免高速跳过窄弯。 Test all crossed samples.
        k = self.rows[self.index(s)][8]
        if self.classic:
            # 内线更短，横移有代价。 Shorter inside line, with a lateral movement cost.
            factor = (1-.09*abs(left-c["left"])) / max(.8, min(1.2, 1-left*k))
            span = [j % len(self.rows) for j in range(math.floor(s/self.ds), math.ceil((s+v*DT*factor)/self.ds)+1)]
            bound = min(self.rows[j][7] for j in span)-MARGIN
            limit = self.speed_limit(i,span)
            if abs(left) > bound or v > limit + .01:
                v = min(v*.73, limit*.86)
                c["slides"] += 1
            distance = v*DT*factor
        else:
            span = range(math.floor(s/self.ds),math.ceil((s+distance)/self.ds)+1)
            edges = (self.walls if left>0 else self.right_walls) if self.sporting else self.bounds
            bound = min(edges[j%len(self.rows)] for j in span)
            if slide or abs(left)>bound:
                c["slides"] += 1
        end_left = max(-bound, min(left, bound))
        if end_left != left:
            reasons.add("edge")
        if self.sporting:
            if end_left != left:
                reasons.add("wall")
                if rc:
                    rc.contact(i,None,c["s"],"wall",abs(c["lateral_v"]))
                # 护栏吸收法向动量并产生切向摩擦。 Inelastic normal impact with tangential wall friction.
                normal=abs(c["lateral_v"])
                if self.combined:
                    # 撞墙抹去横移速度，但轮胎仍需恢复。 A wall impulse cancels side speed, not tyre recovery.
                    c["slip"]=max(c["slip"],min(1.,normal/4.))
                trace["impact_mps"]=round(normal,3)
                c["aero_damage"]=min(1.,c["aero_damage"]+(max(0.,normal-3.)/35.)**2)
                v = max(0.,math.sqrt(max(0.,v*v-normal**2))-.4*normal)
                c["lateral_v"]=0.
                if self.axles:
                    dynamics.reset_turn(c)
                if self.suspended:
                    self.suspensions[i].reset(c)
            if rc:
                v,end_left,distance = contacts.resolve(i,active[:pos],v,end_left,distance,traces)
            if abs(end_left)-.94>self.rows[self.index(s+distance)][7]:
                reasons.add("track_limits")
        elif rc:
            if end_left != left and rc.lateral(i, previous, active, end_left) != end_left:
                # 收窄处不得将车挤进相邻车辆。 Wait for space at a narrowing.
                end_left, distance, v = c["left"], 0., 0.
            room, impact = rc.travel(i, previous, active[:pos], self.cars, end_left, distance,
                                     yellow or rc.yellow, DT)
            blocked = room < distance or room <= 2*DT
            if room < distance:
                reasons.add("impact" if impact else "traffic")
                if not self.classic:
                    left = end_left = c["left"]+(end_left-c["left"])*room/distance
                    c["lateral_v"] *= room/distance
                distance = room
                v = room/(DT*factor) if self.classic else min(v,room/DT)
        if self.machines and not self.multi:
            c["wear"] = min(.12, c["wear"]+distance*self.machines[i].scrub*(1+abs(k)*v*v/18)*.000003)
        count = self._crossings(c, distance, left)
        # 持续顶墙时不能靠毫米级路宽变化挤过门。 Reject wall riding across a widening gate.
        if (not self.sporting and not self.classic and count and count>c["passed"] and abs(left)>bound
                and abs(c["left"])>=bound-.01 and abs(offset)>bound):
            count = None
        # 路肩拓宽时也禁止靠持续越界指令过门。 No wall riding through a widening kerb.
        if (self.physics=="grip-3" and count and count>c["passed"] and
                abs(offset)>self.gate_limit(self.checkpoints[c["passed"]]) and
                abs(c["left"])>=self.rows[self.index(s)][7]-MARGIN and offset*c["left"]>0):
            count = None
        if count is None:
            reasons.add("gate")
            c["misses"] += 1
            c["v"] = 0.
            if not self.classic:
                dynamics.settle(c,previous[i],0.,k,DT)
            if rc and not self.sporting:
                rc.update(i, c, previous, False, False, True)
            continue
        c["passed"] = count
        c["left"] = end_left
        c["v"] = v
        if not self.classic:
            if end_left != left or (rc and not self.sporting and allowed != proposed):
                c["lateral_v"] = 0.
            dynamics.settle(c,previous[i],distance,k,DT)
        if self.multi:
            drive_step(self, i, previous[i], distance, k, boost, DT)
            if not self.sporting:
                rc.update(i, c, previous, blocked, impact, False)
            continue
        c["s"] = min(self.length, s+distance)
        for g in self.gates:
            if s < g <= c["s"]:
                when = round(self.turn*DT+(g-s)/(v*factor if self.classic else distance/DT), 6)
                c["splits"].append(when)
                if g == self.length and count == len(self.checkpoints) and len(c["splits"]) == 3:
                    c["finish"] = when
                    c["v"] = 0.
        if rc and not self.sporting:
            rc.update(i, c, previous, blocked, impact, False)
    if self.multi:
        self.complete_tick(previous, yellow)
    if rc and self.sporting:
        rc.review(traces)
    if rc and not self.sporting and rc.yellow and not yellow:
        for i,c in enumerate(self.cars):
            if c["v"] > VSC_SPEED:
                traces[i]["reasons"].add("vsc")
            c["v"] = min(c["v"], VSC_SPEED)
    if not self.classic:
        for i,c in enumerate(self.cars):
            if not c["v"]:
                c["lateral_v"] = 0.
                if self.suspended:
                    dynamics.reset_turn(c)
                    self.suspensions[i].reset(c)
            if rc and not self.sporting and rc.yellow:
                c.update(straight=False,attack_ticks=0,overtake=False)


def drive(game, i, previous, active, target, offset, request, yellow, dt, trace, pedal_input=None):
    c = game.cars[i]
    machine = game.machines[i] if game.machines else None
    tyre = game.rubber[i] if game.multi else None
    draft, boost, _ = control(game,i,previous,active,target,request,yellow)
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


def drive_step(self,i,old,ds,k,boost,DT):
    c,p,t = self.cars[i],self.pits[i],self.rubber[i]
    self.check_entry(i,ds)
    if not self.classic:
        ds_tyre = c["travel"]-old["travel"]
        k = c["ay"]/max(25.,c["v"]**2)
        if c["lane"]=="IN":
            c.update(straight=False,attack_ticks=0,overtake=False)
    slide = (c["slip_front"],c["slip_rear"]) if self.combined else c["slides"]>old["slides"]
    t.update(ds if self.classic else ds_tyre,c["v"],(c["v"]-old["v"])/DT,k,slide,boost,
             self.machines[i].scrub if self.machines else 1.,self.scale,c.get("wheel_load"))
    c["wear"] = 1-min(t.life)
    self.peak[i] = max(self.peak[i],c["v"])
    self.advance(i,ds)

def pit_step(self,i,yellow,DT,MARGIN):
    c,p = self.cars[i],self.pits[i]
    old = c.copy() if not self.classic else None
    x = c["s"]-p["line"]
    box = self.boxes[i]
    short = self.mode=="short"
    if self.machines:
        m = self.machines[i]
        c.update(temperature=m.heat(c["v"],c["temperature"],0.,DT),power_kw=0.,derate=0.)
    if not self.classic:
        if self.axles:
            dynamics.reset_turn(c)
        if self.suspended:
            self.suspensions[i].reset(c)
        c.update(straight=False,attack_ticks=0,overtake=False,deployment_kw=0.,regen_kw=0.,
                 lateral_v=0.,ay=0.,ax=0.,steer=0.)
        if self.recovery:
            c["slip"] = max(0.,c["slip"]-DT/3)
    if c["lane"]=="SERVICE":
        if self.sporting and p.get("serving",0):
            p["serving"]-=1
            if not p["serving"]:
                c["penalty_s"]=0
            return
        p["wait"] -= 1
        if not p["wait"]:
            self.fit(i,p["request"])
            c.update(stops=c["stops"]+1,lane="OUT")
            p["request"] = 0
        return
    inbound = c["lane"]=="IN"
    goal = box if inbound else self.exit
    # 短赛压缩通道时间，黄旗下仍遵守全场限速。 Compress short stops, never outrun VSC.
    cap = self.transit
    if yellow:
        cap = min(cap,VSC_SPEED)
    room = max(0.,goal-x)
    # 仅旧回放在维修区排队。 Ghost pit traffic still yields to cars on track at release.
    if not self.kerbs:
        for j,other in enumerate(self.cars):
            if i==j or other["lane"]=="TRACK" or not running(other):
                continue
            gap = other["s"]-self.pits[j]["line"]-x
            if gap>0:
                room = min(room,max(0.,gap-6.))
    if self.classic:
        v = cap if short else min(cap,c["v"]+1.2)
        if inbound and not short:
            v = min(v,(64*max(0.,box-x))**.5)
        ds = min(room,v*DT)
    else:
        # 制动包络包含本步的平均速度。 Include this step's mean speed in stopping distance.
        speed = c["v"]
        waiting = False
        if not inbound and room < 52:
            to_exit = min(1.6,(goal-x)/cap)
            waiting = any(j!=i and other["lane"]=="TRACK" and running(other)
                          and -max(10,7+max(0.,other["v"]-cap)**2/50)
                          <self.control.gap(other,c)+(other["v"]-cap)*to_exit
                          <max(12,7+max(0.,cap-other["v"])**2/50)
                          for j,other in enumerate(self.cars))
            if waiting and x <= goal-24:
                room = min(room,goal-x-24)
        p["release"] = waiting
        stopping = inbound or waiting or room < goal-x
        if stopping:
            cap = min(cap, sqrt(max(0., 1+40*room-2*speed))-1)
        v = max(0.,min(speed+1.15,cap))
        ds = min(room,.5*(speed+v)*DT)
        if stopping and room-ds < .001:
            ds,v = room,0.
    y = x+ds
    offset = self.side*(10 if self.track["id"]=="monaco" else 13)
    if self.classic:
        blend = min(1.,(y-self.entry)/48)
        c["left"] = p["start"]*(1-blend)+offset*blend
        if not inbound:
            c["left"] *= min(1.,.72+.28*(self.exit-y)/45)
        c["v"] = ds/DT
    else:
        merge = self.side*min(3.,self.rows[self.index(self.exit)][7]-MARGIN)
        start = p["start"] if inbound else merge
        turn_in = p.get("turn_in",self.entry)
        t = dynamics.clamp((y-turn_in)/(self.entry+48-turn_in) if inbound else (self.exit-y)/45,0.,1.)
        c["left"] = start+(offset-start)*t*t*(3-2*t)
        c["v"] = v
        c["lateral_v"] = (c["left"]-old["left"])/DT
        curve = self.rows[self.index(c["s"])][8]
        c["ay"] = v*v*curve+(c["lateral_v"]-old["lateral_v"])/DT
        dynamics.settle(c,old,ds,curve,DT)
    self.rubber[i].update(ds,c["v"],0.,0.,False,False,1.,1.)
    self.advance(i,ds)
    if y>=goal-1e-7:
        if inbound:
            c.update(v=0.,lane="SERVICE")
            p["wait"] = self.service
            if self.sporting and c.get("penalty_s"):
                p["serving"]=round(c["penalty_s"]/DT)
        elif not self.classic:
            p["release"] = waiting
            if not waiting:
                c.update(lane="TRACK",lateral_v=0.)
                if c["compound"] not in c["used"]:
                    c["used"] = c["used"]+[c["compound"]]
        else:
            merge_v = min(cap if short else max(1.2,v),self.preview_limits(i,self.index(c["s"]))[0])
            if any(j!=i and other["lane"]=="TRACK" and running(other)
                   and -max(10,7+max(0.,other["v"]-merge_v)**2/50)<self.control.gap(other,c)
                   <max(12,7+max(0.,merge_v-other["v"])**2/50)
                   for j,other in enumerate(self.cars)):
                c["v"] = 0.
                c["left"] = offset
                p["release"] = True
                return
            p["release"] = False
            c.update(lane="TRACK",left=self.side*min(3.,self.rows[self.index(c["s"])][7]-MARGIN),v=merge_v)
            if c["compound"] not in c["used"]:
                c["used"] = c["used"]+[c["compound"]]


def service8(self,i,dt):
    g = self.game
    c = g.cars[i]
    if g.machines:
        m = g.machines[i]
        c.update(temperature=m.heat(c["v"],c["temperature"],0.,dt),power_kw=0.,derate=0.)
    from physics import reset
    reset(c,g.suspensions[i])
    c.update(straight=False,attack_ticks=0,overtake=False,deployment_kw=0.,regen_kw=0.,
             ax=0.,slip=max(0.,c["slip"]-dt/3))

def transit8(self,i,room,inbound,waiting,merge,dt):
    # 维修区为限速引导路径，受进站和放行规则约束。 Constrain motion to the prescribed pit path.
    g = self.game
    c,p = g.cars[i],g.pits[i]
    old = c.copy()
    service8(self,i,dt)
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
    t = dynamics.clamp((y-entry)/(g.entry+48-entry) if inbound else (g.exit-y)/45,0.,1.)
    c["left"] = start+(offset-start)*t*t*(3-2*t)
    c["v"] = v
    side = dynamics.clamp((c["left"]-old["left"])/dt,-v,v)
    c["lateral_v"] = 0. if not inbound and y>=g.exit-1e-7 and not waiting else side
    curve = g.rows[g.index(c["s"])][8]
    c["ay"] = v*v*curve+(c["lateral_v"]-old["lateral_v"])/dt
    travel = dynamics.settle(c,old,ds,curve,dt)
    g.rubber[i].update(travel,v,0.,0.,False,False,1.,1.)
    c["wear"] = 1-min(g.rubber[i].life)
    g.advance(i,ds)


def pit_step8(self,i,DT,MARGIN):
    c,p = self.cars[i],self.pits[i]
    if c["lane"]=="SERVICE":
        service8(self.engine,i,DT)
        if p.get("serving",0):
            p["serving"] -= 1
            if not p["serving"]:
                c["penalty_s"] = 0
            return
        p["wait"] -= 1
        if not p["wait"]:
            self.fit(i,p["request"])
            c.update(stops=c["stops"]+1,lane="OUT")
            p["request"] = 0
        return
    inbound = c["lane"]=="IN"
    goal = self.boxes[i] if inbound else self.exit
    room = max(0.,goal-(c["s"]-p["line"]))
    waiting = False
    if not inbound and room<52:
        cap = self.transit
        to_exit = min(1.6,room/cap)
        waiting = any(j!=i and other["lane"]=="TRACK" and running(other)
                      and -max(10,7+max(0.,other["v"]-cap)**2/50)
                      <self.control.gap(other,c)+(other["v"]-cap)*to_exit
                      <max(12,7+max(0.,cap-other["v"])**2/50)
                      for j,other in enumerate(self.cars))
    p["release"] = waiting
    merge = self.side*min(3.,self.rows[self.index(self.exit)][7]-MARGIN)
    transit8(self.engine,i,room,inbound,waiting,merge,DT)
    if c["s"]-p["line"]>=goal-1e-7:
        if inbound:
            c["lane"] = "SERVICE"
            p["wait"] = self.service
            if c.get("penalty_s"):
                p["serving"] = round(c["penalty_s"]/DT)
        elif not waiting:
            c["lane"] = "TRACK"
            if c["compound"] not in c["used"]:
                c["used"] = c["used"]+[c["compound"]]
