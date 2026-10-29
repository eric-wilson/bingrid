"""Can-storage dispenser generator spec: a sloped-shoebox gravity dispenser.

A full :class:`GeneratorSpec` (NOT a holder front-end -- the dispenser owns its
own :class:`CanDispenserConfig` + :class:`DispenserFeature` pipeline). The
dispenser is a single-lane horizontal shoe-box front-loader: cans lie on their
sides single file, a solid floor slopes down toward the front so they roll
forward under gravity, a front lip catches the lead can, a back stop closes the
far end, the long side walls carry an open cutout pattern, and the top edge
registers a unit stacked above.

The ``--type`` preset front-end follows the battery shape: ``--type`` is a
CHOICE that factory-loads a preset's diameter/length onto the namespace, after
which ``build_config`` proceeds as if raw ``--can-dia``/``--can-length`` were
given. A ``custom`` member of the CHOICE opens the raw-dims path (and gates the
two ``--can-*`` flags), so precheck/build_config never need to inspect raw argv.

The headline capability is plate-aware length segmentation along the long
(roll) axis: one file is written per segment, joined by an integrated
dovetail+snap joint ONLY when the shelf is split (a single-plate shelf is one
piece with no joint), with a separate bridge clip under ``--lock-style clip``.
"""
from __future__ import annotations

import math
from argparse import Namespace
from pathlib import Path

from ... import cans
from ...config import (
    FIT_PRESETS,
    CanDispenserConfig,
    CanJointConfig,
    ConnectorConfig,
    PlateConfig,
    parse_length_mm,
)
from ...exporter import ModelExporter
from ...geometry import CanDispenser, SegmentSpec
from ..registry import REGISTRY
from ..schema import BoolStyle, GeneratorSpec, OptionSpec, OptionType

OPTIONS = (
    OptionSpec(
        "type", "--type", OptionType.CHOICE,
        cans.type_help(),
        default="soda", choices=(*cans.preset_names(), "custom"),
    ),
    OptionSpec(
        "can_dia", "--can-dia", OptionType.FLOAT,
        "custom can diameter, mm (only with --type custom)", default=None,
        required=True, prompt_when=(("type", "custom"),),
    ),
    OptionSpec(
        "can_length", "--can-length", OptionType.FLOAT,
        "custom can length, mm (only with --type custom)", default=None,
        required=True, prompt_when=(("type", "custom"),),
    ),
    OptionSpec(
        "total_length", "--total-length", OptionType.STR,
        "total shelf length; mm (406.4) or inch (16in / 16\"). Exactly one of "
        "this / --count",
        default=None,
    ),
    OptionSpec(
        "count", "--count", OptionType.INT,
        "capacity target in cans instead of --total-length", default=None,
    ),
    OptionSpec(
        "plate", "--plate", OptionType.STR,
        "printer bed WxD in mm (default Bambu Lab P1S)", default="256x256",
    ),
    OptionSpec(
        "plate_margin", "--plate-margin", OptionType.FLOAT,
        "keep-out margin per side, mm (default: 10)", default=10.0,
    ),
    OptionSpec(
        "wall", "--wall", OptionType.FLOAT,
        "shell / floor wall thickness, mm (default: 2.0)", default=2.0,
    ),
    OptionSpec(
        "slope_deg", "--slope-deg", OptionType.FLOAT,
        "floor slope toward the front, degrees (cans roll forward); "
        "0 < slope < 30 (default: 2.0)",
        default=2.0,
    ),
    OptionSpec(
        "fit", "--fit", OptionType.CHOICE,
        "clearance preset: snug 0.25 / normal 0.40 / loose 0.60 mm (lane + "
        "joint)",
        default="normal", choices=("snug", "normal", "loose"),
    ),
    OptionSpec(
        "side_pattern", "--side-pattern", OptionType.CHOICE,
        "side-wall cutout pattern: honeycomb hex (default), vertical slots, "
        "or solid full walls",
        default="hex", choices=("hex", "slots", "solid"),
    ),
    OptionSpec(
        "lock_style", "--lock-style", OptionType.CHOICE,
        "segment joint (only when split): integrated dovetail (default) or "
        "separate clip",
        default="dovetail", choices=("dovetail", "clip"),
    ),
    OptionSpec(
        "stack", "--no-stack", OptionType.BOOL,
        "disable the vertical stacking interface", default=True,
        bool_style=BoolStyle.NEGATIVE_OFF,
        prompt_label="Vertical stacking interface",
        prompt_help="seat one dispenser on another (on by default)",
    ),
    OptionSpec(
        "gridfinity_base", "--gridfinity-base", OptionType.BOOL,
        "add a Gridfinity foot base under the front segment (default: plain "
        "flat bottom)",
        default=False, bool_style=BoolStyle.POSITIVE_ON,
        prompt_label="Gridfinity foot base",
        prompt_help="add a Gridfinity foot base under the front segment "
        "(default: plain flat bottom)",
    ),
    OptionSpec(
        "output_dir", "--output-dir", OptionType.PATH,
        "directory for STL/STEP output (default: .output)",
        default=Path(".output"),
    ),
    OptionSpec(
        "name", "--name", OptionType.STR,
        "base file name (default: derived from config)", default=None,
    ),
)


