"""Fast tests for the can-grip additions: top dovetail pads, finger notches,
the single-piece wedge lip, pattern keepouts and the on-end print pose.

Pure config / CLI string tests plus one tiny CadQuery box for the exporter
pose transform (no dispenser solids). Measures only our own configs/output.
"""
import dataclasses
import math
from pathlib import Path

import pytest

from bingrid.config import (
    FINGER_FRONT_OVERCUT,
    FINGER_MIN_OPEN,
    FINGER_TOP,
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
    finger_notch,
    finger_notch_polygon,
    floor_top_z,
    hex_cell_centers,
    hex_min_gap,
    hex_vertex_axis,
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
    # Pinned to the old 2 deg slope (the 3 deg default rises enough over a
    # 16in seam that no extra is needed), plus the 3 deg 22in case.
    [(("--type", "chunky", "--total-length", "16in", "--slope-deg", "2"),
      0.724),
     (("--type", "soda", "--total-length", "16in", "--slope-deg", "2"), 0.724),
     (("--type", "soda", "--total-length", "22in", "--slope-deg", "2"), 0.872),
     (("--type", "soda", "--total-length", "22in"), 0.106)],
)
def test_top_pad_extra_raises_quarter_scale_shelf(app_mod, argv, extra):
    cfg = _cfg(app_mod, *argv, "--scale", "0.25")
    tan = math.tan(math.radians(cfg.slope_deg))
    assert cfg.top_pad_extra == pytest.approx(extra, abs=1e-3)
    assert cfg.top_pad_extra == pytest.approx(
        cfg.top_pad + cfg.joint.cap * tan - cfg.slope_rise_x
    )
    # Plus any front-opening auto-grow (the 0.20 lip grows the 2 deg 16in
    # chunky miniature by its exact shortfall).
    assert cfg.shelf_height == pytest.approx(
        cfg.outer_height + (cfg.segment_count - 1) * cfg.slope_rise_x + extra
        + cfg.front_opening_extra,
        abs=1e-3,
    )


def test_top_pad_extra_single_piece_zero(app_mod):
    cfg = _cfg(app_mod, "--total-length", "200", "--scale", "0.25")
    assert cfg.segment_count == 1
    assert cfg.top_pad_extra == 0.0
    assert cfg.shelf_height == pytest.approx(
        cfg.outer_height + cfg.front_opening_extra)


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


# --- finger notch (open to the front edge) ----------------------------------

@pytest.mark.parametrize(
    "dims,notch",
    [(CHUNKY, (42.15, 46.76, 16.12, 42.15, 22.0, 74.06)),
     (SODA, (36.15, 40.44, 14.18, 36.15, 19.6, 63.54))],
)
def test_finger_notch_numbers(dims, notch):
    d = CanDispenserConfig(**dims, total_length_mm=L16)
    n = finger_notch(d)
    assert tuple(n) == pytest.approx(notch, abs=0.01)
    f0 = floor_top_z(d, 0.0, 0.0)
    assert n.xc == pytest.approx(d.front_lip_base_x + d.lane_bore / 2)
    assert n.zc == pytest.approx(floor_top_z(d, 0.0, n.xc) + d.lane_bore / 2)
    # Lower edge one border over the lip; upper edge FINGER_TOP*dia over the
    # axis; 45 deg apex whose tip ends at the lead can's centre.
    assert n.z_lo == pytest.approx(f0 + d.front_lip_z + d.pattern_wall)
    assert n.z_hi == pytest.approx(n.zc + FINGER_TOP * d.can_dia)
    assert n.x_apex == pytest.approx(n.xc)
    assert n.x_apex - n.x_full == pytest.approx(n.height / 2)
    # About 2/3 dia tall (the 0.20 lip + border sets the bottom),
    # straddling the lead can's axis.
    assert 0.6 <= n.height / d.can_dia <= 0.75
    assert n.z_lo < n.zc < n.z_hi
    # The full-height opening still lets fingers in.
    assert n.x_full >= FINGER_MIN_OPEN * d.can_dia


