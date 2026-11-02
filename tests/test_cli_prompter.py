"""Interactive prompter tests driven by scripted/mocked answers."""
import pytest

import bingrid.cli.prompter as prompter
from bingrid.config import BinConfig, GridConfig


def _script(monkeypatch, text_answers):
    """Make the prompter read scripted answers for scalar options.

    ``text_answers`` maps the option dest -> raw string the user "typed"
    ('' means accept the default). CHOICE and BOOL accept the default.
    """
    texts = dict(text_answers)

    def fake_text(label, default_display):
        # label is the prettified flag; map back is awkward, so pop in order.
        raise AssertionError("use dest-keyed scripting via _walk instead")

    return texts


def _walk(monkeypatch, spec, text_answers, choice_answers=None, bool_answers=None):
    choice_answers = choice_answers or {}
    bool_answers = bool_answers or {}

    # Drive by intercepting at the per-option level: patch the wrappers to read
    # from dicts keyed by the label each wrapper actually receives. Scalars and
    # choices get the prettified FLAG; booleans get the positive dest-based
    # label (so --no-magnets prompts "Magnet pockets", not "no magnets").
    pretty = {o.dest: prompter._pretty_name(o.flag) for o in spec.options}
    bool_label = {o.dest: prompter._bool_label(o) for o in spec.options}
    by_label_text = {pretty[d]: v for d, v in text_answers.items()}
    by_label_choice = {pretty[d]: v for d, v in choice_answers.items()}
    by_label_bool = {bool_label[d]: v for d, v in bool_answers.items()}

    monkeypatch.setattr(
        prompter, "_ask_text",
        lambda label, default_display: by_label_text.get(label, ""),
    )
    monkeypatch.setattr(
        prompter, "_ask_choice",
        lambda label, choices, default: by_label_choice.get(label, default),
    )
    monkeypatch.setattr(
        prompter, "_ask_bool",
        lambda label, default: by_label_bool.get(label, default),
    )
    return prompter.walk_options(spec)


def test_walk_bin_all_defaults_builds_default_config(monkeypatch):
    import bingrid.cli.generators.bin as bin_

    ns = _walk(monkeypatch, bin_.SPEC, {})
    cfg = bin_.build_config(ns)
    assert cfg == BinConfig()


def test_walk_bin_scripted_values(monkeypatch):
    import bingrid.cli.generators.bin as bin_

    ns = _walk(
        monkeypatch, bin_.SPEC,
        text_answers={"x": "2", "y": "1", "units": "6"},
    )
    cfg = bin_.build_config(ns)
    assert (cfg.grid_x, cfg.grid_y, cfg.height_units) == (2, 1, 6)


def test_walk_bin_empty_keeps_none_defaults(monkeypatch):
    import bingrid.cli.generators.bin as bin_

    ns = _walk(monkeypatch, bin_.SPEC, text_answers={})
    assert ns.lip_wall is None
    assert ns.color_band_start is None
    assert ns.name is None


def test_walk_grid_all_defaults_builds_default_config(monkeypatch):
    import bingrid.cli.generators.grid as grid

    ns = _walk(monkeypatch, grid.SPEC, {})
    cfg = grid.build_config(ns)
    assert cfg == GridConfig()


def test_walk_grid_empty_keeps_none_height(monkeypatch):
    import bingrid.cli.generators.grid as grid

    ns = _walk(monkeypatch, grid.SPEC, text_answers={})
    assert ns.height is None
    assert ns.name is None


def test_walk_grid_choice_and_bool(monkeypatch):
    import bingrid.cli.generators.grid as grid

    ns = _walk(
        monkeypatch, grid.SPEC,
        text_answers={},
        choice_answers={"style": "taper"},
        bool_answers={"magnets": False, "connectors": True},
    )
    cfg = grid.build_config(ns)
    assert cfg.opening_style == "taper"
    assert cfg.magnet.enabled is False
    assert cfg.connector.enabled is True


