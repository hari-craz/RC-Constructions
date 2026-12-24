"""Renders one or more build states.

blender --background --factory-startup --python scripts/site-render/render.py -- \
    --out <folder> [--states plot,dig1 | all] [--scale 0.5] [--samples 48] [--changes changes.json]
    [--part x0,y0,x1,y1] [--save file.blend]

`--changes` takes the areas found by changes.py in small renders of every state, and renders only
those: a quarter of the work. The rest of those pictures is left transparent.
"""

import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy  # noqa: E402

import stage  # noqa: E402
from kit import INDEX, STATES  # noqa: E402


def main():
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    args = argparse.ArgumentParser()
    args.add_argument("--out", required=True)
    args.add_argument("--states", default="lit4")
    args.add_argument("--scale", type=float, default=0.5)
    args.add_argument("--samples", type=int, default=48)
    args.add_argument("--save")
    args.add_argument("--suffix", default="")
    args.add_argument("--part", default="", help="only x0,y0,x1,y1 of the picture, in drawing units")
    args.add_argument("--changes", help="changes.json written by changes.py")
    args = args.parse_args(argv)
    t = time.time()
    stage.clear()
    stage.assemble()
    print(f"SITE built in {time.time() - t:.1f}s, {len(bpy.data.objects)} objects", flush=True)
    stage.settings(args.scale, args.samples)
    if args.part:
        x0, y0, x1, y1 = map(float, args.part.split(","))
        stage.frame_part(x0, y0, x1, y1)
    if args.save:
        stage.keyframes()
        bpy.ops.wm.save_as_mainfile(filepath=args.save)
    names = [state.name for state in STATES] if args.states == "all" else args.states.split(",")
    changes = {}
    if args.changes:
        with open(args.changes, encoding="utf-8") as file:
            changes = json.load(file)
    for name in names:
        t = time.time()
        stage.show(INDEX[name])
        if args.changes:
            stage.frame_part(*changes.get(name, stage.WHOLE), crop=False)
        bpy.context.scene.render.filepath = os.path.join(os.path.abspath(args.out), f"{name}{args.suffix}.png")
        bpy.ops.render.render(write_still=True)
        print(f"SITE {name} rendered in {time.time() - t:.1f}s", flush=True)


main()
