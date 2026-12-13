"""Guided single-track model. Forces are per unit vehicle mass, in m/s²."""
from math import asin, atan, sin, sqrt, tanh

WHEELBASE = 3.4
FRONT = .48
A, B = WHEELBASE*(1-FRONT), WHEELBASE*FRONT
INERTIA = 1.48**2  # 单位质量横摆惯量 / yaw inertia per kg


def clamp(x, lo, hi):
    return max(lo, min(hi, x))


def reset_turn(c):
    c.pop("line_target",None)
    c.update(yaw=0., yaw_rate=0., steer=0., fy_front=0., fy_rear=0.,
             aero_front=0., aero_rear=0.)


def tyres(c, v, beta, front, rear, h):
    # 隐式联立侧偏、横摆与轮胎松弛，避免低速数值振荡。
    # Solve end-step slip and yaw together with first-order tyre relaxation.
    relax = v*h/(1.45+v*h)
    cf, cr = relax*front*15., relax*rear*15.
    r = c["yaw_rate"]
    f, b = h-A/v, h+B/v
    x = (1-relax)*c["fy_front"] + cf*(c["steer"]-beta+f*r)
    y = (1-relax)*c["fy_rear"] + cr*(-beta+b*r)
    ff = 1+cf*h*(1/v-f*A/INERTIA)
    fr = cf*h*(1/v+f*B/INERTIA)
    rf = cr*h*(1/v-b*A/INERTIA)
    rr = 1+cr*h*(1/v+b*B/INERTIA)
    fa = (x*rr-y*fr)/(ff*rr-fr*rf)
    # 一轴饱和后重求另一轴。 Re-solve the free axle after saturation.
    fa = clamp(fa,-front,front)
    ra = clamp((y-rf*fa)/rr,-rear,rear)
    fa = clamp((x-fr*ra)/ff,-front,front)
    return fa, ra


def turn(c, v, side, error, curvature, ahead, front, rear, h):
    if v < .1:
        c.update(yaw=0.,yaw_rate=0.,steer=0.,fy_front=0.,fy_rear=0.)
        return 0., 0., 1., 1., 0.
    speed = max(6.,v)
    course = asin(clamp(side/v,-1.,1.))
    beta = course-c["yaw"]
    # 跟踪目标走线，前馈补偿转向建立时间。 Preview curvature during turn-in.
    limit = min(front/FRONT, rear/(1-FRONT))
    response = min(.24*v, 6.1-.014*v)
    effect = c["fy_front"]+c["fy_rear"]-v*v*curvature
    predicted = side+.095*effect
    cap = min(.95*limit, 21.)
    # 小幅输入减小反馈增益，避免持续打舵时左右振荡。 Reduce hunting near the requested line.
    dynamic = "wheel_load" in c
    gain = 5.+2.*clamp(abs(error)-1.5,0.,1.) if dynamic else 8.
    request = cap*tanh((clamp(error*2.7,-response,response)-predicted)*gain/cap)
    demand = clamp(v*v*ahead+request,-limit,limit)
    rate = demand/speed
    wheel = atan(WHEELBASE*rate/speed) + demand*(FRONT/front-(1-FRONT)/rear)/15
    target_beta = B*rate/speed-demand*(1-FRONT)/rear/15
    if dynamic:
        slip_error = beta-target_beta
        recovery = clamp((abs(slip_error)-.025)*14.,0.,1.)
        wheel += (.065+.08*recovery)*(rate-c["yaw_rate"])+(.24+.76*recovery)*slip_error
    else:
        wheel += .105*(rate-c["yaw_rate"])+.46*(beta-target_beta)
    angle = clamp(wheel,-.55,.55)
    c["steer"] += clamp((angle-c["steer"])*h/(.034+h),-1.7*h,1.7*h)
    fa, ra = tyres(c,speed,beta,front,rear,h)
    r = c["yaw_rate"]+h*(A*fa-B*ra)/INERTIA
    if v < speed:
        # 低速时平滑过渡到滚动约束。 Blend to rolling kinematics near rest.
        r *= v/speed
        fa *= v/speed
        ra *= v/speed
    c.update(yaw_rate=r, fy_front=fa, fy_rear=ra)
    road = sqrt(max(0.,v*v-side*side))*curvature
    c["yaw"] += (r-road)*h
    course = clamp(course+h*((fa+ra)/v-road),-1.5,1.5)
    sf = sqrt(max(0.,1-(fa/front)**2))
    sr = sqrt(max(0.,1-(ra/rear)**2))
    # 侧偏摩擦耗功。 Dissipate slip work at each contact patch.
    loss = max(0.,fa*(c["steer"]-beta-A*r/speed)+ra*(-beta+B*r/speed))
    return v*sin(course),fa+ra,sf,sr,loss
