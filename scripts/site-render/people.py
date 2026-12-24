"""People: walkers for the forecourt and workers for the building phases.

    person(m, look, phase, height)   someone walking towards +x at one moment of the walk
    worker(m, look, pose)            someone building: "stand", "carry", "point" or "bend"

How a figure is made
1. A pose gives the joints. The walk comes from inverse kinematics, so a planted foot stays planted: move the
   figure STRIDE * phase (times height / 1.70) and its soles do not slide.
2. The body is a set of soft tubes along the joints plus sculpted heads, hands and shoes. All of it is described
   as distance fields, which melt into each other like flesh does, and is then meshed.
3. Clothes are cut a little larger than the body in a relaxed rest pose, carried into the pose and draped by a
   small cloth solver. Folds come from the movement and belong to the cut, so they stay put through the walk.
Everything is numpy; Blender only receives the finished meshes. Side 0 is the right side, at -y: the camera sees
it when somebody walks towards +x.
"""

import functools
import math

import bpy
import numpy as np

import kit
import materials

HEIGHT = 1.70  # all measurements below are for a person of this height
STRIDE = 1.26  # metres travelled in one full cycle (two steps) at that height
SIDE = (-1.0, 1.0)


# ---------------------------------------------------------------- small maths


def vec(*v):
    return np.array(v, float)


def unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-9)


def turn(yaw=0.0, roll=0.0, pitch=0.0):
    """Rotation matrix from degrees. Its columns are forward, left and up; a positive pitch leans forward."""
    y, r, p = (math.radians(a) for a in (yaw, roll, pitch))
    cy, sy, cr, sr, cp, sp = math.cos(y), math.sin(y), math.cos(r), math.sin(r), math.cos(p), math.sin(p)
    rz = np.array(((cy, -sy, 0), (sy, cy, 0), (0, 0, 1)))
    ry = np.array(((cp, 0, sp), (0, 1, 0), (-sp, 0, cp)))
    rx = np.array(((1, 0, 0), (0, cr, -sr), (0, sr, cr)))
    return rz @ ry @ rx


def square(m):
    """The nearest rotation to a blended matrix (Gram-Schmidt); mirrored axes stay mirrored."""
    x = unit(m[..., 0])
    y = unit(m[..., 1] - x * (m[..., 1] * x).sum(-1, keepdims=True))
    return np.stack((x, y, np.cross(x, y) * np.sign(np.linalg.det(m))[..., None]), -1)


def smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def hermite(t, a, b, da, db):
    return (1 + 2 * t) * (1 - t) ** 2 * a + t * (1 - t) ** 2 * da + t * t * (3 - 2 * t) * b + t * t * (t - 1) * db


def curve(keys, p):
    """A smooth, periodic curve through (phase, value) keys that never overshoots them."""
    x, y = (np.array(c, float) for c in zip(*sorted(keys)))
    x = np.concatenate((x[-2:] - 1, x, x[:2] + 1))
    y = np.concatenate((y[-2:], y, y[:2]))
    h = np.diff(x)
    d = np.diff(y) / h
    m = np.zeros_like(y)
    for i in range(1, len(x) - 1):
        if d[i - 1] * d[i] > 0:
            a, b = 2 * h[i] + h[i - 1], h[i] + 2 * h[i - 1]
            m[i] = (a + b) / (a / d[i - 1] + b / d[i])
    i = int(np.searchsorted(x, p % 1.0, side="right") - 1)
    return hermite((p % 1.0 - x[i]) / h[i], y[i], y[i + 1], m[i] * h[i], m[i + 1] * h[i])


def table(rows, u):
    """Reads the columns after the first of a table at the positions u of its first column."""
    rows = np.asarray(rows, float)
    return np.stack([np.interp(u, rows[:, 0], rows[:, i]) for i in range(1, rows.shape[1])], -1)


def noise(p, seed=0.0):
    """Smooth random values between -1 and 1, one wave per unit. The same everywhere, every time."""
    p = np.asarray(p, float)
    cell = np.floor(p)
    t = p - cell
    t = t * t * (3 - 2 * t)
    total = np.zeros(len(p))
    for corner in np.ndindex(*(2,) * p.shape[1]):
        share = np.where(np.array(corner, bool), t, 1 - t).prod(1)
        spot = (cell + corner) @ vec(127.1, 311.7, 74.7)[: p.shape[1]] + 19.19 * seed
        total += share * np.modf(np.sin(spot) * 43758.5453)[0]
    return total


# ---------------------------------------------------------------- distance fields


def blend(a, b, k):
    """Union of two fields with a soft seam about k wide."""
    h = np.maximum(k - np.abs(a - b), 0.0) / k
    return np.minimum(a, b) - h * h * k * 0.25


def carve(a, b, k):
    """Field a without field b."""
    return -blend(-a, b, k)


def both(p):
    """Points mirrored to the left side, for shapes that come in pairs."""
    return np.stack((p[:, 0], np.abs(p[:, 1]), p[:, 2]), 1)


def ball(p, centre, radii):
    radii = np.asarray(radii)
    q = (p - np.asarray(centre)) / radii
    k = np.sqrt((q * q).sum(-1))
    q = q / radii
    return k * (k - 1.0) / np.maximum(np.sqrt((q * q).sum(-1)), 1e-6)


def cone(p, a, b, ra, rb):
    """A round-ended bone from a to b."""
    a, ab = np.asarray(a, float), np.subtract(b, a).astype(float)
    ap = p - a
    h = np.clip((ap @ ab) / (ab @ ab), 0.0, 1.0)
    d = ap - h[:, None] * ab
    return np.sqrt((d * d).sum(-1)) - (ra + (rb - ra) * h)


def block(p, half, radius):
    """A box around the origin with rounded edges."""
    q = np.abs(p) - (np.asarray(half) - radius)
    return np.sqrt((np.maximum(q, 0.0) ** 2).sum(1)) + np.minimum(q.max(1), 0.0) - radius


class Path:
    """A curved centre line with a forward and a side axis at every point; u runs along it."""

    def __init__(self, u, centre, front, side, along=None):
        self.u, self.c, self.f, self.s = u, centre, front, side
        self.t = unit(np.gradient(centre, axis=0)) if along is None else along
        self.step = u[1] - u[0]

    def part(self, low, high):
        keep = (self.u >= low - self.step) & (self.u <= high + self.step)
        return Path(self.u[keep], self.c[keep], self.f[keep], self.s[keep], self.t[keep])

    def spot(self, u):
        x = np.clip((u - self.u[0]) / self.step, 0, len(self.u) - 1.0001)
        i = x.astype(int)
        return i, (x - i)[:, None]

    def at(self, u):
        """Centre, direction, forward and side axis at u."""
        i, h = self.spot(u)
        return [a[i] * (1 - h) + a[i + 1] * h for a in (self.c, self.t, self.f, self.s)]

    def point(self, u, f=0.0, s=0.0):
        """One point: u along the line, f in front of it and s to its left."""
        c, _, ef, es = (a[0] for a in self.at(vec(u)))
        return c + ef * f + es * s

    def find(self, p):
        """The nearest place on the line for every point, and the offsets from it along (t, f, s)."""
        ab = np.diff(self.c, axis=0)
        h = np.clip((p @ ab.T - (self.c[:-1] * ab).sum(1)) / (ab * ab).sum(1), 0.0, 1.0)
        gap = p[:, None] - (self.c[:-1] + h[..., None] * ab)
        i = (gap * gap).sum(-1).argmin(1)
        rows = np.arange(len(p))
        u = self.u[0] + (i + h[rows, i]) * self.step
        _, t, f, s = self.at(u)
        gap = gap[rows, i]
        return u, (gap * t).sum(1), (gap * f).sum(1), (gap * s).sum(1)

    def put(self, u, a, f, s):
        """The inverse of find: from offsets to points."""
        c, et, ef, es = self.at(u)
        return c + et * a[:, None] + ef * f[:, None] + es * s[:, None]


class Loft:
    """A soft tube: oval sections (front, back and side radius) along a path. Bodies and clothes are lofts."""

    def __init__(self, path, rows, power=2.0):
        rows = np.array(rows, float)
        self.line, self.power = path.part(rows[0, 0], rows[-1, 0]), power
        self.radii = table(rows, self.line.u)

    def measure(self, u, a, f, s):
        """Distance to the surface and the outward direction (f, s) for places found on the line."""
        i, h = self.line.spot(u)
        r = self.radii[i] * (1 - h) + self.radii[i + 1] * h
        rf, rs = np.where(f > 0, r[:, 0], r[:, 1]), r[:, 2]
        ra, e = 0.6 * rs, self.power
        qf, qs, qa = np.abs(f) / rf, np.abs(s) / rs, np.abs(a) / ra
        k = np.maximum((qf**e + qs**e + qa**e) ** (1 / e), 1e-6)
        gf, gs, ga = (qf / k) ** (e - 1) / rf, (qs / k) ** (e - 1) / rs, (qa / k) ** (e - 1) / ra
        size = np.maximum(np.sqrt(gf * gf + gs * gs + ga * ga), 1e-6)
        return (k - 1) / size, np.copysign(gf, f) / size, np.copysign(gs, s) / size

    def __call__(self, p):
        return self.measure(*self.line.find(p))[0]


def union(fields, k):
    def field(p):
        d = fields[0](p)
        for other in fields[1:]:
            d = blend(d, other(p), k)
        return d

    return field


# ---------------------------------------------------------------- meshes


class Shell:
    """A quad mesh as arrays, with named data per vertex."""

    def __init__(self, verts, quads, **data):
        self.v, self.q, self.data = verts, quads, data

    def edges(self):
        """Every edge once, and the number of faces on it."""
        e = np.sort(np.concatenate([self.q[:, (i, (i + 1) % 4)] for i in range(4)]), axis=1)
        return np.unique(e, axis=0, return_counts=True)

    def rim(self):
        """Which vertices lie on an open edge."""
        e, count = self.edges()
        mask = np.zeros(len(self.v), bool)
        mask[e[count == 1].ravel()] = True
        return mask

    def keep(self, faces):
        """Only the given faces, without the vertices nobody uses any more."""
        q = self.q[faces]
        used = np.zeros(len(self.v), bool)
        used[q.ravel()] = True
        index = np.cumsum(used) - 1
        return Shell(self.v[used], index[q], **{k: d[used] for k, d in self.data.items()})

    def average(self, edges):
        """The middle of every vertex's neighbours."""
        (i, j), n = edges.T, len(self.v)
        count = np.bincount(edges.ravel(), minlength=n)
        total = [np.bincount(i, self.v[j, k], n) + np.bincount(j, self.v[i, k], n) for k in range(3)]
        return np.stack(total, 1) / np.maximum(count, 1)[:, None]


def gradient(field, p, e=0.002):
    return np.stack([field(p + d) - field(p - d) for d in np.eye(3) * e], 1) / (2 * e)


def onto(field, p):
    """Moves points to the zero level of a field."""
    g = gradient(field, p)
    return p - g * (field(p) / np.maximum((g * g).sum(1), 0.05))[:, None]


def surface(field, low, high, cell):
    """Meshes the zero level of a field with even quads (surface nets)."""
    axes = [np.arange(a, b + cell, cell) for a, b in zip(low, high)]
    grid = np.stack(np.meshgrid(*axes, indexing="ij"), -1)
    d = _sample(field, grid, cell)
    corners = list(np.ndindex(2, 2, 2))
    at = {c: d[tuple(slice(o, n - 1 + o) for o, n in zip(c, d.shape))] for c in corners}
    count = sum((at[c] < 0).astype(int) for c in corners)
    cells = np.argwhere((count > 0) & (count < 8))
    value = {c: at[c][tuple(cells.T)] for c in corners}
    total, crossings = np.zeros((len(cells), 3)), np.zeros(len(cells))
    for a in corners:
        for axis in range(3):
            if a[axis] == 0:
                b = tuple(1 if i == axis else c for i, c in enumerate(a))
                cross = (value[a] < 0) != (value[b] < 0)
                point = np.tile(vec(*a), (len(cells), 1))
                point[:, axis] = np.where(cross, value[a] / np.where(cross, value[a] - value[b], 1.0), 0.0)
                total += point * cross[:, None]
                crossings += cross
    index = np.full([n - 1 for n in d.shape], -1)
    index[tuple(cells.T)] = np.arange(len(cells))
    shell = Shell(np.asarray(low) + (cells + total / crossings[:, None]) * cell, _quads(d < 0, index))
    edges = shell.edges()[0]
    for _ in range(3):  # evens out the quads without leaving the surface
        shell.v = onto(field, shell.v + 0.6 * (shell.average(edges) - shell.v))
    return shell


