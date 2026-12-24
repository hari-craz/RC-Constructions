"""Turns what hero.py made into the files the hero loads.

python scripts/site-render/pack_hero.py --bake <folder> --plants <folder> [--out src/assets/hero]

house.bin holds the corners (x y z as signed 16-bit steps of 0.5 mm, a glass flag, then the place in
the light picture as two unsigned 16-bit numbers) followed by the triangles as 16-bit indices.
hero.json says which triangles belong to which piece, in which order the pieces come apart and where
the plants stand. Axes are the website's: x to the right, y up, z towards the viewer.
"""

import argparse
import json
import os

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
STEP = 0.0005  # metres
LIGHT = {"light-large.webp": (3072, 78), "light-small.webp": (2048, 78)}
ROOF, UPPER, LOWER, PORCH, PLINTH, GARDEN = range(6)
TAKEN_DOWN = {ROOF: 0, UPPER: 1, LOWER: 2, PORCH: 3}


def load(path):
    return cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_UNCHANGED)


def store(path, picture, quality):
    ok, data = cv2.imencode(".webp", picture, [cv2.IMWRITE_WEBP_QUALITY, quality])
    if not ok:
        raise RuntimeError(f"could not encode {path}")
    data.tofile(path)
    print(f"{os.path.basename(path):20s} {picture.shape[1]} x {picture.shape[0]}  {len(data) / 1024:.0f} kB")


