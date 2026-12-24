"""Renders the car and the people that move on the finished site, one small picture per view.

blender --background --factory-startup --python scripts/site-render/life.py -- \
    --out <folder> [--only car,walker-1,walker-2] [--samples 96] [--views 0,18]

They are seen by the same camera in the same evening light as the building, with everything else
hidden from the camera. Each view is followed by the ground alone, with and without the one who
throws a shadow on it; the light of the car's headlamps on the road is found the same way and is one
more picture that travels with it. pack.py keeps the differences, makes sprite sheets of them all and
writes life.json for the website (src/components/Building/scene/life.ts).
"""

import argparse
import json
import math
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy  # noqa: E402

import car  # noqa: E402
import kit  # noqa: E402
import people  # noqa: E402
import stage  # noqa: E402
from kit import AXIS, DISTANCE, EYE, LAST, U, mx, mz, ray_x  # noqa: E402

SCALE = 1.25  # picture pixels per drawing unit, as in the wide set of site pictures
ROAD, PAVING = 0.09, 0.13  # heights of the surfaces
LANE, FOOTWAY = -9.6, -7.05  # where the car drives and the people walk

# Cells in picture pixels, their first place in drawing units. Multiples of 0.8 units are whole pixels.
CAR = {"columns": 6, "w": 336, "h": 150, "x": -409.6, "y": 600.0, "views": 36, "step": 48.0}
LIGHT = {"columns": 1, "w": 880, "h": 100, "x": -209.6, "y": 640.0}  # on the road ahead of the first car
WALKERS = {
    "walker-1": {"look": 1, "height": 1.62, "x": 620.0, "range": 300.0},
    "walker-2": {"look": 0, "height": 1.72, "x": 176.0, "range": 244.0},
}
WALKER = {"columns": 16, "w": 84, "h": 112, "y": 577.6, "phases": 16}
SPOKES = 5
GROUND = ("Road", "Forecourt", "Kerb", "Road edge line")


def nearer(y):
    """How much larger things at depth y look than on the front of the building."""
    return DISTANCE / (DISTANCE + y)


def aim(camera, cell, left):
    """The site camera, cropped to one cell whose left edge is at drawing x `left`."""
    width, height = cell["w"] / SCALE * U, cell["h"] / SCALE * U
    data = camera.data
    data.lens = data.sensor_width * DISTANCE / width
    data.shift_x = (mx(left) + width / 2 - AXIS) / width
    data.shift_y = (mz(cell["y"]) - height / 2 - EYE) / width
    render = bpy.context.scene.render
    render.resolution_x, render.resolution_y = cell["w"], cell["h"]


def look_at(stand, ground):
    """The camera sees the ground or who stands on it, never the site. All of it lights and shades as before."""
    for obj in bpy.context.scene.objects:
        if obj.type != "LIGHT":
            obj.visible_camera = ground and obj.name.split(".")[0] in GROUND
    stand.visible_camera = not ground


def shoot(path):
    start = time.time()
    bpy.context.scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
    print(f"SITE {os.path.basename(path)} rendered in {time.time() - start:.1f}s", flush=True)


def shoot_with_shadow(stand, path, bare):
    """The view itself, the ground with its shadow, and, if `bare` names a file, the ground without it."""
    look_at(stand, ground=False)
    shoot(f"{path}.png")
    look_at(stand, ground=True)
    shoot(f"{path}-ground.png")
    if bare:
        stand.hide_render = True
        shoot(bare)
        stand.hide_render = False


def spin(col):
    """The wheels turn by one spoke while the shutter is open, so they are a blur in every view."""
    for obj in col.objects:
        if not obj.name.startswith("Car rim"):
            continue
        obj.rotation_mode = "XYZ"
        still = obj.rotation_euler.y
        for frame, turn in ((-1, -1), (1, 1)):
            obj.rotation_euler.y = still + turn * math.tau / SPOKES
            obj.keyframe_insert("rotation_euler", index=1, frame=frame)
        for curve in kit.curves(obj):
            for key in curve.keyframe_points:
                key.interpolation = "LINEAR"


