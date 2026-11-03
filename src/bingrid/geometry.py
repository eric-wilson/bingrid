"""CadQuery geometry construction for Gridfinity frames.

Responsibility boundary: this module turns a validated :class:`GridConfig`
into a CadQuery solid. It performs no I/O and no argument parsing.

Design:
    * ``PlateFeature`` is an abstraction (Open/Closed Principle). Each feature
      knows how to apply itself to the running solid. Adding a new feature
      (feet, labels, stacking lips, connectors) means adding a class, not
      editing the builder.
    * ``GridfinityPlate`` orchestrates the base box and the feature list.
    * Cell-center iteration lives in one helper (DRY) so every feature walks
      the grid the same way.
"""
from __future__ import annotations

import math
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Iterator, List, Tuple

import cadquery as cq

from .config import (
    BinConfig,
    CanDispenserConfig,
    ConnectorConfig,
    GridConfig,
    HolderConfig,
    PATTERN_CELL,
    PATTERN_WALL,
    STACK_INSET,
    Plane,
    _hexagon,
    can_test_dims,
    channel_top_z,
    finger_notch_polygon,
    floor_top_z,
    hex_vertex_axis,
    pad_polygons,
    side_pattern_cells,
    side_pattern_field,
    wedge_polygon,
)


def dovetail_profile(
    connector: ConnectorConfig, male: bool
) -> "List[Tuple[float, float]]":
    """The 2-D trapezoid points for one dovetail (narrow mouth, wide depth).

    Returns the EXACT ``pts_local`` point list ``ConnectorFeature._dovetail``
    has always built, lifted out so BOTH the plate connector and the can joint
    build from one source. Points are ``(u, v)`` with ``u`` along the mating
    edge and ``v`` along the reach direction, already SIGNED by the reach
    direction (``+depth`` for a male tab, ``-depth`` for a female slot) and
    shrunk by ``connector.clearance`` per side only when ``male`` (a sliding
    fit). The caller only maps each ``(u, v)`` onto its chosen frame -- it does
    NOT re-apply the sign or the shrink:

        * a male tab is undersized by ``clearance`` per side and reaches
          ``+depth`` (projects out of the mating face);
        * a female slot stays nominal and reaches ``-depth`` (bites in).

    Keeping the sign/shrink inside the helper is what lets both the XY-edge
    plate connector and the Z-axis can joint reuse the same points while leaving
    ``ConnectorFeature`` byte-identical.
    """
    reach = connector.depth if male else -connector.depth
    shrink = connector.clearance if male else 0.0
    half_mouth = (connector.width - 2 * shrink) / 2
    half_inner = (connector.inner_width - 2 * shrink) / 2
    return [
        (-half_mouth, 0.0),
        (half_mouth, 0.0),
        (half_inner, reach),
        (-half_inner, reach),
    ]


def _loft_profile(
    planes: Tuple[Plane, ...],
    *,
    base_z: float,
    center: Tuple[float, float] = (0.0, 0.0),
) -> cq.Workplane:
    """Loft a square profile from its ordered ``planes``, bottom-up.

    This is the single CadQuery call chain behind the baseplate socket, the bin
    foot, and the stacking lip, so all three stay geometrically consistent by
    construction. The call chain is pinned exactly: one leading
    ``.workplane(offset=base_z)`` on a fresh ``cq.Workplane("XY")`` then the
    first rect (the first plane's z is folded into ``base_z``, never issued as a
    separate zero offset), one ``.workplane(offset=Δz).rect(...)`` per
    subsequent plane, one ``.loft(combine=True)``, and always one final
    ``.translate((cx, cy, 0))`` (a no-op translate is still emitted so socket,
    foot, and lip share an identical chain).
    """
    if planes[0].z != 0:
        raise ValueError("first profile plane must sit at z=0")

    size0 = planes[0].size
    wp = cq.Workplane("XY").workplane(offset=base_z).rect(size0, size0)
    for prev, plane in zip(planes, planes[1:]):
        wp = wp.workplane(offset=plane.z - prev.z).rect(plane.size, plane.size)
    return wp.loft(combine=True).translate((center[0], center[1], 0))


def _rounded_rect_wire(
    size: float, radius: float, z: float, cx: float, cy: float
) -> cq.Wire:
    """A square wire of side ``size`` with rounded corners, at height ``z``.

    Centered on ``(cx, cy)``. The four corners are 90 deg arcs of ``radius``
    whose arc centers sit at ``+-(size/2 - radius)`` from the center, so a stack
    of these wires (with ``radius`` tapering per plane) keeps every corner's arc
    center on the same vertical line -- the key to the foot staying concentric
    with the body corner above it. ``radius <= 0`` yields a sharp square.
    """
    h = size / 2.0
    r = max(0.0, min(radius, h))
    if r <= 1e-9:
        pts = [(-h, -h), (h, -h), (h, h), (-h, h), (-h, -h)]
        return cq.Wire.makePolygon(
            [cq.Vector(cx + x, cy + y, z) for x, y in pts]
        )

    a = h - r  # corner-arc center offset from the square center

    def v(x: float, y: float) -> cq.Vector:
        return cq.Vector(cx + x, cy + y, z)

    def arc(center: Tuple[float, float],
            start: Tuple[float, float],
            end: Tuple[float, float]) -> cq.Edge:
        # 90 deg arc from ``start`` to ``end`` about ``center`` (radius r). The
        # mid point lies on the bisector of the two endpoint directions.
        dx = (start[0] - center[0]) + (end[0] - center[0])
        dy = (start[1] - center[1]) + (end[1] - center[1])
        n = math.hypot(dx, dy)
        mid = (center[0] + r * dx / n, center[1] + r * dy / n)
        return cq.Edge.makeThreePointArc(v(*start), v(*mid), v(*end))

    line = lambda p0, p1: cq.Edge.makeLine(v(*p0), v(*p1))  # noqa: E731
    edges = [
        line((-a, -h), (a, -h)),            # bottom straight
        arc((a, -a), (a, -h), (h, -a)),     # bottom-right corner
        line((h, -a), (h, a)),              # right straight
        arc((a, a), (h, a), (a, h)),        # top-right corner
        line((a, h), (-a, h)),              # top straight
        arc((-a, a), (-a, h), (-h, a)),     # top-left corner
        line((-h, a), (-h, -a)),            # left straight
        arc((-a, -a), (-h, -a), (-a, -h)),  # bottom-left corner
    ]
    return cq.Wire.assembleEdges(edges)


def _rounded_rect_wire_wl(
    w: float, l: float, radius: float, z: float, cx: float, cy: float
) -> cq.Wire:
    """A ``w`` x ``l`` rectangle wire with rounded corners, at height ``z``.

    The rectangular sibling of :func:`_rounded_rect_wire` (which rounds a
    square). Centered on ``(cx, cy)``; the four corners are 90 deg arcs of
    ``radius`` whose centers sit at ``(+-(w/2 - r), +-(l/2 - r))``. Clamped so
    ``radius`` never exceeds half the shorter side. ``radius <= 0`` yields a
    sharp rectangle. Used to sweep a rounded interior opening (lip cavity) whose
    corners stay concentric with the outer rounded corners.
    """
    hw, hl = w / 2.0, l / 2.0
    r = max(0.0, min(radius, hw, hl))

    def v(x: float, y: float) -> cq.Vector:
        return cq.Vector(cx + x, cy + y, z)

    if r <= 1e-9:
        pts = [(-hw, -hl), (hw, -hl), (hw, hl), (-hw, hl), (-hw, -hl)]
        return cq.Wire.makePolygon([v(*p) for p in pts])

    ax = hw - r  # corner-arc center offset in x
    ay = hl - r  # corner-arc center offset in y

    def arc(center: Tuple[float, float],
            start: Tuple[float, float],
            end: Tuple[float, float]) -> cq.Edge:
        dx = (start[0] - center[0]) + (end[0] - center[0])
        dy = (start[1] - center[1]) + (end[1] - center[1])
        n = math.hypot(dx, dy)
        mid = (center[0] + r * dx / n, center[1] + r * dy / n)
        return cq.Edge.makeThreePointArc(v(*start), v(*mid), v(*end))

    line = lambda p0, p1: cq.Edge.makeLine(v(*p0), v(*p1))  # noqa: E731
    edges = [
        line((-ax, -hl), (ax, -hl)),           # bottom straight
        arc((ax, -ay), (ax, -hl), (hw, -ay)),  # bottom-right corner
        line((hw, -ay), (hw, ay)),             # right straight
        arc((ax, ay), (hw, ay), (ax, hl)),     # top-right corner
        line((ax, hl), (-ax, hl)),             # top straight
        arc((-ax, ay), (-ax, hl), (-hw, ay)),  # top-left corner
        line((-hw, ay), (-hw, -ay)),           # left straight
        arc((-ax, -ay), (-hw, -ay), (-ax, -hl)),  # bottom-left corner
    ]
    return cq.Wire.assembleEdges(edges)


def _loft_rounded_foot(
    planes: Tuple[Plane, ...],
    corner_radius,
    *,
    center: Tuple[float, float] = (0.0, 0.0),
) -> cq.Solid:
    """Loft a foot whose corners are rounded concentric with the body.

    ``corner_radius`` is a callable mapping a plane's square ``size`` to that
    plane's corner radius (``BinConfig.foot_corner_radius``), so the radius
    tapers up the profile while every plane's corner arc stays on the same
    vertical centerline. Lofting explicit rounded-rect wires (rather than
    filleting the finished square foot) guarantees a watertight solid whose
    corners align with the body's, closing the foot-to-body corner gap.
    """
    cx, cy = center
    wires = [
        _rounded_rect_wire(p.size, corner_radius(p.size), p.z, cx, cy)
        for p in planes
    ]
    # ``ruled=True`` so the surface between planes is a straight (ruled) blend,
    # matching the straight interpolation of the square ``_loft_profile``. A
    # smooth (B-spline) loft bulges the cross-section outward between the sharp
    # base wire and the rounded wires above, which would widen the foot near the
    # base and bind in the socket; the ruled loft keeps the foot at or inside
    # the square foot's size at every level, so seating clearance is preserved.
    return cq.Solid.makeLoft(wires, ruled=True)


class PlateFeature(ABC):
    """A transformation applied to the plate solid."""

    @abstractmethod
    def apply(self, model: cq.Workplane, config: GridConfig) -> cq.Workplane:
        """Return a new solid with this feature applied."""
        raise NotImplementedError


def _cells(
    config: GridConfig,
) -> Iterator[Tuple[int, int, float, float, float, float]]:
    """Yield (i, j, cx, cy, w, l) for every cell, centered on the origin.

    ``w`` / ``l`` are the cell's X / Y size: ``pitch`` for a standard cell,
    smaller for a partial (drawer-fill) cell.
    """
    xs, ys = config.col_centers, config.row_centers
    ws, ls = config.cell_widths, config.cell_lengths
    for i in range(config.grid_x):
        for j in range(config.grid_y):
            yield i, j, xs[i], ys[j], ws[i], ls[j]


