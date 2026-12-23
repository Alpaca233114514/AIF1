"""Sequential automatic transmission, one update per physics substep."""

# 各挡达到升挡转速时的车速，含终传比。 Road speeds at shift RPM include final drive.
SPEEDS = tuple(kmh/3.6 for kmh in (105,142,177,211,242,274,305,355))
SHIFT_RPM = 12000
IDLE = 3800
SHIFT_MS = 175


def shaft_rpm(car, speed, remaining):
    target = max(IDLE, SHIFT_RPM*speed/SPEEDS[car["gear"]-1])
    if not remaining:
        return target
    # 离合器同步转速，降挡时自动补油。 Match shaft speed through clutch slip, including downshift blips.
    t = remaining/SHIFT_MS
    return target+(car["shift_from_rpm"]-target)*t*t*(3-2*t)


def publish(car):
    if car.get("gear")==-1:
        car.update(rpm=round(max(IDLE,SHIFT_RPM*min(car["v"]/4.,1.))),shift_ms=0,hold_ms=0,shift_from_rpm=0)
        return
    if car["v"] < 2:
        car.update(gear=1, shift_ms=0, hold_ms=0)
    if "shift_from_rpm" in car:
        if not car["shift_ms"]:
            car["shift_from_rpm"] = 0
        car["rpm"] = round(shaft_rpm(car,car["v"],car["shift_ms"]))
    else:
        car["rpm"] = max(IDLE, round(SHIFT_RPM*car["v"]/SPEEDS[car["gear"]-1]))


def advance(car, speed, milliseconds, braking=False):
    smooth = "shift_from_rpm" in car
    gear = car["gear"]
    if speed < 2:
        car.update(gear=1, shift_ms=0, hold_ms=0)
        gear = 1
    elif not car["hold_ms"]:
        down = (.74 if braking else .80) if smooth else .91
        if gear < 8 and speed >= SPEEDS[gear-1] and not (smooth and braking):
            gear += 1
        elif gear > 1 and speed < down*SPEEDS[gear-2]:
            gear -= 1
        if gear != car["gear"]:
            if smooth:
                car["shift_from_rpm"] = round(shaft_rpm(car,speed,0))
            car.update(gear=gear, shift_ms=SHIFT_MS if smooth else 100, hold_ms=200)

    # 低速离合滑摩，接合后按转速限制功率。 Clutch slips at launch, then power follows RPM.
    coupling = 1.
    if smooth:
        remaining = max(0.,car["shift_ms"]-.5*milliseconds) if car["shift_ms"] else 0.
        fraction = shaft_rpm(car,speed,remaining)/SHIFT_RPM
        # 子步中点采样，先卸载再逐渐接合。 Sample clutch unloading and re-engagement at mid-step.
        if remaining:
            phase = (SHIFT_MS-remaining)/SHIFT_MS
            t = min(phase/.35,(1-phase)/.65)
            coupling = 1-.8*t*t*(3-2*t)
    else:
        fraction = speed/SPEEDS[gear-1]
        if car["shift_ms"]:
            coupling = .30
    power = min(1., .72+.32*fraction, max(0., 1.-5*max(0., fraction-1.)))
    if car["shift_ms"]:
        car["shift_ms"] = max(0, car["shift_ms"]-milliseconds)
    if car["hold_ms"]:
        car["hold_ms"] = max(0, car["hold_ms"]-milliseconds)
    return power, coupling