def test_finger_notch_quarter_chunky(app_mod):
    cfg = _cfg(app_mod, "--type", "chunky", "--total-length", "16in",
               "--scale", "1/4")
    poly = finger_notch_polygon(cfg)
    xs, zs = [p[0] for p in poly], [p[1] for p in poly]
    assert (min(xs), max(xs)) == pytest.approx(
        (-FINGER_FRONT_OVERCUT, 11.14), abs=0.01)
    assert (min(zs), max(zs)) == pytest.approx((6.70, 19.75), abs=0.01)


@pytest.mark.parametrize("dims", [SODA, CHUNKY])
def test_finger_notch_open_front_and_45_apex(dims):
    # Open to the front edge (starts in front of x = 0), convex CCW
    # pentagon; every closed edge is horizontal (vertical when printed on
    # end) or exactly 45 deg; the back end is ONE 90 deg apex (no flat end,
    # no half circle).
    d = CanDispenserConfig(**dims, total_length_mm=L16)
    n = finger_notch(d)
    poly = finger_notch_polygon(d)
    assert signed_area(poly) > 0
    assert len(poly) == 5
    assert min(x for x, _z in poly) == -FINGER_FRONT_OVERCUT < 0
    assert poly[2] == pytest.approx((n.x_apex, n.z_mid))
    assert max(x for x, _z in poly) == pytest.approx(n.x_apex)
    for j in range(5):
        (x0, z0), (x1, z1) = poly[j], poly[(j + 1) % 5]
        if x0 == x1 == -FINGER_FRONT_OVERCUT:
            continue  # the open front (outside the part)
        dx, dz = abs(x1 - x0), abs(z1 - z0)
        assert dz == 0 or dx == pytest.approx(dz), (poly[j], poly[(j + 1) % 5])
    # Area = rectangle + apex triangle (h^2 / 4).
    h = n.height
    assert signed_area(poly) == pytest.approx(
        (n.x_full + FINGER_FRONT_OVERCUT) * h + h * h / 4)


@pytest.mark.parametrize("dims", [SODA, CHUNKY])
@pytest.mark.parametrize("length", [200.0, L16, L22])
def test_finger_notch_clears_floor_lip_and_roof(dims, length):
    d = CanDispenserConfig(**dims, total_length_mm=length)
    n = finger_notch(d)
    poly = finger_notch_polygon(d)
    b = d.pattern_wall
    assert finger_floor_margin(d, poly) > 0
    lip = (wedge_polygon(d) if d.segment_count == 1 else
           [(0.0, floor_top_z(d, 0, 0)),
            (d.front_lip_base_x, floor_top_z(d, 0, 0)),
            (d.front_lip_base_x, floor_top_z(d, 0, 0) + d.front_lip_z),
            (0.0, floor_top_z(d, 0, 0) + d.front_lip_z)])
    assert _polygon_gap(poly, lip) >= b - 1e-9
    # Top rail stays tied to the side wall above the notch.
    assert channel_top_z(d) - n.z_hi >= max(b, MIN_PRINT_WALL)
    assert n.x_apex <= d.seg_length - b


def test_finger_floor_margin_negative_for_notch_on_floor():
    # The floor guard is defensive (the lower edge sits a border over the
    # lip); its predicate is still exercised with a synthetic sunk notch.
    d = CanDispenserConfig(**SODA, total_length_mm=L16)
    poly = finger_notch_polygon(d)
    zmin = min(z for _x, z in poly)
    drop = zmin - floor_top_z(d, 0.0, 30.0)
    sunk = [(x, z - drop) for x, z in poly]
    assert finger_floor_margin(d, sunk) < 0


@pytest.mark.parametrize("dia", ["8", "12"])
def test_finger_guard_tiny_custom_can_exits_2(app_mod, tmp_path, capsys, dia):
    # A small can: the lip + border leave no notch below the can's axis.
    rc = app_mod.main(["can", "--type", "custom", "--can-dia", dia,
                       "--can-length", "60", "--total-length", "200",
                       "--no-input", "--output-dir", str(tmp_path)])
    assert rc == 2
    assert f"error: {F_MSG}" in capsys.readouterr().out
    # ... and --no-finger-cutout is the way out.
    cfg = _cfg(app_mod, "--type", "custom", "--can-dia", dia, "--can-length",
               "60", "--total-length", "200", "--no-finger-cutout")
    assert cfg.finger_cutout is False


