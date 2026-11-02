"""Fast tests for the can dispenser's front opening (lift the can out).

The user's 1/4-scale 16in chunky print with the ``--test-can`` cylinder
showed the can could not pass the front: the gap from the front-lip top to
the roof underside was smaller than the can. These pure-config tests pin the
fix: the ``LIP_FRACTION = 0.20`` rule, the ``front_opening_z >= can_dia +
clearance + lane_padding + FRONT_OPENING_MARGIN`` invariant with the shelf
auto-grow, and ``--lip-height``. Measures only our own configs; never reads ``samples/``.
"""
import math

import pytest

from bingrid.cans import PRESETS
from bingrid.config import (
    FRONT_OPENING_MARGIN,
    LANE_PADDING_DEFAULT,
    LIP_FRACTION,
    CanDispenserConfig,
    channel_top_z,
    floor_top_z,
    scaled_can_config,
)


def _parse(app_mod, argv):
    import bingrid.cli.generators  # noqa: F401  ensure registration

    return app_mod._build_top_parser().parse_args(["can", *argv])


def _cfg(app_mod, *argv):
    import bingrid.cli.generators.can as can

    return can.build_config(_parse(app_mod, list(argv)))


def _lip_top(cfg):
    return floor_top_z(cfg, 0.0, 0.0) + cfg.front_lip_z


def test_lip_fraction_and_retention_physics():
    assert LIP_FRACTION == 0.20
    # A can resting against a lip of height h = 0.20 dia = 0.4 r only climbs
    # it once the slope passes arccos(1 - h / r) = arccos(0.6) ~= 53 deg: far
    # above the 3 deg default and the 30 deg max slope (it was ~45 deg at the
    # previous 0.15), so the lip retains.
    climb = math.degrees(math.acos(1 - 2 * LIP_FRACTION))
    assert climb == pytest.approx(53.1, abs=0.1)
    assert climb > 30


SWEEP = [
    (name, length, scale)
    for name in PRESETS
    for length in ("16in", "22in", "200")
    for scale in ("1", "0.25", "0.1")
]


@pytest.mark.parametrize("name,length,scale", SWEEP)
def test_front_opening_invariant_sweep(app_mod, name, length, scale):
    try:
        cfg = _cfg(app_mod, "--type", name, "--total-length", length,
                   "--scale", scale)
    except ValueError as exc:
        # Only a 1/10 miniature may be unbuildable (its own guards).
        assert scale == "0.1", exc
        pytest.skip(f"not buildable at --scale 0.1: {exc}")
    # The padding is folded in at scale (x S, no clamp); the clearance and
    # the margin stay full-size.
    pad = LANE_PADDING_DEFAULT * float(scale)
    assert cfg.lane_padding == pytest.approx(pad)
    need = cfg.can_dia + cfg.clearance + pad + FRONT_OPENING_MARGIN
    assert cfg.front_opening_required == pytest.approx(need)
    assert cfg.front_opening_z >= need - 1e-9
    # On these shelves the roof is the lowest solid over the front path.
    assert cfg.front_opening_z == pytest.approx(
        channel_top_z(cfg) - _lip_top(cfg))
    # The growth is exactly the shortfall, never more.
    if cfg.front_opening_extra > 0:
        assert cfg.front_opening_z == pytest.approx(need)
    assert cfg.shelf_height == pytest.approx(
        cfg._shelf_height_base + cfg.front_opening_extra)
    # Lane clearance >= lane_bore everywhere still (growth only adds).
    back_floor = floor_top_z(cfg, (cfg.segment_count - 1) * cfg.slope_rise_x,
                             cfg.seg_length)
    assert channel_top_z(cfg) - back_floor >= cfg.lane_bore - 1e-9


@pytest.mark.parametrize("length,scale,lip,opening,grow,height", [
    ("16in", "1", 15.6, 86.00, 0.0, 108.00),
    ("16in", "1/4", 3.9, 22.10, 0.0, 28.80),
])
def test_front_opening_chunky_numbers(app_mod, length, scale, lip, opening,
                                      grow, height):
    cfg = _cfg(app_mod, "--type", "chunky", "--total-length", length,
               "--scale", scale)
    assert cfg.front_lip_z == pytest.approx(lip, abs=0.01)
    assert cfg.front_opening_z == pytest.approx(opening, abs=0.01)
    assert cfg.front_opening_extra == pytest.approx(grow, abs=0.01)
    assert cfg.shelf_height == pytest.approx(height, abs=0.01)


def test_soda_single_piece_auto_grows(app_mod):
    cfg = _cfg(app_mod, "--type", "soda", "--total-length", "200")
    assert cfg.segment_count == 1
    assert cfg.front_lip_z == pytest.approx(13.2)
    assert cfg.front_opening_extra == pytest.approx(3.32, abs=0.01)
    assert cfg.front_opening_z == pytest.approx(66.0 + 0.4 + 1.5 + 1.0)
    assert cfg.shelf_height == pytest.approx(88.50, abs=0.01)


