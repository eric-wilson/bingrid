"""Fast tests for ``bingrid can --scale`` (working-miniature prototypes).

Pure config + CLI string tests (no CadQuery solids). The layout (segment
count, seams, capacity) comes from the full-size config; every dimension is
x S with printable minimums applied; clearances stay full-size. Measures only
our own configs and output; never reads ``samples/``.
"""
import math
from pathlib import Path

import pytest

from bingrid.config import (
    FIT_PRESETS,
    MIN_DETENT_DEPTH,
    MIN_DETENT_DIA,
    MIN_DOVETAIL_DEPTH,
    MIN_DOVETAIL_FLARE,
    MIN_DOVETAIL_WIDTH,
    MIN_FRONT_LIP,
    MIN_PATTERN_CELL,
    MIN_PRINT_WALL,
    MIN_STACK_LIP,
    MIN_TOP_TAB,
    CanDispenserConfig,
    ScaledCanDispenserConfig,
    hex_min_gap,
    hex_web_for,
    parse_scale,
    scaled_can_config,
    side_pattern_cell_count,
)


def _can():
    import bingrid.cli.generators.can as m

    return m


def _parse(app_mod, argv):
    import bingrid.cli.generators  # noqa: F401  ensure registration

    return app_mod._build_top_parser().parse_args(["can", *argv])


def _cfg(app_mod, *argv):
    return _can().build_config(_parse(app_mod, list(argv)))


def _full(app_mod, *argv):
    """The full-size layout config for the same argv (no --scale)."""
    return _cfg(app_mod, *argv)


# --- parse_scale -----------------------------------------------------------

@pytest.mark.parametrize(
    "text,value",
    [("0.25", 0.25), ("1/4", 0.25), (" 1 / 4 ", 0.25), ("1", 1.0),
     ("0.2500", 0.25), ("0.12500", 0.125), ("1/3", 1 / 3), (".5", 0.5)],
)
def test_parse_scale_accepts(text, value):
    assert parse_scale(text) == pytest.approx(value)


@pytest.mark.parametrize(
    "text",
    ["0", "-0.5", "1.5", "1/0", "abc", "nan", "inf", "2/1", "99999/100000",
     "", "1/4in"],
)
def test_parse_scale_rejects(text):
    with pytest.raises(ValueError, match=r"--scale: must be a number or "
                                         r"fraction in \(0, 1\]"):
        parse_scale(text)


def test_parse_scale_rejects_too_many_digits():
    with pytest.raises(ValueError, match="at most 4 significant digits"):
        parse_scale("0.33333")


@pytest.mark.parametrize("bad", ["0", "abc", "1/0", "1.5"])
def test_cli_bad_scale_exits_2(app_mod, tmp_path, capsys, bad):
    rc = app_mod.main(["can", "--total-length", "16in", "--scale", bad,
                       "--no-input", "--output-dir", str(tmp_path)])
    assert rc == 2
    out = capsys.readouterr().out
    assert "error: --scale: must be a number or fraction in (0, 1]" in out
    assert not list(tmp_path.glob("*.stl"))


def test_cli_scale_too_many_digits_exits_2(app_mod, tmp_path, capsys):
    rc = app_mod.main(["can", "--total-length", "16in", "--scale", "0.33333",
                       "--no-input", "--output-dir", str(tmp_path)])
    assert rc == 2
    assert "at most 4 significant digits" in capsys.readouterr().out


def test_scale_option_schema():
    opt = next(o for o in _can().SPEC.options if o.dest == "scale")
    assert opt.flag == "--scale"
    assert opt.type.name == "STR"
    assert opt.default == "1"


# --- S = 1 is the unchanged full-size build ---------------------------------

def test_scale_one_is_identity(app_mod):
    plain = _cfg(app_mod, "--total-length", "16in")
    one = _cfg(app_mod, "--total-length", "16in", "--scale", "1")
    assert type(one) is CanDispenserConfig
    assert one == plain
    full = CanDispenserConfig(can_dia=66.0, can_length=115.0,
                              total_length_mm=406.4)
    assert scaled_can_config(full, 1.0) is full


def test_scale_one_name_and_summary_unchanged(app_mod, gridfinity):
    plain = _cfg(app_mod, "--total-length", "16in")
    one = _cfg(app_mod, "--total-length", "16in", "--scale", "1/1")
    e = gridfinity.ModelExporter("/tmp")
    assert e.can_default_name(one) == e.can_default_name(plain) == \
        "can_soda_406mm"
    assert _can().summary(one, []) == _can().summary(plain, [])
    assert "prototype" not in _can().summary(one, [])


