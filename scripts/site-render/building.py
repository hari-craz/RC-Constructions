"""The building itself: foundation, frame, walls, fit-out, roof. All sizes in metres."""

import math
import os
import random

import bpy
from mathutils import Vector

from kit import PREFIX, U, Batch, collection, lamp, mx, mz, tag

DOWN = Vector((0, 0, -1))
FONT = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "../../node_modules/@fontsource-variable/big-shoulders-display/files/big-shoulders-display-latin-wght-normal.woff2",
)

COLUMNS = [mx(v) for v in (160, 335, 510, 685)]  # left faces of the front columns
COL = 16 * U
BAYS = [(mx(a), mx(b)) for a, b in ((176, 335), (351, 510), (526, 685), (701, 860))]
CORE = (mx(860), mx(960))
LEFT, RIGHT = mx(160), mx(960)
SLABS = [mz(v) for v in (608, 480, 352, 224, 96)]  # top of each slab
SLAB = 12 * U
BEAM = 14 * U
TOP = mz(70)
ROWS = [0.0, 4.8, 9.6]  # front face of each row of columns
DEPTH = 9.6 + COL
PIT_FLOOR = -3.2
SLIT = (mx(890), mx(930), mz(472), mz(122))

ENTRANCE_BAY = 2
BALCONY_BAYS = (0, 2)
JALI_BAY = 3
RECESS = 1.35
WALL = 0.2


def storey(s):
    """(floor, underside of the beam, underside of the slab above) of a storey."""
    under = SLABS[s + 1] - SLAB
    return SLABS[s], under - BEAM, under


def is_balcony(s, b):
    return s > 0 and b in BALCONY_BAYS


def is_entrance(s, b):
    return s == 0 and b == ENTRANCE_BAY


def wall_plane(s, b):
    """How far behind the front plane the wall of a bay stands."""
    return RECESS if is_balcony(s, b) or is_entrance(s, b) else 0.1


def opening(s, b):
    """The window or door opening of a bay: (x0, x1, z0, z1)."""
    x0, x1 = BAYS[b]
    mid = (x0 + x1) / 2
    floor, beam, _ = storey(s)
    if is_entrance(s, b):
        return mid - 1.5, mid + 1.5, floor, floor + 2.5
    if is_balcony(s, b):
        return mid - 1.85, mid + 1.85, floor + 0.02, floor + 2.45
    if s == 0:
        return mid - 1.72, mid + 1.72, floor + 0.5, floor + 2.45
    return mid - 1.45, mid + 1.45, floor + 0.42, floor + 2.42


def side_openings(s):
    """Windows in the left side wall: (y0, y1, z0, z1)."""
    floor = SLABS[s]
    front = (2.0, 3.6) if s else (1.7, 3.3)
    return [(*front, floor + 22 * U, floor + 84 * U), (6.5, 7.7, floor + 1.2, floor + 84 * U)]


def side_bays(s):
    """The two stretches of side wall between the columns; upstairs the balcony corner stays open."""
    return [(RECESS if s else COL, ROWS[1]), (ROWS[1] + COL, ROWS[2])]


SIDE = LEFT + 0.05  # outer face of the side wall


def foundation(m):
    grid = [(x + COL / 2, y + COL / 2) for y in ROWS for x in [*COLUMNS, (CORE[0] + CORE[1]) / 2]]
    pads = Batch("Footings", m["footing"], "footings", group="Foundation")
    blinding = Batch("Blinding", m["screed"], "footings", group="Foundation")
    cages = Batch("Footing starters", m["rebar"], "footings", "stubs", group="Foundation")
    stubs = Batch("Column stubs", m["concrete"], "stubs", group="Foundation")
    ties = Batch("Tie beams", m["concrete"], "stubs", group="Foundation")
    bars = Batch("Column starters", m["rebar"], "stubs", "form0", group="Foundation")
    for i, (x, y) in enumerate(grid):
        core = i % 5 == 4
        w = 1.75 if core else 1.06
        blinding.box(x - w - 0.15, x + w + 0.15, y - 1.2, y + 1.2, PIT_FLOOR, PIT_FLOOR + 0.06)
        pads.box(x - w, x + w, y - 1.06, y + 1.06, PIT_FLOOR + 0.06, PIT_FLOOR + 0.5)
        pads.box(x - w * 0.62, x + w * 0.62, y - 0.65, y + 0.65, PIT_FLOOR + 0.5, PIT_FLOOR + 0.78)
        half = 1.12 if core else COL / 2
        for dx in (-1, -0.33, 0.33, 1):
            for dy in (-1, 1):
                p = (x + dx * (half - 0.05), y + dy * (COL / 2 - 0.05))
                cages.tube((*p, PIT_FLOOR + 0.7), (*p, PIT_FLOOR + 2.1), 0.012, 5)
                bars.tube((*p, 0.3), (*p, 1.35), 0.012, 5)
        stubs.box(x - half, x + half, y - COL / 2, y + COL / 2, PIT_FLOOR + 0.78, SLABS[0] - SLAB)
    for y in ROWS:
        ties.box(COLUMNS[0], CORE[1] - 0.3, y + 0.08, y + COL - 0.08, -1.18, -0.73)
    for x in COLUMNS:
        ties.box(x + 0.08, x + COL - 0.08, 0, ROWS[-1], -1.18, -0.73)
    plinth = Batch("Ground slab", m["concrete"], "plinth", group="Foundation")
    plinth.box(LEFT - 4 * U, RIGHT + 4 * U, -0.11, DEPTH + 0.11, SLABS[0] - SLAB, SLABS[0])
    for batch in (pads, blinding, cages, stubs, ties, bars, plinth):
        batch.build(0.012 if batch in (pads, stubs, plinth) else 0)