def test_finger_guard_axis_predicate():
    # The trigger: the lower edge (lip + border) is not below the can axis.
    d = CanDispenserConfig(can_dia=12.0, can_length=60.0,
                           total_length_mm=200.0, finger_cutout=False)
    n = finger_notch(d)
    assert n.z_lo > n.zc
    d = CanDispenserConfig(can_dia=16.0, can_length=60.0,
                           total_length_mm=200.0)
    n = finger_notch(d)
    assert n.z_lo < n.zc


def test_finger_notch_fits_a_one_can_shelf():
    # The shortest shelf (one can): the apex at the lead can's centre still
    # keeps a full border to the back end.
    joint = CanJointConfig(connector=ConnectorConfig(
        enabled=True, width=14.0, depth=1.5, flare=0.2, clearance=0.20),
        cap=2.0)
    d = CanDispenserConfig(**SODA, count=1, joint=joint)
    n = finger_notch(d)
    assert n.x_apex == pytest.approx(n.xc)
    assert n.x_apex <= d.seg_length - d.pattern_wall


@pytest.mark.parametrize("argv", [
    ("--type", "chunky", "--total-length", "16in"),
    ("--type", "chunky", "--total-length", "16in", "--scale", "1/4"),
    ("--total-length", "22in"),
    ("--total-length", "200"),
])
def test_finger_notch_default_apex_at_lead_can_centre(app_mod, argv):
    # User feedback: the opening ran ~40% back on a 16in front piece; by
    # default the apex tip now ends at the lead can's centre (< ~20%).
    cfg = _cfg(app_mod, *argv)
    n = finger_notch(cfg)
    assert n.x_apex == pytest.approx(n.xc, abs=0.1)
    assert n.x_apex < 0.22 * cfg.seg_length
    assert n.x_full >= FINGER_MIN_OPEN * cfg.can_dia


def test_finger_depth_moves_the_apex(app_mod):
    auto = finger_notch(_cfg(app_mod, "--type", "chunky", "--total-length",
                             "16in"))
    cfg = _cfg(app_mod, "--type", "chunky", "--total-length", "16in",
               "--finger-depth", "60")
    n = finger_notch(cfg)
    assert cfg.finger_depth == 60.0
    assert n.x_apex == pytest.approx(60.0)
    assert n.x_full == pytest.approx(60.0 - n.height / 2)
    # Height (and the 45 deg flanks) unchanged; only the depth moves.
    assert (n.z_lo, n.z_hi) == pytest.approx((auto.z_lo, auto.z_hi))
    # Under --scale the depth scales like every other dimension.
    q = _cfg(app_mod, "--type", "chunky", "--total-length", "16in",
             "--finger-depth", "60", "--scale", "1/4")
    assert finger_notch(q).x_apex == pytest.approx(15.0)
    assert not any("finger depth" in a for a in q.adjustments)


def test_finger_depth_scaled_clamp_is_reported(app_mod):
    # A depth that just passes at full size can fall under the opening
    # minimum once the (clamped) lip / border thicken the scaled notch: it is
    # raised to the minimum and reported, never silently dropped.
    full = finger_notch(_cfg(app_mod, "--type", "chunky", "--total-length",
                             "16in"))
    depth = full.height / 2 + FINGER_MIN_OPEN * 78.0 + 0.01
    q = _cfg(app_mod, "--type", "chunky", "--total-length", "16in",
             "--finger-depth", f"{depth:.4f}", "--scale", "1/4")
    n = finger_notch(q)
    assert n.x_full == pytest.approx(FINGER_MIN_OPEN * q.can_dia)
    assert any(a.startswith("finger depth ") and "FINGER_MIN_OPEN" in a
               for a in q.adjustments)


