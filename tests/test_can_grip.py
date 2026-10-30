"""Fast tests for the can-grip additions: top dovetail pads, finger windows,
the single-piece wedge lip, pattern keepouts and the on-end print pose.

Pure config / CLI string tests plus one tiny CadQuery box for the exporter
pose transform (no dispenser solids). Measures only our own configs/output.
"""
import dataclasses
import math
from pathlib import Path

import pytest

from bingrid.config import (
    FINGER_FRACTION,
    MIN_PRINT_WALL,
    MIN_TOP_TAB,
    TOP_PAD_THICKNESS,
    CanDispenserConfig,
    CanJointConfig,
    ConnectorConfig,
    _hexagon,
    _polygon_gap,
    _stadium,
    can_print_pose,
    channel_top_z,
    finger_floor_margin,
    finger_window,
    finger_window_polygon,
    floor_top_z,
    hex_cell_centers,
    pad_polygons,
    pattern_keepouts,
    side_pattern_cell_count,
    side_pattern_cells,
    side_pattern_field,
    signed_area,
    slot_cell_spans,
    wedge_polygon,
)

SODA = dict(can_dia=66.0, can_length=115.0)
CHUNKY = dict(can_dia=78.0, can_length=126.0)
L16 = 406.4
L22 = 558.8
F_MSG = "finger cutout does not fit this can/shelf; use --no-finger-cutout"


def _can():
    import bingrid.cli.generators.can as m

    return m


def _parse(app_mod, argv):
    import bingrid.cli.generators  # noqa: F401  ensure registration

    return app_mod._build_top_parser().parse_args(["can", *argv])


def _cfg(app_mod, *argv):
    return _can().build_config(_parse(app_mod, list(argv)))


# --- top dovetail pad: thickness, tab, lane-envelope extra -----------------

def test_top_pad_full_size():
    d = CanDispenserConfig(**SODA, total_length_mm=L16)
    assert d.top_pad == pytest.approx(TOP_PAD_THICKNESS)
    assert d.top_tab_height == pytest.approx(TOP_PAD_THICKNESS - d.clearance)


@pytest.mark.parametrize("dims", [SODA, CHUNKY])
@pytest.mark.parametrize("length", [L16, L22])
def test_top_pad_extra_zero_at_full_size(dims, length):
    d = CanDispenserConfig(**dims, total_length_mm=length)
    assert d.segment_count > 1
    assert d.top_pad_extra == 0.0
    assert d.shelf_height == pytest.approx(
        d.outer_height + (d.segment_count - 1) * d.slope_rise_x
    )


@pytest.mark.parametrize(
    "argv,extra",
    [(("--type", "chunky", "--total-length", "16in"), 0.724),
     (("--type", "soda", "--total-length", "16in"), 0.724),
     (("--type", "soda", "--total-length", "22in"), 0.872)],
)
def test_top_pad_extra_raises_quarter_scale_shelf(app_mod, argv, extra):
    cfg = _cfg(app_mod, *argv, "--scale", "0.25")
    tan = math.tan(math.radians(cfg.slope_deg))
    assert cfg.top_pad_extra == pytest.approx(extra, abs=1e-3)
    assert cfg.top_pad_extra == pytest.approx(
        cfg.top_pad + cfg.joint.cap * tan - cfg.slope_rise_x
    )
    assert cfg.shelf_height == pytest.approx(
        cfg.outer_height + (cfg.segment_count - 1) * cfg.slope_rise_x + extra,
        abs=1e-3,
    )


def test_top_pad_extra_single_piece_zero(app_mod):
    cfg = _cfg(app_mod, "--total-length", "200", "--scale", "0.25")
    assert cfg.segment_count == 1
    assert cfg.top_pad_extra == 0.0
    assert cfg.shelf_height == pytest.approx(cfg.outer_height)


@pytest.mark.parametrize("length,scale", [(L16, "1"), (L22, "1"),
                                          (L16, "0.25"), (L22, "0.25")])
