"""Grip-20 vehicle, contact and telemetry bridge for the Python race director."""
from ctypes import byref, memmove, sizeof

from contacts import Motion
from dynamics import CAPACITY, SUBSTEPS, clamp
from ers import VERSION as ERS_VERSION
import gearbox
from steering import WHEELBASE
from suspension import TRACK

from . import native


def machine(s, car, m):
    if m:
        aero = (m.gap/1000, m.wings, m.aero_bias, m.floor, m.floor_shift, m.sensitivity, m.drag,
                m.grip(0.), m.grip(0.)-m.grip(1.), m.engine_kw, m.motor, m.deploy)
    else:
        # Kernel multiplies the area by 0.6 v². The spec car's drag is 0.84 v².
        aero = (.04, 1.2, 0., 1.2, 0., 1., 1.4, 2., 0., 620., 100., 1.)
    return native.Machine(s.mass, s.geometry.front, s.height, car["width"], s.k, (s.d[0],s.d[2]), *aero)


def circuit(game):
    samples = (native.Sample*len(game.rows))()
    for j, (_, x, y, z, tx, ty, tz, width, k) in enumerate(game.rows):
        samples[j] = native.Sample((x,-z,y), (tx,-tz,ty), k, width, game.bounds[j],
                                   game.walls[j], game.right_walls[j], game.bumps[j] if game.machines else 0.)
    return samples


def rear_push(game, i, a, result):
    grid = game.engine.grid
    pit = game.pits[i]
    limit = game.cap+.01
    # 撞后只保留连续制动的余速。 Carry only uninterrupted braking after a push.
    last, remaining = pit.pop("push_braking",(-2,0))
    start = None
    if last==game.turn-1 and remaining and a.pedal<0 and a.speed>limit:
        # 连续追尾按未碰撞轨迹检查制动。 Repeated hits can mask deceleration.
        peak = grid.free_peak[i] if grid.hits else max(v for _,_,v in result.path)
        if peak<=a.speed:
            start = 0.
            remaining -= 1
    if grid.hits and a.speed<=limit and grid.free_peak[i]<=limit:
        for hit in grid.impacts[:grid.hits]:
            if hit.b==i and hit.part_b==1 and hit.part_a==0:
                rear = int(hit.a)
            elif hit.a==i and hit.part_a==1 and hit.part_b==0:
                rear = int(hit.b)
            else:
                continue
            if hit.impulse>0 and grid.inputs[rear].speed>a.speed:
                start, remaining = hit.time, 5
                break
    if start is not None and remaining and result.path[-1][2]>limit:
        pit["push_braking"] = (game.turn,remaining)
    return start


def pit_times(game, i, car, a, result):
    pit = game.pits[i]
    s, left, speed = car["s"], car["left"], car["v"]
    pit.pop("line_source",None)
    push = None
    if getattr(game,"pit_impact",False) and pit["phase"]=="COMMITTED":
        push = rear_push(game,i,a,result)
    for k,(end, y, v) in enumerate(result.path):
        ds = end-s
        if s<a.entry<=end:
            at = (a.entry-s)/ds
            pit["speed_start"] = speed+(v-speed)*at
            if push is not None and k+at>=4*push:
                pit["line_source"] = "CONTACT"
        fraction = game.stewards.entry_fraction(s, left, ds, y, a.entry-game.entry)
        if fraction is not None:
            pit["at_line"] = speed+(v-speed)*fraction
            if push is not None and k+fraction>=4*push:
                pit["source"] = "CONTACT"
            break
        s, left, speed = end, y, v


def wheel_values(values, digits=3):
    return [round(v,digits) for v in values[:]]


def departure(g, width, s, left, path):
    """First and last stations fully outside the road, interpolated between substeps."""
    first = last = None
    margin = abs(left)-.5*width-g.half_width(s)
    for end, y, _ in path:
        after = abs(y)-.5*width-g.half_width(end)
        if margin>0. or after>0.:
            edge = s+(end-s)*margin/(margin-after) if (margin>0.)!=(after>0.) else None
            if first is None:
                first = s if margin>0. else edge
            last = end if after>0. else edge
        s, margin = end, after
    return None if first is None else (first,last)


