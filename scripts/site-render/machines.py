"""What stands on the building site while the house goes up: excavator, mixer, stacks and heaps.

Every public function returns an unlinked collection (see kit.asset) that stands on z = 0 at its
origin. Sizes are in metres. Solids are bevelled when they are made and leave two hints for their
material: the face attribute `edge` is 1 on bevels, where paint chips off first, and every solid is
an island of its own, so a shader can give each panel, brick or bag a slightly different shade.
"""

import math
import random

import bmesh
import bpy
from mathutils import Matrix, Vector, noise

import kit
from materials import material

TAU = 2 * math.pi


# --- Outlines: closed or open lists of 2D points ---------------------------------------------------


def rounded(corners, steps=4):
    """A closed outline with rounded corners. A corner is (a, b) or (a, b, radius)."""
    out, count = [], len(corners)
    for i, corner in enumerate(corners):
        p = Vector(corner[:2])
        radius = corner[2] if len(corner) > 2 else 0.0
        if radius <= 0:
            out.append((p.x, p.y))
            continue
        before, after = Vector(corners[i - 1][:2]) - p, Vector(corners[(i + 1) % count][:2]) - p
        u, v = before.normalized(), after.normalized()
        half = u.angle(v) / 2
        if half > 1.55:  # a point on a straight edge, only there to match the count of another outline
            out += [tuple(p + v * radius * (2 * k / steps - 1)) for k in range(steps + 1)]
            continue
        cut = min(radius / math.tan(half), 0.48 * min(before.length, after.length))
        radius = cut * math.tan(half)
        centre = p + (u + v).normalized() * (radius / math.sin(half))
        start, end = p + u * cut - centre, p + v * cut - centre
        a = math.atan2(start.y, start.x)
        turn = math.remainder(math.atan2(end.y, end.x) - a, TAU)
        for k in range(steps + 1):
            t = a + turn * k / steps
            out.append((centre.x + radius * math.cos(t), centre.y + radius * math.sin(t)))
    return out


def mitres(outline):
    """For every point of a closed outline: the step that moves both of its edges out by one."""
    points = [Vector(p) for p in outline]
    count = len(points)
    area = sum(points[i - 1].x * p.y - p.x * points[i - 1].y for i, p in enumerate(points))
    side = 1 if area > 0 else -1
    steps = []
    for i, p in enumerate(points):
        a, b = (p - points[i - 1]).normalized(), (points[(i + 1) % count] - p).normalized()
        na, nb = Vector((a.y, -a.x)) * side, Vector((b.y, -b.x)) * side
        mid = (na + nb).normalized()
        steps.append(mid / max(0.4, mid.dot(na)))
    return steps


def inset(outline, d):
    return [(x - s.x * d, y - s.y * d) for (x, y), s in zip(outline, mitres(outline))]


def beside(line, distance):
    """An open line moved sideways, to its left."""
    points = [Vector(p) for p in line]
    out = []
    for i, p in enumerate(points):
        ahead = [points[k + 1] - points[k] for k in (i - 1, i) if 0 <= k < len(points) - 1]
        normals = [Vector((-d.y, d.x)).normalized() for d in ahead]
        mid = sum(normals, Vector((0, 0))).normalized()
        out.append(tuple(p + mid * (distance / max(0.4, mid.dot(normals[0])))))
    return out


def ribbon(line, thickness):
    """The outline of a bent plate: an open line given a thickness on its left side."""
    return [tuple(p) for p in line] + beside(line, thickness)[::-1]


def bent(points, reach, steps=5):
    """An open line (2D or 3D) with its corners rounded, starting `reach` before each corner."""
    p = [Vector(q) for q in points]
    out = [p[0]]
    for a, b, c in zip(p, p[1:], p[2:]):
        start = b + (a - b).normalized() * min(reach, 0.48 * (a - b).length)
        end = b + (c - b).normalized() * min(reach, 0.48 * (c - b).length)
        out += [start.lerp(b, k / steps).lerp(b.lerp(end, k / steps), k / steps) for k in range(steps + 1)]
    return [*out, p[-1]]


def strap(p, q, r, s=None, steps=8):
    """The outline of a link plate with round ends (radius r and s) at two pins."""
    s = r if s is None else s
    d = Vector(q) - Vector(p)
    along, lean = math.atan2(d.y, d.x), math.acos((r - s) / d.length)
    ends = ((q, s, along - lean, along + lean), (p, r, along + lean, along + TAU - lean))
    return [
        (c[0] + radius * math.cos(a + (b - a) * k / steps), c[1] + radius * math.sin(a + (b - a) * k / steps))
        for c, radius, a, b in ends
        for k in range(steps + 1)
    ]


def arch(a, b, c, d, steps=14):
    """A Bezier curve: leaves a towards b and arrives at d from c."""
    a, b, c, d = (Vector(p) for p in (a, b, c, d))
    ways = [k / steps for k in range(steps + 1)]
    return [a * (1 - t) ** 3 + b * 3 * t * (1 - t) ** 2 + c * 3 * t * t * (1 - t) + d * t**3 for t in ways]


def spline(points, steps=6):
    """A smooth line through all the points (2D or 3D)."""
    p = [Vector(q) for q in points]
    p = [p[0] * 2 - p[1], *p, p[-1] * 2 - p[-2]]
    out = []
    for i in range(1, len(p) - 2):
        a, b, c, d = p[i - 1 : i + 3]
        for k in range(steps):
            t = k / steps
            out.append((b * 2 + (c - a) * t + (a * 2 - b * 5 + c * 4 - d) * t * t + (b * 3 - a - c * 3 + d) * t**3) / 2)
    return [*out, p[-2]]


# --- Solids: small bmesh pieces --------------------------------------------------------------------


def loft(rings, caps=True, wrap=False):
    """Joins rings of points, all of the same length, into one skin."""
    bm = bmesh.new()
    loops = [[bm.verts.new(p) for p in ring] for ring in rings]
    pairs = list(zip(loops, loops[1:]))
    if wrap:
        pairs.append((loops[-1], loops[0]))
    for a, b in pairs:
        for i in range(len(a)):
            j = (i + 1) % len(a)
            bm.faces.new((a[i], a[j], b[j], b[i]))
    if caps and not wrap:
        bm.faces.new(loops[0])
        bm.faces.new(loops[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm


AXES = {
    "x": lambda a, b, along: (along, a, b),
    "y": lambda a, b, along: (a, along, b),
    "z": lambda a, b, along: (a, b, along),
}


def prism(outline, start, end, axis="y"):
    """An outline pushed along an axis: (x, z) along y, (y, z) along x, or (x, y) along z."""
    at = AXES[axis]
    return loft([[at(a, b, along) for a, b in outline] for along in (start, end)])


def crown(outline, profile):
    """A plan (x, y) raised through (height, inset) steps: castings, lids, tanks with soft edges."""
    steps = mitres(outline)
    return loft([[(x - s.x * d, y - s.y * d, z) for (x, y), s in zip(outline, steps)] for z, d in profile])


def frame(outer, inner, start, end, axis="y"):
    """A plate with an opening. Both outlines need the same number of points."""
    at = AXES[axis]
    rings = ((outer, start), (outer, end), (inner, end), (inner, start))
    return loft([[at(a, b, along) for a, b in ring] for ring, along in rings], wrap=True)


def cut(bm, point, normal):
    """Slices off whatever lies in front of a plane and closes the cut."""
    parts = [*bm.verts, *bm.edges, *bm.faces]
    made = bmesh.ops.bisect_plane(bm, geom=parts, dist=1e-5, plane_co=point, plane_no=normal, clear_outer=True)
    bmesh.ops.edgeloop_fill(bm, edges=[e for e in made["geom_cut"] if isinstance(e, bmesh.types.BMEdge)])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm


def lathe(profile, n=24, axis="y"):
    """A (radius, along) profile turned around an axis through the origin."""
    at = AXES[axis]
    turns = [TAU * i / n for i in range(n)]
    return loft([[at(r * math.cos(t), r * math.sin(t), along) for t in turns] for r, along in profile])


def sweep(path, radius, n=8):
    """A round bar along a path. `radius` is a number or a function of the way along (0 to 1)."""
    points = [Vector(p) for p in path]
    last = len(points) - 1
    side, rings = None, []
    for i, p in enumerate(points):
        d = (points[min(i + 1, last)] - points[max(i - 1, 0)]).normalized()
        side = d.orthogonal() if side is None else side - d * side.dot(d)
        side.normalize()
        up = d.cross(side)
        r = radius(i / last) if callable(radius) else radius
        rings.append([p + (side * math.cos(TAU * k / n) + up * math.sin(TAU * k / n)) * r for k in range(n)])
    return loft(rings)


def lump(rng, size, detail=1, rough=0.35):
    """An irregular clod or stone about `size` across."""
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=detail, radius=size / 2)
    seed = Vector((rng.uniform(-50, 50), rng.uniform(-50, 50), rng.uniform(-50, 50)))
    squash = Vector((rng.uniform(0.8, 1.2), rng.uniform(0.7, 1.1), rng.uniform(0.5, 0.85)))
    for v in bm.verts:
        push = 1 + rough * 2 * noise.noise(v.co * (1.6 / size) + seed)
        v.co = Vector((v.co.x * squash.x, v.co.y * squash.y, v.co.z * squash.z)) * push
    return bm


def chip(rng):
    """A crushed stone about 1 across: a crooked block with a corner or two knocked off. Very few faces."""
    a, b, c = 0.5, rng.uniform(0.32, 0.48), rng.uniform(0.22, 0.38)
    bm = loft([[(x * a, y * b, z * c) for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1))] for z in (-1, 1)])
    for v in bm.verts:
        v.co = Vector((v.co.x * rng.uniform(0.62, 1.05), v.co.y * rng.uniform(0.6, 1.1), v.co.z * rng.uniform(0.6, 1.1)))
    for _ in range(rng.choice((1, 2))):
        corner = Vector((rng.choice((-a, a)), rng.choice((-b, b)), rng.choice((-c, c))))
        cut(bm, corner * rng.uniform(0.42, 0.60), corner.normalized())
    return bm


def aim(p, q):
    """A frame at p whose z axis points at q."""
    d = Vector(q) - Vector(p)
    return Matrix.Translation(p) @ d.to_track_quat("Z", "Y").to_matrix().to_4x4()


MIRROR = Matrix.Scale(-1, 4, (0, 1, 0))


class Model:
    """Collects solids into one object of an asset. Materials are named; see `finish_of`."""

    def __init__(self, col, name, library, at=None):
        self.col, self.name, self.library = col, name, library
        self.at = at or Matrix()  # moves everything that is added
        self.verts, self.faces, self.slots, self.edges, self.used = [], [], [], [], []

    def add(self, bm, mat, bevel=0.0, steps=1, at=None, sharp=40, worn=False):
        """Takes over a bmesh. `worn` marks the whole solid as an edge (bare, polished by use)."""
        edge = bm.faces.layers.int.get("edge") or bm.faces.layers.int.new("edge")
        if bevel > 0:
            corners = [e for e in bm.edges if e.is_manifold and e.calc_face_angle(0) > math.radians(sharp)]
            made = bmesh.ops.bevel(
                bm, geom=corners, offset=bevel, offset_type="OFFSET", segments=steps, profile=0.5, affect="EDGES", clamp_overlap=True
            )
            for face in made["faces"]:
                face[edge] = 1
        matrix = self.at @ at if at else self.at
        bm.transform(matrix)
        flip = matrix.determinant() < 0
        if mat not in self.used:
            self.used.append(mat)
        slot, base = self.used.index(mat), len(self.verts)
        for i, v in enumerate(bm.verts):
            v.index = i
            self.verts.append(tuple(v.co))
        for face in bm.faces:
            corner = [base + v.index for v in face.verts]
            self.faces.append(corner[::-1] if flip else corner)
            self.slots.append(slot)
            self.edges.append(1.0 if worn or face[edge] else 0.0)
        bm.free()
        return self

    def stamp(self, bm, mat, places):
        """Copies of one solid at many places (matrices): stones, clods."""
        if mat not in self.used:
            self.used.append(mat)
        bm.verts.index_update()
        shape = [v.co.copy() for v in bm.verts]
        sides = [[v.index for v in face.verts] for face in bm.faces]
        bm.free()
        for at in places:
            base = len(self.verts)
            self.verts += [tuple(at @ co) for co in shape]
            self.faces += [[base + i for i in side] for side in sides]
            self.slots += [self.used.index(mat)] * len(sides)
            self.edges += [0.0] * len(sides)
        return self

    def box(self, x0, x1, y0, y1, z0, z1, mat, bevel=0.006, steps=1, at=None):
        return self.add(prism([(x0, z0), (x1, z0), (x1, z1), (x0, z1)], y0, y1), mat, bevel, steps, at)

    def prism(self, outline, start, end, mat, bevel=0.006, steps=1, axis="y", at=None):
        return self.add(prism(outline, start, end, axis), mat, bevel, steps, at)

    def tube(self, p, q, r, mat, n=12, r2=None, bevel=0.0):
        length = (Vector(q) - Vector(p)).length
        return self.add(lathe([(r, 0), (r if r2 is None else r2, length)], n, "z"), mat, bevel, 1, aim(p, q))

    def pipe(self, path, r, mat, n=8):
        return self.add(sweep(path, r, n), mat)

    def turned(self, profile, centre, mat, axis="y", n=24):
        return self.add(lathe(profile, n, axis), mat, at=Matrix.Translation(centre))

    def bolts(self, centre, axis, radius, count, size, mat, height=0.014, phase=0.0):
        """A ring of hexagon heads around an axis given as a direction."""
        base = aim(centre, Vector(centre) + Vector(axis))
        for i in range(count):
            t = phase + TAU * i / count
            spot = base @ Matrix.Translation((radius * math.cos(t), radius * math.sin(t), 0))
            self.add(lathe([(size, -0.002), (size, height)], 6, "z"), mat, at=spot)
        return self

    def sheet(self, line, y0, y1, mat):
        """A single skin over an open (x, z) line, for glass and cloth."""
        base = len(self.verts)
        if mat not in self.used:
            self.used.append(mat)
        for x, z in line:
            self.verts += [tuple(self.at @ Vector((x, y0, z))), tuple(self.at @ Vector((x, y1, z)))]
        for i in range(len(line) - 1):
            a = base + 2 * i
            self.faces.append([a, a + 2, a + 3, a + 1])
            self.slots.append(self.used.index(mat))
            self.edges.append(0.0)
        return self

    def pane(self, points, mat):
        """One flat polygon."""
        base = len(self.verts)
        if mat not in self.used:
            self.used.append(mat)
        self.verts += [tuple(self.at @ Vector(p)) for p in points]
        self.faces.append(list(range(base, base + len(points))))
        self.slots.append(self.used.index(mat))
        self.edges.append(0.0)
        return self

    def finish(self, matrix=None, sharp=50):
        """Makes the object. Smooth shading leans on the large faces, so flat panels stay flat."""
        mesh = bpy.data.meshes.new(kit.PREFIX + self.name)
        mesh.from_pydata(self.verts, [], self.faces)
        for name in self.used:
            mesh.materials.append(finish_of(self.library, name))
        mesh.polygons.foreach_set("material_index", self.slots)
        mesh.attributes.new("edge", "FLOAT", "FACE").data.foreach_set("value", self.edges)
        mesh.shade_smooth()
        mesh.set_sharp_from_angle(angle=math.radians(sharp))
        obj = bpy.data.objects.new(kit.PREFIX + self.name, mesh)
        normals = obj.modifiers.new("Normals", "WEIGHTED_NORMAL")
        normals.keep_sharp = True
        if matrix is not None:
            obj.matrix_world = matrix
        self.col.objects.link(obj)
        return obj


# --- Materials: all in object coordinates, so patterns stay on a part when it is moved -------------


def eased(n, value, low, high):
    """0 below `low`, 1 above `high`, smooth in between."""
    return n.add("ShaderNodeMapRange", {0: value, 1: low, 2: high}, interpolation_type="SMOOTHSTEP").outputs[0]


def lerp(n, fac, a, b):
    return n.add("ShaderNodeMix", {0: fac, 2: a, 3: b}).outputs[0]


def local(n):
    return n.add("ShaderNodeTexCoord").outputs["Object"]


def axis_of(n, vector, i):
    return n.add("ShaderNodeSeparateXYZ", {0: vector}).outputs[i]


def upward(n):
    """How far a surface faces the sky: 1 for level, 0 for upright, below 0 for undersides."""
    return axis_of(n, n.add("ShaderNodeNewGeometry").outputs["Normal"], 2)


def island(n):
    """A random number that is the same all over one solid."""
    return n.add("ShaderNodeNewGeometry").outputs["Random Per Island"]


def edge_hint(n):
    return n.add("ShaderNodeAttribute", attribute_name="edge").outputs[2]


def crevice(n, distance, inside=False):
    """1 in tight corners, 0 on open surfaces: where dust collects. `inside`: 1 along outer edges instead."""
    node = n.add("ShaderNodeAmbientOcclusion", {"Distance": distance}, samples=5, only_local=True, inside=inside)
    return n.math("SUBTRACT", 1.0, node.outputs["AO"], clamp=True)


def shade(mat, n, out, flat, colour, roughness, metallic=0.0, normal=None, specular=0.5, **more):
    inputs = {"Base Color": colour, "Roughness": roughness, "Metallic": metallic, "Specular IOR Level": specular, **more}
    if isinstance(colour, tuple):
        inputs["Base Color"] = (*colour, 1.0)
    if normal is not None:
        inputs["Normal"] = normal
    shader = n.add("ShaderNodeBsdfPrincipled", inputs)
    n.tree.links.new(shader.outputs[0], out.inputs["Surface"])
    mat.diffuse_color = (*flat, 1.0)
    return mat


DUST = (0.265, 0.180, 0.122)  # the soil of the plot, dry and thin
MUD = (0.105, 0.066, 0.043)
BARE = (0.070, 0.050, 0.040)  # steel under chipped paint, already rusting


def height_limit(n, z, ragged, low):
    """1 near the ground, fading out raggedly towards the height `low`."""
    return n.math("SUBTRACT", 1.0, eased(n, n.math("ADD", z, n.math("MULTIPLY", n.math("SUBTRACT", ragged, 0.5), low * 0.7)), low * 0.45, low))


def sweeping_band(n, p):
    """The dark lower paint of the bodywork: low at the front, rising to the split of the counterweight."""
    way = n.math("DIVIDE", n.math("SUBTRACT", 0.70, axis_of(n, p, 0)), 2.24, clamp=True)
    line = n.math("ADD", n.math("MULTIPLY", n.math("POWER", way, 1.6), 0.215), 1.133)
    above = n.math("SUBTRACT", axis_of(n, p, 2), line)
    pinstripe = n.math("MULTIPLY", n.math("GREATER_THAN", above, 0.026), n.math("LESS_THAN", above, 0.040))
    return n.math("MAXIMUM", n.math("LESS_THAN", above, 0.0), pinstripe)


def spilled(n, p, cloud):
    """Diesel that has run down the side of the fuel tank, below its filler."""
    x, z = axis_of(n, p, 0), axis_of(n, p, 2)
    way = n.math("MULTIPLY", n.math("SUBTRACT", 2.0, z), 0.10)  # the stain spreads on its way down
    off = n.math("DIVIDE", n.math("ABSOLUTE", n.math("SUBTRACT", x, 0.31)), n.math("ADD", way, 0.045))
    stain = n.math("MULTIPLY", eased(n, off, 1.0, 0.45), eased(n, axis_of(n, p, 1), -1.05, -1.15))
    drops = n.noise(n.add("ShaderNodeMapping", {"Vector": p, "Scale": (34.0, 34.0, 1.2)}).outputs[0], 1.0, 5.0, 0.6)
    return n.math("MULTIPLY", n.math("MULTIPLY", stain, eased(n, n.math("ADD", drops, cloud), 0.85, 1.15)), 0.75)


