"""
Post-processing decorator for IHP SG13G2 PDK.

IHP SG13G2 LVS derives nSD automatically as NOT(pSD OR nSD:block).
If nSD (7,0) is drawn explicitly, the LVS rule deck treats it as a
MOS exclusion region (mos_exclude includes nsd_drw), which prevents
MOSFET extraction.

This decorator removes explicitly drawn nSD from the final layout
so that the LVS can correctly derive it. The DRC deck does not
require explicit nSD either.
"""

from gdsfactory.typings import Component


def sg13g2_remove_nsd(component: Component) -> Component:
    """Remove explicitly drawn nSD (7,0) layer for LVS compatibility.

    The IHP SG13G2 KLayout LVS deck includes nsd_drw in its mos_exclude
    set. When nSD is physically present, no MOSFETs are extracted.
    The correct behavior is to let the LVS derive nSD implicitly from
    NOT(pSD OR nSD:block).

    This decorator is set as default_decorator on sg13g2_mapped_pdk
    and runs automatically on every generated component.
    """
    nsd_layer = (7, 0)
    component.remove_layers(layers=[nsd_layer])
    return component
