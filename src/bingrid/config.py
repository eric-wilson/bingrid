"""Value objects describing a Gridfinity frame.

Each config is a small, immutable dataclass with a single responsibility:
holding validated parameters. Keeping validation in ``__post_init__`` means an
invalid configuration can never reach the geometry builder.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import NamedTuple


class Plane(NamedTuple):
    """One horizontal cross-section of a socket/foot/lip profile.

    ``z`` is the offset measured from the profile bottom; ``size`` is the square
    opening at that height. Returned as a ``NamedTuple`` so consumers can read
    ``plane.z`` / ``plane.size`` while still unpacking/indexing like a tuple.
    """

    z: float
    size: float


@dataclass(frozen=True)
class MagnetConfig:
    """Horizontal magnet-pocket parameters.

    Two mount orientations are supported:

    * ``horizontal`` (default) drills blind pockets inward from the outer edges,
      so magnets pull tiles together edge-to-edge. Horizontal holes print as an
      overhang and tend to sag at the top (the hole comes out oval), so the
      default pocket ``shape`` is ``teardrop``: a circle with a ~45 deg pointed
      roof that prints without support while the round lower part still seats
      the magnet.
    * ``vertical`` drills pockets up into the bottom face (axis along Z). These
      print perfectly round (each layer is a flat circle) and match the
      Gridfinity convention of magnets in the base; use them to hold a plate
      down to a surface or to a baseplate below.
    """

    enabled: bool = True
    diameter: float = 3.0        # Nominal magnet diameter, mm
    depth: float = 1.0           # Nominal magnet depth, mm
    clearance: float = 0.2       # Added to diameter for a slip fit, mm
    glue_gap: float = 0.3        # Extra pocket depth for glue, mm
    orientation: str = "horizontal"  # 'horizontal' (edge) or 'vertical' (bottom)
    shape: str = "teardrop"      # 'teardrop' (print-safe) or 'round'
    teardrop_angle_deg: float = 45.0  # Roof half-angle for the teardrop peak

    def __post_init__(self) -> None:
        if self.diameter <= 0:
            raise ValueError("magnet diameter must be positive")
        if self.depth <= 0:
            raise ValueError("magnet depth must be positive")
        if self.clearance < 0:
            raise ValueError("magnet clearance cannot be negative")
        if self.glue_gap < 0:
            raise ValueError("magnet glue gap cannot be negative")
        if self.orientation not in ("horizontal", "vertical"):
            raise ValueError("magnet orientation must be 'horizontal' or 'vertical'")
        if self.shape not in ("teardrop", "round"):
            raise ValueError("magnet shape must be 'teardrop' or 'round'")
        if not 0 < self.teardrop_angle_deg < 90:
            raise ValueError("teardrop angle must be in (0, 90) degrees")

    @property
    def bore_radius(self) -> float:
        """Radius of the drilled pocket (nominal diameter + clearance)."""
        return (self.diameter + self.clearance) / 2.0

    @property
    def pocket_depth(self) -> float:
        """How deep the pocket is drilled (magnet depth + glue allowance)."""
        return self.depth + self.glue_gap

    @property
    def teardrop_peak(self) -> float:
        """Extra radial reach of the teardrop point beyond the bore radius, mm.

        The peak sits at the apex where the two 45 deg (by default) roof lines
        meet above the circle. For a roof half-angle ``a`` measured from the
        vertical the apex is ``r / sin(a)`` from the center, so the extra reach
        beyond the plain radius is ``r * (1/sin(a) - 1)``.
        """
        import math

        return self.bore_radius * (1.0 / math.sin(math.radians(self.teardrop_angle_deg)) - 1.0)


@dataclass(frozen=True)
class TaperConfig:
    """Draft applied to the inner walls of each cell opening.

    A small draft angle makes each opening slightly narrower at the bottom and
    wider at the top, giving a lead-in funnel for easier, more forgiving seating.
    An angle of 0 produces straight walls (the original behaviour).
    """

    angle_deg: float = 2.0       # Draft angle from vertical, degrees

    def __post_init__(self) -> None:
        if not 0 <= self.angle_deg < 45:
            raise ValueError("taper angle must be in the range [0, 45) degrees")

    @property
    def enabled(self) -> bool:
        return self.angle_deg > 0


@dataclass(frozen=True)
class GridfinityProfile:
    """The standard Gridfinity baseplate socket profile for a cell opening.

    Matches the published Gridfinity baseplate spec. Reading from the top face
    downward the cell wall is:

        * ``chamfer_top`` of 45 deg flare (the lead-in mouth),
        * ``straight`` vertical section,
        * ``chamfer_bottom`` of 45 deg flare down to the narrow bottom.

    ``top_opening`` is the inner size at the top of the vertical section (where
    the top chamfer begins); the mouth at the very top face is wider, and the
    bottom of the lower chamfer is narrower, both by the 45 deg run over the
    chamfer heights. These defaults reproduce the standard profile at any grid
    size, so tiled plates stay compatible and bins seat across seams.
    """

    # Measured carbon-copy of the reference socket (re-measured at 0.05 mm
    # z-steps). total_height = 2.1 + 1.75 + 0.80 = 4.65; bottom_opening = 37.7 -
    # 2*0.75 = 36.2; mouth_opening = 37.7 + 2*2.1 = 41.9 (< 42 pitch).
    top_opening: float = 37.7    # Inner opening along the vertical section, mm
    chamfer_top: float = 2.1     # Top lead-in chamfer height, mm
    straight: float = 1.75       # Vertical section height, mm
    chamfer_bottom: float = 0.80  # Bottom chamfer height, mm
    bottom_inset: float = 0.75   # Per-side inward step over the bottom chamfer, mm
    # Reference outer vertical corner radius the socket opening is rounded
    # CONCENTRIC with, mm; 0 = sharp (square) socket opening. Matches the real
    # Gridfinity 3.75 mm outer corner (the same radius the bin body/foot/lip use)
    # so the plate socket, the bin foot, and the bin lip stay a consistent
    # rounded family. Only affects the interior opening CURVE -- socket opening
    # sizes/heights are untouched.
    corner_radius: float = 3.75

    def __post_init__(self) -> None:
        for name in ("top_opening", "chamfer_top", "straight", "chamfer_bottom"):
            if getattr(self, name) <= 0:
                raise ValueError(f"profile {name} must be positive")
        if self.bottom_inset < 0:
            raise ValueError("profile bottom_inset cannot be negative")
        if self.bottom_opening <= 0:
            raise ValueError("profile bottom_inset too large; bottom opening <= 0")
        if self.corner_radius < 0:
            raise ValueError("profile corner_radius cannot be negative")

    @property
    def total_height(self) -> float:
        """Natural height of the full socket profile, mm."""
        return self.chamfer_top + self.straight + self.chamfer_bottom

    @property
    def mouth_opening(self) -> float:
        """Inner size at the very top face (widest), mm.

        The top chamfer is ~45 deg, opening by its height on each side.
        """
        return self.top_opening + 2 * self.chamfer_top

    @property
    def bottom_opening(self) -> float:
        """Inner size at the bottom of the lower chamfer (narrowest), mm."""
        return self.top_opening - 2 * self.bottom_inset

    def profile_planes(self) -> tuple[Plane, ...]:
        """The socket cross-section as ordered (z, size) planes, bottom-up.

        This is the single source of truth for the socket shape. The baseplate
        socket, the bin foot (:meth:`foot_planes`), and the stacking lip all
        derive from these four planes, so they mate by construction. ``z`` is
        measured from the profile bottom:

            * bottom of the lower chamfer (narrowest, ``bottom_opening``),
            * bottom of the vertical section (``top_opening``),
            * top of the vertical section (``top_opening``),
            * the mouth at the top face (widest, ``mouth_opening``).
        """
        return (
            Plane(0.0, self.bottom_opening),
            Plane(self.chamfer_bottom, self.top_opening),
            Plane(self.chamfer_bottom + self.straight, self.top_opening),
            Plane(self.total_height, self.mouth_opening),
        )

    def foot_planes(self, clearance: float) -> tuple[Plane, ...]:
        """The bin foot profile: the socket's solid mate, minus clearance.

        The foot is the socket's solid complement (a male plug for the female
        socket). It shares the socket's z orientation exactly -- narrow at low
        z, wide at high z -- and each square ``size`` is reduced by
        ``2*clearance`` so the foot drops into the socket with ``clearance`` of
        gap per side. The ``z`` values are identical to :meth:`profile_planes`;
        there is NO vertical flip (the "inverse" relationship is solid-vs-void,
        not a z-mirror).
        """
        return tuple(
            Plane(p.z, p.size - 2 * clearance) for p in self.profile_planes()
        )

    def opening_corner_radius(self, opening: float) -> float:
        """Corner radius for a socket cross-section of width ``opening``, mm.

        The socket interior opening's corners are rounded CONCENTRIC with the
        reference outer corner (the single ``corner_radius`` -- DRY, the same
        concentric-corner thinking as :meth:`BinConfig.foot_corner_radius`).

        The widest socket plane is the mouth (``mouth_opening``); there the
        opening corner should approach the outer ``corner_radius``, so the
        mouth's corner-arc center sits at ``mouth_opening/2 - corner_radius``
        from the socket center. Rounding every narrower plane about that SAME
        center means::

            opening/2 - r == mouth_opening/2 - corner_radius

        so ``r = corner_radius - (mouth_opening - opening)/2`` -- i.e. the outer
        radius minus the opening's per-side horizontal inset below the mouth.
        The radius therefore GROWS up the socket: smallest at the narrow bottom,
        approaching ``corner_radius`` at the wide mouth, with every plane's arc
        center on one vertical line (concentric with the outer corner). Clamped
        to ``[0, opening/2]``: a sharp corner where the inset would drive it
        negative, never larger than half the opening. ``corner_radius <= 0``
        yields a sharp (square) socket opening.
        """
        if self.corner_radius <= 0:
            return 0.0
        inset = (self.mouth_opening - opening) / 2.0
        r = self.corner_radius - inset
        return max(0.0, min(r, opening / 2.0))


@dataclass(frozen=True)
class ConnectorConfig:
    """Dovetail connectors on the outer edges for tiling frames together.

    A vertical dovetail is placed at the midpoint of each outer edge. Two edges
    (+X, +Y) receive female slots; the opposite edges (-X, -Y) receive male
    tabs. Pushing two tiles together mates a male tab of one into the female
    slot of its neighbour. The male tab is undersized by ``clearance`` so it
    slides without a press fit.
    """

    # Defaults are sized for a Gridfinity plate: the dovetail sits in the 4.3 mm
    # rib between two cells, so its widest part (2.2 + 2*0.4 = 3.0 mm) leaves
    # ~0.65 mm of rib on each side. (The can joint passes its own, larger dims.)
    enabled: bool = False
    width: float = 2.2           # Dovetail mouth width, mm
    depth: float = 3.0           # How far the dovetail projects/recesses, mm
    flare: float = 0.4           # Half-difference between inner and mouth width, mm
    clearance: float = 0.15      # Per-side gap subtracted from the male tab, mm

    def __post_init__(self) -> None:
        if self.width <= 0:
            raise ValueError("connector width must be positive")
        if self.depth <= 0:
            raise ValueError("connector depth must be positive")
        if self.flare < 0:
            raise ValueError("connector flare cannot be negative")
        if self.flare * 2 >= self.width:
            raise ValueError("connector flare too large; mouth would be non-positive")
        if self.clearance < 0:
            raise ValueError("connector clearance cannot be negative")

    @property
    def inner_width(self) -> float:
        """Width at the base of the dovetail (wider than the mouth)."""
        return self.width + 2 * self.flare


@dataclass(frozen=True)
class GridConfig:
    """Overall frame geometry plus its feature configs."""

    grid_x: int = 2              # Cells in X
    grid_y: int = 2              # Cells in Y
    pitch: float = 42.0          # Gridfinity cell pitch, mm
    wall: float = 5.0            # Border and crossbar thickness, mm
    height: float | None = None  # Plate height, mm; auto-derived when None
    opening_style: str = "socket"  # 'socket' (Gridfinity) or 'taper' (legacy)
    floor: float = 0.0           # Floor thickness, mm; 0 = open floor
    profile: GridfinityProfile = GridfinityProfile()
    magnet: MagnetConfig = MagnetConfig()
    taper: TaperConfig = TaperConfig()
    connector: ConnectorConfig = ConnectorConfig()
    # Optional per-column (X) / per-row (Y) cell sizes, mm. ``None`` = every
    # cell is ``pitch`` (the standard grid). A size smaller than ``pitch`` is a
    # PARTIAL cell: same walls, magnets and socket profile, with the opening
    # shrunk to the cell (a "squished" rectangle) -- used to fill drawer
    # leftover space. A partial too small to hold a socket is left solid (a
    # spacer strip). Lengths must equal ``grid_x`` / ``grid_y``.
    col_sizes: "tuple[float, ...] | None" = None
    row_sizes: "tuple[float, ...] | None" = None
    # Which outer edges carry dovetail connectors ("+x", "-x", "+y", "-y").
    # ``None`` = all four (the standalone tile). A drawer layout sets only the
    # edges that meet a neighbouring plate, so no tab pokes into a drawer wall.
    connector_edges: "tuple[str, ...] | None" = None

    # A partial cell keeps its socket only if the narrowest socket opening is at
    # least this wide, mm; otherwise the cell is printed solid (a spacer).
    MIN_PARTIAL_OPENING = 3.0
    # Minimum rib material left on each side of a dovetail slot, mm.
    CONNECTOR_MIN_RIB_WALL = 0.4

    def __post_init__(self) -> None:
        if self.grid_x < 1 or self.grid_y < 1:
            raise ValueError("grid dimensions must be at least 1x1")
        if self.pitch <= 0:
            raise ValueError("pitch must be positive")
        for name, sizes, count in (
            ("col_sizes", self.col_sizes, self.grid_x),
            ("row_sizes", self.row_sizes, self.grid_y),
        ):
            if sizes is None:
                continue
            if len(sizes) != count:
                raise ValueError(f"{name} must have one size per cell ({count})")
            for s in sizes:
                if not 0 < s <= self.pitch + 1e-9:
                    raise ValueError(f"{name} entries must be in (0, pitch]")
        if self.connector_edges is not None:
            bad = set(self.connector_edges) - {"+x", "-x", "+y", "-y"}
            if bad:
                raise ValueError(f"unknown connector edges: {sorted(bad)}")
        if self.wall <= 0:
            raise ValueError("wall must be positive")
        if self.wall >= self.pitch:
            raise ValueError("wall must be smaller than pitch (no opening left)")
        if self.height is not None and self.height <= 0:
            raise ValueError("height must be positive")
        if self.opening_style not in ("socket", "taper"):
            raise ValueError("opening_style must be 'socket' or 'taper'")
        if self.floor < 0:
            raise ValueError("floor cannot be negative")
        if self.floor >= self.resolved_height:
            raise ValueError("floor must be less than the plate height")

        # Cross-feature validation: pockets must physically fit.
        if self.magnet.enabled:
            m = self.magnet
            if m.orientation == "horizontal":
                # The hole's full diameter (plus the teardrop peak) must fit in
                # the plate height, and the pocket must not break through the wall.
                needed_height = 2 * m.bore_radius
                if m.shape == "teardrop":
                    needed_height += m.teardrop_peak
                if self.resolved_height <= needed_height:
                    raise ValueError(
                        "height too small for horizontal magnet pockets; "
                        "increase height or shrink the magnet"
                    )
                if self.wall <= m.pocket_depth:
                    raise ValueError(
                        "wall too thin for magnet pockets; increase wall or "
                        "shrink the magnet"
                    )
            else:  # vertical (bottom-face) pockets
                # Drilled up from the bottom: must fit under the floor+profile
                # and leave material, and fit within a cell footprint.
                if m.pocket_depth >= self.resolved_height:
                    raise ValueError(
                        "vertical magnet pocket deeper than the plate; increase "
                        "height or shrink the magnet depth"
                    )
                if 2 * m.bore_radius >= self.pitch - self.wall:
                    raise ValueError(
                        "vertical magnet too wide for the cell; shrink the "
                        "magnet or increase pitch"
                    )

        if self.opening_style == "socket":
            # The socket profile (plus floor) must fit within the plate height.
            if self.profile.total_height + self.floor > self.resolved_height + 1e-9:
                raise ValueError(
                    "height too small for the socket profile plus floor; "
                    "increase height or reduce the profile/floor"
                )
            # The widest point (the mouth) must leave material in the wall.
            if self.profile.mouth_opening >= self.pitch:
                raise ValueError(
                    "socket mouth wider than pitch; reduce profile chamfer/top "
                    "opening or increase pitch"
                )

        if self.connector.enabled:
            # The widest part of the dovetail must fit along the shorter edge.
            shortest_edge = min(self.width, self.length)
            if self.connector.inner_width >= shortest_edge:
                raise ValueError(
                    "connector too wide for the frame edge; shrink connector "
                    "width/flare or enlarge the grid"
                )
            # The dovetail lives in the rib between two cells (the only solid
            # material at a Gridfinity plate edge), so it must fit inside that
            # rib with some wall left on each side, or the slot breaks into the
            # neighbouring sockets.
            spare = self.connector_rib_width - self.connector.inner_width
            if spare < 2 * self.CONNECTOR_MIN_RIB_WALL - 1e-9:
                raise ValueError(
                    "connector too wide for the {:.2f} mm rib between cells; "
                    "inner width (width + 2*flare) must be <= {:.2f} mm".format(
                        self.connector_rib_width,
                        self.connector_rib_width - 2 * self.CONNECTOR_MIN_RIB_WALL,
                    )
                )
            # A female slot must not eat through the wall into the cell opening.
            if self.connector.depth >= self.wall:
                raise ValueError(
                    "connector depth must be less than wall thickness"
                )
            # A rib only exists between two cells, so every edge carrying a
            # connector needs at least two cells along it.
            edges = self.resolved_connector_edges
            if (({"+x", "-x"} & set(edges)) and self.grid_y < 2) or (
                    ({"+y", "-y"} & set(edges)) and self.grid_x < 2):
                raise ValueError(
                    "connectors need at least 2 cells along each connected "
                    "edge (they sit in the rib between two cells)"
                )

    @property
    def resolved_height(self) -> float:
        """Plate height, auto-sized when ``height`` is unset.

        Auto-sizing takes the largest of: the socket profile height (when used),
        the room needed for the magnet pockets, and a sensible floor, so the
        default plate always fully contains its features.
        """
        if self.height is not None:
            return self.height

        candidates = []
        if self.opening_style == "socket":
            candidates.append(self.profile.total_height + self.floor)
        if self.magnet.enabled:
            if self.magnet.orientation == "horizontal":
                # Enough height to contain the hole diameter (+ teardrop peak).
                need = 2 * self.magnet.bore_radius
                if self.magnet.shape == "teardrop":
                    need += self.magnet.teardrop_peak
                candidates.append(need + 2.0)
            else:
                # Pocket drilled up from the bottom, plus a little material over it.
                candidates.append(self.magnet.pocket_depth + self.floor + 1.0)
        candidates.append(10.0 if self.opening_style != "socket" else 0.0)
        return max(candidates)

    @property
    def width(self) -> float:
        if self.col_sizes is None:
            return self.grid_x * self.pitch
        return float(sum(self.col_sizes))

    @property
    def length(self) -> float:
        if self.row_sizes is None:
            return self.grid_y * self.pitch
        return float(sum(self.row_sizes))

    @property
    def cell_widths(self) -> "tuple[float, ...]":
        """Per-column cell size along X, mm."""
        return self.col_sizes or (self.pitch,) * self.grid_x

    @property
    def cell_lengths(self) -> "tuple[float, ...]":
        """Per-row cell size along Y, mm."""
        return self.row_sizes or (self.pitch,) * self.grid_y

    def _axis_centers(self, sizes: "tuple[float, ...]", total: float):
        # Full-pitch cells keep the original ``(i + 0.5) * pitch`` formula so a
        # standard grid's geometry stays bit-identical; only partial grids use
        # the running sum.
        if all(s == self.pitch for s in sizes):
            return tuple(-total / 2 + (i + 0.5) * self.pitch
                         for i in range(len(sizes)))
        centers, start = [], -total / 2
        for s in sizes:
            centers.append(start + s / 2)
            start += s
        return tuple(centers)

    @property
    def col_centers(self) -> "tuple[float, ...]":
        """X of each column's cell center (plate centered on the origin)."""
        return self._axis_centers(self.cell_widths, self.width)

    @property
    def row_centers(self) -> "tuple[float, ...]":
        """Y of each row's cell center (plate centered on the origin)."""
        return self._axis_centers(self.cell_lengths, self.length)

    # --- dovetail connector placement ------------------------------------

    @property
    def connector_rib_width(self) -> float:
        """Narrowest rib between two cells over the connector's height, mm.

        Socket style: the rib is narrowest through the straight seat section
        (``pitch - top_opening``); the connector stops below the top lead-in
        chamfer, where the rib thins to almost nothing. Taper style: the rib is
        ``wall`` at the top face and only widens below.
        """
        if self.opening_style == "socket":
            return self.pitch - self.profile.top_opening
        return self.wall

    @property
    def connector_height(self) -> float:
        """Height of the dovetail tab/slot from the plate bottom, mm.

        Socket style stops at the bottom of the top lead-in chamfer so the slot
        never opens into the socket mouth; the slot stays open at the bottom so
        a plate is lowered onto its neighbour's tab. Taper: full height.
        """
        if self.opening_style == "socket":
            return self.resolved_height - self.profile.chamfer_top
        return self.resolved_height

    @staticmethod
    def _junction_near_middle(sizes: "tuple[float, ...]", pitch: float) -> float:
        """Centered coordinate of the cell boundary closest to the edge middle.

        Prefers a boundary between two full-pitch cells (the most material, and
        far from any magnet pocket at a cell center). Neighbouring plates share
        the same sizes along a common edge, so they pick the same junction.
        """
        total = sum(sizes)
        bounds, pos = [], -total / 2
        for a, b in zip(sizes, sizes[1:]):
            pos += a
            bounds.append((pos, a == pitch and b == pitch))
        if not bounds:
            return 0.0
        full = [p for p, ok in bounds if ok] or [p for p, _ in bounds]
        return min(full, key=lambda p: (abs(p), p))

    @property
    def connector_x(self) -> float:
        """X of the dovetail on the +Y / -Y edges (a column boundary)."""
        return self._junction_near_middle(self.cell_widths, self.pitch)

    @property
    def connector_y(self) -> float:
        """Y of the dovetail on the +X / -X edges (a row boundary)."""
        return self._junction_near_middle(self.cell_lengths, self.pitch)

    @property
    def resolved_connector_edges(self) -> "tuple[str, ...]":
        if self.connector_edges is None:
            return ("+x", "+y", "-x", "-y")
        return tuple(self.connector_edges)

    def cell_has_opening(self, w: float, l: float) -> bool:
        """Whether a ``w`` x ``l`` cell is big enough to keep its opening.

        A full cell always does. A partial cell keeps the socket (shrunk to the
        cell) while its narrowest opening -- the socket bottom, or the taper top
        for the legacy style -- stays at least :attr:`MIN_PARTIAL_OPENING` wide;
        smaller cells are printed solid as a spacer.
        """
        short = min(w, l)
        if self.opening_style == "socket":
            narrowest = self.profile.bottom_opening - (self.pitch - short)
        else:
            narrowest = short - self.wall
        return narrowest >= self.MIN_PARTIAL_OPENING - 1e-9


