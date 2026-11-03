"""Integration tests for the can-grip features, MEASURED on our own meshes.

Covers the top dovetail (pad + joint at every seam), the finger notches, the
single-piece wedge lip, the stack-lip chamfers and the on-end print export:

    a. every exported piece is ONE connected watertight solid
    b. top pad + top dovetail at each seam; assembled pair is interference
       free with the full-size gap, assembles in ONE vertical motion; lane
       clearance >= lane_bore; a second shelf still seats on the first
    c. finger notches: open to the front edge (a straight finger path from
       the lead can out the front is clear; the old closed window fails it),
       both side walls, front piece only, lip/floor/rail intact, no slivers
    d. on-end export: min z = 0, standing on the specified face, tabs up
    e. no overhang > 45 deg on end except the horizontal hex roof bridges
       (<= cell / sqrt(3)) and the interior socket ceilings (zero from the
       notch); flat: the notch ceiling is the reported overhang
    f. --print-orientation flat reproduces the use-frame geometry

Fixtures build through the real CLI into ``tmp_path`` (never ``samples/``)
and also keep the use-frame CadQuery models from ``CanDispenser``. Marked
``integration`` (slow).

Frames: the model (use) frame is X = roll axis (front x = 0), Y = lane width
(centered), Z = up from z = 0. On-end STLs: +X-up pieces map
(x, y, z) -> (zmax/2 - z, y, x); -X-up pieces map -> (z - zmax/2, y, xmax - x).
"""
import math

import numpy as np
import pytest

from bingrid.config import (
    MIN_PRINT_WALL,
    can_print_pose,
    channel_top_z,
    finger_notch,
    finger_notch_polygon,
    floor_top_z,
    hex_min_gap,
    pad_polygons,
    wedge_polygon,
)

pytestmark = pytest.mark.integration

COS45 = math.cos(math.radians(45.0))
TOL = 0.05

A_ARGV = ("--type", "chunky", "--total-length", "16in")
B_ARGV = ("--type", "chunky", "--total-length", "16in", "--scale", "0.25")
C_ARGV = ("--type", "soda", "--total-length", "200")
D_ARGV = ("--type", "soda", "--total-length", "22in", "--scale", "0.25")
F_ARGV = ("--type", "soda", "--total-length", "200", "--scale", "0.25")


def _can():
    import bingrid.cli.generators.can as m

    return m


def _cfg(*argv):
    import bingrid.cli.generators  # noqa: F401
    from bingrid.cli.app import _build_top_parser

    return _can().build_config(_build_top_parser().parse_args(["can", *argv]))


def _insp(path):
    from bingrid.meshtools.inspector import MeshInspector

    return MeshInspector.load(path, normalize=False)


def _bodies(insp):
    return len(insp.mesh.split(only_watertight=False))


def _ivol(a, b):
    return sum(s.Volume() for s in a.intersect(b).solids().vals())


def _vol(model):
    return sum(s.Volume() for s in model.solids().vals())


def _export_use_frame(model, cfg, out, name):
    import bingrid

    return _insp(bingrid.ModelExporter(out).export(model, cfg, name=name)[0])


def _build(tag, argv, factory, models=True):
    """Run the real CLI for ``argv`` into a fresh dir; return a dict with the
    config, segments, exported (posed) STL inspectors and -- when ``models``
    -- the use-frame CadQuery models plus their use-frame inspectors."""
    import bingrid.cli.app as app

    out = factory.mktemp(tag)
    rc = app.main(["can", *argv, "--no-input", "--output-dir", str(out)])
    assert rc == 0
    cfg = _cfg(*argv)
    segs = _can().make_segments(cfg)
    stls = sorted(out.glob("*.stl"))
    assert len(stls) == len(segs)
    data = dict(cfg=cfg, segs=segs, stls=stls, out=out,
                insps=[_insp(p) for p in stls])
    if models:
        builder = _can().CanDispenser(cfg)
        data["models"] = [builder.build_segment(s) for s in segs]
        data["use"] = [
            _export_use_frame(m, cfg, out / "use", f"u{s.index}")
            for m, s in zip(data["models"], segs)
        ]
    return data


@pytest.fixture(scope="module")
def A(tmp_path_factory):
    return _build("A", A_ARGV, tmp_path_factory)


@pytest.fixture(scope="module")
def B(tmp_path_factory):
    return _build("B", B_ARGV, tmp_path_factory)


@pytest.fixture(scope="module")
def C(tmp_path_factory):
    return _build("C", C_ARGV, tmp_path_factory)


@pytest.fixture(scope="module")
def D(tmp_path_factory):
    return _build("D", D_ARGV, tmp_path_factory)


@pytest.fixture(scope="module")
def F(tmp_path_factory):
    return _build("F", F_ARGV, tmp_path_factory)


@pytest.fixture(scope="module")
def E(tmp_path_factory):
    """Chunky 16in x0.25 floor-down, with / without finger notches, hex and
    solid side walls."""
    flat = (*B_ARGV, "--print-orientation", "flat")
    return dict(
        hex=_build("E", flat, tmp_path_factory),
        hex_nf=_build("Enf", (*flat, "--no-finger-cutout"), tmp_path_factory),
        solid=_build("Es", (*flat, "--side-pattern", "solid"),
                     tmp_path_factory),
        solid_nf=_build("Esnf", (*flat, "--side-pattern", "solid",
                                 "--no-finger-cutout"), tmp_path_factory),
    )


