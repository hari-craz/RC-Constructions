"""Procedural materials (no image files). Patterns use world position, so nothing needs unwrapping."""

import bpy

from kit import PREFIX


class Nodes:
    """Small wrapper that keeps node trees readable."""

    def __init__(self, tree):
        self.tree = tree

    def add(self, kind, inputs=None, **props):
        node = self.tree.nodes.new(kind)
        for key, value in props.items():
            setattr(node, key, value)
        for key, value in (inputs or {}).items():
            socket = node.inputs[key]
            if isinstance(value, bpy.types.NodeSocket):
                self.tree.links.new(value, socket)
            else:
                socket.default_value = value
        return node

    def math(self, op, a, b=0.0, clamp=False):
        return self.add("ShaderNodeMath", {0: a, 1: b}, operation=op, use_clamp=clamp).outputs[0]

    def noise(self, vector, scale, detail=6.0, roughness=0.55, distortion=0.0):
        return self.add(
            "ShaderNodeTexNoise",
            {"Vector": vector, "Scale": scale, "Detail": detail, "Roughness": roughness, "Distortion": distortion},
        ).outputs["Fac"]

    def ramp(self, fac, *stops):
        node = self.add("ShaderNodeValToRGB", {"Fac": fac})
        ramp = node.color_ramp
        while len(ramp.elements) < len(stops):
            ramp.elements.new(0.5)
        for element, (at, colour) in zip(ramp.elements, stops):
            element.position = at
            element.color = (*colour, 1.0) if len(colour) == 3 else colour
        return node.outputs["Color"]

    def mix(self, fac, a, b, blend="MIX"):
        node = self.add("ShaderNodeMix", data_type="RGBA", blend_type=blend)
        for socket, value in ((node.inputs[0], fac), (node.inputs[6], a), (node.inputs[7], b)):
            if isinstance(value, bpy.types.NodeSocket):
                self.tree.links.new(value, socket)
            else:
                socket.default_value = (*value, 1.0) if isinstance(value, tuple) and len(value) == 3 else value
        return node.outputs[2]

    def position(self):
        return self.add("ShaderNodeNewGeometry").outputs["Position"]

    def bump(self, height, strength, distance=0.01, normal=None):
        inputs = {"Height": height, "Strength": strength, "Distance": distance}
        if normal is not None:
            inputs["Normal"] = normal
        return self.add("ShaderNodeBump", inputs).outputs["Normal"]

    def wall_uv(self):
        """(along the wall, height) in metres on upright faces, (x, y) on level ones."""
        geo = self.add("ShaderNodeNewGeometry")
        p = self.add("ShaderNodeSeparateXYZ", {0: geo.outputs["Position"]}).outputs
        n = self.add("ShaderNodeSeparateXYZ", {0: geo.outputs["True Normal"]}).outputs
        side = self.math("GREATER_THAN", self.math("ABSOLUTE", n[0]), 0.7)
        level = self.math("GREATER_THAN", self.math("ABSOLUTE", n[2]), 0.7)
        upright = self.add("ShaderNodeMix", {0: side, 2: p[0], 3: p[1]}).outputs[0]
        u = self.add("ShaderNodeMix", {0: level, 2: upright, 3: p[0]}).outputs[0]
        v = self.add("ShaderNodeMix", {0: level, 2: p[2], 3: p[1]}).outputs[0]
        return self.add("ShaderNodeCombineXYZ", {0: u, 1: v}).outputs[0]


def material(name):
    name = PREFIX + name
    mat = bpy.data.materials.get(name)
    if mat:
        bpy.data.materials.remove(mat)
    mat = bpy.data.materials.new(name)
    if mat.node_tree is None:
        mat.use_nodes = True
    mat.node_tree.nodes.clear()
    nodes = Nodes(mat.node_tree)
    out = nodes.add("ShaderNodeOutputMaterial")
    return mat, nodes, out


def surface(name, colour, roughness=0.6, metallic=0.0, normal=None, specular=0.5, **extra):
    """A finished material from sockets or plain values."""
    mat, n, out = material(name)
    return mat, n, out, lambda **kw: _principled(n, out, colour, roughness, metallic, normal, specular, {**extra, **kw})


