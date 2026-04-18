"""
IHP SG13G2 130nm BiCMOS PDK mapping for gLayout.

Requirements:
    The PDK_ROOT environment variable must point to the IHP-Open-PDK
    installation directory. DRC and LVS verification require this.

    Installation:
        git clone --branch dev --recurse-submodules https://github.com/IHP-GmbH/IHP-Open-PDK.git
        export PDK_ROOT=/path/to/IHP-Open-PDK

    KLayout >= 0.29 must be installed and accessible from the command line.

References:
    PDK docs: https://ihp-open-pdk-docs.readthedocs.io/
    Layout rules: SG13G2_os_layout_rules.pdf Rev 0.4 (2024-12-19)
    Process spec: SG13G2_os_process_spec.pdf Rev 1.2

Notes:
    - No default_decorator needed for CMOS devices. The nSD layer is
      auto-derived by DRC/LVS (nSD = NOT(pSD OR nSD:block)), but gLayout
      draws nSD explicitly which is handled correctly by the DRC deck.
    - BJTs require IHP's pcell library. Use sg13g2_bjt.sg13g2_npn() instead
      of the generic draw_bjt() primitive.
    - There are no PNP devices in this PDK.
"""

from ..sg13g2_mapped.sg13g2_grules import grulesobj
from ..mappedpdk import MappedPDK, SetupPDKFiles
from .sg13g2_decorator import sg13g2_default_decorator
from pathlib import Path
import os
import warnings

# =============================================================================
# GDS Layer definitions for IHP SG13G2
# =============================================================================
LAYER = {
    # Active (diffusion)
    "activ":            (1,   0),
    "activ_pin":        (1,   2),
    # BJT layers
    "biwind":           (3,   0),   # Bipolar collector window
    "baspoly":          (13,  0),   # Base polysilicon
    "trans":            (26,  0),   # Transistor recognition (TRANS)
    "emwind":           (33,  0),   # Emitter window
    "deepco":           (35,  0),   # Deep collector
    # Poly gates
    "gatpoly":          (5,   0),
    "gatpoly_pin":      (5,   2),
    # Source/drain implants
    "nsd":              (7,   0),
    "nsd_block":        (7,  21),
    "nsd_pin":          (7,   2),
    "psd":              (14,  0),
    "psd_pin":          (14,  2),
    # Salicide block (for unsalicided resistors)
    "salblock":         (28,  0),
    # Well implants
    "nwell":            (31,  0),
    "nwell_pin":        (31,  2),
    "nbulay":           (32,  0),   # N buried layer (deep nwell equivalent)
    "pwell":            (46,  0),
    "pwell_pin":        (46,  2),
    # Contacts
    "cont":             (6,   0),
    "cont_pin":         (6,   2),
    # Metal layers and vias
    "metal1":           (8,   0),
    "metal1_pin":       (8,   2),
    "metal1_label":     (8,  25),
    "via1":             (19,  0),
    "metal2":           (10,  0),
    "metal2_pin":       (10,  2),
    "metal2_label":     (10, 25),
    "via2":             (29,  0),
    "metal3":           (30,  0),
    "metal3_pin":       (30,  2),
    "metal3_label":     (30, 25),
    "via3":             (49,  0),
    "metal4":           (50,  0),
    "metal4_pin":       (50,  2),
    "metal4_label":     (50, 25),
    "via4":             (66,  0),
    "metal5":           (67,  0),
    "metal5_pin":       (67,  2),
    "metal5_label":     (67, 25),
    # MIM capacitor
    "mim":              (36,  0),
    "mim_top":          (71, 20),   # MIM top plate marker
    "mim_bottom":       (70, 20),   # MIM bottom plate marker
    # TopMetal layers (beyond met5, not mapped to glayers)
    "topvia1":          (125, 0),
    "topmetal1":        (126, 0),
    "topmetal1_pin":    (126, 2),
    "topmetal1_label":  (126, 25),
    "topvia2":          (133, 0),
    "topmetal2":        (134, 0),
    "topmetal2_pin":    (134, 2),
    "topmetal2_label":  (134, 25),
}