@dataclass(frozen=True)
class BinConfig:
    """A Gridfinity bin: a hollow open-top container that plugs into a plate.

    The bin's foot is the socket's solid mate (:meth:`GridfinityProfile.foot_planes`)
    and its optional stacking lip is a perimeter rim whose opening mirrors the
    socket cross-section swept around the whole top edge, so a bin stacks on a
    bin much as it seats on a baseplate. Footprint is ``N*pitch - 0.5``
    (0.25 mm per-side grid gap) so the bin drops into the plate opening --
    deliberately 0.5 mm smaller than ``GridConfig.width``.
    """

    HEIGHT_UNIT = 7.0  # mm per Gridfinity height unit
    LIP_SEAT_RUN = 1.90  # measured straight-seat run of the stacking lip, mm

    grid_x: int = 1              # Cells in X
    grid_y: int = 1              # Cells in Y
    height_units: int = 3        # Count of 7 mm Gridfinity height units
    pitch: float = 42.0          # Cell pitch, mm
    wall: float = 1.2            # Body wall thickness, mm
    floor: float = 1.0           # Floor thickness above the foot, mm; 0 = open
    corner_radius: float = 3.75  # Outer vertical corner radius, mm; 0 = sharp
    foot_clearance: float = 0.25  # Per-side gap between foot and socket, mm
    lip_clearance: float = 0.25  # Per-side seating gap inside the lip, mm
    # Outer wall of the stacking-lip rim ring, mm. ``None`` (the default)
    # derives it from the shared socket: ``(width - lip_seat_opening)/2`` = 1.90
    # for the 1x1 default. Pass a float to override. All geometry reads the
    # resolved value via ``resolved_lip_wall``, never this raw field.
    lip_wall: float | None = None
    # Library-only measured lip constants (no CLI flag): the top-face mouth
    # inset per side, the self-supporting lead-in z-rise, and the mouth flare
    # run. Measured from the reference lip sweep.
    lip_mouth_inset: float = 0.80  # Per-side inset of the flared mouth, mm
    lip_lead_h: float = 0.70       # z-rise of the self-supporting lead-in, mm
    lip_mouth_h: float = 1.20      # z-run of the mouth flare, mm
    base_overlap: float = 1.0    # mm the foot's mouth flare overlaps the body
    stacking_lip: bool = True    # Build the stacking lip
    # Painted color-band export (`--3mf-paint`). A horizontal band of the outer
    # wall is painted to a second filament/extruder via a Bambu `paint_color`
    # attribute. The band z is measured in PART z (the body base sits at
    # `base_height`, the wall top at `total_height`). `color_band_start` is the
    # z of the band bottom; leave it ``None`` to AUTO-position the band inside
    # the wall (centered in the wall span, clamped to fit) so it "just works" on
    # any bin height. Pass an explicit value to override.
    color_band_enabled: bool = False
    color_band_start: float | None = None  # z of band bottom, mm; None = auto
    color_band_height: float = 5.0   # band thickness, mm
    color_band_extruder: int = 2     # filament/extruder painted onto the band
    # Which region `--3mf-paint` colors. "lip" (the DEFAULT) paints the
    # stacking lip -- the top rim, the last region printed -- for a clean
    # two-tone "black body, colored rim" with a single color change near the
    # top. "band" paints the arbitrary mid-wall horizontal band described by the
    # `color_band_*` fields above (the explicit opt-in). Both modes assign the
    # painted faces to `color_band_extruder`.
    paint_mode: str = "lip"          # "lip" (default) or "band"
    profile: GridfinityProfile = GridfinityProfile()

    def __post_init__(self) -> None:
        if self.grid_x < 1 or self.grid_y < 1:
            raise ValueError("grid dimensions must be at least 1x1")
        if self.height_units < 1:
            raise ValueError("height_units must be at least 1")
        if self.pitch <= 0:
            raise ValueError("pitch must be positive")
        if self.wall <= 0:
            raise ValueError("wall must be positive")
        if self.floor < 0:
            raise ValueError("floor cannot be negative")
        if self.corner_radius < 0:
            raise ValueError("corner radius cannot be negative")
        # A fillet can only remove material inside the footprint; a radius at or
        # beyond half the shorter side would consume the whole edge.
        if 2 * self.corner_radius >= min(self.width, self.length):
            raise ValueError("corner radius too large for footprint")
        if self.foot_clearance < 0:
            raise ValueError("foot clearance cannot be negative")
        if self.lip_clearance < 0:
            raise ValueError("lip clearance cannot be negative")
        # The resolved lip wall (derived from the socket, or the override) must
        # be positive. An over-large override that collapses the rim is caught
        # by the seat/mouth checks below.
        if self.resolved_lip_wall <= 0:
            raise ValueError("lip wall must be positive")
        for name in ("lip_mouth_inset", "lip_lead_h", "lip_mouth_h"):
            if getattr(self, name) <= 0:
                raise ValueError(f"{name} must be positive")
        if self.base_overlap < 0:
            raise ValueError("base overlap cannot be negative")
        if self.base_overlap >= self.profile.total_height:
            raise ValueError(
                "base overlap must be less than the profile height"
            )
        if 2 * self.wall >= min(self.width, self.length):
            raise ValueError("wall too thick; no interior left")
        if self.inner_width <= 0 or self.inner_length <= 0:
            raise ValueError("wall too thick; no interior left")
        # The floor slab sits on top of the feet, inside the body stack
        # (z = base_height .. base_height + floor). It must leave usable body
        # above it, so floor must be strictly less than the body height.
        if self.floor >= self.body_height:
            raise ValueError("floor must be less than the body height")
        if self.foot_clearance * 2 >= self.profile.bottom_opening:
            raise ValueError("foot clearance too large; foot collapses")
        if self.stacking_lip:
            # The lip steps in from the body interior to the measured seat
            # opening, then flares out to the mouth at the top face. Guard,
            # per axis and inline (arithmetic only, no geometry render):
            #   (a) seat opening stays positive,
            #   (b) the mouth is wider than the seat (a real upward flare),
            #   (c) the straight seat run is non-negative.
            seat_w = self.inner_width - 2 * self.lip_seat_step     # 37.70
            seat_l = self.inner_length - 2 * self.lip_seat_step    # 37.70
            mouth_w = self.width - 2 * self.lip_mouth_inset        # 39.90
            mouth_l = self.length - 2 * self.lip_mouth_inset       # 39.90
            if min(seat_w, seat_l) <= 0:
                raise ValueError("wall too thin for stacking lip")
            if mouth_w <= seat_w or mouth_l <= seat_l:
                raise ValueError("stacking lip has no flare (mouth <= seat)")
            if self.lip_h - self.lip_lead_h - self.lip_mouth_h < -1e-9:
                raise ValueError("stacking lip has no seat run")
        if self.paint_mode not in ("lip", "band"):
            raise ValueError("paint_mode must be 'lip' or 'band'")
        if self.color_band_extruder < 2:
            raise ValueError("color band extruder must be >= 2")
        # Only validate the mid-wall band geometry when it is actually used --
        # i.e. the painted export is on AND band mode is selected. Lip mode
        # needs no band geometry (it paints the rim), so a lip-mode export must
        # never be rejected by band checks. The disabled defaults never reach
        # here either.
        if self.color_band_enabled and self.paint_mode == "band":
            if self.color_band_height <= 0:
                raise ValueError("color band height must be positive")
            lo, hi = self.base_height, self.total_height
            # The band itself must fit within the wall span regardless of where
            # it is placed; auto-positioning can only slide it, not shrink it.
            if self.color_band_height > (hi - lo) + 1e-9:
                raise ValueError("color band taller than the bin wall")
            start = self.resolved_color_band_start
            if start < lo - 1e-9 or start + self.color_band_height > hi + 1e-9:
                raise ValueError("color band outside the bin wall z-range")

    @property
    def foot_ref_half(self) -> float:
        """Reference half-width the foot corners are concentric about, mm.

        The foot flares to its widest at the top plane (buried in the body),
        where its corner should match the body's ``corner_radius``. Using that
        widest foot half-width as the concentric reference keeps every foot's
        corner center at ``foot_ref_half - corner_radius`` from the foot center
        -- the same place the body corner's arc center sits above it -- for ANY
        grid size (the foot sits on the pitch lattice, not the undersized
        footprint). So each foot's rounded corners line up vertically with the
        body/socket corner directly above and the transition closes gap-free.
        """
        top_size = self.profile.foot_planes(self.foot_clearance)[-1].size
        return top_size / 2.0

    @property
    def foot_straight_opening(self) -> float:
        """Outer size of the foot's straight seating section, mm.

        The socket's straight seat (``top_opening``) minus the foot clearance on
        each side = ``37.7 - 0.5 = 37.20`` for the defaults. This is the foot's
        actual contact width where it seats in a plate socket or another bin's
        lip seat.
        """
        return self.profile.top_opening - 2 * self.foot_clearance

    @property
    def lip_seat_opening(self) -> float:
        """Inner seat opening of the stacking lip, mm.

        Tied to the shared socket and the live ``lip_clearance`` so bin-in-bin
        fit matches bin-in-plate fit by construction:
        ``foot_straight_opening + 2*lip_clearance = 37.20 + 0.50 = 37.70`` --
        the same 37.70 as the baseplate socket seat. A stacked bin's foot
        (37.20 straight) drops onto this seat with 0.25 mm/side clearance.
        """
        return self.foot_straight_opening + 2 * self.lip_clearance

    @property
    def _cell_inner(self) -> float:
        """Interior opening of a SINGLE cell, mm.

        The per-cell footprint is ``pitch - 0.5`` (the same ``N*pitch - 0.5``
        rule at N=1), so one cell's interior is ``pitch - 0.5 - 2*wall`` =
        ``42 - 0.5 - 2.4 = 39.10``. The lip seat step is keyed off this so it is
        the SAME per side on every axis and every grid size (not re-derived from
        the wide ``inner_width`` of a multi-cell bin).
        """
        return self.pitch - 0.5 - 2 * self.wall

    @property
    def lip_seat_step(self) -> float:
        """Per-side inward step from the body interior to the lip seat, mm.

        ``(cell_inner - lip_seat_opening)/2`` = ``(39.10 - 37.70)/2 = 0.70``.
        Grid-independent: both axes step in by this same amount, so a 1x1 has
        ``seat_w == seat_l`` and a 1x2 short-axis seat is
        ``inner_length - 2*lip_seat_step`` (never ~42 -- the old single-socket
        bug).
        """
        return (self._cell_inner - self.lip_seat_opening) / 2.0

    @property
    def lip_seat_run(self) -> float:
        """Straight seat run of the lip, mm (read-back of ``LIP_SEAT_RUN``).

        Derived as ``lip_h - lip_lead_h - lip_mouth_h`` so it reconciles with
        the measured segments (1.90 for the defaults); the authoritative value
        is the ``LIP_SEAT_RUN`` class constant.
        """
        return self.lip_h - self.lip_lead_h - self.lip_mouth_h

    @property
    def resolved_lip_wall(self) -> float:
        """The stacking-lip rim wall, resolving ``None`` to the derived value.

        When ``lip_wall`` is ``None`` (the default) the rim wall falls out of
        the shared socket, keyed off a SINGLE cell so it is grid-independent:
        ``(cell_footprint - lip_seat_opening)/2 = (41.5 - 37.70)/2 = 1.90``
        (``cell_footprint = pitch - 0.5``). An explicit value overrides. All lip
        geometry and corner math reads this, never the raw ``lip_wall`` field.
        No cycle: ``lip_seat_opening`` derives from the socket + clearance,
        independent of ``lip_wall``.
        """
        if self.lip_wall is None:
            return (self.pitch - 0.5 - self.lip_seat_opening) / 2.0
        return self.lip_wall

    def lip_planes(self) -> tuple[tuple[float, float, float], ...]:
        """Ordered ``(z, full_width, full_length)`` from the lip base upward.

        ``z`` is LIP-LOCAL (0 at the lip base = world z=``total_height``); the
        feature offsets by ``total_height`` when building. Numeric values shown
        for the 1x1 default (width == length == 41.5):

            * z0.00 opening 39.10 (= ``inner_width``): continuous with the body
              cavity -- no downward ledge,
            * z0.70 opening 37.70: end of the self-supporting lead-in,
            * z2.60 opening 37.70: top of the straight seat run,
            * z3.80 opening 39.90: flared mouth at the top face.

        Seats are per-axis: ``seat_w == seat_l`` for a square 1x1, while a 1x2
        short-axis seat is ``inner_length - 2*lip_seat_step``. ``lead_h`` is
        clamped to ``max(lip_lead_h, lip_seat_step)`` so the lead-in underside
        never exceeds 45 deg (a no-op at the measured defaults).
        """
        inner_w, inner_l = self.inner_width, self.inner_length               # 39.10
        seat_w = self.inner_width - 2 * self.lip_seat_step                   # 37.70
        seat_l = self.inner_length - 2 * self.lip_seat_step                  # 37.70 (per-axis: inner_length - 2*step)
        mouth_w = self.width - 2 * self.lip_mouth_inset                      # 39.90
        mouth_l = self.length - 2 * self.lip_mouth_inset                     # 39.90
        lead_h = max(self.lip_lead_h, self.lip_seat_step)                    # 0.70 (>=45deg guard)
        seat_top = lead_h + self.LIP_SEAT_RUN                                # 0.70 + 1.90 = 2.60
        return (
            (0.00, inner_w, inner_l),
            (lead_h, seat_w, seat_l),
            (seat_top, seat_w, seat_l),
            (self.lip_h, mouth_w, mouth_l),
        )

    def interior_corner_radius(self, inset: float, opening: float) -> float:
        """Radius for an interior opening inset ``inset`` per side, mm.

        The interior opening corners are CONCENTRIC with the body's rounded
        outer corners (the single ``corner_radius`` reference -- DRY, no second
        radius). An outer corner of radius ``corner_radius`` on the footprint
        half-size ``H`` has its arc center at ``H - corner_radius`` from the
        bin center. An interior opening is inset ``inset`` per side, so its
        half-size is ``H - inset``; sharing the same corner center means::

            (H - inset) - r == H - corner_radius

        so ``r = corner_radius - inset``. That keeps a uniform wall thickness
        wrapping the rounded corner (the outer and inner arcs are concentric),
        and lands around ~2 mm for the default wall/rim. Clamped to
        ``[0, opening/2]``: a sharp corner where the inset would drive it
        negative, never larger than half the opening. This is the interior
        analogue of :meth:`foot_corner_radius` (same concentric-corner thinking).
        """
        if self.corner_radius <= 0:
            return 0.0
        r = self.corner_radius - inset
        return max(0.0, min(r, opening / 2.0))

    @property
    def cavity_corner_radius(self) -> float:
        """Interior corner radius of the hollow cavity, mm.

        The cavity is inset ``wall`` per side from the outer footprint, so its
        rounded corners are ``corner_radius - wall`` (concentric with the outer
        corners). Derived, not a new constant.
        """
        return self.interior_corner_radius(self.wall, min(self.inner_width, self.inner_length))

    def foot_corner_radius(self, foot_size: float) -> float:
        """Corner radius for a foot cross-section of width ``foot_size``, mm.

        The foot's rounded corners are CONCENTRIC with the body's rounded
        corners (the single ``corner_radius`` reference -- DRY, no second
        radius). A corner of radius ``r`` on a square of half-size ``h`` has its
        arc center at ``h - r`` from the foot center; the widest foot plane
        matches the body, so its corner center sits at
        ``foot_ref_half - corner_radius``. Rounding every foot plane about that
        same center means::

            foot_half - r == foot_ref_half - corner_radius

        so ``r = corner_radius - (foot_ref_half - foot_half)``. The radius
        therefore tapers up the foot -- smaller where the foot is narrow near
        the base, approaching ``corner_radius`` where the foot flares to the
        body width -- and every level stays vertically aligned with the
        body/socket corner so the foot-to-body transition closes with no open
        sliver. Clamped to ``[0, foot_half]``: a sharp corner where the taper
        would go negative, never larger than the half-width.
        """
        if self.corner_radius <= 0:
            return 0.0
        foot_half = foot_size / 2.0
        r = self.corner_radius - (self.foot_ref_half - foot_half)
        return max(0.0, min(r, foot_half))

    @property
    def base_height(self) -> float:
        """Height of the exposed foot that plugs into the socket, mm.

        The foot is lofted over the full ``profile.total_height``; its top
        ``base_overlap`` is buried inside the body, so only this much protrudes.
        """
        return self.profile.total_height - self.base_overlap

    @property
    def body_height(self) -> float:
        """The usable body height (the Gridfinity height units), mm."""
        return self.height_units * self.HEIGHT_UNIT

    @property
    def total_height(self) -> float:
        """Top-of-body z (excludes the additive lip), mm."""
        return self.base_height + self.body_height

    @property
    def lip_h(self) -> float:
        """Height of the additive stacking lip (0 when disabled), mm.

        The lip is the measured sum of its three segments: a self-supporting
        lead-in (``lip_lead_h``), the straight seat run (``LIP_SEAT_RUN``), and
        the mouth flare (``lip_mouth_h``) = ``0.70 + 1.90 + 1.20 = 3.80``. The
        lead-in makes the lip underside self-supporting (<=45 deg) instead of a
        flat downward-facing ledge, so it prints clean without support. The
        body-below-seam plane (``total_height``) is unchanged, so ``build_split``
        still splits there and the lip stays purely additive above it.
        """
        if not self.stacking_lip:
            return 0.0
        return self.lip_lead_h + self.LIP_SEAT_RUN + self.lip_mouth_h

    @property
    def resolved_color_band_start(self) -> float:
        """Z of the band bottom, resolving ``None`` to an auto position, mm.

        When ``color_band_start`` is given, it is used verbatim. When it is
        ``None`` (the default), the band is centered within the wall span
        (``base_height .. total_height``) and clamped so it stays inside the
        wall -- so a painted band "just works" on any bin height without the
        caller computing a start that fits. A band taller than the wall is
        rejected in ``__post_init__`` before this is consulted for export.
        """
        if self.color_band_start is not None:
            return self.color_band_start
        lo, hi = self.base_height, self.total_height
        centered = lo + (hi - lo - self.color_band_height) / 2.0
        # Clamp into the wall span (no-op once the band fits, which validation
        # guarantees for the enabled case).
        return max(lo, min(centered, hi - self.color_band_height))

    @property
    def color_band_top(self) -> float:
        """Z of the band's top edge (resolved start + band height), mm (part coords)."""
        return self.resolved_color_band_start + self.color_band_height

    @property
    def lip_paint_bottom(self) -> float:
        """Z at/above which faces are the stacking lip, mm (part coords).

        The single lip/body seam plane: the body wall spans
        ``base_height .. total_height`` and the stacking lip spans
        ``total_height .. overall_height``, so faces with z at or above
        ``total_height`` are the lip. Lip-mode painting slices the mesh at this
        one plane and paints every face at or above it.
        """
        return self.total_height

    @property
    def overall_height(self) -> float:
        """Actual top-of-part z a mesh measures (body + lip), mm.

        The lip grows upward from ``total_height`` by ``lip_h`` (the measured
        lip height), so the body below the ``z=total_height`` mating plane is
        unchanged and ``build_split`` still splits there.
        """
        return self.total_height + self.lip_h

    @property
    def width(self) -> float:
        return self.grid_x * self.pitch - 0.5

    @property
    def length(self) -> float:
        return self.grid_y * self.pitch - 0.5

    @property
    def inner_width(self) -> float:
        return self.width - 2 * self.wall

    @property
    def inner_length(self) -> float:
        return self.length - 2 * self.wall

    @property
    def cavity_bottom(self) -> float:
        """Z where the hollow interior starts.

        The hollow is cut out of the full-width body, which spans
        ``base_height .. total_height``. The cut starts a floor slab's thickness
        above the top of the feet, so a continuous full-footprint floor slab
        (``base_height .. base_height + floor``) is left solid, bridging every
        cell into one piece -- there is no open channel between adjacent feet.

        For ``floor == 0`` (open bottom) the cut starts right at ``base_height``,
        so no slab is left and the interior stays open down onto the feet, which
        is the intended open-bottom behaviour. Starting no lower than
        ``base_height`` also means the cut never punches through the narrower
        foot side walls (which would leave a non-manifold base).
        """
        return self.base_height + self.floor


