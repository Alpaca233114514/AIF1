"""Four sprung corners. Wheel order FL, FR, RL, RR. SI except exported stroke."""
from math import sqrt
from steering import STANDARD, WHEELBASE

TRACK = 1.62
CG = .29


class Suspension:
    def __init__(self, car, machine=None):
        self.mass = machine.mass if machine else 800.
        setup = machine.design["suspension"] if machine else {}
        self.geometry = machine.geometry if machine else STANDARD
        front = self.geometry.front
        self.height = machine.cg_height if machine else CG
        self.pitch_height = self.height
        self.k = 3000.*setup.get("stiffness",65.)
        damping = setup.get("damping",.6)
        self.sprung = [self.mass*f*.5 for f in (front,front,1-front,1-front)]
        self.d = [2*damping*sqrt(self.k*m) for m in self.sprung]
        self.reset(car)

    def reset(self,c):
        self.z = [0.]*4
        self.dz = [0.]*4
        self.drive = 0.
        c.update(wheel_load=[round(9.81*m,2) for m in self.sprung],
                 stroke_mm=[0.]*4,wheel_grip=[0.]*4)

    def step(self,c,h,mu,grip,road):
        # 接地点纵向力产生俯仰力矩，左右转移由各轴侧向力决定。
        # Contact forces pitch the body and roll each axle toward the outside.
        mh = self.mass*self.height
        pitch = self.drive*self.mass*self.pitch_height/WHEELBASE
        roll_f = c["fy_front"]*mh/TRACK
        roll_r = c["fy_rear"]*mh/TRACK
        front = (c["aero_front"]-pitch)*.5
        rear = (c["aero_rear"]+pitch)*.5
        targets = (front-roll_f,front+roll_f,rear-roll_r,rear+roll_r)
        loads = []
        for j,m in enumerate(self.sprung):
            # 隐式弹簧阻尼积分，单轮路肩输入独立。 Implicit spring/damper, one road input per corner.
            k,d = self.k,self.d[j]
            v = (m*self.dz[j]+h*(targets[j]-k*(self.z[j]+road[j])))/(m+h*(d+h*k))
            self.dz[j] = v
            self.z[j] += h*v
            loads.append(max(0.,9.81*m+k*(self.z[j]+road[j])+d*v))
        total = 9.81*self.mass+c["aero_front"]+c["aero_rear"]
        # 不模拟整车离地，保持总法向力守恒。 Constrain heave to conserve total normal load.
        scale = total/sum(loads)
        limits = []
        for j in range(4):
            loads[j] *= scale
            sensitivity = 1-.105*(loads[j]*4/total-1)
            limits.append(mu*grip[j]*loads[j]*sensitivity)
        self.loads = loads
        self.limits = limits
        self.road = road
        return (limits[0]+limits[1])/self.mass,(limits[2]+limits[3])/self.mass

    def publish(self,c):
        c.update(wheel_load=[round(x,2) for x in self.loads],
                 stroke_mm=[round(1000*(x+y),3) for x,y in zip(self.z,self.road)],
                 wheel_grip=[round(x,2) for x in self.limits])


def road_height(game,s,left,geometry=STANDARD):
    # 前后轮沿各自里程采样路肩。 Sample the kerb separately under each contact patch.
    heights = []
    wheels = (left+TRACK*.5,left-TRACK*.5)
    outside = max(abs(wheels[0]),abs(wheels[1]))
    for axle in (s+geometry.a,s-geometry.b):
        p = game.index(axle)
        edge = game.rows[p][7]
        if outside <= edge:
            heights.extend((0.,0.))
            continue
        width = game.bounds[p]-edge+1.1
        for x in wheels:
            t = (abs(x)-edge)/width if width>.01 else 0.
            heights.append(.024*t*(1-t) if 0<t<1 else 0.)
    return heights
