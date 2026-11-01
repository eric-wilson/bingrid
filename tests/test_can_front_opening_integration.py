"""Integration test: the can-removal path, MEASURED on our own solids.

The user's 1/4-scale 16in chunky print: the ``--test-can`` cylinder could not
be lifted over the front lip and slid out under the roof. Here the real test
can (``CanDispenser.build_test_can``, laid on its side across the lane) is
placed as the lead can resting on the floor against the lip of the assembled
FRONT piece (use frame: the un-rotated build). It is lifted straight up by
the lip height plus a small margin, then slid straight out along -X until it
is clear of x = 0. The swept volume (exact stadium prisms) and every sampled
pose must not intersect the shelf solid. Marked ``integration`` (slow).
"""
import math

import pytest

from bingrid.config import _point_segment_distance, floor_top_z, front_lip_polygon

pytestmark = pytest.mark.integration

LIFT_MARGIN = 0.25   # mm over the lip height when lifting the can
REST_GAP = 0.05      # mm the resting can is held off the floor / lip
VOL_TOL = 1e-3       # mm^3: "no intersection"

CASES = {
    "chunky_16in": ("--type", "chunky", "--total-length", "16in"),
    "chunky_16in_quarter": ("--type", "chunky", "--total-length", "16in",
                            "--scale", "1/4"),
    "soda_200_single": ("--type", "soda", "--total-length", "200"),
}


def _cfg(*argv):
    import bingrid.cli.generators  # noqa: F401
    import bingrid.cli.generators.can as can
    from bingrid.cli.app import _build_top_parser
    return can.build_config(_build_top_parser().parse_args(["can", *argv]))


def _poly_distance(p, poly):
    n = len(poly)
    return min(_point_segment_distance(p, poly[i], poly[(i + 1) % n])
               for i in range(n))


def _rest_centre(cfg):
    """(x, z) of the lead can's axis resting on the sloped floor against the
    lip (box on a split front piece, 45 deg wedge on a single piece): the
    frontmost axis position that keeps ``REST_GAP`` to the lip polygon."""
    r = cfg.can_dia / 2.0
    cos = math.cos(math.radians(cfg.slope_deg))
    lip = front_lip_polygon(cfg)

    def centre(x):
        return x, floor_top_z(cfg, 0.0, x) + r / cos + REST_GAP

    lo, hi = 0.0, cfg.front_lip_base_x + cfg.front_lip_z + 2 * r
    for _ in range(60):
        mid = (lo + hi) / 2.0
        if _poly_distance(centre(mid), lip) >= r + REST_GAP:
            hi = mid
        else:
            lo = mid
    return centre(hi)


def _can_at(can, x, z):
    """The upright test can (axis +Z, min z = 0, centred in XY) laid across
    the lane (axis along Y, centred on y = 0) with its axis at (x, z)."""
    length = can.val().BoundingBox().zlen
    return (can.rotate((0, 0, 0), (1, 0, 0), 90)
            .translate((x, length / 2.0, z)))


def _stadium_sweep(cfg, length, p0, p1):
    """Exact volume swept by the can's cylinder moving from p0 to p1."""
    import cadquery as cq
    r = cfg.can_dia / 2.0
    (x0, z0), (x1, z1) = p0, p1
    dx, dz = x1 - x0, z1 - z0
    n = math.hypot(dx, dz)
    ux, uz = -dz / n * r, dx / n * r
    prism = (cq.Workplane("XZ")
             .polyline([(x0 + ux, z0 + uz), (x1 + ux, z1 + uz),
                        (x1 - ux, z1 - uz), (x0 - ux, z0 - uz)])
             .close().extrude(length / 2.0, both=True))
    caps = [cq.Workplane("XZ").center(px, pz).circle(r)
            .extrude(length / 2.0, both=True) for px, pz in (p0, p1)]
    return prism.union(caps[0]).union(caps[1])


def _overlap(a, b):
    inter = a.intersect(b)
    vals = inter.vals()
    return sum(v.Volume() for v in vals) if vals else 0.0


@pytest.fixture(scope="module", params=sorted(CASES))
def front(request):
    from bingrid.cli.generators.can import make_segments
    from bingrid.geometry import CanDispenser
    cfg = _cfg(*CASES[request.param])
    builder = CanDispenser(cfg)
    shelf = builder.build_segment(make_segments(cfg)[0])
    return request.param, cfg, shelf, builder.build_test_can()


def _path(cfg):
    rest = _rest_centre(cfg)
    lifted = (rest[0], rest[1] + cfg.front_lip_z + LIFT_MARGIN)
    out = (-cfg.can_dia / 2.0 - 1.0, lifted[1])
    return rest, lifted, out


def test_lifted_can_clears_the_lip_top(front):
    _, cfg, _, _ = front
    r = cfg.can_dia / 2.0
    _, lifted, _ = _path(cfg)
    lip_top = floor_top_z(cfg, 0.0, 0.0) + cfg.front_lip_z
    assert lifted[1] - r >= lip_top + LIFT_MARGIN - 1e-9


def test_resting_and_lifted_can_do_not_hit_the_shelf(front):
    _, cfg, shelf, can = front
    rest, lifted, _ = _path(cfg)
    assert _overlap(shelf, _can_at(can, *rest)) < VOL_TOL
    # Lifted at its resting X: does not hit the roof.
    assert _overlap(shelf, _can_at(can, *lifted)) < VOL_TOL


def test_removal_path_sweep_is_clear(front):
    name, cfg, shelf, can = front
    length = can.val().BoundingBox().zlen
    rest, lifted, out = _path(cfg)
    sweep = _stadium_sweep(cfg, length, rest, lifted).union(
        _stadium_sweep(cfg, length, lifted, out))
    assert _overlap(shelf, sweep) < VOL_TOL, name
    # Sampled poses along the path (lift, then out past x < 0).
    step = cfg.lane_bore / 20.0
    poses = []
    n_up = max(1, math.ceil((lifted[1] - rest[1]) / step))
    poses += [(rest[0], rest[1] + (lifted[1] - rest[1]) * i / n_up)
              for i in range(n_up + 1)]
    n_out = max(1, math.ceil((lifted[0] - out[0]) / step))
    poses += [(lifted[0] - (lifted[0] - out[0]) * i / n_out, lifted[1])
              for i in range(1, n_out + 1)]
    assert poses[-1][0] + cfg.can_dia / 2.0 < 0.0
    for x, z in poses:
        assert _overlap(shelf, _can_at(can, x, z)) < VOL_TOL, (name, x, z)


def test_check_detects_a_collision(front):
    # Negative control: lift the can past the roof and the probe must see it.
    _, cfg, shelf, can = front
    rest, _, _ = _path(cfg)
    roof_hit = (rest[0], rest[1] + cfg.front_lip_z + cfg.front_opening_z
                - cfg.can_dia + 0.5)
    assert _overlap(shelf, _can_at(can, *roof_hit)) > 0.1
