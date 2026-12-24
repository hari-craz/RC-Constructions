"""Makes the house that turns in the hero and comes apart as the page is scrolled (house.py).

blender --background --factory-startup --python scripts/site-render/hero.py -- --out <folder>
    [--size 2048] [--samples 256] [--save hero.blend] [--skip bake,plants,still]

The website draws it live, so the light is not computed there: Cycles bakes sun, sky and shadows into
one picture that is wrapped round the model. It is baked twice: with the house standing, for what a
visitor sees, and with its pieces laid out far from each other, for the faces that only show once it
comes apart. Trees and shrubs are upright cards that always face the viewer. pack_hero.py turns the
result into the files the website loads.
"""

import argparse
import json
import math
import os
import random
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bmesh  # noqa: E402
import bpy  # noqa: E402
import numpy as np  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402
from mathutils.bvhtree import BVHTree  # noqa: E402

import house as two_storey  # noqa: E402
import kit  # noqa: E402
import materials  # noqa: E402
import plants  # noqa: E402
import stage  # noqa: E402
from house import FF, GARDEN, PLINTH  # noqa: E402
from kit import Batch, place  # noqa: E402

CENTRE = (1.0, -1.6)  # the axis the house turns about
MIDDLE = 4.1  # the height the camera looks at
RADIUS = 11.0  # of the garden it stands on
EDGE = 0.4  # how thick the garden is
REST = {"turn": -35.0, "tilt": 14.0, "distance": 60.0}  # the still picture; MOTION.model3d has the same
SMALL = 0.11  # faces thinner than this get a few pixels of their own instead of a true-to-scale place
APART = 32.0  # metres between the pieces for the second bake

# name, call, width and height of its card in metres, and the size of its picture in pixels
CARDS = (
    ("palm", lambda m: plants.palm(m, 3, 8.4), 10.4, 9.2, 640, 566),
    ("tree0", lambda m: plants.tree(m, 1, 5.6, 2.4), 6.4, 6.2, 448, 434),
    ("tree1", lambda m: plants.tree(m, 2, 3.8, 1.5), 4.2, 4.3, 320, 328),
    ("shrub0", lambda m: plants.shrub(m, 30, 0.8), 1.7, 1.15, 192, 130),
    ("shrub1", lambda m: plants.shrub(m, 31, 0.9), 1.9, 1.28, 192, 130),
    ("shrub2", lambda m: plants.shrub(m, 32, 0.65), 1.45, 0.98, 192, 130),
    ("areca", lambda m: plants.potted(m, 20, 0), 1.9, 2.15, 192, 217),
)


def planting():
    """Where each card stands: (name, x, y, z, scale, turn)."""
    rng = random.Random(5)
    spots = [
        ("palm", 9.9, 3.6, 0.0, 1.0, 0.6), ("tree0", -7.6, 4.4, 0.0, 1.0, 0.9), ("tree1", 9.4, -6.4, 0.0, 0.85, 1.8),
        ("tree1", -9.2, -3.4, 0.0, 0.85, 0.2),
        ("areca", 0.62, -5.15, 0.45, 0.62, 0.0), ("areca", 3.58, -5.15, 0.45, 0.62, 2.1),
    ]
    rows = [(5.0 + 0.95 * i, -2.75) for i in range(4)] + [(9.15, -1.6 + 1.05 * i) for i in range(5)]
    rows += [(-7.15, -3.0 + 1.1 * i) for i in range(6)] + [(-5.6 + 1.35 * i, 4.95) for i in range(11)]
    rows += [(-0.15, -4.35), (-0.05, -5.35), (4.75, -4.3), (4.85, -5.3)]
    for i, (x, y) in enumerate(rows):
        spots.append((f"shrub{i % 3}", x + rng.uniform(-0.1, 0.1), y + rng.uniform(-0.08, 0.08), 0.0, rng.uniform(0.8, 1.05), i * 1.3))
    return spots


def lawn_material():
    """Mown grass seen from a distance."""
    mat, n, out = materials.material("hero lawn")
    p = n.position()
    broad, fine = n.noise(p, 0.5, 4.0, 0.55), n.noise(p, 9.0, 9.0, 0.75)
    tone = n.math("ADD", n.math("MULTIPLY", broad, 0.45), n.math("MULTIPLY", fine, 0.55))
    colour = n.ramp(tone, (0.32, (0.040, 0.060, 0.022)), (0.52, (0.082, 0.112, 0.040)), (0.70, (0.140, 0.165, 0.066)))
    materials._principled(n, out, colour, 0.95, 0.0, n.bump(n.noise(p, 26.0, 6.0, 0.7), 0.9, 0.05), 0.1, {})
    return mat