def _plate_config(args: Namespace) -> PlateConfig:
    """Split the ``WxD`` plate string into a :class:`PlateConfig`.

    Raises ``ValueError`` on a malformed string; the caller (build_config) lets
    the dispatcher map it to exit 2, and ``precheck`` surfaces the friendly
    message first non-interactively.
    """
    width, depth = _parse_plate(args.plate)
    return PlateConfig(width=width, depth=depth, margin=args.plate_margin)


def _parse_plate(text: str) -> "tuple[float, float]":
    """Parse ``"WxD"`` -> (width, depth); raise ValueError if malformed."""
    parts = str(text).lower().split("x")
    if len(parts) != 2:
        raise ValueError("--plate must be WxD in mm, e.g. 256x256")
    try:
        width = float(parts[0])
        depth = float(parts[1])
    except ValueError:
        raise ValueError("--plate must be WxD in mm, e.g. 256x256")
    if width <= 0 or depth <= 0:
        raise ValueError("--plate must be WxD in mm, e.g. 256x256")
    return width, depth


def build_config(args: Namespace) -> CanDispenserConfig:
    # 1. Resolve the can dims off args.type (always populated; default soda).
    if args.type == "custom":
        can_dia = args.can_dia
        can_length = args.can_length
    else:
        preset = cans.PRESETS[args.type]
        args.can_dia = preset.diameter
        args.can_length = preset.length
        can_dia = preset.diameter
        can_length = preset.length

    # 2. Resolve the driver (exactly one of --total-length / --count).
    if args.total_length is not None:
        total_length_mm = parse_length_mm(args.total_length)
        count = None
    else:
        total_length_mm = None
        count = args.count

    # 3. Resolve the plate.
    plate = _plate_config(args)

    # 4. Resolve the joint: the dovetail slide fit mirrors --fit.
    joint = CanJointConfig(
        style=args.lock_style,
        connector=ConnectorConfig(
            enabled=True, width=14.0, depth=5.0, flare=2.0,
            clearance=FIT_PRESETS[args.fit],
        ),
    )

    # 5. Construct the frozen config (invariant failures -> ValueError -> exit 2).
    return CanDispenserConfig(
        can_dia=can_dia,
        can_length=can_length,
        wall=args.wall,
        fit=args.fit,
        slope_deg=args.slope_deg,
        side_pattern=args.side_pattern,
        total_length_mm=total_length_mm,
        count=count,
        plate=plate,
        joint=joint,
        stack=args.stack,
        gridfinity_base=args.gridfinity_base,
    )


def precheck(args: Namespace) -> "str | None":
    # 1. Custom can needs both raw dims (the only reachable can-dims guard).
    if args.type == "custom" and not (
        args.can_dia is not None and args.can_length is not None
    ):
        return "custom can needs both --can-dia and --can-length"

    # 2. Driver: exactly one of --total-length vs --count.
    if args.total_length is not None and args.count is not None:
        return "give either --total-length or --count, not both"
    if args.total_length is None and args.count is None:
        return "one of --total-length or --count is required"

    # 3. Length string parses (only when --total-length given).
    if args.total_length is not None:
        try:
            parse_length_mm(args.total_length)
        except ValueError as exc:
            return str(exc)

    # 4. Plate string parses.
    try:
        _parse_plate(args.plate)
    except ValueError as exc:
        return str(exc)

    return None


