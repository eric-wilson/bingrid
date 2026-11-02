"""Drawer generator spec: fill a drawer with printable Gridfinity baseplates.

Takes the drawer's inside dimensions (mm or inches, including tape-measure
fractions like ``19 1/2in``), plans how many plates fit the printer bed
(:class:`bingrid.drawer.DrawerConfig`), and writes one STL/STEP per plate plus a
``_layout.txt`` placement guide. Leftover space becomes a row/column of partial
("squished") cells on the +X/+Y edges.

Every plate option (magnets, connectors, profile, height, floor...) is the
``grid`` generator's own :class:`OptionSpec` -- reused, not copied -- minus the
per-plate ``--x`` / ``--y`` which the planner decides.
"""
from __future__ import annotations

from argparse import Namespace
from pathlib import Path

from ...config import PlateConfig, parse_length_mm
from ...drawer import DrawerConfig
from ...exporter import ModelExporter, _trim
from ...geometry import GridfinityPlate
from ..registry import REGISTRY
from ..schema import BoolStyle, GeneratorSpec, OptionSpec, OptionType
from ..settings import rnd
from . import grid as grid_gen
from .can import _parse_plate

_GRID_SKIP = {"x", "y", "output_dir", "name"}

OPTIONS = (
    OptionSpec(
        "drawer_width", "--width", OptionType.STR,
        "drawer inside width (X); mm (495.3) or inches (19.5in / 19 1/2\")",
        default=None, required=True,
    ),
    OptionSpec(
        "drawer_depth", "--depth", OptionType.STR,
        "drawer inside depth (Y); mm (644.5) or inches (25 6/16in)",
        default=None, required=True,
    ),
    OptionSpec(
        "clearance", "--clearance", OptionType.FLOAT,
        "total slack subtracted per axis so the grid drops in, mm (default: 1)",
        default=1.0,
    ),
    OptionSpec(
        "max_cells", "--max-cells", OptionType.INT,
        "max full cells per plate per axis (default: 5)", default=5,
    ),
    OptionSpec(
        "plate", "--plate", OptionType.STR,
        "printer bed WxD in mm (default Bambu Lab P1S)", default="256x256",
    ),
    OptionSpec(
        "plate_margin", "--plate-margin", OptionType.FLOAT,
        "keep-out margin per side, mm (default: 10)", default=10.0,
    ),
    *(opt for opt in grid_gen.OPTIONS if opt.dest not in _GRID_SKIP),
    OptionSpec(
        "export_3mf", "--3mf", OptionType.BOOL,
        "also write ONE .3mf holding every plate (in addition to the per-plate "
        "STL/STEP); in Bambu Studio press Arrange to put each on its own "
        "build plate",
        default=False, bool_style=BoolStyle.POSITIVE_ON,
        prompt_label="Combined .3mf with every plate",
        prompt_help="also write one .3mf holding every plate (Arrange in "
                    "Bambu puts each on its own build plate)",
    ),
    OptionSpec(
        "output_dir", "--output-dir", OptionType.PATH,
        "directory for STL/STEP output (default: .output)",
        default=Path(".output"),
    ),
    OptionSpec(
        "name", "--name", OptionType.STR,
        "base file name (default: drawer_<W>x<D>mm)", default=None,
    ),
)


def build_config(args: Namespace) -> DrawerConfig:
    width = parse_length_mm(args.drawer_width, flag="--width")
    depth = parse_length_mm(args.drawer_depth, flag="--depth")
    bed_w, bed_d = _parse_plate(args.plate)
    # The grid builder wants x/y; the planner overrides them per plate. 2x2 so
    # the template itself passes the connector rules (>= 2 cells per edge).
    template = grid_gen.build_config(Namespace(**{**vars(args), "x": 2, "y": 2}))
    return DrawerConfig(
        width=width,
        depth=depth,
        clearance=args.clearance,
        max_cells=args.max_cells,
        plate=PlateConfig(width=bed_w, depth=bed_d, margin=args.plate_margin),
        grid=template,
    )


def precheck(args: Namespace) -> "str | None":
    for flag, value in (("--width", args.drawer_width),
                        ("--depth", args.drawer_depth)):
        if value is None:
            return f"{flag} is required"
        try:
            parse_length_mm(value, flag=flag)
        except ValueError as exc:
            return str(exc)
    try:
        _parse_plate(args.plate)
    except ValueError as exc:
        return str(exc)
    return None


def default_name(config: DrawerConfig) -> str:
    return f"drawer_{_trim(round(config.width, 1))}x{_trim(round(config.depth, 1))}mm"


def base_name(config: DrawerConfig, args: Namespace, exporter: ModelExporter) -> str:
    """The run's base output name (plates, layout and ``.settings.json``)."""
    return args.name or default_name(config)


def resolved(config: DrawerConfig, args: Namespace) -> dict:
    """The plate layout for the ``.settings.json`` ``resolved`` block."""
    plates = config.plates
    return {
        "drawer_width": rnd(config.width),
        "drawer_depth": rnd(config.depth),
        "grid_width": rnd(config.grid_width),
        "grid_depth": rnd(config.grid_depth),
        "full_x": config.full_x,
        "full_y": config.full_y,
        "fill_x": rnd(config.fill_x),
        "fill_y": rnd(config.fill_y),
        "plate_height": rnd(config.grid.resolved_height),
        "plate_count": len(plates),
        "plates": [
            {
                "label": p.label,
                "col": p.col,
                "row": p.row,
                "x0": rnd(p.x0),
                "y0": rnd(p.y0),
                "cells": p.cells_desc,
                "width": rnd(p.grid.width),
                "length": rnd(p.grid.length),
            }
            for p in plates
        ],
    }


def build_and_export(
    config: DrawerConfig, args: Namespace, exporter: ModelExporter
) -> "list[Path]":
    base = base_name(config, args, exporter)
    paths: "list[Path]" = []
    built: "list[tuple[str, object]]" = []
    for placement in config.plates:
        g = placement.grid
        model = GridfinityPlate(g).build()
        plate_name = (
            f"{base}_{placement.label}_{_trim(round(g.width, 1))}"
            f"x{_trim(round(g.length, 1))}"
        )
        paths += exporter.export(model, g, name=plate_name)
        if getattr(args, "export_3mf", False):
            built.append((plate_name, model))
    if built:
        paths += exporter.export_3mf_plates(
            built,
            bed=(config.plate.width, config.plate.depth),
            name=f"{base}_plates",
        )
    layout_path = Path(exporter.output_dir) / f"{base}_layout.txt"
    layout_path.write_text(config.layout_text() + "\n")
    paths.append(layout_path)
    return paths


def summary(config: DrawerConfig, paths: "list[Path]") -> str:
    lines = [config.layout_text()]
    lines += [f"  wrote {path}" for path in paths]
    return "\n".join(lines)


SPEC = GeneratorSpec(
    name="drawer",
    help="Fill a drawer with bed-sized Gridfinity baseplates (+ fill cells).",
    options=OPTIONS,
    build_config=build_config,
    build_and_export=build_and_export,
    summary=summary,
    precheck=precheck,
    base_name=base_name,
    resolved=resolved,
    constants=grid_gen.CONSTANTS,
)

REGISTRY.register(SPEC)