def slab(batch, outline, z0, z1):
    """A level plate with this (x, y) outline, counter-clockwise from above."""
    n, base = len(outline), len(batch.verts)
    batch.verts += [(x, y, z0) for x, y in outline] + [(x, y, z1) for x, y in outline]
    batch.faces.append(tuple(base + i for i in reversed(range(n))))
    batch.faces.append(tuple(base + n + i for i in range(n)))
    for i in range(n):
        j = (i + 1) % n
        batch.faces.append((base + i, base + j, base + n + j, base + n + i))


def circle(radius, n=96):
    return [(CENTRE[0] + radius * math.cos(2 * math.pi * i / n), CENTRE[1] + radius * math.sin(2 * math.pi * i / n)) for i in range(n)]


def garden(m, number):
    """A round lawn with a pale kerb, the drive to the garage and the path to the steps."""
    kerb = Batch("Garden kerb", materials.plain("hero kerb", (0.70, 0.685, 0.64), 0.8, grain=0.05), group="Garden")
    lawn = Batch("Garden lawn", lawn_material(), group="Garden")
    drive = Batch("Garden drive", m["drive"], group="Garden")
    path = Batch("Garden path", m["pavers"], group="Garden")
    beds = Batch("Garden beds", m["soil"], group="Garden")
    slab(kerb, circle(RADIUS), -EDGE, 0.0)
    slab(lawn, circle(RADIUS - 0.3), -0.1, 0.03)

    def strip(batch, x0, x1, near, z):
        far = lambda x: CENTRE[1] - math.sqrt((RADIUS - 0.26) ** 2 - (x - CENTRE[0]) ** 2)  # noqa: E731
        steps = [x0 + (x1 - x0) * i / 24 for i in range(25)]
        slab(batch, [(x, far(x)) for x in steps] + [(x1, near), (x0, near)], -0.1, z)

    strip(drive, -6.25, -0.72, -FF + 0.24, 0.05)
    strip(path, 1.2, 3.2, -7.5, 0.05)
    for x0, x1, y0, y1 in ((4.6, 8.6, -3.1, -2.1), (8.5, 9.5, -2.2, 3.2), (-7.5, -6.5, -3.6, 3.2), (-6.2, 8.6, 4.3, 5.35)):
        beds.box(x0, x1, y0, y1, -0.1, 0.045)
    for batch in (kerb, lawn, drive, path, beds):
        batch.build()["piece"] = number


def matte():
    """Baked light is the same from every side, so nothing baked may be a mirror."""
    for mat in bpy.data.materials:
        if mat.node_tree is None:
            continue
        for node in mat.node_tree.nodes:
            if node.type == "BSDF_PRINCIPLED":
                node.inputs["Metallic"].default_value = 0.0



def everything():
    """Every face of the model: (piece, material name, corners)."""
    out = []
    for obj in bpy.context.scene.objects:
        if obj.type == "MESH" and "piece" in obj:
            name = obj.data.materials[0].name
            out += [(obj["piece"], name, [obj.data.vertices[i].co.copy() for i in p.vertices]) for p in obj.data.polygons]
    return out


def normal_of(corners):
    total = Vector((0, 0, 0))
    for i in range(1, len(corners) - 1):
        total += (corners[i] - corners[0]).cross(corners[i + 1] - corners[0])
    return total.normalized() if total.length > 1e-10 else None


def directions(tilts):
    """Where a viewer can be: all round, at these heights (degrees)."""
    out = []
    for tilt in tilts:
        t, n = math.radians(tilt), max(8, round(36 * math.cos(math.radians(tilt))))
        turns = [2 * math.pi * (i + 0.37) / n for i in range(n)]
        out += [Vector((math.cos(t) * math.cos(a), math.cos(t) * math.sin(a), math.sin(t))) for a in turns]
    return out


