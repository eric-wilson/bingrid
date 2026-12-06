"""Dimensioned 2D drawings of a can dispenser, as a Markdown file with inline SVG.

``drawing_markdown(config, base)`` returns the document text and
``write_drawing(config, output_dir, base)`` writes ``<base>.drawing.md``.

Three views of the ASSEMBLED shelf (all segments joined), at the printed
``--scale``: side (X-Z), front (Y-Z) and top (X-Y). Every number comes from the
config properties, so the drawing cannot drift from the geometry. The side-wall
cutout pattern, finger notches and joint details are not drawn (the walls are
drawn solid); the views show the envelope, floor ramp, lip and lane.

Inline SVG renders in the VS Code / Kiro Markdown preview. GitHub strips inline
SVG from Markdown, so view the file locally.
"""
from __future__ import annotations

import math
from pathlib import Path

from ...config import CanDispenserConfig, floor_top_z

DRAWING_SUFFIX = ".drawing.md"

_INK = "#1f2933"
_DIM = "#c0392b"
_FILL = "#dbe4ee"
_SOLID = "#9fb3c8"
_CAN = "#f4d58d"


def _n(v: float) -> str:
    """Compact mm text: 114.485 -> '114.5', 66.0 -> '66'."""
    return f"{v:.1f}".rstrip("0").rstrip(".")


class _Svg:
    """Tiny SVG builder; coordinates are pixels (y down)."""

    def __init__(self, width: float, height: float) -> None:
        self.w = width
        self.h = height
        self.parts: "list[str]" = []

    def rect(self, x, y, w, h, fill="none", stroke=_INK, sw=1.5, dash=None):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        self.parts.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{d}/>'
        )

    def poly(self, pts, fill="none", stroke=_INK, sw=1.5):
        text = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
        self.parts.append(
            f'<polygon points="{text}" fill="{fill}" stroke="{stroke}" '
            f'stroke-width="{sw}"/>'
        )

    def line(self, x1, y1, x2, y2, stroke=_INK, sw=1.0, dash=None, arrows=False):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        m = ' marker-start="url(#a)" marker-end="url(#a)"' if arrows else ""
        self.parts.append(
            f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
            f'stroke="{stroke}" stroke-width="{sw}"{d}{m}/>'
        )

    def circle(self, cx, cy, r, fill="none", stroke=_INK, sw=1.0):
        self.parts.append(
            f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" fill="{fill}" '
            f'stroke="{stroke}" stroke-width="{sw}"/>'
        )

    def text(self, x, y, s, anchor="middle", color=_DIM, size=12, rotate=False):
        t = f' transform="rotate(-90 {x:.1f} {y:.1f})"' if rotate else ""
        self.parts.append(
            f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}" '
            f'font-family="sans-serif" font-size="{size}" fill="{color}"{t}>'
            f"{s}</text>"
        )

    def hdim(self, x1, x2, y, label, ext_from=None):
        """Horizontal dimension between pixel x1..x2 at pixel y; ``ext_from`` is
        the pixel y the extension lines start at."""
        if ext_from is not None:
            for x in (x1, x2):
                self.line(x, ext_from, x, y + 4, _DIM, 0.7, "3 2")
        self.line(x1, y, x2, y, _DIM, 1.0, arrows=True)
        self.text((x1 + x2) / 2, y - 4, label)

    def vdim(self, x, y1, y2, label, ext_from=None):
        """Vertical dimension between pixel y1..y2 at pixel x; ``ext_from`` is
        the pixel x the extension lines start at."""
        if ext_from is not None:
            for y in (y1, y2):
                self.line(ext_from, y, x + (4 if x < ext_from else -4), y,
                          _DIM, 0.7, "3 2")
        self.line(x, y1, x, y2, _DIM, 1.0, arrows=True)
        self.text(x - 5, (y1 + y2) / 2, label, rotate=True)

    def render(self) -> str:
        head = (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w:.0f}" '
            f'height="{self.h:.0f}" viewBox="0 0 {self.w:.0f} {self.h:.0f}">'
            '<defs><marker id="a" viewBox="0 0 10 10" refX="5" refY="5" '
            'markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
            f'<path d="M0,0 L10,5 L0,10 z" fill="{_DIM}"/></marker></defs>'
            f'<rect width="{self.w:.0f}" height="{self.h:.0f}" fill="white"/>'
        )
        return head + "".join(self.parts) + "</svg>"


