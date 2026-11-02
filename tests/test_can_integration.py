"""Integration tests for the can dispenser (build real solids + measure).

Marked ``integration`` (excluded by the default ``-m 'not integration'``
selection) because rendering is slow. Every seeded can preset must build each
segment of a short sloped-shoebox dispenser into a valid watertight solid, and
the built geometry must honor the config's slope / lane / front-lip / back-stop
/ side-pattern / joint / segmentation math. Measures ONLY our own generated
meshes with ``MeshInspector`` (loaded from the exported STL); never references
anything under ``samples/``.

Coordinate frame of one built segment (local, un-normalized):
    * X in ``[0, seg_length]`` -- the roll axis, front (x=0) to back.
    * Y centered on 0, span ``outer_width`` -- the lane width.
    * Z in ``[bottom_z, shelf_height]`` -- bottom_z == 0. EVERY segment of a
      split shelf stands on z=0 and shares the flat-top ``shelf_height``; the
      floor slab thickens up the ramp so the floor is one continuous ramp.

``MeshInspector.load(path)`` normalizes (centers XY, drops base to z=0) by
default; pass ``normalize=False`` when a test needs the solid's own local X/Z
coordinates (slices near a known x, or z measured from bottom_z).

Absolute elevations (floor top, lane ceiling) are MEASURED by sampling a
vertical column of points against the watertight mesh (``_lane_void``), never
re-derived from the config, so a geometry defect cannot hide behind the same
arithmetic the geometry used.

``SliceProfile.outer`` / ``hole_extents`` order the two in-plane axes as
trimesh projects them: an X-slice reads ``(Z, Y)``, a Y-slice ``(Z, X)``.
``_xslice_zy`` / ``_yslice_zx`` name those so the assertions read clearly.
"""
import math

import numpy as np
import pytest

from bingrid.cans import PRESETS, preset_names
from bingrid.config import CanDispenserConfig

pytestmark = pytest.mark.integration

SODA = dict(can_dia=66.0, can_length=115.0)
L16 = 406.4  # 16in
L22 = 558.8  # 22in


def _can():
    import bingrid.cli.generators.can as m

    return m


def _segments(cfg):
    return _can().make_segments(cfg)


def _build_seg(gridfinity, cfg, seg):
    return gridfinity.CanDispenser(cfg).build_segment(seg)


def _export_seg(gridfinity, tmp_path, cfg, seg, name):
    exporter = gridfinity.ModelExporter(tmp_path)
    model = _build_seg(gridfinity, cfg, seg)
    return model, exporter.export(model, cfg, name=name)


def _inspector(path, *, normalize=True):
    from bingrid.meshtools.inspector import MeshInspector

    return MeshInspector.load(path, normalize=normalize)


def _local(gridfinity, tmp_path, cfg, seg, name):
    """Build + export one segment; return (model, un-normalized inspector)."""
    model, paths = _export_seg(gridfinity, tmp_path, cfg, seg, name)
    return model, _inspector(paths[0], normalize=False)


def _expected_x_extent(cfg, seg):
    """Expected X bounding extent of one built segment.

    The shell itself spans ``seg_length`` in X. A ``male_pos`` segment UNIONS a
    dovetail tab projecting ``connector.depth`` past its back face, tipped by a
    snap-detent dome ``detent_depth`` further out, so its X extent grows by that
    reach (the female socket on ``female_neg`` is a CUT and adds nothing).
    """
    extra = 0.0
    if seg.male_pos:
        extra = cfg.joint.connector.depth + cfg.joint.detent_depth
    return seg.length + extra


def _xslice_zy(sl):
    """An X-slice's ``outer`` is ordered (Z, Y); return (z_extent, y_extent)."""
    return sl.outer[0], sl.outer[1]


def _yslice_zx(sl):
    """A Y-slice's ``outer`` is ordered (Z, X); return (z_extent, x_extent)."""
    return sl.outer[0], sl.outer[1]


def _xslice_hole_z(sl, i=0):
    """Z height of an X-slice interior hole (hole_extents ordered (Z, Y))."""
    return sl.hole_extents[i][0]