@pytest.mark.parametrize("depth,needle", [
    ("30", "finger notch too shallow: 4.0 mm full-height opening, needs >= "
           "11.7 mm; set --finger-depth >= 37.7 mm or use --no-finger-cutout"),
    ("250", "--finger-depth 250.0 mm runs past the front piece (max 201.2 "
            "mm); lower --finger-depth or use --no-finger-cutout"),
])
def test_finger_depth_out_of_range_exits_2(app_mod, tmp_path, capsys, depth,
                                           needle):
    rc = app_mod.main(["can", "--type", "chunky", "--total-length", "16in",
                       "--finger-depth", depth, "--no-input",
                       "--output-dir", str(tmp_path)])
    assert rc == 2
    assert f"error: {needle}" in capsys.readouterr().out
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("dims", [SODA, CHUNKY])
def test_finger_notch_clear_of_male_pad(dims):
    d = CanDispenserConfig(**dims, total_length_mm=L16)
    male, _ = pad_polygons(d, 0)
    assert _polygon_gap(finger_notch_polygon(d), male) >= d.pattern_wall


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
        vertex = hex_vertex_axis(d, i)
        for c in cells:
            poly = (_stadium(c[0], c[1], c[2], d.pattern_cell)
                    if pattern == "slots" else _hexagon(c[0], c[1],
                                                        d.pattern_cell,
                                                        vertex))
            for k in keep:
                assert _polygon_gap(poly, k) >= d.pattern_wall
        # Filtering only ever removes cells (a hex lattice may already clear
        # a pad), and the finger notch takes cells on the front piece.
        x0, x1, z1, fa = side_pattern_field(d, d.seg_length,
                                            i * d.slope_rise_x)
        if pattern == "slots":
            raw = slot_cell_spans(x0, x1, fa, z1, d.pattern_cell,
                                  d.pattern_web)
        else:
            raw = hex_cell_centers(x0, x1, fa, z1, d.pattern_cell,
                                   d.pattern_web, vertex)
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


# --- hex orientation follows the print pose (Bambu "floating regions") ------

def test_hex_vertex_axis_follows_print_pose():
    on_end = CanDispenserConfig(**CHUNKY, total_length_mm=L16)
    flat = dataclasses.replace(on_end, print_orientation="flat")
    single = CanDispenserConfig(**SODA, total_length_mm=200.0)
    gf = dataclasses.replace(on_end, gridfinity_base=True)
    # On end (+X / -X up): vertex on Z, a flat faces +-X (print-up).
    assert [hex_vertex_axis(on_end, i) for i in range(2)] == ["z", "z"]
    assert hex_vertex_axis(single, 0) == "z"
    # Floor down (+Z up), incl. the forced-flat Gridfinity front piece.
    assert [hex_vertex_axis(flat, i) for i in range(2)] == ["x", "x"]
    assert [hex_vertex_axis(gf, i) for i in range(2)] == ["x", "z"]


@pytest.mark.parametrize("vertex", ["x", "z"])
def test_hexagon_has_a_flat_facing_print_up(vertex):
    cell = 12.0
    hexa = _hexagon(0.0, 0.0, cell, vertex)
    assert signed_area(hexa) > 0
    up = 0 if vertex == "z" else 1          # model X up on end, Z up flat
    top = max(p[up] for p in hexa)
    roof = [p for p in hexa if p[up] == pytest.approx(top)]
    # The roof is ONE flat edge (two vertices) cell/2 from the centre, one
    # side long (cell / sqrt(3)): the only bridge the pattern prints.
    assert len(roof) == 2 and top == pytest.approx(cell / 2.0)
    side = cell / math.sqrt(3.0)
    assert abs(roof[0][1 - up] - roof[1][1 - up]) == pytest.approx(side)
    # Every other edge is 30 deg from print-vertical (self-supporting).
    for a, b in zip(hexa, hexa[1:] + hexa[:1]):
        rise, run = abs(b[up] - a[up]), abs(b[1 - up] - a[1 - up])
        if rise > 1e-9:
            assert math.degrees(math.atan2(run, rise)) == pytest.approx(30.0)