# --- layout at full size ----------------------------------------------------

@pytest.mark.parametrize(
    "argv,count",
    [(("--total-length", "16in"), 2),
     (("--total-length", "22in"), 3),
     (("--type", "chunky", "--total-length", "16in"), 2)],
)
def test_scaled_keeps_full_size_segment_count(app_mod, argv, count):
    full = _full(app_mod, *argv)
    cfg = _cfg(app_mod, *argv, "--scale", "0.25")
    assert isinstance(cfg, ScaledCanDispenserConfig)
    assert cfg.layout == full
    assert full.segment_count == cfg.segment_count == count
    assert cfg.seg_length == pytest.approx(full.seg_length * 0.25)
    assert cfg.slope_deg == full.slope_deg == 3.0
    full_bases = [s.floor_base_z for s in _can().make_segments(full)]
    bases = [s.floor_base_z for s in _can().make_segments(cfg)]
    assert len(bases) == count
    assert bases == pytest.approx([b * 0.25 for b in full_bases])


def test_slope_angle_unchanged_rise_scales(app_mod):
    full = _full(app_mod, "--total-length", "16in", "--slope-deg", "3")
    cfg = _cfg(app_mod, "--total-length", "16in", "--slope-deg", "3",
               "--scale", "0.25")
    assert cfg.slope_deg == 3.0
    assert cfg.slope_rise_x == pytest.approx(full.slope_rise_x * 0.25)
    assert math.degrees(math.atan(cfg.slope_rise_x / cfg.seg_length)) == \
        pytest.approx(3.0)


# --- scaling, clamps, clearances -------------------------------------------

def test_unclamped_dims_scale_by_s(app_mod):
    full = _full(app_mod, "--total-length", "16in")
    cfg = _cfg(app_mod, "--total-length", "16in", "--scale", "0.25")
    assert cfg.can_dia == pytest.approx(full.can_dia * 0.25)
    assert cfg.can_length == pytest.approx(full.can_length * 0.25)
    assert cfg.total_length == pytest.approx(full.total_length * 0.25)
    assert cfg.front_lip_z == pytest.approx(full.front_lip_z * 0.25)
    assert cfg.pattern_cell == pytest.approx(full.pattern_cell * 0.25)


def test_clamped_values_meet_minimums_and_are_reported(app_mod):
    cfg = _cfg(app_mod, "--total-length", "16in", "--scale", "0.25")
    j = cfg.joint
    assert cfg.wall == pytest.approx(MIN_PRINT_WALL)
    assert cfg.top_rail >= MIN_PRINT_WALL
    assert cfg.front_lip_base_x >= MIN_PRINT_WALL
    assert cfg.stack_lip >= MIN_STACK_LIP
    assert cfg.stack_recess > cfg.stack_lip
    assert cfg.floor_slab - cfg.stack_recess >= MIN_PRINT_WALL - 1e-9
    assert cfg.pattern_wall >= MIN_PRINT_WALL
    assert cfg.pattern_cell >= MIN_PATTERN_CELL
    assert cfg.front_lip_z >= MIN_FRONT_LIP
    assert j.connector.width >= MIN_DOVETAIL_WIDTH
    assert j.connector.depth >= MIN_DOVETAIL_DEPTH
    assert j.connector.flare >= MIN_DOVETAIL_FLARE
    assert j.cap > j.connector.depth
    assert j.detent_dia >= MIN_DETENT_DIA
    assert j.detent_depth >= MIN_DETENT_DEPTH
    assert cfg.joint_tab_height >= j.detent_dia
    assert cfg.stack_inset >= cfg.wall + cfg.clearance + MIN_PRINT_WALL - 1e-9
    assert cfg.adjustments == (
        "wall 0.5 -> 0.8 mm (MIN_PRINT_WALL)",
        "stack lip 0.5 -> 0.8 mm (MIN_STACK_LIP)",
        "stack inset 1 -> 2 mm (wall + clearance + MIN_PRINT_WALL)",
        "pattern border 0.5 -> 0.8 mm (MIN_PRINT_WALL)",
        "hex web 0.5 -> 0.8 mm (MIN_PRINT_WALL, measured rib)",
        "dovetail width 3.5 -> 6 mm (MIN_DOVETAIL_WIDTH)",
        "dovetail depth 1.25 -> 2 mm (MIN_DOVETAIL_DEPTH)",
        "dovetail flare 0.5 -> 1 mm (MIN_DOVETAIL_FLARE)",
        "joint cap 1.5 -> 2.8 mm (dovetail depth + MIN_PRINT_WALL)",
        "detent dia 1 -> 1.5 mm (MIN_DETENT_DIA)",
        "detent depth 0.25 -> 0.4 mm (MIN_DETENT_DEPTH)",
        "top pad 1.5 -> 2.4 mm (MIN_TOP_TAB + clearance)",
    )
    assert cfg.top_pad == pytest.approx(MIN_TOP_TAB + cfg.clearance)
    assert cfg.top_tab_height >= MIN_TOP_TAB - 1e-9