def _lane_void(insp, x, y=0.0, step=0.1):
    """MEASURED (floor_top, ceiling) of the lane at ``(x, y)``.

    Samples a vertical column of points through the watertight mesh and
    returns the bottom and top of the TALLEST empty run that is bounded by
    solid above and below -- the rolling lane between the floor top and the
    top rail. Absolute Z in the segment's own frame (bottom on z=0)."""
    zmin, zmax = insp.bounds[0][2], insp.bounds[1][2]
    zs = np.arange(zmin + step / 2, zmax, step)
    pts = np.column_stack([np.full_like(zs, x), np.full_like(zs, y), zs])
    inside = insp.mesh.contains(pts)
    best = None
    run_start = None
    for i, solid in enumerate(inside):
        if not solid and run_start is None:
            run_start = i
        elif solid and run_start is not None:
            if run_start > 0:  # bounded below by solid
                lo, hi = zs[run_start] - step / 2, zs[i] - step / 2
                if best is None or (hi - lo) > (best[1] - best[0]):
                    best = (lo, hi)
            run_start = None
    assert best is not None, f"no bounded lane void at x={x}, y={y}"
    return best


def _bodies(insp):
    """Connected mesh components (a floating rail / lip / foot shows as >1)."""
    return len(insp.mesh.split(only_watertight=False))


# --- (a) every preset builds a watertight solid with the right bbox ---------

@pytest.mark.parametrize("type_name", list(preset_names()))
def test_every_preset_builds_watertight_with_slope_bbox(
    gridfinity, tmp_path, type_name
):
    preset = PRESETS[type_name]
    # Default stack on: the Z extent is the shell plus the lip proud of the
    # top. (Stack on also keeps the short-segment dovetail tab tall enough for
    # the detent on every preset; --no-stack would trip the shallow-slope
    # joint guard for the smallest cans.)
    cfg = CanDispenserConfig(can_dia=preset.diameter,
                             can_length=preset.length, count=4)
    for seg in _segments(cfg):
        model, paths = _export_seg(gridfinity, tmp_path, cfg, seg,
                                   f"{type_name}_s{seg.index}")
        assert model.val().isValid()
        assert len(model.solids().vals()) == 1
        insp = _inspector(paths[0])
        assert insp.is_watertight
        ex, ey, ez = insp.extents
        # Every segment is built to the shared flat-top shelf_height (which
        # folds in the slope rise of the whole shelf, Finding 1 + ramp model).
        assert ex == pytest.approx(_expected_x_extent(cfg, seg), abs=1.0)
        assert ey == pytest.approx(cfg.outer_width, abs=1.0)
        assert ez == pytest.approx(cfg.shelf_height + cfg.stack_lip, abs=0.5)


# --- (a2) every exported segment is ONE connected solid ---------------------

@pytest.mark.parametrize(
    "length,pattern,stack,gf_base",
    [
        (L22, "hex", True, False),     # middle seg: male + female
        (L16, "slots", True, False),
        (L16, "solid", False, False),
        (L16, "solid", True, True),    # gridfinity foot on front
        (200.0, "hex", True, False),   # single piece
    ],
)
def test_every_segment_is_one_connected_solid(
    gridfinity, tmp_path, length, pattern, stack, gf_base
):
    cfg = CanDispenserConfig(**SODA, total_length_mm=length,
                             side_pattern=pattern, stack=stack,
                             gridfinity_base=gf_base)
    for seg in _segments(cfg):
        model, insp = _local(gridfinity, tmp_path, cfg, seg, f"one_{seg.index}")
        assert model.val().isValid()
        assert len(model.solids().vals()) == 1, f"segment {seg.index}"
        assert insp.is_watertight
        assert _bodies(insp) == 1, f"segment {seg.index} mesh is disjoint"


# --- (b) vertical lane clearance >= lane_bore everywhere --------------------

def _front_probe_x(cfg, seg):
    """First lane probe X behind a segment's front face: past the female
    floor through-slot (+ detent dimple), past the single-piece wedge lip,
    else just past the front lip."""
    if seg.female_neg:
        return cfg.joint.connector.depth + cfg.joint.detent_depth + 1.0
    if seg.is_front and seg.is_back:
        return cfg.front_lip_base_x + cfg.front_lip_z + 1.0
    return cfg.wall + 1.0