def _principled(n, out, colour, roughness, metallic, normal, specular, extra):
    inputs = {
        "Base Color": (*colour, 1.0) if isinstance(colour, tuple) and len(colour) == 3 else colour,
        "Roughness": roughness,
        "Metallic": metallic,
        "Specular IOR Level": specular,
    }
    if normal is not None:
        inputs["Normal"] = normal
    inputs.update(extra)
    shader = n.add("ShaderNodeBsdfPrincipled", inputs)
    n.tree.links.new(shader.outputs[0], out.inputs["Surface"])
    return shader


def plain(name, colour, roughness=0.6, metallic=0.0, specular=0.5, grain=0.0, grain_scale=6.0, bump=0.0):
    mat, n, out = material(name)
    p = n.position()
    base = (*colour, 1.0)
    normal = None
    if grain or bump:
        fine = n.noise(p, grain_scale, 8.0, 0.62)
        if grain:
            low = tuple(max(0.0, c * (1 - grain)) for c in colour)
            high = tuple(min(1.0, c * (1 + grain)) for c in colour)
            base = n.ramp(fine, (0.3, low), (0.7, high))
        if bump:
            normal = n.bump(n.noise(p, grain_scale * 9, 6.0), bump, 0.01)
    _principled(n, out, base, roughness, metallic, normal, specular, {})
    mat.diffuse_color = (*colour, 1.0)
    return mat


def emission(name, colour, strength):
    mat, n, out = material(name)
    shader = n.add("ShaderNodeEmission", {"Color": (*colour, 1.0), "Strength": strength})
    n.tree.links.new(shader.outputs[0], out.inputs["Surface"])
    return mat


def concrete(name="concrete", tint=(0.36, 0.355, 0.335), boards=True):
    mat, n, out = material(name)
    p = n.position()
    uv = n.wall_uv()
    cloud = n.noise(p, 0.9, 9.0, 0.62, 0.4)
    fine = n.noise(p, 14.0, 8.0, 0.65)
    colour = n.ramp(cloud, (0.28, tuple(c * 0.62 for c in tint)), (0.5, tint), (0.75, tuple(min(1, c * 1.22) for c in tint)))
    colour = n.mix(0.35, colour, n.ramp(fine, (0.3, (0.35, 0.35, 0.35)), (0.7, (0.7, 0.7, 0.68))), "OVERLAY")
    height = n.math("ADD", n.math("MULTIPLY", fine, 0.4), n.noise(p, 60.0, 4.0))
    if boards:
        # Shutter joints: 1.2 m sheets, stacked every 0.6 m
        joints = n.add(
            "ShaderNodeTexBrick",
            {"Vector": uv, "Scale": 1.0, "Mortar Size": 0.006, "Mortar Smooth": 0.3, "Brick Width": 1.2, "Row Height": 0.6},
            offset=0.0,
        ).outputs["Fac"]
        colour = n.mix(n.math("MULTIPLY", joints, 0.45), colour, (0.12, 0.118, 0.11))
        height = n.math("SUBTRACT", height, n.math("MULTIPLY", joints, 1.4))
    _principled(n, out, colour, 0.82, 0.0, n.bump(height, 0.35, 0.012), 0.3, {})
    return mat


def brick():
    mat, n, out = material("brick")
    uv = n.wall_uv()
    p = n.position()
    wobble = n.add("ShaderNodeVectorMath", {0: uv, 1: n.add("ShaderNodeVectorMath", {0: n.add("ShaderNodeTexNoise", {"Vector": p, "Scale": 5.0}).outputs["Color"], "Scale": 0.012}, operation="SCALE").outputs[0]}, operation="ADD").outputs[0]
    tex = n.add(
        "ShaderNodeTexBrick",
        {
            "Vector": wobble, "Color1": (0.40, 0.125, 0.06, 1), "Color2": (0.56, 0.23, 0.115, 1), "Mortar": (0.33, 0.31, 0.28, 1),
            "Scale": 1.0, "Mortar Size": 0.009, "Mortar Smooth": 0.25, "Bias": -0.1, "Brick Width": 0.235, "Row Height": 0.086,
        },
    )
    dirt = n.noise(p, 1.6, 8.0, 0.65)
    colour = n.mix(0.55, tex.outputs["Color"], n.ramp(dirt, (0.25, (0.28, 0.27, 0.26)), (0.75, (0.72, 0.70, 0.68))), "OVERLAY")
    height = n.math("SUBTRACT", n.noise(p, 45.0, 4.0), n.math("MULTIPLY", tex.outputs["Fac"], 1.6))
    _principled(n, out, colour, 0.88, 0.0, n.bump(height, 0.6, 0.012), 0.25, {})
    return mat