def seen(faces, tilts):
    """How much of each face a viewer can see (0 to 1), from all these heights together."""
    verts, index = [], []
    for _, _, corners in faces:
        index.append(tuple(range(len(verts), len(verts) + len(corners))))
        verts.extend(corners)
    tree = BVHTree.FromPolygons(verts, index)
    views = directions(tilts)
    rng = random.Random(1)
    result = []
    for _, _, corners in faces:
        normal = normal_of(corners)
        if normal is None:
            result.append(0.0)
            continue
        middle = sum(corners, Vector((0, 0, 0))) / len(corners)
        points = [middle] + [middle.lerp(p, s) for s in (0.45, 0.93) for p in corners[:12]]
        if len(corners) == 4:
            a, b, c, d = corners
            points += [a.lerp(b, u).lerp(d.lerp(c, u), v) for u in (0.04, 0.25, 0.5, 0.75, 0.96) for v in (0.04, 0.35, 0.65, 0.96)]
        towards = [v for v in views if v.dot(normal) > 0.03]
        rng.shuffle(towards)
        hits = sum(any(tree.ray_cast(p + normal * 0.0012, v)[0] is None for v in towards) for p in points)
        result.append(hits / len(points))
    return result


def model(faces, shift, name="Hero house"):
    """One mesh of these faces, every piece moved by its `shift`. Face k of the mesh is face k of the list."""
    names = sorted({name for _, name, _ in faces})
    mesh = bpy.data.meshes.new(name)
    for material in names:
        mesh.materials.append(bpy.data.materials[material])
    verts, index, where = [], [], {}
    for piece, _, corners in faces:
        face = []
        for p in corners:
            key = (piece, round(p.x, 4), round(p.y, 4), round(p.z, 4))
            if key not in where:
                where[key] = len(verts)
                verts.append(p + shift(piece))
            face.append(where[key])
        index.append(face)
    mesh.from_pydata(verts, [], index)
    mesh.polygons.foreach_set("material_index", [names.index(material) for _, material, _ in faces])
    mesh.update()
    if len(mesh.polygons) != len(faces):
        raise RuntimeError("faces were lost")
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def unwrap(obj, size, inner):
    """Large flat areas lie side by side; every small face gets a few pixels in the strip below them.

    `inner` holds the faces that only show once the house comes apart: they need less detail.
    """
    mesh = obj.data
    mesh.uv_layers.new(name="UVMap")
    number = {m.name.removeprefix(kit.PREFIX): i for i, m in enumerate(mesh.materials)}
    small = []
    for poly in mesh.polygons:
        corners = [mesh.vertices[i].co for i in poly.vertices]
        *_, a0, a1, b0, b1 = box_of(corners, poly.normal)
        if min(a1 - a0, b1 - b0) < SMALL or poly.material_index == number["glass"]:
            small.append((poly.material_index, poly.index in inner, round(poly.normal.z, 1), poly.index, a1 - a0))
    small.sort()
    x = y = 0
    spots = {}
    for *_, index, length in small:
        w = max(4, min(96, round(length * 10)))
        if x + w + 2 > size:
            x, y = 0, y + 6
        spots[index] = (x + 1, y + 1, w)
        x += w + 2
    print(f"SITE {len(small)} small faces use the lowest {(y + 8) / size:.1%} of the picture", flush=True)
    uv = mesh.uv_layers[0].data
    for index, (sx, sy, w) in spots.items():
        poly = mesh.polygons[index]
        corners = [mesh.vertices[i].co for i in poly.vertices]
        u, v, a0, a1, b0, b1 = box_of(corners, poly.normal)
        for i, c in zip(poly.loop_indices, corners):
            s = (c.dot(u) - a0) / max(a1 - a0, 1e-6)
            t = (c.dot(v) - b0) / max(b1 - b0, 1e-6)
            uv[i].uv = ((sx + 0.5 + s * (w - 1)) / size, (sy + 0.5 + t * 3) / size)
    share = {number["hero lawn"]: 0.4, number["house drive"]: 0.7, number["soil"]: 0.4, number["hero kerb"]: 0.12}
    flats = []
    for group in flat_groups(mesh, spots, inner):
        fine = 0.3 if group[0] in inner else share.get(mesh.polygons[group[0]].material_index, 1.0)
        flats.append(flat_box(mesh, group, fine))
    low, high, best = 1.0, 400.0, None
    for _ in range(24):
        density = (low + high) / 2
        packed = shelves(flats, density, size, size - y - 8)
        if packed:
            low, best = density, (density, packed)
        else:
            high = density
    density, packed = best
    print(f"SITE {len(flats)} flat areas at {density:.1f} pixels a metre", flush=True)
    for (group, u, v, a0, b0, _, _, fine), (px, py, turned) in zip(flats, packed):
        for index in group:
            poly = mesh.polygons[index]
            for i, k in zip(poly.loop_indices, poly.vertices):
                c = mesh.vertices[k].co
                s, t = (c.dot(u) - a0) * density * fine, (c.dot(v) - b0) * density * fine
                if turned:
                    s, t = t, s
                uv[i].uv = ((px + MARGIN + s) / size, (y + 8 + py + MARGIN + t) / size)


