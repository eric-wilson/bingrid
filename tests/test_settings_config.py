"""``--config FILE.json`` input: loading, validation, precedence and dispatch.

Builds are stubbed (``build_and_export`` captures the namespace), so these run
without geometry. Every test runs in ``tmp_path`` (autouse chdir) so the
default-on settings output never lands in the worktree.
"""
import dataclasses
import json
import sys
from pathlib import Path

import pytest

from bingrid.cli import settings


@pytest.fixture(autouse=True)
def _in_tmp(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)
    monkeypatch.setattr("sys.stdout.isatty", lambda: False)


@pytest.fixture
def app():
    import bingrid.cli.app as m
    import bingrid.cli.generators  # noqa: F401  ensure registration
    return m


def _stub(monkeypatch, name):
    """Replace ``name``'s build_and_export with a namespace-capturing stub."""
    from bingrid.cli.registry import REGISTRY

    captured = {}
    spec = REGISTRY.get(name)

    def fake(config, ns, exporter):
        captured["ns"] = ns
        captured["cfg"] = config
        return []

    monkeypatch.setitem(
        REGISTRY._specs, name, dataclasses.replace(spec, build_and_export=fake)
    )
    return captured


def _write(path, data):
    path = Path(path)
    if isinstance(data, (str, bytes)):
        if isinstance(data, str):
            path.write_text(data, encoding="utf-8")
        else:
            path.write_bytes(data)
    else:
        path.write_text(json.dumps(data), encoding="utf-8")
    return str(path)


def _err(capsys):
    return capsys.readouterr().err


HOLDER_OK = {"pocket_shape": "round", "item_dia": 14.5}
CAN_OK = {"type": "soda", "count": 2}


# --- loader errors: every row of the design table exits 2 ----------------------

def test_missing_file(app, capsys):
    assert app.main(["bin", "--config", "nope.json"]) == 2
    assert "error: config file not found: nope.json" in _err(capsys)


def test_directory_is_unreadable(app, tmp_path, capsys):
    (tmp_path / "d.json").mkdir()
    assert app.main(["bin", "--config", "d.json"]) == 2
    assert "error: cannot read config file d.json:" in _err(capsys)


def test_not_utf8(app, capsys):
    f = _write("f.json", b"\xff\xfe\x00")
    assert app.main(["bin", "--config", f]) == 2
    assert f"config file {f} is not valid UTF-8" in _err(capsys)


def test_bad_json(app, capsys):
    f = _write("f.json", '{"generator": "bin",,}')
    assert app.main(["--config", f]) == 2
    err = _err(capsys)
    assert f"config file {f} is not valid JSON:" in err
    assert "(line 1, column" in err


def test_top_level_not_object(app, capsys):
    f = _write("f.json", [1, 2])
    assert app.main(["bin", "--config", f]) == 2
    assert "top level must be a JSON object, got array" in _err(capsys)


def test_options_not_object(app, capsys):
    f = _write("f.json", {"generator": "bin", "options": [1]})
    assert app.main(["--config", f]) == 2
    assert '"options" must be a JSON object, got array' in _err(capsys)


def test_no_generator_without_subcommand(app, capsys):
    f = _write("f.json", {"options": {}})
    assert app.main(["--config", f]) == 2
    err = _err(capsys)
    assert 'no "generator" key' in err
    assert "grid, bin, holder, battery, can, drawer" in err


def test_null_generator_without_subcommand(app, capsys):
    f = _write("f.json", {"generator": None})
    assert app.main(["--config", f]) == 2
    assert 'no "generator" key' in _err(capsys)


def test_null_generator_with_subcommand_is_absent(app, monkeypatch):
    cap = _stub(monkeypatch, "bin")
    f = _write("f.json", {"generator": None, "options": {"wall": 2}})
    assert app.main(["bin", "--config", f]) == 0
    assert cap["ns"].wall == 2.0


def test_unknown_generator_suggests(app, capsys):
    f = _write("f.json", {"generator": "cann"})
    assert app.main(["--config", f]) == 2
    err = _err(capsys)
    assert 'unknown generator "cann" (did you mean "can"?)' in err
    assert "choose one of: grid, bin" in err


def test_generator_mismatch(app, capsys):
    f = _write("f.json", {"generator": "battery"})
    assert app.main(["holder", "--config", f]) == 2
    assert (
        'is for generator "battery" but the subcommand is "holder"'
        in _err(capsys)
    )


def test_unknown_option_suggests(app, capsys):
    f = _write("f.json", {"generator": "can", "options": {"lane_paddin": 1}})
    assert app.main(["--config", f]) == 2
    err = _err(capsys)
    assert 'unknown option "lane_paddin" for generator "can"' in err
    assert '(did you mean "lane_padding"?)' in err
    assert "valid options: type, can_dia, can_length" in err


