"""Can-storage config tests (pure, no CadQuery): the sloped-shoebox X-frame.

Covers the design test plan for the reworked ``CanDispenserConfig`` /
``CanJointConfig``: the reworked capacity math (``lane_width``, ``pitch_x``,
``capacity``), the slope-inclusive ``outer_height``, the continuous-ramp
``floor_base_z`` offset, inch parsing, plate-aware segmentation worked targets,
the even-split and exact-partition invariants, the reserve-once rule, the three
distinct plate datums (``usable_x`` / ``usable_y`` / ``usable_min``), every
validation guard with its exact X-frame string, the front-lip clamp rule, and
the joint depth-vs-cap boundary. All non-integer lengths use ``pytest.approx``.
"""
import math

import pytest


# --- helpers ---------------------------------------------------------------

def _dispenser(config_mod, **kw):
    """A soda/normal dispenser on the default 256x256 plate unless overridden."""
    base = dict(can_dia=66.0, can_length=115.0)
    base.update(kw)
    return config_mod.CanDispenserConfig(**base)


def _min_joint(config_mod):
    """A minimal-cap dovetail joint (joint_reserve_x == 1 mm) so a one-can
    shelf clears the segment-too-short guard and the capacity / length math can
    be exercised in isolation."""
    connector = config_mod.ConnectorConfig(
        enabled=True, width=14.0, depth=0.5, flare=0.2, clearance=0.20
    )
    return config_mod.CanJointConfig(connector=connector, cap=1.0)


def _floor_base_z(config_mod, index, cfg):
    """The continuous-ramp floor offset for a segment, computed from the config
    (same formula ``make_segments`` uses)."""
    return index * cfg.seg_length * math.tan(math.radians(cfg.slope_deg))


# --- reworked capacity math (the key fix) ----------------------------------

@pytest.mark.parametrize("preset", ["soda", "soup_small", "chunky", "tall"])
@pytest.mark.parametrize("fit", ["snug", "normal", "loose"])
def test_lane_width_is_can_length_plus_clearance(config_mod, preset, fit):
    from bingrid.cans import PRESETS

    p = PRESETS[preset]
    d = config_mod.CanDispenserConfig(
        can_dia=p.diameter, can_length=p.length, total_length_mm=406.4, fit=fit
    )
    # Lane padding on BOTH sides of the width, ONCE above the can.
    pad = config_mod.LANE_PADDING_DEFAULT
    assert d.lane_padding == pytest.approx(pad)
    assert d.lane_width == pytest.approx(p.length + 2 * (d.clearance + pad))
    assert d.lane_bore == pytest.approx(p.diameter + 2 * d.clearance + pad)
    assert d.outer_width == pytest.approx(d.lane_width + 2 * d.wall)
    # No padding on the roll axis: cans just touch.
    assert d.pitch_x == pytest.approx(p.diameter + d.clearance)
    bare = config_mod.CanDispenserConfig(
        can_dia=p.diameter, can_length=p.length, total_length_mm=406.4,
        fit=fit, lane_padding=0.0,
    )
    assert bare.lane_width == pytest.approx(p.length + 2 * d.clearance)
    assert d.lane_width - bare.lane_width == pytest.approx(2 * pad)
    assert d.lane_bore - bare.lane_bore == pytest.approx(pad)


@pytest.mark.parametrize("preset", ["soda", "soup_small", "chunky", "tall"])
@pytest.mark.parametrize("fit", ["snug", "normal", "loose"])
def test_pitch_x_is_can_dia_plus_clearance(config_mod, preset, fit):
    from bingrid.cans import PRESETS

    p = PRESETS[preset]
    d = config_mod.CanDispenserConfig(
        can_dia=p.diameter, can_length=p.length, total_length_mm=406.4, fit=fit
    )
    assert d.pitch_x == pytest.approx(p.diameter + d.clearance)


@pytest.mark.parametrize("length", [300.0, 406.4, 558.8, 800.0])
def test_capacity_floor_formula(config_mod, length):
    d = _dispenser(config_mod, total_length_mm=length)
    assert d.capacity == math.floor(
        (d.total_length - d.column_reserve_x) / d.pitch_x
    )