@pytest.fixture(scope="module")
def A_solid(tmp_path_factory):
    """Full-size chunky with solid walls (sweep + notch volume), with and
    without finger notches."""
    return dict(
        on=_build("As", (*A_ARGV, "--side-pattern", "solid"),
                  tmp_path_factory),
        off=_build("Asnf", (*A_ARGV, "--side-pattern", "solid",
                            "--no-finger-cutout"), tmp_path_factory),
    )


# --- shared measurement helpers ---------------------------------------------

def _runs(insp, origin, axis, step=0.02):
    """MEASURED solid (lo, hi) runs along ``axis`` through ``origin``."""
    idx = "xyz".index(axis)
    lo, hi = insp.bounds[0][idx], insp.bounds[1][idx]
    ts = np.arange(lo + step / 2, hi, step)
    pts = np.tile(np.asarray(origin, dtype=float), (len(ts), 1))
    pts[:, idx] = ts
    inside = insp.mesh.contains(pts)
    runs, start = [], None
    for i, solid in enumerate(inside):
        if solid and start is None:
            start = i
        elif not solid and start is not None:
            runs.append((ts[start] - step / 2, ts[i] - step / 2))
            start = None
    if start is not None:
        runs.append((ts[start] - step / 2, hi))
    return runs


def _lane_void(insp, x, y=0.0, step=0.02):
    runs = _runs(insp, (x, y, 0.0), "z", step)
    gaps = [(a[1], b[0]) for a, b in zip(runs, runs[1:])]
    assert gaps, f"no bounded lane void at x={x}, y={y}"
    return max(gaps, key=lambda g: g[1] - g[0])


def _solid_at(insp, pts):
    return insp.mesh.contains(np.asarray(pts, dtype=float))


def _wall_loops(insp, y):
    """Closed section loops of the plane ``y`` as shapely polygons in model
    (x, z), largest first (the wall outline, then its holes)."""
    from shapely.geometry import Polygon

    sec = insp.mesh.section(plane_origin=[0, y, 0], plane_normal=[0, 1, 0])
    loops = [Polygon(d[:, [0, 2]]) for d in sec.discrete if len(d) >= 4]
    return sorted(loops, key=lambda p: -p.area)


def _male_half_width(conn, v):
    """Half width of the (shrunk) male dovetail profile at reach ``v``."""
    hm = (conn.width - 2 * conn.clearance) / 2
    hi = (conn.inner_width - 2 * conn.clearance) / 2
    return hm + (hi - hm) * v / conn.depth


def _assembled(models, cfg, i):
    """Pieces ``i`` and ``i + 1`` assembled in piece ``i``'s frame."""
    return models[i].union(models[i + 1].translate((cfg.seg_length, 0, 0)))


# --- (a) one connected watertight solid ---------------------------------------

@pytest.mark.parametrize("name", ["A", "B", "C", "D", "F"])
def test_a_every_piece_one_watertight_solid(request, name):
    data = request.getfixturevalue(name)
    for model, insp, stl in zip(data["models"], data["insps"], data["stls"]):
        assert model.val().isValid(), stl.name
        assert len(model.solids().vals()) == 1, stl.name
        assert insp.is_watertight, stl.name
        assert _bodies(insp) == 1, f"{stl.name} is disjoint"


# --- (b) top pad + top dovetail at every seam ---------------------------------

@pytest.mark.parametrize("name", ["A", "B", "D"])
def test_b_top_pad_and_tab_present(request, name):
    data = request.getfixturevalue(name)
    cfg, segs, use = data["cfg"], data["segs"], data["use"]
    conn = cfg.joint.connector
    ct = channel_top_z(cfg)
    z_pb = ct - cfg.top_pad
    tol = 0.1
    for seg, insp in zip(segs, use):
        L = seg.length
        if seg.male_pos:
            # The pad lowers the lane ceiling by top_pad at the seam.
            mid = _lane_void(insp, L / 2.0)[1]
            at_pad = _lane_void(insp, L - cfg.joint.cap / 2.0)[1]
            assert mid == pytest.approx(ct, abs=tol)
            assert at_pad == pytest.approx(z_pb, abs=tol)
            # Top tab solid, centered in its envelope.
            z_tab = z_pb + cfg.top_tab_height / 2.0
            assert _solid_at(insp, [[L + conn.depth / 2.0, 0.0, z_tab]])[0]
            runs = _runs(insp, (L + conn.depth / 2.0, 0.0, 0.0), "z")
            assert len(runs) == 2  # flush floor tab + top tab
            assert runs[1][0] == pytest.approx(z_pb, abs=tol)
            assert runs[1][1] == pytest.approx(ct - cfg.clearance, abs=tol)
        if seg.female_neg:
            z_tab = z_pb + cfg.top_tab_height / 2.0
            assert not _solid_at(insp, [[conn.depth / 2.0, 0.0, z_tab]])[0]
            # Female pad present beside the socket (y past the dovetail).
            y_pad = conn.inner_width / 2.0 + 1.0
            assert _solid_at(insp, [[cfg.joint.cap / 2.0, y_pad, z_tab]])[0]
            # Full roof kept over the socket.
            top = _runs(insp, (conn.depth / 2.0, 0.0, 0.0), "z")[-1]
            assert top[0] == pytest.approx(ct, abs=tol)