@pytest.mark.parametrize("gen,key,dest,flag", [
    ("drawer", "width", "drawer_width", "--width"),
    ("drawer", "depth", "drawer_depth", "--depth"),
    ("bin", "3mf", "three_mf", "--3mf"),
    ("bin", "3mf_paint", "three_mf_paint", "--3mf-paint"),
])
def test_flag_name_key_points_to_dest(app, capsys, gen, key, dest, flag):
    f = _write("f.json", {"generator": gen, "options": {key: True}})
    assert app.main(["--config", f]) == 2
    err = _err(capsys)
    assert f'("{key}" is the {flag} flag; the JSON key is "{dest}")' in err
    assert "did you mean" not in err


def test_negative_flag_key_hints_false(app, capsys):
    f = _write("f.json", {"generator": "grid", "options": {"no_magnets": True}})
    assert app.main(["--config", f]) == 2
    assert (
        '("no_magnets" is the --no-magnets flag; the JSON key is "magnets"; '
        'use "magnets": false)' in _err(capsys)
    )


def test_pair_negative_flag_key_hints_false(app, capsys):
    f = _write("f.json", {"generator": "bin",
                          "options": {"no_stacking_lip": True}})
    assert app.main(["--config", f]) == 2
    assert 'use "stacking_lip": false' in _err(capsys)


def test_flag_alias_typo_maps_back_to_dest(app, capsys):
    f = _write("f.json", {"generator": "drawer", "options": {"widht": "10"}})
    assert app.main(["--config", f]) == 2
    assert '(did you mean "drawer_width"?)' in _err(capsys)


def test_wrong_type(app, capsys):
    f = _write("f.json", {"generator": "bin", "options": {"wall": "3"}})
    assert app.main(["--config", f]) == 2
    assert 'option "wall" must be a number, got string "3"' in _err(capsys)


def test_bool_for_int(app, capsys):
    f = _write("f.json", {"generator": "bin", "options": {"x": True}})
    assert app.main(["--config", f]) == 2
    assert 'option "x" must be an integer, got boolean true' in _err(capsys)


def test_bool_for_float(app, capsys):
    f = _write("f.json", {"generator": "bin", "options": {"wall": False}})
    assert app.main(["--config", f]) == 2
    assert 'option "wall" must be a number, got boolean false' in _err(capsys)


def test_float_for_int_rejected(app, capsys):
    f = _write("f.json", {"generator": "bin", "options": {"x": 3.0}})
    assert app.main(["--config", f]) == 2
    assert 'option "x" must be an integer, got number 3.0' in _err(capsys)


def test_int_for_bool_rejected(app, capsys):
    f = _write("f.json", {"generator": "bin", "options": {"stacking_lip": 1}})
    assert app.main(["--config", f]) == 2
    assert 'option "stacking_lip" must be true or false' in _err(capsys)


def test_number_for_str_suggests_quoting(app, capsys):
    f = _write("f.json", {"generator": "can", "options": {"scale": 0.25}})
    assert app.main(["--config", f]) == 2
    assert (
        'option "scale" must be a string, got number 0.25 (quote it: "0.25")'
        in _err(capsys)
    )


def test_null_for_non_nullable(app, capsys):
    f = _write("f.json", {"generator": "bin", "options": {"wall": None}})
    assert app.main(["--config", f]) == 2
    assert (
        'option "wall" cannot be null (it has no auto value); give a number'
        in _err(capsys)
    )


def test_non_finite(app, capsys):
    f = _write("f.json", '{"generator": "bin", "options": {"wall": NaN}}')
    assert app.main(["--config", f]) == 2
    assert 'option "wall" must be a finite number' in _err(capsys)


def test_bad_choice_suggests(app, capsys):
    f = _write("f.json", {"generator": "holder", "options": {"fit": "lose"}})
    assert app.main(["--config", f]) == 2
    assert (
        'option "fit" must be one of: snug, normal, loose; got "lose" '
        '(did you mean "loose"?)' in _err(capsys)
    )


def test_config_without_value_is_usage_error(app):
    with pytest.raises(SystemExit) as exc:
        app.main(["bin", "--config"])
    assert exc.value.code == 2


# --- coercion / ignored keys --------------------------------------------------

def test_int_for_float_is_coerced(app, monkeypatch):
    cap = _stub(monkeypatch, "bin")
    f = _write("f.json", {"generator": "bin", "options": {"wall": 2}})
    assert app.main(["--config", f]) == 0
    assert cap["ns"].wall == 2.0 and isinstance(cap["ns"].wall, float)