def test_capacity_monotonic_non_decreasing(config_mod):
    lengths = [250.0, 300.0, 406.4, 500.0, 558.8, 700.0, 900.0]
    caps = [_dispenser(config_mod, total_length_mm=L).capacity for L in lengths]
    assert all(b >= a for a, b in zip(caps, caps[1:]))


# --- outer_height terms, slope-inclusive (Finding 1) -----------------------

def test_outer_height_terms(config_mod):
    d = _dispenser(config_mod, total_length_mm=config_mod.parse_length_mm("16in"))
    assert d.top_rail == pytest.approx(d.wall)
    rise = d.seg_length * math.tan(math.radians(d.slope_deg))
    assert d.slope_rise_x == pytest.approx(rise)
    # Stack on (default): the floor slab is raised by the bottom recess depth.
    assert d.stack_lip == pytest.approx(min(3.0, d.wall))
    assert d.stack_recess == pytest.approx(d.stack_lip + d.clearance)
    assert d.floor_slab == pytest.approx(d.wall + d.stack_recess)
    assert d.outer_height == pytest.approx(
        d.floor_slab + d.lane_bore + d.top_rail + rise
    )
    ns = _dispenser(config_mod, total_length_mm=406.4, stack=False)
    assert ns.stack_recess == 0.0
    assert ns.outer_height == pytest.approx(
        ns.wall + ns.lane_bore + ns.top_rail + ns.slope_rise_x
    )


def test_default_slope_is_three_degrees(config_mod):
    # User-approved default after the 1/4-scale test prints (was 2.0).
    assert _dispenser(config_mod, total_length_mm=406.4).slope_deg == 3.0


def test_outer_height_soda_16in_worked(config_mod):
    # Default 3 deg: seg_length 203.2 -> slope_rise_x ~ 10.65, outer_height ~
    # 85.3 (incl. the 2.4 mm stack recess under the floor and the 1.5 mm lane
    # padding above the can).
    d = _dispenser(config_mod, total_length_mm=config_mod.parse_length_mm("16in"))
    assert d.seg_length == pytest.approx(203.2)
    assert d.slope_rise_x == pytest.approx(10.65, abs=0.05)
    assert d.outer_height == pytest.approx(85.3, abs=0.1)
    # An explicit 5 deg, no padding keeps the original worked numbers.
    d5 = _dispenser(config_mod, total_length_mm=406.4, slope_deg=5.0,
                    lane_padding=0.0)
    assert d5.slope_rise_x == pytest.approx(17.77, abs=0.05)
    assert d5.outer_height == pytest.approx(91.0, abs=0.1)


@pytest.mark.parametrize(
    "length,shelf",
    [("200", 85.2), ("16in", 96.0), ("22in", 104.0)],
)
def test_shelf_height_default_slope_worked(config_mod, length, shelf):
    # Default 3 deg soda, equal-height split: shelf_height = floor_slab +
    # lane_bore + top_rail + total_length * tan(slope) = 74.7 + L * tan(3 deg)
    # (floor_slab = wall + 2.4 mm stack recess; lane_bore = 66.8 + 1.5 mm
    # padding), plus the front-opening auto-grow (only the 200 mm single
    # piece needs it: 3.32 mm -> 88.5 mm with the 0.20 lip). The built part adds the 2 mm stack
    # lip on top.
    d = _dispenser(config_mod, total_length_mm=config_mod.parse_length_mm(length))
    assert d._shelf_height_base == pytest.approx(shelf, abs=0.05)
    assert d._shelf_height_base == pytest.approx(
        74.7 + d.total_length * math.tan(math.radians(3.0))
    )
    assert d.shelf_height == pytest.approx(
        d._shelf_height_base + d.front_opening_extra)
    grow = 3.32 if length == "200" else 0.0
    assert d.front_opening_extra == pytest.approx(grow, abs=0.01)


