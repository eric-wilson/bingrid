"""Integration tests for ``bingrid can --scale`` (build real solids + measure).

Marked ``integration`` (deselected by default). Builds the 16in soda shelf as a
1/4-scale working miniature and MEASURES the meshes with ``MeshInspector`` /
trimesh: piece count, one connected watertight body per piece, bbox ~ S x
full where unclamped, every solid feature >= MIN_PRINT_WALL, the dovetail mates
with the full-size clearance, the ramp is continuous across the seam, the side
pattern really cuts material, and a second assembled miniature seats on the
first. Never reads ``samples/``.

Frame of one built segment (un-normalized): X in [0, seg_length] front->back,
Y centered on 0 (span outer_width), Z up from z = 0.
"""
import math

import numpy as np
import pytest

from bingrid.config import MIN_PRINT_WALL

pytestmark = pytest.mark.integration

# Floor-down (use-frame) STLs so the existing measurements read the built
# frame; the on-end export is covered by test_can_grip_integration.
ARGV = ["--type", "soda", "--total-length", "16in", "--scale", "0.25",
        "--print-orientation", "flat"]
TOL = 0.05


def _can():
    import bingrid.cli.generators.can as m

    return m


def _cfg(*extra):
    import bingrid.cli.generators  # noqa: F401
    from bingrid.cli.app import _build_top_parser

    args = _build_top_parser().parse_args(["can", *ARGV, *extra])
    return _can().build_config(args)


def _inspector(path):
    from bingrid.meshtools.inspector import MeshInspector

    return MeshInspector.load(path, normalize=False)


def _bodies(insp):
    return len(insp.mesh.split(only_watertight=False))


def _runs(insp, origin, axis, step=0.02):
    """MEASURED solid (lo, hi) runs along ``axis`` ('x'/'y'/'z') through the
    point ``origin``, in the part's own frame."""
    idx = "xyz".index(axis)
    lo, hi = insp.bounds[0][idx], insp.bounds[1][idx]
    ts = np.arange(lo + step / 2, hi, step)
    pts = np.tile(np.asarray(origin, dtype=float), (len(ts), 1))
    pts[:, idx] = ts
    inside = insp.mesh.contains(pts)
    runs, start = [], None
    for i, solid in enumerate(inside):
        if solid and start is None:
            start = i
        elif not solid and start is not None:
            runs.append((ts[start] - step / 2, ts[i] - step / 2))
            start = None
    if start is not None:
        runs.append((ts[start] - step / 2, hi))
    return runs


def _run_containing(runs, t):
    for lo, hi in runs:
        if lo - 1e-6 <= t <= hi + 1e-6:
            return lo, hi
    raise AssertionError(f"no solid run contains {t:.3f}: {runs}")


def _lane_void(insp, x, y=0.0, step=0.02):
    """MEASURED (floor_top, ceiling) of the tallest bounded empty run at
    (x, y)."""
    runs = _runs(insp, (x, y, 0.0), "z", step)
    gaps = [(a[1], b[0]) for a, b in zip(runs, runs[1:])]
    assert gaps, f"no bounded lane void at x={x}, y={y}"
    return max(gaps, key=lambda g: g[1] - g[0])


@pytest.fixture(scope="module")
def mini(tmp_path_factory):
    """Build the 16in soda 1/4-scale miniature once through the real CLI and
    keep the CadQuery models for boolean checks."""
    import bingrid.cli.app as app

    out = tmp_path_factory.mktemp("mini")
    rc = app.main(["can", *ARGV, "--no-input", "--output-dir", str(out)])
    assert rc == 0
    cfg = _cfg()
    segs = _can().make_segments(cfg)
    builder = _can().CanDispenser(cfg)
    models = [builder.build_segment(s) for s in segs]
    stls = sorted(out.glob("*.stl"))
    return dict(cfg=cfg, segs=segs, models=models, stls=stls, out=out,
                insps=[_inspector(p) for p in stls])


