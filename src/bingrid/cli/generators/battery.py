"""Battery generator spec: a holder preloaded with a known battery type.

A thin, user-friendly front door over the ``holder`` generator. The user picks
a known battery type (``--type AA`` / ``9V`` / ``CR2032`` / ...) and the
generator factory-loads that preset's shape + measured item footprint + height
onto the namespace, then delegates to holder's resolution, export, and summary
helpers (DRY -- the battery generator carries no pocket math of its own).

The option list is holder's, with the four raw item-dimension flags
(``--item-w``/``--item-d``/``--item-dia``/``--item-height``) removed and a
single ``--type`` CHOICE inserted near the front; the preset supplies all four
removed values. Coin cells (CR20xx) are only a couple of mm tall, so a coin-cell
proud clamp shrinks ``--proud`` to leave a minimum pocket depth, letting every
seeded type -- including the thin coins -- build with no extra flags.
"""
from __future__ import annotations

from argparse import Namespace
from pathlib import Path

from ... import batteries
from ...config import HolderConfig
from ...exporter import ModelExporter
from ..registry import REGISTRY
from ..schema import ConstantDoc, GeneratorSpec, OptionSpec, OptionType
from ..settings import rnd
from . import holder

# Minimum pocket depth (mm) a coin cell keeps after the proud clamp, so even a
# 1.6 mm CR2016 leaves a real cavity to drop into.
MIN_POCKET_DEPTH = 2.5

# Default share of a cell's vertical extent sunk into its pocket. A cell sunk
# almost its full length (the holder's flat 6 mm proud) is hard to pinch out
# with fingertips, so by default only 2/3 of the cell sits in the pocket and the
# remaining 1/3 stands proud of the rim to grab. Applies only when --proud is
# left unset (auto); an explicit --proud or --pocket-depth always wins.
POCKET_DEPTH_FRACTION = 2.0 / 3.0

# The item-dimension flags the preset replaces: dropped from the battery option
# list so the battery CLI never exposes a raw --item-* flag. ``orientation`` and
# ``item_thickness`` are preset-driven too (a known cell knows whether it stands
# upright and how thick it is), so they are dropped as well -- build_config sets
# both onto the namespace from the chosen preset.
_REMOVED_DESTS = frozenset(
    {"item_w", "item_d", "item_dia", "item_height",
     "orientation", "item_thickness"}
)

_TYPE_OPTION = OptionSpec(
    "type", "--type", OptionType.CHOICE,
    batteries.type_help(),
    default="AA", choices=batteries.preset_names(),
)


# Battery's --proud: same dest/flag as holder's, but defaulting to None (auto)
# so build_config can size it from the cell (see POCKET_DEPTH_FRACTION). A None
# default is the only way to tell "left unset" from "typed 6.0" at build time.
_PROUD_OPTION = OptionSpec(
    "proud", "--proud", OptionType.FLOAT,
    "mm the cell stands above the wall (default: auto -- 1/3 of the cell's "
    "length, so the pocket holds 2/3 and the top is easy to grab)",
    default=None,
)


# Battery's --pocket-shape: same dest/flag as holder's, plus an 'auto' default
# that keeps the preset's own shape (round cylinders, rect 9V). round/rect
# override it; build_config converts the preset footprint to fit.
_POCKET_SHAPE_OPTION = OptionSpec(
    "pocket_shape", "--pocket-shape", OptionType.CHOICE,
    "pocket shape: auto (the battery type's own shape), round, or rect "
    "(square pockets share flat ribs -- less plastic on a packed grid) "
    "(default: auto)",
    default="auto", choices=("auto", "round", "rect"),
)

_SWAPPED = {"proud": _PROUD_OPTION, "pocket_shape": _POCKET_SHAPE_OPTION}


def _build_options() -> "tuple[OptionSpec, ...]":
    """Holder's options minus the raw item flags, plus a leading ``--type``.

    The ``--type`` CHOICE is inserted just after holder's ``--x``/``--y`` so it
    reads near the front of the menu; every other holder option is kept verbatim
    except two swapped IN PLACE: ``--proud`` (:data:`_PROUD_OPTION`, so a
    battery tray defaults to a grabbable 2/3-depth pocket) and
    ``--pocket-shape`` (:data:`_POCKET_SHAPE_OPTION`, adding ``auto`` = the
    preset's shape).
    """
    kept = [
        _SWAPPED.get(o.dest, o)
        for o in holder.OPTIONS if o.dest not in _REMOVED_DESTS
    ]
    # Insert --type right after the leading --x/--y pair (index 2 in holder's
    # order); fall back to the front if that shape ever changes.
    insert_at = 0
    for i, opt in enumerate(kept):
        if opt.dest in ("x", "y"):
            insert_at = i + 1
    kept.insert(insert_at, _TYPE_OPTION)
    return tuple(kept)


OPTIONS = _build_options()


