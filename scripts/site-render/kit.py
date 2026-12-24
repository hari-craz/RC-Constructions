"""Shared helpers for the site render: coordinates, build states and mesh batches.

The website positions everything in "drawing units" (the viewBox of the building window). One unit
is 28 mm. The front of the building is the plane y = 0, the viewer stands at negative y, and the
ground is z = 0. Everything in the front plane therefore lands on the same drawing coordinates as
the website's own overlay (dimension lines, labels, the hero house landing on the footprint).
"""

import math

import bpy
from mathutils import Vector

from states import STATES

U = 0.028  # metres per drawing unit
AXIS_X = 560  # drawing x of the middle of the frame
GROUND_VY = 620  # drawing y of the ground line


# A view camera: it stands to the left of the plot but keeps its back parallel to the street, so the
# front of the building keeps the website's exact drawing coordinates while its side is seen too.
DISTANCE = 56.0
EYE = 8.2
AXIS = -25.0


def ray_x(x, y):
    """The x at depth y that the camera sees in line with x on the front plane."""
    return AXIS + (x - AXIS) * (DISTANCE + y) / DISTANCE


def mx(vx):
    """Drawing x to metres."""
    return (vx - AXIS_X) * U


def mz(vy):
    """Drawing y (down) to metres above the ground."""
    return (GROUND_VY - vy) * U


INDEX = {state.name: i for i, state in enumerate(STATES)}
LAST = len(STATES) - 1


def tag(obj, born="plot", dies=None):
    """Marks when an object appears and (optionally) when it is taken away again."""
    obj["born"] = INDEX[born]
    obj["dies"] = INDEX[dies] if dies else 9999
    return obj


def visible_in(obj, state):
    return obj.get("born", 0) <= state < obj.get("dies", 9999)


# Everything made here carries this prefix, so it can live beside other work in one Blender file
PREFIX = "RC "


def collection(name):
    name = PREFIX + name
    col = bpy.data.collections.get(name)
    if col is None:
        col = bpy.data.collections.new(name)
        bpy.context.scene.collection.children.link(col)
    return col


def lamp(name, kind, energy, colour, direction, born="plot", dies=None, at=(0, 0, 0), **props):
    """A real light source shining along `direction`."""
    data = bpy.data.lights.new(PREFIX + name, kind)
    data.energy, data.color = energy, colour
    for key, value in props.items():
        setattr(data, key, value)
    obj = bpy.data.objects.new(PREFIX + name, data)
    obj.location = at
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    collection("Lights").objects.link(obj)
    return tag(obj, born, dies)


class Batch:
    """Many simple solids in one mesh, sharing a material and a place in the build."""

    def __init__(self, name, material, born="plot", dies=None, group="Building", smooth=False):
        self.name, self.material = name, material
        self.born, self.dies = born, dies
        self.group, self.smooth = group, smooth
        self.verts, self.faces = [], []

    def box(self, x0, x1, y0, y1, z0, z1):
        n = len(self.verts)
        self.verts += [
            (x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
            (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1),
        ]
        self.faces += [
            tuple(n + i for i in f)
            for f in ((0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7))
        ]
        return self

    def bar(self, p, q, w, h=None):
        """A square bar from p to q."""
        return self.tube(p, q, w / math.sqrt(2), 4, twist=math.pi / 4, squash=(h or w) / w)

    def tube(self, p, q, r, n=8, twist=0.0, squash=1.0, r2=None):
        p, q = Vector(p), Vector(q)
        axis = q - p
        if axis.length < 1e-6:
            return self
        d = axis.normalized()
        up = Vector((0, 0, 1)) if abs(d.z) < 0.95 else Vector((0, 1, 0))
        a = d.cross(up).normalized()
        b = a.cross(d).normalized()
        base = len(self.verts)
        for centre, rad in ((p, r), (q, r if r2 is None else r2)):
            for i in range(n):
                t = twist + 2 * math.pi * i / n
                self.verts.append(tuple(centre + a * (math.cos(t) * rad) + b * (math.sin(t) * rad * squash)))
        for i in range(n):
            j = (i + 1) % n
            self.faces.append((base + i, base + n + i, base + n + j, base + j))
        self.faces.append(tuple(base + i for i in range(n)))
        self.faces.append(tuple(base + n + i for i in reversed(range(n))))
        return self

    def poly(self, points):
        base = len(self.verts)
        self.verts += [tuple(p) for p in points]
        self.faces.append(tuple(range(base, base + len(points))))
        return self

    def prism(self, outline, y0, y1):
        """An (x, z) outline, counter-clockwise from the front, extruded from y0 to y1."""
        n, base = len(outline), len(self.verts)
        self.verts += [(x, y0, z) for x, z in outline] + [(x, y1, z) for x, z in outline]
        self.faces.append(tuple(base + i for i in range(n)))
        self.faces.append(tuple(base + n + i for i in reversed(range(n))))
        for i in range(n):
            j = (i + 1) % n
            self.faces.append((base + i, base + n + i, base + n + j, base + j))
        return self

    def build(self, bevel=0.0):
        if not self.faces:
            return None
        mesh = bpy.data.meshes.new(self.name)
        mesh.from_pydata(self.verts, [], self.faces)
        mesh.validate()
        mesh.update()
        if self.smooth:
            mesh.shade_smooth()
        obj = bpy.data.objects.new(self.name, mesh)
        if self.material is not None:
            mesh.materials.append(self.material)
        collection(self.group).objects.link(obj)
        if bevel > 0:
            mod = obj.modifiers.new("Edges", "BEVEL")
            mod.width, mod.segments, mod.limit_method = bevel, 2, "ANGLE"
        return tag(obj, self.born, self.dies)


def asset(name):
    """An unlinked collection to model something in once and place many times with `place`."""
    old = bpy.data.collections.get(PREFIX + name)
    if old:
        for obj in list(old.objects):
            bpy.data.objects.remove(obj, do_unlink=True)
        bpy.data.collections.remove(old)
    return bpy.data.collections.new(PREFIX + name)


def place(col, x, y, z=0.0, turn=0.0, scale=1.0, born="plot", dies=None, group="Plants"):
    """Puts one copy of an asset on the site. Copies share their geometry."""
    empty = bpy.data.objects.new(col.name, None)
    empty.instance_type, empty.instance_collection = "COLLECTION", col
    empty.location, empty.rotation_euler, empty.scale = (x, y, z), (0, 0, turn), (scale,) * 3
    empty.empty_display_size = 0.01
    collection(group).objects.link(empty)
    return tag(empty, born, dies)


def curves(obj):
    """The animation curves of an object, wherever this version of Blender keeps them."""
    action = obj.animation_data.action
    return [curve for layer in action.layers for strip in layer.strips for bag in strip.channelbags for curve in bag.fcurves]
