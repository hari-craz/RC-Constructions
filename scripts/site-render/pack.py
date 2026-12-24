"""Turns the rendered build states into the small pictures the website plays.

python scripts/site-render/pack.py [--renders <folder with one PNG per state>]
    [--life <folder written by life.py>] [--out src/assets/site] [--sheet contact.png]

The first picture and a few others are stored whole. Every other state is stored as a patch: only
the area that differs from the picture before it, with soft transparent edges, so a set weighs a
little over half of what 44 whole pictures would. Three sets are written: `wide` for the site window
beside the text, `fine` for the same window on dense and very large screens, and `narrow` for the
layer behind the text below 1024 px, which is toned down until light text keeps a contrast of 4.5:1
on every pixel of it.

The car and the people who move on the finished site become sprite sheets, listed in life.json.
"""

import argparse
import json
import os
import shutil
from concurrent.futures import ProcessPoolExecutor

import cv2
import numpy as np

from states import STATES

HERE = os.path.dirname(os.path.abspath(__file__))
# What the renders cover, in drawing units (stage.py COVER)
COVER = {"x": -140, "y": -420, "width": 1400, "height": 1420}
FORMWORK = np.array([0x22, 0x26, 0x23], np.float32)  # --color-formwork-dark, as blue, green, red
SETS = {
    # pixels per drawing unit, WebP quality, brightest luminance allowed (None: untouched)
    "fine": {"scale": 1.75, "quality": 52, "limit": None},
    "wide": {"scale": 1.25, "quality": 60, "limit": None},
    "narrow": {"scale": 0.93, "quality": 60, "limit": 0.074},
}
BRIGHT = 0.62  # luminance of sunlit plaster and lit windows: the brightest things in the renders
CHANGE = 6  # differences below this many levels (of 255) are render noise
ATTEMPTS = 16  # at a picture that has to stay dark behind text
SOFT = 9  # feather of a patch edge, in drawing units


def linear(srgb):
    c = np.clip(srgb, 0, 255) / 255.0
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def encoded(lin):
    c = np.clip(lin, 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055) * 255.0


def fade_edges(picture):
    """Sky and earth run out into the window's own colour, for windows taller than the picture."""
    h = picture.shape[0]
    y = COVER["y"] + (np.arange(h) + 0.5) / h * COVER["height"]
    top = np.clip((y - COVER["y"]) / 170, 0, 1)
    bottom = np.clip((COVER["y"] + COVER["height"] - y) / 190, 0, 1)
    keep = (top * top * (3 - 2 * top) * bottom * bottom * (3 - 2 * bottom))[:, None, None].astype(np.float32)
    return picture * keep + FORMWORK * (1 - keep)


def tone_down(picture, limit):
    """Dims the picture so that nothing is brighter than `limit` (relative luminance).

    Shadows are dimmed less than highlights, so the building stays readable as a picture.
    """
    lin = linear(picture)
    lum = (lin @ np.array([0.0722, 0.7152, 0.2126], np.float32))[..., None]
    wanted = limit * np.power(np.minimum(lum / BRIGHT, 1.0), 0.72)
    return encoded(lin * wanted / np.maximum(lum, 1e-5)).astype(np.float32)


def sized(picture, scale):
    size = (round(COVER["width"] * scale), round(COVER["height"] * scale))
    return cv2.resize(picture, size, interpolation=cv2.INTER_AREA if picture.shape[1] > size[0] else cv2.INTER_CUBIC)


def patch(before, after, scale):
    """The part of `after` that differs from `before`: (x, y, picture with alpha), or None."""
    difference = cv2.GaussianBlur(np.abs(after - before).max(axis=2), (0, 0), 1.2 * scale)
    changed = (difference > CHANGE).astype(np.uint8)
    changed = cv2.morphologyEx(changed, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    if not changed.any():
        return None
    grow = max(3, round(SOFT * scale) | 1)
    disc = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (grow * 2 + 1, grow * 2 + 1))
    area = cv2.morphologyEx(cv2.dilate(changed, disc), cv2.MORPH_CLOSE, disc)
    alpha = cv2.GaussianBlur(area.astype(np.float32), (0, 0), grow / 2.6)
    alpha[alpha < 0.02] = 0
    ys, xs = np.nonzero(alpha)
    x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    cut = np.dstack([after[y0:y1, x0:x1], alpha[y0:y1, x0:x1] * 255.0])
    return int(x0), int(y0), cut