def frame(m):
    for s in range(4):
        floor, beam, under = storey(s)
        cols = Batch(f"Columns {s}", m["concrete"], f"form{s}", group="Frame")
        slab = Batch(f"Slab {s + 1}", m["concrete"], f"slab{s}", group="Frame")
        for y in ROWS:
            for x in COLUMNS:
                cols.box(x, x + COL, y, y + COL, floor, under)
            slab.box(LEFT, CORE[0], y + 0.04, y + 0.34, under - BEAM, under)
        for x in COLUMNS:
            slab.box(x + 0.07, x + COL - 0.07, COL, DEPTH - COL, under - BEAM, under)
        # Stair core: three walls and a front with a tall slot
        x0, x1 = CORE
        cols.box(x0, x0 + 0.2, 0.0, DEPTH, floor, under)
        cols.box(x1 - 0.2, x1, 0.0, DEPTH, floor, under)
        cols.box(x0 + 0.2, x1 - 0.2, DEPTH - 0.2, DEPTH, floor, under)
        z0, z1 = max(floor, SLIT[2]), min(under, SLIT[3])
        cols.box(x0 + 0.2, SLIT[0], 0.0, 0.2, floor, under)
        cols.box(SLIT[1], x1 - 0.2, 0.0, 0.2, floor, under)
        if z0 > floor:
            cols.box(SLIT[0], SLIT[1], 0.0, 0.2, floor, z0)
        if z1 < under:
            cols.box(SLIT[0], SLIT[1], 0.0, 0.2, z1, under)
        edge = (8 if s == 3 else 4) * U
        slab.box(LEFT - edge, RIGHT + edge, -edge, DEPTH + edge, under, SLABS[s + 1])
        cols.build()
        slab.build(0.012)
        formwork(m, s)
        if s < 3:
            starters(m, s)


def starters(m, s):
    bars = Batch(f"Starters {s + 1}", m["rebar"], f"slab{s}", f"form{s + 1}", group="Frame")
    z = SLABS[s + 1]
    for y in ROWS:
        for x in COLUMNS:
            for dx in (0.05, COL / 2, COL - 0.05):
                for dy in (0.05, COL - 0.05):
                    bars.tube((x + dx, y + dy, z), (x + dx, y + dy, z + 1.05), 0.011, 5)
            for k in range(4):
                h = z + 0.15 + 0.22 * k
                for a, b in (((0.05, 0.05), (COL - 0.05, 0.05)), ((0.05, 0.05), (0.05, COL - 0.05))):
                    bars.tube((x + a[0], y + a[1], h), (x + b[0], y + b[1], h), 0.006, 4)
    for i in range(12):
        x = CORE[0] + 0.1 + i * (CORE[1] - CORE[0] - 0.2) / 11
        bars.tube((x, 0.1, z), (x, 0.1, z + 0.9), 0.011, 5)
    bars.build()


def formwork(m, s):
    """Plywood deck on steel props under the slab being cast."""
    floor, _, under = storey(s)
    last = f"form{s + 1}" if s < 3 else "scaffold"
    deck = Batch(f"Deck {s}", m["ply"], f"form{s}", last, group="Formwork")
    props = Batch(f"Props {s}", m["yellow"], f"form{s}", last, group="Formwork")
    mats = Batch(f"Slab steel {s}", m["rebar"], f"form{s}", f"slab{s}", group="Formwork")
    deck.box(LEFT - 0.35, RIGHT + 0.1, -0.35, DEPTH, under - 0.03, under)
    deck.box(LEFT - 0.2, RIGHT, -0.2, -0.12, under, under + SLAB + 0.05)
    for i in range(8):
        y = -0.25 + i * 1.3
        deck.box(LEFT - 0.35, CORE[0], y, y + 0.08, under - 0.2, under - 0.03)
    for x0, x1 in BAYS:
        for i in range(4):
            x = x0 + (i + 0.5) * (x1 - x0) / 4
            for j in range(5):
                y = 0.55 + j * 1.9
                props.tube((x, y, floor), (x, y, floor + 1.7), 0.032, 8)
                props.tube((x, y, floor + 1.7), (x, y, under - 0.2), 0.024, 8)
                props.box(x - 0.08, x + 0.08, y - 0.08, y + 0.08, floor, floor + 0.012)
    for i in range(70):
        x = LEFT - 0.1 + i * (RIGHT - LEFT + 0.2) / 69
        mats.tube((x, -0.05, under + 0.08), (x, DEPTH, under + 0.08), 0.008, 4)
    for i in range(24):
        y = -0.05 + i * DEPTH / 23
        mats.tube((LEFT, y, under + 0.1), (RIGHT, y, under + 0.1), 0.008, 4)
    for batch in (deck, props, mats):
        batch.build()


def wall_with_hole(batch, x0, x1, y0, y1, z0, z1, hole):
    a, b, c, d = hole
    batch.box(x0, a, y0, y1, z0, z1)
    batch.box(b, x1, y0, y1, z0, z1)
    if c > z0:
        batch.box(a, b, y0, y1, z0, c)
    if d < z1:
        batch.box(a, b, y0, y1, d, z1)


def side_wall(batch, x0, x1, y0, y1, z0, z1, hole):
    a, b, c, d = hole
    batch.box(x0, x1, y0, a, z0, z1)
    batch.box(x0, x1, b, y1, z0, z1)
    batch.box(x0, x1, a, b, z0, c)
    if d < z1:
        batch.box(x0, x1, a, b, d, z1)