def plaster(name="plaster", tint=(0.78, 0.765, 0.72)):
    mat, n, out = material(name)
    p = n.position()
    stretch = n.add("ShaderNodeMapping", {"Vector": p, "Scale": (1.6, 1.6, 0.28)}).outputs[0]
    streak = n.noise(stretch, 1.5, 9.0, 0.66, 0.3)
    colour = n.ramp(streak, (0.24, tuple(c * 0.86 for c in tint)), (0.52, tint), (0.8, tuple(min(1, c * 1.04) for c in tint)))
    height = n.noise(p, 34.0, 5.0, 0.6)
    _principled(n, out, colour, 0.75, 0.0, n.bump(height, 0.12, 0.006), 0.3, {})
    return mat


def timber(name="timber", dark=(0.105, 0.043, 0.018), light=(0.31, 0.145, 0.062), board=0.12, upright=False):
    mat, n, out = material(name)
    uv = n.wall_uv()
    parts = n.add("ShaderNodeSeparateXYZ", {0: uv}).outputs
    along, across = (parts[1], parts[0]) if upright else (parts[0], parts[1])
    index = n.math("FLOOR", n.math("DIVIDE", across, board))
    seed = n.add("ShaderNodeTexWhiteNoise", {"W": index}, noise_dimensions="1D").outputs["Value"]
    grain_at = n.add("ShaderNodeCombineXYZ", {0: n.math("MULTIPLY", along, 0.9), 1: n.math("MULTIPLY", across, 26.0), 2: n.math("MULTIPLY", seed, 40.0)}).outputs[0]
    grain = n.noise(grain_at, 1.6, 7.0, 0.62, 1.2)
    colour = n.ramp(grain, (0.28, dark), (0.72, light))
    colour = n.mix(n.math("MULTIPLY", seed, 0.45), colour, dark)
    gap = n.math("LESS_THAN", n.math("FRACT", n.math("DIVIDE", across, board)), 0.07)
    colour = n.mix(n.math("MULTIPLY", gap, 0.8), colour, (0.01, 0.006, 0.004))
    height = n.math("SUBTRACT", n.math("MULTIPLY", grain, 0.35), gap)
    _principled(n, out, colour, 0.48, 0.0, n.bump(height, 0.5, 0.01), 0.45, {})
    return mat


def soil(name="soil", dark=(0.056, 0.036, 0.024), light=(0.200, 0.132, 0.086)):
    """Trodden red earth: damp and dry patches, grit and small stones."""
    mat, n, out = material(name)
    p = n.position()
    big = n.noise(p, 0.22, 6.0, 0.6, 0.7)
    small = n.noise(p, 5.0, 10.0, 0.72)
    tone = n.math("ADD", n.math("MULTIPLY", big, 0.62), n.math("MULTIPLY", small, 0.38))
    colour = n.ramp(tone, (0.34, dark), (0.52, tuple((a + b) / 2 for a, b in zip(dark, light))), (0.68, light))
    grit = n.add("ShaderNodeTexVoronoi", {"Vector": p, "Scale": 6.5, "Randomness": 1.0})
    stone = n.math("LESS_THAN", grit.outputs["Distance"], n.math("MULTIPLY", n.noise(p, 0.8, 3.0), 0.30))
    grey = n.ramp(n.add("ShaderNodeSeparateColor", {0: grit.outputs["Color"]}).outputs[0], (0.0, (0.10, 0.082, 0.066)), (1.0, (0.27, 0.235, 0.20)))
    colour = n.mix(n.math("MULTIPLY", stone, 0.75), colour, grey)
    height = n.math("ADD", small, n.math("MULTIPLY", stone, 0.35))
    rough = n.ramp(tone, (0.34, (0.62, 0.62, 0.62)), (0.5, (0.95, 0.95, 0.95)))
    _principled(n, out, colour, rough, 0.0, n.bump(height, 0.85, 0.06), 0.22, {})
    return mat


