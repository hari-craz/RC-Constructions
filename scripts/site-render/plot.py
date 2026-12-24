"""The plot: ground, excavation, street, forecourt, boundary and what stands behind."""

import math

import bpy
from mathutils import noise

from building import DEPTH, LEFT, PIT_FLOOR
from kit import Batch, collection, mx, ray_x, tag

CUT = -13.5  # the ground is sliced here so the foundation can be seen
BACK = 40.0
DEEP = -13.0
PIT_BACK = DEPTH + 1.6
KERB = -7.6
WIDE = (-52.0, 40.0)
TRENCH = -4.3  # the drain runs along the front of the house
CHAMBERS = (-9.5, 9.6)  # inspection chambers at its ends


def sheet(name, material, columns, rows, point, born, dies=None, group="Site", hems=()):
    """A mesh of columns x rows points; `point(u, v)` with u, v in 0..1 gives (x, y, z).

    `hems` names edges ("left", "right", "front") that hang down a little, so nothing shows through
    where two sheets of different resolution meet.
    """
    verts = [point(i / columns, j / rows) for j in range(rows + 1) for i in range(columns + 1)]
    wide = columns + 1
    faces = []
    for j in range(rows):
        for i in range(columns):
            a = j * wide + i
            faces.append((a, a + 1, a + wide + 1, a + wide))
    edges = {"left": range(0, len(verts), wide), "right": range(columns, len(verts), wide), "front": range(wide)}
    for edge in (edges[name] for name in hems):
        first, n = len(verts), len(edge)
        verts += [verts[i] for i in edge]
        verts += [(x, y, z - 0.4) for x, y, z in verts[first : first + n]]
        faces += [(first + i, first + i + 1, first + n + i + 1, first + n + i) for i in range(n - 1)]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.materials.append(material)
    mesh.shade_smooth()
    obj = bpy.data.objects.new(name, mesh)
    collection(group).objects.link(obj)
    return tag(obj, born, dies)


def rough(x, y, amount=0.05):
    big = noise.noise((x * 0.35, y * 0.35, 4.1))
    mid = noise.noise((x * 0.9, y * 0.9, 1.7))
    small = noise.noise((x * 2.6, y * 2.6, 8.3))
    return (big * 1.3 + mid * 0.7 + small * 0.35) * amount


def ruts(x, y):
    """Wheel tracks of the lorries that come and go along the front of the plot."""
    z = 0.0
    for lane in (-10.9, -9.1, -6.6, -4.9):
        centre = lane + 0.45 * math.sin(x * 0.16 + lane)
        d = abs(y - centre)
        if d < 0.5:
            tread = 0.35 + 0.65 * abs(math.sin(x * 9.0 + lane))
            z -= 0.075 * (1 - (d / 0.5) ** 2) * (0.7 + 0.3 * tread)
        elif d < 0.8:
            z += 0.03 * (1 - abs(d - 0.65) / 0.15)
    return z


def level(x, y):
    return rough(x, y, 0.06) + ruts(x, y) - 0.03


def trenched(x, y):
    """The ground with the drain trench open. The paving covers it afterwards."""
    z = level(x, y)
    if CHAMBERS[0] - 0.4 < x < CHAMBERS[1] + 0.4 and abs(y - TRENCH) < 0.42:
        z = min(z, -0.8 + 0.12 * noise.noise((x * 1.4, y * 3.0, 6.0)))
    return z


def pit_sides(y):
    """The edges of the pit at depth y, as seen in line with the front of the building. They follow the
    camera's sight lines, so both sides can be seen; the left one swings out to clear the rear columns."""
    swing = max(0.0, min(1.0, (y + 2.0) / 9.0))
    return mx(118 - 74 * swing * swing * (3 - 2 * swing)), mx(1002)


def pit_depth(seen_x, y, depth, slope):
    """Sloping sides, a rough floor."""
    x0, x1 = pit_sides(y)
    edge = min(seen_x - x0, x1 - seen_x, PIT_BACK - y)
    t = max(0.0, min(1.0, edge / slope))
    t = t * t * (3 - 2 * t) * 0.35 + t * 0.65
    broken = 0.35 * noise.noise((seen_x * 0.8, y * 0.8, depth)) + 0.16 * noise.noise((seen_x * 2.4, y * 2.4, 3.0))
    side = 1 - abs(2 * t - 1)
    return depth * t + broken * side * min(1.0, -depth / 2) + rough(seen_x, y, 0.07) * t