def _cell_centers(config: GridConfig) -> Iterator[Tuple[int, int, float, float]]:
    """Yield (i, j, cx, cy) for every cell, centered on the origin."""
    for i, j, cx, cy, _w, _l in _cells(config):
        yield i, j, cx, cy


class CellOpeningFeature(PlateFeature):
    """Cuts a cell opening in each cell.

    Two styles are supported (``config.opening_style``):

    * ``socket`` (default) reproduces the standard Gridfinity baseplate socket
      measured from the reference part: a 45 deg lead-in chamfer at the mouth,
      a straight vertical section, then a 45 deg chamfer down to the narrow
      bottom. This is what lets a bin foot seat and stay compatible across
      tiled plates.
    * ``taper`` is the legacy simple full-height draft funnel.

    When ``config.floor`` is 0 the opening punches fully through (open floor);
    otherwise it stops at the top of the floor, leaving a solid base.
    """

    def apply(self, model: cq.Workplane, config: GridConfig) -> cq.Workplane:
        for _i, _j, cx, cy, w, l in _cells(config):
            if w == config.pitch and l == config.pitch:
                # Standard cell: the original, regression-pinned code path.
                model = model.cut(self._opening(cx, cy, config))
            elif config.cell_has_opening(w, l):
                model = model.cut(self._partial_opening(cx, cy, w, l, config))
            # else: too small for an opening -> left solid (a spacer strip).
        return model

    def _partial_opening(
        self, cx: float, cy: float, w: float, l: float, config: GridConfig
    ) -> cq.Workplane:
        """The opening for a partial (``w`` x ``l`` < pitch) cell.

        The same profile as a full cell, with every cross-section shrunk by the
        cell's shortfall on each axis (``pitch - w`` in X, ``pitch - l`` in Y),
        so the wall between this cell and its neighbours keeps the standard
        thickness and the profile heights are unchanged -- a "squished"
        rectangular socket. Corner arcs keep the full cell's concentric radius
        (clamped to the shorter side), so they stay concentric with the outer
        corner family.
        """
        if config.opening_style == "socket":
            return self._partial_socket_opening(cx, cy, w, l, config)
        return self._partial_taper_opening(cx, cy, w, l, config)

    @classmethod
    def _partial_socket_opening(
        cls, cx: float, cy: float, w: float, l: float, config: GridConfig
    ) -> cq.Workplane:
        p = config.profile
        height = config.resolved_height
        floor_top = cls._floor_top(config)
        dx, dy = config.pitch - w, config.pitch - l
        z_prof_bot = height - p.total_height

        wires = [
            _rounded_rect_wire_wl(
                plane.size - dx,
                plane.size - dy,
                p.opening_corner_radius(plane.size) if p.corner_radius > 0 else 0.0,
                plane.z,
                cx,
                cy,
            )
            for plane in p.profile_planes()
        ]
        socket = (
            cq.Workplane("XY")
            .newObject([cq.Solid.makeLoft(wires, ruled=True)])
            .translate((0, 0, z_prof_bot))
        )

        bottom_w, bottom_l = p.bottom_opening - dx, p.bottom_opening - dy
        shaft_bottom = floor_top if config.floor > 0 else -1.0
        shaft_height = z_prof_bot - shaft_bottom
        result = socket
        if shaft_height > 1e-6:
            result = result.union(
                cq.Workplane("XY")
                .center(cx, cy)
                .box(bottom_w, bottom_l, shaft_height, centered=(True, True, False))
                .translate((0, 0, shaft_bottom))
            )
        return result.union(
            cq.Workplane("XY")
            .center(cx, cy)
            .box(p.mouth_opening - dx, p.mouth_opening - dy, 1,
                 centered=(True, True, False))
            .translate((0, 0, height))
        )

    @staticmethod
    def _partial_taper_opening(
        cx: float, cy: float, w: float, l: float, config: GridConfig
    ) -> cq.Workplane:
        height = config.resolved_height
        floor_top = config.floor
        top_w, top_l = w - config.wall, l - config.wall
        span = height - floor_top
        inset = (
            2 * span * math.tan(math.radians(config.taper.angle_deg))
            if config.taper.enabled else 0.0
        )
        bot_w, bot_l = max(top_w - inset, 0.5), max(top_l - inset, 0.5)
        under = 1.0 if config.floor == 0 else 0.0  # punch through an open floor
        body = (
            cq.Workplane("XY")
            .workplane(offset=floor_top)
            .rect(bot_w, bot_l)
            .workplane(offset=span)
            .rect(top_w, top_l)
            .loft(combine=True)
            .translate((cx, cy, 0))
        )
        body = body.union(
            cq.Workplane("XY").center(cx, cy)
            .box(top_w, top_l, 1, centered=(True, True, False))
            .translate((0, 0, height))
        )
        if under:
            body = body.union(
                cq.Workplane("XY").center(cx, cy)
                .box(bot_w, bot_l, 1, centered=(True, True, False))
                .translate((0, 0, -1))
            )
        return body

    def _opening(self, cx: float, cy: float, config: GridConfig) -> cq.Workplane:
        if config.opening_style == "socket":
            return self._socket_opening(cx, cy, config)
        return self._taper_opening(cx, cy, config)

    @staticmethod
    def _floor_top(config: GridConfig) -> float:
        """Z of the cut's lower limit: the top of the floor (0 if open)."""
        return config.floor

    @classmethod
    def _socket_opening(
        cls, cx: float, cy: float, config: GridConfig
    ) -> cq.Workplane:
        p = config.profile
        height = config.resolved_height
        floor_top = cls._floor_top(config)

        # The socket profile stacks from its narrow bottom up to the wide mouth
        # at the top face. Everything below the bottom chamfer is cut straight
        # down to the floor (or 1mm past the base for an open floor) so a bin
        # foot clears and the piece prints cleanly.
        mouth = p.mouth_opening
        bottom = p.bottom_opening

        z_prof_bot = height - p.total_height  # bottom of lower chamfer

        # Lofted socket from the shared profile: bottom (narrow) -> vertical
        # (top_opening) -> mouth (wide) at the top face. The interior opening
        # corners are rounded CONCENTRIC with the reference outer corner (a real
        # Gridfinity socket cavity curves on its inner corners all the way up,
        # not a sharp square) -- exactly the concentric model the bin foot/lip
        # already use, so the socket, foot, and lip stay a consistent rounded
        # family. ``profile.opening_corner_radius`` maps each plane's square
        # opening to its concentric radius (growing up toward the mouth);
        # ``_loft_rounded_foot`` lofts the rounded-rect wires exactly like the
        # foot. Only the opening CURVE changes -- the plane sizes/heights (hence
        # the socket opening widths a bin foot seats against) are untouched.
        # ``corner_radius <= 0`` falls back to the sharp shared ``_loft_profile``
        # so the socket, foot, and lip stay in lockstep in the square case.
        planes = p.profile_planes()
        if p.corner_radius > 0:
            socket_solid = _loft_rounded_foot(
                planes, p.opening_corner_radius, center=(cx, cy)
            )
            socket = cq.Workplane("XY").newObject([socket_solid])
            # ``_loft_rounded_foot`` lofts wires at their own z; shift the stack
            # up to the socket profile bottom (``_loft_profile`` folds this into
            # ``base_z``). The planes start at z=0, so a single translate aligns
            # the rounded socket with the sharp-socket position exactly.
            socket = socket.translate((0, 0, z_prof_bot))
        else:
            socket = _loft_profile(
                planes, base_z=z_prof_bot, center=(cx, cy)
            )

        # Straight shaft from the floor top up to the bottom of the socket, at
        # the socket's narrowest size, so the whole opening is continuous.
        shaft_bottom = floor_top if config.floor > 0 else -1.0
        shaft_height = z_prof_bot - shaft_bottom
        parts = [socket]
        if shaft_height > 1e-6:
            shaft = (
                cq.Workplane("XY")
                .center(cx, cy)
                .box(bottom, bottom, shaft_height, centered=(True, True, False))
                .translate((0, 0, shaft_bottom))
            )
            parts.append(shaft)

        # Over-cut 1mm above the top face so the mouth punches cleanly.
        over_top = (
            cq.Workplane("XY")
            .center(cx, cy)
            .box(mouth, mouth, 1, centered=(True, True, False))
            .translate((0, 0, height))
        )
        parts.append(over_top)

        result = parts[0]
        for part in parts[1:]:
            result = result.union(part)
        return result

    @staticmethod
    def _taper_opening(cx: float, cy: float, config: GridConfig) -> cq.Workplane:
        height = config.resolved_height
        floor_top = config.floor
        top = config.pitch - config.wall  # Opening size at the top face
        span = height - floor_top          # Cut only above the floor

        if not config.taper.enabled:
            # Straight cut from the floor up, slightly over-tall at the top.
            box_h = span + 1 + (1 if config.floor == 0 else 0)
            z0 = floor_top - (1 if config.floor == 0 else 0)
            return (
                cq.Workplane("XY")
                .center(cx, cy)
                .box(top, top, box_h, centered=(True, True, False))
                .translate((0, 0, z0))
            )

        # Draft: shrink the bottom so walls lean outward toward the top.
        inset = 2 * span * math.tan(math.radians(config.taper.angle_deg))
        bottom = max(top - inset, 0.5)  # Never collapse the bottom to nothing

        solid = (
            cq.Workplane("XY")
            .workplane(offset=floor_top)
            .rect(bottom, bottom)
            .workplane(offset=span)
            .rect(top, top)
            .loft(combine=True)
            .translate((cx, cy, 0))
        )
        over_top = (
            cq.Workplane("XY")
            .center(cx, cy)
            .box(top, top, 1, centered=(True, True, False))
            .translate((0, 0, height))
        )
        result = solid.union(over_top)
        if config.floor == 0:
            over_bottom = (
                cq.Workplane("XY")
                .center(cx, cy)
                .box(bottom, bottom, 1, centered=(True, True, False))
                .translate((0, 0, -1))
            )
            result = result.union(over_bottom)
        return result