def make_segments(config: CanDispenserConfig) -> "list[SegmentSpec]":
    """Pure helper: the ordered per-segment :class:`SegmentSpec` list (X-frame).

    ``len == config.segment_count``. Segments run front (``x = 0``, low) to back
    (high). Interior seams mate a male rail on the ``+X``/back face of one
    segment into a female socket on the ``-X``/front face of the next:

        * ``is_front`` is the FRONT segment (index 0) -- carries the front lip;
        * ``is_back`` is the BACK segment (highest index) -- carries the back
          stop;
        * ``male_pos`` is set on every segment that has another segment BEHIND
          it (index < count-1), on its ``+X`` face;
        * ``female_neg`` is set on every segment that has another segment in
          FRONT of it (index > 0), on its ``-X`` face;
        * ``floor_base_z`` is the continuous-ramp offset
          ``index * seg_length * tan(radians(slope_deg))`` so the assembled
          floor is one unbroken ramp (design Finding 2).

    A single segment carries both the front lip and the back stop and NO joint
    faces (``male_pos`` and ``female_neg`` both False -> no dovetail).
    """
    n = config.segment_count
    seg_len = config.seg_length
    rise = seg_len * math.tan(math.radians(config.slope_deg))
    segments = []
    for i in range(n):
        segments.append(
            SegmentSpec(
                index=i,
                count=n,
                length=seg_len,
                is_front=(i == 0),
                is_back=(i == n - 1),
                male_pos=(i < n - 1),
                female_neg=(i > 0),
                floor_base_z=i * rise,
            )
        )
    return segments


def build_and_export(
    config: CanDispenserConfig, args: Namespace, exporter: ModelExporter
) -> "list[Path]":
    paths: "list[Path]" = []
    segments = make_segments(config)
    base = args.name or exporter.can_default_name(config)
    builder = CanDispenser(config)
    for seg in segments:
        model = builder.build_segment(seg)
        seg_name = exporter.can_segment_name(base, seg.index, seg.count)
        paths += exporter.export(model, config, name=seg_name)
    # The separate bridge clip only exists to re-join a SPLIT shelf; a
    # single-piece shelf has no interior seam, so it emits no clip
    # (design-review Finding 3).
    if config.joint.style == "clip" and config.segment_count > 1:
        clip = builder.build_clip()
        paths += exporter.export(clip, config, name=f"{base}_clip")
    return paths


def _recover_type(config: CanDispenserConfig) -> "str | None":
    """Recover the preset name by matching the config dims against the table.

    The dispatcher calls ``summary(config, paths)`` without the namespace, so
    the chosen type is recovered by matching ``can_dia``/``can_length`` against
    ``cans.PRESETS`` (the way ``battery.summary`` matches its footprint).
    Returns the matching name or ``None`` for a custom can.
    """
    for name, preset in cans.PRESETS.items():
        if (config.can_dia == preset.diameter
                and config.can_length == preset.length):
            return name
    return None


def summary(config: CanDispenserConfig, paths: "list[Path]") -> str:
    type_name = _recover_type(config)
    head = type_name if type_name else "custom"
    n = config.segment_count
    split = n > 1

    # Segments of a split shelf share a footprint but sit at different floor
    # elevations (continuous ramp -- design Finding 2), so they are "identical
    # footprint, slope-offset floor", never interchangeable. A single piece
    # drops the label (floor_base_z == 0, nothing to offset).
    seg_line = (
        f"  total length {config.total_length:.1f} mm, {n} segments "
        f"@ {config.seg_length:.1f} mm each"
    )
    if split:
        seg_line += " (identical footprint, slope-offset floor)"

    # Three distinct joint states (design-review Finding 6): a single piece has
    # no seam, a split shelf joins with the integrated dovetail or a separate
    # bridge clip.
    if not split:
        joint_desc = "none (single piece)"
    elif config.joint.style == "dovetail":
        joint_desc = "dovetail (snap-detent)"
    else:
        joint_desc = "clip (separate bridge)"

    lines = [
        f"Built can dispenser: {head} "
        f"(dia {config.can_dia:g} x len {config.can_length:g} mm)",
        seg_line,
        f"  capacity {config.capacity} cans overall "
        f"(~{config.cans_in_segment(0)} per segment, nominal split)",
        f"  slope {config.slope_deg:g} deg, side pattern {config.side_pattern}, "
        f"joint: {joint_desc}, "
        f"stack: {'on' if config.stack else 'off'}, "
        f"gridfinity base: {'on' if config.gridfinity_base else 'off'}",
    ]
    lines += [f"  wrote {path}" for path in paths]
    return "\n".join(lines)


SPEC = GeneratorSpec(
    name="can",
    help="Generate a parametric can-storage gravity dispenser.",
    options=OPTIONS,
    build_config=build_config,
    build_and_export=build_and_export,
    summary=summary,
    precheck=precheck,
)

REGISTRY.register(SPEC)