def pit_steps():
    """Depth of the floor and width of the sloping sides after each of the three digging steps."""
    return [(PIT_FLOOR * share, 0.12 - 0.34 * PIT_FLOOR * share) for share in (0.36, 0.7, 1.0)]


def cut_face(m, name, a, b, top, born, dies=None):
    """The sliced earth between a and b (as seen on the front plane), with ledges and lumps."""
    columns = max(2, round((b - a) / 0.11))

    def point(u, v):
        x = ray_x(a + (b - a) * u, CUT)
        roof = top(a + (b - a) * u)
        z = roof + (DEEP - roof) * (1 - v) ** 1.5
        below = roof - z
        ledge = 0.16 * math.sin(z * 2.3 + 1.2 * noise.noise((x * 0.3, z * 0.4, 2.0)) * 3)
        lump = 0.34 * noise.noise((x * 0.55, 1.0, z * 0.9)) + 0.18 * noise.noise((x * 1.7, 5.0, z * 2.6))
        grain = 0.07 * noise.noise((x * 5.1, 9.0, z * 6.0))
        out = max(0.0, 0.32 + ledge + lump + grain) * min(1.0, below / 0.5)
        return (x, CUT - out, z)

    return sheet(name, m["strata"], columns, 84, point, born, dies)


def ground(m):
    """Earth everywhere except the pit, then the pit in three depths, then the backfill."""
    x0, x1 = pit_sides(CUT)
    w0, w1 = WIDE

    def flat(sides, c, d, height=level):
        def point(u, v):
            y = c + (d - c) * v
            a, b = sides(y)
            x = ray_x(a + (b - a) * u, y)
            return x, y, height(x, y)

        return point

    sheet("Earth left", m["soil"], 60, 150, flat(lambda y: (-24.0, pit_sides(y)[0]), CUT, PIT_BACK), "plot",
          hems=("right",))
    sheet("Earth right", m["soil"], 60, 150, flat(lambda y: (pit_sides(y)[1], 26.0), CUT, PIT_BACK), "plot",
          hems=("left",))
    sheet("Earth behind", m["soil"], 90, 40, flat(lambda y: (w0, w1), PIT_BACK, BACK), "plot", hems=("front",))
    for name, born, dies, height in (
        ("Earth in front", "plot", "dig1", level), ("Backfill", "backfill", "services", level),
        ("Backfill with drains", "services", None, trenched),
    ):
        sheet(name, m["soil"], 190, 170, flat(pit_sides, CUT, PIT_BACK, height), born, dies, hems=("left", "right"))

    def surface(seen):
        x = ray_x(seen, CUT)
        return level(x, CUT)

    cut_face(m, "Cut face left", -24.0, x0, surface, "plot")
    cut_face(m, "Cut face right", x1, 26.0, surface, "plot")
    cut_face(m, "Cut face middle", x0, x1, surface, "plot", "dig1")
    cut_face(m, "Backfill face", x0, x1, surface, "backfill")
    for i, ((depth, slope), end) in enumerate(zip(pit_steps(), ("dig2", "dig3", "backfill"))):

        def bowl(u, v, depth=depth, slope=slope):
            y = CUT + (PIT_BACK - CUT) * v
            a, b = pit_sides(y)
            seen = a + (b - a) * u
            return ray_x(seen, y), y, pit_depth(seen, y, depth, slope)

        def rim(seen, depth=depth, slope=slope):
            return pit_depth(seen, CUT, depth, slope)

        sheet(f"Pit {i + 1}", m["soil"], 230, 170, bowl, f"dig{i + 1}", end)
        cut_face(m, f"Pit cut {i + 1}", x0, x1, rim, f"dig{i + 1}", end)


def street(m):
    road = Batch("Road", m["asphalt"], "paving", group="Site")
    road.box(*WIDE, CUT - 0.55, KERB - 0.18, -0.42, 0.09)  # its edge covers the ragged top of the earth
    kerb = Batch("Kerb", m["screed"], "paving", group="Site")
    x = WIDE[0]
    while x < WIDE[1]:
        kerb.box(x, x + 0.98, KERB - 0.18, KERB, -0.1, 0.21)
        x += 1.0
    line = Batch("Road edge line", m["white"], "paving", group="Site")
    line.box(*WIDE, KERB - 0.62, KERB - 0.5, 0.08, 0.094)
    pave = Batch("Forecourt", m["pavers"], "paving", group="Site")
    pave.box(-13.4, 13.6, KERB, -0.02, -0.2, 0.13)
    covers = Batch("Chamber covers", m["black"], "paving", group="Site")
    for x in CHAMBERS:
        covers.tube((x, TRENCH, 0.12), (x, TRENCH, 0.136), 0.36, 28)
    for batch in (road, kerb, line, pave, covers):
        batch.build(0.02 if batch is kerb else 0)


