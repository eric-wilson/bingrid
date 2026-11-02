"""``<base>.settings.json`` output: the document, option_docs, round-trip and
every mode that writes it. Builds are stubbed, so no geometry is rendered."""
import dataclasses
import json
from argparse import Namespace
from datetime import datetime, timezone
from pathlib import Path

import pytest

from bingrid.cli import settings
from bingrid.cli.schema import ConstantDoc, OptionType


@pytest.fixture(autouse=True)
def _in_tmp(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)
    monkeypatch.setattr("sys.stdout.isatty", lambda: False)


@pytest.fixture
def app():
    import bingrid.cli.app as m
    import bingrid.cli.generators  # noqa: F401
    return m


@pytest.fixture
def registry():
    import bingrid.cli.generators  # noqa: F401
    from bingrid.cli.registry import REGISTRY
    return REGISTRY


def _stub(monkeypatch, name, outputs=("model.stl",)):
    """Stub the build: write nothing, report ``outputs`` inside output_dir."""
    from bingrid.cli.registry import REGISTRY

    spec = REGISTRY.get(name)

    def fake(config, ns, exporter):
        return [exporter.output_dir / o for o in outputs]

    monkeypatch.setitem(
        REGISTRY._specs, name, dataclasses.replace(spec, build_and_export=fake)
    )


# Small, valid flag sets per generator (no geometry is built: stubbed).
FLAGS = {
    "grid": ["--x", "1", "--y", "1", "--no-magnets"],
    "bin": ["--x", "1", "--y", "1", "--units", "2", "--no-stacking-lip"],
    "holder": ["--pocket-shape", "round", "--item-dia", "14.5", "--count", "4",
               "--pack"],
    "battery": ["--type", "AA", "--count", "2"],
    "can": ["--type", "soda", "--count", "2", "--scale", "1/4", "--test-can"],
    "drawer": ["--width", "100", "--depth", "100", "--no-magnets"],
}

EXPECTED_BASE = {
    "can": "can_soda",  # prefix only; the rest is the length + scale tag
    "drawer": "drawer_100x100mm",
}


def _settings_files(path):
    return sorted(Path(path).glob("*.settings.json"))


# --- written in every mode ---------------------------------------------------------

def test_mode1_writes_settings_and_lists_it(app, monkeypatch, capsys, tmp_path):
    _stub(monkeypatch, "bin")
    assert app.main(["bin", "--output-dir", "out"]) == 0
    files = _settings_files(tmp_path / "out")
    assert [f.name for f in files] == ["bin_1x1_u3_lip_floor1.0.settings.json"]
    out = capsys.readouterr().out
    assert f"  wrote {Path('out') / files[0].name}" in out
    doc = json.loads(files[0].read_text())
    assert doc["outputs"] == ["model.stl"]


def test_name_overrides_settings_base(app, monkeypatch, tmp_path):
    _stub(monkeypatch, "bin")
    assert app.main(["bin", "--name", "mine", "--output-dir", "out"]) == 0
    assert (tmp_path / "out" / "mine.settings.json").is_file()


@pytest.mark.parametrize("argv", [
    ["bin", "--no-settings-json", "--output-dir", "out"],
    ["--no-settings-json", "bin", "--output-dir", "out"],
    ["bin", "--no-settings-json"],
    ["--no-settings-json", "bin"],
])
def test_no_settings_json_writes_nothing(app, monkeypatch, tmp_path, argv):
    _stub(monkeypatch, "bin")
    assert app.main(argv) == 0
    assert not list(tmp_path.rglob("*.settings.json"))


def test_no_settings_json_with_config(app, monkeypatch, tmp_path):
    _stub(monkeypatch, "bin")
    (tmp_path / "f.json").write_text('{"generator": "bin"}')
    assert app.main(["--config", "f.json", "--no-settings-json"]) == 0
    assert not list(tmp_path.rglob("*.settings.json"))