def painted(name, paint, dust=0.5, chips=0.5, low=0.0, rough=0.30, band=False):
    """Machine paint after some years on site. `low` is the height that mud and road dust reach."""
    mat, n, out = material(name)
    p, up = local(n), upward(n)
    broad, cloud = n.noise(p, 1.1, 4.0, 0.55), n.noise(p, 5.0, 8.0, 0.68)
    corner, rim = crevice(n, 0.09), crevice(n, 0.012, inside=True)

    # Paint: every panel aged a little differently, bleached on top
    dark, pale = tuple(c * 0.68 for c in paint), tuple(c * 0.86 + 0.03 for c in paint)
    colour = n.mix(eased(n, broad, 0.36, 0.62), dark, paint)
    colour = n.mix(n.math("MULTIPLY", island(n), 0.25), colour, dark)
    colour = n.mix(n.math("MULTIPLY", eased(n, up, 0.3, 1.0), 0.35), colour, pale)
    if band:
        colour = n.mix(sweeping_band(n, p), colour, (0.022, 0.022, 0.024))
        colour = n.mix(spilled(n, p, cloud), colour, (0.050, 0.030, 0.012))

    # Rain has washed dirt down the sides; grease and soot stay in the corners
    runs = n.noise(n.add("ShaderNodeMapping", {"Vector": p, "Scale": (13.0, 13.0, 0.9)}).outputs[0], 1.0, 6.0, 0.65)
    side = n.math("SUBTRACT", 1.0, eased(n, n.math("ABSOLUTE", up), 0.2, 0.7))
    washed = n.math("MULTIPLY", n.math("MULTIPLY", eased(n, runs, 0.47, 0.70), side), eased(n, cloud, 0.35, 0.65))
    colour = n.mix(n.math("MULTIPLY", washed, 0.70), colour, (0.085, 0.052, 0.030))
    colour = n.mix(n.math("MULTIPLY", eased(n, corner, 0.12, 0.6), 0.75), colour, (0.040, 0.028, 0.020))

    # Chips and scratches: along outer edges first, a few in the middle of a panel
    knocks = n.math("ADD", n.noise(p, 15.0, 9.0, 0.70), n.math("MULTIPLY", rim, 0.80 * chips))
    bare = eased(n, knocks, 0.645, 0.665)
    colour = n.mix(n.math("MULTIPLY", bare, 0.92), colour, n.ramp(cloud, (0.4, BARE), (0.62, (0.135, 0.066, 0.036))))

    # Dust lies on level surfaces, in corners and low down; splashes of mud below that
    film = n.math("ADD", n.math("MULTIPLY", eased(n, up, 0.4, 1.0), 0.75), n.math("MULTIPLY", eased(n, corner, 0.05, 0.5), 0.30))
    film = n.math("ADD", film, 0.06)
    splash = None
    if low > 0:
        z = axis_of(n, p, 2)
        reach = height_limit(n, z, broad, low)
        film = n.math("ADD", film, n.math("MULTIPLY", reach, 0.65))
        spots = n.math("ADD", n.noise(p, 12.0, 9.0, 0.7), n.math("MULTIPLY", n.math("SUBTRACT", low, z), 0.16))
        splash = n.math("MULTIPLY", eased(n, spots, 0.60, 0.66), reach)
    film = n.math("MULTIPLY", n.math("MULTIPLY", film, n.math("ADD", eased(n, cloud, 0.32, 0.68), 0.25)), dust, clamp=True)
    colour = n.mix(film, colour, DUST)
    matt = n.math("MAXIMUM", film, bare)
    relief = n.math("MULTIPLY", n.noise(p, 2.2, 2.0), 1.0)
    if splash is not None:
        colour = n.mix(n.math("MULTIPLY", splash, 0.8), colour, n.mix(cloud, MUD, DUST))
        matt = n.math("MAXIMUM", matt, splash)
        relief = n.math("ADD", relief, n.math("MULTIPLY", splash, 0.12))

    gloss = lerp(n, matt, lerp(n, eased(n, broad, 0.35, 0.7), rough + 0.14, rough), 0.92)
    # Large shallow dents keep the reflections from being ruler-straight
    return shade(mat, n, out, paint, colour, gloss, 0.0, n.bump(n.math("SUBTRACT", relief, n.math("MULTIPLY", bare, 0.03)), 0.5, 0.02), 0.5)


def undercoat(name):
    """The track frame: charcoal paint that has not been seen for years under dust, dried mud and grease."""
    mat, n, out = material(name)
    p, up = local(n), upward(n)
    broad, cloud = n.noise(p, 1.9, 5.0, 0.6), n.noise(p, 7.0, 9.0, 0.7)
    corner = crevice(n, 0.12)
    colour = n.mix(eased(n, cloud, 0.4, 0.62), (0.022, 0.020, 0.019), (0.050, 0.037, 0.030))
    film = n.math("ADD", n.math("MULTIPLY", eased(n, broad, 0.36, 0.66), 0.62), n.math("MULTIPLY", eased(n, up, 0.3, 1.0), 0.5))
    film = n.math("MULTIPLY", film, n.math("ADD", eased(n, cloud, 0.30, 0.66), 0.22), clamp=True)
    colour = n.mix(film, colour, n.mix(eased(n, cloud, 0.45, 0.7), MUD, DUST))
    # Caked mud on ledges and in corners, darker where it is still damp
    caked = n.math("ADD", n.noise(p, 9.0, 9.0, 0.72), n.math("ADD", n.math("MULTIPLY", corner, 0.24), n.math("MULTIPLY", eased(n, up, 0.4, 1.0), 0.10)))
    caked = eased(n, caked, 0.60, 0.67)
    colour = n.mix(n.math("MULTIPLY", caked, 0.9), colour, n.mix(eased(n, broad, 0.4, 0.6), (0.052, 0.034, 0.023), (0.165, 0.108, 0.072)))
    rough = lerp(n, n.math("MAXIMUM", film, caked), 0.5, 0.95)
    normal = n.bump(n.math("ADD", n.math("MULTIPLY", caked, 0.5), n.math("MULTIPLY", cloud, 0.4)), 0.7, 0.014)
    return shade(mat, n, out, (0.10, 0.07, 0.05), colour, rough, 0.0, normal, 0.4)


def track_steel(name):
    """Track shoes, rollers and chain: rusty steel packed with mud, polished where it meets the ground."""
    mat, n, out = material(name)
    p, own = local(n), island(n)
    grit, cake = n.noise(p, 17.0, 8.0, 0.72), n.noise(p, 3.6, 7.0, 0.65)
    colour = n.ramp(grit, (0.3, (0.022, 0.016, 0.013)), (0.7, (0.066, 0.043, 0.031)))
    mud = n.mix(eased(n, grit, 0.35, 0.7), (0.070, 0.045, 0.030), (0.20, 0.133, 0.089))
    packed = n.math("ADD", cake, n.math("ADD", n.math("MULTIPLY", crevice(n, 0.08), 0.22), n.math("MULTIPLY", own, 0.10)))
    packed = eased(n, packed, 0.50, 0.70)
    colour = n.mix(n.math("MULTIPLY", packed, 0.85), colour, mud)
    polish = n.math("MULTIPLY", edge_hint(n), eased(n, n.noise(p, 9.0, 5.0, 0.7), 0.42, 0.6))
    colour = n.mix(polish, colour, (0.36, 0.33, 0.30))
    rough = lerp(n, polish, 0.85, 0.42)
    normal = n.bump(n.math("ADD", grit, n.math("MULTIPLY", packed, 0.6)), 0.6, 0.012)
    return shade(mat, n, out, (0.07, 0.05, 0.036), colour, rough, polish, normal, 0.4)


def earth(name, dark=(0.056, 0.036, 0.024), light=(0.200, 0.132, 0.086), scale=7.0):
    mat, n, out = material(name)
    p = local(n)
    big, small = n.noise(p, 0.9, 6.0, 0.6), n.noise(p, scale, 10.0, 0.7)
    fac = n.math("ADD", n.math("MULTIPLY", big, 0.45), n.math("MULTIPLY", small, 0.55))
    colour = n.ramp(fac, (0.34, dark), (0.66, light))
    return shade(mat, n, out, light, colour, 0.95, 0.0, n.bump(small, 0.9, 0.03), 0.15)


def digging_steel(name):
    """The bucket: paint long gone, rubbed bright by the ground, with earth dried on."""
    mat, n, out = material(name)
    p = local(n)
    bent_way = n.add("ShaderNodeVectorMath", {0: p, 1: n.add("ShaderNodeTexNoise", {"Vector": p, "Scale": 1.6}).outputs[1]}, operation="ADD").outputs[0]
    turned = {"Vector": bent_way, "Rotation": (0, math.radians(28), 0), "Scale": (3.0, 30.0, 30.0)}
    scratch = n.noise(n.add("ShaderNodeMapping", turned).outputs[0], 1.6, 9.0, 0.78)
    patch, grit = n.noise(p, 2.8, 7.0, 0.62), n.noise(p, 16.0, 9.0, 0.72)
    base = n.ramp(n.mix(0.4, patch, grit), (0.36, (0.030, 0.022, 0.018)), (0.52, (0.066, 0.046, 0.035)), (0.68, (0.125, 0.070, 0.042)))
    rubbed = n.math("MULTIPLY", eased(n, scratch, 0.50, 0.72), eased(n, patch, 0.60, 0.40))
    rubbed = n.math("ADD", n.math("MULTIPLY", rubbed, 0.6), n.math("MULTIPLY", crevice(n, 0.03, inside=True), 0.7))
    rubbed = n.math("MAXIMUM", rubbed, n.math("MULTIPLY", edge_hint(n), 0.75), clamp=True)
    colour = n.mix(rubbed, base, (0.30, 0.275, 0.25))
    earthy = n.math("ADD", n.math("MULTIPLY", eased(n, upward(n), 0.1, 0.9), 0.35), n.math("MULTIPLY", crevice(n, 0.14), 0.55))
    earthy = eased(n, n.math("ADD", earthy, n.math("SUBTRACT", grit, 0.5)), 0.06, 0.30)
    colour = n.mix(n.math("MULTIPLY", earthy, 0.85), colour, n.mix(patch, MUD, DUST))
    rough = lerp(n, earthy, lerp(n, rubbed, 0.75, 0.36), 0.95)
    metallic = n.math("MULTIPLY", rubbed, n.math("SUBTRACT", 1.0, earthy))
    normal = n.bump(n.math("ADD", n.math("MULTIPLY", scratch, 0.25), n.math("ADD", grit, n.math("MULTIPLY", earthy, 0.4))), 0.45, 0.012)
    return shade(mat, n, out, (0.08, 0.06, 0.047), colour, rough, metallic, normal, 0.5)


def simple(name, colour, rough, metallic=0.0, dust=0.0, grain=0.15, specular=0.5):
    """An even material with a little dust: rubber, plastic, chrome, cloth."""
    mat, n, out = material(name)
    p = local(n)
    fine = n.noise(p, 28.0, 6.0, 0.7)
    low, high = (tuple(c * k for c in colour) for k in (1 - grain, 1 + grain))
    shown = n.ramp(fine, (0.3, low), (0.7, high))
    roughness = rough
    if dust:
        film = n.math("ADD", n.math("MULTIPLY", eased(n, upward(n), 0.0, 1.0), 0.8), 0.2)
        film = n.math("MULTIPLY", n.math("MULTIPLY", film, eased(n, n.noise(p, 6.0, 7.0, 0.7), 0.3, 0.7)), dust, clamp=True)
        shown = n.mix(film, shown, DUST)
        roughness = lerp(n, film, rough, 0.95)
        metallic = lerp(n, film, metallic, 0.0) if metallic else 0.0
    return shade(mat, n, out, colour, shown, roughness, metallic, None, specular)


def cab_glass(name, tint=(0.42, 0.47, 0.44)):
    """Tinted safety glass with a dusty film. Panes are single skins, so both sides must behave alike."""
    mat, n, out = material(name)
    geometry = n.add("ShaderNodeNewGeometry").outputs
    facing = n.add("ShaderNodeVectorMath", {0: geometry["Normal"], 1: geometry["Incoming"]}, operation="DOT_PRODUCT").outputs[1]
    grazing = n.math("SUBTRACT", 1.0, n.math("ABSOLUTE", facing), clamp=True)
    mirror = n.math("ADD", n.math("MULTIPLY", n.math("POWER", grazing, 5.0), 0.90), 0.07)
    clear = n.add("ShaderNodeBsdfTransparent", {"Color": (*tint, 1)}).outputs[0]
    shine = n.add("ShaderNodeBsdfGlossy", {"Color": (0.9, 0.95, 0.95, 1), "Roughness": 0.03}).outputs[0]
    pane = n.add("ShaderNodeMixShader", {0: mirror, 1: clear, 2: shine}).outputs[0]
    haze = n.math("MULTIPLY", eased(n, n.noise(local(n), 3.0, 8.0, 0.7), 0.35, 0.8), 0.09)
    film = n.add("ShaderNodeBsdfDiffuse", {"Color": (*DUST, 1)}).outputs[0]
    n.tree.links.new(n.add("ShaderNodeMixShader", {0: haze, 1: pane, 2: film}).outputs[0], out.inputs["Surface"])
    mat.diffuse_color = (0.05, 0.06, 0.06, 1)
    return mat


def label(name):
    """A small sticker: pale, with faint lines that stand for print."""
    mat, n, out = material(name)
    p = local(n)
    rows = n.math("LESS_THAN", n.math("FRACT", n.math("MULTIPLY", axis_of(n, p, 2), 62.0)), 0.42)
    words = eased(n, n.noise(n.add("ShaderNodeMapping", {"Vector": p, "Scale": (95.0, 1.0, 62.0)}).outputs[0], 1.0, 2.0), 0.40, 0.50)
    colour = n.mix(n.math("MULTIPLY", n.math("MULTIPLY", rows, words), 0.5), (0.42, 0.41, 0.37), (0.04, 0.04, 0.04))
    colour = n.mix(n.math("MULTIPLY", eased(n, n.noise(p, 8.0, 7.0, 0.7), 0.35, 0.65), 0.7), colour, DUST)
    return shade(mat, n, out, (0.4, 0.39, 0.35), colour, 0.55)


def burnt_brick(name):
    """Kiln-fired bricks: every one its own red, some overburnt, dusty on top."""
    mat, n, out = material(name)
    p, own = local(n), island(n)
    cloud, grit = n.noise(p, 9.0, 8.0, 0.68), n.noise(p, 60.0, 6.0, 0.7)
    colour = n.ramp(own, (0.0, (0.070, 0.032, 0.025)), (0.12, (0.150, 0.050, 0.031)), (0.45, (0.225, 0.077, 0.041)), (0.8, (0.280, 0.112, 0.060)), (1.0, (0.330, 0.170, 0.105)))
    colour = n.mix(0.55, colour, n.ramp(cloud, (0.32, (0.26, 0.26, 0.26)), (0.68, (0.74, 0.72, 0.70))), "OVERLAY")
    lime = n.math("MULTIPLY", eased(n, n.noise(p, 3.4, 8.0, 0.72), 0.50, 0.70), 0.50)
    colour = n.mix(lime, colour, (0.36, 0.285, 0.23))
    soot = n.math("MULTIPLY", eased(n, n.noise(p, 5.2, 9.0, 0.74, 0.6), 0.55, 0.68), 0.65)
    colour = n.mix(soot, colour, (0.060, 0.030, 0.023))
    colour = n.mix(n.math("MULTIPLY", eased(n, crevice(n, 0.05), 0.15, 0.7), 0.6), colour, (0.060, 0.030, 0.020))
    film = n.math("MULTIPLY", eased(n, upward(n), 0.4, 1.0), eased(n, cloud, 0.3, 0.7))
    colour = n.mix(n.math("MULTIPLY", film, 0.55), colour, DUST)
    normal = n.bump(n.math("ADD", n.math("MULTIPLY", cloud, 1.0), n.math("MULTIPLY", grit, 0.6)), 0.9, 0.008)
    return shade(mat, n, out, (0.33, 0.10, 0.045), colour, 0.92, 0.0, normal, 0.2)


def paper_sack(name):
    """Plain grey sacks, creased, powdered with cement and scuffed with earth."""
    mat, n, out = material(name)
    p, own = local(n), island(n)
    cloud, crease = n.noise(p, 4.0, 8.0, 0.66, 0.4), n.noise(p, 5.5, 2.0, 0.5, 1.4)
    colour = n.mix(own, (0.255, 0.240, 0.212), (0.375, 0.360, 0.325))
    colour = n.mix(n.math("MULTIPLY", eased(n, cloud, 0.38, 0.70), 0.60), colour, (0.43, 0.425, 0.41))
    dirt = n.math("MULTIPLY", eased(n, n.noise(p, 2.2, 9.0, 0.72), 0.46, 0.66), 0.62)
    colour = n.mix(dirt, colour, (0.195, 0.145, 0.102))
    colour = n.mix(n.math("MULTIPLY", eased(n, crevice(n, 0.10), 0.10, 0.65), 0.60), colour, (0.085, 0.070, 0.055))
    fold = n.math("SUBTRACT", 1.0, eased(n, n.math("ABSOLUTE", n.math("SUBTRACT", crease, 0.5)), 0.0, 0.055))
    fold = n.math("MULTIPLY", fold, eased(n, n.noise(p, 3.0, 3.0), 0.46, 0.60))
    height = n.math("ADD", n.math("MULTIPLY", fold, -0.35), n.math("MULTIPLY", n.noise(p, 7.0, 4.0), 1.7))
    return shade(mat, n, out, (0.33, 0.315, 0.28), colour, 0.72, 0.0, n.bump(height, 0.6, 0.014), 0.3)


def loose(name, damp, dry, grain, fresh=0.7):
    """Sand or earth in a heap: a pale dry crust, darker where it was cut open (the `edge` hint)."""
    mat, n, out = material(name)
    p = local(n)
    x, y, z = (axis_of(n, p, i) for i in range(3))
    broad, clump, fine = n.noise(p, 1.4, 7.0, 0.62), n.noise(p, grain * 0.3, 7.0, 0.72), n.noise(p, grain, 8.0, 0.75)
    # Grains sort themselves as they roll down, which leaves streaks running away from the top
    away = n.math("ARCTAN2", y, x)
    spoke = n.add("ShaderNodeCombineXYZ", {0: n.math("MULTIPLY", n.math("COSINE", away), 9.0), 1: n.math("MULTIPLY", n.math("SINE", away), 9.0), 2: n.math("MULTIPLY", z, 1.3)}).outputs[0]
    streak = n.noise(spoke, 1.0, 6.0, 0.68)
    crust = n.math("ADD", n.math("MULTIPLY", eased(n, broad, 0.36, 0.60), 0.6), n.math("MULTIPLY", eased(n, streak, 0.36, 0.62), 0.4))
    crust = n.math("MULTIPLY", crust, n.math("SUBTRACT", 1.0, n.math("MULTIPLY", edge_hint(n), fresh)))
    colour = n.mix(crust, damp, dry)
    speck = n.math("ADD", n.math("MULTIPLY", clump, 0.55), n.math("MULTIPLY", fine, 0.45))
    colour = n.mix(0.65, colour, n.ramp(speck, (0.36, (0.24, 0.24, 0.24)), (0.64, (0.76, 0.76, 0.76))), "OVERLAY")
    height = n.math("ADD", n.math("MULTIPLY", fine, 0.6), n.math("MULTIPLY", clump, 1.4))
    return shade(mat, n, out, dry, colour, 0.95, 0.0, n.bump(height, 0.9, 0.018), 0.2)


def crushed_stone(name, ground=False):
    """Crushed granite: loose stones (one shade each), or the packed `ground` between them."""
    mat, n, out = material(name)
    p = local(n)
    speck = n.noise(p, 90.0, 4.0, 0.7)
    if ground:
        bent_way = n.mix(0.10, p, n.add("ShaderNodeTexNoise", {"Vector": p, "Scale": 9.0}).outputs[1])
        cells = n.add("ShaderNodeTexVoronoi", {"Vector": bent_way, "Scale": 31.0, "Randomness": 1.0})
        own = axis_of(n, cells.outputs["Color"], 0)
    else:
        own = island(n)
    shades = ((0.0, (0.066, 0.067, 0.070)), (0.4, (0.130, 0.130, 0.131)), (0.8, (0.200, 0.197, 0.190)), (1.0, (0.29, 0.277, 0.258)))
    colour = n.ramp(own, *shades)
    colour = n.mix(0.45, colour, n.ramp(speck, (0.3, (0.3, 0.3, 0.3)), (0.7, (0.7, 0.7, 0.7))), "OVERLAY")
    powder = n.math("MULTIPLY", eased(n, n.noise(p, 1.7, 7.0, 0.65), 0.45, 0.68), 0.45)
    colour = n.mix(powder, colour, (0.24, 0.21, 0.175))
    if not ground:
        return shade(mat, n, out, (0.15, 0.15, 0.147), colour, 0.88, 0.0, n.bump(speck, 0.4, 0.004), 0.3)
    colour = n.mix(eased(n, cells.outputs["Distance"], 0.34, 0.66), colour, (0.030, 0.027, 0.024))
    # Every cell is a stone with a face of its own: tilt the normal by the random colour of the cell
    lean = n.add("ShaderNodeVectorMath", {0: cells.outputs["Color"], 1: (0.5, 0.5, 0.5)}, operation="SUBTRACT").outputs[0]
    lean = n.add("ShaderNodeVectorMath", {0: lean, 3: 1.5}, operation="SCALE").outputs[0]
    facing = n.add("ShaderNodeVectorMath", {0: n.add("ShaderNodeNewGeometry").outputs["Normal"], 1: lean}, operation="ADD").outputs[0]
    facing = n.add("ShaderNodeVectorMath", {0: facing}, operation="NORMALIZE").outputs[0]
    return shade(mat, n, out, (0.15, 0.15, 0.147), colour, 0.88, 0.0, facing, 0.3)


def reinforcing_steel(name):
    """Ribbed bars: mill-blue steel under a bloom of rust that differs from bar to bar."""
    mat, n, out = material(name)
    p, own = local(n), island(n)
    along = n.add("ShaderNodeMapping", {"Vector": p, "Scale": (1.4, 9.0, 9.0)}).outputs[0]
    bloom = n.math("ADD", n.noise(along, 1.5, 8.0, 0.68), n.math("MULTIPLY", n.math("SUBTRACT", own, 0.5), 0.42))
    rust = eased(n, bloom, 0.40, 0.66)
    colour = n.mix(rust, (0.040, 0.037, 0.037), n.mix(own, (0.046, 0.029, 0.022), (0.118, 0.063, 0.040)))
    colour = n.mix(n.math("MULTIPLY", eased(n, crevice(n, 0.05), 0.1, 0.7), 0.7), colour, (0.022, 0.014, 0.011))
    rib = n.add("ShaderNodeMapping", {"Vector": p, "Rotation": (0, 0, 0.6), "Scale": (1.0, 1.0, 1.0)}).outputs[0]
    ribs = n.add("ShaderNodeTexWave", {"Vector": rib, "Scale": 36.0}, wave_type="BANDS", bands_direction="X").outputs[1]
    rough, metal = lerp(n, rust, 0.55, 0.88), lerp(n, rust, 0.55, 0.0)
    return shade(mat, n, out, (0.11, 0.065, 0.045), colour, rough, metal, n.bump(ribs, 0.45, 0.002), 0.4)