def strata():
    """The cut face of the ground: topsoil, red laterite, clay with stones and weathered rock."""
    mat, n, out = material("strata")
    p = n.position()
    z = n.add("ShaderNodeSeparateXYZ", {0: p}).outputs[2]
    flat = n.add("ShaderNodeMapping", {"Vector": p, "Scale": (0.22, 0.22, 0.8)}).outputs[0]
    wavy = n.math("ADD", z, n.math("MULTIPLY", n.math("SUBTRACT", n.noise(flat, 0.8, 5.0, 0.6), 0.5), 1.7))
    depth = n.math("DIVIDE", n.math("MULTIPLY", wavy, -1.0), 10.0)
    colour = n.ramp(
        depth,
        (0.0, (0.017, 0.013, 0.010)), (0.035, (0.030, 0.021, 0.015)), (0.07, (0.075, 0.043, 0.027)),
        (0.17, (0.098, 0.058, 0.037)), (0.25, (0.092, 0.066, 0.047)), (0.36, (0.072, 0.058, 0.046)),
        (0.46, (0.050, 0.045, 0.039)), (0.66, (0.034, 0.033, 0.030)), (0.95, (0.018, 0.019, 0.017)),
    )
    # Thin layers laid down one on the other
    beds = n.add("ShaderNodeMapping", {"Vector": p, "Scale": (0.35, 0.35, 7.0)}).outputs[0]
    colour = n.mix(0.65, colour, n.ramp(n.noise(beds, 1.0, 7.0, 0.68, 0.4), (0.3, (0.26, 0.26, 0.26)), (0.7, (0.74, 0.73, 0.71))), "OVERLAY")
    grit = n.noise(p, 7.0, 10.0, 0.75)
    colour = n.mix(0.55, colour, n.ramp(grit, (0.28, (0.24, 0.24, 0.24)), (0.72, (0.76, 0.76, 0.76))), "OVERLAY")
    cells = n.add("ShaderNodeTexVoronoi", {"Vector": p, "Scale": 2.1, "Randomness": 1.0})
    size = n.math("MULTIPLY", n.noise(p, 0.5, 3.0), 0.34)
    stone = n.math("LESS_THAN", cells.outputs["Distance"], size)
    grey = n.ramp(n.add("ShaderNodeSeparateColor", {0: cells.outputs["Color"]}).outputs[0], (0.0, (0.045, 0.040, 0.034)), (1.0, (0.150, 0.132, 0.112)))
    colour = n.mix(n.math("MULTIPLY", stone, 0.8), colour, grey)
    height = n.math("ADD", grit, n.math("MULTIPLY", n.math("SUBTRACT", size, cells.outputs["Distance"]), n.math("MULTIPLY", stone, 2.2)))
    _principled(n, out, colour, 0.93, 0.0, n.bump(height, 1.0, 0.09), 0.18, {})
    return mat


def pavers():
    """Grid paving like the company's own forecourt: grey blocks with pale bands."""
    mat, n, out = material("pavers")
    p = n.position()
    parts = n.add("ShaderNodeSeparateXYZ", {0: p}).outputs
    cell = 0.32
    ix = n.math("FLOOR", n.math("DIVIDE", parts[0], cell))
    iy = n.math("FLOOR", n.math("DIVIDE", parts[1], cell))
    seed = n.add("ShaderNodeTexWhiteNoise", {"Vector": n.add("ShaderNodeCombineXYZ", {0: ix, 1: iy}).outputs[0]}).outputs["Value"]
    band_x = n.math("LESS_THAN", n.math("FLOORED_MODULO", ix, 4.0), 0.5)
    band_y = n.math("LESS_THAN", n.math("FLOORED_MODULO", iy, 4.0), 0.5)
    pale = n.math("MAXIMUM", band_x, band_y)
    grey = n.ramp(seed, (0.0, (0.075, 0.078, 0.082)), (1.0, (0.17, 0.172, 0.175)))
    white = n.ramp(seed, (0.0, (0.36, 0.35, 0.325)), (1.0, (0.50, 0.485, 0.45)))
    colour = n.mix(pale, grey, white)
    joint = n.add(
        "ShaderNodeTexBrick",
        {"Vector": p, "Scale": 1.0, "Mortar Size": 0.008, "Mortar Smooth": 0.2, "Brick Width": cell, "Row Height": cell},
        offset=0.0,
    ).outputs["Fac"]
    colour = n.mix(joint, colour, (0.035, 0.032, 0.028))
    wear = n.noise(p, 0.8, 8.0, 0.65)
    colour = n.mix(0.4, colour, n.ramp(wear, (0.3, (0.32, 0.32, 0.32)), (0.7, (0.66, 0.66, 0.66))), "OVERLAY")
    height = n.math("SUBTRACT", n.math("MULTIPLY", n.noise(p, 30.0, 4.0), 0.25), joint)
    rough = n.ramp(wear, (0.35, (0.38, 0.38, 0.38)), (0.65, (0.72, 0.72, 0.72)))
    _principled(n, out, colour, rough, 0.0, n.bump(height, 0.5, 0.012), 0.5, {})
    return mat