def test_walk_skips_magnet_suboptions_when_magnets_off(monkeypatch):
    import bingrid.cli.generators.grid as grid

    asked = []
    pretty = {o.dest: prompter._pretty_name(o.flag) for o in grid.SPEC.options}
    label_to_dest = {v: k for k, v in pretty.items()}

    def recording_text(label, default_display):
        asked.append(label_to_dest.get(label, label))
        return ""  # accept default

    def recording_choice(label, choices, default):
        asked.append(label_to_dest.get(label, label))
        return default

    monkeypatch.setattr(prompter, "_ask_text", recording_text)
    monkeypatch.setattr(prompter, "_ask_choice", recording_choice)
    # Magnets off, connectors off -> no sub-questions for either.
    monkeypatch.setattr(prompter, "_ask_bool", lambda label, default: False)

    ns = prompter.walk_options(grid.SPEC)

    magnet_subs = [
        "magnet_diameter", "magnet_depth", "magnet_clearance",
        "magnet_glue_gap", "magnet_orientation", "magnet_shape",
        "magnet_teardrop_angle",
    ]
    connector_subs = [
        "connector_width", "connector_depth", "connector_flare",
        "connector_clearance",
    ]
    for dest in magnet_subs + connector_subs:
        assert dest not in asked, f"should not prompt {dest} when feature off"
    # Skipped options still land on their schema defaults.
    assert ns.magnet_diameter == 3.0
    assert ns.connector_width == 2.2
    # And the config still builds with the feature disabled.
    cfg = grid.build_config(ns)
    assert cfg.magnet.enabled is False
    assert cfg.connector.enabled is False


def test_walk_asks_magnet_suboptions_when_magnets_on(monkeypatch):
    import bingrid.cli.generators.grid as grid

    asked = []
    pretty = {o.dest: prompter._pretty_name(o.flag) for o in grid.SPEC.options}
    label_to_dest = {v: k for k, v in pretty.items()}

    monkeypatch.setattr(
        prompter, "_ask_text",
        lambda label, dd: (asked.append(label_to_dest.get(label, label)), "")[1],
    )
    monkeypatch.setattr(
        prompter, "_ask_choice",
        lambda label, choices, default:
            (asked.append(label_to_dest.get(label, label)), default)[1],
    )
    # Magnets on (default), connectors off.
    monkeypatch.setattr(
        prompter, "_ask_bool",
        lambda label, default: default,
    )

    prompter.walk_options(grid.SPEC)
    assert "magnet_diameter" in asked
    assert "magnet_shape" in asked
    # teardrop angle gates on magnet_shape == teardrop (the default), so asked.
    assert "magnet_teardrop_angle" in asked
    # connectors off -> connector dims skipped.
    assert "connector_width" not in asked


def test_walk_teardrop_angle_skipped_when_shape_round(monkeypatch):
    import bingrid.cli.generators.grid as grid

    asked = []
    pretty = {o.dest: prompter._pretty_name(o.flag) for o in grid.SPEC.options}
    label_to_dest = {v: k for k, v in pretty.items()}

    monkeypatch.setattr(
        prompter, "_ask_text",
        lambda label, dd: (asked.append(label_to_dest.get(label, label)), "")[1],
    )

    def choose(label, choices, default):
        dest = label_to_dest.get(label, label)
        asked.append(dest)
        return "round" if dest == "magnet_shape" else default

    monkeypatch.setattr(prompter, "_ask_choice", choose)
    monkeypatch.setattr(prompter, "_ask_bool", lambda label, default: default)

    ns = prompter.walk_options(grid.SPEC)
    # Shape is round -> teardrop angle is not meaningful, so not prompted.
    assert "magnet_shape" in asked
    assert "magnet_teardrop_angle" not in asked
    assert ns.magnet_teardrop_angle == 45.0  # schema default retained