def sawn_timber(name, dark, light, grey=0.35, cement=0.0):
    """Boards with the grain along x: each its own shade, silvered by weather, with old `cement` on them."""
    mat, n, out = material(name)
    p, own = local(n), island(n)
    other = n.math("FRACT", n.math("MULTIPLY", own, 7.31))  # a second random number per board
    shifted = {0: n.math("MULTIPLY", own, 37.0), 1: n.math("MULTIPLY", own, 11.0), 2: 0.0}
    shifted = n.add("ShaderNodeCombineXYZ", shifted).outputs[0]
    at = n.add("ShaderNodeVectorMath", {0: p, 1: shifted}, operation="ADD").outputs[0]
    fibres = n.add("ShaderNodeMapping", {"Vector": at, "Scale": (1.1, 24.0, 24.0)}).outputs[0]
    grain = n.noise(fibres, 1.5, 8.0, 0.66, 0.9)
    colour = n.mix(eased(n, grain, 0.30, 0.68), dark, light)
    colour = n.mix(n.math("MULTIPLY", own, 0.65), colour, tuple(c * 0.45 for c in dark))
    worn = n.math("MULTIPLY", n.math("ADD", eased(n, n.noise(at, 2.4, 7.0, 0.66), 0.40, 0.66), other), 0.7 * grey, clamp=True)
    colour = n.mix(worn, colour, n.mix(grain, (0.075, 0.068, 0.058), (0.235, 0.215, 0.185)))
    ends = n.math("ABSOLUTE", axis_of(n, n.add("ShaderNodeNewGeometry").outputs["Normal"], 0))
    colour = n.mix(n.math("MULTIPLY", eased(n, ends, 0.7, 0.95), 0.35), colour, (0.075, 0.045, 0.025))
    if cement:
        splash = n.math("ADD", n.noise(at, 5.0, 9.0, 0.72), n.math("MULTIPLY", n.math("SUBTRACT", other, 0.5), 0.12))
        colour = n.mix(n.math("MULTIPLY", eased(n, splash, 0.44, 0.60), 0.55 * cement), colour, (0.205, 0.198, 0.182))
        colour = n.mix(n.math("MULTIPLY", eased(n, splash, 0.58, 0.62), cement), colour, (0.300, 0.292, 0.272))
    colour = n.mix(n.math("MULTIPLY", eased(n, crevice(n, 0.05), 0.1, 0.7), 0.6), colour, (0.030, 0.019, 0.012))
    film = n.math("MULTIPLY", eased(n, upward(n), 0.5, 1.0), eased(n, n.noise(p, 5.0, 8.0, 0.7), 0.42, 0.7))
    colour = n.mix(n.math("MULTIPLY", film, 0.45), colour, DUST)
    return shade(mat, n, out, light, colour, 0.82, 0.0, n.bump(grain, 0.35, 0.006), 0.3)


def caked(name, paint, cover=0.5, dust=0.4, rough=0.45, rim=0.012, rust=0.3, low=0.30, toward=None):
    """Paint or plastic under splashes and runs of set cement, as on everything that carries mortar.

    `rim` is how far bare steel reaches in from the edges; leave it 0 for thin sheets and for plastic,
    which has no `rust` either. `low` is the height of the dirt splashed up from the ground. `toward`
    is (axis, from, to): the cement gets thicker that way.
    """
    mat, n, out = material(name)
    p, up = local(n), upward(n)
    cloud, broad = n.noise(p, 7.0, 9.0, 0.70), n.noise(p, 2.0, 5.0, 0.6)
    colour = n.mix(eased(n, broad, 0.35, 0.65), tuple(c * 0.72 for c in paint), tuple(c * 0.92 + 0.025 for c in paint))
    colour = n.mix(n.math("MULTIPLY", island(n), 0.25), colour, tuple(c * 0.6 for c in paint))
    colour = n.mix(n.math("MULTIPLY", eased(n, crevice(n, 0.07), 0.15, 0.7), 0.7), colour, (0.045, 0.036, 0.029))
    bare = 0.0
    if rust:
        knocks = n.math("ADD", n.noise(p, 13.0, 9.0, 0.72), rust * 0.16)
        if rim:
            knocks = n.math("ADD", knocks, n.math("MULTIPLY", crevice(n, rim, inside=True), 0.45))
        bare = eased(n, knocks, 0.64, 0.68)
        colour = n.mix(n.math("MULTIPLY", bare, 0.85), colour, n.mix(cloud, (0.050, 0.030, 0.022), (0.130, 0.068, 0.040)))
    else:  # plastic is only scuffed: fine pale scratches
        scratched = n.noise(n.add("ShaderNodeMapping", {"Vector": p, "Scale": (4.0, 4.0, 30.0)}).outputs[0], 2.0, 9.0, 0.75)
        colour = n.mix(n.math("MULTIPLY", eased(n, scratched, 0.56, 0.72), 0.30), colour, tuple(c * 0.5 + 0.20 for c in paint))

    # Cement: first a thin grey veil, then the crust itself
    runs = n.noise(n.add("ShaderNodeMapping", {"Vector": p, "Scale": (15.0, 15.0, 2.2)}).outputs[0], 1.0, 6.0, 0.65)
    splash = n.math("ADD", n.math("MULTIPLY", cloud, 0.62), n.math("ADD", n.math("MULTIPLY", runs, 0.38), n.math("MULTIPLY", up, 0.05)))
    if toward:
        way = eased(n, axis_of(n, p, toward[0]), toward[1], toward[2])
        splash = n.math("ADD", splash, n.math("MULTIPLY", n.math("SUBTRACT", way, 0.5), 0.16))
    edge = 0.66 - 0.26 * cover
    veil = n.math("MULTIPLY", eased(n, splash, edge - 0.09, edge + 0.02), 0.45)
    crust = n.math("MULTIPLY", eased(n, splash, edge, edge + 0.045), 0.92)
    colour = n.mix(veil, colour, (0.250, 0.242, 0.222))
    colour = n.mix(crust, colour, n.mix(cloud, (0.150, 0.145, 0.132), (0.385, 0.375, 0.350)))

    film = n.math("MULTIPLY", n.math("ADD", eased(n, up, 0.2, 1.0), 0.25), eased(n, broad, 0.35, 0.65))
    film = n.math("MULTIPLY", film, dust, clamp=True)
    colour = n.mix(film, colour, DUST)
    matt = n.math("MAXIMUM", n.math("MAXIMUM", n.math("MAXIMUM", crust, veil), film), bare)
    if low:  # rain splashes earth against whatever stands on the ground
        rise = n.math("DIVIDE", n.math("SUBTRACT", low, axis_of(n, p, 2)), low, clamp=True)
        drops = n.math("ADD", n.noise(p, 16.0, 9.0, 0.74), n.math("MULTIPLY", rise, 0.20))
        mud = n.math("MULTIPLY", eased(n, drops, 0.58, 0.70), n.math("MULTIPLY", eased(n, rise, 0.0, 0.35), 0.85))
        colour = n.mix(mud, colour, n.mix(cloud, MUD, DUST))
        matt = n.math("MAXIMUM", matt, mud)
    height = n.math("ADD", n.math("MULTIPLY", crust, 0.8), n.math("MULTIPLY", cloud, 0.35))
    return shade(mat, n, out, paint, colour, lerp(n, matt, rough, 0.92), 0.0, n.bump(height, 0.55, 0.010), 0.5)


def striped(name, width=0.20):
    """Red and white slanting stripes on boards, faded, chipped and splashed."""
    mat, n, out = material(name)
    p = local(n)
    along = n.math("ADD", axis_of(n, p, 0), axis_of(n, p, 2))
    red = n.math("LESS_THAN", n.math("FRACT", n.math("DIVIDE", along, 2 * width)), 0.5)
    broad, cloud = n.noise(p, 2.4, 6.0, 0.62), n.noise(p, 9.0, 9.0, 0.72)
    reds = n.mix(eased(n, broad, 0.38, 0.64), (0.135, 0.004, 0.004), (0.190, 0.014, 0.010))
    colour = n.mix(red, (0.46, 0.445, 0.40), reds)
    knocks = n.math("ADD", n.noise(p, 21.0, 9.0, 0.72), n.math("MULTIPLY", crevice(n, 0.014, inside=True), 0.30))
    bare = eased(n, knocks, 0.61, 0.64)
    colour = n.mix(n.math("MULTIPLY", bare, 0.85), colour, (0.095, 0.062, 0.042))
    runs = n.noise(n.add("ShaderNodeMapping", {"Vector": p, "Scale": (22.0, 22.0, 2.0)}).outputs[0], 1.0, 6.0, 0.65)
    grime = n.math("ADD", n.math("MULTIPLY", eased(n, cloud, 0.42, 0.68), 0.45), n.math("MULTIPLY", eased(n, runs, 0.45, 0.72), 0.45))
    colour = n.mix(grime, colour, (0.50, 0.40, 0.31), "MULTIPLY")
    colour = n.mix(n.math("MULTIPLY", eased(n, cloud, 0.50, 0.72), 0.30), colour, DUST)
    rough = lerp(n, n.math("MAXIMUM", grime, bare), 0.42, 0.9)
    return shade(mat, n, out, (0.45, 0.2, 0.17), colour, rough, 0.0, n.bump(bare, -0.3, 0.004), 0.4)


def still_water(name):
    """Water standing in the shade of a drum, a little cloudy."""
    mat, n, out = material(name)
    ripple = n.noise(local(n), 9.0, 2.0)
    return shade(mat, n, out, (0.03, 0.05, 0.055), (0.030, 0.045, 0.046), 0.03, 0.0, n.bump(ripple, 0.12, 0.010), 0.6)


YELLOW = (0.56, 0.262, 0.003)
CHARCOAL = (0.026, 0.026, 0.028)
RECIPES = {
    "site yellow": lambda name: painted(name, YELLOW, dust=0.62, chips=0.72, low=1.45, band=True),
    "site yellow arm": lambda name: painted(name, YELLOW, dust=0.58, chips=0.92),
    "site charcoal": lambda name: painted(name, CHARCOAL, dust=0.60, chips=0.60, low=1.30, rough=0.38),
    "site cab": lambda name: painted(name, CHARCOAL, dust=0.45, chips=0.30, low=1.45),
    "site dark": undercoat,
    "site trim": lambda name: simple(name, (0.016, 0.016, 0.017), 0.5, dust=0.35),
    "site hose": lambda name: simple(name, (0.014, 0.014, 0.015), 0.48, dust=0.4),
    "site chrome": lambda name: simple(name, (0.74, 0.74, 0.74), 0.13, 1.0, dust=0.12, grain=0.05),
    "site grease": lambda name: simple(name, (0.012, 0.010, 0.009), 0.42, dust=0.25, grain=0.4),
    "site bolt": lambda name: simple(name, (0.085, 0.072, 0.062), 0.5, 0.6, dust=0.45),
    "site rust": lambda name: simple(name, (0.088, 0.047, 0.030), 0.85, 0.0, dust=0.25, grain=0.55),
    "site track": track_steel,
    "site bucket": digging_steel,
    "site earth": earth,
    "site glass": cab_glass,
    "site lens": lambda name: simple(name, (0.62, 0.64, 0.64), 0.12, 0.4, dust=0.3),
    "site red": lambda name: simple(name, (0.42, 0.018, 0.012), 0.35, dust=0.3),
    "site orange": lambda name: simple(name, (0.50, 0.095, 0.006), 0.22, dust=0.25),
    "site label": label,
    "site brick": burnt_brick,
    "site sack": paper_sack,
    "site sand": lambda name: loose(name, (0.125, 0.088, 0.056), (0.300, 0.236, 0.165), 48.0),
    "site soil": lambda name: loose(name, (0.060, 0.038, 0.025), (0.215, 0.143, 0.094), 26.0, 0.5),
    "site gravel": lambda name: crushed_stone(name, ground=True),
    "site stone": crushed_stone,
    "site bar": reinforcing_steel,
    "site plank": lambda name: sawn_timber(name, (0.080, 0.050, 0.030), (0.215, 0.148, 0.090), 0.55, 0.60),
    "site pallet": lambda name: sawn_timber(name, (0.075, 0.050, 0.032), (0.185, 0.132, 0.088), 0.75, 0.30),
    "site ply": lambda name: sawn_timber(name, (0.070, 0.040, 0.025), (0.165, 0.100, 0.060), 0.55, 0.45),
    "site film": lambda name: sawn_timber(name, (0.034, 0.018, 0.013), (0.062, 0.032, 0.021), 0.30, 0.95),
    "site handle": lambda name: sawn_timber(name, (0.115, 0.066, 0.034), (0.260, 0.172, 0.100), 0.3),
    "site blue": lambda name: caked(name, (0.010, 0.060, 0.225), cover=0.26, dust=0.55, rough=0.36, rim=0, rust=0),
    "site water": still_water,
    "site cone": lambda name: caked(name, (0.56, 0.075, 0.008), cover=0.10, dust=0.60, rough=0.5, rim=0, rust=0),
    "site band": lambda name: caked(name, (0.66, 0.66, 0.64), cover=0.05, dust=0.20, rough=0.35, rim=0, rust=0, low=0),
    "site stripes": striped,
    "site frame": lambda name: caked(name, (0.045, 0.110, 0.190), cover=0.30, dust=0.5, rim=0.004),
    "site tub": lambda name: caked(name, (0.060, 0.058, 0.056), cover=0.52, dust=0.35, rough=0.5, rim=0, rust=0.45),
    "site green": lambda name: caked(name, (0.018, 0.058, 0.046), cover=0.30, dust=0.50, rim=0.004, low=0.45),
    "site bowl": lambda name: caked(name, (0.34, 0.165, 0.012), cover=0.56, dust=0.25, rust=0.35, low=0, toward=(0, -0.75, 0.45)),
    "site skip": lambda name: caked(name, (0.018, 0.058, 0.046), cover=0.54, dust=0.45, rim=0.004, rust=0.5, low=0.35),
    "site mortar": lambda name: caked(name, (0.23, 0.225, 0.21), cover=0.75, dust=0.3, rough=0.9, rim=0, rust=0, low=0),
    "site rubber": lambda name: simple(name, (0.020, 0.020, 0.020), 0.75, dust=0.75, grain=0.3),
    "site void": lambda name: simple(name, (0.004, 0.004, 0.004), 0.9),
    "site seat": lambda name: simple(name, (0.045, 0.045, 0.048), 0.9, dust=0.15, grain=0.3),
}


def finish_of(library, name):
    """A material by name. Those of this module are made on first use and kept in the library."""
    if name not in library:
        library[name] = RECIPES[name](name)
    return library[name]


# --- Excavator: tracks -----------------------------------------------------------------------------

GAUGE = 1.0  # from the middle of the machine to the middle of a track
SPROCKET = (-1.42, 0.50, 0.345)  # x, z, radius of the circle the chain pins run on
IDLER = (1.46, 0.46, 0.325)
PINS = 0.076  # height of the chain pins on the bottom run; the treads sink 1.5 cm into the ground
PITCH = 0.172

# One track shoe seen from the side: (along, outward), with three grousers
SHOE = [(-0.088, 0.045), (0.088, 0.045), (0.088, 0.056)]
for _t in (0.062, 0.0, -0.062):
    SHOE += [(_t + 0.013, 0.058), (_t + 0.006, 0.090), (_t - 0.006, 0.090), (_t - 0.013, 0.058)]
SHOE += [(-0.088, 0.056)]
LINK = rounded([(-0.105, -0.045, 0.03), (0.105, -0.045, 0.03), (0.105, 0.045, 0.02), (-0.105, 0.045, 0.02)], 2)


def on_circle(circle, degrees):
    x, z, r = circle
    t = math.radians(degrees)
    return Vector((x + r * math.cos(t), z + r * math.sin(t)))


def touching(circle, point, leaving):
    """The angle where a straight run to or from `point` touches a wheel that is passed anticlockwise."""
    x, z, r = circle
    d = Vector(point) - Vector((x, z))
    lean = math.atan2(math.sqrt(d.length_squared - r * r), r)
    return math.degrees(math.atan2(d.y, d.x) + (-lean if leaving else lean))


def chain_line():
    """The closed (x, z) line through the chain pins, anticlockwise as seen from the right."""
    rear, front = (-0.98, PINS), (1.12, PINS)
    line = [Vector(rear), Vector(front)]
    a = touching(IDLER, front, False)
    line += [on_circle(IDLER, a + (90 - a) * i / 12) for i in range(13)]
    held = [(IDLER[0], IDLER[1] + IDLER[2]), (0.55, 0.800), (-0.45, 0.812), (SPROCKET[0], SPROCKET[1] + SPROCKET[2])]
    for (x0, z0), (x1, z1) in zip(held, held[1:]):  # the top run sags between the carrier rollers
        for i in range(1, 9):
            t = i / 8
            line.append(Vector((x0 + (x1 - x0) * t, z0 + (z1 - z0) * t - 0.075 * t * (1 - t))))
    b = touching(SPROCKET, rear, True) % 360
    line += [on_circle(SPROCKET, 90 + (b - 90) * i / 12) for i in range(1, 13)]
    return line


def evenly(line, count, shift=0.0):
    """`count` points at equal distances along a closed line."""
    closed = [*line, line[0]]
    lengths = [(b - a).length for a, b in zip(closed, closed[1:])]
    total, out = sum(lengths), []
    for i in range(count):
        s = (total * (i + shift) / count) % total
        for k, length in enumerate(lengths):
            if s <= length:
                out.append(closed[k].lerp(closed[k + 1], s / length))
                break
            s -= length
    return out


def chain(model, rng):
    """Shoes, links and pins of one track, each at its own place on the line."""
    line = chain_line()
    count = round(sum((b - a).length for a, b in zip(line, [*line[1:], line[0]])) / PITCH)
    pins = evenly(line, count, 0.3)
    for a, b in zip(pins, [*pins[1:], pins[0]]):
        d = (b - a).normalized()
        mid = (a + b) / 2
        tilt = rng.uniform(-0.008, 0.008)
        at = Matrix(((-d.x, 0, d.y, mid.x), (0, 1, 0, rng.uniform(-0.003, 0.003)), (-d.y, 0, -d.x, mid.y), (0, 0, 0, 1)))
        at = at @ Matrix.Rotation(tilt, 4, "Y")
        shoe = prism(SHOE, -0.25, 0.25)
        marks = shoe.faces.layers.int.new("edge")
        for face in shoe.faces:  # the tips of the grousers are polished by the ground
            face[marks] = 1 if face.calc_center_median().z > 0.0895 else 0
        model.add(shoe, "site track", at=at)
        for y in (-0.075, 0.075):
            model.prism(LINK, y - 0.015, y + 0.015, "site track", 0, at=at)
        model.add(lathe([(0.02, -0.11), (0.02, 0.11)], 8), "site track", at=at @ Matrix.Translation((PITCH / 2, 0, 0)))
        for t in (-0.031, 0.031):
            for y in (-0.055, -0.095, 0.055, 0.095):
                model.add(lathe([(0.012, 0.05), (0.012, 0.070)], 6, "z"), "site track", at=at @ Matrix.Translation((t, y, 0)))


def wheels(model):
    """Sprocket with its drive motor, idler, bottom and carrier rollers. y is outward."""
    x, z, r = SPROCKET
    teeth = []
    for i in range(25):
        a = TAU * i / 25
        step = TAU / 25
        for t, radius in ((-0.34, r - 0.038), (-0.14, r + 0.016), (0.14, r + 0.016), (0.34, r - 0.038)):
            teeth.append((x + radius * math.cos(a + t * step), z + radius * math.sin(a + t * step)))
    model.prism(teeth, -0.03, 0.03, "site track", 0.005)
    hub = [(0.30, -0.12), (0.30, 0.045), (0.292, 0.052), (0.25, 0.055), (0.245, 0.15), (0.225, 0.175), (0.15, 0.185), (0.14, 0.20), (0.04, 0.205)]
    model.turned(hub, (x, 0, z), "site dark", n=36)
    model.bolts((x, 0.05, z), (0, 1, 0), 0.272, 16, 0.014, "site bolt")
    model.bolts((x, 0.18, z), (0, 1, 0), 0.19, 10, 0.013, "site bolt")
    x, z, r = IDLER
    tread = r - 0.045
    rim = [(0.10, -0.075), (tread - 0.05, -0.06), (tread - 0.035, -0.10), (tread, -0.095), (tread, -0.045), (tread + 0.022, -0.035)]
    rim += [(radius, -along) for radius, along in reversed(rim)]
    model.turned(rim, (x, 0, z), "site track", n=36)
    model.turned([(0.09, -0.15), (0.09, 0.13), (0.07, 0.152), (0.05, 0.158)], (x, 0, z), "site dark")
    roller = [(0.05, -0.155), (0.055, -0.125), (0.106, -0.12), (0.106, -0.098), (0.086, -0.092), (0.086, -0.046), (0.076, -0.04)]
    roller += [(radius, -along) for radius, along in reversed(roller)]
    for i in range(7):
        at = (-0.93 + 0.325 * i, 0, PINS + 0.045 + 0.086)
        model.turned(roller, at, "site track", n=20)
        collar = [(-0.075, 0.03), (-0.06, 0.085), (0.06, 0.085), (0.075, 0.03)]
        model.prism([*collar, *round_end((0, 0), 0.052, 0, -180, 6)], 0.128, 0.150, "site dark", 0.005, at=Matrix.Translation(at))
        model.turned([(0.036, 0.15), (0.036, 0.166), (0.026, 0.172)], at, "site bolt", n=14)
    for x, z in ((0.55, 0.682), (-0.45, 0.694)):
        model.turned([(0.03, -0.12), (0.072, -0.11), (0.072, 0.11), (0.05, 0.125), (0.03, 0.128)], (x, 0, z), "site track", n=18)
        model.box(x - 0.05, x + 0.05, -0.13, -0.02, 0.55, z - 0.05, "site dark", 0.008)