@pytest.mark.parametrize("length", [200.0, L16, L22])
def test_lane_clearance_at_least_bore(gridfinity, tmp_path, length):
    cfg = CanDispenserConfig(**SODA, total_length_mm=length,
                             side_pattern="solid", stack=False)
    for seg in _segments(cfg):
        _m, insp = _local(gridfinity, tmp_path, cfg, seg, f"clr_{seg.index}")
        # Front (just past the lip / seam), middle, back (just inside the
        # back stop / seam) of every segment, on the centerline and near both
        # side walls. A female front is probed past its floor through-slot
        # (the male tab fills it once assembled); a single piece past its
        # 45 deg wedge lip.
        xs = (_front_probe_x(cfg, seg), seg.length / 2.0,
              seg.length - cfg.wall - 1.0)
        ys = (0.0, cfg.lane_width / 2.0 - 1.0, -cfg.lane_width / 2.0 + 1.0)
        for x in xs:
            for y in ys:
                lo, hi = _lane_void(insp, x, y)
                assert hi - lo >= cfg.lane_bore - 0.2, (
                    f"seg {seg.index} x={x:.1f} y={y:.1f}: "
                    f"clearance {hi - lo:.2f} < bore {cfg.lane_bore:.2f}"
                )


# --- (c) the floor is one continuous ramp across every seam -----------------

def test_continuous_ramp_across_every_seam(gridfinity, tmp_path):
    # Both meshes stand on z=0 in their own frames, exactly as they sit on a
    # flat shelf, so absolute measured floor elevations compare directly.
    cfg = CanDispenserConfig(**SODA, total_length_mm=L22,
                             side_pattern="solid", stack=False)
    segs = _segments(cfg)
    assert len(segs) == 3
    tan = math.tan(math.radians(cfg.slope_deg))
    insps = [
        _local(gridfinity, tmp_path, cfg, s, f"ramp_{s.index}")[1] for s in segs
    ]
    for k in range(len(segs) - 1):
        # 1 mm before the seam and just past the female through-slot after
        # it: the ramp gains (1 + xf) * tan over that gap.
        xf = _front_probe_x(cfg, segs[k + 1])
        back_floor = _lane_void(insps[k], segs[k].length - 1.0)[0]
        next_front = _lane_void(insps[k + 1], xf)[0]
        assert next_front - back_floor == pytest.approx((1 + xf) * tan,
                                                        abs=0.3), (
            f"sawtooth at seam {k}: {back_floor:.2f} -> {next_front:.2f}"
        )
        # Non-trivial: segment k+1's floor really sits a full rise higher.
        xk = _front_probe_x(cfg, segs[k])
        front_k = _lane_void(insps[k], xk)[0]
        assert back_floor - front_k == pytest.approx(
            (segs[k].length - 1.0 - xk) * tan, abs=0.3
        )
    # Segment 0's floor starts one wall above the bed (solid slab under it).
    first = _lane_void(insps[0], cfg.wall + 1.0)[0]
    assert first == pytest.approx(cfg.wall + (cfg.wall + 1.0) * tan, abs=0.3)


# --- (d) side-pattern cells never break through the floor -------------------

@pytest.mark.parametrize("pattern", ["hex", "slots"])
def test_side_pattern_never_breaks_floor(gridfinity, tmp_path, pattern):
    kw = dict(**SODA, total_length_mm=L16, stack=False)
    cfg_solid = CanDispenserConfig(side_pattern="solid", **kw)
    cfg_pat = CanDispenserConfig(side_pattern=pattern, **kw)
    for seg_s, seg_p in zip(_segments(cfg_solid), _segments(cfg_pat)):
        _ms, solid = _local(gridfinity, tmp_path, cfg_solid, seg_s,
                            f"fs_{seg_s.index}")
        _mp, pat = _local(gridfinity, tmp_path, cfg_pat, seg_p,
                          f"fp_{pattern}_{seg_p.index}")
        # Y-slices through the floor+rail, inside the lane: the pattern tools
        # span the full width, so any cell reaching the floor shows as a hole.
        for y in (0.0, cfg_pat.lane_width / 2.0 - 0.5,
                  -cfg_pat.lane_width / 2.0 + 0.5):
            sl = pat.slice_at(y, "y")
            assert sl is not None
            assert sl.hole_count == 0, f"floor holed at y={y} seg {seg_p.index}"
        # The measured rolling surface is identical to the solid build's (no
        # cell dips into it) along the whole segment, next to the side wall.
        y = cfg_pat.lane_width / 2.0 - 0.5
        for frac in (0.1, 0.3, 0.5, 0.7, 0.9):
            x = seg_p.length * frac
            assert _lane_void(pat, x, y)[0] == pytest.approx(
                _lane_void(solid, x, y)[0], abs=0.2
            )