def write(path, picture, quality, limit=None):
    """Stores a picture. With a `limit` its brightest pixels stay near it in the stored file as well.

    Compression brightens small lamps and edges again, so those spots are dimmed and the picture is
    encoded once more; the darkest of a few attempts is kept.
    """
    picture = picture.astype(np.float32)
    best, data = np.inf, None
    for _ in range(ATTEMPTS if limit else 1):
        ok, attempt = cv2.imencode(
            ".webp", np.clip(np.rint(picture), 0, 255).astype(np.uint8), [cv2.IMWRITE_WEBP_QUALITY, quality]
        )
        if not ok:
            raise RuntimeError(f"could not encode {path}")
        if not limit:
            data = attempt
            break
        stored = cv2.imdecode(attempt, cv2.IMREAD_UNCHANGED).astype(np.float32)
        light = linear(stored[..., :3]) @ np.array([0.0722, 0.7152, 0.2126], np.float32) / limit
        if stored.shape[2] == 4:
            light[stored[..., 3] == 0] = 0
        if light.max() < best:
            best, data = light.max(), attempt
        if best <= 1.1:
            break
        dim = cv2.dilate(np.maximum(light / 1.1, 1).astype(np.float32), np.ones((5, 5), np.uint8)) ** 1.5
        picture[..., :3] = encoded(linear(picture[..., :3]) / dim[..., None])
    if limit and best > 1.3:
        raise RuntimeError(f"{path} is too bright for text over it")
    data.tofile(path)
    return cv2.imdecode(data, cv2.IMREAD_UNCHANGED).astype(np.float32), len(data)


def lay(picture, x, y, cut):
    """Lays a patch over a picture, as the website does."""
    h, w = cut.shape[:2]
    alpha = cut[..., 3:] / 255.0
    out = picture.copy()
    out[y : y + h, x : x + w] = cut[..., :3] * alpha + out[y : y + h, x : x + w] * (1 - alpha)
    return out


def read(folder, name, before):
    """A render as blue, green, red. Where it is transparent nothing was rendered: nothing changed."""
    picture = load(os.path.join(folder, f"{name}.png"))
    if picture.shape[2] == 4:
        empty = picture[..., 3] < 255
        picture = picture[..., :3].copy()
        if empty.any():
            picture[empty] = before[empty]
    return picture


def pack(folder, out, name, draft, sheet):
    spec = SETS[name]
    target = os.path.join(out, name)
    shutil.rmtree(target, ignore_errors=True)
    os.makedirs(target)
    # `shown` is what the website shows, `clean` the same before compression: changes are looked for
    # in the clean one, so compression never counts as a change
    shown = clean = render = None
    frames, total, kept = [], 0, []
    for i, state in enumerate(STATES):
        render = read(folder, state.name, render)
        picture = sized(render.astype(np.float32), spec["scale"])
        if spec["limit"]:
            picture = tone_down(picture, spec["limit"])
        picture = fade_edges(picture)
        file = f"{i:02d}-{state.name}.webp"
        frame = {"name": state.name, "part": state.part, "reveal": state.reveal, "weight": state.weight}
        cut = None if state.key else patch(clean, picture, spec["scale"])
        if draft and not cut and not state.key:
            cut = (0, 0, np.zeros((2, 2, 4), np.float32))
        if state.key:
            shown, size = write(os.path.join(target, file), picture, spec["quality"], spec["limit"])
            clean = picture
            frame |= {"key": True, "x": 0, "y": 0, "w": picture.shape[1], "h": picture.shape[0]}
        elif cut:
            x, y, pixels = cut
            decoded, size = write(os.path.join(target, file), pixels, spec["quality"], spec["limit"])
            clean, shown = lay(clean, x, y, pixels), lay(shown, x, y, decoded)
            frame |= {"key": False, "x": x, "y": y, "w": pixels.shape[1], "h": pixels.shape[0]}
        else:
            raise SystemExit(f"{state.name} looks the same as the state before it")
        total += size
        kept.append(shown)
        frames.append(frame | {"file": file, "bytes": size})
        print(f"{name} {file:22s} {frame['w']:5d} x {frame['h']:4d} {size / 1024:7.1f} kB  {state.reveal}")
    print(f"{name}: {total / 1024:.0f} kB in {len(frames)} pictures")
    if sheet:
        contact_sheet(f"{os.path.splitext(sheet)[0]}-{name}.png", kept)
    first = frames[0]
    return {"width": first["w"], "height": first["h"], "frames": frames}


def load(path):
    return cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_UNCHANGED)


def cut_out(folder, name, i):
    """One view of the car or a person, laid over the shadow it throws."""
    path = os.path.join(folder, f"{name}-{i:02d}")
    view, ground = load(f"{path}.png").astype(np.float32), load(f"{path}-ground.png").astype(np.float32)
    bare = f"{path}-bare.png" if os.path.exists(f"{path}-bare.png") else os.path.join(folder, f"{name}-bare.png")
    bare = load(bare).astype(np.float32)
    with_it, without = (cv2.GaussianBlur(p[..., :3].mean(axis=2), (0, 0), 1.2) for p in (ground, bare))
    shade = 1 - with_it / np.maximum(without, 1)
    # Render noise is not a shadow, and on ground that is nearly black there is none to be seen
    shade = np.where(bare[..., 3] > 0, np.clip((shade - 0.06) / 0.94, 0, 1), 0) * np.clip((without - 8) / 12, 0, 1)
    solid = view[..., 3] / 255
    alpha = solid + shade * (1 - solid)
    colour = view[..., :3] * (solid / np.maximum(alpha, 1e-4))[..., None]
    return np.dstack([colour, alpha * 255]).round().astype(np.uint8)


