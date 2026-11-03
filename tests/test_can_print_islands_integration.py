"""Layer-island regression guard for the can dispenser's exported STLs.

User report (Bambu Studio, full-size 16in chunky and 200 mm soda, default
on-end export): "floating regions" / "not enough filament" in the hex area of
the side walls. Cause: the hexes were cut vertex-on-X on a lattice built for
vertex-on-Z cells, so neighbouring cells nearly touched (a 0.008 mm rib) and,
standing on end (print-up = model +-X), each hex pointed a vertex up: knife-
edge web tips starting in mid-air. Sliced at 0.2 mm the old full-size STLs had
258 / 260 (chunky seg2of2 / seg1of2) and 174 (soda single) islands, all
0.1-0.2 mm wide, spanning the 2 mm wall, one per hex row.

This test slices every exported STL in its EXPORT pose (the bed is z = 0, up
is +Z, exactly what the slicer sees) like a slicer does and asserts that no
layer region floats: each polygon above the first layer must overlap the
layer below by at least ``MIN_OVERLAP`` mm^2.

Negative control: run against the pre-fix code (ee0346a) this test fails on
the full-size cases (the counts above; 0 at --scale 1/4, whose clamped web
hid the bug), so it is the real guard for the report.

Marked ``integration`` (slow: real CLI builds).
"""
import numpy as np
import pytest

pytestmark = pytest.mark.integration

# Slicer layer height. 0.2 mm is the common default (and Bambu's), and the
# old slivers were 0.1-0.2 mm wide in-plane, so a coarser step could step over
# them. Every case is sliced at the full 0.2 mm; a full-size piece is ~1000
# sections, a few seconds with trimesh.section_multiplane.
LAYER = 0.2
# A layer polygon resting on less than this much of the layer below is a
# floating region (an anchored bridge rests on its supports: >> 0.05 mm^2).
MIN_OVERLAP = 0.05

FULL = ("--type", "chunky", "--total-length", "16in")
QUARTER = (*FULL, "--scale", "1/4")
SODA = ("--type", "soda", "--total-length", "200")


def layer_islands(mesh, layer=LAYER, min_overlap=MIN_OVERLAP):
    """Floating layer regions of ``mesh`` in its current pose (+Z up).

    Slices at each layer's mid-plane (z0 + layer/2, z0 + 3 layer/2, ...),
    the way a slicer samples a layer, and returns ``(z, area, bounds)`` for
    every polygon above the first layer whose intersection with the union of
    the previous layer is under ``min_overlap`` mm^2."""
    from shapely.ops import unary_union

    z0, z1 = float(mesh.bounds[0][2]), float(mesh.bounds[1][2])
    heights = np.arange(z0 + layer / 2.0, z1, layer)
    sections = mesh.section_multiplane(
        plane_origin=[0.0, 0.0, 0.0], plane_normal=[0.0, 0.0, 1.0],
        heights=heights)
    from shapely.geometry import Polygon

    islands = []
    prev = None  # None only for the first layer (it rests on the bed)
    for z, sec in zip(heights, sections):
        polys = [] if sec is None else list(sec.polygons_full)
        if prev is not None:
            for p in polys:
                if p.intersection(prev).area < min_overlap:
                    islands.append((float(z), float(p.area), p.bounds))
        prev = unary_union(polys) if polys else Polygon()
    return islands


def _build(tmp_path, argv):
    import bingrid.cli.app as app
    from bingrid.meshtools.inspector import MeshInspector

    rc = app.main(["can", *argv, "--no-input", "--output-dir", str(tmp_path)])
    assert rc == 0
    stls = sorted(tmp_path.glob("*.stl"))
    assert stls
    return [(p.name, MeshInspector.load(p, normalize=False).mesh)
            for p in stls]


@pytest.mark.parametrize("pattern", ["hex", "slots"])
@pytest.mark.parametrize("orientation", ["on-end", "flat"])
@pytest.mark.parametrize("argv", [FULL, QUARTER, SODA],
                         ids=["chunky16in", "chunky16in-quarter", "soda200"])
def test_no_floating_layer_regions(tmp_path, argv, orientation, pattern):
    pieces = _build(tmp_path, (*argv, "--side-pattern", pattern,
                               "--print-orientation", orientation))
    found = {}
    for name, mesh in pieces:
        islands = layer_islands(mesh)
        if islands:
            found[name] = (len(islands), islands[:3])
    assert not found, f"floating layer regions: {found}"


def test_layer_islands_detects_a_floating_block():
    # Self-check of the detector: a block hovering over a plate (joined by
    # nothing) is one island at its first layer; on the plate it is none.
    import trimesh

    plate = trimesh.creation.box(extents=(20, 20, 2))
    plate.apply_translation((0, 0, 1))
    hover = trimesh.creation.box(extents=(4, 4, 2))
    hover.apply_translation((0, 0, 4))
    islands = layer_islands(trimesh.util.concatenate([plate, hover]))
    assert len(islands) == 1
    assert islands[0][0] == pytest.approx(3.1)
    resting = trimesh.creation.box(extents=(4, 4, 2))
    resting.apply_translation((0, 0, 3))
    assert layer_islands(trimesh.util.concatenate([plate, resting])) == []