def test_pad_never_enters_lane_envelope(app_mod, length, scale):
    # Clearance under the pad (bottom flat + 45 deg ramp) >= lane_bore on
    # every piece, sampled along X. Pure config arithmetic of the pad
    # polygon vs the sloped floor.
    cfg = _cfg(app_mod, "--total-length", f"{length}", "--scale", scale)
    for i in range(cfg.segment_count):
        for pad in pad_polygons(cfg, i):
            if pad is None:
                continue
            xs = [p[0] for p in pad]
            for k in range(201):
                x = min(xs) + (max(xs) - min(xs)) * k / 200
                if not 0 <= x <= cfg.seg_length:
                    continue
                low = _pad_bottom_at(pad, x)
                if low is None:
                    continue
                floor = floor_top_z(cfg, i * cfg.slope_rise_x, x)
                assert low - floor >= cfg.lane_bore - 1e-6, (i, x)


def _pad_bottom_at(pad, x):
    """Lowest z of the pad polygon's boundary at ``x`` (None if outside)."""
    zs = []
    n = len(pad)
    for j in range(n):
        (x0, z0), (x1, z1) = pad[j], pad[(j + 1) % n]
        if min(x0, x1) - 1e-9 <= x <= max(x0, x1) + 1e-9 and x0 != x1:
            zs.append(z0 + (z1 - z0) * (x - x0) / (x1 - x0))
    return min(zs) if zs else None


@pytest.mark.parametrize("scale", ["1", "0.25"])
def test_pad_polygons_exact_45_and_ccw(app_mod, scale):
    cfg = _cfg(app_mod, "--type", "chunky", "--total-length", "22in",
               "--scale", scale)
    assert cfg.segment_count == 3
    male, female = pad_polygons(cfg, 1)  # interior piece carries both
    ct = channel_top_z(cfg)
    cap, pad = cfg.joint.cap, cfg.top_pad
    for poly in (male, female):
        assert signed_area(poly) > 0
        slants = [
            (poly[j], poly[(j + 1) % 4]) for j in range(4)
            if poly[j][0] != poly[(j + 1) % 4][0]
            and poly[j][1] != poly[(j + 1) % 4][1]
        ]
        assert len(slants) == 1
        (ax, az), (bx, bz) = slants[0]
        assert abs(abs(bx - ax) - abs(bz - az)) < 1e-9
        # Visible roof junction (pad bottom + exposed ramp) is cap + top_pad.
        t = (ct - az) / (bz - az)
        x_roof = ax + t * (bx - ax)
        seam_x = cfg.seg_length if poly is male else 0.0
        assert abs(seam_x - x_roof) == pytest.approx(cap + pad)
        assert min(p[1] for p in poly) == pytest.approx(ct - pad)
    assert pad_polygons(cfg, 0)[1] is None
    assert pad_polygons(cfg, 2)[0] is None


def test_pad_polygons_none_on_single_piece():
    d = CanDispenserConfig(**SODA, total_length_mm=200.0)
    assert pad_polygons(d, 0) == (None, None)


def test_floor_tab_top_per_seam():
    d = CanDispenserConfig(**SODA, total_length_mm=L22)
    assert d.segment_count == 3
    for seam in (0, 1):
        assert d.floor_tab_top(seam) == pytest.approx(
            floor_top_z(d, seam * d.slope_rise_x, d.seg_length) - d.clearance
        )
    assert d.floor_tab_top(1) - d.floor_tab_top(0) == pytest.approx(
        d.slope_rise_x)


def test_detent_datum_unchanged_on_seam_two():
    from bingrid.geometry import SegmentJointFeature as J

    d = CanDispenserConfig(**SODA, total_length_mm=L22)
    seam_floor = floor_top_z(d, 1 * d.slope_rise_x, d.seg_length)
    h_old = seam_floor - d.bottom_z - d.wall - d.clearance
    assert J.tab_height(d, seam_floor) == pytest.approx(h_old)
    assert J.detent_z(d, seam_floor) == pytest.approx(d.bottom_z + h_old / 2)
    # The flush prism is taller than the detent datum by wall.
    assert J._male_prism_height(d, seam_floor) - h_old == pytest.approx(d.wall)


# --- top dovetail guards (T1-T3) -------------------------------------------

def test_t1_pad_too_thin_direct_construction(app_mod):
    cfg = _cfg(app_mod, "--total-length", "16in", "--scale", "0.25")
    with pytest.raises(ValueError,
                       match="^top dovetail pad too thin for the joint$"):
        dataclasses.replace(cfg, top_pad_mm=1.0)