def lamp_light(folder, name):
    """What the headlamps add to the road, as a picture to lay over any stretch of it."""
    on, off = (load(os.path.join(folder, f"{name}-{key}.png"))[..., :3].astype(np.float32) for key in ("on", "off"))
    # Smooth, because the grain of the road stays where it is while the light moves on
    road = cv2.GaussianBlur(off, (0, 0), 6)
    gain = np.clip(cv2.GaussianBlur(on - off, (0, 0), 2.5), 0, None)
    alpha = (gain / (255 - road)).max(axis=2, keepdims=True)
    return np.dstack([road + gain / np.maximum(alpha, 1e-4), alpha * 255]).clip(0, 255).astype(np.uint8)


def pack_life(folder, out):
    """One sheet of equal cells for the car and for each walker, trimmed to what is really in them."""
    with open(os.path.join(folder, "life.json"), encoding="utf-8") as file:
        life = json.load(file)
    target = os.path.join(out, "life")
    shutil.rmtree(target, ignore_errors=True)
    os.makedirs(target)
    car, walkers = life["car"], life["walkers"]
    for sheet, count in ((car, car["views"]), (car["light"], 1), *((w, 2 * w["phases"]) for w in walkers)):
        name = os.path.splitext(sheet["file"])[0]
        if sheet is car["light"]:
            cells = lamp_light(folder, name)[None]
        else:
            cells = np.stack([cut_out(folder, name, i) for i in range(count)])
        # Shadows and light fade out over a long way: what is nearly clear is left out
        cells[..., 3] = np.where(cells[..., 3] < 6, 0, cells[..., 3])
        cells[cells[..., 3] == 0] = 0
        seen = cells[..., 3].max(axis=0) > 0
        ys, xs = np.nonzero(seen.any(axis=1))[0], np.nonzero(seen.any(axis=0))[0]
        y0, y1, x0, x1 = ys[0], ys[-1] + 1, xs[0], xs[-1] + 1
        cells = cells[:, y0:y1, x0:x1]
        h, w = cells.shape[1:3]
        columns = sheet["columns"]
        rows = [np.hstack(cells[i : i + columns]) for i in range(0, count, columns)]
        _, size = write(os.path.join(target, sheet["file"]), np.vstack(rows), 68)
        sheet |= {
            "x": round(sheet["x"] + int(x0) / life["scale"], 2), "y": round(sheet["y"] + int(y0) / life["scale"], 2),
            "w": w, "h": h,
        }
        print(f"life {sheet['file']:14s} {count} cells of {w} x {h}  {size / 1024:.1f} kB")
    save(os.path.join(out, "life.json"), life)


def save(path, data):
    with open(path, "w", encoding="utf-8", newline="\n") as file:
        json.dump(data, file, indent=2)
        file.write("\n")


def contact_sheet(path, pictures):
    wide = 300
    size = (wide, round(wide * pictures[0].shape[0] / pictures[0].shape[1]))
    cells = [cv2.resize(p, size, interpolation=cv2.INTER_AREA).astype(np.uint8) for p in pictures]
    for cell, state in zip(cells, STATES):
        cv2.putText(cell, state.name, (8, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1, cv2.LINE_AA)
    while len(cells) % 8:
        cells.append(np.zeros_like(cells[0]))
    rows = [np.hstack(cells[i : i + 8]) for i in range(0, len(cells), 8)]
    cv2.imencode(".png", np.vstack(rows))[1].tofile(path)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--renders")
    parser.add_argument("--life")
    parser.add_argument("--out", default=os.path.join(HERE, "../../src/assets/site"))
    parser.add_argument("--sheet")
    parser.add_argument("--draft", action="store_true", help="accept states that have nothing new yet")
    args = parser.parse_args()
    os.makedirs(args.out, exist_ok=True)
    if args.life:
        pack_life(args.life, args.out)
    if args.renders:
        with ProcessPoolExecutor(len(SETS)) as pool:
            jobs = {name: pool.submit(pack, args.renders, args.out, name, args.draft, args.sheet) for name in SETS}
            sets = {name: job.result() for name, job in jobs.items()}
        save(os.path.join(args.out, "scene.json"), {"cover": COVER, "sets": sets})


if __name__ == "__main__":
    main()
