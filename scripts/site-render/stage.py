"""Camera, light and render settings, and the scene assembly shared by every script."""

import math

import bpy
from mathutils import Vector

import building
import garden
import kit
import materials
import plot
import works
from kit import AXIS, DISTANCE, EYE, INDEX, LAST, PREFIX, U, lamp, mx, mz, visible_in

# What the picture covers, in drawing units. The website crops it to the window it has.
COVER = {"x0": -140, "x1": 1260, "y0": -420, "y1": 1000}
# The low sun: compass angle from straight ahead (negative: from the right) and height, in degrees
SUN = {"azimuth": -52.0, "height": 19.0}


def camera():
    width = (COVER["x1"] - COVER["x0"]) * U
    data = bpy.data.cameras.new(PREFIX + "camera")
    data.sensor_fit = "HORIZONTAL"
    data.sensor_width = 36.0
    data.lens = 36.0 * DISTANCE / width
    centre_x = mx((COVER["x0"] + COVER["x1"]) / 2)
    centre_z = mz((COVER["y0"] + COVER["y1"]) / 2)
    data.shift_x = (centre_x - AXIS) / width
    data.shift_y = (centre_z - EYE) / width
    data.clip_end = 400
    obj = bpy.data.objects.new(PREFIX + "camera", data)
    obj.location = (AXIS, -DISTANCE, EYE)
    obj.rotation_euler = (math.pi / 2, 0, 0)
    bpy.context.scene.collection.objects.link(obj)
    bpy.context.scene.camera = obj
    return obj


def sun_direction():
    """The way the sunlight travels."""
    az, el = math.radians(SUN["azimuth"]), math.radians(SUN["height"])
    return Vector((math.cos(el) * math.sin(az), math.cos(el) * math.cos(az), -math.sin(el)))


# Late afternoon and evening: colours from the horizon up (sine of the height, colour), the clouds, how
# bright the sky looks (`seen`) and how much light it gives, and the camera's exposure
SKIES = {
    "day": {
        "bands": (
            (0.0, (0.95, 0.74, 0.52)), (0.05, (0.74, 0.66, 0.56)), (0.13, (0.42, 0.54, 0.62)),
            (0.30, (0.175, 0.31, 0.44)), (0.6, (0.075, 0.16, 0.28)),
        ),
        "cloud": (1.0, 0.86, 0.70), "shade": (0.36, 0.42, 0.48), "cover": 0.5,
        "seen": 0.8, "light": 0.8, "blue": 0.25, "air": (0.15, 0.21, 0.29), "glow": (3.2, 1.9, 0.95),
        "exposure": 0.36,
    },
    "evening": {
        "bands": (
            (0.0, (0.60, 0.25, 0.085)), (0.05, (0.40, 0.205, 0.105)), (0.12, (0.165, 0.135, 0.13)),
            (0.24, (0.054, 0.068, 0.083)), (0.55, (0.016, 0.022, 0.029)),
        ),
        "cloud": (0.36, 0.17, 0.10), "shade": (0.034, 0.042, 0.052), "cover": 0.5,
        "seen": 0.95, "light": 1.7, "blue": 0.75, "air": (0.070, 0.098, 0.150), "glow": (0.35, 0.15, 0.07),
        "exposure": 0.0,
    },
}


def sky(mood):
    """A graded sky with high cloud. The clouds lie on a level sheet, so they close up at the horizon."""
    tone = SKIES[mood]
    world = bpy.data.worlds.get(PREFIX + mood) or bpy.data.worlds.new(PREFIX + mood)
    if world.node_tree is None:
        world.use_nodes = True
    world.node_tree.nodes.clear()
    n = materials.Nodes(world.node_tree)
    out = n.add("ShaderNodeOutputWorld")
    direction = n.add("ShaderNodeTexCoord").outputs["Generated"]
    x, y, up = n.add("ShaderNodeSeparateXYZ", {0: direction}).outputs[:3]
    height = n.math("MAXIMUM", up, 0.0)
    colour = n.ramp(height, *tone["bands"])
    reach = n.math("ADD", height, 0.075)
    sheet = n.add("ShaderNodeCombineXYZ", {0: n.math("DIVIDE", x, reach), 1: n.math("DIVIDE", y, reach), 2: 0.0}).outputs[0]
    streaks = n.add("ShaderNodeMapping", {"Vector": sheet, "Rotation": (0, 0, 0.5), "Scale": (0.42, 1.0, 1.0)}).outputs[0]
    broad = n.noise(streaks, 0.55, 3.0, 0.5, 0.6)
    fine = n.noise(streaks, 1.9, 9.0, 0.62, 0.9)
    body = n.math("ADD", n.math("MULTIPLY", broad, 0.62), n.math("MULTIPLY", fine, 0.38))
    cover = n.add("ShaderNodeMapRange", {0: body, 1: 0.47, 2: 0.70}, interpolation_type="SMOOTHSTEP").outputs[0]
    lit = n.add("ShaderNodeMapRange", {0: n.math("SUBTRACT", fine, n.math("MULTIPLY", height, 0.9)), 1: 0.20, 2: 0.58}).outputs[0]
    cloud = n.mix(lit, tone["shade"], tone["cloud"])
    haze = n.math("SUBTRACT", 1.0, n.math("POWER", n.math("SUBTRACT", 1.0, height), 9.0))
    amount = n.math("MULTIPLY", n.math("MULTIPLY", cover, tone["cover"]), n.math("ADD", n.math("MULTIPLY", haze, 0.85), 0.15))
    colour = n.mix(amount, colour, cloud)
    seen = n.add("ShaderNodeBackground", {"Color": colour, "Strength": tone["seen"]}).outputs[0]
    toward = n.add("ShaderNodeVectorMath", {0: direction, 1: -sun_direction()}, operation="DOT_PRODUCT").outputs["Value"]
    halo = n.math("POWER", n.math("MAXIMUM", toward, 0.0), 7.0)
    # What lights the scene is mostly the blue sky overhead, not the coloured strip the camera sees
    colour = n.mix(tone["blue"], colour, tone["air"])
    colour = n.mix(halo, colour, n.mix(1.0, colour, tone["glow"], "ADD"))
    light = n.add("ShaderNodeBackground", {"Color": colour, "Strength": tone["light"]}).outputs[0]
    is_camera = n.add("ShaderNodeLightPath").outputs["Is Camera Ray"]
    n.tree.links.new(n.add("ShaderNodeMixShader", {0: is_camera, 1: light, 2: seen}).outputs[0], out.inputs["Surface"])
    return world


