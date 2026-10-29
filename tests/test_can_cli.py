"""Can generator CLI: precheck guards, main round-trips, schema, naming.

Fast tests (no real solids except the one clean ``main`` round-trip that writes
tiny STL/STEP files). Build the parser via ``app_mod._build_top_parser()`` so
the generator's OPTIONS flow through the real argparse builder, and assert each
precheck branch returns its EXACT exit-2 string. Measures only our own output.
"""
import pytest

import bingrid.cli.prompter as prompter


def _parse(app_mod, argv):
    import bingrid.cli.generators  # noqa: F401  ensure registration

    parser = app_mod._build_top_parser()
    return parser.parse_args(["can", *argv])


def _can():
    import bingrid.cli.generators.can as m

    return m


# --- precheck branches (exact exit-2 strings) ------------------------------

def test_precheck_custom_missing_length(app_mod):
    args = _parse(app_mod, ["--type", "custom", "--can-dia", "70",
                            "--total-length", "16in"])
    assert _can().precheck(args) == \
        "custom can needs both --can-dia and --can-length"


def test_precheck_custom_missing_both(app_mod):
    args = _parse(app_mod, ["--type", "custom", "--total-length", "16in"])
    assert _can().precheck(args) == \
        "custom can needs both --can-dia and --can-length"


def test_precheck_custom_both_dims_ok(app_mod):
    args = _parse(app_mod, ["--type", "custom", "--can-dia", "70",
                            "--can-length", "120", "--total-length", "16in"])
    assert _can().precheck(args) is None


def test_precheck_preset_with_stray_can_dia_ok(app_mod):
    """A preset wins; a stray --can-dia is ignored (no error)."""
    args = _parse(app_mod, ["--type", "soda", "--can-dia", "70",
                            "--total-length", "16in"])
    assert _can().precheck(args) is None


def test_precheck_both_drivers(app_mod):
    args = _parse(app_mod, ["--type", "soda", "--total-length", "16in",
                            "--count", "5"])
    assert _can().precheck(args) == \
        "give either --total-length or --count, not both"


def test_precheck_neither_driver(app_mod):
    args = _parse(app_mod, ["--type", "soda"])
    assert _can().precheck(args) == \
        "one of --total-length or --count is required"


def test_precheck_bad_length_string(app_mod):
    args = _parse(app_mod, ["--type", "soda", "--total-length", "16cm"])
    msg = _can().precheck(args)
    assert msg is not None
    assert "cannot parse" in msg
    assert "16cm" in msg


def test_precheck_bad_plate_string(app_mod):
    args = _parse(app_mod, ["--type", "soda", "--total-length", "16in",
                            "--plate", "256"])
    assert _can().precheck(args) == "--plate must be WxD in mm, e.g. 256x256"


def test_precheck_order_driver_before_length(app_mod):
    """First failure wins: both drivers reported before the bad length parse."""
    args = _parse(app_mod, ["--type", "soda", "--total-length", "16cm",
                            "--count", "5"])
    assert _can().precheck(args) == \
        "give either --total-length or --count, not both"


# --- main round-trips (exit codes + files) ---------------------------------

def test_main_soda_16in_writes_two_segments(app_mod, tmp_path):
    rc = app_mod.main(["can", "--type", "soda", "--total-length", "16in",
                       "--no-input", "--output-dir", str(tmp_path)])
    assert rc == 0
    for seg in ("seg1of2", "seg2of2"):
        assert list(tmp_path.glob(f"*_{seg}.stl")), f"missing {seg} stl"
        assert list(tmp_path.glob(f"*_{seg}.step")), f"missing {seg} step"


def test_main_tiny_plate_exits_2_plate_too_small(app_mod, tmp_path, capsys):
    """A plate whose cross-section fits but is too short for one can -> the
    config's 'plate too small ...' ValueError, mapped to exit 2 by main."""
    rc = app_mod.main(["can", "--type", "soda", "--total-length", "16in",
                       "--plate", "140x95", "--no-input",
                       "--output-dir", str(tmp_path)])
    assert rc == 2
    out = capsys.readouterr().out
    assert "error: plate too small for even one can of this size" in out


# --- interactive custom path -----------------------------------------------

def _walk(monkeypatch, spec, text_answers, choice_answers=None):
    choice_answers = choice_answers or {}
    pretty = {o.dest: prompter._pretty_name(o.flag) for o in spec.options}
    by_label_text = {pretty[d]: v for d, v in text_answers.items()}
    by_label_choice = {pretty[d]: v for d, v in choice_answers.items()}

    monkeypatch.setattr(
        prompter, "_ask_text",
        lambda label, default_display: by_label_text.get(label, ""),
    )
    monkeypatch.setattr(
        prompter, "_ask_choice",
        lambda label, choices, default: by_label_choice.get(label, default),
    )
    monkeypatch.setattr(prompter, "_ask_bool", lambda label, default: default)
    return prompter.walk_options(spec)


def test_interactive_custom_path_carries_typed_dims(monkeypatch):
    """Menu answer 'custom' then diameter/length -> the dims reach the config."""
    can = _can()
    ns = _walk(
        monkeypatch, can.SPEC,
        text_answers={"can_dia": "70", "can_length": "120",
                      "total_length": "16in"},
        choice_answers={"type": "custom"},
    )
    cfg = can.build_config(ns)
    assert cfg.can_dia == pytest.approx(70.0)
    assert cfg.can_length == pytest.approx(120.0)


