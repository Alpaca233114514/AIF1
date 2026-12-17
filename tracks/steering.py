"""Guided single-track model. Forces are per unit vehicle mass, in m/s²."""
from math import asin, atan, hypot, sin, sqrt, tanh

WHEELBASE = 3.4
FRONT = .48


class Geometry:
    def __init__(self, front=FRONT):
        self.front = front
        self.a = WHEELBASE*(1-front)
        self.b = WHEELBASE*front


STANDARD = Geometry()
A, B = STANDARD.a, STANDARD.b
INERTIA = 1.48**2  # 单位质量横摆惯量 / yaw inertia per kg
LONGITUDINAL_WEIGHT = .35  # 循迹辅助优先转向。 Guided steering retains lateral priority.


def clamp(x, lo, hi):
    # 保持与 max(lo, min(hi, x)) 相同的相等边界。 Match the original tie order, including signed zero.
    bounded = x if x < hi else hi
    return bounded if bounded > lo else lo


def reset_turn(c):
    c.pop("line_target",None)
    if "slip_front" in c:
        c.update(slip_front=0.,slip_rear=0.)
    c.update(yaw=0., yaw_rate=0., steer=0., fy_front=0., fy_rear=0.,
             aero_front=0., aero_rear=0.)


def tyres(c, v, beta, front, rear, h, longitudinal=0., geometry=STANDARD):
    a, b = geometry.a, geometry.b
    # 隐式联立侧偏、横摆与轮胎松弛，避免低速数值振荡。
    # Solve end-step slip and yaw together with first-order tyre relaxation.
    relax = v*h/(1.45+v*h)
    cf, cr = relax*front*15., relax*rear*15.
    r = c["yaw_rate"]
    f, g = h-a/v, h+b/v
    x = (1-relax)*c["fy_front"] + cf*(c["steer"]-beta+f*r)
    y = (1-relax)*c["fy_rear"] + cr*(-beta+g*r)
    ff = 1+cf*h*(1/v-f*a/INERTIA)
    fr = cf*h*(1/v+f*b/INERTIA)
    rf = cr*h*(1/v-g*a/INERTIA)
    rr = 1+cr*h*(1/v+g*b/INERTIA)
    # 保留制动和驱动的摩擦余量，不重复缩放已松弛的力。 Bound the solve, not the stored tyre force.
    brake = LONGITUDINAL_WEIGHT*max(0.,-longitudinal)/(front+rear)
    drive = LONGITUDINAL_WEIGHT*max(0.,longitudinal)/rear
    front /= hypot(1.,brake)
    rear /= hypot(1.,brake+drive)
    fa = (x*rr-y*fr)/(ff*rr-fr*rf)
    # 一轴饱和后重求另一轴。 Re-solve the free axle after saturation.
    fa = clamp(fa,-front,front)
    ra = clamp((y-rf*fa)/rr,-rear,rear)
    fa = clamp((x-fr*ra)/ff,-front,front)
    return fa, ra, abs(fa)>=front, abs(ra)>=rear


def turn(c, v, side, error, curvature, ahead, front, rear, h, *, combined=False, longitudinal=0., guidance=None, geometry=STANDARD, limit_gain=False, direct_steer=None):
    share, a, b = geometry.front, geometry.a, geometry.b
    if v < .1:
        c.update(yaw=0.,yaw_rate=0.,steer=0.,fy_front=0.,fy_rear=0.)
        if combined:
            c.update(slip_front=0.,slip_rear=0.)
        return 0., 0., 1., 1., 0.
    # 只对控制器增益限幅，隐式轮胎解使用实际速度。 Regularize controller gains, not wheel motion.
    speed = max(2. if combined else 6.,v)
    course = asin(clamp(side/v,-1.,1.))
    beta = course-c["yaw"]
    if direct_steer is not None:
        wheel = direct_steer
    else:
        # 跟踪目标走线，前馈补偿转向建立时间。 Preview curvature during turn-in.
        limit = min(front/share, rear/(1-share))
        response = min(.24*v, 6.1-.014*v)
        effect = c["fy_front"]+c["fy_rear"]-v*v*curvature
        predicted = side+.095*effect
        cap = min(.95*limit, 21.)
        # 小幅输入减小反馈增益，避免持续打舵时左右振荡。 Reduce hunting near the requested line.
        dynamic = "wheel_load" in c
        span = clamp(response/2.7-1.5,.3,1.) if limit_gain else 1.
        gain = 5.+2.*clamp((abs(error)-1.5)/span,0.,1.) if dynamic else 8.
        desired = clamp(error*2.7,-response,response)
        if guidance is not None:
            # 引导只给出参考横向速度和加速度，轮胎仍限制实际转向。 Feed forward the path, never the pose.
            velocity,acceleration = guidance
            desired = clamp(velocity+2.7*error,-.65*v,.65*v)+acceleration/gain
        request = cap*tanh((desired-predicted)*gain/cap)
        demand = clamp(v*v*ahead+request,-limit,limit)
        rate = demand/speed
        wheel = atan(WHEELBASE*rate/speed) + demand*(share/front-(1-share)/rear)/15
        target_beta = b*rate/speed-demand*(1-share)/rear/15
        if dynamic:
            slip_error = beta-target_beta
            recovery = clamp((abs(slip_error)-.025)*14.,0.,1.)
            wheel += (.065+.08*recovery)*(rate-c["yaw_rate"])+(.24+.76*recovery)*slip_error
        else:
            wheel += .105*(rate-c["yaw_rate"])+.46*(beta-target_beta)
    angle = clamp(wheel,-.55,.55)
    c["steer"] += clamp((angle-c["steer"])*h/(.034+h),-1.7*h,1.7*h)
    rolling = v if combined else speed
    fa, ra, full_f, full_r = tyres(c,rolling,beta,front,rear,h,longitudinal,geometry)
    r = c["yaw_rate"]+h*(a*fa-b*ra)/INERTIA
    if not combined and v < speed:
        r *= v/speed
        fa *= v/speed
        ra *= v/speed
    c.update(yaw_rate=r, fy_front=fa, fy_rear=ra)
    if combined:
        # 按隐式步末侧偏判断饱和，不按赛道中心线判断。 Test saturated slip at the implicit endpoint.
        beta_end = beta+h*((fa+ra)/rolling-r)
        slip_f = c["steer"]-beta_end-a*r/rolling
        slip_r = -beta_end+b*r/rolling
        c["slip_front"] = clamp(15*abs(slip_f)-1,0.,1.) if full_f else 0.
        c["slip_rear"] = clamp(15*abs(slip_r)-1,0.,1.) if full_r else 0.
    road = sqrt(max(0.,v*v-side*side))*curvature
    c["yaw"] += (r-road)*h
    course = clamp(course+h*((fa+ra)/v-road),-1.5,1.5)
    sf = sqrt(max(0.,1-(fa/front)**2))
    sr = sqrt(max(0.,1-(ra/rear)**2))
    # 侧偏摩擦耗功。 Dissipate slip work at each contact patch.
    loss = max(0.,fa*(c["steer"]-beta-a*r/rolling)+ra*(-beta+b*r/rolling))
    if combined:
        loss = max(0.,fa*slip_f)+max(0.,ra*slip_r)
    return v*sin(course),fa+ra,sf,sr,loss
