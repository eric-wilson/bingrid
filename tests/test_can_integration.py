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
    * Z in ``[bottom_z, outer_height]`` -- bottom_z == 0.
    * floor top rises from ``front_floor_top`` at x=0 to
      ``front_floor_top + slope_rise_x`` at x=seg_length, where
      ``front_floor_top = outer_height - top_rail - lane_bore``.

``MeshInspector.load(path)`` normalizes (centers XY, drops base to z=0) by
default; pass ``normalize=False`` when a test needs the solid's own local X/Z
coordinates (slices near a known x, or z measured from bottom_z).

Two measured facts about the built solids these tests rely on:
    * The sloped-floor solid over-fills ~1 mm below ``bottom_z`` (``z = -1``) so
      the ramp underside is watertight, so the Z extent is ~``outer_height + 1``
      and the plain-floor bottom bound is ``z = -1`` (not exactly 0).
    * ``SliceProfile.outer`` / ``hole_extents`` order the two in-plane axes as
      trimesh projects them: an X-slice reads ``(Z, Y)``, a Y-slice ``(Z, X)``,
      a Z-slice ``(X, Y)``. ``_slice_zy`` / ``_slice_zx`` name those so the
      assertions read clearly.
"""
import math

import pytest

from bingrid.cans import PRESETS, preset_names
from bingrid.config import CanDispenserConfig, CanJointConfig

pytestmark = pytest.mark.integration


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


UNDERFILL = 1.0  # the sloped floor over-fills 1 mm below bottom_z


def _front_floor_top(cfg):
    """Floor-top elevation at the segment's local front (x=0), from z=0."""
    return cfg.bottom_z + cfg.outer_height - cfg.top_rail - cfg.lane_bore