def test_bare_no_settings_json_alone_is_no_item_error(app, capsys):
    assert app.main(["--no-settings-json"]) == 2
    assert "no item given" in capsys.readouterr().err


def test_mode3_no_input_writes_settings(app, monkeypatch, tmp_path):
    _stub(monkeypatch, "bin")
    assert app.main(["bin", "--no-input"]) == 0
    assert len(_settings_files(tmp_path / ".output")) == 1


def test_config_run_writes_settings(app, monkeypatch, tmp_path):
    _stub(monkeypatch, "bin")
    (tmp_path / "f.json").write_text('{"generator": "bin", "options": {"x": 2}}')
    assert app.main(["--config", "f.json"]) == 0
    files = _settings_files(tmp_path / ".output")
    assert len(files) == 1
    assert json.loads(files[0].read_text())["options"]["x"] == 2


def test_interactive_walkthrough_writes_settings(app, monkeypatch, tmp_path):
    import bingrid.cli.prompter as prompter

    _stub(monkeypatch, "bin")
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("sys.stdout.isatty", lambda: True)
    monkeypatch.setattr(prompter, "_ask_text", lambda label, dd: "")
    monkeypatch.setattr(prompter, "_ask_choice", lambda label, ch, d: d)
    monkeypatch.setattr(prompter, "_ask_bool", lambda label, d: d)
    assert app.main(["bin"]) == 0
    files = _settings_files(tmp_path / ".output")
    assert [f.name for f in files] == ["bin_1x1_u3_lip_floor1.0.settings.json"]
    doc = json.loads(files[0].read_text())
    assert doc["options"]["output_dir"] == ".output"
    assert doc["options"]["lip_wall"] is None


def test_write_failure_keeps_models_and_exits_1(app, monkeypatch, tmp_path, capsys):
    _stub(monkeypatch, "bin")
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "x.settings.json").mkdir()  # a dir blocks the file
    assert app.main(["bin", "--name", "x", "--output-dir", "out"]) == 1
    captured = capsys.readouterr()
    assert "could not write settings file" in captured.err
    assert "wrote out/model.stl" in captured.out


# --- per-generator document + round trip --------------------------------------------

@pytest.mark.parametrize("gen", list(FLAGS))
def test_every_generator_round_trips(app, monkeypatch, tmp_path, gen, registry):
    _stub(monkeypatch, gen)
    assert app.main([gen, *FLAGS[gen], "--output-dir", "a"]) == 0
    [written] = _settings_files(tmp_path / "a")
    if gen in EXPECTED_BASE:
        assert written.name.startswith(EXPECTED_BASE[gen])
    doc = json.loads(written.read_text())
    spec = registry.get(gen)

    assert list(doc) == [
        "format_version", "generator", "bingrid_version", "created",
        "options", "resolved", "constants", "option_docs", "outputs",
    ]
    assert doc["format_version"] == 1 and doc["generator"] == gen
    assert list(doc["options"]) == [o.dest for o in spec.options]
    assert list(doc["option_docs"]) == [o.dest for o in spec.options]
    assert doc["resolved"] and doc["constants"]

    # Load it back: the validated options equal the written ones.
    data = settings.read_settings(str(written))
    options = settings.validate_options(data, str(written), spec)
    assert {k: settings._jsonify(v) for k, v in options.items()} == doc["options"]

    # Replay through the CLI into another dir: identical options + name.
    assert app.main(["--config", str(written), "--output-dir", "b"]) == 0
    [replayed] = _settings_files(tmp_path / "b")
    assert replayed.name == written.name
    doc2 = json.loads(replayed.read_text())
    strip = lambda d: {k: v for k, v in d.items() if k != "output_dir"}
    assert strip(doc2["options"]) == strip(doc["options"])
    assert doc2["resolved"] == doc["resolved"]


