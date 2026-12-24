"""The compact crossover on the street in front of the building.

A car body is one smooth skin cut into panels, so that is how it is modelled:

1. `skin` describes the unbroken body as a function of x, y and z: gently curved slabs (flank,
   bonnet, nose, tail, windscreen, roof) blended into each other.
2. A view (`Side`, `Flank`, `Above`, `Ahead`) turns flat drawing coordinates into points on it.
3. `panel` fills an outline drawn in a view with triangles, lays it on the skin, pulls it back from
   the shut line and rolls its rim inwards. Normals come from the skin, not from the triangles, so
   reflections run across the shut lines without a kink.

Distances are metres and the car heads for +x. One half is drawn, with y counting outwards from the
middle, and mirrored; full-width panels are drawn whole.
"""

import math
import random
from collections import defaultdict
from functools import lru_cache
from types import SimpleNamespace

import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.geometry import delaunay_2d_cdt

from kit import asset
from materials import material

RADIUS = 0.32  # of the tyre
SINK = 0.007  # how far the weight of the car presses the tyres flat
FRONT, REAR = 1.18, -1.32  # the axles
TRACK = 0.755  # from the middle of the car to the middle of a tyre
WHEELS = [(x, y, RADIUS - SINK) for x in (FRONT, REAR) for y in (-TRACK, TRACK)]


# --- The skin --------------------------------------------------------------------------------------


def curve(*points):
    """A smooth function through (x, value) points: a cubic spline, straight beyond its ends."""
    x0, v = np.array(sorted(points), float).T
    gap = np.diff(x0)
    rise = np.diff(v) / gap
    system, right = np.eye(len(x0)), np.zeros(len(x0))
    for i in range(1, len(x0) - 1):
        system[i, i - 1 : i + 2] = gap[i - 1], 2 * (gap[i - 1] + gap[i]), gap[i]
        right[i] = 6 * (rise[i] - rise[i - 1])
    bend = np.linalg.solve(system, right)

    def at(x):
        x = np.asarray(x, float)
        inside = np.clip(x, x0[0], x0[-1])
        i = np.clip(np.searchsorted(x0, inside) - 1, 0, len(gap) - 1)
        t, h = inside - x0[i], gap[i]
        slope = rise[i] - h * (2 * bend[i] + bend[i + 1]) / 6
        twist = (bend[i + 1] - bend[i]) / (6 * h)
        value = v[i] + t * (slope + t * (bend[i] / 2 + t * twist))
        return value + (x - inside) * (slope + t * (bend[i] + 3 * t * twist))

    return at


def smax(a, b, k):
    """The larger of two values, blended over a width k: two slabs meet in a rounded edge."""
    h = np.maximum(k - np.abs(a - b), 0) / k
    return np.maximum(a, b) + h * h * h * k / 6


def ease(x, start, stop):
    t = np.clip((x - start) / (stop - start), 0, 1)
    return t * t * t * (t * (6 * t - 15) + 10)


# The lines a designer would draw, all along x unless noted
WIDTH = curve(
    (-2.05, 0.775), (-1.7, 0.828), (-1.32, 0.850), (-0.8, 0.858), (0, 0.858),
    (0.7, 0.852), (1.18, 0.842), (1.55, 0.815), (1.85, 0.765), (2.05, 0.715),
)  # half the width at the shoulder crease
CREASE = curve((-1.9, 0.925), (-1.3, 0.905), (-0.6, 0.885), (0, 0.870), (0.6, 0.858), (1.2, 0.846), (1.7, 0.83))
FOOT = curve((-1.5, 0.545), (-0.9, 0.50), (-0.3, 0.462), (0.3, 0.44), (0.9, 0.425), (1.5, 0.42))  # low door edge
LEAN = curve((-1.9, 0.30), (-1.2, 0.34), (0, 0.30), (0.8, 0.28), (1.4, 0.42), (1.9, 0.50))  # above the crease
BELT = curve(
    (-1.9, 1.036), (-1.5, 1.033), (-1.0, 1.020), (-0.5, 1.004), (0, 0.988), (0.4, 0.974),
    (0.8, 0.957), (1.0, 0.940), (1.3, 0.900), (1.6, 0.852), (1.85, 0.797), (2.0, 0.755),
)  # foot of the side windows, then the edge of the bonnet
CROWN = curve((-2, 0.045), (0, 0.045), (0.9, 0.040), (1.5, 0.055), (2.0, 0.08))  # how far the middle stands higher
SOFTNESS = curve((-1.9, 0.06), (-1.2, 0.045), (0.6, 0.045), (1.0, 0.08), (1.5, 0.10), (2.0, 0.11))  # edge softness
NOSE = curve((0.15, 0.135), (0.22, 0.075), (0.30, 0.028), (0.40, 0.004), (0.50, 0), (0.60, 0.006), (0.70, 0.024),
             (0.78, 0.050), (0.86, 0.095), (1.0, 0.24))  # setback of the front by height
NOSE_PLAN = curve((0, 0), (0.3, 0.022), (0.5, 0.065), (0.65, 0.12), (0.8, 0.20), (0.9, 0.27))  # and by width
TAIL = curve((0.15, 0.13), (0.25, 0.06), (0.33, 0.022), (0.43, 0.003), (0.53, 0), (0.60, 0.006), (0.66, 0.03),
             (0.71, 0.055), (0.80, 0.062), (0.90, 0.071), (0.98, 0.087), (1.05, 0.11))
TAIL_PLAN = curve((0, 0), (0.3, 0.012), (0.5, 0.038), (0.65, 0.075), (0.8, 0.13), (0.9, 0.18))
GLASS = curve(
    (-1.9, 0.665), (-1.5, 0.735), (-1.1, 0.775), (-0.6, 0.797), (-0.1, 0.800),
    (0.4, 0.792), (0.8, 0.765), (1.1, 0.715),
)  # half the width of the cabin at the belt
ROOF = curve((-1.9, 1.385), (-1.6, 1.440), (-1.2, 1.492), (-0.8, 1.520), (-0.35, 1.527), (0, 1.507),
             (0.35, 1.455), (0.7, 1.365))
SCREEN = curve((0.9, 1.135), (1.0, 0.985), (1.1, 0.832), (1.2, 0.676), (1.3, 0.515), (1.4, 0.345), (1.5, 0.165))  # by z
BACK = curve((1.0, 1.890), (1.1, 1.850), (1.2, 1.803), (1.3, 1.750), (1.4, 1.690), (1.5, 1.625))  # by z


def _flare(x, z):
    """The body swells towards the wheel arches."""
    total = 0
    for axle, amount in ((FRONT, 0.012), (REAR, 0.016)):
        total = total + amount * ease(np.hypot(x - axle, z - RADIUS), 0.66, 0.40)
    return total


def _hull(x, y, z):
    """Everything below the windows."""
    crease, foot = CREASE(x), FOOT(x)
    above, under = z - crease, foot - z
    t = -above / (crease - foot)
    lean = LEAN(x) * above + 0.9 * np.maximum(above, 0) ** 2
    scallop = 0.021 * ease(x, 1.3, 0.5) * ease(x, -1.4, -0.6) * 4 * t * (1 - t)
    rocker = 0.10 * under + 0.75 * np.maximum(under, 0) ** 2
    flank = y - WIDTH(x) + smax(smax(lean, scallop, 0.006), rocker, 0.02) - _flare(x, z)
    nose = x - 2.0 + NOSE(z) + NOSE_PLAN(y)
    tail = -x - 2.0 + TAIL(z) + TAIL_PLAN(y)
    top = (z - BELT(x) - CROWN(x) * (1 - (y / 0.8) ** 2.4)) * 0.97
    return smax(smax(smax(flank, nose, 0.45), tail, 0.34), top, SOFTNESS(x))


def _cabin(x, y, z):
    """The glasshouse."""
    up = z - BELT(x)
    side = (y - GLASS(x) + 0.27 * up + 0.36 * up * up) * 0.92
    screen = (x - SCREEN(z) + 0.13 * (y / 0.65) ** 2) * 0.54
    back = (-x - BACK(z) + 0.10 * (y / 0.6) ** 2) * 0.88
    roof = z - ROOF(x) + 0.05 * (y / 0.6) ** 2.3
    shell = smax(smax(smax(side, screen, 0.07), back, 0.12), roof, 0.08)
    return np.maximum(shell, -0.04 - up)  # its sloping ends must not reach below the belt


def skin(points):
    """The whole body: below zero inside, above zero outside, roughly in metres."""
    x, y, z = points[..., 0], np.abs(points[..., 1]), points[..., 2]
    fillet = 0.015 + 0.12 * ease(x, -1.2, -1.6)
    return -smax(-_hull(x, y, z), -_cabin(x, y, z), fillet)


def _cast(start, heading):
    """Where rays from inside the car leave it."""
    near, far = np.zeros(len(start)), np.full(len(start), 2.6)
    for _ in range(26):
        middle = (near + far) / 2
        inside = skin(start + middle[:, None] * heading) < 0
        near, far = np.where(inside, middle, near), np.where(inside, far, middle)
    return start + far[:, None] * heading


def _slope(points):
    return np.stack([skin(points + step) - skin(points - step) for step in 8e-4 * np.eye(3)], axis=-1) / 1.6e-3