def _expected_x_extent(cfg, seg):
    """Expected X bounding extent of one built segment.

    The shell itself spans ``seg_length`` in X. A ``male_pos`` segment UNIONS a
    dovetail rail projecting ``connector.depth`` past its back face, tipped by a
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


# --- (a) every preset builds a watertight solid with the right bbox ---------

@pytest.mark.parametrize("type_name", list(preset_names()))
def test_every_preset_builds_watertight_with_slope_bbox(
    gridfinity, tmp_path, type_name
):
    preset = PRESETS[type_name]
    # stack=False keeps the Z extent to the shell + floor underfill (the stack
    # lip rides at the per-segment floor_base_z and would otherwise add a tall
    # thin lug that inflates the Z extent).
    cfg = CanDispenserConfig(can_dia=preset.diameter,
                             can_length=preset.length, count=4, stack=False)
    for seg in _segments(cfg):
        model, paths = _export_seg(gridfinity, tmp_path, cfg, seg,
                                   f"{type_name}_s{seg.index}")
        assert model.val().isValid()
        insp = _inspector(paths[0])
        assert insp.is_watertight
        ex, ey, ez = insp.extents
        # Slope-inclusive outer_height (Finding 1): the Z extent folds in the
        # per-segment slope rise, NOT just wall + lane_bore + top_rail, plus the
        # ~1 mm floor underfill. The X extent is seg_length plus any dovetail-
        # rail reach on a split segment.
        assert ex == pytest.approx(_expected_x_extent(cfg, seg), abs=1.0)
        assert ey == pytest.approx(cfg.outer_width, abs=1.0)
        assert ez == pytest.approx(cfg.outer_height + UNDERFILL, abs=1.0)


# --- (b) single-piece shelf has flat seams; split shows the dovetail void ---

def test_single_piece_flat_seams_vs_split_rail_socket(gridfinity, tmp_path):
    # A 200 mm shelf fits one plate -> one segment, no interior seam -> both
    # male_pos and female_neg False -> no dovetail at either X end.
    single = CanDispenserConfig(can_dia=66.0, can_length=115.0,
                                total_length_mm=200.0, side_pattern="solid")
    segs = _segments(single)
    assert len(segs) == 1
    assert segs[0].male_pos is False and segs[0].female_neg is False
    _m, p = _export_seg(gridfinity, tmp_path, single, segs[0], "single")
    insp = _inspector(p[0], normalize=False)
    conn = single.joint.connector
    # No male rail protrudes past the back seam face: a slice just BEYOND
    # x = seg_length finds nothing (empty section) -> the back seam is flat.
    beyond = insp.slice_at(segs[0].length + conn.depth / 2.0, "x")
    assert beyond is None or beyond.solid_area == pytest.approx(0.0, abs=1e-6)

    # The split case (406 mm -> 2 segments) DOES carry the joint: the front
    # segment unions a male rail on its +X face (reaches past seg_length), so a
    # slice just BEYOND seg_length still finds solid (the rail + detent dome).
    split = CanDispenserConfig(can_dia=66.0, can_length=115.0,
                               total_length_mm=406.4, side_pattern="solid")
    ssegs = _segments(split)
    assert len(ssegs) == 2
    assert ssegs[0].male_pos is True
    _m2, p2 = _export_seg(gridfinity, tmp_path, split, ssegs[0], "split_front")
    sinsp = _inspector(p2[0], normalize=False)
    rail = sinsp.slice_at(ssegs[0].length + conn.depth / 2.0, "x")
    assert rail is not None
    assert rail.solid_area > 0.0


# --- (c) slope reflected in the floor geometry ------------------------------

def test_slope_floor_front_lower_than_back(gridfinity, tmp_path):
    # A single-piece shelf: no dovetail rail, so the X extent is exactly the
    # segment length (cleaner for the Y-slice span check below).
    cfg = CanDispenserConfig(can_dia=66.0, can_length=115.0,
                             total_length_mm=200.0, side_pattern="solid",
                             stack=False)
    seg = _segments(cfg)[0]
    assert seg.male_pos is False
    _m, p = _export_seg(gridfinity, tmp_path, cfg, seg, "slope")
    insp = _inspector(p[0], normalize=False)
    length = seg.length
    # X-slices near the front vs near the back. The side walls are full height
    # everywhere, so the TELL is the lane-channel hole: its floor (the sloped
    # floor top) rises front->back while its ceiling (top rail) is fixed, so the
    # channel hole is TALLER at the front and SHORTER at the back.
    front = insp.slice_at(length * 0.1, "x")
    back = insp.slice_at(length * 0.9, "x")
    assert front is not None and back is not None
    front_hole_h = _xslice_hole_z(front)
    back_hole_h = _xslice_hole_z(back)
    assert front_hole_h > back_hole_h
    # The floor rose by ~ (0.9-0.1)*seg_length*tan(slope) between the slices.
    expected = 0.8 * length * math.tan(math.radians(cfg.slope_deg))
    assert (front_hole_h - back_hole_h) == pytest.approx(expected, abs=1.5)

    # A Y-slice through the lane centerline confirms the solid floor spans the
    # full lane along X with no cutout (no interior hole in the floor band); its
    # X extent spans the segment.
    ymid = insp.slice_at(0.0, "y")
    assert ymid is not None
    assert ymid.hole_count == 0
    _z, x_ext = _yslice_zx(ymid)
    assert x_ext == pytest.approx(length, abs=1.0)


# --- (h) continuous ramp across a 2-segment seam ----------------------------

def test_continuous_ramp_across_seam(gridfinity, tmp_path):
    cfg = CanDispenserConfig(can_dia=66.0, can_length=115.0,
                             total_length_mm=406.4, side_pattern="solid",
                             stack=False)
    segs = _segments(cfg)
    assert len(segs) == 2
    rise = cfg.slope_rise_x

    def floor_top_at(seg, frac):
        _m, p = _export_seg(gridfinity, tmp_path, cfg, seg,
                            f"ramp_{seg.index}_{int(frac * 100)}")
        insp = _inspector(p[0], normalize=False)
        prof = insp.slice_at(seg.length * frac, "x")
        # floor-top elevation = channel-hole bottom = outer_height - top_rail
        # - hole_height, measured from z=0 in the local frame.
        hole_h = _xslice_hole_z(prof)
        return cfg.outer_height - cfg.top_rail - hole_h

    # Front segment's floor-back elevation (absolute) vs back segment's
    # floor-front elevation (absolute): each segment is assembled at its own
    # floor_base_z, so the two meet with NO sawtooth at the seam.
    front_back_local = floor_top_at(segs[0], 0.98)
    back_front_local = floor_top_at(segs[1], 0.02)
    front_back_abs = segs[0].floor_base_z + front_back_local
    back_front_abs = segs[1].floor_base_z + back_front_local
    # segs[1].floor_base_z == rise; segs[0].floor_base_z == 0; the local floor
    # profile is identical per segment, so the absolute elevations coincide.
    assert segs[0].floor_base_z == pytest.approx(0.0, abs=1e-6)
    assert segs[1].floor_base_z == pytest.approx(rise, abs=1e-6)
    assert back_front_abs == pytest.approx(front_back_abs, abs=2.0)


# --- (d) front lip present at the derived height ----------------------------

def test_front_lip_present(gridfinity, tmp_path):
    cfg = CanDispenserConfig(can_dia=66.0, can_length=115.0, count=4,
                             side_pattern="solid", stack=False)
    front = _segments(cfg)[0]
    assert front.is_front
    _m, p = _export_seg(gridfinity, tmp_path, cfg, front, "lip")
    insp = _inspector(p[0], normalize=False)
    # The side walls are full height everywhere, so the lip shows up as a
    # RAISED floor at the very front: a slice inside the lip footprint
    # (x < front_lip_base_x) has a SHORTER lane-channel hole than a slice just
    # past the lip, by ~ front_lip_z. The lip spans the lane (hole Y width ~
    # lane_width), leaving the grab opening above it.
    inside = insp.slice_at(cfg.front_lip_base_x / 2.0, "x")
    past = insp.slice_at(cfg.front_lip_base_x + 1.0, "x")
    assert inside is not None and past is not None
    assert inside.hole_count == 1 and past.hole_count == 1
    hole_z_inside = _xslice_hole_z(inside)
    hole_z_past = _xslice_hole_z(past)
    # The lip raised the floor, shrinking the channel by ~ front_lip_z.
    assert (hole_z_past - hole_z_inside) == pytest.approx(cfg.front_lip_z,
                                                          abs=2.0)
    # The lip (and the open grab space above it) spans the full lane width.
    assert inside.hole_extents[0][1] == pytest.approx(cfg.lane_width, abs=1.0)


# --- (e) back stop present near the back ------------------------------------

def test_back_stop_full_height_wall(gridfinity, tmp_path):
    cfg = CanDispenserConfig(can_dia=66.0, can_length=115.0, count=4,
                             side_pattern="solid", stack=False)
    back = _segments(cfg)[-1]
    assert back.is_back
    _m, p = _export_seg(gridfinity, tmp_path, cfg, back, "stop")
    insp = _inspector(p[0], normalize=False)
    # A slice inside the back wall (x within the last wall thickness) is a
    # full-height solid end wall: NO lane-channel hole (the wall closes the
    # lane) and the section's Z extent ~ outer_height (+ the floor underfill).
    x = back.length - cfg.wall / 2.0
    sl = insp.slice_at(x, "x")
    assert sl is not None
    assert sl.hole_count == 0
    z_ext, _y = _xslice_zy(sl)
    assert z_ext == pytest.approx(cfg.outer_height + UNDERFILL, abs=1.0)


# --- (f) side-pattern cutouts: patterned < solid, solid has no voids --------

@pytest.mark.parametrize("pattern", ["hex", "slots"])
def test_side_pattern_removes_material(gridfinity, tmp_path, pattern):
    base_kw = dict(can_dia=66.0, can_length=115.0, count=4)
    cfg_solid = CanDispenserConfig(side_pattern="solid", **base_kw)
    cfg_pat = CanDispenserConfig(side_pattern=pattern, **base_kw)
    seg_solid = _segments(cfg_solid)[0]
    seg_pat = _segments(cfg_pat)[0]

    _ms, ps = _export_seg(gridfinity, tmp_path, cfg_solid, seg_solid,
                          f"solid_{pattern}")
    m_pat, pp = _export_seg(gridfinity, tmp_path, cfg_pat, seg_pat, pattern)

    # The patterned cut must still leave one valid, watertight solid.
    assert m_pat.val().isValid()
    assert _inspector(pp[0]).is_watertight

    vol_solid = _inspector(ps[0]).volume
    vol_pat = _inspector(pp[0]).volume
    # The patterned build removes material from the side walls -> strictly less
    # volume than the otherwise-identical solid build.
    assert vol_pat < vol_solid

    # A Y-slice just inside one side wall of the SOLID build shows no interior
    # voids in that wall; the patterned build's matching section does.
    insp_solid = _inspector(ps[0], normalize=False)
    insp_pat = _inspector(pp[0], normalize=False)
    # The side wall runs at y ~ +/-(outer_width/2 - wall/2); slice just inside
    # the +Y wall face.
    y_wall = cfg_solid.outer_width / 2.0 - cfg_solid.wall / 2.0
    solid_wall = insp_solid.slice_at(y_wall, "y")
    pat_wall = insp_pat.slice_at(y_wall, "y")
    assert solid_wall is not None and pat_wall is not None
    assert solid_wall.hole_count == 0
    assert pat_wall.hole_count >= 1


# --- (g) joint mates: male smaller than female; adjacent union watertight ---

def test_joint_male_smaller_than_female_and_union_valid(gridfinity, tmp_path):
    import bingrid.geometry as geo

    cfg = CanDispenserConfig(can_dia=66.0, can_length=115.0,
                             total_length_mm=406.4)
    conn = cfg.joint.connector
    seam_z = (cfg.bottom_z + cfg.outer_height - cfg.top_rail
              - cfg.lane_bore / 2.0)
    # The male rail is undersized vs the female socket by the slide-fit
    # clearance (dovetail_profile shrinks only the male). Compare the raw rail
    # prisms at a common seam face so only that shrink differs: the male rail's
    # seam-span (Y) is strictly narrower than the female socket's by ~ the
    # clearance, so the rail slides into the socket.
    male = geo.SegmentJointFeature._rail_prism(conn, True, 0.0, seam_z)
    female = geo.SegmentJointFeature._rail_prism(conn, False, 0.0, seam_z)
    mb = male.val().BoundingBox()
    fb = female.val().BoundingBox()
    assert mb.ylen < fb.ylen
    assert (fb.ylen - mb.ylen) == pytest.approx(cfg.clearance, abs=0.2)

    # Two adjacent X-segments union into one valid, watertight solid at the
    # seam: translate the back segment by (+seg_length, 0, floor_base_z) so its
    # front face meets the front segment's back face.
    segs = _segments(cfg)
    builder = gridfinity.CanDispenser(cfg)
    front = builder.build_segment(segs[0])
    back = builder.build_segment(segs[1])
    combined = front.union(
        back.translate((cfg.seg_length, 0.0, segs[1].floor_base_z))
    )
    assert combined.val().isValid()
    exporter = gridfinity.ModelExporter(tmp_path)
    cp = exporter.export(combined, cfg, name="joined")
    assert _inspector(cp[0]).is_watertight


def test_clip_mode_separate_solid_and_flat_seams(gridfinity, tmp_path):
    cfg = CanDispenserConfig(can_dia=66.0, can_length=115.0,
                             total_length_mm=406.4, stack=False,
                             joint=CanJointConfig(style="clip"))
    builder = gridfinity.CanDispenser(cfg)
    segs = _segments(cfg)
    assert len(segs) == 2
    # Clip mode: the integrated joint self-skips, so the front segment's +X
    # seam face is flat -- no male rail past x=seg_length.
    exporter = gridfinity.ModelExporter(tmp_path)
    front = builder.build_segment(segs[0])
    p = exporter.export(front, cfg, name="clip_front")
    assert front.val().isValid()
    insp = _inspector(p[0], normalize=False)
    conn = cfg.joint.connector
    beyond = insp.slice_at(segs[0].length + conn.depth / 2.0, "x")
    # No solid beyond the shell back face (flat seam, no rail).
    assert beyond is None or beyond.solid_area == pytest.approx(0.0, abs=1e-6)
    # The standalone bridge clip is its own valid, watertight solid.
    clip = builder.build_clip()
    assert clip.val().isValid()
    cp = exporter.export(clip, cfg, name="clip_strap")
    assert _inspector(cp[0]).is_watertight


# --- (i) CLI split counts (inch parsing end-to-end) -------------------------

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


# --- (j) stack + gridfinity base flags --------------------------------------

def test_no_stack_omits_lip_footprint_unchanged(gridfinity, tmp_path):
    exporter = gridfinity.ModelExporter(tmp_path)
    base_kw = dict(can_dia=66.0, can_length=115.0, count=4, side_pattern="solid")

    cfg_stack = CanDispenserConfig(stack=True, **base_kw)
    first_stack = _segments(cfg_stack)[0]
    m_stack = _build_seg(gridfinity, cfg_stack, first_stack)
    p_stack = exporter.export(m_stack, cfg_stack, name="stack_first")

    cfg_ns = CanDispenserConfig(stack=False, **base_kw)
    first_ns = _segments(cfg_ns)[0]
    m_ns = _build_seg(gridfinity, cfg_ns, first_ns)
    p_ns = exporter.export(m_ns, cfg_ns, name="nostack_first")

    insp_stack = _inspector(p_stack[0], normalize=False)
    insp_ns = _inspector(p_ns[0], normalize=False)
    # X/Y footprint (plan extents) is unchanged by the stack lip; only the top
    # Z registration lip differs, so the stacked build is at least as tall.
    assert insp_ns.extents[0] == pytest.approx(insp_stack.extents[0], abs=0.5)
    assert insp_ns.extents[1] == pytest.approx(insp_stack.extents[1], abs=0.5)
    assert insp_stack.extents[2] >= insp_ns.extents[2] - 0.5


def test_gridfinity_base_adds_foot_below_zero(gridfinity, tmp_path):
    from bingrid.meshtools.inspector import MeshInspector

    exporter = gridfinity.ModelExporter(tmp_path)
    base_kw = dict(can_dia=66.0, can_length=115.0, count=4, side_pattern="solid")

    # Default: plain sloped floor -- no Gridfinity foot/pad. The bottom bound
    # sits at the sloped-floor underfill datum (~ -1 mm), NOT further below.
    cfg_def = CanDispenserConfig(**base_kw)
    first_def = _segments(cfg_def)[0]
    m_def = _build_seg(gridfinity, cfg_def, first_def)
    p_def = exporter.export(m_def, cfg_def, name="plain_first")
    bottom_def = MeshInspector.load(p_def[0], normalize=False).bounds[0][2]
    assert bottom_def == pytest.approx(-UNDERFILL, abs=0.5)

    # --gridfinity-base unions a flat pad + mirrored Gridfinity foot BELOW the
    # plain floor datum, so the bottom bound goes strictly further negative
    # while the solid stays valid.
    cfg_gf = CanDispenserConfig(gridfinity_base=True, **base_kw)
    first_gf = _segments(cfg_gf)[0]
    assert first_gf.is_front
    m_gf = _build_seg(gridfinity, cfg_gf, first_gf)
    assert m_gf.val().isValid()
    p_gf = exporter.export(m_gf, cfg_gf, name="gf_first")
    insp_gf = MeshInspector.load(p_gf[0], normalize=False)
    assert insp_gf.bounds[0][2] < bottom_def - 1e-3


# --- (k) preset + custom both build valid segments with expected bbox -------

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
        assert ez == pytest.approx(cfg.outer_height + UNDERFILL, abs=1.0)
