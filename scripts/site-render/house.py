"""The two-storey house of the hero, as pieces that can be taken apart.

The shape and the sizes are those of the line drawing the hero used to show: a main block with a
two-door garage, a bay under a cross gable over the entrance, a gabled porch and a set-back wing.
Measures are in metres, x to the right, h up, and f towards the viewer (Blender's y is -f).
"""

import math

import bpy

import materials
from kit import Batch

X0, X1, XW = -6.4, 4.4, 8.4  # main block, left and right; wing, right
FB, FF, FW = -4.2, 3.6, 2.0  # back, main front, wing front
BAY = (-0.6, 4.0, 4.4)  # the bay over the entrance: left, right, front
H0, H1, H2 = 0.9, 3.2, 6.2  # top of the plinth, first floor, eaves
RIDGE = H2 + 2.4
GARAGE = ((-6.0, -3.65), (-3.2, -0.85))  # its two doors, left and right
T = 0.16  # thickness of a wall
FOOTPRINT = (X0 - 0.1, XW + 0.1)

# The order in which the house comes apart: what stands on top goes first
ROOF, UPPER, LOWER, PORCH, PLINTH, GARDEN = range(6)


class Piece:
    """A part of the house that moves as one: a few solids, each with its own material."""

    def __init__(self, name, stage, m):
        self.name, self.stage, self.m = name, stage, m
        self.batches = {}

    def of(self, material):
        if material not in self.batches:
            self.batches[material] = Batch(f"{self.name} {material}", self.m[material], group="House")
        return self.batches[material]

    def box(self, material, x0, x1, h0, h1, f0, f1):
        self.of(material).box(x0, x1, -f1, -f0, h0, h1)
        return self


class House:
    def __init__(self, m):
        self.m, self.pieces = m, []

    def piece(self, name, stage):
        self.pieces.append(Piece(name, stage, self.m))
        return self.pieces[-1]

    def build(self):
        for number, piece in enumerate(self.pieces):
            for batch in piece.batches.values():
                obj = batch.build()
                obj["piece"] = number


# ---- Materials ------------------------------------------------------------------------------------


def siding(name, tint, step, upright=False):
    """Painted boards: lapped level ones, or upright ones with a batten over every joint."""
    mat, n, out = materials.material(name)
    p = n.position()
    parts = n.add("ShaderNodeSeparateXYZ", {0: n.wall_uv()}).outputs
    across = n.math("DIVIDE", parts[0] if upright else parts[1], step)
    at = n.math("FRACT", across)
    seed = n.add("ShaderNodeTexWhiteNoise", {"W": n.math("FLOOR", across)}, noise_dimensions="1D").outputs["Value"]
    wear = n.noise(p, 1.4, 8.0, 0.62)
    colour = n.ramp(n.math("ADD", n.math("MULTIPLY", wear, 0.7), n.math("MULTIPLY", seed, 0.3)),
                    (0.25, tuple(c * 0.90 for c in tint)), (0.75, tuple(min(1, c * 1.04) for c in tint)))
    if upright:
        batten = n.math("LESS_THAN", at, 0.17)
        shade = n.math("LESS_THAN", n.math("ABSOLUTE", n.math("SUBTRACT", at, 0.20)), 0.035)
        height = batten
    else:
        shade = n.math("GREATER_THAN", at, 0.93)  # the shadow under the lap of the board above
        height = n.math("SUBTRACT", 1.0, at)
    colour = n.mix(n.math("MULTIPLY", shade, 0.62), colour, tuple(c * 0.30 for c in tint))
    materials._principled(n, out, colour, 0.6, 0.0, n.bump(height, 0.55, 0.02), 0.3, {})
    return mat