def walls(m):
    for s in range(4):
        floor, beam, under = storey(s)
        raw = Batch(f"Brick {s}", m["brick"], f"brick{s}", f"plaster{s}", group="Walls")
        fair = Batch(f"Plaster {s}", m["plaster"], f"plaster{s}", group="Walls")
        inner = Batch(f"Rooms {s}", m["room"], f"brick{s}", group="Rooms")
        for b, (x0, x1) in enumerate(BAYS):
            y = wall_plane(s, b)
            hole = opening(s, b)
            top = under if y > 1 else beam
            wall_with_hole(raw, x0, x1, y, y + WALL, floor, top, hole)
            wall_with_hole(fair, x0, x1, y - 0.015, y + WALL + 0.01, floor, top, hole)
            if y > 1:  # cheeks of the recess (the end balcony is open on its outer side)
                if b > 0:
                    raw.box(x0 - 0.02, x0 + 0.1, 0.3, y, floor, under)
                    fair.box(x0 - 0.02, x0 + 0.11, 0.3, y, floor, under)
                raw.box(x1 - 0.1, x1 + 0.02, 0.3, y, floor, under)
                fair.box(x1 - 0.11, x1 + 0.02, 0.3, y, floor, under)
            # Partitions and the back wall of the room behind
            if b > 0:
                inner.box(x0 - 0.3, x0 - 0.1, y + WALL, 5.6, floor, under)
            inner.box(x0 - 0.3, x1 + 0.1, 5.6, 5.75, floor, under)
        inner.box(BAYS[0][1] - 0.2, BAYS[0][1], 5.75, DEPTH - 0.2, floor, under)
        for (a, c), hole in zip(side_bays(s), side_openings(s)):
            side_wall(raw, SIDE, SIDE + WALL, a, c, floor, beam, hole)
            side_wall(fair, SIDE - 0.015, SIDE + WALL + 0.01, a, c, floor, beam, hole)
        raw.box(LEFT + 0.1, CORE[0], DEPTH - 0.2, DEPTH, floor, under)
        fair.box(LEFT + 0.1, CORE[0], DEPTH - 0.21, DEPTH + 0.015, floor, under)
        # Painted frame: a thin coat over columns, beams and slab edges
        for x in COLUMNS[1:]:
            fair.box(x - 0.012, x + COL + 0.012, -0.015, 0.2, floor, under)
        for y in ROWS:
            fair.box(LEFT - 0.012, LEFT + COL + 0.012, y - 0.015, y + COL + 0.012, floor, under)
        fair.box(LEFT, CORE[0], 0.02, 0.36, under - BEAM - 0.012, under)
        fair.box(LEFT + 0.055, LEFT + COL - 0.055, 0.2, DEPTH - 0.2, under - BEAM - 0.012, under)
        edge = (8 if s == 3 else 4) * U + 0.012
        fair.box(LEFT - edge, RIGHT + edge, -edge, -edge + 0.05, under - 0.012, SLABS[s + 1] + 0.006)
        fair.box(LEFT - edge, LEFT - edge + 0.05, -edge, DEPTH, under - 0.012, SLABS[s + 1] + 0.006)
        # Stair core in dark stone
        raw.build()
        fair.build(0.008)
        inner.build()
        clad = Batch(f"Core cladding {s}", m["stone"], f"plaster{s}", group="Walls")
        z0, z1 = max(floor, SLIT[2]), min(under, SLIT[3])
        y0, y1 = -0.07, 0.01
        clad.box(CORE[0] + 0.02, SLIT[0], y0, y1, floor, under)
        clad.box(SLIT[1], CORE[1] + 0.02, y0, y1, floor, under)
        if z0 > floor:
            clad.box(SLIT[0], SLIT[1], y0, y1, floor, z0)
        if z1 < under:
            clad.box(SLIT[0], SLIT[1], y0, y1, z1, under)
        clad.build(0.006)
    parapet = Batch("Parapet", m["plaster"], "plaster3", group="Walls")
    raw = Batch("Parapet brick", m["brick"], "brick3", "plaster3", group="Walls")
    z = SLABS[4]
    for batch, grow in ((raw, 0.0), (parapet, 0.012)):
        batch.box(LEFT - grow, RIGHT + grow, 0.0 - grow, 0.2, z, TOP - 0.16)
        batch.box(LEFT - grow, LEFT + 0.2, 0.2, DEPTH, z, TOP - 0.16)
        batch.box(RIGHT - 0.2, RIGHT + grow, 0.2, DEPTH, z, TOP - 0.16)
        batch.box(LEFT, RIGHT, DEPTH - 0.2, DEPTH, z, TOP - 0.16)
    parapet.box(LEFT - 0.17, RIGHT + 0.17, -0.17, 0.26, TOP - 0.16, TOP)
    raw.build()
    parapet.build(0.012)


def chajjas(m):
    """Concrete sunshades over the flush windows, as on the company's houses."""
    shade = Batch("Sunshades", m["plaster"], "plaster0", group="Walls")
    for s in range(4):
        for b in range(4):
            if is_balcony(s, b) or is_entrance(s, b) or (b == JALI_BAY and s > 0):
                continue
            x0, x1, _, z1 = opening(s, b)
            shade.box(x0 - 0.22, x1 + 0.22, -0.62, 0.12, z1 + 0.12, z1 + 0.21)
        for y0, y1, _, z1 in side_openings(s):
            shade.box(SIDE - 0.6, SIDE + 0.05, y0 - 0.2, y1 + 0.2, z1 + 0.1, z1 + 0.19)
    shade.build(0.01)