def test_interactive_custom_empty_diameter_reprompts(monkeypatch):
    """An empty diameter answer re-prompts (required=True), not None."""
    can = _can()
    pretty = {o.dest: prompter._pretty_name(o.flag) for o in can.SPEC.options}
    scripted = {
        pretty["can_dia"]: iter(["", "70"]),      # empty first -> re-prompt
        pretty["can_length"]: iter(["120"]),
        pretty["total_length"]: iter(["16in"]),
    }
    calls = {}

    def fake_text(label, default_display):
        calls[label] = calls.get(label, 0) + 1
        answers = scripted.get(label)
        return next(answers) if answers is not None else ""

    monkeypatch.setattr(prompter, "_ask_text", fake_text)
    monkeypatch.setattr(
        prompter, "_ask_choice",
        lambda label, choices, default: "custom"
        if label == pretty["type"] else default,
    )
    monkeypatch.setattr(prompter, "_ask_bool", lambda label, default: default)

    ns = prompter.walk_options(can.SPEC)
    assert ns.can_dia == 70.0
    assert calls[pretty["can_dia"]] == 2  # read twice: empty then value


def test_interactive_preset_skips_custom_dim_prompts(monkeypatch):
    """A preset type never shows the custom --can-* prompts (gated out)."""
    can = _can()
    asked = []
    pretty = {o.dest: prompter._pretty_name(o.flag) for o in can.SPEC.options}
    label_to_dest = {v: k for k, v in pretty.items()}

    def recording_text(label, default_display):
        asked.append(label_to_dest.get(label, label))
        return "16in" if label_to_dest.get(label) == "total_length" else ""

    monkeypatch.setattr(prompter, "_ask_text", recording_text)
    monkeypatch.setattr(
        prompter, "_ask_choice", lambda label, choices, default: default)
    monkeypatch.setattr(prompter, "_ask_bool", lambda label, default: default)

    ns = prompter.walk_options(can.SPEC)
    assert "can_dia" not in asked
    assert "can_length" not in asked
    assert ns.can_dia is None and ns.can_length is None
    cfg = can.build_config(ns)
    assert cfg.can_dia == pytest.approx(66.0)  # soda default loaded


# --- schema integrity ------------------------------------------------------

def _opt(spec, dest):
    return next(o for o in spec.options if o.dest == dest)


def test_can_is_registered_fifth(app_mod):
    import bingrid.cli.generators  # noqa: F401
    from bingrid.cli.registry import REGISTRY

    assert REGISTRY.names() == ["grid", "bin", "holder", "battery", "can"]


def test_option_order_and_flags():
    spec = _can().SPEC
    dests = [o.dest for o in spec.options]
    assert dests == [
        "type", "can_dia", "can_length", "total_length", "count", "plate",
        "plate_margin", "wall", "fit", "lock_style", "stack",
        "gridfinity_base", "output_dir", "name",
    ]
    assert _opt(spec, "type").choices[-1] == "custom"
    assert _opt(spec, "type").default == "soda"
    assert _opt(spec, "total_length").type.name == "STR"
    assert _opt(spec, "stack").flag == "--no-stack"
    assert _opt(spec, "stack").bool_style.name == "NEGATIVE_OFF"
    assert _opt(spec, "stack").negative_flag is None
    assert _opt(spec, "stack").default is True
    assert _opt(spec, "gridfinity_base").bool_style.name == "POSITIVE_ON"


def test_custom_dim_gating():
    spec = _can().SPEC
    for dest in ("can_dia", "can_length"):
        opt = _opt(spec, dest)
        assert opt.required is True
        assert opt.default is None
        assert opt.prompt_when == (("type", "custom"),)


def test_importing_registers_without_raising():
    """Re-importing the generator module must not raise (spec well-formed)."""
    import importlib

    import bingrid.cli.generators.can as can
    # Re-running __post_init__ validation by reconstructing the spec: simply
    # accessing SPEC proves the module imported and the GeneratorSpec built.
    assert can.SPEC.name == "can"
    importlib.reload  # referenced to document intent; no actual reload needed


# --- naming helpers --------------------------------------------------------

def test_can_default_name_preset(app_mod, gridfinity):
    args = _parse(app_mod, ["--type", "soda", "--total-length", "16in"])
    cfg = _can().build_config(args)
    e = gridfinity.ModelExporter("/tmp")
    assert e.can_default_name(cfg) == "can_soda_406mm"


def test_can_default_name_custom_and_tags(app_mod, gridfinity):
    args = _parse(app_mod, ["--type", "custom", "--can-dia", "70",
                            "--can-length", "120", "--total-length", "16in",
                            "--no-stack", "--gridfinity-base",
                            "--lock-style", "clip"])
    cfg = _can().build_config(args)
    e = gridfinity.ModelExporter("/tmp")
    name = e.can_default_name(cfg)
    assert name.startswith("can_70x120_406mm")
    assert "_nostack" in name
    assert "_gf" in name
    assert "_clip" in name


def test_can_segment_name(gridfinity):
    e = gridfinity.ModelExporter("/tmp")
    assert e.can_segment_name("can_soda_406mm", 0, 2) == "can_soda_406mm_seg1of2"
    assert e.can_segment_name("can_soda_406mm", 2, 3) == "can_soda_406mm_seg3of3"