@pytest.fixture(scope="module")
def mini_solid(tmp_path_factory):
    """The same miniature with --side-pattern solid (for wall probes and the
    pattern-volume comparison)."""
    import bingrid.cli.app as app

    out = tmp_path_factory.mktemp("mini_solid")
    rc = app.main(["can", *ARGV, "--side-pattern", "solid",
                   "--no-finger-cutout", "--no-input",
                   "--output-dir", str(out)])
    assert rc == 0
    cfg = _cfg("--side-pattern", "solid", "--no-finger-cutout")
    stls = sorted(out.glob("*.stl"))
    return dict(cfg=cfg, segs=_can().make_segments(cfg),
                insps=[_inspector(p) for p in stls])


# --- 1. files: 2 pieces, each one connected watertight solid ---------------

def test_two_pieces_each_one_watertight_body(mini):
    names = [p.name for p in mini["stls"]]
    assert names == ["can_soda_406mm_scale0.25_flat_seg1of2.stl",
                     "can_soda_406mm_scale0.25_flat_seg2of2.stl"]
    assert len(mini["segs"]) == 2
    for model, insp in zip(mini["models"], mini["insps"]):
        assert model.val().isValid()
        assert len(model.solids().vals()) == 1
        assert insp.is_watertight
        assert _bodies(insp) == 1


# --- 2. bbox ~ scaled cfg; back piece X = 0.25 x full ----------------------

def test_bbox_matches_scaled_config(mini):
    cfg, segs = mini["cfg"], mini["segs"]
    for seg, insp in zip(segs, mini["insps"]):
        ex, ey, ez = insp.extents
        x = seg.length
        if seg.male_pos:
            x += cfg.joint.connector.depth + cfg.joint.detent_depth
        assert ex == pytest.approx(x, abs=TOL)
        assert ey == pytest.approx(cfg.outer_width, abs=TOL)
        assert ez == pytest.approx(cfg.shelf_height + cfg.stack_lip, abs=TOL)
        assert insp.bounds[0][2] == pytest.approx(0.0, abs=1e-3)
    back = mini["insps"][1]
    assert back.extents[0] == pytest.approx(0.25 * cfg.layout.seg_length,
                                            abs=TOL)
    # Unclamped can envelope really is 1/4 of the full-size can, and the lane
    # padding 1/4 of the full-size padding (no clamp).
    assert cfg.lane_padding == pytest.approx(1.5 * 0.25)
    assert cfg.lane_bore - 2 * cfg.clearance - cfg.lane_padding == \
        pytest.approx(66.0 * 0.25)


# --- 3. every solid feature >= MIN_PRINT_WALL -------------------------------

def test_min_wall_thickness_measured(mini_solid):
    cfg, segs, insps = mini_solid["cfg"], mini_solid["segs"], \
        mini_solid["insps"]
    lim = MIN_PRINT_WALL - TOL
    front, back = insps
    xm = segs[0].length / 2.0
    floor_top, ceiling = _lane_void(front, xm)
    zm = (floor_top + ceiling) / 2.0
    # Side walls (Y run through the mid-lane height).
    runs = _runs(front, (xm, 0.0, zm), "y")
    assert len(runs) == 2
    for lo, hi in runs:
        assert hi - lo >= lim, f"side wall {hi - lo:.3f}"
    # Top rail (plus the stack lip on top) and floor over the stack recess.
    zruns = _runs(front, (xm, 0.0, 0.0), "z")
    assert zruns[-1][1] - zruns[-1][0] >= lim
    recess_top, slab_top = zruns[0]
    assert recess_top >= cfg.stack_lip + cfg.clearance - TOL
    assert slab_top - recess_top >= lim, f"floor {slab_top - recess_top:.3f}"
    # Back stop (X run at mid lane height near the back of the back piece).
    bfloor, bceil = _lane_void(back, segs[1].length / 2.0)
    bz = (bfloor + bceil) / 2.0
    lo, hi = _runs(back, (0.0, 0.0, bz), "x")[-1]
    assert hi == pytest.approx(segs[1].length, abs=TOL)
    assert hi - lo >= lim, f"back stop {hi - lo:.3f}"
    # Front lip (X run just above the floor at the front of piece 1).
    lip_floor = _lane_void(front, cfg.wall + 1.0)[0]
    lz = lip_floor + cfg.front_lip_z / 2.0
    lo, hi = _runs(front, (0.0, 0.0, lz), "x")[0]
    assert lo == pytest.approx(0.0, abs=TOL)
    assert hi - lo >= lim, f"front lip {hi - lo:.3f}"