def _sample(field, grid, cell, step=4):
    """The field on a grid. Blocks far from the surface only get one look at their middle."""
    index = [np.minimum(np.arange(0, n, step) + step // 2, n - 1) for n in grid.shape[:3]]
    middle = grid[np.ix_(*index)]
    d = field(middle.reshape(-1, 3)).reshape(middle.shape[:3])
    for axis, n in enumerate(grid.shape[:3]):
        d = np.take(np.repeat(d, step, axis), range(n), axis)
    near = np.abs(d) < 1.4 * step * cell
    points = grid[near]
    d[near] = np.concatenate([field(part) for part in np.array_split(points, len(points) // 20000 + 1)])
    return d


def _quads(inside, index):
    """One quad around every grid edge that crosses the surface."""
    quads = []
    for axis in range(3):
        a, b = (axis + 1) % 3, (axis + 2) % 3
        first = np.take(inside, range(inside.shape[axis] - 1), axis)
        at = np.argwhere(first != np.take(inside, range(1, inside.shape[axis]), axis))
        at = at[(at[:, a] > 0) & (at[:, b] > 0) & (at[:, a] < index.shape[a]) & (at[:, b] < index.shape[b])]
        ring = []
        for da, db in ((1, 1), (0, 1), (0, 0), (1, 0)):
            c = at.copy()
            c[:, a] -= da
            c[:, b] -= db
            ring.append(index[tuple(c.T)])
        ring = np.stack(ring, 1)
        quads.append(np.where(first[tuple(at.T)][:, None], ring, ring[:, ::-1]))
    return np.concatenate(quads)


def cut(shell, field, cell):
    """Removes the part where the field is negative and draws the new edge exactly along its zero line."""
    shell = shell.keep((field(shell.v)[shell.q] > 0).any(1))
    move = shell.rim() & (np.abs(field(shell.v)) < 1.6 * cell)
    shell.v[move] = onto(field, shell.v[move])
    return shell


def slit(shell, field, where):
    """Opens the mesh along the zero line of a field, so that both edges can move apart."""
    n, q = len(shell.v), shell.q.copy()
    low, front = where[q].all(1), field(shell.v)[q].mean(1) > 0
    seen = []
    for faces in (low & front, low & ~front, ~low):
        mask = np.zeros(n, bool)
        mask[q[faces].ravel()] = True
        seen.append(mask)
    shared = np.flatnonzero(seen[0] & seen[1] & ~seen[2])
    v = shell.v.copy()
    v[shared] = onto(field, v[shared])
    twin = np.arange(n)
    twin[shared] = n + np.arange(len(shared))
    q[low & ~front] = twin[q[low & ~front]]
    return Shell(np.concatenate((v, v[shared])), q)


def strips(rows, closed=True):
    """Quads between rows of points; every row is a closed ring unless told otherwise."""
    n, m = len(rows[0]), len(rows)
    i, j = np.meshgrid(np.arange(m - 1), np.arange(n if closed else n - 1), indexing="ij")
    i, j = i.ravel(), j.ravel()
    k = (j + 1) % n
    return Shell(np.concatenate(rows), np.stack((i * n + j, i * n + k, (i + 1) * n + k, (i + 1) * n + j), 1))


def rod(points, radii, n=12):
    """A tube through points, one radius each."""
    points = np.asarray(points, float)
    along = unit(np.gradient(points, axis=0))
    side = unit(np.cross(along, vec(0.11, 0.17, 1.0) if abs(along[0][2]) < 0.9 else vec(1.0, 0.1, 0.0)))
    up = np.cross(along, side)
    angle = np.linspace(0, 2 * math.pi, n, endpoint=False)
    c, s = np.cos(angle)[:, None], np.sin(angle)[:, None]
    return strips([p + (a * c + b * s) * r for p, a, b, r in zip(points, side, up, radii)])


def box(axes, centre, half):
    """A plain box; `axes` holds its directions in the columns."""
    corners = np.array(list(np.ndindex(2, 2, 2)), float) * 2 - 1
    quads = ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3))
    return Shell(np.asarray(centre) + (corners * half) @ np.asarray(axes).T, np.array(quads))


def join(*shells):
    count = np.cumsum([0] + [len(s.v) for s in shells])
    quads = np.concatenate([s.q + n for s, n in zip(shells, count)])
    return Shell(np.concatenate([s.v for s in shells]), quads)


def spline(points, count):
    """A smooth line through points, sampled evenly."""
    p = np.asarray(points, float)
    p = np.concatenate((2 * p[:1] - p[1:2], p, 2 * p[-1:] - p[-2:-1]))
    t = np.linspace(0, len(points) - 1.0001, 12 * len(points))
    i, h = t.astype(int), (t % 1.0)[:, None]
    fine = hermite(h, p[i + 1], p[i + 2], (p[i + 2] - p[i]) / 2, (p[i + 3] - p[i + 1]) / 2)
    way = np.concatenate(([0.0], np.cumsum(np.linalg.norm(np.diff(fine, axis=0), axis=1))))
    return np.stack([np.interp(np.linspace(0, way[-1], count), way, fine[:, k]) for k in range(3)], 1)


# ---------------------------------------------------------------- bodies


# Tables of the flesh: position, then front, back and side radius.
# Trunk: metres above the hip joints. Legs: 0 hip, 1 knee, 2 ankle. Arms: 0 shoulder, 1 elbow, 2 wrist.
TRUNK = {
    "man": (
        (-0.11, 0.055, 0.065, 0.095), (-0.06, 0.084, 0.102, 0.146), (-0.01, 0.094, 0.119, 0.162),
        (0.04, 0.100, 0.117, 0.163), (0.09, 0.105, 0.106, 0.157), (0.14, 0.107, 0.093, 0.149),
        (0.19, 0.108, 0.087, 0.144), (0.24, 0.110, 0.088, 0.147), (0.29, 0.116, 0.093, 0.155),
        (0.34, 0.119, 0.099, 0.163), (0.39, 0.112, 0.103, 0.165), (0.43, 0.096, 0.100, 0.152),
        (0.46, 0.080, 0.093, 0.128), (0.49, 0.066, 0.081, 0.098), (0.52, 0.056, 0.068, 0.075),
        (0.55, 0.052, 0.060, 0.061), (0.60, 0.050, 0.056, 0.058),
    ),
    "woman": (
        (-0.11, 0.055, 0.065, 0.095), (-0.06, 0.086, 0.108, 0.150), (-0.01, 0.095, 0.128, 0.170),
        (0.04, 0.099, 0.122, 0.170), (0.09, 0.099, 0.105, 0.158), (0.14, 0.094, 0.088, 0.139),
        (0.19, 0.091, 0.078, 0.127), (0.24, 0.096, 0.077, 0.127), (0.29, 0.112, 0.080, 0.133),
        (0.33, 0.124, 0.084, 0.137), (0.37, 0.116, 0.088, 0.139), (0.41, 0.092, 0.088, 0.133),
        (0.44, 0.076, 0.083, 0.115), (0.47, 0.060, 0.072, 0.086), (0.50, 0.050, 0.060, 0.063),
        (0.53, 0.046, 0.053, 0.052), (0.60, 0.044, 0.050, 0.050),
    ),
}
LEG = (
    (0.0, 0.085, 0.088, 0.086), (0.25, 0.086, 0.084, 0.082), (0.5, 0.080, 0.072, 0.073), (0.75, 0.069, 0.060, 0.062),
    (0.95, 0.060, 0.050, 0.055), (1.05, 0.056, 0.052, 0.053), (1.2, 0.047, 0.066, 0.055), (1.35, 0.043, 0.071, 0.056),
    (1.6, 0.037, 0.054, 0.045), (1.8, 0.033, 0.040, 0.036), (2.0, 0.034, 0.038, 0.034),
)
ARM = (
    (0.0, 0.054, 0.056, 0.055), (0.2, 0.051, 0.053, 0.050), (0.5, 0.046, 0.046, 0.042), (0.85, 0.038, 0.038, 0.039),
    (1.0, 0.036, 0.040, 0.040), (1.2, 0.040, 0.039, 0.040), (1.5, 0.034, 0.033, 0.034), (1.8, 0.025, 0.025, 0.029),
    (2.0, 0.021, 0.021, 0.028),
)
FOOT = (
    (0, 0.050, 0.034, 0.036), (0.4, 0.050, 0.030, 0.037), (1, 0.032, 0.026, 0.047), (1.6, 0.026, 0.022, 0.042),
    (2, 0.018, 0.018, 0.030),
)
# The spine from the side: height above the hip joints, forward offset
SPINE = np.array((
    (-0.70, 0.0), (-0.11, -0.010), (0.0, -0.014), (0.09, -0.008), (0.16, 0.0), (0.24, -0.002), (0.33, -0.013),
    (0.42, -0.024), (0.50, -0.025), (0.60, -0.014),
))
NECK, SHOULDER = 0.53, 0.430  # their roots on the spine


class Build:
    """Proportions and flesh of one figure."""

    thigh, shank, upper, fore = 0.4165, 0.418, 0.295, 0.250

    def __init__(self, sex="man", girth=1.0, belly=0.0):
        man = sex == "man"
        self.hip, self.shoulder = (0.088, 0.170) if man else (0.090, 0.152)
        self.head, self.neck = (1.0, 0.058) if man else (0.965, 0.049)
        self.hand = 1.0 if man else 0.92
        self.trunk, self.leg, self.arm = (np.array(rows, float) for rows in (TRUNK[sex], LEG, ARM))
        self.trunk[:, 1:] *= 1 + (girth - 1) * smooth(0.50, 0.40, self.trunk[:, :1])
        self.trunk[:, 1] += belly * np.exp(-(((self.trunk[:, 0] - 0.13) / 0.10) ** 2))
        self.leg[:, 1:] *= 1 + (girth - 1) * 0.6
        self.arm[:, 1:] *= (1.0 if man else 0.87) * (1 + (girth - 1) * 0.6)


class Pose(dict):
    """Joint directions of a figure. Two poses can be mixed, which carries the clothes from rest into action."""

    def toward(self, other, t):
        mixed = Pose()
        for key, a in self.items():
            value = a + (other[key] - a) * t
            if key in ("pelvis", "chest", "head", "foot", "hand"):
                value = square(value)
            elif key in ("thigh", "shank", "upper", "fore", "knee", "elbow"):
                value = unit(value)
            mixed[key] = value
        return mixed


class Body:
    """Joints, centre lines and flesh of a posed figure."""

    def __init__(self, pose, build):
        self.pose, self.build = pose, build
        chest, pelvis = pose["chest"], pose["pelvis"]
        trunk = _spine(pose)
        self.shoulder = [
            trunk.point(SHOULDER) + chest @ (vec(0.010, SIDE[i] * build.shoulder, 0) + pose["shoulders"][i])
            for i in (0, 1)
        ]
        self.elbow = [self.shoulder[i] + pose["upper"][i] * build.upper for i in (0, 1)]
        self.wrist = [self.elbow[i] + pose["fore"][i] * build.fore for i in (0, 1)]
        self.hip = [pose["hips"] + pelvis @ vec(0, SIDE[i] * build.hip, 0) for i in (0, 1)]
        self.knee = [self.hip[i] + pose["thigh"][i] * build.thigh for i in (0, 1)]
        self.ankle = [self.knee[i] + pose["shank"][i] * build.shank for i in (0, 1)]
        self.neck = square(0.6 * chest + 0.4 * pose["head"])
        self.head = (trunk.point(NECK) + self.neck @ vec(0.036, 0, 0.100)
                     + pose["head"] @ vec(0.012, 0, 0.035) * build.head)
        self.path = {"trunk": trunk}
        for i in (0, 1):
            self.path[f"arm{i}"] = _limb(self.shoulder[i], self.elbow[i], self.wrist[i], pose["elbow"][i])
            self.path[f"leg{i}"] = _limb(self.hip[i], self.knee[i], self.ankle[i], pose["knee"][i])
        self._solids = {}

    def solid(self, name):
        """A part of the body as a tube that clothes can rest on."""
        if name not in self._solids:
            i = int(name[-1]) if name[-1].isdigit() else 0
            kind = name.rstrip("01")
            if kind in ("arm", "leg"):
                made = Loft(self.path[name], getattr(self.build, kind))
            else:
                made = {"trunk": self._trunk, "yoke": self._yoke, "foot": self._foot, "neck": self._neck}[kind](i)
            self._solids[name] = made
        return self._solids[name]

    def _trunk(self, _):
        return Loft(self.path["trunk"], self.build.trunk, power=2.3)

    def _yoke(self, i):
        """The slope from the neck to the shoulder."""
        r, k = self.build.arm[0][1], self.build.neck / 0.058
        root = self.path["trunk"].point(0.476, s=SIDE[i] * 0.035 * k)
        line = _straight(root, self.shoulder[i], self.pose["chest"][:, 0])
        return Loft(line, ((0, 0.044 * k, 0.052 * k, 0.047 * k), (1, r, r + 0.002, r)))

    def _neck(self, _):
        r = self.build.neck
        root, top = self.path["trunk"].point(0.46), self.head - self.pose["head"] @ vec(0.02, 0, 0.03)
        return Loft(_straight(root, top, self.neck[:, 0]), ((0, r * 1.1, r * 1.1, r * 1.1), (1, r, r, r)))

    def _foot(self, i):
        m, ankle = self.pose["foot"][i], self.ankle[i]
        joint = vec(BALL, 0, -0.058)
        tip = joint + turn(0, 0, -self.pose["toes"][i]) @ vec(0.062, 0, -0.004)
        heel, joint, tip = (ankle + m @ p for p in (vec(-0.045, 0, -0.048), joint, tip))
        return Loft(_limb(heel, joint, tip, m[:, 1], 15, 0.2), FOOT)


def _straight(a, b, front, count=7):
    along = unit(b - a)
    front = unit(front - along * (along @ front))
    u = np.linspace(0, 1, count)
    return Path(u, a + (b - a) * u[:, None], np.tile(front, (count, 1)), np.tile(np.cross(along, front), (count, 1)))


def _limb(a, b, c, side, count=25, soft=0.16):
    """A path a-b-c with a rounded corner; u is 0 at a, 1 at b and 2 at c, and runs a little past both ends."""
    u = np.linspace(-0.25, 2.25, count)
    centre = np.where(u[:, None] < 1, a + (b - a) * u[:, None], b + (c - b) * (u[:, None] - 1))
    near = np.abs(u - 1) < soft
    v = ((u[near] - 1 + soft) / (2 * soft))[:, None]
    centre[near] = (1 - v) ** 2 * (b - (b - a) * soft) + 2 * v * (1 - v) * b + v * v * (b + (c - b) * soft)
    t = unit(np.gradient(centre, axis=0))
    s = unit(side - t * (t @ side)[:, None])
    return Path(u, centre, np.cross(t, s), s, t)


def _spine(pose):
    """The centre line of the trunk, bending from the pelvis to the chest. It runs on below as a skirt would."""
    u = np.linspace(-0.70, 0.62, 67)
    x = np.interp(u, SPINE[:, 0], SPINE[:, 1])
    x = np.convolve(np.pad(x, 2, mode="edge"), vec(1, 2, 3, 2, 1) / 9, "valid")
    mix = smooth(0.06, 0.34, u)[:, None, None]
    frame = square(pose["pelvis"] * (1 - mix) + pose["chest"] * mix)
    along = np.stack((np.gradient(x, u), np.zeros_like(u), np.ones_like(u)), 1)
    centre = np.cumsum(np.einsum("nij,nj->ni", frame, along) * (u[1] - u[0]), axis=0)
    zero = int(round(0.70 / (u[1] - u[0])))
    centre += pose["hips"] + pose["pelvis"] @ vec(x[zero], 0, 0) - centre[zero]
    return Path(u, centre, frame[:, :, 0], frame[:, :, 1])


# ---------------------------------------------------------------- poses


def elbow_axis(upper, fore):
    return unit(np.cross(fore, upper))


def hand_axes(fingers, back, i):
    """The hand's own axes: towards the fingers, out of the back of the hand, towards the thumb."""
    along = unit(np.asarray(fingers, float))
    back = np.asarray(back, float)
    back = unit(back - along * (along @ back))
    return np.stack((along, back, np.cross(along, back) * SIDE[i]), -1)


def reach(root, target, first, second, bend):
    """Directions of two bones from root to target, folding towards `bend`. Out of reach means a straight limb."""
    d = target - root
    length = min(np.linalg.norm(d), (first + second) * 0.9995)
    d = unit(d)
    side = unit(bend - d * (d @ bend))
    c = (first**2 + length**2 - second**2) / (2 * first * length)
    a = d * c + side * math.sqrt(max(0.0, 1 - c * c))
    return a, unit(d * length - a * first)


def grasp(pose, build, i, wrist, elbow, fingers=None, back=None):
    """Bends arm i to put the wrist at a point. `elbow` is where the elbow goes, `back` where the hand's back faces."""
    root = Body(pose, build).shoulder[i]
    a, b = reach(root, np.asarray(wrist, float), build.upper, build.fore, np.asarray(elbow, float))
    pose["upper"][i], pose["fore"][i], pose["elbow"][i] = a, b, elbow_axis(a, b)
    pose["hand"][i] = hand_axes(b if fingers is None else fingers, (0.3, SIDE[i], 0) if back is None else back, i)


def upright(hips, pelvis=(0, 0, 0), chest=(0, 0, 0), head=(0, 0, 0)):
    """The start of any pose: trunk and head in place, arms and legs a little apart as in a fitting room."""
    arms = np.array([unit(vec(0.0, side * 0.62, -0.78)) for side in SIDE])
    fores = np.array([unit(vec(0.18, side * 0.56, -0.80)) for side in SIDE])
    legs = np.array([unit(vec(0.0, side * 0.10, -1.0)) for side in SIDE])
    return Pose(
        hips=vec(*hips), pelvis=turn(*pelvis), chest=turn(*chest), head=turn(*head), shoulders=np.zeros((2, 3)),
        thigh=legs, shank=legs.copy(), knee=np.array(((0.0, 1.0, 0.0),) * 2), foot=np.stack((turn(-6), turn(6))),
        toes=np.zeros(2), upper=arms, fore=fores, elbow=np.array([elbow_axis(a, f) for a, f in zip(arms, fores)]),
        hand=np.stack([hand_axes(f, (0.75, SIDE[i], 0), i) for i, f in enumerate(fores)]),
    )


def plant(pose, build, i, ankle, out=6.0, pitch=0.0, bend=0.0):
    """Puts foot i with its ankle at a point, toes turned out, and bends the leg to match."""
    facing = turn(SIDE[i] * out)
    root = pose["hips"] + pose["pelvis"] @ vec(0, SIDE[i] * build.hip, 0)
    pose["thigh"][i], pose["shank"][i] = reach(root, np.asarray(ankle, float), build.thigh, build.shank, facing[:, 0])
    pose["knee"][i], pose["foot"][i], pose["toes"][i] = facing[:, 1], facing @ turn(0, 0, -pitch), bend


def hang(pose, i, lift=4.0, bend=16.0, out=8.0, inward=0.10):
    """Lets arm i hang: raised forward by `lift` degrees with the elbow bent by `bend`."""
    a, b = math.radians(lift), math.radians(lift + bend)
    upper = unit(vec(math.sin(a), SIDE[i] * math.sin(math.radians(out)), -math.cos(a)))
    fore = unit(vec(math.sin(b), -SIDE[i] * inward, -math.cos(b)))
    pose["upper"][i], pose["fore"][i], pose["elbow"][i] = upper, fore, elbow_axis(upper, fore)
    pose["hand"][i] = hand_axes(fore - vec(0.05, 0, 0.05), (0.75, SIDE[i], 0.1), i)


# Foot pitch over a cycle that starts with the heel touching down (degrees, toes up is positive)
PITCH = (
    (0.0, 18), (0.04, 9), (0.085, 0), (0.20, 0), (0.34, 0), (0.42, -8), (0.50, -25), (0.56, -42), (0.62, -59),
    (0.66, -64), (0.72, -53), (0.79, -27), (0.86, -3), (0.92, 11), (0.97, 18),
)
LIFT = ((0.665, 0.212), (0.71, 0.218), (0.78, 0.182), (0.85, 0.136), (0.92, 0.116), (0.97, 0.106))  # swinging ankle
STANCE = 0.62  # share of the cycle a foot is on the ground
LEAD = 0.232  # the ankle passes under the hip this long after the heel lands
ANKLE = 0.085  # ankle joint above the ground, sole included
HEEL, BALL, TOE = -0.062, 0.122, 0.200  # along the foot, from the ankle
TOE_BEND = 32.0


def _roll(degrees, x, z):
    a = math.radians(degrees)
    return vec(math.cos(a) * x - math.sin(a) * z, math.sin(a) * x + math.cos(a) * z)


def rolled(pitch):
    """How far the ankle (forward, up) moves when a flat foot rolls on: over the heel, or the ball and the toes."""
    if pitch >= 0:
        return vec(HEEL, 0) + _roll(pitch, -HEEL, ANKLE)
    toes = _roll(pitch + min(-pitch, TOE_BEND), BALL - TOE, 0.0)
    return vec(TOE, 0) + toes + _roll(pitch, -BALL, ANKLE)


def _planted(p):
    """Ankle (x, z) of the foot on the ground, relative to the hips."""
    return rolled(curve(PITCH, p)) + ((LEAD - p) * STRIDE, 0)


def step(p):
    """Ankle (x, z) relative to the hips, foot pitch and toe bend at phase p of that leg's own cycle."""
    p %= 1.0
    pitch = curve(PITCH, p)
    if p <= STANCE:
        return _planted(p), pitch, min(max(-pitch, 0.0), TOE_BEND)
    e, span = 1e-3, 1 - STANCE
    t = (p - STANCE) / span
    off, on = _planted(STANCE), _planted(0.0)
    away, near = (off - _planted(STANCE - e)) / e, (_planted(e) - on) / e
    x = hermite(t, off[0], on[0], away[0] * span, near[0] * span)
    z = curve(((0.0, on[1]), (STANCE, off[1])) + LIFT, p)
    return vec(x, z), pitch, TOE_BEND * (1 - min(1.0, t / 0.35)) ** 2


def stand_on(pose, build, i, x, y, out=8.0, pitch=0.0):
    """Puts foot i on the ground; with a negative pitch the heel is up and the foot rests on the ball and toes."""
    forward, up = rolled(pitch)
    ankle = vec(x, y, up) + turn(SIDE[i] * out)[:, 0] * forward
    plant(pose, build, i, ankle, out, pitch, min(max(-pitch, 0.0), TOE_BEND))


def walk(phase, build, look=(0, 0, 4), swing=16.0, elbow=21.0, out=7.0, tuck=0.10, lean=4.5, toes=3.0, hold=None):
    """The pose at a phase of the walk; the right heel touches down at 0. `hold` may take over an arm."""
    a = 2 * math.pi * phase
    pose = upright(
        (0.0, -0.018 * math.cos(a - 1.9), 0.8955 + 0.013 * math.cos(2 * a - 3.456)),
        (5.0 * math.cos(a), -3.2 * math.sin(a + 0.5), 4.5),
        (-4.5 * math.cos(a - 0.15), 1.6 * math.sin(a + 0.4), lean), look,
    )
    for i in (0, 1):
        (x, z), pitch, bend = step(phase + 0.5 * i)
        plant(pose, build, i, (x, SIDE[i] * 0.048, z), toes, pitch, bend)
        wave = SIDE[i] * math.cos(a - 0.12)  # the arms swing against the legs, and bend as they come forward
        hang(pose, i, 1.0 + swing * wave, elbow + 8.0 * wave, out, tuck * (1 + 0.6 * wave))
        pose["shoulders"][i] = (0.012 * wave, 0.0, -0.004)
    if hold:
        hold(pose, build)
    return pose


def hold_drawings(pose, build):
    """The right arm clamps a roll of drawings against the ribs."""
    trunk = _spine(pose)
    grasp(pose, build, 0, trunk.point(0.088, 0.165, -0.248), (-1.0, -0.55, -0.2), (0.80, 0.30, 0.32), (0.1, -0.6, -0.8))


def hold_strap(pose, build):
    """The right hand holds the strap of the bag in front of the shoulder."""
    trunk = _spine(pose)
    grasp(pose, build, 0, trunk.point(0.235, 0.150, -0.190), (-0.7, -0.35, -1.0), (0.10, 0.42, 0.90), (0.55, -0.8, 0.1))


# ---------------------------------------------------------------- cloth


CELL = 0.0135  # size of a cloth quad: a fold needs three or four of them
# Waves that folds grow from: length along the limb (metres), turns around it, shift
RINGS = ((0.074, 1, 0.3), (0.052, -1, 2.1), (0.110, 2, 4.0), (0.060, -2, 1.2))  # tilted, on sleeves and legs
FLUTES = ((0.55, 9, 0.4), (0.40, -7, 1.9), (0.30, 13, 3.3), (0.22, -4, 0.8))  # upright, on the trunk


def across(shell):
    """Pairs of vertices two steps apart in a straight line. Keeping them apart is the stiffness of the cloth."""
    q, n = shell.q, len(shell.v)
    a, b = q.ravel(), np.roll(q, -1, 1).ravel()
    before, after = np.roll(q, 1, 1).ravel(), np.roll(q, -2, 1).ravel()
    order = np.argsort(a * n + b)
    keys = (a * n + b)[order]
    other = np.clip(np.searchsorted(keys, b * n + a), 0, len(keys) - 1)
    found = keys[other] == b * n + a
    pairs = np.sort(np.stack((before[found], after[order[other[found]]]), 1), 1)
    return np.unique(pairs[pairs[:, 0] != pairs[:, 1]], axis=0)


class Cloth:
    """A garment cut in the rest pose: threads that hardly stretch, buckle when pushed and rest on the body.

    `names` are the paths of the body that its tubes (`lofts`) follow."""

    def __init__(self, shell, lofts, names, crease=0.2, soft=0.03):
        self.shell, self.names = shell, names
        self.places = [loft.line.find(shell.v) for loft in lofts]
        gaps = np.stack([loft.measure(*place)[0] for loft, place in zip(lofts, self.places)])
        weights = np.exp(-(gaps - gaps.min(0)) / soft)
        self.weights = weights / weights.sum(0)  # how much each vertex follows each tube
        self.axes = [loft.line.at(place[0]) for loft, place in zip(lofts, self.places)]
        weft = shell.edges()[0]
        bias = np.concatenate((shell.q[:, (0, 2)], shell.q[:, (1, 3)]))
        bends = across(shell)
        self.pairs = np.concatenate((weft, bias, bends))
        self.stiff = np.concatenate((np.ones(len(weft)), np.full(len(bias), 0.35), np.full(len(bends), crease)))
        self.push_only = np.arange(len(self.pairs)) >= len(weft) + len(bias)
        n = len(shell.v)
        self.share = 1.55 / np.bincount(self.pairs.ravel(), np.repeat(self.stiff, 2), n)
        self.pins = np.zeros(n)
        self.lightness = 1.0  # how much the air moves it
        self.folds = 0.011  # depth of the waves its folds grow from
        self.leash = np.full(n, 0.03)  # how far a point may stray from where the body would carry it
        self.touch = []  # (name of a solid, vertices it can meet, gap it keeps)
        d = shell.v[self.pairs[:, 1]] - shell.v[self.pairs[:, 0]]
        self.cut = self.length = np.linalg.norm(d, axis=1)
        nearest = self.weights.argmax(0)[self.pairs[:, 0]]
        t = np.stack([axes[1] for axes in self.axes])[nearest, self.pairs[:, 0]]
        self.along = (t * d).sum(1) ** 2 / self.cut**2  # 1 for threads along the limb, 0 around it

    def u(self, name):
        """Position of every vertex along one of the tubes."""
        return self.places[self.names.index(name)][0]

    def limb(self, kind):
        """Position along whichever arm or leg a vertex belongs to; 0 on the trunk."""
        u = np.zeros(len(self.shell.v))
        for name, weights in zip(self.names, self.weights):
            if name.startswith(kind):
                u = np.where(weights > 0.5, self.u(name), u)
        return u

    def spare(self, along=1.0, around=1.0):
        """Makes the threads longer than the cut, per vertex, so that there is cloth to fold."""
        n = len(self.shell.v)
        along, around = (np.broadcast_to(v, n)[self.pairs].mean(1) for v in (along, around))
        self.length = self.cut * (around + (along - around) * self.along)

    def gather(self, name, rows):
        """Draws the garment in to a share of its girth, given as (u, share), as a belt or a cuff does."""
        k = self.names.index(name)
        u, a, f, s = self.places[k]
        share = np.interp(u, *np.array(rows, float).T)
        self.places[k] = (u, a, f * share, s * share)

    def seeds(self):
        """Shallow waves the folds grow from. They belong to the cut, so a walk keeps its folds."""
        move = np.zeros_like(self.shell.v)
        for name, (u, _, f, s), (_, _, front, side), w in zip(self.names, self.places, self.axes, self.weights):
            waves, scale = (FLUTES, 1.0) if name == "trunk" else (RINGS, 0.42)
            angle = np.arctan2(s, f)
            height = sum(np.sin(2 * math.pi * u * scale / length + turns * angle + shift + (name[-1] == "1"))
                         for length, turns, shift in waves)
            out = unit(front * f[:, None] + side * s[:, None])
            move += out * (w * height * self.folds / len(waves) ** 0.5)[:, None]
        return move * (1 - self.pins[:, None])

    def rests_on(self, solid, gap, where=None):
        """Makes the garment lie on a part of the body (by default only the cloth that follows that part)."""
        if where is None:
            where = self.weights[self.names.index(solid)] > 0.05
        self.touch.append((solid, np.flatnonzero(where), gap))
        return self

    def carried(self, body):
        """The garment moved along with the body like a glued-on skin."""
        return sum(w[:, None] * body.path[name].put(*place)
                   for place, w, name in zip(self.places, self.weights, self.names))

    def relax(self, x):
        """One pass over all threads (Jacobi position-based dynamics)."""
        i, j = self.pairs.T
        d = x[j] - x[i]
        now = np.sqrt((d * d).sum(1)) + 1e-9
        off = now - self.length
        off[self.push_only] = np.minimum(off[self.push_only], 0.0)
        d *= (off / now * self.stiff * 0.5)[:, None]
        n = len(x)
        for k in range(3):
            x[:, k] += (np.bincount(i, d[:, k], n) - np.bincount(j, d[:, k], n)) * self.share


def drape(cloth, bodies, sweeps=14, weight=0.0007, wind=0.0, grip=0.35):
    """Carries a garment through a series of bodies, starting from the rest pose, and lets it hang."""
    x = cloth.shell.v.copy()
    glued, speed = x.copy(), np.zeros_like(x)
    x += cloth.seeds()
    free = 1 - cloth.pins[:, None]
    for body in bodies:
        target = cloth.carried(body)
        start = x + target - glued
        glued = target
        speed = np.clip((speed - (wind * cloth.lightness, 0, weight)) * 0.85, -0.012, 0.012)
        x = start + speed * free
        contacts = [_Contact(cloth, body, x, *touch) for touch in cloth.touch]
        for sweep in range(sweeps):
            cloth.relax(x)
            if sweep % 4 == 3:
                for contact in contacts:
                    contact.push(x, start, grip)
            stray = x - target
            far = np.maximum(np.sqrt((stray * stray).sum(1)) / cloth.leash, 1.0)[:, None]
            x = target + stray / far * free
        speed = x - start
    return x


class _Contact:
    """Keeps some vertices of a garment outside one part of the body."""

    def __init__(self, cloth, body, x, name, who, gap):
        self.solid, self.who, self.gap = body.solid(name), who, gap
        # Cloth that follows this very limb already knows where along it it sits
        self.u = cloth.u(name)[who] if name in cloth.names else self.solid.line.find(x[who])[0]
        self.c, self.t, self.f, self.s = self.solid.line.at(self.u)
        ends = self.solid.line.u
        self.end = (self.u <= ends[0]) | (self.u >= ends[-1])

    def push(self, x, start, grip):
        d = x[self.who] - self.c
        a = np.where(self.end, (d * self.t).sum(1), 0.0)
        away, nf, ns = self.solid.measure(self.u, a, (d * self.f).sum(1), (d * self.s).sum(1))
        hit = np.flatnonzero(away < self.gap)
        deep, who = (self.gap - away)[hit], self.who[hit]
        x[who] += self.f[hit] * (deep * nf[hit])[:, None] + self.s[hit] * (deep * ns[hit])[:, None]
        x[who] += (start[who] - x[who]) * grip


# ---------------------------------------------------------------- clothes


def grown(rows, *ease):
    """Rows of a tube with the ease of a garment added, given as (u, ease) pairs."""
    rows, ease = np.array(rows, float), np.array(ease, float)
    rows[:, 1:] += np.interp(rows[:, 0], ease[:, 0], ease[:, 1])[:, None]
    return rows


def seat(build):
    """The trunk for loose clothes: they do not follow it inwards below the hips."""
    rows = build.trunk.copy()
    low = rows[:, 0] < 0.04
    rows[low, 1:] = np.maximum(rows[low, 1:], table(rows, vec(0.04)))
    return rows


def trousers(rest, build, waist=0.100, knee=0.073, hem=0.064, length=2.09, ease=0.011, stack=1.12, shoe=0.004):
    """Trousers with the waistband at `waist` above the hips. `length` 2 ends at the ankle joint."""
    top, mid = build.leg[0][1:] + ease, build.leg[2][1:] + ease
    legs = np.array((
        (-0.1, *top), (0.0, *top), (0.25, *(top * 0.65 + mid * 0.35 + 0.002)), (0.5, *mid),
        (1.0, knee, knee, knee * 0.96), (1.5, hem + 0.004, hem + 0.010, hem + 0.004), (2.3, hem, hem + 0.008, hem),
    ))
    trunk = grown(build.trunk, (0.0, 0.009), (0.08, 0.006), (0.14, 0.005))
    lofts = [Loft(rest.path["trunk"], trunk, 2.3)] + [Loft(rest.path[f"leg{i}"], legs) for i in (0, 1)]
    hips = rest.pose["hips"][2]
    shell = surface(union(lofts, 0.05), (-0.26, -0.42, -0.04), (0.28, 0.42, hips + waist + 0.05), CELL)
    shell = cut(shell, lambda p: hips + waist - p[:, 2], CELL)
    end, along = (a[0] for a in rest.path["leg1"].at(vec(length))[:2])
    shell = cut(shell, lambda p: (end - both(p)) @ along, CELL)
    cloth = Cloth(shell, lofts, ("trunk", "leg0", "leg1"))
    leg, z = cloth.limb("leg"), shell.v[:, 2]
    cloth.spare(np.interp(leg, (0.0, 0.3, 0.9, 1.1, 1.55, 1.85, 2.1), (1.0, 1.01, 1.03, 1.03, 1.02, stack, stack)))
    cloth.pins = smooth(hips + waist - 0.05, hips + waist - 0.02, z)
    cloth.leash = np.interp(z, (0.0, 0.5, 1.0), (0.05, 0.045, 0.025))
    cloth.rests_on("trunk", 0.003)
    for i in (0, 1):
        mine = shell.v[:, 1] * SIDE[i] > 0
        cloth.rests_on(f"leg{i}", 0.004).rests_on(f"leg{i}", shoe, mine & (leg > 1.75))
        cloth.rests_on(f"foot{i}", 0.006, mine & (z < 0.25))
    return cloth


def shirt(rest, build, cuff=0.74, hem=-0.07, tucked=False, ease=1.0, sleeve=0.021, roll=0.80, full=1.07):
    """A shirt. `cuff` is where the sleeve ends (1 elbow, 2 wrist), `hem` the height above the hips."""
    trunk = grown(seat(build), (-0.2, 0.034 * ease), (0.0, 0.026 * ease), (0.10, 0.030 * ease), (0.17, 0.040 * ease),
                  (0.26, 0.034 * ease), (0.36, 0.020), (0.43, 0.012), (0.6, 0.010))
    arm = grown(build.arm, (0.0, 0.014), (0.3, sleeve * 0.9), (0.9, sleeve), (1.2, sleeve * 0.95), (2.0, sleeve * 0.7))
    shell, lofts = _top(rest, trunk, arm, cuff, hem)
    cloth = Cloth(shell, lofts, ("trunk", "arm0", "arm1"))
    height, arms = shell.v[:, 2] - rest.pose["hips"][2], cloth.limb("arm")
    cloth.pins = 0.9 * _neckline(rest, shell.v)
    spare = np.interp(arms, (0.1, 0.5, 0.9, 1.3), (1.01, 1.06, 1.10, 1.10))
    body = np.full(len(arms), 1.02)
    if tucked:
        cloth.pins = np.maximum(cloth.pins, smooth(hem + 0.045, hem + 0.02, height))
        cloth.gather("trunk", ((hem + 0.02, 0.82), (hem + 0.05, 0.84), (hem + 0.115, 1.0)))
        body = np.interp(height, (hem + 0.03, hem + 0.07, 0.30, 0.36), (1.14, 1.14, 1.05, 1.01))
    if cuff > 1:
        for name in ("arm0", "arm1"):
            cloth.gather(name, ((cuff - 0.25, 1.0), (cuff - 0.08, roll), (cuff, roll)))
        cloth.pins = np.maximum(cloth.pins, 0.8 * smooth(cuff - 0.12, cuff - 0.04, arms))
    around = np.interp(height, (0.36, 0.46), (full, 1.0))
    cloth.spare(np.where(arms > 0, spare, body), np.where(arms > 0, 1 + (full - 1) * 0.5, around))
    cloth.leash = np.interp(height, (-0.1, 0.1, 0.4), (0.055, 0.045, 0.026))
    _on_shoulders(cloth, rest, 0.006)
    if not tucked:
        _over_trousers(cloth, rest, 0.018)
    return cloth


def _top(rest, trunk, arm, cuff, hem, neck=0.538):
    """Body and sleeves in one piece, cut at the hem, the neck and both cuffs."""
    lofts = [Loft(rest.path["trunk"], trunk, 2.3)] + [Loft(rest.path[f"arm{i}"], arm) for i in (0, 1)]
    z = rest.pose["hips"][2]
    tubes, right, left = union(lofts, 0.06), rest.solid("yoke0"), rest.solid("yoke1")
    shell = surface(lambda p: blend(tubes(p), np.minimum(right(p), left(p)) - 0.009, 0.04),
                    (-0.30, -0.68, z + hem - 0.05), (0.42, 0.68, z + 0.60), CELL)
    shell = cut(shell, lambda p: p[:, 2] - z - hem, CELL)
    shell = cut(shell, lambda p: z + neck - 0.60 * (p[:, 0] + 0.03) - p[:, 2], CELL)

    def cuffs(p):
        q = both(p)
        u, _, f, s = rest.path["arm1"].find(q)
        return np.where((np.hypot(f, s) < 0.11) & (q[:, 1] > 0.2), (cuff - u) * 0.27, 1.0)

    return cut(shell, cuffs, CELL), lofts


def _neckline(rest, v, neck=0.538):
    height = v[:, 2] - rest.pose["hips"][2]
    return smooth(neck - 0.033, neck - 0.006, height + 0.60 * (v[:, 0] + 0.03))


def _on_shoulders(cloth, rest, gap):
    v, z = cloth.shell.v, rest.pose["hips"][2]
    cloth.rests_on("trunk", gap)
    for i in (0, 1):
        if f"arm{i}" in cloth.names:
            cloth.rests_on(f"arm{i}", 0.005)
        cloth.rests_on(f"yoke{i}", gap, (v[:, 2] > z + 0.38) & (v[:, 1] * SIDE[i] > 0))


def _over_trousers(cloth, rest, gap):
    v, z = cloth.shell.v, rest.pose["hips"][2]
    cloth.rests_on("trunk", gap, v[:, 2] < z + 0.14)
    for i in (0, 1):
        cloth.rests_on(f"leg{i}", gap + 0.004, (v[:, 2] < z + 0.08) & (v[:, 1] * SIDE[i] > -0.03))


def kurta(rest, build, hem=-0.42, cuff=1.32, opening=-0.02):
    """A knee-length tunic with slits at the sides from `opening` down."""
    skirt = ((-0.50, 0.165, 0.176, 0.208), (-0.30, 0.148, 0.164, 0.200), (-0.12, 0.130, 0.154, 0.192))
    body = grown(build.trunk[2:], (0.0, 0.024), (0.10, 0.030), (0.19, 0.030), (0.30, 0.014), (0.42, 0.009))
    arm = grown(build.arm, (0.0, 0.012), (0.3, 0.014), (1.0, 0.016), (2.0, 0.017))
    shell, lofts = _top(rest, np.concatenate((skirt, body)), arm, cuff, hem, 0.512)
    z = rest.pose["hips"][2]
    side = shell.v[:, 2] < z + opening
    shell = slit(shell, lambda p: rest.path["trunk"].find(p)[2] + 0.012, side & (np.abs(shell.v[:, 1]) > 0.05))
    cloth = Cloth(shell, lofts, ("trunk", "arm0", "arm1"), crease=0.15)
    height, arms = shell.v[:, 2] - z, cloth.limb("arm")
    cloth.pins = 0.9 * _neckline(rest, shell.v, 0.512)
    cloth.folds = 0.020
    cloth.spare(np.where(arms > 0, np.interp(arms, (0.1, 0.6, 1.0, 1.3), (1.02, 1.09, 1.13, 1.10)), 1.01),
                np.where(arms > 0, 1.03, np.interp(height, (-0.3, 0.0, 0.2, 0.35), (1.13, 1.08, 1.07, 1.0))))
    cloth.leash = np.interp(height, (hem, -0.1, 0.05, 0.2, 0.4), (0.20, 0.09, 0.04, 0.035, 0.02))
    _on_shoulders(cloth, rest, 0.005)
    cloth.rests_on("trunk", 0.018, height < 0.10)
    for i in (0, 1):  # clear of the wide trousers underneath
        cloth.rests_on(f"leg{i}", 0.030, height < 0.04).rests_on(f"leg{i}", 0.044, height < -0.14)
    return cloth


def vest(rest, build, hem=-0.03):
    """A loose sleeveless safety vest, worn over a shirt."""
    trunk = grown(seat(build), (-0.2, 0.046), (0.0, 0.040), (0.10, 0.046), (0.20, 0.052), (0.30, 0.042), (0.38, 0.030),
                  (0.44, 0.024), (0.6, 0.030))
    loft, right, left = Loft(rest.path["trunk"], trunk, 2.3), rest.solid("yoke0"), rest.solid("yoke1")
    z = rest.pose["hips"][2]
    shell = surface(lambda p: blend(loft(p), np.minimum(right(p), left(p)) - 0.020, 0.05),
                    (-0.28, -0.30, z + hem - 0.05), (0.30, 0.30, z + 0.58), CELL)
    shell = cut(shell, lambda p: p[:, 2] - z - hem, CELL)
    shell = cut(shell, lambda p: z + 0.515 - 0.95 * (p[:, 0] + 0.02) - p[:, 2], CELL)
    arm = rest.shoulder[1]

    def armholes(p):
        above = p[:, 2] - arm[2]
        wide = 0.088 + 1.5 * np.maximum(above, 0)
        hole = np.hypot((p[:, 0] - arm[0]) / wide, np.minimum(above, 0) / 0.150) - 1
        return np.maximum(hole * 0.09, 0.148 - np.abs(p[:, 1]))

    shell = cut(shell, armholes, CELL)
    cloth = Cloth(shell, [loft], ("trunk",))
    height = shell.v[:, 2] - z
    cloth.pins = 0.6 * smooth(0.44, 0.50, height)
    cloth.spare(1.02, np.interp(height, (0.0, 0.3, 0.42), (1.05, 1.04, 1.0)))
    cloth.leash = np.interp(height, (-0.1, 0.1, 0.4), (0.055, 0.045, 0.02))
    _on_shoulders(cloth, rest, 0.022)
    _over_trousers(cloth, rest, 0.022)
    return cloth


def scarf(rest, build, long=2.0, wide=0.31, cell=0.0165):
    """A light scarf across the chest and over both shoulders, its ends hanging down the back."""
    trunk = rest.path["trunk"]
    half = (  # from one end up the back, over the shoulder and down to the middle of the chest
        (0.0, -0.182, 0.108), (0.13, -0.150, 0.104), (0.28, -0.120, 0.098), (0.40, -0.122, 0.090),
        (0.466, -0.090, 0.084), (0.494, -0.022, 0.081), (0.468, 0.062, 0.077), (0.415, 0.116, 0.056),
        (0.385, 0.138, 0.020),
    )
    line = [trunk.point(u, f, -s) for u, f, s in half] + [trunk.point(u, f, s) for u, f, s in half[::-1]]
    n, m = int(long / cell) + 1, int(wide / cell) + 1
    centre = spline(line, n)
    along = unit(np.gradient(centre, axis=0))
    out = centre - trunk.at(trunk.find(centre)[0])[0] + vec(0, 0, 0.01)
    out = unit(out - along * (along * out).sum(1)[:, None])
    ends = np.abs(np.linspace(-1, 1, n))[:, None]  # 0 in the middle of the scarf, 1 at both ends
    w = np.linspace(-0.5, 0.5, m)
    sideways = w * np.interp(ends, (0.0, 0.2, 0.42, 0.6, 1.0), (0.150, 0.125, 0.095, 0.130, 0.235))
    pleat = 0.012 * np.interp(ends, (0.6, 1.0), (1.0, 0.5)) * np.sin(w * 2 * math.pi * 3.2 + 0.7 + 1.5 * ends)
    grid = centre[:, None] + np.cross(along, out)[:, None] * sideways[..., None] + out[:, None] * pleat[..., None]
    cloth = Cloth(strips(list(grid), closed=False), [Loft(trunk, build.trunk)], ("trunk",), crease=0.10)
    flat = np.stack(np.meshgrid(np.arange(n) * cell, np.arange(m) * cell, indexing="ij"), -1).reshape(-1, 2)
    cloth.length = np.linalg.norm(flat[cloth.pairs[:, 0]] - flat[cloth.pairs[:, 1]], axis=1)
    ends = np.repeat(ends.ravel(), m)
    cloth.leash = np.interp(ends, (0.0, 0.45, 0.6, 1.0), (0.03, 0.015, 0.04, 0.13))
    cloth.pins = 0.10 * smooth(0.25, 0.35, ends) * smooth(0.60, 0.50, ends)
    cloth.lightness = 1.3
    low = cloth.u("trunk") < 0.24
    cloth.rests_on("trunk", 0.040, low).rests_on("trunk", 0.020, ~low)
    for name, gap in (("yoke0", 0.014), ("yoke1", 0.014), ("neck", 0.010), ("arm0", 0.024), ("arm1", 0.024)):
        cloth.rests_on(name, gap, ~low)
    return cloth


def belt(body, build, height=0.084, wide=0.036, ease=0.011):
    """A leather band around the waist."""
    n = 56
    angle = np.linspace(0, 2 * math.pi, n, endpoint=False)
    c, s = np.cos(angle), np.sin(angle)
    k = (np.abs(c) ** 2.3 + np.abs(s) ** 2.3) ** (-1 / 2.3)
    rows = []
    for up, out in ((-0.5, -0.002), (-0.46, 0.003), (0.0, 0.0038), (0.46, 0.003), (0.5, -0.002)):
        u = np.full(n, height + up * wide)
        r = table(build.trunk, u) + ease + out
        rows.append(body.path["trunk"].put(u, np.zeros(n), c * k * np.where(c > 0, r[:, 0], r[:, 1]), s * k * r[:, 2]))
    return strips(rows)


def collar(body, build, stand=0.034, leaf=0.046, gap=13.0):
    """A shirt collar: a stand around the neck and a leaf folded over it, open at the throat."""
    angle = np.radians(np.linspace(gap, 360 - gap, 45))
    c, s = np.cos(angle), np.sin(angle)
    tilt = body.neck @ turn(0, 0, 16)  # the neckline drops towards the throat
    root = body.path["trunk"].point(0.522) + body.pose["chest"] @ vec(0.012, 0, 0)
    r = build.neck + 0.011
    tips = smooth(0.70, 0.97, c)
    rows = []
    for up, out, fold in ((-0.020, 0.016, 0), (0.0, 0.004, 0), (stand, 0.0, 0), (stand + 0.004, 0.003, 0),
                          (stand, 0.008, 0), (stand - leaf * 0.5, 0.017, 0.5), (stand - leaf, 0.026, 1.0)):
        wide = r + out + 0.004 * fold * np.abs(s)
        height = up - 0.022 * fold * tips + 0.006 * fold * np.abs(s)
        rows.append(root + tilt[:, 0] * (c * wide * 1.06)[:, None] + tilt[:, 1] * (s * wide)[:, None]
                    + tilt[:, 2] * height[:, None])
    return strips(rows, closed=False)


# ---------------------------------------------------------------- heads, hands and shoes


class Face:
    """What makes one face differ from another."""

    def __init__(self, jaw=1.0, nose=1.0, brow=1.0, neck=0.057, cheek=0.0, moustache=0.0, beard=0.0, crop=0.7):
        self.jaw, self.nose, self.brow, self.neck, self.cheek = jaw, nose, brow, neck, cheek
        self.moustache, self.beard, self.crop = moustache, beard, crop


def head_field(face, root, notch):
    """The bare head, with the origin between the ears. The neck runs to `root`, its two tendons to `notch`."""

    def field(p):
        q = both(p)
        d = ball(p, (-0.010, 0, 0.040), (0.096, 0.076, 0.087))
        d = blend(d, ball(p, (0.030, 0, -0.016), (0.056, 0.054 + face.cheek, 0.076)), 0.030)
        chin = 0.014 * face.jaw
        d = blend(d, cone(q, (0.004, 0.047 * face.jaw, -0.050), (0.072, chin, -0.083), 0.017, 0.015), 0.028)
        d = blend(d, ball(p, (0.081, 0, -0.083), (0.014, 0.019 * face.jaw, 0.014)), 0.016)
        d = blend(d, ball(q, (0.050, 0.045 + face.cheek, -0.013), (0.026, 0.019, 0.018)), 0.020)
        ridge = 0.009 * face.brow
        d = blend(d, cone(q, (0.085, 0.010, 0.027), (0.064, 0.048, 0.025), ridge, ridge * 0.9), 0.014)
        d = carve(d, ball(q, (0.099, 0.033, 0.009), (0.019, 0.018, 0.011)), 0.014)  # eye sockets
        d = blend(d, ball(q, (0.071, 0.032, 0.009), (0.0135, 0.0145, 0.0115)), 0.004)
        nose = cone(p, (0.087, 0, 0.018), (0.108, 0, -0.019), 0.0072, 0.0095 * face.nose)
        nose = blend(nose, ball(p, (0.1085, 0, -0.022), (0.0115, 0.0110 * face.nose, 0.0095)), 0.008)
        nose = blend(nose, ball(q, (0.097, 0.0125 * face.nose, -0.0255), (0.011, 0.0075, 0.0075)), 0.007)
        d = blend(d, nose, 0.010)
        d = blend(d, ball(p, (0.083, 0, -0.050), (0.016, 0.027, 0.021)), 0.014)
        d = blend(d, ball(p, (0.0945, 0, -0.0475), (0.008, 0.021, 0.0055)), 0.004)  # lips
        d = blend(d, ball(p, (0.0925, 0, -0.0580), (0.008, 0.017, 0.0060)), 0.004)
        neck = cone(p, (-0.026, 0, -0.030), root, face.neck, face.neck * 1.06)
        neck = blend(neck, cone(q, (-0.018, 0.050, -0.030), notch + (0, 0.016, 0), 0.013, 0.012), 0.026)
        d = blend(d, neck, 0.024)
        ear = (q - (-0.010, 0.077, 0.002)) @ turn(-20, 0, -12)
        hollow = ball(ear, (0.003, 0.008, 0.002), (0.010, 0.008, 0.017))
        return blend(d, carve(ball(ear, (0, 0, 0), (0.0185, 0.0085, 0.0315)), hollow, 0.005), 0.007)

    return field


def head_tint(p, face):
    """Colour of the skin relative to its tone: lids, brows, lips and cropped hair or beard."""
    q = both(p)
    tint = np.ones((len(p), 3))

    def paint(mask, colour):
        tint[:] = tint * (1 - mask[:, None]) + np.asarray(colour) * tint * mask[:, None]

    def spot(points, centre, radii, soft=0.35):
        d = np.sqrt((((points - np.asarray(centre)) / np.asarray(radii)) ** 2).sum(1))
        return smooth(1 + soft, 1 - soft, d)

    paint(spot(q, (0.075, 0.033, 0.008), (0.03, 0.022, 0.015)), (0.72, 0.66, 0.64))  # sockets
    paint(spot(q, (0.088, 0.032, 0.0085), (0.016, 0.0145, 0.0048)), (0.16, 0.14, 0.14))  # eyes
    brow = smooth(1.25, 0.6, cone(q, (0.098, 0.012, 0.028), (0.074, 0.050, 0.031), 0.0, 0.0) / 0.010)
    paint(brow * min(1.0, 0.9 * face.brow), (0.10, 0.09, 0.09))
    paint(spot(p, (0.103, 0, -0.053), (0.012, 0.024, 0.0095)), (0.74, 0.50, 0.50))  # lips
    paint(spot(p, (0.106, 0, -0.0528), (0.016, 0.021, 0.0025)), (0.40, 0.30, 0.30))
    paint(spot(q, (-0.008, 0.08, 0.002), (0.02, 0.02, 0.03)), (0.95, 0.78, 0.76))  # ears
    paint(spot(p, (0.11, 0, -0.02), (0.02, 0.02, 0.016)), (1.0, 0.86, 0.84))  # nose
    edge = p[:, 2] - hairline(p)
    paint(smooth(-0.013, 0.004, edge) * smooth(0.055, 0.03, p[:, 0]) * face.crop, (0.30, 0.31, 0.33))
    paint(spot(q, (0.098, 0.012, -0.0385), (0.020, 0.020, 0.0065), 0.45) * face.moustache, (0.09, 0.08, 0.08))
    jaw = smooth(-0.022, -0.045, p[:, 2] + 0.35 * np.maximum(0.03 - p[:, 0], 0)) * smooth(0.0, 0.03, p[:, 0])
    paint(jaw * smooth(-0.125, -0.10, p[:, 2]) * face.beard, (0.34, 0.34, 0.36))
    return tint


def hairline(p):
    """Lowest height of the hair for a place on the head: forehead, temples, sideburns, ears and nape."""
    x, y = p[:, 0], np.abs(p[:, 1])
    line = np.interp(
        x, (-0.12, -0.080, -0.050, -0.032, -0.006, 0.008, 0.019, 0.028, 0.044, 0.062, 0.10),
        (-0.050, -0.046, -0.024, 0.030, 0.034, -0.002, 0.000, 0.026, 0.056, 0.074, 0.080),
    )
    return line + 0.010 * smooth(0.052, 0.030, y) * smooth(0.03, 0.06, x) * smooth(0.0, 0.02, y)


CROWN = vec(-0.040, 0.012, 0.130)
SCALP = (-0.012, 0, 0.042)


def comb(p):
    """Hair coordinates: around the crown and away from it, both in metres. Strands run along the second."""
    d = p - CROWN
    return np.arctan2(d[:, 1], d[:, 0]) * 0.09, np.sqrt((d * d).sum(1))


def _locks(p, deep):
    """Uneven tufts along the strands."""
    around, along = comb(p)
    broad, fine = np.stack((around * 95, along * 16), 1), np.stack((around * 230, along * 30), 1)
    return deep * (noise(broad, 3) + 0.55 * noise(fine, 5))


def hair_short(volume=0.008, front=0.006, sweep=0.012, top=1.0):
    """Short hair, fuller on top and swept to one side. `top` cuts it off at a height, for use under a helmet."""

    def field(p):
        d = ball(p, SCALP, (0.097 + volume * 0.5, 0.0765 + volume * 0.6, 0.087 + volume))
        d = blend(d, ball(p, (0.020, sweep, 0.102 + front * 0.5), (0.056, 0.055, 0.022 + front)), 0.03)
        d -= _locks(p, 0.0020 + 0.0022 * smooth(0.02, 0.09, p[:, 2]))
        d = np.maximum(d, -ball(p, SCALP, (0.080, 0.060, 0.070)))
        return np.maximum(-blend(-d, p[:, 2] - hairline(p), 0.022), p[:, 2] - top)

    return field


def hair_long(p):
    """Long hair combed back from a parting, over the tops of the ears, into a knot at the nape."""
    x, y = p[:, 0], np.abs(p[:, 1])
    d = ball(p, (-0.014, 0, 0.040), (0.102, 0.083, 0.092))
    d += 0.0035 * smooth(0.010, 0.0, y) * smooth(-0.03, 0.03, x) - _locks(p, 0.0016)
    line = np.interp(x, (-0.12, -0.075, -0.040, -0.010, 0.012, 0.028, 0.046, 0.062, 0.10),
                     (-0.075, -0.075, -0.045, 0.004, 0.012, 0.030, 0.056, 0.072, 0.080))
    d = np.maximum(d, -ball(p, SCALP, (0.080, 0.060, 0.070)))
    d = -blend(-d, p[:, 2] - line - 0.008 * smooth(0.03, 0.0, y) * smooth(0.04, 0.06, x), 0.018)
    knot = ball(p, (-0.108, 0, -0.030), (0.034, 0.042, 0.036))
    twist = np.arctan2(p[:, 2] + 0.030, p[:, 1]) + 55 * (x + 0.108)
    return blend(d, knot - 0.0022 * np.sin(twist * 3), 0.016)


# Fingers: offset towards the thumb, length, thickness
FINGERS = ((0.030, 0.074, 0.0088), (0.010, 0.082, 0.0092), (-0.0105, 0.075, 0.0088), (-0.029, 0.058, 0.0078))


def hand_field(curl, size=1.0, point=False):
    """A hand in its own axes. `curl` is the bend of each finger joint; `point` stretches the index finger."""
    bones = []
    for n, (offset, length, thick) in enumerate(FINGERS):
        bones.append(((0.006, 0.002, offset * 0.42), (0.090, 0.004, offset), 0.0135, 0.0125))
        at, angle = vec(0.090, 0.003, offset), 0.0
        for share, bend in ((0.46, 0.8), (0.30, 1.15), (0.24, 0.8)):
            angle += math.radians((4 if point and n == 0 else curl) * bend)
            tip = at + length * share * vec(math.cos(angle), -math.sin(angle), offset * 0.6)
            bones.append((at, tip, thick, thick * 0.93))
            at = tip
    thumb = ((0.012, -0.004, 0.020), (0.045, -0.014, 0.044), (0.076, -0.021, 0.050), (0.100, -0.026, 0.047))
    for a, b, r in zip(thumb, thumb[1:], (0.0135, 0.0105, 0.0092)):
        bones.append((a, b, r, r * 0.9))

    def field(p):
        d = cone(p / size, *bones[0])
        for bone in bones[1:]:
            d = blend(d, cone(p / size, *bone), 0.007)
        return d * size

    return field


def bend_toes(p, degrees):
    """Undoes the bend of the toes, so a bent shoe can use the field of a flat one."""
    x, z = p[:, 0] - BALL + 0.012, p[:, 2] + ANKLE - 0.012
    share = math.radians(degrees) * smooth(-0.025, 0.030, x)
    c, s = np.cos(share), np.sin(share)
    return np.stack((c * x + s * z + BALL - 0.012, p[:, 1], -s * x + c * z - ANKLE + 0.012), 1)


def shoe_field(p):
    """The upper of a shoe in the axes of the foot, with the ankle joint at the origin."""
    d = ball(p, (-0.022, 0, -0.044), (0.046, 0.035, 0.044))
    d = blend(d, cone(p, (-0.010, 0, -0.030), (0.085, 0.002, -0.058), 0.038, 0.026), 0.03)
    d = blend(d, ball(p, (0.128, 0.003, -0.062), (0.074, 0.046, 0.027)), 0.03)
    return np.maximum(d, -(p[:, 2] + ANKLE - 0.016))


def boot_field(p):
    """A sturdier shoe that covers the ankle."""
    d = blend(shoe_field(p) - 0.004, cone(p, (-0.012, 0, -0.03), (-0.006, 0, 0.060), 0.038, 0.039), 0.03)
    return np.maximum(d, np.maximum(-(p[:, 2] + ANKLE - 0.016), p[:, 2] - 0.040))


def bare_foot(p):
    d = ball(p, (-0.026, 0, -0.050), (0.036, 0.030, 0.034))
    d = blend(d, cone(p, (-0.006, 0, -0.020), (0.095, 0.004, -0.058), 0.034, 0.018), 0.03)
    d = blend(d, ball(p, (0.112, 0.003, -0.063), (0.045, 0.040, 0.016)), 0.02)
    for y, x in ((-0.026, 0.158), (-0.009, 0.158), (0.006, 0.152), (0.019, 0.143), (0.031, 0.132)):
        d = blend(d, cone(p, (0.12, y * 0.9, -0.064), (x, y, -0.066), 0.0105, 0.0085), 0.007)
    return d


def sole_field(p, grow=0.003, high=0.022):
    flat = p * vec(1, 1, 0)
    d = cone(flat, (-0.030, 0, 0), (0.05, 0, 0), 0.036 + grow, 0.036 + grow)
    d = blend(d, cone(flat, (0.10, 0.004, 0), (0.155, 0.004, 0), 0.049 + grow, 0.040 + grow), 0.05)
    z = p[:, 2] + ANKLE
    return -blend(-d, -np.maximum(-z, z - high - 0.004 * smooth(-0.02, -0.05, p[:, 0])), 0.006)


def strap_field(p):
    """The two bands of a flat sandal."""
    d = np.abs(bare_foot(p) - 0.0015) - 0.0035
    toe = np.abs(p[:, 0] - 0.100 - 0.4 * np.abs(p[:, 1])) - 0.012
    heel = np.abs(p[:, 2] + 0.040 - 0.35 * p[:, 0]) - 0.006
    return np.maximum(d, np.minimum(np.maximum(toe, -0.076 - p[:, 2]), np.maximum(heel, p[:, 0] - 0.055)))


def helmet_shell(sides=72):
    """A safety helmet in head coordinates: a ribbed dome with a narrow rim and a peak."""
    angle = np.linspace(0, 2 * math.pi, sides, endpoint=False)
    c, s = np.cos(angle), np.sin(angle)
    rows = []
    for rise in np.radians(np.linspace(1.5, 90, 20)):
        x, y, z = c * math.sin(rise) * 0.137, s * math.sin(rise) * 0.111, np.full(sides, math.cos(rise) * 0.122)
        ribs = 0.0042 * np.exp(-((y / 0.011) ** 2)) + 0.0028 * np.exp(-(((np.abs(y) - 0.038) / 0.009) ** 2))
        lift = 1 + ribs * smooth(0.0, 0.07, z) / 0.12
        rows.append(np.stack((x, y, z), 1) * lift[:, None])
    peak = 0.036 * smooth(0.45, 0.95, c)
    edge = ((0.004, -0.002), (0.0075, -0.0035), (0.0075, -0.008), (0.003, -0.010), (-0.004, -0.008), (-0.006, 0.02))
    for out, up in edge:
        far = peak * smooth(-0.004, 0.0075, out)
        rows.append(np.stack((c * (0.137 + out) + far, s * (0.111 + out), up - 0.22 * far), 1))
    shell = strips(rows)
    shell.v = shell.v @ turn(0, 0, 5).T + (-0.006, 0, 0.052)
    return shell


# ---------------------------------------------------------------- the same parts, in the pose


def head_part(body, face):
    size, m = body.build.head, body.pose["head"]
    root, notch = ((body.path["trunk"].point(u, f) - body.head) @ m / size for u, f in ((0.455, 0.0), (0.475, 0.030)))
    shell = surface(head_field(face, root, notch), (-0.13, -0.11, -0.20), (0.14, 0.11, 0.15), 0.0062)
    shell.data.update(tint=head_tint(shell.v, face), rest=shell.v.copy())
    shell.v = body.head + shell.v @ m.T * size
    return shell


def on_head(body, field, cell=0.0065, rest=None):
    """Hair or a helmet: a field in head coordinates, moved to the head."""
    size, m = body.build.head, body.pose["head"]
    shell = surface(field, (-0.17, -0.14, -0.16), (0.21, 0.14, 0.19), cell)
    shell.data["rest"] = shell.v.copy() if rest is None else rest(shell.v)
    shell.v = body.head + shell.v @ m.T * size
    return shell


def arm_part(body, i, curl=24, start=0.7, point=False):
    """The bare arm from `start` down, with the hand."""
    rows = body.build.arm
    rows = np.concatenate(([[start, *table(rows, vec(start))[0]]], rows[rows[:, 0] > start]))
    size, m, wrist = body.build.hand, body.pose["hand"][i], body.wrist[i]
    arm, hand = Loft(body.path[f"arm{i}"], rows), hand_field(curl, size, point)

    def field(p):
        return blend(arm(p), hand((p - wrist) @ m), 0.012)

    ends = np.stack((body.elbow[i], wrist, wrist + m[:, 0] * 0.19 * size, body.path[f"arm{i}"].point(start)))
    shell = surface(field, ends.min(0) - 0.065, ends.max(0) + 0.065, 0.0068)
    q = (shell.v - wrist) @ m
    knuckles = np.exp(-(((q[:, 0] - 0.10) / 0.05) ** 2)) * smooth(0.0, 0.01, q[:, 1])
    shell.data.update(tint=1 - 0.18 * knuckles[:, None] * vec(0.8, 1.0, 1.0), rest=q)
    return shell


def on_foot(body, i, field, cell=0.0075):
    """A shoe or a sole: a field in the axes of the foot, bent at the toes and moved to the foot."""
    m, degrees = body.pose["foot"][i], body.pose["toes"][i]
    shell = surface(lambda p: field(bend_toes(p * vec(1, SIDE[i], 1), degrees)), (-0.11, -0.08, -0.10),
                    (0.23, 0.08, 0.08), cell)
    shell.data.update(rest=shell.v.copy(), tint=np.ones_like(shell.v))
    shell.v = body.ankle[i] + shell.v @ m.T
    return shell


def ankle_part(body, i):
    """The bit of sock or skin between the trousers and the shoe."""
    rows = np.concatenate((body.build.leg[body.build.leg[:, 0] >= 1.6], [[2.10, 0.032, 0.036, 0.032]]))
    ends = np.stack((body.path[f"leg{i}"].point(1.6), body.ankle[i]))
    shell = surface(Loft(body.path[f"leg{i}"], rows), ends.min(0) - 0.09, ends.max(0) + 0.09, 0.011)
    shell.data.update(rest=shell.v - body.ankle[i], tint=np.ones_like(shell.v))
    return shell


# ---------------------------------------------------------------- materials


_made = set()


def once(name, make, *args, **options):
    """A material by name, made on first use and shared by all figures after that."""
    old = bpy.data.materials.get(kit.PREFIX + name)
    if old is not None and name in _made:
        return old
    _made.add(name)
    return make(name, *args, **options)


def _finish(mat, n, out, colour, shade, rough, normal, specular, extra=None):
    materials._principled(n, out, shade, rough, 0.0, normal, specular, extra or {})
    mat.diffuse_color = (*colour, 1.0)
    return mat


def _attribute(n, name, output="Vector"):
    return n.add("ShaderNodeAttribute", attribute_name=name).outputs[output]


def skin(name, tone):
    mat, n, out = materials.material(name)
    tint = _attribute(n, "tint", "Color")
    blotch = n.ramp(n.noise(_attribute(n, "rest"), 28.0, 4.0), (0.3, (0.90, 0.88, 0.87)), (0.7, (1.0, 1.0, 1.0)))
    shade = n.mix(1.0, n.mix(1.0, tone, tint, "MULTIPLY"), blotch, "MULTIPLY")
    # Brows and stubble are painted on: they must not shine like skin
    shine = n.math("MULTIPLY", n.add("ShaderNodeSeparateColor", {0: tint}).outputs[0], 0.36)
    return _finish(mat, n, out, tone, shade, 0.52, None, shine, {
        "Subsurface Weight": 0.16, "Subsurface Radius": (1.0, 0.35, 0.18), "Subsurface Scale": 0.008,
    })


def fabric(name, colour, wear=0.10, rough=0.88, sheen=0.12, crumple=0.28, paint=None):
    """Woven cloth. Its unevenness is tied to the cut, so it moves with the wearer. `paint` may add a pattern."""
    mat, n, out = materials.material(name)
    at = _attribute(n, "rest")
    low, high = (tuple(min(1.0, c * k) for c in colour) for k in (1 - wear, 1 + wear))
    shade = n.ramp(n.noise(at, 9.0, 6.0, 0.6), (0.3, low), (0.7, high))
    if paint:
        shade = paint(n, shade)
    creases = n.noise(at, 15.0, 4.0, 0.55, 1.4)  # the small ones, between the folds that are modelled
    bump = n.bump(n.noise(at, 60.0, 5.0, 0.6), 0.10, 0.004, n.bump(creases, crumple, 0.03))
    return _finish(mat, n, out, colour, shade, rough, bump, 0.25, {"Sheen Weight": sheen, "Sheen Roughness": 0.5})


def leather(name, colour, rough=0.42, dust=0.6):
    """Leather, rubber or hard plastic, a little worn."""
    mat, n, out = materials.material(name)
    wear = n.noise(_attribute(n, "rest"), 22.0, 6.0, 0.6)
    shade = n.ramp(wear, (0.35, colour), (0.8, tuple(c * (1 + dust) + 0.012 * dust for c in colour)))
    rough = n.ramp(wear, (0.3, (rough,) * 3), (0.75, (min(1.0, rough + 0.25),) * 3))
    return _finish(mat, n, out, colour, shade, rough, None, 0.45)


def hair(name, colour=(0.0095, 0.0080, 0.0070)):
    mat, n, out = materials.material(name)
    strands = n.add("ShaderNodeMapping", {"Vector": _attribute(n, "rest"), "Scale": (900.0, 26.0, 0.0)}).outputs[0]
    lines = n.noise(strands, 1.0, 3.0, 0.55, 0.3)
    shade = n.ramp(lines, (0.3, tuple(c * 0.7 for c in colour)), (0.75, tuple(c * 1.7 for c in colour)))
    return _finish(mat, n, out, colour, shade, 0.66, n.bump(lines, 0.7, 0.003), 0.20)


def wood(name, dark, light):
    """Sawn timber with the grain along x of the piece."""
    mat, n, out = materials.material(name)
    grain_at = n.add("ShaderNodeMapping", {"Vector": _attribute(n, "rest"), "Scale": (1.4, 34.0, 34.0)}).outputs[0]
    shade = n.ramp(n.noise(grain_at, 1.0, 6.0, 0.6, 0.8), (0.3, dark), (0.72, light))
    return _finish(mat, n, out, light, shade, 0.8, None, 0.3)


def _band(n, value, low, high, soft=0.002):
    """1 between low and high."""
    up = n.add("ShaderNodeMapRange", {0: value, 1: low - soft, 2: low + soft}).outputs[0]
    down = n.add("ShaderNodeMapRange", {0: value, 1: high - soft, 2: high + soft, 3: 1.0, 4: 0.0}).outputs[0]
    return n.math("MULTIPLY", up, down)


def checks(size, line, thin):
    """A woven check: broad and thin lines both ways. Uses the position in the cloth, not in space."""

    def paint(n, shade):
        parts = n.add("ShaderNodeSeparateXYZ", {0: _attribute(n, "weave")}).outputs
        for axis in (0, 1):
            wave = n.math("FRACT", n.math("DIVIDE", parts[axis], size))
            shade = n.mix(n.math("MULTIPLY", _band(n, wave, 0.10, 0.42, 0.03), 0.55), shade, line, "MULTIPLY")
            shade = n.mix(n.math("MULTIPLY", _band(n, wave, 0.68, 0.76, 0.02), 0.6), shade, thin)
        return shade

    return paint


def reflectors(n, shade):
    """Silver tape on a safety vest: two bands around the body and one over each shoulder."""
    _, y, z = n.add("ShaderNodeSeparateXYZ", {0: _attribute(n, "rest")}).outputs[:3]
    lines = n.math("MAXIMUM", _band(n, z, 0.985, 1.035), _band(n, z, 1.105, 1.155))
    braces = n.math("MULTIPLY", _band(n, n.math("ABSOLUTE", y), 0.075, 0.125), n.math("GREATER_THAN", z, 1.155))
    return n.mix(n.math("MAXIMUM", lines, braces), shade, (0.52, 0.53, 0.54))


def border(low, high, colour):
    """A woven border along a hem, between two heights of the cut."""
    def paint(n, shade):
        z = n.add("ShaderNodeSeparateXYZ", {0: _attribute(n, "rest")}).outputs[2]
        return n.mix(_band(n, z, low, high), shade, colour)

    return paint


# ---------------------------------------------------------------- figures


class Figure:
    """Collects the parts of one person in a collection."""

    def __init__(self, name, scale=1.0):
        self.col, self.scale, self.name = kit.asset(name), scale, name

    def add(self, part, shell, material, soften=0, bevel=0.0):
        mesh = bpy.data.meshes.new(f"{self.name} {part}")
        mesh.from_pydata((shell.v * self.scale).tolist(), [], shell.q.tolist())
        if not bevel:
            mesh.shade_smooth()
        mesh.materials.append(material)
        shell.data.setdefault("rest", shell.v)
        for key, value in shell.data.items():
            layer = mesh.attributes.new(key, "FLOAT_VECTOR", "POINT")
            layer.data.foreach_set("vector", value.astype(np.float32).ravel())
        obj = bpy.data.objects.new(f"{self.name} {part}", mesh)
        self.col.objects.link(obj)
        if soften:
            mod = obj.modifiers.new("Soften", "SUBSURF")
            mod.levels = mod.render_levels = soften
        if bevel:
            mod = obj.modifiers.new("Edges", "BEVEL")
            mod.width, mod.segments, mod.limit_method = bevel, 2, "ANGLE"
        return obj


class Look:
    """Who somebody is and what they wear. The clothes are cut once and draped again for every pose."""

    def __init__(self, tone, build, face, hair_style, clothes, bare=0.7, shoes="shoe", manner=None, curl=(24, 30),
                 extras=()):
        self.tone, self.build, self.face, self.hair_style = tone, build, face, hair_style
        self.clothes, self.bare, self.shoes, self.manner = clothes, bare, shoes, manner or {}
        self.curl, self.extras = curl, extras

    @functools.cached_property
    def rest(self):
        return Body(upright((0.0, 0.0, 0.915)), self.build)

    @functools.cached_property
    def wardrobe(self):
        return {name: make(self.rest, self.build) for name, (make, _) in self.clothes.items()}


def settle(rest, goal, steps=22, still=6):
    """Bodies on the way from the rest pose to the goal, then holding still while the cloth settles."""
    way = [rest.pose.toward(goal, smooth(0, 1, (k + 1) / steps)) for k in range(steps)]
    return [Body(pose, rest.build) for pose in way + [goal] * still]


def stroll(rest, phase, steps=14, follow=14, **manner):
    """Bodies from the rest pose into the walk a third of a cycle ago, and on to this phase. Loose cloth then
    trails as it does in motion, and neighbouring phases share nearly the same folds."""
    earlier = [walk(phase - 0.025 * k, rest.build, **manner) for k in range(follow, -1, -1)]
    way = [rest.pose.toward(earlier[0], smooth(0, 1, (k + 1) / steps)) for k in range(steps)]
    return [Body(pose, rest.build) for pose in way + earlier[1:]]


def weave(cloth):
    """Position in the cloth, around and along each part, for woven patterns."""
    u, _, f, s = (np.stack(c) for c in zip(*cloth.places))
    k, rows = cloth.weights.argmax(0), np.arange(cloth.weights.shape[1])
    limb = np.array([name != "trunk" for name in cloth.names])[k]
    angle = np.arctan2(s, f)[k, rows]
    along = np.where(limb, u[k, rows] * 0.29, u[k, rows])
    return np.stack((angle * np.where(limb, 0.062, 0.165), along, angle * 0), 1)


def dress(man, look, bodies, wind=0.0, curl=None, point=()):
    """Adds the person and the clothes to a figure, in the last of the given bodies."""
    body, build, curl = bodies[-1], look.build, curl or look.curl
    for name, (_, material) in look.clothes.items():
        cloth = look.wardrobe[name]
        shell = Shell(drape(cloth, bodies, wind=wind), cloth.shell.q, rest=cloth.shell.v, weave=weave(cloth))
        if name == "shirt" and "vest" in look.clothes:  # what the vest covers cannot poke through it
            v = cloth.shell.v
            hidden = (v[:, 2] < 1.10) | (v[:, 2] < 1.28) & (np.abs(v[:, 1]) < 0.09)
            shell = shell.keep(~(hidden & (cloth.limb("arm") == 0))[shell.q].any(1))
        man.add(name, shell, material())
    tone = once("people skin %.3f" % look.tone[0], skin, look.tone)
    man.add("head", head_part(body, look.face), tone)
    strands = on_head(body, look.hair_style, rest=lambda v: np.stack((*comb(v), v[:, 2]), 1))
    man.add("hair", strands, once("people hair", hair))
    for i in (0, 1):
        man.add(f"arm {i}", arm_part(body, i, curl[i], look.bare, i in point), tone)
        _footwear(man, look, body, i, tone)
    for extra in look.extras:
        extra(man, body, build)
    return body


def _footwear(man, look, body, i, tone):
    if look.shoes == "sandal":
        brown = once("people sandal", leather, (0.060, 0.028, 0.014))
        man.add(f"foot {i}", on_foot(body, i, bare_foot, 0.0068), tone)
        man.add(f"ankle {i}", ankle_part(body, i), tone)
        man.add(f"strap {i}", on_foot(body, i, strap_field, 0.0060), brown)
        man.add(f"sole {i}", on_foot(body, i, lambda p: sole_field(p, -0.002, 0.013)), brown)
        return
    colour, rough, field, sole = {
        "shoe": ((0.028, 0.014, 0.008), 0.36, shoe_field, (0.016, 0.014, 0.013)),
        "trainer": ((0.075, 0.078, 0.085), 0.75, shoe_field, (0.34, 0.33, 0.31)),
        "boot": ((0.055, 0.034, 0.021), 0.75, boot_field, (0.018, 0.016, 0.014)),
    }[look.shoes]
    man.add(f"shoe {i}", on_foot(body, i, field), once(f"people {look.shoes}", leather, colour, rough))
    man.add(f"sole {i}", on_foot(body, i, sole_field), once(f"people {look.shoes} sole", leather, sole, 0.75))
    if look.shoes != "boot":
        man.add(f"sock {i}", ankle_part(body, i), once("people sock", fabric, (0.020, 0.020, 0.024)))


# ---------------------------------------------------------------- things people wear and carry


def with_belt(man, body, build):
    man.add("belt", belt(body, build), once("people belt", leather, (0.020, 0.010, 0.006)), soften=1)


def with_collar(name, colour):
    def extra(man, body, build):
        man.add("collar", collar(body, build), once(name, fabric, colour), soften=1)

    return extra


def with_helmet(kind):
    def extra(man, body, build):
        shell = helmet_shell()
        shell.data["rest"] = shell.v
        shell.v = body.head + shell.v @ body.pose["head"].T * build.head
        man.add("helmet", shell, once(f"people helmet {kind}", leather, HELMETS[kind], 0.30, 0.10))
        line = [(0.004, 0.090, 0.050), (0.016, 0.078, -0.010), (0.036, 0.062, -0.062), (0.052, 0.0, -0.104)]
        line += [(x, -y, z) for x, y, z in line[-2::-1]]
        strap = rod(body.head + spline(line, 21) @ body.pose["head"].T * build.head, [0.0032] * 21, 6)
        man.add("chin strap", strap, once("people strap", leather, (0.018, 0.018, 0.020), 0.7))

    return extra


def paper():
    return once("people paper", fabric, (0.62, 0.62, 0.60), 0.04, 0.7, 0.0, 0.05)


def with_drawings(man, body, build):
    """A roll of drawings under the right arm."""
    trunk = body.path["trunk"]
    back, front = trunk.point(0.222, -0.23, -0.236), trunk.point(0.118, 0.40, -0.224)
    t = vec(0.06, 0.0, 0.0, 0.003, 0.997, 1.0, 1.0, 0.94)
    r = vec(0.026, 0.027, 0.034, 0.036, 0.036, 0.034, 0.027, 0.026)
    man.add("drawings", rod(back + (front - back) * t[:, None], r, 24), paper())


def with_bag(man, body, build):
    """A canvas bag at the right hip with its strap over the shoulder."""
    trunk = body.path["trunk"]
    middle, axes = trunk.point(-0.070, -0.040, -0.236), body.pose["pelvis"] @ turn(3, -5, -5)

    def field(p):
        q = (p - middle) @ axes
        q = q + np.stack((0.10 * q[:, 2], 0 * q[:, 0], 0.05 * np.abs(q[:, 0])), 1)
        full = np.cos(np.clip(q[:, 0] / 0.155, -1, 1) * 1.57) * np.cos(np.clip((q[:, 2] + 0.02) / 0.13, -1, 1) * 1.57)
        d = block(q, (0.148, 0.030 - 0.10 * np.clip(q[:, 2], -0.1, 0.1).mean(), 0.108), 0.028) - 0.014 * full
        d += 0.0035 * noise(q * (11, 11, 16), 2)
        flap = np.maximum(d - 0.006, np.maximum(-q[:, 2] - 0.028 + 0.9 * q[:, 0] ** 2, q[:, 1] - 0.015))
        return np.minimum(d, flap)

    shell = surface(field, middle - 0.21, middle + 0.21, 0.0095)
    shell.data["rest"] = (shell.v - middle) @ axes
    canvas = once("people bag", fabric, (0.085, 0.058, 0.036), 0.22, 0.82, 0.05)
    man.add("bag", shell, canvas)
    way = [middle + axes @ vec(0.128, -0.005, 0.085)]
    way += [trunk.point(u, f, s) for u, f, s in (
        (0.17, 0.142, -0.172), (0.31, 0.152, -0.140), (0.41, 0.122, -0.122), (0.478, 0.044, -0.116),
        (0.484, -0.036, -0.116), (0.42, -0.120, -0.124), (0.30, -0.146, -0.148), (0.17, -0.150, -0.180))]
    way += [middle + axes @ vec(-0.128, -0.005, 0.085)]
    man.add("bag strap", _ribbon(spline(way, 46), trunk, 0.034), canvas)


def _ribbon(line, trunk, wide):
    """A flat band along a line, lying on the trunk."""
    along = unit(np.gradient(line, axis=0))
    out = line - trunk.at(trunk.find(line)[0])[0]
    out = unit(out - along * (along * out).sum(1)[:, None])
    side = np.cross(along, out) * wide / 2
    return strips([line - side, line - side * 0.9 + out * 0.004, line + side * 0.9 + out * 0.004, line + side,
                   line + side * 0.9 - out * 0.001, line - side * 0.9 - out * 0.001, line - side], closed=False)


# ---------------------------------------------------------------- work: poses with their tools


def aim(pose, i, upper, fore, back):
    """Points arm i along two directions, the hand in line with the forearm."""
    a, b = unit(vec(*upper)), unit(vec(*fore))
    pose["upper"][i], pose["fore"][i], pose["elbow"][i] = a, b, elbow_axis(a, b)
    pose["hand"][i] = hand_axes(b, back, i)


def grip(pose, build, i, at, bar, palm, elbow):
    """Closes hand i around a bar at a point. `bar` runs towards the thumb and `palm` is where the palm faces."""
    thumb = unit(np.asarray(bar, float))
    back = -np.asarray(palm, float)
    back = unit(back - thumb * (thumb @ back))
    along = np.cross(back, thumb) * SIDE[i]
    grasp(pose, build, i, at - (along * 0.082 - back * 0.026) * build.hand, elbow, along, back)


def on_hip(pose, build, i):
    trunk, side = _spine(pose), SIDE[i]
    grasp(pose, build, i, trunk.point(0.095, -0.010, side * 0.218), (-1.0, 0.75 * side, 0.05),
          (0.86, -0.25 * side, -0.42), (-0.1, side, 0.3))


def _stand(build, other):
    """Weight on the left leg. One hand on the hip, or both busy with a clipboard."""
    pose = upright((0.0, 0.040, 0.903), (-8, 4, 3), (4, -3, 3), (4, -2, 24 if other else 4))
    stand_on(pose, build, 1, -0.015, 0.085, 10)
    stand_on(pose, build, 0, 0.10, -0.125, 26)
    if not other:
        on_hip(pose, build, 0)
        hang(pose, 1, 6, 22, 10)
        return pose, (), {"curl": (34, 28)}
    middle, axes = _spine(pose).point(0.225, 0.345, 0.0), pose["chest"] @ turn(0, 0, -36)
    edge = middle + axes @ vec(-0.09, 0.105, -0.004)
    grip(pose, build, 1, edge, axes[:, 0], axes @ vec(0, -0.5, 1), (-0.5, 0.35, -1))
    along, up = axes @ vec(0.80, 0.55, -0.10), axes[:, 2]
    grasp(pose, build, 0, middle + axes @ vec(-0.085, -0.095, 0.045), (-0.6, -0.5, -1), along, up + (0, -0.5, 0))
    return pose, (_clipboard(middle, axes),), {"curl": (44, 58)}


def _carry(build, other):
    """In mid-stride with a plank or a pan of sand on the right shoulder."""
    pose = upright((0.0, 0.012, 0.888), (5, -1, 4), (-4, 3, 5), (6, 9 if other else 6, 3))
    stand_on(pose, build, 0, 0.215, -0.060, 6)
    stand_on(pose, build, 1, -0.300, 0.065, 6, -27)
    hang(pose, 1, 13, 24, 12)
    pose["shoulders"][0] = (0.015, 0.0, 0.020)
    top = Body(pose, build).shoulder[0] + vec(0, 0, build.arm[0][1] + 0.034)
    if other:
        middle, axes = top + (0.03, -0.105, 0.004), turn(0, 9, 3)
        rim = middle + axes @ vec(0.085, -0.196, 0.092)
        grip(pose, build, 0, rim, axes @ vec(-0.9, -0.4, 0), axes @ vec(0.25, 0.9, -0.25), (0.35, -0.9, -0.6))
        return pose, (_pan(middle, axes),), {"curl": (56, 28)}
    middle, axes = top + (0.12, -0.012, 0.014), turn(2, 0, 5)
    edge = middle + axes @ vec(0.20, -0.055, -0.020)
    grasp(pose, build, 0, edge + (-0.055, -0.045, -0.055), (0.55, -0.55, -1), (0.55, 0.45, 0.70), (0.55, -0.55, -0.60))
    return pose, (_plank(middle, axes),), {"curl": (34, 28)}


def _point(build, other):
    """Showing somebody a place high on the building."""
    pose = upright((0.0, 0.030, 0.903), (-6, 3, 1), (-9, -3, -5), (-3, 3, -21))
    stand_on(pose, build, 1, -0.07, 0.090, 14)
    stand_on(pose, build, 0, 0.13, -0.105, 12)
    pose["shoulders"][0] = (0.025, 0.0, 0.028)
    aim(pose, 0, (0.80, -0.20, 0.40), (0.80, 0.04, 0.60), (0.15, -0.75, 0.65))
    if other:
        hang(pose, 1, 4, 24, 10)
    else:
        on_hip(pose, build, 1)
    return pose, (), {"curl": (62, 34), "point": (0,)}


def _bend(build, other):
    """Shovelling, or tying a mat of reinforcement."""
    if other:
        pose = upright((-0.19, 0.0, 0.755), (0, 0, 72), (-4, 3, 122), (4, 0, 96))
        stand_on(pose, build, 0, 0.06, -0.165, 16)
        stand_on(pose, build, 1, -0.09, 0.150, 14)
        knot = vec(0.42, -0.02, 0.150)
        grip(pose, build, 0, knot + (-0.02, -0.060, 0.085), (0.30, 0.35, -0.85), (0.5, 0.75, 0.2), (-0.3, -1, 0.5))
        grip(pose, build, 1, knot + (0.03, 0.085, 0.030), (0.95, 0.1, -0.1), (0, 0, -1), (-0.3, 1, 0.5))
        return pose, (_mat(knot),), {"curl": (60, 50)}
    pose = upright((-0.07, 0.0, 0.735), (-8, 0, 32), (-30, 6, 60), (0, 0, 44))
    stand_on(pose, build, 1, 0.27, 0.130, 14)
    stand_on(pose, build, 0, -0.34, -0.120, 16, -16)
    tip, end = vec(0.98, 0.0, 0.035), vec(0.03, -0.170, 0.690)
    shaft = unit(end - tip)
    grip(pose, build, 0, end - shaft * 0.05, -shaft, (0.55, 0.65, -0.3), (-1, -0.5, 0.5))
    grip(pose, build, 1, tip + shaft * 0.78, -shaft, (0.1, -0.7, 0.5), (0.2, 1, -0.4))
    return pose, (_shovel(tip, shaft),), {"curl": (60, 60)}


POSES = {"stand": _stand, "carry": _carry, "point": _point, "bend": _bend}


def _block(middle, axes, half):
    shell = box(axes, middle, vec(*half))
    shell.data["rest"] = (shell.v - middle) @ axes
    return shell


def _clipboard(middle, axes):
    def tool(man, body):
        board = _block(middle, axes, (0.160, 0.115, 0.002))
        sheet = _block(middle + axes @ vec(-0.012, 0, 0.0032), axes, (0.143, 0.103, 0.0008))
        clip = _block(middle + axes @ vec(0.143, 0, 0.007), axes, (0.014, 0.045, 0.004))
        man.add("board", board, once("people board", leather, (0.12, 0.065, 0.032), 0.5), bevel=0.0015)
        man.add("sheet", sheet, paper())
        man.add("clip", clip, once("people steel", leather, (0.30, 0.30, 0.30), 0.35), bevel=0.002)

    return tool


def _plank(middle, axes):
    def tool(man, body):
        timber = once("people plank", wood, (0.20, 0.120, 0.060), (0.42, 0.285, 0.160))
        man.add("plank", _block(middle, axes, (1.20, 0.090, 0.018)), timber, bevel=0.003)

    return tool


def _lathe(profile, middle, axes, uneven=0.0, sides=44):
    """A round shape from (radius, height) pairs."""
    angle = np.linspace(0, 2 * math.pi, sides, endpoint=False)
    shell = strips([np.stack((np.cos(angle) * r, np.sin(angle) * r, np.full(sides, z)), 1) for r, z in profile])
    shell.data["rest"] = shell.v.copy()
    inside = smooth(1.0, 0.8, np.hypot(shell.v[:, 0], shell.v[:, 1]) / profile[0][0])
    shell.v[:, 2] += uneven * inside * noise(shell.v * 26, 4)
    shell.v = middle + shell.v @ axes.T
    return shell


def _pan(middle, axes):
    """A round steel pan heaped with sand."""
    pan = ((0.002, 0), (0.11, 0), (0.145, 0.012), (0.190, 0.062), (0.216, 0.100), (0.225, 0.104), (0.226, 0.097),
           (0.214, 0.093), (0.186, 0.060), (0.150, 0.020))
    heap = ((0.200, 0.078), (0.180, 0.090), (0.150, 0.110), (0.11, 0.132), (0.075, 0.147), (0.04, 0.156), (0.002, 0.16))

    def tool(man, body):
        man.add("pan", _lathe(pan, middle, axes), once("people pan", leather, (0.036, 0.034, 0.033), 0.40, 1.2))
        sand = once("people sand", fabric, (0.40, 0.275, 0.155), 0.25, 0.95, 0.0)
        man.add("sand", _lathe(heap, middle, axes, 0.014), sand)

    return tool


def _shovel(tip, shaft):
    """A shovel with its blade on the ground; `shaft` points from the blade to the hands."""
    side = unit(np.cross(shaft, (0, 0, 1.0)))
    up = np.cross(side, shaft)
    w = np.linspace(-1, 1, 9)
    pole = ((0.23, 0.012), (0.35, 0.015), (0.60, 0.004), (0.90, 0.0), (1.23, 0.0))  # along the shaft, up from it
    outline = ((0.0, 0.070), (0.03, 0.098), (0.10, 0.115), (0.22, 0.118), (0.285, 0.112), (0.30, 0.03), (0.38, 0.018))

    def tool(man, body):
        line = [tip + shaft * d + up * h for d, h in pole]
        timber = once("people handle", wood, (0.17, 0.095, 0.045), (0.36, 0.22, 0.115))
        man.add("handle", rod(line, (0.017, 0.016, 0.0155, 0.0155, 0.0165), 10), timber)
        dish = 0.030 * w[:, None] ** 2
        rows = [tip + shaft * d + side * w[:, None] * wide + up * (dish * smooth(0.36, 0.2, d) + 0.004)
                for d, wide in outline]
        man.add("blade", strips(rows, closed=False), once("people blade", leather, (0.10, 0.092, 0.085), 0.40, 1.0))

    return tool


def _mat(knot):
    """A mat of reinforcing bars on small blocks, in front of the worker."""
    z = knot[2] - 0.045
    lines = [((0.31, y, z), (0.95, y, z), (1.59, y, z)) for y in np.arange(-0.64, 0.6, 0.20)]
    lines += [((x, -0.75, z + 0.016), (x, 0.0, z + 0.016), (x, 0.75, z + 0.016)) for x in np.arange(0.42, 1.6, 0.20)]
    half = vec(0.035, 0.035, z / 2 - 0.004)
    feet = [_block(vec(x, y, half[2]), np.eye(3), half) for x in (0.42, 1.42) for y in (-0.44, 0.36)]

    def tool(man, body):
        steel = once("people rebar", leather, (0.115, 0.058, 0.036), 0.75, 0.8)
        man.add("steel mat", join(*[rod(line, (0.008,) * 3, 6) for line in lines]), steel)
        man.add("blocks", join(*feet), once("people blocks", fabric, (0.30, 0.29, 0.27), 0.15, 0.95, 0.0), bevel=0.004)

    return tool


# ---------------------------------------------------------------- who they are


def cloth_of(name, colour, **options):
    return lambda: once(f"people {name}", fabric, colour, **options)


def dusty(n, shade):
    """Dust that has settled on the lower legs."""
    at = _attribute(n, "rest")
    height = n.add("ShaderNodeSeparateXYZ", {0: at}).outputs[2]
    low = n.add("ShaderNodeMapRange", {0: height, 1: 0.75, 2: 0.05}).outputs[0]
    patches = n.ramp(n.noise(at, 7.0, 6.0, 0.65), (0.38, (0.12,) * 3), (0.72, (0.62,) * 3))
    return n.mix(n.math("MULTIPLY", patches, low), shade, (0.27, 0.215, 0.155))


BLUE, PALE, CREAM = (0.27, 0.36, 0.49), (0.40, 0.44, 0.50), (0.50, 0.46, 0.38)
GREY, SAND, MOSS, ROSE = (0.20, 0.235, 0.27), (0.40, 0.36, 0.29), (0.13, 0.16, 0.12), (0.36, 0.30, 0.25)
VESTS = {"lime": (0.44, 0.64, 0.05), "orange": (0.80, 0.13, 0.015)}
HELMETS = {"white": (0.66, 0.66, 0.64), "yellow": (0.66, 0.35, 0.006), "orange": (0.62, 0.085, 0.006)}


def _cut(make, *sizes, **options):
    """A garment to be cut later, when the wearer's measurements are known."""
    return lambda rest, build: make(rest, build, *sizes, **options)


def _tucked(cuff, under=False):
    """A tucked shirt; one worn under a vest is cut closer."""
    return _cut(shirt, cuff, 0.060, True, *((0.4, 0.021, 0.80, 1.02) if under else ()))


def _vest(kind):
    return vest, cloth_of(f"vest {kind}", VESTS[kind], paint=reflectors, rough=0.7, crumple=0.16)


def _checked(size, colour, line, thin):
    return cloth_of(f"checks {size}", colour, paint=checks(size, line, thin))


def _shirt_and_trousers():
    return Look(
        (0.245, 0.138, 0.088), Build(), Face(moustache=0.9, beard=0.25), hair_short(),
        {
            "trousers": (trousers, cloth_of("trousers 0", (0.050, 0.049, 0.052), crumple=0.16)),
            "shirt": (_tucked(1.30), cloth_of("shirt 0", BLUE)),
        },
        bare=1.0, manner={"look": (-5, 1, 5)}, extras=(with_belt, with_collar("people shirt 0", BLUE)),
    )


def _kurta_and_scarf():
    return Look(
        (0.300, 0.178, 0.118), Build("woman"), Face(0.86, 0.86, 0.72, 0.047, -0.003, crop=0.0), hair_long,
        {
            "trousers": (_cut(trousers, 0.0, 0.084, 0.078, 1.95, 0.013, 1.05),
                         cloth_of("trousers 1", (0.52, 0.48, 0.41))),
            "tunic": (kurta, cloth_of("tunic", (0.040, 0.112, 0.128), paint=border(0.505, 0.528, (0.42, 0.27, 0.09)))),
            "scarf": (scarf, cloth_of("scarf", (0.58, 0.37, 0.13), sheen=0.3)),
        },
        bare=1.0, shoes="sandal", manner={"look": (-8, -1, 6), "swing": 13.0, "elbow": 19.0, "out": 12.0, "tuck": 0.03},
    )


def _site_engineer():
    return Look(
        (0.215, 0.118, 0.074), Build("man", 1.05, 0.016), Face(1.06, 1.08, 1.05, 0.060, 0.002, 0.95),
        hair_short(0.002, 0.0, top=0.085),
        {
            "trousers": (_cut(trousers, 0.05), cloth_of("trousers 2", (0.028, 0.032, 0.044), crumple=0.16)),
            "shirt": (_tucked(1.90, True), cloth_of("shirt 2", PALE)),
            "vest": _vest("lime"),
        },
        bare=1.6, manner={"look": (4, 0, 3), "hold": hold_drawings}, curl=(48, 28),
        extras=(with_collar("people shirt 2", PALE), with_helmet("white"), with_drawings),
    )


def _shoulder_bag():
    return Look(
        (0.270, 0.155, 0.100), Build("man", 0.96), Face(0.97, 0.95, 1.0, 0.055, -0.002, 0.5, 0.65),
        hair_short(0.012, 0.010, -0.010),
        {
            "trousers": (_cut(trousers, 0.0, hem=0.062, stack=1.14),
                         cloth_of("trousers 3", (0.036, 0.052, 0.088), wear=0.22, crumple=0.2)),
            "shirt": (_cut(shirt, 0.76, -0.085, sleeve=0.027),
                      _checked(0.062, CREAM, (0.50, 0.24, 0.17), (0.09, 0.10, 0.15))),
        },
        bare=0.5, shoes="trainer", manner={"look": (-3, -2, 7), "hold": hold_strap, "lean": 5.0}, curl=(62, 28),
        extras=(with_collar("people collar 3", CREAM), with_bag),
    )


def _crew(tone, build, face, helmet, vest_colour, cuff, cloth, collar_colour, trouser_colour):
    """Somebody of the crew: work clothes, boots, vest and helmet."""
    work = cloth_of("work trousers %.3f" % trouser_colour[0], trouser_colour, wear=0.25, crumple=0.2, paint=dusty)
    return lambda: Look(
        tone, build, face, hair_short(0.003, 0.0, top=0.085),
        {
            "trousers": (_cut(trousers, 0.05, hem=0.066, shoe=0.014), work),
            "shirt": (_tucked(cuff, True), cloth),
            "vest": _vest(vest_colour),
        },
        bare=cuff - 0.27, shoes="boot",
        extras=(with_collar("people collar %.3f" % collar_colour[0], collar_colour), with_helmet(helmet)),
    )


LOOKS = {0: _shirt_and_trousers, 1: _kurta_and_scarf, 2: _site_engineer, 3: _shoulder_bag}
CREW = {
    0: _crew((0.150, 0.080, 0.050), Build("man", 0.98), Face(moustache=0.9, beard=0.5), "yellow", "orange",
             1.20, cloth_of("work shirt 0", GREY, wear=0.2), GREY, (0.060, 0.054, 0.046)),
    1: _crew((0.185, 0.100, 0.062), Build("man", 0.94), Face(0.96, 0.96, moustache=0.4, beard=0.3), "orange", "lime",
             0.78, _checked(0.055, ROSE, (0.40, 0.17, 0.14), (0.06, 0.06, 0.09)), ROSE, (0.155, 0.125, 0.085)),
    2: _crew((0.135, 0.072, 0.046), Build("man", 1.06, 0.022), Face(1.05, 1.08, neck=0.060, moustache=1.0, beard=0.7),
             "yellow", "lime", 1.25, cloth_of("work shirt 2", SAND, wear=0.2), SAND, (0.034, 0.041, 0.058)),
    3: _crew((0.170, 0.092, 0.058), Build("man", 1.0), Face(1.02, beard=0.6), "orange", "orange",
             1.88, cloth_of("work shirt 3", MOSS, wear=0.2), MOSS, (0.085, 0.084, 0.082)),
}
_looks, _figures = {}, {}


def _look(book, number):
    key = (id(book), number)
    if key not in _looks:
        _looks[key] = book[number]()
    return _looks[key]


def _figure(name, make):
    """The collection of a figure; asking twice for the same one gives the same collection."""
    old = bpy.data.collections.get(kit.PREFIX + name)
    if old is None or name not in _figures:
        _figures[name] = True
        old = make(name)
    return old


def person(m, look=0, phase=0.0, height=HEIGHT):
    """Somebody walking towards +x at `phase` (0..1) of a full cycle of two steps; the right heel lands at 0.

    look: 0 man in shirt and trousers, 1 woman in kurta and scarf, 2 site engineer, 3 man with a shoulder bag."""

    def make(name):
        who = _look(LOOKS, look)
        man = Figure(name, height / HEIGHT)
        dress(man, who, stroll(who.rest, phase, **who.manner), wind=0.00035)
        return man.col

    return _figure(f"person {look} at {phase % 1.0:.4f}, {height:.2f} m", make)


def worker(m, look=0, pose="stand"):
    """Somebody of the building crew facing +x.

    look: 0..3, different people and clothes. Even looks and odd looks use different tools.
    pose: "stand" (hand on the hip, or reading a clipboard), "carry" (a plank or a pan on the shoulder),
    "point" (up at the work) or "bend" (shovelling, or tying steel)."""

    def make(name):
        who = _look(CREW, look)
        man = Figure(name)
        goal, tools, hands = POSES[pose](who.build, look % 2)
        body = dress(man, who, settle(who.rest, goal), **hands)
        for tool in tools:
            tool(man, body)
        return man.col

    return _figure(f"worker {look} {pose}", make)


def row(figures, gap=1.1):
    """Several figures side by side, to compare them in a preview."""
    col = kit.asset("people in a row")
    for n, part in enumerate(figures):
        spot = bpy.data.objects.new(part.name, None)
        spot.instance_type, spot.instance_collection = "COLLECTION", part
        spot.location.x = (n - (len(figures) - 1) / 2) * gap
        col.objects.link(spot)
    return col
