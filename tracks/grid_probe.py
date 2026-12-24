"""Offline matched Free drivers. No changes to stewards or physics."""
from concurrent.futures import ProcessPoolExecutor
from direct import DirectQ, DirectRace
from drivers.free import Driver
from workshop import PRESETS


def trial(case):
    track, gap, seat = case
    n = 8 if seat is None and gap > 0 else 2
    options = dict(stage="Q", legacy_release=True) if gap > 0 else dict(mode="short", allowance=[12800.]*n)
    game = (DirectQ if gap > 0 else DirectRace)(
        n, 0, [PRESETS[0]]*n, track=track, physics="grip-20", **options)
    game.sample_stride = 0
    bots = [Driver(game.observe(i), pace=1.025 if i == seat else 1., plan=(1 if i == -gap else 2, (5, 3))) for i in range(n)]
    while not game.done:
        actions = {}
        for i, bot in enumerate(bots):
            if game.driver_active(i):
                cmd = bot.command(game.observe(i))
                if game.turn < gap*i:
                    cmd = "D 0 0 0 0 0"
                actions[i] = game.decode(i, cmd)
        game.step(actions)
    result = game.result()
    stats = result["stats"]
    if gap > 0:
        q = stats["qualifying"]
        return track, gap, seat, q["best_ms"], len(q["shadow"])
    return track, gap, [s[0]["compound"] for s in stats["stints"]], result["score"].index(max(result["score"])), [
        (c["completed"], c["stops"], c["adjusted_time"], c["reason"]) for c in stats["cars"]]


if __name__ == "__main__":
    with ProcessPoolExecutor(5) as pool:
        tracks = ("monza", "suzuka", "barcelona", "spa", "shanghai", "miami")
        cases = [(t, g, seat) for t in tracks for g in (20, 60, 100) for seat in (0, 1)]
        cases += [(t, g, None) for g in (20, 60, 0, -1) for t in tracks]
        for row in pool.map(trial, cases):
            print(*row, flush=True)
