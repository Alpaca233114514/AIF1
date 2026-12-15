"""Grip-15 sequential automatic transmission, one update per physics substep."""

# 各挡达到升挡转速时的车速，含终传比。 Road speeds at shift RPM include final drive.
SPEEDS = tuple(kmh/3.6 for kmh in (105,142,177,211,242,274,305,355))
SHIFT_RPM = 12000
IDLE = 3800


def publish(car):
    if car["v"] < 2:
        car.update(gear=1, shift_ms=0, hold_ms=0)
    car["rpm"] = max(IDLE, round(SHIFT_RPM*car["v"]/SPEEDS[car["gear"]-1]))


def advance(car, speed, milliseconds):
    gear = car["gear"]
    if speed < 2:
        car.update(gear=1, shift_ms=0, hold_ms=0)
        gear = 1
    elif not car["hold_ms"]:
        if gear < 8 and speed >= SPEEDS[gear-1]:
            gear += 1
        elif gear > 1 and speed < .91*SPEEDS[gear-2]:
            gear -= 1
        if gear != car["gear"]:
            car.update(gear=gear, shift_ms=100, hold_ms=200)

    # 低速离合滑摩，接合后按转速限制功率。 Clutch slips at launch, then power follows RPM.
    fraction = speed/SPEEDS[gear-1]
    power = min(1., .72+.32*fraction, max(0., 1.-5*max(0., fraction-1.)))
    coupling = .30 if car["shift_ms"] else 1.
    car["shift_ms"] = max(0, car["shift_ms"]-milliseconds)
    car["hold_ms"] = max(0, car["hold_ms"]-milliseconds)
    return power, coupling