def track_frame(model):
    """The beam between the wheels. y is outward."""
    section = [(-0.14, 0.275), (0.135, 0.275), (0.135, 0.55), (0.07, 0.625), (-0.09, 0.625), (-0.14, 0.60)]
    model.prism(section, -1.02, 1.06, "site dark", 0.012, axis="x")
    for y0, y1 in ((-0.150, -0.112), (0.112, 0.150)):  # the fork that carries the idler
        fork = rounded([(0.98, 0.33, 0.03), (1.30, 0.375, 0.05), (1.60, 0.40, 0.04), (1.60, 0.52, 0.04), (1.25, 0.545, 0.05), (0.98, 0.56, 0.02)])
        model.prism(fork, y0, y1, "site dark", 0.008)
    motor = rounded([(-1.62, 0.34, 0.08), (-0.96, 0.29, 0.03), (-0.96, 0.62, 0.03), (-1.30, 0.70, 0.1), (-1.62, 0.66, 0.1)])
    model.prism(motor, -0.16, -0.125, "site dark", 0.008)
    # Service cover over the recoil spring, a drain opening, ribs and towing eyes
    model.prism(rounded([(0.36, 0.33, 0.03), (0.86, 0.33, 0.03), (0.86, 0.50, 0.03), (0.36, 0.50, 0.03)]), 0.13, 0.147, "site dark", 0.004)
    for x in (0.39, 0.61, 0.83):
        for z in (0.355, 0.475):
            model.bolts((x, 0.145, z), (0, 1, 0), 0.0, 1, 0.013, "site bolt")
    model.prism(rounded([(-0.18, 0.36, 0.05), (0.14, 0.36, 0.05), (0.14, 0.47, 0.05), (-0.18, 0.47, 0.05)]), 0.13, 0.1365, "site trim", 0)
    for x in (-0.86, -0.36, 0.24, 0.94):
        model.prism([(x - 0.012, 0.29), (x + 0.012, 0.29), (x + 0.012, 0.56), (x - 0.012, 0.54)], 0.13, 0.152, "site dark", 0.003)
    model.prism(rounded([(-0.62, 0.15, 0.03), (0.02, 0.15, 0.03), (0.05, 0.29, 0.01), (-0.65, 0.29, 0.01)]), 0.142, 0.160, "site dark", 0.005)


def undercarriage(model, rng):
    for side in (-1, 1):
        model.at = Matrix.Translation((0, side * GAUGE, 0)) @ (MIRROR if side < 0 else Matrix())
        chain(model, rng)
        wheels(model)
        track_frame(model)
        for _ in range(46):  # clods riding on the frame and wedged between the shoes
            x, y = rng.uniform(-1.0, 1.1), rng.uniform(-0.12, 0.13)
            size = rng.uniform(0.025, 0.085)
            spot = Matrix.Translation((x, y, 0.625 - max(0, y - 0.05) * 0.9 + size * 0.12))
            model.add(lump(rng, size), "site earth", at=spot @ Matrix.Rotation(rng.uniform(0, 6), 4, "Z"))
        for _ in range(60):  # earth pushed up along both sides of the track
            size = 0.02 + 0.09 * rng.random() ** 2.5
            y = rng.choice((-1, 1)) * (0.262 + size * 0.35 + rng.random() ** 2 * 0.10)
            spot = Matrix.Translation((rng.uniform(-1.25, 1.35), y, -size * 0.12))
            model.add(lump(rng, size), "site earth", at=spot @ Matrix.Rotation(rng.uniform(0, 6), 4, "Z"))
    model.at = Matrix()
    model.turned([(0.62, 0.40), (0.68, 0.46), (0.68, 0.78), (0.64, 0.82)], (0, 0, 0), "site dark", "z", 32)
    for x in (-1, 1):  # the four legs of the centre frame
        for y in (-1, 1):
            inner = [(x * 0.20, y * 0.45, 0.44), (x * 0.62, y * 0.30, 0.44), (x * 0.62, y * 0.30, 0.78), (x * 0.20, y * 0.45, 0.78)]
            outer = [(x * 0.42, y * 0.88, 0.32), (x * 0.86, y * 0.88, 0.32), (x * 0.86, y * 0.88, 0.60), (x * 0.42, y * 0.88, 0.60)]
            model.add(loft([inner, outer]), "site dark", 0.015)
    model.turned([(0.66, 0.80), (0.66, 0.865), (0.60, 0.87), (0.60, 0.90), (0.64, 0.905), (0.64, 0.975)], (0, 0, 0), "site track", "z", 48)
    model.bolts((0, 0, 0.865), (0, 0, 1), 0.63, 32, 0.014, "site bolt")


# --- Excavator: upper structure --------------------------------------------------------------------

BOOM_Y = -0.10  # the boom stands beside the cab, a little right of the middle
CAB = (0.235, 1.215)  # right and left wall of the cab
FOOT = Vector((0.28, 1.72))  # boom foot pin (x, z)


def flank(top, inner=-0.42):
    """Cross-section (y, z) of the right-hand bodywork: a slight bulge, a pressed groove, a rolled top edge."""
    side = [(-1.212, 1.105), (-1.234, 1.22), (-1.241, 1.40), (-1.241, 1.60), (-1.236, 1.765), (-1.225, 1.775), (-1.225, 1.788)]
    roll = [(-1.231, 1.798), (-1.222, top - 0.10), (-1.195, top - 0.035), (-1.15, top - 0.006), (-1.10, top)]
    return [(inner, 1.105), *side, *roll, (inner, top)]


def louvres(model, x0, x1, z0, z1, y, count):
    """A ventilation panel in a wall that faces -y: frame, dark opening, tilted slats."""
    outer = rounded([(x0, z0, 0.03), (x1, z0, 0.03), (x1, z1, 0.03), (x0, z1, 0.03)])
    inner = inset(outer, 0.018)
    model.add(frame(outer, inner, y - 0.010, y + 0.02), "site trim", 0.003)
    model.pane([(x, y + 0.003, z) for x, z in inner], "site void")
    for i in range(count):
        z = z0 + 0.025 + (z1 - z0 - 0.05) * (i + 0.5) / count
        slat = [(y - 0.010, z - 0.012), (y - 0.006, z - 0.014), (y + 0.004, z + 0.010), (y + 0.001, z + 0.012)]
        model.prism(slat, x0 + 0.015, x1 - 0.015, "site trim", 0, axis="x")


def plate(model, x, z, wide, high, y, mat, depth=0.012, r=0.02):
    """A small rounded fitting on a wall that faces -y: latches, gauges, covers."""
    a, b = wide / 2, high / 2
    corners = [(x - a, z - b, r), (x + a, z - b, r), (x + a, z + b, r), (x - a, z + b, r)]
    model.prism(rounded(corners, 3), y - depth, y + 0.02, mat, min(0.004, depth / 2))


def deck(model):
    """The revolving frame: a plate with a rounded beam along each side and brackets for the boom."""
    plan = [(-1.50, -1.10), (1.34, -1.10, 0.06), (1.34, -0.46), (1.30, 0.16), (1.42, 0.16), (1.42, 1.10, 0.06), (-1.50, 1.10)]
    model.prism(rounded(plan), 0.985, 1.095, "site charcoal", 0.008, axis="z")
    beam = [(-1.05, 0.972), (-1.17, 0.975), (-1.225, 0.995), (-1.246, 1.035), (-1.225, 1.078), (-1.17, 1.098), (-1.05, 1.10)]
    model.prism(beam, -1.52, 1.36, "site charcoal", 0.012, axis="x")
    model.prism([(-y, z) for y, z in beam], -1.52, 1.44, "site charcoal", 0.012, axis="x")
    cheek = rounded([(-0.55, 1.08), (1.28, 1.08, 0.05), (1.30, 1.22, 0.06), (0.98, 1.34, 0.2), (0.46, 1.83, 0.12), (0.16, 1.88, 0.12), (-0.55, 1.35)])
    for y in (-0.29, 0.25):
        model.prism(cheek, BOOM_Y + y, BOOM_Y + y + 0.04, "site charcoal", 0.006)
    model.tube((FOOT.x, BOOM_Y - 0.33, FOOT.y), (FOOT.x, BOOM_Y + 0.31, FOOT.y), 0.05, "site bolt", 16)


def counterweight(model):
    """The casting that closes the tail: dark below, yellow above, with lifting eyes and rear lamps."""
    tail = [(-math.sqrt(2.2**2 - y * y), y) for y in (-0.92, -0.70, -0.46, -0.23, 0.0, 0.23, 0.46, 0.70, 0.92)]
    plan = rounded([(-1.30, -1.24), (-1.80, -1.24, 0.17), *tail, (-1.80, 1.24, 0.17), (-1.30, 1.24)], 6)
    lower = [(0.955, 0.10), (0.962, 0.055), (0.985, 0.022), (1.02, 0.006), (1.10, 0.0), (1.336, -0.004), (1.341, 0.003)]
    upper = [(1.352, 0.003), (1.357, -0.004), (1.58, -0.006), (1.78, 0.0), (1.85, 0.010), (1.895, 0.032), (1.922, 0.066), (1.934, 0.115)]
    for profile, mat in ((lower, "site charcoal"), (upper, "site yellow")):
        model.add(cut(crown(plan, profile), (-1.545, 0, 0), (1, 0, 0)), mat, 0.006)
    for y in (-0.52, 0.52):
        eye = rounded([(-1.96, 1.90), (-1.74, 1.90), (-1.80, 2.0, 0.05), (-1.90, 2.0, 0.05)])
        model.prism(eye, y - 0.02, y + 0.02, "site yellow", 0.004)
    for y in (-1.0, 1.0):
        spin = Matrix.Translation((-math.sqrt(2.2**2 - y * y) + 0.01, y, 1.22)) @ Matrix.Rotation(-math.asin(y / 2.2), 4, "Z")
        model.box(-0.03, 0.03, -0.09, 0.09, -0.04, 0.04, "site trim", 0.008, at=spin)
        model.box(-0.036, 0.0, -0.075, 0.0, -0.028, 0.028, "site red", 0.004, at=spin)
        model.box(-0.036, 0.0, 0.008, 0.075, -0.028, 0.028, "site orange", 0.004, at=spin)


def hood(model):
    """Engine cover, its intake grilles, exhaust pipe and air cleaner."""
    plan = rounded([(-1.525, -0.98, 0.06), (-0.70, -0.98, 0.06), (-0.70, 1.14, 0.06), (-1.525, 1.14, 0.06)], 4)
    model.add(crown(plan, [(1.86, 0.0), (2.06, 0.0), (2.10, 0.006), (2.128, 0.020), (2.144, 0.040), (2.150, 0.058)]), "site yellow")
    model.box(-1.125, -1.115, -0.86, 1.02, 2.148, 2.1515, "site void", 0)  # the joint between the two lids
    for i in range(12):
        x = -1.44 + 0.022 * i
        model.box(x, x + 0.010, -0.80, -0.30, 2.148, 2.158, "site trim", 0)
    model.prism(rounded([(-1.06, 0.10, 0.03), (-0.78, 0.10, 0.03), (-0.78, 0.90, 0.03), (-1.06, 0.90, 0.03)]), 2.145, 2.172, "site trim", 0.006, axis="z")
    for x in (-1.36, -1.22, -1.08, -0.94):
        plate(model, x, 2.00, 0.10, 0.035, -0.981, "site void", 0.0015, 0.012)
    x, y = -0.92, -0.50
    stack = bent([(x, y, 2.10), (x, y, 2.50), (x - 0.14, y, 2.60)], 0.12)
    model.pipe(stack, 0.045, "site rust", 14)
    mouth = aim(stack[-1], stack[-1] * 2 - stack[-2])
    model.add(lathe([(0.039, 0.0), (0.039, 0.001)], 14, "z"), "site void", at=mouth)
    model.turned([(0.075, 2.12), (0.075, 2.20), (0.085, 2.205), (0.085, 2.225), (0.075, 2.23)], (x, y, 0), "site rust", "z", 18)
    model.turned([(0.05, 2.1), (0.05, 2.26), (0.105, 2.28), (0.115, 2.33), (0.10, 2.385), (0.05, 2.41)], (-0.80, 0.98, 0), "site trim", "z", 20)


def right_side(model):
    """Pump compartment, oil tank, fuel tank and tool box: the side the site camera sees."""
    model.prism(flank(1.92), -1.53, -0.70, "site yellow", 0.008, axis="x")
    model.prism(flank(1.985), -0.685, -0.02, "site yellow", 0.008, axis="x")
    tank = cut(prism(flank(2.03), -0.005, 0.70, "x"), (0.70, 0, 1.80), (0.23, 0, 0.15))
    model.add(tank, "site yellow", 0.008)
    box = rounded([(0.718, -1.238, 0.01), (1.37, -1.238, 0.12), (1.37, -0.46, 0.03), (0.718, -0.46, 0.01)])
    chest = crown(box, [(1.105, 0.02), (1.14, 0.004), (1.24, 0.0), (1.50, 0.0), (1.54, 0.0)])
    model.add(cut(chest, (0.718, 0, 1.50), (0.12, 0, 0.652)), "site yellow", 0.010)

    louvres(model, -1.43, -0.98, 1.41, 1.71, -1.249, 8)
    plate(model, -0.80, 1.55, 0.10, 0.055, -1.241, "site trim")
    plate(model, 0.56, 1.36, 0.10, 0.055, -1.241, "site trim")
    plate(model, 1.05, 1.42, 0.09, 0.035, -1.238, "site trim")
    for x in (-1.515, -0.675):  # hinges of the doors
        for z in (1.32, 1.70):
            model.tube((x, -1.244, z - 0.05), (x, -1.244, z + 0.05), 0.012, "site trim", 8)
    plate(model, -0.55, 1.52, 0.045, 0.20, -1.241, "site trim", 0.010)  # oil level gauge
    plate(model, -0.55, 1.52, 0.018, 0.15, -1.251, "site lens", 0.002, 0.008)
    model.pane([(x, -1.2425, z) for x, z in ((-0.30, 1.56), (-0.14, 1.56), (-0.14, 1.67), (-0.30, 1.67))], "site label")
    for x in (0.07, 0.63):  # drain cover of the fuel tank
        for z in (1.24, 1.66):
            model.bolts((x, -1.240, z), (0, -1, 0), 0, 1, 0.012, "site bolt")
    # A foothold in the tool box, treads on the steps, fillers on the tanks
    hole = rounded([(0.86, 1.18, 0.035), (1.14, 1.18, 0.035), (1.14, 1.32, 0.035), (0.86, 1.32, 0.035)])
    model.add(frame(hole, inset(hole, 0.016), -1.246, -1.225), "site trim", 0.003)
    model.pane([(x, -1.2395, z) for x, z in inset(hole, 0.012)], "site void")
    slope = Matrix.Translation((1.04, -0.85, 1.445)) @ Matrix.Rotation(math.atan2(0.12, 0.652), 4, "Y")
    model.box(-0.25, 0.26, -0.30, 0.30, -0.01, 0.006, "site trim", 0.004, at=slope)
    model.box(0.08, 0.50, -1.00, -0.60, 2.026, 2.036, "site trim", 0.003)
    model.box(-0.60, -0.10, -1.05, -0.86, 1.982, 1.991, "site trim", 0.003)
    model.turned([(0.062, 2.02), (0.062, 2.07), (0.055, 2.08)], (0.30, -0.52, 0), "site trim", "z", 16)
    model.turned([(0.10, 1.98), (0.10, 2.0), (0.05, 2.004), (0.05, 2.03)], (-0.34, -0.66, 0), "site bolt", "z", 18)
    model.box(1.345, 1.405, -0.98, -0.80, 1.20, 1.32, "site trim", 0.012)
    model.pane([(1.4065, y, z) for y, z in ((-0.965, 1.215), (-0.815, 1.215), (-0.815, 1.305), (-0.965, 1.305))], "site lens")
    handrails(model)


def handrails(model):
    rail = bent([(1.27, -1.15, 1.38), (1.27, -1.15, 2.26), (1.16, -1.15, 2.40), (0.45, -1.15, 2.40), (0.45, -1.15, 1.99)], 0.10)
    model.pipe(rail, 0.017, "site trim")
    model.pipe([(1.27, -1.15, 1.86), (0.70, -1.15, 1.86)], 0.013, "site trim")
    model.pipe(bent([(0.33, -1.14, 1.98), (0.33, -1.14, 2.22), (-0.62, -1.14, 2.22), (-0.62, -1.14, 1.95)], 0.08), 0.015, "site trim")
    model.tube((-0.14, -1.14, 1.95), (-0.14, -1.14, 2.22), 0.013, "site trim", 8)
    model.pipe(bent([(1.27, -1.15, 2.16), (1.42, -1.22, 2.18), (1.42, -1.22, 2.06)], 0.05), 0.010, "site trim")
    glass = rounded([(-0.085, -0.15, 0.04), (0.085, -0.15, 0.04), (0.085, 0.15, 0.04), (-0.085, 0.15, 0.04)])
    model.prism(glass, -0.02, 0.025, "site trim", 0.010, 2, at=Matrix.Translation((1.42, -1.22, 2.0)) @ Matrix.Rotation(math.radians(66), 4, "Z"))


def left_side(model):
    """Cooler doors behind the cab; seen only when the machine is turned round."""
    model.at = MIRROR
    model.prism(flank(1.92, -0.30), -1.53, -0.64, "site yellow", 0.008, axis="x")
    louvres(model, -1.42, -0.78, 1.40, 1.72, -1.249, 8)
    model.prism(flank(1.92, -0.30), -0.625, -0.47, "site yellow", 0.008, axis="x")
    model.at = Matrix()


def cab(model):
    right, left = CAB
    corners = [(-0.44, 1.105, 0.05), (1.20, 1.105, 0.14), (1.50, 1.43, 0.30), (1.285, 2.84, 0.16), (-0.44, 2.84, 0.12)]
    wall = rounded(corners)
    hole = rounded([(-0.33, 1.62, 0.06), (0.70, 1.62, 0.02), (1.395, 1.62, 0.06), (1.232, 2.71, 0.09), (-0.33, 2.71, 0.08)])
    model.add(frame(wall, hole, right, right + 0.045), "site cab", 0.010, 2)
    model.add(frame(inset(hole, -0.004), inset(hole, 0.032), right - 0.004, right + 0.02), "site trim", 0.003)
    model.pane([(x, right + 0.010, z) for x, z in inset(hole, 0.02)], "site glass")
    for z in (1.86, 1.98):  # guard bars between the boom and the window
        model.pipe([(-0.36, right - 0.035, z), (1.40 - (z - 1.62) * 0.15, right - 0.035, z)], 0.011, "site trim")
    # Left wall: a fixed quarter window, then the door
    rear = rounded([(-0.44, 1.105, 0.05), (0.235, 1.105, 0.01), (0.235, 2.84, 0.01), (-0.44, 2.84, 0.12)])
    quarter = rounded([(-0.33, 1.62, 0.06), (0.13, 1.62, 0.06), (0.13, 2.71, 0.06), (-0.33, 2.71, 0.08)])
    model.add(frame(rear, quarter, left - 0.045, left), "site cab", 0.010, 2)
    model.pane([(x, left - 0.012, z) for x, z in inset(quarter, -0.01)], "site glass")
    door = rounded([(0.255, 1.16, 0.02), (1.17, 1.16, 0.12), (1.485, 1.46, 0.28), (1.285, 2.79, 0.12), (0.255, 2.79, 0.02)])
    light = rounded([(0.335, 1.28, 0.05), (1.13, 1.28, 0.10), (1.395, 1.52, 0.22), (1.215, 2.70, 0.09), (0.335, 2.70, 0.06)])
    model.add(frame(door, light, left - 0.05, left + 0.012), "site cab", 0.012, 2)
    model.add(frame(inset(light, -0.004), inset(light, 0.03), left - 0.02, left + 0.016), "site trim", 0.003)
    model.pane([(x, left - 0.006, z) for x, z in inset(light, 0.02)], "site glass")
    model.box(0.33, 1.385, left - 0.03, left + 0.018, 1.80, 1.845, "site trim", 0.006)
    model.box(0.35, 0.50, left + 0.012, left + 0.04, 1.62, 1.665, "site trim", 0.010)
    model.box(-0.40, 1.24, right + 0.05, left - 0.04, 1.10, 1.16, "site trim", 0.006)
    # Front and rear between the walls
    front = [p for p in rounded(corners, 8) if p[0] > 1.10 and p[1] < 2.80]
    nose = [p for p in beside(front, 0.02) if p[1] < 1.52]
    model.prism(ribbon(nose, 0.02), right + 0.03, left - 0.03, "site cab", 0.004)
    screen = [p for p in beside(front, 0.025) if p[1] > 1.45]
    model.sheet(screen, right + 0.03, left - 0.03, "site glass")
    model.box(1.405, 1.445, right + 0.03, left - 0.03, 1.735, 1.765, "site trim", 0.005)
    model.box(1.225, 1.29, right + 0.03, left - 0.03, 2.69, 2.84, "site cab", 0.01)
    model.box(-0.44, -0.40, right + 0.03, left - 0.03, 1.105, 1.66, "site cab", 0.008)
    model.box(-0.44, -0.40, right + 0.03, left - 0.03, 2.66, 2.84, "site cab", 0.008)
    model.pane([(-0.42, y, z) for y, z in ((right, 1.64), (left, 1.64), (left, 2.68), (right, 2.68))], "site glass")
    model.pipe([(1.462, 0.95, 1.60), (1.425, 0.88, 1.92), (1.37, 0.66, 2.30)], 0.009, "site trim", 6)
    cab_roof(model)
    cab_inside(model)