def _normals(points):
    slope = _slope(points)
    return slope / np.linalg.norm(slope, axis=-1, keepdims=True)


# --- Views: flat drawing coordinates and the skin behind them ---------------------------------------


class Side:
    """(x, z), straight from the side."""

    normals = staticmethod(_normals)

    def flat(self, points):
        return points[:, (0, 2)]

    def hit(self, flat):
        start = np.stack([flat[:, 0], 0 * flat[:, 0], flat[:, 1]], 1)
        return _cast(start, np.array([[0, 1.0, 0]]))


class Flank:
    """(distance along the car, height), followed round both ends of the car.

    `tilt` looks down at the flank, which shows the shoulder and the roof edge less foreshortened.
    """

    normals = staticmethod(_normals)
    ENDS, BEND = (-1.45, 1.25), 0.7

    def __init__(self, tilt=0.0):
        self.cos, self.sin = math.cos(math.radians(tilt)), math.sin(math.radians(tilt))

    def flat(self, points):
        x, y, z = points.T
        base = np.clip(x, *self.ENDS)
        angle, reach = np.arctan2(x - base, y), np.hypot(x - base, y)
        return np.stack([base + self.BEND * angle, z * self.cos - reach * self.sin], 1)

    def hit(self, flat):
        base = np.clip(flat[:, 0], *self.ENDS)
        angle = (flat[:, 0] - base) / self.BEND
        start = np.stack([base, 0 * base, flat[:, 1] / self.cos], 1)
        heading = np.stack([np.sin(angle) * self.cos, np.cos(angle) * self.cos, 0 * angle + self.sin], 1)
        return _cast(start, heading)

    def mirror(self, flat):
        quarter = self.BEND * math.pi / 2
        middle = self.ENDS[1] + quarter if flat[0, 0] > 0 else self.ENDS[0] - quarter
        return flat * (-1, 1) + (2 * middle, 0)


class Above:
    """(x, y), from above."""

    normals = staticmethod(_normals)

    def flat(self, points):
        return points[:, :2]

    def hit(self, flat):
        start = np.stack([flat[:, 0], flat[:, 1], 0 * flat[:, 0] + 0.6], 1)
        return _cast(start, np.array([[0, 0, 1.0]]))

    def mirror(self, flat):
        return flat * (1, -1)


class Ahead:
    """(y, z), from the front (way = 1) or from behind (way = -1)."""

    normals = staticmethod(_normals)

    def __init__(self, way):
        self.way = way

    def flat(self, points):
        return points[:, 1:]

    def hit(self, flat):
        start = np.stack([0 * flat[:, 0], flat[:, 0], flat[:, 1]], 1)
        return _cast(start, np.array([[float(self.way), 0, 0]]))

    def mirror(self, flat):
        return flat * (-1, 1)


SIDE, ABOVE, AHEAD, BEHIND = Side(), Above(), Ahead(1), Ahead(-1)
FLANK, SHOULDER = Flank(), Flank(35)


def side(*points):
    """Points of the skin seen from the side, as (x, z)."""
    return SIDE.hit(np.array(points, float))


def top(*points):
    """Points of the skin seen from above, as (x, y)."""
    return ABOVE.hit(np.array(points, float))


def front(*points):
    """Points of the skin seen from the front, as (y, z)."""
    return AHEAD.hit(np.array(points, float))


def back(*points):
    """Points of the skin seen from behind, as (y, z)."""
    return BEHIND.hit(np.array(points, float))


ARCH_Z, OPENING, GUARD = 0.322, 0.365, 0.418  # height, radius and outer trim radius of the wheel arches


def arch(axle, radius, start, stop):
    """Part of a circle round a wheel; the angles count from straight ahead over the top."""
    angle = np.radians(np.linspace(start, stop, max(4, round(abs(stop - start) / 2.5))))
    return side(*zip(axle + radius * np.cos(angle), ARCH_Z + radius * np.sin(angle)))


# --- Panels: outlines filled, laid on the skin and folded at the rim --------------------------------


def _run(path):
    """The distance covered at every point of a path."""
    return np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(path, axis=0), axis=1))])


def curved(*runs, dense=12):
    """One smooth curve through all the points."""
    points = np.concatenate(runs)
    run = _run(points)
    fine = np.linspace(0, run[-1], dense * len(run))
    return np.stack([curve(*zip(run, axis))(fine) for axis in points.T], 1)


def _softened(view, loop, radius, step=0.011):
    """The closed outline of flat points with rounded corners."""
    closed = np.concatenate([loop, loop[:1]])
    run = _run(closed)
    at = np.linspace(0, run[-1], max(8, round(run[-1] / step)), endpoint=False)
    loop = np.stack([np.interp(at, run, axis) for axis in closed.T], 1)
    for _ in range(round(2 * (radius / step) ** 2)):
        loop = (np.roll(loop, 1, 0) + 2 * loop + np.roll(loop, -1, 0)) / 4
    return loop[_needed(view.hit(loop))]


def _needed(loop, longest=0.045, sharpest=0.09):
    """The points of a closed loop that are worth keeping: it is dense enough in bends with fewer elsewhere."""
    way = np.roll(loop, -1, 0) - loop
    lengths = np.linalg.norm(way, axis=1)
    way /= lengths[:, None]
    turns = np.arccos(np.clip((way * np.roll(way, 1, 0)).sum(1), -1, 1))
    far, bent, keep = 0.0, 0.0, []
    for i, (length, angle) in enumerate(zip(lengths, turns)):
        bent += angle
        if not keep or far + length > longest or bent > sharpest:
            keep.append(i)
            far = bent = 0.0
        far += length
    return keep


def outline(view, *runs, soft=0.012):
    """A closed outline in the flat coordinates of a view, from runs of points on the skin."""
    return _softened(view, np.concatenate([view.flat(run) for run in runs]), soft)


def across(view, *runs, soft=0.012):
    """The same for a panel that spans the car: the runs lead from its middle round one side and back."""
    half = np.concatenate([view.flat(run) for run in runs])
    return _softened(view, np.concatenate([half, view.mirror(half)[::-1]]), soft)


def _inside(points, loop):
    """Which points lie inside a closed outline (even-odd rule)."""
    (x0, y0), (x1, y1) = loop.T, np.roll(loop, -1, 0).T
    x, y = points[:, :1], points[:, 1:]
    with np.errstate(divide="ignore", invalid="ignore"):
        left = x < x0 + (y - y0) * (x1 - x0) / (y1 - y0)
    return ((((y0 > y) != (y1 > y)) & left).sum(1) % 2).astype(bool)


def _usable(points, loops, margin):
    """Which points lie inside the first loop, outside the others and clear of every edge."""
    rim, keep = np.concatenate(loops), []
    for i in range(0, len(points), 1000):  # in slices, to keep the tables small
        some = points[i : i + 1000]
        good = _inside(some, loops[0])
        for hole in loops[1:]:
            good &= ~_inside(some, hole)
        keep.append(good & (((some[:, None] - rim) ** 2).sum(2).min(1) > margin**2))
    return np.concatenate(keep)


def _fill(loops, lines, step):
    """Triangles inside the first loop, outside the others, with edges along the given lines."""
    points, edges = [], []
    for loop in loops:
        first, n = len(points), len(loop)
        points += loop.tolist()
        edges += [(first + i, first + (i + 1) % n) for i in range(n)]
    kept = []
    for line in lines:
        good = _usable(line, loops, 0.004)
        at = np.cumsum(good) - 1 + len(points)
        points += line[good].tolist()
        kept.append(line[good])
        edges += [(int(at[i]), int(at[i + 1])) for i in range(len(line) - 1) if good[i] and good[i + 1]]
    (a0, b0), (a1, b1) = loops[0].min(0), loops[0].max(0)
    a, b = np.meshgrid(np.arange(a0, a1, step[0]), np.arange(b0, b1, step[1]))
    a[1::2] += step[0] / 2
    seeds = np.stack([a.ravel(), b.ravel()], 1)
    seeds = seeds[_usable(seeds, loops, 0.4 * min(step))]
    if any(len(line) for line in kept):
        rows = np.concatenate(kept)
        near = [((seeds[i : i + 1000, None] - rows) ** 2).sum(2).min(1) for i in range(0, len(seeds), 1000)]
        seeds = seeds[np.concatenate(near) > (0.35 * min(step)) ** 2]
    found, _, faces, *_ = delaunay_2d_cdt([Vector(p) for p in points + seeds.tolist()], edges, [], 1, 1e-7, False)
    flat, faces = np.array([p[:] for p in found]), np.array(faces)
    middle = flat[faces].mean(1)
    outside = np.zeros(len(faces), bool)
    for hole in loops[1:]:
        outside |= _inside(middle, hole)
    used, faces = np.unique(faces[~outside], return_inverse=True)
    return flat[used], faces.reshape(-1, 3)


def sheet(view, outline, holes=(), lines=(), step=(0.035, 0.022), lift=0.0):
    """A piece of the skin, `lift` metres above it: points, normals and triangles."""
    flat, faces = _fill([outline, *holes], lines, step)
    points = view.hit(flat)
    normals = view.normals(points)
    a, b, c = (points[faces[:, i]] for i in range(3))
    if np.sum(np.cross(b - a, c - a) * normals[faces[:, 0]]) < 0:
        faces = faces[:, ::-1]
    return points + normals * lift, normals, faces