def test_hex_ribs_and_border_measured(mini):
    from shapely.geometry import LinearRing

    cfg = mini["cfg"]
    lim = MIN_PRINT_WALL - TOL
    for insp in mini["insps"]:
        y = cfg.outer_width / 2.0 - cfg.wall / 2.0  # mid side wall
        sec = insp.mesh.section(plane_origin=[0, y, 0], plane_normal=[0, 1, 0])
        planar, _ = sec.to_2D()
        polys = planar.polygons_full
        holes = [LinearRing(r.coords) for p in polys for r in p.interiors]
        assert len(holes) >= 10
        ribs = [a.distance(b) for i, a in enumerate(holes)
                for b in holes[i + 1:]]
        assert min(ribs) >= lim, f"hex rib {min(ribs):.3f}"
        border = min(p.exterior.distance(LinearRing(r.coords))
                     for p in polys for r in p.interiors)
        assert border >= lim, f"pattern border {border:.3f}"
        # Each hole is one coarsened scaled cell (vertex-on-X hexagon); the
        # front piece's finger notch is open to the front edge, so it is
        # part of the outline, never a hole.
        sl = insp.slice_at(y, "y")
        cell = cfg.pattern_cell
        circ = cell / math.cos(math.radians(30))
        for ext in sl.hole_extents:
            assert sorted(ext) == pytest.approx(sorted((cell, circ)), abs=0.1)


# --- 4. the dovetail joint mates with the full-size clearance ---------------

def test_joint_mates_with_full_size_clearance(mini, tmp_path):
    import bingrid
    import bingrid.geometry as geo

    cfg = mini["cfg"]
    conn = cfg.joint.connector
    assert conn.clearance == pytest.approx(0.40)
    male = geo.SegmentJointFeature._rail_prism(conn, True, 0.0, 0.0, 2.0)
    female = geo.SegmentJointFeature._rail_prism(conn, False, 0.0, 0.0, 2.0)
    mb, fb = male.val().BoundingBox(), female.val().BoundingBox()
    assert fb.ylen - mb.ylen == pytest.approx(2 * conn.clearance, abs=0.01)

    front, back = mini["models"]
    back_t = back.translate((cfg.seg_length, 0.0, 0.0))
    overlap = front.intersect(back_t)
    vol = sum(s.Volume() for s in overlap.solids().vals())
    assert vol < 0.05, f"interference {vol:.4f} mm^3"
    joined = front.union(back_t)
    assert joined.val().isValid()
    path = bingrid.ModelExporter(tmp_path).export(joined, cfg, name="j")[0]
    insp = _inspector(path)
    assert insp.is_watertight
    assert _bodies(insp) == 1
    # The male tab fills the socket: a probe in the middle of the tab (in the
    # back piece's socket region) is solid in the assembly.
    tab_h = cfg.joint_tab_height
    x = cfg.seg_length + conn.depth / 2.0
    assert insp.mesh.contains([[x, 0.0, tab_h / 2.0]])[0]


# --- 5. continuous ramp across the seam -------------------------------------

def test_ramp_continuous_across_seam(mini):
    cfg = mini["cfg"]
    front, back = mini["insps"]
    seam = mini["segs"][0].length
    tan = math.tan(math.radians(cfg.slope_deg))
    # Back-piece probe past its floor through-slot (+ detent dimple), which
    # the male tab fills once assembled.
    xb = cfg.joint.connector.depth + cfg.joint.detent_depth + 0.5
    f = _lane_void(front, seam - 0.5)[0]
    b = _lane_void(back, xb)[0]
    assert b - f == pytest.approx(tan * (0.5 + xb), abs=TOL), (f, b)
    # And the back piece's floor really sits one scaled rise up.
    f0 = _lane_void(front, 0.5 + cfg.wall)[0]
    assert f - f0 == pytest.approx((seam - 1.0 - cfg.wall) * tan, abs=TOL)