class Grid:
    def __init__(self, g):
        if (SUBSTEPS, WHEELBASE, TRACK) != (4, 3.4, 1.62):
            raise RuntimeError("Grip-20 substeps or geometry mismatch")
        native.library()
        self.rules = native.Rules(gearbox.SPEEDS, gearbox.SHIFT_RPM, gearbox.IDLE,
                                  gearbox.SHIFT_MS, CAPACITY)
        self.rules.coupled = g.coupled
        self.rules.geometric_progress = g.geometric_progress
        n = len(g.cars)
        self.refined = g.refined
        self.inputs = (native.Input*n)()
        self.outputs = (native.Output*n)()
        self.bodies = (native.Body*n)()
        self.machines = (native.Machine*n)()
        self.impacts = (native.Impact*(4*n*(n-1)//2))() if self.refined else None
        if self.refined and n>1:
            self.start_inputs = (native.Input*n)()
            self.start_bodies = (native.Body*n)()
        self.hits = 0
        self.free_moves = None
        self.free_outside = None
        self.departures = {}
        self.fragments = [{} for _ in range(n)]
        self.rows = None  # GrandPrix finalizes kerbs after Game.__init__.
        for i, car in enumerate(g.cars):
            self.inputs[i].refined = self.refined
            self.inputs[i].rolling_cleanup = g.rolling_cleanup
            self.inputs[i].front_conduction = g.front_conduction
            self.inputs[i].lap = g.length if g.multi else 0.
            self.inputs[i].until = 2.
            if self.refined:
                for w in self.bodies[i].wheel:
                    w.disc = 260.
            self.machines[i] = machine(g.suspensions[i], car, g.machines[i] if g.machines else None)
            car.update(vertical_v=0., wheel_speed=[0.]*4, slip_ratio=[0.]*4, slip_angle=[0.]*4)

    def prepare(self, g, i, c, cmd, draft, boost, relief):
        a = self.inputs[i]
        a.active = 1.
        a.until = 2.
        a.s, a.left, a.speed, a.side = c["s"], c["left"], c["v"], c["lateral_v"]
        a.yaw, a.rate, a.steer = c["yaw"], c["yaw_rate"], c["steer"]
        a.heave, a.pitch, a.roll = c["heave"], c["pitch"], c["roll"]
        a.pedal, a.request = cmd.get("pedal",0.), cmd.get("steer",0.)
        a.draft, a.relief, a.damage = draft, relief, c["aero_damage"]
        a.straight, a.attack, a.boost = c["straight"], c["attack_ticks"], boost
        if getattr(g,"ers",None):
            mode = g.ers.mode(g,i,cmd) if boost else 0
            # 旧录像保留 4 档编码。 Code 6 changes only the Overtake tune, not the native layout.
            a.boost = mode+1 if mode else 0
            if mode == 2 and g.ers.chase(g,i):
                a.boost = 5
            elif mode == 3 and g.ers.version == ERS_VERSION:
                a.boost = 6
            a.attack = mode == 3
        a.vsc = g.control.vsc
        a.derate = clamp((c.get("temperature",80.)-108.)*.018, 0., .45)
        a.energy = c["energy_kj"]
        a.allowance = c.get("allowance_kj", CAPACITY)
        a.recharge = c.get("recharge_left_kj", CAPACITY)
        a.gear = c["gear"]
        if a.gear==-1 or cmd.get("reverse"):
            allowed = (g.geometric_progress and c.get("lane","TRACK")=="TRACK"
                       and (not g.multi or g.pits[i]["phase"] in ("RACING","REQUESTED")))
            requested = allowed and bool(cmd.get("reverse"))
            # 先刹停再换向。 Brake before changing direction.
            if requested != (a.gear==-1):
                if a.speed > .35:
                    a.pedal = -.45
                else:
                    a.gear = -1 if requested else 1
            a.boost = 0.
            if a.gear==-1:
                base = c.get("completed",0)*g.length
                a.reverse_floor = min(c["s"],base+g.reverse_floor(c))
            elif cmd.get("reverse") and not allowed:
                a.pedal = min(0.,a.pedal)
        if not g.turn and a.gear==1 and a.speed>=gearbox.SPEEDS[0]:
            a.gear += sum(a.speed>=v for v in gearbox.SPEEDS[:-1])
        a.shift, a.hold, a.from_rpm = c["shift_ms"], c["hold_ms"], c["shift_from_rpm"]
        tyre = g.rubber[i]
        a.grip[:] = tyre.grip
        if self.refined:
            a.kind, a.optimum = tyre.kind, tyre.opt
            a.skin[:], a.core[:], a.life[:] = tyre.skin, tyre.core, tyre.life
        a.pit_side = 0.
        if g.multi and g.pits[i]["phase"] in ("CLEARED","COMMITTED"):
            a.entry = (c["completed"]+1)*g.length+g.entry
            a.depth = g.stewards.geometry["entry_depth"]
            a.inner = g.stewards.geometry["entry_inner"]
            a.pit_side, a.pit_speed = g.side, g.cap

    def run(self, g, states, traces, moves, work, dt):
        if dt!=.1:
            raise ValueError("Grip-20 requires a 100 ms game step")
        if self.rows is None:
            self.rows = circuit(g)
        self.hits = 0
        self.free_moves = None
        self.free_outside = None
        self.departures = {}
        check = self.refined and len(states)>1
        if check:
            memmove(self.start_inputs,self.inputs,sizeof(self.inputs))
            memmove(self.start_bodies,self.bodies,sizeof(self.bodies))
        error = native.library().grip20_step(self.rows, len(self.rows), g.ds, byref(self.rules),
                                             self.machines, self.inputs, self.bodies, self.outputs, len(g.cars))
        if error:
            raise ArithmeticError(f"Grip-20 non-finite state on turn {g.turn}, seat {error-1}")
        if check and self.outputs[0].check_pairs:
            self.combine(g,states)
        rollovers = {}
        for i, c in states.items():
            moves[i], work[i] = self.publish(g, i, c, traces[i], dt)
            self.inputs[i].active = 0.
            if self.outputs[i].rollover:
                rollovers[i] = self.outputs[i].rollover
                traces[i]["reasons"].add("rollover")
            elif self.outputs[i].terminal:
                rollovers[i] = self.outputs[i].terminal
        return rollovers

    def combine(self, g, states):
        # Race control sees the unblocked path when attributing a squeeze or
        # brake check. No force or tyre work from the predictor is committed.
        def paths():
            moves = {}
            for i in states:
                b = self.bodies[i]
                moves[i] = Motion(b.speed,b.left,b.s-self.inputs[i].s,False,0)
            return moves
        self.free_moves = paths()
        if getattr(g,"pit_impact",False):
            self.free_peak = {i:max(v for _,_,v in self.outputs[i].path)
                              for i in states if self.inputs[i].pit_side}
        if getattr(g.control,"space",None):
            # Keep the unimpeded lateral path only on predicted-contact ticks.
            # The second pass overwrites the native buffers with collision responses.
            self.free_path_left = {i:(self.inputs[i].left, *(p[1] for p in self.outputs[i].path))
                                   for i in states}
        if g.geometric_progress:
            # The contact pass rewrites the outputs. Only a departure on the
            # original trajectory can deny a pushed car its recovery window.
            self.free_outside = {i for i in states if self.outputs[i].outside}
        times = g.ghost_times(states,self.free_moves,g.cars)
        self.solve_contacts(g,times)
        if not self.hits:
            return
        # A first hit may prevent pit entry, delay the leader, or push a
        # car across the finish before a later collision. Reconcile once,
        # only if the changed cutoff can affect a physical interaction.
        active = [i for i in states if not (self.outputs[i].terminal or self.outputs[i].rollover)]
        actual = g.ghost_times(active,paths(),g.cars)
        if actual==times:
            return
        earlier = False
        first = {}
        for event in self.impacts[:self.hits]:
            for i in (int(event.a),int(event.b)):
                if i not in first:
                    first[i] = event.time
                elif event.time>=actual.get(i,2.):
                    earlier = True
        if earlier or any(actual.get(i,2.)>times.get(i,2.) for i in active):
            # A crossing caused by a contact cannot cancel that same contact.
            for i in first.keys() & actual.keys():
                actual[i] = max(actual[i],first[i]+1.e-9)
            self.solve_contacts(g,actual)

    def solve_contacts(self, g, times):
        memmove(self.inputs,self.start_inputs,sizeof(self.inputs))
        memmove(self.bodies,self.start_bodies,sizeof(self.bodies))
        for i,t in times.items():
            self.inputs[i].until = t
        self.hits = native.library().grip20_pairs(self.rows,len(self.rows),g.ds,byref(self.rules),self.machines,
                                                  self.inputs,self.bodies,self.outputs,len(g.cars),self.impacts)
        if self.hits<0:
            raise ArithmeticError(f"Grip-20 non-finite collision on turn {g.turn}, seat {-self.hits-1}")

    def publish(self, g, i, c, trace, dt):
        from physics import TyreWork
        a, b, y = self.inputs[i], self.bodies[i], self.outputs[i]
        if a.pit_side:
            pit_times(g, i, c, a, y)
        reasons = trace["reasons"]
        if y.off:
            reasons.add("off")
        # A separation can push a car out and back within one game tick.
        if y.outside or (g.geometric_progress and self.hits and
                any(abs(left)-.5*c["width"]>g.half_width(s) for s,left,_ in y.path)):
            reasons.add("track_limits")
            self.departures[i] = departure(g,c["width"],a.s,a.left,y.path)
            if self.free_outside is None or i in self.free_outside:
                trace["outside_free"] = True
        if y.impact>=0.:
            reasons.update(("wall","edge"))
            trace["impact_mps"] = y.impact
        if y.kerb:
            trace["kerb"] = True
        if y.shifted:
            trace["shift"] = True
        if y.slide>.08:
            reasons.update(("slip","grip"))
        if a.pedal<0. and c["v"]:
            reasons.add("driver")
        if "wall_slip" in c:
            c["wall_slip"] = max(0.,c["wall_slip"]-dt/3)
        if g.multi:
            trace.update(controller="DRIVER", target_left=b.left)
        mass = self.machines[i].mass
        trace.update(throttle=round(y.throttle,4), brake=round(y.pressure,4),
                     brake_n=round(y.brake*mass), motor_kw=round(y.motor,3), drag_n=round(y.drag,2),
                     draft=round(a.draft,5), relief=round(a.relief,5), resist=round(y.resistance,4),
                     scrub=round(y.scrub,4))
        if y.bottom:
            trace["floor_n"] = round(y.bottom,2)
        if self.refined and a.draft:
            trace["dirty_air"] = [round(x,4) for x in (a.dirty_l,a.dirty_r,a.dirty_rear)]
        if y.lifted:
            trace["unloaded_samples"] = int(y.lifted)
        # Replace all lists. Previous frames and observations never alias a live native buffer.
        c.update(wheel_load=wheel_values(y.load,2), wheel_grip=wheel_values(y.limit,2),
                 stroke_mm=[round(v*1000,3) for v in y.travel[:]],
                 slip_ratio=wheel_values(y.ratio,5), slip_angle=wheel_values(y.alpha,5),
                 wheel_speed=[round(w.omega,3) for w in b.wheel],
                 vertical_v=y.vertical, heave=y.heave, pitch=y.pitch, roll=y.roll,
                 steer=b.steer, yaw=b.yaw, yaw_rate=b.rate, lateral_v=b.side,
                 fy_front=y.fy_front if g.endpoint_forces else y.mean_fy_front,
                 fy_rear=y.fy_rear if g.endpoint_forces else y.mean_fy_rear,
                 ay=y.mean_fy_front+y.mean_fy_rear,
                 line_target=b.left, aero_front=y.front, aero_rear=y.rear,
                 gear=int(a.gear), shift_ms=int(a.shift), hold_ms=int(a.hold), shift_from_rpm=int(a.from_rpm),
                 energy_kj=a.energy, regen_kw=y.regen/dt, deployment_kw=y.electric/dt,
                 overtake=bool(y.electric and a.attack))
        if "allowance_kj" in c:
            c["allowance_kj"] = a.allowance
        if "recharge_left_kj" in c:
            c["recharge_left_kj"] = a.recharge
        if g.machines:
            m = g.machines[i]
            c.update(power_kw=y.power, derate=a.derate,
                     temperature=m.heat(a.speed*(1.-.32*a.draft), c["temperature"], y.heat, dt))
        c["boost"] = round(a.energy/((g.machines[i].draw if g.machines else 100.)*dt),5)
        fl, fr, rl, rr = y.slip
        slip = max(fl,fr), max(rl,rr)
        c["slip_front"], c["slip_rear"] = slip
        c["slip"] = max(*slip,c.get("wall_slip",0.))
        path = Motion(b.speed,b.left,b.s-a.s,bool(y.slide>.08 or y.off and b.speed),int(y.electric>0.))
        thermal = (tuple(y.exchange),tuple(y.wear)) if self.refined else None
        transfer = tuple(y.disc_transfer) if self.rules.coupled else None
        work = TyreWork(tuple(y.mean_load),slip,y.lateral,y.brake,y.drive,tuple(y.work),thermal,transfer)
        return path, work

    def fragment(self, g, i, part, point, time):
        if part<0 or part in self.fragments[i] or self.bodies[i].damage[part]<1.:
            return
        from .contacts3d import label
        k = min(3,int(time*4))
        path = self.outputs[i].path3d[k]
        # Store release data once. Debris is visual only, outside the judge's contact set.
        self.fragments[i][part] = dict(part=label(part), turn=round(g.turn+time,5),
                                      p=wheel_values(point), v=wheel_values(path.v),
                                      ground=round(path.p[2]-self.machines[i].height,4))

    def impacts_done(self, g, i, c, trace):
        y = self.outputs[i]
        if y.impact>=0.:
            from .contacts3d import describe
            describe(trace,y.wall_time,y.impact,y.wall_impulse,int(y.wall_part))
            if g.coupled and len(trace["impacts"])>1:
                trace["impacts"].sort(key=lambda hit:hit["at"])
        if y.damage:
            c["aero_damage"] = min(1.,c["aero_damage"]+y.damage)
            for part,when in enumerate(y.detached):
                if when:
                    self.fragment(g,i,part,y.released[part],when)
        if y.terminal:
            trace["reasons"].add("wheel_loss")

    def fit(self, i):
        for w in self.bodies[i].wheel:
            w.flat = w.flat_x = w.flat_y = w.flat_x2 = w.flat_y2 = w.grain = w.blister = 0.

    def sensors(self, i):
        wheels = self.bodies[i].wheel
        y = self.outputs[i]
        a = self.inputs[i]
        return dict(brake_temp=[round(w.disc,1) for w in wheels],
                    **(dict(wheel_water=wheel_values(y.water,5),aquaplane=wheel_values(y.aquaplane,5))
                       if self.rules.cells_per_m else {}),
                    part_damage=[1. if v>=1. else min(.99999,round(v,5)) for v in self.bodies[i].damage],
                    dirty_air=[round(x,4) for x in (a.dirty_l,a.dirty_r,a.dirty_rear)],
                    flat_spot=[round(w.flat,5) for w in wheels],
                    graining=[round(w.grain,5) for w in wheels],
                    blistering=[round(w.blister,5) for w in wheels],
                    wheel_steer=wheel_values(y.toe,5), camber=wheel_values(y.camber,5))

    def frame(self, i, turn=0):
        """Wheel pose for playback only. No native state is sent to another driver."""
        b, y = self.bodies[i], self.outputs[i]
        pose = dict(wheel_angle=[round(w.angle,5) for w in b.wheel],
                    wheel_z=wheel_values(y.hub,5) if b.ready else [0.]*4)
        if self.refined:
            pose.update(self.sensors(i), wheel_dx=wheel_values(y.dx,5), wheel_dy=wheel_values(y.dy,5))
            if self.fragments[i]:
                releases = [dict(f,p=f["p"][:],v=f["v"][:],age=round((turn-f["turn"])*.1,6))
                            for f in self.fragments[i].values()
                            if 0<=turn-f["turn"]<35]
                if releases:
                    pose["fragments"] = releases
        return pose

    def handoff(self, i, c, travel=0.):
        """Invalidate the race trajectory when the isolated lane controller takes over."""
        b = self.bodies[i]
        b.ready = 0.
        if self.refined:
            b.samples = 0.
            a = self.inputs[i]
            a.dirty_l = a.dirty_r = a.dirty_rear = 0.
            for w in b.wheel:
                w.disc -= .1*(.004+.00035*c["v"]+.004*(w.disc/800.)**2)*(w.disc-24.)
            y = self.outputs[i]
            for values in (y.toe,y.camber,y.dx,y.dy,y.water,y.aquaplane):
                values[:] = (0.,)*4
        if travel:
            for w in b.wheel:
                w.angle += travel/.33
        c.update(vertical_v=0., wheel_speed=[round(c["v"]/.33,3)]*4, slip_ratio=[0.]*4, slip_angle=[0.]*4)
