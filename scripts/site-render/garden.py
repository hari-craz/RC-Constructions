"""What grows around the house and lights it from outside, and the trees far behind it."""

import math

from mathutils import Vector

import plants
from building import BALCONY_BAYS, BAYS, ENTRANCE_BAY, SLABS, WARM
from kit import Batch, lamp, mx, place, ray_x

GROUND = 0.13  # top of the paving
BACK, FRONT = -2.4, -6.3  # the lawns lie between the house and the pavement
LAWNS = ((-12.5, -1.4), (4.0, 11.4))  # either side of the path to the door


def seen(vx, y):
    """The x at depth y that lines up with the drawing's vx."""
    return ray_x(mx(vx), y)


def backdrop(m):
    """The neighbourhood's trees, 30 m behind the front of the house."""
    for seed, x in ((1, -5.0), (2, 24.5), (3, 54.0)):
        place(plants.treeline(m, seed, 30.0), x, 28.0, group="Background")


def lawns(m):
    edge = Batch("Lawn edging", m["stone"], "lawn", group="Garden")
    for seed, (x0, x1) in enumerate(LAWNS):
        n = max(1, round((x1 - x0) / 5.5))
        w = (x1 - x0) / n
        for i in range(n):
            patch = plants.lawn(m, 10 * seed + i, w + 0.12, BACK - FRONT)
            place(patch, x0 + w * (i + 0.5), (BACK + FRONT) / 2, GROUND + 0.02, born="lawn", group="Garden")
        for a, b, c, d in (
            (x0 - 0.1, x1 + 0.1, FRONT - 0.1, FRONT), (x0 - 0.1, x1 + 0.1, BACK, BACK + 0.1),
            (x0 - 0.1, x0, FRONT, BACK), (x1, x1 + 0.1, FRONT, BACK),
        ):
            edge.box(a, b, c, d, 0, GROUND + 0.07)
    edge.build(0.008)


def planting(m):
    """Hedges under the windows, pots at the door, creepers over the balcony edges."""
    bed = Batch("Planting beds", m["stone"], "planting", group="Garden")
    seed = 0
    for x0, x1 in ((-10.9, -1.9), (4.7, 7.9)):
        bed.box(x0 - 0.2, x1 + 0.2, -1.62, -0.62, 0, GROUND + 0.12)
        n = round((x1 - x0) / 3)
        w = (x1 - x0) / n
        for i in range(n):
            seed += 1
            hedge = plants.hedge(m, seed, w + 0.1, 0.62, 0.62)
            place(hedge, x0 + w * (i + 0.5), -1.12, GROUND + 0.1, born="planting", group="Garden")
    bed.build(0.01)
    x0, x1 = BAYS[ENTRANCE_BAY]
    for i, x in enumerate((x0 - 0.35, x1 + 0.35)):
        place(plants.potted(m, 20 + i, 0), x, -1.75, GROUND, turn=2.1 * i, born="planting", group="Garden")
    for i, (x, y) in enumerate(((8.7, -1.2), (9.7, -1.0), (10.6, -1.35))):
        place(plants.shrub(m, 30 + i, 0.75 + 0.12 * i), x, y, GROUND, turn=i, born="planting", group="Garden")
    for s in range(1, 4):
        for b in BALCONY_BAYS:
            a, c = BAYS[b]
            for i, share in enumerate((0.24, 0.74) if (s + b) % 2 else (0.5,)):
                creeper = plants.potted(m, 40 + 3 * s + b + i, 2)
                place(creeper, a + (c - a) * share, 0.24, SLABS[s] + 0.09, born="planting", group="Garden")
            place(plants.potted(m, 60 + s, 1), c - 0.45, 1.0, SLABS[s], scale=0.85, born="planting", group="Garden")


# x in the drawing, distance behind the front, what stands there
PALMS = ((66, -5.0, 11.8, 1), (1032, 9.0, 14.5, 2), (1092, 15.0, 13.0, 3))
TREES = ((1062, 3.4, 7.4, 3.3, 1), (222, -4.7, 4.0, 1.5, 2))


def trees(m):
    for vx, y, height, seed in PALMS:
        place(plants.palm(m, seed, height), seen(vx, y), y, turn=seed * 1.7, born="trees", group="Garden")
    for vx, y, height, spread, seed in TREES:
        place(plants.tree(m, seed, height, spread), seen(vx, y), y, turn=seed * 0.9, born="trees", group="Garden")


def lamps(m):
    """Low path lights, uplights at the foot of the trees, and a street lamp beyond either edge."""
    post = Batch("Path lights", m["black"], "lamps", group="Garden", smooth=True)
    glow = Batch("Path light heads", m["light"], "lamps", group="Garden", smooth=True)
    down = Vector((0, 0, -1))
    spots = [(x, FRONT - 0.35) for x in (-12.0, -8.4, -4.8, -1.0, 3.6, 7.2, 10.8)] + [(-1.0, BACK), (3.6, BACK)]
    for i, (x, y) in enumerate(spots):
        post.tube((x, y, 0), (x, y, 0.62), 0.055, 14)
        glow.tube((x, y, 0.62), (x, y, 0.72), 0.05, 14)
        post.tube((x, y, 0.72), (x, y, 0.76), 0.075, 14)
        lamp(f"path light {i}", "POINT", 70, WARM, down, born="lamps", at=(x, y, 0.95), shadow_soft_size=0.08)
    for i, (vx, y, height) in enumerate([p[:3] for p in PALMS[:2]] + [t[:3] for t in TREES]):
        x = seen(vx, y)
        base = Vector((x + 0.6, y - 1.5, 0.25))
        aim = Vector((x, y, height * 0.8)) - base
        lamp(f"tree light {i}", "SPOT", 85 * height, WARM, aim, born="lamps", at=base, shadow_soft_size=0.05,
             spot_size=math.radians(58), spot_blend=0.8)
    pole = Batch("Street lamps", m["steel"], "lamps", group="Garden", smooth=True)
    head = Batch("Street lamp heads", m["light"], "lamps", group="Garden")
    for vx in (-70, 1170):
        x, y = seen(vx, -7.0), -7.0
        pole.tube((x, y, 0), (x, y, 6.6), 0.07, 14, r2=0.045)
        pole.tube((x, y, 6.6), (x, y - 1.7, 6.95), 0.04, 12)
        head.box(x - 0.1, x + 0.1, y - 2.1, y - 1.6, 6.9, 6.93)
        lamp(f"street lamp {vx}", "SPOT", 1500, WARM, Vector((0.25 if vx < 0 else -0.25, 0, -1)), born="lamps",
             at=(x, y - 1.85, 6.86), shadow_soft_size=0.12, spot_size=math.radians(150), spot_blend=0.9)
    for batch in (post, glow, pole, head):
        batch.build()


def build(m):
    backdrop(m)
    lawns(m)
    planting(m)
    trees(m)
    lamps(m)