def tiles(name, dark, light, width, row, along=1.0):
    """Shingles in staggered rows. On a slope the rows follow the height."""
    mat, n, out = materials.material(name)
    geo = n.add("ShaderNodeNewGeometry")
    p = n.add("ShaderNodeSeparateXYZ", {0: geo.outputs["Position"]}).outputs
    normal = n.add("ShaderNodeSeparateXYZ", {0: geo.outputs["True Normal"]}).outputs
    side = n.math("GREATER_THAN", n.math("ABSOLUTE", normal[0]), n.math("ABSOLUTE", normal[1]))
    u = n.add("ShaderNodeMix", {0: side, 2: p[0], 3: p[1]}).outputs[0]
    v = n.math("DIVIDE", p[2], row * along)
    line = n.math("FLOOR", v)
    shifted = n.math("ADD", n.math("DIVIDE", u, width), n.math("MULTIPLY", n.math("FLOORED_MODULO", line, 2.0), 0.5))
    cell = n.add("ShaderNodeCombineXYZ", {0: n.math("FLOOR", shifted), 1: line}).outputs[0]
    seed = n.add("ShaderNodeTexWhiteNoise", {"Vector": cell}).outputs["Value"]
    patch = n.noise(geo.outputs["Position"], 0.8, 5.0, 0.6)
    colour = n.ramp(n.math("ADD", n.math("MULTIPLY", seed, 0.72), n.math("MULTIPLY", patch, 0.28)), (0.12, dark), (0.88, light))
    butt = n.math("GREATER_THAN", n.math("SUBTRACT", 1.0, n.math("FRACT", v)), 0.86)
    joint = n.math("LESS_THAN", n.math("FRACT", shifted), 0.055)
    gap = n.math("MAXIMUM", butt, joint)
    colour = n.mix(n.math("MULTIPLY", gap, 0.7), colour, tuple(c * 0.25 for c in dark))
    height = n.math("SUBTRACT", n.math("SUBTRACT", 1.0, n.math("FRACT", v)), n.math("MULTIPLY", gap, 0.6))
    materials._principled(n, out, colour, 0.85, 0.0, n.bump(height, 0.6, 0.025), 0.25, {})
    return mat


def stonework():
    """Squared rubble in courses, every stone a little different."""
    mat, n, out = materials.material("house stone")
    p = n.position()
    uv = n.wall_uv()
    wobble = n.add("ShaderNodeVectorMath", {0: uv, 1: n.add("ShaderNodeVectorMath", {
        0: n.add("ShaderNodeTexNoise", {"Vector": p, "Scale": 3.0}).outputs["Color"], "Scale": 0.045}, operation="SCALE").outputs[0]}).outputs[0]
    tex = n.add("ShaderNodeTexBrick", {
        "Vector": wobble, "Color1": (0.23, 0.215, 0.19, 1), "Color2": (0.43, 0.40, 0.345, 1), "Mortar": (0.17, 0.16, 0.145, 1),
        "Scale": 1.0, "Mortar Size": 0.014, "Mortar Smooth": 0.3, "Bias": 0.0, "Brick Width": 0.52, "Row Height": 0.225})
    grain = n.noise(p, 7.0, 9.0, 0.68)
    colour = n.mix(0.55, tex.outputs["Color"], n.ramp(grain, (0.28, (0.27, 0.27, 0.27)), (0.72, (0.74, 0.73, 0.70))), "OVERLAY")
    height = n.math("SUBTRACT", n.math("MULTIPLY", grain, 0.7), tex.outputs["Fac"])
    materials._principled(n, out, colour, 0.9, 0.0, n.bump(height, 0.8, 0.03), 0.2, {})
    return mat


def library():
    m = materials.library()
    cream = (0.74, 0.72, 0.66)
    m |= {
        "lap": siding("house lap", cream, 0.20),
        "batten": siding("house batten", (0.60, 0.585, 0.53), 0.40, upright=True),
        "shake": tiles("house shake", (0.36, 0.33, 0.28), (0.60, 0.565, 0.49), 0.26, 0.22),
        "slate": tiles("house slate", (0.050, 0.052, 0.054), (0.145, 0.148, 0.150), 0.32, 0.25, along=0.52),
        "rubble": stonework(),
        "trim": materials.plain("house trim", (0.84, 0.825, 0.78), 0.5, grain=0.03),
        "lining": materials.plain("house lining", (0.66, 0.62, 0.55), 0.85),
        "deck": materials.timber("house deck", (0.16, 0.085, 0.04), (0.40, 0.24, 0.125), board=0.22),
        "door": materials.timber("house door", (0.15, 0.062, 0.026), (0.40, 0.19, 0.085), board=0.17),
        "ridge": materials.plain("house ridge", (0.052, 0.054, 0.056), 0.8, grain=0.2),
        "drive": materials.concrete("house drive", (0.47, 0.455, 0.42), boards=False),
    }
    return m


# ---- Walls and openings ---------------------------------------------------------------------------