def box_of(corners, normal):
    """The two axes of a face along its longest edge, and its size along them."""
    longest = max(((corners[(i + 1) % len(corners)] - corners[i]) for i in range(len(corners))), key=lambda e: e.length)
    u = longest.normalized()
    v = normal.cross(u).normalized()
    a, b = [c.dot(u) for c in corners], [c.dot(v) for c in corners]
    return u, v, min(a), max(a), min(b), max(b)


MARGIN = 2  # pixels round every area, so neighbours do not bleed into it


def flat_groups(mesh, leave_out, inner):
    """Faces that lie in one plane and touch, as lists of face numbers. Inner and outer faces stay apart."""
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bm.faces.ensure_lookup_table()
    done, groups = set(leave_out), []
    for face in bm.faces:
        if face.index in done:
            continue
        done.add(face.index)
        group, queue = [], [face]
        while queue:
            f = queue.pop()
            group.append(f.index)
            for edge in f.edges:
                for g in edge.link_faces:
                    if g.index in done or g.material_index != f.material_index or g.normal.dot(face.normal) < 0.9999:
                        continue
                    if (g.index in inner) != (face.index in inner):
                        continue
                    if abs((g.verts[0].co - face.verts[0].co).dot(face.normal)) < 1e-3:
                        done.add(g.index)
                        queue.append(g)
        groups.append(group)
    bm.free()
    return groups


def flat_box(mesh, group, fine):
    """A flat area with its two axes, its lower corner and its size in metres."""
    n = mesh.polygons[group[0]].normal
    u = Vector((1, 0, 0)) if abs(n.z) > 0.9 else Vector((0, 0, 1)).cross(n).normalized()
    v = n.cross(u).normalized()
    points = [mesh.vertices[k].co for index in group for k in mesh.polygons[index].vertices]
    a, b = [p.dot(u) for p in points], [p.dot(v) for p in points]
    return group, u, v, min(a), min(b), max(a) - min(a), max(b) - min(b), fine


def shelves(flats, density, width, height):
    """Puts every area on shelves, the tallest first; None if they do not fit."""
    sizes = []
    for *_, w, h, fine in flats:
        w, h = (math.ceil(e * density * fine) + 2 * MARGIN for e in (w, h))
        sizes.append((max(w, h), min(w, h), h > w))
    spots, x, y, tall = [None] * len(flats), 0, 0, 0
    for i in sorted(range(len(flats)), key=lambda i: (-sizes[i][1], -sizes[i][0])):
        w, h, turned = sizes[i]
        if w > width:
            return None
        if x + w > width:
            x, y = 0, y + tall
            tall = 0
        tall = max(tall, h)
        if y + h > height:
            return None
        spots[i] = (x, y, turned)
        x += w
    return spots


def sunlight():
    """A higher sun than on the site and a lot of sky, so no side of the house is gloomy."""
    stage.SUN.update(azimuth=-40.0, height=38.0)
    day = stage.SKIES["day"]
    day.update(light=day["light"] * 1.35)
    bpy.context.scene.world = stage.sky("day")
    kit.lamp("sun", "SUN", 5.2, (1.0, 0.83, 0.64), stage.sun_direction(), angle=math.radians(2.0))
    # Light that the street and the neighbours throw back at the shaded sides
    kit.lamp("bounce", "SUN", 0.55, (0.80, 0.86, 1.0), Vector((0.55, -0.80, -0.35)), angle=math.radians(60))