def test_t2_joint_does_not_fit_lane_width():
    with pytest.raises(
        ValueError, match="^top dovetail joint does not fit the lane width$"
    ):
        CanDispenserConfig(can_dia=66.0, can_length=15.0, total_length_mm=L16)


def test_t3_too_shallow_for_clearance_direct_construction():
    joint = CanJointConfig(connector=ConnectorConfig(
        enabled=True, width=14.0, depth=1.2, flare=2.0, clearance=0.6))
    with pytest.raises(
        ValueError, match="^top dovetail too shallow for the fit clearance$"
    ):
        CanDispenserConfig(**SODA, total_length_mm=L16, fit="loose",
                           joint=joint)


def test_top_guards_skip_single_piece():
    joint = CanJointConfig(connector=ConnectorConfig(
        enabled=True, width=14.0, depth=1.2, flare=2.0, clearance=0.6))
    d = CanDispenserConfig(**SODA, total_length_mm=200.0, fit="loose",
                           joint=joint)
    assert d.segment_count == 1


# --- finger window -----------------------------------------------------------

@pytest.mark.parametrize(
    "dims,xr,zr",
    [(CHUNKY, (13.82, 68.98), (25.75, 64.75)),
     (SODA, (12.07, 58.73), (22.54, 55.54))],
)
def test_finger_window_numbers(dims, xr, zr):
    d = CanDispenserConfig(**dims, total_length_mm=L16)
    xc, zc, r = finger_window(d)
    assert r == pytest.approx(FINGER_FRACTION * d.can_dia)
    assert xc == pytest.approx(d.front_lip_base_x + d.lane_bore / 2)
    assert zc == pytest.approx(floor_top_z(d, 0.0, xc) + d.lane_bore / 2)
    poly = finger_window_polygon(d)
    xs, zs = [p[0] for p in poly], [p[1] for p in poly]
    assert (min(xs), max(xs)) == pytest.approx(xr, abs=0.01)
    assert (min(zs), max(zs)) == pytest.approx(zr, abs=0.01)


def test_finger_window_quarter_chunky(app_mod):
    cfg = _cfg(app_mod, "--type", "chunky", "--total-length", "16in",
               "--scale", "1/4")
    poly = finger_window_polygon(cfg)
    xs, zs = [p[0] for p in poly], [p[1] for p in poly]
    assert (min(xs), max(xs)) == pytest.approx((4.06, 17.84), abs=0.01)
    assert (min(zs), max(zs)) == pytest.approx((7.66, 17.41), abs=0.01)


def test_finger_window_self_supporting_both_ends():
    # Print-up is model +X (front piece) or -X (single piece): every
    # boundary edge must be at most 45 deg from that axis, i.e. |dx| >= |dz|.
    d = CanDispenserConfig(**CHUNKY, total_length_mm=L16)
    poly = finger_window_polygon(d)
    assert signed_area(poly) > 0
    n = len(poly)
    for j in range(n):
        (x0, z0), (x1, z1) = poly[j], poly[(j + 1) % n]
        assert abs(x1 - x0) >= abs(z1 - z0) - 1e-9, (poly[j], poly[(j + 1) % n])
    # Two 90 deg apexes on the X axis (a pointed end both ways).
    xc, zc, r = finger_window(d)
    assert (xc + math.sqrt(2) * r, zc) in poly
    assert (xc - math.sqrt(2) * r, zc) in poly
    # Area = (pi/2 + 2) r^2.
    assert signed_area(poly) == pytest.approx((math.pi / 2 + 2) * r * r,
                                              rel=2e-3)


@pytest.mark.parametrize("dims", [SODA, CHUNKY])
@pytest.mark.parametrize("length", [200.0, L16, L22])
def test_finger_floor_margin_positive_for_presets(dims, length):
    d = CanDispenserConfig(**dims, total_length_mm=length)
    assert finger_floor_margin(d, finger_window_polygon(d)) > 0


def test_finger_floor_margin_negative_for_lemon_on_floor():
    # The floor guard is defensive (the front-apex guard always binds first);
    # its predicate is still exercised with a synthetic window on the floor.
    d = CanDispenserConfig(**SODA, total_length_mm=L16)
    poly = finger_window_polygon(d)
    zmin = min(z for _x, z in poly)
    drop = zmin - floor_top_z(d, 0.0, 30.0)
    sunk = [(x, z - drop) for x, z in poly]
    assert finger_floor_margin(d, sunk) < 0