def spot(side, at):
    """Turns (along the wall, height, outwards) into the box arguments (x, h, f) for one side."""

    def place(piece, material, a0, a1, h0, h1, d0, d1):
        if side == "front":
            piece.box(material, a0, a1, h0, h1, at + d0, at + d1)
        elif side == "back":
            piece.box(material, a0, a1, h0, h1, at - d1, at - d0)
        elif side == "left":
            piece.box(material, at - d1, at - d0, h0, h1, a0, a1)
        else:
            piece.box(material, at + d0, at + d1, h0, h1, a0, a1)

    return place


def window(house, name, stage, side, at, a0, a1, h0, h1, panes="cross"):
    """A white frame with a sill and a head board, dark glass and glazing bars."""
    w, put = house.piece(name, stage), spot(side, at)
    e = 0.12
    put(w, "trim", a0 - e, a0, h0, h1, -T + 0.01, 0.055)
    put(w, "trim", a1, a1 + e, h0, h1, -T + 0.01, 0.055)
    put(w, "trim", a0 - e - 0.04, a1 + e + 0.04, h1, h1 + e + 0.08, -T + 0.01, 0.08)
    put(w, "trim", a0 - e - 0.05, a1 + e + 0.05, h0 - e, h0, -T + 0.01, 0.12)
    put(w, "glass", a0, a1, h0, h1, -0.05, -0.03)
    if panes != "plain":
        put(w, "trim", (a0 + a1) / 2 - 0.025, (a0 + a1) / 2 + 0.025, h0, h1, -0.07, 0.0)
    if panes == "cross":
        put(w, "trim", a0, a1, (h0 + h1) / 2 - 0.025, (h0 + h1) / 2 + 0.025, -0.07, -0.004)


def wall(house, name, stage, side, at, a0, a1, h0, h1, skin, holes=(), corners=(False, False)):
    """One panel of wall. `holes` are (a0, a1, h0, h1); the windows in them are pieces of their own."""
    w, put = house.piece(name, stage), spot(side, at)
    lining = 0.02

    def solid(b0, b1, g0, g1):
        if b1 - b0 > 1e-6 and g1 - g0 > 1e-6:
            put(w, skin, b0, b1, g0, g1, -T + lining, 0.0)
            put(w, "lining", b0, b1, g0, g1, -T, -T + lining)

    e, along = 0.12, a0
    for b0, b1, g0, g1 in sorted(holes):
        b0, b1, g0, g1 = b0 - e, b1 + e, g0 - e if g0 > h0 + e else h0, g1 + e
        solid(along, b0, h0, h1)
        solid(b0, b1, h0, g0)
        solid(b0, b1, g1, h1)
        along = b1
    solid(along, a1, h0, h1)
    for there, b0, b1 in ((corners[0], a0, a0 + 0.2), (corners[1], a1 - 0.2, a1)):
        if there:
            put(w, "trim", b0, b1, h0, h1, 0.0, 0.035)


def windowed(house, name, stage, side, at, a0, a1, h0, h1, skin, holes, corners=(False, False), panes="cross"):
    wall(house, name, stage, side, at, a0, a1, h0, h1, skin, holes, corners)
    for i, hole in enumerate(holes):
        window(house, f"{name} window {i + 1}", stage, side, at, *hole, panes)


# ---- Roofs ----------------------------------------------------------------------------------------