def lights():
    """The sun goes down when the windows light up; a little western glow stays."""
    lamp("sun", "SUN", 6.6, (1.0, 0.74, 0.50), sun_direction(), dies="dusk", angle=math.radians(2.2))
    lamp("afterglow", "SUN", 0.20, (1.0, 0.60, 0.42), sun_direction(), born="dusk", angle=math.radians(40))
    for mood in SKIES:
        sky(mood)


def mood(state):
    """The sky that belongs to a build state."""
    return "evening" if state >= INDEX["dusk"] else "day"


def settings(scale=0.5, samples=48):
    scene = bpy.context.scene
    render = scene.render
    render.engine = "CYCLES"
    render.resolution_x = round((COVER["x1"] - COVER["x0"]) * scale)
    render.resolution_y = round((COVER["y1"] - COVER["y0"]) * scale)
    render.resolution_percentage = 100
    render.image_settings.file_format = "PNG"
    cycles = scene.cycles
    cycles.device = "CPU"
    cycles.samples = samples
    cycles.use_adaptive_sampling = True
    cycles.adaptive_threshold = 0.02
    cycles.use_denoising = True
    cycles.max_bounces = 7
    cycles.diffuse_bounces = 3
    cycles.glossy_bounces = 3
    cycles.transparent_max_bounces = 12
    cycles.caustics_reflective = cycles.caustics_refractive = False
    cycles.sample_clamp_indirect = 6.0
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"


WHOLE = (COVER["x0"], COVER["y0"], COVER["x1"], COVER["y1"])


def frame_part(x0, y0, x1, y1, crop=True):
    """Renders only this part of the picture (drawing units), at the same size. Without `crop` the
    file keeps the size of the whole picture and the rest of it is transparent."""
    render = bpy.context.scene.render
    width, height = COVER["x1"] - COVER["x0"], COVER["y1"] - COVER["y0"]
    render.use_border, render.use_crop_to_border = True, crop
    if not crop:
        render.image_settings.color_mode = "RGBA"
    render.border_min_x, render.border_max_x = ((x - COVER["x0"]) / width for x in (x0, x1))
    render.border_min_y, render.border_max_y = ((COVER["y1"] - y) / height for y in (y1, y0))


def clear():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def show(state):
    """Shows exactly the objects that exist in a build state."""
    now = mood(state)
    bpy.context.scene.world = bpy.data.worlds[PREFIX + now]
    bpy.context.scene.view_settings.exposure = SKIES[now]["exposure"]
    for obj in bpy.context.scene.objects:
        if "born" in obj:
            hidden = not visible_in(obj, state)
            obj.hide_render = hidden
            obj.hide_viewport = hidden


def keyframes():
    """Frame n shows state n, so the timeline plays the build."""
    scene = bpy.context.scene
    scene.frame_start, scene.frame_end = 0, LAST
    for obj in scene.objects:
        if "born" not in obj:
            continue
        born, dies = obj["born"], obj["dies"]
        for frame, hidden in ((0, born > 0), (born, False), (dies, True)):
            if frame <= LAST:
                obj.hide_viewport = obj.hide_render = hidden
                obj.keyframe_insert("hide_viewport", frame=frame)
                obj.keyframe_insert("hide_render", frame=frame)


def assemble():
    m = materials.library()
    for part in (building, plot, works, garden):
        part.build(m)
    camera()
    lights()
    settings()
    show(LAST)
    return m


__all__ = ["assemble", "keyframes", "show", "settings", "frame_part", "WHOLE", "clear", "COVER", "kit"]