def test_battery_options_keep_auto_values(app, monkeypatch, tmp_path):
    # build_config writes the preset dims / auto proud onto the namespace; the
    # snapshot is taken before that, so options keep null and resolved shows it.
    _stub(monkeypatch, "battery")
    assert app.main(["battery", "--type", "AA", "--count", "2",
                     "--output-dir", "a"]) == 0
    [f] = _settings_files(tmp_path / "a")
    doc = json.loads(f.read_text())
    assert doc["options"]["proud"] is None
    assert doc["options"]["pocket_shape"] == "auto"
    assert doc["resolved"]["pocket_shape"] == "round"
    assert doc["resolved"]["proud"] > 0
    assert doc["resolved"]["type"] == "AA"


def test_can_options_keep_auto_values(app, monkeypatch, tmp_path):
    _stub(monkeypatch, "can")
    assert app.main(["can", "--type", "chunky", "--total-length", "16in",
                     "--scale", "1/4", "--test-can", "--output-dir", "a"]) == 0
    [f] = _settings_files(tmp_path / "a")
    assert f.name == "can_chunky_406mm_scale0.25.settings.json"
    doc = json.loads(f.read_text())
    assert doc["options"]["can_dia"] is None
    assert doc["options"]["lip_height"] is None
    assert doc["options"]["scale"] == "1/4"
    assert doc["options"]["test_can"] is True
    r = doc["resolved"]
    assert r["segment_count"] == 2
    assert r["total_length_mm"] == pytest.approx(406.4)
    assert r["printed"]["scale"] == 0.25
    assert r["printed"]["test_can_count"] >= 1
    assert isinstance(r["printed"]["adjustments"], list)
    assert doc["constants"]["MIN_PRINT_WALL"]["value"] == 0.8
    assert doc["constants"]["MIN_PRINT_WALL"]["units"] == "mm"


def _can_config(app, *flags):
    from bingrid.cli.generators import can

    ns = app._build_top_parser().parse_args(["can", *flags])
    return can.build_config(ns), ns


def test_can_resolved_at_full_scale(app):
    from bingrid.cli.generators import can

    cfg, ns = _can_config(app, "--type", "soda", "--count", "4")
    r = can.resolved(cfg, ns)
    json.dumps(r)
    assert r["printed"]["scale"] == 1.0
    assert r["printed"]["adjustments"] == []
    assert r["printed"]["lane_width"] == r["lane_width"]


def test_can_resolved_at_quarter_scale(app):
    from bingrid.cli.generators import can

    cfg, ns = _can_config(app, "--type", "soda", "--count", "4", "--scale", "1/4")
    r = can.resolved(cfg, ns)
    json.dumps(r)
    assert r["printed"]["scale"] == 0.25
    assert r["printed"]["can_dia"] == pytest.approx(r["can_dia"] * 0.25, abs=1e-3)


def test_finger_depth_null_when_cutout_off(app):
    from bingrid.cli.generators import can

    cfg, ns = _can_config(app, "--count", "4", "--no-finger-cutout")
    assert can.resolved(cfg, ns)["finger_depth"] is None


# --- option_docs --------------------------------------------------------------------

VALID_TYPES = {"integer", "number", "string", "path", "boolean", "choice"}


def test_option_docs_cover_every_option_of_every_generator(registry):
    assert registry.names() == ["grid", "bin", "holder", "battery", "can", "drawer"]
    for spec in registry.specs():
        docs = settings.option_docs(spec)
        assert set(docs) == {o.dest for o in spec.options}
        for opt in spec.options:
            d = docs[opt.dest]
            assert d["type"] in VALID_TYPES
            assert d["flag"] == opt.flag
            assert d["help"] == opt.help
            if opt.type is OptionType.CHOICE:
                assert d["choices"] == list(opt.choices)
                assert d["default"] in d["choices"]
            else:
                assert "choices" not in d
            if opt.default is None:
                assert d["default"] is None and d["auto"]
            else:
                assert "auto" not in d
            assert d.get("required", False) is opt.required
            json.dumps(d)


def _doc(registry, gen, dest):
    return settings.option_docs(registry.get(gen))[dest]