def test_informational_and_unknown_top_level_keys_ignored(app, monkeypatch):
    cap = _stub(monkeypatch, "bin")
    f = _write("f.json", {
        "format_version": 99, "generator": "bin", "bingrid_version": "x",
        "created": "never", "options": {"x": 2},
        "resolved": {"bogus": 1}, "constants": {"NOPE": 1},
        "option_docs": {"zzz": {}}, "outputs": ["a.stl"], "my_note": "hi",
    })
    assert app.main(["--config", f]) == 0
    assert cap["ns"].x == 2


def test_missing_options_means_defaults(app, monkeypatch):
    cap = _stub(monkeypatch, "bin")
    f = _write("f.json", {"generator": "bin"})
    assert app.main(["--config", f]) == 0
    assert cap["ns"].x == 1 and cap["ns"].wall == 1.2


def test_path_option_coerced(app, monkeypatch, tmp_path):
    cap = _stub(monkeypatch, "bin")
    f = _write("f.json", {"generator": "bin", "options": {"output_dir": "out"}})
    assert app.main(["--config", f]) == 0
    assert cap["ns"].output_dir == Path("out")
    assert list((tmp_path / "out").glob("*.settings.json"))


# --- dispatch ------------------------------------------------------------------

def test_no_subcommand_uses_generator_key(app, monkeypatch):
    cap = _stub(monkeypatch, "grid")
    f = _write("f.json", {"generator": "grid", "options": {"x": 3}})
    assert app.main(["--config", f]) == 0
    assert cap["ns"].x == 3


def test_no_subcommand_with_trailing_override(app, monkeypatch):
    cap = _stub(monkeypatch, "bin")
    f = _write("f.json", {"generator": "bin", "options": {"wall": 2}})
    assert app.main(["--config", f, "--wall", "3"]) == 0
    assert cap["ns"].wall == 3.0


def test_config_file_named_like_a_generator(app, monkeypatch):
    cap = _stub(monkeypatch, "bin")
    _write("can", {"generator": "bin", "options": {"x": 2}})
    assert app.main(["--config", "can"]) == 0
    assert cap["ns"].x == 2


def test_override_value_equal_to_generator_name(app, monkeypatch):
    cap = _stub(monkeypatch, "can")
    f = _write("f.json", {"generator": "can", "options": CAN_OK})
    assert app.main(["--config", f, "--name", "bin"]) == 0
    assert cap["ns"].name == "bin"


def test_config_equals_form(app, monkeypatch):
    cap = _stub(monkeypatch, "bin")
    f = _write("f.json", {"generator": "bin", "options": {"x": 2}})
    assert app.main([f"--config={f}"]) == 0
    assert cap["ns"].x == 2


def test_repeated_config_last_wins(app, monkeypatch):
    cap = _stub(monkeypatch, "bin")
    a = _write("a.json", {"generator": "bin", "options": {"wall": 3}})
    b = _write("b.json", {"generator": "bin", "options": {"wall": 4}})
    assert app.main(["--config", a, "--config", b]) == 0
    assert cap["ns"].wall == 4.0


def test_config_never_prompts_on_tty(app, monkeypatch):
    import bingrid.cli.prompter as prompter

    def boom(*a, **k):  # pragma: no cover - must never be called
        raise AssertionError("prompter must not run with --config")

    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("sys.stdout.isatty", lambda: True)
    monkeypatch.setattr(prompter, "walk_options", boom)
    monkeypatch.setattr(prompter, "select_item", boom)
    cap = _stub(monkeypatch, "bin")
    f = _write("f.json", {"generator": "bin"})
    assert app.main(["bin", "--config", f]) == 0
    assert app.main(["--config", f]) == 0
    assert cap["ns"].x == 1


def test_only_generator_runs_precheck(app, monkeypatch, capsys):
    _stub(monkeypatch, "can")
    f = _write("f.json", {"generator": "can"})
    assert app.main(["--config", f]) == 2
    assert "one of --total-length or --count is required" in capsys.readouterr().out


# --- precedence: CLI flag > config > schema default -----------------------------

def _run(app, monkeypatch, gen, options, flags=()):
    cap = _stub(monkeypatch, gen)
    f = _write("p.json", {"generator": gen, "options": options})
    assert app.main([gen, "--config", f, *flags]) == 0
    return cap["ns"]


def test_scalar_precedence(app, monkeypatch):
    assert _run(app, monkeypatch, "bin", {}).wall == 1.2
    assert _run(app, monkeypatch, "bin", {"wall": 3}).wall == 3.0
    assert _run(app, monkeypatch, "bin", {"wall": 3}, ["--wall", "4"]).wall == 4.0