def bake(obj, size, samples):
    """The light on every face, as linear red, green, blue and whether the pixel was baked."""
    image = bpy.data.images.new("Hero light", size, size, alpha=True, float_buffer=True)
    for mat in obj.data.materials:
        node = mat.node_tree.nodes.get("Bake to") or mat.node_tree.nodes.new("ShaderNodeTexImage")
        node.name, node.image = "Bake to", image
        mat.node_tree.nodes.active = node
    scene = bpy.context.scene
    scene.cycles.samples = samples
    scene.cycles.adaptive_threshold = 0.008
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    t = time.time()
    bpy.ops.object.bake(type="COMBINED", pass_filter={"EMIT", "DIRECT", "INDIRECT", "DIFFUSE"}, margin=2, margin_type="EXTEND")
    print(f"SITE baked {size} px in {time.time() - t:.0f}s", flush=True)
    pixels = np.empty(size * size * 4, np.float32)
    image.pixels.foreach_get(pixels)
    return pixels.reshape(size, size, 4)


def save_light(pixels, path):
    """Stores the light through the same film look as the pictures of the site."""
    size = pixels.shape[0]
    image = bpy.data.images.new("Hero light final", size, size, float_buffer=True)
    pixels = pixels.copy()
    pixels[..., 3] = 1
    image.pixels.foreach_set(pixels.ravel())
    scene = bpy.context.scene
    settings = scene.render.image_settings
    settings.file_format, settings.color_mode, settings.color_depth = "PNG", "RGB", "8"
    image.save_render(path, scene=scene)


def export(obj, faces, path):
    """Triangles in order of piece, the glass of each piece last, with their place in the picture."""
    mesh = obj.data
    mesh.calc_loop_triangles()
    glass = next(i for i, m in enumerate(mesh.materials) if m.name.endswith("glass"))
    uv = mesh.uv_layers[0].data
    key = lambda t: (faces[t.polygon_index][0], t.material_index == glass, t.material_index, t.polygon_index)  # noqa: E731
    order = sorted(mesh.loop_triangles, key=key)
    np.savez(
        path,
        pos=np.array([mesh.vertices[mesh.loops[i].vertex_index].co[:] for t in order for i in t.loops], np.float32),
        uv=np.array([uv[i].uv[:] for t in order for i in t.loops], np.float32),
        piece=np.array([faces[t.polygon_index][0] for t in order], np.int32),
        glass=np.array([t.material_index == glass for t in order], bool),
    )
    print(f"SITE {len(order)} triangles", flush=True)


def look_from(turn, tilt, distance, target):
    """A camera pose: the house turned by `turn` and tilted by `tilt` degrees, as the website turns it."""
    t, e = math.radians(turn), math.radians(tilt)
    away = Vector((math.sin(-t) * math.cos(e), -math.cos(-t) * math.cos(e), math.sin(e)))
    position = Vector(target) + away * distance
    return Matrix.Translation(position) @ (-away).to_track_quat("-Z", "Y").to_matrix().to_4x4()


def camera():
    data = bpy.data.cameras.new("Hero camera")
    data.clip_end = 500
    obj = bpy.data.objects.new("Hero camera", data)
    bpy.context.scene.collection.objects.link(obj)
    bpy.context.scene.camera = obj
    return obj


def shoot(path, width, height, samples):
    scene = bpy.context.scene
    scene.render.resolution_x, scene.render.resolution_y = width, height
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = True
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.cycles.samples = samples
    scene.cycles.adaptive_threshold = 0.02
    scene.render.filepath = path
    bpy.ops.render.render(write_still=True)