def _rim(points, normals, faces):
    """The open edges of a sheet: from, to, and for each rim point the way out and its corner factor."""
    starts, ends, count = faces.ravel(), faces[:, (1, 2, 0)].ravel(), len(points)
    open_ = ~np.isin(starts * count + ends, ends * count + starts)
    i, j = starts[open_], ends[open_]
    out = np.cross(points[j] - points[i], normals[i] + normals[j])
    out /= np.linalg.norm(out, axis=1, keepdims=True)
    away = np.zeros_like(points)
    np.add.at(away, i, out)
    np.add.at(away, j, out)
    ring, slot = np.unique(i), np.zeros(count, int)
    slot[ring] = np.arange(len(ring))
    size = np.linalg.norm(away[ring], axis=1, keepdims=True)
    return ring, slot[i], slot[j], away[ring] / size, np.minimum(2 / size, 2)


def _bands(rings, normals, a, b):
    """Quads between successive rings of points that share the edges a-b."""
    size = len(rings[0])
    quads = [np.stack([b, a, a + size, b + size], 1) + k * size for k in range(len(rings) - 1)]
    return np.concatenate(rings), np.concatenate(normals), np.concatenate(quads).tolist()


def folded(view, outline, holes=(), lines=(), step=(0.035, 0.022), lift=0.0, gap=0.006, roll=0.002, depth=0.014):
    """Sheet metal, pulled back from its shut lines by half the gap: the face, and the rim rolled inwards."""
    points, normals, faces = sheet(view, outline, holes, lines, step, lift)
    ring, a, b, out, corner = _rim(points, normals, faces)
    points[ring] -= out * corner * (gap / 2 + roll)
    base, up = points[ring], normals[ring]
    edge = (up + out) / np.linalg.norm(up + out, axis=1, keepdims=True)
    rings = [base, base + (0.7 * out - 0.3 * up) * roll, base + (out - up) * roll, base + out * roll - up * depth]
    return (points, normals, faces.tolist()), _bands(rings, [up, edge, out, out], a, b)


def panel(view, outline, holes=(), **how):
    return join(*folded(view, outline, holes, **how))


def well(view, outline, depth, step=(0.04, 0.03)):
    """The inside of a box sunk into the skin: a floor and walls, for lamps and recesses."""
    points, normals, faces = sheet(view, outline, step=step, lift=-depth)
    ring, a, b, out, _ = _rim(points, normals, faces)
    floor, up = points[ring], normals[ring]
    return join((points, normals, faces.tolist()), _bands([floor, floor + up * depth], [-out, -out], a, b))


def join(*shapes):
    """Several (points, normals, faces) shapes as one."""
    points, normals, faces, count = [], [], [], 0
    for p, n, f in shapes:
        points.append(p)
        normals.append(n)
        faces += [tuple(i + count for i in face) for face in f]
        count += len(p)
    return np.concatenate(points), np.concatenate(normals), faces


# --- Free shapes ------------------------------------------------------------------------------------


def shaded(points, faces):
    """Adds smooth normals to a shape that does not lie on the skin."""
    normals = np.zeros_like(points)
    for corners in (3, 4):
        group = np.array([face for face in faces if len(face) == corners])
        if len(group):
            p = points[group]
            push = np.cross(p[:, 2] - p[:, 0], p[:, -1] - p[:, 1])
            for k in range(corners):
                np.add.at(normals, group[:, k], push)
    return points, normals / np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-12), faces


def _tiles(rows, columns, closed=True):
    """Quads of a grid of points stored row by row."""
    wrap = columns if closed else columns - 1
    return [
        (r * columns + c, r * columns + (c + 1) % columns, (r + 1) * columns + (c + 1) % columns, (r + 1) * columns + c)
        for r in range(rows - 1) for c in range(wrap)
    ]


def _squared(angle, square):
    """Cosine and sine of a rounded square: 2 is a circle, larger is boxier."""
    c, s = np.cos(angle), np.sin(angle)
    return np.sign(c) * np.abs(c) ** (2 / square), np.sign(s) * np.abs(s) ** (2 / square)


def tube(path, wide, tall=None, up=(0, 0, 1), sides=10, square=2.0):
    """A bar with rounded ends along a path. `wide` and `tall` are half sizes, one value or one per point."""
    path = np.asarray(path, float)
    wide = np.broadcast_to(np.asarray(wide, float), len(path))
    tall = wide if tall is None else np.broadcast_to(np.asarray(tall, float), len(path))
    ahead = np.gradient(path, axis=0)
    ahead /= np.linalg.norm(ahead, axis=1, keepdims=True)
    reach = min(wide.min(), tall.min())
    grow, shift = np.array([0.02, 0.66, 0.94]), np.array([[1.0], [0.75], [0.35]]) * reach
    path = np.concatenate([path[0] - shift * ahead[0], path, path[-1] + shift[::-1] * ahead[-1]])
    ahead = np.concatenate([ahead[[0] * 3], ahead, ahead[[-1] * 3]])
    wide = np.concatenate([wide[0] * grow, wide, wide[-1] * grow[::-1]])
    tall = np.concatenate([tall[0] * grow, tall, tall[-1] * grow[::-1]])
    right = np.cross(ahead, up)
    right /= np.linalg.norm(right, axis=1, keepdims=True)
    above = np.cross(right, ahead)
    c, s = _squared(np.linspace(0, 2 * np.pi, sides, endpoint=False), square)
    rings = path[:, None] + right[:, None] * np.outer(wide, c)[..., None]
    rings = rings + above[:, None] * np.outer(tall, s)[..., None]
    faces = _tiles(len(path), sides)
    faces += [tuple(range(sides))[::-1], tuple(range((len(path) - 1) * sides, len(path) * sides))]
    return shaded(rings.reshape(-1, 3), faces)


def pillow(centre, half, square=2.8, lean=0.0, rows=8, columns=18):
    """A soft block with the given half sizes, leaning back by `lean` degrees."""
    a, b = np.linspace(-np.pi / 2, np.pi / 2, rows + 1), np.linspace(0, 2 * np.pi, columns, endpoint=False)
    (ca, sa), (cb, sb) = _squared(a, square), _squared(b, square)
    ca = np.maximum(ca, 0.01)
    points = np.stack([np.outer(ca, cb), np.outer(ca, sb), np.outer(sa, np.ones(columns))], -1).reshape(-1, 3) * half
    angle = math.radians(-lean)
    c, s = math.cos(angle), math.sin(angle)
    points = points @ np.array([[c, 0, -s], [0, 1, 0], [s, 0, c]]) + centre
    faces = _tiles(rows + 1, columns)
    faces += [tuple(range(columns))[::-1], tuple(range(rows * columns, (rows + 1) * columns))]
    return shaded(points, faces)


def lathe(profile, count, start=0.0, stop=360.0):
    """A profile of (radius, y) points turned about the y axis."""
    whole = stop - start >= 360
    angle = np.radians(np.linspace(start, stop, count, endpoint=not whole))
    radius, y = np.array(profile, float).T
    points = np.stack([np.outer(np.cos(angle), radius), np.tile(y, (count, 1)), np.outer(np.sin(angle), radius)], -1)
    faces = _tiles(count, len(radius), closed=False)
    if whole:
        n = len(radius)
        faces += [((count - 1) * n + c, (count - 1) * n + c + 1, c + 1, c) for c in range(n - 1)]
    return shaded(points.reshape(-1, 3), faces)


def moved(shape, x=0.0, y=0.0, z=0.0):
    points, normals, faces = shape
    return points + (x, y, z), normals, faces


# --- From shapes to objects -------------------------------------------------------------------------


class Part:
    """All geometry that shares one material; it becomes one object."""

    def __init__(self):
        self.shapes = []

    def add(self, *shapes, near=True, far=True):
        """Shapes of the drawn half, for both sides of the car or only one."""
        for points, normals, faces in shapes:
            if far:
                self.shapes.append((points, normals, faces))
            if near:
                self.shapes.append((points * (1, -1, 1), normals * (1, -1, 1), [face[::-1] for face in faces]))

    def whole(self, *shapes):
        """Shapes that already span the full width."""
        self.shapes += shapes


def assemble(name, parts, finish, col):
    """One object from parts by material name, with a slot for each of them."""
    slots = [i for i, part in enumerate(parts.values()) for _, _, faces in part.shapes for _ in faces]
    points, normals, faces = join(*(shape for part in parts.values() for shape in part.shapes))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(points.tolist(), [], faces)
    for key in parts:
        mesh.materials.append(finish[key])
    mesh.polygons.foreach_set("material_index", slots)
    mesh.shade_smooth()
    mesh.normals_split_custom_set_from_vertices(normals.tolist())
    obj = bpy.data.objects.new(name, mesh)
    col.objects.link(obj)
    return obj


# --- The body ---------------------------------------------------------------------------------------

UNDER = 0.412  # the painted panels end just behind the arch trim


def _seam(*runs):
    """A smooth curve through points of the skin that stays on the skin in between."""
    points = curved(*runs)
    for _ in range(4):
        slope = _slope(points)
        points = points - slope * (skin(points) / (slope**2).sum(-1))[:, None]
    return points