@pytest.mark.parametrize("name", ["A", "B", "D"])
def test_b_assembled_pairs_fit_with_gap(request, name, tmp_path):
    data = request.getfixturevalue(name)
    cfg, models = data["cfg"], data["models"]
    conn = cfg.joint.connector
    L = cfg.seg_length
    ct = channel_top_z(cfg)
    z_pb = ct - cfg.top_pad
    z_tab = z_pb + cfg.top_tab_height / 2.0
    c = cfg.clearance
    for i in range(cfg.segment_count - 1):
        back_t = models[i + 1].translate((L, 0, 0))
        vol = _ivol(models[i], back_t)
        assert vol < TOL, f"seam {i}: interference {vol:.4f} mm^3"
        joined = models[i].union(back_t)
        assert joined.val().isValid()
        insp = _export_use_frame(joined, cfg, tmp_path, f"j{i}")
        assert insp.is_watertight
        assert _bodies(insp) == 1
        xm = L + conn.depth / 2.0
        hm = _male_half_width(conn, conn.depth / 2.0)
        gaps = [
            (xm, hm + conn.clearance / 2.0, z_tab),       # flank gaps
            (xm, -(hm + conn.clearance / 2.0), z_tab),
            (xm, 0.0, ct - c / 2.0),                       # over the tab
            (L + conn.depth - c / 2.0, 0.0, z_tab),        # tip gap
        ]
        assert not any(_solid_at(insp, gaps)), gaps
        assert _solid_at(insp, [(xm, 0.0, z_tab)])[0]
        # Floor tab is flush: solid up to the floor top - clearance.
        tab_top = cfg.floor_tab_top(i)
        run = _runs(insp, (xm, 0.0, 0.0), "z")[0]
        assert run[0] == pytest.approx(0.0, abs=0.05)
        assert run[1] == pytest.approx(tab_top, abs=0.1)
        # Lane clearance >= lane_bore over both pads' X ranges.
        male, female = pad_polygons(cfg, i)[0], pad_polygons(cfg, i + 1)[1]
        x_lo = min(p[0] for p in male)
        x_hi = L + max(p[0] for p in female)
        for x in np.arange(x_lo, x_hi, 0.25):
            for y in (0.0, cfg.lane_width / 2.0 - 0.5,
                      -cfg.lane_width / 2.0 + 0.5):
                lo, hi = _lane_void(insp, x, y)
                assert hi - lo >= cfg.lane_bore - TOL, (
                    f"seam {i} x={x - L:+.2f} y={y:.1f}: {hi - lo:.3f} < "
                    f"{cfg.lane_bore:.3f}")


def _sweep_parts(cfg, front, back):
    """Front / back pieces clipped to the seam band (exact for their mutual
    intersection: the back piece only reaches back to x = L)."""
    import cadquery as cq

    conn = cfg.joint.connector
    L = cfg.seg_length
    reach = conn.depth + cfg.joint.detent_depth + 1.0
    big = 4 * (cfg.shelf_height + cfg.outer_width)

    def band(x0, x1):
        return cq.Workplane("XY").box(x1 - x0, big, big).translate(
            ((x0 + x1) / 2.0, 0.0, 0.0))

    return (front.intersect(band(L - 0.5, L + reach)),
            back.intersect(band(-0.5, reach)))


def _dz_samples(cfg, bands):
    top = cfg.shelf_height + cfg.stack_lip + 1.0
    dz = set(np.round(np.arange(0.25, top, 1.0), 3))
    for lo, hi in bands:
        dz |= set(np.round(np.arange(max(0.25, lo), hi, 0.25), 3))
    return sorted(dz)


def _bands(cfg, seam_floor):
    from bingrid.geometry import SegmentJointFeature as J

    h_old = J.tab_height(cfg, seam_floor)
    tan = math.tan(math.radians(cfg.slope_deg))
    ct = channel_top_z(cfg)
    z_pb = ct - cfg.top_pad
    floor_depth = seam_floor + cfg.joint.connector.depth * tan
    floor_band = (0.0, h_old / 2 + cfg.joint.detent_dia / 2 + 1.0)
    top_band = (z_pb - floor_depth,
                ct - cfg.clearance - seam_floor + cfg.wall)
    return floor_band, top_band


@pytest.mark.parametrize("which", ["full", "quarter"])
def test_b_one_motion_assembly_sweep(which, A_solid, E, monkeypatch):
    """Lower the back piece onto the front from above in one vertical move:
    the only interference anywhere along the way is the floor snap detent
    (<= the dome volume). Negative control: with the OLD closed floor socket
    and OLD floor-tab height the descending floor hits the top tab, and only
    inside the computed top-tab band."""
    from bingrid.geometry import SegmentJointFeature as J

    data = A_solid["on"] if which == "full" else E["solid"]
    cfg, models = data["cfg"], data["models"]
    seam_floor = floor_top_z(cfg, 0.0, cfg.seg_length)
    v_dome = J._detent_dome(cfg).val().Volume()
    floor_band, top_band = _bands(cfg, seam_floor)
    samples = _dz_samples(cfg, (floor_band, top_band))
    front, back = _sweep_parts(cfg, models[0], models[1])
    L = cfg.seg_length
    worst = max(_ivol(front, back.translate((L, 0, dz))) for dz in samples)
    assert worst <= v_dome + TOL, f"{which}: max interference {worst:.3f}"

    # Negative control: old closed socket + old floor-tab height.
    def old_slot_top(config, segment):
        f0 = floor_top_z(config, segment.floor_base_z, 0.0)
        return config.bottom_z + J.tab_height(config, f0) + config.clearance

    monkeypatch.setattr(J, "_female_slot_top", staticmethod(old_slot_top))
    monkeypatch.setattr(J, "_male_prism_height",
                        staticmethod(J.tab_height))
    builder = _can().CanDispenser(cfg)
    segs = data["segs"]
    f_old, b_old = _sweep_parts(cfg, builder.build_segment(segs[0]),
                                builder.build_segment(segs[1]))
    hits = [dz for dz in samples
            if _ivol(f_old, b_old.translate((L, 0, dz))) > v_dome + TOL]
    assert hits, "control: sweep did not detect the top-tab collision"
    lo, hi = top_band
    assert all(lo - 0.5 <= dz <= hi + 0.5 for dz in hits), (hits, top_band)