def boundary(m):
    wall = Batch("Boundary wall", m["plaster"], "boundary", group="Site")
    cap = Batch("Wall coping", m["stone"], "boundary", group="Site")
    for a, b in ((WIDE[0], -13.6), (13.9, WIDE[1])):
        wall.box(a, b, 0.4, 0.62, 0, 1.75)
        cap.box(a, b, 0.34, 0.68, 1.75, 1.84)
    posts = Batch("Gate posts", m["stone"], "gate", group="Site")
    leaf = Batch("Side gate", m["timber"], "gate", group="Site")
    for x in (-13.55, -11.75, 11.75, 13.65):
        posts.box(x - 0.2, x + 0.2, 0.3, 0.72, 0, 2.05)
    leaf.box(-13.35, -11.95, 0.46, 0.54, 0.08, 1.8)
    leaf.box(11.95, 13.45, 0.46, 0.54, 0.08, 1.8)
    for batch in (wall, cap, posts, leaf):
        batch.build(0.01)


def services(m):
    """Rain pipe and drains. The deep ones show in the cut earth, the shallow one lies ready to go in."""
    rain = Batch("Rain pipe", m["black"], "services", group="Site", smooth=True)
    rain.tube((LEFT - 0.16, -0.05, 0.05), (LEFT - 0.16, -0.05, 14.9), 0.055, 14)
    ring = Batch("Drain pipes", m["screed"], "services", group="Site", smooth=True)
    bore = Batch("Drain bores", m["black"], "services", group="Site")
    for vx, z, r in ((268, -1.5, 0.42), (872, -1.35, 0.30)):
        x = ray_x(mx(vx), CUT)
        ring.tube((x, CUT - 0.62, z), (x, CUT + 1.2, z), r, 32)
        bore.tube((x, CUT - 0.63, z), (x, CUT - 0.622, z), r * 0.75, 32)
    chamber = Batch("Chamber rings", m["screed"], "services", "paving", group="Site", smooth=True)
    shaft = Batch("Chamber shafts", m["black"], "services", "paving", group="Site")
    for x in CHAMBERS:
        chamber.tube((x, TRENCH, -0.8), (x, TRENCH, 0.34), 0.52, 36)
        shaft.tube((x, TRENCH, 0.336), (x, TRENCH, 0.344), 0.43, 36)
    pipe = Batch("Drain in the trench", m["pvc"], "services", "paving", group="Site", smooth=True)
    block = Batch("Pipe rests", m["plank"], "services", "paving", group="Site")
    for x, turn in ((-7.9, 0.02), (-4.7, -0.03), (-1.4, 0.01), (2.1, 0.04), (5.4, -0.02)):
        y, z = TRENCH - 0.95, 0.19
        a, b = (x, y, z), (x + 3.0, y + 3.0 * turn, z)
        pipe.tube(a, b, 0.08, 18)
        pipe.tube(b, (b[0] + 0.14, b[1], z), 0.1, 18)  # the socket
        for share in (0.2, 0.8):
            bx = x + 3.0 * share
            block.box(bx - 0.05, bx + 0.05, y - 0.22, y + 0.22 + 3.0 * share * turn, -0.02, 0.11)

    def ridge(u, v):
        x, y = CHAMBERS[0] + 0.8 + (CHAMBERS[1] - CHAMBERS[0] - 1.6) * u, TRENCH + 0.5 + 1.15 * v
        lumps = 0.75 + 0.5 * noise.noise((x * 0.7, 2.0, 0.0)) + 0.35 * noise.noise((x * 3.1, y * 3.1, 5.0))
        return x, y, level(x, y) - 0.02 + 0.5 * math.sin(math.pi * v) * lumps

    sheet("Spoil beside the trench", m["soil"], 260, 14, ridge, "services", "paving")
    for batch in (rain, ring, bore, chamber, shaft, pipe, block):
        batch.build()


def build(m):
    ground(m)
    street(m)
    boundary(m)
    services(m)
