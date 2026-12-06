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
piece with no joint).
"""
from __future__ import annotations

import math
from argparse import Namespace
from pathlib import Path

from ... import cans
from ...config import (
    FINGER_FRONT_OVERCUT,
    FINGER_MIN_OPEN,
    FINGER_TOP,
    FIT_PRESETS,
    FRONT_OPENING_MARGIN,
    LANE_PADDING_DEFAULT,
    LANE_PADDING_MAX_FRACTION,
    LIP_FRACTION,
    LIP_MAX_FRACTION,
    LIP_MIN,
    MIN_DETENT_DEPTH,
    MIN_DETENT_DIA,
    MIN_DOVETAIL_DEPTH,
    MIN_DOVETAIL_FLARE,
    MIN_DOVETAIL_WIDTH,
    MIN_FRONT_LIP,
    MIN_PATTERN_CELL,
    MIN_PRINT_WALL,
    MIN_STACK_LIP,
    MIN_TOP_TAB,
    PATTERN_CELL,
    PATTERN_WALL,
    STACK_INSET,
    STACK_LIP_MAX,
    TEST_CAN_CHAMFER,
    TEST_CAN_CHAMFER_MAX_FRACTION,
    TOP_PAD_THICKNESS,
    CanDispenserConfig,
    CanJointConfig,
    ConnectorConfig,
    PlateConfig,
    can_print_pose,
    can_test_dims,
    finger_notch,
    parse_length_mm,
    parse_scale,
    scaled_can_config,
    side_pattern_cells,
)
from ...exporter import ModelExporter
from ...geometry import CanDispenser, SegmentSpec
from ..registry import REGISTRY
from ..schema import BoolStyle, ConstantDoc, GeneratorSpec, OptionSpec, OptionType
from ..settings import rnd
from .can_drawing import write_drawing

# Full-size dovetail joint between split segments (its slide clearance tracks
# --fit). Scaled with --scale, clamped at the MIN_DOVETAIL_* minimums.
JOINT_WIDTH = 14.0
JOINT_DEPTH = 5.0
JOINT_FLARE = 2.0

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
        "0 < slope < 30 (default: 3.0)",
        default=3.0,
    ),
    OptionSpec(
        "fit", "--fit", OptionType.CHOICE,
        "clearance preset: snug 0.25 / normal 0.40 / loose 0.60 mm (lane + "
        "joint)",
        default="normal", choices=("snug", "normal", "loose"),
    ),
    OptionSpec(
        "lane_padding", "--lane-padding", OptionType.FLOAT,
        "extra lane room for dented/bulged cans, mm per side at full size "
        "(both sides of the width, once above the can; scales truly with "
        "--scale, unlike the fit clearance); >= 0 and <= 0.25 x the can "
        f"diameter (default: {LANE_PADDING_DEFAULT:g})",
        default=LANE_PADDING_DEFAULT,
    ),
    OptionSpec(
        "side_pattern", "--side-pattern", OptionType.CHOICE,
        "side-wall cutout pattern: honeycomb hex (default), vertical slots, "
        "or solid full walls",
        default="hex", choices=("hex", "slots", "solid"),
    ),
    OptionSpec(
        "lip_height", "--lip-height", OptionType.FLOAT,
        "front lip height, mm at full size (scales with --scale); must be "
        "below the can radius; the shelf grows if the can could not lift "
        "out over it (default: auto, 0.20 x the can diameter, min 6 mm)",
        default=None,
    ),
    OptionSpec(
        "scale", "--scale", OptionType.STR,
        "working-miniature scale, 0 < S <= 1 (e.g. 0.25 or 1/4); layout stays "
        "full-size (default: 1)",
        default="1",
    ),
    OptionSpec(
        "stack", "--no-stack", OptionType.BOOL,
        "disable the vertical stacking interface", default=True,
        bool_style=BoolStyle.NEGATIVE_OFF,
        prompt_label="Vertical stacking interface",
        prompt_help="seat one dispenser on another (on by default)",
    ),
    OptionSpec(
        "finger_cutout", "--no-finger-cutout", OptionType.BOOL,
        "disable the open-front finger notches in both side walls at the "
        "lead can",
        default=True, bool_style=BoolStyle.NEGATIVE_OFF,
        prompt_label="Finger cutouts",
        prompt_help="open-front finger notches in both side walls at the lead "
        "can (on by default)",
    ),
    OptionSpec(
        "finger_depth", "--finger-depth", OptionType.FLOAT,
        "finger notch depth: apex tip distance from the front edge, mm at "
        "full size (scales with --scale; default: auto, at the lead can's "
        "centre)",
        default=None, prompt_when=(("finger_cutout", True),),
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
        "print_orientation", "--print-orientation", OptionType.CHOICE,
        "export pose: on-end (default; front/interior pieces stand on their "
        "front end, back/single piece on its back wall) or flat (floor down)",
        default="on-end", choices=("on-end", "flat"),
    ),
    OptionSpec(
        "test_can", "--test-can", OptionType.BOOL,
        "also export a solid test can (exactly the can at --scale, prints "
        "upright) for prototype testing",
        default=False, bool_style=BoolStyle.POSITIVE_ON,
        prompt_label="Test can STL",
        prompt_help="also export a solid test can sized exactly like the "
        "(scaled) can, for prototype testing (default: off)",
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
        connector=ConnectorConfig(
            enabled=True, width=JOINT_WIDTH, depth=JOINT_DEPTH,
            flare=JOINT_FLARE, clearance=FIT_PRESETS[args.fit],
        ),
    )

    # 5. Construct the frozen FULL-SIZE config (invariant failures ->
    #    ValueError -> exit 2). It owns the layout: segment count, seams,
    #    capacity and plate checks are decided at full size on the real plate.
    full = CanDispenserConfig(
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
        finger_cutout=getattr(args, "finger_cutout", True),
        finger_depth=getattr(args, "finger_depth", None),
        print_orientation=getattr(args, "print_orientation", "on-end"),
        test_can=getattr(args, "test_can", False),
        lip_height=getattr(args, "lip_height", None),
        lane_padding=getattr(args, "lane_padding", LANE_PADDING_DEFAULT),
    )

    # 6. --scale: derive the working-miniature geometry config (identity at 1).
    return scaled_can_config(full, parse_scale(getattr(args, "scale", "1")))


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

    # 5. --scale parses; a Gridfinity foot cannot be scaled (it mates a
    #    full-size 42 mm baseplate).
    try:
        scale = parse_scale(getattr(args, "scale", "1"))
    except ValueError as exc:
        return str(exc)
    if scale < 1 and args.gridfinity_base:
        return (
            "--gridfinity-base mates a full-size 42 mm baseplate and cannot be "
            "scaled; drop it or use --scale 1"
        )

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
    base = base_name(config, args, exporter)
    builder = CanDispenser(config)
    for seg in segments:
        model = builder.build_segment(seg)
        # Built in the use frame; rotated into its print pose only here, so
        # both the STL and the STEP come out standing on the right face.
        model = exporter.can_print_orient(
            model, can_print_pose(config, seg.index)
        )
        seg_name = exporter.can_segment_name(base, seg.index, seg.count)
        paths += exporter.export(model, config, name=seg_name)
    if config.test_can:
        # Built directly in its print pose (upright); --print-orientation
        # does not apply to the test can.
        paths += exporter.export(
            builder.build_test_can(), config,
            name=exporter.can_test_can_name(base),
        )
    paths.append(write_drawing(config, exporter.output_dir, base))
    return paths


def base_name(
    config: CanDispenserConfig, args: Namespace, exporter: ModelExporter
) -> str:
    """The run's base output name, e.g. ``can_chunky_406mm_scale0.25``; the
    segments add ``_segNofM`` and the test can ``_testcan``."""
    return args.name or exporter.can_default_name(config)


def resolved(config: CanDispenserConfig, args: Namespace) -> dict:
    """Auto / derived values for the ``.settings.json`` ``resolved`` block.

    Keys that share an option's dest (``can_dia``, ``can_length``,
    ``lip_height``, ``finger_depth``, ``lane_padding``) are full-size values in
    that option's units and can be pasted into ``options``; the rest are
    derived, read-only values. ``printed`` holds what is actually printed at
    ``--scale`` (identical to full size at scale 1). At scale 1 the config is a
    plain :class:`CanDispenserConfig` (no ``layout`` / ``scale`` /
    ``adjustments``), hence the ``getattr`` reads.
    """
    layout = getattr(config, "layout", None) or config
    scale = float(getattr(config, "scale", 1.0))

    def apex(cfg) -> "float | None":
        return rnd(finger_notch(cfg).x_apex) if cfg.finger_cutout else None

    return {
        "can_dia": rnd(layout.can_dia),
        "can_length": rnd(layout.can_length),
        "total_length_mm": rnd(layout.total_length),
        "segment_count": layout.segment_count,
        "seg_length": rnd(layout.seg_length),
        "capacity": layout.capacity,
        "lip_height": rnd(layout.front_lip_z),
        "finger_depth": apex(layout),
        "lane_padding": rnd(layout.lane_padding),
        "clearance": rnd(layout.clearance),
        "lane_width": rnd(layout.lane_width),
        "lane_bore": rnd(layout.lane_bore),
        "shelf_height": rnd(layout.shelf_height),
        "overall_length": rnd(layout.overall_length),
        "overall_width": rnd(layout.overall_width),
        "overall_height": rnd(layout.overall_height),
        "printed": {
            "scale": scale,
            "can_dia": rnd(config.can_dia),
            "can_length": rnd(config.can_length),
            "seg_length": rnd(config.seg_length),
            "shelf_height": rnd(config.shelf_height),
            "overall_length": rnd(config.overall_length),
            "overall_width": rnd(config.overall_width),
            "overall_height": rnd(config.overall_height),
            "lane_width": rnd(config.lane_width),
            "lane_bore": rnd(config.lane_bore),
            "lane_padding": rnd(config.lane_padding),
            "lip_height": rnd(config.front_lip_z),
            "finger_depth": apex(config),
            "front_opening": rnd(config.front_opening_z),
            "front_opening_extra": rnd(config.front_opening_extra),
            "top_pad": rnd(config.top_pad),
            "test_can_count": config.capacity,
            "adjustments": list(getattr(config, "adjustments", ())),
        },
    }


CONSTANTS = (
    ConstantDoc(
        "FIT_PRESETS", dict(FIT_PRESETS), "mm/side",
        "per-side lane / joint clearance for each --fit preset; kept "
        "full-size at any --scale",
    ),
    ConstantDoc(
        "LIP_FRACTION", LIP_FRACTION, "x can_dia",
        "auto --lip-height: this fraction of the can diameter",
    ),
    ConstantDoc("LIP_MIN", LIP_MIN, "mm", "auto --lip-height floor"),
    ConstantDoc(
        "LIP_MAX_FRACTION", LIP_MAX_FRACTION, "x can_dia",
        "the front lip must stay below this fraction of the can diameter "
        "(the can radius)",
    ),
    ConstantDoc(
        "FRONT_OPENING_MARGIN", FRONT_OPENING_MARGIN, "mm",
        "the front opening must clear the can + clearance + padding by this "
        "much (not scaled); the shelf grows by any shortfall",
    ),
    ConstantDoc(
        "LANE_PADDING_MAX_FRACTION", LANE_PADDING_MAX_FRACTION, "x can_dia",
        "upper limit of --lane-padding",
    ),
    ConstantDoc(
        "STACK_LIP_MAX", STACK_LIP_MAX, "mm",
        "stack registration lip height cap (min of this and --wall)",
    ),
    ConstantDoc(
        "PATTERN_CELL", PATTERN_CELL, "mm",
        "side-wall cutout cell size: hex flat-to-flat (a flat side faces "
        "print-up, so each hex roof is one cell/sqrt(3) bridge) / slot width",
    ),
    ConstantDoc(
        "PATTERN_WALL", PATTERN_WALL, "mm",
        "side-wall cutout border / web: every rib of the honeycomb is exactly "
        "this thick (does not track --wall)",
    ),
    ConstantDoc(
        "STACK_INSET", STACK_INSET, "mm", "per-side inset of the stack lug ring",
    ),
    ConstantDoc(
        "TOP_PAD_THICKNESS", TOP_PAD_THICKNESS, "mm",
        "pad under the roof hosting the top dovetail on split shelves",
    ),
    ConstantDoc(
        "MIN_TOP_TAB", MIN_TOP_TAB, "mm",
        "smallest top dovetail tab that still locks (--scale clamp)",
    ),
    ConstantDoc(
        "FINGER_TOP", FINGER_TOP, "x can_dia",
        "finger notch top edge above the lead can's axis",
    ),
    ConstantDoc(
        "FINGER_MIN_OPEN", FINGER_MIN_OPEN, "x can_dia",
        "smallest allowed full-height finger opening",
    ),
    ConstantDoc(
        "FINGER_FRONT_OVERCUT", FINGER_FRONT_OVERCUT, "mm",
        "the notch tool starts this far in front of the shelf so it opens the "
        "front edge",
    ),
    ConstantDoc(
        "MIN_PRINT_WALL", MIN_PRINT_WALL, "mm",
        "--scale printable minimum: wall thickness",
    ),
    ConstantDoc(
        "MIN_FRONT_LIP", MIN_FRONT_LIP, "mm",
        "--scale printable minimum: front lip height",
    ),
    ConstantDoc(
        "MIN_STACK_LIP", MIN_STACK_LIP, "mm",
        "--scale printable minimum: stack lip height",
    ),
    ConstantDoc(
        "MIN_PATTERN_CELL", MIN_PATTERN_CELL, "mm",
        "--scale printable minimum: side-pattern cell (else the wall goes solid)",
    ),
    ConstantDoc(
        "MIN_DOVETAIL_WIDTH", MIN_DOVETAIL_WIDTH, "mm",
        "--scale printable minimum: dovetail width",
    ),
    ConstantDoc(
        "MIN_DOVETAIL_DEPTH", MIN_DOVETAIL_DEPTH, "mm",
        "--scale printable minimum: dovetail depth",
    ),
    ConstantDoc(
        "MIN_DOVETAIL_FLARE", MIN_DOVETAIL_FLARE, "mm",
        "--scale printable minimum: dovetail flare",
    ),
    ConstantDoc(
        "MIN_DETENT_DIA", MIN_DETENT_DIA, "mm",
        "--scale printable minimum: snap detent diameter",
    ),
    ConstantDoc(
        "MIN_DETENT_DEPTH", MIN_DETENT_DEPTH, "mm",
        "--scale printable minimum: snap detent depth",
    ),
    ConstantDoc(
        "TEST_CAN_CHAMFER", TEST_CAN_CHAMFER, "mm",
        "end-edge chamfer on the --test-can (any scale) against elephant's foot",
    ),
    ConstantDoc(
        "TEST_CAN_CHAMFER_MAX_FRACTION", TEST_CAN_CHAMFER_MAX_FRACTION,
        "x can_dia", "test-can chamfer cap",
    ),
    ConstantDoc(
        "JOINT_WIDTH", JOINT_WIDTH, "mm", "full-size segment dovetail width",
    ),
    ConstantDoc(
        "JOINT_DEPTH", JOINT_DEPTH, "mm", "full-size segment dovetail depth",
    ),
    ConstantDoc(
        "JOINT_FLARE", JOINT_FLARE, "mm", "full-size segment dovetail flare",
    ),
)


def _padding_line(config: CanDispenserConfig) -> str:
    """The lane-padding summary line: the full-size padding (and its value at
    --scale) plus the full-size fit clearance, and the resulting lane."""
    layout = getattr(config, "layout", None)
    full_pad = layout.lane_padding if layout is not None else config.lane_padding
    pad = f"  lane padding {full_pad:g} mm/side"
    if layout is not None:
        pad += f" ({config.lane_padding:.3g} at {scale_label(config.scale).removesuffix('-scale')} scale)"
    return (
        f"{pad} + fit {config.clearance:.2f} -> lane width "
        f"{config.lane_width:.2f} mm, lane bore {config.lane_bore:.2f} mm"
    )


def _envelope_line(config: CanDispenserConfig) -> str:
    """The overall assembled size (L x W x H) of the printed shelf."""
    line = (
        f"  overall size {config.overall_length:.1f} L x "
        f"{config.overall_width:.1f} W x {config.overall_height:.1f} H mm"
    )
    if config.stack_lip > 0:
        line += (
            f" (H includes the {config.stack_lip:.1f} mm stack lip; body "
            f"{config.shelf_height:.1f} mm)"
        )
    return line


def _grip_lines(config: CanDispenserConfig) -> "list[str]":
    """Summary lines for the finger cutouts, the top dovetail and the print
    orientation (shared by the full-size and the scaled summary)."""
    n = config.segment_count
    can_fit = config.can_dia + config.clearance + config.lane_padding
    line = (
        f"  front opening {config.front_opening_z:.1f} mm for a "
        f"{can_fit:.1f} mm can + clearance + padding (lip "
        f"{config.front_lip_z:.1f} mm, "
        f"needs >= {config.front_opening_required:.1f} mm to lift the can out)"
    )
    if config.front_opening_extra > 0:
        line += (
            f", shelf raised {config.front_opening_extra:.2f} mm so the can "
            "lifts out over the lip"
        )
    lines = [_padding_line(config), _envelope_line(config), line]
    if config.finger_cutout:
        notch = finger_notch(config)
        where = "front piece" if n > 1 else "front end"
        lines.append(
            f"  finger cutouts: on ({where}, both side walls, "
            f"{notch.height:.3g} x {notch.x_apex:.3g} mm notch open to the "
            "front edge)"
        )
    else:
        lines.append("  finger cutouts: off")
    if n > 1:
        line = (
            f"  top dovetail: {config.top_pad:g} mm pad under the roof at each "
            "seam (no detent)"
        )
        if config.top_pad_extra > 0:
            line += (
                f", shelf raised {config.top_pad_extra:.2f} mm to keep the "
                "lane clear"
            )
        lines.append(line)
    if config.print_orientation == "flat":
        lines.append("  print orientation: flat (floor down, as used)")
    else:
        lines.append(
            "  print orientation: on-end (rotated at export; built in use "
            "frame)"
        )
    poses = [can_print_pose(config, i) for i in range(n)]
    for i, pose in enumerate(poses):
        text = f"    seg{i + 1}of{n}: {pose.label}"
        if not pose.forced_flat:
            w = config.outer_width
            if pose.up == "+Z":
                dims = (pose.model_xmax, w, pose.model_zmax)
            else:
                dims = (pose.model_zmax, w, pose.model_xmax)
            text += " (print bbox {:.1f} x {:.1f} x {:.1f} mm)".format(*dims)
        lines.append(text)
    if any(p.up == "+Z" for p in poses):
        parts = (["the top tab"] if n > 1 else []) + ["the roof"]
        if config.finger_cutout:
            parts.append("the finger-notch ceiling")
        what = ", ".join(parts[:-1]) + " and " + parts[-1] if len(parts) > 1 \
            else parts[0]
        lines.append(f"  note: flat prints need support under {what}")
    if config.side_pattern == "slots" and any(p.up != "+Z" for p in poses):
        spans = side_pattern_cells(config, 0)
        if spans:
            tallest = max(s[2] for s in spans)
            lines.append(
                f"  note: slots print as ~{tallest:.0f} mm bridges on end; hex "
                "(default) prints cleaner"
            )
    if config.test_can:
        dims = can_test_dims(config)
        lines.append(
            f"  test can: dia {dims.dia:.1f} x len {dims.length:.1f} mm "
            f"(prints upright; print {config.capacity} to fill the lane, use "
            "40-100% infill for realistic weight)"
        )
    return lines


def _recover_type(config: CanDispenserConfig) -> "str | None":
    """Recover the preset name by matching the config dims against the table.

    The dispatcher calls ``summary(config, paths)`` without the namespace, so
    the chosen type is recovered by matching ``can_dia``/``can_length`` against
    ``cans.PRESETS`` (the way ``battery.summary`` matches its footprint).
    Returns the matching name or ``None`` for a custom can. A scaled config
    is matched through its full-size ``layout``.
    """
    layout = getattr(config, "layout", None) or config
    for name, preset in cans.PRESETS.items():
        if (layout.can_dia == preset.diameter
                and layout.can_length == preset.length):
            return name
    return None


def scale_label(scale: float) -> str:
    """``1/4-scale`` when 1/S is (within 1e-9) an integer, else ``0.3x-scale``."""
    inv = 1.0 / scale
    if abs(inv - round(inv)) < 1e-9:
        return f"1/{int(round(inv))}-scale"
    return f"{scale:.4g}x-scale"


def _scaled_summary(config, paths: "list[Path]") -> str:
    """Summary for a working miniature (S < 1). Layout facts (type, length,
    piece count, capacity) come from the full-size ``layout``; printed facts
    from the scaled config."""
    layout = config.layout
    type_name = _recover_type(config)
    head = type_name if type_name else "custom"
    label = scale_label(config.scale)
    n = config.segment_count
    split = n > 1
    joint_desc = (
        "dovetail (snap-detent) + top dovetail" if split
        else "none (single piece)"
    )
    pieces = "pieces" if n != 1 else "piece"
    lines = [
        f"Built can dispenser: {head} "
        f"(dia {layout.can_dia:g} x len {layout.can_length:g} mm) -- "
        f"{label} prototype",
        f"  {label} prototype of a {layout.total_length:.1f} mm shelf, {n} "
        f"{pieces} as at full size (layout computed at full size)",
        f"  full size: {n} segments @ {layout.seg_length:.1f} mm, capacity "
        f"{layout.capacity} cans; printed: {n} segments @ "
        f"{config.seg_length:.1f} mm, height {config.shelf_height:.1f} mm, "
        f"lane holds {config.capacity} test cans of dia {config.can_dia:g} mm "
        f"(clearances full-size)",
        f"  slope {config.slope_deg:g} deg (unchanged by scale), side pattern "
        f"{config.side_pattern}, joint: {joint_desc}, "
        f"stack: {'on' if config.stack else 'off'}, "
        f"gridfinity base: {'on' if config.gridfinity_base else 'off'}",
    ]
    if config.adjustments:
        lines.append("  printable minimums applied:")
        lines += [f"    {item}" for item in config.adjustments]
    else:
        lines.append("  printable minimums applied: none")
    lines.append(
        f"  clearances kept full-size: {config.clearance:.2f} mm "
        f"(fit {config.fit}: lane, dovetail, stack recess)"
    )
    lines += _grip_lines(config)
    lines += [f"  wrote {path}" for path in paths]
    return "\n".join(lines)


def summary(config: CanDispenserConfig, paths: "list[Path]") -> str:
    if getattr(config, "layout", None) is not None:
        return _scaled_summary(config, paths)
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

    # A single piece has no seam; a split shelf joins with the integrated
    # dovetail.
    joint_desc = (
        "dovetail (snap-detent) + top dovetail" if split
        else "none (single piece)"
    )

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
    lines += _grip_lines(config)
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
    base_name=base_name,
    resolved=resolved,
    constants=CONSTANTS,
)

REGISTRY.register(SPEC)
