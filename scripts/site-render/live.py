"""Shows the site being built, live, inside a Blender window that is already open.

Save the model with `render.py --save site.blend`, then run this once in that window (Scripting tab,
or the Python console):

    LIVE = {"model": r"<site.blend>", "picture": r"<png>"}; exec(open(r"<this file>").read())

It works in a scene and a workspace tab of its own ("RC Constructions") and only ever removes what
it brought in itself. Whenever the model is saved again it is loaded and the build is played, from
the empty plot to the finished house; whenever the picture changes, it is shown beside the model.
"""

import os
import traceback

import bpy

NAME = "RC Constructions"
SETTINGS = globals().get("LIVE", {})
MODEL, PICTURE, CAPTURE = (SETTINGS.get(key) for key in ("model", "picture", "capture"))
seen = {"model": None, "picture": None, "frame": None, "loaded": []}


def changed(kind, path):
    """The file's time if it is there and has changed since it was last asked for."""
    time = os.path.getmtime(path) if path and os.path.exists(path) else None
    if time is None or time == seen[kind]:
        return False
    seen[kind] = time
    return True


def areas(kind):
    for window in bpy.context.window_manager.windows:
        if window.workspace.name != NAME:
            continue
        for area in window.screen.areas:
            if area.type == kind:
                yield window, area, next(r for r in area.regions if r.type == "WINDOW")


def own_workspace():
    """A copy of the current workspace, so the original tab stays as it was."""
    window = bpy.context.window_manager.windows[0]
    if NAME in bpy.data.workspaces:
        window.workspace = bpy.data.workspaces[NAME]
        LAYOUT.clear()
        return
    before = set(bpy.data.workspaces)
    with bpy.context.temp_override(window=window):
        bpy.ops.workspace.duplicate()
    copy = (set(bpy.data.workspaces) - before).pop()
    copy.name = NAME
    window.workspace = copy


def close(kind):
    for window, area, _ in areas(kind):
        with bpy.context.temp_override(window=window, area=area):
            bpy.ops.screen.area_close()
        return True  # the list of areas has changed: one per step
    return False


def split():
    window, view, region = max(areas("VIEW_3D"), key=lambda item: item[1].width)
    with bpy.context.temp_override(window=window, area=view, region=region):
        tall = view.height > view.width
        bpy.ops.screen.area_split(direction="HORIZONTAL" if tall else "VERTICAL", factor=0.5)


def picture_pane():
    panes = [area for _, area, _ in areas("VIEW_3D")]
    if len(panes) > 1:
        max(panes, key=lambda area: (area.y, area.x)).type = "IMAGE_EDITOR"


# Every layout change invalidates Blender's list of areas, so they run one per tick
LAYOUT = [own_workspace, lambda: close("OUTLINER"), lambda: close("PROPERTIES"), split, picture_pane]


def exists(item):
    try:
        return bool(item.name)
    except ReferenceError:  # deleted by hand, or undone
        return False


def load():
    """Brings in the scene of the saved model, then lets go of the one it replaces."""
    earlier = [item for item in seen["loaded"] if exists(item)]
    before = set(bpy.data.user_map())
    with bpy.data.libraries.load(MODEL) as (found, wanted):
        wanted.scenes = found.scenes[:1]
    scene = wanted.scenes[0]
    seen["loaded"] = [item for item in bpy.data.user_map() if item not in before]
    for window in bpy.context.window_manager.windows:
        if window.workspace.name == NAME:
            window.scene = scene
    bpy.data.batch_remove(earlier)
    scene.name = NAME
    scene.frame_set(0)
    seen["frame"] = 0


def frame_view():
    """Looks through the site camera with solid shading: instant, whatever the materials cost."""
    for window, area, region in areas("VIEW_3D"):
        space = area.spaces.active
        space.region_3d.view_perspective = "CAMERA"
        space.shading.type = "SOLID"
        space.shading.color_type = "MATERIAL"
        space.shading.show_shadows = True
        space.shading.show_cavity = True
        space.overlay.show_overlays = False
        space.show_gizmo = False
        space.show_region_toolbar = False
        with bpy.context.temp_override(window=window, area=area, region=region):
            bpy.ops.view3d.view_center_camera()
        area.tag_redraw()


def show_picture():
    image = bpy.data.images.load(PICTURE, check_existing=True)
    image.use_fake_user = True
    image.reload()
    for window, area, region in areas("IMAGE_EDITOR"):
        area.spaces.active.image = image
        with bpy.context.temp_override(window=window, area=area, region=region):
            bpy.ops.image.view_all(fit_view=True)
        area.tag_redraw()


def capture():
    window = bpy.context.window_manager.windows[0]
    with bpy.context.temp_override(window=window):
        bpy.ops.screen.screenshot(filepath=CAPTURE)


def tick():
    try:
        if LAYOUT:
            LAYOUT.pop(0)()
            return 0.4
        if changed("model", MODEL):
            load()
            frame_view()
            return 0.6
        if seen["frame"] is not None:  # play the build once, then rest on the finished house
            scene = bpy.data.scenes[NAME]
            seen["frame"] += 1
            scene.frame_set(seen["frame"])
            if seen["frame"] >= scene.frame_end:
                seen["frame"] = None
                if CAPTURE:
                    bpy.app.timers.register(capture, first_interval=1)
            return 0.18
        if changed("picture", PICTURE):
            show_picture()
    except Exception:  # keep the window alive whatever a half-finished edit does
        traceback.print_exc()
    return 1.5


# Running the script again replaces the earlier watcher instead of adding a second one
previous = bpy.app.driver_namespace.get("rc_live_tick")
if previous and bpy.app.timers.is_registered(previous):
    bpy.app.timers.unregister(previous)
bpy.app.driver_namespace["rc_live_tick"] = tick
bpy.app.timers.register(tick, first_interval=0.3, persistent=True)