def test_shelf_height_flat_top_worked(config_mod):
    # Every segment of a split shelf is built to ONE shared flat-top height so
    # the shelf stacks: outer_height + (segment_count - 1) * slope_rise_x.
    # (Explicit 5 deg, no lane padding here so the pre-change worked numbers
    # stay pinned.)
    d16 = _dispenser(config_mod, total_length_mm=config_mod.parse_length_mm("16in"),
                     slope_deg=5.0, lane_padding=0.0)
    assert d16.shelf_height == pytest.approx(d16.outer_height + d16.slope_rise_x)
    assert d16.shelf_height == pytest.approx(108.8, abs=0.1)
    d22 = _dispenser(config_mod, total_length_mm=config_mod.parse_length_mm("22in"),
                     slope_deg=5.0, lane_padding=0.0)
    assert d22.segment_count == 3
    assert d22.shelf_height == pytest.approx(
        d22.outer_height + 2 * d22.slope_rise_x
    )
    assert d22.shelf_height == pytest.approx(122.1, abs=0.1)


def test_shelf_height_single_piece_equals_outer_height(config_mod):
    # ...plus the front-opening auto-grow (0.02 mm on the 200 mm soda).
    d = _dispenser(config_mod, total_length_mm=200.0)
    assert d.segment_count == 1
    assert d.shelf_height == pytest.approx(
        d.outer_height + d.front_opening_extra)


def test_guard_too_tall_checks_shelf_height(config_mod):
    # Per-segment outer_height fits usable_min, but the shared flat-top
    # shelf_height of a long split shelf does not -> the height guard fires.
    # (No finger notch: at 20 deg its full-height opening is too shallow.)
    kw = dict(can_dia=120.0, can_length=60.0, slope_deg=20.0,
              finger_cutout=False)
    probe = _dispenser(config_mod, total_length_mm=236.0, **kw)
    assert probe.shelf_height < 236.0
    with pytest.raises(ValueError, match="dispenser too tall for the plate"):
        cfg = _dispenser(config_mod, total_length_mm=236.0 * 3, **kw)
        # Only reached if the guard failed to fire; show the failing numbers.
        pytest.fail(f"outer {cfg.outer_height} shelf {cfg.shelf_height}")


def test_steeper_slope_raises_outer_height(config_mod):
    shallow = _dispenser(config_mod, total_length_mm=406.4, slope_deg=5.0)
    steep = _dispenser(config_mod, total_length_mm=406.4, slope_deg=15.0,
                       finger_cutout=False)
    assert steep.outer_height > shallow.outer_height


def test_column_reserve_x_is_two_walls(config_mod):
    d = _dispenser(config_mod, total_length_mm=406.4, wall=2.0)
    assert d.front_lip_base_x == pytest.approx(d.wall)
    assert d.column_reserve_x == pytest.approx(2 * d.wall)


# --- continuous-ramp offset (Finding 2) ------------------------------------

def test_floor_base_z_three_segment(config_mod, geometry_mod):
    from bingrid.cli.generators.can import make_segments

    d = _dispenser(config_mod, total_length_mm=config_mod.parse_length_mm("22in"))
    assert d.segment_count == 3
    segs = make_segments(d)
    for k in range(3):
        assert segs[k].floor_base_z == pytest.approx(_floor_base_z(config_mod, k, d))


def test_floor_base_z_single_segment_zero(config_mod):
    from bingrid.cli.generators.can import make_segments

    d = _dispenser(config_mod, total_length_mm=200.0)
    assert d.segment_count == 1
    assert make_segments(d)[0].floor_base_z == pytest.approx(0.0)


def test_adjacent_floor_tops_meet_at_seam(config_mod):
    from bingrid.cli.generators.can import make_segments

    d = _dispenser(config_mod, total_length_mm=config_mod.parse_length_mm("22in"))
    rise = d.slope_rise_x
    segs = make_segments(d)
    for k in range(d.segment_count - 1):
        # segment k back top == segment k+1 front top (no sawtooth).
        back_top = segs[k].floor_base_z + rise
        front_top = segs[k + 1].floor_base_z
        assert back_top == pytest.approx(front_top)


# --- inch-aware length parsing ---------------------------------------------

def test_parse_length_bare_mm(config_mod):
    assert config_mod.parse_length_mm("406.4") == pytest.approx(406.4)


