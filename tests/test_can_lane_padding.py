"""Fast tests for the can dispenser's lane padding (``--lane-padding``) and
the 3 deg default floor slope.

The user's 1/4-scale prints were snug; a dented or bulged can could jam. The
lane padding is a design allowance (mm per side at full size, default 1.5)
that is SEPARATE from the fit clearance: it scales truly with ``--scale`` (no
printable-minimum clamp) while the clearance is printer tolerance and stays
full-size. It widens the lane on both sides, raises the channel once (above
the can) and never touches the roll-axis pitch. Pure configs only; never
reads ``samples/``.
"""
import pytest

from bingrid.cans import PRESETS
from bingrid.config import (
    FIT_PRESETS,
    FRONT_OPENING_MARGIN,
    LANE_PADDING_DEFAULT,
    LANE_PADDING_MAX_FRACTION,
    CanDispenserConfig,
)


def _parse(app_mod, argv):
    import bingrid.cli.generators  # noqa: F401  ensure registration

    return app_mod._build_top_parser().parse_args(["can", *argv])


def _cfg(app_mod, *argv):
    import bingrid.cli.generators.can as can

    return can.build_config(_parse(app_mod, list(argv)))


def _can():
    import bingrid.cli.generators.can as can

    return can


# --- option parse / default / validation ------------------------------------

def test_lane_padding_default(app_mod):
    assert LANE_PADDING_DEFAULT == 1.5
    args = _parse(app_mod, ["--total-length", "16in"])
    assert args.lane_padding == pytest.approx(1.5)
    assert _cfg(app_mod, "--total-length", "16in").lane_padding == 1.5
    opt = next(o for o in _can().SPEC.options if o.dest == "lane_padding")
    assert opt.flag == "--lane-padding"
    assert opt.type.name == "FLOAT"
    assert opt.default == LANE_PADDING_DEFAULT
    assert "(default: 1.5)" in opt.help


def test_lane_padding_parses(app_mod):
    assert _cfg(app_mod, "--total-length", "16in",
                "--lane-padding", "2.25").lane_padding == pytest.approx(2.25)
    zero = _cfg(app_mod, "--total-length", "16in", "--lane-padding", "0")
    assert zero.lane_padding == 0.0
    assert zero.lane_width == pytest.approx(115.0 + 2 * 0.4)


@pytest.mark.parametrize("value,needle", [
    ("-0.5", "error: --lane-padding must be >= 0 mm"),
    ("-1", "error: --lane-padding must be >= 0 mm"),
    ("16.6", "error: --lane-padding 16.6 mm is too large for a 66 mm can "
             "(max 16.5 mm = 0.25 x the diameter); lower --lane-padding"),
    ("40", "error: --lane-padding 40 mm is too large for a 66 mm can"),
])
def test_lane_padding_rejects(app_mod, tmp_path, capsys, value, needle):
    rc = app_mod.main(["can", "--total-length", "16in",
                       "--lane-padding", value, "--no-input",
                       "--output-dir", str(tmp_path)])
    assert rc == 2
    assert needle in capsys.readouterr().out
    assert not list(tmp_path.iterdir())


def test_lane_padding_limit_is_inclusive():
    d = CanDispenserConfig(can_dia=66.0, can_length=115.0,
                           total_length_mm=406.4,
                           lane_padding=LANE_PADDING_MAX_FRACTION * 66.0)
    assert d.lane_padding == pytest.approx(16.5)
    with pytest.raises(ValueError, match="^--lane-padding must be >= 0 mm$"):
        CanDispenserConfig(can_dia=66.0, can_length=115.0,
                           total_length_mm=406.4, lane_padding=float("nan"))


# --- formulas ----------------------------------------------------------------

@pytest.mark.parametrize("fit", list(FIT_PRESETS))
@pytest.mark.parametrize("pad", [0.0, 1.5, 3.0])
def test_lane_formulas_include_padding(fit, pad):
    d = CanDispenserConfig(can_dia=78.0, can_length=126.0,
                           total_length_mm=406.4, fit=fit, lane_padding=pad)
    c = FIT_PRESETS[fit]
    # Width: both sides. Height: once (the can rests on the floor). Roll
    # axis: none.
    assert d.lane_width == pytest.approx(126.0 + 2 * (c + pad))
    assert d.lane_bore == pytest.approx(78.0 + 2 * c + pad)
    assert d.outer_width == pytest.approx(d.lane_width + 2 * d.wall)
    assert d.pitch_x == pytest.approx(78.0 + c)
    assert d.front_opening_required == pytest.approx(
        78.0 + c + pad + FRONT_OPENING_MARGIN)


@pytest.mark.parametrize("scale,pad", [("1/4", 0.375), ("0.5", 0.75),
                                       ("1", 1.5)])
def test_padding_scales_truly_clearance_full_size(app_mod, scale, pad):
    cfg = _cfg(app_mod, "--type", "chunky", "--total-length", "16in",
               "--scale", scale)
    s = {"1/4": 0.25, "0.5": 0.5, "1": 1.0}[scale]
    assert cfg.lane_padding == pytest.approx(pad)
    assert cfg.clearance == pytest.approx(0.40)  # printer tolerance, unscaled
    assert cfg.lane_width == pytest.approx(126.0 * s + 2 * (0.40 + pad))
    assert cfg.lane_bore == pytest.approx(78.0 * s + 2 * 0.40 + pad)
    # 1/4: 0.375 padding + 0.40 clearance = 0.775 mm per side.
    if scale == "1/4":
        assert (cfg.lane_width - cfg.can_length) / 2 == pytest.approx(0.775)
        assert not any("padding" in a for a in cfg.adjustments)


