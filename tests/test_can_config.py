"""Can-storage config tests (pure, no CadQuery): inch parsing + segmentation.

Covers the design §B test plan: ``parse_length_mm`` grammar and positivity,
plate-aware segmentation worked targets, the even-split and exact-partition
invariants, the capacity/length coupling and reserve-once rule, every
validation guard, and the joint depth-vs-cap boundary. All non-integer lengths
are asserted with ``pytest.approx``.
"""
import math

import pytest


# --- helpers ---------------------------------------------------------------

def _dispenser(config_mod, **kw):
    """A soda/normal dispenser on the default 256x256 plate unless overridden."""
    base = dict(can_dia=66.0, can_length=115.0)
    base.update(kw)
    return config_mod.CanDispenserConfig(**base)


# --- inch-aware length parsing (§B.1) --------------------------------------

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

def test_usable_seg_len(config_mod):
    d = _dispenser(config_mod, total_length_mm=406.4)
    assert d.usable_seg_len == pytest.approx(236.0)


def test_segmentation_16in(config_mod):
    d = _dispenser(config_mod, total_length_mm=config_mod.parse_length_mm("16in"))
    assert d.segment_count == 2
    assert d.seg_length == pytest.approx(203.2)
    assert d.seg_length <= d.usable_seg_len


def test_segmentation_22in(config_mod):
    d = _dispenser(config_mod, total_length_mm=config_mod.parse_length_mm("22in"))
    assert d.segment_count == 3
    assert d.seg_length == pytest.approx(558.8 / 3)
    assert d.seg_length <= d.usable_seg_len


# --- even-split invariant --------------------------------------------------

@pytest.mark.parametrize("length", [250.0, 406.4, 500.0, 558.8, 700.0, 900.0])
def test_even_split_invariant(config_mod, length):
    d = _dispenser(config_mod, total_length_mm=length)
    assert d.seg_length * d.segment_count == pytest.approx(d.total_length)


# --- count-driver round-trip ----------------------------------------------

@pytest.mark.parametrize("n", [1, 2, 5, 10])
def test_count_driver_round_trip(config_mod, n):
    d = _dispenser(config_mod, count=n)
    assert d.total_length == pytest.approx(
        d.column_reserve_z + n * d.pitch_z
    )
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


# --- reserve-once ----------------------------------------------------------

@pytest.mark.parametrize("length", [300.0, 406.4, 558.8, 800.0])
def test_reserve_once(config_mod, length):
    d = _dispenser(config_mod, total_length_mm=length)
    assert d.capacity == math.floor(
        (d.total_length - d.column_reserve_z) / d.pitch_z
    )


# --- cans_per_interior_segment (uses joint_reserve_z, worked case) ---------

def test_cans_per_interior_segment_worked(config_mod):
    d = _dispenser(config_mod, total_length_mm=config_mod.parse_length_mm("22in"))
    expected = math.floor((d.seg_length - d.joint_reserve_z) / d.pitch_z)
    assert d.cans_per_interior_segment == expected


# --- validation guards -----------------------------------------------------

def test_guard_both_drivers(config_mod):
    with pytest.raises(ValueError):
        _dispenser(config_mod, total_length_mm=406.4, count=4)


def test_guard_neither_driver(config_mod):
    with pytest.raises(ValueError):
        _dispenser(config_mod)


def test_guard_margin_half_bed(config_mod):
    with pytest.raises(ValueError):
        config_mod.PlateConfig(width=256.0, depth=256.0, margin=128.0)


def test_guard_plate_too_small(config_mod):
    # A tiny plate that still has usable bed but cannot hold one soda can.
    plate = config_mod.PlateConfig(width=90.0, depth=90.0, margin=5.0)
    with pytest.raises(ValueError):
        _dispenser(config_mod, total_length_mm=406.4, plate=plate)