@pytest.mark.parametrize("name", ["B", "A_solid"])
def test_b_second_assembled_shelf_seats(request, name):
    data = request.getfixturevalue(name)
    data = data["on"] if name == "A_solid" else data
    cfg, models = data["cfg"], data["models"]
    lower = _assembled(models, cfg, 0)
    upper = lower.translate((0.0, 0.0, cfg.shelf_height))
    assert _ivol(lower, upper) < 1e-3
    dropped = lower.translate((0.0, 0.0, cfg.shelf_height - 0.05))
    assert _ivol(lower, dropped) > 0.0


# --- (c) finger notches (open to the front edge) ------------------------------

def _old_lemon_polygon(cfg, samples=64):
    """The REPLACED closed "lemon" window (r = 0.25 dia circle at the lead
    can, 45 deg apexes on both X ends), rebuilt here as a regression
    control for the open-front probe."""
    r_lane = cfg.lane_bore / 2.0
    xc = cfg.front_lip_base_x + r_lane
    zc = floor_top_z(cfg, 0.0, xc) + r_lane
    r = 0.25 * cfg.can_dia
    k = math.sqrt(2.0) * r
    pts = [(xc + k, zc)]
    for i in range(samples + 1):
        a = math.radians(45.0 + 90.0 * i / samples)
        pts.append((xc + r * math.cos(a), zc + r * math.sin(a)))
    pts.append((xc - k, zc))
    for i in range(samples + 1):
        a = math.radians(225.0 + 90.0 * i / samples)
        pts.append((xc + r * math.cos(a), zc + r * math.sin(a)))
    return pts


def _finger_path(cfg, sign):
    """The volume a pinching finger sweeps on side wall ``sign``: a probe
    box (12 x wall+2 x 12 mm at full size, x scale in X/Z) centred on the
    lead can's axis, dragged from inside the notch's full-height region
    (its back face 1 mm in front of ``x_full``) straight out the front to
    past x = 0. Spans the whole wall thickness plus 1 mm each side (into the
    lane and outside the shelf)."""
    import cadquery as cq

    s = getattr(cfg, "scale", 1.0)
    px = pz = 12.0 * s
    py = cfg.wall + 2.0
    n = finger_notch(cfg)
    x0, x1 = -px - 1.0, n.x_full - 1.0
    assert x1 - x0 > 2 * px  # a real sweep, not just the start pose
    y = sign * (cfg.outer_width / 2.0 - cfg.wall / 2.0)
    assert n.z_lo < n.zc - pz / 2 and n.zc + pz / 2 < n.z_hi  # fits the band
    return cq.Workplane("XY").box(x1 - x0, py, pz).translate(
        ((x0 + x1) / 2.0, y, n.zc))


def _probe_hit(model, cfg):
    """Solid volume (mm^3) the finger path hits, per side wall (+Y, -Y)."""
    return [_ivol(model, _finger_path(cfg, sign)) for sign in (1, -1)]


@pytest.mark.parametrize("name", ["A", "B", "C", "D", "F"])
def test_c_open_front_finger_path_is_clear(request, name):
    data = request.getfixturevalue(name)
    cfg = data["cfg"]
    hits = _probe_hit(data["models"][0], cfg)
    assert max(hits) < 1e-6, f"finger path hits {hits} mm^3"
    # Measured on the exported mesh too: the probe's centre line is void
    # in both walls from the full-height region out past the front edge.
    n = finger_notch(cfg)
    y = cfg.outer_width / 2.0 - cfg.wall / 2.0
    xs = np.arange(-0.5, n.x_full - 1.0, 0.25)
    for sign in (1, -1):
        pts = [(x, sign * y, n.zc) for x in xs]
        assert not any(_solid_at(data["use"][0], pts)), sign


@pytest.mark.parametrize("which", ["full", "quarter"])
def test_c_old_lemon_window_fails_the_probe(which, A_solid, E):
    # Regression control: the replaced closed window kept a strip of wall
    # between it and the front edge, which the finger path hits.
    from bingrid.geometry import _xz_prism

    off = A_solid["off"] if which == "full" else E["solid_nf"]
    cfg = off["cfg"]
    lemon = off["models"][0].cut(
        _xz_prism(_old_lemon_polygon(cfg), cfg.outer_width + 2.0))
    hits = _probe_hit(lemon, cfg)
    assert min(hits) > 1.0, hits
    # ... and the notch clears the same path on the same shelf.
    on = A_solid["on"] if which == "full" else E["solid"]
    assert max(_probe_hit(on["models"][0], cfg)) < 1e-6