def gable_roof(house, name, stage, x0, x1, f0, f1, rise, base, over, panels, ridge, thick=0.13, caps=True):
    """Two slopes cut into panels along the ridge, with eaves boards and a ridge cap.

    `ridge` is "x" or "f": the way the ridge runs. Overhangs are included in the result.
    """
    along = (x0 - over, x1 + over) if ridge == "x" else (f0 - over, f1 + over)
    across = (f0 - over, f1 + over) if ridge == "x" else (x0 - over, x1 + over)
    middle = (across[0] + across[1]) / 2
    drop = thick * math.hypot(middle - across[0], rise) / (middle - across[0])  # thickness measured upright

    def at(a, c, h):
        return (a, -c, h) if ridge == "x" else (c, -a, h)

    for side, eave in (("far" if ridge == "x" else "left", across[0]), ("near" if ridge == "x" else "right", across[1])):
        for i in range(panels):
            a, b = (along[0] + (along[1] - along[0]) * k / panels for k in (i, i + 1))
            piece = house.piece(f"{name} {side} {i + 1}", stage)
            top = [at(a, eave, base), at(b, eave, base), at(b, middle, base + rise), at(a, middle, base + rise)]
            low = [(x, y, z - drop) for x, y, z in top]
            batch = piece.of("slate")
            facing_up = ((top[1][0] - top[0][0]) * (top[3][1] - top[0][1]) - (top[1][1] - top[0][1]) * (top[3][0] - top[0][0])) > 0
            batch.poly(top if facing_up else top[::-1])
            trim = piece.of("trim")
            trim.poly(low[::-1] if facing_up else low)
            for k in range(4):
                j = (k + 1) % 4
                edge = [low[k], low[j], top[j], top[k]]
                trim.poly(edge if facing_up else edge[::-1])
            # Eaves board and gutter line
            sign = 1 if eave > middle else -1
            c0, c1 = sorted((eave - 0.015 * sign, eave + 0.05 * sign))
            if ridge == "x":
                piece.box("trim", a, b, base - 0.24, base + 0.015, c0, c1)
            else:
                piece.box("trim", c0, c1, base - 0.24, base + 0.015, a, b)
    if caps:
        cap = house.piece(f"{name} ridge", stage)
        cap.of("ridge").tube(at(along[0] - 0.02, middle, base + rise), at(along[1] + 0.02, middle, base + rise), 0.09, 8)


def gable_end(house, name, stage, side, at, a0, a1, base, rise, skin, thick=0.12):
    """The triangle of wall under a roof end."""
    piece = house.piece(name, stage)
    mid = (a0 + a1) / 2
    flat = [(a0, base), (a1, base), (mid, base + rise)]
    outer, inner = (at, at - thick) if side in ("front", "right") else (at, at + thick)
    if side in ("front", "back"):
        make = lambda a, h, d: (a, -d, h)  # noqa: E731
    else:
        make = lambda a, h, d: (d, -a, h)  # noqa: E731
    batch = piece.of(skin)
    ring = [make(a, h, outer) for a, h in flat]
    back = [make(a, h, inner) for a, h in flat]
    outward = side in ("front", "left")
    batch.poly(ring if outward else ring[::-1])
    piece.of("lining").poly(back[::-1] if outward else back)
    for k in range(3):
        j = (k + 1) % 3
        quad = [back[k], back[j], ring[j], ring[k]]
        batch.poly(quad if outward else quad[::-1])
    return piece


# ---- The house ------------------------------------------------------------------------------------


def plinth(house):
    base = house.piece("Plinth", PLINTH)
    # The front of it is open where the garage doors reach down to the drive
    edges = [X0 - 0.1, *(x for a, b in GARAGE for x in (a - 0.12, b + 0.12)), X1 + 0.1]
    base.box("rubble", X0 - 0.1, X1 + 0.1, 0, H0 - 0.08, FB - 0.1, FF - 0.25)
    base.box("trim", X0 - 0.16, X1 + 0.16, H0 - 0.08, H0, FB - 0.16, FF - 0.25)
    for a, b in zip(edges[::2], edges[1::2]):
        base.box("rubble", a, b, 0, H0 - 0.08, FF - 0.25, FF + 0.1)
        base.box("trim", a - (0.06 if a < X0 else 0), b + (0.06 if b > X1 else 0), H0 - 0.08, H0, FF - 0.25, FF + 0.16)
    wing = house.piece("Wing plinth", PLINTH)
    wing.box("rubble", X1 + 0.1, XW + 0.1, 0, H0 - 0.08, FB - 0.1, FW + 0.1)
    wing.box("trim", X1 + 0.16, XW + 0.16, H0 - 0.08, H0, FB - 0.16, FW + 0.16)
    for i, (f0, f1, h) in enumerate(((FF + 0.16, 6.5, 0.45), (6.5, 7.0, 0.30), (7.0, 7.5, 0.15))):
        house.piece(f"Step {i + 1}", PLINTH).box("drive", 0.2, 4.2, 0, h, f0, f1)
    # The threshold between the porch floor and the front door
    house.piece("Threshold", PLINTH).box("drive", 0.8, 3.6, 0.45, H0 - 0.2, FF + 0.16, FF + 0.55)