def test_finger_guard_tiny_custom_can_exits_2(app_mod, tmp_path, capsys):
    rc = app_mod.main(["can", "--type", "custom", "--can-dia", "8",
                       "--can-length", "60", "--total-length", "200",
                       "--no-input", "--output-dir", str(tmp_path)])
    assert rc == 2
    assert f"error: {F_MSG}" in capsys.readouterr().out
    # ... and --no-finger-cutout is the way out.
    cfg = _cfg(app_mod, "--type", "custom", "--can-dia", "8", "--can-length",
               "60", "--total-length", "200", "--no-finger-cutout")
    assert cfg.finger_cutout is False


@pytest.mark.parametrize("dims", [SODA, CHUNKY])
def test_finger_window_clear_of_male_pad(dims):
    d = CanDispenserConfig(**dims, total_length_mm=L16)
    male, _ = pad_polygons(d, 0)
    assert _polygon_gap(finger_window_polygon(d), male) >= d.pattern_wall


# --- wedge lip ---------------------------------------------------------------

def test_wedge_polygon_ccw_and_45():
    d = CanDispenserConfig(**SODA, total_length_mm=200.0)
    w = wedge_polygon(d)
    assert signed_area(w) > 0
    (_, _), (bx, bz), (cx, cz), _ = w
    assert abs(bx - cx) == pytest.approx(abs(bz - cz))
    assert cz == pytest.approx(floor_top_z(d, 0, 0) + d.front_lip_z)
    assert cx == pytest.approx(d.front_lip_base_x)


# --- pattern keepouts --------------------------------------------------------

@pytest.mark.parametrize(
    "kw",
    [dict(**SODA, total_length_mm=200.0),
     dict(**CHUNKY, total_length_mm=200.0),
     dict(**SODA, total_length_mm=L22),
     dict(**CHUNKY, total_length_mm=L16)],
)
@pytest.mark.parametrize("pattern", ["hex", "slots"])
def test_keepouts_ccw_and_cells_keep_border(kw, pattern):
    d = CanDispenserConfig(**kw, side_pattern=pattern)
    off = dataclasses.replace(d, finger_cutout=False)
    for i in range(d.segment_count):
        keep = pattern_keepouts(d, i)
        assert keep, i
        for k in keep:
            assert signed_area(k) > 0
        cells = side_pattern_cells(d, i)
        for c in cells:
            poly = (_stadium(c[0], c[1], c[2], d.pattern_cell)
                    if pattern == "slots" else _hexagon(c[0], c[1],
                                                        d.pattern_cell))
            for k in keep:
                assert _polygon_gap(poly, k) >= d.pattern_wall
        # Filtering only ever removes cells (a hex lattice may already clear
        # a pad), and the finger window takes cells on the front piece.
        x0, x1, z1, fa = side_pattern_field(d, d.seg_length,
                                            i * d.slope_rise_x)
        raw = (slot_cell_spans if pattern == "slots" else hex_cell_centers)(
            x0, x1, fa, z1, d.pattern_cell, d.pattern_web)
        assert len(cells) <= len(raw)
        assert set(map(tuple, cells)) <= set(map(tuple, raw))
        if i == 0:
            assert len(cells) < len(raw)
            assert side_pattern_cell_count(d, 0) < side_pattern_cell_count(
                off, 0)


def test_single_piece_slots_spare_the_wedge():
    # Reviewer case: soda 200 slots had 2 slots crossing the wedge lip.
    d = CanDispenserConfig(**SODA, total_length_mm=200.0, side_pattern="slots",
                           finger_cutout=False)
    w = wedge_polygon(d)
    for x, z0, h in side_pattern_cells(d, 0):
        assert _polygon_gap(_stadium(x, z0, h, d.pattern_cell), w) >= \
            d.pattern_wall


# --- print orientation / pose ------------------------------------------------

def test_print_orientation_validation():
    with pytest.raises(ValueError,
                       match="print_orientation must be 'on-end' or 'flat'"):
        CanDispenserConfig(**SODA, total_length_mm=L16,
                           print_orientation="sideways")