@pytest.mark.parametrize("which", ["full", "quarter"])
def test_c_notch_volume_and_front_only(which, A_solid, E):
    pair = (A_solid["on"], A_solid["off"]) if which == "full" else \
        (E["solid"], E["solid_nf"])
    on, off = pair
    cfg = on["cfg"]
    n = finger_notch(cfg)
    h = n.height
    expected = 2 * cfg.wall * (n.x_full * h + h * h / 4)
    removed = _vol(off["models"][0]) - _vol(on["models"][0])
    assert removed == pytest.approx(expected, rel=0.005)
    for a, b in zip(on["models"][1:], off["models"][1:]):
        assert _vol(a) == pytest.approx(_vol(b), abs=1e-3)
    y = cfg.outer_width / 2.0 - cfg.wall / 2.0
    # The notch ends at the lead can's centre: solid wall just behind the
    # apex tip, open just in front of it.
    assert n.x_apex == pytest.approx(n.xc, abs=0.1)
    behind = [(n.x_apex + 0.5, s * y, n.z_mid) for s in (1, -1)]
    ahead = [(n.x_apex - 0.5, s * y, n.z_mid) for s in (1, -1)]
    assert all(_solid_at(on["use"][0], behind))
    assert not any(_solid_at(on["use"][0], ahead))
    for k, insp in enumerate(on["use"]):
        for sign in (1, -1):
            sl = insp.slice_at(sign * y, "y")
            # The notch is NOT a closed window: it opens the wall outline.
            assert sl.hole_count == 0, (k, sign)
    # Side wall (solid) at mid notch length: solid below z_lo and above
    # z_hi (the C around the notch), void exactly in the band.
    for sign in (1, -1):
        runs = _runs(on["use"][0], (n.x_full / 2.0, sign * y, 0.0), "z")
        assert len(runs) == 2, runs
        (a0, a1), (b0, b1) = runs
        assert a0 <= cfg.wall  # (the rounded bottom corner)
        assert a1 == pytest.approx(n.z_lo, abs=TOL)
        assert b0 == pytest.approx(n.z_hi, abs=TOL)
        assert a1 - a0 >= MIN_PRINT_WALL and b1 - b0 >= MIN_PRINT_WALL
        # The top rail (roof + border) stays tied to the wall above it.
        assert b1 - b0 >= cfg.top_rail + cfg.pattern_wall - TOL


@pytest.mark.parametrize("name", ["A", "B", "C", "F"])
def test_c_notch_border_and_no_slivers(request, name):
    from shapely.geometry import Polygon, box

    data = request.getfixturevalue(name)
    cfg = data["cfg"]
    lim = MIN_PRINT_WALL - TOL
    n = finger_notch(cfg)
    notch = Polygon(finger_notch_polygon(cfg)).intersection(
        box(0.0, -1e3, 1e3, 1e3))
    for sign in (1, -1):
        loops = _wall_loops(data["use"][0], sign * (cfg.outer_width / 2.0
                                                    - cfg.wall / 2.0))
        outline, holes = loops[0], loops[1:]
        # The notch is cut out of the outline (open front), not a hole.
        assert outline.intersection(notch).area < 0.01 * notch.area
        assert outline.buffer(0.05).contains(
            Polygon([(0, n.z_lo - 0.5), (1, n.z_lo - 0.5),
                     (1, n.z_lo - 0.1), (0, n.z_lo - 0.1)]))
        assert not any(h.area > 0.5 * notch.area for h in holes)
        assert holes, "hex pattern missing"
        # Every hex hole keeps a full border to the wall outline (which now
        # includes the notch edge) and to the notch itself.
        assert min(outline.exterior.distance(h.exterior)
                   for h in holes) >= lim
        gap = min(notch.distance(h) for h in holes)
        assert gap >= max(lim, cfg.pattern_wall - TOL), gap
        ribs = [a.exterior.distance(b.exterior)
                for i, a in enumerate(holes) for b in holes[i + 1:]]
        # True honeycomb: every rib is the full web (>= MIN_PRINT_WALL); the
        # old lattice measured 0.008 mm here.
        lattice = hex_min_gap(cfg.pattern_cell, cfg.pattern_web)
        assert lattice == pytest.approx(cfg.pattern_web)
        assert min(ribs) >= max(lim, lattice - TOL)


def test_c_floor_lip_rail_intact_under_notch(E):
    on, off = E["hex"], E["hex_nf"]
    cfg = on["cfg"]
    n = finger_notch(cfg)
    for x in (cfg.front_lip_base_x / 2.0, n.x_full, n.x_apex):
        for y in (0.0, cfg.lane_width / 2.0 - 0.3,
                  -cfg.lane_width / 2.0 + 0.3):
            a = _runs(on["use"][0], (x, y, 0.0), "z")
            b = _runs(off["use"][0], (x, y, 0.0), "z")
            assert len(a) == len(b)
            for (a0, a1), (b0, b1) in zip(a, b):
                assert a0 == pytest.approx(b0, abs=TOL)
                assert a1 == pytest.approx(b1, abs=TOL)
    # The lip is all there across the lane, right up to its top.
    f0 = floor_top_z(cfg, 0.0, 0.0)
    pts = [(x, y, z)
           for x in np.linspace(0.05, cfg.front_lip_base_x - 0.05, 4)
           for y in np.linspace(-cfg.lane_width / 2 + 0.2,
                                cfg.lane_width / 2 - 0.2, 7)
           for z in np.linspace(f0 + 0.05, f0 + cfg.front_lip_z - 0.05, 5)]
    assert all(_solid_at(on["use"][0], pts))
    # Notch really is open in both walls (and closed without, checked on
    # solid walls: a hex cell may sit there when it is off).
    y = cfg.outer_width / 2.0 - cfg.wall / 2.0
    pts = [(x, s * y, n.z_mid) for x in (0.1, n.x_full / 2.0, n.x_full)
           for s in (1, -1)]
    assert not any(_solid_at(on["use"][0], pts))
    assert not any(_solid_at(E["solid"]["use"][0], pts))
    assert all(_solid_at(E["solid_nf"]["use"][0], pts))