@pytest.mark.parametrize("fit", ["snug", "normal", "loose"])
def test_clearances_unscaled(app_mod, fit):
    # Stacking stays on: its recess keeps the joint slab thick enough for the
    # tab guard at every fit (--no-stack at 0.25 and 2 deg needs --fit snug).
    cfg = _cfg(app_mod, "--total-length", "16in", "--fit", fit,
               "--scale", "0.25")
    c = FIT_PRESETS[fit]
    assert cfg.clearance == c
    assert cfg.joint.connector.clearance == c
    # The lane padding scales truly (x S, no clamp) on top of the full-size
    # clearance: 1.5 * 0.25 = 0.375 mm per side.
    pad = 0.375
    assert cfg.lane_padding == pytest.approx(pad)
    assert cfg.lane_bore == pytest.approx(cfg.can_dia + 2 * c + pad)
    assert cfg.lane_width == pytest.approx(cfg.can_length + 2 * (c + pad))
    assert cfg.stack_recess == pytest.approx(cfg.stack_lip + c)


def test_front_lip_capped_at_can_radius_reported(app_mod):
    # A 2.6 mm test can is too small for a bordered finger notch
    # (axis guard), so this lip-clamp check turns it off.
    cfg = _cfg(app_mod, "--total-length", "200", "--scale", "0.04",
               "--no-finger-cutout")
    assert cfg.front_lip_z == pytest.approx(cfg.can_dia / 2.0)
    assert ("front lip 0.53 -> 1.32 mm (MIN_FRONT_LIP 1.5, capped at can "
            "radius)") in cfg.adjustments


# --- hex web / pattern cells -----------------------------------------------

def test_hex_web_for_min_cell():
    # True honeycomb: the measured rib IS the web, so the clamp lands exactly
    # on MIN_PRINT_WALL (the old mismatched lattice needed 1.41 mm).
    assert hex_web_for(3.0) == pytest.approx(MIN_PRINT_WALL)
    for vertex in ("x", "z"):
        assert hex_min_gap(3.0, 0.8, vertex) == pytest.approx(0.8)
        assert hex_min_gap(3.0, 0.79, vertex) < MIN_PRINT_WALL


@pytest.mark.parametrize("scale", ["0.25", "0.1"])
def test_scaled_hex_rib_meets_min_wall(app_mod, scale):
    cfg = _cfg(app_mod, "--total-length", "16in", "--scale", scale)
    assert hex_min_gap(cfg.pattern_cell, cfg.pattern_web) >= \
        MIN_PRINT_WALL - 1e-9


@pytest.mark.parametrize("pattern", ["hex", "slots"])
@pytest.mark.parametrize(
    "argv",
    [("--total-length", "16in", "--scale", "0.25"),
     ("--total-length", "22in", "--scale", "0.25"),
     ("--type", "chunky", "--total-length", "16in", "--scale", "0.25"),
     ("--total-length", "16in", "--scale", "0.1")],
)
def test_every_segment_cuts_cells(app_mod, argv, pattern):
    # (The finger notch ends at the lead can's centre, so even the ~20 mm
    # x0.1 front piece keeps a full-border slot behind it.)
    cfg = _cfg(app_mod, *argv, "--side-pattern", pattern)
    assert cfg.side_pattern == pattern
    counts = [side_pattern_cell_count(cfg, i)
              for i in range(cfg.segment_count)]
    assert all(n >= 1 for n in counts), counts


# (0.065 is the largest of these that fits 0 hexes: with the true honeycomb's
# 0.8 mm web one cell fits at 0.07, where the old 1.41 mm web fit none.)
@pytest.mark.parametrize("scale", ["0.055", "0.065"])
def test_tiny_single_piece_falls_back_to_solid_reported(app_mod, scale):
    cfg = _cfg(app_mod, "--total-length", "200", "--scale", scale)
    assert cfg.segment_count == 1
    assert cfg.side_pattern == "solid"
    assert any(a.startswith("side pattern hex -> solid")
               for a in cfg.adjustments)
    assert "side pattern solid" in _can().summary(cfg, [])