class MagnetPocketFeature(PlateFeature):
    """Magnet pockets, horizontal (edge) or vertical (bottom face).

    Horizontal pockets are drilled inward from the four outer edges so magnets
    pull neighbouring tiles together. Because a horizontal hole is an overhang,
    it prints oval unless shaped: the default ``teardrop`` shape adds a pointed
    roof (a printable overhang) above the circle so the bore stays round where
    the magnet seats. A ``round`` shape is available for comparison.

    Vertical pockets are drilled up into the bottom face (axis along Z); each
    layer is a flat circle, so they print perfectly round with no overhang.
    """

    def apply(self, model: cq.Workplane, config: GridConfig) -> cq.Workplane:
        if not config.magnet.enabled:
            return model
        if config.magnet.orientation == "horizontal":
            for origin, direction in self._horizontal_placements(config):
                if self._blocked_by_connector(origin, direction, config):
                    continue
                model = model.cut(self._horizontal_pocket(origin, direction, config))
        else:
            for cx, cy in self._vertical_placements(config):
                if self._hits_slot(cx, cy, config):
                    continue
                model = model.cut(self._vertical_pocket(cx, cy, config))
        return model

    @staticmethod
    def _blocked_by_connector(
        origin: Tuple[float, float, float],
        direction: Tuple[float, float, float],
        config: GridConfig,
    ) -> bool:
        """Whether an edge pocket would overlap that edge's dovetail (a slot
        would break into it; a tab would cover its mouth). Connectors sit on
        cell boundaries and pockets at cell centers, so this only trips for a
        very narrow partial cell next to the connector junction."""
        if not config.connector.enabled:
            return False
        m = config.magnet
        reach = m.bore_radius + (m.teardrop_peak if m.shape == "teardrop" else 0)
        clear = config.connector.inner_width / 2 + reach \
            + config.CONNECTOR_MIN_RIB_WALL
        for edge, ((sx, sy), (nx, ny)) in ConnectorFeature.edge_anchors(
                config).items():
            if edge not in config.resolved_connector_edges:
                continue
            if (nx, ny) != (-direction[0], -direction[1]):
                continue  # a different edge
            if abs((origin[0] - sx) * -ny + (origin[1] - sy) * nx) < clear:
                return True
        return False

    @staticmethod
    def _hits_slot(px: float, py: float, config: GridConfig) -> bool:
        """Whether a bottom pocket at ``(px, py)`` would break into a dovetail
        slot (both sit near the cell corners at an edge rib); such pockets are
        skipped so the neighbour's tab never lands on a magnet."""
        r = config.magnet.bore_radius + config.CONNECTOR_MIN_RIB_WALL
        half = config.connector.inner_width / 2
        for (sx, sy), (nx, ny) in ConnectorFeature.slot_footprints(config):
            dx, dy = px - sx, py - sy
            along = abs(dx * -ny + dy * nx)   # offset along the edge
            inward = -(dx * nx + dy * ny)     # distance in from the edge line
            if along < half + r and -r < inward < config.connector.depth + r:
                return True
        return False

    # --- horizontal (edge) pockets ----------------------------------------

    @staticmethod
    def _horizontal_placements(
        config: GridConfig,
    ) -> List[Tuple[Tuple[float, float, float], Tuple[float, float, float]]]:
        """One placement per edge cell, on each of the four outer edges.

        A single generator for all four edges removes the near-duplicate loops
        the original script had (DRY).
        """
        z = config.resolved_height / 2
        placements: List[
            Tuple[Tuple[float, float, float], Tuple[float, float, float]]
        ] = []

        half_w, half_l = config.width / 2, config.length / 2

        # Bottom and top edges (vary X), pointing inward along Y. Centers come
        # from the config so partial (drawer-fill) cells line up with the same
        # cell on the neighbouring plate.
        for x in config.col_centers:
            placements.append(((x, -half_l, z), (0, 1, 0)))
            placements.append(((x, half_l, z), (0, -1, 0)))

        # Left and right edges (vary Y), pointing inward along X.
        for y in config.row_centers:
            placements.append(((-half_w, y, z), (1, 0, 0)))
            placements.append(((half_w, y, z), (-1, 0, 0)))

        return placements

    @classmethod
    def _horizontal_pocket(
        cls,
        origin: Tuple[float, float, float],
        direction: Tuple[float, float, float],
        config: GridConfig,
    ) -> cq.Solid:
        m = config.magnet
        cylinder = cq.Solid.makeCylinder(
            m.bore_radius,
            m.pocket_depth,
            cq.Vector(*origin),
            cq.Vector(*direction),
        )
        if m.shape != "teardrop":
            return cylinder
        return cylinder.fuse(cls._teardrop_roof(origin, direction, config))

    @staticmethod
    def _teardrop_roof(
        origin: Tuple[float, float, float],
        direction: Tuple[float, float, float],
        config: GridConfig,
    ) -> cq.Solid:
        """A wedge above the bore whose apex points up (+Z).

        The roof is a triangular prism extruded along the pocket axis. Its base
        spans the bore diameter at the circle's horizontal mid-line and rises to
        a point above, so the printed overhang never exceeds the teardrop angle.
        """
        m = config.magnet
        r = m.bore_radius
        peak = r + m.teardrop_peak  # apex height above the bore center
        ox, oy, oz = origin
        dx, dy, dz = direction

        # Cross-section triangle in the plane perpendicular to the axis, defined
        # in (horizontal-tangent u, vertical z). Base at z=0 across the diameter,
        # apex at z=peak. The axis is horizontal, so u is the in-plane horizontal
        # tangent: perpendicular to both the axis and world Z.
        ux, uy = -dy, dx  # horizontal tangent (axis is in XY, so this is in XY)

        def pt(u: float, z: float) -> cq.Vector:
            return cq.Vector(ox + ux * u, oy + uy * u, oz + z)

        tri = [pt(-r, 0.0), pt(r, 0.0), pt(0.0, peak)]
        wire = cq.Wire.makePolygon(tri + [tri[0]])
        face = cq.Face.makeFromWires(wire)
        return cq.Solid.extrudeLinear(
            face, cq.Vector(dx, dy, dz) * m.pocket_depth
        )

    # --- vertical (bottom-face) pockets -----------------------------------

    @staticmethod
    def _vertical_placements(config: GridConfig) -> List[Tuple[float, float]]:
        """Pockets in the solid crossbars, offset from each cell center.

        A vertical pocket must land in material, not in a cell opening. We place
        four per cell, offset toward the cell corners by ``corner_offset`` so
        they sit in the crossbar/rim walls that surround each opening. This
        mirrors the Gridfinity convention of magnets near the base corners.
        """
        # Offset from a cell center to its magnet ring: just inside the wall so
        # the bore stays within the solid border around the opening.
        half_open = (config.pitch - config.wall) / 2
        offset = half_open + config.wall / 2 - config.magnet.bore_radius - 0.5
        offset = max(offset, 0.0)

        # Keep the same distance from the cell EDGE in a partial cell, so the
        # pocket sits in the same wall material; if a partial cell is too narrow
        # for two pockets on an axis, use one, centered on that axis.
        edge_gap = config.pitch / 2 - offset
        r = config.magnet.bore_radius

        def axis_offsets(size: float) -> Tuple[float, ...]:
            if size == config.pitch:
                return (-offset, offset)
            o = size / 2 - edge_gap
            return (-o, o) if o > r else (0.0,)

        placements: List[Tuple[float, float]] = []
        for _i, _j, cx, cy, w, l in _cells(config):
            for ox in axis_offsets(w):
                for oy in axis_offsets(l):
                    placements.append((cx + ox, cy + oy))
        return placements

    @staticmethod
    def _vertical_pocket(cx: float, cy: float, config: GridConfig) -> cq.Solid:
        m = config.magnet
        # Drill up from z=0 (bottom face) by the pocket depth.
        return cq.Solid.makeCylinder(
            m.bore_radius,
            m.pocket_depth,
            cq.Vector(cx, cy, 0.0),
            cq.Vector(0, 0, 1),
        )


class ConnectorFeature(PlateFeature):
    """Vertical dovetail connectors for tiling frames together.

    A female slot is cut into the +X and +Y outer edges; a male tab is added
    to the -X and -Y edges. Because both are generated from one profile helper,
    a tab on one tile mates the slot on the next by construction. The male tab
    is shrunk by ``clearance`` per side so it slides rather than jams.
    """

    def apply(self, model: cq.Workplane, config: GridConfig) -> cq.Workplane:
        if not config.connector.enabled:
            return model

        # Each edge is described by its dovetail position and outward normal. A
        # slot digs inward (opposite the normal); a tab grows outward (along
        # it), so the tab on one tile's -X edge mates the slot on its
        # neighbour's +X. The dovetail sits on the cell boundary nearest the
        # edge middle -- in the rib between two cells, the only solid material
        # at a Gridfinity plate edge -- not at a cell center, where it would cut
        # into the socket and land on the edge magnet pocket.
        edges = self.edge_anchors(config)

        # Female slots on +X and +Y; male tabs on -X and -Y. Only the edges in
        # ``resolved_connector_edges`` get one (all four for a standalone tile;
        # just the plate-to-plate seams in a drawer layout).
        wanted = config.resolved_connector_edges
        for edge in ("+x", "+y"):
            if edge not in wanted:
                continue
            center, normal = edges[edge]
            model = model.cut(self._dovetail(config, center, normal, male=False))
        for edge in ("-x", "-y"):
            if edge not in wanted:
                continue
            center, normal = edges[edge]
            model = model.union(self._dovetail(config, center, normal, male=True))
        return model

    @staticmethod
    def edge_anchors(
        config: GridConfig,
    ) -> "dict[str, Tuple[Tuple[float, float], Tuple[float, float]]]":
        """``edge -> (dovetail center on the edge line, outward normal)``."""
        half_w, half_l = config.width / 2, config.length / 2
        cx, cy = config.connector_x, config.connector_y
        return {
            "+x": ((half_w, cy), (1.0, 0.0)),
            "+y": ((cx, half_l), (0.0, 1.0)),
            "-x": ((-half_w, cy), (-1.0, 0.0)),
            "-y": ((cx, -half_l), (0.0, -1.0)),
        }

    @classmethod
    def slot_footprints(
        cls, config: GridConfig
    ) -> "List[Tuple[Tuple[float, float], Tuple[float, float]]]":
        """``(center, outward normal)`` of every female slot actually cut."""
        if not config.connector.enabled:
            return []
        anchors = cls.edge_anchors(config)
        return [anchors[e] for e in ("+x", "+y")
                if e in config.resolved_connector_edges]

    @staticmethod
    def _dovetail(
        config: GridConfig,
        center: Tuple[float, float],
        outward: Tuple[float, float],
        male: bool,
    ) -> cq.Workplane:
        """Build one dovetail prism (trapezoid extruded through the height).

        ``outward`` is the edge's outward unit normal. A male tab extrudes along
        it (projecting past the edge); a female slot extrudes against it (biting
        into the wall). The trapezoid is narrow at the mouth (the edge line) and
        wide at depth, so a tab locks into a slot. Sharing one profile keeps tab
        and slot complementary by construction.
        """
        cx, cy = center
        nx, ny = outward
        # Stops below the socket's top lead-in chamfer (see connector_height).
        height = config.connector_height

        # Edge-tangent unit vector (perpendicular to the normal) runs along u.
        tx, ty = -ny, nx

        # Local trapezoid points as (u along edge, v along normal direction).
        # The sign of the reach (+depth tab / -depth slot) and the male-only
        # per-side shrink both live inside dovetail_profile, so this placement
        # stays byte-identical to the original hand-rolled point list.
        pts_local = dovetail_profile(config.connector, male)
        world_pts = [
            (cx + tx * u + nx * v, cy + ty * u + ny * v) for u, v in pts_local
        ]

        return (
            cq.Workplane("XY")
            .polyline(world_pts)
            .close()
            .extrude(height)
        )