def test_padding_has_no_printable_minimum_clamp(app_mod):
    # 0.2 mm full size -> 0.05 mm at 1/4: kept, not raised to any minimum.
    cfg = _cfg(app_mod, "--type", "chunky", "--total-length", "16in",
               "--scale", "1/4", "--lane-padding", "0.2")
    assert cfg.lane_padding == pytest.approx(0.05)
    assert cfg.layout.lane_padding == pytest.approx(0.2)


def test_padding_grows_cross_section_and_height():
    kw = dict(can_dia=78.0, can_length=126.0, total_length_mm=406.4)
    bare = CanDispenserConfig(**kw, lane_padding=0.0)
    pad = CanDispenserConfig(**kw, lane_padding=1.5)
    assert pad.outer_width - bare.outer_width == pytest.approx(3.0)
    assert pad.outer_height - bare.outer_height == pytest.approx(1.5)
    assert pad.shelf_height >= bare.shelf_height + 1.5 - 1e-9


# --- default slope -----------------------------------------------------------

def test_default_slope_is_three_degrees(app_mod):
    assert CanDispenserConfig(can_dia=66.0, can_length=115.0,
                              total_length_mm=406.4).slope_deg == 3.0
    assert _parse(app_mod, ["--total-length", "16in"]).slope_deg == 3.0
    assert _cfg(app_mod, "--total-length", "16in").slope_deg == 3.0
    # 2 deg is still available.
    assert _cfg(app_mod, "--total-length", "16in",
                "--slope-deg", "2").slope_deg == 2.0


@pytest.mark.parametrize("value", ["0", "30", "-1"])
def test_slope_validation_unchanged(app_mod, value):
    with pytest.raises(ValueError, match=r"open range \(0, 30\)"):
        _cfg(app_mod, "--total-length", "16in", "--slope-deg", value)


# --- front opening invariant includes the padding ----------------------------

SWEEP = [
    (name, length, scale)
    for name in PRESETS
    for length in ("16in", "22in", "200")
    for scale in ("1", "0.25")
]


@pytest.mark.parametrize("name,length,scale", SWEEP)
def test_front_opening_includes_padding(app_mod, name, length, scale):
    cfg = _cfg(app_mod, "--type", name, "--total-length", length,
               "--scale", scale)
    pad = LANE_PADDING_DEFAULT * float(scale)
    assert cfg.lane_padding == pytest.approx(pad)
    need = cfg.can_dia + cfg.clearance + pad + FRONT_OPENING_MARGIN
    assert cfg.front_opening_required == pytest.approx(need)
    assert cfg.front_opening_z >= need - 1e-9


@pytest.mark.parametrize("pad", ["0", "3", "6"])
def test_front_opening_grows_with_padding(app_mod, pad):
    cfg = _cfg(app_mod, "--type", "soda", "--total-length", "200",
               "--lane-padding", pad)
    need = 66.0 + 0.4 + float(pad) + FRONT_OPENING_MARGIN
    assert cfg.front_opening_z >= need - 1e-9


# --- capacity ----------------------------------------------------------------

@pytest.mark.parametrize("name", list(PRESETS))
@pytest.mark.parametrize("length", ["16in", "22in", "200"])
def test_capacity_unchanged_by_padding(app_mod, name, length):
    # No roll-axis padding: pitch_x and therefore capacity do not move.
    bare = _cfg(app_mod, "--type", name, "--total-length", length,
                "--lane-padding", "0")
    pad = _cfg(app_mod, "--type", name, "--total-length", length)
    assert pad.pitch_x == pytest.approx(bare.pitch_x)
    assert pad.capacity == bare.capacity
    assert pad.segment_count == bare.segment_count


def test_capacity_16in_chunky(app_mod):
    assert _cfg(app_mod, "--type", "chunky", "--total-length",
                "16in").capacity == 5
    assert _cfg(app_mod, "--type", "chunky", "--total-length", "16in",
                "--scale", "1/4").capacity == 5


# --- summary -----------------------------------------------------------------

def test_summary_full_size_padding_line(app_mod):
    cfg = _cfg(app_mod, "--type", "chunky", "--total-length", "16in")
    lines = _can().summary(cfg, []).splitlines()
    assert ("  lane padding 1.5 mm/side + fit 0.40 -> lane width 129.80 mm, "
            "lane bore 80.30 mm") in lines


def test_summary_scaled_padding_line(app_mod):
    cfg = _cfg(app_mod, "--type", "chunky", "--total-length", "16in",
               "--scale", "1/4")
    lines = _can().summary(cfg, []).splitlines()
    assert ("  lane padding 1.5 mm/side (0.375 at 1/4 scale) + fit 0.40 -> "
            "lane width 33.05 mm, lane bore 20.68 mm") in lines


def test_test_can_is_not_padded(app_mod):
    from bingrid.config import can_test_dims

    cfg = _cfg(app_mod, "--type", "chunky", "--total-length", "16in",
               "--scale", "1/4", "--test-can")
    dims = can_test_dims(cfg)
    assert dims.dia == pytest.approx(19.5)
    assert dims.length == pytest.approx(31.5)