def test_print_pose_matrix():
    d = CanDispenserConfig(**SODA, total_length_mm=L22)
    conn = d.joint.connector
    xm = d.seg_length + conn.depth + d.joint.detent_depth
    zm = d.shelf_height + d.stack_lip
    poses = [can_print_pose(d, i) for i in range(3)]
    assert [p.up for p in poses] == ["+X", "+X", "-X"]
    assert [p.label for p in poses] == [
        "stands on its open front end, dovetail tabs up",
        "stands on its female seam end, dovetail tabs up",
        "stands on its back wall",
    ]
    assert [p.model_xmax for p in poses] == pytest.approx(
        [xm, xm, d.seg_length])
    assert all(p.model_zmax == pytest.approx(zm) for p in poses)
    assert not any(p.forced_flat for p in poses)

    single = CanDispenserConfig(**SODA, total_length_mm=200.0)
    p = can_print_pose(single, 0)
    assert (p.up, p.label, p.model_xmax) == ("-X", "stands on its back wall",
                                             pytest.approx(200.0))

    flat = dataclasses.replace(d, print_orientation="flat")
    assert {can_print_pose(flat, i).up for i in range(3)} == {"+Z"}
    assert can_print_pose(flat, 0).label == "floor down"

    gf = dataclasses.replace(d, gridfinity_base=True)
    p0 = can_print_pose(gf, 0)
    assert p0.up == "+Z" and p0.forced_flat
    assert p0.label.startswith("floor down on its Gridfinity foot (forced flat")
    assert [can_print_pose(gf, i).up for i in (1, 2)] == ["+X", "-X"]


def test_exporter_print_orient_box_bounds(gridfinity):
    import cadquery as cq

    from bingrid.config import CanPrintPose

    xmax, w, zmax = 30.0, 10.0, 8.0
    box = cq.Workplane("XY").box(xmax, w, zmax, centered=(False, True, False))
    e = gridfinity.ModelExporter("/tmp")
    for up in ("+X", "-X"):
        bb = e.can_print_orient(box, CanPrintPose(up, "", xmax, zmax)).val() \
            .BoundingBox()
        assert (bb.xmin, bb.xmax) == pytest.approx((-zmax / 2, zmax / 2))
        assert (bb.ymin, bb.ymax) == pytest.approx((-w / 2, w / 2))
        assert (bb.zmin, bb.zmax) == pytest.approx((0.0, xmax))
    # +X up puts the x = 0 face on the bed; -X up the x = xmax face.
    marker = cq.Workplane("XY").box(1, 1, 1).translate((0.5, 0, 4))
    m = e.can_print_orient(marker, CanPrintPose("+X", "", xmax, zmax)).val()
    assert m.BoundingBox().zmin == pytest.approx(0.0)
    m = e.can_print_orient(marker, CanPrintPose("-X", "", xmax, zmax)).val()
    assert m.BoundingBox().zmax == pytest.approx(xmax)
    assert e.can_print_orient(box, CanPrintPose("+Z", "", xmax, zmax)) is box


# --- CLI: flags, names, summary ----------------------------------------------

def test_new_flags_schema():
    spec = _can().SPEC
    opts = {o.dest: o for o in spec.options}
    fc = opts["finger_cutout"]
    assert fc.flag == "--no-finger-cutout"
    assert fc.bool_style.name == "NEGATIVE_OFF"
    assert fc.default is True
    po = opts["print_orientation"]
    assert po.flag == "--print-orientation"
    assert po.type.name == "CHOICE"
    assert po.default == "on-end"
    assert po.choices == ("on-end", "flat")


def test_flags_reach_config(app_mod):
    cfg = _cfg(app_mod, "--total-length", "16in")
    assert cfg.finger_cutout is True and cfg.print_orientation == "on-end"
    cfg = _cfg(app_mod, "--total-length", "16in", "--no-finger-cutout",
               "--print-orientation", "flat", "--scale", "0.25")
    assert cfg.finger_cutout is False and cfg.print_orientation == "flat"


def test_name_tags(app_mod, gridfinity):
    e = gridfinity.ModelExporter("/tmp")
    assert e.can_default_name(_cfg(app_mod, "--total-length", "16in")) == \
        "can_soda_406mm"
    cfg = _cfg(app_mod, "--total-length", "16in", "--no-stack",
               "--no-finger-cutout", "--gridfinity-base",
               "--print-orientation", "flat")
    assert e.can_default_name(cfg) == "can_soda_406mm_nostack_nofinger_gf_flat"
    cfg = _cfg(app_mod, "--type", "chunky", "--total-length", "16in",
               "--scale", "1/4", "--print-orientation", "flat")
    assert e.can_default_name(cfg) == "can_chunky_406mm_scale0.25_flat"


