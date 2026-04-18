"""
Post-processing decorator for IHP SG13G2 PDK.

IHP SG13G2 LVS derives nSD automatically as NOT(pSD OR nSD:block).
If nSD (7,0) is drawn explicitly, the LVS rule deck treats it as a
MOS exclusion region (mos_exclude includes nsd_drw), which prevents
MOSFET extraction.

In addition, IHP's KLayout LVS extracts `cap_cmim` only when each
MIM (36,0) polygon is accompanied by TopMetal1 (126,0), vMIM
(129,0), and (for DRC) TopVia1 (125,0) markers (see
libs.tech/klayout/tech/lvs/rule_decks/cap_derivations.lvs). gLayout's
`mimcap` primitive only draws MIM + Metal4/Metal5 plates, so the
decorator synthesises the missing top-plate markers post-build.

The decorator chain (`sg13g2_default_decorator`) is set as
`default_decorator` on `sg13g2_mapped_pdk` and runs on every
generated component.
"""

from typing import Iterable

import numpy as np
from gdsfactory.typings import Component

NSD_LAYER = (7, 0)
MIM_LAYER = (36, 0)
TOPMETAL1_LAYER = (126, 0)
TOPVIA1_LAYER = (125, 0)
VMIM_LAYER = (129, 0)

# DRC constraints driving the synthesised TopMetal1/TopVia1 geometry:
#   MIM.d  : Min. MIM enclosure of TopVia1      = 0.36 um
#   TV1.a  : Min/Max TopVia1 width              = 0.42 um
#   TV1.b  : Min. TopVia1 space                 = 0.42 um
#   TV1.c  : Min. Metal5 enclosure of TopVia1   = 0.10 um
#   TV1.d  : Min. TopMetal1 enclosure of TopVia1= 0.42 um
#   TM1.a  : Min. TopMetal1 width               = 1.64 um
#   TM1.b  : Min. TopMetal1 space               = 1.64 um
TOPVIA1_SIZE_UM = 0.42
TOPVIA1_INSET_FROM_MIM_UM = 0.42  # >= MIM.d (0.36) with TopMetal1=MIM => TV1.d holds
TOPMETAL1_MIM_OVERSIZE_UM = 1.80
# Size-up used on each MIM bbox when drawing the TopMetal1 marker.
# gdsfactory's default_decorator only fires on @cell-decorated cells
# (rectangles / vias), not on gLayout composite helpers like
# `mimcap_array` that flatten their own sub-cells. That means each
# mimcap cell ends up with its own TopMetal1 polygon; LVS only sees
# the cap top-plates as a single net if those per-mimcap polygons
# touch or overlap when the array cell places them next to each other.
# The worst-case array gap between MIM edges is
#   2 * met4_enclosure(0.60) + capmet.min_separation(0.60) = 1.80 um
# (the MIM primitive pads by met4_enclosure on both sides plus the
# array-level spacing). Using 1.80 um per side lets TopMetal1 polygons
# in a mimcap_array touch exactly; larger values cushion for grid snap.


def _bbox_of(poly: np.ndarray) -> tuple[float, float, float, float]:
    pts = np.asarray(poly)
    return (
        float(pts[:, 0].min()),
        float(pts[:, 1].min()),
        float(pts[:, 0].max()),
        float(pts[:, 1].max()),
    )


def _rect_points(xmin: float, ymin: float, xmax: float, ymax: float) -> list[tuple[float, float]]:
    return [(xmin, ymin), (xmax, ymin), (xmax, ymax), (xmin, ymax)]


def sg13g2_remove_nsd(component: Component) -> Component:
    """Remove explicitly drawn nSD (7,0) layer for LVS compatibility.

    The IHP SG13G2 KLayout LVS deck includes nsd_drw in its mos_exclude
    set. When nSD is physically present, no MOSFETs are extracted.
    The correct behavior is to let the LVS derive nSD implicitly from
    NOT(pSD OR nSD:block).
    """
    component.remove_layers(layers=[NSD_LAYER])
    return component


def sg13g2_synthesize_mim_markers(component: Component) -> Component:
    """Add TopMetal1 / vMIM / TopVia1 markers over each MIM polygon so
    IHP KLayout LVS extracts cap_cmim devices.

    The synthesised markers are purely geometric (they carry no
    electrical routing). The MIM cap's electrical top connection still
    travels through gLayout's capmettop = Metal5 enclosure plus the
    `via_array(met4, met5)` stack that the primitive draws.

    Marker geometry (per MIM polygon):
      - TopMetal1 : MIM bbox oversized by TOPMETAL1_MIM_OVERSIZE_UM
                    per side so adjacent mimcap_array elements merge
                    into a single shape that clears TM1.b spacing.
      - vMIM      : Same extent as MIM (no DRC geometric rules).
      - TopVia1   : 0.42x0.42 um square at MIM centre (one per MIM
                    polygon; MIM enclosure is the MIM half-extent
                    minus 0.21 um, always >> MIM.d=0.36 for 1.14um+
                    caps).

    Layouts where independent MIM caps sit in the 1.64 - 3.28 um gap
    band will see TM1.b violations; wider spacings (and merged
    mimcap_array instances) are DRC-clean.
    """
    # Only decorate MIM polygons defined at *this* cell's level. gdsfactory
    # runs the default_decorator on every cell in the hierarchy; if we pulled
    # the recursed polygon set we would re-emit the same markers at every
    # enclosing parent cell.
    polys_by_layer = component.get_polygons(by_spec=True, depth=0) or {}
    mim_polys: Iterable[np.ndarray] = polys_by_layer.get(MIM_LAYER, []) or []
    if len(mim_polys) == 0:
        return component

    # Each MIM gets a TopMetal1 polygon sized up by
    # `TOPMETAL1_MIM_OVERSIZE_UM` on every side. The oversize is chosen
    # so that adjacent mimcap cells placed by `mimcap_array` end up with
    # overlapping TopMetal1 polygons in the flattened layout, which
    # lets KLayout LVS treat the cap top-plates as one shared net
    # (parallel mimcaps = one `cap_cmim` cluster).
    ox = TOPMETAL1_MIM_OVERSIZE_UM
    for poly in mim_polys:
        x_min, y_min, x_max, y_max = _bbox_of(poly)

        component.add_polygon(
            _rect_points(x_min - ox, y_min - ox, x_max + ox, y_max + ox),
            layer=TOPMETAL1_LAYER,
        )

        component.add_polygon(
            _rect_points(x_min, y_min, x_max, y_max),
            layer=VMIM_LAYER,
        )

        cx = 0.5 * (x_min + x_max)
        cy = 0.5 * (y_min + y_max)
        half = 0.5 * TOPVIA1_SIZE_UM
        component.add_polygon(
            _rect_points(cx - half, cy - half, cx + half, cy + half),
            layer=TOPVIA1_LAYER,
        )

    return component


def sg13g2_default_decorator(component: Component) -> Component:
    """Composed SG13G2 post-process: nSD removal + MIM marker synthesis."""
    component = sg13g2_remove_nsd(component)
    component = sg13g2_synthesize_mim_markers(component)
    return component
