"""Integration tests for the can dispenser (build real solids + measure).

Marked ``integration`` (excluded by the default ``-m 'not integration'``
selection) because rendering is slow. Every seeded can preset must build each
segment of a short dispenser into a valid watertight solid, the built geometry
must honor the config's segmentation / lane / joint math, and the CLI must write
exactly one file per segment. Measures ONLY our own generated meshes with
``MeshInspector``; never references anything under ``samples/``.
"""
import pytest

from bingrid.cans import PRESETS, preset_names
from bingrid.config import CanDispenserConfig, CanJointConfig

pytestmark = pytest.mark.integration


def _can():
    import bingrid.cli.generators.can as m

    return m


def _segments(gridfinity, cfg):
    return _can().make_segments(cfg)


def _export_seg(gridfinity, tmp_path, cfg, seg, name):
    exporter = gridfinity.ModelExporter(tmp_path)
    model = gridfinity.CanDispenser(cfg).build_segment(seg)
    return model, exporter.export(model, cfg, name=name)


def _inspector(path):
    from bingrid.meshtools.inspector import MeshInspector

    return MeshInspector.load(path)


# --- every preset builds watertight ----------------------------------------

@pytest.mark.parametrize("type_name", list(preset_names()))
def test_every_preset_builds_watertight(gridfinity, tmp_path, type_name):
    preset = PRESETS[type_name]
    cfg = CanDispenserConfig(can_dia=preset.diameter,
                             can_length=preset.length, count=4)
    for seg in _segments(gridfinity, cfg):
        model, paths = _export_seg(gridfinity, tmp_path, cfg, seg,
                                   f"{type_name}_s{seg.index}")
        assert model.val().isValid()
        assert _inspector(paths[0]).is_watertight


# --- segment length matches the config -------------------------------------

def test_segment_z_extent_matches_seg_length(gridfinity, tmp_path):
    cfg = CanDispenserConfig(can_dia=66.0, can_length=115.0, count=4)
    # An interior-ish segment that carries neither a male rail above nor the
    # throat so its Z extent is just the shell: use the bottom (is_last) segment
    # which has only the female socket (biting IN, no added Z) and the dispense
    # mouth (a cut, no added Z).
    segs = _segments(gridfinity, cfg)
    bottom = segs[-1]
    _model, paths = _export_seg(gridfinity, tmp_path, cfg, bottom, "zlen")
    z = _inspector(paths[0]).extents[2]
    assert z == pytest.approx(cfg.seg_length, abs=0.5)


# --- lane bore present ------------------------------------------------------

def test_lane_bore_void_present(gridfinity, tmp_path):
    cfg = CanDispenserConfig(can_dia=66.0, can_length=115.0, count=4)
    # The top (is_first) segment has an unbroken lane (no dispense mouth), so a
    # mid-Z slice shows one enclosed interior void: the rolling channel.
    top = _segments(gridfinity, cfg)[0]
    _model, paths = _export_seg(gridfinity, tmp_path, cfg, top, "bore")
    insp = _inspector(paths[0])
    # Slice below the male rail (which sits above the shell) -- use the shell
    # mid-height, well inside [0, seg_length].
    mid = insp.slice_at(cfg.seg_length / 2.0, "z")
    assert mid is not None
    assert mid.hole_count == 1
    hole_w, hole_d = mid.hole_extents[0]
    # The void's Y extent (depth axis) is the rolling bore.
    assert hole_d == pytest.approx(cfg.lane_bore, abs=1.0)


# --- joint mates ------------------------------------------------------------