def ground_floor(house):
    for i, (a, b) in enumerate(((X0, -3.42), (-3.42, BAY[0]))):
        d0, d1 = GARAGE[i]
        wall(house, f"Garage wall {i + 1}", LOWER, "front", FF, a, b, H0, H1, "lap", ((d0, d1, H0, 2.83),), (i == 0, False))
        door = house.piece(f"Garage door {i + 1}", LOWER)
        put = spot("front", FF)
        for a0, a1 in ((d0 - 0.12, d0), (d1, d1 + 0.12)):
            put(door, "trim", a0, a1, 0.05, 2.83, -T + 0.01, 0.05)
        put(door, "trim", d0 - 0.15, d1 + 0.15, 2.83, 3.0, -T + 0.01, 0.075)
        for k in range(7):
            h0 = 0.07 + k * 0.394
            if k == 6:
                put(door, "glass", d0, d1, h0, h0 + 0.374, -0.10, -0.08)
                for j in range(5):
                    x = d0 + (d1 - d0) * j / 4
                    put(door, "door", max(d0, x - 0.04), min(d1, x + 0.04), h0, h0 + 0.374, -0.12, -0.05)
            else:
                put(door, "door", d0, d1, h0, h0 + 0.374, -0.12, -0.06)
                for j in range(4):
                    a0 = d0 + (d1 - d0) * j / 4 + 0.07
                    put(door, "door", a0, a0 + (d1 - d0) / 4 - 0.14, h0 + 0.05, h0 + 0.324, -0.06, -0.035)
    # Entrance: door, two side lights and a light above
    wall(house, "Entrance wall", LOWER, "front", FF, BAY[0], X1, H0, H1, "lap", ((0.97, 3.43, H0, 2.88),))
    entry, put = house.piece("Front door", LOWER), spot("front", FF)
    for a0, a1 in ((0.85, 0.97), (3.43, 3.55), (1.56, 1.68), (2.72, 2.84)):
        put(entry, "trim", a0, a1, H0, 2.88, -T + 0.01, 0.05)
    put(entry, "trim", 0.80, 3.60, 2.88, 3.02, -T + 0.01, 0.08)
    put(entry, "trim", 0.97, 3.43, 2.52, 2.62, -T + 0.01, 0.04)
    for a0, a1 in ((0.97, 1.56), (2.84, 3.43)):
        put(entry, "glass", a0, a1, H0 + 0.1, 2.52, -0.08, -0.06)
        put(entry, "trim", a0, a1, H0, H0 + 0.1, -0.1, 0.0)
        put(entry, "trim", a0, a1, 1.75, 1.80, -0.09, -0.02)
    put(entry, "glass", 0.97, 3.43, 2.62, 2.88, -0.08, -0.06)
    put(entry, "door", 1.68, 2.72, H0, 2.52, -0.10, -0.04)
    for a0, a1 in ((1.80, 2.16), (2.24, 2.60)):
        for h0, h1 in ((1.05, 1.62), (1.74, 2.38)):
            put(entry, "door", a0, a1, h0, h1, -0.04, -0.012)
    put(entry, "black", 2.60, 2.64, 1.55, 1.95, -0.04, 0.03)

    windowed(house, "Left wall", LOWER, "left", X0, FB + T, -0.3, H0, H1, "lap", ((-1.6, -0.52, 1.5, 2.6),), (True, False))
    windowed(house, "Left wall front", LOWER, "left", X0, -0.3, FF - T, H0, H1, "lap", ((0.8, 2.0, 1.5, 2.6),), (False, True))
    for i, (a, b, holes) in enumerate((
        (X0, -3.9, ((-5.4, -4.2, 1.5, 2.6),)), (-3.9, -0.4, ((-3.6, -2.4, 1.5, 2.6), (-2.0, -0.8, 1.5, 2.6))),
        (-0.4, X1, ((0.4, 1.6, 1.5, 2.6),)),
    )):
        windowed(house, f"Back wall {i + 1}", LOWER, "back", FB, a, b, H0, H1, "lap", holes, (i == 0, False), panes="tall")
    windowed(house, "Wing front", LOWER, "front", FW, X1, XW, H0, H1, "batten", ((5.4, 7.3, 1.5, 2.6),), (False, True))
    windowed(house, "Wing side", LOWER, "right", XW, FB + T, -1.8, H0, H1, "batten", ((-3.4, -2.2, 1.5, 2.6),), (True, False))
    windowed(house, "Wing side front", LOWER, "right", XW, -1.8, FW - T, H0, H1, "batten", ((-1.4, -0.2, 1.5, 2.6),), (False, True))
    wall(house, "Wing back", LOWER, "back", FB, X1, XW, H0, H1, "batten", (), (False, True))
    wall(house, "Hall wall", LOWER, "right", X1, FW, FF - T, H0, H1, "lap")
    for i, (a, b) in enumerate(((X0, -2.4), (-2.4, X1), (X1, XW))):
        front = FW if i == 2 else FF
        house.piece(f"First floor {i + 1}", LOWER).box("deck", a + T, b - (T if i != 0 else 0), H1 - 0.16, H1 - 0.01, FB + T, front - T)


