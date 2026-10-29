"""Can preset library: known can dimensions as plain DATA.

A single insertion-ordered table of nominal can footprints, consumed by the
``can`` generator to factory-load a :class:`~bingrid.config.CanDispenserConfig`
without the user measuring anything. This module is DATA only -- it imports
neither CadQuery nor the CLI, so it stays cheap to import and trivial to test
(mirrors :mod:`bingrid.batteries`).

Each :class:`CanPreset` carries the can ``diameter`` (the rolling axis / lane
bore) and ``length`` (the lane width axis). Insertion order is the menu /
``--help`` order; ``soda`` is first so it is the natural default.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CanPreset:
    """One known can type's nominal dimensions, in mm.

    ``diameter`` is the can's rolling axis (the lane bore); ``length`` is the
    can's long axis (the lane width). Both must be positive -- the invariant is
    enforced here so a malformed table entry fails at import, the same way the
    schema and the frozen configs validate themselves.
    """

    name: str
    diameter: float   # can diameter, mm (the rolling axis / lane bore)
    length: float     # can length, mm (the lane width axis)

    def __post_init__(self) -> None:
        if self.diameter <= 0:
            raise ValueError(f"can {self.name!r} diameter must be positive")
        if self.length <= 0:
            raise ValueError(f"can {self.name!r} length must be positive")


# Insertion order is the menu / --help order: the standard soda can first (the
# natural default), then the slim soda, the soup sizes, the "chunky brand" tall
# soup, and the large family can. Dimensions are nominal mm.
PRESETS: "dict[str, CanPreset]" = {
    "soda": CanPreset("soda", 66.0, 115.0),
    "soda_slim": CanPreset("soda_slim", 58.0, 135.0),
    "soup_small": CanPreset("soup_small", 66.0, 76.0),
    "soup_reg": CanPreset("soup_reg", 74.0, 101.0),
    "chunky": CanPreset("chunky", 75.0, 110.0),
    "tall": CanPreset("tall", 83.0, 119.0),
}


def preset_names() -> "tuple[str, ...]":
    """The known can type names, in menu/`--help` order."""
    return tuple(PRESETS)


def type_help() -> str:
    """A human-readable listing of every known type for the ``--type`` help.

    One line per can with its diameter and length, plus a trailing note pointing
    custom cans at the ``--can-dia``/``--can-length`` flags. The argparse builder
    lifts an option's ``help`` verbatim and has no epilog, so the full type table
    is surfaced through this string.
    """
    lines = ["known can types (diameter x length, mm):"]
    for preset in PRESETS.values():
        lines.append(
            f"  {preset.name}: dia {preset.diameter:g} x len {preset.length:g} mm"
        )
    lines.append("for a custom can, use --can-dia/--can-length")
    return "\n".join(lines)