# =============================================================================
# Generic-to-IHP layer name mapping
# =============================================================================
sg13g2_glayer_mapping = {
    # Metals and vias
    "met5":       "metal5",
    "via4":       "via4",
    "met4":       "metal4",
    "via3":       "via3",
    "met3":       "metal3",
    "via2":       "via2",
    "met2":       "metal2",
    "via1":       "via1",
    "met1":       "metal1",
    # Contacts & active
    "mcon":       "cont",
    "active_diff":   "activ",
    "active_tap":    "activ",   # IHP uses same Activ layer for diffusion and tap
    # Poly
    "poly":       "gatpoly",
    # Implant
    "n+s/d":      "nsd",
    "p+s/d":      "psd",
    # Wells
    "nwell":      "nwell",
    "pwell":      "pwell",
    "dnwell":     "nbulay",    # N buried layer as deep nwell
    # Capacitor
    "capmet":     "mim",
    # BJT recognition layers
    "drc_bjt":    "trans",     # TRANS layer (26,0) marks BJT area for DRC
    "lvs_bjt":    "emwind",    # EmWind layer (33,0) marks emitter for LVS
    # Pin layers
    "met5_pin": "metal5_pin",
    "met4_pin": "metal4_pin",
    "met3_pin": "metal3_pin",
    "met2_pin": "metal2_pin",
    "met1_pin": "metal1_pin",
    "poly_pin": "gatpoly_pin",
    "active_diff_pin": "activ_pin",
    # Label layers
    "met5_label": "metal5_label",
    "met4_label": "metal4_label",
    "met3_label": "metal3_label",
    "met2_label": "metal2_label",
    "met1_label": "metal1_label",
    "poly_label": "gatpoly_pin",       # IHP uses pin datatype for labels on poly
    "active_diff_label": "activ_pin",  # IHP uses pin datatype for labels on activ
}

# =============================================================================
# Valid BJT sizes (emitter width x length in um)
# =============================================================================
sg13g2_valid_bjt_sizes = {
    "npn": [
        (0.07, 0.9),     # npn13G2
        (0.07, 1.0),     # npn13G2L
        (0.07, 1.5),     # npn13G2L
        (0.07, 2.0),     # npn13G2L
        (0.07, 2.5),     # npn13G2L
        (0.12, 1.0),     # npn13G2V
        (0.12, 2.0),     # npn13G2V
        (0.12, 3.0),     # npn13G2V
        (0.12, 4.0),     # npn13G2V
        (0.12, 5.0),     # npn13G2V
    ],
    "pnp": [],  # No PNP devices in SG13G2 PDK
}

# =============================================================================
# PDK file setup
# =============================================================================
pdk_root_env = os.getenv('PDK_ROOT')
if pdk_root_env is None:
    warnings.warn(
        "PDK_ROOT environment variable is not set. "
        "DRC and LVS verification will not be available for sg13g2."
    )
    pdk_root = None
    klayout_drc_file = None
    klayout_lvs_file = None
else:
    pdk_root = Path(pdk_root_env)
    klayout_drc_file = pdk_root / "ihp-sg13g2" / "libs.tech" / "klayout" / "tech" / "drc" / "ihp-sg13g2.drc"
    klayout_lvs_file = pdk_root / "ihp-sg13g2" / "libs.tech" / "klayout" / "tech" / "lvs" / "sg13g2.lvs"

pdk_files = SetupPDKFiles(
    pdk_root=pdk_root,
    klayout_drc_file=klayout_drc_file,
    klayout_lvs_file=klayout_lvs_file,
    lvs_schematic_ref_file=None,
    lvs_setup_tcl_file=None,
    magic_drc_file=None,
    temp_dir=None,
    pdk='sg13g2'
).return_dict_of_files()

# =============================================================================
# Create the mapped PDK object
# =============================================================================
sg13g2_mapped_pdk = MappedPDK(
    name="sg13g2",
    glayers=sg13g2_glayer_mapping,
    models={
        'nfet': 'sg13_lv_nmos',
        'pfet': 'sg13_lv_pmos',
        'mimcap': 'cap_cmim',
    },
    layers=LAYER,
    pdk_files=pdk_files,
    grules=grulesobj,
    valid_bjt_sizes=sg13g2_valid_bjt_sizes,
    default_decorator=sg13g2_default_decorator,
)

# GDS write settings: 1nm precision, 5nm layout grid per IHP DRC rules
sg13g2_mapped_pdk.gds_write_settings.precision = 1e-9
sg13g2_mapped_pdk.grid_size = 0.005  # 5nm grid (IHP DRC GRID = 5.nm)
sg13g2_mapped_pdk.cell_decorator_settings.cache = False
