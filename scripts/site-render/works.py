"""The site at work: the crew, the excavator, what each trade has delivered, and the fences."""

import math

from mathutils import Vector

import machines
import people
from building import SLABS, storey
from kit import Batch, lamp, mx, place, ray_x
from plot import level, pit_depth, pit_steps


def at(vx, y):
    """The point on the ground at depth y that lines up with the drawing's vx: (x, y, z)."""
    x = ray_x(mx(vx), y)
    return x, y, level(x, y)


def in_pit(vx, y, step):
    """The same, on the floor of the pit after digging step 0, 1 or 2."""
    depth, slope = pit_steps()[step]
    return ray_x(mx(vx), y), y, pit_depth(mx(vx), y, depth, slope)


def up(vx, y, z):
    """The same, at height z: on a slab, a formwork deck or a scaffold lift."""
    return ray_x(mx(vx), y), y, z


def put(col, where, turn=0.0, scale=1.0, sink=0.03, **life):
    x, y, z = where
    place(col, x, y, z - sink, turn, scale, group="Works", **life)


def digging(m):
    reaching, loading = machines.excavator(m, 0.62), machines.excavator(m, 0.2, 0.35)
    put(reaching, in_pit(300, -3.0, 0), 0.12, born="dig1", dies="dig2")
    put(loading, in_pit(430, -4.6, 1), -0.1, born="dig2", dies="dig3")
    put(reaching, in_pit(720, -2.2, 2), math.pi - 0.2, born="dig3", dies="footings")
    spoil = [machines.heap(m, seed, "soil") for seed in (1, 2)]
    for i, (vx, y, scale, born) in enumerate((
        (905, 14.6, 1.5, "dig1"), (770, 15.4, 1.7, "dig2"), (1010, 15.8, 1.9, "dig2"),
        (640, 14.4, 1.4, "dig3"), (860, 17.6, 2.2, "dig3"),
    )):
        put(spoil[i % 2], at(vx, y), i * 1.3, scale, born=born, dies="backfill")


def footings(m):
    steel, timber = machines.rebar(m, 1), machines.planks(m, 1)
    put(steel, in_pit(330, -8.6, 2), 0.06, born="footings", dies="plinth")
    put(timber, in_pit(620, -9.2, 2), -0.12, born="footings", dies="backfill")
    put(machines.barrow(m), in_pit(745, -7.4, 2), 2.5, born="footings", dies="backfill")
    put(machines.heap(m, 3, "gravel"), in_pit(860, -7.6, 2), 0.4, 0.8, born="footings", dies="backfill")


def deliveries(m):
    """In front of the house while the frame, the walls and the fit-out go up."""
    steel, timber = machines.rebar(m, 2), machines.planks(m, 2)
    put(steel, at(262, -6.4), 0.04, born="form0", dies="brick0")
    put(timber, at(470, -7.0), -0.08, born="form0", dies="brick0")
    put(machines.heap(m, 4, "gravel"), at(925, -6.2), 0.9, 0.95, born="form0", dies="brick0")
    put(machines.heap(m, 5, "sand"), at(786, -6.9), 0.2, born="form0", dies="plaster0")
    put(machines.drum(m), at(712, -6.1), born="form0", dies="glazing")
    put(machines.mixer(m), at(625, -9.3), 0.05, born="form0", dies="plaster0")
    put(machines.barrow(m), at(745, -8.6), 0.5, born="form0", dies="glazing")
    stacks = [machines.bricks(m, seed) for seed in (1, 2)]
    for i, (vx, y, turn, dies) in enumerate((
        (322, -6.0, 0.1, "brick3"), (398, -7.4, -0.15, "brick2"), (472, -5.8, 0.05, "brick1"),
        (350, -8.8, 0.4, "plaster3"),
    )):
        put(stacks[i % 2], at(vx, y), turn, born="brick0", dies=dies)
    bags = machines.cement(m, 1)
    put(bags, at(492, -9.3), 0.1, born="brick0", dies="plaster0")
    put(bags, at(438, -6.9), 1.4, born="plaster3", dies="glazing")


