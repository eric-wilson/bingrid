"""Integration tests for ``bingrid can --test-can``, MEASURED on our own mesh.

Builds the 16in chunky shelf at 1/4 scale with ``--test-can`` through the real
CLI into ``tmp_path`` (never ``samples/``) and measures the test-can STL with
``MeshInspector`` / trimesh: one watertight body standing upright (extents
~ (D, D, L), min z = 0, centred in XY), both end edges chamfered, and it fits
the scaled lane with the full-size clearance. Without ``--test-can`` no
test-can file is written. Marked ``integration`` (slow).
"""
import numpy as np
import pytest

from bingrid.config import can_test_dims

pytestmark = pytest.mark.integration

ARGV = ("--type", "chunky", "--total-length", "16in", "--scale", "1/4")
TOL = 0.05


def _cfg(*argv):
    import bingrid.cli.generators  # noqa: F401
    import bingrid.cli.generators.can as can
    from bingrid.cli.app import _build_top_parser
    return can.build_config(_build_top_parser().parse_args(["can", *argv]))


def _insp(path):
    from bingrid.meshtools.inspector import MeshInspector
    return MeshInspector.load(path, normalize=False)


def _run(app_mod, out, *extra):
    rc = app_mod.main(["can", *ARGV, *extra, "--no-input",
                       "--output-dir", str(out)])
    assert rc == 0
    return sorted(p.name for p in out.iterdir())


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    import bingrid.cli.app as app_mod
    out = tmp_path_factory.mktemp("testcan")
    names = _run(app_mod, out, "--test-can")
    return out, names


def _radius_at(mesh, z):
    """MEASURED radius of the section at height ``z`` (max |xy| of the slice)."""
    section = mesh.section(plane_origin=(0, 0, z), plane_normal=(0, 0, 1))
    assert section is not None, f"no section at z={z}"
    return float(np.max(np.linalg.norm(section.vertices[:, :2], axis=1)))


def test_files_written(built):
    _, names = built
    base = "can_chunky_406mm_scale0.25"
    assert f"{base}_testcan.stl" in names
    assert f"{base}_testcan.step" in names
    assert f"{base}_seg1of2.stl" in names and f"{base}_seg2of2.stl" in names


def test_one_watertight_upright_body(built):
    out, _ = built
    cfg = _cfg(*ARGV)
    dims = can_test_dims(cfg)
    insp = _insp(out / "can_chunky_406mm_scale0.25_testcan.stl")
    mesh = insp.mesh
    assert mesh.is_watertight
    assert len(mesh.split(only_watertight=False)) == 1
    lo, hi = (np.asarray(b) for b in insp.bounds)
    ext = hi - lo
    assert ext[0] == pytest.approx(dims.dia, abs=TOL)
    assert ext[1] == pytest.approx(dims.dia, abs=TOL)
    assert ext[2] == pytest.approx(dims.length, abs=TOL)
    assert lo[2] == pytest.approx(0.0, abs=1e-6)
    # centred in XY
    assert (lo[0] + hi[0]) / 2 == pytest.approx(0.0, abs=TOL)
    assert (lo[1] + hi[1]) / 2 == pytest.approx(0.0, abs=TOL)


def test_both_ends_chamfered(built):
    out, _ = built
    dims = can_test_dims(_cfg(*ARGV))
    mesh = _insp(out / "can_chunky_406mm_scale0.25_testcan.stl").mesh
    r_mid = _radius_at(mesh, dims.length / 2)
    assert r_mid == pytest.approx(dims.dia / 2, abs=TOL)
    for z in (0.05, dims.length - 0.05):
        shrink = r_mid - _radius_at(mesh, z)
        # 45 deg chamfer: at 0.05 mm in, the radius is short by chamfer - 0.05
        assert shrink == pytest.approx(dims.chamfer - 0.05, abs=TOL)


def test_fits_the_scaled_lane(built):
    out, _ = built
    cfg = _cfg(*ARGV)
    insp = _insp(out / "can_chunky_406mm_scale0.25_testcan.stl")
    ext = np.subtract(insp.bounds[1], insp.bounds[0])
    dia, length = max(ext[0], ext[1]), ext[2]
    assert dia + 2 * cfg.clearance <= cfg.lane_bore + 1e-6
    assert length + cfg.clearance <= cfg.lane_width + 1e-6


def test_no_test_can_without_flag(tmp_path):
    import bingrid.cli.app as app_mod
    names = _run(app_mod, tmp_path)
    assert not any("testcan" in n for n in names)