# Fit presets: a measured per-side pocket clearance (mm) for each named fit,
# mirroring the subjective "snug with tolerance" language of the design doc.
# ``snug`` holds the item firmly, ``normal`` (the default) drops in and is easy
# to grab, ``loose`` is very forgiving. ``HolderConfig.resolved_clearance``
# reads this (or an explicit override), the same way ``resolved_lip_wall``
# resolves the lip rim wall.
FIT_PRESETS = {"snug": 0.25, "normal": 0.40, "loose": 0.60}


@dataclass(frozen=True)
class HolderConfig:
    """A generic pocket-holder bin: a bin whose interior is a pocket grid.

    The holder is a normal :class:`BinConfig` bin (same footprint, foot, floor,
    and optional stacking lip) whose hollow interior is carved into an R x C
    array of identical pockets, each sized to one measured item plus a per-side
    fit clearance. "Hold the items directly" (many pockets) and "hold another
    container" (one big loose pocket, R=C=1) are the same engine at different
    pocket counts.

    Composition over inheritance: the holder HOLDS a validated ``bin``
    :class:`BinConfig` (a complete value object whose own tests must stay green)
    and adds the pocket fields. The handful of bin properties the geometry and
    exporter read are re-exposed here by delegating to ``self.bin``, so callers
    get one validated object.

    The pocket model (the crux -- snug WITH tolerance):

    * **Nominal item size** is what the user measures (outer ``item_w`` x
      ``item_d`` for ``rect``; ``item_dia`` for ``round``).
    * **Pocket size = nominal + 2 x clearance** (clearance per side), resolved
      from the ``fit`` preset or an explicit ``fit_clearance`` override.
    * **Pocket corner radius** rounds a rectangular pocket's internal corners
      so a boxy item is not fighting a sharp corner and the pocket prints clean.
    * **Round pockets** are a plain vertical cylinder cut (prints round, no
      teardrop needed -- the cavity opens upward).

    Layout (the single source of truth, pure arithmetic -- NO CadQuery):
    the interior opening per axis is the bin's inner opening; given a pocket
    footprint and an inter-pocket ``pocket_wall``::

        cols = floor((interior_w + pocket_wall) / (pocket_w + pocket_wall))
        rows = floor((interior_l + pocket_wall) / (pocket_d + pocket_wall))

    Explicit ``rows`` / ``cols`` override the derived counts (the fit-count
    driver). Leftover margin (what does not divide evenly) is, by default, split
    symmetrically when ``center_grid`` is on; ``--pack`` pushes the block to a
    corner so the leftover is one contiguous open strip.

    Depth never breaches the floor: a pocket's floor is clamped to
    ``cavity_bottom = base_height + floor`` -- the same rule the hollow body
    already uses.
    """

    bin: BinConfig = BinConfig()
    pocket_shape: str = "rect"           # 'rect' or 'round'
    item_w: float | None = None          # rect item width, mm
    item_d: float | None = None          # rect item depth, mm
    item_dia: float | None = None        # round item diameter, mm
    item_height: float | None = None     # item height, mm (with proud -> depth)
    # Pocket orientation: 'flat' (the default -- the item lies down, the current
    # behavior) or 'upright' (the item stands on edge in a thin rounded-rect
    # slot). Upright needs the thin axis measured via ``item_thickness``.
    orientation: str = "flat"            # 'flat' or 'upright'
    item_thickness: float | None = None  # thin-axis thickness for upright, mm
    fit: str = "normal"                  # 'snug' / 'normal' / 'loose' preset
    fit_clearance: float | None = None   # explicit per-side clearance, mm
    pocket_wall: float = 1.2             # rib thickness between pockets, mm
    pocket_corner_radius: float = 1.0    # rect pocket internal corner radius, mm
    pocket_depth: float | None = None    # explicit cavity depth, mm
    proud: float = 6.0                   # mm the item stands above the wall
    center_grid: bool = True             # center the grid; False = corner-pack
    # Explicit layout drivers (fit-count). ``rows`` / ``cols`` override the
    # derived counts; ``count`` is resolved by the generator into a bin size and
    # is recorded here for the summary.
    count: int | None = None
    rows: int | None = None
    cols: int | None = None

    def __post_init__(self) -> None:
        if self.pocket_shape not in ("rect", "round"):
            raise ValueError("pocket_shape must be 'rect' or 'round'")
        if self.fit not in FIT_PRESETS:
            raise ValueError("fit must be 'snug', 'normal' or 'loose'")
        if self.orientation not in ("flat", "upright"):
            raise ValueError("orientation must be 'flat' or 'upright'")
        # Upright stands the item on edge in a thin slot, so the thin axis
        # (``item_thickness``) is required and must be positive. Flat never
        # reads it, so flat with item_thickness None stays valid.
        if self.orientation == "upright":
            if self.item_thickness is None or self.item_thickness <= 0:
                raise ValueError(
                    "upright orientation needs item_thickness > 0"
                )
        # Exactly one item-size set for the shape: rect needs w AND d and must
        # NOT be given a diameter; round needs a diameter and must NOT be given
        # w/d. (The CLI precheck guards this too; validating here keeps the
        # config a self-contained value object.)
        if self.pocket_shape == "rect":
            if self.item_w is None or self.item_d is None:
                raise ValueError(
                    "rect pockets need item_w and item_d (give item_dia for round)"
                )
            if self.item_dia is not None:
                raise ValueError(
                    "rect pockets take item_w+item_d, not item_dia"
                )
        else:  # round
            if self.item_dia is None:
                raise ValueError(
                    "round pockets need item_dia (give item_w+item_d for rect)"
                )
            if self.item_w is not None or self.item_d is not None:
                raise ValueError(
                    "round pockets take item_dia, not item_w+item_d"
                )
        if self.resolved_clearance < 0:
            raise ValueError("fit clearance cannot be negative")
        if self.pocket_wall < 0:
            raise ValueError("pocket wall cannot be negative")
        if self.pocket_corner_radius < 0:
            raise ValueError("pocket corner radius cannot be negative")
        if self.proud < 0:
            raise ValueError("proud cannot be negative")
        for name in ("item_w", "item_d", "item_dia", "item_height",
                     "item_thickness"):
            value = getattr(self, name)
            if value is not None and value <= 0:
                raise ValueError(f"{name} must be positive")
        for name in ("rows", "cols", "count"):
            value = getattr(self, name)
            if value is not None and value < 1:
                raise ValueError(f"{name} must be at least 1")
        # A single pocket must fit the interior on both axes.
        if self.pocket_w > self.interior_w or self.pocket_d > self.interior_l:
            raise ValueError("pocket wider than interior")
        # At least one pocket must fit.
        if self.pocket_count < 1:
            raise ValueError("no pockets fit the interior")
        # The pocket depth must be positive and never breach the floor.
        if self.resolved_pocket_depth <= 0:
            raise ValueError("pocket depth must be positive")
        if self.resolved_pocket_depth > self.available_depth + 1e-9:
            raise ValueError("pocket deeper than interior; would breach the floor")

    # --- fit resolution (mirrors resolved_lip_wall) ------------------------

    @property
    def resolved_clearance(self) -> float:
        """Per-side pocket clearance, mm.

        The explicit ``fit_clearance`` wins; otherwise the ``fit`` preset maps
        to mm via :data:`FIT_PRESETS`. Mirrors ``BinConfig.resolved_lip_wall``:
        geometry reads this, never the raw preset/override fields.
        """
        if self.fit_clearance is not None:
            return self.fit_clearance
        return FIT_PRESETS[self.fit]

    # --- pocket footprint --------------------------------------------------

    @property
    def pocket_dia(self) -> float:
        """Round pocket diameter = item diameter + 2 x clearance, mm.

        Only meaningful for ``round`` pockets; raises for ``rect`` (no diameter).
        """
        if self.pocket_shape != "round":
            raise ValueError("pocket_dia is only defined for round pockets")
        return self.item_dia + 2 * self.resolved_clearance

    @property
    def pocket_w(self) -> float:
        """Pocket footprint width (across X), mm.

        Flat (the default, current behavior EXACTLY): rect is
        ``item_w + 2 x clearance``; round is the pocket diameter (a round pocket
        has a square footprint for layout -- width == depth == diameter).

        Upright (R2): the item stands on edge in a thin slot whose THIN axis is
        always across X, so ``pocket_w = item_thickness + 2 x clearance`` for
        both shapes -- the standing item is only as wide as its thickness.
        """
        if self.orientation == "upright":
            return self.item_thickness + 2 * self.resolved_clearance
        if self.pocket_shape == "round":
            return self.pocket_dia
        return self.item_w + 2 * self.resolved_clearance

    @property
    def pocket_d(self) -> float:
        """Pocket footprint depth (along Y), mm (see :meth:`pocket_w`).

        Flat: rect is ``item_d + 2 x clearance``; round is the pocket diameter.

        Upright (R2): the LONG axis of the on-edge face lies horizontal along Y
        -- ``item_dia + 2 x clearance`` for a round disc, ``item_w + 2 x
        clearance`` for a rect card (R4: ``item_w`` is the broad face width
        lying horizontal).
        """
        if self.orientation == "upright":
            if self.pocket_shape == "round":
                return self.item_dia + 2 * self.resolved_clearance
            return self.item_w + 2 * self.resolved_clearance
        if self.pocket_shape == "round":
            return self.pocket_dia
        return self.item_d + 2 * self.resolved_clearance

    @property
    def standing_dim(self) -> float:
        """Vertical dimension when upright (the item's standing height), mm (R1).

        Round discs stand on their diameter (``item_dia``); rect cards stand on
        ``item_d`` (R4: ``item_d`` is the axis that stands vertical, the slot
        depth). Meaningful only for upright orientation; used by the upright
        depth rule and the CLI standing-dimension unit auto-fit.
        """
        if self.pocket_shape == "round":
            return self.item_dia
        return self.item_d

    # --- interior (delegates to the bin) -----------------------------------

    @property
    def interior_w(self) -> float:
        """Interior opening along X (the bin inner width), mm."""
        return self.bin.inner_width

    @property
    def interior_l(self) -> float:
        """Interior opening along Y (the bin inner length), mm."""
        return self.bin.inner_length

    # --- layout math (the single source of truth, no CadQuery) -------------

    @property
    def grid_cols(self) -> int:
        """Pockets across X.

        The doc formula ``floor((interior_w + pocket_wall)/(pocket_w +
        pocket_wall))``, overridden by an explicit ``cols`` when given. Floored
        at 0 so a too-wide pocket (caught in validation) never reports negative.
        """
        if self.cols is not None:
            return self.cols
        pitch = self.pocket_w + self.pocket_wall
        if pitch <= 0:
            return 0
        return max(0, int((self.interior_w + self.pocket_wall) / pitch + 1e-9))

    @property
    def grid_rows(self) -> int:
        """Pockets along Y (see :meth:`grid_cols`), overridden by ``rows``."""
        if self.rows is not None:
            return self.rows
        pitch = self.pocket_d + self.pocket_wall
        if pitch <= 0:
            return 0
        return max(0, int((self.interior_l + self.pocket_wall) / pitch + 1e-9))

    @property
    def pocket_pitch_x(self) -> float:
        """Center-to-center pocket spacing along X (pocket_w + pocket_wall), mm."""
        return self.pocket_w + self.pocket_wall

    @property
    def pocket_pitch_y(self) -> float:
        """Center-to-center pocket spacing along Y (pocket_d + pocket_wall), mm."""
        return self.pocket_d + self.pocket_wall

    @property
    def pocket_count(self) -> int:
        """Total pockets in the grid (rows x cols)."""
        return self.grid_rows * self.grid_cols

    @property
    def leftover_x(self) -> float:
        """Interior margin along X not consumed by the pocket block, mm.

        ``interior_w - (cols * pocket_w + (cols - 1) * pocket_wall)`` -- the
        "bonus" open space left over once the whole-pocket block is placed.
        """
        cols = self.grid_cols
        if cols < 1:
            return self.interior_w
        block = cols * self.pocket_w + (cols - 1) * self.pocket_wall
        return self.interior_w - block

    @property
    def leftover_y(self) -> float:
        """Interior margin along Y not consumed by the pocket block, mm."""
        rows = self.grid_rows
        if rows < 1:
            return self.interior_l
        block = rows * self.pocket_d + (rows - 1) * self.pocket_wall
        return self.interior_l - block

    # --- depth -------------------------------------------------------------

    @property
    def available_depth(self) -> float:
        """Usable pocket depth above the cavity floor, mm.

        The span between the interior floor (``cavity_bottom``) and the top of
        the body (``total_height``); a pocket deeper than this would breach the
        foot/floor, so the resolved depth is clamped to it.
        """
        return self.bin.total_height - self.bin.cavity_bottom

    @property
    def resolved_pocket_depth(self) -> float:
        """Cavity depth cut down from the top of the body interior, mm.

        An explicit ``pocket_depth`` always wins and is used verbatim (so an
        over-deep value is caught by the floor-breach guard in ``__post_init__``
        rather than silently shrunk), for both orientations.

        Flat (current behavior): else if ``item_height`` is given the depth is
        ``item_height - proud`` (so the item stands ``proud`` mm above the
        wall), clamped to the available depth because the units auto-fit already
        sizes the bin to the item; else the full available depth (pockets go to
        the floor).

        Upright (R3): the standing item is sunk by its STANDING dimension, so
        depth is ``standing_dim - proud`` clamped to the available depth.
        ``item_height`` is irrelevant to an upright pocket -- the item lies on
        edge, so its vertical extent is the standing dimension, not its height.
        """
        if self.pocket_depth is not None:
            return self.pocket_depth
        if self.orientation == "upright":
            return min(self.standing_dim - self.proud, self.available_depth)
        if self.item_height is not None:
            return min(self.item_height - self.proud, self.available_depth)
        return self.available_depth

    # --- bin delegation (the properties geometry/exporter read) ------------

    @property
    def width(self) -> float:
        return self.bin.width

    @property
    def length(self) -> float:
        return self.bin.length

    @property
    def cavity_bottom(self) -> float:
        return self.bin.cavity_bottom

    @property
    def total_height(self) -> float:
        return self.bin.total_height


