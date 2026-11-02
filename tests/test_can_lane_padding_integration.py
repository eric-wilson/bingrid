"""Integration test: the lane padding, MEASURED around the real test can.

The real ``--test-can`` solid (``CanDispenser.build_test_can``: the EXACT
scaled can, no padding) is laid across the lane as the lead can, resting on
the floor against the lip of the assembled FRONT piece (use frame: the
un-rotated build). The free travel to each side wall (+Y / -Y) and up to the
roof is then bracketed on the solids: shifted by the expected gap less
``TOL`` the can touches nothing, shifted by the gap plus ``TOL`` it hits the
shelf. The side gap must be ``clearance + padding_at_scale`` (the padding x S,
the clearance full-size) and the roof gap at least ``clearance + padding``,
at full size and at 1/4 scale for the 16in chunky shelf. Marked
``integration`` (slow); never reads ``samples/``.
"""
import pytest

from bingrid.config import channel_top_z

from tests.test_can_front_opening_integration import (
    VOL_TOL,
    _can_at,
    _cfg,
    _overlap,
    _rest_centre,
)

pytestmark = pytest.mark.integration

TOL = 0.02  # mm bracket around the measured gap

CASES = {
    "chunky_16in": (("--type", "chunky", "--total-length", "16in"), 1.5),
    "chunky_16in_quarter": (("--type", "chunky", "--total-length", "16in",
                             "--scale", "1/4"), 0.375),
}


@pytest.fixture(scope="module", params=sorted(CASES))
def lead(request):
    from bingrid.cli.generators.can import make_segments
    from bingrid.geometry import CanDispenser
    argv, pad = CASES[request.param]
    cfg = _cfg(*argv, "--test-can")
    builder = CanDispenser(cfg)
    shelf = builder.build_segment(make_segments(cfg)[0])
    can = builder.build_test_can()
    x, z = _rest_centre(cfg)
    return request.param, cfg, pad, shelf, can, x, z


def _hits(shelf, can, x, z, dy=0.0):
    return _overlap(shelf, _can_at(can, x, z).translate((0.0, dy, 0.0)))


def test_test_can_is_exact_and_padding_scales(lead):
    _, cfg, pad, _, can, _, _ = lead
    bb = can.val().BoundingBox()
    # The test can is the exact (scaled) can: no padding on it.
    assert bb.xlen == pytest.approx(cfg.can_dia, abs=1e-6)
    assert bb.zlen == pytest.approx(cfg.can_length, abs=1e-6)
    assert cfg.lane_padding == pytest.approx(pad)
    assert cfg.clearance == pytest.approx(0.40)


def test_resting_lead_can_is_clear(lead):
    name, _, _, shelf, can, x, z = lead
    assert _hits(shelf, can, x, z) < VOL_TOL, name


@pytest.mark.parametrize("side", [+1, -1])
def test_side_wall_gap(lead, side):
    name, cfg, pad, shelf, can, x, z = lead
    gap = cfg.clearance + pad
    # The lane really is (clearance + padding) wider than the can per side.
    assert (cfg.lane_width - cfg.can_length) / 2.0 == pytest.approx(gap)
    assert _hits(shelf, can, x, z, side * (gap - TOL)) < VOL_TOL, (name, side)
    assert _hits(shelf, can, x, z, side * (gap + TOL)) > VOL_TOL, (name, side)


def test_roof_gap(lead):
    name, cfg, pad, shelf, can, x, z = lead
    r = cfg.can_dia / 2.0
    gap = channel_top_z(cfg) - (z + r)
    assert gap >= cfg.clearance + pad - 1e-9, name
    assert _hits(shelf, can, x, z + gap - TOL) < VOL_TOL, name
    assert _hits(shelf, can, x, z + gap + TOL) > VOL_TOL, name