def glazing(m):
    frames = Batch("Window frames", m["black"], "glazing", group="Windows")
    panes = Batch("Glass", m["glass"], "glazing", group="Windows")
    sills = Batch("Window sills", m["stone"], "glazing", group="Windows")
    for s in range(4):
        for b in range(4):
            if is_entrance(s, b):
                continue
            x0, x1, z0, z1 = opening(s, b)
            y = wall_plane(s, b) + 0.09
            t = 0.055
            for a in (x0, x1 - t):
                frames.box(a, a + t, y - 0.05, y + 0.03, z0, z1)
            for a in (z0, z1 - t):
                frames.box(x0, x1, y - 0.05, y + 0.03, a, a + t)
            leaves = 4 if is_balcony(s, b) else 3
            for i in range(1, leaves):
                x = x0 + (x1 - x0) * i / leaves
                frames.box(x - t / 2, x + t / 2, y - 0.045, y + 0.025, z0, z1)
            if not is_balcony(s, b):
                z = z1 - 0.5
                frames.box(x0, x1, y - 0.045, y + 0.025, z - t / 2, z + t / 2)
                sills.box(x0 - 0.06, x1 + 0.06, y - 0.17, y + 0.02, z0 - 0.06, z0)
            panes.box(x0 + t / 2, x1 - t / 2, y - 0.012, y - 0.004, z0 + t / 2, z1 - t / 2)
        for y0, y1, z0, z1 in side_openings(s):
            x, t = SIDE + 0.08, 0.055
            for a in (y0, (y0 + y1 - t) / 2, y1 - t):
                frames.box(x - 0.045, x + 0.025, a, a + t, z0, z1)
            for a in (z0, z1 - t):
                frames.box(x - 0.045, x + 0.025, y0, y1, a, a + t)
            panes.box(x - 0.012, x - 0.004, y0, y1, z0, z1)
    x0, x1, z0, z1 = SLIT
    for i in range(9):
        z = z0 + (z1 - z0) * i / 8
        frames.box(x0, x1, 0.02, 0.1, z - 0.025, z + 0.025)
    for x in (x0, (x0 + x1) / 2, x1):
        frames.box(x - 0.025, x + 0.025, 0.02, 0.1, z0, z1)
    panes.box(x0, x1, 0.055, 0.063, z0, z1)
    frames.build()
    panes.build()
    sills.build()


# Rooms left dark in the evening: a house where every light is on looks like a drawing
DARK_ROOMS = {(1, 1), (3, 0), (2, 3)}
LIGHTING_ORDER = {
    (0, 2): 1, (2, 2): 1, (0, 0): 1, (1, 3): 1,
    (1, 0): 2, (3, 1): 2, (0, 3): 2,
    (2, 0): 3, (1, 2): 3, (3, 3): 3,
    (0, 1): 4, (2, 1): 4, (3, 2): 4,
}


def on(s, b):
    """The build state in which a flat's lights go on."""
    return f"lit{LIGHTING_ORDER.get((s, b), 4)}"

WARM, SOFT = (1.0, 0.63, 0.34), (1.0, 0.74, 0.50)


def rooms(m):
    """What can be seen through the glass: floor, curtains, furniture, pictures, lamps."""
    rng = random.Random(7)
    floors = Batch("Room floors", m["tile"], "glazing", group="Rooms")
    curtains = Batch("Curtains", m["curtain"], "fittings", group="Rooms", smooth=True)
    seats = Batch("Sofas", m["fabric"], "fittings", group="Rooms")
    wood = Batch("Furniture", m["timber"], "fittings", group="Rooms")
    art = Batch("Pictures", m["terracotta"], "fittings", group="Rooms")
    lamps = {i: Batch(f"Ceiling lights {i}", m["light"], f"lit{i}", group="Rooms") for i in (1, 2, 3, 4)}
    cords = Batch("Lamp cords", m["black"], "fittings", group="Rooms")
    for s in range(4):
        floor, beam, under = storey(s)
        for b, (x0, x1) in enumerate(BAYS):
            y = wall_plane(s, b) + WALL
            floors.box(x0 - 0.1, x1 + 0.1, y - 0.2, 5.6, floor, floor + 0.012)
            if b == 0:
                floors.box(x0 - 0.1, x1 - 0.2, 5.75, DEPTH - 0.2, floor, floor + 0.012)
            a, c, z0, z1 = opening(s, b)
            dark = (s, b) in DARK_ROOMS
            if not is_entrance(s, b):
                for side in (0, 1):
                    width = rng.uniform(0.35, 0.8) if not dark else rng.uniform(1.1, 1.5)
                    start = a - 0.05 if side == 0 else c + 0.05 - width
                    drape(curtains, start, width, y + 0.13, max(floor + 0.05, z0 - 0.3), z1 + 0.08)
                cx = rng.uniform(x0 + 1.5, x1 - 1.5)
                if rng.random() < 0.6:
                    seats.box(cx - 1.0, cx + 1.0, 4.3, 5.1, floor + 0.12, floor + 0.42)
                    seats.box(cx - 1.0, cx + 1.0, 4.95, 5.2, floor + 0.12, floor + 0.84)
                    for end in (cx - 1.12, cx + 1.0):
                        seats.box(end, end + 0.14, 4.3, 5.2, floor + 0.12, floor + 0.62)
                    wood.box(cx - 0.5, cx + 0.5, 3.2, 3.75, floor + 0.3, floor + 0.36)
                else:
                    wood.box(cx - 0.9, cx + 0.9, 5.05, 5.5, floor, floor + rng.uniform(0.8, 2.1))
                art.box(cx - 0.5, cx + 0.5, 5.55, 5.59, floor + 1.35, floor + rng.uniform(1.8, 2.1))
                # A pendant over the table
                cords.tube((cx, 3.4, under), (cx, 3.4, floor + 2.12), 0.008, 5)
                if not dark:
                    lamps[LIGHTING_ORDER.get((s, b), 4)].tube((cx, 3.4, floor + 1.95), (cx, 3.4, floor + 2.12), 0.17, 16, r2=0.07)
            if not dark:
                colour = WARM if rng.random() < 0.6 else SOFT
                lamp(f"room {s}{b}", "AREA", rng.uniform(430, 700), colour, DOWN, born=on(s, b), size=1.2,
                     at=((x0 + x1) / 2, y + 1.5, under - 0.08))
        lamp(f"side room {s}", "AREA", 170, WARM, DOWN, born=on(s, 0), size=0.8, at=(LEFT + 2.4, 7.6, under - 0.08))
        lamp(f"stair {s}", "AREA", 240, SOFT, DOWN, born="lit1", size=0.6, at=((CORE[0] + CORE[1]) / 2, 1.0, under - 0.08))
    # Stair flights in the core
    flights = Batch("Stairs", m["screed"], "slab3", group="Rooms")
    x0, x1 = CORE[0] + 0.25, CORE[1] - 0.25
    for s in range(4):
        floor, _, under = storey(s)
        rise = SLABS[s + 1] - floor
        for i in range(10):
            z = floor + rise * i / 20
            x = x0 + (x1 - x0) * i / 10
            flights.box(x, x + 0.26, 1.2, 2.3, z, z + rise / 20)
            z = floor + rise * (i + 10) / 20
            x = x1 - (x1 - x0) * (i + 1) / 10
            flights.box(x, x + 0.26, 2.4, 3.5, z, z + rise / 20)
    for batch in (floors, curtains, seats, wood, art, *lamps.values(), cords, flights):
        batch.build()