# ---------------------------------------------------------------------------
# Can-storage dispenser configs (§B of docs/features/can-storage.md)
# ---------------------------------------------------------------------------

MM_PER_INCH = 25.4

# Front-lip height rule (see docs/features/can-storage.md "Front lip / stop").
# ``front_lip_z = clamp(can_dia * LIP_FRACTION, LIP_MIN, can_dia * LIP_MAX_FRACTION)``.
# LIP_FRACTION is 20 % of the can diameter (0.4 x the radius): a resting can
# only climbs a lip of height h once the floor slope passes
# arccos(1 - h / r) = arccos(0.6) ~= 53 deg, far above the 3 deg default and
# the 30 deg max slope, so it retains. It was 0.30, which (with the roof) left
# less than a can diameter of opening over the lip, so the can could not be
# lifted out (the user's 1/4-scale test-can print); then 0.15 (~45 deg), which
# with the taller shelf let the test can roll out too easily, so it was raised
# to 0.20 (user-approved). The front-opening invariant below still grows the
# shelf if the taller lip would leave too small an opening. LIP_MIN keeps a
# small can's lip printable/functional; LIP_MAX_FRACTION caps the lip at the
# can radius. Named so a reader can tell them from arbitrary magic numbers.
LIP_FRACTION = 0.20
LIP_MIN = 6.0
LIP_MAX_FRACTION = 0.5
# The front opening (lip top -> lowest solid above it) must clear the can plus
# its fit clearance by at least this much, mm, at any --scale (not scaled), so
# a can lifts over the lip and slides out the front. The shelf auto-grows by
# the shortfall otherwise. See can-storage.md "Front opening".
FRONT_OPENING_MARGIN = 1.0
# Lane padding (--lane-padding), mm per side at FULL size: a design allowance
# for dented / bulged cans so a deformed can does not jam. Separate from the
# fit clearance: it scales truly with --scale (no printable-minimum clamp),
# while the fit clearance is printer tolerance and stays full-size. Added on
# both sides of the lane width and once above the can (lane_bore); never on
# the roll axis (pitch_x). Capped at LANE_PADDING_MAX_FRACTION x can_dia.
# See can-storage.md "Lane padding (--lane-padding)".
LANE_PADDING_DEFAULT = 1.5
LANE_PADDING_MAX_FRACTION = 0.25

# Stack registration lip height cap, mm: ``stack_lip = min(STACK_LIP_MAX, wall)``.
STACK_LIP_MAX = 3.0

# One grammar, no ambiguity: an optional sign, then EITHER a decimal number
# optionally followed by a fraction (a mixed number like ``19 1/2`` or
# ``19-1/2``) OR a bare fraction (``1/2``), optional internal whitespace, then an
# OPTIONAL unit that is either ``in`` (any case) or a literal double-quote.
# Anything else is rejected. The whole/fraction separator (space or hyphen) is
# mandatory so ``191/2`` is never silently read as ``19 1/2``.
_LENGTH_RE = re.compile(
    r'^(?P<sign>[+-])?'
    r'(?:(?P<whole>\d+(?:\.\d+)?)'
    r'(?:(?:\s+|\s*-\s*)(?P<num>\d+)\s*/\s*(?P<den>\d+))?'
    r'|(?P<fnum>\d+)\s*/\s*(?P<fden>\d+))'
    r'\s*(?P<unit>in|")?$',
    re.IGNORECASE,
)


def _length_error(flag: str, text) -> ValueError:
    return ValueError(
        "{}: cannot parse {!r} as a length (use mm like 406.4 or inches like "
        '16in / 16" / 19 1/2in)'.format(flag, text)
    )


def parse_length_mm(text: "str | float", flag: str = "--total-length") -> float:
    """Parse a length to mm. Bare number -> mm; inches ('in' / '"') -> x25.4.

    ``bool`` is rejected up front (it subclasses ``int``) before the numeric
    branch. BOTH input paths funnel through ONE positivity gate before
    returning: a non-bool ``int``/``float`` is taken as mm verbatim
    (``float(text)``); a ``str`` is matched by :data:`_LENGTH_RE` after
    ``strip()``, with an ``in``/``"`` unit multiplying by 25.4 and no unit
    meaning mm. Mixed fractions (``19 1/2in``, ``25-6/16"``) and bare fractions
    (``3/8in``) are accepted -- tape-measure readings. The candidate is returned
    only when it is strictly positive, so a numeric ``0`` / ``-5.0`` is rejected
    on the SAME check as the string forms ``"0"`` / ``"-5in"``. Any string that
    does not match the grammar (``16mm``, ``16 cm``, ``abc``, an empty string)
    or has a zero denominator also raises ``ValueError``. ``flag`` names the
    option in the error message.
    """
    if isinstance(text, bool):
        raise _length_error(flag, text)
    if isinstance(text, (int, float)):
        candidate = float(text)
    elif isinstance(text, str):
        match = _LENGTH_RE.match(text.strip())
        if match is None:
            raise _length_error(flag, text)
        if match.group("fnum") is not None:
            num, den = int(match.group("fnum")), int(match.group("fden"))
            if den == 0:
                raise _length_error(flag, text)
            candidate = num / den
        else:
            candidate = float(match.group("whole"))
            if match.group("num") is not None:
                den = int(match.group("den"))
                if den == 0:
                    raise _length_error(flag, text)
                candidate += int(match.group("num")) / den
        if match.group("sign") == "-":
            candidate = -candidate
        if match.group("unit") is not None:
            candidate *= MM_PER_INCH
    else:
        raise _length_error(flag, text)
    if candidate > 0:
        return candidate
    raise _length_error(flag, text)