# --- (e) a split shelf's tops all share one Z --------------------------------

@pytest.mark.parametrize("stack", [False, True])
def test_split_shelf_tops_share_z(gridfinity, tmp_path, stack):
    cfg = CanDispenserConfig(**SODA, total_length_mm=L22,
                             side_pattern="solid", stack=stack)
    tops = []
    for seg in _segments(cfg):
        _m, insp = _local(gridfinity, tmp_path, cfg, seg, f"top_{seg.index}")
        assert insp.bounds[0][2] == pytest.approx(0.0, abs=1e-3)
        tops.append(insp.bounds[1][2])
        # The top rail (lane ceiling) is level across the shelf too.
        _lo, hi = _lane_void(insp, seg.length / 2.0)
        assert hi == pytest.approx(cfg.shelf_height - cfg.top_rail, abs=0.2)
    assert max(tops) - min(tops) == pytest.approx(0.0, abs=1e-3)
    lip = min(3.0, cfg.wall) if stack else 0.0
    assert tops[0] == pytest.approx(cfg.shelf_height + lip, abs=0.05)


def _solid_runs(insp, x, y=0.0, step=0.05):
    """MEASURED solid (z_lo, z_hi) runs of a vertical column at ``(x, y)``,
    bottom to top, in the segment's own frame."""
    zmin, zmax = insp.bounds[0][2], insp.bounds[1][2]
    zs = np.arange(zmin + step / 2, zmax, step)
    pts = np.column_stack([np.full_like(zs, x), np.full_like(zs, y), zs])
    inside = insp.mesh.contains(pts)
    runs, start = [], None
    for i, solid in enumerate(inside):
        if solid and start is None:
            start = i
        elif not solid and start is not None:
            runs.append((zs[start] - step / 2, zs[i] - step / 2))
            start = None
    if start is not None:
        runs.append((zs[start] - step / 2, zmax))
    return runs


@pytest.mark.parametrize("length", [L16, L22])
def test_stack_recess_seats_lip_and_keeps_floor(gridfinity, tmp_path, length):
    # Stack on (default): the bottom recess is at least as deep as the lip
    # (+ clearance), so a stacked shelf rests on its bottom face with the lip
    # fully inside the recess, and a full wall of floor stays over the recess
    # even at the thinnest point -- the front of segment 0 under the lead cans.
    cfg = CanDispenserConfig(**SODA, total_length_mm=length,
                             side_pattern="solid")
    segs = _segments(cfg)
    inset = 4.0  # StackInterfaceFeature.INSET
    _m, insp = _local(gridfinity, tmp_path, cfg, segs[0], "stack_s0")
    # Measured lip height: top bound above the flat top rail.
    lip_h = insp.bounds[1][2] - cfg.shelf_height
    assert lip_h == pytest.approx(cfg.stack_lip, abs=0.05)
    y_in = cfg.outer_width / 2.0 - inset - 0.5  # just inside the recess edge
    for y in (0.0, y_in, -y_in):
        # Just inside the lip footprint at the front, past the front lip.
        x = cfg.front_lip_base_x + inset
        runs = _solid_runs(insp, x, y)
        recess_top, floor_top = runs[0]
        assert recess_top >= lip_h + cfg.clearance - 0.1, (
            f"recess {recess_top:.2f} shallower than lip {lip_h:.2f} at y={y}"
        )
        assert floor_top - recess_top >= cfg.wall - 0.1, (
            f"floor {floor_top - recess_top:.2f} thinner than wall at y={y}"
        )
    # The lip footprint of the unit below fits inside the recess (clearance
    # all round): the recess is open at the lip's edges. The X ends are 45 deg
    # chamfers, so the full depth starts stack_recess in from the lip edge.
    d = cfg.stack_recess
    for x in (inset + d + 0.1, segs[0].length - inset - d - 0.1):
        assert _solid_runs(insp, x, 0.0)[0][0] >= lip_h - 0.1
    y_edge = cfg.outer_width / 2.0 - inset - 0.1
    assert _solid_runs(insp, segs[0].length / 2.0, y_edge)[0][0] >= lip_h - 0.1
    # Outside the recess the bottom face is solid from z=0 (the seat).
    assert _solid_runs(insp, segs[0].length / 2.0,
                       # between the recess edge and the corner fillet
                       cfg.outer_width / 2.0 - 2.5)[0][0] == pytest.approx(
        0.0, abs=0.1)