def drive(m, camera, out, wanted):
    col = car.car(m, (0.30, 0.31, 0.31))
    spin(col)
    stand = kit.place(col, 0, LANE, ROAD, group="Life")
    render = bpy.context.scene.render
    render.use_motion_blur, render.motion_blur_shutter = True, 1.0
    bpy.context.scene.frame_set(0)
    for view in wanted or range(CAR["views"]):
        left = CAR["x"] + view * CAR["step"]
        stand.location.x = ray_x(mx(left + CAR["w"] / SCALE / 2), LANE)
        aim(camera, CAR, left)
        path = os.path.join(out, f"car-{view:02d}")
        shoot_with_shadow(stand, path, f"{path}-bare.png")
    render.use_motion_blur = False
    if not wanted:
        shine(col, stand, camera, out)
    bpy.data.objects.remove(stand)


def shine(col, stand, camera, out):
    """The road ahead with the headlamps on and off, half way along. pack.py keeps the difference."""
    along = CAR["views"] // 2 * CAR["step"]
    stand.location.x = ray_x(mx(CAR["x"] + along + CAR["w"] / SCALE / 2), LANE)
    aim(camera, LIGHT, LIGHT["x"] + along)
    look_at(stand, ground=True)
    lamps = {obj.data for obj in col.objects if obj.type == "LIGHT"}
    for name, share in (("on", 1.0), ("off", 0.0)):
        for data in lamps:
            data.energy *= share
        shoot(os.path.join(out, f"car-light-{name}.png"))


def walk(m, camera, out, name, wanted):
    """A row of the stride to the right, then one to the left, from the middle of the stretch."""
    walker = WALKERS[name]
    middle = walker["x"] + walker["range"] / 2
    x = ray_x(mx(middle + WALKER["w"] / SCALE / 2), FOOTWAY)
    aim(camera, WALKER, middle)
    bare = os.path.join(out, f"{name}-bare.png")
    for phase in wanted or range(WALKER["phases"]):
        col = people.person(m, walker["look"], phase / WALKER["phases"], walker["height"])
        for row, turn in enumerate((0.0, math.pi)):
            stand = kit.place(col, x, FOOTWAY, PAVING, turn, group="Life")
            path = os.path.join(out, f"{name}-{row * WALKER['phases'] + phase:02d}")
            shoot_with_shadow(stand, path, bare)
            bare = None
            bpy.data.objects.remove(stand)


def describe():
    """What the website needs to know about the sheets."""
    walkers = []
    for name, walker in WALKERS.items():
        stride = people.STRIDE * walker["height"] / 1.70 / U * nearer(FOOTWAY)
        cell = {key: WALKER[key] for key in ("columns", "w", "h")}
        walkers.append({
            "file": f"{name}.webp", **cell, "x": walker["x"], "y": WALKER["y"], "phases": WALKER["phases"],
            "stride": round(stride, 2), "range": walker["range"],
        })
    car_sheet = {"file": "car.webp", **CAR, "light": {"file": "car-light.webp", **LIGHT}}
    return {"scale": SCALE, "car": car_sheet, "walkers": walkers}


def main():
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    args = argparse.ArgumentParser()
    args.add_argument("--out", required=True)
    args.add_argument("--only", default="car," + ",".join(WALKERS))
    args.add_argument("--samples", type=int, default=96)
    args.add_argument("--views", default="")
    args = args.parse_args(argv)
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    wanted = [int(view) for view in args.views.split(",") if view]
    stage.clear()
    m = stage.assemble()
    stage.settings(SCALE, args.samples)
    stage.show(LAST)
    render = bpy.context.scene.render
    render.film_transparent = True
    render.image_settings.color_mode = "RGBA"
    render.use_persistent_data = True
    camera = bpy.context.scene.camera
    for name in args.only.split(","):
        if name == "car":
            drive(m, camera, out, wanted)
        else:
            walk(m, camera, out, name, wanted)
    with open(os.path.join(out, "life.json"), "w", encoding="utf-8") as file:
        json.dump(describe(), file, indent=2)


main()