def test_option_docs_spot_checks(registry):
    mag = _doc(registry, "grid", "magnets")
    assert mag["flag"] == "--no-magnets" and mag["flag_sets"] is False
    assert mag["type"] == "boolean" and mag["default"] is True

    lip = _doc(registry, "bin", "stacking_lip")
    assert lip["negative_flag"] == "--no-stacking-lip" and lip["flag_sets"] is True

    lh = _doc(registry, "can", "lip_height")
    assert lh["auto"] == "auto, 0.20 x the can diameter, min 6 mm"
    assert lh["units"] == "mm"

    fd = _doc(registry, "can", "finger_depth")
    assert fd["auto"].startswith("auto, at the lead can")
    assert fd["requires"] == {"finger_cutout": True}

    assert _doc(registry, "can", "slope_deg")["units"] == "deg"
    assert "units" not in _doc(registry, "can", "count")

    tear = _doc(registry, "grid", "magnet_teardrop_angle")
    assert tear["requires"] == {"magnets": True, "magnet_shape": "teardrop"}
    assert tear["units"] == "deg"

    width = _doc(registry, "drawer", "drawer_width")
    assert width["flag"] == "--width" and width["required"] is True
    assert "units" not in width  # STR accepts its own unit suffixes

    od = _doc(registry, "bin", "output_dir")
    assert od["type"] == "path" and od["default"] == ".output"

    assert _doc(registry, "holder", "x")["auto"].startswith("auto in fit-count")
    assert "required" not in _doc(registry, "holder", "count")


def test_option_doc_key_order(registry):
    d = _doc(registry, "bin", "stacking_lip")
    assert list(d) == ["flag", "negative_flag", "flag_sets", "type", "default",
                       "help"]
    d = _doc(registry, "drawer", "drawer_width")
    assert list(d) == ["flag", "type", "default", "auto", "required", "help"]
    d = _doc(registry, "bin", "lip_wall")
    assert list(d) == ["flag", "type", "default", "auto", "units", "requires",
                       "help"]


# --- document -----------------------------------------------------------------------

def test_document_is_deterministic_with_fixed_now(app, registry, tmp_path):
    spec = registry.get("bin")
    ns = app._build_top_parser().parse_args(["bin"])
    cfg = spec.build_config(ns)
    snap = settings.snapshot_options(spec, ns)
    now = datetime(2025, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
    paths = [tmp_path / "a.stl"]
    a = settings.dumps(settings.build_document(spec, snap, cfg, ns, paths, tmp_path, now))
    b = settings.dumps(settings.build_document(spec, snap, cfg, ns, paths, tmp_path, now))
    assert a == b and a.endswith("\n")
    doc = json.loads(a)
    assert doc["created"] == "2025-01-02T03:04:05+00:00"
    assert doc["outputs"] == ["a.stl"]
    assert a.startswith('{\n  "format_version": 1,')


def test_registry_specs_have_settings_hooks(registry):
    for spec in registry.specs():
        assert spec.base_name is not None, spec.name
        assert spec.resolved is not None, spec.name
        assert spec.constants, spec.name
        doc = settings.constants_doc(spec.constants)
        json.dumps(doc)
        for entry in doc.values():
            assert entry["help"]


def test_constant_doc_validation():
    ConstantDoc("SLIM", {"wall": 0.8, "stacking_lip": False}, None, "ok")
    with pytest.raises(ValueError):
        ConstantDoc("BAD", [1, 2], None, "lists are not allowed")
    with pytest.raises(ValueError):
        ConstantDoc("lower", 1, None, "name must be upper snake")
    with pytest.raises(ValueError):
        ConstantDoc("EMPTY", 1, None, "")
    with pytest.raises(ValueError):
        ConstantDoc("NAN", float("nan"), "mm", "non-finite")


def test_snapshot_stringifies_paths(registry):
    spec = registry.get("bin")
    ns = Namespace(**{o.dest: o.default for o in spec.options})
    ns.output_dir = Path("x/y")
    assert settings.snapshot_options(spec, ns)["output_dir"] == "x/y"