@pytest.mark.parametrize("text", ["16in", '16"', "16 IN"])
def test_parse_length_inch_forms(config_mod, text):
    assert config_mod.parse_length_mm(text) == pytest.approx(406.4)


def test_parse_length_22in(config_mod):
    assert config_mod.parse_length_mm("22in") == pytest.approx(558.8)


def test_parse_length_numeric_mm(config_mod):
    assert config_mod.parse_length_mm(300) == pytest.approx(300.0)


@pytest.mark.parametrize(
    "text", ["16mm", "abc", "", "-5", "0", "-5in", "16 cm"]
)
def test_parse_length_malformed_strings_raise(config_mod, text):
    with pytest.raises(ValueError):
        config_mod.parse_length_mm(text)


@pytest.mark.parametrize("value", [0, -5.0])
def test_parse_length_non_positive_numeric_raise(config_mod, value):
    with pytest.raises(ValueError):
        config_mod.parse_length_mm(value)


def test_parse_length_rejects_bool(config_mod):
    with pytest.raises(ValueError):
        config_mod.parse_length_mm(True)


# --- segmentation worked targets (soda/normal, 256x256 margin 10) ----------

def test_usable_seg_len_is_usable_x(config_mod):
    d = _dispenser(config_mod, total_length_mm=406.4)
    assert d.usable_seg_len == pytest.approx(236.0)
    assert d.usable_seg_len == pytest.approx(d.plate.usable_x)


def test_segmentation_16in(config_mod):
    d = _dispenser(config_mod, total_length_mm=config_mod.parse_length_mm("16in"))
    assert d.segment_count == 2
    assert d.seg_length == pytest.approx(203.2)
    assert d.seg_length <= d.usable_seg_len + 1e-9
    assert d.capacity == 6


def test_segmentation_22in(config_mod):
    d = _dispenser(config_mod, total_length_mm=config_mod.parse_length_mm("22in"))
    assert d.segment_count == 3
    assert d.seg_length == pytest.approx(558.8 / 3)
    assert d.seg_length <= d.usable_seg_len + 1e-9
    assert d.capacity == 8


def test_fits_one_plate_single_piece_no_joint(config_mod):
    from bingrid.cli.generators.can import make_segments

    d = _dispenser(config_mod, total_length_mm=200.0)
    assert d.segment_count == 1
    seg = make_segments(d)[0]
    assert seg.male_pos is False
    assert seg.female_neg is False


def test_200mm_capacity_two(config_mod):
    d = _dispenser(config_mod, total_length_mm=200.0)
    assert d.capacity == 2


# --- non-square plate datums (Finding 5) -----------------------------------

def test_non_square_plate_datums(config_mod):
    # 256x180 margin 10 -> usable_x 236, usable_y 160, usable_min 160.
    plate = config_mod.PlateConfig(width=256.0, depth=180.0, margin=10.0)
    assert plate.usable_x == pytest.approx(236.0)
    assert plate.usable_y == pytest.approx(160.0)
    assert plate.usable_min == pytest.approx(160.0)
    # Segmentation still runs along usable_x.
    d = _dispenser(config_mod, total_length_mm=406.4, plate=plate)
    assert d.usable_seg_len == pytest.approx(236.0)


def test_non_square_plate_width_guard(config_mod):
    # A can whose outer_width exceeds usable_y (160) is rejected by the width
    # guard, even though it fits the square 256 plate.
    plate = config_mod.PlateConfig(width=256.0, depth=180.0, margin=10.0)
    # outer_width = can_length + 2*clearance + 2*wall; pick can_length so this
    # exceeds 160 but stays under the square plate's 236.
    with pytest.raises(
        ValueError, match="dispenser cross-section does not fit the plate"
    ):
        _dispenser(config_mod, can_length=170.0, total_length_mm=406.4, plate=plate)


# --- even-split invariant --------------------------------------------------

@pytest.mark.parametrize("length", [250.0, 406.4, 500.0, 558.8, 700.0, 900.0])
def test_even_split_invariant(config_mod, length):
    d = _dispenser(config_mod, total_length_mm=length)
    assert d.seg_length * d.segment_count == pytest.approx(d.total_length)
    assert d.seg_length <= d.usable_seg_len + 1e-9