def test_walk_bin_skips_lip_and_band_suboptions_when_off(monkeypatch):
    import bingrid.cli.generators.bin as bin_

    asked = []
    pretty = {o.dest: prompter._pretty_name(o.flag) for o in bin_.SPEC.options}
    label_bool = {o.dest: prompter._bool_label(o) for o in bin_.SPEC.options
                  if o.type.name == "BOOL"}
    text_to_dest = {v: k for k, v in pretty.items()}
    bool_to_dest = {v: k for k, v in label_bool.items()}

    monkeypatch.setattr(
        prompter, "_ask_text",
        lambda label, dd: (asked.append(text_to_dest.get(label, label)), "")[1],
    )
    monkeypatch.setattr(
        prompter, "_ask_choice",
        lambda label, choices, default:
            (asked.append(text_to_dest.get(label, label)), default)[1],
    )

    # stacking_lip OFF, three_mf_paint OFF -> lip + band sub-options skipped.
    def ask_bool(label, default):
        asked.append(bool_to_dest.get(label, label))
        return False

    monkeypatch.setattr(prompter, "_ask_bool", ask_bool)

    ns = prompter.walk_options(bin_.SPEC)
    for dest in ("lip_clearance", "lip_wall", "base_overlap", "split_lip",
                 "three_mf", "color_band", "color_band_start",
                 "color_band_height", "color_band_extruder"):
        assert dest not in asked, f"should not prompt {dest} when feature off"
    cfg = bin_.build_config(ns)
    assert cfg.stacking_lip is False


def test_walk_path_empty_keeps_default_path(monkeypatch):
    import bingrid.cli.generators.bin as bin_

    ns = _walk(monkeypatch, bin_.SPEC, text_answers={})
    # Empty input short-circuits to the schema default Path(".output"),
    # NOT Path("") / Path(".").
    from pathlib import Path

    assert ns.output_dir == Path(".output")


def test_walk_path_nonempty_converts(monkeypatch):
    import bingrid.cli.generators.bin as bin_
    from pathlib import Path

    ns = _walk(monkeypatch, bin_.SPEC, text_answers={"output_dir": "/tmp/xyz"})
    assert ns.output_dir == Path("/tmp/xyz")


def test_select_item_returns_choice(monkeypatch):
    import bingrid.cli.generators  # noqa: F401
    from bingrid.cli.registry import REGISTRY

    printed = []

    # The inline menu lists each item via the console, then reads one line.
    # "bin" is the 2nd registered item; type its number.
    bin_index = REGISTRY.names().index("bin") + 1

    class _RecordingConsole:
        def print(self, *a, **k):
            printed.extend(str(x) for x in a)

    monkeypatch.setattr(prompter, "_console", lambda: _RecordingConsole())
    monkeypatch.setattr(prompter, "_read_line", lambda *a, **k: str(bin_index))

    name = prompter.select_item(REGISTRY.specs())
    assert name == "bin"
    # Every registered item name is listed in the inline menu.
    for item in REGISTRY.names():
        assert any(item in line for line in printed)


def test_select_item_empty_accepts_first(monkeypatch):
    import bingrid.cli.generators  # noqa: F401
    from bingrid.cli.registry import REGISTRY

    monkeypatch.setattr(prompter, "_console", lambda: _NullConsole())
    monkeypatch.setattr(prompter, "_read_line", lambda *a, **k: "")

    name = prompter.select_item(REGISTRY.specs())
    assert name == REGISTRY.names()[0]


def test_ask_choice_numbered_selection(monkeypatch):
    monkeypatch.setattr(prompter, "_read_line", lambda *a, **k: "2")
    assert prompter._ask_choice("style", ("socket", "taper"), "socket") == "taper"


def test_ask_choice_empty_keeps_default(monkeypatch):
    monkeypatch.setattr(prompter, "_read_line", lambda *a, **k: "")
    assert prompter._ask_choice("style", ("socket", "taper"), "socket") == "socket"


def test_ask_choice_reprompts_on_bad_input(monkeypatch):
    answers = iter(["9", "x", "1"])
    monkeypatch.setattr(prompter, "_read_line", lambda *a, **k: next(answers))
    assert prompter._ask_choice("style", ("socket", "taper"), "taper") == "socket"


