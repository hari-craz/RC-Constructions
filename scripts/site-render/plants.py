"""The planting of a Kerala plot: coconut palms, garden trees, shrubs, pots, lawn and the belt behind.

Every leaf is a small bent face, never a picture on a card. Each vertex carries three numbers in the
mesh attribute "leaf", which the materials turn into colour. They travel with the mesh, so a pattern
never swims when a copy is moved or turned:

    tone   0 = old leaf deep in the crown ... 1 = young leaf at a sunny tip
    age    0 = fresh ... 0.4 = yellowing ... 1 = dry and brown
    along  0 = foot of the leaf ... 1 = its tip

Asking twice for the same plant in one build returns the same asset, so placing it again is free.
"""

import math
import random

import bpy
from mathutils import Vector, kdtree, noise

import kit
import materials
from kit import PREFIX

DATA = "leaf"
UP = Vector((0.0, 0.0, 1.0))
DOWN = -UP
WIND = Vector((0.22, 0.07, 0.0))  # a light evening breeze: everything that hangs leans the same way
GOLDEN = math.radians(137.508)  # the turn between one leaf and the next on most plants


# ---------------------------------------------------------------------------------------------
# Geometry
# ---------------------------------------------------------------------------------------------


def _mix(a, b, t):
    return a + (b - a) * t


def _clamp(t, low=0.0, high=1.0):
    return max(low, min(high, t))


def _flat(turn):
    """The level direction at an angle around the plant."""
    return Vector((math.cos(turn), math.sin(turn), 0.0))


def _turns(sides):
    return [math.tau * i / sides for i in range(sides)]


def _any(rng):
    """A random direction."""
    z = rng.uniform(-1.0, 1.0)
    return _flat(rng.uniform(0.0, math.tau)) * math.sqrt(1.0 - z * z) + UP * z


def _somewhere(rng):
    """A random place in the noise field, so that no two plants get the same lumps."""
    return Vector((rng.uniform(-99, 99), rng.uniform(-99, 99), rng.uniform(-99, 99)))


def _square_to(d, hint):
    """The part of `hint` at right angles to the unit vector `d`, as a unit vector."""
    side = hint - d * hint.dot(d)
    if side.length < 1e-4:
        side = d.orthogonal()
    return side.normalized()


def _dome(rng, count, low, wobble=0.35):
    """Directions spread evenly over a dome, from the top down to `low` below it (2 = a full ball)."""
    turn = rng.uniform(0, math.tau)
    for i in range(count):
        z = 1 - low * (i + 0.5) / count
        yield _flat(turn + i * GOLDEN + rng.gauss(0, wobble)) * math.sqrt(max(0.0, 1 - z * z)) + UP * z


class Mass:
    """One mesh in the making: leaves, ribbons and tubes that share a material."""

    def __init__(self, name, mat):
        self.name, self.material = name, mat
        self.verts, self.faces, self.data = [], [], []

    def add(self, points, faces, data):
        base = len(self.verts)
        self.verts += points
        self.data += data
        for face in faces:
            self.faces.append(tuple(base + i for i in face))

    def leaf(self, foot, d, face, length, width, droop, tone, age=0.0):
        """A pointed leaf that bends towards its tip. `face` is the way its upper side looks."""
        face = _square_to(d, face)
        side = d.cross(face) * (width / 2)
        a = foot + d * (0.30 * length)
        d = (d - face * droop).normalized()
        b = a + d * (0.38 * length)
        tip = b + (d - face * droop).normalized() * (0.32 * length)
        self.add(
            (foot, a - side, a + side, b - side * 0.78, b + side * 0.78, tip),
            ((0, 2, 1), (1, 2, 4, 3), (3, 4, 5)),
            [(tone, age, along) for along in (0.0, 0.3, 0.3, 0.7, 0.7, 1.0)],
        )

    def chip(self, foot, d, face, length, width, droop, tone, age=0.0):
        """The cheapest leaf: one kite-shaped face with a bend across its widest point."""
        face = _square_to(d, face)
        side = d.cross(face) * (width / 2)
        middle = foot + d * (0.42 * length)
        tip = middle + (d - face * droop).normalized() * (0.58 * length)
        # Faces split between their first and third corner, so that is where the bend goes
        self.add(
            (middle + side, tip, middle - side, foot),
            ((0, 1, 2, 3),),
            ((tone, age, 0.4), (tone, age, 1.0), (tone, age, 0.4), (tone, age, 0.0)),
        )

    def ribbon(self, spine, halves, tone, ages):
        """A long blade that ends in a point: one spine point, half-width vector and age per step."""
        last = len(spine) - 1
        points, data = [], []
        for k in range(last):
            points += [spine[k] - halves[k], spine[k] + halves[k]]
            data += [(tone, ages[k], k / last)] * 2
        points.append(spine[last])
        data.append((tone, ages[last], 1.0))
        faces = [(2 * k, 2 * k + 1, 2 * k + 3, 2 * k + 2) for k in range(last - 1)]
        faces.append((2 * last - 2, 2 * last - 1, 2 * last))
        self.add(points, faces, data)

    def rings(self, rows, data, cap=False):
        """Closed rows of points, each joined to the next: stems, pots, nuts and other round things."""
        sides, faces = len(rows[0]), []
        for k in range(len(rows) - 1):
            for i in range(sides):
                j = (i + 1) % sides
                faces.append((k * sides + i, k * sides + j, (k + 1) * sides + j, (k + 1) * sides + i))
        if cap:
            faces.append(tuple((len(rows) - 1) * sides + i for i in range(sides)))
        self.add([p for row in rows for p in row], faces, [value for value in data for _ in range(sides)])

    def tube(self, path, radii, sides=6, tones=0.5, age=0.0, flat=1.0, across=None):
        """A round (or flattened) stem along a path. `tones` may be one number or one per point."""
        last = len(path) - 1
        tones = tones if isinstance(tones, (list, tuple)) else [tones] * (last + 1)
        side = across or (path[1] - path[0]).orthogonal()
        rows, data = [], []
        for k, centre in enumerate(path):
            d = (path[min(k + 1, last)] - path[max(k - 1, 0)]).normalized()
            side = _square_to(d, side)  # carried along the path, so the tube never twists
            other = d.cross(side) * flat
            rows.append([centre + (side * math.cos(t) + other * math.sin(t)) * radii[k] for t in _turns(sides)])
            data.append((tones[k], age, k / last))
        self.rings(rows, data, cap=True)

    def lump(self, centre, radius, rows=7, sides=14):
        """A closed body; `radius(direction)` gives its size."""
        levels = []
        for j in range(rows + 1):
            a = math.pi * (1 - j / rows)
            ways = [_flat(t) * math.sin(a) + UP * math.cos(a) for t in _turns(sides)]
            levels.append([centre + d * radius(d) for d in ways])
        self.rings(levels, [(0.5, 0.0, 0.5)] * (rows + 1))

    def build(self, col):
        mesh = bpy.data.meshes.new(f"{col.name} {self.name}")
        mesh.from_pydata(self.verts, [], self.faces)
        mesh.shade_smooth()
        values = mesh.attributes.new(DATA, "FLOAT_VECTOR", "POINT")
        values.data.foreach_set("vector", [number for row in self.data for number in row])
        mesh.materials.append(self.material)
        col.objects.link(bpy.data.objects.new(mesh.name, mesh))


# ---------------------------------------------------------------------------------------------
# Assets
# ---------------------------------------------------------------------------------------------


def _store(m):
    """What this module has made so far in the current build: materials, shared parts and plants."""
    return m.setdefault("plants", {})


def _once(m, name, grow):
    """Models an asset the first time a build asks for it. `grow(rng, col)` returns its meshes."""
    made = _store(m)
    if name not in made:
        # Free the meshes of an earlier build, or an open Blender window would collect them
        old = bpy.data.collections.get(PREFIX + name)
        meshes = [obj.data for obj in old.objects if obj.type == "MESH"] if old else []
        col = made[name] = kit.asset(name)
        bpy.data.batch_remove([mesh for mesh in meshes if mesh.users == 0])
        for mass in grow(random.Random(name), col):
            mass.build(col)
    return made[name]


def _paint(m, name):
    """The material of that name from the table PAINTS, made once per build."""
    made = _store(m)
    if name not in made:
        made[name] = PAINTS[name](name)
    return made[name]


def _copy(col, part, at, turn, scale, tip=(0.0, 0.0)):
    """Puts a copy of a shared part inside an asset. Copies cost no geometry."""
    empty = bpy.data.objects.new(f"{col.name} copy", None)
    empty.instance_type, empty.instance_collection = "COLLECTION", part
    empty.location, empty.rotation_euler, empty.scale = at, (*tip, turn), scale
    empty.empty_display_size = 0.01
    col.objects.link(empty)


# ---------------------------------------------------------------------------------------------
# Materials
# ---------------------------------------------------------------------------------------------


def _values(n):
    """(tone, age, along) as sockets."""
    vector = n.add("ShaderNodeAttribute", attribute_name=DATA).outputs["Vector"]
    return n.add("ShaderNodeSeparateXYZ", {0: vector}).outputs


