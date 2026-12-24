"""Finds the part of the picture that each build state changes, in small renders of every state.

python scripts/site-render/changes.py --renders <folder with one small PNG per state> --out changes.json

render.py --changes then renders only those parts at full size. Areas are x0, y0, x1, y1 in drawing
units with a margin round them; pictures that are stored whole are not listed.
"""

import argparse
import json
import os

import cv2
import numpy as np

from pack import COVER
from states import STATES

CHANGE = 5  # levels of 255: a little finer than what pack.py counts as a change
MARGIN = 30  # drawing units, more than the feather of a patch


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--renders", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    before, areas, total = None, {}, 0.0
    for state in STATES:
        file = os.path.join(args.renders, f"{state.name}.png")
        picture = cv2.imdecode(np.fromfile(file, np.uint8), cv2.IMREAD_COLOR).astype(np.float32)
        share = 1.0
        if not state.key:
            unit = picture.shape[1] / COVER["width"]
            difference = cv2.GaussianBlur(np.abs(picture - before).max(axis=2), (0, 0), 1.2)
            changed = cv2.morphologyEx((difference > CHANGE).astype(np.uint8), cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
            ys, xs = np.nonzero(changed)
            if not len(xs):
                raise SystemExit(f"{state.name} looks the same as the state before it")
            x0, x1 = (COVER["x"] + edge / unit for edge in (xs.min(), xs.max() + 1))
            y0, y1 = (COVER["y"] + edge / unit for edge in (ys.min(), ys.max() + 1))
            x0, x1 = max(COVER["x"], x0 - MARGIN), min(COVER["x"] + COVER["width"], x1 + MARGIN)
            y0, y1 = max(COVER["y"], y0 - MARGIN), min(COVER["y"] + COVER["height"], y1 + MARGIN)
            areas[state.name] = [round(value, 1) for value in (x0, y0, x1, y1)]
            share = (x1 - x0) * (y1 - y0) / (COVER["width"] * COVER["height"])
        total += share
        print(f"{state.name:10s} {share:5.0%}")
        before = picture
    print(f"{total:.1f} pictures instead of {len(STATES)}")
    with open(args.out, "w", encoding="utf-8", newline="\n") as file:
        json.dump(areas, file, indent=1)
        file.write("\n")


if __name__ == "__main__":
    main()