def test_bool_label_is_positive_feature_from_schema():
    import bingrid.cli.generators.grid as grid
    import bingrid.cli.generators.bin as bin_

    labels = {o.dest: prompter._bool_label(o) for o in grid.SPEC.options
              if o.type.name == "BOOL"}
    # The negative flag --no-magnets prompts the POSITIVE feature, never
    # "no magnets".
    assert labels["magnets"] == "Magnet pockets"
    assert labels["connectors"] == "Dovetail connectors"

    bin_labels = {o.dest: prompter._bool_label(o) for o in bin_.SPEC.options
                  if o.type.name == "BOOL"}
    assert bin_labels["stacking_lip"] == "Stacking lip"


def test_bool_label_falls_back_to_titlecased_dest():
    from bingrid.cli.schema import BoolStyle, OptionSpec, OptionType

    # No prompt_label set -> title-cased dest.
    opt = OptionSpec(
        "snug_fit", "--no-snug-fit", OptionType.BOOL, "disable snug fit",
        default=True, bool_style=BoolStyle.NEGATIVE_OFF,
    )
    assert prompter._bool_label(opt) == "Snug fit"


def test_bool_help_prefers_schema_prompt_help():
    import bingrid.cli.generators.grid as grid

    magnets = next(o for o in grid.SPEC.options if o.dest == "magnets")
    # grid sets an explicit positive prompt_help.
    assert prompter._bool_help(magnets) == "recess magnet pockets into the plate"


def test_bool_help_rephrases_negative_off_without_override():
    from bingrid.cli.schema import BoolStyle, OptionSpec, OptionType

    opt = OptionSpec(
        "magnets", "--no-magnets", OptionType.BOOL, "disable magnet pockets",
        default=True, bool_style=BoolStyle.NEGATIVE_OFF,
    )
    # No prompt_help -> disable-sense help flipped to include-sense.
    assert prompter._bool_help(opt) == "include magnet pockets"


def test_walk_negative_off_default_yes_declined(monkeypatch):
    import bingrid.cli.generators.grid as grid

    # "Magnet pockets" defaults yes (magnets dest default True); decline it.
    ns = _walk(
        monkeypatch, grid.SPEC,
        text_answers={},
        bool_answers={"magnets": False},
    )
    cfg = grid.build_config(ns)
    assert cfg.magnet.enabled is False


def test_ask_bool_yes_no_and_default(monkeypatch):
    monkeypatch.setattr(prompter, "_read_line", lambda *a, **k: "y")
    assert prompter._ask_bool("magnets", False) is True
    monkeypatch.setattr(prompter, "_read_line", lambda *a, **k: "n")
    assert prompter._ask_bool("magnets", True) is False
    monkeypatch.setattr(prompter, "_read_line", lambda *a, **k: "")
    assert prompter._ask_bool("magnets", True) is True


# --- required scalar enforcement (holder item dimensions) ------------------

def test_walk_required_scalar_reprompts_on_empty_then_accepts(monkeypatch):
    """A shown required scalar re-prompts on empty input, then takes a value.

    The first read of --item-w returns '' (which must NOT be accepted as the
    None default); the walkthrough re-prompts and the second read supplies the
    value. Proof: --item-w is called twice and the namespace carries the value.
    """
    import bingrid.cli.generators.holder as holder

    pretty = {o.dest: prompter._pretty_name(o.flag) for o in holder.SPEC.options}
    # Per-label answer iterators: item_w yields '' then '26.5'; item_d yields a
    # value directly; everything else accepts its default via ''.
    scripted = {
        pretty["item_w"]: iter(["", "26.5"]),
        pretty["item_d"]: iter(["17.5"]),
    }
    calls = {}

    def fake_text(label, default_display):
        calls[label] = calls.get(label, 0) + 1
        answers = scripted.get(label)
        if answers is None:
            return ""
        return next(answers)

    monkeypatch.setattr(prompter, "_ask_text", fake_text)
    monkeypatch.setattr(
        prompter, "_ask_choice",
        lambda label, choices, default: "rect"
        if label == pretty["pocket_shape"] else default,
    )
    monkeypatch.setattr(prompter, "_ask_bool", lambda label, default: default)

    ns = prompter.walk_options(holder.SPEC)
    assert ns.item_w == 26.5
    assert ns.item_d == 17.5
    # item_w was read twice: once empty (re-prompted), once with the value.
    assert calls[pretty["item_w"]] == 2