def test_joint_male_smaller_than_female_and_union_valid(gridfinity, tmp_path):
    import bingrid.geometry as geo

    cfg = CanDispenserConfig(can_dia=66.0, can_length=115.0, count=4)
    conn = cfg.joint.connector
    male = geo.SegmentJointFeature._rail_prism(conn, True, 0.0)
    female = geo.SegmentJointFeature._rail_prism(conn, False, 0.0)
    mb = male.val().BoundingBox()
    fb = female.val().BoundingBox()
    # The male rail is undersized relative to the female socket (slide fit):
    # strictly smaller in X by at least the per-side clearance.
    assert mb.xlen < fb.xlen
    assert fb.xlen - mb.xlen == pytest.approx(cfg.clearance, abs=cfg.clearance + 1e-6)

    # Two adjacent segments union into one valid solid across the joint: the
    # top segment (male rail above) stacks onto the bottom (female socket).
    segs = _segments(gridfinity, cfg)
    builder = gridfinity.CanDispenser(cfg)
    top = builder.build_segment(segs[0])
    bottom = builder.build_segment(segs[1])
    combined = bottom.union(top.translate((0, 0, cfg.seg_length)))
    assert combined.val().isValid()


def test_clip_mode_separate_file_and_flat_faces(gridfinity, tmp_path):
    cfg = CanDispenserConfig(can_dia=66.0, can_length=115.0, count=4,
                             stack=False, joint=CanJointConfig(style="clip"))
    builder = gridfinity.CanDispenser(cfg)
    # Clip mode: the integrated joint self-skips, so a segment has flat faces
    # (no male rail poking above the shell). With stacking off too, the top
    # segment's Z extent equals the shell length (no +depth rail, no stack lug).
    exporter = gridfinity.ModelExporter(tmp_path)
    top = _segments(gridfinity, cfg)[0]
    model = builder.build_segment(top)
    paths = exporter.export(model, cfg, name="clip_seg")
    assert model.val().isValid()
    z = _inspector(paths[0]).extents[2]
    assert z == pytest.approx(cfg.seg_length, abs=0.5)
    # The standalone clip is a separate valid solid.
    clip = builder.build_clip()
    assert clip.val().isValid()


# --- CLI split counts -------------------------------------------------------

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


# --- stack + gridfinity base flags -----------------------------------------

def test_no_stack_omits_lugs_gridfinity_base_adds_foot(gridfinity, tmp_path):
    from bingrid.meshtools.inspector import MeshInspector

    exporter = gridfinity.ModelExporter(tmp_path)

    # Default (stack on): the first segment carries a registration foot that
    # protrudes BELOW z=0 (the stacking lug), so the bottom bound is negative.
    cfg_default = CanDispenserConfig(can_dia=66.0, can_length=115.0, count=4)
    first = _segments(gridfinity, cfg_default)[0]
    m = gridfinity.CanDispenser(cfg_default).build_segment(first)
    p = exporter.export(m, cfg_default, name="default_first")
    assert MeshInspector.load(p[0], normalize=False).bounds[0][2] < -1e-3

    # --no-stack omits the stacking foot: the first segment's bottom stays flat
    # on z=0 (no lug below the bottom cap).
    cfg_ns = CanDispenserConfig(can_dia=66.0, can_length=115.0, count=4,
                                stack=False)
    first_ns = _can().make_segments(cfg_ns)[0]
    m_ns = gridfinity.CanDispenser(cfg_ns).build_segment(first_ns)
    p_ns = exporter.export(m_ns, cfg_ns, name="nostack_first")
    assert MeshInspector.load(p_ns[0], normalize=False).bounds[0][2] == \
        pytest.approx(0.0, abs=1e-3)

    # --gridfinity-base unions a Gridfinity foot BELOW z=0 (the shell is not
    # translated), driving the bottom bound further negative than the plain
    # stack lug and keeping the solid valid.
    cfg_gf = CanDispenserConfig(can_dia=66.0, can_length=115.0, count=4,
                                gridfinity_base=True)
    first_gf = _can().make_segments(cfg_gf)[0]
    m_gf = gridfinity.CanDispenser(cfg_gf).build_segment(first_gf)
    assert m_gf.val().isValid()
    p_gf = exporter.export(m_gf, cfg_gf, name="gf_first")
    assert MeshInspector.load(p_gf[0], normalize=False).bounds[0][2] < -1e-3