def cab_roof(model):
    right, left = CAB
    plan = rounded([(-0.475, right - 0.02, 0.15), (1.335, right - 0.02, 0.15), (1.335, left + 0.02, 0.15), (-0.475, left + 0.02, 0.15)], 5)
    model.add(crown(plan, [(2.80, 0.03), (2.81, 0.006), (2.83, 0.0), (2.875, 0.004), (2.905, 0.025), (2.925, 0.07), (2.932, 0.14)]), "site yellow arm")
    model.prism(rounded([(0.42, 0.45, 0.06), (1.02, 0.45, 0.06), (1.02, 1.0, 0.06), (0.42, 1.0, 0.06)]), 2.92, 2.955, "site trim", 0.010, axis="z")
    visor = [(1.24, 2.835), (1.36, 2.825), (1.47, 2.775)]
    model.prism(ribbon(visor, 0.012), right + 0.02, left - 0.02, "site trim", 0.003)
    for y in (right + 0.16, left - 0.16):  # work lamps
        model.box(1.30, 1.37, y - 0.075, y + 0.075, 2.87, 2.96, "site trim", 0.014, 2)
        model.pane([(1.372, y + a, 2.915 + b) for a, b in ((-0.06, -0.032), (0.06, -0.032), (0.06, 0.032), (-0.06, 0.032))], "site lens")
    model.turned([(0.05, 2.93), (0.05, 2.965), (0.042, 2.97)], (-0.22, 0.42, 0), "site trim", "z", 16)
    model.turned([(0.042, 2.97), (0.042, 3.04), (0.034, 3.065), (0.015, 3.075)], (-0.22, 0.42, 0), "site orange", "z", 16)
    model.pipe([(-0.38, 1.08, 2.88), (-0.46, 1.08, 3.40)], 0.004, "site trim", 5)


def cab_inside(model):
    """Seat, consoles, levers and monitor: silhouettes behind the glass."""
    y = (CAB[0] + CAB[1]) / 2
    cushion = [(0.12, 1.50), (0.66, 1.50, 0.05), (0.66, 1.62, 0.05), (0.20, 1.60, 0.03), (0.12, 1.60)]
    model.prism(rounded(cushion), y - 0.25, y + 0.25, "site seat", 0.03, 2)
    back = rounded([(0.10, 1.56, 0.03), (0.24, 1.58, 0.04), (0.10, 2.22, 0.05), (-0.03, 2.20, 0.05)])
    model.prism(back, y - 0.24, y + 0.24, "site seat", 0.04, 2)
    head = rounded([(-0.035, 2.26, 0.03), (0.075, 2.27, 0.04), (0.055, 2.46, 0.04), (-0.055, 2.45, 0.04)])
    model.prism(head, y - 0.14, y + 0.14, "site seat", 0.03, 2)
    model.box(0.16, 0.56, y - 0.18, y + 0.18, 1.16, 1.50, "site trim", 0.02)
    for side in (-1, 1):
        a, b = sorted((y + side * 0.28, y + side * 0.40))
        model.box(0.05, 0.72, a, b, 1.42, 1.76, "site trim", 0.03, 2)
        model.pipe([(0.66, y + side * 0.34, 1.75), (0.67, y + side * 0.33, 1.94)], 0.018, "site trim")
        model.pipe([(0.98, y + side * 0.10, 1.16), (1.02, y + side * 0.10, 1.80), (0.94, y + side * 0.10, 1.90)], 0.013, "site trim")
    model.box(1.12, 1.17, CAB[0] + 0.06, CAB[0] + 0.30, 1.84, 2.02, "site trim", 0.012)


# --- Excavator: boom, stick and bucket -------------------------------------------------------------

BOOM, STICK = 4.65, 2.50  # pin to pin
RAM = Vector((1.20, 1.12))  # lower pins of the two boom cylinders (x, z)
ROCKER = Vector((2.12, 0.02))  # pivot of the bucket links on the stick


class Joint:
    """A place on the arm: turns local (x, z) into upper-structure coordinates."""

    def __init__(self, origin, angle):
        self.origin, self.angle = Vector(origin), angle

    def __call__(self, x, z=0.0):
        c, s = math.cos(self.angle), math.sin(self.angle)
        return self.origin + Vector((x * c - z * s, x * s + z * c))

    def at(self, x, y, z):
        p = self(x, z)
        return (p.x, BOOM_Y + y, p.y)

    def matrix(self):
        return Matrix.Translation((self.origin.x, BOOM_Y, self.origin.y)) @ Matrix.Rotation(-self.angle, 4, "Y")


def pose(reach):
    """Joints for a reach of 0 (bucket tucked in on the ground) to 1 (far out and up)."""
    t = max(0.0, min(1.0, reach))
    weights = (2 * (t - 0.5) * (t - 1), 4 * t * (1 - t), 2 * t * (t - 0.5))
    set_by_hand = ((10.7, -126.0, -178.0), (32.0, -80.0, -135.0), (40.0, -35.0, -80.0))
    a, b, c = (math.radians(sum(w * angles[i] for w, angles in zip(weights, set_by_hand))) for i in range(3))
    boom = Joint(FOOT, a)
    stick = Joint(boom(BOOM), b)
    return boom, stick, Joint(stick(STICK), c)


def round_end(centre, r, a, b, steps=8):
    turns = [math.radians(a + (b - a) * k / steps) for k in range(steps + 1)]
    return [(centre[0] + r * math.cos(t), centre[1] + r * math.sin(t)) for t in turns]


def pin(model, x, z, half, r=0.05, collar=0.085):
    """A pin through the arm with collars and a keeper plate on each end, black with old grease."""
    model.tube((x, -half, z), (x, half, z), r, "site bolt", 16)
    for side in (-1, 1):
        a, b = sorted((side * (half - 0.035), side * (half - 0.008)))
        model.add(lathe([(collar, a), (collar, b)], 20), "site yellow arm", 0.005, at=Matrix.Translation((x, 0, z)))
        model.add(lathe([(r * 1.35, a), (r * 1.35, b + 0.003)], 16), "site grease", at=Matrix.Translation((x, 0, z)))
        model.bolts((x, side * half, z), (0, side, 0), r * 0.55, 3, 0.010, "site bolt", 0.010)


BOOM_TOP = bent([(-0.03, 0.155), (1.95, 0.93), (4.36, 0.17)], 0.75, 8)
BOOM_UNDER = bent([(-0.03, -0.15), (2.05, 0.335), (4.36, -0.145)], 0.65, 8)


def level(line, x):
    """Height of an open (x, z) line at x."""
    for p, q in zip(line, line[1:]):
        if p[0] <= x <= q[0]:
            return p[1] + (q[1] - p[1]) * (x - p[0]) / (q[0] - p[0])
    return line[-1][1]


def stretch(line, a, b):
    """The part of an open (x, z) line between two values of x."""
    return [(a, level(line, a)), *(tuple(p) for p in line if a < p[0] < b), (b, level(line, b))]


def work_lamp(model, at):
    """A round lamp that shines along its own x axis, on a small bracket."""
    shell = [(0.030, -0.055), (0.050, -0.030), (0.062, 0.010), (0.066, 0.030), (0.060, 0.034)]
    model.add(lathe(shell, 18, "x"), "site trim", at=at)
    model.add(lathe([(0.056, 0.031), (0.030, 0.0365)], 18, "x"), "site lens", at=at)
    model.box(-0.02, 0.0, -0.01, 0.075, -0.015, 0.015, "site trim", 0.003, at=at)


def boom(model):
    """A welded box: side plates between a top and a bottom plate that stand out a little."""
    mat = "site yellow arm"
    foot = round_end((0, 0), 0.155, 100, 260)[1:-1]
    under, top = [tuple(p) for p in BOOM_UNDER], [tuple(p) for p in BOOM_TOP[::-1]]
    model.prism(under + top + foot, -0.168, 0.168, mat, 0.003)
    model.prism(ribbon(BOOM_TOP, 0.018), -0.192, 0.192, mat, 0.005)
    model.prism(ribbon(BOOM_UNDER[::-1], 0.018), -0.192, 0.192, mat, 0.005)
    for side in (-1, 1):
        # Cheeks that run on beyond the box and hold the stick, doubling plates, weld seams
        model.prism(strap((BOOM, 0), (4.12, 0.055), 0.155, 0.135, 12), *sorted((side * 0.146, side * 0.181)), mat, 0.005)
        model.prism(strap((1.90, 0.46), (1.52, 0.33), 0.165, 0.12), *sorted((side * 0.15, side * 0.180)), mat, 0.004)
        for x in (1.05, 3.05):
            ends = (x, side * 0.168, level(BOOM_UNDER, x)), (x - 0.12, side * 0.168, level(BOOM_TOP, x - 0.12))
            model.pipe(ends, 0.005, mat, 6)
    model.turned([(0.155, -0.24), (0.155, 0.24)], (0, 0, 0), mat, n=28)
    pin(model, BOOM, 0, 0.215)
    model.turned([(0.105, -0.205), (0.105, 0.205)], (1.90, 0, 0.46), mat, n=24)
    model.tube((1.90, -0.40, 0.46), (1.90, 0.40, 0.46), 0.048, "site bolt", 16)
    lug = rounded([(1.28, 0.64), (2.10, 0.86), (1.82, 1.115, 0.08), (1.62, 1.115, 0.08)])
    for y in (-0.105, 0.075):  # bracket of the stick cylinder
        model.prism(lug, y, y + 0.03, mat, 0.005)
    model.tube((1.72, -0.125, 1.04), (1.72, 0.125, 1.04), 0.04, "site bolt", 14)
    for y in (-0.165, -0.135, 0.135, 0.165):  # steel oil lines along the top, held by clamps
        model.pipe([(x, y, z) for x, z in stretch(beside(BOOM_TOP, 0.045), 0.5, 3.85)], 0.0125, "site trim")
    for x in (0.75, 1.30, 1.85, 2.40, 2.95, 3.50):
        z = level(beside(BOOM_TOP, 0.03), x)
        for y in (-0.15, 0.15):
            model.box(x - 0.025, x + 0.025, y - 0.035, y + 0.035, z - 0.02, z + 0.045, "site bolt", 0.004)
    work_lamp(model, Matrix.Translation((1.30, -0.235, 0.40)) @ Matrix.Rotation(math.radians(48), 4, "Y"))
    model.pane([(x, -0.1695, z) for x, z in ((3.42, 0.17), (3.58, 0.135), (3.60, 0.225), (3.44, 0.26))], "site label")


STICK_OUT = bent([(-0.62, 0.205), (-0.05, 0.385), (0.42, 0.365), (2.40, 0.108)], 0.22, 5)
STICK_IN = bent([(-0.62, 0.005), (-0.14, -0.168), (0.28, -0.168), (2.40, -0.105)], 0.22, 5)


def stick(model):
    mat = "site yellow arm"
    outline = [tuple(p) for p in STICK_IN] + round_end((STICK, 0), 0.105, -80, 80) + [tuple(p) for p in STICK_OUT[::-1]]
    model.prism(outline + round_end((-0.55, 0.105), 0.105, 110, 250), -0.105, 0.105, mat, 0.004)
    model.prism(ribbon(STICK_OUT, 0.016), -0.135, 0.135, mat, 0.004)
    model.prism(ribbon(STICK_IN[::-1], 0.016), -0.135, 0.135, mat, 0.004)
    model.turned([(0.115, -0.142), (0.115, 0.142)], (0, 0, 0), mat, n=24)
    model.turned([(0.085, -0.17), (0.085, 0.17)], (STICK, 0, 0), mat, n=24)
    model.turned([(0.075, -0.145), (0.075, 0.145)], (ROCKER.x, 0, ROCKER.y), mat, n=20)
    model.tube((-0.55, -0.14, 0.105), (-0.55, 0.14, 0.105), 0.04, "site bolt", 14)
    lug = rounded([(-0.34, 0.27), (0.30, 0.36), (0.07, 0.545, 0.07), (-0.11, 0.545, 0.07)])
    for y in (-0.095, 0.070):  # bracket of the bucket cylinder
        model.prism(lug, y, y + 0.025, mat, 0.004)
    model.tube((-0.02, -0.115, 0.47), (-0.02, 0.115, 0.47), 0.036, "site bolt", 14)
    for y in (-0.122, 0.122):
        model.pipe([(0.55, y, 0.19), (0.8, y, 0.17), (1.35, y, 0.12)], 0.011, "site trim")
        for x, z in ((0.72, 0.176), (1.22, 0.132)):
            model.box(x - 0.022, x + 0.022, y - 0.02, y + 0.02, z - 0.025, z + 0.025, "site bolt", 0.003)
    model.pane([(x, -0.1065, z) for x, z in ((1.62, -0.03), (1.80, -0.03), (1.80, 0.07), (1.62, 0.07))], "site label")


# The bucket in its own frame: x runs from the bucket pin to the tips of the teeth
LIP = Vector((1.074, 0.132))
BACK = bent([LIP, (0.56, 0.517), (0.17, 0.56), (0.05, 0.30), (0.055, -0.07), (0.15, -0.13)], 0.26, 7)
EAR = Vector((-0.06, 0.36))  # upper pin of the bucket


def bucket(model, rng):
    mat, half = "site bucket", 0.51
    model.prism(ribbon(BACK, 0.024), -half + 0.02, half - 0.02, mat, 0.004)
    cheek = [tuple(p) for p in BACK] + [(0.42, -0.035), (0.80, 0.055)]
    for y in (-half, half - 0.028):
        model.prism(cheek, y, y + 0.028, mat, 0.006)
    blade = [LIP + Vector((-0.8, 0.6)) * a + Vector((0.6, 0.8)) * b for a, b in ((0.17, -0.030), (-0.035, -0.012), (-0.035, 0.006), (0.17, 0.024))]
    model.prism([tuple(p) for p in blade], -half - 0.012, half + 0.012, mat, 0.004)
    for i in range(5):
        y = -0.445 + 0.2225 * i
        for shape, w, worn in (
            (((-0.11, -0.046), (0.03, -0.058), (0.10, -0.034), (0.10, 0.034), (0.03, 0.056), (-0.11, 0.044)), 0.040, False),
            (((0.055, -0.046), (0.13, -0.040), (0.235, -0.010), (0.235, 0.008), (0.13, 0.036), (0.055, 0.044)), 0.050, True),
        ):
            outline = [tuple(LIP + Vector((0.8, -0.6)) * a + Vector((0.6, 0.8)) * b) for a, b in shape]
            model.add(prism(outline, y - w, y + w), mat, 0.008, worn=worn)
    for y in (-0.36, -0.12, 0.12, 0.36):  # wear straps under the heel
        model.prism(ribbon([tuple(p) for p in BACK[1:12]][::-1], 0.018), y - 0.045, y + 0.045, mat, 0.004)
    guard = [(1.07, 0.125), (1.02, 0.20), (0.70, 0.10), (0.70, 0.025), (0.86, 0.045)]
    for y in (-half - 0.02, half):
        model.prism(guard, y, y + 0.02, mat, 0.004)
        for x, z in ((0.77, 0.075), (0.88, 0.105), (0.98, 0.14)):
            model.bolts((x, y + (0 if y < 0 else 0.02), z), (0, math.copysign(1, y), 0), 0, 1, 0.016, "site bolt")
    ear = rounded([(-0.085, -0.075, 0.07), (0.10, -0.11, 0.02), (0.14, 0.52, 0.03), (-0.03, 0.445, 0.07), (-0.145, 0.38, 0.07)], 5)
    for y in (-0.205, 0.175):
        model.prism(ear, y, y + 0.03, mat, 0.006)
    for x, z in ((0, 0), EAR):
        model.tube((x, -0.235, z), (x, 0.235, z), 0.04, "site bolt", 14)
        model.turned([(0.07, -0.222), (0.07, -0.17)], (x, 0, z), mat, n=18)
        model.turned([(0.07, 0.17), (0.07, 0.222)], (x, 0, z), mat, n=18)
    load(model, rng)


def load(model, rng):
    """Earth left in the bucket."""
    inside = [Vector(p) for p in beside(BACK, 0.02)][2:-6]
    seed, rings = rng.uniform(0, 90), []
    for i in range(17):
        y = -0.475 + 0.95 * i / 16
        swell = 0.10 * (1 - (abs(y) / 0.56) ** 2)
        surface = []
        for k in range(1, 12):
            p = inside[-1].lerp(inside[0], k / 12)
            rough = 0.10 * noise.noise((p.x * 5, y * 5, seed)) + 0.045 * noise.noise((p.x * 14, y * 14, seed))
            surface.append(p + Vector((0.2, -0.97)) * (swell * math.sin(math.pi * k / 12) * 0.7 - 0.06 + rough))
        rings.append([(p.x, y, p.y) for p in [*inside, *surface]])
    model.add(loft(rings), "site earth")


def crossing(p, a, q, b):
    """Where a link of length a from p meets one of length b from q, on the left of p to q."""
    d = q - p
    x = (a * a - b * b + d.length_squared) / (2 * d.length)
    side = Vector((-d.y, d.x)) / d.length
    return p + d * (x / d.length) + side * math.sqrt(max(0.0, a * a - x * x))


def cylinder(model, p, q, y, barrel, r, rod, port=1, mat="site yellow arm"):
    """A hydraulic cylinder between pins p and q (x, z): painted barrel, chrome rod, oil line on the barrel."""
    p, q = Vector(p), Vector(q)
    at, length = aim((p.x, y, p.y), (q.x, y, q.y)), (q - p).length
    model.add(lathe([(r * 0.75, 0.05), (r, 0.075), (r, barrel - 0.11)], 24, "z"), mat, at=at)
    model.add(lathe([(r * 1.15, barrel - 0.12), (r * 1.15, barrel - 0.02), (r * 0.95, barrel)], 24, "z"), mat, 0.004, at=at)
    model.add(lathe([(rod * 1.22, barrel - 0.01), (rod * 1.22, barrel + 0.018)], 18, "z"), "site trim", at=at)
    model.add(lathe([(rod, barrel), (rod, length - 0.06)], 20, "z"), "site chrome", at=at)
    model.add(lathe([(rod * 1.05, length - 0.15), (rod * 1.45, length - 0.11), (rod * 1.45, length - 0.04)], 18, "z"), mat, at=at)
    for end, size in ((p, r * 1.02), (q, rod * 1.75)):
        model.turned([(size, -r * 0.8), (size, r * 0.8)], (end.x, y, end.y), mat, n=22)
    line = [(port * (r + 0.02), 0, 0.16), (port * (r + 0.035), 0, 0.24), (port * (r + 0.035), 0, barrel - 0.16), (port * (r + 0.01), 0, barrel - 0.07)]
    model.pipe([at @ Vector(v) for v in bent(line, 0.05, 3)], 0.011, "site trim", 6)
    for z in (0.12, barrel - 0.07):
        model.box(-0.025, 0.025, -0.025, 0.025, z - 0.03, z + 0.03, "site bolt", 0.004, at=at @ Matrix.Translation((port * (r + 0.012), 0, 0)))


def arm_links(model, boom_at, stick_at, bucket_at):
    """Everything between the joints: four cylinders and the bucket linkage."""
    head = boom_at(1.90, 0.46)
    for y in (-0.275, 0.275):
        cylinder(model, RAM, head, BOOM_Y + y, 1.22, 0.064, 0.037)
    model.tube((RAM.x, BOOM_Y - 0.36, RAM.y), (RAM.x, BOOM_Y + 0.36, RAM.y), 0.045, "site bolt", 14)
    cylinder(model, boom_at(1.72, 1.04), stick_at(-0.55, 0.105), BOOM_Y, 1.80, 0.070, 0.043)
    rocker, ear = stick_at(*ROCKER), bucket_at(*EAR)
    knee = crossing(rocker, 0.47, ear, 0.44)
    cylinder(model, stick_at(-0.02, 0.47), knee, BOOM_Y, 1.42, 0.060, 0.036)
    mat = "site yellow arm"
    for side in (-1, 1):
        model.prism(strap(rocker, knee, 0.075, 0.07), *sorted((BOOM_Y + side * 0.150, BOOM_Y + side * 0.180)), mat, 0.005)
        model.prism(strap(knee, ear, 0.065, 0.075), *sorted((BOOM_Y + side * 0.075, BOOM_Y + side * 0.125)), mat, 0.006)
    middle = knee.lerp(ear, 0.55)
    model.box(-0.05, 0.05, -0.09, 0.09, -0.12, 0.12, mat, 0.012, at=Matrix.Translation((middle.x, BOOM_Y, middle.y)) @ Matrix.Rotation(-math.atan2((ear - knee).y, (ear - knee).x) + math.pi / 2, 4, "Y"))
    for p, half in ((rocker, 0.205), (knee, 0.205)):
        model.tube((p.x, BOOM_Y - half, p.y), (p.x, BOOM_Y + half, p.y), 0.036, "site bolt", 14)