# --- count-driver round-trip ----------------------------------------------

@pytest.mark.parametrize("n", [1, 2, 5, 10])
def test_count_driver_round_trip(config_mod, n):
    # A single-can count resolves to one short segment; with the default
    # dovetail joint the (count-independent) joint reserve would trip the
    # segment-too-short guard, so use a minimal-cap joint to exercise the
    # capacity/length coupling in isolation. (Split counts also build the top
    # dovetail, whose tip reach depth - clearance must stay >=
    # MIN_DOVETAIL_FLARE, so the dovetail is 1.5 deep in a 2 mm cap.)
    joint = config_mod.CanJointConfig(
        connector=config_mod.ConnectorConfig(
            enabled=True, width=14.0, depth=1.5, flare=0.2, clearance=0.20
        ),
        cap=2.0,
    )
    d = _dispenser(config_mod, count=n, joint=joint)
    assert d.total_length == pytest.approx(d.column_reserve_x + n * d.pitch_x)
    assert d.capacity == n


# --- exact partition sum == capacity ---------------------------------------

@pytest.mark.parametrize("preset", ["soda", "soup_small", "chunky", "tall"])
@pytest.mark.parametrize("length", [300.0, 406.4, 558.8, 800.0])
def test_exact_partition_sums_to_capacity(config_mod, preset, length):
    from bingrid.cans import PRESETS

    p = PRESETS[preset]
    d = config_mod.CanDispenserConfig(
        can_dia=p.diameter, can_length=p.length, total_length_mm=length,
    )
    assert (
        sum(d.cans_in_segment(i) for i in range(d.segment_count)) == d.capacity
    )


@pytest.mark.parametrize("length", [300.0, 406.4, 558.8, 800.0])
def test_cans_in_segment_non_negative(config_mod, length):
    d = _dispenser(config_mod, total_length_mm=length)
    assert all(d.cans_in_segment(i) >= 0 for i in range(d.segment_count))


# --- reserve-once ----------------------------------------------------------

@pytest.mark.parametrize("length", [300.0, 406.4, 558.8, 800.0])
def test_reserve_once(config_mod, length):
    d = _dispenser(config_mod, total_length_mm=length)
    assert d.capacity == math.floor(
        (d.total_length - d.column_reserve_x) / d.pitch_x
    )


# --- front lip height rule -------------------------------------------------

def test_front_lip_small_can_hits_floor(config_mod):
    # dia 18 -> 18*0.20 = 3.6 < 6.0 -> clamped up to LIP_MIN (6.0).
    d = _dispenser(config_mod, can_dia=18.0, can_length=60.0, total_length_mm=200.0)
    assert d.front_lip_z == pytest.approx(6.0)


def test_front_lip_mid_can_under_cap(config_mod):
    # soda dia 66 -> 66*0.20 = 13.2, under the 33.0 cap.
    d = _dispenser(config_mod, total_length_mm=406.4)
    assert d.front_lip_z == pytest.approx(13.2)
    assert d.front_lip_z < 66.0 * 0.5


@pytest.mark.parametrize("dia", [18.0, 25.0, 40.0, 52.0, 66.0, 84.0, 100.0])
def test_front_lip_never_exceeds_radius(config_mod, dia):
    d = _dispenser(config_mod, can_dia=dia, can_length=60.0, total_length_mm=406.4)
    assert d.front_lip_z <= dia * 0.5 + 1e-9


# --- validation guards (exact X-frame strings) -----------------------------

def test_guard_both_drivers(config_mod):
    with pytest.raises(
        ValueError, match="exactly one of total_length_mm / count must be set"
    ):
        _dispenser(config_mod, total_length_mm=406.4, count=4)


def test_guard_neither_driver(config_mod):
    with pytest.raises(
        ValueError, match="exactly one of total_length_mm / count must be set"
    ):
        _dispenser(config_mod)


def test_guard_margin_half_bed(config_mod):
    with pytest.raises(ValueError):
        config_mod.PlateConfig(width=256.0, depth=256.0, margin=128.0)


