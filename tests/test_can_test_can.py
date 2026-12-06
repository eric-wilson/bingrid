"""Fast tests for ``bingrid can --test-can`` (the printable test can).

Pure config + CLI string tests (no CadQuery solids): the flag parses and is
off by default, the file is named ``<base>_testcan``, the test can is EXACTLY
the (scaled) can (no printable-minimum clamp, no clearance) and the summary
reports it with the lane's hold count. Never reads ``samples/``.
"""
from pathlib import Path
from types import SimpleNamespace

import pytest

from bingrid.config import (
    TEST_CAN_CHAMFER,
    TEST_CAN_CHAMFER_MAX_FRACTION,
    can_test_dims,
)


def _can():
    import bingrid.cli.generators.can as m
    return m


def _parse(app_mod, argv):
    import bingrid.cli.generators  # noqa: F401  ensure registration
    return app_mod._build_top_parser().parse_args(["can", *argv])


def _cfg(app_mod, *argv):
    return _can().build_config(_parse(app_mod, list(argv)))


CHUNKY_Q = ("--type", "chunky", "--total-length", "16in", "--scale", "1/4")
SODA = ("--type", "soda", "--total-length", "16in")


def test_flag_default_off(app_mod):
    args = _parse(app_mod, list(SODA))
    assert args.test_can is False
    assert _can().build_config(args).test_can is False


def test_flag_parses_on_and_survives_scale(app_mod):
    assert _parse(app_mod, [*SODA, "--test-can"]).test_can is True
    assert _cfg(app_mod, *CHUNKY_Q, "--test-can").test_can is True


def test_option_schema():
    from bingrid.cli.schema import BoolStyle, OptionType

    opt = next(o for o in _can().OPTIONS if o.dest == "test_can")
    assert opt.flag == "--test-can"
    assert opt.type is OptionType.BOOL
    assert opt.bool_style is BoolStyle.POSITIVE_ON
    assert opt.default is False
    assert opt.prompt_label == "Test can STL"


@pytest.mark.parametrize(
    "argv,dia,length",
    [(CHUNKY_Q, 78.0 * 0.25, 126.0 * 0.25), (SODA, 66.0, 115.0)],
)
def test_dims_exact_no_clamp_no_clearance(app_mod, argv, dia, length):
    cfg = _cfg(app_mod, *argv, "--test-can")
    dims = can_test_dims(cfg)
    assert dims.dia == dia
    assert dims.length == length
    assert dims.dia < cfg.lane_bore and dims.length < cfg.lane_width


def test_chunky_quarter_is_19_5_by_31_5(app_mod):
    dims = can_test_dims(_cfg(app_mod, *CHUNKY_Q))
    assert (dims.dia, dims.length) == (19.5, 31.5)
    assert dims.chamfer == TEST_CAN_CHAMFER


def test_chamfer_capped_under_ten_percent_of_dia():
    # can_test_dims reads only can_dia / can_length; a 3 mm can is far below
    # any buildable shelf, so a stand-in config exercises the cap directly.
    small = SimpleNamespace(can_dia=3.0, can_length=5.0)
    dims = can_test_dims(small)
    assert dims.chamfer < TEST_CAN_CHAMFER_MAX_FRACTION * dims.dia
    assert dims.chamfer < TEST_CAN_CHAMFER
    assert (dims.dia, dims.length) == (3.0, 5.0)


def _export(app_mod, gridfinity, monkeypatch, argv):
    """build_and_export with the builder + export step stubbed (no CadQuery)."""
    can = _can()

    class FakeBuilder:
        def __init__(self, config):
            self.config = config

        def build_segment(self, seg):
            return seg

        def build_test_can(self):
            return "testcan"

    class FakeExporter(gridfinity.ModelExporter):
        def can_print_orient(self, model, pose):
            return model

        def export(self, model, config, name):
            return [Path(f"{name}.stl"), Path(f"{name}.step")]

    monkeypatch.setattr(can, "CanDispenser", FakeBuilder)
    args = _parse(app_mod, list(argv))
    cfg = can.build_config(args)
    return cfg, can.build_and_export(cfg, args, FakeExporter("/tmp"))


def test_test_can_file_name(app_mod, gridfinity, monkeypatch):
    _, paths = _export(app_mod, gridfinity, monkeypatch,
                       (*CHUNKY_Q, "--test-can"))
    assert [p.name for p in paths] == [
        "can_chunky_406mm_scale0.25_seg1of2.stl",
        "can_chunky_406mm_scale0.25_seg1of2.step",
        "can_chunky_406mm_scale0.25_seg2of2.stl",
        "can_chunky_406mm_scale0.25_seg2of2.step",
        "can_chunky_406mm_scale0.25_testcan.stl",
        "can_chunky_406mm_scale0.25_testcan.step",
        "can_chunky_406mm_scale0.25.drawing.md",
    ]


def test_no_test_can_without_flag(app_mod, gridfinity, monkeypatch):
    cfg, paths = _export(app_mod, gridfinity, monkeypatch, CHUNKY_Q)
    assert not any("testcan" in p.name for p in paths)
    assert "  test can:" not in _can().summary(cfg, paths)


def test_name_tag(gridfinity):
    e = gridfinity.ModelExporter("/tmp")
    assert e.can_test_can_name("can_soda_406mm") == "can_soda_406mm_testcan"


def test_scaled_summary_line_matches_lane_hold_count(app_mod):
    cfg = _cfg(app_mod, *CHUNKY_Q, "--test-can")
    text = _can().summary(cfg, [Path("x_testcan.stl")])
    n = cfg.capacity
    assert f"lane holds {n} test cans of dia 19.5 mm" in text
    assert (f"  test can: dia 19.5 x len 31.5 mm (prints upright; print {n} "
            "to fill the lane, use 40-100% infill for realistic weight)"
            ) in text.splitlines()
    assert text.splitlines()[-1] == "  wrote x_testcan.stl"


def test_full_size_summary_uses_capacity(app_mod):
    cfg = _cfg(app_mod, *SODA, "--test-can")
    text = _can().summary(cfg, [])
    assert (f"  test can: dia 66.0 x len 115.0 mm (prints upright; print "
            f"{cfg.capacity} to fill the lane") in text
    assert f"capacity {cfg.capacity} cans overall" in text