def test_walk_gated_out_required_option_not_prompted_stays_none(monkeypatch):
    """shape=round: the rect-gated required --item-w/--item-d are never asked.

    A gated-out required option must NOT trigger requiredness; the gate skips
    the prompt and the option keeps its None default. --item-dia (the round-
    gated required option) IS asked and supplies a value.
    """
    import bingrid.cli.generators.holder as holder

    asked = []
    pretty = {o.dest: prompter._pretty_name(o.flag) for o in holder.SPEC.options}
    label_to_dest = {v: k for k, v in pretty.items()}

    def recording_text(label, default_display):
        dest = label_to_dest.get(label, label)
        asked.append(dest)
        return "14.5" if dest == "item_dia" else ""

    monkeypatch.setattr(prompter, "_ask_text", recording_text)
    monkeypatch.setattr(
        prompter, "_ask_choice",
        lambda label, choices, default: "round"
        if label == pretty["pocket_shape"] else default,
    )
    monkeypatch.setattr(prompter, "_ask_bool", lambda label, default: default)

    ns = prompter.walk_options(holder.SPEC)
    assert "item_w" not in asked
    assert "item_d" not in asked
    assert ns.item_w is None and ns.item_d is None
    assert ns.item_dia == 14.5


def test_walk_shown_required_option_answered_builds_valid_config(monkeypatch):
    """shape=rect with item-w/item-d answered -> a valid HolderConfig builds."""
    import bingrid.cli.generators.holder as holder
    from bingrid.config import HolderConfig

    ns = _walk(
        monkeypatch, holder.SPEC,
        text_answers={"x": "1", "y": "1", "item_w": "26.5", "item_d": "17.5"},
        choice_answers={"pocket_shape": "rect"},
    )
    cfg = holder.build_config(ns)
    assert isinstance(cfg, HolderConfig)
    assert cfg.item_w == pytest.approx(26.5)
    assert cfg.item_d == pytest.approx(17.5)


def test_walk_holder_optional_none_defaults_still_accept_empty(monkeypatch):
    """Optional None-default holder options keep None on empty input.

    The required change must not force genuinely-optional scalars: with the two
    required rect dims supplied, un-answered optionals (units, name, lip_wall)
    stay None.
    """
    import bingrid.cli.generators.holder as holder

    ns = _walk(
        monkeypatch, holder.SPEC,
        text_answers={"item_w": "26.5", "item_d": "17.5"},
        choice_answers={"pocket_shape": "rect"},
    )
    assert ns.units is None
    assert ns.name is None
    assert ns.lip_wall is None


# --- slim preset reflected live in the walkthrough (holder / battery) -------

_LIP_SUBS = ("lip_clearance", "lip_wall", "base_overlap", "split_lip",
             "three_mf")


def _recorded_walk(monkeypatch, spec, text_answers=None, bool_answers=None,
                   choice_answers=None):
    """Walk ``spec`` with dest-keyed answers, recording every prompt shown.

    Returns ``(ns, shown)`` where ``shown`` maps each PROMPTED dest to the
    default the prompt displayed (the scalar's display string, the bool's
    default) — so tests can assert both what was asked and what Enter would
    have accepted. Un-scripted prompts accept their (effective) default.
    """
    text_answers = text_answers or {}
    bool_answers = bool_answers or {}
    choice_answers = choice_answers or {}
    text_to_dest = {prompter._pretty_name(o.flag): o.dest for o in spec.options}
    bool_to_dest = {prompter._bool_label(o): o.dest for o in spec.options
                    if o.type.name == "BOOL"}
    shown = {}

    def fake_text(label, default_display):
        dest = text_to_dest[label]
        shown[dest] = default_display
        return text_answers.get(dest, "")

    def fake_choice(label, choices, default):
        dest = text_to_dest[label]
        shown[dest] = default
        return choice_answers.get(dest, default)

    def fake_bool(label, default):
        dest = bool_to_dest[label]
        shown[dest] = default
        return bool_answers.get(dest, default)

    monkeypatch.setattr(prompter, "_console", lambda: _NullConsole())
    monkeypatch.setattr(prompter, "_ask_text", fake_text)
    monkeypatch.setattr(prompter, "_ask_choice", fake_choice)
    monkeypatch.setattr(prompter, "_ask_bool", fake_bool)
    return prompter.walk_options(spec), shown