def upper_floor(house):
    for i, (a, b, hole) in enumerate((
        (X0, -4.15, (-5.6, -4.4, 3.9, 5.3)), (-4.15, -2.45, (-3.9, -2.7, 3.9, 5.3)), (-2.45, BAY[0], (-2.2, -1.0, 3.9, 5.3)),
    )):
        windowed(house, f"Upper wall {i + 1}", UPPER, "front", FF, a, b, H1, H2, "lap", (hole,), (i == 0, False))
    wall(house, "Upper wall 4", UPPER, "front", FF, BAY[1], X1, H1, H2, "lap", (), (False, True))
    windowed(house, "Upper left wall", UPPER, "left", X0, FB + T, -0.3, H1, H2, "lap", ((-1.6, -0.52, 3.9, 5.3),), (True, False))
    windowed(house, "Upper left wall front", UPPER, "left", X0, -0.3, FF - T, H1, H2, "lap", ((0.8, 2.0, 3.9, 5.3),), (False, True))
    for i, (a, b, holes) in enumerate((
        (X0, -3.9, ((-5.4, -4.2, 3.9, 5.3),)), (-3.9, -0.4, ((-3.6, -2.4, 3.9, 5.3), (-2.0, -0.8, 3.9, 5.3))),
        (-0.4, X1, ((0.4, 1.6, 3.9, 5.3),)),
    )):
        windowed(house, f"Upper back wall {i + 1}", UPPER, "back", FB, a, b, H1, H2, "lap", holes, (i == 0, False))
    # The bay
    a, b, front = BAY
    windowed(house, "Bay front", UPPER, "front", front, a, b, H1, H2, "lap",
             ((-0.2, 0.7, 3.9, 5.3), (1.15, 2.25, 3.9, 5.3), (2.7, 3.6, 3.9, 5.3)), (True, True))
    wall(house, "Bay left", UPPER, "left", a, FF, front - T, H1, H2, "lap", (), (False, True))
    wall(house, "Bay right", UPPER, "right", b, FF, front - T, H1, H2, "lap", (), (False, True))
    house.piece("Bay floor", UPPER).box("trim", a - 0.03, b + 0.03, H1 - 0.12, H1, FF + 0.002, front + 0.03)
    # The wing
    windowed(house, "Upper wing front", UPPER, "front", FW, X1, XW, H1, H2, "batten", ((5.4, 7.3, 3.9, 5.3),), (False, True))
    windowed(house, "Upper wing side", UPPER, "right", XW, FB + T, -1.8, H1, H2, "batten", ((-3.4, -2.2, 3.9, 5.3),), (True, False))
    windowed(house, "Upper wing side front", UPPER, "right", XW, -1.8, FW - T, H1, H2, "batten", ((-1.4, -0.2, 3.9, 5.3),), (False, True))
    windowed(house, "Upper wing back", UPPER, "back", FB, X1, XW, H1, H2, "batten", ((5.2, 6.6, 3.9, 5.3),), (False, True))
    wall(house, "Upper hall wall", UPPER, "right", X1, FW, FF - T, H1, H2, "lap")
    for i, (a, b) in enumerate(((X0, -2.4), (-2.4, X1), (X1, XW))):
        front = FW if i == 2 else FF
        house.piece(f"Ceiling {i + 1}", UPPER).box("deck", a + T, b - (T if i != 0 else 0), H2 - 0.18, H2 - 0.03, FB + T, front - T)