def test_guard_segment_too_short(config_mod):
    # Build a plate that fits the cross-section and holds a can per plate
    # (so the cross-section and cans_per_plate guards pass), yet an even
    # two-segment split lands seg_length == joint_reserve_z + pitch_z, tripping
    # the segment-too-short guard specifically.
    probe = _dispenser(config_mod, count=1)
    pitch = probe.pitch_z
    jr = probe.joint_reserve_z          # 6.0 dovetail
    margin = 10.0
    # usable_min must clear column_reserve_z + pitch_z for cans_per_plate >= 1,
    # and be at least as wide as the cross-section axes.
    usable = max(
        probe.column_reserve_z + pitch + 0.5, probe.outer_width, probe.outer_depth
    )
    side = usable + 2 * margin
    plate = config_mod.PlateConfig(width=side, depth=side, margin=margin)
    # total = 2 * (jr + pitch) -> segment_count 2 -> seg_length == jr + pitch.
    total = 2 * (jr + pitch)
    with pytest.raises(ValueError, match="segment too short"):
        _dispenser(config_mod, total_length_mm=total, plate=plate)


@pytest.mark.parametrize("field", ["can_dia", "can_length", "wall"])
def test_guard_non_positive_can_or_wall(config_mod, field):
    kw = {field: 0.0}
    with pytest.raises(ValueError):
        _dispenser(config_mod, total_length_mm=406.4, **kw)


def test_guard_cross_section_oversize(config_mod):
    # --can-length 250 makes outer_width exceed usable_x on the default plate.
    with pytest.raises(ValueError):
        _dispenser(config_mod, can_length=250.0, total_length_mm=406.4)


# --- CanJointConfig depth-vs-cap guard -------------------------------------

def test_joint_depth_vs_cap_fires(config_mod):
    connector = config_mod.ConnectorConfig(
        enabled=True, width=14.0, depth=7.0, flare=2.0, clearance=0.20
    )
    with pytest.raises(ValueError):
        config_mod.CanJointConfig(connector=connector, cap=6.0)


def test_joint_depth_vs_cap_passes_at_boundary(config_mod):
    connector = config_mod.ConnectorConfig(
        enabled=True, width=14.0, depth=5.9, flare=2.0, clearance=0.20
    )
    j = config_mod.CanJointConfig(connector=connector, cap=6.0)
    assert j.length_z == pytest.approx(6.0)


def test_joint_depth_vs_cap_passes_at_defaults(config_mod):
    j = config_mod.CanJointConfig()  # depth 5.0, cap 6.0
    assert j.connector.depth == pytest.approx(5.0)
    assert j.cap == pytest.approx(6.0)


def test_joint_cap_non_positive_raises(config_mod):
    with pytest.raises(ValueError):
        config_mod.CanJointConfig(cap=0.0)


# --- zero-capacity length driver + positive boundary -----------------------

def test_zero_capacity_length_driver_raises(config_mod):
    # A length just above pitch_z but below column_reserve_z + pitch_z:
    probe = _dispenser(config_mod, count=1)
    pitch = probe.pitch_z
    reserve = probe.column_reserve_z
    length = pitch + (reserve - 0.0) / 2.0  # above pitch, below reserve+pitch
    assert pitch < length < reserve + pitch
    with pytest.raises(ValueError):
        _dispenser(config_mod, total_length_mm=length)


def test_positive_boundary_length_driver_capacity_one(config_mod):
    probe = _dispenser(config_mod, count=1)
    length = probe.column_reserve_z + probe.pitch_z
    d = _dispenser(config_mod, total_length_mm=length)
    assert d.capacity == 1


def test_count_one_builds_capacity_one(config_mod):
    d = _dispenser(config_mod, count=1)
    assert d.capacity == 1


# --- joint fit mapping -----------------------------------------------------

@pytest.mark.parametrize("fit,mm", [("snug", 0.25), ("normal", 0.40), ("loose", 0.60)])
def test_clearance_maps_to_fit_preset(config_mod, fit, mm):
    d = _dispenser(config_mod, total_length_mm=406.4, fit=fit)
    assert d.clearance == pytest.approx(mm)
    assert d.clearance == pytest.approx(config_mod.FIT_PRESETS[fit])


def test_joint_reserve_clip_is_zero(config_mod):
    joint = config_mod.CanJointConfig(style="clip")
    d = _dispenser(config_mod, total_length_mm=406.4, joint=joint)
    assert d.joint_reserve_z == 0.0


def test_joint_reserve_dovetail_is_length_z(config_mod):
    d = _dispenser(config_mod, total_length_mm=406.4)
    assert d.joint_reserve_z == pytest.approx(d.joint.length_z)