@dataclass(frozen=True)
class PlateConfig:
    """Printer bed geometry: the usable build area after a keep-out margin.

    ``usable_x`` / ``usable_y`` / ``usable_min`` are real, order-independent
    derived properties (``__post_init__`` references ``usable_min``); a frozen
    dataclass computing them on read is fine.
    """

    width: float = 256.0    # bed X, mm (Bambu Lab P1S)
    depth: float = 256.0    # bed Y, mm
    margin: float = 10.0    # keep-out per side, mm

    def __post_init__(self) -> None:
        if self.width <= 0 or self.depth <= 0:
            raise ValueError("plate dimensions must be positive")
        if self.margin < 0:
            raise ValueError("plate margin cannot be negative")
        if self.usable_min <= 0:
            raise ValueError("plate margin too large; no usable bed left")

    @property
    def usable_x(self) -> float:
        return self.width - 2 * self.margin

    @property
    def usable_y(self) -> float:
        return self.depth - 2 * self.margin

    @property
    def usable_min(self) -> float:
        return min(self.usable_x, self.usable_y)


@dataclass(frozen=True)
class CanJointConfig:
    """Segment-to-segment joint, reusing the dovetail vocabulary.

    The joint reuses the existing :class:`ConnectorConfig` dovetail fields and
    adds snap-detent parameters plus a dedicated molded end-cap boss thickness
    (``cap``) that is independent of the thin lane wall -- the dovetail rail /
    socket lives entirely in this boss, not in the lane tube wall.
    """

    connector: ConnectorConfig = ConnectorConfig(
        enabled=True, width=14.0, depth=5.0, flare=2.0, clearance=0.20
    )
    cap: float = 6.0                 # molded end-cap/boss thickness at a mating
                                     # face, mm -- the solid block the dovetail
                                     # is cut into (NOT the lane wall)
    detent_dia: float = 4.0          # snap bump/dimple diameter, mm
    detent_depth: float = 1.0        # how far the bump proud / dimple deep, mm

    def __post_init__(self) -> None:
        if self.cap <= 0:
            raise ValueError("joint cap thickness must be positive")
        if self.detent_dia <= 0:
            raise ValueError("detent diameter must be positive")
        if self.detent_depth <= 0:
            raise ValueError("detent depth must be positive")
        # The dovetail depth must stay WITHIN the molded cap boss so the socket
        # never bites through the cap into the lane bore. A true bound: ``cap``
        # does not contain ``depth``, so this fires for a deep dovetail.
        if self.connector.depth >= self.cap:
            raise ValueError(
                "joint dovetail depth must be less than the joint cap thickness"
            )

    @property
    def length_x(self) -> float:
        """Roll-axis (X) length the joint consumes at ONE segment-to-segment
        seam, mm. Each mating face carries a ``cap``-thick molded boss; the
        dovetail depth lives inside that boss and does not add to it. This is
        the interior-segment joint reserve (one per interior seam end)."""
        return self.cap


@dataclass(frozen=True)
class CanDispenserConfig:
    """Single source of truth for the segmentation + inch-parsing + joint /
    stack geometry math of a gravity can dispenser.

    A frozen dataclass with ``__post_init__`` validation and derived
    ``@property`` values, unit-testable with NO CadQuery. Composes a small
    :class:`PlateConfig` and :class:`CanJointConfig` so each responsibility
    stays isolated and separately testable. Exactly one of ``total_length_mm``
    / ``count`` is the driver; the other is derived.
    """

    can_dia: float                 # can diameter, mm (roll pitch + vertical bore)
    can_length: float              # can length, mm (lane-width axis, Y)
    wall: float = 2.0              # shell / floor wall thickness, mm
    fit: str = "normal"            # snug / normal / loose -> lane + joint clearance
    slope_deg: float = 3.0         # floor slope toward the front, degrees
                                   # (user-approved default; raise if cans stall)
    side_pattern: str = "hex"      # "hex" / "slots" / "solid" side-wall cutout
    # exactly one driver is set by the generator; the other stays None:
    total_length_mm: "float | None" = None   # resolved mm (from parse_length_mm)
    count: "int | None" = None                # capacity target (cans)
    plate: PlateConfig = PlateConfig()
    joint: CanJointConfig = CanJointConfig()
    stack: bool = True             # vertical stacking interface
    gridfinity_base: bool = False  # optional Gridfinity foot/socket base
    finger_cutout: bool = True     # finger windows in both side walls (front)
    finger_depth: "float | None" = None  # notch apex x from the front edge,
                                   # mm (None -> auto: at the lead can's centre)
    print_orientation: str = "on-end"  # "on-end" / "flat" export pose
    test_can: bool = False         # also export a solid test-can cylinder
    lip_height: "float | None" = None  # front lip height, mm (None -> auto:
                                   # the LIP_FRACTION rule)
    lane_padding: float = LANE_PADDING_DEFAULT  # dented-can allowance, mm per
                                   # side (already x S on a scaled config)

    def __post_init__(self) -> None:
        for name in ("can_dia", "can_length", "wall"):
            if getattr(self, name) <= 0:
                raise ValueError(f"{name} must be positive")
        if not self.lane_padding >= 0:
            raise ValueError("--lane-padding must be >= 0 mm")
        pad_max = LANE_PADDING_MAX_FRACTION * self.can_dia
        if self.lane_padding > pad_max + 1e-9:
            raise ValueError(
                f"--lane-padding {self.lane_padding:g} mm is too large for a "
                f"{self.can_dia:g} mm can (max {pad_max:g} mm = "
                f"{LANE_PADDING_MAX_FRACTION:g} x the diameter); lower "
                "--lane-padding"
            )
        if self.lip_height is not None:
            if not self.lip_height > 0:
                raise ValueError("--lip-height must be positive")
            radius = self.can_dia / 2.0
            if self.lip_height >= radius - 1e-9:
                raise ValueError(
                    f"--lip-height {self.lip_height:g} mm must be below the "
                    f"can radius ({radius:g} mm); a taller lip traps the can"
                )
        # A gravity dispenser REQUIRES a positive slope so cans roll; a flat
        # (0 deg) or near-vertical floor is out of scope -> open interval.
        if not (0 < self.slope_deg < 30):
            raise ValueError("slope_deg must be in the open range (0, 30)")
        if self.side_pattern not in ("hex", "slots", "solid"):
            raise ValueError("side_pattern must be 'hex', 'slots' or 'solid'")
        if self.fit not in FIT_PRESETS:
            raise ValueError("fit must be 'snug', 'normal' or 'loose'")
        if self.print_orientation not in ("on-end", "flat"):
            raise ValueError("print_orientation must be 'on-end' or 'flat'")
        # exactly one driver:
        if (self.total_length_mm is None) == (self.count is None):
            raise ValueError(
                "exactly one of total_length_mm / count must be set"
            )
        if self.total_length_mm is not None and self.total_length_mm <= 0:
            raise ValueError("total length must be positive")
        if self.count is not None and self.count < 1:
            raise ValueError("count must be at least 1")
        # The dovetail-depth-vs-cap guard lives on CanJointConfig; do NOT
        # re-check it here (self.joint validated itself first).
        # The lane-width cross-section (Y) must fit the bed, else an oversize
        # can passes every length check yet yields an unprintable shell:
        if self.outer_width > self.plate.usable_y + 1e-9:
            raise ValueError(
                "dispenser cross-section does not fit the plate; reduce the can "
                "size or enlarge the plate"
            )
        # SEPARATE height guard (the height folds in the slope rise, so a steep
        # --slope-deg / long shelf -- not just a big can -- can trip it; name
        # those causes). Checked against shelf_height: every segment of a split
        # shelf is built to that shared flat-top height, so it IS the tallest
        # printed part (== outer_height for a single piece):
        if self.shelf_height > self.plate.usable_min + 1e-9:
            raise ValueError(
                "dispenser too tall for the plate; reduce the can size, lower "
                "--slope-deg, shorten the shelf, or enlarge the plate"
            )
        # at least one segment must physically fit the plate (roll axis) AND
        # hold a can:
        # NOTE (defensively unreachable under the X-frame): any plate too small
        # to hold one can along X also fails the cross-section width guard
        # (outer_width > usable_y) or the height guard (outer_height >
        # usable_min) above, both of which fire FIRST. Because outer_height =
        # 2*wall + can_dia + 2*clearance + lane_padding + slope_rise always
        # exceeds the one-can
        # X threshold (column_reserve_x + pitch_x = 2*wall + can_dia +
        # clearance), no plate reaches cans_per_plate < 1 without first tripping
        # width/height. The check is kept defensively; the CLI test therefore
        # asserts the width/height-guard string (not this one) for a tiny plate.
        if self.cans_per_plate < 1:
            raise ValueError(
                "plate too small for even one can of this size; increase the "
                "plate or reduce the can"
            )
        # every actual segment must hold at least one can after its per-segment
        # (interior) joint reserve -- else the build would emit an empty middle:
        if self.seg_length <= self.joint_reserve_x + self.pitch_x:
            raise ValueError(
                "segment too short to hold a can after the joint reserve; "
                "shorten the shelf or coarsen the plate"
            )
        # the resolved column must hold at least one can after the (once-per-
        # column) end reserve:
        if self.capacity < 1:
            raise ValueError(
                "total length too short to hold even one can after the end "
                "reserve; lengthen the shelf or reduce the can"
            )
        # a split dovetail shelf builds its tab from the floor slab at the
        # first (thinnest) seam; too shallow a slope leaves no room for the
        # snap detent (or, near 0 deg, for the tab at all):
        if (
            self.segment_count > 1
            and self.joint_tab_height < self.joint.detent_dia
        ):
            raise ValueError(
                "slope too shallow for the dovetail joint; raise --slope-deg"
            )
        # Hard invariant (holds by construction: shelf_height grows by
        # front_opening_extra): the can lifts over the lip and slides out.
        if self.front_opening_z < self.front_opening_required - 1e-9:
            raise ValueError(
                "front opening is smaller than the can; lower --lip-height"
            )
        self._check_extras()

    def _check_extras(self) -> None:
        """Top-dovetail (T1-T3) and finger-cutout (F) guards, run LAST.

        ``ScaledCanDispenserConfig`` overrides this to run its own
        dovetail-fits-the-cross-section guard first (message precedence)."""
        if self.segment_count > 1:
            c = self.clearance
            conn = self.joint.connector
            # T1 (defensive: TOP_PAD_THICKNESS and the --scale clamp keep it)
            if self.top_pad - c < MIN_TOP_TAB - 1e-9:
                raise ValueError("top dovetail pad too thin for the joint")
            # T2
            if conn.inner_width + 2 * MIN_PRINT_WALL > self.lane_width + 1e-9:
                raise ValueError(
                    "top dovetail joint does not fit the lane width"
                )
            # T3 (defensive: MIN_DOVETAIL_DEPTH keeps it under --scale)
            if conn.depth - c < MIN_DOVETAIL_FLARE - 1e-9:
                raise ValueError(
                    "top dovetail too shallow for the fit clearance"
                )
        if not self.finger_cutout:
            return
        msg = "finger cutout does not fit this can/shelf; use --no-finger-cutout"
        b = self.pattern_wall
        notch = finger_notch(self)
        poly = finger_notch_polygon(self)
        # The lower edge (one border over the lip) must sit below the lead
        # can's axis, or fingers cannot pinch the can ends (binds first on a
        # tiny can, where the lip + border eat the band).
        if notch.z_lo > notch.zc - 1e-9:
            raise ValueError(msg)
        # The apex keeps a full border to the segment's back end (only an
        # explicit --finger-depth can reach it; the lead can's centre is
        # always well inside a segment that holds a can).
        x_max = self.seg_length - b
        if notch.x_apex > x_max + 1e-9:
            raise ValueError(
                f"--finger-depth {notch.x_apex:.1f} mm runs past the front "
                f"piece (max {x_max:.1f} mm); lower --finger-depth or use "
                "--no-finger-cutout"
            )
        # Full height must stay open far enough back for the fingers.
        min_open = FINGER_MIN_OPEN * self.can_dia
        if notch.x_full < min_open - 1e-9:
            raise ValueError(
                f"finger notch too shallow: {notch.x_full:.1f} mm full-height "
                f"opening, needs >= {min_open:.1f} mm; set --finger-depth >= "
                f"{min_open + notch.height / 2:.1f} mm or use "
                "--no-finger-cutout"
            )
        # The upper edge leaves a full border of side wall under the roof, so
        # the top rail stays tied to the side wall above the notch.
        if notch.z_hi > channel_top_z(self) - b + 1e-9:
            raise ValueError(msg)
        # (defensive: the lower edge sits a border over the lip, which is
        # on the floor, so these two hold by construction)
        if finger_floor_margin(self, poly) < -1e-9:
            raise ValueError(msg)
        if _polygon_gap(poly, front_lip_polygon(self)) < b - 1e-9:
            raise ValueError(msg)
        if self.segment_count > 1:
            male, _female = pad_polygons(self, 0)
            if _polygon_gap(poly, male) < b - 1e-9:
                raise ValueError(
                    "finger cutout collides with the top dovetail pad; "
                    "lower --finger-depth or use --no-finger-cutout"
                )

    # --- resolved clearance ------------------------------------------------

    @property
    def clearance(self) -> float:
        """Per-side lane/joint clearance, mm (mirrors HolderConfig fit)."""
        return FIT_PRESETS[self.fit]

    # --- lane / shell geometry --------------------------------------------

    @property
    def lane_bore(self) -> float:
        """Channel height the can rolls in (vertical Z envelope), mm =
        can_dia + 2 * clearance + lane_padding (the padding once, above the
        can: the can rests on the floor)."""
        return self.can_dia + 2 * self.clearance + self.lane_padding

    @property
    def lane_width(self) -> float:
        """Lane width (Y, one can across the lane), mm = can_length +
        2 * (clearance + lane_padding): padding on both sides."""
        return self.can_length + 2 * (self.clearance + self.lane_padding)

    @property
    def outer_width(self) -> float:
        """Shell Y (lane-width bound, checked against plate.usable_y), mm."""
        return self.lane_width + 2 * self.wall

    @property
    def top_rail(self) -> float:
        """Solid top rail / stack-lip land, mm (a named Z term, = wall)."""
        return self.wall

    @property
    def slope_rise_x(self) -> float:
        """Per-segment Z gained front->back over one segment, mm:
        ``seg_length * tan(radians(slope_deg))``. Folds the ramp into the
        shell height so the vertical bore stays ``lane_bore`` tall everywhere."""
        return self.seg_length * math.tan(math.radians(self.slope_deg))

    @property
    def stack_lip(self) -> float:
        """Stack registration lip height proud of the top face, mm =
        min(STACK_LIP_MAX, wall); 0 when ``stack`` is off."""
        return min(STACK_LIP_MAX, self.wall) if self.stack else 0.0

    @property
    def stack_inset(self) -> float:
        """Per-side inset of the stack lug ring from the shell edge, mm."""
        return STACK_INSET

    @property
    def pattern_cell(self) -> float:
        """Side-pattern cell size (hex flat-to-flat / slot width), mm."""
        return PATTERN_CELL

    @property
    def pattern_wall(self) -> float:
        """Solid border frame kept around the side-pattern field, mm."""
        return PATTERN_WALL

    @property
    def pattern_web(self) -> float:
        """Lattice step input between side-pattern cells, mm."""
        return PATTERN_WALL

    @property
    def stack_recess(self) -> float:
        """Depth of the bottom-face recess the lip below seats in, mm =
        stack_lip + clearance (so a stacked shelf rests on its full bottom
        face, not on the lip); 0 when ``stack`` is off."""
        return self.stack_lip + self.clearance if self.stack else 0.0

    @property
    def floor_slab(self) -> float:
        """Floor thickness at the shelf's front (lowest) point, mm = wall +
        stack_recess. The recess is cut under the lane, so the slab is raised
        by its depth to keep at least one ``wall`` of floor over it."""
        return self.wall + self.stack_recess

    @property
    def outer_height(self) -> float:
        """Shell Z (bounded by plate.usable_min), mm = floor slab (wall +
        stack_recess) + vertical can envelope (lane_bore) + top rail (wall) +
        the per-segment slope rise. Slope-inclusive per design Finding 1; the
        stack lip sits ON the top rail (proud of outer_height)."""
        return self.floor_slab + self.lane_bore + self.top_rail + self.slope_rise_x

    @property
    def joint_tab_height(self) -> float:
        """Dovetail tab height at the FIRST seam (the thinnest slab), mm =
        floor slab there (floor_slab + slope_rise_x) less the ``wall`` of floor
        kept over the socket and the socket clearance."""
        return self.floor_slab + self.slope_rise_x - self.wall - self.clearance

    @property
    def shelf_height(self) -> float:
        """Built Z height of EVERY segment, mm = outer_height +
        (segment_count - 1) * slope_rise_x.

        The floor is one continuous ramp across the whole shelf, so the back
        segment's floor sits ``(segment_count - 1) * slope_rise_x`` higher than
        the front segment's. Every segment keeps its footprint on z = 0 (the
        floor slab thickens up the ramp) and is built to this ONE shared height,
        so the top is flat across the whole shelf and any two shelves with the
        same seg_length / segment_count stack and register. The back segment has
        exactly ``lane_bore`` of clearance at its back; segments further forward
        have extra headroom. Equals ``outer_height`` for a single piece.

        A split shelf also adds :attr:`top_pad_extra` (0 unless the top
        dovetail pad would otherwise reach into the lane envelope), and any
        shelf adds :attr:`front_opening_extra` (0 unless the opening over the
        front lip would be smaller than the can + clearance + margin)."""
        return self._shelf_height_base + self.front_opening_extra

    @property
    def overall_height(self) -> float:
        """Tallest point of one printed piece, mm = shelf_height + the stack
        lip proud of the roof (0 when ``stack`` is off). This is the Z you
        measure on the finished shelf; stacked shelves add
        ``shelf_height`` each (the lip seats in the recess below)."""
        return self.shelf_height + self.stack_lip

    @property
    def overall_width(self) -> float:
        """Outer Y of the shelf, mm = lane_width + 2 * wall."""
        return self.outer_width

    @property
    def overall_length(self) -> float:
        """Assembled X length of all segments, mm = seg_length *
        segment_count (body length; excludes any joint protrusion)."""
        return self.seg_length * self.segment_count

    @property
    def _shelf_height_base(self) -> float:
        """Shelf height before the front-opening auto-grow, mm."""
        return (
            self.outer_height
            + (self.segment_count - 1) * self.slope_rise_x
            + self.top_pad_extra
        )

    # --- front opening (lift the can over the lip, slide it out) ------------

    @property
    def front_opening_required(self) -> float:
        """Smallest allowed front opening, mm = can_dia + clearance +
        lane_padding + FRONT_OPENING_MARGIN (can_dia and lane_padding are
        already x S on a scaled config; the clearance and the margin stay
        full-size)."""
        return (self.can_dia + self.clearance + self.lane_padding
                + FRONT_OPENING_MARGIN)

    def _front_overhead_drop(self) -> float:
        """How far the lowest solid over the front can path hangs below the
        roof underside, mm. The lifted lead can spans x in [0,
        front_lip_base_x + lane_bore] of the front piece; only the front
        piece's male top-dovetail pad (back seam, split shelves) could reach
        that range on a very short piece. Height-independent (the pad hangs a
        fixed ``top_pad`` under the roof), so the auto-grow can use it."""
        if self.segment_count <= 1:
            return 0.0
        x_end = self.front_lip_base_x + self.lane_bore
        flat_x0 = self.seg_length - self.joint.cap
        if x_end >= flat_x0:
            return self.top_pad
        # 45 deg chamfer from (flat_x0, pad bottom) up into the roof.
        return max(0.0, self.top_pad - (flat_x0 - x_end))

    def _front_opening(self, shelf_height: float) -> float:
        lowest = (self.bottom_z + shelf_height - self.top_rail
                  - self._front_overhead_drop())
        lip_top = floor_top_z(self, 0.0, 0.0) + self.front_lip_z
        return lowest - lip_top

    @property
    def front_opening_z(self) -> float:
        """Vertical clear gap at the front opening, mm: from the front-lip
        top (on the front piece / single piece) up to the lowest solid above
        the can's way out (the roof underside, or a top pad that reaches the
        front range). The lead can is lifted over the lip and slid out the
        front through this gap, so it is always >= front_opening_required."""
        return self._front_opening(self.shelf_height)

    @property
    def front_opening_extra(self) -> float:
        """Shelf-height auto-grow, mm: exactly the shortfall of the front
        opening against :attr:`front_opening_required` (0 when it already
        fits). Every segment shares shelf_height, so a split shelf grows
        together and still stacks."""
        return max(
            0.0,
            self.front_opening_required
            - self._front_opening(self._shelf_height_base),
        )

    # --- top dovetail (split shelves) --------------------------------------

    @property
    def top_pad(self) -> float:
        """Thickness of the pad under the roof hosting the top dovetail, mm."""
        return TOP_PAD_THICKNESS

    @property
    def top_tab_height(self) -> float:
        """Z height of the top dovetail tab, mm = top_pad - clearance (the
        socket stops at the roof underside, leaving ``clearance`` above)."""
        return self.top_pad - self.clearance

    @property
    def top_pad_extra(self) -> float:
        """Extra shelf height so the top pad never enters the lane envelope,
        mm. The binding point is the LAST seam's female pad bottom corner
        (local x = cap), where the headroom over lane_bore is
        ``slope_rise_x - cap * tan``. 0 for a single piece (no pad)."""
        if self.segment_count <= 1:
            return 0.0
        tan = math.tan(math.radians(self.slope_deg))
        return max(0.0, self.top_pad + self.joint.cap * tan - self.slope_rise_x)

    def floor_tab_top(self, seam: int) -> float:
        """Top Z of the flush male floor tab at seam ``seam`` (between pieces
        ``seam`` and ``seam + 1``), mm = that seam's floor top - clearance."""
        return (
            floor_top_z(self, seam * self.slope_rise_x, self.seg_length)
            - self.clearance
        )

    @property
    def front_lip_z(self) -> float:
        """Front retaining lip height (Z), mm = ``lip_height`` when given
        (--lip-height), else clamp(can_dia * LIP_FRACTION, LIP_MIN,
        can_dia * LIP_MAX_FRACTION). Capped at the can radius so the lip
        retains the lead can without trapping it."""
        if self.lip_height is not None:
            return self.lip_height
        return min(
            max(self.can_dia * LIP_FRACTION, LIP_MIN),
            self.can_dia * LIP_MAX_FRACTION,
        )

    @property
    def front_lip_base_x(self) -> float:
        """The lip's roll-axis footprint (X), mm. The lip is the solid un-cut
        front wall, so the roll run it consumes is one wall thickness; its
        retaining action is governed by its height (front_lip_z), not this."""
        return self.wall

    @property
    def pitch_x(self) -> float:
        """Roll-axis pitch (X), mm = can diameter + clearance (center-to-center
        of adjacent cans rolling single file)."""
        return self.can_dia + self.clearance

    @property
    def bottom_z(self) -> float:
        """The part's bottom datum, pinned to 0.0 (front floor underside on
        z = 0)."""
        return 0.0

    # --- reserve model -----------------------------------------------------

    @property
    def column_reserve_x(self) -> float:
        """Roll run the whole COLUMN loses to end structure, counted ONCE =
        front_lip_base_x (front lip footprint) + wall (back-stop wall) =
        2 * wall. NO Z/height term -- this is a pure X quantity."""
        return self.front_lip_base_x + self.wall

    @property
    def joint_reserve_x(self) -> float:
        """Roll run ONE interior seam end loses to the molded joint boss, mm =
        joint.length_x (the integrated dovetail is the only joint)."""
        return self.joint.length_x

    # --- capacity / length coupling ---------------------------------------

    @property
    def total_length(self) -> float:
        """Resolved overall roll-axis length, mm. total-length driver: the
        parsed mm verbatim. count driver: column_reserve_x + count * pitch_x."""
        if self.total_length_mm is not None:
            return self.total_length_mm
        return self.column_reserve_x + self.count * self.pitch_x

    @property
    def capacity(self) -> int:
        """Total cans the resolved COLUMN holds (floored at 0); the column
        reserve is subtracted ONCE, across the whole length."""
        usable = self.total_length - self.column_reserve_x
        if usable < 0:
            return 0
        return int(usable / self.pitch_x + 1e-9)

    # --- segmentation math -------------------------------------------------

    @property
    def usable_seg_len(self) -> float:
        """Longest segment the plate allows along the roll axis, mm
        (= plate.usable_x -- segmentation runs along bed X)."""
        return self.plate.usable_x

    @property
    def segment_count(self) -> int:
        """ceil(total_length / usable_seg_len), floored at 1."""
        return max(1, math.ceil(self.total_length / self.usable_seg_len - 1e-9))

    @property
    def seg_length(self) -> float:
        """Even split: total_length / segment_count (each <= usable_seg_len)."""
        return self.total_length / self.segment_count

    @property
    def cans_per_plate(self) -> int:
        """Feasibility floor: cans the longest single plate-sized segment could
        hold if it were the whole column, subtracting the column reserve once:
        floor((usable_seg_len - column_reserve_x) / pitch_x), floored at 0."""
        usable = self.usable_seg_len - self.column_reserve_x
        if usable < 0:
            return 0
        return int(usable / self.pitch_x + 1e-9)

    def cans_in_segment(self, index: int) -> int:
        """Cans nominally held by segment ``index`` (0-based). Defined to sum
        to ``capacity`` EXACTLY: distribute ``capacity`` cans across
        ``segment_count`` segments as evenly as the integer split allows.
        base, extra = divmod(capacity, segment_count); segment ``index`` holds
        base + (1 if index < extra else 0)."""
        base, extra = divmod(self.capacity, self.segment_count)
        return base + (1 if index < extra else 0)

    # --- bin delegation (optional Gridfinity base) -------------------------

    @property
    def base_bin(self) -> "BinConfig":
        """Minimal BinConfig whose foot lattice sits under the dispenser bottom.
        The foot lattice is laid WITHOUT any X/Y transpose (the GridfinityBase
        reconcile mirrors Z only), so grid_x follows the shell X footprint
        (seg_length, roll) and grid_y follows the shell Y footprint
        (outer_width, lane width); both round UP to whole 42 mm cells (>= 1 so a
        dispenser narrower than one cell still gets a single centered foot);
        height_units = 1 (we only need the FOOT). Relies on the stock BinConfig
        defaults for profile / foot_clearance / corner_radius / base_overlap."""
        return BinConfig(
            grid_x=max(1, math.ceil(self.seg_length / 42.0)),
            grid_y=max(1, math.ceil(self.outer_width / 42.0)),
            height_units=1,
            pitch=42.0,
        )