def hoses(model, boom_at, stick_at, rng):
    """The rubber hoses that bridge the joints, each with its own slack."""
    for i in range(6):
        y = -0.135 + 0.054 * i
        slack = rng.uniform(-0.05, 0.05)
        start = (-0.30 + rng.uniform(-0.05, 0.05), BOOM_Y + y * 1.5, 1.80)
        rise = (-0.34 + slack, BOOM_Y + y * 1.3, 2.42 + slack)
        model.pipe(arch(start, rise, boom_at.at(0.10, y, 0.56 + slack), boom_at.at(0.72, y, 0.49)), 0.017, "site hose")
    for side in (-1, 1):
        for k in range(2):
            y = side * (0.150 + 0.034 * k)
            slack = rng.uniform(-0.05, 0.07)
            start, lift = boom_at.at(3.82, y, 0.385), boom_at.at(4.45 + slack, side * 0.23, 0.42 + slack)
            model.pipe(arch(start, lift, stick_at.at(0.05, side * 0.24, 0.42 + slack), stick_at.at(0.58, side * 0.125, 0.19 + 0.03 * k), 18), 0.015, "site hose")
        # To the bucket cylinder and the stick cylinder
        model.pipe(arch(stick_at.at(1.33, side * 0.122, 0.12), stick_at.at(1.55, side * 0.15, 0.10), stick_at.at(1.60, side * 0.13, 0.32), stick_at.at(1.30, side * 0.05, 0.42)), 0.013, "site hose")
        model.pipe(arch(boom_at.at(1.30, side * 0.150, 0.74), boom_at.at(1.45, side * 0.17, 0.95), boom_at.at(1.70, side * 0.15, 1.22), boom_at.at(1.90, side * 0.05, 1.13)), 0.014, "site hose")
        foot = Vector((0.92, BOOM_Y + side * 0.20, 1.24))
        model.pipe(arch(foot, foot + Vector((0.0, 0, 0.25)), (1.10, BOOM_Y + side * 0.30, 1.52), (1.20, BOOM_Y + side * 0.285, 1.34)), 0.014, "site hose")


def excavator(m, reach=0.5, turn=0.0):
    """A tracked excavator of the 14-tonne class, heading towards +x, seen from its right side.

    `reach` moves the bucket from tucked in on the ground (0) to far out and up (1). `turn` slews the
    upper structure on its tracks, in radians, anticlockwise from above.
    """
    col = kit.asset(f"excavator {reach:.2f} {turn:.2f}")
    rng = random.Random(4)
    base = Model(col, "Excavator tracks", m)
    undercarriage(base, rng)
    base.finish()

    slew = Matrix.Rotation(turn, 4, "Z")
    body = Model(col, "Excavator body", m)
    for part in (deck, counterweight, hood, right_side, left_side):
        part(body)
    body.finish(slew)
    house = Model(col, "Excavator cab", m)
    cab(house)
    house.finish(slew)

    boom_at, stick_at, bucket_at = pose(reach)
    for name, part, joint in (("boom", boom, boom_at), ("stick", stick, stick_at)):
        piece = Model(col, f"Excavator {name}", m)
        part(piece)
        piece.finish(slew @ joint.matrix())
    scoop = Model(col, "Excavator bucket", m)
    bucket(scoop, rng)
    scoop.finish(slew @ bucket_at.matrix())
    links = Model(col, "Excavator cylinders", m)
    arm_links(links, boom_at, stick_at, bucket_at)
    hoses(links, boom_at, stick_at, rng)
    links.finish(slew)
    return col


# --- Stacks and heaps ------------------------------------------------------------------------------

BRICK = (0.224, 0.106, 0.074)


def one_brick(model, rng, at, frog=False):
    """A brick centred on x and y with its bed on z = 0 of `at`; some have lost a corner."""
    a, b, h = (side * rng.uniform(0.975, 1.012) for side in BRICK)
    a, b = a / 2, b / 2
    bm = prism([(-a, 0), (a, 0), (a, h), (-a, h)], -b, b)
    for v in bm.verts:  # never quite square after the kiln
        v.co += Vector((rng.uniform(-0.003, 0.003), rng.uniform(-0.0025, 0.0025), rng.uniform(-0.002, 0)))
    if frog:  # the pressed hollow on the upper face
        top = max(bm.faces, key=lambda f: f.calc_center_median().z)
        bmesh.ops.inset_region(bm, faces=[top], thickness=0.026)
        for v in top.verts:
            v.co = Vector((v.co.x * 0.94, v.co.y * 0.86, v.co.z - 0.011))
    if rng.random() < 0.35:
        corner = Vector((rng.choice((-a, a)), rng.choice((-b, b)), rng.choice((0, h))))
        inward = Vector((-math.copysign(rng.uniform(0.4, 1), corner.x), -math.copysign(rng.uniform(0.4, 1), corner.y), math.copysign(rng.uniform(0.4, 1), h / 2 - corner.z)))
        cut(bm, corner + inward.normalized() * rng.uniform(0.006, 0.016), -inward)
    model.add(bm, "site brick", rng.uniform(0.0025, 0.005), at=at)


def bricks(m, seed):
    """A stack of about 1.6 x 0.8 x 1.0 m, partly used up, with a few bricks beside it."""
    col = kit.asset(f"bricks {seed}")
    rng = random.Random(seed)
    model = Model(col, "Brick stack", m)
    long, short, high = 0.2285, 0.1095, 0.0765
    courses = 13
    for c in range(courses):
        lengthwise = c % 2 == 0
        sway = (rng.gauss(0, 0.004) + 0.0010 * c, rng.gauss(0, 0.004), rng.gauss(0, 0.004))
        nx, ny = (7, 7) if lengthwise else (15, 3)
        px, py = (long, short) if lengthwise else (short, long)
        for ix in range(nx):
            for iy in range(ny):
                x, y = (ix - (nx - 1) / 2) * px, (iy - (ny - 1) / 2) * (py if lengthwise else 0.262)
                used = x - y * 0.5 + rng.uniform(-0.12, 0.12)
                if (c == courses - 1 and used > -0.05) or (c == courses - 2 and used > 0.42):
                    continue
                hidden = 0 < ix < nx - 1 and 0 < iy < ny - 1
                if hidden and c < courses - 3:
                    continue
                slip = 0.012 if c >= courses - 2 else 0.004
                spot = (x + sway[0] - y * sway[2] + rng.gauss(0, slip), y + sway[1] + x * sway[2] + rng.gauss(0, slip), c * high + rng.uniform(0, 0.0015))
                place = Matrix.Translation(spot)
                turn = (0 if lengthwise else math.pi / 2) + rng.gauss(0, 0.012 if c < courses - 2 else 0.05)
                one_brick(model, rng, place @ Matrix.Rotation(turn, 4, "Z"), frog=c >= courses - 3)
    top = (courses - 1) * high
    for x, y, z, turn in ((0.42, 0.05, top - high + 0.003, 0.7), (0.60, -0.16, top - high + 0.003, 2.0), (-0.36, 0.02, top + high, 0.4)):
        one_brick(model, rng, Matrix.Translation((x, y, z)) @ Matrix.Rotation(turn, 4, "Z"), True)
    strewn(model, rng)
    model.finish()
    return col


def strewn(model, rng):
    """Bricks that have been dropped beside the stack: flat, on edge, leaning on it, broken."""
    lean = Matrix.Translation((-0.42, -0.475, 0.004)) @ Matrix.Rotation(0.2, 4, "Z") @ Matrix.Rotation(math.radians(66), 4, "X")
    one_brick(model, rng, lean)
    for x, y, turn, edge in (
        (-0.98, -0.30, 0.5, 0), (-1.05, 0.10, 1.9, 0), (-0.72, -0.62, 2.6, 1), (0.12, -0.66, 0.15, 0),
        (0.30, -0.60, 1.25, 0), (0.95, -0.42, 0.9, 0), (0.62, -0.74, 2.2, 1),
    ):
        at = Matrix.Translation((x + rng.uniform(-0.05, 0.05), y + rng.uniform(-0.04, 0.04), 0.0)) @ Matrix.Rotation(turn, 4, "Z")
        if edge:
            at = at @ Matrix.Translation((0, BRICK[2] / 2, BRICK[1] / 2)) @ Matrix.Rotation(math.radians(90), 4, "X")
        one_brick(model, rng, at, True)
    one_brick(model, rng, Matrix.Translation((0.20, -0.64, BRICK[2] + 0.002)) @ Matrix.Rotation(0.7, 4, "Z"), True)
    for _ in range(26):  # broken bits
        size = rng.uniform(0.015, 0.06)
        x, y = rng.uniform(-1.05, 1.05), rng.choice((-1, -1, 1)) * rng.uniform(0.44, 0.72)
        model.add(lump(rng, size, 1, 0.5), "site brick", at=Matrix.Translation((x, y, size * 0.2)))


class Sag:
    """A height map of whatever has been stacked so far, so that the next sack can settle onto it."""

    CELL = 0.03

    def __init__(self, ground):
        self.ground, self.cells = ground, {}

    def key(self, x, y):
        return round(x / self.CELL), round(y / self.CELL)

    def at(self, x, y):
        return self.cells.get(self.key(x, y), self.ground(x, y))

    def around(self, x, y, r=0.05):
        """The average height nearby: a full sack bridges small gaps instead of filling them."""
        spots = ((0, 0), (r, 0), (-r, 0), (0, r), (0, -r), (r, r), (-r, r), (r, -r), (-r, -r))
        return sum(self.at(x + dx, y + dy) for dx, dy in spots) / len(spots)

    def cover(self, points, rows, per_row):
        """Raises the map to a grid of (x, y, z) points, filling in between them."""
        for i in range(rows - 1):
            for j in range(per_row - 1):
                a, b, c, d = (points[(i + di) * per_row + j + dj] for di, dj in ((0, 0), (1, 0), (0, 1), (1, 1)))
                for s in (0.17, 0.5, 0.83):
                    for t in (0.17, 0.5, 0.83):
                        x, y, z = (a * (1 - s) + b * s) * (1 - t) + (c * (1 - s) + d * s) * t
                        key = self.key(x, y)
                        self.cells[key] = max(self.cells.get(key, -9.0), z)


def sack(model, sag, rng, x, y, turn, plump=0.128):
    """A 50 kg sack laid at x, y. It takes the shape of what lies below, and its free ends droop."""
    long, wide = 0.345 * rng.uniform(0.97, 1.03), 0.222 * rng.uniform(0.96, 1.04)
    nu, nv = 18, 12
    c, s = math.cos(turn), math.sin(turn)
    seed = Vector((rng.uniform(0, 99), rng.uniform(0, 99), rng.uniform(0, 99)))
    lean = rng.uniform(-0.25, 0.25)  # the filling has slid a little to one end
    grid = []
    for i in range(nu + 1):
        u = -math.cos(math.pi * i / nu)
        for j in range(nv + 1):
            v = -math.cos(math.pi * j / nv)
            # A rounded rectangle with small ears where the seams are pinched
            waist = 1 - 0.035 * (1 - abs(u) ** 6) * abs(v) ** 3 + 0.03 * abs(u * v) ** 8
            px, py = u * long * (1 - 0.03 * v * v), v * wide * waist
            fold = noise.noise(Vector((u * 2.2, v * 2.6, 0)) + seed)
            px, py = px + 0.012 * fold, py + 0.010 * noise.noise(Vector((u * 3, v * 2, 7)) + seed)
            grid.append((u, v, x + px * c - py * s, y + px * s + py * c))
    rests = sorted(sag.at(gx, gy) for u, v, gx, gy in grid if abs(u) < 0.8 and abs(v) < 0.8)
    level = rests[int(len(rests) * 0.62)]
    under, over = [], []
    for u, v, gx, gy in grid:
        bed = 0.75 * min(max(sag.around(gx, gy, 0.045), level - 0.060), level + 0.035) + 0.25 * level - 0.004
        # Round along the sides like a filled tube, pinched into a low seam at both ends
        side, end = max(0.0, 1 - abs(v) ** 3.2) ** 0.5, max(0.0, 1 - abs(u) ** 5) ** 0.6
        ripple = 0.012 * noise.noise(Vector((u * 2.4, v * 1.7, 3)) + seed)
        crimp = 0.010 * abs(u) ** 6 * math.sin(v * 8 + seed.x) * (1 - abs(v) ** 6)
        thick = (plump * (1 + lean * u * 0.5) + ripple) / 2
        middle = bed + thick * (0.28 + 0.72 * end) + crimp
        under.append(middle - thick * side * end - 0.003)
        over.append(middle + thick * side * end + 0.003)
    verts = [Vector((gx, gy, z)) for (_, _, gx, gy), z in zip(grid, over)]
    verts += [Vector((gx, gy, z)) for (_, _, gx, gy), z in zip(grid, under)]
    model.add(shell(verts, nu + 1, nv + 1), "site sack")
    sag.cover(verts[: len(over)], nu + 1, nv + 1)


def shell(verts, nu, nv):
    """A closed skin from an upper and a lower grid of nu x nv points."""
    bm = bmesh.new()
    v = [bm.verts.new(p) for p in verts]
    low = nu * nv
    for i in range(nu - 1):
        for j in range(nv - 1):
            a, b, c, d = i * nv + j, (i + 1) * nv + j, (i + 1) * nv + j + 1, i * nv + j + 1
            bm.faces.new((v[a], v[b], v[c], v[d]))
            bm.faces.new((v[low + d], v[low + c], v[low + b], v[low + a]))
    rim = [i * nv for i in range(nu)] + [(nu - 1) * nv + j for j in range(1, nv)]
    rim += [i * nv + nv - 1 for i in range(nu - 2, -1, -1)] + [j for j in range(nv - 2, 0, -1)]
    for a, b in zip(rim, [*rim[1:], rim[0]]):
        bm.faces.new((v[b], v[a], v[low + a], v[low + b]))
    return bm


def pallet(model, rng, wide=1.30, deep=1.12):
    """A used timber pallet; returns the height of its deck."""
    for x in (-wide / 2 + 0.05, 0, wide / 2 - 0.05):
        for y in (-deep / 2 + 0.07, 0, deep / 2 - 0.07):
            model.box(x - 0.05, x + 0.05, y - 0.065, y + 0.065, 0.02, 0.105, "site pallet", 0.004)
        turned = Matrix.Translation((x, 0, 0)) @ Matrix.Rotation(math.pi / 2, 4, "Z")
        for z in (0.0, 0.105):
            model.box(-deep / 2, deep / 2, -0.045, 0.045, z, z + 0.02, "site pallet", 0.003, at=turned)
    for i in range(8):
        y = -deep / 2 + 0.055 + (deep - 0.11) * i / 7
        skew = Matrix.Translation((rng.uniform(-0.01, 0.01), y, 0)) @ Matrix.Rotation(rng.gauss(0, 0.006), 4, "Z")
        model.box(-wide / 2, wide / 2, -0.048, 0.048, 0.125, 0.145, "site pallet", 0.004, at=skew)
    return 0.145


def cement(m, seed):
    """About thirty sacks of cement in six slumped layers on a pallet, 1.4 x 1.2 x 1.0 m."""
    col = kit.asset(f"cement {seed}")
    rng = random.Random(seed)
    wood, model = Model(col, "Pallet", m), Model(col, "Cement sacks", m)
    top = pallet(wood, rng)
    wood.finish()
    sag = Sag(lambda x, y: top if abs(x) < 0.64 and abs(y) < 0.55 else 0.0)
    for layer in range(6):
        flip = 1 if layer % 2 else -1
        spots = [((i - 1) * 0.435, flip * 0.215, math.pi / 2) for i in range(3)]
        spots += [((i - 0.5) * 0.665, flip * -0.335, 0.0) for i in range(2)]
        if layer == 5:
            spots = spots[:-1]
        rng.shuffle(spots)
        for x, y, turn in spots:
            loose_by = 0.012 + 0.006 * layer
            sack(model, sag, rng, x + rng.gauss(0, loose_by), y + rng.gauss(0, loose_by), turn + rng.gauss(0, 0.035 + 0.012 * layer))
    sack(model, sag, rng, 0.10, -0.12, 0.45)
    model.finish(sharp=75)
    return col


class Pile:
    """The surface of tipped material: cones that merge, a slumped foot, runnels, and marks of use."""

    HALF = (1.95, 1.80)  # the ground it may cover, from the middle
    # Slope of the sides (tangent of the angle of repose), size of the lumps in the surface
    KINDS = {"sand": (0.74, 0.012), "gravel": (0.76, 0.016), "soil": (0.80, 0.060)}

    def __init__(self, rng, kind):
        self.kind = kind
        self.slope, self.lumps = self.KINDS[kind]
        self.seed = Vector((rng.uniform(0, 90), rng.uniform(0, 90), rng.uniform(0, 90)))
        side = rng.choice((-1, 1))
        self.peaks = [
            (rng.uniform(-0.08, 0.08), rng.uniform(-0.05, 0.10), 1.20),
            (side * rng.uniform(0.36, 0.46), rng.uniform(-0.12, 0.12), rng.uniform(0.96, 1.02)),
            (-side * rng.uniform(0.44, 0.54), rng.uniform(-0.02, 0.22), rng.uniform(0.76, 0.86)),
            (side * rng.uniform(0.75, 0.90), rng.uniform(-0.35, 0.05), rng.uniform(0.42, 0.52)),
        ]
        self.bites, self.steps = [], []  # shovelled hollows (x, y, radius); footprints (x, y, turn)
        if kind != "soil":
            x = -side * rng.uniform(0.25, 0.55)
            around = ((0, 0, 0.36), (0.30, -0.06, 0.30), (-0.33, -0.02, 0.27), (0.10, 0.13, 0.20), (-0.14, 0.10, 0.17))
            self.bites = [(x + dx, -1.20 + dy, r) for dx, dy, r in around]
        if kind == "sand":
            for i in range(6):
                self.steps.append((side * (1.05 - 0.13 * i) + (0.07 if i % 2 else -0.07), -0.92 + 0.12 * i, side * 0.5 + rng.uniform(-0.2, 0.2)))

    def noise(self, x, y, scale, shift=0.0):
        return noise.noise(Vector((x * scale, y * scale, shift)) + self.seed)

    def base(self, x, y):
        wx, wy = x + 0.12 * self.noise(x, y, 0.9), y + 0.12 * self.noise(x, y, 0.9, 9)
        total = 0.0
        for px, py, height in self.peaks:
            d = math.hypot(wx - px, wy - py)
            around = math.atan2(wy - py, wx - px)
            runnel = noise.noise(Vector((math.cos(around) * 4.2, math.sin(around) * 4.2, d * 0.6 + py)) + self.seed)
            cone = height + 0.075 * self.slope - self.slope * math.sqrt(d * d + 0.012) + 0.030 * runnel * min(1, d * 2)
            total += math.exp(cone / 0.030)
        merged = 0.030 * math.log(total)
        foot = 0.055 * math.log1p(math.exp((merged - 0.02) / 0.055))  # the foot runs out softly
        rim = math.hypot(x / self.HALF[0], y / self.HALF[1]) + 0.05 * self.noise(x, y, 1.6, 4)
        return foot - 0.022 - 0.9 * max(0.0, rim - 0.80) ** 1.5

    def bite(self, x, y):
        """Height of the face where someone has been shovelling: steep, ragged, with a spill below."""
        ragged = 0.055 * self.noise(x, y, 4.5) + 0.025 * self.noise(x, y, 11.0)
        near = min(math.hypot(x - bx, y - by) - r for bx, by, r in self.bites) + ragged
        return 0.03 + 1.55 * max(0.0, near) + 0.05 * max(0.0, 0.10 - abs(near)) / 0.10

    def lumpy(self, x, y):
        if self.kind == "soil":  # rounded clods with creases between them
            return abs(self.noise(x, y, 3.6)) * 1.3 + abs(self.noise(x, y, 8.0)) * 0.8 + abs(self.noise(x, y, 17.0)) * 0.45 - 0.5
        return self.noise(x, y, 5.0) + 0.7 * self.noise(x, y, 12.0) + 0.5 * self.noise(x, y, 27.0)

    def __call__(self, x, y):
        z = self.base(x, y)
        if self.bites and z > 0.02:
            face = self.bite(x, y)
            blend = max(0.0, 0.05 - abs(z - face)) / 0.05  # the edge of a cut in loose material crumbles
            z = min(z, face) - blend * blend * 0.0125
        z += self.lumps * self.lumpy(x, y) * (0.4 + 0.6 * min(1.0, max(0.0, z * 8)))
        z += 0.010 * self.noise(x, y, 3.1, 5) * math.exp(-max(0.0, z) * 12)  # spilled a little further here and there
        for sx, sy, turn in self.steps:
            c, s = math.cos(turn), math.sin(turn)
            u, v = ((x - sx) * c + (y - sy) * s) / 0.055, (-(x - sx) * s + (y - sy) * c) / 0.145
            ring = math.sqrt(u * u + v * v)
            if ring < 2.2:
                z += -0.045 * math.exp(-(ring**4)) + 0.014 * math.exp(-((ring - 1.35) ** 2) * 9)
        return z

    def fresh(self, x, y):
        """Whether the surface here was cut open lately and is still damp."""
        return bool(self.bites) and self.base(x, y) > max(0.05, self.bite(x, y) + 0.02)