def _summary(app_mod, *argv, paths=()):
    cfg = _cfg(app_mod, *argv)
    return _can().summary(cfg, list(paths)).splitlines()


def test_summary_on_end_split(app_mod):
    lines = _summary(app_mod, "--type", "chunky", "--total-length", "16in",
                     paths=[Path("a.stl")])
    assert "joint: dovetail (snap-detent) + top dovetail" in lines[3]
    assert lines[4:] == [
        "  finger cutouts: on (front piece, both side walls, 39 x 55.2 mm "
        "window)",
        "  top dovetail: 6 mm pad under the roof at each seam (no detent)",
        "  print orientation: on-end (rotated at export; built in use frame)",
        "    seg1of2: stands on its open front end, dovetail tabs up (print "
        "bbox 101.4 x 130.8 x 209.2 mm)",
        "    seg2of2: stands on its back wall (print bbox 101.4 x 130.8 x "
        "203.2 mm)",
        "  wrote a.stl",
    ]


def test_summary_single_and_interior(app_mod):
    lines = _summary(app_mod, "--total-length", "200")
    assert "    seg1of1: stands on its back wall (print bbox 82.2 x 119.8 x "\
        "200.0 mm)" in lines
    assert not any("top dovetail:" in ln for ln in lines)
    assert not any("note:" in ln for ln in lines)
    lines = _summary(app_mod, "--total-length", "22in")
    assert any(ln.startswith("    seg2of3: stands on its female seam end, "
                             "dovetail tabs up") for ln in lines)


def test_summary_flat_and_off(app_mod):
    lines = _summary(app_mod, "--total-length", "16in", "--no-finger-cutout",
                     "--print-orientation", "flat")
    assert "  finger cutouts: off" in lines
    assert "  print orientation: flat (floor down, as used)" in lines
    assert "    seg1of2: floor down (print bbox 209.2 x 119.8 x 89.4 mm)" in \
        lines
    assert "  note: flat prints need support under the top tab and the roof" \
        in lines


def test_summary_gridfinity_forced_flat(app_mod):
    lines = _summary(app_mod, "--total-length", "16in", "--gridfinity-base")
    assert ("    seg1of2: floor down on its Gridfinity foot (forced flat: the "
            "foot must sit on the bed)") in lines
    assert any(ln.startswith("    seg2of2: stands on its back wall")
               for ln in lines)
    assert ("  note: flat prints need support under the top tab, the roof "
            "and the finger-window crown") in lines


def test_summary_slots_note(app_mod):
    lines = _summary(app_mod, "--total-length", "16in", "--side-pattern",
                     "slots")
    notes = [ln for ln in lines if ln.startswith("  note: slots print as ~")]
    assert len(notes) == 1
    assert notes[0].endswith("mm bridges on end; hex (default) prints cleaner")


def test_scaled_summary_grip_lines_before_wrote(app_mod):
    lines = _summary(app_mod, "--type", "chunky", "--total-length", "16in",
                     "--scale", "1/4", paths=[Path("a.stl")])
    i = lines.index("  clearances kept full-size: 0.40 mm (fit normal: lane, "
                    "dovetail, stack recess)")
    assert lines[i + 1].startswith("  finger cutouts: on (front piece")
    assert lines[i + 2] == (
        "  top dovetail: 2.4 mm pad under the roof at each seam (no detent), "
        "shelf raised 0.72 mm to keep the lane clear")
    assert lines[i + 3].startswith("  print orientation: on-end")
    assert lines[i + 4] == (
        "    seg1of2: stands on its open front end, dovetail tabs up (print "
        "bbox 28.2 x 33.9 x 53.2 mm)")
    assert lines[i + 5] == (
        "    seg2of2: stands on its back wall (print bbox 28.2 x 33.9 x 50.8 "
        "mm)")
    assert lines[-1] == "  wrote a.stl"
    assert "    top pad 1.5 -> 2.4 mm (MIN_TOP_TAB + clearance)" in lines


def test_min_constants():
    assert MIN_TOP_TAB >= MIN_PRINT_WALL