class GridfinityPlate:
    """Builds a Gridfinity frame solid from a :class:`GridConfig`."""

    def __init__(self, config: GridConfig, features: List[PlateFeature] | None = None):
        self.config = config
        # Default feature pipeline; callers may inject their own ordering.
        # Connectors run last so tabs attach to the finished outer wall.
        self.features = features or [
            CellOpeningFeature(),
            MagnetPocketFeature(),
            ConnectorFeature(),
        ]

    def build(self) -> cq.Workplane:
        model = cq.Workplane("XY").box(
            self.config.width,
            self.config.length,
            self.config.resolved_height,
            centered=(True, True, False),
        )
        for feature in self.features:
            model = feature.apply(model, self.config)
        return model


# =========================================================================
# Gridfinity bin builder
# =========================================================================


class BinFeature(ABC):
    """A transformation applied to the bin solid.

    A sibling of :class:`PlateFeature` typed against :class:`BinConfig` rather
    than :class:`GridConfig`, so each builder's feature list stays type-correct
    and self-documenting. Adding a bin feature means adding a class.
    """

    @abstractmethod
    def apply(self, model: cq.Workplane, config: BinConfig) -> cq.Workplane:
        """Return a new solid with this feature applied."""
        raise NotImplementedError


def _bin_cell_centers(config: BinConfig) -> Iterator[Tuple[int, int, float, float]]:
    """Yield (i, j, cx, cy) for every bin cell, centered on the origin.

    Foot centers use the full ``grid*pitch`` PITCH lattice (NOT the undersized
    bin ``width = grid_x*pitch - 0.5``) so a multi-cell bin's feet register with
    the plate's sockets, which sit on the pitch lattice.
    """
    for i in range(config.grid_x):
        for j in range(config.grid_y):
            cx = -config.grid_x * config.pitch / 2 + (i + 0.5) * config.pitch
            cy = -config.grid_y * config.pitch / 2 + (j + 0.5) * config.pitch
            yield i, j, cx, cy


class BinBodyFeature(BinFeature):
    """The outer body box, spanning z=base_height..total_height.

    MUST be the first feature: ``GridfinityBin.build`` seeds an empty workplane,
    so this feature disregards the (empty) incoming model and returns a freshly
    built box. Every later feature unions/cuts onto a non-empty solid.
    """

    def apply(self, model: cq.Workplane, config: BinConfig) -> cq.Workplane:
        body = cq.Workplane("XY").box(
            config.width,
            config.length,
            config.body_height,
            centered=(True, True, False),
        )
        # Round the four outer vertical corners so the footprint is a rounded
        # rectangle (real Gridfinity), letting bins stack/seat cleanly. A fillet
        # on the ``|Z`` edges only removes material inside the bounding box, so
        # the overall footprint stays N*42-0.5. Guarded on > 0 so corner_radius=0
        # keeps the old sharp box.
        if config.corner_radius > 0:
            body = body.edges("|Z").fillet(config.corner_radius)
        return body.translate((0, 0, config.base_height))


class BinFootFeature(BinFeature):
    """The foot plug under each cell: the socket's solid mate.

    The foot shares the socket's z orientation (narrow at low z, wide at high
    z); it is the socket's SOLID complement, not a z-flipped profile. Lofted
    over z=0..profile.total_height at each pitch-lattice cell center, its top
    ``base_overlap`` is buried in the body so only ``base_height`` protrudes to
    plug into the socket.
    """

    def apply(self, model: cq.Workplane, config: BinConfig) -> cq.Workplane:
        planes = config.profile.foot_planes(config.foot_clearance)
        for _i, _j, cx, cy in _bin_cell_centers(config):
            foot = self._foot(planes, config, cx, cy)
            model = model.union(foot)
        return model

    @staticmethod
    def _foot(
        planes: Tuple[Plane, ...], config: BinConfig, cx: float, cy: float
    ) -> cq.Workplane:
        """One foot plug, rounded concentric with the body (or sharp at r=0).

        With ``corner_radius > 0`` the foot is lofted from rounded-rect wires
        whose per-plane radius comes from ``config.foot_corner_radius`` so its
        corners taper up the profile and stay vertically aligned with the body
        corners above -- no bind when stacking/seating, no open corner sliver.
        ``corner_radius == 0`` keeps the original sharp-square loft via the
        shared :func:`_loft_profile` (socket/foot/lip stay in lockstep).
        """
        if config.corner_radius <= 0:
            return _loft_profile(planes, base_z=0.0, center=(cx, cy))
        solid = _loft_rounded_foot(
            planes, config.foot_corner_radius, center=(cx, cy)
        )
        return cq.Workplane("XY").newObject([solid])


class HollowInteriorFeature(BinFeature):
    """Cuts the open-top cavity from ``cavity_bottom`` up through the mouth.

    The cut box is ``inner_width x inner_length`` and runs from
    ``config.cavity_bottom`` (= max(floor, base_height)) up to the top face
    plus a 1 mm over-cut so the mouth punches cleanly. The lip sits above
    ``total_height`` so the cavity cut never touches it.
    """

    def apply(self, model: cq.Workplane, config: BinConfig) -> cq.Workplane:
        bottom = config.cavity_bottom
        height = config.total_height - bottom + 1.0  # +1 mm over-cut
        cavity = cq.Workplane("XY").box(
            config.inner_width,
            config.inner_length,
            height,
            centered=(True, True, False),
        )
        # Round the cavity's four inner vertical corners CONCENTRIC with the
        # outer body corners (a real Gridfinity interior is rounded, not a sharp
        # square). The cavity box is inset ``wall`` per side from the footprint
        # and shares its center, so filleting the ``|Z`` edges to
        # ``cavity_corner_radius`` (= corner_radius - wall) keeps the inner arc
        # centers on the same vertical line as the outer corners -- uniform wall
        # thickness around the corner. Guarded on > 0 so a sharp outer (or a
        # wall >= corner_radius) keeps the old square cavity.
        cr = config.cavity_corner_radius
        if cr > 0:
            cavity = cavity.edges("|Z").fillet(cr)
        cavity = cavity.translate((0, 0, bottom))
        return model.cut(cavity)


def _rect_loft(
    sizes: Tuple[Tuple[float, float, float], ...],
    *,
    base_z: float,
    center: Tuple[float, float] = (0.0, 0.0),
) -> cq.Workplane:
    """Loft a rectangular profile from ordered ``(z, w, l)`` planes, bottom-up.

    The rectangular sibling of :func:`_loft_profile` (which lofts squares). The
    perimeter stacking-lip opening is not square -- a 2x1 bin's interior is
    ~81 x 39 mm -- so the lip's rectangular socket cross-section is swept with
    this helper. The call chain mirrors ``_loft_profile``: one leading
    ``.workplane(offset=base_z)`` then one ``.rect`` per plane, a single
    ``.loft(combine=True)``, and a final ``.translate``.
    """
    z0, w0, l0 = sizes[0]
    if z0 != 0:
        raise ValueError("first profile plane must sit at z=0")
    wp = cq.Workplane("XY").workplane(offset=base_z).rect(w0, l0)
    for (pz, _pw, _pl), (z, w, l) in zip(sizes, sizes[1:]):
        wp = wp.workplane(offset=z - pz).rect(w, l)
    return wp.loft(combine=True).translate((center[0], center[1], 0))


def _rounded_rect_loft(
    sizes: Tuple[Tuple[float, float, float], ...],
    corner_radius,
    *,
    base_z: float,
    center: Tuple[float, float] = (0.0, 0.0),
) -> cq.Workplane:
    """Loft a rounded-rect profile from ordered ``(z, w, l)`` planes, bottom-up.

    The rounded-corner sibling of :func:`_rect_loft`. ``corner_radius`` is a
    callable mapping a plane's ``(w, l)`` to that plane's corner radius, so the
    interior opening's corners stay CONCENTRIC with the outer corners at every
    level (the radius shrinks per side as the opening narrows, keeping one arc
    center line). Lofting explicit rounded-rect wires (``ruled=True`` straight
    blend, matching :func:`_rect_loft`) yields a watertight cut tool whose inner
    vertical corners are rounded. ``z`` of the first plane must be 0.
    """
    z0, w0, l0 = sizes[0]
    if z0 != 0:
        raise ValueError("first profile plane must sit at z=0")
    cx, cy = center
    wires = [
        _rounded_rect_wire_wl(w, l, corner_radius(w, l), base_z + z, cx, cy)
        for (z, w, l) in sizes
    ]
    solid = cq.Solid.makeLoft(wires, ruled=True)
    return cq.Workplane("XY").newObject([solid])