def _here(n, scale=(1.0, 1.0, 1.0)):
    """The position on the plant itself, stretched if wanted."""
    p = n.add("ShaderNodeTexCoord").outputs["Object"]
    return n.add("ShaderNodeMapping", {"Vector": p, "Scale": scale}).outputs[0]


def _drift(n, scale, cloud, copy):
    """A slow change of tone through the plant and from one copy of it to the next, around zero."""
    patch = n.noise(_here(n), scale, 3.0)
    chance = n.add("ShaderNodeObjectInfo").outputs["Random"]
    a = n.math("MULTIPLY", n.math("SUBTRACT", patch, 0.5), cloud)
    b = n.math("MULTIPLY", n.math("SUBTRACT", chance, 0.5), copy)
    return n.math("ADD", a, b)


def _finish(mat, n, out, shader, swatch):
    n.tree.links.new(shader.outputs[0], out.inputs["Surface"])
    mat.diffuse_color = (*swatch, 1.0)
    return mat


# Colours of a leaf that is past its best, by age
DRY = ((0.0, (0.15, 0.16, 0.033)), (0.4, (0.31, 0.245, 0.07)), (0.7, (0.25, 0.155, 0.075)), (1.0, (0.18, 0.128, 0.082)))


def _foliage(name, *fresh, gloss=0.42, shine=0.35, glow=0.36, pale=0.35, scale=1.3, foot=1.0, copy=0.14):
    """A two-sided leaf: paler below, glossy above, with some light coming through.

    `fresh` colours it by tone, `foot` darkens the end near the stem, `copy` sets the copies apart.
    """
    mat, n, out = materials.material(name)
    tone, age, along = _values(n)
    colour = n.ramp(n.math("ADD", tone, _drift(n, scale, 0.55, copy)), *fresh)
    colour = n.mix(n.math("MULTIPLY", age, 2.6, clamp=True), colour, n.ramp(age, *DRY))
    if foot < 1:
        colour = n.mix(1.0, colour, n.ramp(along, (0.0, (foot,) * 3), (0.6, (1.0, 1.0, 1.0))), "MULTIPLY")
    below = n.add("ShaderNodeNewGeometry").outputs["Backfacing"]
    face = n.mix(n.math("MULTIPLY", below, pale), colour, (0.17, 0.185, 0.11))
    shader = n.add("ShaderNodeBsdfPrincipled", {"Base Color": face, "Roughness": gloss, "Specular IOR Level": shine})
    if glow:
        through = n.mix(n.math("SUBTRACT", 1.0, age), colour, (1.7, 1.5, 0.65), "MULTIPLY")
        light = n.add("ShaderNodeBsdfTranslucent", {"Color": through}).outputs[0]
        shader = n.add("ShaderNodeMixShader", {0: glow, 1: shader.outputs[0], 2: light})
    return _finish(mat, n, out, shader, fresh[len(fresh) // 2][1])


def _matte(name, dark, light, scale=9.0, roughness=0.95, bump=0.4):
    """Earth, terracotta, cement: a dull surface with an uneven colour."""
    mat, n, out = materials.material(name)
    fine, broad = n.noise(_here(n), scale * 7, 6.0, 0.65), n.noise(_here(n), scale, 5.0, 0.6)
    both = n.math("ADD", n.math("MULTIPLY", fine, 0.35), n.math("MULTIPLY", broad, 0.65))
    look = {
        "Base Color": n.ramp(both, (0.34, dark), (0.66, light)),
        "Roughness": roughness,
        "Specular IOR Level": 0.25,
        "Normal": n.bump(fine, bump, 0.006),
    }
    return _finish(mat, n, out, n.add("ShaderNodeBsdfPrincipled", look), light)


def _depths(name, scale):
    """The inside of a bush, seen through gaps: cells the size of its leaves, most of them in the dark."""
    mat, n, out = materials.material(name)
    cells = n.add("ShaderNodeTexVoronoi", {"Vector": _here(n), "Scale": scale})
    chance = n.add("ShaderNodeSeparateColor", {0: cells.outputs["Color"]}).outputs[0]
    colour = n.ramp(chance, (0.0, (0.006, 0.010, 0.004)), (0.6, (0.018, 0.027, 0.009)), (1.0, (0.050, 0.068, 0.020)))
    normal = n.bump(n.math("ADD", chance, cells.outputs["Distance"]), 1.0, 0.03)
    look = {"Base Color": colour, "Roughness": 0.8, "Specular IOR Level": 0.15, "Normal": normal}
    return _finish(mat, n, out, n.add("ShaderNodeBsdfPrincipled", look), (0.018, 0.027, 0.009))


def _palm_trunk(name):
    """Ash-grey bark with a dark scar for every fallen frond. `along` counts the scars."""
    mat, n, out = materials.material(name)
    tone, _, scars = _values(n)
    tilt = n.math("MULTIPLY", n.noise(_here(n), 3.1, 4.0), 2.6)
    ledge = n.ramp(
        n.math("FRACT", n.math("ADD", scars, tilt)),
        (0.0, (0.0, 0.0, 0.0)), (0.10, (0.1, 0.1, 0.1)), (0.24, (1.0, 1.0, 1.0)), (1.0, (0.6, 0.6, 0.6)),
    )
    crack = n.noise(_here(n, (22.0, 22.0, 2.2)), 1.0, 6.0, 0.65)
    patch = n.noise(_here(n), 1.7, 7.0, 0.62)
    colour = n.ramp(
        n.math("ADD", n.math("MULTIPLY", patch, 0.6), n.math("MULTIPLY", crack, 0.4)),
        (0.3, (0.105, 0.082, 0.062)), (0.5, (0.22, 0.19, 0.152)), (0.68, (0.37, 0.343, 0.295)),
    )
    colour = n.mix(1.0, colour, n.mix(0.5, (1.0, 1.0, 1.0), ledge), "MULTIPLY")
    colour = n.mix(tone, (0.085, 0.070, 0.046), colour)
    bump = n.bump(n.math("ADD", ledge, n.math("MULTIPLY", crack, 0.7)), 0.7, 0.02)
    look = {"Base Color": colour, "Roughness": 0.9, "Specular IOR Level": 0.2, "Normal": bump}
    return _finish(mat, n, out, n.add("ShaderNodeBsdfPrincipled", look), (0.21, 0.18, 0.145))


def _bark(name):
    """Grey-brown, cracked lengthwise, with pale lichen and a green tinge on some of it."""
    mat, n, out = materials.material(name)
    crack = n.noise(_here(n, (13.0, 13.0, 2.6)), 1.0, 8.0, 0.68, 0.6)
    patch = n.noise(_here(n), 2.1, 6.0, 0.6)
    colour = n.ramp(crack, (0.33, (0.040, 0.031, 0.022)), (0.52, (0.130, 0.106, 0.080)), (0.72, (0.225, 0.194, 0.156)))
    colour = n.mix(n.ramp(patch, (0.52, (0, 0, 0)), (0.70, (0.65, 0.65, 0.65))), colour, (0.26, 0.25, 0.20))
    colour = n.mix(n.ramp(patch, (0.30, (0.5, 0.5, 0.5)), (0.42, (0, 0, 0))), colour, (0.088, 0.092, 0.045))
    look = {"Base Color": colour, "Roughness": 0.92, "Specular IOR Level": 0.2, "Normal": n.bump(crack, 0.9, 0.03)}
    return _finish(mat, n, out, n.add("ShaderNodeBsdfPrincipled", look), (0.13, 0.106, 0.08))


def _sword_leaf(name):
    """Snake plant: wavy pale bands across a dark leaf with a yellow edge, where `tone` is 1."""
    mat, n, out = materials.material(name)
    edge, own, _ = _values(n)
    lift = n.add("ShaderNodeCombineXYZ", {2: n.math("MULTIPLY", own, 300.0)}).outputs[0]
    at = n.add("ShaderNodeVectorMath", {0: _here(n, (11.0, 11.0, 46.0)), 1: lift}, operation="ADD").outputs[0]
    bands = n.noise(at, 1.0, 4.0, 0.6, 0.7)
    colour = n.ramp(bands, (0.38, (0.020, 0.040, 0.015)), (0.50, (0.048, 0.080, 0.031)), (0.62, (0.130, 0.162, 0.085)))
    colour = n.mix(n.add("ShaderNodeMapRange", {0: edge, 1: 0.35, 2: 0.6}).outputs[0], colour, (0.38, 0.335, 0.10))
    look = {"Base Color": colour, "Roughness": 0.38, "Specular IOR Level": 0.4}
    return _finish(mat, n, out, n.add("ShaderNodeBsdfPrincipled", look), (0.05, 0.08, 0.03))


PAINTS = {
    "palm leaf": lambda name: _foliage(
        name, (0.0, (0.026, 0.044, 0.014)), (0.4, (0.066, 0.098, 0.024)),
        (0.75, (0.142, 0.172, 0.040)), (1.0, (0.230, 0.228, 0.060)), gloss=0.36,
    ),
    # Stalks and midribs: pale and waxy
    "palm rib": lambda name: _foliage(
        name, (0.0, (0.070, 0.082, 0.022)), (0.5, (0.20, 0.20, 0.055)), (1.0, (0.35, 0.30, 0.09)), glow=0.0, pale=0.0,
    ),
    "palm trunk": _palm_trunk,
    "coconut": lambda name: _foliage(
        name, (0.0, (0.060, 0.088, 0.022)), (0.4, (0.15, 0.17, 0.036)), (0.75, (0.31, 0.23, 0.055)),
        (1.0, (0.27, 0.135, 0.05)), gloss=0.62, shine=0.25, glow=0.0, pale=0.0, scale=9.0,
    ),
    "tree leaf": lambda name: _foliage(
        name, (0.0, (0.022, 0.036, 0.013)), (0.35, (0.050, 0.079, 0.021)), (0.62, (0.104, 0.138, 0.033)),
        (0.85, (0.185, 0.198, 0.050)), (1.0, (0.250, 0.205, 0.078)), gloss=0.40, scale=0.9,
    ),
    "tree bark": _bark,
    "shrub leaf": lambda name: _foliage(
        name, (0.0, (0.028, 0.046, 0.016)), (0.35, (0.070, 0.108, 0.027)), (0.65, (0.150, 0.190, 0.044)),
        (0.88, (0.250, 0.262, 0.066)), (1.0, (0.320, 0.285, 0.088)), gloss=0.46, shine=0.28, scale=2.6,
    ),
    "areca leaf": lambda name: _foliage(
        name, (0.0, (0.034, 0.055, 0.015)), (0.45, (0.092, 0.126, 0.028)),
        (0.8, (0.190, 0.208, 0.044)), (1.0, (0.280, 0.258, 0.060)), shine=0.32, scale=2.0,
    ),
    "vine leaf": lambda name: _foliage(
        name, (0.0, (0.026, 0.046, 0.014)), (0.4, (0.064, 0.102, 0.024)),
        (0.75, (0.138, 0.180, 0.040)), (1.0, (0.235, 0.255, 0.070)), gloss=0.5, shine=0.28, scale=3.0,
    ),
    "sword leaf": _sword_leaf,
    "grass blade": lambda name: _foliage(
        name, (0.0, (0.045, 0.062, 0.018)), (0.35, (0.085, 0.120, 0.027)), (0.65, (0.155, 0.190, 0.043)),
        (0.88, (0.235, 0.236, 0.066)), (1.0, (0.300, 0.265, 0.100)), gloss=0.5, shine=0.25, pale=0.15, foot=0.4,
    ),
    "belt leaf": lambda name: _foliage(
        name, (0.0, (0.026, 0.040, 0.015)), (0.35, (0.060, 0.086, 0.025)), (0.62, (0.118, 0.148, 0.040)),
        (0.85, (0.195, 0.205, 0.060)), (1.0, (0.260, 0.230, 0.085)), gloss=0.5, shine=0.25, scale=0.5, copy=0.26,
    ),
    "belt leaf dark": lambda name: _foliage(
        name, (0.0, (0.020, 0.033, 0.015)), (0.35, (0.044, 0.069, 0.024)), (0.62, (0.086, 0.117, 0.034)),
        (0.85, (0.155, 0.170, 0.050)), (1.0, (0.230, 0.185, 0.080)), gloss=0.45, shine=0.3, scale=0.5, copy=0.26,
    ),
    "belt leaf light": lambda name: _foliage(
        name, (0.0, (0.034, 0.048, 0.016)), (0.35, (0.078, 0.104, 0.028)), (0.62, (0.150, 0.176, 0.044)),
        (0.85, (0.235, 0.240, 0.066)), (1.0, (0.300, 0.265, 0.092)), gloss=0.55, shine=0.2, scale=0.5, copy=0.26,
    ),
    "banana leaf": lambda name: _foliage(
        name, (0.0, (0.045, 0.072, 0.018)), (0.4, (0.105, 0.155, 0.030)), (0.75, (0.185, 0.235, 0.048)),
        (1.0, (0.270, 0.285, 0.075)), gloss=0.4, shine=0.35, glow=0.45,
    ),
    "bush shade": lambda name: _depths(name, 19.0),
    "belt shade": lambda name: _depths(name, 7.0),
    "turf": lambda name: _matte(name, (0.026, 0.022, 0.012), (0.078, 0.084, 0.028), 3.0),
    "potting soil": lambda name: _matte(name, (0.018, 0.012, 0.008), (0.062, 0.043, 0.030), 14.0),
    "planter grey": lambda name: _matte(name, (0.055, 0.055, 0.054), (0.092, 0.091, 0.087), 4.0, 0.62, 0.15),
    "pot clay": lambda name: _matte(name, (0.235, 0.085, 0.042), (0.40, 0.165, 0.085), 5.0, 0.85),
}


# ---------------------------------------------------------------------------------------------
# Coconut palm
# ---------------------------------------------------------------------------------------------

BARE = 0.2  # the share of a frond that is stalk, before the first leaflet


class Spine:
    """The curved midrib of a frond, with its forward, sideways and upper directions at any point."""

    def __init__(self, foot, azimuth, tilt, bend, length, sway=0.0, roll=0.0, twist=0.0, snap=9.0, steps=16):
        self.steps, self.points, self.ahead, self.aside = steps, [foot], [], []
        for k in range(steps + 1):
            s = k / steps
            angle = min(tilt + bend * s**1.4 + (0.95 if s > snap else 0.0), math.radians(176))
            turn = azimuth + sway * s * s
            ahead = _flat(turn) * math.sin(angle) + UP * math.cos(angle)
            level = Vector((-math.sin(turn), math.cos(turn), 0.0))
            r = roll + twist * s
            self.ahead.append(ahead)
            self.aside.append(level * math.cos(r) + ahead.cross(level) * math.sin(r))
            if k < steps:
                self.points.append(self.points[-1] + ahead * (length / steps))

    def at(self, s):
        k = min(int(s * self.steps), self.steps - 1)
        f = s * self.steps - k
        ahead = self.ahead[k].lerp(self.ahead[k + 1], f).normalized()
        return self.points[k].lerp(self.points[k + 1], f), ahead, _square_to(ahead, self.aside[k])


class Look:
    """How the leaflets of one frond grow: size in metres, and how limp, open and lifted they are."""

    def __init__(self, pairs, reach, width, limp, tone, age=0.0, lift=0.15, closed=1.0, thick=0.05):
        self.pairs, self.reach, self.width, self.limp = pairs, reach, width, limp
        self.tone, self.age, self.lift, self.closed, self.thick = tone, age, lift, closed, thick


def _leaflet(leaves, rng, foot, d, across, length, width, limp, tone, age):
    """A long narrow blade that hangs further with every step."""
    marks, shape = (0.0, 0.14, 0.34, 0.56, 0.79, 1.0), (0.4, 0.95, 1.0, 0.8, 0.48)
    burnt = rng.random() < 0.3
    pull = DOWN + WIND * rng.uniform(0.4, 1.6)
    across = _square_to(d, across + d.cross(across) * rng.gauss(0.0, 0.5))
    spine, halves = [foot], []
    for k in range(5):
        halves.append(across * (width * shape[k] / 2))
        spine.append(spine[-1] + d * (length * (marks[k + 1] - marks[k])))
        d = (d + pull * (limp * (0.4 + 0.3 * k))).normalized()
        across = _square_to(d, across)
    leaves.ribbon(spine, halves, tone, [age] * 5 + [max(age, 0.75) if burnt else age])


def _reach(u):
    """The length of a leaflet along the frond, as a share of the longest."""
    return min(1.0, 0.55 + u / 0.25) * (1.0 - 0.76 * _clamp((u - 0.36) / 0.64) ** 1.8)


def _frond(leaves, ribs, rng, spine, look):
    """A midrib with two rows of leaflets. Neighbours move together, so gaps and overlaps appear."""
    last = len(spine.points) - 1
    taper = [0.9 * math.exp(-k / last / 0.045) + _mix(0.5, 0.09, min(1.0, k / last * 1.08)) for k in range(last + 1)]
    ribs.tube(spine.points, [look.thick * t for t in taper], 5, look.tone, look.age, 0.62, spine.aside[0])
    seed = rng.uniform(0, 99)
    for side in (-1, 1):
        for k in range(look.pairs):
            u = (k + rng.uniform(0.1, 0.9)) / look.pairs
            if rng.random() < 0.02 + 0.10 * look.age:
                continue
            group = noise.noise((u * 13.0, side * 5.0, seed))
            foot, ahead, aside = spine.at(BARE + (0.995 - BARE) * u)
            open_ = math.radians((_mix(74, 22, u**1.5) + 16 * group) * look.closed + rng.gauss(0, 4))
            above = look.lift + 0.45 * noise.noise((u * 9.0, seed, side * 3.0)) + rng.gauss(0, 0.08)
            out = (aside * side + ahead.cross(aside) * above).normalized()
            _leaflet(
                leaves, rng, foot, ahead * math.cos(open_) + out * math.sin(open_), ahead * side,
                look.reach * _reach(u) * rng.uniform(0.84, 1.08), look.width * _mix(1.0, 0.65, u),
                look.limp * rng.uniform(0.75, 1.25) * (1 + 0.5 * group), look.tone + rng.gauss(0, 0.07), look.age,
            )


def _crown(leaves, ribs, rng, centre, count, size, pairs, width, dead=2):
    """Fronds in a spiral: the youngest stands upright in the middle, the oldest hang down the stem."""
    turn = rng.uniform(0, math.tau)
    snapped = rng.randrange(count // 2, count - dead)
    for i in range(count):
        t = i / (count - 1)
        azimuth = turn + i * GOLDEN + rng.gauss(0, 0.2)
        tilt = math.radians(_mix(5, 114, t**0.94) + rng.gauss(0, 7) * min(1.0, 4 * t))
        length = size * min(1.0, 0.62 + 3.2 * t) * rng.uniform(0.86, 1.08)
        look = Look(
            pairs, size * 0.25, width, _mix(0.2, 0.62, min(1.0, t * 1.6)), 0.62 - 0.32 * t + rng.gauss(0, 0.07),
            lift=0.35 - 0.45 * t, closed=_clamp(0.12 + 9 * t, 0.12, 1.0), thick=size * 0.0132,
        )
        if i >= count - dead:  # dry fronds hang against the trunk until they fall
            tilt, length = math.radians(rng.uniform(140, 160)), length * 0.84
            look.age, look.limp, look.closed, look.width = rng.uniform(0.72, 1.0), 1.1, 0.6, width * 0.75
        elif i >= count - dead - 3:
            look.age = rng.uniform(0.04, 0.3)
        spine = Spine(
            centre + _flat(azimuth) * 0.09 + DOWN * (0.6 * t), azimuth, tilt,
            math.radians(38 + 30 * math.sin(tilt)) * rng.uniform(0.75, 1.25), length,
            sway=rng.gauss(0.05, 0.2) - 0.25 * math.sin(azimuth), roll=rng.gauss(0, 0.22),
            twist=rng.gauss(0, 0.6), snap=0.55 if i == snapped else 9.0,
        )
        _frond(leaves, ribs, rng, spine, look)


def _sheath(trunk, ribs, rng, top):
    """The brown fibre that wraps the feet of the fronds, and two dry flower sheaths."""
    path = [top + UP * z for z in (-0.5, -0.3, -0.05, 0.2, 0.4, 0.52)]
    trunk.tube(path, [0.10, 0.145, 0.185, 0.17, 0.10, 0.02], 12, 0.0)
    for _ in range(2):
        out = _flat(rng.uniform(0, math.tau))
        side = out.cross(UP) * 0.05
        d, spine = (out * 0.6 + UP).normalized(), [top + out * 0.14]
        for _ in range(6):
            spine.append(spine[-1] + d * 0.17)
            d = (d + out * 0.18 + DOWN * 0.42).normalized()
        ribs.ribbon(spine, [side * w for w in (0.4, 0.9, 1.0, 1.0, 0.8, 0.5)], 0.5, [0.85] * 7)


def _nuts(nuts, stalks, rng, centre):
    """Bunches of coconuts hanging from the feet of the lower fronds."""
    turn = rng.uniform(0, math.tau)
    for i in range(rng.randint(5, 7)):
        out = _flat(turn + i * GOLDEN)
        foot = centre + out * 0.12 + DOWN * rng.uniform(0.15, 0.55)
        knee = foot + out * rng.uniform(0.26, 0.42) + DOWN * 0.08
        end = knee + out * rng.uniform(0.02, 0.10) + DOWN * rng.uniform(0.32, 0.52)
        stalks.tube([foot, foot.lerp(knee, 0.6) + UP * 0.05, knee, end], [0.026, 0.024, 0.02, 0.012], 5, 0.9)
        tone = rng.uniform(0.1, 0.95)
        for k in range(rng.randint(6, 11)):
            ring = _flat(k * GOLDEN) * rng.uniform(0.07, 0.17)
            _coconut(nuts, rng, knee.lerp(end, rng.uniform(0.25, 1.15)) + ring, ring, tone + rng.gauss(0, 0.05))


def _coconut(nuts, rng, centre, out, tone):
    """An egg with three soft ridges, about 24 cm long."""
    size, rows = rng.uniform(0.088, 0.106), 6
    axis = (DOWN * 1.4 + out.normalized() * 0.7 + _any(rng) * 0.4).normalized()
    side = axis.orthogonal().normalized()
    other = axis.cross(side)
    around = [(side * math.cos(t) + other * math.sin(t)) * (1 + 0.05 * math.cos(3 * t)) for t in _turns(9)]
    levels = []
    for j in range(rows + 1):
        a = math.pi * j / rows
        middle = centre - axis * (math.cos(a) * size * 1.22)
        levels.append([middle + p * (size * math.sin(a)) for p in around])
    nuts.rings(levels, [(tone, 0.0, j / rows) for j in range(rows + 1)])


def _stem(trunk, rng, foot, height, lean, girth):
    """A slender trunk that leans out and straightens up; returns its top."""
    phase = rng.uniform(0, math.tau)
    path, radii, tones = [], [], []
    steps = max(12, round(height / 0.24))
    for k in range(steps + 1):
        t = k / steps
        z = height * t
        bow = 1 - (1 - t) ** 2.1
        sway = 0.09 * math.sin(phase + 5.2 * t) * math.sin(math.pi * t)
        path.append(foot + Vector((lean.x * bow + sway, lean.y * bow + sway * 0.6, z - 0.04)))
        swell = 0.95 * math.exp(-z / 0.30) + 0.18 * math.exp(-z / 1.3)
        radii.append(girth * (swell + _mix(1.0, 0.72, t)) * rng.uniform(0.985, 1.015))
        tones.append(_clamp(0.35 + z / 0.5))
    first = len(trunk.verts)
    trunk.tube(path, radii, 16, tones)
    # The scars sit 12 cm apart at the foot and 6 cm apart near the crown, where growth has slowed
    for i in range(first, len(trunk.verts)):
        tone, age, t = trunk.data[i]
        trunk.data[i] = (tone, age, height * (t / 0.12 + t * t * (1 / 0.06 - 1 / 0.12) / 2))
    return path[-1]


def _palm(m, rng, height):
    size = 4.7 * _clamp(height / 11.5, 0.7, 1.1)
    trunk, leaves = Mass("trunk", _paint(m, "palm trunk")), Mass("fronds", _paint(m, "palm leaf"))
    ribs, nuts = Mass("midribs", _paint(m, "palm rib")), Mass("nuts", _paint(m, "coconut"))
    lean = Vector((rng.choice((-1, 1)) * rng.uniform(0.5, 1.1), rng.uniform(-0.4, 0.4), 0))
    top = _stem(trunk, rng, Vector(), height - size * 0.74, lean, 0.145)
    _sheath(trunk, ribs, rng, top)
    _crown(leaves, ribs, rng, top + UP * 0.25, rng.randint(26, 30), size, 118, 0.044)
    _nuts(nuts, ribs, rng, top)
    return trunk, leaves, ribs, nuts


def palm(m, seed, height=11.5):
    """A coconut palm; `height` is the whole tree, up to the top of the crown."""
    return _once(m, f"palm {seed} {height:g}", lambda rng, col: _palm(m, rng, height))


# ---------------------------------------------------------------------------------------------
# Garden tree
# ---------------------------------------------------------------------------------------------


class Limbs:
    """The wood of a tree as a graph: every node knows its parent, the root is node 0."""

    def __init__(self, foot):
        self.points, self.parent, self.heading = [foot], [-1], [UP]

    def grow(self, parent, point):
        self.points.append(point)
        self.parent.append(parent)
        self.heading.append((point - self.points[parent]).normalized())
        return len(self.points) - 1

    def reach_for(self, rng, targets, step, kill, rounds=70):
        """Space colonisation: twigs grow towards the targets nearest to them until each is reached."""
        for _ in range(rounds):
            if not targets:
                return
            near = kdtree.KDTree(len(self.points))
            for i, p in enumerate(self.points):
                near.insert(p, i)
            near.balance()
            pulls = {}
            for t in targets:
                p, i, _ = near.find(t)
                pulls[i] = pulls.get(i, Vector()) + (t - p).normalized()
            ends = []
            for i, pull in pulls.items():
                d = pull.normalized() + self.heading[i] * 0.55 + _any(rng) * 0.22 + UP * 0.06
                ends.append(self.points[self.grow(i, self.points[i] + d.normalized() * step)])
            targets = [t for t in targets if all((t - e).length_squared > kill * kill for e in ends)]

    def children(self):
        lists = [[] for _ in self.points]
        for i, p in enumerate(self.parent):
            if p >= 0:
                lists[p].append(i)
        return lists

    def soften(self, passes=2):
        """Takes the zigzag out of the twigs."""
        kids = self.children()
        for _ in range(passes):
            for i, k in enumerate(kids):
                if self.parent[i] > 0 and len(k) == 1:
                    middle = (self.points[self.parent[i]] + self.points[k[0]]) / 2
                    self.points[i] = self.points[i].lerp(middle, 0.5)

    def girths(self, tip, power=2.35):
        """Every limb is as thick as the twigs it feeds (Leonardo's rule, a little softer)."""
        load = [0.0] * len(self.points)
        for i in range(len(self.points) - 1, 0, -1):
            load[i] = load[i] or tip**power
            load[self.parent[i]] += load[i]
        return [total ** (1 / power) for total in load]

    def chains(self, girth):
        """The limbs as runs of nodes, each starting inside the limb it grows from."""
        kids = self.children()
        open_ = [[0]]
        while open_:
            chain = open_.pop()
            while kids[chain[-1]]:
                first, *others = sorted(kids[chain[-1]], key=lambda i: -girth[i])
                open_ += [[chain[-1], other] for other in others]
                chain.append(first)
            yield chain


def _wood(mass, limbs, girth):
    """A tapering tube for every limb; the trunk flares where the roots spread."""
    for chain in limbs.chains(girth):
        path, radii = [limbs.points[i] for i in chain], [girth[i] for i in chain]
        thick = radii[1]
        if chain[0] == 0:
            radii = [r * (1 + 0.75 * math.exp(-max(p.z, 0.0) / (thick * 1.6))) for p, r in zip(path, radii)]
        else:
            radii[0] = min(radii[0], thick * 1.35)  # a collar where the limb leaves its parent
        mass.tube(path, radii, 12 if thick > 0.09 else 7 if thick > 0.035 else 5 if thick > 0.016 else 3)


def _skeleton(rng, fork, centre, lobes, step):
    """A short trunk, a few strong limbs, then twigs that fill the lobes of the crown."""
    limbs = Limbs(Vector((0, 0, -0.05)))
    lean = Vector((rng.uniform(-0.14, 0.14), rng.uniform(-0.08, 0.08), 0))
    node = 0
    for z in (0.1, 0.25, 0.45, 0.7, 1.0, 1.3, 1.6, 1.9, 2.2, 2.5):
        if z < fork:
            node = limbs.grow(node, lean * z + _any(rng) * (0.1 * step) + UP * z)
    turn, count = rng.uniform(0, math.tau), rng.randint(4, 6)
    for i in range(count):  # the lower limbs reach out, the last ones carry the trunk on upwards
        out = _flat(turn + i * GOLDEN + rng.gauss(0, 0.2))
        d, at = (out + UP * _mix(0.8, 2.4, i / (count - 1))).normalized(), node
        if i % 2:
            node = limbs.grow(node, limbs.points[node] + (UP * 2 - out * 0.6).normalized() * step)
        for _ in range(rng.randint(3, 6)):
            at = limbs.grow(at, limbs.points[at] + d * step)
            d = (d + UP * 0.05 + _any(rng) * 0.16).normalized()
    targets = []
    for at, r in lobes:
        out = (at - centre).normalized()
        targets += [at + (_any(rng) + out * 0.3) * r * rng.uniform(0.35, 0.95) for _ in range(70)]
    limbs.reach_for(rng, targets, step, step)
    limbs.soften()
    return limbs


def _whorl(leaves, rng, end, axis, count, size, tone):
    """Leaves crowded round the end of a twig, spreading out and hanging a little."""
    side = axis.orthogonal().normalized()
    other = axis.cross(side)
    turn = rng.uniform(0, math.tau)
    for k in range(count):
        t, spread = turn + k * GOLDEN, math.radians(rng.uniform(20, 100))
        d = axis * math.cos(spread) + (side * math.cos(t) + other * math.sin(t)) * math.sin(spread)
        d = (d + DOWN * rng.uniform(0.2, 1.1) + WIND * 0.2).normalized()
        length = size * rng.uniform(0.6, 1.2)
        leaves.chip(
            end - axis * (size * rng.random()), d, UP * 0.55 + axis * 0.9 + _any(rng) * 0.6, length,
            length * rng.uniform(0.25, 0.34), rng.uniform(0.1, 0.8), tone + rng.gauss(0, 0.075),
            rng.uniform(0.2, 0.7) if rng.random() < 0.012 else 0.0,
        )


def _tree(m, rng, height, spread):
    full = height * spread / (7.5 * 3.4)  # the size of the crown next to a full-grown one
    leaf_size = 0.155 * _clamp(full**0.18, 0.7, 1.15)
    leaf_count = min(100000, 100000 * full * (0.155 / leaf_size) ** 2)
    fork = height * rng.uniform(0.21, 0.26)
    rise = (height - fork) * 0.54
    centre = Vector((rng.uniform(-0.3, 0.3), rng.uniform(-0.2, 0.2), height - rise))
    lobes = []  # the rounded masses the crown is made of
    for d in _dome(rng, 16, 1.40, 0.3):
        far = rng.uniform(0.58, 0.76)
        at = centre + Vector((d.x * spread, d.y * spread, d.z * rise)) * far
        lobes.append((at, spread * rng.uniform(0.25, 0.42)))
    limbs = _skeleton(rng, fork, centre, lobes, 0.24 * _clamp(full**0.4, 0.5, 1.1))
    wood, leaves = Mass("wood", _paint(m, "tree bark")), Mass("leaves", _paint(m, "tree leaf"))
    _wood(wood, limbs, limbs.girths(0.0105))
    tips = [i for i, k in enumerate(limbs.children()) if not k]
    where = _somewhere(rng)
    for i in tips:
        end, axis = limbs.points[i], limbs.heading[i]
        out = (end - centre).normalized()
        at, r = min(lobes, key=lambda lobe: (lobe[0] - end).length / lobe[1])
        light = 0.40 + 0.20 * _clamp((end.z - at.z) / r, -1, 1) + 0.06 * out.z + rng.gauss(0, 0.06)
        light += 0.9 * max(0.0, noise.noise(end * 0.8 + where) - 0.25)  # patches of young leaves
        for _ in range(round(leaf_count / (len(tips) * 16))):
            d = (axis * 0.4 + out * 0.45 + _any(rng) * 0.95 + UP * 0.2).normalized()
            top = end + d * (leaf_size * rng.uniform(0.5, 2.9))
            _whorl(leaves, rng, top, d, rng.randint(12, 20), leaf_size, light + rng.gauss(0, 0.06))
    return wood, leaves


def tree(m, seed, height=7.5, spread=3.4):
    """A broad evergreen garden tree (mango); `spread` is the radius of its crown."""
    return _once(m, f"tree {seed} {height:g} {spread:g}", lambda rng, col: _tree(m, rng, height, spread))


# ---------------------------------------------------------------------------------------------
# Shrub and hedge
# ---------------------------------------------------------------------------------------------


def _sprig(leaves, rng, foot, axis, length, count, size, tone, slim=0.46):
    """A short shoot with leaves all round it; they get smaller and paler towards its tip."""
    side = axis.orthogonal().normalized()
    other = axis.cross(side)
    turn = rng.uniform(0, math.tau)
    for k in range(count):
        s = (k + rng.random()) / count
        t, spread = turn + k * GOLDEN, math.radians(_mix(84, 26, s) + rng.gauss(0, 9))
        d = axis * math.cos(spread) + (side * math.cos(t) + other * math.sin(t)) * math.sin(spread)
        d = (d + DOWN * rng.uniform(0.0, 0.35)).normalized()
        long = size * _mix(1.12, 0.66, s) * rng.uniform(0.8, 1.15)
        leaves.chip(
            foot + axis * (length * s), d, axis * 0.8 + UP * 0.5 + _any(rng) * 0.45, long,
            long * slim * rng.uniform(0.85, 1.15), rng.uniform(0.05, 0.6), tone + 0.20 * s + rng.gauss(0, 0.07),
            rng.uniform(0.25, 0.8) if rng.random() < 0.01 else 0.0,
        )


def _shrub(m, rng, size):
    leaves, wood = Mass("leaves", _paint(m, "shrub leaf")), Mass("wood", _paint(m, "tree bark"))
    heart = Mass("heart", _paint(m, "bush shade"))
    where, centre = _somewhere(rng), UP * (size * 0.42)

    def radius(d):
        lumps = 0.24 * noise.noise(d * 1.7 + where) + 0.13 * noise.noise(d * 3.9 + where)
        return size * math.hypot(math.hypot(d.x, d.y) * 0.60, d.z * 0.50) * (1 + lumps)

    heart.lump(centre, lambda d: radius(d) * 0.66)
    for _ in range(1180):
        d = (_any(rng) + UP * 0.35).normalized()
        foot = centre + d * radius(d) * rng.uniform(0.66, 0.94)
        if foot.z < 0.05 * size:
            continue
        axis = (d * 0.75 + UP * 0.45 + _any(rng) * 0.5).normalized()
        light = 0.36 + 0.20 * d.z + 0.5 * noise.noise(foot * (2.2 / size) + where)
        _sprig(leaves, rng, foot, axis, rng.uniform(0.05, 0.13), 11, 0.062, light)
    for _ in range(14):  # shoots that have outgrown the last clipping
        d = (_any(rng) + UP * 1.1).normalized()
        axis = (d + UP * 0.9 + _any(rng) * 0.25).normalized()
        _sprig(leaves, rng, centre + d * radius(d) * 0.9, axis, size * rng.uniform(0.18, 0.34), 15, 0.058, 0.62)
    for i in range(7):
        out = _flat(i * GOLDEN) * size
        path = [out * 0.05, out * 0.13 + UP * (0.12 * size), out * 0.24 + UP * (0.38 * size)]
        wood.tube(path, [0.013, 0.011, 0.008], 5)
    return leaves, wood, heart


def shrub(m, seed, size=0.8):
    """A rounded, loosely kept garden shrub about `size` high and a little wider."""
    return _once(m, f"shrub {seed} {size:g}", lambda rng, col: _shrub(m, rng, size))


def _on_box(rng, half):
    """A random point on the sides and the top of a box, evenly by area."""
    x, y, z = half
    face = rng.choices(range(5), (x * z, x * z, x * y, y * z, y * z))[0]
    a, b = rng.uniform(-1, 1), rng.uniform(-1, 1)
    spots = ((a * x, -y, b * z), (a * x, y, b * z), (a * x, b * y, z), (-x, a * y, b * z), (x, a * y, b * z))
    return Vector(spots[face])


def _hedge(m, rng, length, height, depth):
    leaves, wood = Mass("leaves", _paint(m, "shrub leaf")), Mass("wood", _paint(m, "tree bark"))
    heart = Mass("heart", _paint(m, "bush shade"))
    half, edge = Vector((length / 2, depth / 2, height / 2)), min(0.14, depth * 0.3)
    where, middle = _somewhere(rng), UP * (height / 2 + 0.03)

    def surface(p, inside):
        """A point on the box, moved to where the shears have left the leaves: (point, outwards)."""
        p = Vector([_clamp(p[i], -half[i], half[i]) for i in range(3)])
        core = Vector([_clamp(p[i], edge - half[i], half[i] - edge) for i in range(3)])
        out = (p - core).normalized()
        at = core + out * edge
        wave = 0.055 * noise.noise(at * 1.9 + where) + 0.03 * noise.noise(at * 5.0 + where)
        return middle + at + out * (wave - inside), out

    for _ in range(round((2 * height * (length + depth) + length * depth) * 400)):
        foot, out = surface(_on_box(rng, half), rng.uniform(0.02, 0.10))
        if foot.z < 0.05 + 0.05 * rng.random():
            continue
        axis = (out * 0.8 + UP * 0.35 + _any(rng) * 0.45).normalized()
        light = 0.34 + 0.22 * out.z + 0.42 * noise.noise(foot * 2.6 + where)
        _sprig(leaves, rng, foot, axis, rng.uniform(0.03, 0.08), 9, 0.054, light)
        if out.z > 0.6 and rng.random() < 0.05:  # young shoots on top
            _sprig(leaves, rng, foot, (UP + _any(rng) * 0.3).normalized(), rng.uniform(0.10, 0.20), 9, 0.046, 0.72)
    around = [Vector((0, math.cos(t) * depth * 0.75, math.sin(t) * height * 0.75)) for t in _turns(12)]
    rows = [[surface(p + Vector((half.x * (i / 4 - 1), 0, 0)), 0.09)[0] for p in around] for i in range(9)]
    heart.rings(rows, [(0.5, 0.0, 0.5)] * 9)
    for _ in range(round(length * 7)):
        foot = Vector((rng.uniform(-0.95, 0.95) * half.x, rng.uniform(-0.6, 0.6) * half.y, -0.02))
        top = Vector((foot.x + rng.gauss(0, 0.05), foot.y * 1.3, height * 0.5))
        wood.tube([foot, foot.lerp(top, 0.5) + _any(rng) * 0.015, top], [0.012, 0.010, 0.007], 5)
    return leaves, wood, heart


def hedge(m, seed, length=3.0, height=0.7, depth=0.6):
    """A clipped hedge along x. The shears have left it a little wavy, with young shoots on top."""
    name = f"hedge {seed} {length:g} {height:g} {depth:g}"
    return _once(m, name, lambda rng, col: _hedge(m, rng, length, height, depth))


# ---------------------------------------------------------------------------------------------
# Pots
# ---------------------------------------------------------------------------------------------


def _outline(square, wide=1.0):
    """A pot seen from above, one unit from the middle to its side: round or square (`wide` along x)."""
    if not square:
        return [_flat(t) for t in _turns(32)]
    corner = [Vector((1, 0.84, 0))]  # extra points beside the corners keep the sides flat
    corner += [Vector((0.92 + 0.08 * math.cos(a), 0.92 + 0.08 * math.sin(a), 0)) for a in (0.0, 0.52, 1.05, 1.57)]
    corner.append(Vector((0.84, 1, 0)))
    turns = ((1, 0), (0, 1), (-1, 0), (0, -1))
    return [Vector(((p.x * c - p.y * s) * wide, p.x * s + p.y * c, 0)) for c, s in turns for p in corner]


def _vessel(pot, soil, outline, profile, fill):
    """A pot from its profile, a list of (half width, height) from the foot over the rim to the inside."""
    pot.rings([[p * r + UP * z for p in outline] for r, z in profile], [(0.5, 0.0, 0.5)] * len(profile))
    r = profile[-1][0] * 1.02
    rows = []
    for share in (1, 0.6, 0.25):
        rows.append([p * (r * share) + UP * (fill + 0.012 * noise.noise(p * (share * 3))) for p in outline])
    soil.rings(rows, [(0.5, 0.0, 0.5)] * 3, cap=True)


def _planter_profile(w, h, foot, wall=0.12):
    """Straight sides on a small recessed foot, with a flat rim whose edges catch the light."""
    return [
        (w * foot * 0.9, 0.0), (w * foot * 0.9, 0.018), (w * foot, 0.019), (w * (foot + 0.01), 0.028),
        (w * 0.99, h - 0.010), (w, h - 0.004), (w * 0.985, h), (w * (1.01 - wall), h),
        (w * (1 - wall), h - 0.005), (w * (0.99 - wall), h - 0.08),
    ]


def _areca(m, rng):
    """A clump of thin yellow canes with arching feathered fronds, in a tall square planter."""
    pot, soil = Mass("planter", _paint(m, "planter grey")), Mass("soil", _paint(m, "potting soil"))
    leaves, canes = Mass("leaves", _paint(m, "areca leaf")), Mass("canes", _paint(m, "palm rib"))
    height, turn = 0.64, rng.uniform(0, math.tau)
    _vessel(pot, soil, _outline(True), _planter_profile(0.185, height, 0.80), height - 0.04)
    for i in range(9):
        azimuth = turn + i * GOLDEN
        out = _flat(azimuth)
        foot = out * rng.uniform(0.02, 0.09) + UP * (height - 0.05)
        top = foot + (out * rng.uniform(0.05, 0.32) + UP).normalized() * rng.uniform(0.16, 0.5)
        canes.tube([foot, foot.lerp(top, 0.5) + out * 0.008, top], [0.013, 0.0105, 0.009], 6, rng.uniform(0.6, 0.95))
        for k in range(rng.randint(2, 3)):
            spine = Spine(
                top, azimuth + (k - 1) * 1.5 + rng.gauss(0, 0.35), math.radians(rng.uniform(8, 30) + 17 * k),
                math.radians(rng.uniform(48, 80)), rng.uniform(0.72, 1.02), sway=rng.gauss(0, 0.25),
                roll=rng.gauss(0, 0.2), twist=rng.gauss(0, 0.5), steps=12,
            )
            tone, age = rng.uniform(0.42, 0.78), rng.choice((0, 0, 0, 0.12))
            _frond(leaves, canes, rng, spine, Look(31, 0.27, 0.021, 0.20, tone, age, 0.55, 0.82, 0.013))
    return pot, soil, leaves, canes


def _sword(leaves, rng, foot, out, height, width):
    """One stiff upright leaf, folded into a shallow channel and slowly turning."""
    steps, own, twist = 9, rng.random(), rng.gauss(0, 0.12)
    d, side = (UP + out * rng.uniform(0.02, 0.22)).normalized(), _flat(rng.uniform(0, math.tau))
    points, data, at = [], [], foot
    for k in range(steps + 1):
        s = k / steps
        side = _square_to(d, side + d.cross(side) * twist)
        half = width / 2 * min(1.0, 0.62 + 1.5 * s) * (1 - _clamp((s - 0.55) / 0.45) ** 2.2) + 0.0008
        fold = d.cross(side) * half
        for across in (-1.0, -0.8, 0.0, 0.8, 1.0):
            points.append(at + side * (across * half) + fold * (0.38 * across * across))
            data.append((abs(across) ** 6, own, s))
        at = at + d * (height / steps)
        d = (d + out * 0.012 + _any(rng) * 0.035).normalized()
    faces = [(5 * k + i, 5 * k + i + 1, 5 * k + i + 6, 5 * k + i + 5) for k in range(steps) for i in range(4)]
    leaves.add(points, faces, data)


def _snake_plant(m, rng):
    """Upright banded leaves in a round terracotta pot."""
    pot, soil = Mass("pot", _paint(m, "pot clay")), Mass("soil", _paint(m, "potting soil"))
    leaves = Mass("leaves", _paint(m, "sword leaf"))
    profile = [
        (0.118, 0.0), (0.124, 0.006), (0.163, 0.232), (0.166, 0.240), (0.182, 0.241), (0.186, 0.248),
        (0.190, 0.292), (0.186, 0.300), (0.168, 0.300), (0.164, 0.294), (0.160, 0.24),
    ]
    _vessel(pot, soil, _outline(False), profile, 0.268)
    turn = rng.uniform(0, math.tau)
    for i in range(6):
        out = _flat(turn + i * GOLDEN)
        middle = out * (0.0 if i == 0 else rng.uniform(0.05, 0.105)) + UP * 0.262
        for _ in range(rng.randint(3, 5)):
            away = _flat(rng.uniform(0, math.tau))
            foot, lean = middle + away * rng.uniform(0.004, 0.018), (away * 0.6 + out * 0.7).normalized()
            _sword(leaves, rng, foot, lean, rng.uniform(0.34, 0.82), rng.uniform(0.050, 0.072))
    return pot, soil, leaves


OVER = 0.36  # from the middle of the trough, which stands behind the railing, to the edge of the balcony


def _vine(leaves, stems, rng, start, low, size=0.056):
    """A thin stem that arches out over the edge of the floor and hangs down to the height `low`."""
    x, edge, step = start.x, -OVER - rng.uniform(0.0, 0.07), 0.055
    lift = rng.uniform(0.02, 0.10)
    path = []
    for k in range(9):
        t = k / 8
        rise = lift * math.sin(math.pi * min(1.0, 2.2 * t)) - (start.z + 0.05) * max(0.0, t - 0.3) ** 2 * 2.0
        path.append(Vector((x + rng.gauss(0, 0.006), _mix(start.y, edge, t), start.z + rise)))
    phase, z = rng.uniform(0, 9), path[-1].z
    for k in range(1, max(2, round((z - low) / step))):
        x += 0.010 * math.sin(phase + 0.55 * k) + rng.gauss(0, 0.004)
        path.append(Vector((x, edge - 0.03 * math.sin(min(1.6, k * 0.3)) + rng.gauss(0, 0.004), z - step * k)))
    stems.tube(path, [0.0035] * len(path), 3, 0.55)
    count = 2 * (len(path) - 1)
    for k in range(count):
        s, side = k / count, 1 if k % 2 else -1
        d = Vector((side * rng.uniform(0.35, 1.0), -rng.uniform(0.15, 0.7), -rng.uniform(0.35, 1.0))).normalized()
        long = size * rng.uniform(0.75, 1.2) * _mix(1.0, 0.62, s**3)
        leaves.leaf(
            path[k // 2].lerp(path[k // 2 + 1], 0.5 * (k % 2)), d, Vector((0.0, -0.8, 0.75)) + _any(rng) * 0.4,
            long, long * rng.uniform(0.46, 0.58), rng.uniform(0.1, 0.5), 0.36 + 0.28 * s * s + rng.gauss(0, 0.09),
            rng.uniform(0.2, 0.6) if rng.random() < 0.015 else 0.0,
        )


def _creeper(m, rng):
    """A trough behind the railing with a curtain of creeper that spills over the edge of the floor."""
    pot, soil = Mass("trough", _paint(m, "planter grey")), Mass("soil", _paint(m, "potting soil"))
    leaves, stems = Mass("leaves", _paint(m, "vine leaf")), Mass("stems", _paint(m, "palm rib"))
    height, half, wide, count = 0.19, 0.095, 4.0, 52
    _vessel(pot, soil, _outline(True, wide), _planter_profile(half, height, 0.88, 0.1), height - 0.03)
    where = rng.uniform(0, 99)
    for i in range(count):
        x = half * wide * _mix(-0.93, 0.93, (i + rng.random()) / count)
        wave = 0.5 + 0.9 * noise.noise((x * 4.2, where, 0.0))
        low = -_clamp(0.55 * wave + rng.uniform(0.05, 0.42), 0.12, 0.88)
        _vine(leaves, stems, rng, Vector((x, rng.uniform(-0.06, 0.03), height - 0.03)), low)
    for _ in range(85):
        foot = Vector((half * wide * rng.uniform(-0.95, 0.95), rng.uniform(-0.09, 0.08), height - 0.02))
        axis = (UP + _any(rng) * 0.8 + Vector((0, -0.25, 0))).normalized()
        _sprig(leaves, rng, foot, axis, rng.uniform(0.07, 0.20), 11, 0.058, rng.uniform(0.35, 0.6), 0.52)
    return pot, soil, leaves, stems


def potted(m, seed, kind=0):
    """A plant in its pot: 0 areca palm (1.9 m), 1 snake plant (1.1 m), 2 creeper for a balcony edge.

    The creeper's trough stands at z = 0 behind a railing. Its stems reach out towards -y, over the edge
    of the floor 0.36 m in front of the trough, and hang down to z = -0.9.
    """
    grow = (_areca, _snake_plant, _creeper)[kind]
    return _once(m, f"potted {seed} {kind}", lambda rng, col: grow(m, rng))


# ---------------------------------------------------------------------------------------------
# Lawn
# ---------------------------------------------------------------------------------------------


def _lawn(m, rng, width, depth):
    turf, blades = Mass("turf", _paint(m, "turf")), Mass("grass", _paint(m, "grass blade"))
    where = _somewhere(rng)

    def inside(x, y):
        """How far a point is from the wandering edge of the grass."""
        at = Vector((x, y, 0)) + where
        ragged = 0.035 + 0.05 * noise.noise(at * 2.3) + 0.025 * noise.noise(at * 9.0)
        return min(width / 2 - abs(x), depth / 2 - abs(y)) - ragged

    def ground(x, y):
        at = Vector((x, y, 0)) + where
        rolling = 0.018 * noise.noise(at * 1.1) + 0.008 * noise.noise(at * 5.0)
        return Vector((x, y, 0.022 * _clamp(inside(x, y) / 0.12, -1.0, 1.0) + rolling))

    _sheet(turf, width, depth, ground)
    area = width * depth
    tufts = round(min(area * 2300, 43000))
    broad = 0.0034 * math.sqrt(area * 2300 / tufts)
    for _ in range(tufts):
        foot = ground(rng.uniform(-0.5, 0.5) * width, rng.uniform(-0.5, 0.5) * depth)
        if inside(foot.x, foot.y) > 0 or rng.random() < 0.05:
            _tuft(blades, rng, foot, foot + where, broad)
    for _ in range(round(area * 1.3)):  # leaves that have blown in
        foot = ground(rng.uniform(-0.48, 0.48) * width, rng.uniform(-0.48, 0.48) * depth) + UP * 0.035
        d = (_flat(rng.uniform(0, math.tau)) + UP * rng.uniform(-0.1, 0.3)).normalized()
        blades.leaf(foot, d, UP + _any(rng) * 0.4, rng.uniform(0.07, 0.13), 0.035, -0.3, 0.5, rng.uniform(0.45, 1.0))
    return turf, blades


def _tuft(blades, rng, foot, at, broad):
    """Three blades. Length, colour and dryness change slowly over the lawn (`at` is the noise place)."""
    dry = _clamp(1.4 * noise.noise(at * 0.55 + Vector((31, 7, 0))) - 0.35)
    tall = 0.043 * (1 + 0.5 * noise.noise(at * 2.7)) * (1.6 if rng.random() < 0.03 else 1.0)
    tone = 0.42 + 0.35 * noise.noise(at * 0.8) + rng.gauss(0, 0.08)
    for _ in range(3):
        lean, side = _flat(rng.uniform(0, math.tau)), _flat(rng.uniform(0, math.tau)) * (broad * rng.uniform(0.7, 1.2))
        start = foot + lean * rng.uniform(0.0, 0.012) + DOWN * 0.004
        tip = start + UP * (tall * rng.uniform(0.65, 1.2)) + lean * (tall * rng.uniform(0.15, 0.95))
        shade, age = tone + rng.gauss(0, 0.06), dry * rng.random()
        blades.add((start - side, start + side, tip), ((0, 1, 2),), [(shade, age, along) for along in (0.0, 0.0, 1.0)])


def _sheet(mass, width, depth, ground, step=0.09):
    """A level sheet with relief; `ground(x, y)` gives the point."""
    nx, ny = max(2, round(width / step)), max(2, round(depth / step))
    points = [ground(width * (i / nx - 0.5), depth * (j / ny - 0.5)) for j in range(ny + 1) for i in range(nx + 1)]
    faces = []
    for j in range(ny):
        for i in range(nx):
            a = j * (nx + 1) + i
            faces.append((a, a + 1, a + nx + 2, a + nx + 1))
    mass.add(points, faces, [(0.5, 0.0, 0.5)] * len(points))


def lawn(m, seed, width, depth):
    """A patch of short grass, `width` along x and `depth` along y, with a slightly ragged edge."""
    return _once(m, f"lawn {seed} {width:g} {depth:g}", lambda rng, col: _lawn(m, rng, width, depth))


# ---------------------------------------------------------------------------------------------
# The belt of trees behind the plot
# ---------------------------------------------------------------------------------------------

# Three habits stand for the many trees of the neighbourhood: crown radius, height, lowest edge of the
# dome, share of the height that is crown, lobes, and the leaves: colour, tone, length, slimness, sprays
BELT = {
    "belt mango": (3.3, 7.4, 1.50, 0.74, 17, "belt leaf dark", 0.44, 0.165, 0.40, 2800),
    "belt rain tree": (4.3, 9.4, 1.05, 0.42, 20, "belt leaf light", 0.50, 0.125, 0.38, 2900),
    "belt jack": (2.5, 9.8, 1.65, 0.80, 15, "belt leaf", 0.50, 0.170, 0.42, 2500),
}


def _billow(leaves, heart, rng, at, size, sprays, look):
    """A mass of foliage round a dark heart, `size` in radius: the clouds a crown is made of."""
    tone, length, slim = look
    where = _somewhere(rng)

    def radius(d):
        lumps = 0.6 * noise.noise(d * 1.3 + where) + 0.4 * noise.noise(d * 3.1 + where)
        return size * (1 + lumps) * _mix(1.0, 0.78, d.z * d.z)

    heart.lump(at, lambda d: radius(d) * 0.58, 6, 11)
    for _ in range(sprays):
        d = (_any(rng) + UP * 0.35).normalized()
        end = at + d * (radius(d) * rng.uniform(0.66, 1.0) + length * max(0.0, rng.gauss(0, 0.8)))
        axis = (d + UP * 0.3 + _any(rng) * 0.7).normalized()
        light = tone + 0.17 * d.z + 0.45 * noise.noise(end * 1.7 + where)
        for _ in range(11):
            way, long = (axis * 0.4 + _any(rng) + DOWN * 0.25).normalized(), length * rng.uniform(0.7, 1.2)
            leaves.chip(
                end + way * (0.35 * length) + _any(rng) * (0.5 * length), way, UP * 0.5 + axis * 0.8 + _any(rng) * 0.6,
                long, long * slim, rng.uniform(0.1, 0.7), light + rng.gauss(0, 0.09),
            )


def _belt_tree(m, name):
    """A distant tree: a trunk, a limb to every lobe of the crown, and leaves round dark hearts."""
    spread, height, low, share, count, paint, tone, length, slim, sprays = BELT[name]

    def grow(rng, _):
        leaves, heart = Mass("leaves", _paint(m, paint)), Mass("heart", _paint(m, "belt shade"))
        wood = Mass("wood", _paint(m, "tree bark"))
        rise = height * share / low
        cloud = (spread * spread * rise) ** (1 / 3)
        centre, fork = UP * (height - rise), Vector((rng.uniform(-0.3, 0.3), 0, height * 0.22))
        wood.tube([DOWN * 0.1, fork * 0.5, fork], [0.26, 0.19, 0.17], 8)
        for d in _dome(rng, count, low, 0.4):
            size = cloud * rng.uniform(0.26, 0.42)
            at = centre + Vector((d.x * spread, d.y * spread, d.z * rise)) * rng.uniform(0.60, 0.80)
            wood.tube([fork, fork.lerp(at, 0.5) + DOWN * 0.25, at], [0.10, 0.07, 0.03], 5)
            _billow(leaves, heart, rng, at, size, round(sprays / count), (tone, length, slim))
        return leaves, heart, wood

    return _once(m, name, grow)


def _belt_bush(m, name):
    """Undergrowth about 1.5 m high."""

    def grow(rng, _):
        leaves, heart = Mass("leaves", _paint(m, "belt leaf")), Mass("heart", _paint(m, "belt shade"))
        for k in range(3):
            at = _flat(k * 2.1) * rng.uniform(0.2, 0.7) + UP * rng.uniform(0.4, 0.8)
            _billow(leaves, heart, rng, at, rng.uniform(0.6, 0.95), 130, (0.48, 0.13, 0.42))
        return leaves, heart

    return _once(m, name, grow)


def _paddle(leaves, rng, spine, half, tone, age):
    """A banana leaf: one broad blade, torn along its veins by the wind."""
    strips = 13
    for side in (-1, 1):
        edge, torn = None, True
        for k in range(strips):
            rows = []
            for j, s in enumerate((k / strips, (k + 1) / strips)):
                root, ahead, aside = spine.at(0.12 + 0.88 * s)
                wide = half * math.sqrt(max(0.0, math.sin(math.pi * min(1.0, 0.08 + 0.92 * s) ** 0.8))) + 0.01
                out = (aside * side + ahead * 0.35 + UP * 0.25).normalized() * wide
                sag = DOWN * (wide * rng.uniform(0.25, 0.7))
                rows.append((root, root + out * 0.55 + sag * 0.12, root + out + sag))
            if not torn:
                rows[0] = (rows[0][0], *edge)
            torn = rng.random() < 0.35
            edge = rows[1][1:]
            if torn:  # the strip narrows towards the edge, which opens the tear
                rows[1] = (rows[1][0], rows[1][1], rows[1][2].lerp(rows[0][2], rng.uniform(0.2, 0.45)))
            points = [p for row in rows for p in row]
            faces = ((0, 3, 4, 1), (1, 4, 5, 2)) if side < 0 else ((0, 1, 4, 3), (1, 2, 5, 4))
            shade = tone + rng.gauss(0, 0.05)
            old = max(age, 0.7 if rng.random() < 0.08 else 0.0)
            leaves.add(points, faces, [(shade, a, 0.5) for a in (age, age, old, age, age, old)])


def _banana(m, name):
    """Three banana plants with broad light leaves and dry ones hanging along the stem."""

    def grow(rng, _):
        leaves, stems = Mass("leaves", _paint(m, "banana leaf")), Mass("stems", _paint(m, "palm rib"))
        for k in range(3):
            foot = _flat(k * 2.2) * rng.uniform(0.3, 1.0)
            top = foot + Vector((rng.gauss(0, 0.15), rng.gauss(0, 0.15), rng.uniform(1.3, 2.4)))
            stems.tube([foot + DOWN * 0.1, foot.lerp(top, 0.5), top], [0.12, 0.10, 0.05], 8, 0.1, 0.22)
            for i in range(9):
                t = i / 8
                dry = i > 6
                tilt = math.radians(rng.uniform(130, 160) if dry else _mix(8, 62, t) + rng.gauss(0, 7))
                spine = Spine(
                    top + DOWN * (0.3 * t), i * GOLDEN + k, tilt, math.radians(rng.uniform(40, 80)),
                    rng.uniform(1.6, 2.3) * (0.7 if dry else 1.0), roll=rng.gauss(0, 0.4), steps=10,
                )
                stems.tube(spine.points, [0.022 * (1 - 0.08 * p) for p in range(11)], 4, 0.6, 0.8 if dry else 0.0)
                wide = rng.uniform(0.24, 0.32) * (0.5 if dry else 1.0)
                _paddle(leaves, rng, spine, wide, 0.62 - 0.25 * t, rng.uniform(0.7, 1.0) if dry else 0.0)
        return leaves, stems

    return _once(m, name, grow)


def _far_palm(m, name):
    """A palm crown with fewer, broader leaflets, to be seen from 80 m away."""

    def grow(rng, _):
        leaves, ribs = Mass("fronds", _paint(m, "palm leaf")), Mass("midribs", _paint(m, "palm rib"))
        _crown(leaves, ribs, rng, Vector(), 25, 4.5, 50, 0.078, dead=1)
        return leaves, ribs

    return _once(m, name, grow)


def _palm_group(m, rng, col, trunks, middle):
    """Palms grow in small groups, each leaning its own way."""
    for _ in range(rng.randint(1, 4)):
        at = middle + Vector((rng.gauss(0, 1.9), rng.gauss(0, 1.0), 0))
        lean = Vector((rng.uniform(-1.6, 1.6), rng.uniform(-0.5, 0.5), 0))
        top = _stem(trunks, rng, at, rng.uniform(5.0, 12.5), lean, 0.15)
        tip, scale = (rng.gauss(0, 0.1), rng.gauss(0, 0.1)), rng.uniform(0.75, 1.02)
        crown = _far_palm(m, rng.choice(("belt palm a", "belt palm b")))
        _copy(col, crown, top + UP * 0.2, rng.uniform(0, math.tau), (scale,) * 3, tip)


def _treeline(m, rng, col, width):
    trunks = Mass("palm trunks", _paint(m, "palm trunk"))

    def row(make, kinds, y, gap, low, high):
        """Copies of a few plants along x, none of them quite in line or the same size."""
        x = -width / 2 + rng.uniform(0.2, 0.6) * gap
        while x < width / 2 - 0.2 * gap:
            size = rng.uniform(low, high)
            scale = (size, size * rng.uniform(0.9, 1.1), size * rng.uniform(0.85, 1.15))
            at = Vector((x, y + rng.gauss(0, 0.7), 0))
            _copy(col, make(m, rng.choice(kinds)), at, rng.uniform(0, math.tau), scale)
            x += gap * size * rng.uniform(0.7, 1.35)

    bushes = ("belt bush a", "belt bush b")
    row(_belt_bush, bushes, 5.5, 1.5, 1.8, 3.0)  # closes the view below the crowns
    row(_belt_tree, ("belt rain tree", "belt jack", "belt jack"), 2.6, 4.6, 0.80, 1.15)
    row(_belt_tree, ("belt mango", "belt mango", "belt jack"), -0.4, 4.2, 0.65, 1.05)
    row(_belt_bush, bushes, -2.4, 1.7, 0.55, 1.5)
    row(_banana, ("belt banana",), -2.3, 8.0, 0.8, 1.15)
    groups = max(1, round(width / 12))
    for i in range(groups):
        x = width * ((i + rng.uniform(0.1, 0.9)) / groups - 0.5)
        _palm_group(m, rng, col, trunks, Vector((x, rng.uniform(-0.5, 3.0), 0)))
    return (trunks,)


def treeline(m, seed, width=30.0):
    """A belt of mixed trees and a few coconut palms along x, about 9 m deep and 5 to 14 m high."""
    return _once(m, f"treeline {seed} {width:g}", lambda rng, col: _treeline(m, rng, col, width))