def asphalt():
    mat, n, out = material("asphalt")
    p = n.position()
    patch = n.noise(p, 0.45, 8.0, 0.62, 0.5)
    colour = n.ramp(patch, (0.3, (0.030, 0.031, 0.032)), (0.7, (0.066, 0.066, 0.064)))
    speck = n.add("ShaderNodeTexVoronoi", {"Vector": p, "Scale": 42.0}).outputs["Color"]
    colour = n.mix(0.25, colour, speck, "SOFT_LIGHT")
    rough = n.ramp(patch, (0.35, (0.42, 0.42, 0.42)), (0.62, (0.85, 0.85, 0.85)))
    _principled(n, out, colour, rough, 0.0, n.bump(n.noise(p, 55.0, 4.0), 0.5, 0.01), 0.5, {})
    return mat


def glass(name="glass", tint=(0.80, 0.80, 0.775)):
    """Architectural glass: a clear pane with real reflections, no refraction noise."""
    mat, n, out = material(name)
    fresnel = n.add("ShaderNodeFresnel", {"IOR": 1.7}).outputs[0]
    clear = n.add("ShaderNodeBsdfTransparent", {"Color": (*tint, 1)}).outputs[0]
    shine = n.add("ShaderNodeBsdfGlossy", {"Color": (0.9, 0.95, 0.95, 1), "Roughness": 0.015}).outputs[0]
    mixed = n.add("ShaderNodeMixShader", {0: n.math("ADD", n.math("MULTIPLY", fresnel, 1.3), 0.06, clamp=True), 1: clear, 2: shine}).outputs[0]
    n.tree.links.new(mixed, out.inputs["Surface"])
    return mat


def cloth(name, colour):
    """Thin cloth: some of the light behind it comes through."""
    mat, n, out = material(name)
    front = n.add("ShaderNodeBsdfDiffuse", {"Color": (*colour, 1)}).outputs[0]
    through = n.add("ShaderNodeBsdfTranslucent", {"Color": (*colour, 1)}).outputs[0]
    n.tree.links.new(n.add("ShaderNodeMixShader", {0: 0.45, 1: front, 2: through}).outputs[0], out.inputs["Surface"])
    mat.diffuse_color = (*colour, 1.0)
    return mat


def leaf(name="leaf", dark=(0.018, 0.045, 0.010), light=(0.085, 0.16, 0.030)):
    mat, n, out = material(name)
    info = n.add("ShaderNodeObjectInfo").outputs["Random"]
    p = n.position()
    vary = n.math("ADD", n.math("MULTIPLY", info, 0.4), n.math("MULTIPLY", n.noise(p, 1.7, 4.0), 0.6))
    colour = n.ramp(vary, (0.25, dark), (0.75, light))
    front = n.add("ShaderNodeBsdfPrincipled", {"Base Color": colour, "Roughness": 0.5, "Specular IOR Level": 0.35}).outputs[0]
    glow = n.add("ShaderNodeBsdfTranslucent", {"Color": colour}).outputs[0]
    n.tree.links.new(n.add("ShaderNodeMixShader", {0: 0.3, 1: front, 2: glow}).outputs[0], out.inputs["Surface"])
    return mat