class StackingLipFeature(BinFeature):
    """An additive perimeter rim that mirrors the Gridfinity socket cross-section.

    Entirely additive above z=total_height: a solid rim ring (outer =
    width x length) occupies z=total_height..total_height+lip_h, and a
    rectangular socket-shaped cavity -- swept around the WHOLE perimeter rather
    than stamped once in the center -- is cut from it. The cavity opening spans
    nearly the full interior footprint (close to inner_width x inner_length), so
    the bin is genuinely open-top across its whole footprint, not capped by a
    solid deck with one small hole.

    The rim steps inward from the body interior to form a seating ledge, the
    measured lip cross-section seen around the perimeter: a self-supporting
    lead-in down from the interior, a straight vertical seat run at the measured
    seat opening (``lip_seat_opening`` = 37.70), then a flared mouth at the top
    face. Because the seat opening is ``foot_straight_opening + 2*lip_clearance``
    -- the SAME 37.70 as the baseplate socket seat -- a stacked bin's foot seats
    on the ledge exactly the way it seats in a plate socket, keeping the
    baseplate socket, the bin foot, and the bin lip in lockstep (DRY).

    Self-skips when the config disables the lip. Runs last so it attaches to the
    finished wall.
    """

    def apply(self, model: cq.Workplane, config: BinConfig) -> cq.Workplane:
        if not config.stacking_lip:
            return model
        return model.union(self.lip_solid(config))

    @staticmethod
    def lip_solid(config: BinConfig) -> cq.Workplane:
        """The lip rim (outer ring minus the perimeter socket cavity).

        Built in world coordinates so :meth:`GridfinityBin.build_split` can hand
        back a lip that is already aligned to the body at z=total_height.
        """
        z0 = config.total_height
        ring = (
            cq.Workplane("XY")
            .box(
                config.width,
                config.length,
                config.lip_h,
                centered=(True, True, False),
            )
            .translate((0, 0, z0))
        )
        # Round the rim's four outer vertical corners to the SAME radius as the
        # body so the shared outer footprint matches (the body and the lip ring
        # share the N*42-0.5 rounded-rectangle footprint). Done before the
        # cavity cut; a fillet on the ``|Z`` edges never grows the bounding box.
        if config.corner_radius > 0:
            ring = ring.edges("|Z").fillet(config.corner_radius)
        # The perimeter socket cavity is the MEASURED lip cross-section mirrored
        # into the rim, bottom-up over z=0..lip_h (= the measured lip height):
        #   * at the lip base (z=0) the opening equals the body interior, so the
        #     cavity is CONTINUOUS with the body cavity below -- no downward
        #     step, no flat ledge,
        #   * a bottom LEAD-IN narrows the opening from the interior to the
        #     measured seat as z rises; at the defaults it runs 0.70/side over a
        #     0.70 mm rise = exactly 45 deg (the self-supporting limit),
        #   * a straight vertical SEAT run (the ledge a stacked bin's base drops
        #     onto) at the measured 37.70 seat opening, then
        #   * the flared MOUTH (widest) at the top face -- an upward-facing
        #     surface, so it is self-supporting regardless of angle.
        # ``config.lip_planes()`` is the single source of these (z, w, l) planes
        # (seat = inner - 2*lip_seat_step, mouth = width - 2*lip_mouth_inset), so
        # the opening tracks the interior across the whole perimeter and the lip
        # seat matches the baseplate socket seat by construction.
        sizes = config.lip_planes()
        mouth_w, mouth_l = sizes[-1][1], sizes[-1][2]  # the top (mouth) plane
        # The lip opening's inner corners are ROUNDED CONCENTRIC with the outer
        # rim corners, exactly like the body cavity below -- a real Gridfinity
        # lip has a rounded inner opening, not a sharp square. Each plane's
        # opening (w, l) is inset ``(width - w)/2`` per side from the footprint
        # (same inset on both axes: the mouth/seat step in symmetrically), so
        # its concentric corner radius is ``corner_radius - inset``, derived via
        # ``BinConfig.interior_corner_radius`` (DRY; no second radius constant).
        # At r=0 this falls back to the sharp rect loft.
        if config.corner_radius > 0:
            def _lip_corner_radius(w: float, l: float) -> float:
                inset = (config.width - w) / 2.0
                return config.interior_corner_radius(inset, min(w, l))

            cavity = _rounded_rect_loft(
                sizes, _lip_corner_radius, base_z=z0, center=(0.0, 0.0)
            )
        else:
            cavity = _rect_loft(sizes, base_z=z0, center=(0.0, 0.0))
        # Over-cut 1 mm above the ring top so the mouth punches cleanly.
        over_top = (
            cq.Workplane("XY")
            .box(mouth_w, mouth_l, 1.0, centered=(True, True, False))
            .translate((0, 0, z0 + config.lip_h))
        )
        return ring.cut(cavity).cut(over_top)


class PocketGridFeature(BinFeature):
    """Subtracts the R x C item-pocket array from the hollow interior.

    A SUBTRACTIVE feature (the locked v1 decision): it cuts the pocket grid
    directly from the SOLID interior of the body (the pockets ARE the
    hollowing), reusing the ``cavity_bottom`` clamp so a pocket never breaches
    the foot/floor. The ribs between pockets are the solid left standing. The
    plain :class:`HollowInteriorFeature` is NOT run alongside this feature -- a
    full-cavity cut would leave nothing for the pockets to carve. The
    alternative (an additive rib lattice) is deliberately not built in v1.

    Round pockets are a vertical cylinder cut (axis +Z -- prints round, no
    teardrop); rect pockets are a filleted rounded-rect prism cut (internal
    corners rounded to ``pocket_corner_radius``). Each tool over-cuts 1 mm above
    the body top so the pocket opening punches cleanly at the mouth, and each
    floor sits at ``total_height - resolved_pocket_depth`` clamped to
    ``>= cavity_bottom``.

    The pocket block spans ``cols*pocket_w + (cols-1)*pocket_wall`` x the row
    equivalent; when ``center_grid`` it is centered on the origin, otherwise
    (``--pack``) it is pushed to the ``-x/-y`` corner so the leftover margin is
    one contiguous open strip.

    The feature carries its own :class:`HolderConfig` (the pocket spec is
    holder-specific), so :class:`GridfinityBin` is driven by the inner
    ``BinConfig`` exactly as for a plain bin -- the body/foot/hollow/lip
    features read the bin config they expect -- while this feature reads the
    holder config it was constructed with. The builder stays untouched and the
    holder generator simply injects this feature into the pipeline (Open/Closed).
    """

    def __init__(self, holder: HolderConfig):
        self.holder = holder

    def apply(self, model: cq.Workplane, config: BinConfig) -> cq.Workplane:
        config = self.holder
        rows, cols = config.grid_rows, config.grid_cols
        if rows < 1 or cols < 1:
            return model

        # Pocket floor z: down from the body top by the resolved depth, clamped
        # no lower than the cavity bottom (the same clamp the hollow body uses),
        # so the foot/floor region is never breached.
        floor_z = config.total_height - config.resolved_pocket_depth
        floor_z = max(floor_z, config.cavity_bottom)
        # Over-cut 1 mm above the body top so the opening punches at the mouth.
        cut_height = config.total_height - floor_z + 1.0

        # Grid origin. The block of whole pockets spans ``block_x`` x ``block_y``;
        # centering puts its center on the origin, packing pushes it to the
        # -x/-y corner of the interior so the leftover is one contiguous strip.
        block_x = cols * config.pocket_w + (cols - 1) * config.pocket_wall
        block_y = rows * config.pocket_d + (rows - 1) * config.pocket_wall
        if config.center_grid:
            x0 = -block_x / 2.0
            y0 = -block_y / 2.0
        else:
            # Pack toward the -x/-y corner: the block starts at the interior's
            # low corner, so the whole leftover margin sits on the +x/+y side.
            x0 = -config.interior_w / 2.0
            y0 = -config.interior_l / 2.0

        for i in range(cols):
            for j in range(rows):
                cx = x0 + (i + 0.5) * config.pocket_pitch_x
                cy = y0 + (j + 0.5) * config.pocket_pitch_y
                model = model.cut(
                    self._pocket(config, cx, cy, floor_z, cut_height)
                )
        return model

    @staticmethod
    def _pocket(
        config: HolderConfig,
        cx: float,
        cy: float,
        floor_z: float,
        cut_height: float,
    ) -> cq.Workplane:
        """One pocket cut tool, centered on ``(cx, cy)`` with floor at ``floor_z``.

        Flat (the default, current behavior verbatim) -- round: a vertical
        cylinder of ``pocket_dia`` diameter; rect: a box of ``pocket_w x
        pocket_d`` with its four vertical edges filleted to
        ``pocket_corner_radius`` (guarded on > 0, the same pattern the body and
        cavity use).

        Upright: a thin rounded-RECTANGLE slot of ``pocket_w x pocket_d`` built
        exactly like the flat rect pocket -- regardless of ``pocket_shape`` (a
        round disc standing on edge needs a rect slot, NOT a cylinder, so this
        branch never reads ``pocket_dia``). The ``|Z`` fillet is clamped to
        ``min(pocket_corner_radius, pocket_w/2 - eps)`` so the thin axis never
        over-fillets into a non-manifold tool.

        All tools are ``cut_height`` tall so they over-cut the mouth.
        """
        if config.orientation == "upright":
            pocket = cq.Workplane("XY").box(
                config.pocket_w,
                config.pocket_d,
                cut_height,
                centered=(True, True, False),
            )
            if config.pocket_corner_radius > 0:
                radius = min(
                    config.pocket_corner_radius, config.pocket_w / 2.0 - 1e-6
                )
                if radius > 0:
                    pocket = pocket.edges("|Z").fillet(radius)
            return pocket.translate((cx, cy, floor_z))

        if config.pocket_shape == "round":
            solid = cq.Solid.makeCylinder(
                config.pocket_dia / 2.0,
                cut_height,
                cq.Vector(cx, cy, floor_z),
                cq.Vector(0, 0, 1),
            )
            return cq.Workplane("XY").newObject([solid])

        pocket = cq.Workplane("XY").box(
            config.pocket_w,
            config.pocket_d,
            cut_height,
            centered=(True, True, False),
        )
        if config.pocket_corner_radius > 0:
            pocket = pocket.edges("|Z").fillet(config.pocket_corner_radius)
        return pocket.translate((cx, cy, floor_z))


class GridfinityBin:
    """Builds a hollow open-top Gridfinity bin solid from a :class:`BinConfig`."""

    def __init__(self, config: BinConfig, features: List[BinFeature] | None = None):
        self.config = config
        # Default pipeline. BinBodyFeature MUST stay first (it builds the body
        # from an empty seed); every later feature unions/cuts onto it. The lip
        # feature self-skips when stacking_lip is False.
        self.features = features or [
            BinBodyFeature(),
            BinFootFeature(),
            HollowInteriorFeature(),
            StackingLipFeature(),
        ]

    def build(self) -> cq.Workplane:
        """Full bin: body + foot + hollow interior + optional lip."""
        model = cq.Workplane("XY")
        for feature in self.features:
            model = feature.apply(model, self.config)
        return model

    def build_split(self) -> Tuple[cq.Workplane, cq.Workplane]:
        """Return (body_without_lip, lip) split along the z=total_height plane.

        The body runs the pipeline with :class:`StackingLipFeature` omitted; the
        lip is built standalone in world coordinates so the two meshes load
        pre-aligned. Raises ``ValueError`` when there is no lip to split.
        """
        if not self.config.stacking_lip:
            raise ValueError("no stacking lip to split")
        body_features = [
            f for f in self.features if not isinstance(f, StackingLipFeature)
        ]
        body = cq.Workplane("XY")
        for feature in body_features:
            body = feature.apply(body, self.config)
        lip = StackingLipFeature.lip_solid(self.config)
        return body, lip


# =========================================================================
# Can-storage gravity dispenser builder
# =========================================================================


# Side-wall cutout pattern library constants (NOT CLI flags in v1):
# PATTERN_CELL / PATTERN_WALL / STACK_INSET now live in config.py (re-imported
# above) so the CadQuery-free --scale factory can read them; the features read
# the per-config values (config.pattern_cell / pattern_wall / pattern_web /
# stack_inset), which equal these constants on a full-size config.


@dataclass(frozen=True)
class SegmentSpec:
    """Per-segment facts a :class:`DispenserFeature` needs, built by the
    generator (NOT the config) so the frozen config stays length-independent.

    One :class:`CanDispenserConfig` + a different ``SegmentSpec`` builds each
    segment. ``index`` is 0-based; ``count`` is the total segment count;
    ``length`` is this segment's roll-axis (X) length (``config.seg_length``);
    ``is_front`` carries the front lip (the ``x = 0`` low end of the whole
    shelf), ``is_back`` carries the full-height back stop; ``male_pos`` /
    ``female_neg`` say which X-seam joint faces this segment carries
    (``male_pos`` on the ``+X``/back face, ``female_neg`` on the ``-X``/front
    face). ``floor_base_z`` is the continuous-ramp floor offset
    ``index * seg_length * tan(radians(slope_deg))`` so a split shelf's floor is
    one unbroken ramp (no sawtooth at seams -- design Finding 2).
    """

    index: int
    count: int
    length: float
    is_front: bool
    is_back: bool
    male_pos: bool
    female_neg: bool
    floor_base_z: float