# ---------------------------------------------------------------------------
# Side-pattern / stack library constants (moved from geometry.py; same values)
# ---------------------------------------------------------------------------

# Side-wall cutout pattern: cell flat-to-flat (hex) / slot width, and the solid
# border/web (every honeycomb rib is exactly the web; the hex turns with the
# print pose, see hex_vertex_axis). PATTERN_WALL is a fixed library constant -- it does NOT track
# --wall. STACK_INSET is the per-side inset of the stack lug ring.
PATTERN_CELL = 12.0
PATTERN_WALL = 2.0
STACK_INSET = 4.0

# ---------------------------------------------------------------------------
# Working-miniature (--scale) printable minimums, mm. See can-storage.md
# "Scaled prototypes (--scale)". MIN_PRINT_WALL is 2 x a 0.4 mm nozzle.
# ---------------------------------------------------------------------------

MIN_PRINT_WALL = 0.8
MIN_FRONT_LIP = 1.5
MIN_STACK_LIP = 0.8
MIN_PATTERN_CELL = 3.0
MIN_DOVETAIL_WIDTH = 6.0
MIN_DOVETAIL_DEPTH = 2.0
MIN_DOVETAIL_FLARE = 1.0
MIN_DETENT_DIA = 1.5
MIN_DETENT_DEPTH = 0.4

# Top dovetail (split shelves): full-size pad thickness under the roof, and the
# smallest top tab that still locks (the --scale clamp keeps top_pad >=
# MIN_TOP_TAB + clearance). See can-storage.md "Top dovetail".
TOP_PAD_THICKNESS = 6.0
MIN_TOP_TAB = 2.0

# Finger notch (open to the front edge of both side walls), as fractions of
# the can diameter. See can-storage.md "Finger cutouts".
#   FINGER_TOP       upper edge this far above the lead can's axis
#   FINGER_MIN_OPEN  shortest full-height opening (front edge -> x_full) that
#                    still lets fingers in; a shallower --finger-depth exits 2
# By default the 45 deg apex tip ends at the lead can's centre (user feedback:
# the opening should run < ~20% of a 16in front piece); --finger-depth moves it.
FINGER_TOP = 0.35
FINGER_MIN_OPEN = 0.15
# The notch tool starts this far in front of x = 0 so it opens the front edge.
FINGER_FRONT_OVERCUT = 1.0
# Test can (--test-can): both end edges chamfered this much at any scale so a
# first-layer elephant's foot does not leave a ridge that catches when rolling;
# capped below TEST_CAN_CHAMFER_MAX_FRACTION x the diameter. See can-storage.md
# "Test can (--test-can)".
TEST_CAN_CHAMFER = 0.5
TEST_CAN_CHAMFER_MAX_FRACTION = 0.1

_SCALE_DECIMAL_RE = re.compile(r"^\d*\.?\d+$")
_SCALE_FRACTION_RE = re.compile(r"^(\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)$")


def _scale_error(text: object) -> ValueError:
    return ValueError(
        "--scale: must be a number or fraction in (0, 1], e.g. 0.25 or 1/4 "
        f"(got '{text}')"
    )


def _significant_digits(decimal: str) -> int:
    """Count significant digits of a plain decimal string: drop the '.',
    strip leading zeros, strip trailing zeros after the decimal point."""
    digits = decimal.replace(".", "").lstrip("0")
    if "." in decimal:
        digits = digits.rstrip("0")
    return len(digits)


def parse_scale(text: "str | float") -> float:
    """Parse ``--scale`` to a float in (0, 1].

    Accepts a plain decimal (``0.25``, at most 4 significant digits so the file
    tag is exact) or a fraction (``1/4``). Rejects 0, negatives, values above 1,
    a zero denominator, nan / inf, junk, and a value below 1 that rounds to 1
    at 4 significant digits.
    """
    if isinstance(text, bool):
        raise _scale_error(text)
    if isinstance(text, (int, float)):
        value = float(text)
    else:
        raw = str(text).strip()
        frac = _SCALE_FRACTION_RE.match(raw)
        if frac is not None:
            den = float(frac.group(2))
            if den == 0:
                raise _scale_error(text)
            value = float(frac.group(1)) / den
        elif _SCALE_DECIMAL_RE.match(raw):
            if _significant_digits(raw) > 4:
                raise ValueError(
                    "--scale: use at most 4 significant digits, or a fraction "
                    "like 1/3"
                )
            value = float(raw)
        else:
            raise _scale_error(text)
    if not math.isfinite(value) or not 0 < value <= 1:
        raise _scale_error(text)
    if value < 1 and f"{value:.4g}" == "1":
        raise _scale_error(text)
    return value


def floor_top_z(cfg: CanDispenserConfig, floor_base_z: float, x: float) -> float:
    """Sloped floor-top elevation at local ``x`` of a segment whose
    continuous-ramp offset is ``floor_base_z``, mm (see geometry._floor_top_z)."""
    return (
        cfg.bottom_z + cfg.floor_slab + floor_base_z
        + x * math.tan(math.radians(cfg.slope_deg))
    )


def side_pattern_field(cfg: CanDispenserConfig, length: float,
                       floor_base_z: float):
    """The side-pattern interior field of one segment, or ``None`` if empty.

    Returns ``(x0, x1, z1, floor_at)``: the field is inset ``pattern_wall``
    from every edge of the side wall, its bottom follows the sloped floor
    (``floor_at(x)``) and its top never rises past the underside of the top
    rail. The single source both the geometry and the --scale fallback use.
    """
    border = cfg.pattern_wall
    x0 = border
    x1 = length - border
    z1 = min(
        cfg.bottom_z + cfg.shelf_height - border,
        cfg.bottom_z + cfg.shelf_height - cfg.top_rail,
    )

    def floor_at(x: float) -> float:
        return floor_top_z(cfg, floor_base_z, x) + border

    if x1 - x0 <= 0 or z1 - floor_at(x0) <= 0:
        return None
    return x0, x1, z1, floor_at