def _shut_lines():
    """Where panels meet. Both neighbours use the same line, so the gaps stay even."""
    x = np.linspace(0.73, -1.165, 40)
    belt = top(*zip(x, GLASS(x) + 0.012))
    return SimpleNamespace(
        door_front=_seam(side((0.760, 0.957), (0.750, 0.86), (0.735, 0.70), (0.722, 0.52), (0.716, 0.357))),
        door_middle=_seam(side((-0.255, 0.96), (-0.262, 0.70), (-0.262, 0.357))),
        door_rear=_seam(side((-1.165, 1.02), (-1.155, 0.93), (-1.12, 0.82), (-1.055, 0.71), (-0.975, 0.60),
                             (-0.915, 0.49), (-0.889, 0.357))),
        belt_front=belt[x > -0.255], belt_rear=belt[x < -0.255],
        # the opening for the side windows
        window_rear=_seam(side((-1.165, 1.030), (-1.28, 1.062), (-1.365, 1.145), (-1.385, 1.205), (-1.335, 1.282),
                               (-1.2, 1.345), (-1.05, 1.393))),
        window_top=_seam(side((-0.98, 1.404), (-0.7, 1.424), (-0.25, 1.430), (0.0, 1.416), (0.10, 1.396))),
        window_front=_seam(side((0.39, 1.197), (0.715, 0.972))),
        # windscreen, roof and tailgate
        header=_seam(top((0.265, 0), (0.25, 0.2), (0.21, 0.4), (0.165, 0.57))),
        screen_side=_seam(top((0.855, 0.712), (0.50, 0.66), (0.165, 0.57))),
        screen_foot=_seam(top((0.965, 0), (0.945, 0.3), (0.895, 0.6), (0.855, 0.712))),
        ditch=_seam(top((0.165, 0.57), (-0.1, 0.577), (-0.5, 0.580), (-1.0, 0.567), (-1.50, 0.535))),
        roof_rear=_seam(top((-1.50, 0.535), (-1.53, 0.3), (-1.545, 0))),
        hatch_side=_seam(back((0.545, 1.385), (0.575, 1.33), (0.605, 1.25), (0.64, 1.14), (0.665, 1.05),
                              (0.675, 1.005))),
        # tail lamp band, from the middle outwards and round the corner
        lamp_top=_seam(back((0, 0.962), (0.36, 0.965), (0.55, 0.985), (0.675, 1.005))),
        lamp_tip_top=_seam(np.concatenate([back((0.675, 1.005)), side((-1.62, 0.985), (-1.49, 0.955))])),
        lamp_tip_low=_seam(side((-1.49, 0.955), (-1.62, 0.875), (-1.79, 0.825))),
        lamp_low=_seam(back((0.645, 0.838), (0.55, 0.862), (0.36, 0.892), (0, 0.892))),
        bumper_rear_side=_seam(side((-1.79, 0.825), (-1.765, 0.77), (-1.72, 0.69), (-1.606, 0.618))),
        bumper_rear_top=_seam(back((0, 0.655), (0.25, 0.655), (0.44, 0.662), (0.545, 0.70), (0.60, 0.77),
                                   (0.645, 0.838))),
        trim_rear=_seam(back((0, 0.45), (0.3, 0.445), (0.55, 0.42)), side((-1.77, 0.375))),
        # bonnet and headlamp
        bonnet_front=_seam(top((1.862, 0), (1.855, 0.25), (1.825, 0.45), (1.77, 0.58), (1.68, 0.662), (1.50, 0.712))),
        bonnet_side=_seam(top((1.50, 0.712), (1.2, 0.738), (0.93, 0.738))),
        bonnet_rear=_seam(top((0.945, 0.70), (1.01, 0.45), (1.045, 0.2), (1.055, 0))),
        beam_tip=_seam(side((1.42, 0.845), (1.52, 0.795), (1.60, 0.752))),
        beam_low=_seam(side((1.60, 0.752), (1.73, 0.712)), front((0.60, 0.702), (0.43, 0.715))),
        bumper_front_side=_seam(side((1.60, 0.752), (1.545, 0.69))),
        trim_front=_seam(side((1.61, 0.372)), front((0.55, 0.38), (0.3, 0.385), (0, 0.385))),
    )


def _crease(view):
    """Lines that keep triangles from cutting across the shoulder crease."""
    x = np.linspace(-1.75, 1.6, 110)
    return [view.flat(side(*zip(x, CREASE(x) + rise))) for rise in (-0.014, -0.005, 0.005, 0.014)]


def _painted(paint, at):
    """Doors, wings, sides, roof, bonnet, tailgate and bumpers."""
    crease = _crease(SHOULDER)
    paint.add(
        panel(SHOULDER, outline(SHOULDER, at.door_front, at.door_middle[::-1], at.belt_front[::-1]), lines=crease),
        panel(SHOULDER, outline(SHOULDER, at.door_middle, at.door_rear[::-1], at.belt_rear[::-1]), lines=crease),
        panel(SHOULDER, outline(  # the side of the body with all its pillars, round the window opening
            SHOULDER, at.screen_side, at.ditch, at.hatch_side, at.lamp_tip_top, at.lamp_tip_low, at.bumper_rear_side,
            arch(REAR, UNDER, 134, 5), at.door_rear[::-1], at.window_rear, at.window_top, at.window_front,
            side((0.760, 0.957))), lines=crease),
        panel(SHOULDER, outline(  # front wing
            SHOULDER, top((0.855, 0.712)), at.bonnet_side[::-1], at.beam_tip, at.bumper_front_side,
            arch(FRONT, UNDER, 45, 175), at.door_front[::-1]), lines=crease),
    )
    paint.whole(
        panel(ABOVE, across(ABOVE, at.header, at.ditch, at.roof_rear), step=(0.05, 0.04)),
        panel(ABOVE, across(ABOVE, at.bonnet_front, at.bonnet_side, at.bonnet_rear), step=(0.04, 0.03)),
        panel(BEHIND, across(BEHIND, back((0, 1.41), (0.3, 1.405)), at.hatch_side, at.lamp_top[::-1]),
              [_rear_window(0.0)], step=(0.04, 0.025)),
        panel(BEHIND, across(BEHIND, at.lamp_low[::-1], at.bumper_rear_top[::-1]), step=(0.04, 0.025)),
        panel(FLANK, across(FLANK, at.bumper_rear_top, at.bumper_rear_side, arch(REAR, UNDER, 134, 172),
                            at.trim_rear[::-1])),
        panel(FLANK, across(FLANK, front((0, 0.70), (0.43, 0.715)), at.beam_low[::-1], at.bumper_front_side,
                            arch(FRONT, UNDER, 45, 8), at.trim_front), [_intake()]),
    )


def _rear_window(border):
    """The rear glass, or the glass without its black border."""
    b = border
    return across(BEHIND, back((0, 1.385 - b), (0.40, 1.375 - b), (0.49 - b, 1.35 - b), (0.58 - b, 1.12 + b),
                               (0.575 - b, 1.075 + b), (0.3, 1.055 + b), (0, 1.052 + b)), soft=0.02)


def _intake():
    return across(FLANK, front((0, 0.60), (0.36, 0.595), (0.50, 0.55), (0.46, 0.45), (0, 0.44)))


def _trimmed(plastic, at):
    """Unpainted plastic: arch trims with the sill between them, and the lower edge of both bumpers."""
    trim = dict(gap=0.0, roll=0.004, depth=0.035, lift=0.008, step=(0.03, 0.02))
    arches = outline(
        FLANK, arch(FRONT, GUARD, -14.8, 176), side((0.70, 0.350), (-0.84, 0.350)), arch(REAR, GUARD, 4, 194.8),
        arch(REAR, OPENING, 197, -18.7), side((-0.9, 0.205), (0.76, 0.205)), arch(FRONT, OPENING, 198.7, -17))
    ahead = across(FLANK, at.trim_front[::-1], arch(FRONT, GUARD, 6.8, -14.8), front((0.55, 0.225), (0, 0.23)))
    behind = across(FLANK, at.trim_rear, arch(REAR, GUARD, 172.5, 194.8), back((0.55, 0.235), (0, 0.24)))
    cowl = across(ABOVE, at.bonnet_rear[::-1], top((0.90, 0.735), (0.855, 0.712)), at.screen_foot[::-1])
    plastic.add(panel(FLANK, arches, **trim))
    plastic.whole(panel(FLANK, ahead, **trim), panel(FLANK, behind, **trim), panel(ABOVE, cowl, lift=-0.012))


PANES = [  # side windows as (x, z)
    ((0.54, 0.992), (-0.205, 1.014), (-0.205, 1.411), (0.0, 1.397), (0.085, 1.379), (0.507, 1.092)),
    ((-0.315, 1.017), (-1.10, 1.044), (-0.965, 1.386), (-0.7, 1.406), (-0.315, 1.412)),
    ((-1.165, 1.055), (-1.055, 1.374), (-1.19, 1.328), (-1.31, 1.272), (-1.36, 1.205), (-1.35, 1.165),
     (-1.265, 1.082)),
]


def _windscreen(at, border):
    if not border:
        return across(ABOVE, at.header, at.screen_side[::-1], at.screen_foot[::-1])
    return across(ABOVE, top((0.215, 0), (0.20, 0.2), (0.16, 0.4), (0.135, 0.53), (0.50, 0.625), (0.80, 0.67),
                             (0.85, 0.58), (0.90, 0.3), (0.92, 0)), soft=0.02)