def _holder_spec():
    import bingrid.cli.generators.holder as holder

    return holder.SPEC


def _battery_spec():
    import bingrid.cli.generators.battery as battery

    return battery.SPEC


# Holder needs its required round item dimension; battery's --type defaults AA.
_SPEC_CASES = [
    pytest.param(_holder_spec, {"item_dia": "14.5"}, id="holder"),
    pytest.param(_battery_spec, {}, id="battery"),
]


@pytest.mark.parametrize("spec_fn, base_text", _SPEC_CASES)
def test_walk_slim_yes_shows_and_accepts_slim_defaults(
    monkeypatch, spec_fn, base_text
):
    """Slim yes + Enter everywhere -> the four slim values, shown as defaults.

    After the dispatcher's normal apply_slim_preset pass (with the walk's
    forwarded explicit set) the resolved config is slim.
    """
    from bingrid.cli.generators import holder

    spec = spec_fn()
    ns, shown = _recorded_walk(
        monkeypatch, spec, text_answers=base_text,
        bool_answers={"slim": True},
        choice_answers={"pocket_shape": "round"},
    )
    # The scalar prompts DISPLAYED 0.8 (not the 1.2 / 1.0 / 1.2 schema
    # defaults) and the lip prompt defaulted to off.
    assert shown["wall"] == shown["floor"] == shown["pocket_wall"] == "0.8"
    assert shown["stacking_lip"] is False
    assert (ns.wall, ns.floor, ns.pocket_wall) == (0.8, 0.8, 0.8)
    assert ns.stacking_lip is False
    assert ns._slim_explicit_dests == set()

    holder.apply_slim_preset(ns, ns._slim_explicit_dests)
    cfg = spec.build_config(ns)
    assert cfg.bin.wall == pytest.approx(0.8)
    assert cfg.bin.floor == pytest.approx(0.8)
    assert cfg.pocket_wall == pytest.approx(0.8)
    assert cfg.bin.stacking_lip is False


@pytest.mark.parametrize("spec_fn, base_text", _SPEC_CASES)
def test_walk_slim_yes_typed_wall_wins(monkeypatch, spec_fn, base_text):
    """Slim yes but wall typed as 1.2 -> wall 1.2 survives the preset pass."""
    from bingrid.cli.generators import holder

    spec = spec_fn()
    ns, _ = _recorded_walk(
        monkeypatch, spec, text_answers={**base_text, "wall": "1.2"},
        bool_answers={"slim": True},
        choice_answers={"pocket_shape": "round"},
    )
    assert ns.wall == 1.2
    assert ns._slim_explicit_dests == {"wall"}
    assert (ns.floor, ns.pocket_wall) == (0.8, 0.8)

    # The forwarded explicit set keeps apply_slim_preset from re-slimming it.
    holder.apply_slim_preset(ns, ns._slim_explicit_dests)
    cfg = spec.build_config(ns)
    assert cfg.bin.wall == pytest.approx(1.2)
    assert cfg.bin.floor == pytest.approx(0.8)
    assert cfg.pocket_wall == pytest.approx(0.8)
    assert cfg.bin.stacking_lip is False


@pytest.mark.parametrize("spec_fn, base_text", _SPEC_CASES)
def test_walk_slim_yes_skips_lip_suboptions(monkeypatch, spec_fn, base_text):
    """Slim yes -> lip defaults off, so its gated sub-options are not asked."""
    spec = spec_fn()
    defaults = {o.dest: o.default for o in spec.options}
    ns, shown = _recorded_walk(
        monkeypatch, spec, text_answers=base_text,
        bool_answers={"slim": True},
        choice_answers={"pocket_shape": "round"},
    )
    assert "stacking_lip" in shown
    for dest in _LIP_SUBS:
        assert dest not in shown, f"should not prompt {dest} with slim on"
        assert getattr(ns, dest) == defaults[dest]