def hex_vertex_axis(cfg: CanDispenserConfig, index: int) -> str:
    """Model axis the side-pattern hex VERTICES point along on segment
    ``index`` (``"x"`` or ``"z"``), chosen from its export pose so a FLAT side
    of every hex faces print-up (see can-storage.md "Side pattern").

    Floor down (+Z up): vertex on X, so each hole's roof is a flat edge.
    On end (+X / -X up): vertex on Z, so the flats face +-X. Either way the
    four slanted sides are 30 deg from vertical (self-supporting) and the roof
    is one horizontal bridge one side long (``cell / sqrt(3)``). A vertex-up
    hex would have 30 deg-from-horizontal roof edges and knife-edge web tips
    starting in mid-air: the floating regions Bambu Studio flagged."""
    return "x" if can_print_pose(cfg, index).up == "+Z" else "z"


def hex_cell_centers(x0, x1, floor_at, z1, cell, web,
                     vertex: str = "z") -> "list[tuple[float, float]]":
    """(x, z) centers of the honeycomb hexes (``cell`` flat-to-flat, vertices
    along model ``vertex``) tiling the field on a true honeycomb lattice:
    every neighbour sits ``cell + web`` away across a shared flat, so EVERY
    rib between two cells is exactly ``web`` thick, a parallel strip.

    ``vertex="z"``: rows along X (step ``cell + web``), row pitch
    ``(cell + web) * sqrt(3)/2`` in Z, odd rows shifted half a step in X.
    ``vertex="x"``: columns along Z (step ``cell + web``), column pitch
    ``(cell + web) * sqrt(3)/2`` in X, odd columns shifted half a step in Z.

    Anchored on the lowest floor border at the front (x0); a cell is kept only
    when its whole hexagon lies inside the field (x0..x1, below z1, above
    ``floor_at`` at every vertex -- the floor is linear, so that is exact), so
    the honeycomb steps up with the slope and never reaches the floor. Cells
    are never clipped."""
    d = cell + web
    pitch = d * math.sqrt(3.0) / 2.0
    hexa = _hexagon(0.0, 0.0, cell, vertex)
    hx = max(abs(p[0]) for p in hexa)
    hz = max(abs(p[1]) for p in hexa)
    # Rows (vertex z) or columns (vertex x): the stepping axis is the one the
    # FLATS face, pitch along the other.
    if vertex == "z":
        def lattice(i: int, j: int) -> "tuple[float, float]":
            return (x0 + hx + j * d + (d / 2.0 if i % 2 else 0.0),
                    floor_at(x0) + hz + i * pitch)
    else:
        def lattice(i: int, j: int) -> "tuple[float, float]":
            return (x0 + hx + i * pitch,
                    floor_at(x0) + hz + j * d + (d / 2.0 if i % 2 else 0.0))

    def fits(cx: float, cz: float) -> bool:
        for vx, vz in _hexagon(cx, cz, cell, vertex):
            if vx < x0 - 1e-9 or vx > x1 + 1e-9 or vz > z1 + 1e-9:
                return False
            if vz < floor_at(vx) - 1e-9:
                return False
        return True

    def past_field(cx: float, cz: float) -> bool:
        return cx - hx > x1 or cz - hz > z1

    centers = []
    i = 0
    while not past_field(*lattice(i, 0)):
        j = 0
        while not past_field(*lattice(i, j)):
            if fits(*lattice(i, j)):
                centers.append(lattice(i, j))
            j += 1
        i += 1
    return centers


def slot_cell_spans(x0, x1, floor_at, z1, cell, web) -> "list[tuple[float, float, float]]":
    """(x, z0, height) of each vertical stadium slot, ``cell`` wide on a
    ``cell + web`` step, from the local floor border up to the top border.
    Slots too short to be a stadium are skipped."""
    spans = []
    step = cell + web
    x = x0 + cell / 2.0
    while x + cell / 2.0 <= x1:
        z0 = floor_at(x + cell / 2.0)
        slot_h = z1 - z0
        if slot_h <= cell:
            x += step
            continue
        spans.append((x, z0, slot_h))
        x += step
    return spans


def _hexagon(cx: float, cz: float, cell: float,
             vertex: str = "z") -> "list[tuple[float, float]]":
    """CCW vertices of the ``cell`` flat-to-flat hex the geometry cuts, with
    its vertices along model ``vertex`` (``"x"``: flats face +-Z; ``"z"``:
    flats face +-X). The geometry extrudes this exact vertex list."""
    if vertex not in ("x", "z"):
        raise ValueError("hex vertex axis must be 'x' or 'z'")
    r = cell / math.cos(math.radians(30)) / 2.0
    start = 0 if vertex == "x" else 30
    return [
        (cx + r * math.cos(math.radians(start + 60 * i)),
         cz + r * math.sin(math.radians(start + 60 * i)))
        for i in range(6)
    ]


def _point_segment_distance(p, a, b) -> float:
    ax, az = a
    bx, bz = b
    px, pz = p
    dx, dz = bx - ax, bz - az
    t = ((px - ax) * dx + (pz - az) * dz) / (dx * dx + dz * dz)
    t = max(0.0, min(1.0, t))
    return math.hypot(px - (ax + t * dx), pz - (az + t * dz))


def _inside_convex(p, poly) -> bool:
    """True if ``p`` is strictly inside the counter-clockwise convex ``poly``."""
    n = len(poly)
    for i in range(n):
        ax, az = poly[i]
        bx, bz = poly[(i + 1) % n]
        if (bx - ax) * (p[1] - az) - (bz - az) * (p[0] - ax) <= 0:
            return False
    return True


def _convex_distance(pa, pb) -> float:
    """Minimum distance between two convex polygons (0 if they overlap)."""
    if any(_inside_convex(p, pb) for p in pa) or any(
        _inside_convex(p, pa) for p in pb
    ):
        return 0.0
    best = math.inf
    for poly, other in ((pa, pb), (pb, pa)):
        n = len(other)
        for p in poly:
            for i in range(n):
                best = min(
                    best, _point_segment_distance(p, other[i], other[(i + 1) % n])
                )
    return best


def hex_min_gap(cell: float, web: float, vertex: str = "z") -> float:
    """Thinnest solid rib between neighbouring hexes of the lattice built by
    :func:`hex_cell_centers` (same-row and diagonal neighbours), MEASURED on
    the real cell polygons, mm. On the true honeycomb this equals ``web``."""
    d = cell + web
    pitch = d * math.sqrt(3.0) / 2.0
    origin = _hexagon(0.0, 0.0, cell, vertex)
    if vertex == "z":
        same, diag = (d, 0.0), (d / 2.0, pitch)
    else:
        same, diag = (0.0, d), (pitch, d / 2.0)
    return min(
        _convex_distance(origin, _hexagon(*same, cell, vertex)),
        _convex_distance(origin, _hexagon(*diag, cell, vertex)),
    )


def hex_web_for(cell: float, start: float = MIN_PRINT_WALL,
                min_gap: float = MIN_PRINT_WALL) -> float:
    """Smallest lattice web input (>= ``start``, 0.01 mm steps, capped at
    ``cell``) whose measured rib :func:`hex_min_gap` is >= ``min_gap``."""
    k = 0
    while True:
        web = round(start + 0.01 * k, 2)
        if web >= cell:
            return cell
        if hex_min_gap(cell, web) >= min_gap - 1e-9:
            return web
        k += 1


def side_pattern_cell_count(cfg: CanDispenserConfig, index: int) -> int:
    """Cells the side pattern actually cuts on segment ``index`` (0 when the
    field is empty or the pattern is solid), using the geometry's own
    placement helpers -- AFTER the keepout filter (finger notch, top pads,
    single-piece wedge lip), so it counts exactly what is cut."""
    return len(side_pattern_cells(cfg, index))


# ---------------------------------------------------------------------------
# Grip / top-dovetail / print-pose helpers (pure, CadQuery-free). Every
# polygon is a CCW list of (x, z) vertices in the segment's local use frame,
# so _inside_convex / _convex_distance work on them; the geometry extrudes the
# SAME vertex lists, so guards, keepouts and cuts match exactly.
# ---------------------------------------------------------------------------


def channel_top_z(cfg: CanDispenserConfig) -> float:
    """Underside of the roof (top rail), mm -- the same on every segment."""
    return cfg.bottom_z + cfg.shelf_height - cfg.top_rail


def signed_area(poly) -> float:
    """Shoelace signed area of an (x, z) polygon (> 0 when CCW)."""
    n = len(poly)
    return 0.5 * sum(
        poly[i][0] * poly[(i + 1) % n][1] - poly[(i + 1) % n][0] * poly[i][1]
        for i in range(n)
    )