def drape(batch, start, width, y, z0, z1):
    """A curtain with soft folds."""
    n = max(8, round(width * 26))
    fold = [(start + width * i / n, y + 0.045 * math.sin(i * 1.9) + 0.02 * math.sin(i * 0.7)) for i in range(n + 1)]
    for (xa, ya), (xb, yb) in zip(fold, fold[1:]):
        batch.poly([(xa, ya, z0), (xb, yb, z0), (xb, yb, z1), (xa, ya, z1)])


def fittings(m):
    """Railings, planters, the jali screens and timber panels, balcony ceilings."""
    rails = Batch("Railings", m["black"], "fittings", group="Fittings")
    panels = Batch("Timber panels", m["timber"], "fittings", group="Fittings")
    soffits = Batch("Balcony ceilings", m["timber"], "fittings", group="Fittings")
    jali = Batch("Jali screens", m["terracotta"], "fittings", group="Fittings")
    spots = {i: Batch(f"Balcony lights {i}", m["light"], f"lit{i}", group="Fittings") for i in (1, 2, 3, 4)}
    chairs = Batch("Balcony chairs", m["timber"], "fittings", group="Fittings")
    rng = random.Random(21)
    for s in range(1, 4):
        floor, beam, under = storey(s)
        for b, (x0, x1) in enumerate(BAYS):
            if is_balcony(s, b):
                y = 0.09
                rails.box(x0, x1, y - 0.03, y + 0.03, floor + 1.02, floor + 1.07)
                rails.box(x0, x1, y - 0.015, y + 0.015, floor + 0.08, floor + 0.11)
                n = 40
                for i in range(1, n):
                    x = x0 + (x1 - x0) * i / n
                    rails.box(x - 0.008, x + 0.008, y - 0.008, y + 0.008, floor + 0.1, floor + 1.03)
                if b == 0:
                    x = SIDE + 0.06
                    rails.box(x - 0.03, x + 0.03, COL, RECESS, floor + 1.02, floor + 1.07)
                    rails.box(x - 0.015, x + 0.015, COL, RECESS, floor + 0.08, floor + 0.11)
                    for i in range(1, 9):
                        w = COL + (RECESS - COL) * i / 9
                        rails.box(x - 0.008, x + 0.008, w - 0.008, w + 0.008, floor + 0.1, floor + 1.03)
                soffits.box(LEFT + 0.4 if b == 0 else x0, x1, 0.36, RECESS, under - 0.05, under - 0.01)
                for i in (1, 3):
                    x = x0 + (x1 - x0) * i / 4
                    spots[LIGHTING_ORDER.get((s, b), 4)].tube((x, 0.8, under - 0.056), (x, 0.8, under - 0.05), 0.07, 12)
                    lamp(f"balcony {s}{b}{i}", "SPOT", 120, WARM, DOWN, born=on(s, b), at=(x, 0.8, under - 0.07),
                         shadow_soft_size=0.05, spot_size=2.0, spot_blend=0.6)
                for x in (x0 + rng.uniform(0.8, 1.6), x0 + rng.uniform(2.3, 3.0)):
                    chair(chairs, x, 0.8, floor)
            elif b == JALI_BAY:
                cell = 0.27
                nx = round((x1 - x0) / cell)
                top = beam
                nz = round((top - floor) / cell)
                w, h = (x1 - x0) / nx, (top - floor) / nz
                t = 0.045
                for i in range(nx + 1):
                    x = x0 + i * w
                    jali.box(x - t / 2, x + t / 2, -0.03, 0.07, floor, top)
                for j in range(nz + 1):
                    z = floor + j * h
                    jali.box(x0, x1, -0.03, 0.07, z - t / 2, z + t / 2)
                for i in range(nx):
                    for j in range(nz):
                        if (i + j) % 2:
                            x, z = x0 + i * w, floor + j * h
                            jali.box(x + w * 0.38, x + w * 0.62, -0.02, 0.06, z, z + h)
                            jali.box(x, x + w, -0.02, 0.06, z + h * 0.38, z + h * 0.62)
            else:
                a, c, z0, z1 = opening(s, b)
                panels.box(x0 + 0.12, a - 0.12, 0.02, 0.09, floor + 0.12, beam - 0.1)
                panels.box(c + 0.12, x1 - 0.12, 0.02, 0.09, floor + 0.12, beam - 0.1)
    for batch in (rails, panels, soffits, jali, *spots.values(), chairs):
        batch.build()


