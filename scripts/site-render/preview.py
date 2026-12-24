"""Renders one asset exactly as the site camera sees it, to judge it at its real size and light.

blender --background --factory-startup --python scripts/site-render/preview.py -- \
    --call "car.car(m)" --out car.png [--at=-6,-9.5] [--scale 1.5] [--zoom 3] [--ground pavers] [--evening]

`--call` is Python run with `m` (the materials) and every module in this folder available; it must
return a collection, an object or a list of them. The picture is cropped to the asset.
"""

import argparse
import importlib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.dont_write_bytecode = True

import bpy  # noqa: E402
from bpy_extras.object_utils import world_to_camera_view  # noqa: E402
from mathutils import Vector  # noqa: E402

import kit  # noqa: E402
import materials  # noqa: E402
import stage  # noqa: E402


def corners(col, matrix):
    for obj in col.all_objects:
        if obj.type in {"MESH", "CURVE"}:
            for corner in obj.bound_box:
                yield matrix @ obj.matrix_world @ Vector(corner)
        elif obj.instance_type == "COLLECTION" and obj.instance_collection:
            yield from corners(obj.instance_collection, matrix @ obj.matrix_world)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--call", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--at", default="0,-4")
    parser.add_argument("--scale", type=float, default=1.5, help="pixels per drawing unit (final: 1.5)")
    parser.add_argument("--zoom", type=float, default=1.0, help="extra magnification for inspecting the model")
    parser.add_argument("--samples", type=int, default=48)
    parser.add_argument("--ground", default="pavers")
    parser.add_argument("--margin", type=float, default=0.12)
    parser.add_argument("--evening", action="store_true", help="after sunset instead of late afternoon")
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1 :])

    stage.clear()
    m = materials.library()
    names = {f[:-3] for f in os.listdir(HERE) if f.endswith(".py")} - {"preview", "render", "live", "pack", "life", "changes"}
    scope = {name: importlib.import_module(name) for name in names}
    made = eval(args.call, {**scope, "m": m, "bpy": bpy})  # noqa: S307 (a developer tool)
    made = made if isinstance(made, (list, tuple)) else [made]
    holder = bpy.data.collections.new("Preview asset")
    for item in made:
        if isinstance(item, bpy.types.Collection):
            if item.name not in bpy.context.scene.collection.children:
                holder.children.link(item)
        elif item.name not in holder.objects:
            holder.objects.link(item)
    bpy.context.view_layer.update()

    x, y = (float(v) for v in args.at.split(","))
    empty = bpy.data.objects.new("Preview", None)
    empty.instance_type, empty.instance_collection = "COLLECTION", holder
    empty.location = (x, y, 0)
    bpy.context.scene.collection.objects.link(empty)
    floor = kit.Batch("Preview ground", m[args.ground], group="Preview")
    floor.box(-46, 46, -12, 40, -0.2, 0.0)
    floor.build()
    camera = stage.camera()
    stage.lights()
    stage.show(kit.INDEX["lit4" if args.evening else "plot"])
    stage.settings(args.scale * args.zoom, args.samples)
    bpy.context.view_layer.update()

    scene = bpy.context.scene
    seen = [world_to_camera_view(scene, camera, p) for p in corners(holder, empty.matrix_world)]
    pad = args.margin
    x0, x1 = min(p.x for p in seen), max(p.x for p in seen)
    y0, y1 = min(p.y for p in seen), max(p.y for p in seen)
    w, h = x1 - x0, y1 - y0
    render = scene.render
    render.use_border = render.use_crop_to_border = True
    render.border_min_x, render.border_max_x = max(0, x0 - w * pad), min(1, x1 + w * pad)
    render.border_min_y, render.border_max_y = max(0, y0 - h * pad), min(1, y1 + h * pad)
    render.filepath = os.path.abspath(args.out)
    bpy.ops.render.render(write_still=True)
    count = sum(len(o.data.polygons) for o in bpy.data.objects if o.type == "MESH")
    print(f"PREVIEW {args.out}: {len(holder.all_objects)} objects, {count} faces in memory", flush=True)


main()