def fences(m):
    """Barriers and cones along the open edge, and beside the pit while it is open."""
    barrier, cone = machines.barricade(m), machines.cone(m)
    for vx, y, turn in ((92, -11.2, 0.22), (186, -11.9, -0.05), (904, -11.8, 0.04), (1000, -11.0, -0.28)):
        put(barrier, at(vx, y), turn, born="backfill", dies="strike")
    for vx, y in ((252, -11.7), (846, -11.3), (708, -10.4)):
        put(cone, at(vx, y), vx, born="backfill", dies="strike")
    for vx, y, turn in ((330, 12.6, 0.03), (438, 12.9, -0.06), (560, 12.4, 0.1)):
        put(barrier, at(vx, y), turn, born="dig1", dies="backfill")


LIFT = 1.95  # from one scaffold deck to the next
LEFTWARDS, AWAY, TOWARDS = math.pi, math.pi / 2, -math.pi / 2  # which way somebody faces


def crew(m):
    """Who works where in each step. A look is a person: the same one is never in two places."""

    def at_work(look, pose, where, turn, born, dies, sink=0.0):
        put(people.worker(m, look, pose), where, turn, sink=sink, born=born, dies=dies)

    # The dig: one points the excavator on, one watches from the far side
    at_work(0, "point", at(84, -9.4), 0.25, "dig1", "stubs", 0.02)
    at_work(1, "stand", at(500, 12.7), TOWARDS + 0.5, "dig1", "footings", 0.02)
    # Down in the pit, in front of the footings
    at_work(1, "bend", in_pit(392, -8.1, 2), 0.2, "footings", "plinth", 0.02)
    at_work(2, "carry", in_pit(560, -7.6, 2), LEFTWARDS, "footings", "stubs", 0.02)
    at_work(3, "stand", in_pit(694, -6.9, 2), LEFTWARDS + 0.5, "footings", "plinth", 0.02)
    at_work(2, "bend", in_pit(268, -6.2, 2), 0.4, "stubs", "backfill", 0.02)
    at_work(0, "point", in_pit(520, -7.4, 2), 0.7, "stubs", "backfill", 0.02)
    at_work(1, "carry", in_pit(640, -8.6, 2), 0.1, "plinth", "backfill", 0.02)
    # The frame: steel fixers on each deck, then the pour
    at_work(0, "point", at(388, -6.6), 1.2, "backfill", "form2", 0.02)
    at_work(3, "stand", at(424, -6.2), LEFTWARDS - 0.6, "backfill", "form2", 0.02)
    for s in range(4):
        deck, top = storey(s)[2] + 0.1, SLABS[s + 1]
        shift = 90 * (s % 2)
        at_work(1, "bend", up(300 + shift, 0.75, deck), 0.3, f"form{s}", f"slab{s}")
        at_work(2, "carry", up(598 - shift, 0.9, deck), LEFTWARDS, f"form{s}", f"slab{s}")
        done = f"form{s + 1}" if s < 3 else "scaffold"
        at_work(2, "bend", up(470 - shift, 0.8, top), LEFTWARDS - 0.3, f"slab{s}", done)
        at_work(1, "stand", up(730 - shift, 0.7, top), LEFTWARDS + 0.4, f"slab{s}", done)
    # The walls go up storey by storey, the plaster comes down again
    for s in range(4):
        lift = 2 * s * LIFT + (0.08 if s else 0.0)
        shift = (0, 60, -45, 25)[s]
        born, dies = f"brick{s}", f"brick{s + 1}" if s < 3 else "plaster3"
        ground = 0.02 if s == 0 else 0.0
        where = [at(vx, -1.2) if s == 0 else up(vx, -1.2, lift) for vx in (318 + shift, 566 + shift)]
        at_work(0, "bend", where[0], 0.35, born, dies, ground)
        at_work(3, "carry", where[1], LEFTWARDS, born, dies, ground)
        born, dies = f"plaster{s}", f"plaster{s - 1}" if s else "glazing"
        where = [at(vx, -1.2) if s == 0 else up(vx, -1.2, lift) for vx in (414 - shift, 742 - shift)]
        at_work(1, "point", where[0], 0.9, born, dies, ground)
        at_work(2, "bend", where[1], 1.1, born, dies, ground)
    at_work(2, "bend", at(520, -5.7), 0.2, "brick1", "plaster3", 0.02)
    # Fitting out
    at_work(3, "stand", up(436, -1.2, 2 * LIFT + 0.08), AWAY - 0.5, "glazing", "strike")
    at_work(0, "bend", up(604, -1.2, 4 * LIFT + 0.08), 0.8, "glazing", "strike")
    at_work(1, "carry", at(268, -4.6), LEFTWARDS, "strike", "entrance", 0.02)
    at_work(2, "point", at(742, -5.4), 1.9, "strike", "entrance", 0.02)
    at_work(0, "carry", at(470, -4.4), 0.1, "entrance", "roof", 0.02)
    at_work(3, "bend", at(690, -2.6), LEFTWARDS - 0.6, "entrance", "roof", 0.02)
    at_work(0, "point", at(760, -5.2), 0.8, "sign", "dusk", 0.02)
    at_work(1, "stand", at(724, -5.0), 0.5, "sign", "dusk", 0.02)
    # Outside works in the evening
    at_work(1, "bend", at(420, -6.4), 0.5, "services", "paving", 0.02)
    at_work(2, "point", at(640, -6.3), LEFTWARDS - 0.5, "services", "boundary", 0.02)
    at_work(3, "carry", at(840, -6.6), 0.0, "boundary", "paving", 0.02)
    at_work(0, "stand", at(960, -4.9), LEFTWARDS + 0.3, "gate", "paving", 0.02)