def test_split_shelf_stacks_seated_across_seam(gridfinity, tmp_path):
    # Two assembled 16in segments (stack + dovetail on). Wherever the top
    # carries the stack lip, the bottom of the SAME assembled shelf must be
    # open at least stack_lip deep -- including over the male tab that crosses
    # the seam into the back segment -- so an identical shelf stacked on it
    # rests on its bottom face instead of riding on the tab.
    cfg = CanDispenserConfig(**SODA, total_length_mm=L16,
                             side_pattern="solid")
    segs = _segments(cfg)
    assert len(segs) == 2 and segs[0].male_pos and segs[1].female_neg
    builder = gridfinity.CanDispenser(cfg)
    seam = segs[0].length
    lower = builder.build_segment(segs[0]).union(
        builder.build_segment(segs[1]).translate((seam, 0.0, 0.0))
    )
    paths = gridfinity.ModelExporter(tmp_path).export(lower, cfg, name="stk")
    insp = _inspector(paths[0], normalize=False)

    lip_top = cfg.shelf_height + cfg.stack_lip
    assert insp.bounds[1][2] == pytest.approx(lip_top, abs=0.05)
    y_edge = cfg.outer_width / 2.0 - 4.0 - 0.1  # just inside the lip edge
    lip_cols = 0
    for x in np.arange(seam - 6.0, seam + 10.0, 0.25):
        for y in (0.0, 5.0, -5.0, y_edge, -y_edge):
            runs = _solid_runs(insp, x, y)
            if runs[-1][1] < cfg.shelf_height + cfg.stack_lip / 2.0:
                continue  # no lip on top here
            lip_cols += 1
            # Chamfered lip ends: the recess must be at least as deep as the
            # LOCAL lip height above it.
            local = runs[-1][1] - cfg.shelf_height
            assert runs[0][0] >= local - 0.05, (
                f"bottom solid at z={runs[0][0]:.2f} under a {local:.2f} lip "
                f"at x={x - seam:+.2f} from the seam, y={y}"
            )
    assert lip_cols > 0
    # Over the tab footprint itself (x in [seam, seam + 6]) there is no lip,
    # so the solid tab bottom has nothing to land on.
    for x in np.arange(seam + 0.1, seam + 6.0, 0.25):
        assert _solid_runs(insp, x, 0.0)[-1][1] <= cfg.shelf_height + 0.05

    # The real check: a second identical shelf stacked on top seats fully
    # (bottom face on the lower top face) with no interference.
    upper = lower.translate((0.0, 0.0, cfg.shelf_height))
    overlap = lower.intersect(upper)
    vol = sum(s.Volume() for s in overlap.solids().vals())
    assert vol < 1e-3


@pytest.mark.parametrize(
    "length,height", [(200.0, 90.5), (L16, 98.0), (L22, 106.0)]
)
def test_default_slope_built_heights(gridfinity, tmp_path, length, height):
    # Default 3 deg soda with the stack lip and the 1.5 mm lane padding: every
    # segment's measured Z extent is 76.7 + total_length * tan(3 deg)
    # (equal-height split; includes the 2.4 mm stack recess under the floor,
    # the padding above the can and the 2 mm lip on top), plus the
    # front-opening auto-grow (3.32 mm on the 200 mm single piece with the
    # 0.20 lip).
    cfg = CanDispenserConfig(**SODA, total_length_mm=length,
                             side_pattern="solid")
    assert cfg.slope_deg == 3.0
    assert cfg.lane_padding == 1.5
    for seg in _segments(cfg):
        _m, insp = _local(gridfinity, tmp_path, cfg, seg, f"h_{seg.index}")
        assert insp.extents[2] == pytest.approx(height, abs=0.1)


# --- single-piece shelf has flat seams; split shows the dovetail tab --------