class DispenserFeature(ABC):
    """A transformation applied to one can-dispenser segment solid.

    A sibling of :class:`BinFeature` / :class:`PlateFeature` typed against
    :class:`CanDispenserConfig` plus the per-segment :class:`SegmentSpec`, so
    the dispenser's feature list stays type-correct. Adding a dispenser feature
    means adding a class, not editing the builder (Open/Closed).
    """

    @abstractmethod
    def apply(
        self,
        model: cq.Workplane,
        config: CanDispenserConfig,
        segment: SegmentSpec,
    ) -> cq.Workplane:
        """Return a new solid with this feature applied."""
        raise NotImplementedError


def _floor_top_z(
    config: CanDispenserConfig, segment: SegmentSpec, x: float
) -> float:
    """Sloped floor-top elevation at local ``x`` of one segment, mm.

    Every segment stands on ``bottom_z`` (= 0). The floor top is one
    continuous ramp across the whole shelf: ``floor_slab`` above the bed at the
    shelf's front, rising ``tan(slope_deg)`` per mm of X. Segment ``k`` starts
    ``floor_base_z`` up that ramp (its floor slab is that much thicker), so its
    local back meets segment ``k+1``'s local front at the same Z -- no sawtooth
    on a flat shelf. This is the single datum the floor, channel, lip, pattern
    and joint features all read.
    """
    return floor_top_z(config, segment.floor_base_z, x)


def _channel_top_z(config: CanDispenserConfig) -> float:
    """Underside of the top rail, mm -- the same Z on every segment because
    every segment is built to the shared flat-top ``shelf_height``."""
    return config.bottom_z + config.shelf_height - config.top_rail


def _xz_prism(points, width: float) -> cq.Workplane:
    """Extrude a closed (x, z) polygon ``width`` across Y, centered on y = 0."""
    return (
        cq.Workplane("XZ")
        .polyline(list(points))
        .close()
        .extrude(width)
        # extrude is in -Y from the XZ plane; recenter on y = 0.
        .translate((0.0, width / 2.0, 0.0))
    )


def _lane_channel(
    config: CanDispenserConfig, length: float, height: float, over: float = 2.0
) -> cq.Workplane:
    """The rolling-channel cut tool for the lane, running along X.

    A box spanning ``length + 2*over`` along X (with ``over`` over-cut at each
    end so the seam faces open cleanly and cans pass between segments),
    ``height`` across Z, ``lane_width`` across Y, centered on the origin; the
    caller places it in Z. The corners are left square: a can lies with its
    axis across the lane (Y), so its Y-Z section is a full rectangle and any
    corner fillet here would bite the can rims.
    """
    return cq.Workplane("YZ").box(
        config.lane_width,
        height,
        length + 2 * over,
        centered=(True, True, True),
    )


class LaneShellFeature(DispenserFeature):
    """The outer box with the rolling channel cut through along X.

    FIRST feature in the pipeline: it seeds the solid from an empty workplane
    (like :class:`BinBodyFeature`), builds the ``seg_length (X) x outer_width
    (Y) x shelf_height (Z)`` shell with its bottom on ``bottom_z`` (= 0), rounds
    the four outer X-running corners for printability, then cuts the lane
    channel through the whole segment along X (open on both X seam faces so cans
    pass between segments). Every segment shares ``shelf_height`` so a split
    shelf has one flat top. The segment is built in its own local frame with
    ``x`` in ``[0, seg_length]`` and ``z`` from ``bottom_z``.
    """

    def apply(
        self,
        model: cq.Workplane,
        config: CanDispenserConfig,
        segment: SegmentSpec,
    ) -> cq.Workplane:
        length = segment.length
        shell = (
            cq.Workplane("XY")
            .box(
                length,
                config.outer_width,
                config.shelf_height,
                centered=(False, True, False),
            )
            .translate((0.0, 0.0, config.bottom_z))
        )
        # Round the four outer X-running corners (never grows the footprint).
        r = min(config.outer_width, config.shelf_height) / 2.0
        corner = min(config.wall, r - 1e-6)
        if corner > 0:
            edges = shell.edges("|X")
            if config.gridfinity_base and segment.is_front:
                # The Gridfinity foot is unioned onto the bottom and covers
                # the bottom corners; a bottom fillet there only meets the
                # foot's corner cones near-tangentially, which leaves an
                # invalid, non-watertight solid at some widths (e.g. the
                # padded 16in soda lane). Round the top corners only.
                edges = edges.edges(">Z")
            shell = edges.fillet(corner)
        # Cut the rolling channel from this segment's LOWEST floor top (its
        # local front) to the underside of the shared top rail. The SlopedFloor
        # feature then fills the ramp wedge back in, so the vertical clearance
        # over the floor shrinks front->back to exactly lane_bore at the back
        # of the BACK segment -- never less than lane_bore anywhere.
        channel_z0 = _floor_top_z(config, segment, 0.0)
        channel_z1 = _channel_top_z(config)
        channel = _lane_channel(
            config, length, channel_z1 - channel_z0
        ).translate((length / 2.0, 0.0, (channel_z0 + channel_z1) / 2.0))
        return shell.cut(channel)


class SlopedFloorFeature(DispenserFeature):
    """The solid, watertight sloped floor -- the no-pattern rolling surface.

    Fills the solid below the rolling channel with a floor whose TOP surface
    starts at ``floor_slab + segment.floor_base_z`` at the segment's local front
    (``x = 0``) and rises by ``slope_rise_x`` to its local back
    (``x = seg_length``), measured from the segment's own flat bottom on
    ``z = 0``. Because each segment's ``floor_base_z`` is offset by the
    per-segment rise, the assembled floor is one continuous ramp on a flat shelf
    (no sawtooth -- design Finding 2). The ``lane_bore`` clearance is measured
    vertically (Z) and is at least ``lane_bore`` everywhere.

    Implemented as a UNION of a solid ramp wedge into the channel void: the
    floor top surface is a plane tilted about Y, filling everything below it
    inside the lane footprint. The slab is solid (carries no pattern).
    """

    def apply(
        self,
        model: cq.Workplane,
        config: CanDispenserConfig,
        segment: SegmentSpec,
    ) -> cq.Workplane:
        length = segment.length
        # A prism whose cross-section (in the X-Z plane) is the solid region
        # BELOW the sloped floor-top line, spanning the lane width in Y. Its
        # base is buried half a wall into the solid floor slab the shell kept
        # under the channel, so the union fuses without poking below z=0.
        base_z = config.bottom_z + config.wall / 2.0
        pts = [
            (0.0, base_z),
            (length, base_z),
            (length, _floor_top_z(config, segment, length)),
            (0.0, _floor_top_z(config, segment, 0.0)),
        ]
        wedge = (
            cq.Workplane("XZ")
            .polyline(pts)
            .close()
            .extrude(config.lane_width)
            # extrude is in -Y from the XZ plane; recenter across the lane.
            .translate((0.0, config.lane_width / 2.0, 0.0))
        )
        return model.union(wedge)


class FrontLipFeature(DispenserFeature):
    """On ``is_front`` only: the front retaining lip across the lane width.

    A solid, un-cut portion of the front wall (at the segment's local
    ``x = 0`` face) rising ``front_lip_z`` from the floor front edge, spanning
    the lane width in Y, with the front face open above it (the grab/dispense
    opening). The lip catches the lead can without trapping it (its height is
    capped at the can radius -- see ``front_lip_z``). Its roll-axis footprint is
    one ``wall`` (``front_lip_base_x``). On non-front segments the seam face is
    open lane.
    """

    def apply(
        self,
        model: cq.Workplane,
        config: CanDispenserConfig,
        segment: SegmentSpec,
    ) -> cq.Workplane:
        if not segment.is_front:
            return model
        if segment.is_back:
            # Single piece: it prints standing on its back wall (-X up), where
            # a vertical lip's inner face would be a lane-wide ceiling. A 45
            # deg wedge (same height, buried in the floor) prints cleanly.
            return model.union(
                _xz_prism(wedge_polygon(config), config.lane_width)
            )
        front_floor_top = _floor_top_z(config, segment, 0.0)
        lip = (
            cq.Workplane("XY")
            .box(
                config.front_lip_base_x,
                config.lane_width,
                config.front_lip_z,
                centered=(False, True, False),
            )
            .translate((0.0, 0.0, front_floor_top))
        )
        return model.union(lip)


class BackStopFeature(DispenserFeature):
    """On ``is_back`` only: the full-height solid back wall.

    A solid end wall rising the full ``shelf_height`` at the segment's local
    back face (``x = seg_length``), spanning the lane width, closing the back so
    cans don't roll out while you load from the front. On non-back segments the
    seam face is open lane so the channel is continuous across the joint.
    """

    def apply(
        self,
        model: cq.Workplane,
        config: CanDispenserConfig,
        segment: SegmentSpec,
    ) -> cq.Workplane:
        if not segment.is_back:
            return model
        stop = (
            cq.Workplane("XY")
            .box(
                config.wall,
                config.lane_width,
                config.shelf_height,
                centered=(False, True, False),
            )
            .translate((segment.length - config.wall, 0.0, config.bottom_z))
        )
        return model.union(stop)


