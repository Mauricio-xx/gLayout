"""
BJT support for IHP SG13G2 PDK.

IHP BJTs (npn13G2, npn13G2L, npn13G2V) are complex pcells that require
the IHP PDK's pcell library. gLayout's generic draw_bjt() is too simple
for this process.

This module provides a wrapper that generates BJT GDS cells using KLayout's
pcell engine with the IHP PDK library, then imports them as gdsfactory
Components.

Requirements:
    - PDK_ROOT environment variable set
    - KLayout installed with IHP SG13G2 pcell library
    - klayout accessible from command line

Usage:
    from glayout.pdk.sg13g2_mapped.sg13g2_bjt import sg13g2_npn

    comp = sg13g2_npn(sg13g2_mapped_pdk, emitter_length=0.9, nx=1)
"""

import os
import subprocess
import tempfile
from pathlib import Path
from typing import Optional

from gdsfactory.component import Component
import gdsfactory as gf


def sg13g2_npn(
    pdk,
    variant: str = "npn13G2",
    emitter_length: float = 0.9,
    emitter_width: float = 0.07,
    nx: int = 1,
    output_dir: Optional[str] = None,
) -> Component:
    """Generate an IHP SG13G2 NPN BJT using the PDK's pcell library.

    Args:
        pdk: MappedPDK instance (sg13g2).
        variant: BJT variant ('npn13G2', 'npn13G2L', or 'npn13G2V').
        emitter_length: Emitter length in um.
        emitter_width: Emitter width in um (0.07 for npn13G2/L, 0.12 for npn13G2V).
        nx: Number of emitter fingers (x-multiplier).
        output_dir: Directory to save generated GDS. Uses temp dir if None.

    Returns:
        gdsfactory Component with the BJT layout.

    Raises:
        EnvironmentError: If PDK_ROOT is not set.
        FileNotFoundError: If KLayout or pcell library not found.
        RuntimeError: If KLayout pcell generation fails.
    """
    pdk_root = os.getenv("PDK_ROOT")
    if pdk_root is None:
        raise EnvironmentError(
            "PDK_ROOT environment variable is not set. "
            "Set it to the IHP-Open-PDK installation directory."
        )

    pdk_path = Path(pdk_root) / "ihp-sg13g2"
    pcell_lib = pdk_path / "libs.tech" / "klayout" / "python" / "sg13g2_pycell_lib"
    if not pcell_lib.exists():
        raise FileNotFoundError(
            f"IHP pcell library not found at {pcell_lib}. "
            "Check your IHP-Open-PDK installation."
        )

    valid_variants = {"npn13G2", "npn13G2L", "npn13G2V"}
    if variant not in valid_variants:
        raise ValueError(f"variant must be one of {valid_variants}, got '{variant}'")

    cell_name = f"{variant}_le{emitter_length:.2f}_we{emitter_width:.2f}_nx{nx}"

    use_temp = output_dir is None
    if use_temp:
        tmpdir = tempfile.mkdtemp(prefix="sg13g2_bjt_")
        gds_path = Path(tmpdir) / f"{cell_name}.gds"
    else:
        gds_path = Path(output_dir) / f"{cell_name}.gds"
        gds_path.parent.mkdir(parents=True, exist_ok=True)

    # KLayout Ruby script to generate the pcell
    klayout_script = f"""
import pya
import sys
import os

# Setup paths
pdk_root = os.environ.get("PDK_ROOT", "")
pdk_path = os.path.join(pdk_root, "ihp-sg13g2")
tech_path = os.path.join(pdk_path, "libs.tech", "klayout", "tech")

# Load technology
tech = pya.Technology.technology_by_name("sg13g2")
if tech is None:
    tech_file = os.path.join(tech_path, "sg13g2.lyt")
    if os.path.exists(tech_file):
        tech = pya.Technology.create_technology("sg13g2")
        tech.load(tech_file)

# Create layout
layout = pya.Layout()
layout.dbu = 0.001  # 1nm database unit

# Load pcell library
pcell_lib_path = os.path.join(pdk_path, "libs.tech", "klayout", "python", "sg13g2_pycell_lib")
if pcell_lib_path not in sys.path:
    sys.path.insert(0, pcell_lib_path)

# Find the library
lib = None
for l in pya.Library.library_ids():
    lib_obj = pya.Library.library_by_id(l)
    if lib_obj and "sg13g2" in lib_obj.name().lower():
        lib = lib_obj
        break

if lib is None:
    print("ERROR: sg13g2 pcell library not loaded", file=sys.stderr)
    sys.exit(1)

# Find the pcell
pcell_decl = None
for i in range(lib.layout().pcell_declaration_names().__len__()):
    name = lib.layout().pcell_declaration_names()[i]
    if name == "{variant}":
        pcell_id = lib.layout().pcell_id(name)
        pcell_decl = lib.layout().pcell_declaration(name)
        break

if pcell_decl is None:
    print("ERROR: pcell '{variant}' not found in library", file=sys.stderr)
    sys.exit(1)

# Set parameters
params = {{
    "le": "{emitter_length}u",
    "we": "{emitter_width}u",
    "Nx": {nx},
}}

# Create pcell variant
top = layout.create_cell("{cell_name}")
pcell_var = layout.create_cell("{variant}", lib.name(), params)
top.insert(pya.CellInstArray(pcell_var.cell_index(), pya.Trans()))
top.flatten(1)

# Save
layout.write("{gds_path}")
print("SUCCESS: {gds_path}")
"""

    script_path = gds_path.with_suffix(".py")
    with open(script_path, "w") as f:
        f.write(klayout_script)

    result = subprocess.run(
        ["klayout", "-b", "-r", str(script_path)],
        capture_output=True,
        text=True,
        timeout=60,
    )

    if result.returncode != 0 or not gds_path.exists():
        error_msg = result.stderr or result.stdout or "Unknown error"
        raise RuntimeError(
            f"KLayout pcell generation failed for {variant}:\n{error_msg}"
        )

    # Import GDS into gdsfactory Component
    comp = gf.import_gds(str(gds_path), name=cell_name)

    # Clean up script
    script_path.unlink(missing_ok=True)

    return comp