def test_single_piece_flat_seams_vs_split_tab(gridfinity, tmp_path):
    # A 200 mm shelf fits one plate -> one segment, no interior seam -> both
    # male_pos and female_neg False -> no dovetail at either X end.
    single = CanDispenserConfig(**SODA, total_length_mm=200.0,
                                side_pattern="solid")
    segs = _segments(single)
    assert len(segs) == 1
    assert segs[0].male_pos is False and segs[0].female_neg is False
    _m, insp = _local(gridfinity, tmp_path, single, segs[0], "single")
    conn = single.joint.connector
    beyond = insp.slice_at(segs[0].length + conn.depth / 2.0, "x")
    assert beyond is None or beyond.solid_area == pytest.approx(0.0, abs=1e-6)

    # The split case DOES carry the joint: the front segment unions a male tab
    # on its +X face, so a slice just BEYOND seg_length still finds solid.
    split = CanDispenserConfig(**SODA, total_length_mm=L16,
                               side_pattern="solid")
    ssegs = _segments(split)
    assert len(ssegs) == 2
    assert ssegs[0].male_pos is True
    _m2, sinsp = _local(gridfinity, tmp_path, split, ssegs[0], "split_front")
    tab = sinsp.slice_at(ssegs[0].length + conn.depth / 2.0, "x")
    assert tab is not None
    assert tab.solid_area > 0.0


# --- slope reflected in the floor geometry ----------------------------------

def test_slope_floor_front_lower_than_back(gridfinity, tmp_path):
    cfg = CanDispenserConfig(**SODA, total_length_mm=200.0,
                             side_pattern="solid", stack=False,
                             finger_cutout=False)
    seg = _segments(cfg)[0]
    assert seg.male_pos is False
    _m, insp = _local(gridfinity, tmp_path, cfg, seg, "slope")
    length = seg.length
    # The channel ceiling (top rail) is fixed and the floor rises, so the lane
    # hole is TALLER at the front than at the back by the ramp gain. (Front
    # slice past the single-piece wedge lip.)
    front = insp.slice_at(length * 0.15, "x")
    back = insp.slice_at(length * 0.9, "x")
    assert front is not None and back is not None
    front_hole_h = _xslice_hole_z(front)
    back_hole_h = _xslice_hole_z(back)
    expected = 0.75 * length * math.tan(math.radians(cfg.slope_deg))
    assert (front_hole_h - back_hole_h) == pytest.approx(expected, abs=1.5)

    # A Y-slice through the lane centerline: the solid floor spans the full
    # lane along X with no cutout; its X extent spans the segment.
    ymid = insp.slice_at(0.0, "y")
    assert ymid is not None
    assert ymid.hole_count == 0
    _z, x_ext = _yslice_zx(ymid)
    assert x_ext == pytest.approx(length, abs=1.0)


# --- front lip present at the derived height --------------------------------

def test_front_lip_present(gridfinity, tmp_path):
    # Finger notch off: it opens both side walls through the front edge, so
    # the X-slices below would no longer close around the lane (the lip
    # under the notch is covered in test_can_grip_integration).
    cfg = CanDispenserConfig(**SODA, count=4, side_pattern="solid",
                             stack=False, finger_cutout=False)
    front = _segments(cfg)[0]
    assert front.is_front
    _m, insp = _local(gridfinity, tmp_path, cfg, front, "lip")
    # The lip is a RAISED floor at the very front: the lane-channel hole inside
    # the lip footprint is shorter than just past it by ~ front_lip_z, and it
    # spans the full lane width (the grab opening above it).
    inside = insp.slice_at(cfg.front_lip_base_x / 2.0, "x")
    past = insp.slice_at(cfg.front_lip_base_x + 1.0, "x")
    assert inside is not None and past is not None
    assert inside.hole_count == 1 and past.hole_count == 1
    hole_z_inside = _xslice_hole_z(inside)
    hole_z_past = _xslice_hole_z(past)
    assert (hole_z_past - hole_z_inside) == pytest.approx(cfg.front_lip_z,
                                                          abs=2.0)
    assert inside.hole_extents[0][1] == pytest.approx(cfg.lane_width, abs=1.0)


# --- back stop present near the back ----------------------------------------

def test_back_stop_full_height_wall(gridfinity, tmp_path):
    cfg = CanDispenserConfig(**SODA, count=4, side_pattern="solid",
                             stack=False)
    back = _segments(cfg)[-1]
    assert back.is_back
    _m, insp = _local(gridfinity, tmp_path, cfg, back, "stop")
    # A slice inside the back wall is a full-height solid end wall: NO lane
    # hole, and the section's Z extent is the shared shelf_height.
    sl = insp.slice_at(back.length - cfg.wall / 2.0, "x")
    assert sl is not None
    assert sl.hole_count == 0
    z_ext, _y = _xslice_zy(sl)
    assert z_ext == pytest.approx(cfg.shelf_height, abs=0.5)