def relief(pile, mat, model, step):
    """The surface of a pile as a grid, left out where it runs into the ground."""
    (hx, hy), bm = pile.HALF, bmesh.new()
    nx, ny = round(2 * hx / step), round(2 * hy / step)
    spots = [[(hx * (2 * i / nx - 1), hy * (2 * j / ny - 1)) for i in range(nx + 1)] for j in range(ny + 1)]
    heights = [[pile(x, y) for x, y in row] for row in spots]
    marks = bm.faces.layers.int.new("edge")
    made = {}

    def vert(i, j):
        if (i, j) not in made:
            made[i, j] = bm.verts.new((*spots[j][i], heights[j][i]))
        return made[i, j]

    for j in range(ny):
        for i in range(nx):
            square = ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1))
            if max(heights[b][a] for a, b in square) > -0.09:
                face = bm.faces.new([vert(a, b) for a, b in square])
                face[marks] = 1 if pile.fresh(*spots[j][i]) else 0
    model.add(bm, mat)


def scattered(rng, pile, count, sizes, spread=1.45):
    """Places for loose stones: thick on the slopes, thinning out over the ground around the foot."""
    places = []
    while len(places) < count:
        x, y = rng.uniform(-pile.HALF[0], pile.HALF[0]), rng.uniform(-pile.HALF[1], pile.HALF[1])
        z = pile(x, y)
        if z < 0.03 and rng.random() > 0.55 * math.exp(-3.5 * max(0.0, math.hypot(x / 1.1, y) - spread)):
            continue
        size = sizes[0] + (sizes[1] - sizes[0]) * rng.random() ** 3
        axis = Vector((rng.gauss(0, 1), rng.gauss(0, 1), rng.gauss(0, 1) + 0.01))
        spin = Matrix.Rotation(rng.uniform(0, TAU), 4, axis)
        places.append(Matrix.Translation((x, y, max(z, 0.0) + size * 0.12)) @ spin @ Matrix.Scale(size, 4))
    return places


def shovel(model, foot, turn):
    """A shovel left standing in the heap at `foot`."""
    at = Matrix.Translation(foot) @ Matrix.Rotation(turn, 4, "Z") @ Matrix.Rotation(math.radians(-24), 4, "X")
    model.add(sweep([(0, 0, 0.10), (0.004, 0, 0.45), (-0.002, 0, 0.80), (0, 0, 1.10)], 0.0165, 10), "site handle", at=at)
    model.add(lathe([(0.021, 0.02), (0.019, 0.24)], 10, "z"), "site rust", at=at)
    rings = []
    for z, wide in ((-0.26, 0.10), (-0.18, 0.115), (0.0, 0.12), (0.045, 0.10), (0.07, 0.03)):
        curve = [(wide * k / 3, 0.030 * (k / 3) ** 2) for k in range(-3, 4)]
        rings.append([(x, y, z) for x, y in curve] + [(x, y + 0.004, z) for x, y in curve[::-1]])
    model.add(loft(rings), "site rust", at=at)


def heap(m, seed, kind="sand"):
    """A tipped heap about 3.2 m wide and 1.2 m high of "sand", "gravel" or "soil"."""
    col = kit.asset(f"heap {kind} {seed}")
    rng = random.Random(seed)
    pile = Pile(rng, kind)
    model = Model(col, f"Heap of {kind}", m)
    relief(pile, f"site {kind}", model, 0.036 if kind == "gravel" else 0.027)
    if kind == "sand":
        x, y, _ = pile.bites[1]
        shovel(model, (x + 0.12, y + 0.42, pile(x + 0.12, y + 0.42)), 0.35)
    model.finish(sharp=80)
    # Loose pieces: material, then (count, sizes, detail) from small to large; detail 0 is a sharp chip
    grain, groups = {
        "sand": ("site soil", ((110, (0.008, 0.030), 1),)),
        "gravel": ("site stone", ((5200, (0.024, 0.066), 0),)),
        "soil": ("site soil", ((420, (0.015, 0.050), 1), (60, (0.050, 0.150), 2))),
    }[kind]
    pieces = Model(col, f"Loose {kind}", m)
    for count, sizes, detail in groups:
        places = scattered(rng, pile, count, sizes)
        for k in range(16):
            shape = lump(rng, 1.0, detail, 0.42 if detail == 1 else 0.30) if detail else chip(rng)
            pieces.stamp(shape, grain, places[k::16])
    pieces.finish(sharp=20 if kind == "gravel" else 80)
    return col


def board(model, rng, centre, size, mat, turn=0.0, bow=0.006, twist=0.0):
    """A plank or sheet along x that has moved a little: bowed, twisted, not quite straight."""
    long, wide, thick = size
    crook, phase = rng.uniform(-bow, bow), rng.uniform(-0.4, 0.4)
    rings = []
    for i in range(9):
        t = 2 * i / 8 - 1
        lift, aside = bow * ((t + phase) ** 2 - 0.4), crook * (t * t - 0.4)
        roll = twist * t
        c, s = math.cos(roll), math.sin(roll)
        ring = [(-wide / 2, -thick / 2), (wide / 2, -thick / 2), (wide / 2, thick / 2), (-wide / 2, thick / 2)]
        rings.append([(t * long / 2, y * c - z * s + aside, y * s + z * c + lift) for y, z in ring])
    at = Matrix.Translation(centre) @ Matrix.Rotation(turn, 4, "Z")
    model.add(loft(rings), mat, 0.0025, at=at)


def planks(m, seed):
    """Shuttering plywood on bearers with planks and battens on top, about 3.2 x 1.4 x 0.6 m."""
    col = kit.asset(f"planks {seed}")
    rng = random.Random(seed)
    model = Model(col, "Boards", m)
    for x in (-0.95, 0.02, 0.98):
        board(model, rng, (x, 0, 0.04), (1.34, 0.09, 0.08), "site pallet", math.pi / 2 + rng.gauss(0, 0.03), 0.002)
    z = 0.082
    for i in range(15):
        thick = rng.choice((0.012, 0.018, 0.018))
        slid = rng.uniform(0.05, 0.13) * rng.choice((-1, 1)) if rng.random() < 0.25 else 0.0
        size = (2.44, 1.22, thick) if rng.random() < 0.8 else (rng.uniform(1.7, 2.3), 1.20, thick)  # some were cut
        spot = (rng.gauss(slid, 0.014), rng.gauss(0, 0.014), z + thick / 2)
        board(model, rng, spot, size, "site film" if i > 12 else "site ply", rng.gauss(0, 0.009), 0.004)
        z += thick + rng.uniform(0.0005, 0.005)
    z = loose_planks(model, rng, z + 0.004)
    # Offcuts: one leaning on the stack, two dropped in front of it
    lean = Matrix.Translation((0.80, -0.925, 0.0)) @ Matrix.Rotation(math.radians(65), 4, "X")
    lean = lean @ Matrix.Rotation(math.radians(-14), 4, "Z")
    model.add(prism([(-0.21, 0), (0.21, 0.02), (0.20, 0.60), (-0.22, 0.58)], 0, 0.018, "z"), "site film", 0.002, at=lean)
    board(model, rng, (-0.74, -0.86, 0.012), (0.72, 0.16, 0.022), "site plank", 0.32, 0.004)
    board(model, rng, (-0.52, -0.80, 0.036), (0.46, 0.10, 0.024), "site plank", -0.45, 0.003)
    model.finish()
    return col


def loose_planks(model, rng, z):
    """Planks of all lengths thrown on the plywood, battens across them. Returns the new height."""
    for layer, count in enumerate((5, 5, 3)):
        y = -0.52 + (0.03 if layer == 1 else 0.0) + (0.24 if layer == 2 else 0)
        for _ in range(count):
            wide = rng.choice((0.15, 0.20, 0.20, 0.225))
            spot = (rng.uniform(-0.18, 0.22), y + wide / 2, z + 0.018)
            turn = rng.gauss(0, 0.012 + 0.02 * layer)
            size = (rng.uniform(2.3, 3.35), wide, rng.uniform(0.028, 0.038))
            board(model, rng, spot, size, "site plank", turn, 0.009, rng.gauss(0, 0.025))
            y += wide + rng.uniform(0.004, 0.045)
        z += 0.037
    for y, turn, lift in ((0.02, 0.21, 0.0), (0.17, 0.10, 0.0), (0.10, -0.09, 0.052)):
        spot = (rng.uniform(-0.2, 0.3), y, z + 0.027 + lift)
        board(model, rng, spot, (rng.uniform(1.7, 2.7), 0.075, 0.05), "site plank", turn, 0.012, 0.04)
    return z


def heaped(count, r, flat=1.35):
    """Centres of `count` round bars lying in a tied bundle: (y, z) with the lowest bar on z = 0."""
    rows = range(-14, 15)
    lattice = [((i + 0.5 * (k % 2)) * 2.08 * r, k * 1.80 * r) for k in rows for i in rows]
    chosen = sorted(lattice, key=lambda c: (c[0] / flat) ** 2 + c[1] ** 2 + 1e-6 * c[0])[:count]
    lowest = min(z for _, z in chosen)
    return [(y, z - lowest + r) for y, z in chosen]


def rebar(m, seed):
    """Three wired bundles of ribbed bars, 6 m long, on bearers; one is of long bars bent double."""
    col = kit.asset(f"rebar {seed}")
    rng = random.Random(seed)
    model, wood = Model(col, "Bars", m), Model(col, "Bar bearers", m)
    bed = 0.078
    for x in (-2.15, 0.12, 2.25):
        board(wood, rng, (x, 0, bed / 2), (1.35, 0.10, bed), "site pallet", math.pi / 2 + rng.gauss(0, 0.04), 0.002)
    wood.finish()
    stations = [-3.0 + 0.6 * i for i in range(11)]

    def rest(x):
        """How far bars hang between and beyond the bearers."""
        span = 0.010 * math.sin(math.pi * (x + 2.15) / 2.2) ** 2 if abs(x) < 2.25 else 0.0
        return bed - span - 0.045 * max(0.0, abs(x) - 2.25) ** 2

    for y0, r, count, double in ((-0.40, 0.008, 46, False), (0.0, 0.0063, 34, True), (0.38, 0.0105, 27, False)):
        spots = heaped(count if not double else 2 * count, r)
        rng.shuffle(spots)
        high = max(z for _, z in spots)
        drift = [Vector((rng.uniform(0, 99), rng.uniform(0, 99), 0)) for _ in spots]
        skew = rng.gauss(0, 0.012)

        def line(i, shift, a=0, b=11):
            y, z = spots[i]
            out = []
            for x in stations[a:b]:
                stray = 0.5 + 0.9 * max(0.0, abs(x) - 2.4)  # the bundle opens at its ends
                dy = noise.noise(drift[i] + Vector((0, 0, x * 0.45))) * 0.020 * stray
                dz = abs(noise.noise(drift[i] + Vector((5, 0, x * 0.45)))) * 0.012 * stray
                out.append(Vector((x + shift, y0 + y * (1 + 0.25 * max(0.0, abs(x) - 2.4)) + dy + x * skew, rest(x) + z + dz)))
            return out

        if double:
            for i in range(count):
                there, back = line(2 * i, 0.0), line(2 * i + 1, 0.0)
                reach = rng.uniform(0.02, 0.22)
                p, q = there[0], back[0]
                nose = (p + q) / 2 + Vector((-reach - 0.05, 0, rng.uniform(-0.01, 0.03)))
                swell = (q - p).normalized() * rng.uniform(0.02, 0.05)
                loop = arch(p, p + Vector((-reach, 0, 0)) - swell, nose + (p - q) * 0.6, nose, 5)[1:]
                loop += arch(nose, nose + (q - p) * 0.6, q + Vector((-reach, 0, 0)) + swell, q, 5)[1:-1]
                there[-1].x += rng.gauss(-0.02, 0.05)
                back[-1].x += rng.gauss(0.0, 0.05)
                model.pipe(there[::-1] + loop + back, r, "site bar", 6)
        else:
            for i in range(count):
                shift = rng.gauss(0, 0.035) + (rng.uniform(-0.25, 0.25) if rng.random() < 0.12 else 0.0)
                model.pipe(line(i, shift), r, "site bar", 7)
        wide = max(y for y, _ in spots) + r
        for x in (-2.55, -1.15, 0.75, 1.9, 2.65):  # binding wire
            x += rng.uniform(-0.12, 0.12)
            ring_ = []
            for k in range(17):
                t = TAU * k / 16
                ring_.append((x + 0.02 * math.sin(t), y0 + x * skew + (wide + 0.006) * math.cos(t), rest(x) + high / 2 + 0.004 + (high / 2 + 0.010) * math.sin(t)))
            model.pipe(ring_, 0.003, "site bolt", 5)
            tail = Vector(ring_[5])
            bend = Vector((rng.uniform(-0.04, 0.04), -0.025, 0.012))
            model.pipe([tail, tail + bend, tail + bend * 2.2 - Vector((0, 0, 0.022))], 0.0025, "site bolt", 5)
    for _ in range(6):  # odd bars thrown across the bundles, and two that rolled off
        turn, x, y = rng.uniform(-0.10, 0.10), rng.uniform(-0.6, 0.6), rng.uniform(-0.25, 0.25)
        half, high = rng.uniform(1.6, 2.8), bed + 0.115 + rng.uniform(0, 0.02)
        way = [Vector((x + s * half, y + s * half * turn, high - 0.035 * abs(s) ** 3)) for s in (-1, -0.5, 0, 0.5, 1)]
        model.pipe(way, rng.choice((0.006, 0.008)), "site bar", 7)
    for y, turn in ((-0.80, 0.03), (-0.92, -0.06)):
        way = [Vector((s * 1.9 + 0.4, y + s * turn, 0.010 + 0.006 * s * s)) for s in (-1, -0.4, 0.3, 1)]
        model.pipe(way, 0.008, "site bar", 7)
    model.finish(sharp=75)
    return col


# --- Small things ----------------------------------------------------------------------------------


def drum(m):
    """A 200 litre blue plastic drum, cut open at the top and full of water; 0.6 m wide, 0.93 m high."""
    col = kit.asset("drum")
    model = Model(col, "Water drum", m)
    hoop = [(0.2885, -0.030), (0.294, -0.020), (0.302, -0.012), (0.302, 0.012), (0.294, 0.020), (0.2885, 0.030)]
    wall = [(0.255, 0.0), (0.276, 0.006), (0.287, 0.024), (0.288, 0.14)]
    for z in (0.31, 0.62):
        wall += [(r, z + dz) for r, dz in hoop] + [(0.288, z + 0.14)]
    wall += [(0.288, 0.80), (0.283, 0.85), (0.272, 0.878), (0.270, 0.893), (0.279, 0.900), (0.280, 0.922), (0.274, 0.930)]
    wall += [(0.264, 0.926), (0.262, 0.89), (0.270, 0.86), (0.281, 0.82), (0.281, 0.60)]
    shell_ = lathe(wall, 56, "z")
    for v in shell_.verts:  # knocked out of round by years of use
        dent = 0.010 * noise.noise(Vector((v.co.x * 3, v.co.y * 3, v.co.z * 2.2)))
        v.co.x *= 1.012 + dent
        v.co.y *= 0.990 + dent
    model.add(shell_, "site blue")
    model.pane([(0.262 * math.cos(TAU * i / 40), 0.258 * math.sin(TAU * i / 40), 0.893) for i in range(40)], "site water")
    model.finish(sharp=60)
    return col


def cone(m):
    """A road cone, 0.75 m high on a 0.42 m base, with two reflective bands."""
    col = kit.asset("cone")
    model = Model(col, "Road cone", m)
    base = rounded([(-0.21, -0.21, 0.05), (0.21, -0.21, 0.05), (0.21, 0.21, 0.05), (-0.21, 0.21, 0.05)], 4)
    model.add(crown(base, [(0.0, 0.004), (0.004, 0.0), (0.024, 0.0), (0.032, 0.010), (0.036, 0.045)]), "site cone")

    def radius(z):
        return 0.148 - (z - 0.03) * 0.165

    skirt = [(0.160, 0.030), (0.151, 0.045), (radius(0.07), 0.07), (radius(0.40), 0.40), (radius(0.735), 0.735), (radius(0.75) - 0.003, 0.742)]
    model.add(lathe([*skirt, (radius(0.75) - 0.010, 0.738), (radius(0.75) - 0.012, 0.60)], 40, "z"), "site cone")
    for low, high in ((0.27, 0.41), (0.52, 0.61)):
        sleeve = [(radius(low), low), (radius(low) + 0.0025, low + 0.001), (radius(high) + 0.0025, high - 0.001), (radius(high), high)]
        model.add(lathe(sleeve, 40, "z"), "site band")
    model.finish(sharp=60)
    return col


def barricade(m, length=2.0):
    """A red and white site barrier on two trestles, 1.05 m high."""
    col = kit.asset(f"barricade {length:.2f}")
    rng = random.Random(round(length * 100))
    model = Model(col, "Barricade", m)
    lean = math.radians(13)
    for z, sag, tip in ((0.94, 0.006, 0.010), (0.56, -0.004, -0.014)):
        y = -0.26 + z * math.tan(lean) - 0.03
        at = Matrix.Translation((rng.uniform(-0.01, 0.01), y, z)) @ Matrix.Rotation(-lean, 4, "X") @ Matrix.Rotation(tip, 4, "Y")
        rings = []
        for i in range(9):
            t = 2 * i / 8 - 1
            bend = sag * (1 - t * t)
            rings.append([(t * length / 2, a + bend * 1.5, b + bend) for a, b in ((-0.011, -0.10), (0.011, -0.10), (0.011, 0.10), (-0.011, 0.10))])
        model.add(loft(rings), "site stripes", 0.003, at=at)
        for x in (-length / 2 + 0.17, length / 2 - 0.17):
            for dz in (-0.055, 0.055):
                model.bolts(at @ Vector((x, -0.011, dz)), (0, -1, 0), 0, 1, 0.013, "site bolt", 0.010)
    for x in (-length / 2 + 0.17, length / 2 - 0.17):  # trestles of angle iron
        top = (x, 0.0, 1.06)
        for y in (-0.26, 0.26):
            foot = (x + rng.uniform(-0.01, 0.01), y, 0.0)
            model.add(prism([(-0.02, -0.02), (0.02, -0.02), (0.02, -0.015), (-0.015, -0.015), (-0.015, 0.02), (-0.02, 0.02)], 0, (Vector(top) - Vector(foot)).length, "z"), "site rust", at=aim(foot, top))
        model.box(x - 0.02, x + 0.02, -0.21, 0.21, 0.20, 0.205, "site rust", 0)
    model.box(-length / 2 + 0.17, length / 2 - 0.17, 0.19, 0.195, 0.24, 0.28, "site rust", 0.001)
    # A battery lamp at one end
    x = length / 2 - 0.17
    model.box(x - 0.05, x + 0.05, -0.035, 0.035, 1.05, 1.14, "site trim", 0.010, 2)
    lens = [(0.012, -0.050), (0.030, -0.046), (0.034, -0.042), (0.048, -0.038), (0.052, -0.033), (0.064, -0.028)]
    model.turned([*lens, *((r, -a) for r, a in reversed(lens))], (x, 0, 1.205), "site orange", n=26)
    model.turned([(0.062, -0.030), (0.076, -0.028), (0.076, 0.028), (0.062, 0.030)], (x, 0, 1.205), "site trim", n=26)
    model.finish()
    return col


