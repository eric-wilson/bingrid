"""``--slim`` preset tests for the holder AND battery generators.

The explicit-vs-default detection lives in ``app`` (the real parser bakes
concrete defaults and cannot tell "typed the default" from "unset"), so these
tests exercise the whole resolution path: parse argv with the real top parser,
compute the explicit-dest set with ``app._explicit_dests`` from the SAME argv,
apply ``holder.apply_slim_preset`` on the namespace, then build the config --
exactly what ``app._run_tail`` does for a Mode 1/4 run. Asserting on the
resolved :class:`HolderConfig` confirms the four slim values land (and that
explicit flags win) on both generators.
"""
import pytest


def _resolve(app_mod, item, argv):
    """Parse ``item`` + argv, apply the slim preset, and build the config.

    Mirrors the Mode 1/4 dispatch tail: the explicit-dest set is derived from
    the real argv (``[item, *argv]``) so an explicitly-typed flag -- even one
    equal to its default -- is honored over the slim value.
    """
    import bingrid.cli.generators  # noqa: F401  ensure registration
    from bingrid.cli.generators import holder
    from bingrid.cli.registry import REGISTRY

    full = [item, *argv]
    parser = app_mod._build_top_parser()
    ns = parser.parse_args(full)
    holder.apply_slim_preset(ns, app_mod._explicit_dests(full))
    return REGISTRY.get(item).build_config(ns)


def _opt(spec, dest):
    return next(o for o in spec.options if o.dest == dest)


# --- (a) --slim alone sets the four slim values ----------------------------

def test_slim_alone_lowers_walls_and_drops_lip_holder(app_mod):
    cfg = _resolve(
        app_mod, "holder",
        ["--pocket-shape", "round", "--item-dia", "14.5", "--slim"],
    )
    assert cfg.bin.wall == pytest.approx(0.8)
    assert cfg.bin.floor == pytest.approx(0.8)
    assert cfg.pocket_wall == pytest.approx(0.8)
    assert cfg.bin.stacking_lip is False


def test_slim_leaves_other_defaults_untouched(app_mod):
    """--slim must NOT touch pocket shape, corner radius, proud, or units."""
    base = _resolve(
        app_mod, "holder",
        ["--pocket-shape", "rect", "--item-w", "14.5", "--item-d", "14.5"],
    )
    slim = _resolve(
        app_mod, "holder",
        ["--pocket-shape", "rect", "--item-w", "14.5", "--item-d", "14.5",
         "--slim"],
    )
    assert slim.pocket_shape == base.pocket_shape == "rect"
    assert slim.pocket_corner_radius == base.pocket_corner_radius
    assert slim.proud == base.proud
    assert slim.bin.height_units == base.bin.height_units
    assert slim.bin.corner_radius == base.bin.corner_radius


def test_slim_composes_with_round_and_square_pockets(app_mod):
    round_ = _resolve(
        app_mod, "holder",
        ["--pocket-shape", "round", "--item-dia", "14.5", "--slim"],
    )
    rect = _resolve(
        app_mod, "holder",
        ["--pocket-shape", "rect", "--item-w", "14.5", "--item-d", "14.5",
         "--slim"],
    )
    for cfg in (round_, rect):
        assert cfg.bin.wall == pytest.approx(0.8)
        assert cfg.bin.floor == pytest.approx(0.8)
        assert cfg.pocket_wall == pytest.approx(0.8)
        assert cfg.bin.stacking_lip is False
    assert round_.pocket_shape == "round"
    assert rect.pocket_shape == "rect"


# --- (b) explicit flags win ------------------------------------------------

def test_explicit_wall_overrides_slim(app_mod):
    cfg = _resolve(
        app_mod, "holder",
        ["--pocket-shape", "round", "--item-dia", "14.5", "--slim",
         "--wall", "1.2"],
    )
    assert cfg.bin.wall == pytest.approx(1.2)
    # the un-overridden slim values still apply
    assert cfg.bin.floor == pytest.approx(0.8)
    assert cfg.pocket_wall == pytest.approx(0.8)
    assert cfg.bin.stacking_lip is False


def test_explicit_floor_and_pocket_wall_override_slim(app_mod):
    cfg = _resolve(
        app_mod, "holder",
        ["--pocket-shape", "round", "--item-dia", "14.5", "--slim",
         "--floor", "1.0", "--pocket-wall", "1.2"],
    )
    assert cfg.bin.floor == pytest.approx(1.0)
    assert cfg.pocket_wall == pytest.approx(1.2)
    assert cfg.bin.wall == pytest.approx(0.8)


def test_explicit_stacking_lip_keeps_lip_on(app_mod):
    cfg = _resolve(
        app_mod, "holder",
        ["--pocket-shape", "round", "--item-dia", "14.5", "--slim",
         "--stacking-lip"],
    )
    assert cfg.bin.stacking_lip is True
    # thickness values still slimmed
    assert cfg.bin.wall == pytest.approx(0.8)


def test_explicit_no_stacking_lip_leaves_lip_off(app_mod):
    cfg = _resolve(
        app_mod, "holder",
        ["--pocket-shape", "round", "--item-dia", "14.5", "--slim",
         "--no-stacking-lip"],
    )
    assert cfg.bin.stacking_lip is False


# --- (c) slim is a registered option on BOTH generators --------------------

def test_slim_registered_on_holder():
    import bingrid.cli.generators.holder as holder
    from bingrid.cli.schema import BoolStyle

    opt = _opt(holder.SPEC, "slim")
    assert opt.flag == "--slim"
    assert opt.default is False
    assert opt.bool_style is BoolStyle.POSITIVE_ON


def test_slim_inherited_on_battery():
    import bingrid.cli.generators.battery as battery
    from bingrid.cli.schema import BoolStyle

    opt = _opt(battery.SPEC, "slim")
    assert opt.flag == "--slim"
    assert opt.default is False
    assert opt.bool_style is BoolStyle.POSITIVE_ON


# --- (d) battery inherits the preset ---------------------------------------

def test_battery_slim_applies_four_values(app_mod):
    cfg = _resolve(app_mod, "battery", ["--type", "AA", "--slim"])
    assert cfg.bin.wall == pytest.approx(0.8)
    assert cfg.bin.floor == pytest.approx(0.8)
    assert cfg.pocket_wall == pytest.approx(0.8)
    assert cfg.bin.stacking_lip is False


def test_battery_slim_explicit_override_wins(app_mod):
    cfg = _resolve(
        app_mod, "battery",
        ["--type", "AA", "--slim", "--wall", "1.2", "--stacking-lip"],
    )
    assert cfg.bin.wall == pytest.approx(1.2)
    assert cfg.bin.stacking_lip is True
    assert cfg.bin.floor == pytest.approx(0.8)
    assert cfg.pocket_wall == pytest.approx(0.8)
