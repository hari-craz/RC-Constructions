"""Every step of the build, in order. Plain Python: shared by Blender and by the image packer.

Frame n of the .blend file shows state n, so dragging the Blender timeline builds the house.
"""

from typing import NamedTuple


class State(NamedTuple):
    name: str
    part: str | None  # the website's scroll part that plays the state
    reveal: str = "fade"  # how it arrives on the website: a soft edge moving this way, or a fade
    weight: float = 1.0  # its share of the part's scroll
    key: bool = False  # stored as a whole picture, so the website can start from here


_ = State
STATES = [
    _("plot", None, key=True),
    _("dig1", "foundation:0", "right"),
    _("dig2", "foundation:0", "right"),
    _("dig3", "foundation:0", "right"),
    _("footings", "foundation:1", "right"),
    _("stubs", "foundation:1", "up"),
    _("plinth", "foundation:1", "right"),
    _("backfill", "structure:0", "up", 0.7),
    _("form0", "structure:0", "up"),
    _("slab0", "structure:0", "right", 0.6),
    _("form1", "structure:0", "up"),
    _("slab1", "structure:0", "right", 0.6),
    _("form2", "structure:0", "up"),
    _("slab2", "structure:0", "right", 0.6),
    _("form3", "structure:0", "up"),
    _("slab3", "structure:0", "right", 0.6, key=True),
    _("scaffold", "envelope:0", "up"),
    _("brick0", "envelope:0", "up"),
    _("brick1", "envelope:0", "up"),
    _("brick2", "envelope:0", "up"),
    _("brick3", "envelope:0", "up"),
    _("plaster3", "envelope:0", "down"),
    _("plaster2", "envelope:0", "down"),
    _("plaster1", "envelope:0", "down"),
    _("plaster0", "envelope:0", "down"),
    _("glazing", "fitout:0", "right"),
    _("strike", "fitout:0", "down"),
    _("fittings", "fitout:0", "right"),
    _("entrance", "fitout:0", "up"),
    _("roof", "completion:0", "up"),
    _("sign", "completion:0", "fade", 0.6, key=True),
    _("dusk", "completion:1", "fade", 1.2, key=True),
    _("lit1", "completion:1", "fade", 0.5),
    _("lit2", "completion:1", "fade", 0.5),
    _("lit3", "completion:1", "fade", 0.5),
    _("lit4", "completion:1", "fade", 0.5),
    _("services", "external:0", "right"),
    _("boundary", "external:0", "right"),
    _("gate", "external:0", "up", 0.7),
    _("paving", "external:0", "right"),
    _("lawn", "landscape:0", "right"),
    _("planting", "landscape:0", "up"),
    _("trees", "landscape:0", "up"),
    _("lamps", "landscape:0", "fade", 0.6, key=True),
]