def test_choice_precedence(app, monkeypatch):
    opts = {**HOLDER_OK, "fit": "loose"}
    assert _run(app, monkeypatch, "holder", opts).fit == "loose"
    assert _run(app, monkeypatch, "holder", opts, ["--fit", "snug"]).fit == "snug"


def test_pair_stacking_lip_both_ways(app, monkeypatch):
    run = lambda o, fl=(): _run(app, monkeypatch, "bin", o, fl).stacking_lip
    assert run({"stacking_lip": False}) is False
    assert run({"stacking_lip": False}, ["--stacking-lip"]) is True
    assert run({"stacking_lip": True}, ["--no-stacking-lip"]) is False
    assert run({}) is True


def test_pair_center_grid_both_ways(app, monkeypatch):
    run = lambda o, fl=(): _run(
        app, monkeypatch, "holder", {**HOLDER_OK, **o}, fl).center_grid
    assert run({"center_grid": True}, ["--pack"]) is False
    assert run({"center_grid": False}) is False
    assert run({"center_grid": False}, ["--center-grid"]) is True


def test_negative_off_magnets_both_ways(app, monkeypatch):
    run = lambda o, fl=(): _run(app, monkeypatch, "grid", o, fl).magnets
    assert run({"magnets": True}, ["--no-magnets"]) is False
    assert run({"magnets": False}) is False
    assert run({"magnets": True}) is True
    assert run({}, ["--no-magnets"]) is False


def test_positive_on_test_can_both_ways(app, monkeypatch):
    run = lambda o, fl=(): _run(
        app, monkeypatch, "can", {**CAN_OK, **o}, fl).test_can
    assert run({"test_can": False}, ["--test-can"]) is True
    assert run({"test_can": True}) is True
    assert run({"test_can": False}) is False


# --- slim + explicit dests --------------------------------------------------------

@pytest.mark.parametrize("argv_tail", [
    lambda f: ["--config", f, "holder", "--slim", "--wall", "1.2"],
    lambda f: ["holder", "--config", f, "--slim", "--wall", "1.2"],
    lambda f: ["--config", f, "--slim", "--wall", "1.2"],
])
def test_slim_keeps_typed_wall_in_every_argv_order(app, monkeypatch, argv_tail):
    cap = _stub(monkeypatch, "holder")
    f = _write("f.json", {"generator": "holder", "options": HOLDER_OK})
    assert app.main(argv_tail(f)) == 0
    assert cap["ns"].wall == 1.2
    assert cap["ns"].floor == 0.8


def test_slim_round_trip_keeps_written_values(app, monkeypatch, tmp_path):
    cap = _stub(monkeypatch, "holder")
    flags = ["--pocket-shape", "round", "--item-dia", "14.5", "--slim"]
    assert app.main(["holder", *flags, "--wall", "1.2",
                     "--output-dir", "a", "--name", "h"]) == 0
    doc = json.loads((tmp_path / "a" / "h.settings.json").read_text())
    assert doc["options"]["wall"] == 1.2
    assert doc["options"]["floor"] == 0.8
    assert doc["options"]["stacking_lip"] is False
    assert app.main(["--config", "a/h.settings.json", "--output-dir", "b"]) == 0
    assert cap["ns"].wall == 1.2 and cap["ns"].floor == 0.8
    doc2 = json.loads((tmp_path / "b" / "h.settings.json").read_text())
    assert {k: v for k, v in doc2["options"].items() if k != "output_dir"} == \
        {k: v for k, v in doc["options"].items() if k != "output_dir"}


# --- docs/examples stay valid ---------------------------------------------------

EXAMPLES = sorted(
    (Path(__file__).resolve().parent.parent / "docs" / "examples").glob("*.json")
)


def test_examples_exist():
    names = {p.name for p in EXAMPLES}
    assert {"can-chunky-16in-quarter.json", "holder-aa.json"} <= names


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.name)
def test_example_configs_validate_and_build_config(app, path):
    from bingrid.cli.registry import REGISTRY

    data = settings.read_settings(str(path))
    name = settings.resolve_generator(data, str(path), None, REGISTRY.names())
    spec = REGISTRY.get(name)
    options = settings.validate_options(data, str(path), spec)
    parser = app._build_top_parser()
    parser._bingrid_subparsers[name].set_defaults(**options)
    ns = parser.parse_args([name])
    for key, value in options.items():
        assert getattr(ns, key) == value
    assert spec.precheck(ns) is None
    spec.build_config(ns)