# --- (d) on-end export pose --------------------------------------------------

@pytest.mark.parametrize("name", ["A", "B", "C", "D", "F"])
def test_d_on_end_rests_on_specified_face(request, name):
    data = request.getfixturevalue(name)
    cfg, segs = data["cfg"], data["segs"]
    ct = channel_top_z(cfg)
    f0 = floor_top_z(cfg, 0.0, 0.0)
    for seg, insp in zip(segs, data["insps"]):
        pose = can_print_pose(cfg, seg.index)
        (x0, y0, z0), (x1, y1, z1) = insp.bounds
        assert z0 == pytest.approx(0.0, abs=1e-3)
        assert z1 == pytest.approx(pose.model_xmax, abs=0.01)
        assert (x0 + x1) / 2 == pytest.approx(0.0, abs=0.01)
        assert (y0 + y1) / 2 == pytest.approx(0.0, abs=0.01)
        assert x1 - x0 == pytest.approx(pose.model_zmax, abs=0.01)
        sl = insp.slice_at(0.2, "z")
        assert sl is not None
        assert sl.outer == pytest.approx((cfg.shelf_height, cfg.outer_width),
                                         abs=0.2)
        footprint = insp.mesh.section(plane_origin=[0, 0, 0.2],
                                      plane_normal=[0, 0, 1]).to_2D()[0]
        polys = footprint.polygons_full
        if seg.is_front and not seg.is_back:
            assert pose.up == "+X"
            # The open front end. The finger notches open both side walls
            # through the front edge, so the old ring around the dispense
            # opening is two islands on the bed: the lower U (floor, lip,
            # walls up to z_lo) and the upper arch (walls from z_hi + roof),
            # joined behind the notch. Print x = model_zmax/2 - model z.
            n = finger_notch(cfg)
            assert len(polys) == 2 and sl.hole_count == 0
            zh = pose.model_zmax / 2.0
            for sign in (1, -1):
                y = sign * (cfg.outer_width / 2.0 - cfg.wall / 2.0)
                runs = _runs(insp, (0.0, y, 0.2), "x")
                gaps = [(a[1], b[0]) for a, b in zip(runs, runs[1:])]
                assert len(gaps) == 1, runs
                g0, g1 = gaps[0]
                assert zh - g1 == pytest.approx(n.z_lo, abs=0.1)
                assert zh - g0 == pytest.approx(n.z_hi, abs=0.1)
            # The dispense opening above the lip is still lane wide.
            assert f0 + cfg.front_lip_z < n.z_lo and n.z_hi < ct
        elif seg.is_back:
            assert pose.up == "-X"
            # Solid back wall (back piece and single piece).
            assert len(polys) == 1 and sl.hole_count == 0
            assert sl.solid_area == pytest.approx(
                cfg.shelf_height * cfg.outer_width, rel=0.03)
        else:
            assert pose.up == "+X"
            # Interior: female seam end, C-shaped (lane opens through the
            # floor slot).
            assert len(polys) == 1 and sl.hole_count == 0
            assert sl.solid_area < 0.5 * cfg.shelf_height * cfg.outer_width
        if seg.male_pos:
            # The tabs point up: near the top, exactly two small islands
            # (flush floor tab + top dovetail tab).
            conn = cfg.joint.connector
            top = insp.mesh.section(
                plane_origin=[0, 0, z1 - conn.depth / 2.0],
                plane_normal=[0, 0, 1]).to_2D()[0].polygons_full
            assert len(top) == 2
            for p in top:
                minx, miny, maxx, maxy = p.bounds
                assert max(maxx - minx, maxy - miny) <= \
                    max(cfg.shelf_height / 4.0, conn.inner_width + 1.0)


# --- (e) overhangs in the exported on-end orientation ------------------------

def _to_model(pose, pts):
    """Posed (print) points -> use-frame points."""
    pts = np.asarray(pts, dtype=float)
    out = np.empty_like(pts)
    out[:, 1] = pts[:, 1]
    if pose.up == "+X":
        out[:, 0] = pts[:, 2]
        out[:, 2] = pose.model_zmax / 2.0 - pts[:, 0]
    else:
        out[:, 0] = pose.model_xmax - pts[:, 2]
        out[:, 2] = pts[:, 0] + pose.model_zmax / 2.0
    return out


def _overhang_components(insp, z_floor=0.3):
    import trimesh

    m = insp.mesh
    nz = m.face_normals[:, 2]
    cz = m.triangles_center[:, 2]
    flagged = np.where((nz < -(COS45 + 0.02)) & (cz > z_floor))[0]
    if len(flagged) == 0:
        return m, []
    fa = m.face_adjacency
    adj = fa[np.isin(fa[:, 0], flagged) & np.isin(fa[:, 1], flagged)]
    comps = trimesh.graph.connected_components(
        adj, nodes=flagged, min_len=1, engine="scipy")
    return m, comps