def test_tiny_single_piece_slots_keep_cells(app_mod):
    # Without the finger notch, the slot next to the single-piece wedge lip
    # is suppressed (wedge keepout) and the other one is kept.
    cfg = _cfg(app_mod, "--total-length", "200", "--scale", "0.05",
               "--side-pattern", "slots", "--no-finger-cutout")
    assert cfg.side_pattern == "slots"
    assert side_pattern_cell_count(cfg, 0) == 1


def test_tiny_single_piece_finger_notch_does_not_fit_x005(app_mod, tmp_path,
                                                         capsys):
    # At x0.05 (a 3.3 mm can) the clamped lip + border leave no finger notch
    # below the can's axis: the actionable exit 2, never a silent drop.
    rc = app_mod.main(["can", "--total-length", "200", "--scale", "0.05",
                       "--side-pattern", "slots", "--no-input",
                       "--output-dir", str(tmp_path)])
    assert rc == 2
    assert ("error: --scale 0.05: finger cutout does not fit this can/shelf; "
            "use --no-finger-cutout; or raise --scale") in \
        capsys.readouterr().out


def test_tiny_single_piece_slots_finger_notch_falls_back_to_solid(app_mod):
    # The default (shallow) notch keeps a slot at x0.06; a deep
    # --finger-depth leaves no slot a full border: the reported solid
    # fallback, never a silent drop.
    cfg = _cfg(app_mod, "--total-length", "200", "--scale", "0.06",
               "--side-pattern", "slots")
    assert cfg.side_pattern == "slots"
    cfg = _cfg(app_mod, "--total-length", "200", "--scale", "0.06",
               "--side-pattern", "slots", "--finger-depth", "70")
    assert cfg.side_pattern == "solid"
    assert cfg.adjustments[-1].startswith("side pattern slots -> solid")


# --- guards re-checked at scaled dims ---------------------------------------

def test_tab_guard_at_tiny_scale_exits_2(app_mod, tmp_path, capsys):
    rc = app_mod.main(["can", "--total-length", "16in", "--scale", "0.05",
                       "--no-input", "--output-dir", str(tmp_path)])
    assert rc == 2
    assert ("error: --scale 0.05: slope too shallow for the dovetail joint; "
            "raise --slope-deg; or raise --scale") in capsys.readouterr().out


def test_dovetail_fit_guard_exits_2(app_mod, tmp_path, capsys):
    rc = app_mod.main(["can", "--total-length", "16in", "--scale", "0.05",
                       "--slope-deg", "10", "--no-input",
                       "--output-dir", str(tmp_path)])
    assert rc == 2
    assert ("error: --scale 0.05: dovetail joint does not fit the scaled "
            "cross-section; or raise --scale") in capsys.readouterr().out


def test_dovetail_fit_guard_skips_single_piece(app_mod):
    # 200 mm is one piece (no joint) -> the dovetail-fits guard never fires.
    # (x0.05 is too small for the finger notch, so it is off here.)
    cfg = _cfg(app_mod, "--total-length", "200", "--scale", "0.05",
               "--slope-deg", "10", "--no-finger-cutout")
    assert cfg.segment_count == 1


def test_no_stack_tab_guard_hint(app_mod, tmp_path, capsys):
    # At the 3 deg default the 1/4 --no-stack slab is thick enough; the old
    # 2 deg slope still trips the tab guard and shows the hint.
    rc = app_mod.main(["can", "--total-length", "16in", "--scale", "0.25",
                       "--no-stack", "--slope-deg", "2", "--no-input",
                       "--output-dir", str(tmp_path)])
    assert rc == 2
    out = capsys.readouterr().out
    assert "slope too shallow for the dovetail joint" in out
    assert ("or keep stacking on (its recess thickens the joint slab), or use "
            "--fit snug; or raise --scale") in out
    cfg = _cfg(app_mod, "--total-length", "16in", "--scale", "0.25",
               "--no-stack", "--slope-deg", "2", "--fit", "snug")
    assert cfg.segment_count == 2
    default = _cfg(app_mod, "--total-length", "16in", "--scale", "0.25",
                   "--no-stack")
    assert default.segment_count == 2