def test_guard_cross_section_width_oversize(config_mod):
    # --can-length 250 makes outer_width exceed usable_y on the default plate.
    with pytest.raises(
        ValueError, match="dispenser cross-section does not fit the plate"
    ):
        _dispenser(config_mod, can_length=250.0, total_length_mm=406.4)


def test_guard_too_tall_slope(config_mod):
    # A steep slope on a full-plate single segment with a large-diameter can
    # pushes outer_height (slope-inclusive) over usable_min (236) while the
    # lane-width cross-section still fits usable_y -- so the dedicated height
    # guard fires, not the width guard.
    with pytest.raises(ValueError, match="dispenser too tall for the plate"):
        _dispenser(
            config_mod,
            can_dia=110.0,
            can_length=60.0,
            total_length_mm=236.0,
            slope_deg=29.0,
        )


def test_guard_plate_too_small(config_mod):
    # A tiny plate that still has usable bed but cannot hold one soda can.
    plate = config_mod.PlateConfig(width=90.0, depth=90.0, margin=5.0)
    with pytest.raises(ValueError):
        _dispenser(config_mod, total_length_mm=406.4, plate=plate)


def test_guard_segment_too_short(config_mod):
    # Build a plate that passes the cross-section and cans_per_plate guards, yet
    # an even two-segment split lands seg_length == joint_reserve_x + pitch_x,
    # tripping the segment-too-short guard specifically.
    probe = _dispenser(config_mod, count=1, joint=_min_joint(config_mod))
    pitch = probe.pitch_x
    dovetail = config_mod.CanJointConfig()  # default dovetail, length_x == cap == 6.0
    jr = dovetail.length_x
    margin = 10.0
    usable = max(
        probe.column_reserve_x + pitch + 0.5, probe.outer_width, probe.outer_height
    )
    side = usable + 2 * margin
    plate = config_mod.PlateConfig(width=side, depth=side, margin=margin)
    # total = 2 * (jr + pitch) -> segment_count 2 -> seg_length == jr + pitch,
    # exactly the segment-too-short threshold (with the default dovetail joint).
    total = 2 * (jr + pitch)
    with pytest.raises(ValueError, match="segment too short"):
        _dispenser(config_mod, total_length_mm=total, plate=plate)


def test_guard_zero_capacity_length_driver(config_mod):
    # A length above pitch_x but below column_reserve_x + pitch_x -> capacity 0.
    # Use a minimal-cap joint so the (count-independent) dovetail reserve
    # doesn't trip the segment-too-short guard first -- we want the capacity
    # guard here.
    joint = _min_joint(config_mod)
    probe = _dispenser(config_mod, count=1, joint=joint)
    pitch = probe.pitch_x
    reserve = probe.column_reserve_x
    length = pitch + reserve / 2.0
    assert pitch < length < reserve + pitch
    with pytest.raises(
        ValueError,
        match="total length too short to hold even one can after the end reserve",
    ):
        _dispenser(config_mod, total_length_mm=length, joint=joint)


def test_positive_boundary_length_driver_capacity_one(config_mod):
    # At exactly column_reserve_x + pitch_x the shelf holds exactly one can.
    # A minimal-cap joint keeps the single short segment past the
    # segment-too-short guard so the boundary capacity is observable.
    joint = _min_joint(config_mod)
    probe = _dispenser(config_mod, count=1, joint=joint)
    length = probe.column_reserve_x + probe.pitch_x
    d = _dispenser(config_mod, total_length_mm=length, joint=joint)
    assert d.capacity == 1


def test_count_one_builds_capacity_one(config_mod):
    d = _dispenser(config_mod, count=1, joint=_min_joint(config_mod))
    assert d.capacity == 1


@pytest.mark.parametrize("field", ["can_dia", "can_length", "wall"])
def test_guard_non_positive_can_or_wall(config_mod, field):
    kw = {field: 0.0}
    with pytest.raises(ValueError, match="must be positive"):
        _dispenser(config_mod, total_length_mm=406.4, **kw)


@pytest.mark.parametrize("slope", [0.0, -5.0, 30.0, 45.0])
def test_guard_slope_out_of_range(config_mod, slope):
    with pytest.raises(ValueError, match=r"slope_deg must be in the open range"):
        _dispenser(config_mod, total_length_mm=406.4, slope_deg=slope)