@pytest.mark.parametrize("orientation", ["on-end", "flat"])
@pytest.mark.parametrize(
    "kw",
    [dict(**SODA, total_length_mm=200.0),
     dict(**CHUNKY, total_length_mm=L16),
     dict(**SODA, total_length_mm=L22)],
)
def test_hex_lattice_ribs_are_the_web_everywhere(kw, orientation):
    # True honeycomb: no rib between two cells is thinner than the web (the
    # old lattice left 0.008 mm), every cell is whole inside the bordered
    # field, and the measured lattice rib equals the web in both poses.
    d = CanDispenserConfig(**kw, print_orientation=orientation)
    assert hex_min_gap(d.pattern_cell, d.pattern_web, "x") == \
        pytest.approx(d.pattern_web)
    assert hex_min_gap(d.pattern_cell, d.pattern_web, "z") == \
        pytest.approx(d.pattern_web)
    for i in range(d.segment_count):
        vertex = hex_vertex_axis(d, i)
        x0, x1, z1, fa = side_pattern_field(d, d.seg_length,
                                            i * d.slope_rise_x)
        polys = [_hexagon(cx, cz, d.pattern_cell, vertex)
                 for cx, cz in side_pattern_cells(d, i)]
        assert len(polys) > 10
        for p in polys:
            for vx, vz in p:
                assert x0 - 1e-9 <= vx <= x1 + 1e-9
                assert fa(vx) - 1e-9 <= vz <= z1 + 1e-9
        gaps = [_polygon_gap(a, b) for j, a in enumerate(polys)
                for b in polys[j + 1:]]
        assert min(gaps) == pytest.approx(d.pattern_web)
        assert min(gaps) >= MIN_PRINT_WALL - 1e-9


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
    fd = opts["finger_depth"]
    assert fd.flag == "--finger-depth"
    assert fd.type.name == "FLOAT"
    assert fd.default is None
    assert fd.prompt_when == (("finger_cutout", True),)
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
        "  lane padding 1.5 mm/side + fit 0.40 -> lane width 129.80 mm, lane "
        "bore 80.30 mm",
        "  overall size 406.4 L x 133.8 W x 110.0 H mm (H includes the 2.0 mm "
        "stack lip; body 108.0 mm)",
        "  front opening 86.0 mm for a 79.9 mm can + clearance + padding (lip "
        "15.6 mm, needs >= 80.9 mm to lift the can out)",
        "  finger cutouts: on (front piece, both side walls, 52.1 x 42.1 mm "
        "notch open to the front edge)",
        "  top dovetail: 6 mm pad under the roof at each seam (no detent)",
        "  print orientation: on-end (rotated at export; built in use frame)",
        "    seg1of2: stands on its open front end, dovetail tabs up (print "
        "bbox 110.0 x 133.8 x 209.2 mm)",
        "    seg2of2: stands on its back wall (print bbox 110.0 x 133.8 x "
        "203.2 mm)",
        "  wrote a.stl",
    ]


def test_summary_single_and_interior(app_mod):
    lines = _summary(app_mod, "--total-length", "200")
    assert "    seg1of1: stands on its back wall (print bbox 90.5 x 122.8 x "\
        "200.0 mm)" in lines
    assert ("  front opening 68.9 mm for a 67.9 mm can + clearance + padding "
            "(lip 13.2 mm, needs >= 68.9 mm to lift the can out), shelf raised "
            "3.32 mm so the can lifts out over the lip") in lines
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
    assert "    seg1of2: floor down (print bbox 209.2 x 122.8 x 98.0 mm)" in \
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
            "and the finger-notch ceiling") in lines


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
    assert lines[i + 1] == (
        "  lane padding 1.5 mm/side (0.375 at 1/4 scale) + fit 0.40 -> lane "
        "width 33.05 mm, lane bore 20.68 mm")
    assert lines[i + 2] == (
        "  overall size 101.6 L x 34.6 W x 29.6 H mm (H includes the 0.8 mm "
        "stack lip; body 28.8 mm)")
    assert lines[i + 3] == (
        "  front opening 22.1 mm for a 20.3 mm can + clearance + padding (lip "
        "3.9 mm, needs >= 21.3 mm to lift the can out)")
    assert lines[i + 4].startswith("  finger cutouts: on (front piece")
    # At the 3 deg default the seam rise clears the top pad: no extra.
    assert lines[i + 5] == (
        "  top dovetail: 2.4 mm pad under the roof at each seam (no detent)")
    assert lines[i + 6].startswith("  print orientation: on-end")
    assert lines[i + 7] == (
        "    seg1of2: stands on its open front end, dovetail tabs up (print "
        "bbox 29.6 x 34.6 x 53.2 mm)")
    assert lines[i + 8] == (
        "    seg2of2: stands on its back wall (print bbox 29.6 x 34.6 x 50.8 "
        "mm)")
    assert lines[-1] == "  wrote a.stl"
    assert "    top pad 1.5 -> 2.4 mm (MIN_TOP_TAB + clearance)" in lines


def test_min_constants():
    assert MIN_TOP_TAB >= MIN_PRINT_WALL