def cards(cam, assets, out, samples):
    """Every plant by itself, seen level with a slight look down, on a transparent ground."""
    others = [o for o in bpy.context.scene.objects if o.type not in {"LIGHT", "CAMERA"}]
    before = {o.name: o.hide_render for o in others}
    for o in others:
        o.hide_render = True
    cam.data.type = "ORTHO"
    for name, _, wide, high, w, h in CARDS:
        one = place(assets[name], 0, 0, 0)
        cam.data.ortho_scale = max(wide, high)
        cam.data.sensor_fit = "HORIZONTAL" if w >= h else "VERTICAL"
        cam.matrix_world = look_from(0, 8, 60, (0, 0, high / 2 - 0.02))
        shoot(os.path.join(out, f"{name}.png"), w, h, samples)
        bpy.data.objects.remove(one, do_unlink=True)
    for o in others:
        o.hide_render = before[o.name]
    print("SITE plants done", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--size", type=int, default=2048)
    parser.add_argument("--samples", type=int, default=256)
    parser.add_argument("--save")
    parser.add_argument("--skip", default="")
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1 :])
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    skip = set(args.skip.split(","))
    t = time.time()

    stage.clear()
    m = two_storey.library()
    built = two_storey.make(m)
    built.build()
    names = [(piece.name, piece.stage) for piece in built.pieces] + [("Garden", GARDEN)]
    garden(m, len(names) - 1)
    sunlight()
    stage.settings(1.0, args.samples)
    print(f"SITE {len(names)} pieces", flush=True)

    assets = {name: make(m) for name, make, *_ in CARDS}
    spots = planting()
    greens = [place(assets[name], x, y, z, turn=turn, scale=scale, group="Garden") for name, x, y, z, scale, turn in spots]
    cam = camera()
    if "still" not in skip:
        # For visitors without WebGL or JavaScript
        cam.data.type = "PERSP"
        cam.data.sensor_width = 36.0
        cam.data.lens = 36.0 * REST["distance"] / 26.0
        cam.matrix_world = look_from(REST["turn"], REST["tilt"], REST["distance"], (*CENTRE, MIDDLE))
        shoot(os.path.join(out, "still.png"), 1500, 1200, args.samples)
        print("SITE still done", flush=True)
    if "plants" not in skip:
        cards(cam, assets, out, args.samples)

    matte()
    faces = everything()
    outer = seen(faces, (-2, 5, 14, 24, 36, 50, 66))
    far = lambda piece: Vector((APART * (piece % 10), APART * (piece // 10), 0))  # noqa: E731
    loose = seen([(p, n, [c + far(p) for c in corners]) for p, n, corners in faces], (-70, -45, -20, 5, 30, 55, 75))
    stages = [names[piece][1] for piece, _, _ in faces]
    kept = [i for i in range(len(faces)) if outer[i] or (loose[i] and stages[i] != GARDEN)]
    # What the house hides of its base is seen in full once it has gone, so it is lit as if it were bare
    inner = {k for k, i in enumerate(kept) if outer[i] < (0.4 if stages[i] == PLINTH else 1e-6)}
    faces = [faces[i] for i in kept]
    print(f"SITE {len(faces)} faces, {len(inner)} of them only seen when it comes apart", flush=True)
    for other in bpy.context.scene.objects:
        if other.type == "MESH":
            other.hide_render = True
    obj = model(faces, lambda piece: Vector((0, 0, 0)))
    unwrap(obj, args.size, inner)
    export(obj, faces, os.path.join(out, "house.npz"))
    if "bake" not in skip:
        standing = [k for k in range(len(faces)) if k not in inner]
        whole = model([faces[k] for k in standing], lambda piece: Vector((0, 0, 0)), "Hero standing")
        copy_uv(obj, whole, standing)
        obj.hide_render = True
        light = bake(whole, args.size, args.samples)
        whole.hide_render = True
        for plant in greens:
            plant.hide_render = True
        parts = model(faces, far, "Hero parts")
        copy_uv(obj, parts, range(len(faces)))
        under = bake(parts, args.size, max(16, args.samples // 2))
        save_light(np.where(light[..., 3:] > 0, light, under), os.path.join(out, "light.png"))
    with open(os.path.join(out, "hero.json"), "w", encoding="utf-8") as file:
        json.dump(
            {
                "centre": [*CENTRE, MIDDLE], "radius": RADIUS, "edge": EDGE, "footprint": two_storey.FOOTPRINT, "front": -FF - 0.1,
                "rest": REST, "pieces": [{"name": name, "stage": number} for name, number in names],
                "cards": {name: {"width": wide, "height": high, "w": w, "h": h} for name, _, wide, high, w, h in CARDS},
                "plants": [{"card": name, "at": [round(x, 3), round(y, 3), z], "scale": round(scale, 3)} for name, x, y, z, scale, _ in spots],
            },
            file, indent=1,
        )
    if args.save:
        bpy.ops.wm.save_as_mainfile(filepath=args.save)
    print(f"SITE hero finished in {time.time() - t:.0f}s", flush=True)


def copy_uv(source, target, faces):
    """Face k of `target` is face `faces[k]` of `source`."""
    target.data.uv_layers.new(name="UVMap")
    a, b = source.data.uv_layers[0].data, target.data.uv_layers[0].data
    for k, index in enumerate(faces):
        for i, j in zip(source.data.polygons[index].loop_indices, target.data.polygons[k].loop_indices):
            b[j].uv = a[i].uv


if __name__ == "__main__":
    main()