# --- side-pattern cutouts: patterned < solid, solid has no voids ------------

@pytest.mark.parametrize("pattern", ["hex", "slots"])
def test_side_pattern_removes_material(gridfinity, tmp_path, pattern):
    base_kw = dict(**SODA, count=4, finger_cutout=False)
    cfg_solid = CanDispenserConfig(side_pattern="solid", **base_kw)
    cfg_pat = CanDispenserConfig(side_pattern=pattern, **base_kw)
    seg_solid = _segments(cfg_solid)[0]
    seg_pat = _segments(cfg_pat)[0]

    _ms, ps = _export_seg(gridfinity, tmp_path, cfg_solid, seg_solid,
                          f"solid_{pattern}")
    m_pat, pp = _export_seg(gridfinity, tmp_path, cfg_pat, seg_pat, pattern)

    assert m_pat.val().isValid()
    assert _inspector(pp[0]).is_watertight
    assert _inspector(pp[0]).volume < _inspector(ps[0]).volume

    # A Y-slice through one side wall: solid build has no voids; patterned
    # build's matching section does.
    insp_solid = _inspector(ps[0], normalize=False)
    insp_pat = _inspector(pp[0], normalize=False)
    y_wall = cfg_solid.outer_width / 2.0 - cfg_solid.wall / 2.0
    solid_wall = insp_solid.slice_at(y_wall, "y")
    pat_wall = insp_pat.slice_at(y_wall, "y")
    assert solid_wall is not None and pat_wall is not None
    assert solid_wall.hole_count == 0
    assert pat_wall.hole_count >= 1


# --- joint: drop-in dovetail in the floor slab, mates without interference --

def test_joint_tab_fits_socket_in_floor_slab(gridfinity, tmp_path):
    import bingrid.geometry as geo

    cfg = CanDispenserConfig(**SODA, total_length_mm=L16)
    conn = cfg.joint.connector
    # Raw prisms at a common face: the male tab is narrower than the female
    # socket by the slide-fit clearance per side; both flare away from the
    # face (female body on +X of its face, male tab on +X of its face).
    male = geo.SegmentJointFeature._rail_prism(conn, True, 0.0, 0.0, 10.0)
    female = geo.SegmentJointFeature._rail_prism(conn, False, 0.0, 0.0, 10.0)
    mb = male.val().BoundingBox()
    fb = female.val().BoundingBox()
    assert mb.ylen < fb.ylen
    assert (fb.ylen - mb.ylen) == pytest.approx(2 * conn.clearance, abs=0.05)
    assert fb.xmin == pytest.approx(0.0, abs=1e-6)
    assert fb.xmax == pytest.approx(conn.depth, abs=1e-6)

    segs = _segments(cfg)
    builder = gridfinity.CanDispenser(cfg)
    front = builder.build_segment(segs[0])
    back = builder.build_segment(segs[1])
    back_t = back.translate((cfg.seg_length, 0.0, 0.0))
    # Assembled on a flat shelf (both on z=0) the tab sits inside the socket
    # with no interference (only coincident faces at the seam / tab tip).
    overlap = front.intersect(back_t)
    vol = sum(s.Volume() for s in overlap.solids().vals())
    assert vol < 1.0
    combined = front.union(back_t)
    assert combined.val().isValid()
    cp = gridfinity.ModelExporter(tmp_path).export(combined, cfg, name="joined")
    joined = _inspector(cp[0], normalize=False)
    assert joined.is_watertight
    assert _bodies(joined) == 1

    # The floor tab is FLUSH: it fills the female through-slot up to one
    # clearance under the seam's rolling surface (the lowest solid run of
    # the column through the tab; the top dovetail tab is the run above).
    exporter = gridfinity.ModelExporter(tmp_path)
    fi = _inspector(exporter.export(front, cfg, name="jf")[0], normalize=False)
    seam_floor = _lane_void(fi, segs[0].length - 1.0)[0]
    seam_floor += 1.0 * math.tan(math.radians(cfg.slope_deg))
    runs = _solid_runs(fi, segs[0].length + conn.depth / 2.0, 0.0)
    assert runs[0][0] == pytest.approx(0.0, abs=0.1)
    assert runs[0][1] == pytest.approx(seam_floor - cfg.clearance, abs=0.2)
    assert runs[0][1] == pytest.approx(cfg.floor_tab_top(0), abs=0.2)