def _segments_cross(a, b, c, d) -> bool:
    def orient(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    d1, d2 = orient(c, d, a), orient(c, d, b)
    d3, d4 = orient(a, b, c), orient(a, b, d)
    return (d1 * d2 < 0) and (d3 * d4 < 0)


def _polygon_gap(pa, pb) -> float:
    """Minimum distance between two convex CCW polygons, 0 if they overlap.

    Like :func:`_convex_distance` but also catches a crossing overlap (edges
    intersect with no vertex of either inside the other)."""
    na, nb = len(pa), len(pb)
    for i in range(na):
        for j in range(nb):
            if _segments_cross(pa[i], pa[(i + 1) % na],
                               pb[j], pb[(j + 1) % nb]):
                return 0.0
    return _convex_distance(pa, pb)


class FingerNotch(NamedTuple):
    """Front-piece finger notch dims, mm, in the segment's local (x, z).

    ``xc`` / ``zc`` is the nominal lead-can centre (one lane radius behind
    the lip, one lane radius over the floor). The notch is open from the
    front edge (x = 0) to ``x_full`` at full height ``z_lo .. z_hi``, then
    closes in a 90 deg apex at ``(x_apex, z_mid)``."""

    xc: float
    zc: float
    x_full: float
    x_apex: float
    z_lo: float
    z_hi: float

    @property
    def z_mid(self) -> float:
        return (self.z_lo + self.z_hi) / 2.0

    @property
    def height(self) -> float:
        return self.z_hi - self.z_lo


def finger_notch(cfg: CanDispenserConfig) -> FingerNotch:
    """The finger notch on the front piece (see :class:`FingerNotch`).

    Lower edge: one ``pattern_wall`` border over the front-lip top (so the
    lip, the single-piece wedge and the floor stay whole). Upper edge:
    ``FINGER_TOP * can_dia`` above the lead can's axis. The back end is a
    45 deg apex whose tip sits at ``cfg.finger_depth`` from the front edge,
    or by default (``None``) at the lead can's centre, so the full-height
    opening ends half the notch height in front of it. The guards reject an
    apex without a ``pattern_wall`` border to the segment end and any notch
    whose full-height opening is under ``FINGER_MIN_OPEN * can_dia``."""
    r_lane = cfg.lane_bore / 2.0
    xc = cfg.front_lip_base_x + r_lane
    zc = floor_top_z(cfg, 0.0, xc) + r_lane
    z_lo = floor_top_z(cfg, 0.0, 0.0) + cfg.front_lip_z + cfg.pattern_wall
    z_hi = zc + FINGER_TOP * cfg.can_dia
    half = (z_hi - z_lo) / 2.0
    x_apex = xc if cfg.finger_depth is None else cfg.finger_depth
    return FingerNotch(xc, zc, x_apex - half, x_apex, z_lo, z_hi)


class CanTestDims(NamedTuple):
    """The printable test can (``--test-can``), mm: exactly the (scaled) can,
    plus the end-edge chamfer."""

    dia: float
    length: float
    chamfer: float


def can_test_dims(cfg: CanDispenserConfig) -> CanTestDims:
    """The test can for ``cfg``: ``can_dia`` x ``can_length`` exactly as the
    lane was sized for (already x S on a scaled config). No printable-minimum
    clamp and no clearance: the lane carries the full-size fit clearance, so
    the test can fits the miniature like a real can fits the real shelf. The
    chamfer is ``TEST_CAN_CHAMFER``, kept under
    ``TEST_CAN_CHAMFER_MAX_FRACTION`` of the diameter."""
    chamfer = min(TEST_CAN_CHAMFER,
                  0.99 * TEST_CAN_CHAMFER_MAX_FRACTION * cfg.can_dia)
    return CanTestDims(cfg.can_dia, cfg.can_length, chamfer)



def finger_notch_polygon(cfg: CanDispenserConfig) -> "list[tuple[float, float]]":
    """The open-front finger notch, CCW convex (x, z) pentagon.

    Starts ``FINGER_FRONT_OVERCUT`` in front of x = 0 (open to the front
    edge: no wall between the fingers and the front of the shelf), runs at
    full height to ``x_full`` and closes in two 45 deg flanks meeting at the
    apex. Standing on the open front end (+X up) the apex is the hole's
    roof, every flank 45 deg from vertical (no sag); standing on the back
    wall (-X up) the apex is the hole's floor and the open end is at the
    top. The horizontal upper/lower edges are vertical in both."""
    n = finger_notch(cfg)
    x0 = -FINGER_FRONT_OVERCUT
    return [
        (x0, n.z_lo),
        (n.x_full, n.z_lo),
        (n.x_apex, n.z_mid),
        (n.x_full, n.z_hi),
        (x0, n.z_hi),
    ]


def finger_floor_margin(cfg: CanDispenserConfig, polygon) -> float:
    """Clearance from the front piece's sloped floor to ``polygon`` beyond
    the required ``pattern_wall`` border, mm (negative -> the guard raises).
    The floor is linear in x and the notch convex, so the vertex minimum is
    the true minimum."""
    return min(z - floor_top_z(cfg, 0.0, x) for x, z in polygon) - cfg.pattern_wall


def wedge_polygon(cfg: CanDispenserConfig) -> "list[tuple[float, float]]":
    """Single-piece 45 deg front-lip wedge, CCW (x, z), buried ``wall / 2``
    into the floor. Its inner face runs at exactly 45 deg from the lip top
    (x = wall) down into the floor, so the lip prints without a ceiling when
    the single piece stands on its back wall (-X up)."""
    f0 = floor_top_z(cfg, 0.0, 0.0)
    h, w, d = cfg.front_lip_z, cfg.front_lip_base_x, cfg.wall / 2.0
    return [(0.0, f0 - d), (w + h + d, f0 - d), (w, f0 + h), (0.0, f0 + h)]


def front_lip_polygon(cfg: CanDispenserConfig) -> "list[tuple[float, float]]":
    """The front lip's XZ footprint, CCW: the wedge on a single piece, the
    plain ``wall``-thick box on the front piece of a split shelf."""
    if cfg.segment_count == 1:
        return wedge_polygon(cfg)
    f0 = floor_top_z(cfg, 0.0, 0.0)
    w, h = cfg.front_lip_base_x, cfg.front_lip_z
    return [(0.0, f0), (w, f0), (w, f0 + h), (0.0, f0 + h)]


def pad_polygons(cfg: CanDispenserConfig, index: int):
    """``(male_pad, female_pad)`` XZ polygons (CCW) of segment ``index``;
    either is ``None`` when that seam face has no top dovetail.

    Each pad hangs ``top_pad`` under the roof, ``cap`` long at the seam face,
    and its interior-facing side is a 45 deg chamfer buried half a roof
    thickness into the roof (|dx| == |dz| == top_pad + top_rail / 2), so it
    is self-supporting standing on either end."""
    n = cfg.segment_count
    if n <= 1:
        return None, None
    length = cfg.seg_length
    cap = cfg.joint.cap
    ct = channel_top_z(cfg)
    z_pb = ct - cfg.top_pad
    z_top = ct + cfg.top_rail / 2.0
    ext = cfg.top_pad + cfg.top_rail / 2.0
    male = female = None
    if index < n - 1:
        male = [
            (length - cap, z_pb),
            (length, z_pb),
            (length, z_top),
            (length - cap - ext, z_top),
        ]
    if index > 0:
        female = [
            (0.0, z_pb),
            (cap, z_pb),
            (cap + ext, z_top),
            (0.0, z_top),
        ]
    return male, female


def pattern_keepouts(cfg: CanDispenserConfig, index: int):
    """Convex CCW (x, z) regions the side pattern must keep a full border
    from on segment ``index``: the finger notch (front piece), the
    single-piece wedge lip, and the top dovetail pads."""
    keep = []
    if index == 0 and cfg.finger_cutout:
        keep.append(finger_notch_polygon(cfg))
    if cfg.segment_count == 1:
        keep.append(wedge_polygon(cfg))
    for pad in pad_polygons(cfg, index):
        if pad is not None:
            keep.append(pad)
    return keep


def _stadium(x: float, z0: float, height: float, cell: float,
             samples: int = 16) -> "list[tuple[float, float]]":
    """CCW polygon of a vertical slot ``cell`` wide spanning [z0, z0+height]."""
    r = cell / 2.0
    lo, hi = z0 + r, z0 + height - r
    pts = []
    for i in range(samples + 1):
        a = math.pi + math.pi * i / samples
        pts.append((x + r * math.cos(a), lo + r * math.sin(a)))
    for i in range(samples + 1):
        a = math.pi * i / samples
        pts.append((x + r * math.cos(a), hi + r * math.sin(a)))
    return pts


def filter_cells(cells, polygon_of, keepouts, border: float):
    """Drop every WHOLE cell closer than ``border`` (+0.05 for arc sampling)
    to any keepout, so the rib next to a keepout is never thinner than the
    pattern border. Cells are never clipped."""
    if not keepouts:
        return list(cells)
    kept = []
    for cell in cells:
        poly = polygon_of(cell)
        if all(_polygon_gap(poly, k) >= border + 0.05 for k in keepouts):
            kept.append(cell)
    return kept


def side_pattern_cells(cfg: CanDispenserConfig, index: int,
                       length: "float | None" = None,
                       floor_base_z: "float | None" = None):
    """The keepout-filtered side-pattern cells of segment ``index``: hex
    ``(x, z)`` centers or slot ``(x, z0, height)`` spans ([] when solid or
    the field is empty). The single source the geometry and the counts use."""
    if cfg.side_pattern == "solid":
        return []
    if length is None:
        length = cfg.seg_length
    if floor_base_z is None:
        floor_base_z = index * cfg.slope_rise_x
    field = side_pattern_field(cfg, length, floor_base_z)
    if field is None:
        return []
    x0, x1, z1, floor_at = field
    cell, web = cfg.pattern_cell, cfg.pattern_web
    keep = pattern_keepouts(cfg, index)
    if cfg.side_pattern == "slots":
        spans = slot_cell_spans(x0, x1, floor_at, z1, cell, web)
        return filter_cells(spans, lambda s: _stadium(s[0], s[1], s[2], cell),
                            keep, cfg.pattern_wall)
    vertex = hex_vertex_axis(cfg, index)
    centers = hex_cell_centers(x0, x1, floor_at, z1, cell, web, vertex)
    return filter_cells(centers, lambda c: _hexagon(c[0], c[1], cell, vertex),
                        keep, cfg.pattern_wall)


@dataclass(frozen=True)
class CanPrintPose:
    """How one exported piece lies on the bed (see "Print orientation").

    ``up`` is the model axis that points up on the bed (``"+X"`` / ``"-X"``
    / ``"+Z"``); ``model_xmax`` / ``model_zmax`` are the use-frame bounds the
    exporter centers with (x in [0, model_xmax], z in [0, model_zmax])."""

    up: str
    label: str
    model_xmax: float
    model_zmax: float
    forced_flat: bool = False


def can_print_pose(cfg: CanDispenserConfig, index: int) -> CanPrintPose:
    """The export pose of segment ``index`` (pure; used by summary and
    exporter). on-end: front / interior pieces stand on their x = 0 end
    (front opening / female seam) with the male tabs up (+X up); the back
    piece and a single piece stand on their solid back wall (-X up). flat:
    floor down. A Gridfinity-footed front piece is always floor down."""
    n = cfg.segment_count
    male = index < n - 1
    xmax = cfg.seg_length
    if male:
        xmax += cfg.joint.connector.depth + cfg.joint.detent_depth
    zmax = cfg.shelf_height + cfg.stack_lip
    if cfg.gridfinity_base and index == 0:
        return CanPrintPose(
            "+Z",
            "floor down on its Gridfinity foot (forced flat: the foot must "
            "sit on the bed)",
            xmax, zmax, forced_flat=True,
        )
    if cfg.print_orientation == "flat":
        return CanPrintPose("+Z", "floor down", xmax, zmax)
    if index == n - 1:
        return CanPrintPose("-X", "stands on its back wall", xmax, zmax)
    if index == 0:
        return CanPrintPose(
            "+X", "stands on its open front end, dovetail tabs up", xmax, zmax
        )
    return CanPrintPose(
        "+X", "stands on its female seam end, dovetail tabs up", xmax, zmax
    )


def _mm(v: float) -> str:
    """Compact mm formatting for adjustment strings: 0.50 -> '0.5', 2 -> '2'."""
    return f"{v:.2f}".rstrip("0").rstrip(".")


@dataclass(frozen=True)
class ScaledCanDispenserConfig(CanDispenserConfig):
    """A working-miniature geometry config derived from a full-size layout.

    Built only by :func:`scaled_can_config`. Every dimension is the full-size
    value x ``scale`` with printable minimums applied; fit clearances stay
    full-size. ``segment_count`` / ``seg_length`` are pinned to the full-size
    ``layout`` (the real shelf's segmentation on the real plate), so the
    miniature has the same number of pieces. The inherited guards re-run at the
    scaled dimensions.
    """

    scale: float = 1.0
    layout: "CanDispenserConfig | None" = None
    front_lip_mm: float = 0.0
    stack_lip_mm: float = 0.0
    pattern_cell_mm: float = PATTERN_CELL
    pattern_wall_mm: float = PATTERN_WALL
    pattern_web_mm: float = PATTERN_WALL
    stack_inset_mm: float = STACK_INSET
    top_pad_mm: float = TOP_PAD_THICKNESS
    adjustments: "tuple[str, ...]" = ()

    def __post_init__(self) -> None:
        if self.layout is None:
            raise ValueError("ScaledCanDispenserConfig needs its full-size layout")
        super().__post_init__()  # inherited guards first (tab guard wins)

    def _check_extras(self) -> None:
        # The joint exists only on a split shelf; a single piece has no dovetail.
        # Runs before the top-dovetail / finger guards (message precedence).
        if (self.segment_count > 1
                and self.joint.connector.inner_width + 2 * MIN_PRINT_WALL
                > self.outer_width + 1e-9):
            raise ValueError("dovetail joint does not fit the scaled cross-section")
        super()._check_extras()

    @property
    def top_pad(self) -> float:
        return self.top_pad_mm

    @property
    def segment_count(self) -> int:
        return self.layout.segment_count

    @property
    def seg_length(self) -> float:
        return self.layout.seg_length * self.scale

    @property
    def front_lip_z(self) -> float:
        return self.front_lip_mm

    @property
    def stack_lip(self) -> float:
        return self.stack_lip_mm if self.stack else 0.0

    @property
    def pattern_cell(self) -> float:
        return self.pattern_cell_mm

    @property
    def pattern_wall(self) -> float:
        return self.pattern_wall_mm

    @property
    def pattern_web(self) -> float:
        return self.pattern_web_mm

    @property
    def stack_inset(self) -> float:
        return self.stack_inset_mm


_GRIDFINITY_SCALE_ERROR = (
    "--gridfinity-base mates a full-size 42 mm baseplate and cannot be scaled; "
    "drop it or use --scale 1"
)


def scaled_can_config(full: CanDispenserConfig, scale: float) -> CanDispenserConfig:
    """Derive the working-miniature geometry config from the full-size one.

    ``scale == 1`` returns ``full`` itself (unchanged full-size behaviour).
    Otherwise every dimension is x ``scale``, printable minimums are applied
    (each one recorded in ``adjustments``), clearances stay full-size, and the
    segmentation is pinned to ``full``. A side pattern that fits 0 cells on any
    segment falls back to solid for the whole shelf (reported). A guard that
    still fails raises ``ValueError("--scale S: ...; or raise --scale")``.
    """
    if scale == 1.0:
        return full
    if not 0 < scale < 1:
        raise ValueError("--scale must be in (0, 1]")
    if full.gridfinity_base:
        raise ValueError(_GRIDFINITY_SCALE_ERROR)
    try:
        return _build_scaled(full, scale)
    except ValueError as exc:
        msg = str(exc)
        if not full.stack and "slope too shallow" in msg:
            msg += (
                "; or keep stacking on (its recess thickens the joint slab), "
                "or use --fit snug"
            )
        raise ValueError(f"--scale {scale:g}: {msg}; or raise --scale") from exc


def _build_scaled(full: CanDispenserConfig, s: float) -> CanDispenserConfig:
    import dataclasses

    adj: "list[str]" = []
    split = full.segment_count > 1

    def clamp(name, scaled, minimum, why, record=True):
        value = max(scaled, minimum)
        if record and value > scaled + 1e-9:
            adj.append(f"{name} {_mm(scaled)} -> {_mm(value)} mm ({why})")
        return value

    clearance = full.clearance
    can_dia = full.can_dia * s
    can_length = full.can_length * s
    wall = clamp("wall", full.wall * s, MIN_PRINT_WALL, "MIN_PRINT_WALL")

    # Front lip: raised to MIN_FRONT_LIP, but the can-radius cap wins (a taller
    # lip would trap the can).
    lip_scaled = full.front_lip_z * s
    lip_cap = can_dia * LIP_MAX_FRACTION
    front_lip = max(lip_scaled, MIN_FRONT_LIP)
    if front_lip > lip_cap:
        front_lip = lip_cap
        if front_lip > lip_scaled + 1e-9:
            adj.append(
                f"front lip {_mm(lip_scaled)} -> {_mm(front_lip)} mm "
                f"(MIN_FRONT_LIP {_mm(MIN_FRONT_LIP)}, capped at can radius)"
            )
    elif front_lip > lip_scaled + 1e-9:
        adj.append(
            f"front lip {_mm(lip_scaled)} -> {_mm(front_lip)} mm (MIN_FRONT_LIP)"
        )

    # Stack lip + lug-ring inset (keeps a >= MIN_PRINT_WALL flat bearing strip
    # past the wall and the recess clearance).
    stack_lip = clamp("stack lip", full.stack_lip * s, MIN_STACK_LIP,
                      "MIN_STACK_LIP", record=full.stack)
    stack_inset = clamp("stack inset", full.stack_inset * s,
                        wall + clearance + MIN_PRINT_WALL,
                        "wall + clearance + MIN_PRINT_WALL", record=full.stack)

    # Side pattern: coarsen the cells / thicken the ribs to printable sizes.
    pattern = full.side_pattern
    patterned = pattern != "solid"
    cell = clamp("pattern cell", full.pattern_cell * s, MIN_PATTERN_CELL,
                 "MIN_PATTERN_CELL", record=patterned)
    border = clamp("pattern border", full.pattern_wall * s, MIN_PRINT_WALL,
                   "MIN_PRINT_WALL", record=patterned)
    web_scaled = full.pattern_web * s
    if pattern == "hex":
        web = hex_web_for(cell, start=max(web_scaled, MIN_PRINT_WALL))
        if web > web_scaled + 1e-9:
            adj.append(
                f"hex web {_mm(web_scaled)} -> {_mm(web)} mm "
                "(MIN_PRINT_WALL, measured rib)"
            )
    else:
        web = clamp("slot web", web_scaled, MIN_PRINT_WALL, "MIN_PRINT_WALL",
                    record=patterned)

    # Dovetail + detent: shrink with S, clamped so the joint still locks.
    fj = full.joint
    fc = fj.connector
    width = clamp("dovetail width", fc.width * s, MIN_DOVETAIL_WIDTH,
                  "MIN_DOVETAIL_WIDTH", record=split)
    depth = clamp("dovetail depth", fc.depth * s, MIN_DOVETAIL_DEPTH,
                  "MIN_DOVETAIL_DEPTH", record=split)
    flare = clamp("dovetail flare", fc.flare * s, MIN_DOVETAIL_FLARE,
                  "MIN_DOVETAIL_FLARE", record=split)
    cap = clamp("joint cap", fj.cap * s, depth + MIN_PRINT_WALL,
                "dovetail depth + MIN_PRINT_WALL", record=split)
    detent_dia = clamp("detent dia", fj.detent_dia * s, MIN_DETENT_DIA,
                       "MIN_DETENT_DIA", record=split)
    detent_depth = clamp("detent depth", fj.detent_depth * s, MIN_DETENT_DEPTH,
                         "MIN_DETENT_DEPTH", record=split)
    # Top dovetail pad: thick enough for a MIN_TOP_TAB tab plus the
    # (full-size) clearance above it.
    top_pad = clamp("top pad", full.top_pad * s, MIN_TOP_TAB + clearance,
                    "MIN_TOP_TAB + clearance", record=split)
    joint = CanJointConfig(
        connector=ConnectorConfig(
            enabled=fc.enabled, width=width, depth=depth, flare=flare,
            clearance=fc.clearance,
        ),
        cap=cap,
        detent_dia=detent_dia,
        detent_depth=detent_depth,
    )

    base = dict(
        can_dia=can_dia,
        can_length=can_length,
        wall=wall,
        fit=full.fit,
        slope_deg=full.slope_deg,
        side_pattern=pattern,
        total_length_mm=full.total_length * s,
        count=None,
        plate=full.plate,
        joint=joint,
        stack=full.stack,
        gridfinity_base=full.gridfinity_base,
        print_orientation=full.print_orientation,
        test_can=full.test_can,
        # Lane padding scales truly (no printable-minimum clamp): it is a
        # design allowance, not printer tolerance like the fit clearance.
        lane_padding=full.lane_padding * s,
        scale=s,
        layout=full,
        front_lip_mm=front_lip,
        stack_lip_mm=stack_lip,
        pattern_cell_mm=cell,
        pattern_wall_mm=border,
        pattern_web_mm=web,
        stack_inset_mm=stack_inset,
        top_pad_mm=top_pad,
    )
    # Finger depth: x S, clamped up so the full-height opening keeps
    # FINGER_MIN_OPEN and down so the apex keeps its border to the segment
    # end. The notch height needs the scaled geometry, so probe it first on a
    # notch-free build (the final build re-runs every guard).
    finger_depth = None
    if full.finger_cutout and full.finger_depth is not None:
        probe = ScaledCanDispenserConfig(**base, finger_cutout=False,
                                         adjustments=())
        half = finger_notch(probe).height / 2.0
        finger_depth = clamp(
            "finger depth", full.finger_depth * s,
            half + FINGER_MIN_OPEN * can_dia, "FINGER_MIN_OPEN opening")
        x_max = probe.seg_length - probe.pattern_wall
        if finger_depth > x_max + 1e-9:
            adj.append(f"finger depth {_mm(finger_depth)} -> {_mm(x_max)} mm "
                       "(border to the segment end)")
            finger_depth = x_max
    cfg = ScaledCanDispenserConfig(
        **base,
        finger_cutout=full.finger_cutout,
        finger_depth=finger_depth,
        adjustments=tuple(adj),
    )

    # Never silently drop the pattern: count the cells the geometry will
    # actually cut on every segment; if any segment gets none, switch the whole
    # shelf to solid (consistent pieces) and report it.
    if patterned:
        n = cfg.segment_count
        for i in range(n):
            if side_pattern_cell_count(cfg, i) == 0:
                cfg = dataclasses.replace(
                    cfg,
                    side_pattern="solid",
                    adjustments=cfg.adjustments + (
                        f"side pattern {pattern} -> solid (segment {i + 1} of "
                        f"{n} fits 0 cells at cell {_mm(cell)} mm)",
                    ),
                )
                break
    return cfg