def barrow(m):
    """A steel wheelbarrow standing on its legs, wheel towards -x, 1.45 m long."""
    col = kit.asset("barrow")
    model = Model(col, "Wheelbarrow", m)
    x, z = -0.56, 0.195
    tyre = [(0.120, -0.020), (0.135, -0.036), (0.165, -0.040), (0.186, -0.030), (0.195, -0.010)]
    model.turned([*tyre, *((r, -a) for r, a in reversed(tyre))], (x, 0, z), "site rubber", n=36)
    model.turned([(0.030, -0.050), (0.030, -0.018), (0.110, -0.012), (0.126, -0.026), (0.126, 0.026), (0.110, 0.012), (0.030, 0.018), (0.030, 0.050)], (x, 0, z), "site frame", n=28)
    model.tube((x, -0.11, z), (x, 0.11, z), 0.010, "site bolt", 10)
    for side in (-1, 1):
        rail = bent([(x, side * 0.085, z), (-0.30, side * 0.150, 0.31), (0.34, side * 0.235, 0.385), (0.90, side * 0.275, 0.60)], 0.12)
        model.pipe(rail, 0.0165, "site frame", 12)
        model.pipe([(0.775, side * 0.266, 0.552), (0.905, side * 0.2755, 0.602)], 0.021, "site rubber", 12)
        leg = bent([(0.10, side * 0.205, 0.355), (0.20, side * 0.245, 0.016), (0.40, side * 0.250, 0.016), (0.50, side * 0.250, 0.445)], 0.07)
        model.pipe(leg, 0.0135, "site frame", 10)
    model.tube((0.30, -0.247, 0.10), (0.30, 0.247, 0.10), 0.010, "site frame", 8)
    model.tube((0.16, -0.21, 0.345), (0.16, 0.21, 0.345), 0.012, "site frame", 8)

    def pan(x0, x1, y, z, r):
        return [(a, b, z) for a, b in rounded([(x0, -y, r), (x1, -y, r), (x1, y, r), (x0, y, r)], 5)]

    outside = [pan(-0.30, 0.24, 0.175, 0.350, 0.06), pan(-0.33, 0.265, 0.195, 0.362, 0.07), pan(-0.47, 0.33, 0.265, 0.500, 0.08), pan(-0.60, 0.40, 0.325, 0.620, 0.09)]
    inside = [pan(-0.594, 0.394, 0.319, 0.620, 0.088), pan(-0.465, 0.325, 0.260, 0.500, 0.078), pan(-0.325, 0.260, 0.190, 0.367, 0.068)]
    tub = loft(outside + inside)
    for v in tub.verts:  # a dented pan
        v.co += Vector((0.4, 1, 0.5)) * (0.016 * noise.noise(v.co * 3.1 + Vector((3, 0, 0))))
    model.add(tub, "site tub")
    rim = [Vector(p) + Vector((0.4, 1, 0.5)) * (0.016 * noise.noise(Vector(p) * 3.1 + Vector((3, 0, 0)))) for p in outside[-1]]
    model.pipe([*rim, rim[0]], 0.010, "site tub", 8)
    # Mortar left in the pan
    rest = [pan(-0.33, 0.255, 0.188, 0.386, 0.06)]
    for k, (reach, lift) in enumerate(((1.0, 0.0), (0.80, 0.020), (0.52, 0.036), (0.24, 0.044))):
        layer = pan(-0.392 * reach - 0.02 * (1 - reach), 0.285 * reach, 0.223 * reach, 0.440 + lift, 0.07 * reach)
        rest.append([Vector(q) + Vector((0, 0, 0.018 * noise.noise(Vector(q) * 9 + Vector((k, 0, 0))))) for q in layer])
    model.add(loft(rest), "site mortar")
    model.finish(sharp=55)
    return col


# --- Mixer -----------------------------------------------------------------------------------------

TILT = math.radians(24)  # how far the mouth of the bowl points up
TRUNNION = Vector((0.0, 0.0, 1.42))  # the bowl and its yoke swing around this point
BOWL_AT = Matrix.Translation(TRUNNION) @ Matrix.Rotation(math.pi + TILT, 4, "Y")  # +x: out of the mouth


def finer(line, step):
    """An open line with extra points, so that dents have something to bend."""
    out = [Vector(line[0])]
    for a, b in zip(line, line[1:]):
        a, b = Vector(a), Vector(b)
        parts = max(1, round((b - a).length / step))
        out += [a.lerp(b, k / parts) for k in range(1, parts + 1)]
    return [tuple(p) for p in out]


def dent(bm, amount, scale, seed=0.0):
    """Knocks a sheet-metal part a little out of shape."""
    for v in bm.verts:
        p = v.co * scale + Vector((seed, seed * 0.7, 3.1))
        v.co += Vector((noise.noise(p), noise.noise(p + Vector((9, 0, 0))), noise.noise(p + Vector((0, 9, 0))))) * amount
    return bm


def ring(centre, radius, axis="y", n=32):
    """A closed circle of points around an axis."""
    at = AXES[axis]
    turns = [TAU * k / n for k in range(n + 1)]
    return [Vector(centre) + Vector(at(radius * math.cos(t), radius * math.sin(t), 0)) for t in turns]


def road_wheel(model, centre, r, half, rim_mat):
    """A small pneumatic tyre on a pressed steel disc, axle along y."""
    side = [(r * 0.62, 0.62), (r * 0.70, 0.92), (r * 0.85, 1.0), (r * 0.95, 0.84), (r * 0.99, 0.55), (r, 0.40)]
    tyre = [(a, -b * half) for a, b in side] + [(r * 0.975, -0.36 * half), (r * 0.975, -0.12 * half), (r, -0.08 * half)]
    model.turned(tyre + [(a, -b) for a, b in reversed(tyre)], centre, "site rubber", n=36)
    disc = [(r * 0.06, 0.92), (r * 0.15, 0.88), (r * 0.17, 0.30), (r * 0.30, 0.16), (r * 0.44, 0.22), (r * 0.52, 0.40), (r * 0.56, 0.72), (r * 0.65, 0.78)]
    model.turned([(a, -b * half) for a, b in disc] + [(a, b * half) for a, b in reversed(disc)], centre, rim_mat, n=28)
    for side_ in (-1, 1):
        x, y, z = centre
        model.bolts((x, y + side_ * half * 0.17, z), (0, side_, 0), r * 0.34, 5, 0.013, "site bolt", 0.018)


def mixer_bowl(model, rng):
    """The double-cone bowl with its ring gear, in its own frame: x runs from the bottom out of the mouth."""
    outside = [(0.06, -0.755), (0.20, -0.755), (0.222, -0.740), (0.572, -0.330), (0.590, -0.310), (0.590, 0.0), (0.578, 0.022)]
    outside += [(0.325, 0.590), (0.320, 0.600), (0.334, 0.606), (0.338, 0.618), (0.334, 0.632), (0.318, 0.636), (0.304, 0.628)]
    inside = [(0.302, 0.590), (0.556, 0.012), (0.566, -0.300), (0.206, -0.715), (0.05, -0.720)]
    bowl = lathe(finer(outside, 0.09) + finer(inside, 0.25), 52, "x")
    model.add(dent(bowl, 0.011, 3.4, 5.0), "site bowl")
    teeth, count = [], 76
    for i in range(count):
        for t, r in ((-0.30, 0.612), (-0.15, 0.642), (0.15, 0.642), (0.30, 0.612)):
            a = TAU * (i + t) / count
            teeth.append((r * math.cos(a), r * math.sin(a)))
    hole = [tuple(Vector(q).normalized() * 0.583) for q in teeth]
    model.add(frame(teeth, hole, -0.265, -0.205, "x"), "site track")
    model.turned([(0.584, -0.195), (0.606, -0.19), (0.606, -0.165), (0.584, -0.16)], (0, 0, 0), "site bowl", "x", 52)
    for u in (-0.105, -0.045):  # the welded joint between the two halves
        model.turned([(0.585, u - 0.012), (0.612, u - 0.010), (0.612, u + 0.010), (0.585, u + 0.012)], (0, 0, 0), "site bowl", "x", 52)
    model.bolts((-0.033, 0, 0), (1, 0, 0), 0.601, 22, 0.010, "site bolt", 0.012)
    lean = math.atan2(0.578 - 0.325, 0.590 - 0.022)  # the slope of the front cone
    for i in range(3):  # bolts that hold the paddles
        for u, r in ((0.16, 0.518), (0.34, 0.438)):
            a = TAU * i / 3 + 0.5 + u
            out = Vector((math.sin(lean), math.cos(lean) * math.cos(a), math.cos(lean) * math.sin(a)))
            model.bolts((u, r * math.cos(a), r * math.sin(a)), out, 0.028, 2, 0.014, "site bolt")
    for i in range(3):  # paddles: twisted plates inside
        a = TAU * i / 3 + 0.9
        plate_ = [(-0.25, 0.54), (0.40, 0.38), (0.36, 0.24), (-0.20, 0.36)]
        model.add(prism(plate_, -0.006, 0.006), "site tub", at=Matrix.Rotation(a, 4, "X") @ Matrix.Rotation(0.25, 4, "Z"))
    _ = rng


def mixer_yoke(model):
    """The bent tube that carries the bowl, its trunnions and the bearing behind the bowl."""
    model.at = BOWL_AT
    model.pipe(bent([(0.04, -0.70, 0), (-0.90, -0.70, 0), (-0.90, 0.70, 0), (0.04, 0.70, 0)], 0.30, 8), 0.047, "site green", 14)
    model.turned([(0.05, -0.975), (0.11, -0.965), (0.125, -0.90), (0.125, -0.85), (0.085, -0.82), (0.085, -0.75)], (0, 0, 0), "site green", "x", 24)
    model.bolts((-0.965, 0, 0), (-1, 0, 0), 0.085, 6, 0.012, "site bolt")
    for side in (-1, 1):
        model.turned([(0.085, side * 0.66), (0.085, side * 0.745)], (0, 0, 0), "site green", n=20)
        model.turned([(0.036, side * 0.70), (0.036, side * 0.96)], (0, 0, 0), "site bolt", n=16)
    model.at = Matrix()


def mixer_stand(model):
    """Two trestles with the bearings, and the hand wheel that tips the bowl."""
    top = TRUNNION.z
    for y in (-0.82, 0.82):
        for x in (-0.36, 0.36):
            foot, head = Vector((x, y, 0.60)), Vector((x * 0.16, y, top - 0.05))
            angle = [(-0.03, -0.03), (0.03, -0.03), (0.03, -0.022), (-0.022, -0.022), (-0.022, 0.03), (-0.03, 0.03)]
            model.add(prism(angle, 0, (head - foot).length, "z"), "site green", 0.0015, at=aim(foot, head))
        model.box(-0.225, 0.225, y - 0.024, y - 0.018, 0.93, 0.98, "site green", 0.001)
        housing = round_end((0, top), 0.085, 0, 180, 10) + [(-0.085, top - 0.07), (-0.13, top - 0.07), (-0.13, top - 0.10)]
        model.prism([*housing, (0.13, top - 0.10), (0.13, top - 0.07), (0.085, top - 0.07)], y - 0.04, y + 0.04, "site green", 0.006)
        for x in (-0.108, 0.108):
            model.bolts((x, y, top - 0.07), (0, 0, 1), 0, 1, 0.014, "site bolt", 0.02)
    # A toothed quadrant on the trunnion, moved by a pinion on the shaft of the hand wheel
    sector = [(0.0, top - 0.09), (0.09, top - 0.09)]
    for i in range(15):
        for t, r in ((-0.28, 0.335), (-0.12, 0.360), (0.12, 0.360), (0.28, 0.335)):
            a = math.radians(-58 + 116 * (i + 0.5 + t) / 15)
            sector.append((r * math.cos(a), top + r * math.sin(a)))
    model.prism([*sector, (0.09, top + 0.09), (0.0, top + 0.09), (-0.07, top)], -0.925, -0.905, "site green", 0.002)
    hub = Vector((0.405, 0, top))
    model.turned([(0.045, -0.935), (0.045, -0.895)], hub, "site track", n=12)
    model.turned([(0.018, -1.09), (0.018, -0.79)], hub, "site bolt", n=12)
    model.prism(strap((hub.x, hub.z), (0.215, 0.98), 0.045, 0.03), -0.86, -0.845, "site green", 0.003)
    hand_wheel(model, Vector((hub.x, -1.06, hub.z)), 0.37)


def hand_wheel(model, centre, r):
    """A cast wheel with dished spokes, polished where it is held."""
    model.pipe(ring(centre, r, n=40), 0.017, "site green", 10)
    model.turned([(0.045, -0.03), (0.055, -0.01), (0.055, 0.03), (0.04, 0.05)], centre, "site green", n=18)
    for i in range(5):
        a = TAU * i / 5 + 0.35
        out = Vector((math.cos(a), 0, math.sin(a)))
        way = [centre + out * 0.04, centre + out * 0.15 + Vector((0, 0.030, 0)), centre + out * r]
        model.pipe(spline(way, 4), 0.012, "site green", 8)
    model.tube(centre + Vector((r * 0.80, 0, r * 0.60)), centre + Vector((r * 0.80, -0.13, r * 0.60)), 0.014, "site trim", 10)


def mixer_chassis(model):
    """Channel rails on four small wheels, with a tow bar at the engine end."""
    channel = [(0, 0), (0.05, 0), (0.05, 0.009), (0.009, 0.009), (0.009, 0.091), (0.05, 0.091), (0.05, 0.10), (0, 0.10)]
    for side in (-1, 1):  # the open side of each rail faces outwards
        outline = [(side * (0.38 + a), 0.50 + b) for a, b in channel]
        model.prism(outline, -0.86, 1.80, "site green", 0.0015, axis="x")
    for x in (-0.82, 0.42, 1.76):
        model.box(x - 0.03, x + 0.03, -0.38, 0.38, 0.51, 0.59, "site green", 0.003)
    for x in (-0.36, 0.36):  # outriggers under the trestles
        model.box(x - 0.035, x + 0.035, -0.86, 0.86, 0.60, 0.66, "site green", 0.004)
    for x in (-0.60, 1.42):
        model.tube((x, -0.60, 0.30), (x, 0.60, 0.30), 0.028, "site bolt", 12)
        for side in (-1, 1):
            road_wheel(model, (x, side * 0.60, 0.30), 0.30, 0.085, "site green")
            model.prism([(x - 0.10, 0.50), (x + 0.10, 0.50), (x + 0.045, 0.28), (x - 0.045, 0.28)], *sorted((side * 0.39, side * 0.402)), "site green", 0.002)
    for side in (-1, 1):
        model.pipe([(1.78, side * 0.30, 0.55), (2.36, side * 0.03, 0.50)], 0.026, "site green", 10)
    model.pipe(ring((2.45, 0, 0.495), 0.055, "z", 20), 0.016, "site bolt", 8)
    model.pipe([(2.20, 0, 0.51), (2.23, 0, 0.02)], 0.020, "site green", 10)
    model.box(2.16, 2.30, -0.07, 0.07, 0.0, 0.02, "site green", 0.003)


def mixer_engine(model):
    """A single-cylinder diesel under a sheet-metal cover, with its belt guard, exhaust and shaft."""
    x0, x1, half, roof = 1.02, 1.72, 0.37, 1.34
    model.box(x0 - 0.02, x1 + 0.02, -half - 0.02, half + 0.02, 0.60, 0.635, "site green", 0.004)
    shape = rounded([(x0, 0.635), (x1, 0.635), (x1, roof - 0.03, 0.06), (x0, roof, 0.06)])
    model.add(dent(prism(shape, -half, half), 0.006, 3.0, 2.0), "site green", 0.012, 2)
    louvres(model, x0 + 0.30, x1 - 0.07, 0.98, 1.22, -half - 0.003, 7)
    door = rounded([(x0 + 0.265, 0.68, 0.02), (x1 - 0.035, 0.68, 0.02), (x1 - 0.035, 1.27, 0.03), (x0 + 0.265, 1.27, 0.03)])
    model.add(frame(door, inset(door, 0.006), -half - 0.0025, -half + 0.01), "site void", 0)
    for z in (0.78, 1.16):
        model.tube((x0 + 0.262, -half - 0.006, z - 0.035), (x0 + 0.262, -half - 0.006, z + 0.035), 0.010, "site bolt", 8)
    model.box(x1 - 0.085, x1 - 0.055, -half - 0.022, -half, 0.84, 0.92, "site bolt", 0.004)
    guard = strap((x0 + 0.13, 0.96), (0.80, 0.80), 0.19, 0.11, 12)
    model.prism(guard, -half - 0.10, -half - 0.012, "site green", 0.010, 2)
    model.prism(inset(guard, 0.03), -half - 0.104, -half - 0.09, "site green", 0.003)
    model.tube((0.80, -half - 0.08, 0.80), (0.80, 0.30, 0.80), 0.022, "site bolt", 12)
    model.box(0.74, 0.86, 0.02, 0.20, 0.60, 0.88, "site green", 0.012)
    x, y = x1 - 0.20, 0.12
    model.turned([(0.022, roof - 0.04), (0.022, roof + 0.06), (0.052, roof + 0.075), (0.052, roof + 0.27), (0.02, roof + 0.285)], (x, y, 0), "site rust", "z", 18)
    model.pipe(bent([(x, y, roof + 0.28), (x, y, roof + 0.40), (x + 0.09, y, roof + 0.44)], 0.05), 0.019, "site rust", 10)
    model.turned([(0.045, roof - 0.02), (0.045, roof + 0.022), (0.038, roof + 0.03)], (x0 + 0.20, -0.10, 0), "site trim", "z", 16)
    for y, lean in ((-0.80, 0.10), (-0.74, -0.04)):  # levers for the hopper and the clutch
        foot = Vector((0.66, y, 0.62))
        head = foot + Vector((lean, 0, 0.62))
        model.tube(foot, head, 0.010, "site bolt", 8)
        model.add(lathe([(0.006, -0.028), (0.022, -0.016), (0.022, 0.016), (0.006, 0.028)], 12, "z"), "site trim", at=Matrix.Translation(head))
    model.box(0.60, 0.72, -0.86, -0.36, 0.60, 0.625, "site green", 0.003)


# The loading hopper, lowered: floor line, upper edge and half width from the lip to the throat
SCOOP_FLOOR = [(-2.12, 0.012), (-1.82, 0.014), (-1.48, 0.045), (-1.24, 0.20), (-1.06, 0.50), (-0.93, 0.84)]
SCOOP_EDGE = [(-2.06, 0.34), (-1.80, 0.53), (-1.50, 0.82), (-1.28, 1.02), (-1.11, 1.15), (-0.98, 1.22)]
SCOOP_WIDTH = [(0.60, 0.665), (0.60, 0.665), (0.56, 0.625), (0.475, 0.54), (0.36, 0.42), (0.27, 0.32)]


def mixer_hopper(model):
    """The hopper that is filled at ground level and lifted to the mouth of the bowl by two rams."""
    stations = list(zip(*(spline(line, 4) for line in (SCOOP_FLOOR, SCOOP_EDGE, SCOOP_WIDTH))))

    def section(floor, edge, width, out=0.0, wall=0.012):
        """The U-shaped ring of sheet metal at one station, `out` metres larger than the hopper."""
        up = (edge - floor).normalized()
        low, high = floor - up * out, edge
        a, b = width.x + out, width.y + out
        points = [(low, -b, high), (low, -a, low), (low, a, low), (low, b, high)]
        inner = floor + up * wall
        points += [(low, b - wall - out, high), (low, a - wall - out, inner), (low, -a + wall + out, inner), (low, -b + wall + out, high)]
        return [(q.x, y, q.y) for _, y, q in points]

    skin = loft([section(*s) for s in stations])
    model.add(dent(skin, 0.010, 2.6, 7.0), "site skip")
    for i in (6, 13):  # welded stiffeners around the outside
        near, far = stations[i], stations[i + 1]
        close = [a.lerp(b, 0.30) for a, b in zip(near, far)]
        model.add(loft([section(*near, 0.022), section(*close, 0.022)]), "site skip", 0.002)
    for side in (-1, 1):
        rim = [(edge.x, side * (width.y + 0.004), edge.y) for _, edge, width in stations]
        model.pipe(rim, 0.015, "site skip", 8)
        # Lifting arm, its pivot on the rail and the ram under it
        arm = strap((-0.42, 0.70), (-1.36, 0.47), 0.055, 0.05)
        model.prism(arm, *sorted((side * 0.735, side * 0.757)), "site green", 0.004)
        model.tube((-0.42, side * 0.38, 0.70), (-0.42, side * 0.79, 0.70), 0.030, "site bolt", 12)
        model.tube((-1.36, side * 0.50, 0.47), (-1.36, side * 0.79, 0.47), 0.024, "site bolt", 12)
        cylinder(model, (-0.16, 0.47), (-0.98, 0.60), side * 0.69, 0.50, 0.036, 0.020, mat="site green")
        model.prism([(-0.22, 0.62), (-0.10, 0.62), (-0.12, 0.43), (-0.20, 0.43)], *sorted((side * 0.73, side * 0.745)), "site green", 0.002)
    lip = [(floor.x - 0.02, y, floor.y) for floor, _, _ in stations[:1] for y in (-0.60, 0.60)]
    model.tube(*lip, 0.016, "site bolt", 8)
    bed = []  # a rest of sand and stone in the bottom
    for floor, edge, width in stations[1:15]:
        up = (edge - floor).normalized()
        row = []
        for k in range(9):
            v = 2 * k / 8 - 1
            lift = 0.05 + 0.10 * (1 - v * v) + 0.05 * noise.noise(Vector((floor.x * 5, v * 3, 2.0)))
            q = floor + up * lift
            row.append((q.x, v * (width.x - 0.004), q.y))
        low = floor + up * 0.004
        bed.append(row + [(low.x, width.x - 0.004, low.y), (low.x, -width.x + 0.004, low.y)])
    model.add(loft(bed), "site mortar")


def mixer(m):
    """A small diesel concrete mixer with a tilting bowl and a loading hopper, 4.6 x 2.1 x 2.1 m with its tow bar.

    The hopper lies on the ground at the -x end, the engine and the tow bar are at the +x end.
    """
    col = kit.asset("mixer")
    rng = random.Random(12)
    base = Model(col, "Mixer frame", m)
    for part in (mixer_chassis, mixer_stand, mixer_yoke, mixer_engine):
        part(base)
    base.finish()
    skip = Model(col, "Mixer hopper", m)
    mixer_hopper(skip)
    skip.finish()
    bowl = Model(col, "Mixer bowl", m)
    mixer_bowl(bowl, rng)
    bowl.finish(BOWL_AT @ Matrix.Rotation(0.7, 4, "X"))
    return col