def test_old_lip_fraction_reproduces_the_bug(app_mod):
    # The old 0.30 rule (23.4 mm lip on a 78 mm chunky can), scaled 1/4: the
    # un-grown opening is 18.72 mm, under the 19.5 mm test can (+ 0.4 mm
    # clearance) -- the user's stuck test can. The invariant now grows the
    # shelf by exactly the shortfall instead. (Pinned to that print's 2 deg
    # slope with no lane padding.)
    old = _cfg(app_mod, "--type", "chunky", "--total-length", "16in",
               "--scale", "1/4", "--lip-height", str(78.0 * 0.30),
               "--slope-deg", "2", "--lane-padding", "0")
    assert old.front_lip_z == pytest.approx(5.85)
    stuck = old._front_opening(old._shelf_height_base)
    assert stuck == pytest.approx(18.72, abs=0.01)
    assert stuck < old.can_dia + old.clearance
    assert old.front_opening_extra == pytest.approx(
        old.front_opening_required - stuck)
    assert old.front_opening_z == pytest.approx(old.front_opening_required)
    # Full size the old lip left 69.6 mm for a 78 mm can.
    full = _cfg(app_mod, "--type", "chunky", "--total-length", "16in",
                "--lip-height", "23.4", "--slope-deg", "2",
                "--lane-padding", "0")
    assert full._front_opening(full._shelf_height_base) == pytest.approx(
        69.59, abs=0.01)


def test_split_shelf_grows_together(app_mod):
    cfg = _cfg(app_mod, "--type", "chunky", "--total-length", "22in",
               "--lip-height", "30")
    assert cfg.segment_count == 3
    assert cfg.front_opening_extra > 0
    assert cfg.front_opening_z == pytest.approx(cfg.front_opening_required)
    # One shared shelf_height for every piece (flat top, still stacks).
    assert cfg.shelf_height == pytest.approx(
        cfg.outer_height + 2 * cfg.slope_rise_x + cfg.top_pad_extra
        + cfg.front_opening_extra)


def test_top_pad_counts_when_it_reaches_the_front_path():
    # A short split piece whose male top pad overhangs the lead-can path:
    # front_opening_z measures to the pad bottom, and the growth covers it.
    cfg = CanDispenserConfig(can_dia=150.0, can_length=60.0,
                             total_length_mm=320.0, finger_cutout=False)
    assert cfg.segment_count == 2
    x_end = cfg.front_lip_base_x + cfg.lane_bore
    assert x_end > cfg.seg_length - cfg.joint.cap - cfg.top_pad
    assert cfg._front_overhead_drop() > 0
    assert cfg.front_opening_z == pytest.approx(
        channel_top_z(cfg) - cfg._front_overhead_drop() - _lip_top(cfg))
    assert cfg.front_opening_z >= cfg.front_opening_required - 1e-9


# --- --lip-height ------------------------------------------------------------

def test_lip_height_parses_and_scales(app_mod):
    cfg = _cfg(app_mod, "--type", "chunky", "--total-length", "16in",
               "--lip-height", "20")
    assert cfg.front_lip_z == pytest.approx(20.0)
    q = _cfg(app_mod, "--type", "chunky", "--total-length", "16in",
             "--lip-height", "20", "--scale", "1/4")
    assert q.front_lip_z == pytest.approx(5.0)
    # The printable-minimum clamp still applies under --scale. (A 2 mm lip
    # makes the full-size finger notch too tall for its open-front guard.)
    tiny = _cfg(app_mod, "--type", "chunky", "--total-length", "16in",
                "--lip-height", "2", "--scale", "1/4", "--no-finger-cutout")
    assert tiny.front_lip_z == pytest.approx(1.5)
    assert "front lip 0.5 -> 1.5 mm (MIN_FRONT_LIP)" in tiny.adjustments


def test_lip_height_default_is_auto(app_mod):
    args = _parse(app_mod, ["--total-length", "16in"])
    assert args.lip_height is None


@pytest.mark.parametrize("value,needle", [
    ("0", "error: --lip-height must be positive"),
    ("-3", "error: --lip-height must be positive"),
    ("39", "error: --lip-height 39 mm must be below the can radius (39 mm); "
           "a taller lip traps the can"),
    ("50", "error: --lip-height 50 mm must be below the can radius (39 mm)"),
])
def test_lip_height_rejects(app_mod, tmp_path, capsys, value, needle):
    rc = app_mod.main(["can", "--type", "chunky", "--total-length", "16in",
                       "--lip-height", value, "--no-input",
                       "--output-dir", str(tmp_path)])
    assert rc == 2
    assert needle in capsys.readouterr().out
    assert not list(tmp_path.iterdir())


def test_lip_height_auto_grow(app_mod):
    cfg = _cfg(app_mod, "--type", "chunky", "--total-length", "16in",
               "--lip-height", "30")
    base = cfg._front_opening(cfg._shelf_height_base)
    assert base == pytest.approx(78.8 + 1.5 + 2 * cfg.slope_rise_x - 30.0)
    assert cfg.front_opening_extra == pytest.approx(
        cfg.front_opening_required - base)
    assert cfg.front_opening_z == pytest.approx(80.9)
    import bingrid.cli.generators.can as can
    lines = can.summary(cfg, []).splitlines()
    assert any(
        ln.startswith("  front opening 80.9 mm for a 79.9 mm can + clearance "
                      "+ padding (lip 30.0 mm") and "shelf raised 9.30 mm" in ln
        for ln in lines)


def test_auto_grow_counts_in_the_height_guard():
    # Fits the plate before the growth, too tall after it.
    kw = dict(can_dia=160.0, can_length=60.0, total_length_mm=200.0,
              finger_cutout=False)
    ok = CanDispenserConfig(**kw)
    assert ok._shelf_height_base < ok.plate.usable_min
    with pytest.raises(ValueError, match="dispenser too tall for the plate"):
        CanDispenserConfig(**kw, lip_height=74.9)