def fill(picture):
    """Spreads the colours at the edges of the baked areas over the empty pixels between them."""
    colour = picture.astype(np.float32)
    known = (picture.max(axis=2) > 0).astype(np.float32)
    levels = [(colour * known[..., None], known)]
    while min(levels[-1][1].shape) > 4:
        c, k = levels[-1]
        size = (k.shape[1] // 2, k.shape[0] // 2)
        levels.append((cv2.resize(c, size, interpolation=cv2.INTER_AREA), cv2.resize(k, size, interpolation=cv2.INTER_AREA)))
    c, k = levels.pop()
    below = c / np.maximum(k, 1e-4)[..., None]
    for c, k in reversed(levels):
        up = cv2.resize(below, (k.shape[1], k.shape[0]), interpolation=cv2.INTER_LINEAR)
        weight = np.minimum(k, 1)[..., None]
        below = np.where(k[..., None] > 1e-4, c / np.maximum(k, 1e-4)[..., None], 0) * weight + up * (1 - weight)
    return np.where(known[..., None] > 0, colour, below).round().clip(0, 255).astype(np.uint8)


def pack_mesh(bake, about, out):
    data = np.load(os.path.join(bake, "house.npz"))
    pos, uv, piece, glass = data["pos"], data["uv"], data["piece"], data["glass"]
    pos = np.stack([pos[:, 0], pos[:, 2], -pos[:, 1]], axis=1)
    rows = np.zeros(len(pos), np.dtype([("pos", "<i2", 3), ("glass", "<u2"), ("uv", "<u2", 2)]))
    rows["pos"] = np.rint(pos / STEP)
    rows["glass"] = np.repeat(glass, 3)
    rows["uv"] = np.rint(np.stack([uv[:, 0], 1 - uv[:, 1]], axis=1).clip(0, 1) * 65535)
    corner_piece = np.repeat(piece, 3)
    # Corners are shared inside a piece only, so every piece can move on its own
    keyed = np.zeros(len(rows), np.dtype([("row", rows.dtype), ("piece", "<i4")]))
    keyed["row"], keyed["piece"] = rows, corner_piece
    unique, first, inverse = np.unique(keyed.view(f"V{keyed.dtype.itemsize}"), return_index=True, return_inverse=True)
    if len(unique) > 65535:
        raise SystemExit("too many corners for 16-bit indices")
    with open(os.path.join(out, "house.bin"), "wb") as file:
        file.write(rows[first].tobytes())
        file.write(inverse.astype("<u2").tobytes())
    print(f"house.bin            {len(unique)} corners, {len(piece)} triangles, {(len(unique) * 12 + len(inverse) * 2) / 1024:.0f} kB")

    axis = np.array([about["centre"][0], 0, -about["centre"][1]])
    pieces = []
    for i, item in enumerate(about["pieces"]):
        mine = np.nonzero(corner_piece == i)[0]
        if not len(mine):
            raise SystemExit(f"{item['name']} has no triangles")
        if mine[-1] - mine[0] + 1 != len(mine):
            raise SystemExit(f"{item['name']} is not in one run")
        middle = (pos[mine].min(axis=0) + pos[mine].max(axis=0)) / 2
        pieces.append({"name": item["name"], "stage": item["stage"], "first": int(mine[0]), "count": len(mine), "middle": middle})
    order = sorted(
        (p for p in pieces if p["stage"] in TAKEN_DOWN), key=lambda p: (TAKEN_DOWN[p["stage"]], -p["middle"][1], p["middle"][0])
    )
    for piece in pieces:
        out_of = (piece["middle"] - axis) * (1, 0, 1)
        piece["out"] = [round(float(v), 2) for v in out_of]
        piece["order"] = round(order.index(piece) / (len(order) - 1), 4) if piece in order else None
        piece["kind"] = {GARDEN: "garden", PLINTH: "plinth"}.get(piece["stage"], "house")
        del piece["middle"], piece["stage"]
    return {"corners": len(unique), "indices": len(inverse), "step": STEP, "pieces": pieces}


def pack_plants(folder, about, out):
    """All plant pictures on one sheet, trimmed to what is in them."""
    cells = []
    for name, card in about["cards"].items():
        picture = load(os.path.join(folder, f"{name}.png"))
        ys, xs = np.nonzero(picture[..., 3] > 6)
        x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
        metre = card["w"] / card["width"]
        cells.append({
            "name": name, "picture": picture[y0:y1, x0:x1],
            "x": round((x0 - card["w"] / 2) / metre, 3), "width": round((x1 - x0) / metre, 3),
            "y": round((card["h"] - y1) / metre - 0.02, 3), "height": round((y1 - y0) / metre, 3),
        })
    cells.sort(key=lambda c: -c["picture"].shape[0])
    gap, wide = 8, 1024
    x = y = row = 0
    for cell in cells:
        h, w = cell["picture"].shape[:2]
        if x + w + gap > wide:
            x, y, row = 0, y + row, 0
        cell["at"] = (x + gap // 2, y + gap // 2, w, h)
        x, row = x + w + gap, max(row, h + gap)
    high = y + row
    sheet = np.zeros((high, wide, 4), np.uint8)
    cards = {}
    for cell in cells:
        cx, cy, w, h = cell["at"]
        sheet[cy : cy + h, cx : cx + w] = cell["picture"]
        cards[cell["name"]] = {
            "x": cell["x"], "y": cell["y"], "width": cell["width"], "height": cell["height"],
            "uv": [round(v, 5) for v in (cx / wide, cy / high, (cx + w) / wide, (cy + h) / high)],
        }
    store(os.path.join(out, "plants.webp"), sheet, 80)
    plants = [
        {"card": p["card"], "at": [p["at"][0], p["at"][2], round(-p["at"][1], 3)], "scale": p["scale"]} for p in about["plants"]
    ]
    return cards, plants


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--bake", required=True)
    parser.add_argument("--plants", required=True)
    parser.add_argument("--out", default=os.path.join(HERE, "../../src/assets/hero"))
    args = parser.parse_args()
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.bake, "hero.json"), encoding="utf-8") as file:
        about = json.load(file)
    x, y, z = about["centre"]
    hero = {
        "centre": [x, z, -y], "radius": about["radius"],
        "footprint": {"x0": about["footprint"][0], "x1": about["footprint"][1], "front": -about["front"]},
    } | pack_mesh(args.bake, about, args.out)
    hero["cards"], hero["plants"] = pack_plants(args.plants, about, args.out)
    light = fill(load(os.path.join(args.bake, "light.png"))[..., :3])
    for name, (size, quality) in LIGHT.items():
        if light.shape[0] < size:
            print(f"the bake is smaller than {name} wants")
        sized = light if light.shape[0] == size else cv2.resize(light, (size, size), interpolation=cv2.INTER_AREA if light.shape[0] > size else cv2.INTER_CUBIC)
        store(os.path.join(args.out, name), sized, quality)
    store(os.path.join(args.out, "still.webp"), cv2.resize(load(os.path.join(args.plants, "still.png")), (1000, 800), interpolation=cv2.INTER_AREA), 80)
    with open(os.path.join(args.out, "hero.json"), "w", encoding="utf-8", newline="\n") as file:
        json.dump(hero, file, indent=2)
        file.write("\n")


if __name__ == "__main__":
    main()