def hex_roof_span(cfg):
    """The ONLY side-pattern bridge allowed on end: a hex hole's flat roof,
    one side long (cell / sqrt(3), 6.93 mm full size, 1.73 mm at x0.25)."""
    return cfg.pattern_cell / math.sqrt(3.0)


def _classify(cfg, seg, m, comp):
    """'hex' (a side-wall hex roof: HORIZONTAL, across the wall, at most
    :func:`hex_roof_span` long), 'socket' (interior piece's socket/slot
    ceiling), or None (not allowed). A sloped steep-down face on the side
    walls -- e.g. the old vertex-up hex roofs, 30 deg from horizontal -- is
    no longer allowed: it is where the slicer found floating regions."""
    verts = m.vertices[m.faces[comp]].reshape(-1, 3)
    ay = np.abs(verts[:, 1])
    if (ay.min() >= cfg.lane_width / 2.0 - 0.05
            and np.all(m.face_normals[comp][:, 2] < -0.999)
            and np.ptp(verts[:, 2]) <= 0.01
            and np.ptp(verts[:, 0]) <= hex_roof_span(cfg) + TOL
            and np.ptp(verts[:, 1]) <= cfg.wall + TOL):
        return "hex"
    conn = cfg.joint.connector
    if (seg.female_neg and seg.male_pos
            and ay.max() <= conn.inner_width / 2.0 + 0.5
            and verts[:, 2].max()
            <= conn.depth + cfg.joint.detent_depth + 0.5):
        return "socket"
    return None


def _check_overhangs(data):
    from shapely.geometry import Point, Polygon

    cfg = data["cfg"]
    notch = Polygon(finger_notch_polygon(cfg)).buffer(0.5)
    report = []
    for seg, insp in zip(data["segs"], data["insps"]):
        pose = can_print_pose(cfg, seg.index)
        pads = [Polygon(p).buffer(0.5) for p in pad_polygons(cfg, seg.index)
                if p is not None]
        m, comps = _overhang_components(insp)
        kinds = {"hex": 0, "socket": 0}
        for comp in comps:
            kind = _classify(cfg, seg, m, comp)
            verts = m.vertices[m.faces[comp]].reshape(-1, 3)
            assert kind is not None, (
                f"seg {seg.index}: unsupported overhang, print bbox "
                f"{verts.min(0).round(2)} .. {verts.max(0).round(2)}")
            kinds[kind] += 1
            cen = _to_model(pose, m.triangles_center[comp])
            for x, y, z in cen:
                p = Point(x, z)
                if seg.is_front and cfg.finger_cutout:
                    assert not notch.contains(p), "finger notch overhang"
                if kind == "hex":
                    assert not any(pad.contains(p) for pad in pads), \
                        "top pad overhang"
        report.append(kinds)
    return report


@pytest.mark.parametrize("name", ["A", "B", "C", "D", "F"])
def test_e_no_unsupported_overhang_on_end(request, name):
    data = request.getfixturevalue(name)
    report = _check_overhangs(data)
    for seg, kinds in zip(data["segs"], report):
        # Only interior pieces may have the bounded socket ceilings.
        if not (seg.male_pos and seg.female_neg):
            assert kinds["socket"] == 0


def _notch_steep_area(cfg, insp, pose):
    """Area (mm^2) of downward faces steeper than 45 deg (above the first
    layer) on the side walls within 0.5 mm of the finger notch."""
    from shapely.geometry import Point, Polygon

    notch = Polygon(finger_notch_polygon(cfg)).buffer(0.5)
    m = insp.mesh
    nz = m.face_normals[:, 2]
    cz = m.triangles_center[:, 2]
    flagged = np.where((nz < -(COS45 + 0.02)) & (cz > 0.3))[0]
    if pose.up == "+Z":
        cen = m.triangles_center[flagged]
    else:
        cen = _to_model(pose, m.triangles_center[flagged])
    side = np.abs(cen[:, 1]) >= cfg.lane_width / 2.0 - 0.05
    near = np.array([notch.contains(Point(x, z)) for x, _y, z in cen],
                    dtype=bool)
    return float(m.area_faces[flagged[side & near]].sum())


@pytest.mark.parametrize("name", ["A", "B", "C", "D", "F"])
def test_e_notch_zero_steep_area_on_end(request, name):
    # Front piece (+X up: the apex is the hole's roof, 45 deg flanks) and
    # single piece (-X up: open end at the top), full size and x0.25.
    data = request.getfixturevalue(name)
    cfg = data["cfg"]
    seg = data["segs"][0]
    pose = can_print_pose(cfg, 0)
    assert pose.up == ("-X" if seg.is_back else "+X")
    assert _notch_steep_area(cfg, data["insps"][0], pose) == 0.0