def test_walk_slim_yes_explicit_lip_on_wins_and_asks_suboptions(monkeypatch):
    """Slim yes but lip answered yes -> lip kept on and its sub-options asked."""
    from bingrid.cli.generators import holder

    spec = _holder_spec()
    ns, shown = _recorded_walk(
        monkeypatch, spec, text_answers={"item_dia": "14.5"},
        bool_answers={"slim": True, "stacking_lip": True},
        choice_answers={"pocket_shape": "round"},
    )
    assert ns.stacking_lip is True
    assert ns._slim_explicit_dests == {"stacking_lip"}
    for dest in _LIP_SUBS:
        assert dest in shown, f"should prompt {dest} with the lip on"
    holder.apply_slim_preset(ns, ns._slim_explicit_dests)
    assert spec.build_config(ns).bin.stacking_lip is True


@pytest.mark.parametrize("spec_fn, base_text", _SPEC_CASES)
def test_walk_slim_no_keeps_schema_defaults(monkeypatch, spec_fn, base_text):
    """Slim no -> today's defaults, and the lip sub-options are still asked."""
    spec = spec_fn()
    ns, shown = _recorded_walk(
        monkeypatch, spec, text_answers=base_text,
        bool_answers={"slim": False},
        choice_answers={"pocket_shape": "round"},
    )
    assert (shown["wall"], shown["floor"], shown["pocket_wall"]) == (
        "1.2", "1.0", "1.2"
    )
    assert (ns.wall, ns.floor, ns.pocket_wall) == (1.2, 1.0, 1.2)
    assert ns.stacking_lip is True
    assert ns.slim is False
    assert ns._slim_explicit_dests == set()
    for dest in _LIP_SUBS:
        assert dest in shown, f"should prompt {dest} with slim off"


def test_walk_slim_prompted_once_before_affected_dests(monkeypatch):
    """The lookahead asks slim FIRST and exactly once."""
    spec = _holder_spec()
    order = []
    bool_to_dest = {prompter._bool_label(o): o.dest for o in spec.options
                    if o.type.name == "BOOL"}

    monkeypatch.setattr(prompter, "_console", lambda: _NullConsole())
    monkeypatch.setattr(
        prompter, "_ask_text",
        lambda label, dd: "14.5" if label == "item dia" else "",
    )
    monkeypatch.setattr(
        prompter, "_ask_choice",
        lambda label, choices, default:
            "round" if label == "pocket shape" else default,
    )

    def fake_bool(label, default):
        order.append(bool_to_dest[label])
        return default

    monkeypatch.setattr(prompter, "_ask_bool", fake_bool)
    prompter.walk_options(spec)
    assert order[0] == "slim"
    assert order.count("slim") == 1


def test_interactive_main_forwards_walk_explicit_dests(monkeypatch, app_mod):
    """Mode 3 interactive: _run_tail gets the walk's recorded explicit set."""
    import sys

    from bingrid.cli import prompter as prompter_mod

    marker = {"wall"}

    def fake_walk(spec):
        from argparse import Namespace

        return Namespace(_slim_explicit_dests=marker)

    captured = {}

    def fake_tail(spec, ns, explicit_dests=None, write_settings=True):
        captured["explicit"] = explicit_dests
        captured["write_settings"] = write_settings
        return 0

    monkeypatch.setattr(sys.stdin, "isatty", lambda: True, raising=False)
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True, raising=False)
    monkeypatch.setattr(prompter_mod, "walk_options", fake_walk)
    monkeypatch.setattr(app_mod, "_run_tail", fake_tail)
    assert app_mod.main(["holder"]) == 0
    assert captured["explicit"] is marker
    assert captured["write_settings"] is True


class _NullConsole:
    def print(self, *a, **k):
        pass