# Flat colours for the quick view in the Blender window
SWATCHES = {
    "concrete": (0.36, 0.355, 0.335), "screed": (0.42, 0.41, 0.385), "footing": (0.31, 0.305, 0.29),
    "stone": (0.075, 0.074, 0.072), "brick": (0.46, 0.17, 0.085), "plaster": (0.78, 0.765, 0.72),
    "timber": (0.21, 0.095, 0.04), "timber_up": (0.21, 0.095, 0.04), "ply": (0.31, 0.2, 0.1),
    "plank": (0.27, 0.185, 0.11), "soil": (0.19, 0.1, 0.053), "strata": (0.25, 0.13, 0.07),
    "pavers": (0.22, 0.22, 0.215), "asphalt": (0.05, 0.05, 0.05), "glass": (0.10, 0.13, 0.14),
    "leaf": (0.05, 0.10, 0.02), "leaf_dark": (0.03, 0.055, 0.014), "grass": (0.075, 0.125, 0.024),
    "pvc": (0.40, 0.15, 0.055), "light": (1.0, 0.66, 0.32), "light_soft": (1.0, 0.72, 0.42), "flood": (1.0, 0.86, 0.66), "sign_light": (1.0, 0.8, 0.52),
}


def library():
    """Every material by name."""
    lib = {
        "concrete": concrete(),
        "screed": concrete("screed", (0.42, 0.41, 0.385), boards=False),
        "footing": concrete("footing", (0.31, 0.305, 0.29)),
        "stone": concrete("stone", (0.075, 0.074, 0.072), boards=True),
        "brick": brick(),
        "plaster": plaster(),
        "timber": timber(),
        "timber_up": timber("timber_up", upright=True, board=0.1),
        "ply": timber("ply", (0.20, 0.125, 0.06), (0.42, 0.28, 0.15), board=1.2),
        "plank": timber("plank", (0.16, 0.10, 0.055), (0.38, 0.27, 0.16), board=0.24),
        "terracotta": plain("terracotta", (0.42, 0.135, 0.06), 0.85, grain=0.28, grain_scale=9.0, bump=0.3),
        "soil": soil(),
        "strata": strata(),
        "pavers": pavers(),
        "asphalt": asphalt(),
        "glass": glass(),
        "black": plain("black", (0.014, 0.014, 0.015), 0.38, 0.6),
        "steel": plain("steel", (0.42, 0.43, 0.44), 0.42, 0.9, grain=0.25, grain_scale=14.0),
        "rebar": plain("rebar", (0.14, 0.062, 0.032), 0.75, 0.5, grain=0.4, grain_scale=30.0),
        "yellow": plain("yellow", (0.62, 0.34, 0.03), 0.42, 0.0, grain=0.12, grain_scale=5.0),
        "white": plain("white", (0.74, 0.73, 0.69), 0.55),
        "pvc": plain("pvc", (0.40, 0.150, 0.055), 0.42, grain=0.08, grain_scale=4.0),
        "tank": plain("tank", (0.02, 0.021, 0.023), 0.45, grain=0.3, grain_scale=3.0),
        "panel": plain("panel", (0.008, 0.014, 0.034), 0.12, 0.2, specular=0.8),
        "tile": plain("tile", (0.42, 0.37, 0.30), 0.25, grain=0.08),
        "room": plain("room", (0.70, 0.62, 0.50), 0.8),
        "curtain": cloth("curtain", (0.62, 0.55, 0.45)),
        "brass": plain("brass", (0.62, 0.46, 0.27), 0.32, 0.95, grain=0.08, grain_scale=20.0),
        "fabric": plain("fabric", (0.10, 0.12, 0.12), 0.95, grain=0.2),
        "leaf": leaf(),
        "leaf_dark": leaf("leaf_dark", (0.010, 0.026, 0.008), (0.045, 0.085, 0.020)),
        "grass": leaf("grass", (0.030, 0.062, 0.012), (0.12, 0.19, 0.036)),
        "bark": plain("bark", (0.115, 0.080, 0.052), 0.95, grain=0.4, grain_scale=5.0, bump=0.8),
        "light": emission("light", (1.0, 0.66, 0.32), 9.0),
        "light_soft": emission("light_soft", (1.0, 0.72, 0.42), 5.0),
        "sign_light": emission("sign_light", (1.0, 0.80, 0.52), 3.2),
        "flood": emission("flood", (1.0, 0.86, 0.66), 30.0),
    }
    for name, mat in lib.items():
        if name in SWATCHES:
            mat.diffuse_color = (*SWATCHES[name], 1.0)
    return lib