# --- CLI split counts (inch parsing end-to-end) -----------------------------

def test_cli_16in_writes_two_segments(gridfinity, app_mod, tmp_path):
    rc = app_mod.main(["can", "--type", "soda", "--total-length", "16in",
                       "--output-dir", str(tmp_path)])
    assert rc == 0
    assert len(list(tmp_path.glob("*_seg1of2.stl"))) == 1
    assert len(list(tmp_path.glob("*_seg2of2.stl"))) == 1
    assert not list(tmp_path.glob("*_seg3of*.stl"))


def test_cli_22in_writes_three_segments(gridfinity, app_mod, tmp_path):
    rc = app_mod.main(["can", "--type", "soda", "--total-length", "22in",
                       "--output-dir", str(tmp_path)])
    assert rc == 0
    for seg in ("seg1of3", "seg2of3", "seg3of3"):
        assert len(list(tmp_path.glob(f"*_{seg}.stl"))) == 1
    assert not list(tmp_path.glob("*_seg4of*.stl"))


# --- stack + gridfinity base flags ------------------------------------------

def test_no_stack_omits_lip_footprint_unchanged(gridfinity, tmp_path):
    base_kw = dict(**SODA, count=4, side_pattern="solid")
    cfg_stack = CanDispenserConfig(stack=True, **base_kw)
    cfg_ns = CanDispenserConfig(stack=False, **base_kw)
    _m1, insp_stack = _local(gridfinity, tmp_path, cfg_stack,
                             _segments(cfg_stack)[0], "stack_first")
    _m2, insp_ns = _local(gridfinity, tmp_path, cfg_ns,
                          _segments(cfg_ns)[0], "nostack_first")
    assert insp_ns.extents[0] == pytest.approx(insp_stack.extents[0], abs=0.5)
    assert insp_ns.extents[1] == pytest.approx(insp_stack.extents[1], abs=0.5)
    assert insp_stack.extents[2] > insp_ns.extents[2] + 0.5


def test_gridfinity_base_adds_foot_below_zero(gridfinity, tmp_path):
    base_kw = dict(**SODA, count=4, side_pattern="solid")
    # Default: flat underside on z=0, no foot.
    cfg_def = CanDispenserConfig(**base_kw)
    _m, insp_def = _local(gridfinity, tmp_path, cfg_def,
                          _segments(cfg_def)[0], "plain_first")
    assert insp_def.bounds[0][2] == pytest.approx(0.0, abs=1e-3)

    # --gridfinity-base unions a mirrored Gridfinity foot BELOW z=0 on the
    # front segment; the shell (floor, joint tab) keeps its z=0 datum.
    cfg_gf = CanDispenserConfig(gridfinity_base=True, **base_kw)
    first_gf = _segments(cfg_gf)[0]
    assert first_gf.is_front
    m_gf, insp_gf = _local(gridfinity, tmp_path, cfg_gf, first_gf, "gf_first")
    assert m_gf.val().isValid()
    assert insp_gf.bounds[0][2] < -1.0
    assert _lane_void(insp_gf, first_gf.length / 2.0)[0] == pytest.approx(
        _lane_void(insp_def, first_gf.length / 2.0)[0], abs=0.2
    )


# --- preset + custom both build valid segments with expected bbox -----------

def test_preset_and_custom_build_valid_with_expected_bbox(gridfinity, tmp_path):
    preset = PRESETS["soda"]
    cfg_preset = CanDispenserConfig(can_dia=preset.diameter,
                                    can_length=preset.length, count=4,
                                    stack=False)
    cfg_custom = CanDispenserConfig(can_dia=70.0, can_length=120.0, count=4,
                                    stack=False)
    for tag, cfg in (("preset", cfg_preset), ("custom", cfg_custom)):
        seg = _segments(cfg)[0]
        model, paths = _export_seg(gridfinity, tmp_path, cfg, seg, tag)
        assert model.val().isValid()
        insp = _inspector(paths[0])
        assert insp.is_watertight
        ex, ey, ez = insp.extents
        assert ex == pytest.approx(_expected_x_extent(cfg, seg), abs=1.0)
        assert ey == pytest.approx(cfg.outer_width, abs=1.0)
        assert ez == pytest.approx(cfg.shelf_height, abs=0.5)