def build_config(args: Namespace) -> HolderConfig:
    preset = batteries.PRESETS[args.type]

    # Factory-load the preset onto the namespace so holder's resolution path
    # sees it exactly as if the user had typed the raw item flags. 'auto' keeps
    # the preset's shape; round/rect convert its footprint (see footprint()).
    shape = preset.shape if args.pocket_shape == "auto" else args.pocket_shape
    args.pocket_shape = shape
    args.item_w, args.item_d, args.item_dia = preset.footprint(shape)
    args.item_height = preset.height

    # Orientation: upright coin cells stand on edge in a thin slot. The slot's
    # thin axis is the cell's thickness (its ``height``), and the standing
    # dimension is ``item_dia`` (kept above). A flat cell carries no thickness.
    args.orientation = preset.orientation
    args.item_thickness = preset.height if preset.orientation == "upright" else None

    # Auto proud (--proud left unset): sink POCKET_DEPTH_FRACTION of the cell's
    # VERTICAL extent and let the rest stand proud. A flat cell stands on its
    # length (``height``); an upright coin stands on its diameter (``item_dia``),
    # the same standing dimension holder's units auto-fit and pocket depth use.
    if args.proud is None:
        if preset.orientation == "upright":
            vertical = args.item_dia if shape == "round" else args.item_d
        else:
            vertical = preset.height
        args.proud = vertical * (1.0 - POCKET_DEPTH_FRACTION)

    # Coin-cell proud clamp (FLAT ONLY): a thin FLAT cell (e.g. CR2016 at 1.6 mm
    # lying down) would otherwise resolve a non-positive pocket depth under the
    # 6 mm default proud. Clamp proud so at least MIN_POCKET_DEPTH of depth
    # remains, never raising it. An UPRIGHT coin cell stands its full diameter
    # (~20 mm) tall, so it keeps the full default proud -- the clamp must not
    # shrink it.
    if preset.orientation == "flat":
        args.proud = min(args.proud, max(preset.height - MIN_POCKET_DEPTH, 0.0))

    # Delegate to holder's resolution path verbatim (DRY).
    units_hint = holder._resolve_units(args, 1, 1)
    grid_x, grid_y = holder._resolve_bin_size(args, units_hint)
    units = holder._resolve_units(args, grid_x, grid_y)
    bin_cfg = holder._make_bin(args, grid_x, grid_y, units)
    return holder._make_holder(bin_cfg, args)


def precheck(args: Namespace) -> "str | None":
    # No item-shape guard: the preset is always well-formed. Only the shared
    # lip/paint guards apply.
    return holder.lip_paint_guards(args)


def build_and_export(
    config: HolderConfig, args: Namespace, exporter: ModelExporter
) -> "list[Path]":
    return holder.build_and_export_named(
        config, args, exporter, base_name(config, args, exporter)
    )


def base_name(config: HolderConfig, args: Namespace, exporter: ModelExporter) -> str:
    """The run's base output name (model files and ``.settings.json``)."""
    return args.name or exporter.battery_default_name(config, args.type)


def resolved(config: HolderConfig, args: Namespace) -> dict:
    """The preset-loaded item dims, then holder's resolved block (which has
    the auto ``proud`` and the effective ``pocket_shape``)."""
    out = {
        "type": args.type,
        "item_w": rnd(config.item_w),
        "item_d": rnd(config.item_d),
        "item_dia": rnd(config.item_dia),
        "item_height": rnd(config.item_height),
        "orientation": config.orientation,
        "item_thickness": rnd(config.item_thickness),
    }
    out.update(holder.resolved(config, args))
    return out


CONSTANTS = holder.CONSTANTS + (
    ConstantDoc(
        "MIN_POCKET_DEPTH", MIN_POCKET_DEPTH, "mm",
        "pocket depth a flat coin cell keeps after the proud clamp",
    ),
    ConstantDoc(
        "POCKET_DEPTH_FRACTION", POCKET_DEPTH_FRACTION, "fraction",
        "share of the cell's vertical extent sunk into the pocket when "
        "--proud is auto (the rest stands proud to grab)",
    ),
)


def _recover_type(config: HolderConfig) -> "str | None":
    """Recover the battery type name from a resolved holder config.

    The dispatcher calls ``summary(config, paths)`` without the namespace, and
    :class:`HolderConfig` has no type field, so the chosen type is recovered by
    matching the config's pocket shape + item footprint against the preset
    table (converted to the config's pocket shape, so a --pocket-shape override
    still matches) plus the item height (which separates the same-diameter coin
    cells). Returns the matching name or ``None`` if nothing matches.
    """
    got = (config.item_w, config.item_d, config.item_dia)
    for name, preset in batteries.PRESETS.items():
        if (preset.footprint(config.pocket_shape) == got
                and config.item_height == preset.height):
            return name
    return None


def summary(config: HolderConfig, paths: "list[Path]") -> str:
    type_name = _recover_type(config)
    head = f"Battery type: {type_name}" if type_name else "Battery type: custom"
    return head + "\n" + holder.summary(config, paths)


SPEC = GeneratorSpec(
    name="battery",
    help="Generate a Gridfinity holder preloaded with a known battery type.",
    options=OPTIONS,
    build_config=build_config,
    build_and_export=build_and_export,
    summary=summary,
    precheck=precheck,
    base_name=base_name,
    resolved=resolved,
    constants=CONSTANTS,
)

REGISTRY.register(SPEC)