def roofs(house):
    gable_roof(house, "Main roof", ROOF, X0, X1, FB, FF, 2.4, H2, 0.45, 5, "x")
    slope = 2.4 / ((FF - FB) / 2 + 0.45)
    inner = 2.4 - 0.45 * slope - 0.16  # the end walls stand under the overhang
    gable_end(house, "Main gable left", ROOF, "left", X0, FB, FF, H2, inner + 0.02, "batten")
    window(house, "Louvre", ROOF, "left", X0 - 0.02, -0.75, 0.15, H2 + 0.45, H2 + 1.25, "tall")
    gable_end(house, "Main gable right", ROOF, "right", X1, FB, FF, H2, inner + 0.02, "lap")

    a, b, front = BAY
    gable_roof(house, "Bay roof", ROOF, a, b, 0.6, front, 2.3, H2, 0.4, 3, "f")
    slope = 2.3 / ((b - a) / 2 + 0.4)
    gable_end(house, "Bay gable", ROOF, "front", front, a, b, H2, 2.3 - 0.4 * slope - 0.15, "shake")
    vent = house.piece("Bay vent", ROOF)
    put = spot("front", front)
    put(vent, "trim", 1.25, 2.15, H2 + 0.45, H2 + 1.05, 0.0, 0.05)
    put(vent, "glass", 1.33, 2.07, H2 + 0.53, H2 + 0.97, 0.05, 0.055)
    for i in range(1, 4):
        put(vent, "trim", 1.33, 2.07, H2 + 0.53 + 0.11 * i - 0.02, H2 + 0.53 + 0.11 * i + 0.02, 0.05, 0.075)

    gable_roof(house, "Wing roof", ROOF, X1, XW, FB, FW, 2.4, H2, 0.35, 3, "f")
    slope = 2.4 / ((XW - X1) / 2 + 0.35)
    rise = 2.4 - 0.35 * slope - 0.17
    gable_end(house, "Wing gable", ROOF, "front", FW, X1, XW, H2, rise, "shake")
    gable_end(house, "Wing gable back", ROOF, "back", FB, X1, XW, H2, rise, "shake")
    window(house, "Wing gable window", ROOF, "front", FW + 0.03, 6.0, 6.8, H2 + 0.4, H2 + 1.15, "cross")

    chimney = house.piece("Chimney", ROOF)
    chimney.box("rubble", -5.4, -4.5, RIDGE - 0.75, RIDGE + 1.5, -0.75, 0.15)
    cap = house.piece("Chimney cap", ROOF)
    cap.box("drive", -5.52, -4.38, RIDGE + 1.5, RIDGE + 1.66, -0.87, 0.27)
    for x in (-5.17, -4.73):
        cap.of("terracotta").tube((x, 0.3, RIDGE + 1.66), (x, 0.3, RIDGE + 2.0), 0.13, 14, r2=0.10)


def porch(house):
    for i, x in enumerate((0.65, 3.55)):
        post = house.piece(f"Porch post {i + 1}", PORCH)
        post.box("rubble", x - 0.42, x + 0.42, 0.45, 1.58, 5.58, 6.22)
        post.box("trim", x - 0.48, x + 0.48, 1.58, 1.66, 5.52, 6.28)
        post.of("trim").tube((x, -5.9, 1.66), (x, -5.9, 3.24), 0.30, 4, twist=math.pi / 4, r2=0.235)
        post.box("trim", x - 0.24, x + 0.24, 3.22, 3.30, 5.66, 6.14)
    beam = house.piece("Porch beam", PORCH)
    beam.box("trim", 0.25, 3.95, 3.30, 3.55, 5.68, 6.12)
    for x in (0.25, 3.77):
        beam.box("trim", x, x + 0.18, 3.32, 3.55, FF + 0.05, 5.68)
    beam.box("door", 0.43, 3.77, 3.46, 3.50, FF + 0.05, 5.68)
    gable_roof(house, "Porch roof", PORCH, 0.2, 4.0, FF + 0.32, 6.2, 1.35, 3.55, 0.3, 2, "f", thick=0.11)
    slope = 1.35 / (1.9 + 0.3)
    gable_end(house, "Porch gable", PORCH, "front", 6.12, 0.2, 4.0, 3.55, 1.35 - 0.3 * slope - 0.12, "shake")


def make(m):
    """All pieces, already built as objects that carry their piece number."""
    house = House(m)
    plinth(house)
    ground_floor(house)
    upper_floor(house)
    roofs(house)
    porch(house)
    return house


__all__ = ["make", "library", "bpy"]