def test_full_size_layout_must_be_valid(app_mod, tmp_path, capsys):
    # The real shelf's plate guards still run (unscaled) before scaling.
    rc = app_mod.main(["can", "--total-length", "16in", "--plate", "140x95",
                       "--scale", "0.25", "--no-input",
                       "--output-dir", str(tmp_path)])
    assert rc == 2
    assert "dispenser cross-section does not fit the plate" in \
        capsys.readouterr().out


def test_gridfinity_base_rejected_when_scaled(app_mod, tmp_path, capsys):
    rc = app_mod.main(["can", "--total-length", "16in", "--gridfinity-base",
                       "--scale", "0.5", "--no-input",
                       "--output-dir", str(tmp_path)])
    assert rc == 2
    assert ("error: --gridfinity-base mates a full-size 42 mm baseplate and "
            "cannot be scaled; drop it or use --scale 1") in \
        capsys.readouterr().out


# --- summary + naming -------------------------------------------------------

def test_scaled_summary_lines(app_mod):
    cfg = _cfg(app_mod, "--total-length", "16in", "--scale", "1/4")
    text = _can().summary(cfg, [Path("a.stl")])
    lines = text.splitlines()
    assert lines[0] == ("Built can dispenser: soda (dia 66 x len 115 mm) -- "
                        "1/4-scale prototype")
    assert lines[1] == ("  1/4-scale prototype of a 406.4 mm shelf, 2 pieces "
                        "as at full size (layout computed at full size)")
    assert "capacity 6 cans" in lines[2]
    assert "capacity 5" not in text
    assert "lane holds 5 test cans of dia 16.5 mm" in lines[2]
    assert "printed: 2 segments @ 50.8 mm" in lines[2]
    assert lines[3].startswith("  slope 3 deg (unchanged by scale), side "
                               "pattern hex, joint: dovetail (snap-detent)")
    assert lines[4] == "  printable minimums applied:"
    assert "    wall 0.5 -> 0.8 mm (MIN_PRINT_WALL)" in lines
    assert "    detent dia 1 -> 1.5 mm (MIN_DETENT_DIA)" in lines
    assert ("  clearances kept full-size: 0.40 mm (fit normal: lane, dovetail, "
            "stack recess)") in lines
    assert ("  lane padding 1.5 mm/side (0.375 at 1/4 scale) + fit 0.40 -> "
            "lane width 30.30 mm, lane bore 17.68 mm") in lines
    assert lines[-1] == "  wrote a.stl"


def test_scaled_summary_non_unit_fraction_label(app_mod):
    cfg = _cfg(app_mod, "--total-length", "16in", "--scale", "0.3")
    assert "0.3x-scale prototype" in _can().summary(cfg, [])


def test_scaled_default_name_tag(app_mod, gridfinity):
    e = gridfinity.ModelExporter("/tmp")
    cfg = _cfg(app_mod, "--total-length", "16in", "--scale", "0.25")
    assert e.can_default_name(cfg) == "can_soda_406mm_scale0.25"
    third = _cfg(app_mod, "--total-length", "16in", "--scale", "1/3")
    assert e.can_default_name(third) == "can_soda_406mm_scale0.3333"
    ns = _cfg(app_mod, "--total-length", "16in", "--scale", "0.25",
              "--no-stack", "--fit", "snug")
    assert e.can_default_name(ns) == "can_soda_406mm_scale0.25_nostack"


def test_scaled_file_names(app_mod, gridfinity, monkeypatch):
    """build_and_export names every piece with the scale tag (no CadQuery:
    the builder and the exporter's export step are stubbed)."""
    can = _can()

    class FakeBuilder:
        def __init__(self, config):
            self.config = config

        def build_segment(self, seg):
            return seg

    poses = []

    class FakeExporter(gridfinity.ModelExporter):
        def can_print_orient(self, model, pose):
            poses.append(pose)
            return model

        def export(self, model, config, name):
            return [Path(f"{name}.stl")]

    monkeypatch.setattr(can, "CanDispenser", FakeBuilder)
    args = _parse(app_mod, ["--total-length", "16in", "--scale", "0.25"])
    cfg = can.build_config(args)
    paths = can.build_and_export(cfg, args, FakeExporter("/tmp"))
    assert [p.name for p in paths] == [
        "can_soda_406mm_scale0.25_seg1of2.stl",
        "can_soda_406mm_scale0.25_seg2of2.stl",
        "can_soda_406mm_scale0.25.drawing.md",
    ]
    # Each piece is posed on end: front on its open front, back on its wall.
    assert [p.up for p in poses] == ["+X", "-X"]