def _on_skin(view, points, inwards, count):
    """An even path through points of the skin, set back level by the given depth."""
    flat = curved(view.flat(points), dense=6)
    run = _run(flat)
    points = view.hit(np.stack([np.interp(np.linspace(0, run[-1], count), run, axis) for axis in flat.T], 1))
    level = _normals(points) * (1, 1, 0)
    return points - inwards * level / np.linalg.norm(level, axis=1, keepdims=True)


def _glazing(parts, at):
    """Glass, its black borders and the rubber round it."""
    windows = outline(SHOULDER, at.window_rear, at.window_top, at.window_front, side(
        *((x, BELT(x) + 0.010) for x in np.linspace(0.70, -1.15, 30))))
    panes = [outline(SHOULDER, side(*pane)) for pane in PANES]
    rubber = dict(gap=0.0, roll=0.002, depth=0.010)
    parts["gloss"].add(panel(SHOULDER, windows, panes, lift=-0.003, step=(0.05, 0.04), **rubber))
    parts["glass"].add(*(sheet(SHOULDER, pane, step=(0.07, 0.05), lift=-0.009) for pane in panes))
    screen, rear = _windscreen(at, 0.03), _rear_window(0.028)
    parts["gloss"].whole(
        panel(ABOVE, _windscreen(at, 0), [screen], lift=-0.004, step=(0.05, 0.05), roll=0.002, depth=0.006),
        panel(BEHIND, _rear_window(0), [rear], lift=-0.004, step=(0.05, 0.05), roll=0.002, depth=0.006))
    parts["glass"].whole(sheet(ABOVE, screen, step=(0.07, 0.06), lift=-0.008),
                         sheet(BEHIND, rear, step=(0.07, 0.05), lift=-0.008))
    seal = top(*((x, GLASS(x) + 0.004) for x in np.linspace(0.69, -1.16, 24)))
    parts["rubber"].add(tube(seal + (0, 0, 0.002), 0.009, 0.008), tube(at.ditch[::6] - (0, 0, 0.007), 0.009, 0.007))


def _tail_lamps(parts, at):
    """A lamp round each corner, joined across the tailgate by a black strip with a thin line of light."""
    lamp = outline(FLANK, back((0.36, 0.892), (0.36, 0.965)), at.lamp_top[at.lamp_top[:, 1] > 0.38], at.lamp_tip_top,
                   at.lamp_tip_low, at.lamp_low[at.lamp_low[:, 1] > 0.38])
    lens = dict(step=(0.04, 0.03), gap=0.003, roll=0.002, depth=0.012)
    strip = across(BEHIND, back((0, 0.892), (0.36, 0.892), (0.36, 0.965), (0, 0.965)), soft=0.004)
    parts["red"].add(panel(FLANK, lamp, lift=0.001, **lens))
    parts["red_inside"].add(well(FLANK, lamp, 0.045))
    parts["gloss"].whole(panel(BEHIND, strip, lift=-0.004, **lens))
    corner = np.concatenate([back((0.37, 0.930), (0.56, 0.955), (0.68, 0.972)), side((-1.68, 0.962), (-1.56, 0.946))])
    hook = np.concatenate([back((0.44, 0.905), (0.58, 0.885), (0.69, 0.868)), side((-1.72, 0.882), (-1.60, 0.915))])
    middle = back((0, 0.930), (0.2, 0.930), (0.355, 0.930))
    white = outline(FLANK, back((0.50, 0.912), (0.63, 0.902), (0.655, 0.938), (0.52, 0.935)), soft=0.006)
    parts["reversing"].add(panel(FLANK, white, step=(0.03, 0.02), lift=0.0035, gap=0, depth=0.006))
    parts["tail_light"].add(
        tube(_on_skin(FLANK, corner, 0.015, 26), 0.0065), tube(_on_skin(FLANK, hook, 0.015, 26), 0.0055),
        tube(_on_skin(BEHIND, middle, 0.004, 6), 0.004, 0.0055))


def _front_end(parts, at):
    """Headlamps, grille and lower intake."""
    lamp = outline(FLANK, at.beam_tip, at.beam_low, front((0.415, 0.74), (0.43, 0.775)), at.bonnet_front[36:])
    parts["clear"].add(panel(FLANK, lamp, step=(0.04, 0.03), gap=0.003, depth=0.012))
    parts["lamp_inside"].add(well(FLANK, lamp, 0.06))
    brow = np.concatenate([front((0.445, 0.812), (0.60, 0.812)), side((1.64, 0.812), (1.46, 0.834))])
    parts["day_light"].add(tube(_on_skin(FLANK, brow, 0.016, 22), 0.005, 0.006))
    dipped, full = front((0.645, 0.772), (0.535, 0.772)) - (0.040, 0.006, 0)
    parts["head_light"].add(pillow(dipped, (0.016, 0.034, 0.026), 2.0))
    parts["chrome"].add(pillow(full, (0.014, 0.032, 0.025), 2.0))
    grille = across(FLANK, front((0, 0.70), (0.43, 0.715), (0.415, 0.74), (0.43, 0.775)), at.bonnet_front[:36][::-1])
    parts["gloss"].whole(panel(FLANK, grille, lift=-0.010, step=(0.05, 0.03)), well(FLANK, _intake(), 0.05))
    bars = [front(*((y, z) for y in np.linspace(-0.44, 0.44, 13))) for z in (0.478, 0.52, 0.562)]
    parts["plastic"].whole(*(tube(bar - (0.022, 0, 0), 0.008, 0.007) for bar in bars))
    line = front(*((y, 0.742) for y in np.linspace(-0.40, 0.40, 13)))
    parts["chrome"].whole(tube(line - (0.006, 0, 0), 0.006, 0.007))


def _spoiler(parts):
    """Carries the line of the roof on over the rear glass."""
    ribs, along = 25, np.linspace(0, 1, 8)
    rows = []
    for y in np.linspace(-0.545, 0.545, ribs):
        root, tip = -1.53 + 0.04 * (y / 0.53) ** 2, -1.79 + 0.075 * (y / 0.53) ** 2
        x = root + (tip - root) * along
        z = ROOF(x) - 0.05 * (abs(y) / 0.6) ** 2.3 + 0.012 * along**2
        above = np.stack([x, 0 * x + y, z], 1)
        rows += [above, (above + np.outer(0.052 - 0.030 * along, (0, 0, -1)))[::-1]]
    faces = _tiles(ribs, 16) + [tuple(range(16))[::-1], tuple(range((ribs - 1) * 16, ribs * 16))]
    parts["paint"].whole(shaded(np.concatenate(rows), [face[::-1] for face in faces]))


def _mirror(parts):
    """Door mirror: a rounded shell with the glass facing backwards."""
    rings = []
    for s in np.linspace(0, 1, 8):
        size = (1 - (1 - s) ** 2.4) ** (1 / 2.4)
        c, d = _squared(np.linspace(0, 2 * np.pi, 22, endpoint=False), 2.9)
        y, z = 0.107 * size * c, 0.070 * size * d
        rings.append(np.stack([0.735 - 0.115 * s - 0.10 * y - 0.2 * z * s, 0.952 + y, 1.062 + z + 0.10 * y], 1))
    parts["paint"].add(shaded(np.concatenate(rings), _tiles(8, 22)))
    middle = rings[-1].mean(0)
    glass = middle + (rings[-1] - middle) * 0.90 + (0.004, 0, 0)
    parts["gloss"].add(shaded(np.concatenate([rings[-1], glass]), _tiles(2, 22)))
    parts["mirror"].add(shaded(np.concatenate([glass, [glass.mean(0)]]), [(i, (i + 1) % 22, 22) for i in range(22)]))
    foot = [(0.665, 0.79, 0.985), (0.672, 0.85, 0.995), (0.676, 0.92, 1.012)]
    base = pillow((0.60, 0.752, 1.02), (0.075, 0.018, 0.045), 3.0)
    parts["plastic"].add(tube(foot, (0.045, 0.038, 0.03), 0.014, square=3), base)
    parts["amber"].add(tube([(0.728, 0.93, 1.040), (0.716, 1.0, 1.048), (0.69, 1.052, 1.056)], 0.004, 0.005))


def _fuel_flap(parts):
    """Only its shut line, a dark thread half sunk into the paint."""
    turn = np.linspace(0, 2 * np.pi, 41)
    c, d = _squared(turn, 3.0)
    line = side(*zip(-1.335 + 0.082 * c, 0.872 + 0.074 * d))
    parts["dark"].add(tube(line - _normals(line) * 0.0012, 0.0028, sides=5), far=False)


def _handles(parts):
    along = np.linspace(0, 1, 11)
    lift = 0.004 + 0.024 * np.minimum(1, 5 * np.minimum(along, 1 - along)) ** 0.7
    for start, z in ((-0.235, 0.898), (-1.045, 0.920)):
        grip = side(*((start + 0.175 * t, z) for t in along))
        parts["paint"].add(tube(grip + _normals(grip) * lift[:, None], 0.007, 0.0125, square=3))