def test_guard_bad_side_pattern(config_mod):
    with pytest.raises(ValueError, match="side_pattern"):
        _dispenser(config_mod, total_length_mm=406.4, side_pattern="diamond")


# --- CanJointConfig depth-vs-cap guard -------------------------------------

def test_joint_depth_vs_cap_fires(config_mod):
    connector = config_mod.ConnectorConfig(
        enabled=True, width=14.0, depth=7.0, flare=2.0, clearance=0.20
    )
    with pytest.raises(
        ValueError,
        match="joint dovetail depth must be less than the joint cap thickness",
    ):
        config_mod.CanJointConfig(connector=connector, cap=6.0)


def test_joint_depth_vs_cap_passes_at_boundary(config_mod):
    connector = config_mod.ConnectorConfig(
        enabled=True, width=14.0, depth=5.9, flare=2.0, clearance=0.20
    )
    j = config_mod.CanJointConfig(connector=connector, cap=6.0)
    assert j.length_x == pytest.approx(6.0)


def test_joint_depth_vs_cap_passes_at_defaults(config_mod):
    j = config_mod.CanJointConfig()  # depth 5.0, cap 6.0
    assert j.connector.depth == pytest.approx(5.0)
    assert j.cap == pytest.approx(6.0)
    assert j.length_x == pytest.approx(6.0)


def test_joint_cap_non_positive_raises(config_mod):
    with pytest.raises(ValueError):
        config_mod.CanJointConfig(cap=0.0)


# --- joint fit mapping + reserve -------------------------------------------

@pytest.mark.parametrize(
    "fit,mm", [("snug", 0.25), ("normal", 0.40), ("loose", 0.60)]
)
def test_clearance_maps_to_fit_preset(config_mod, fit, mm):
    d = _dispenser(config_mod, total_length_mm=406.4, fit=fit)
    assert d.clearance == pytest.approx(mm)
    assert d.clearance == pytest.approx(config_mod.FIT_PRESETS[fit])


def test_joint_reserve_dovetail_is_length_x(config_mod):
    d = _dispenser(config_mod, total_length_mm=406.4)
    assert d.joint_reserve_x == pytest.approx(d.joint.length_x)


# --- dovetail tab height guard (shallow slopes) -----------------------------

def test_joint_tab_height_default_soda(config_mod):
    # tab = floor_slab + slope_rise_x - wall - clearance at the first seam.
    for length, tab in (("16in", 12.6), ("22in", 11.8)):
        d = _dispenser(config_mod, total_length_mm=config_mod.parse_length_mm(length))
        assert d.segment_count > 1
        assert d.joint_tab_height == pytest.approx(
            d.floor_slab + d.slope_rise_x - d.wall - d.clearance
        )
        assert d.joint_tab_height == pytest.approx(tab, abs=0.1)
        assert d.joint_tab_height >= d.joint.detent_dia


@pytest.mark.parametrize("stack", [True, False])
def test_guard_slope_too_shallow_for_dovetail(config_mod, stack):
    with pytest.raises(
        ValueError,
        match=r"^slope too shallow for the dovetail joint; raise --slope-deg$",
    ):
        _dispenser(config_mod, total_length_mm=config_mod.parse_length_mm("22in"),
                   slope_deg=0.5, stack=stack)


def test_shallow_slope_ok_for_single_piece(config_mod):
    single = _dispenser(config_mod, total_length_mm=200.0, slope_deg=0.5)
    assert single.segment_count == 1


def test_chunky_default_slope_passes_dovetail_guard(config_mod):
    # User-measured chunky soup (78 x 126) splits at 16in and 22in and the 2 deg
    # default still leaves room for the dovetail tab + snap detent.
    from bingrid.cans import PRESETS

    p = PRESETS["chunky"]
    assert (p.diameter, p.length) == (78.0, 126.0)
    for length in ("16in", "22in"):
        d = config_mod.CanDispenserConfig(
            can_dia=p.diameter, can_length=p.length,
            total_length_mm=config_mod.parse_length_mm(length),
        )
        assert d.segment_count > 1
        assert d.joint_tab_height >= d.joint.detent_dia