def chair(batch, x, y, z):
    """A low timber lounge chair."""
    batch.box(x - 0.3, x + 0.3, y - 0.3, y + 0.3, z + 0.34, z + 0.4)
    batch.box(x - 0.3, x + 0.3, y + 0.24, y + 0.3, z + 0.4, z + 0.86)
    for dx in (-0.3, 0.26):
        batch.box(x + dx, x + dx + 0.04, y - 0.3, y - 0.26, z, z + 0.6)
        batch.box(x + dx, x + dx + 0.04, y + 0.26, y + 0.3, z, z + 0.6)
        batch.box(x + dx, x + dx + 0.04, y - 0.3, y + 0.3, z + 0.56, z + 0.6)


def entrance(m):
    x0, x1 = BAYS[ENTRANCE_BAY]
    floor, beam, under = storey(0)
    a, c, z0, z1 = opening(0, ENTRANCE_BAY)
    y = RECESS + 0.08
    doors = Batch("Front door", m["timber_up"], "entrance", group="Fittings")
    metal = Batch("Entrance metal", m["black"], "entrance", group="Fittings")
    panes = Batch("Entrance glass", m["glass"], "entrance", group="Windows")
    stone = Batch("Entrance steps", m["screed"], "entrance", group="Fittings")
    ceiling = Batch("Entrance ceiling", m["timber"], "entrance", group="Fittings")
    lights = Batch("Entrance lights", m["light"], "lit1", group="Fittings")
    mid = (a + c) / 2
    doors.box(mid - 0.95, mid - 0.01, y, y + 0.06, floor, floor + 2.3)
    doors.box(mid + 0.01, mid + 0.95, y, y + 0.06, floor, floor + 2.3)
    for x in (mid - 0.12, mid + 0.12):
        metal.box(x - 0.015, x + 0.015, y - 0.07, y - 0.03, floor + 0.7, floor + 1.7)
    for x in (a, mid - 1.0, mid + 0.96, c - 0.04):
        metal.box(x, x + 0.045, y - 0.02, y + 0.08, floor, z1)
    metal.box(a, c, y - 0.02, y + 0.08, floor + 2.3, floor + 2.35)
    metal.box(a, c, y - 0.02, y + 0.08, z1 - 0.05, z1)
    panes.box(a, mid - 1.0, y + 0.02, y + 0.03, floor, z1)
    panes.box(mid + 1.0, c, y + 0.02, y + 0.03, floor, z1)
    # A thin canopy over the steps
    canopy = Batch("Canopy", m["plaster"], "entrance", group="Fittings")
    canopy.box(x0 - 0.1, x1 + 0.1, -1.55, 0.02, mz(518), mz(510) + 0.05)
    ceiling.box(x0 - 0.06, x1 + 0.06, -1.5, 0.02, mz(518) - 0.03, mz(518) + 0.005)
    ceiling.box(x0, x1, 0.36, RECESS, under - 0.05, under - 0.01)
    for i in range(3):
        x = x0 + (x1 - x0) * (i + 0.5) / 3
        lights.tube((x, -0.8, mz(518) - 0.04), (x, -0.8, mz(518) - 0.033), 0.07, 12)
        lamp(f"canopy {i}", "SPOT", 170, WARM, DOWN, born="lit1", at=(x, -0.8, mz(518) - 0.06),
             shadow_soft_size=0.05, spot_size=2.1, spot_blend=0.7)
        lamp(f"porch {i}", "SPOT", 120, WARM, DOWN, born="lit1", at=(x, 0.8, under - 0.07),
             shadow_soft_size=0.05, spot_size=2.1, spot_blend=0.7)
    stone.box(x0 - 0.2, x1 + 0.2, -0.75, -0.1, 0, 0.17)
    stone.box(x0 - 0.2, x1 + 0.2, -0.4, -0.1, 0.17, 0.335)
    for batch in (doors, metal, panes, stone, ceiling, lights, canopy):
        batch.build(0.006 if batch in (stone, canopy) else 0)