def work_lights(m):
    """Two lamps on tripods: the drains and the boundary are built after sunset."""
    stand = Batch("Work light stands", m["black"], "services", "paving", group="Works", smooth=True)
    frame = Batch("Work light frames", m["yellow"], "services", "paving", group="Works")
    glass = Batch("Work light lamps", m["flood"], "services", "paving", group="Works")
    outline = ((-0.2, -0.15), (0.2, -0.15), (0.2, 0.15), (-0.2, 0.15))
    for vx, y, goal in ((116, -8.6, (-6.0, -3.6, 0.0)), (1004, -8.2, (6.5, -3.6, 0.0))):
        x, y, z = at(vx, y)
        head = Vector((x, y, z + 3.1))
        aim = (Vector(goal) - head).normalized()
        side = aim.cross(Vector((0, 0, 1))).normalized()
        up = side.cross(aim)
        for i in range(3):
            a = 0.5 + i * math.tau / 3
            stand.tube((x + 0.62 * math.cos(a), y + 0.62 * math.sin(a), z), (x, y, z + 1.25), 0.02, 10)
        stand.tube((x, y, z + 0.5), (x, y, z + 3.0), 0.028, 12)
        stand.tube(head - side * 0.52 - up * 0.12, head + side * 0.52 - up * 0.12, 0.022, 10)
        for shift in (-0.27, 0.27):
            middle = head + side * shift
            back, front, lens = (
                [middle + (side * a + up * b) * size + aim * depth for a, b in outline]
                for size, depth in ((0.7, -0.12), (1.0, 0.06), (0.94, 0.05))
            )
            frame.poly(back)
            for i in range(4):
                j = (i + 1) % 4
                frame.poly([back[j], back[i], front[i], front[j]])
            glass.poly(lens)
            lamp(f"work light {vx} {shift}", "SPOT", 900, (1.0, 0.86, 0.66), aim, born="services", dies="paving",
                 at=middle + aim * 0.12, shadow_soft_size=0.12, spot_size=math.radians(105), spot_blend=0.7)
    for batch in (stand, frame, glass):
        batch.build()


def build(m):
    crew(m)
    work_lights(m)
    digging(m)
    footings(m)
    deliveries(m)
    fences(m)
