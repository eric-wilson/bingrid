"""Drawer-fit layout: tile a drawer with printable Gridfinity baseplates.

Pure planning math (no CadQuery): given the drawer's inside dimensions, work out
how many full 42 mm cells fit, how much space is left over, and how to split the
grid into plates that fit the printer bed. Leftover space is NOT a separate
spacer part -- it becomes one extra row/column of PARTIAL cells (a narrower,
"squished" cell with the same walls, magnets and socket profile; see
``GridConfig.col_sizes``). The full grid sits flush against the drawer's
``-X``/``-Y`` corner and the partial cells fill the ``+X``/``+Y`` edges. (Turn
the whole set 180 degrees to put the fill strip on the other side.)

Each plate is an ordinary :class:`GridConfig`, so the existing plate builder,
magnets and dovetail connectors are reused unchanged.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from typing import List, Tuple

from .config import GridConfig, PlateConfig


def split_axis(
    full: int,
    fill: float,
    pitch: float,
    max_cells: int,
    max_len: float,
) -> "List[Tuple[float, ...]]":
    """Split one axis into per-plate cell-size tuples.

    ``full`` standard cells plus an optional trailing partial cell of ``fill``
    mm (``0`` = none). Uses the fewest plates such that every plate has at most
    ``max_cells`` full cells and is at most ``max_len`` mm long. Full cells are
    spread as evenly as possible (e.g. 11 -> 4+4+3, not 5+5+1); the partial
    cell rides on the last (smallest) plate.
    """
    if full < 1:
        raise ValueError("drawer is smaller than one Gridfinity cell")
    for k in range(1, full + 1):
        base, extra = divmod(full, k)
        counts = [base + 1] * extra + [base] * (k - extra)  # descending
        segs = [[pitch] * c for c in counts]
        if fill > 0:
            segs[-1].append(fill)
        if max(counts) <= max_cells and all(
            sum(s) <= max_len + 1e-9 for s in segs
        ):
            return [tuple(s) for s in segs]
    raise ValueError(
        "printer bed too small for even one cell per plate; enlarge --plate or "
        "reduce --plate-margin"
    )


@dataclass(frozen=True)
class PlatePlacement:
    """One plate of the layout: where it goes and the grid it builds."""

    col: int                    # plate column index (X), 0 = -X edge
    row: int                    # plate row index (Y), 0 = -Y edge
    x0: float                   # offset of the plate's -X edge from the grid corner, mm
    y0: float                   # offset of the plate's -Y edge from the grid corner, mm
    grid: GridConfig

    @property
    def label(self) -> str:
        """Human row/column tag, 1-based: ``r1c2``."""
        return f"r{self.row + 1}c{self.col + 1}"

    @property
    def cells_desc(self) -> str:
        """``4x5`` for full cells, ``3+32.3x5`` when a partial column is present."""
        def axis(sizes, pitch):
            full = sum(1 for s in sizes if s == pitch)
            part = [s for s in sizes if s != pitch]
            return f"{full}" + "".join(f"+{p:.1f}" for p in part)
        g = self.grid
        return f"{axis(g.cell_widths, g.pitch)}x{axis(g.cell_lengths, g.pitch)}"


@dataclass(frozen=True)
class DrawerConfig:
    """A drawer to fill with Gridfinity baseplates.

    ``width`` (X) and ``depth`` (Y) are the drawer's inside dimensions in mm.
    ``clearance`` is subtracted once per axis so the finished grid drops in.
    ``grid`` is the template plate config (magnets, connectors, profile,
    height...); its ``grid_x``/``grid_y`` are ignored and replaced per plate.
    Leftover space smaller than ``min_fill`` is absorbed into the clearance
    instead of producing a sliver.
    """

    width: float
    depth: float
    clearance: float = 1.0
    max_cells: int = 5
    min_fill: float = 1.0
    plate: PlateConfig = PlateConfig()
    grid: GridConfig = field(default_factory=GridConfig)

    def __post_init__(self) -> None:
        if self.width <= 0 or self.depth <= 0:
            raise ValueError("drawer width and depth must be positive")
        if self.clearance < 0:
            raise ValueError("clearance cannot be negative")
        if self.max_cells < 1:
            raise ValueError("max cells per plate must be at least 1")
        if self.min_fill < 0:
            raise ValueError("min fill cannot be negative")
        if self.full_x < 1 or self.full_y < 1:
            raise ValueError(
                "drawer is smaller than one Gridfinity cell after clearance"
            )
        # Build every plate now so an invalid plate (e.g. connectors too wide
        # for a narrow plate) fails at config time, not mid-export.
        _ = self.plates

    # --- per-axis math ---------------------------------------------------

    @property
    def pitch(self) -> float:
        return self.grid.pitch

    @property
    def usable_x(self) -> float:
        return self.width - self.clearance

    @property
    def usable_y(self) -> float:
        return self.depth - self.clearance

    @property
    def full_x(self) -> int:
        return int(math.floor(self.usable_x / self.pitch + 1e-9))

    @property
    def full_y(self) -> int:
        return int(math.floor(self.usable_y / self.pitch + 1e-9))

    def _fill(self, usable: float, full: int) -> float:
        left = usable - full * self.pitch
        return left if left >= self.min_fill else 0.0

    @property
    def fill_x(self) -> float:
        """Width of the partial column on the +X edge, mm (0 = none)."""
        return self._fill(self.usable_x, self.full_x)

    @property
    def fill_y(self) -> float:
        """Depth of the partial row on the +Y edge, mm (0 = none)."""
        return self._fill(self.usable_y, self.full_y)

    @property
    def grid_width(self) -> float:
        return self.full_x * self.pitch + self.fill_x

    @property
    def grid_depth(self) -> float:
        return self.full_y * self.pitch + self.fill_y

    @property
    def col_segments(self) -> "List[Tuple[float, ...]]":
        return split_axis(self.full_x, self.fill_x, self.pitch,
                          self.max_cells, self.plate.usable_min)

    @property
    def row_segments(self) -> "List[Tuple[float, ...]]":
        return split_axis(self.full_y, self.fill_y, self.pitch,
                          self.max_cells, self.plate.usable_min)

    # --- plates ------------------------------------------------------------

    @property
    def plates(self) -> "List[PlatePlacement]":
        """Every plate, row-major from the -X/-Y corner."""
        cols, rows = self.col_segments, self.row_segments
        out: "List[PlatePlacement]" = []
        y0 = 0.0
        for r, row_sizes in enumerate(rows):
            x0 = 0.0
            for c, col_sizes in enumerate(cols):
                edges = []
                if c > 0:
                    edges.append("-x")
                if c < len(cols) - 1:
                    edges.append("+x")
                if r > 0:
                    edges.append("-y")
                if r < len(rows) - 1:
                    edges.append("+y")
                grid = replace(
                    self.grid,
                    grid_x=len(col_sizes),
                    grid_y=len(row_sizes),
                    col_sizes=tuple(col_sizes),
                    row_sizes=tuple(row_sizes),
                    connector_edges=tuple(edges),
                )
                out.append(PlatePlacement(c, r, x0, y0, grid))
                x0 += sum(col_sizes)
            y0 += sum(row_sizes)
        return out

    def layout_text(self) -> str:
        """A human-readable layout report (also written next to the STLs)."""
        lines = [
            f"Drawer {self.width:.1f} x {self.depth:.1f} mm "
            f"({self.width / 25.4:.3f} x {self.depth / 25.4:.3f} in), "
            f"clearance {self.clearance:g} mm",
            f"Grid   {self.grid_width:.1f} x {self.grid_depth:.1f} mm: "
            f"{self.full_x} x {self.full_y} full cells"
            + (f", +X fill column {self.fill_x:.1f} mm" if self.fill_x else "")
            + (f", +Y fill row {self.fill_y:.1f} mm" if self.fill_y else ""),
            f"Plates {len(self.col_segments)} x {len(self.row_segments)} "
            f"= {len(self.plates)} (grid flush to the -X/-Y corner; "
            f"r1c1 is that corner)",
        ]
        for p in self.plates:
            g = p.grid
            solid = [
                (w, l) for w in g.cell_widths for l in g.cell_lengths
                if not (w == g.pitch and l == g.pitch)
                and not g.cell_has_opening(w, l)
            ]
            note = "  (fill cells too small for a socket are solid)" if solid else ""
            lines.append(
                f"  {p.label}: {p.cells_desc} cells, "
                f"{g.width:.1f} x {g.length:.1f} mm at "
                f"({p.x0:.1f}, {p.y0:.1f}){note}"
            )
        return "\n".join(lines)