def _side_view(cfg: CanDispenserConfig) -> str:
    """Side elevation (X front->back, Z up) of the assembled shelf."""
    length, body_h, lip = cfg.overall_length, cfg.shelf_height, cfg.stack_lip
    tall = body_h + lip
    ml, mr, mt, mb = 130.0, 90.0, 30.0, 95.0
    k = 700.0 / length
    svg = _Svg(ml + 700 + mr, mt + tall * k + mb)

    def px(x): return ml + x * k
    def py(z): return mt + (tall - z) * k

    tan = math.tan(math.radians(cfg.slope_deg))
    z0 = floor_top_z(cfg, 0.0, 0.0)
    z_end = z0 + length * tan
    roof_in = body_h - cfg.top_rail

    # Body outline and the solid floor wedge under the ramp.
    svg.rect(px(0), py(body_h), length * k, body_h * k, _FILL)
    svg.poly([(px(0), py(0)), (px(length), py(0)), (px(length), py(z_end)),
              (px(0), py(z0))], _SOLID)
    # Stack lip sits on the roof, inset from each end of the shelf.
    if lip > 0:
        inset = cfg.stack_inset
        svg.rect(px(inset), py(body_h + lip), (length - 2 * inset) * k,
                 lip * k, _SOLID)
    # Roof underside (top rail) and the front lip.
    svg.line(px(0), py(roof_in), px(length), py(roof_in), _INK, 0.8, "5 3")
    svg.rect(px(0), py(z0 + cfg.front_lip_z), cfg.front_lip_base_x * k,
             cfg.front_lip_z * k, _SOLID)
    # Seams between segments.
    for i in range(1, cfg.segment_count):
        x = i * cfg.seg_length
        svg.line(px(x), py(0), px(x), py(body_h), _INK, 0.8, "6 3")
    # Cans rolling on the ramp (illustrative: packed at can_dia spacing).
    r = cfg.can_dia / 2.0
    xc = cfg.front_lip_base_x + cfg.lane_bore / 2.0
    for i in range(max(0, cfg.capacity)):
        x = xc + i * cfg.can_dia
        if x + r > length:
            break
        zc = floor_top_z(cfg, 0.0, x) + cfg.clearance + r
        svg.circle(px(x), py(zc), r * k, _CAN, _INK, 0.8)

    base_y = py(0)
    svg.hdim(px(0), px(length), base_y + 28,
             f"overall length {_n(length)}", ext_from=base_y)
    if cfg.segment_count > 1:
        for i in range(cfg.segment_count):
            svg.hdim(px(i * cfg.seg_length), px((i + 1) * cfg.seg_length),
                     base_y + 60, f"segment {i + 1}: {_n(cfg.seg_length)}",
                     ext_from=base_y + 28)
    svg.vdim(px(length) + 30, py(0), py(tall),
             f"overall height {_n(tall)}", ext_from=px(length))
    svg.vdim(px(0) - 30, py(z0 + cfg.front_lip_z), py(roof_in),
             f"front opening {_n(cfg.front_opening_z)}", ext_from=px(0))
    svg.vdim(px(0) - 62, py(z0), py(z0 + cfg.front_lip_z),
             f"lip {_n(cfg.front_lip_z)}", ext_from=px(0))
    svg.vdim(px(0) - 94, py(0), py(z0), f"floor {_n(z0)}", ext_from=px(0))
    return svg.render()


def _front_view(cfg: CanDispenserConfig) -> str:
    """Front elevation (Y across, Z up), looking into the open lane."""
    width, body_h, lip = cfg.overall_width, cfg.shelf_height, cfg.stack_lip
    tall = body_h + lip
    ml, mr, mt, mb = 110.0, 90.0, 30.0, 85.0
    k = min(360.0 / width, 280.0 / tall)
    svg = _Svg(ml + width * k + mr, mt + tall * k + mb)

    def px(y): return ml + y * k
    def py(z): return mt + (tall - z) * k

    z0 = floor_top_z(cfg, 0.0, 0.0)
    roof_in = body_h - cfg.top_rail
    svg.rect(px(0), py(body_h), width * k, body_h * k, _SOLID)
    # Open lane window at the front piece (lane width x floor..roof underside).
    svg.rect(px(cfg.wall), py(roof_in), cfg.lane_width * k, (roof_in - z0) * k,
             "white")
    if lip > 0:
        inset = cfg.stack_inset
        svg.rect(px(inset), py(body_h + lip), (width - 2 * inset) * k, lip * k,
                 _SOLID)
    # A can seen end-on, resting on the floor.
    r = cfg.can_dia / 2.0
    svg.circle(px(width / 2), py(z0 + cfg.clearance + r), r * k, _CAN, _INK, 0.8)

    base_y = py(0)
    svg.hdim(px(0), px(width), base_y + 26,
             f"overall width {_n(width)}", ext_from=base_y)
    svg.hdim(px(cfg.wall), px(cfg.wall + cfg.lane_width), base_y + 58,
             f"lane width {_n(cfg.lane_width)}", ext_from=base_y)
    svg.vdim(px(width) + 30, py(0), py(tall),
             f"overall height {_n(tall)}", ext_from=px(width))
    svg.vdim(px(0) - 30, py(z0), py(roof_in),
             f"front headroom {_n(roof_in - z0)}", ext_from=px(0))
    svg.vdim(px(0) - 62, py(0), py(z0), f"floor {_n(z0)}", ext_from=px(0))
    return svg.render()