def test_e_flat_notch_ceiling_is_the_reported_overhang(E):
    # Flat (floor down): the side walls are vertical and the notch's upper
    # edge is a ceiling anchored only at its back (the front is open), so it
    # cannot be a 45 deg roof without cutting the top rail. It is the one
    # documented flat overhang from the notch -- exactly the two wall-thick
    # strips over x in [0, x_full] (the apex flanks are 45 deg) -- and the
    # summary lists it under "flat prints need support".
    data = E["hex"]
    cfg = data["cfg"]
    n = finger_notch(cfg)
    pose = can_print_pose(cfg, 0)
    assert pose.up == "+Z"
    area = _notch_steep_area(cfg, data["insps"][0], pose)
    assert area == pytest.approx(2 * cfg.wall * n.x_full, rel=0.01)
    # Control on solid walls (with hex and no notch, cells sit there and
    # their roofs would count): none without the notch.
    assert _notch_steep_area(cfg, E["solid_nf"]["insps"][0], pose) == 0.0
    assert _notch_steep_area(cfg, E["solid"]["insps"][0], pose) == \
        pytest.approx(2 * cfg.wall * n.x_full, rel=0.01)
    lines = _can().summary(cfg, []).splitlines()
    assert ("  note: flat prints need support under the top tab, the roof "
            "and the finger-notch ceiling") in lines


# --- (f) flat reproduces the use-frame geometry --------------------------------

def test_f_flat_reproduces_use_frame(E, B):
    data = E["hex"]
    cfg = data["cfg"]
    conn = cfg.joint.connector
    for seg, insp, use, on_end in zip(data["segs"], data["insps"],
                                      data["use"], B["insps"]):
        pose = can_print_pose(cfg, seg.index)
        assert pose.up == "+Z"
        (x0, y0, z0), (x1, y1, z1) = insp.bounds
        assert (x0, x1) == pytest.approx((0.0, pose.model_xmax), abs=0.01)
        assert (y0, y1) == pytest.approx((-cfg.outer_width / 2,
                                          cfg.outer_width / 2), abs=0.01)
        assert (z0, z1) == pytest.approx((0.0, pose.model_zmax), abs=0.01)
        assert insp.volume == pytest.approx(on_end.volume, rel=0.005)
        assert insp.volume == pytest.approx(use.volume, rel=1e-4)
    ct = channel_top_z(cfg)
    z_tab = ct - cfg.top_pad + cfg.top_tab_height / 2.0
    assert _solid_at(data["insps"][0],
                     [(cfg.seg_length + conn.depth / 2.0, 0.0, z_tab)])[0]
    n = finger_notch(cfg)
    y = cfg.outer_width / 2.0 - cfg.wall / 2.0
    pt = [(n.x_full / 2.0, y, n.zc)]
    assert not _solid_at(data["insps"][0], pt)[0]
    assert not _solid_at(E["solid"]["insps"][0], pt)[0]
    assert _solid_at(E["solid_nf"]["insps"][0], pt)[0]


# --- wedge lip vs side pattern (design review round 2, finding 1) ------------

def _assert_wedge_solid(cfg, insp):
    f0 = floor_top_z(cfg, 0.0, 0.0)
    w, h = cfg.front_lip_base_x, cfg.front_lip_z
    pts = []
    for x in np.linspace(w + 0.2, w + h - 0.5, 12):
        top = f0 + h - (x - w) - 0.15
        for z in np.linspace(floor_top_z(cfg, 0.0, x) - 0.3, top, 6):
            for y in (0.0, cfg.lane_width / 2.0 - 0.5,
                      -cfg.lane_width / 2.0 + 0.5):
                pts.append((x, y, z))
    inside = _solid_at(insp, pts)
    assert inside.all(), np.asarray(pts)[~inside][:5]


@pytest.mark.parametrize("argv", [
    ("--type", "soda", "--total-length", "200", "--side-pattern", "slots"),
    ("--type", "chunky", "--total-length", "200"),
    ("--type", "soda", "--total-length", "200"),
])
def test_wedge_intact_and_no_tunnel(argv, tmp_path_factory):
    from shapely.geometry import Polygon

    data = _build("W", argv, tmp_path_factory)
    cfg = data["cfg"]
    assert cfg.segment_count == 1
    use = data["use"][0]
    assert data["models"][0].val().isValid()
    assert use.is_watertight and _bodies(use) == 1
    _assert_wedge_solid(cfg, use)
    # No pattern hole within a full border of the wedge (no thin rib, no
    # tunnel through the lane).
    wedge = Polygon(wedge_polygon(cfg))
    y = cfg.outer_width / 2.0 - cfg.wall / 2.0
    holes = _wall_loops(use, y)[1:]
    assert holes
    assert min(wedge.distance(h) for h in holes) >= cfg.pattern_wall - TOL
    # No overhang inside the lane (a tunnel ceiling would span the lane).
    pose = can_print_pose(cfg, 0)
    m, comps = _overhang_components(data["insps"][0])
    for comp in comps:
        verts = m.vertices[m.faces[comp]].reshape(-1, 3)
        assert np.abs(verts[:, 1]).min() >= cfg.lane_width / 2.0 - 0.05, (
            _to_model(pose, verts).min(0), _to_model(pose, verts).max(0))


def test_tiny_single_slots_build_and_keep_cells(tmp_path_factory):
    data = _build("T", ("--type", "soda", "--total-length", "200", "--scale",
                        "0.05", "--side-pattern", "slots",
                        "--no-finger-cutout"), tmp_path_factory)
    cfg = data["cfg"]
    assert cfg.side_pattern == "slots"
    use = data["use"][0]
    assert use.is_watertight and _bodies(use) == 1
    y = cfg.outer_width / 2.0 - cfg.wall / 2.0
    assert use.slice_at(y, "y").hole_count == 1
    _assert_wedge_solid(cfg, use)