class SidePatternFeature(DispenserFeature):
    """Cut the hex / slots pattern into the two long side walls.

    Removes material only from the interior FIELD of each side wall (the two
    long ``+Y`` / ``-Y`` walls, running along X), keeping a
    ``config.pattern_wall`` solid border frame (top rail, bottom rail, both X
    edges) and the structural corners/rails intact. Cells are
    ``config.pattern_cell`` on a ``config.pattern_web`` lattice step (the
    ``PATTERN_CELL`` / ``PATTERN_WALL`` constants at full size). Self-skips entirely when
    ``side_pattern == "solid"`` (no cut).
    """

    def apply(
        self,
        model: cq.Workplane,
        config: CanDispenserConfig,
        segment: SegmentSpec,
    ) -> cq.Workplane:
        if config.side_pattern == "solid":
            return model
        # Interior field, inset pattern_wall from every edge of the side wall.
        # The tools span the full width in Y, so the field is bounded by the
        # lane void on both sides: the bottom FOLLOWS the sloped floor (no cell
        # dips below the local floor top + pattern_wall, so the solid floor --
        # the rolling surface -- is never cut) and the top never rises past the
        # underside of the top rail (so the rail / stack land is never cut).
        # The field math is the pure config.side_pattern_field (shared with the
        # --scale solid-fallback check).
        field = side_pattern_field(config, segment.length, segment.floor_base_z)
        if field is None:
            return model
        # Cut depth punches both side walls (over-cut beyond the full width).
        y_depth = config.outer_width + 2.0
        # Cells near a keepout (finger window, top dovetail pads, single-piece
        # wedge lip) are dropped whole by config.side_pattern_cells, so no rib
        # next to them is thinner than the pattern border and no full-width
        # tool tunnels through the wedge.
        cells = side_pattern_cells(
            config, segment.index, segment.length, segment.floor_base_z
        )
        tools = self._pattern_tools(config, cells, y_depth, segment.index)
        for tool in tools:
            model = model.cut(tool)
        return model

    def _pattern_tools(
        self,
        config: CanDispenserConfig,
        cells,
        y_depth: float,
        index: int = 0,
    ) -> "List[cq.Workplane]":
        cell = config.pattern_cell
        if config.side_pattern == "slots":
            return self._slot_tools(cells, y_depth, cell)
        return self._hex_tools(cells, y_depth, cell,
                               hex_vertex_axis(config, index))

    @staticmethod
    def _slot_tools(
        spans,
        y_depth: float,
        cell: float = PATTERN_CELL,
    ) -> "List[cq.Workplane]":
        """Vertical rounded-rect slots, ``PATTERN_CELL`` wide on a
        ``PATTERN_CELL + PATTERN_WALL`` step, from the local floor border
        (``floor_at`` at the slot's back edge, the higher side of the ramp) up
        to the top border. Slots too short to be a stadium are skipped.

        Each slot is a true stadium (``slot2D``: full-round ends) rather than a
        rect filleted to ``r - 1e-6``; that near-full fillet leaves a ~1e-6 mm
        flat sliver which tessellates into a broken, non-watertight mesh."""
        tools: "List[cq.Workplane]" = []
        for x, z0, slot_h in spans:
            slot = (
                cq.Workplane("XZ")
                .slot2D(slot_h, cell, angle=90)
                .extrude(y_depth)
                # The XZ-plane extrude grows toward -Y, so recenter by +y_depth/2
                # to span y = [-y_depth/2, +y_depth/2] (centered on 0) and punch
                # BOTH side walls; a -y_depth/2 shift lands the tool off the part.
                .translate(
                    (x, y_depth / 2.0, z0 + slot_h / 2.0)
                )
            )
            tools.append(slot)
        return tools

    @staticmethod
    def _hex_tools(
        centers,
        y_depth: float,
        cell: float = PATTERN_CELL,
        vertex: str = "z",
    ) -> "List[cq.Workplane]":
        """A honeycomb of hexagonal holes tiling the interior field, each
        ``PATTERN_CELL`` flat-to-flat on a true honeycomb lattice with a
        ``PATTERN_WALL`` web (config.hex_cell_centers). ``vertex`` is the
        model axis the hex vertices point along (config.hex_vertex_axis: a
        flat side faces print-up in the export pose, so each roof is one short
        horizontal bridge and the slanted sides are 30 deg from vertical).
        The XZ workplane's local (x, y) is model (X, Z), so the tool is the
        exact config._hexagon vertex list the keepout filter checked."""
        tools: "List[cq.Workplane]" = []
        outline = _hexagon(0.0, 0.0, cell, vertex)
        for x, z in centers:
            hexa = (
                cq.Workplane("XZ")
                .polyline(outline)
                .close()
                .extrude(y_depth)
                # The XZ-plane extrude grows toward -Y; recenter by
                # +y_depth/2 so the tool spans y = [-y_depth/2, +y_depth/2]
                # (centered on 0) and punches BOTH side walls.
                .translate((x, y_depth / 2.0, z))
            )
            tools.append(hexa)
        return tools


class SegmentJointFeature(DispenserFeature):
    """The integrated drop-in dovetail + snap-detent joint, in the floor slab.

    Lives entirely inside the SOLID floor slab at each X seam, below the
    rolling surface and out of the cans' path. Because the floor is one
    continuous ramp on a flat shelf, the slab at a seam is
    ``floor_slab + (k + 1) * slope_rise_x`` thick on BOTH mating faces, which is the
    material the joint is built from.

    * ``male_pos`` (the ``+X`` / back face): UNIONS a vertical dovetail tab
      projecting ``connector.depth`` past ``x = seg_length``, standing on
      ``bottom_z`` and flush with the female through-slot (seam floor -
      clearance), with a snap-detent bump on its tip at the original
      ``tab_height`` mid height.
    * ``female_neg`` (the ``-X`` / front face): CUTS the matching socket into
      the slab at ``x in [0, depth]`` as a THROUGH-slot (open at the bottom
      face and up into the lane, so the back piece drops past the top
      dovetail tab -- :class:`TopJointFeature`), with a detent dimple at its
      inner end. The male tab is FLUSH (``seam floor - clearance`` tall) and
      fills it; the detent keeps the original ``tab_height`` datum.

    Assembly: lower the back segment straight down onto the front segment's
    tab. The dovetail flare locks the seam against pulling apart along X, and
    the detent clicks home at full insertion. The trapezoid comes from the
    shared :func:`dovetail_profile` (which already applies the reach sign and
    the male clearance shrink); ``(u, v)`` maps to ``(Y, X)`` with ``v`` pointing
    AWAY from the mating face into each part's own side (``+X`` past the male
    face, ``+X`` into the female body).

    Self-skips when BOTH ``male_pos`` and ``female_neg`` are false, so a single segment gets NO dovetail.
    """

    @staticmethod
    def tab_height(config: CanDispenserConfig, seam_floor_z: float) -> float:
        """Tab height above ``bottom_z`` at a seam whose floor top is
        ``seam_floor_z``: one ``wall`` of floor plus the socket clearance stay
        solid above the socket, so the rolling surface is never breached."""
        return seam_floor_z - config.bottom_z - config.wall - config.clearance

    def apply(
        self,
        model: cq.Workplane,
        config: CanDispenserConfig,
        segment: SegmentSpec,
    ) -> cq.Workplane:
        if not segment.male_pos and not segment.female_neg:
            return model
        connector = config.joint.connector
        length = segment.length
        if segment.male_pos:
            seam_floor = _floor_top_z(config, segment, length)
            h_old = self.tab_height(config, seam_floor)
            h_tab = self._male_prism_height(config, seam_floor)
            if h_tab > 0:
                model = model.union(
                    self._male_tab(config, connector, length, h_tab, h_old)
                )
        if segment.female_neg:
            h_old = self.tab_height(config, _floor_top_z(config, segment, 0.0))
            top = self._female_slot_top(config, segment)
            model = model.cut(
                self._female_socket(config, connector, top, h_old)
            )
        return model

    @staticmethod
    def _male_prism_height(
        config: CanDispenserConfig, seam_floor_z: float
    ) -> float:
        """Height of the FLUSH male floor tab, mm: it fills the female
        through-slot up to ``clearance`` under the seam's floor top, so the
        lane floor over the seam has no pit (Decision 1c)."""
        return seam_floor_z - config.bottom_z - config.clearance

    @staticmethod
    def _female_slot_top(
        config: CanDispenserConfig, segment: SegmentSpec
    ) -> float:
        """Top Z of the female floor slot cut, mm: 1 mm over the floor top at
        the slot's inner end, i.e. a THROUGH-slot open into the lane, so the
        back piece drops past the front piece's top dovetail tab."""
        return _floor_top_z(config, segment, config.joint.connector.depth) + 1.0

    @classmethod
    def detent_z(cls, config: CanDispenserConfig, seam_floor_z: float) -> float:
        """Z of the snap detent (bump and dimple) at a seam, mm: mid height
        of the original closed-socket tab ``tab_height`` (unchanged datum)."""
        return config.bottom_z + cls.tab_height(config, seam_floor_z) / 2.0

    @staticmethod
    def _rail_prism(
        connector: ConnectorConfig,
        male: bool,
        x_face: float,
        z0: float,
        height: float,
    ) -> cq.Workplane:
        """Map the dovetail trapezoid ``(u, v)`` onto ``(Y, X)`` and extrude it
        ``height`` along Z from ``z0``.

        ``u`` (along the seam) -> Y. ``v`` is the reach, already signed by the
        helper (``+depth`` male / ``-depth`` female). The male tab sits on the
        ``+X`` side of its face (``x = x_face + v``); the female socket bites
        into the body that lies on the ``+X`` side of ITS face, so its frame
        maps ``x = x_face - v``. Both therefore run narrow at the mating face
        and flare wider away from it, so the tab slides in vertically and
        cannot pull out along X.
        """
        pts = dovetail_profile(connector, male)
        world_pts = [
            ((x_face + v) if male else (x_face - v), u) for u, v in pts
        ]
        return (
            cq.Workplane("XY")
            .polyline(world_pts)
            .close()
            .extrude(height)
            .translate((0.0, 0.0, z0))
        )

    @staticmethod
    def _detent_fits(config: CanDispenserConfig, height: float) -> bool:
        # ``>=`` mirrors the config guard (rejects ``joint_tab_height <
        # detent_dia``), so an accepted shelf never silently drops the detent.
        return height >= config.joint.detent_dia

    @classmethod
    def _male_tab(
        cls,
        config: CanDispenserConfig,
        connector: ConnectorConfig,
        length: float,
        height: float,
        detent_height: "float | None" = None,
    ) -> cq.Workplane:
        # The +X (back) seam face is at the segment's local back, x = length.
        # ``height`` is the prism height; ``detent_height`` (the original
        # closed-socket tab height) decides and places the detent, so the bump
        # never drifts with the flush prism.
        if detent_height is None:
            detent_height = height
        tab = cls._rail_prism(connector, True, length, config.bottom_z, height)
        if not cls._detent_fits(config, detent_height):
            return tab
        # Snap detent bump standing ``detent_depth`` proud of the tab tip (the
        # +X reach end), at mid tab height. A frustum dome welds cleanly (its
        # base ring sits flush, unlike a tangent spherical cap).
        tip_x = length + connector.depth
        bump = cls._detent_dome(config).translate(
            (tip_x, 0.0, config.bottom_z + detent_height / 2.0)
        )
        return tab.union(bump)

    @staticmethod
    def _detent_dome(config: CanDispenserConfig) -> cq.Workplane:
        """A ``detent_depth``-tall frustum dome of base diameter ``detent_dia``,
        pointing in ``+X`` (base ring in the Y-Z plane). Used as both the male
        bump (unioned) and the female dimple (cut) so they are complementary."""
        r = config.joint.detent_dia / 2.0
        return (
            cq.Workplane("YZ")
            .circle(r)
            .workplane(offset=config.joint.detent_depth)
            .circle(r * 0.5)
            .loft(combine=True)
        )

    @classmethod
    def _female_socket(
        cls,
        config: CanDispenserConfig,
        connector: ConnectorConfig,
        slot_top: float,
        detent_height: float,
    ) -> cq.Workplane:
        # The -X (front) seam face is at the segment's local front, x = 0. The
        # slot is over-cut 1 mm below bottom_z so it opens cleanly through
        # the bottom face (the drop-in entry) and runs up to ``slot_top``
        # (open into the lane: a through-slot the top tab can pass).
        over = 1.0
        z0 = config.bottom_z - over
        socket = cls._rail_prism(connector, False, 0.0, z0, slot_top - z0)
        if not cls._detent_fits(config, detent_height):
            return socket
        # Matching dimple at the socket's inner end (x = depth), pointing +X
        # deeper into the body, at the same mid tab height as the bump.
        dimple = cls._detent_dome(config).translate(
            (connector.depth, 0.0, config.bottom_z + detent_height / 2.0)
        )
        return socket.union(dimple)