def scaffold(m):
    """Tube scaffold with plank decks in front of the facade while the walls go up."""
    tubes = Batch("Scaffold tubes", m["steel"], "scaffold", "strike", group="Scaffold")
    decks = Batch("Scaffold decks", m["plank"], "scaffold", "strike", group="Scaffold")
    y0, y1 = -1.75, -0.75
    xs = [LEFT - 0.6 + i * 2.13 for i in range(12)]
    levels = [0.0, 1.95, 3.9, 5.85, 7.8, 9.75, 11.7, 13.65]
    r = 0.026
    for x in xs:
        for y in (y0, y1):
            tubes.tube((x, y, 0), (x, y, 15.6), r, 6)
    for i, z in enumerate(levels[1:]):
        for y in (y0, y1):
            tubes.tube((xs[0] - 0.15, y, z), (xs[-1] + 0.15, y, z), r, 6)
        tubes.tube((xs[0] - 0.15, y0, z + 1.0), (xs[-1] + 0.15, y0, z + 1.0), r, 6)
        for x in xs:
            tubes.tube((x, y0 - 0.12, z), (x, y1 + 0.35, z), r, 6)
        for k in range(4):
            y = y0 + 0.05 + k * 0.245
            decks.box(xs[0] - 0.1, xs[-1] + 0.1, y, y + 0.225, z + 0.03, z + 0.075)
    for i in range(0, len(xs) - 1, 2):
        for j in range(len(levels) - 1):
            a, b = (i, i + 1) if j % 2 else (i + 1, i)
            tubes.tube((xs[a], y0 - 0.03, levels[j]), (xs[b], y0 - 0.03, levels[j + 1]), r * 0.9, 6)
    # The side: the same bays turned round the corner
    xa, xb = LEFT - 1.6, LEFT - 0.62
    ys = [0.55 + i * 2.2 for i in range(5)]
    for y in ys:
        for x in (xa, xb):
            tubes.tube((x, y, 0), (x, y, 15.6), r, 6)
    for z in levels[1:]:
        for x in (xa, xb):
            tubes.tube((x, y0, z), (x, ys[-1] + 0.15, z), r, 6)
        tubes.tube((xa, y0, z + 1.0), (xa, ys[-1] + 0.15, z + 1.0), r, 6)
        for y in ys:
            tubes.tube((xa - 0.12, y, z), (xb + 0.3, y, z), r, 6)
        for k in range(4):
            x = xa + 0.05 + k * 0.245
            decks.box(x, x + 0.225, y1, ys[-1] + 0.1, z + 0.03, z + 0.075)
    tubes.build()
    decks.build()


def coolers(m):
    """Air-conditioner units on the side wall: nothing says lived-in like them."""
    case = Batch("Coolers", m["white"], "fittings", group="Fittings")
    grille = Batch("Cooler fans", m["black"], "fittings", group="Fittings")
    for s in range(1, 4):
        z = SLABS[s] + 0.5
        case.box(SIDE - 0.42, SIDE - 0.08, 4.9, 5.7, z, z + 0.58)
        grille.tube((SIDE - 0.425, 5.2, z + 0.29), (SIDE - 0.415, 5.2, z + 0.29), 0.22, 20)
        for y in (5.0, 5.6):
            grille.box(SIDE - 0.42, SIDE, y - 0.015, y + 0.015, z - 0.04, z)
    grille.tube((SIDE - 0.06, 5.75, 0.4), (SIDE - 0.06, 5.75, SLABS[3] + 0.8), 0.02, 6)
    case.build(0.015)
    grille.build()


def roof(m):
    z = SLABS[4]
    cabin = Batch("Roof cabin", m["plaster"], "roof", group="Roof")
    cabin.box(CORE[0] - 0.3, CORE[1] - 0.05, 4.2, 8.2, z, z + 2.35)
    cabin.box(CORE[0] - 0.5, CORE[1] + 0.12, 4.0, 8.4, z + 2.35, z + 2.5)
    door = Batch("Roof door", m["black"], "roof", group="Roof")
    door.box(CORE[0] + 0.7, CORE[0] + 1.6, 4.17, 4.2, z, z + 2.0)
    rail = Batch("Roof rail", m["black"], "roof", group="Roof")
    for h in (0.28, 0.5):
        rail.tube((LEFT + 0.1, 0.1, TOP + h), (RIGHT - 0.1, 0.1, TOP + h), 0.02, 6)
    for i in range(16):
        x = LEFT + 0.1 + i * (RIGHT - LEFT - 0.2) / 15
        rail.tube((x, 0.1, TOP), (x, 0.1, TOP + 0.5), 0.02, 6)
    stand = Batch("Tank stand", m["steel"], "roof", group="Roof")
    tanks = Batch("Water tanks", m["tank"], "roof", group="Roof", smooth=True)
    for cx in (3.6, 5.3):
        for dx in (-0.55, 0.55):
            for dy in (-0.55, 0.55):
                stand.tube((cx + dx, 5 + dy, z), (cx + dx, 5 + dy, z + 0.85), 0.04, 6)
        stand.box(cx - 0.75, cx + 0.75, 4.25, 5.75, z + 0.85, z + 0.93)
        for k in range(6):
            h = z + 0.93 + k * 0.2
            tanks.tube((cx, 5, h), (cx, 5, h + 0.14), 0.7, 28)
            tanks.tube((cx, 5, h + 0.14), (cx, 5, h + 0.2), 0.66, 28)
        tanks.tube((cx, 5, z + 2.13), (cx, 5, z + 2.33), 0.62, 28, r2=0.3)
        tanks.tube((cx, 5, z + 2.33), (cx, 5, z + 2.42), 0.22, 20)
    pergola(m, z)
    cells = Batch("Solar panels", m["panel"], "roof", group="Roof")
    legs = Batch("Solar frames", m["steel"], "roof", group="Roof")
    tilt = math.radians(16)
    for i in range(7):
        x = -5.0 + i * 1.62
        y0, z0 = 6.4, z + 0.75
        y1, z1 = y0 + 1.9 * math.cos(tilt), z0 + 1.9 * math.sin(tilt)
        cells.poly([(x, y0, z0), (x + 1.5, y0, z0), (x + 1.5, y1, z1), (x, y1, z1)])
        for px in (x, x + 1.5):
            legs.tube((px, y0, z), (px, y0, z0), 0.02, 6)
            legs.tube((px, y1, z), (px, y1, z1), 0.02, 6)
            legs.tube((px, y0, z0), (px, y1, z1), 0.022, 6)
        legs.tube((x, y0, z0), (x + 1.5, y0, z0), 0.022, 6)
    for batch in (cabin, door, rail, stand, tanks, cells, legs):
        batch.build(0.01 if batch is cabin else 0)


