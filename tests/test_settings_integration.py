"""Round-trip integration: ``bingrid X <flags>`` then ``bingrid --config
X.settings.json`` must give the same options and the same STL bytes.

Marked ``integration`` (real CadQuery builds). Run with::

    pytest -m integration tests/test_settings_integration.py
"""
import json
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration

# Small, quick builds, one per generator.
BUILDS = {
    "grid": ["--x", "1", "--y", "1", "--no-magnets"],
    "bin": ["--x", "1", "--y", "1", "--units", "2"],
    "holder": ["--pocket-shape", "round", "--item-dia", "14.5", "--count", "1"],
    "battery": ["--type", "AA", "--count", "1"],
    "can": ["--type", "soda", "--count", "2", "--scale", "1/4",
            "--side-pattern", "solid", "--test-can"],
    "drawer": ["--width", "100", "--depth", "100", "--no-magnets"],
}


@pytest.fixture(autouse=True)
def _non_tty(monkeypatch):
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)
    monkeypatch.setattr("sys.stdout.isatty", lambda: False)


@pytest.mark.parametrize("gen", list(BUILDS))
def test_flags_then_config_round_trip(gen, tmp_path):
    from bingrid.cli.app import main

    a, b = tmp_path / "a", tmp_path / "b"
    assert main([gen, *BUILDS[gen], "--output-dir", str(a)]) == 0
    [written] = sorted(a.glob("*.settings.json"))
    assert main(["--config", str(written), "--output-dir", str(b)]) == 0
    [replayed] = sorted(b.glob("*.settings.json"))
    assert replayed.name == written.name

    doc_a = json.loads(written.read_text())
    doc_b = json.loads(replayed.read_text())
    strip = lambda d: {k: v for k, v in d.items() if k != "output_dir"}
    assert strip(doc_b["options"]) == strip(doc_a["options"])
    assert doc_b["resolved"] == doc_a["resolved"]
    assert doc_b["outputs"] == doc_a["outputs"]

    names_a = sorted(p.name for p in a.iterdir())
    names_b = sorted(p.name for p in b.iterdir())
    assert names_a == names_b
    # Every listed output exists; the settings file is not in its own list.
    for rel in doc_a["outputs"]:
        assert (a / rel).is_file()
    assert written.name not in doc_a["outputs"]

    stls = sorted(a.glob("*.stl"))
    assert stls
    for stl in stls:
        assert (b / stl.name).read_bytes() == stl.read_bytes(), stl.name