def _top_view(cfg: CanDispenserConfig) -> str:
    """Plan view (X front->back across, Y down) of the assembled shelf."""
    length, width = cfg.overall_length, cfg.overall_width
    ml, mr, mt, mb = 40.0, 90.0, 30.0, 95.0
    k = 700.0 / length
    svg = _Svg(ml + 700 + mr, mt + width * k + mb)

    def px(x): return ml + x * k
    def py(y): return mt + y * k

    svg.rect(px(0), py(0), length * k, width * k, _SOLID)
    svg.rect(px(0), py(cfg.wall), length * k, cfg.lane_width * k, "white")
    for i in range(1, cfg.segment_count):
        x = i * cfg.seg_length
        svg.line(px(x), py(0), px(x), py(width), _INK, 0.8, "6 3")

    base_y = py(width)
    svg.hdim(px(0), px(length), base_y + 28,
             f"overall length {_n(length)}", ext_from=base_y)
    if cfg.segment_count > 1:
        for i in range(cfg.segment_count):
            svg.hdim(px(i * cfg.seg_length), px((i + 1) * cfg.seg_length),
                     base_y + 60, f"segment {i + 1}: {_n(cfg.seg_length)}",
                     ext_from=base_y + 28)
    svg.vdim(px(length) + 30, py(0), py(width),
             f"overall width {_n(width)}", ext_from=px(length))
    return svg.render()


def drawing_markdown(cfg: CanDispenserConfig, base: str) -> str:
    """The full drawing document for ``cfg`` (the printed, possibly scaled,
    config), titled with the run's base name."""
    scale = float(getattr(cfg, "scale", 1.0))
    scale_note = (
        "" if scale == 1.0
        else f"\n\nPrinted at **{scale:.4g}x scale**; all values below are the "
        "printed (scaled) millimetres."
    )
    rows = [
        ("Overall length (all segments)", cfg.overall_length),
        ("Overall width", cfg.overall_width),
        ("Overall height (incl. stack lip)", cfg.overall_height),
        ("Body height (shelf_height)", cfg.shelf_height),
        ("Stack lip", cfg.stack_lip),
        ("Segment length", cfg.seg_length),
        ("Lane width (inner)", cfg.lane_width),
        ("Lane bore (can envelope height)", cfg.lane_bore),
        ("Wall / floor / top rail", cfg.wall),
        ("Front lip height", cfg.front_lip_z),
        ("Front opening (lip top to roof)", cfg.front_opening_z),
        ("Front opening required", cfg.front_opening_required),
        ("Can diameter x length", None),
    ]
    table = ["| Dimension | mm |", "|---|---|"]
    for label, value in rows:
        if value is None:
            table.append(
                f"| {label} | {_n(cfg.can_dia)} x {_n(cfg.can_length)} |"
            )
        else:
            table.append(f"| {label} | {_n(value)} |")
    return "\n".join([
        f"# {base} - dimensioned drawings",
        "",
        f"{cfg.segment_count} segment(s), slope {cfg.slope_deg:g} deg, "
        f"capacity {cfg.capacity} cans. All dimensions in mm. Walls are drawn "
        "solid (side-pattern cutouts, finger notches and joint details are "
        "omitted); cans are illustrative." + scale_note,
        "",
        "## Side view (front on the left)",
        "",
        _side_view(cfg),
        "",
        "## Front view (looking into the lane)",
        "",
        _front_view(cfg),
        "",
        "## Top view",
        "",
        _top_view(cfg),
        "",
        "## Key dimensions",
        "",
        *table,
        "",
    ])


def write_drawing(cfg: CanDispenserConfig, output_dir: Path, base: str) -> Path:
    """Write ``<output_dir>/<base>.drawing.md`` (overwriting); return its path."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / (base + DRAWING_SUFFIX)
    path.write_text(drawing_markdown(cfg, base), encoding="utf-8")
    return path