class TopJointFeature(DispenserFeature):
    """The second (top) drop-in dovetail at each seam of a split shelf.

    The roof is only ``top_rail`` thick, so each seam face first gets a pad
    (:func:`config.pad_polygons`) hanging ``top_pad`` under the roof, ``cap``
    long at the seam, with a 45 deg chamfer on its interior side so it prints
    standing on end. The shelf height already includes ``top_pad_extra``, so
    the pad never enters the lane envelope.

    * ``male_pos``: a vertical dovetail tab (same profile, same male shrink as
      the floor joint) from the pad bottom, ``top_tab_height`` tall, its tip
      truncated ``clearance`` short of the socket end.
    * ``female_neg``: the nominal socket cut from 1 mm under the pad bottom up
      to the roof underside (full roof kept over it).

    Same Z slide as the floor joint, so both lock in ONE drop-in motion; no
    detent (the floor detent already holds Z).
    """

    def apply(
        self,
        model: cq.Workplane,
        config: CanDispenserConfig,
        segment: SegmentSpec,
    ) -> cq.Workplane:
        if not segment.male_pos and not segment.female_neg:
            return model
        male_pad, female_pad = pad_polygons(config, segment.index)
        width = config.lane_width + config.wall  # wall/2 into each side wall
        connector = config.joint.connector
        ct = channel_top_z(config)
        z_pb = ct - config.top_pad
        if segment.male_pos and male_pad is not None:
            model = model.union(_xz_prism(male_pad, width))
            model = model.union(
                self._male_top_tab(config, connector, segment.length, z_pb)
            )
        if segment.female_neg and female_pad is not None:
            model = model.union(_xz_prism(female_pad, width))
            over = 1.0
            socket = SegmentJointFeature._rail_prism(
                connector, False, 0.0, z_pb - over, ct - (z_pb - over)
            )
            model = model.cut(socket)
        return model

    @staticmethod
    def _male_top_tab(
        config: CanDispenserConfig,
        connector: ConnectorConfig,
        x_face: float,
        z0: float,
    ) -> cq.Workplane:
        """The male dovetail prism at ``x_face`` with its reach truncated to
        ``depth - clearance`` (same flanks, tip clearance for the slide)."""
        pts = dovetail_profile(connector, True)
        (_u0, _v0), (hm, _), (hi, depth), _ = pts
        reach = depth - config.clearance
        ht = hm + (hi - hm) * reach / depth
        world = [
            (x_face, -hm),
            (x_face, hm),
            (x_face + reach, ht),
            (x_face + reach, -ht),
        ]
        return (
            cq.Workplane("XY")
            .polyline(world)
            .close()
            .extrude(config.top_tab_height)
            .translate((0.0, 0.0, z0))
        )


class FingerCutoutFeature(DispenserFeature):
    """Finger notches through BOTH side walls at the lead can (front piece or
    single piece only), so the lead can can be pinched by its ends and slid
    straight out the front.

    The notch is the open-front pentagon of
    :func:`config.finger_notch_polygon`: open through the side wall's front
    edge (no wall between the fingers and the front of the shelf), closed at
    the back by a 45 deg apex, so it prints without sag standing on either
    end. The config guards keep a ``pattern_wall`` border to the lip, floor,
    roof, seam and pads, so the full-width tool only removes side-wall
    material (the lane is void there, above the lip). Self-skips when
    ``finger_cutout`` is off.
    """

    def apply(
        self,
        model: cq.Workplane,
        config: CanDispenserConfig,
        segment: SegmentSpec,
    ) -> cq.Workplane:
        if not config.finger_cutout or not segment.is_front:
            return model
        tool = _xz_prism(finger_notch_polygon(config), config.outer_width + 2.0)
        return model.cut(tool)


class StackInterfaceFeature(DispenserFeature):
    """Vertical stacking interface so one whole dispenser seats on another.

    A shallow registration lip proud of the TOP face and a matching recess in
    the BOTTOM face. Every segment shares the flat-top ``shelf_height`` and
    stands on ``bottom_z``, so the lip sits at ``bottom_z + shelf_height`` and
    the recess at ``bottom_z`` on EVERY segment -- the same Z across the whole
    shelf. Any two shelves with the same ``seg_length`` / segment count
    register segment-for-segment. The lip is ``stack_lip`` tall and the recess
    ``stack_recess`` (lip + clearance) deep, under a floor slab raised by the
    same depth (``floor_slab``). On a dovetail ``female_neg`` segment both
    start past the neighbour's male tab (:meth:`front_inset`). A
    Gridfinity-footed front segment keeps a solid bottom for the foot.
    Self-skips when ``stack`` is off.
    """

    INSET = STACK_INSET  # full-size per-side lug-ring inset, mm; features
                         # read config.stack_inset (scaled for --scale)

    def apply(
        self,
        model: cq.Workplane,
        config: CanDispenserConfig,
        segment: SegmentSpec,
    ) -> cq.Workplane:
        if not config.stack:
            return model
        length = segment.length
        x0 = self.front_inset(config, segment)
        inset = config.stack_inset
        lug_x = max(length - x0 - inset, 1.0)
        lug_y = max(config.outer_width - 2 * inset, 1.0)
        top_z = config.bottom_z + config.shelf_height
        bottom_z = config.bottom_z
        # Registration lip proud of the top face (helps the recess above seat).
        # Both X ends are 45 deg chamfers so neither end is a ledge when the
        # piece prints standing on end (the Y sides stay vertical).
        h = config.stack_lip
        lip = _xz_prism(
            [
                (x0, top_z),
                (x0 + lug_x, top_z),
                (x0 + lug_x - h, top_z + h),
                (x0 + h, top_z + h),
            ],
            lug_y,
        )
        model = model.union(lip)
        # The Gridfinity foot (front segment, when on) owns the bottom face and
        # seats in a baseplate, not on a lip; it is buried into the flat
        # bottom, so leave that face solid for it to fuse to.
        if config.gridfinity_base and segment.is_front:
            return model
        # Matching recess cut ``stack_recess`` (lip + clearance) into the bottom
        # face so the lip below seats fully and the shelf above rests on its
        # bottom face. The floor slab is raised by the same depth
        # (``floor_slab``), so a full ``wall`` of floor stays over the recess.
        # Over-cut 1 mm below bottom_z so the recess opens cleanly.
        # Its X ends are 45 deg chamfers parallel to the lip's, one clearance
        # off horizontally at every height (self-centering, interference-free).
        over = 1.0
        c = config.clearance
        d = config.stack_recess
        x_lo, x_hi = x0 - c, x0 + lug_x + c
        recess = _xz_prism(
            [
                (x_lo - over, bottom_z - over),
                (x_hi + over, bottom_z - over),
                (x_hi - d, bottom_z + d),
                (x_lo + d, bottom_z + d),
            ],
            lug_y + 2 * c,
        )
        return model.cut(recess)

    @classmethod
    def front_inset(
        cls, config: CanDispenserConfig, segment: SegmentSpec
    ) -> float:
        """Local X where the lip/recess start on this segment, mm.

        ``INSET`` everywhere except a dovetail ``female_neg`` segment: the
        front neighbour's male tab (plus its detent bump) fills
        ``x in [0, depth + detent_depth]`` of this segment's bottom face from
        z = 0, so the lip (and the matching recess above it) starts one
        ``clearance`` past that footprint. Otherwise the lip of the shelf below
        would land on the tab and hold a stacked shelf proud at every seam.
        Every shelf with the same segment specs gets the same start, so the
        lip and recess still register segment-for-segment.
        """
        if segment.female_neg:
            tab_reach = config.joint.connector.depth + config.joint.detent_depth
            return max(config.stack_inset, tab_reach + config.clearance)
        return config.stack_inset


class GridfinityBaseFeature(DispenserFeature):
    """Optional Gridfinity foot base on the ``is_front`` (first) segment only.

    Every segment's underside is flat on ``bottom_z`` (the ramp lives in the
    thickening floor slab, not the underside), so the foot needs no wedge pad:
    run :class:`BinFootFeature` on ``config.base_bin``, MIRROR the foot about
    XY (``z -> -z``, Z only -- no X/Y swap), translate it by
    ``(seg_length / 2, 0, bottom_z + base_overlap)`` so its top is buried
    ``base_overlap`` into the flat bottom and its body protrudes into
    ``z < 0``, and UNION it in. The shell bottom stays on ``z = 0`` so the
    footed front segment's floor and joint tab line up with the footless
    segments behind it. The foot lattice is origin-centered by
    ``_bin_cell_centers``, hence the ``seg_length / 2`` shift in X. Self-skips
    when off (the default).
    """

    def apply(
        self,
        model: cq.Workplane,
        config: CanDispenserConfig,
        segment: SegmentSpec,
    ) -> cq.Workplane:
        if not config.gridfinity_base or not segment.is_front:
            return model
        bin_cfg = config.base_bin
        foot_model = BinFootFeature().apply(cq.Workplane("XY"), bin_cfg)
        foot = foot_model.mirror(mirrorPlane="XY").translate(
            (segment.length / 2.0, 0.0, config.bottom_z + bin_cfg.base_overlap)
        )
        return model.union(foot)


class CanDispenser:
    """Builds one can-dispenser SEGMENT from config."""

    def __init__(
        self,
        config: CanDispenserConfig,
        features: "List[DispenserFeature] | None" = None,
    ):
        self.config = config
        # Default pipeline: shell first, joints/base last so they attach to the
        # finished wall (the same additive-features-run-last discipline the lip/
        # connector features already follow). SegmentJointFeature and
        # StackInterfaceFeature / GridfinityBaseFeature self-skip when disabled.
        self.features = features or [
            LaneShellFeature(),
            SlopedFloorFeature(),
            FrontLipFeature(),
            BackStopFeature(),
            SidePatternFeature(),
            FingerCutoutFeature(),
            SegmentJointFeature(),
            TopJointFeature(),
            StackInterfaceFeature(),
            GridfinityBaseFeature(),
        ]

    def build_segment(self, segment: SegmentSpec) -> cq.Workplane:
        """Run the feature pipeline for one segment."""
        model = cq.Workplane("XY")
        for feature in self.features:
            model = feature.apply(model, self.config, segment)
        return model

    def build_test_can(self) -> cq.Workplane:
        """The solid test can (``--test-can``) in its PRINT pose: standing
        upright (axis +Z, min z = 0, centred in XY) so it prints truly round,
        with both end edges chamfered (see :func:`can_test_dims`)."""
        dims = can_test_dims(self.config)
        return (
            cq.Workplane("XY")
            .circle(dims.dia / 2.0)
            .extrude(dims.length)
            .edges("%CIRCLE")
            .chamfer(dims.chamfer)
        )