def pergola(m, z):
    """A shaded corner of the roof terrace."""
    wood = Batch("Pergola", m["timber"], "roof", group="Roof")
    posts = Batch("Pergola posts", m["black"], "roof", group="Roof")
    x0, x1, y0, y1, top = LEFT + 0.9, LEFT + 7.4, 0.9, 4.4, z + 2.75
    for x in (x0, (x0 + x1) / 2, x1):
        for y in (y0, y1):
            posts.box(x - 0.05, x + 0.05, y - 0.05, y + 0.05, z, top)
    for y in (y0, y1):
        wood.box(x0 - 0.45, x1 + 0.45, y - 0.05, y + 0.05, top, top + 0.2)
    n = 22
    for i in range(n + 1):
        x = x0 - 0.3 + (x1 - x0 + 0.6) * i / n
        wood.box(x - 0.025, x + 0.025, y0 - 0.45, y1 + 0.45, top + 0.2, top + 0.34)
    bulbs = Batch("Terrace lights", m["light"], "lit4", group="Roof", smooth=True)
    for i in range(12):  # a string of small lamps under the front beam
        t = i / 11
        x = x0 + (x1 - x0) * t
        sag = 0.22 * math.sin(math.pi * ((t * 2) % 1.0 or 1.0))
        bulbs.tube((x, y0, top - 0.16 - sag), (x, y0, top - 0.07 - sag), 0.045, 10)
    lamp("terrace", "AREA", 190, WARM, DOWN, born="lit4", size=3.0, at=((x0 + x1) / 2, 2.6, top - 0.1))
    for batch in (wood, posts, bulbs):
        batch.build()


def sign(m):
    """The company's mark and name on the stone core: brushed metal by day, lit letters at night.

    The mark uses the numbers of src/components/Logo/markGeometry.ts (a 64 by 64 box).
    """
    size = 1.62
    cx, base = (CORE[0] + CORE[1]) / 2, SLABS[0] + 1.38
    y0, y1 = -0.17, -0.12
    k = size / 64

    def at(px, py):
        return cx + (px - 32) * k, base + (64 - py) * k

    def block(batch, px, py, w, h, front=y0):
        (xa, za), (xb, zb) = at(px, py + h), at(px + w, py)
        batch.box(xa, xb, front, y1, za, zb)

    letters = Batch("Mark letters", m["black"], "sign", group="Sign")
    for px, py, w, h in (
        (22, 29.5, 1.6, 7), (22, 29.5, 5, 1.5), (26, 29.5, 1.6, 4), (22, 32.6, 5, 1.5), (25.6, 33.5, 1.6, 3),
        (36.6, 44.5, 1.6, 7), (36.6, 44.5, 5.6, 1.5), (36.6, 50, 5.6, 1.5),
    ):
        block(letters, px, py, w, h, y0 - 0.004)
    letters.build()
    for material, born, dies in (("brass", "sign", "lit2"), ("sign_light", "lit2", None)):
        mark = Batch("Company mark", m[material], born, dies, group="Sign")
        for px, py, w, h in ((9, 30, 4.5, 29.5), (50.5, 30, 4.5, 29.5), (9, 55, 46, 4.5), (43.5, 9, 4.5, 10)):
            block(mark, px, py, w, h)
        roof_line = [(4.5, 27.5), (32, 6), (59.5, 27.5)]
        half = 2.5 / math.cos(math.atan2(21.5, 27.5))
        outline = [at(x, y + half) for x, y in roof_line] + [at(x, y - half) for x, y in reversed(roof_line)]
        mark.prism(outline, y0, y1)
        for px, py, solid in ((18.5, 27, True), (33.5, 27, False), (18.5, 42, False), (33.5, 42, True)):
            if solid:
                block(mark, px, py, 12, 12)
            else:
                for dx, dy, w, h in ((0, 0, 12, 2), (0, 10, 12, 2), (0, 0, 2, 12), (10, 0, 2, 12)):
                    block(mark, px + dx, py + dy, w, h)
        mark.build()
        words = bpy.data.curves.new(PREFIX + "Company name", "FONT")
        words.body = "RC Constructions"
        words.font = bpy.data.fonts.load(FONT, check_existing=True)
        words.align_x, words.align_y = "CENTER", "BOTTOM"
        words.size, words.extrude, words.offset, words.space_character = 0.78, 0.02, 0.012, 1.04
        words.materials.append(m[material])
        obj = bpy.data.objects.new(PREFIX + "Company name", words)
        obj.location, obj.rotation_euler = (cx, -0.15, SLABS[0] + 0.62), (math.pi / 2, 0, 0)
        collection("Sign").objects.link(obj)
        tag(obj, born, dies)
    for i, (z, wide) in enumerate(((base + size * 0.5, 1.3), (SLABS[0] + 0.88, 2.3))):
        lamp(f"sign {i}", "AREA", 5, WARM, Vector((0, 1, 0)), born="lit2", at=(cx, -0.115, z), shape="RECTANGLE",
             size=wide, size_y=0.5)


def build(m):
    foundation(m)
    frame(m)
    walls(m)
    chajjas(m)
    glazing(m)
    rooms(m)
    fittings(m)
    coolers(m)
    entrance(m)
    scaffold(m)
    roof(m)
    sign(m)