def _roof_fittings(parts):
    rail = top(*((x, 0.552 - 0.02 * max(0, -x - 1.0)) for x in np.linspace(0.02, -1.36, 28)))
    along = np.linspace(0, 1, 28)
    rail[:, 2] += 0.002 + 0.024 * np.minimum(1, 11 * np.minimum(along, 1 - along)) ** 0.7
    parts["rail"].add(tube(rail, 0.014, 0.011, square=3))
    hatch = across(ABOVE, top((-0.62, 0), (-0.61, 0.40), (-0.02, 0.39), (0.0, 0)), soft=0.03)
    parts["gloss"].whole(panel(ABOVE, hatch, step=(0.06, 0.05), lift=0.003, gap=0, depth=0.008))
    fin = top((-1.27, 0), (-1.32, 0), (-1.37, 0), (-1.41, 0))
    tall = np.array([0.004, 0.015, 0.024, 0.027])
    parts["gloss"].whole(tube(fin + np.outer(tall, (0, 0, 0.9)), (0.010, 0.015, 0.014, 0.008), tall))


# Strokes (from, to) of invented characters on a grid 2 wide and 4 high: at a distance they look like writing,
# but none of them is a letter or a digit
GLYPHS = (
    ((0, 1, 2, 1), (1, 0, 1, 4), (0, 3, 2, 3)), ((0, 4, 2, 4), (0, 2, 2, 2), (0, 0, 2, 0), (1, 2, 1, 4)),
    ((0, 0, 0, 3), (2, 1, 2, 4), (0, 2, 2, 2)), ((0, 4, 2, 4), (2, 0, 2, 4), (0, 2, 2, 2), (0, 1, 0, 2)),
    ((0, 0, 2, 0), (1, 0, 1, 3), (0, 3, 0, 4), (2, 3, 2, 4)),
    ((0, 3, 2, 3), (0, 0, 0, 1), (1, 1, 1, 4), (2, 0, 2, 1)),
)