# --- 6. the side pattern actually cuts material -----------------------------

def test_side_pattern_cuts_material(mini, mini_solid):
    cfg = mini["cfg"]
    y = cfg.outer_width / 2.0 - cfg.wall / 2.0
    for pat, solid in zip(mini["insps"], mini_solid["insps"]):
        assert pat.volume < solid.volume - 1.0
        assert pat.slice_at(y, "y").hole_count >= 1
        assert solid.slice_at(y, "y").hole_count == 0


# --- 7. a second assembled miniature seats on the first ---------------------

def test_second_miniature_stacks_seated(mini, tmp_path):
    import bingrid

    cfg = mini["cfg"]
    front, back = mini["models"]
    seam = cfg.seg_length
    lower = front.union(back.translate((seam, 0.0, 0.0)))
    upper = lower.translate((0.0, 0.0, cfg.shelf_height))
    overlap = lower.intersect(upper)
    vol = sum(s.Volume() for s in overlap.solids().vals())
    assert vol < 1e-3, f"stack interference {vol:.4f} mm^3"
    # No gap: dropped 0.05 mm lower the upper shelf would collide, so at
    # shelf_height it rests on the lower top face.
    lower_upper = lower.intersect(
        lower.translate((0.0, 0.0, cfg.shelf_height - 0.05)))
    assert sum(s.Volume() for s in lower_upper.solids().vals()) > 0.0

    path = bingrid.ModelExporter(tmp_path).export(lower, cfg, name="lw")[0]
    insp = _inspector(path)
    lip_cols = 0
    y_edge = cfg.outer_width / 2.0 - cfg.stack_inset - 0.05
    for x in np.arange(seam - 2.0, seam + 4.0, 0.1):
        for y in (0.0, 3.0, -3.0, y_edge, -y_edge):
            runs = _runs(insp, (x, y, 0.0), "z")
            if runs[-1][1] < cfg.shelf_height + cfg.stack_lip / 2.0:
                continue
            lip_cols += 1
            # Chamfered lip ends: recess depth >= the LOCAL lip height.
            local = runs[-1][1] - cfg.shelf_height
            assert runs[0][0] >= local - TOL, (
                f"bottom solid at z={runs[0][0]:.2f} under a {local:.2f} lip "
                f"at x={x - seam:+.2f} from the seam, y={y}")
    assert lip_cols > 0
    # Flat bearing strip outside the recess, past the wall/fillet.
    yb = cfg.outer_width / 2.0 - cfg.wall - MIN_PRINT_WALL / 2.0
    for seg_x in (seam / 2.0, seam + seam / 2.0):
        for y in (yb, -yb):
            assert _runs(insp, (seg_x, y, 0.0), "z")[0][0] <= TOL


# --- 8. lane clearance >= lane_bore everywhere ------------------------------

def test_lane_clearance_at_least_bore(mini_solid):
    cfg = mini_solid["cfg"]
    for seg, insp in zip(mini_solid["segs"], mini_solid["insps"]):
        x_front = cfg.wall + 0.5
        if seg.female_neg:  # past the floor through-slot (+ dimple)
            x_front = (cfg.joint.connector.depth + cfg.joint.detent_depth
                       + 0.5)
        xs = (x_front, seg.length / 2.0, seg.length - cfg.wall - 0.5)
        ys = (0.0, cfg.lane_width / 2.0 - 0.3, -cfg.lane_width / 2.0 + 0.3)
        for x in xs:
            for y in ys:
                lo, hi = _lane_void(insp, x, y)
                assert hi - lo >= cfg.lane_bore - TOL, (
                    f"seg {seg.index} x={x:.1f} y={y:.1f}: "
                    f"{hi - lo:.2f} < bore {cfg.lane_bore:.2f}")