def _plate(parts, centre, lean, way):
    """A registration plate in its holder, facing forwards (way 1) or backwards (-1)."""
    tilt = np.array([-math.sin(math.radians(lean)) * way, 0, math.cos(math.radians(lean))])
    out = np.array([tilt[2] * way, 0, -tilt[0] * way])

    def card(name, y, z, wide, tall, lift):
        corners = [centre + out * lift + tilt * (z + b * tall) + (0, y + a * wide, 0)
                   for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        parts[name].whole((np.array(corners), np.array([out] * 4), [(0, 1, 2, 3)[::way]]))

    parts["gloss"].whole(pillow(centre - out * 0.020, (0.024, 0.262, 0.066), 9.0, lean=lean * way, columns=36))
    card("plate", 0, 0, 0.25, 0.054, 0.0055)
    rng = random.Random(4)
    for i in range(10):
        start = 0.215 - 0.0425 * i - 0.018 * (i > 3) - 0.012 * (i > 5)
        for x0, z0, x1, z1 in rng.choice(GLYPHS):
            y, z = start * -way + 0.0095 * (x0 + x1 - 2) / 2 * way, 0.0135 * (z0 + z1 - 4) / 2
            card("ink", y, z, 0.0095 * abs(x1 - x0) / 2 + 0.0035, 0.0135 * abs(z1 - z0) / 2 + 0.0035, 0.0065)


def _rear_fittings(parts):
    """Reflectors, a scuff plate under the bumper, the wiper and a third brake lamp."""
    glint = outline(FLANK, back((0.50, 0.478), (0.735, 0.492), (0.735, 0.520), (0.50, 0.502)), soft=0.005)
    parts["reflector"].add(panel(FLANK, glint, step=(0.03, 0.02), lift=0.006, gap=0, depth=0.012))
    scuff = across(BEHIND, back((0, 0.245), (0.36, 0.250), (0.43, 0.335), (0.30, 0.352), (0, 0.352)), soft=0.016)
    parts["scuff"].whole(panel(BEHIND, scuff, step=(0.05, 0.03), lift=0.014, gap=0, roll=0.004, depth=0.014))
    arm = back((0.0, 1.062), (0.10, 1.070), (0.22, 1.083), (0.335, 1.100))
    parts["plastic"].whole(tube(arm + _normals(arm) * np.array([0.022, 0.024, 0.018, 0.012])[:, None], 0.007, 0.005),
                           tube(arm[1:] + _normals(arm[1:]) * 0.004 + (0, 0.02, 0.004), 0.006, 0.006),
                           pillow(back((0, 1.060))[0], (0.03, 0.022, 0.02), 2.4))
    parts["reflector"].whole(tube([(-1.783, -0.17, 1.352), (-1.787, 0, 1.354), (-1.783, 0.17, 1.352)], 0.006))


def _hidden(parts):
    """Dark parts that close the body from inside: door linings, wheel housings and the floor."""
    dark = parts["dark"]
    lining = side((0.80, 0.24), (0.80, 0.92), (-1.18, 0.99), (-1.18, 0.80), (-0.92, 0.62), (-0.89, 0.24))
    dark.add(sheet(FLANK, outline(FLANK, lining), step=(0.12, 0.08), lift=-0.045))
    for axle in (FRONT, REAR):
        housing = lathe([(0.372, 0.845), (0.386, 0.82), (0.386, 0.50), (0.02, 0.49)], 30, -13, 193)
        dark.add(_inside_out(moved(housing, axle, 0, ARCH_Z)))
    lengths = (-1.86, -1.70, -0.94, 0.80, 1.56, 1.72)
    for x0, x1, y in zip(lengths, lengths[1:], (0.62, 0.50, 0.79, 0.50, 0.58)):  # narrower between the wheels
        points = np.array([(x0, -y, 0.215), (x1, -y, 0.215), (x1, y, 0.215), (x0, y, 0.215)])
        dark.whole(shaded(points, [(0, 1, 2, 3)]))


def _inside_out(shape):
    points, normals, faces = shape
    return points, -normals, [tuple(face)[::-1] for face in faces]


def _cabin_fittings(parts, at):
    """What can be made out through the glass."""
    seat, trim, seat_y = parts["seat"], parts["lining"], 0.36
    seat.add(
        pillow((-0.02, seat_y, 0.54), (0.27, 0.25, 0.085), lean=-8),
        pillow((-0.34, seat_y, 0.84), (0.075, 0.245, 0.30), lean=20),
        pillow((-0.485, seat_y, 1.20), (0.045, 0.125, 0.085), 2.4, lean=14),
        pillow((-1.22, 0.30, 1.12), (0.04, 0.12, 0.07), 2.4, lean=20))
    seat.whole(
        pillow((-0.82, 0, 0.55), (0.25, 0.62, 0.09), 4.0, lean=-6),
        pillow((-1.10, 0, 0.83), (0.07, 0.62, 0.28), 4.0, lean=24))
    trim.whole(
        pillow((0.80, 0, 0.86), (0.24, 0.70, 0.12), 4.5),  # dashboard
        pillow((-1.50, 0, 0.985), (0.24, 0.63, 0.018), 5.0),  # parcel shelf
        pillow((0.30, 0, 1.335), (0.014, 0.11, 0.032), 3.0))  # mirror
    turn = np.linspace(0, 2 * np.pi, 25)
    rise = np.sin(turn) * 0.182
    wheel = np.stack([0.42 - 0.41 * rise, seat_y + np.cos(turn) * 0.182, 0.945 + 0.91 * rise], 1)
    trim.add(
        pillow((0.64, seat_y, 0.975), (0.08, 0.17, 0.045), 3.0),  # instruments, wheel boss, wheel and its spokes
        pillow((0.44, seat_y, 0.94), (0.03, 0.065, 0.055), lean=24),
        tube(wheel, 0.014, up=(1, 0, 0.4)),
        tube([(0.43, 0.20, 0.95), (0.44, 0.36, 0.94), (0.43, 0.52, 0.95)], 0.012, 0.018),
        far=False)
    pillars = outline(SHOULDER, at.screen_side, at.ditch, back((0.60, 1.25)), side((-1.45, 1.04)), at.window_rear[20:],
                      at.window_top, at.window_front)
    parts["headlining"].add(_inside_out(sheet(SHOULDER, pillars, step=(0.09, 0.06), lift=-0.022)))


def _driver(parts):
    """The driver sits on the near side: traffic keeps left in India."""
    y = 0.36
    shirt, bare, hair = [], [], []
    shirt.append(pillow((-0.20, y, 0.86), (0.115, 0.185, 0.27), 2.5, lean=14))
    shirt.append(pillow((-0.255, y, 1.045), (0.085, 0.215, 0.075), 2.3))
    bare.append(tube([(-0.262, y, 1.07), (-0.25, y, 1.17)], 0.05))
    bare.append(pillow((-0.222, y, 1.235), (0.092, 0.073, 0.115), 2.1, lean=-4))
    hair.append(pillow((-0.245, y, 1.262), (0.092, 0.081, 0.100), 2.1))
    for out in (-1, 1):
        elbow, hand = (0.02, y + out * 0.225, 0.855), (0.385, y + out * 0.150, 1.02)
        upper = curved(np.array([(-0.245, y + out * 0.19, 1.035), (-0.13, y + out * 0.225, 0.945), elbow]), dense=3)
        lower = curved(np.array([elbow, (0.20, y + out * 0.20, 0.925), hand]), dense=3)
        shirt.append(tube(upper, np.linspace(0.056, 0.045, 9)))
        bare += [tube(lower, np.linspace(0.040, 0.027, 9)), pillow(hand, (0.045, 0.028, 0.035), 2.2)]
    for name, shapes in (("shirt", shirt), ("skin", bare), ("hair", hair)):
        parts[name].add(*shapes, far=False)


@lru_cache(maxsize=1)
def _body():
    """The shapes that are the same for every car, by material."""
    parts, at = defaultdict(Part), _shut_lines()
    _painted(parts["paint"], at)
    _trimmed(parts["plastic"], at)
    for fit in (_glazing, _tail_lamps, _front_end, _cabin_fittings):
        fit(parts, at)
    for fit in (_spoiler, _mirror, _handles, _fuel_flap, _roof_fittings, _rear_fittings, _hidden, _driver):
        fit(parts)
    _plate(parts, back((0, 0.775))[0] + (-0.014, 0, 0), 14, -1)
    _plate(parts, front((0, 0.655))[0] + (0.018, 0, 0), 4, 1)
    return parts


# --- Wheels -----------------------------------------------------------------------------------------


class Dish:
    """The face of a wheel, hollow towards the hub, seen from outside as (x, z)."""

    def hit(self, flat):
        return np.stack([flat[:, 0], -0.054 - 0.7 * (flat**2).sum(1), flat[:, 1]], 1)

    def normals(self, points):
        slope = points * (-1.4, 0, -1.4) - (0, 1, 0)
        return slope / np.linalg.norm(slope, axis=1, keepdims=True)


def _polar(radius, angle):
    return np.stack([radius * np.cos(angle), radius * np.sin(angle)], 1)


def _spoke_gaps():
    """The openings between five spokes, and the slot that splits the outer end of each spoke."""
    wide, slim = np.linspace(0.076, 0.190, 9), np.linspace(0.128, 0.186, 6)
    half = np.arcsin(np.interp(wide, (0.076, 0.12, 0.19), (0.030, 0.026, 0.032)) / wide)
    slot = np.arcsin(np.interp(slim, (0.128, 0.186), (0.004, 0.011)) / slim)
    loops = []
    for i in range(5):
        spoke, following = math.radians(90 + 72 * i), math.radians(162 + 72 * i)
        rim = np.linspace(spoke + half[-1], following - half[-1], 9)
        loops.append(np.concatenate([
            _polar(wide, spoke + half), _polar(np.full(9, 0.192), rim), _polar(wide, following - half)[::-1]]))
        loops.append(np.concatenate([_polar(slim, spoke - slot), _polar(slim, spoke + slot)[::-1]]))
        nut = np.linspace(0, 2 * np.pi, 10, endpoint=False)
        loops.append(_polar(np.full(10, 0.011), nut) + _polar(np.array([0.051]), np.array([spoke])))
    return [_softened(Dish(), loop, 0.004, 0.005) for loop in loops]


def _alloy(parts):
    """The rim with its spokes, nuts and the brake disc behind."""
    circle = _polar(np.full(90, 0.2045), np.linspace(0, 2 * np.pi, 90, endpoint=False))
    face, walls = folded(Dish(), circle, _spoke_gaps(), step=(0.016, 0.016), gap=0.0, roll=0.0035, depth=0.044)
    parts["alloy"].whole(face, lathe([(0.2035, -0.083), (0.2100, -0.0875), (0.2150, -0.0935), (0.2195, -0.0950),
                                      (0.2230, -0.0925), (0.2225, -0.0860)], 90))
    parts["alloy_dark"].whole(
        walls, lathe([(0.2040, -0.083), (0.2005, -0.06), (0.1950, 0.0), (0.2000, 0.085)], 60),
        lathe([(0.026, -0.052), (0.026, -0.0585), (0.022, -0.0615), (0.0005, -0.0625)], 24))
    parts["disc"].whole(lathe([(0.075, 0.012), (0.131, 0.012), (0.132, 0.0), (0.131, -0.012), (0.078, -0.012),
                               (0.074, -0.030), (0.03, -0.031)], 60))
    for i in range(5):
        angle = math.radians(90 + 72 * i)
        nut = lathe([(0.0085, -0.030), (0.0085, -0.049), (0.0055, -0.052), (0.0003, -0.0525)], 6)
        parts["disc"].whole(moved(nut, 0.051 * math.cos(angle), 0, 0.051 * math.sin(angle)))
    parts["dark"].whole(lathe([(0.198, 0.050), (0.0005, 0.045)], 40))


# Half a tyre from the rim to the middle of the tread, as (radius, distance from the wheel's middle)
TYRE = (
    (0.2215, 0.0860), (0.2275, 0.0955), (0.2360, 0.1000), (0.2400, 0.1042), (0.2455, 0.1046), (0.2490, 0.1020),
    (0.2620, 0.1042), (0.2760, 0.1040), (0.2880, 0.1010), (0.2895, 0.1022), (0.2915, 0.1006), (0.3010, 0.0955),
    (0.3085, 0.0885), (0.3140, 0.0790), (0.3172, 0.0680), (0.3190, 0.0500), (0.3145, 0.0475), (0.3145, 0.0405),
    (0.3195, 0.0380), (0.3200, 0.0150), (0.3150, 0.0125), (0.3150, 0.0),
)


def _tyre(turn=0.0, pressed=False):
    """Rubber with notched shoulders; pressed flat where it carries the car."""
    outer = [(r, -y) for r, y in TYRE]
    profile = outer + [(r, y) for r, y in TYRE[-3::-2]]
    pitches = 60
    _, _, faces = lathe(profile, 3 * pitches)
    radius, y = np.array(profile).T
    blocks = (np.arange(pitches)[:, None] + (0, 0.82, 0.91)).ravel() * 2 * np.pi / pitches - turn
    notch = np.where((radius > 0.300) & (radius < 0.3185), 0.006, 0.0)
    deep = radius - np.outer(np.tile((0, 0, 1), pitches), notch)
    across_, up = np.cos(blocks)[:, None] * deep, np.sin(blocks)[:, None] * deep
    points = np.stack([across_, np.broadcast_to(y, deep.shape), up], -1).reshape(-1, 3)
    if pressed:
        low = np.clip((-points[:, 2] - 0.20) / 0.12, 0, 1) ** 2
        points[:, 1] += np.sign(points[:, 1]) * 0.006 * low * (np.abs(points[:, 1]) > 0.09)
        points[:, 2] = np.maximum(points[:, 2], SINK - RADIUS)
    return shaded(points, faces)


# --- Materials --------------------------------------------------------------------------------------


def _finish(name, colour, roughness=0.5, metallic=0.0, **more):
    """A plain material; `more` are further inputs of the Principled shader by name."""
    mat, n, out = material("car " + name)
    inputs = {"Base Color": (*colour, 1.0), "Roughness": roughness, "Metallic": metallic, **more}
    n.tree.links.new(n.add("ShaderNodeBsdfPrincipled", inputs).outputs[0], out.inputs["Surface"])
    mat.diffuse_color = (*colour, 1.0)
    return mat


def _across_the_street(n):
    """How much of a mirror image is trees and ground (1) rather than sky (0): sharp, and for a rough surface.

    The set ends at the kerb behind the camera, so a car standing on it would mirror bright nothing.
    What makes a car look real is the dark ragged line of what stands on the other side of the road.
    """
    way = n.add("ShaderNodeTexCoord").outputs["Reflection"]
    x, y, up = n.add("ShaderNodeSeparateXYZ", {0: way}).outputs[:3]
    crowns = n.noise(n.add("ShaderNodeCombineXYZ", {0: x, 1: y, 2: 0.7}).outputs[0], 6.5, 2.0, 0.5)
    leaves = n.noise(way, 26.0, 5.0, 0.7)
    height = n.math("ADD", n.math("MULTIPLY", crowns, 2.7), n.math("MULTIPLY", leaves, 0.55))
    above = n.math("SUBTRACT", n.math("SUBTRACT", height, 1.14), up)
    sharp = n.add("ShaderNodeMapRange", {0: above, 1: -0.035, 2: 0.035}, interpolation_type="SMOOTHSTEP").outputs[0]
    blurred = n.add("ShaderNodeMapRange", {0: up, 1: 0.52, 2: 0.06}, interpolation_type="SMOOTHSTEP").outputs[0]
    return sharp, blurred


def _dusty(name, colour, roughness, metallic, coat, reach, amount):
    """A finish that has been on the road: laterite dust settles low down and thins out by height `reach`."""
    mat, n, out = material("car " + name)
    at = n.add("ShaderNodeTexCoord").outputs["Object"]
    height = n.add("ShaderNodeSeparateXYZ", {0: at}).outputs[2]
    low = n.add("ShaderNodeMapRange", {0: height, 1: reach, 2: 0.16}, interpolation_type="SMOOTHSTEP").outputs[0]
    streaks = n.add("ShaderNodeMapping", {"Vector": at, "Scale": (1.2, 1.0, 3.0)}).outputs[0]
    patches = n.math("ADD", n.math("MULTIPLY", n.noise(streaks, 2.2, 6.0, 0.6), 1.5), -0.25)
    dust = n.math("MULTIPLY", n.math("MULTIPLY", low, patches), amount, clamp=True)
    clean = n.math("SUBTRACT", 1.0, dust)
    trees, dim = _across_the_street(n)
    mirror = n.math("SUBTRACT", 1.0, n.math("MULTIPLY", trees, 0.85))
    seen = n.mix(n.math("MULTIPLY", dim, metallic), colour, tuple(0.20 * c for c in colour))
    shader = n.add("ShaderNodeBsdfPrincipled", {
        "Base Color": n.mix(dust, seen, (0.20, 0.150, 0.110)),
        "Metallic": n.math("MULTIPLY", clean, metallic),
        "Roughness": n.math("ADD", n.math("MULTIPLY", clean, roughness - 0.8), 0.8),
        "Coat Weight": n.math("MULTIPLY", n.math("MULTIPLY", clean, coat), mirror),
        "Coat Roughness": 0.02,
        "Coat IOR": 1.8,
        "Specular IOR Level": n.math("SUBTRACT", 0.5, n.math("MULTIPLY", dim, 0.38)),
    })
    n.tree.links.new(shader.outputs[0], out.inputs["Surface"])
    mat.diffuse_color = (*colour, 1.0)
    return mat


def _pane(name, tint):
    """Thin glass: tinted, with reflections that grow towards grazing angles."""
    mat, n, out = material("car " + name)
    trees, _ = _across_the_street(n)
    # Not the Fresnel node: seen from inside it takes the pane for solid glass and turns it into a mirror
    geometry = n.add("ShaderNodeNewGeometry").outputs
    facing = n.add("ShaderNodeVectorMath", {0: geometry["Normal"], 1: geometry["Incoming"]}, operation="DOT_PRODUCT")
    slant = n.math("SUBTRACT", 1.0, n.math("ABSOLUTE", facing.outputs["Value"]))
    shine = n.math("ADD", n.math("MULTIPLY", n.math("POWER", slant, 5.0), 0.9), 0.08)
    shine = n.math("MULTIPLY", shine, n.math("SUBTRACT", 1.0, n.math("MULTIPLY", trees, 0.82)), clamp=True)
    clear = n.add("ShaderNodeBsdfTransparent", {"Color": (*tint, 1.0)}).outputs[0]
    gloss = n.add("ShaderNodeBsdfGlossy", {"Color": (0.95, 0.97, 1.0, 1.0), "Roughness": 0.01}).outputs[0]
    n.tree.links.new(n.add("ShaderNodeMixShader", {0: shine, 1: clear, 2: gloss}).outputs[0], out.inputs["Surface"])
    mat.diffuse_color = (*(0.25 * c for c in tint), 1.0)
    return mat


def _piano_black(name):
    """Polished black trim: nothing but its mirror image."""
    mat, n, out = material("car " + name)
    trees, _ = _across_the_street(n)
    shader = n.add("ShaderNodeBsdfPrincipled", {
        "Base Color": (0.006, 0.006, 0.007, 1.0), "Roughness": 0.06,
        "Specular IOR Level": n.math("SUBTRACT", 0.5, n.math("MULTIPLY", trees, 0.42))})
    n.tree.links.new(shader.outputs[0], out.inputs["Surface"])
    mat.diffuse_color = (0.01, 0.01, 0.01, 1.0)
    return mat


def _glow(name, colour, strength, lights):
    """A lamp that is switched on or off."""
    if not lights:
        return _finish(name, tuple(0.5 * c for c in colour), 0.25)
    mat, n, out = material("car " + name)
    shader = n.add("ShaderNodeEmission", {"Color": (*colour, 1.0), "Strength": strength})
    n.tree.links.new(shader.outputs[0], out.inputs["Surface"])
    mat.diffuse_color = (*colour, 1.0)
    return mat


FINISHES = {  # colour, roughness, metallic, further inputs
    "rubber": ((0.012, 0.012, 0.012), 0.6, 0.0, {}),
    "red_inside": ((0.13, 0.006, 0.005), 0.35, 0.0, {}),
    "lamp_inside": ((0.016, 0.016, 0.018), 0.30, 0.0, {}),
    "chrome": ((0.70, 0.70, 0.71), 0.10, 1.0, {}),
    "mirror": ((0.85, 0.87, 0.88), 0.01, 1.0, {}),
    "amber": ((0.70, 0.22, 0.02), 0.2, 0.0, {}),
    "reflector": ((0.22, 0.008, 0.006), 0.18, 0.0, {"Coat Weight": 1.0}),
    "reversing": ((0.42, 0.40, 0.40), 0.16, 0.4, {"Coat Weight": 1.0}),
    "scuff": ((0.30, 0.30, 0.31), 0.42, 0.7, {}),
    "rail": ((0.10, 0.10, 0.105), 0.35, 0.8, {}),
    "plate": ((0.70, 0.70, 0.68), 0.35, 0.0, {}),
    "ink": ((0.02, 0.02, 0.02), 0.5, 0.0, {}),
    "dark": ((0.006, 0.006, 0.006), 0.9, 0.0, {}),
    "lining": ((0.022, 0.021, 0.020), 0.65, 0.0, {}),
    "seat": ((0.050, 0.047, 0.043), 0.9, 0.0, {}),
    "headlining": ((0.30, 0.29, 0.27), 0.95, 0.0, {}),
    "shirt": ((0.42, 0.47, 0.53), 0.9, 0.0, {}),
    "skin": ((0.20, 0.10, 0.058), 0.55, 0.0, {}),
    "hair": ((0.008, 0.007, 0.007), 0.5, 0.0, {}),
    "alloy": ((0.66, 0.66, 0.67), 0.24, 1.0, {}),
    "tyre": ((0.021, 0.0207, 0.0204), 0.80, 0.0, {"Specular IOR Level": 0.3}),
    "alloy_dark": ((0.035, 0.036, 0.038), 0.30, 0.5, {}),
    "disc": ((0.30, 0.29, 0.28), 0.35, 1.0, {}),
}


def _finishes(m, colour, lights):
    """Every material of a car by name. They are kept in `m`, so several cars share them."""

    def once(name, make, *args, **more):
        key = "car " + name
        if key not in m:
            m[key] = make(name, *args, **more)
        return m[key]

    found = {name: once(name, _finish, *look, **more) for name, (*look, more) in FINISHES.items()}
    shade = "paint " + " ".join(f"{c:.3f}" for c in colour)
    found["paint"] = once(shade, _dusty, tuple(colour), 0.30, 0.80, 1.0, 0.85, 0.42)
    found["plastic"] = once("trim", _dusty, (0.013, 0.013, 0.014), 0.50, 0.0, 0.0, 0.62, 0.14)
    found["gloss"] = once("piano black", _piano_black)
    found["glass"] = once("window", _pane, (0.50, 0.56, 0.54))
    found["clear"] = once("lens", _pane, (0.93, 0.94, 0.95))
    found["red"] = once("red lens", _pane, (0.62, 0.022, 0.016))
    state = "on" if lights else "off"
    for name, tone, power in (("tail_light", (1.0, 0.030, 0.010), 6.5), ("day_light", (1.0, 0.92, 0.80), 5.0),
                              ("head_light", (1.0, 0.86, 0.66), 20.0)):
        found[name] = once(f"{name} {state}", _glow, tone, power, lights)
    return found


# --- The car ----------------------------------------------------------------------------------------


def _beams(col):
    """Dipped headlights: a flat cone of light on the road ahead."""
    data = bpy.data.lights.new("Car beam", "SPOT")
    data.energy, data.color, data.shadow_soft_size = 550, (1.0, 0.86, 0.66), 0.03
    data.spot_size, data.spot_blend = math.radians(100), 1.0
    for y in (-0.6, 0.6):
        obj = bpy.data.objects.new("Car beam", data)
        obj.location, obj.scale = (1.98, y, 0.72), (1.0, 0.42, 1.0)
        obj.rotation_euler = Vector((1, 0, -0.21)).to_track_quat("-Z", "Y").to_euler()
        col.objects.link(obj)


def wheel(m):
    """One wheel round its own axle (along y); the outer face looks towards -y."""
    col, finish, parts = asset("car wheel"), _finishes(m, (0.45, 0.46, 0.45), True), defaultdict(Part)
    _alloy(parts)
    parts["tyre"].whole(_tyre())
    assemble("Car wheel", parts, finish, col)
    return col


def car(m, colour=(0.45, 0.46, 0.45), lights=True, steer=0.0, turn=0.0):
    """The complete car on z = 0, heading for +x.

    `steer` turns the front wheels (radians, positive to the left), `turn` rolls all four forwards.
    """
    col = asset("car " + " ".join(f"{float(v):.3f}" for v in (*colour, lights, steer, turn)))
    finish = _finishes(m, colour, lights)
    assemble("Car body", _body(), finish, col)
    rim, tyre = defaultdict(Part), defaultdict(Part)
    _alloy(rim)
    tyre["tyre"].whole(_tyre(turn, pressed=True))
    meshes = [assemble("Car rim", rim, finish, col), assemble("Car tyre", tyre, finish, col)]
    for i, (x, y, z) in enumerate(WHEELS):
        far = y > 0
        stand = Matrix.Translation((x, y, z)) @ Matrix.Rotation((steer if x > 0 else 0) + math.pi * far, 4, "Z")
        for first, spin in zip(meshes, (-turn if far else turn, 0)):
            obj = first if i == 0 else first.copy()
            if i:
                col.objects.link(obj)
            obj.matrix_world = stand @ Matrix.Rotation(spin, 4, "Y")
    if lights:
        _beams(col)
    return col
