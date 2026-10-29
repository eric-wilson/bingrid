# Can-storage dispenser — design

**Status:** ✅ shipped (can generator + plate-aware segmentation + integrated
dovetail/snap joint + clip fallback + optional Gridfinity base; presets
soda/soda_slim/soup_small/soup_reg/chunky/tall).

## Idea

A new `can` generator (`bingrid can …`) that produces a **parametric gravity
can dispenser**: a single-rail, tall front-loader where cans lie on their side,
load from the top, roll down the lane, and dispense one at a time out the bottom
front. Rows stack and feed down by gravity. This is the project's first move
from "Gridfinity-shaped parts" toward a **general storage utility** — the
generator shares the codebase's SOLID/DRY spine (schema-driven CLI, frozen
validated configs, `BinFeature`-style geometry, a dedicated exporter name) but
owns its own container geometry rather than reusing the bin/holder pocket model.

The headline capability is **plate-aware length segmentation**: you ask for a
total shelf length (in mm or inches), and the generator cuts the dispenser into
printable segments that fit your printer bed, exporting one file per segment and
joining them with an **integrated dovetail-slide + snap-detent joint molded into
the segments themselves** — our creative stamp, so no separate bridge clip is
needed by default.

Reference inspiration (the user's own, license-restricted — **never read,
copy, or commit**, dimensions quoted here only for context): a ~91 × 128 × 161
mm tall front-loader plus a separate ~79 × 22 × 6 mm bridge clip. We take the
single-rail front-loader idea and put our own stamp on it: the joint is built
into the part, stacking and an optional Gridfinity base are first-class flags,
and the whole thing is parametric from a can's diameter and length.

## Scope — what we're building (and not)

**In scope (v1):**

- A new `can` generator (`bingrid can …`), a full `GeneratorSpec` (its own
  `OPTIONS`, `build_config`, `precheck`, `build_and_export`, `summary`),
  registered via `REGISTRY.register(SPEC)` and wired into
  `cli/generators/__init__.py`.
- **Single-rail tall front-loader** gravity dispenser: one lane, top load,
  bottom-front dispense, gravity feed. No multi-lane in v1.
- **Parametric from can diameter + length**, via raw `--can-dia` / `--can-length`
  OR a **`--type` preset** (preset wins, loaded onto the namespace battery-style)
  from a new `cans.py` preset library.
- **Plate-aware length segmentation** driven by `--total-length` (mm or inch) OR
  `--count` (capacity target) — exactly one required. One file per segment.
- **Integrated dovetail-slide + snap-detent joint** between segments (primary),
  reusing the `ConnectorConfig` dovetail vocabulary; a `--lock-style clip`
  fallback produces a separate bridge clip.
- **Vertical stacking** interface (on by default) so one dispenser seats on
  another.
- **Optional Gridfinity base** (off by default) — the default base is a plain
  flat bottom.

**Out of scope (v1), possible follow-ups:**

- **Multi-lane / multi-column** dispensers (one rail only in v1).
- **Cavity-from-mesh** (deriving the lane from a supplied can STL). The
  parametric cylinder covers the use case.
- **Angled/ramped lanes** beyond the straight gravity feed, labels, and dividers.
- **Mixed can sizes in one dispenser** (one can spec per build).

## Form factor (v1, locked)

A single lane is a horizontal **tube-ish channel** sized to the can diameter +
clearance, held in a rectangular outer shell:

- **Orientation:** the can's axis runs along the lane's depth; cans lie on their
  side and roll along the **feed axis** (vertical, by gravity). Loading is from
  the **top** opening; dispensing is from a **bottom-front** mouth that lets one
  can roll out while the stack above holds the rest back (a front lip/stop at the
  mouth retains the column; the dispense opening is one-can-tall).
- **Footprint axes (locked naming):** **X = width** (across the can's length,
  i.e. the lane is as wide as `can_length + 2·clearance + 2·wall`); **Y = depth**
  (front-to-back, the lane diameter channel + front stop + back wall); **Z =
  height** (the feed/stack axis, driven by capacity or segmented length).
- Segmentation cuts **along the feed axis (Z)** into stacked segments, each a
  self-contained lane section; segments join end-to-end along Z with the molded
  joint, so a tall shelf is several printed segments clicked into a column.

This keeps the whole model a parametric extrusion of one lane cross-section
along Z, which makes the segmentation math pure arithmetic (below) and the
geometry a small set of `BinFeature`-style classes.

### Print orientation of a segment (locked — resolves review findings 2 & 3)

A segment is modelled with the feed axis along **Z**, but it **prints standing
upright on the bed exactly as modelled** — the feed axis is vertical, the open
lane mouth faces up, and the segment is NOT laid on its side by us (the slicer
may still auto-orient, but the design sizes for the as-modelled upright pose and
that pose is always feasible). The three box dimensions therefore map to the
printer envelope as follows, and **each is sized against its matching limit**:

| segment box dim | formula | maps to | must be ≤ |
|---|---|---|---|
| `outer_width` | `lane_width + 2·wall` (can-length axis) | **bed X** | `plate.usable_x` |
| `outer_depth` | `lane_bore + 2·wall` (front-to-back) | **bed Y** | `plate.usable_y` |
| `seg_length` | the per-segment feed length | **printer Z (height)** | `plate.usable_min` (conservative, see note) |

(`front_stop` is **not** part of `outer_depth` — it is the *height* of a
retaining lip rising from `bottom_z` within the front wall, not an added block;
see finding 3 note under §B.4.)

The two **cross-section axes** (`outer_width`, `outer_depth`) are what actually
sit on the 256×256 bed and are bounded by `usable_x`/`usable_y`; the **feed
axis** (`seg_length`) is the printer's Z travel. v1 does **not** model a distinct
printer Z-height limit — the P1S Z build volume (~250 mm) is comparable to a bed
axis, and the conservative choice is to bound `seg_length` by `usable_min` (the
shorter usable bed axis) so that the segment remains printable even if the slicer
rotates it to lie flat on the bed. This makes orientation-independence an
*actual* guarantee rather than an assumption: with all three box dims ≤ the
usable bed, the segment prints in any orientation the slicer picks. (A follow-up
could introduce an explicit `printer_z` limit to size `seg_length` against the
taller Z envelope; v1 keeps the always-safe single bound.)

## Deliverables (A–G, mapped to this design)

| | Deliverable | Where |
|---|---|---|
| A | `cans.py` preset data module | `src/bingrid/cans.py` |
| B | `CanDispenserConfig` + helpers (segmentation / inch-parse / joint / stack math) | `src/bingrid/config.py` |
| C | Shared `dovetail_profile` helper refactor (§C.0) + dispenser geometry feature classes | `src/bingrid/geometry.py` |
| D | `can` generator spec (one file per segment) | `src/bingrid/cli/generators/can.py` + `__init__.py` wiring |
| E | `can_default_name` + per-segment export + widened `export` type hint | `src/bingrid/exporter.py` |
| F | This doc + a README table row | `docs/features/can-storage.md`, `docs/features/README.md` |
| G | Sample lines (16in / 22in soda) | `run-sample-cans.sh` |

---

## A. Can presets — `src/bingrid/cans.py` (DATA only)

A battery-style data module: frozen dataclass + insertion-ordered dict +
`preset_names()` / `type_help()`. Imports neither CadQuery nor the CLI, so it
stays cheap to import and trivially unit-testable (mirrors `batteries.py`).

```python
@dataclass(frozen=True)
class CanPreset:
    name: str
    diameter: float   # can diameter, mm (the rolling axis / lane bore)
    length: float     # can length, mm (the lane width axis)

    def __post_init__(self) -> None:
        if self.diameter <= 0:
            raise ValueError(f"can {self.name!r} diameter must be positive")
        if self.length <= 0:
            raise ValueError(f"can {self.name!r} length must be positive")
```

Starting user-approved values (confirmed / rounded sensibly; nominal mm):

| Preset | diameter (mm) | length (mm) | Note |
|---|---|---|---|
| `soda` | 66.0 | 115.0 | standard 355 mL / 12 oz can (default) |
| `soda_slim` | 58.0 | 135.0 | slim 250–330 mL can |
| `soup_small` | 66.0 | 76.0 | small soup / condensed |
| `soup_reg` | 74.0 | 101.0 | regular soup |
| `chunky` | 75.0 | 110.0 | "chunky brand" tall soup |
| `tall` | 83.0 | 119.0 | large/family can |

```python
PRESETS: "dict[str, CanPreset]" = {
    "soda":       CanPreset("soda", 66.0, 115.0),
    "soda_slim":  CanPreset("soda_slim", 58.0, 135.0),
    "soup_small": CanPreset("soup_small", 66.0, 76.0),
    "soup_reg":   CanPreset("soup_reg", 74.0, 101.0),
    "chunky":     CanPreset("chunky", 75.0, 110.0),
    "tall":       CanPreset("tall", 83.0, 119.0),
}

def preset_names() -> "tuple[str, ...]":
    return tuple(PRESETS)

def type_help() -> str:
    # One line per can: "name: dia D x len L mm", plus a trailing note that
    # custom cans use --can-dia/--can-length. Lifted VERBATIM into the --type
    # option help (same pattern as batteries.type_help()).
    ...
```

Insertion order is the menu / `--help` order; `soda` is first so it is the
natural default.

---

## B. `CanDispenserConfig` — `src/bingrid/config.py`

The **single source of truth** for the segmentation + inch-parsing + joint /
stack geometry math. A frozen dataclass with `__post_init__` validation and
derived `@property` values, unit-testable with **no CadQuery** — the same shape
as `BinConfig` / `HolderConfig`. It composes a small `PlateConfig` and a
`CanJointConfig` so each responsibility stays isolated and separately testable.

### B.1 Inch-aware length parsing (a free module helper)

`--total-length` accepts a bare number (mm) or an inch value (`16in` / `16"` /
`16in`), per the locked spec. Parsing is a **pure module-level function** so it
is testable without constructing a config and reusable by the CLI layer:

```python
import re

MM_PER_INCH = 25.4

# One grammar, no ambiguity (see rules below). An optional sign, a decimal
# number, optional internal whitespace, then an OPTIONAL unit that is either
# `in` (any case) or a literal double-quote. Anything else is rejected.
_LENGTH_RE = re.compile(r'^(?P<num>[+-]?\d+(?:\.\d+)?)\s*(?P<unit>in|")?$',
                        re.IGNORECASE)

def parse_length_mm(text: str | float) -> float:
    """Parse a length to mm. Bare number -> mm; inches ('in' / '"') -> x25.4.

    `bool` is rejected up front (it subclasses int): `isinstance(text, bool)`
    raises ValueError before the numeric branch (resolves review finding 6).

    BOTH input paths funnel through ONE positivity gate before returning
    (resolves review finding 4): compute a candidate mm value -- numeric
    int/float -> `float(text)`; string -> `_LENGTH_RE` match after
    `str(text).strip()`, with an `in`/`"` unit multiplying by 25.4 and no unit
    meaning mm -- then raise ValueError if the candidate is not `> 0`. So a
    numeric 0 / -5.0 is rejected on the SAME check as a string "0" / "-5in",
    and no branch returns early past the gate. Any string that does not match
    the grammar (`16mm`, `16 cm`, `abc`, an empty string) also raises
    ValueError. The generator maps ValueError to exit 2.
    """
```

Validation rules for `parse_length_mm` (the single, unambiguous grammar):
- **type:** accepted inputs are **non-`bool`** `int`/`float` (already mm, candidate
  `float(text)`) or `str` (parsed by `_LENGTH_RE` after `strip()`). Because
  `bool` is a subclass of `int`, it is **rejected explicitly** as the very first
  check — `if isinstance(text, bool): raise ValueError(...)` — so
  `parse_length_mm(True)` raises rather than silently returning `1.0 mm`
  (resolves review finding 6). The CLI only ever passes a `STR`, so this guard
  matters only because the helper is advertised as a reusable standalone
  function with an enumerated numeric branch. Any other type (e.g. `None`,
  `list`) also raises `ValueError`.
- **grammar:** `^[+-]?\d+(\.\d+)?\s*(in|")?$` case-insensitively. Internal
  whitespace between the number and the unit is allowed (`16 in` is fine); a
  leading/trailing space is trimmed first. The only accepted units are `in`
  (any case: `in`, `IN`, `In`) and the literal `"`. No unit means mm.
- **single positivity gate (both branches):** after computing the candidate mm
  value (numeric → `float(text)`; string → regex → ×25.4 if a unit is present),
  the function raises `ValueError` unless the candidate is `> 0`. The numeric
  and string branches share this ONE check — neither returns early before it
  (resolves finding 4), so `parse_length_mm(0)` and `parse_length_mm(-5.0)` are
  rejected identically to the string forms `"0"` / `"-5in"`.
- **rejected (raise `ValueError`):** any other trailing text (`16mm`, `16 cm`),
  non-numeric text (`abc`), an empty string, and ANY non-positive result whether
  numeric or string (`0`, `-5`, `-5in`, numeric `0`, numeric `-5.0`).
- **examples (all three genuinely distinct):** `parse_length_mm("406.4") ==
  406.4` (mm), `parse_length_mm("16in") == 406.4` (inch word), `parse_length_mm('16"')
  == 406.4` (inch mark); `parse_length_mm("16 IN") == 406.4` (spaced, upper).
- **on failure:** raise `ValueError("--total-length: cannot parse '<raw>' as a
  length (use mm like 406.4 or inches like 16in / 16\")")`.

The CLI stores `--total-length` as a **string** `OptionType.STR` (so `16in`
survives argparse), and `build_config` calls `parse_length_mm` to produce the mm
float handed to the config. The config field itself is the resolved mm float.

### B.2 `PlateConfig` (bed geometry)

```python
@dataclass(frozen=True)
class PlateConfig:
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
```

(These are real, order-independent derived properties — `__post_init__`
references `self.usable_min`, so they are not optional shorthand; resolves review
finding 7. A frozen dataclass computing them on read is fine.)

`--plate` is given as a single `WxD` string (default `256x256`); `build_config`
splits it into `width`/`depth`. Per the pinned print orientation (see **Print
orientation of a segment** above), a segment's two **cross-section** axes
(`outer_width` → bed-X, `outer_depth` → bed-Y) must fit `usable_x`/`usable_y`,
and the **feed axis** (`seg_length`) is sized against `usable_min` — the shorter
usable bed dimension — so the segment is printable no matter how the slicer
orients it. `usable_min` keeps the feed-axis bound conservative and
orientation-independent; the cross-section bound is enforced separately in
`CanDispenserConfig.__post_init__` so an oversize can is rejected rather than
silently producing an unprintable shell. (Rationale recorded under Decisions.)

### B.3 `CanJointConfig` (reuses the dovetail vocabulary)

The segment-to-segment joint reuses the **existing `ConnectorConfig` dovetail
vocabulary** (`width` / `depth` / `flare` / `clearance`, with the derived
`inner_width` property) rather than inventing a new one. The joint adds the
**snap detent** parameters and, critically, a **dedicated molded end-cap boss**
thickness (`cap`) that is *independent of the thin lane wall* — the dovetail
rail/socket lives entirely in this boss, not in the lane tube wall (this is the
geometric heart of the fix for review findings 1 & 2, explained after the code):

```python
@dataclass(frozen=True)
class CanJointConfig:
    style: str = "dovetail"          # "dovetail" (integrated) or "clip" (fallback)
    connector: ConnectorConfig = ConnectorConfig(enabled=True, width=14.0,
                                                 depth=5.0, flare=2.0,
                                                 clearance=0.20)
    cap: float = 6.0                 # molded end-cap/boss thickness at a mating
                                     # face, mm -- the solid block the dovetail
                                     # is cut into (NOT the lane wall)
    detent_dia: float = 4.0          # snap bump/dimple diameter, mm
    detent_depth: float = 1.0        # how far the bump proud / dimple deep, mm

    def __post_init__(self) -> None:
        if self.style not in ("dovetail", "clip"):
            raise ValueError("joint style must be 'dovetail' or 'clip'")
        if self.cap <= 0:
            raise ValueError("joint cap thickness must be positive")
        if self.detent_dia <= 0:
            raise ValueError("detent diameter must be positive")
        if self.detent_depth <= 0:
            raise ValueError("detent depth must be positive")
        # The dovetail depth must stay WITHIN the molded cap boss so the socket
        # never bites through the cap into the lane bore. This guard genuinely
        # bounds `depth` because `cap` does NOT contain `depth` (unlike the
        # round-3 guard, which compared depth against a reserve == depth and
        # was therefore inert -- review finding 1). Only meaningful on the
        # dovetail branch; a clip joint cuts nothing into the faces.
        if self.style == "dovetail" and self.connector.depth >= self.cap:
            raise ValueError(
                "joint dovetail depth must be less than the joint cap thickness"
            )
        # connector validates its own dovetail invariants (positive width/depth,
        # flare < half width, non-negative clearance) in ConnectorConfig.
        # __post_init__; ConnectorConfig itself has no depth-vs-wall guard (that
        # guard lives on GridConfig), so the cap guard above is what protects
        # the can joint.

    @property
    def length_z(self) -> float:
        """Feed-axis length the joint consumes at ONE segment-to-segment seam,
        mm. Each mating face carries a `cap`-thick molded boss; the male rail
        projects `connector.depth` out of the boss on the top face and the
        female socket bites `connector.depth` into the boss on the bottom face.
        The feed-axis length a single interior seam-end removes from usable lane
        is the cap boss `cap` (the solid block that replaces lane over the joint
        region); the dovetail depth lives inside that boss and does not add to
        it. This is the interior-segment joint reserve (one per interior seam
        end)."""
        return self.cap
```

**Why a dedicated `cap` (resolves findings 1 & 2).** Round 3 defined the depth
guard as `connector.depth >= wall + joint_reserve_z` with `joint_reserve_z ==
connector.depth`, which algebraically reduced to `0 >= wall` and could never
fire — a real logic bug (finding 1). It also meant the default `depth=5.0`
dovetail would, under any *correct* wall-bound guard, be rejected against the
default `wall=2.0`, breaking the headline soda build (finding 2), and a 5 mm
dovetail cut into a 2 mm lane wall physically breaks the bore. This revision
fixes both at once by giving the joint its **own** solid: a `cap`-thick molded
boss on each mating face. The dovetail is cut into the *boss*, never the lane
wall, so (a) the guard `connector.depth < cap` is a true bound (`cap` does not
contain `depth`, so it can and does fire for a deep dovetail), and (b) with the
defaults `depth=5.0` against `cap=6.0` the guard **passes**, so the soda 16in /
22in builds stand (re-verified in the worked targets and the test plan's
rc-0 positive test). The thin lane `wall` (2.0) is now irrelevant to the joint —
it only walls the rolling channel.

The joint **clearance mirrors `--fit`**: `build_config` maps `snug/normal/loose`
to the `FIT_PRESETS` mm (0.25 / 0.40 / 0.60) and sets `connector.clearance` to
that value, so the slide fit of the dovetail tracks the same vocabulary the
holder uses. (This is why `CanJointConfig.connector.clearance` default is only a
placeholder — `build_config` always overrides it from the resolved fit.)

### B.4 `CanDispenserConfig` (the main object)

```python
@dataclass(frozen=True)
class CanDispenserConfig:
    can_dia: float                 # can diameter, mm (lane bore)
    can_length: float              # can length, mm (lane width axis)
    wall: float = 2.0              # shell wall thickness, mm
    fit: str = "normal"            # snug / normal / loose -> lane + joint clearance
    # exactly one driver is set by the generator; the other stays None:
    total_length_mm: float | None = None   # resolved mm (from parse_length_mm)
    count: int | None = None                # capacity target (cans)
    plate: PlateConfig = PlateConfig()
    joint: CanJointConfig = CanJointConfig()
    stack: bool = True             # vertical stacking interface
    gridfinity_base: bool = False  # optional Gridfinity foot/socket base

    def __post_init__(self) -> None:
        for name in ("can_dia", "can_length", "wall"):
            if getattr(self, name) <= 0:
                raise ValueError(f"{name} must be positive")
        if self.fit not in FIT_PRESETS:
            raise ValueError("fit must be 'snug', 'normal' or 'loose'")
        # exactly one driver:
        if (self.total_length_mm is None) == (self.count is None):
            raise ValueError(
                "exactly one of total_length_mm / count must be set"
            )
        if self.total_length_mm is not None and self.total_length_mm <= 0:
            raise ValueError("total length must be positive")
        if self.count is not None and self.count < 1:
            raise ValueError("count must be at least 1")
        # The dovetail-depth-vs-cap guard now lives on CanJointConfig
        # (`connector.depth < cap`) where it is a TRUE bound and already fires
        # at construction (resolves review finding 1 -- the old config-level
        # `depth >= wall + joint_reserve_z` guard was inert and is removed). The
        # dispenser does NOT re-check joint depth here; `self.joint` validated
        # itself first. The config only needs the cap boss to fit inside the
        # per-segment feed length, which the segment-too-short guard below
        # enforces via `joint_reserve_z` (== cap on the dovetail branch).
        # the segment CROSS-SECTION must fit the bed (resolves review finding 2).
        # A segment prints as an outer_width x outer_depth x seg_length box; the
        # two cross-section axes land on bed-X / bed-Y and MUST fit the usable
        # bed, else an oversize can (e.g. --can-length 250) would pass every
        # length check yet yield an unprintable shell. Bounded independently of
        # the feed-axis check below so orientation-independence actually holds.
        if (self.outer_width > self.plate.usable_x + 1e-9
                or self.outer_depth > self.plate.usable_y + 1e-9):
            raise ValueError(
                "dispenser cross-section does not fit the plate; reduce the can "
                "size or enlarge the plate"
            )
        # at least one segment must physically fit the plate (feed axis) AND
        # hold a can:
        if self.cans_per_plate < 1:
            raise ValueError(
                "plate too small for even one can of this size; increase the "
                "plate or reduce the can"
            )
        # every actual segment must hold at least one can after its per-segment
        # (interior) joint reserve -- else the build would emit an empty middle:
        if self.seg_length <= self.joint_reserve_z + self.pitch_z:
            raise ValueError(
                "segment too short to hold a can after the joint reserve; "
                "shorten the shelf or coarsen the plate"
            )
        # the resolved column must hold at least one can after the (once-per-
        # column) end-cap reserve (resolves review finding 1). The guards above
        # bound seg_length and a plate-sized segment, but NONE of them ties the
        # user's RESOLVED total_length to column_reserve_z: a short
        # --total-length just above pitch_z but below column_reserve_z + pitch_z
        # yields segment_count == 1, seg_length == total_length > pitch_z (that
        # guard passes, joint_reserve_z == 0 for a single segment), yet
        # capacity == floor((total_length - column_reserve_z)/pitch_z) == 0 -- a
        # real file holding zero cans. The --count driver cannot reach here
        # (--count 1 resolves total_length = column_reserve_z + pitch_z -> capacity 1),
        # so only the length driver exposes it. Tie them explicitly:
        if self.capacity < 1:
            raise ValueError(
                "total length too short to hold even one can after the end-cap "
                "reserve; lengthen the shelf or reduce the can"
            )
```

**Resolved clearance** (mirrors `HolderConfig.resolved_clearance`):

```python
@property
def clearance(self) -> float:          # per-side lane/joint clearance, mm
    return FIT_PRESETS[self.fit]
```

**Lane / shell geometry (derived):**

| property | formula | meaning |
|---|---|---|
| `lane_bore` | `can_dia + 2*clearance` | channel diameter the can rolls in |
| `lane_width` | `can_length + 2*clearance` | inner width (can-length axis, X) |
| `outer_width` | `lane_width + 2*wall` | shell X |
| `outer_depth` | `lane_bore + 2*wall` | shell Y (NO front_stop term — see below) |
| `front_stop` | `max(lane_bore*0.25, 6.0)` | front retaining lip **height** (rises from `bottom_z`), mm |
| `pitch_z` | `lane_bore + clearance` | feed-axis height one can occupies, mm |

**`front_stop` is a lip height, not a footprint block (resolves review finding
3).** Earlier revisions showed `outer_depth = lane_bore + 2*wall + front_stop`,
reading `front_stop` as an *external* block added to the shell depth, while the
Form-factor and `FrontDispenseFeature` prose described it as a retaining lip at
the dispense mouth that partially *occludes* the opening — two incompatible
solids. This revision pins the **occluding-lip** model: `front_stop` is the
**height of a retaining lip that rises `front_stop` mm up from `config.bottom_z`
across the dispense mouth, formed within the existing front wall** (it is the
un-cut portion of the front wall left standing below the one-can-tall mouth).
It therefore adds **nothing** to the footprint, so `outer_depth = lane_bore +
2*wall` with no `front_stop` term. `FrontDispenseFeature` (§C.2) and this formula
now describe the *same* solid: the front wall is solid up to `front_stop` above
`bottom_z`, then the mouth is cut above it one `pitch_z` tall so exactly one can
rolls out while the lip holds the column back. The one-can dispense opening is
measured in Z (the mouth height), independent of the Y footprint, so the lip
does not narrow `outer_depth`.

`pitch_z` is the **center-to-center feed spacing** of stacked cans in the lane
(a can lying on its side occupies ~one diameter of vertical travel); it is the
single quantity that converts a length to a can capacity and back.

**Why the `front_stop` constants (not placeholders):** the retaining lip must be
a meaningful fraction of the bore so a can is actually held back at the mouth —
`lane_bore * 0.25` (a quarter of the can diameter) scales the lip with the can,
and the `6.0 mm` floor keeps a small-can lip tall enough to print and function
(below ~6 mm the lip gets too thin/short to retain reliably). Both are tunable
constants, documented here so a reader can tell them from arbitrary values.

**Reserve model — reserve ONCE per column, a thin joint allowance per interior
segment (resolves review findings 2 & 3).** The load throat and the dispense
mouth exist only on the two end segments (`TopLoadFeature` on `is_first`,
`FrontDispenseFeature` on `is_last`), so the big dispense-zone reserve belongs
to the **column**, not to every segment. Interior segments give up only the
small joint overlap at each mating face. Two distinct reserves:

```python
@property
def column_reserve_z(self) -> float:
    """Feed-axis length the whole COLUMN loses to end-cap structure --
    counted ONCE, not per segment = front_stop (bottom dispense retaining lip)
    + wall (bottom cap thickness). The top load throat is just the open top of
    the uppermost lane (it consumes no extra pitch), and the one-can dispense
    slot itself is the lowest pitch_z and is still countable capacity, so
    neither is subtracted here."""
    return self.front_stop + self.wall

@property
def joint_reserve_z(self) -> float:
    """Feed-axis length ONE interior segment loses to the molded joint at its
    ends, mm. A segment with the clip lock-style loses nothing (flat faces);
    a dovetail segment loses the molded cap boss per joined face. v1 uses the
    per-end joint allowance = joint.length_z (== joint.cap on the dovetail
    branch, 0 for clip). Note `joint.cap` is the boss thickness, NOT the
    dovetail depth -- the dovetail lives inside the boss (see CanJointConfig),
    so the reserve is the boss, not the depth."""
    return self.joint.length_z if self.joint.style == "dovetail" else 0.0
```

**Capacity / length coupling (one is the driver, the other derived; the column
reserve is applied exactly once so the per-segment counts sum to `capacity`
EXACTLY — see test invariant):**

```python
@property
def total_length(self) -> float:
    """Resolved overall feed-axis length, mm. total-length driver: the parsed
    mm verbatim. count driver: the smallest length that holds `count` cans =
    column_reserve_z + count * pitch_z."""
    if self.total_length_mm is not None:
        return self.total_length_mm
    return self.column_reserve_z + self.count * self.pitch_z

@property
def capacity(self) -> int:
    """Total cans the resolved COLUMN holds (the headline figure):
    floor((total_length - column_reserve_z) / pitch_z), floored at 0.
    The column reserve is subtracted ONCE, across the whole length."""
    usable = self.total_length - self.column_reserve_z
    if usable < 0:
        return 0
    return int(usable / self.pitch_z + 1e-9)
```

**Segmentation math (the single source of truth):**

```python
import math

@property
def usable_seg_len(self) -> float:
    """Longest segment the plate allows along the feed axis, mm.
    = plate.usable_min (conservative, orientation-independent)."""
    return self.plate.usable_min

@property
def segment_count(self) -> int:
    """ceil(total_length / usable_seg_len), floored at 1."""
    return max(1, math.ceil(self.total_length / self.usable_seg_len - 1e-9))

@property
def seg_length(self) -> float:
    """Even split: total_length / segment_count. Each <= usable_seg_len by
    construction (segment_count is the ceil of the ratio)."""
    return self.total_length / self.segment_count

@property
def cans_per_plate(self) -> int:
    """Feasibility floor: cans the longest single plate-sized segment could
    hold if it were the whole column -- used only by __post_init__ to reject a
    plate too small for even one can. Subtracts the column reserve once from a
    max-length segment: floor((usable_seg_len - column_reserve_z) / pitch_z),
    floored at 0."""
    usable = self.usable_seg_len - self.column_reserve_z
    if usable < 0:
        return 0
    return int(usable / self.pitch_z + 1e-9)

@property
def cans_per_interior_segment(self) -> int:
    """Reported, illustrative figure: cans a middle segment's own length holds
    after only its joint reserve (no throat/mouth), floored at 0:
    floor((seg_length - joint_reserve_z) / pitch_z). DIAGNOSTICS / FUTURE-USE
    ONLY (resolves review finding 5): it is NOT rendered in the v1 summary --
    the summary prints the nominal `cans_in_segment(i)` split instead -- and it
    is NOT used to compute `capacity` (the column figure). It is kept solely as
    the pinned definition of a middle segment's PHYSICAL hold, exercised by a
    dedicated unit test so the physical-interior formula cannot drift,
    independent of the display partition. Not dead display code: it is the
    single named source for a future per-segment-physical summary line."""
    usable = self.seg_length - self.joint_reserve_z
    if usable < 0:
        return 0
    return int(usable / self.pitch_z + 1e-9)

def cans_in_segment(self, index: int) -> int:
    """Cans physically held by segment `index` (0-based). These are defined to
    sum to `capacity` EXACTLY: capacity cans are laid into the column from the
    bottom up and assigned to whichever segment's feed span contains them.
    v1 uses the simple exact partition -- distribute `capacity` cans across
    `segment_count` segments as evenly as the integer split allows:
    base, extra = divmod(capacity, segment_count); segment `index` holds
    `base + (1 if index < extra else 0)`. By construction
    `sum(cans_in_segment(i) for i in range(segment_count)) == capacity`.

    NOTE (resolves review finding 5): this is a NOMINAL even split of the
    column capacity, NOT a per-segment physical capacity. Physical capacity
    varies by position -- the bottom segment gives up `column_reserve_z`,
    interiors give up `joint_reserve_z` -- so the even split can nominally assign
    a can to a segment that could not quite physically hold it. The exact-sum
    property is the point; the summary therefore LABELS these as a nominal split
    (`~<n> per segment (nominal split)`), not a hard per-segment guarantee."""
    base, extra = divmod(self.capacity, self.segment_count)
    return base + (1 if index < extra else 0)
```

**Worked targets (verify in unit tests; non-integer lengths asserted with
`pytest.approx`):**

- `--total-length 16in` → `406.4` mm, plate `256×256`, margin `10` →
  `usable_seg_len = 236`, `segment_count = ceil(406.4/236) = 2`,
  `seg_length = 203.2` mm each (≤ 236 ✓). For `soda`/`normal`:
  `lane_bore = 66.0 + 2·0.40 = 66.8`, `pitch_z = lane_bore + 0.40 = 67.2`,
  `column_reserve_z = front_stop + wall`; `capacity = floor((406.4 −
  column_reserve_z)/67.2)`, and `sum(cans_in_segment(i)) == capacity` by
  construction. (Tests assert the formulas and the exact-sum invariant, not a
  hand-tuned can count — the same way the holder tests assert the layout
  formula.)
- `--total-length 22in` → `558.8` mm → `segment_count = ceil(558.8/236) = 3`,
  `seg_length == pytest.approx(186.266…)` mm each (≤ 236 ✓). `558.8 / 3` is
  non-terminating, so the length is always asserted with `pytest.approx`, never
  `==`; prose rounds it consistently as `~186.27 mm`.

**Joint / stack geometry (derived, for the geometry layer to read):**

| property | meaning |
|---|---|
| `has_male_top` / `has_female_bottom` | which mating face each segment carries; a column runs male-up except the top cap, female-down except the bottom (see geometry) |
| `joint_inset` | per-side inset of the dovetail from the shell edge (`wall`) |
| `stack_foot_depth` | protrusion of the vertical-stack interface (only when `stack`) |

**Bin delegation (concrete; resolves review finding 9):** when `gridfinity_base`
is on, the config exposes a derived `BinConfig` (`base_bin` property) that drives
the existing `BinFootFeature` so the Gridfinity foot math is reused, not
re-implemented. `BinFootFeature.apply` lofts a foot at **every**
`_bin_cell_centers(config)` lattice cell (a pitch-lattice centered on the
origin) and reads `config.profile`, `config.foot_clearance`,
`config.corner_radius`, `config.base_overlap` — i.e. a full Gridfinity bin
coordinate frame. `base_bin` supplies exactly that frame:

```python
@property
def base_bin(self) -> "BinConfig":
    """Minimal BinConfig whose foot lattice sits under the dispenser bottom.
    grid_x/grid_y round the footprint UP to whole 42 mm cells (>= 1 so a
    dispenser narrower than one cell still gets a single centered foot):
        grid_x = max(1, ceil(outer_width / 42))
        grid_y = max(1, ceil(outer_depth / 42))
    height_units = 1 (we only need the FOOT, not a tall body); the stock
    GridfinityProfile() and its default foot_clearance (0.25) / corner_radius
    (3.75) / base_overlap (1.0) are used verbatim so the foot mates a standard
    Gridfinity baseplate. Uses the MODULE-LEVEL `import math` (the same one the
    segmentation block above uses) -- no local re-import, so the file has one
    import style for math (resolves review finding 7).

    NOTE (resolves review finding 4): `BinConfig.stacking_lip` defaults to True,
    and this property leaves it at that default, but the lip is NEVER built --
    `GridfinityBaseFeature` drives ONLY `BinFootFeature` (the lip feature,
    `StackingLipFeature`, is not in the dispenser pipeline), so the
    `stacking_lip` field is inert here. No Gridfinity lip is emitted; the
    dispenser's own `StackInterfaceFeature` owns vertical stacking."""
    return BinConfig(
        grid_x=max(1, math.ceil(self.outer_width / 42.0)),
        grid_y=max(1, math.ceil(self.outer_depth / 42.0)),
        height_units=1,
        pitch=42.0,
    )  # all other fields are BinConfig defaults; stacking_lip (True) is inert --
       # only BinFootFeature runs on the base path, never StackingLipFeature.
```

Geometry side (see `GridfinityBaseFeature` in §C.6): the foot lattice is
produced centered on the origin by `_bin_cell_centers`, exactly like the
dispenser shell (also origin-centered), so **no XY re-centering is needed** —
the foot sits concentric under the shell.

**One pinned Z datum for the whole part (resolves review finding 2).** The
dispenser shell is modelled with its **bottom cap face on `z = 0`** (the bed
datum) and the lane growing in `+Z`; this is the single, fixed coordinate frame
and it never moves. `CanDispenserConfig` exposes it as a derived property so
every bottom feature reads one source of truth, not an assumption:

```python
@property
def bottom_z(self) -> float:
    """The part's bottom datum. Pinned to 0.0: the shell's bottom cap face
    sits on z = 0 and the lane grows into +Z. Every bottom-attached feature
    (FrontDispenseFeature's one-can dispense mouth, StackInterfaceFeature's
    bottom registration foot, GridfinityBaseFeature's foot) keys off this
    value; it is a property (not a bare 0 literal) so the datum has exactly
    one name in the codebase."""
    return 0.0
```

`GridfinityBaseFeature` therefore **leaves the shell exactly where it is** and
**unions the foot into `z < 0`**: the foot is placed so its top mates the shell
bottom cap at `bottom_z` (its top `base_overlap` buried into the cap) and its
body protrudes **below** `z = 0` by the foot's `base_height`. The shell is NOT
translated up — pinning the foot into negative Z means no other feature's Z math
changes when `--gridfinity-base` is toggled. `FrontDispenseFeature` (bottom-
front dispense mouth, one can tall, on `is_last`) and `StackInterfaceFeature`
(bottom registration recess on `is_first`) both compute off `bottom_z`, so they
are identical whether or not the Gridfinity foot is present; the only difference
`--gridfinity-base` makes is extra geometry below `z = 0`.

When the footprint is **narrower than 42 mm on an axis**, `max(1, …)` yields a
single 42 mm cell: the lattice is one centered foot slightly wider than the
shell on that axis, which is acceptable (the foot overhangs a hair and still
mates a baseplate). This path is **only** reached when `gridfinity_base` is on;
the default flat bottom builds no `base_bin` and leaves the bottom cap flat on
`bottom_z`.

---

## C. Dispenser geometry — `src/bingrid/geometry.py`

New `BinFeature`-style classes (typed against `CanDispenserConfig`), following
the Open/Closed pattern: a builder orchestrates a feature list; adding a feature
means adding a class, not editing the builder. The **existing** `GridfinityBin`
/ `GridfinityPlate` builders and their features are untouched. The dispenser gets
its own small builder and feature base so its feature list stays type-correct
(the same reasoning that split `BinFeature` from `PlateFeature`).

### C.0 Prerequisite refactor — extract a shared dovetail-profile helper

`ConnectorFeature._dovetail` today is a `@staticmethod` hard-wired to a
`GridConfig` (it reads `config.connector`, `config.resolved_height`) and places
the trapezoid on an XY frame edge. The can joint needs the SAME trapezoid
profile but oriented along Z. To reuse the math honestly (not copy it), this
design extracts a **pure, config-agnostic** helper into `geometry.py`:

```python
def dovetail_profile(connector: ConnectorConfig, male: bool) -> "list[tuple[float, float]]":
    """The 2-D trapezoid points (u along the edge, v along the reach direction)
    for one dovetail, narrow at the mouth and wide at depth. Male is undersized
    by `connector.clearance` per side (slide fit); female stays nominal. This is
    exactly the point list `ConnectorFeature._dovetail` builds today, lifted out
    so BOTH the plate connector and the can joint build from one source."""
```

**Sign convention lives inside the helper (resolves review finding 3).** The
helper returns points with `v` **already signed by the reach direction**
(`+depth` for `male`, `−depth` for `female`) and with both `half_mouth` and
`half_inner` shrunk by `connector.clearance` **only when `male`** — i.e. it
reproduces exactly today's `pts_local`
(`[(-half_mouth, 0), (half_mouth, 0), (half_inner, reach), (-half_inner, reach)]`
with `reach = depth if male else -depth` and `shrink = clearance if male else 0`).
The caller therefore does **not** re-apply the sign or the shrink; it only maps
each `(u, v)` onto its chosen frame — `ConnectorFeature` onto its XY edge
(`cx + tx·u + nx·v`, `cy + ty·u + ny·v`), `SegmentJointFeature` onto its top-face
axis with `v` along Z. Pinning the sign inside the helper is what keeps
`ConnectorFeature`'s output byte-identical while letting the joint reuse the same
points.

`ConnectorFeature._dovetail` is then rewritten to call `dovetail_profile` and
place the points on its XY edge + extrude through `config.resolved_height` — its
observable output stays **byte-identical** (guarded by the existing plate
connector tests, which must still pass unchanged). `SegmentJointFeature`
consumes the same `dovetail_profile`, maps `(u, v)` onto a chosen top-face axis
and extrudes along +Z (male rail) or cuts along −Z (female socket). The
vocabulary is reused; the placement is new — stated plainly so the implementer
knows the refactor is real work, not an already-available helper.

```python
class DispenserFeature(ABC):
    @abstractmethod
    def apply(self, model: cq.Workplane, config: CanDispenserConfig,
              segment: "SegmentSpec") -> cq.Workplane: ...
```

A tiny `SegmentSpec` value (built by the generator, NOT a config) carries the
**per-segment** facts the features need: `index` (0-based), `count`
(total segments), `length` (this segment's feed-axis length = `seg_length`),
`is_first` (carries the top load throat), `is_last` (carries the bottom dispense
mouth), `male_top` / `female_bottom` (joint faces). Keeping per-segment state in
`SegmentSpec` (not the frozen config) means the config stays a pure
length-independent value object and every segment is built from the same config
+ a different `SegmentSpec`.

Feature classes and responsibilities:

1. **`LaneShellFeature`** — the outer rectangular shell
   (`outer_width × outer_depth × segment.length`) with the rolling channel
   (a half-cylinder + straight walls of `lane_bore`) cut through along Z, open at
   top and bottom so cans pass between segments. **First feature** (seeds the
   solid from an empty workplane, like `BinBodyFeature`). Rounds the four outer
   vertical corners to a small radius for printability (reusing the existing
   `_rounded_rect_wire` idea where helpful).

2. **`FrontDispenseFeature`** — on `is_last` only. The front wall is left solid
   from `config.bottom_z` up to `config.front_stop` (the retaining lip, which is
   *within* the front wall — see finding-3 note in §B.4, so it adds nothing to
   `outer_depth`), then the **one-can-tall dispense mouth** is cut through the
   front wall above the lip, spanning the band `front_stop … front_stop +
   pitch_z` in Z. The lip holds the column back while exactly one can rolls out
   of the mouth. On non-last segments the whole front wall is solid lane wall
   (no mouth, no lip cut). Because both the lip and the mouth are referenced to
   `bottom_z` (always 0.0), the feature is identical whether or not
   `--gridfinity-base` is on, and `outer_depth` (= `lane_bore + 2*wall`) is the
   same solid this feature carves — the lip does not widen the footprint and the
   mouth does not narrow it (the opening is a Z band, not a Y cut).

3. **`TopLoadFeature`** — on `is_first` only: opens/relieves the top throat so
   cans drop in without catching. On non-first segments the top is the plain
   open lane (continuous with the segment above).

4. **`SegmentJointFeature`** — the **integrated dovetail-slide + snap-detent**
   joint. On a segment's **top** mating face (`male_top`) it *unions* a male
   dovetail rail; on the **bottom** mating face (`female_bottom`) it *cuts* a
   female dovetail socket. It reuses the dovetail **vocabulary** (the
   `ConnectorConfig` fields) and the trapezoid-profile **math**, but the
   placement geometry is NEW: `ConnectorFeature` is a `GridConfig`-bound
   `PlateFeature` that places tabs/slots on the four XY frame edges extruded
   through the plate height, whereas the can joint mates along **Z** on the
   top/bottom faces. There is no shared profile helper today, so this design
   adds a prerequisite refactor (resolves review finding 4 — see **§C.0 shared
   dovetail helper** below): extract a config-agnostic
   `dovetail_profile(connector, male) -> list[tuple[float, float]]` (the pure
   2-D trapezoid points) out of `ConnectorFeature._dovetail` leaving
   `ConnectorFeature` **byte-identical**, then have `SegmentJointFeature`
   consume the same helper, building the prism along Z instead of through the
   plate height. Because male rail and female socket come from the one helper,
   they are complementary by construction; the male rail is undersized by
   `connector.clearance` (mirrors `--fit`) for a slide fit. The
   **snap detent** adds a small hemispherical **bump** on the male rail and a
   matching **dimple** on the female socket (`detent_dia` / `detent_depth`) that
   clicks at full insertion. End segments **cap off**: the top of the last-in-
   column segment carries no male rail; the bottom of the first carries no female
   socket (or the base feature closes it). This feature **self-skips entirely
   when `joint.style == "clip"`** (the fallback path builds no integrated joint).

5. **`StackInterfaceFeature`** — the vertical stacking interface so one whole
   dispenser seats on another: a shallow registration foot on the bottom of the
   first segment (measured off `config.bottom_z`) and a matching recess on the
   top of the last segment (footprint lugs, independent of the Gridfinity base).
   Keying the bottom registration off `bottom_z` keeps it identical whether or
   not `--gridfinity-base` is on. **Self-skips when `stack` is off.**

6. **`GridfinityBaseFeature`** — optional; on `is_first` only. When
   `gridfinity_base` is on, it builds the Gridfinity foot by delegating to the
   existing `BinFootFeature` driven by `config.base_bin`, then **unions the foot
   into `z < 0`** beneath the pinned bottom datum (§B.4): the foot's top mates
   the shell bottom cap at `config.bottom_z` (0.0) with its top `base_overlap`
   buried, and its body protrudes below `z = 0` by the foot's `base_height`. The
   shell is NOT translated — pinning the foot into negative Z leaves every other
   feature's Z math (notably `FrontDispenseFeature` and `StackInterfaceFeature`,
   which also read `bottom_z`) untouched. The socket/foot math is reused, not
   duplicated. **Self-skips when off** (the default), leaving the plain flat
   bottom cap on `bottom_z`. Independent of `StackInterfaceFeature` (both may be
   on; the foot sits under the stack lugs).

7. **`BridgeClipFeature`** (fallback only) — when `joint.style == "clip"`, builds
   a **separate** bridge clip solid (in the spirit of the reference's ~79×22×6 mm
   clip, re-dimensioned to our shell) that a later export call writes as its own
   file alongside the segments. Replaces the integrated joint (which self-skips in
   clip mode). This is a standalone clip solid, not a `DispenserFeature` applied to
   a segment, so it is produced by a small helper the generator calls once.

Builder:

```python
class CanDispenser:
    def __init__(self, config, features=None): ...
    def build_segment(self, segment: SegmentSpec) -> cq.Workplane:
        """Run the feature pipeline for one segment."""
    def build_clip(self) -> cq.Workplane:
        """Build the standalone bridge clip (clip lock-style only)."""
```

Default pipeline order: `LaneShellFeature`, `TopLoadFeature`,
`FrontDispenseFeature`, `SegmentJointFeature`, `StackInterfaceFeature`,
`GridfinityBaseFeature` — shell first, joints/base last so they attach to the
finished wall (the same "additive features run last" discipline the lip/connector
features already follow).

### Edge cases (geometry)

- **Single segment** (`segment_count == 1`): `is_first` and `is_last` are both
  true on the one segment; it carries both the load throat and the dispense mouth
  and **no inter-segment joint** (the joint feature sees `male_top=False,
  female_bottom=False` and self-skips the rails/sockets). The stack interface and
  optional Gridfinity base still apply.
- **Two segments:** bottom segment is `is_last` (+ `female_bottom` toward the
  base if stacked), top segment is `is_first`; one joint between them.
- **Joint depth vs cap boss:** enforced in `CanJointConfig.__post_init__` by
  `style == "dovetail" and connector.depth >= cap → ValueError` (the guard is on
  the joint config, which validates before the dispenser; `CanDispenserConfig`
  does not re-check it). The dovetail is cut into the molded `cap`-thick end-cap
  boss, NOT the thin lane wall, so the socket can never bite through into the
  lane bore. The comparison genuinely bounds `depth` because `cap` is an
  independent field that does not contain `depth` (unlike the round-3 guard,
  which compared `depth` against a reserve defined as `depth` and so was inert —
  resolves finding 1). With the defaults `depth=5.0`, `cap=6.0`, the default
  soda build passes (resolves finding 2). This mirrors the intent of
  `GridConfig`'s "connector depth must be less than wall thickness" guard,
  re-homed to the joint's own solid.
- **Clip fallback:** every segment face is flat (no rails); the bridge clip spans
  the seam externally.

---

## D. `can` generator — `src/bingrid/cli/generators/can.py`

A full `GeneratorSpec` (NOT a holder front-end — the dispenser is its own
geometry). The `--type` preset front-end follows the **battery shape exactly**:
`--type` is a CHOICE that factory-loads the preset's `diameter`/`length` onto the
namespace, then `build_config` proceeds as if the raw `--can-dia`/`--can-length`
had been given.

### Ordered `OPTIONS` (the full list, with types / defaults / bool styles / gating)

| # | dest | flag | type | default | choices / bool_style | prompt_when | help |
|---|---|---|---|---|---|---|---|
| 1 | `type` | `--type` | CHOICE | `soda` | `(*cans.preset_names(), "custom")` | — | known can type, or `custom` to give raw `--can-dia`/`--can-length`; a preset loads its diameter+length |
| 2 | `can_dia` | `--can-dia` | FLOAT | `None` (`required=True`) | — | `(("type","custom"),)` | custom can diameter, mm (only with `--type custom`) |
| 3 | `can_length` | `--can-length` | FLOAT | `None` (`required=True`) | — | `(("type","custom"),)` | custom can length, mm (only with `--type custom`) |
| 4 | `total_length` | `--total-length` | STR | `None` | — | — | total shelf length; mm (`406.4`) or inch (`16in` / `16"`). Exactly one of this / `--count` |
| 5 | `count` | `--count` | INT | `None` | — | — | capacity target in cans instead of `--total-length` |
| 6 | `plate` | `--plate` | STR | `256x256` | — | — | printer bed `WxD` in mm (default Bambu Lab P1S) |
| 7 | `plate_margin` | `--plate-margin` | FLOAT | `10.0` | — | — | keep-out margin per side, mm |
| 8 | `wall` | `--wall` | FLOAT | `2.0` | — | — | shell wall thickness, mm |
| 9 | `fit` | `--fit` | CHOICE | `normal` | `("snug","normal","loose")` | — | clearance preset: snug 0.25 / normal 0.40 / loose 0.60 mm (lane + joint) |
| 10 | `lock_style` | `--lock-style` | CHOICE | `dovetail` | `("dovetail","clip")` | — | segment joint: integrated `dovetail` (default) or separate `clip` |
| 11 | `stack` | `--no-stack` | BOOL | `True` | `NEGATIVE_OFF` (no `negative_flag`) | — | disable the vertical stacking interface |
| 12 | `gridfinity_base` | `--gridfinity-base` | BOOL | `False` | `POSITIVE_ON` | — | add a Gridfinity foot base (default: plain flat bottom) |
| 13 | `output_dir` | `--output-dir` | PATH | `Path(".output")` | — | — | directory for STL/STEP output |
| 14 | `name` | `--name` | STR | `None` | — | — | base file name (default: derived from config) |

Notes on the schema choices (all consistent with `schema.py`'s
`__post_init__` rules):

- `--type` is a **CHOICE with a non-None default** (`soda`) — required by the
  schema — whose choices are the six preset names **plus a `custom` member**. It
  makes `bingrid can` with no args show a numbered type menu via the prompter,
  exactly like `battery`, and `custom` is the menu entry that opens the raw-dims
  path interactively.
- **`--can-dia` / `--can-length` gate on `--type custom`** via
  `prompt_when=(("type","custom"),)` and are marked `required=True` with
  `default=None` — the exact pattern `holder` uses to gate `--item-w`/`--item-d`
  on `--pocket-shape rect`. This resolves review finding 6: an interactive user
  who picks `custom` from the menu is then **required** to enter a diameter and
  a length (the walkthrough re-prompts on empty input); a user who picks a preset
  never sees those prompts and the preset supplies the dims. Non-interactively,
  the same gate is a precheck guard (below). There is **no** interactive
  "preset + raw dims" ambiguity because the gate makes the two mutually
  exclusive by construction.
- Because `--type` always has a value (`soda` by default or the chosen menu /
  flag value), `build_config` keys off `args.type`: `custom` → use the raw
  `--can-dia`/`--can-length`; any preset name → load that preset's dims
  (resolves review finding 1 — there is no need to detect an "explicitly given
  `--type`" from raw argv, which `precheck`/`build_config` cannot see; they
  receive only the parsed `Namespace`).
- `--total-length` is **STR** (not FLOAT) so `16in` / `16"` reach `build_config`
  intact for `parse_length_mm`.
- **Stacking is `BoolStyle.NEGATIVE_OFF`, flag `--no-stack`** — mirroring
  `grid.py`'s `--no-magnets` exactly (the only existing `NEGATIVE_OFF` user). The
  builder emits `opt.flag` itself as `action="store_false", default=True`, so the
  OptionSpec `flag` is the **negative** name `--no-stack` and there is **no**
  `negative_flag` (the schema's `__post_init__` rejects a `negative_flag` on a
  non-PAIR BOOL). The argparse `help` reads as the *disable* action (lifted
  verbatim: "disable the vertical stacking interface"), while `prompt_label`
  ("Vertical stacking interface") and `prompt_help` ("seat one dispenser on
  another; on by default") carry the positive sense so the walkthrough never
  asks a double negative. The exact spec:

  ```python
  OptionSpec("stack", "--no-stack", OptionType.BOOL,
             "disable the vertical stacking interface", default=True,
             bool_style=BoolStyle.NEGATIVE_OFF,
             prompt_label="Vertical stacking interface",
             prompt_help="seat one dispenser on another (on by default)")
  ```
  (We deliberately do NOT use `PAIR` with a `--stack`/`--no-stack` pair here;
  the locked decision is a single `NEGATIVE_OFF` flag, matching `--no-magnets`.)
- `--gridfinity-base` uses `BoolStyle.POSITIVE_ON` (off by default).
- The only `prompt_when` gates are the two on `--can-dia`/`--can-length`
  (gating on `type == "custom"`); every other option is always meaningful.

### `build_config(args) -> CanDispenserConfig`

1. **Resolve the can dims off `args.type`** (always populated; default `soda`).
   - `args.type == "custom"` → use the raw `--can-dia`/`--can-length` verbatim
     (the gate + `required=True` guarantee both are present interactively; the
     precheck guarantees both non-interactively).
   - any preset name → factory-load `cans.PRESETS[args.type]` onto the namespace
     battery-style: `args.can_dia = preset.diameter`,
     `args.can_length = preset.length`.
   No raw-argv inspection is used (see finding 1): the `custom` member makes the
   preset-vs-custom choice explicit in `args.type` itself.
2. **Resolve the driver.** Exactly one of `--total-length` / `--count`:
   - `total_length` present → `total_length_mm = parse_length_mm(args.total_length)`
     (a `ValueError` here is caught by the dispatcher's `build_config`
     `ValueError` guard → exit 2), `count=None`.
   - else `count = args.count`, `total_length_mm=None`.
3. **Resolve the plate.** Split `args.plate` (`"256x256"` → `256,256`); build
   `PlateConfig(width, depth, margin=args.plate_margin)`.
4. **Resolve the joint.** `CanJointConfig(style=args.lock_style, connector=...)`
   with `connector.clearance = FIT_PRESETS[args.fit]` so the dovetail slide fit
   mirrors `--fit`.
5. Construct and return the frozen `CanDispenserConfig(...)`. Any invariant
   failure raises `ValueError` from `__post_init__` → the dispatcher maps it to
   exit 2.

### `precheck(args) -> str | None` (exit-2 error strings)

Returns an error string (dispatcher prints `error: <msg>` and exits 2) or `None`.
Precheck does **only cheap, parse-level / flag guards** — it never re-derives the
segmentation or capacity arithmetic (resolves review finding 7: that math is the
config's single source of truth, and the plate-too-small case surfaces as the
config's own `ValueError`, which the dispatcher already maps to exit 2 with
`error: <msg>`). Rules and **exact strings**:

1. **Custom can needs both raw dims** (the only reachable can-dims guard;
   resolves finding 1). `args.type` is always set, so there is no "preset vs
   explicit type" conflict to detect — the `custom` member already disambiguates.
   The remaining guard is pair-completeness on the custom path:
   - `args.type == "custom"` and not (`--can-dia` and `--can-length` both given)
     → `"custom can needs both --can-dia and --can-length"`.
   - `args.type != "custom"` → the preset supplies the dims; the raw flags, if
     passed, are ignored (no error).
   (Interactively this branch is unreachable because `required=True` on the
   gated flags forces both values; the guard covers the non-interactive caller
   who passes `--type custom` with one or neither dim.)
2. **Driver: exactly one of `--total-length` vs `--count`.**
   - both given → `"give either --total-length or --count, not both"`.
   - neither given → `"one of --total-length or --count is required"`.
3. **Length string parses** (only when `--total-length` given): try
   `parse_length_mm(args.total_length)`; on `ValueError` return its message
   (the precise `"--total-length: cannot parse '<raw>' as a length …"` string).
4. **Plate string parses:** `--plate` must be `"<w>x<d>"` with positive numbers →
   else `"--plate must be WxD in mm, e.g. 256x256"`.

The **plate-too-small / segment-too-short** cases are NOT re-checked here;
`CanDispenserConfig.__post_init__` raises `"plate too small for even one can of
this size; increase the plate or reduce the can"` (and the segment-too-short
message), and the dispatcher's `build_config` `ValueError` guard maps it to the
same exit-2 `error: <msg>` output. One copy of the arithmetic, no drift.

Order: custom-dims guard → driver guard → length parse → plate parse. First
failure wins (returns immediately), matching `holder.precheck`.

### `build_and_export(config, args, exporter) -> list[Path]` (one file PER SEGMENT)

```python
def build_and_export(config, args, exporter):
    paths = []
    segments = make_segments(config)          # list[SegmentSpec], len == segment_count
    base = args.name or exporter.can_default_name(config)
    builder = CanDispenser(config)
    for seg in segments:
        model = builder.build_segment(seg)
        seg_name = exporter.can_segment_name(base, seg.index, seg.count)
        paths += exporter.export(model, config, name=seg_name)   # STL + STEP per segment
    if config.joint.style == "clip":
        clip = builder.build_clip()
        paths += exporter.export(clip, config, name=f"{base}_clip")
    return paths
```

`make_segments(config)` is a small pure helper (in the generator or config
module) that turns `config.segment_count` / `seg_length` into the ordered
`SegmentSpec` list, setting `is_first`/`is_last`/`male_top`/`female_bottom`
per the column rules. It is pure and unit-testable.

### `summary(config, paths) -> str`

Reports the split clearly, e.g.:

The counts below are shown as `<…>` placeholders because the exact figures fall
out of `pitch_z` / `column_reserve_z` for the chosen can (resolves findings 11
& 12 — no hand-tuned numbers that could contradict the formulas). The summary
computes them from the config at render time:

**Preset-path header** (the config's dims match a `cans.PRESETS` entry):

```
Built can dispenser: soda (dia 66.0 x len 115.0 mm)
  total length 406.4 mm, 2 segments @ 203.2 mm each
  capacity <capacity> cans overall (~<cans_in_segment> per segment, nominal split)
  joint: dovetail (snap-detent), stack: on, gridfinity base: off
  wrote .output/can_soda_406mm_seg1of2.stl
  wrote .output/can_soda_406mm_seg1of2.step
  wrote .output/can_soda_406mm_seg2of2.stl
  wrote .output/can_soda_406mm_seg2of2.step
```

**Custom-path header** (resolves review finding 5 — the dims match no preset, so
the type recovery returns `None` and the header prints the literal word
`custom`, exactly as `battery.summary` prints `Battery type: custom`). Same body,
only the first line differs:

```
Built can dispenser: custom (dia 70.0 x len 120.0 mm)
  total length 406.4 mm, 2 segments @ 203.2 mm each
  capacity <capacity> cans overall (~<cans_in_segment> per segment, nominal split)
  joint: dovetail (snap-detent), stack: on, gridfinity base: off
  wrote .output/can_70x120_406mm_seg1of2.stl
  ...
```

where `<capacity>` is `config.capacity` and the per-segment figures are
`config.cans_in_segment(i)` for each segment (which sum to `<capacity>`
exactly, and are labelled a *nominal split* per finding 5). The header's first
word is the recovered type: match the config's `can_dia`/`can_length` against
`cans.PRESETS` the way `battery.summary` matches shape + footprint — a hit prints
the preset name (`soda`), a miss prints the literal `custom`. **No original-units
annotation** (resolves review finding 6): `summary(config, paths)` is called
without the namespace (verified in `app._run_tail` / `battery.summary`), and
`CanDispenserConfig` stores only the resolved `total_length_mm` float — the raw
`"16in"` string the user typed is not retained anywhere the summary can read, so
the summary prints only the resolved mm total (`406.4 mm`) and the derivable
segment lengths, never a `(16in)` provenance tag. (We deliberately do NOT
persist the raw string on the config; the resolved mm float is the single source
of truth and the provenance tag is not worth carrying extra state.) Segment
lengths print rounded to 0.1 mm (`203.2`, `186.3`), but the tests assert the
underlying floats with `pytest.approx` since e.g. `558.8/3` is non-terminating.

### Registration + wiring

`SPEC = GeneratorSpec(name="can", help="Generate a parametric can-storage "
"gravity dispenser.", options=OPTIONS, build_config=build_config,
build_and_export=build_and_export, summary=summary, precheck=precheck)` then
`REGISTRY.register(SPEC)` at import.

`cli/generators/__init__.py` gains one line **after** `battery`:

```python
from . import can  # noqa: F401  registers "can" fifth
```

so the registry order is `["grid", "bin", "holder", "battery", "can"]`.

**At implementation, edit BOTH places in `cli/generators/__init__.py`
(resolves review finding 4):** (1) add the `from . import can` import line after
the `battery` import, and (2) update the module docstring's literal order list
from `["grid", "bin", "holder", "battery"]` to `["grid", "bin", "holder",
"battery", "can"]`. The docstring prose edit is easy to miss alongside the
import line, so it is called out explicitly here as a two-part change, not one.

---

## E. Exporter — `src/bingrid/exporter.py`

Two additions, no change to existing names (byte-stable paths preserved):

```python
def can_default_name(self, config: CanDispenserConfig) -> str:
    """Reproducible base name: can_<type-or-custom>_<len>mm[_tags].
    e.g. a 406 mm soda dispenser -> 'can_soda_406mm'; a custom 70x120 can ->
    'can_70x120_406mm'. Tags: '_nostack' when stacking off, '_gf' when the
    gridfinity base is on, '_clip' when lock-style is clip. Floats use the
    same _trim() helper the bin/holder names use."""

def can_segment_name(self, base: str, index: int, count: int) -> str:
    """Per-segment name: '<base>_seg<index+1>of<count>'.
    e.g. can_default_name + (0, 2) -> 'can_soda_406mm_seg1of2'."""
```

Export itself reuses the existing `export(model, config, name=...)` (STL +
STEP). When `name` is given, `export` reads only `self.output_dir` and that
`name` (verified against `exporter.py`), so a `CanDispenserConfig` passed
positionally works even though the method's annotation is `config: GridConfig`.
To keep the type checker honest (resolves finding 14), **widen the `export`
annotation** to `config: "GridConfig | BinConfig | CanDispenserConfig"` (a
`Union`; the method body is unchanged and uses nothing beyond `output_dir` +
`name` on this path) — a one-line signature edit, not a behavior change. The
`build_and_export` call always passes an explicit `name` (`can_segment_name`),
so the duck-typed branch is the only one exercised. `can_default_name` recovers
the preset name via `cans.PRESETS` (import `cans` lazily inside the method to
keep the module import path light, matching how the painted-export methods
import `trimesh` lazily).

---

## F. Docs

This file is the design doc (style matches `snug-fit-holder-bins.md`). The
`docs/features/README.md` table gains a row:

```
| Can-storage gravity dispenser (single-rail front-loader; plate-aware length segmentation; integrated dovetail+snap joint; presets soda/soda_slim/soup_small/soup_reg/chunky/tall) | 🧭 designed | [can-storage.md](can-storage.md) |
```

flipped to ✅ shipped only once implementation + tests land. No sample STL is
named or committed (licensing).

---

## G. Samples — `run-sample-cans.sh`

A new script matching `run-sample-grid.sh` style (shebang, `set -euo pipefail`,
`cd "$(dirname "$0")/src"`, a dedicated output subdir, commented flags, a
trailing `ls`). The two required target lines:

```bash
# 16" soda shelf -> 406.4 mm -> 2 segments (~203 mm each) on a 256 plate
bingrid can --type soda --total-length 16in \
    --output-dir "$OUT" --name can_soda_16in

# 22" soda shelf -> 558.8 mm -> 3 segments (~186 mm each)
bingrid can --type soda --total-length 22in \
    --output-dir "$OUT" --name can_soda_22in
```

(Plus a couple of illustrative extra lines — a `--count` capacity target, a
`--lock-style clip` example, and a `--gridfinity-base` example — mirroring how
`run-sample-grid.sh` shows a spread.)

---

## Test plan (self-contained; no sample files)

Fast unit tests measure the pure math; integration tests (marked
`@pytest.mark.integration`, deselected by default) build real solids and measure
**our own** generated meshes with `MeshInspector`. New test files mirror the
existing split: `tests/test_cans.py`, `tests/test_can_config.py`,
`tests/test_can_cli.py`, `tests/test_can_integration.py`.

### Unit — preset resolution (`test_cans.py`)

- `preset_names()` returns the six names in insertion order, `soda` first.
- Each preset has positive `diameter`/`length`; `CanPreset` rejects a
  non-positive value (import-time validation).
- `type_help()` lists every preset and the custom-can note.
- `build_config` with `--type soda` loads `can_dia=66.0`, `can_length=115.0`
  onto the config; `--type custom --can-dia 70 --can-length 120` produces those
  raw dims (and ignores any preset). `cans.preset_names()` does NOT include
  `custom` (it is a `--type` choice member added only in the generator OPTIONS,
  not a preset).

### Unit — segmentation + inch parsing (`test_can_config.py`, pure, no CadQuery)

- **Inch parsing:** `parse_length_mm("406.4") == 406.4`;
  `parse_length_mm("16in") == pytest.approx(406.4)`;
  `parse_length_mm('16"') == pytest.approx(406.4)`;
  `parse_length_mm("22in") == pytest.approx(558.8)`;
  `parse_length_mm(300) == 300.0`; malformed strings (`"16mm"`, `"abc"`, `""`,
  `"-5"`, `"0"`, `"-5in"`) raise `ValueError`; and — exercising the numeric
  branch's shared positivity gate (finding 4) — **numeric** `parse_length_mm(0)`
  and `parse_length_mm(-5.0)` also raise `ValueError` (not just the string
  forms).
- **Segmentation worked targets:** soda, plate `256×256`, margin `10`:
  - `total-length 16in` → `usable_seg_len == 236`, `segment_count == 2`,
    `seg_length == pytest.approx(203.2)`, each `<= 236`.
  - `total-length 22in` → `segment_count == 3`,
    `seg_length == pytest.approx(186.266…)`, each `<= 236`.
- **Even-split invariant:** `seg_length * segment_count == pytest.approx(total_length)`
  and `seg_length <= usable_seg_len + 1e-9` for a sweep of lengths. All
  non-integer segment lengths (e.g. the 22in `186.266…`) are asserted with
  `pytest.approx`, never `==` (finding 12).
- **Count driver:** `--count N` → `total_length == column_reserve_z + N*pitch_z`
  and `capacity == N` (round-trips through the once-reserved model).
- **Exact per-segment partition (resolves findings 2 & 3):**
  `sum(config.cans_in_segment(i) for i in range(config.segment_count)) ==
  config.capacity` EXACTLY (not "within one can"), for a sweep of presets ×
  lengths. `capacity` is monotonic non-decreasing in `total_length`.
- **Reserve model:** `column_reserve_z` is subtracted exactly once (assert
  `capacity == floor((total_length - column_reserve_z)/pitch_z)`); a short
  interior segment never yields a negative count (`cans_in_segment(i) >= 0`).
- **`cans_per_interior_segment` formula pinned (resolves review finding 8):** on
  a worked case (soda / normal, a known interior `seg_length`), assert
  `cans_per_interior_segment == floor((seg_length - joint_reserve_z) / pitch_z)`
  — using `joint_reserve_z`, NOT `column_reserve_z` — so a mistaken reserve in
  the implementation is caught. This is a DISTINCT assertion from the column
  `capacity` and from the `cans_in_segment` partition sum: it locks the physical
  interior figure's own formula rather than the display partition.
- **Validation guards:** both drivers set → `ValueError`; neither set →
  `ValueError`; plate margin ≥ half the bed → `ValueError`; a plate too small for
  one can (`cans_per_plate < 1`) → `ValueError`; a segment too short
  (`seg_length <= joint_reserve_z + pitch_z`) → `ValueError`; non-positive
  can/wall → `ValueError`.
- **Joint depth-vs-cap guard actually fires (resolves review findings 1 & 2):**
  on `CanJointConfig`, a dovetail with `connector.depth = 7.0` and `cap = 6.0`
  (depth ≥ cap) raises `ValueError("joint dovetail depth must be less than the
  joint cap thickness")` — a test that genuinely OBSERVES the exception (the
  round-3 guard could not). A **passing boundary** case `depth = 5.9`, `cap =
  6.0` constructs cleanly. And the **defaults** (`depth = 5.0`, `cap = 6.0`)
  construct cleanly, so `CanDispenserConfig` with the default joint and the soda
  preset builds — pinning that the headline 16in/22in soda targets are not
  rejected (finding 2). A `cap <= 0` also raises.
- **Zero-capacity length driver (resolves review finding 1):** a `--total-length`
  just above `pitch_z` but **below** `column_reserve_z + pitch_z` (so it resolves
  to `segment_count == 1`, `seg_length == total_length > pitch_z` — the
  segment-too-short guard passes — yet `capacity == 0`) → the new
  `"total length too short to hold even one can after the end-cap reserve; …"`
  `ValueError`. Paired with a positive assertion that `--total-length` exactly at
  `column_reserve_z + pitch_z` builds with `capacity == 1`, so the guard's
  boundary is pinned and does not over-reject. (The `--count 1` driver is also
  asserted to pass with `capacity == 1`, confirming only the length driver could
  reach the zero-capacity state.)
- **Joint fit mapping:** `clearance` equals `FIT_PRESETS[fit]` for each preset;
  the resolved `joint.connector.clearance` matches; `joint_reserve_z == 0` for
  `--lock-style clip` and `== joint.length_z` for `dovetail`.

### Unit — CLI / precheck guards (`test_can_cli.py`)

Build the parser via `app_mod._build_top_parser()` and assert each precheck
branch returns the **exact** exit-2 string:

- `--type custom --can-dia 70` (no length) →
  `"custom can needs both --can-dia and --can-length"`; `--type custom` with
  neither dim → the same string; `--type custom --can-dia 70 --can-length 120`
  → `None` (clean). A preset (`--type soda`) passed with stray `--can-dia` →
  `None` (preset wins, no error).
- both `--total-length` and `--count` →
  `"give either --total-length or --count, not both"`.
- neither driver → `"one of --total-length or --count is required"`.
- bad length string → the `"--total-length: cannot parse '…' as a length …"`
  message.
- bad plate string → `"--plate must be WxD in mm, e.g. 256x256"`.
- tiny plate for a big can → `main(...)` exits 2 with `error: plate too small
  for even one can of this size; …`. This is asserted at the **`main`/exit-code
  level** (the message originates in `CanDispenserConfig.__post_init__` and is
  mapped by the dispatcher's `build_config` `ValueError` guard), NOT by calling
  `precheck` — precheck no longer computes capacity (finding 7).
- a clean `bingrid can --type soda --total-length 16in --no-input` round-trips
  through `main` with rc 0 writing per-segment files (via `tmp_path`
  `--output-dir`): assert `seg1of2` and `seg2of2` STL + STEP all exist.
- **interactive custom path (finding 6):** feed the prompter a menu answer of
  `custom` then diameter/length values (the `--no-input`-off walkthrough, the
  way the holder/battery interactive tests drive the prompter); assert the
  resolved config carries the typed dims, and that an empty diameter answer
  re-prompts (the `required=True` gate) rather than falling back to `None`.
- schema integrity: the `can` spec's `OPTIONS` pass `GeneratorSpec`
  `__post_init__` (no dup dests; the two `--can-*` gates reference the earlier
  `type` option) — covered by importing the module (registration would raise
  otherwise), plus an explicit assertion on option order/flags and that
  `--can-dia`/`--can-length` carry `required=True` + `prompt_when=(("type",
  "custom"),)`.

### Integration — build + measure our own meshes (`test_can_integration.py`)

Marked `integration`; mirrors `test_battery_integration.py`.

- **Every preset builds watertight:** for each `cans.preset_names()`, build each
  segment of a short `--count 4` dispenser; assert every segment solid
  `.val().isValid()` and `MeshInspector(...).is_watertight`.
- **Segment length matches the config:** the built segment's Z extent ≈
  `config.seg_length` (within tessellation tolerance) via `MeshInspector.extents`.
- **Lane bore present:** a Z-mid `MeshInspector.slice_at` shows one interior void
  (the lane channel) whose width ≈ `lane_bore` (the `hole_extents` pattern the
  foot/holder tests already use).
- **Joint mates:** build two adjacent segments; the male top rail's bounding
  extents ≈ the female bottom socket's extents minus `2*clearance` (slide fit),
  asserted from the two meshes' sections near the mating faces. Clip mode
  (`--lock-style clip`) instead produces a separate clip file and flat faces
  (assert no rail void at the seam).
- **16in / 22in soda split counts:** `main(["can","--type","soda",
  "--total-length","16in","--output-dir",tmp])` writes exactly `seg1of2` +
  `seg2of2` (2 segments); `22in` writes `seg1of3..seg3of3` (3 segments).
- **Stack + gridfinity base flags:** `--no-stack` omits the stack lugs
  (bounding footprint unchanged, no bottom lug void); `--gridfinity-base` unions a
  Gridfinity foot (the built first segment's bottom shows the socket-mate foot,
  reusing the foot regression idea from the bin tests). Default (no `--gridfinity-
  base`) leaves a flat bottom (no foot).

A design note on testability: because **all** the segmentation, inch-parsing,
capacity, and joint-clearance math lives in `CanDispenserConfig` /
`parse_length_mm` with no CadQuery, the hard-to-get-right arithmetic is covered
by fast pure tests; the slow integration tests only confirm the geometry honors
those numbers. That split is the sign the design is testable.

---

## Reuse summary

- **Schema-driven CLI** — one `OptionSpec` list feeds both argparse and the
  prompter; `--type` renders as a numbered menu exactly like `battery`.
- **Preset data module** — `cans.py` is `batteries.py`'s twin (frozen dataclass +
  ordered dict + `preset_names()`/`type_help()`, no CadQuery/CLI imports).
- **Dovetail vocabulary + profile math** — the segment joint reuses
  `ConnectorConfig` (`width`/`depth`/`flare`/`clearance`/`inner_width`) and the
  trapezoid-profile math, which §C.0 **extracts** into a shared
  `dovetail_profile(connector, male)` helper (leaving `ConnectorFeature`
  byte-identical). The placement is NEW — the joint mates along Z on the
  top/bottom faces, not on XY frame edges — and the snap detent is new. (This is
  a real refactor, not an already-available helper; stated plainly per the
  review.)
- **Gridfinity foot** — the optional base delegates to `BinFootFeature` via a
  derived `base_bin`, not re-implemented.
- **Fit presets** — `FIT_PRESETS` (snug/normal/loose) drives lane AND joint
  clearance, same table the holder uses.
- **Exporter** — reuses `export` (STL+STEP); adds only the two name helpers.
- **MeshInspector** — the measurement backbone for the integration tests.

## Decisions (locked for v1)

1. **`can` is a full generator, not a holder front-end.** Its geometry (lane
   shell, gravity feed, dispense mouth, segment joints) shares nothing with the
   pocket-grid holder, so it owns a `CanDispenserConfig` + its own
   `DispenserFeature` pipeline rather than loading dims onto a `HolderConfig`.
   `--type` still follows the battery front-door shape for the preset UX.
2. **Print orientation is upright (feed axis vertical); the feed axis
   (`seg_length`) is sized against `usable_min`, the two cross-section axes
   against `usable_x`/`usable_y`.** See "Print orientation of a segment": the
   feed-axis bound is conservative and orientation-independent (a segment fits
   however the slicer rotates it), and the cross-section bound is enforced
   separately in `__post_init__` so an oversize can is rejected rather than
   silently producing an unprintable shell. A follow-up could size `seg_length`
   against a distinct printer-Z limit (the taller Z envelope) when it meaningfully
   reduces the segment count, but v1 keeps the simple, always-safe single bound —
   and the worked 16in/22in targets both pass under it.
3. **Even split.** `seg_length = total_length / segment_count` so every segment
   is identical (one print profile, interchangeable middles), rather than packing
   full-length segments plus a short remainder.
4. **Integrated dovetail + snap detent is the default joint; the clip is a
   fallback.** The integrated joint is our creative stamp (no loose part to lose);
   `--lock-style clip` reproduces the reference's separate-bridge idea for users
   who prefer it.
5. **Plain flat bottom by default; Gridfinity base is opt-in.** Per the user's
   own note ("we don't need a Gridfinity bottom… although it might be a nice
   option"): the can weight holds it in place, so `--gridfinity-base` is an
   off-by-default `POSITIVE_ON` flag, independent of `--stack`.
6. **`--total-length` is a STR option** so inch suffixes survive argparse;
   `parse_length_mm` is the single parser, used by both `precheck` and
   `build_config`.

### Deferred to follow-ups (not in v1)

- **Multi-lane / multi-column** dispensers.
- **Non-even packing** (full segments + remainder) if print-time optimization
  ever matters more than interchangeable middles.
- **Dividers / labels / finger scoops** at the dispense mouth.
- **Longer-axis segment sizing** (Decision 2) when it meaningfully reduces the
  segment count for very long shelves.

---

## Responses to design review — round 1 (`CHANGES_REQUESTED`, 4 HIGH / 5 MEDIUM / 5 NIT)

All 14 findings are **addressed** in this revision; none are backlogged or
ignored, and every change stays inside the locked design decisions and the
original user request (single-rail front-loader, plate-aware segmentation,
integrated dovetail+snap joint, optional Gridfinity base, battery-style presets).

1. **HIGH — precheck can't see an explicit `--type` (infeasible guard).**
   *Addressed.* Added a `custom` member to the `--type` CHOICE; the preset-vs-
   custom decision now lives entirely in `args.type`, so neither precheck nor
   `build_config` needs raw argv. Precheck rule 1 is now just custom-pair
   completeness; `build_config` branches on `args.type == "custom"`.
2. **HIGH — per-segment vs overall capacity diverges.**
   *Addressed.* Split the reserve into `column_reserve_z` (once, end segments
   only) and `joint_reserve_z` (thin, per interior seam). `capacity` subtracts
   the column reserve once; `cans_in_segment(i)` is an exact integer partition of
   `capacity` that sums to it by construction. The test invariant is restated to
   `sum == capacity` exactly.
3. **HIGH — reserve makes short segments empty; wrong guard.**
   *Addressed.* Introduced `joint_reserve_z`; the segment-too-short guard is now
   `seg_length <= joint_reserve_z + pitch_z`, and `cans_per_interior_segment`
   uses the joint reserve, not the full dispense zone.
4. **HIGH — overstated `ConnectorFeature` reuse / no shared helper.**
   *Addressed.* Added §C.0: extract a config-agnostic `dovetail_profile` helper
   (byte-identical `ConnectorFeature`), consumed by `SegmentJointFeature` along
   Z. The Reuse summary and deliverable C now say the vocabulary/math are reused
   but the placement is new.
5. **MEDIUM — depth-vs-wall guard only in prose.**
   *Addressed.* Added the explicit guard to `CanDispenserConfig.__post_init__`
   (`joint.connector.depth >= wall + joint_reserve_z → ValueError`) and defined
   the reserve region it compares against; added `CanJointConfig.length_z`.
6. **MEDIUM — no interactive custom-can path.**
   *Addressed* via option (b): `custom` `--type` member +
   `prompt_when=(("type","custom"),)` + `required=True` on `--can-dia`/
   `--can-length`, mirroring holder's `--item-*` gating. OPTIONS table, prose,
   and tests now agree; an interactive custom path exists and is tested.
7. **MEDIUM — precheck duplicates config math.**
   *Addressed.* Precheck is now parse-level only; the plate-too-small /
   segment-too-short cases raise `ValueError` from the config and surface via the
   dispatcher's exit-2 mapping. One copy of the arithmetic.
8. **MEDIUM — ambiguous inch grammar.**
   *Addressed.* One grammar pinned: `^[+-]?\d+(\.\d+)?\s*(in|")?$` case-
   insensitively, `in`/`"` → ×25.4, no unit → mm, else/non-positive →
   `ValueError`. Fixed the example triple to three distinct forms.
9. **MEDIUM — `base_bin` delegation underspecified.**
   *Addressed.* `base_bin` now specifies `grid_x = max(1, ceil(outer_width/42))`,
   `grid_y = max(1, ceil(outer_depth/42))`, `height_units=1`, stock profile/
   clearance/radius defaults, origin-centered lattice (no re-centering), foot Z
   framing, and the narrower-than-42mm behavior.
10. **NIT — `__init__.py` docstring order.**
    *Addressed.* The wiring note already calls out updating the docstring list to
    `["grid","bin","holder","battery","can"]`; kept explicit as an
    implementation checklist item.
11. **NIT — summary counts contradict formulas.**
    *Addressed.* The summary sample now uses `<capacity>` / `<cans_in_segment>`
    placeholders computed from the config at render time.
12. **NIT — non-terminating 22in length.**
    *Addressed.* All non-integer segment lengths asserted with `pytest.approx`;
    prose standardized to `~186.27 mm`.
13. **NIT — unexplained `front_stop` / reserve constants.**
    *Addressed.* Added rationale for `lane_bore*0.25` and the `6.0 mm` floor and
    for the `column_reserve_z` / `joint_reserve_z` composition.
14. **NIT — `export` type hint vs `CanDispenserConfig`.**
    *Addressed.* Widen `export`'s annotation to a `Union` including
    `CanDispenserConfig` (body unchanged; only the `output_dir` + `name` path is
    exercised).

## Responses to design review — round 2 (`CHANGES_REQUESTED`, 2 HIGH / 2 MEDIUM / 4 NIT)

All 8 findings from the second review are **addressed** in this revision; none
are backlogged or ignored, and every change stays inside the locked design
decisions and the original user request.

1. **HIGH — `--stack` BOOL spec contradicts the `NEGATIVE_OFF` mechanism.**
   *Addressed.* The OptionSpec is now `OptionSpec("stack", "--no-stack", BOOL,
   …, default=True, bool_style=NEGATIVE_OFF, prompt_label=…, prompt_help=…)` with
   **no** `negative_flag`, mirroring `grid.py`'s `--no-magnets` verbatim (the
   builder emits `opt.flag` itself as `store_false, default=True`; the schema
   rejects a `negative_flag` on a non-PAIR BOOL). OPTIONS table row 11 now shows
   flag `--no-stack`, style `NEGATIVE_OFF (no negative_flag)`, and help as the
   disable action; the positive sense lives in `prompt_label`/`prompt_help`. The
   "neg `--no-stack`" note is gone.
2. **HIGH — no feasibility guard that the dispenser cross-section fits the
   plate.** *Addressed.* Added an explicit cross-section guard to
   `CanDispenserConfig.__post_init__`: `outer_width > plate.usable_x` or
   `outer_depth > plate.usable_y` (each with a `1e-9` tolerance) raises
   `ValueError("dispenser cross-section does not fit the plate; reduce the can
   size or enlarge the plate")`, surfaced as exit 2 by the dispatcher. Added a
   unit test for an oversize custom can (`--can-length 250`) → exit 2, distinct
   from the feed-axis `cans_per_plate` check.
3. **MEDIUM — printed orientation of a segment never pinned down.** *Addressed.*
   New "Print orientation of a segment" subsection states the segment prints
   upright (feed axis vertical) and maps each box dim to a printer axis:
   `outer_width` → bed-X (≤ `usable_x`), `outer_depth` → bed-Y (≤ `usable_y`),
   `seg_length` → printer Z, bounded conservatively by `usable_min` so the
   segment is printable in any slicer orientation. The B.2 prose and Decision 2
   were reconciled to this mapping, and the finding-2 cross-section guard enforces
   the two bed axes so orientation-independence actually holds.
4. **MEDIUM — `parse_length_mm` numeric branch skips the positivity check.**
   *Addressed.* The docstring and validation rules now state BOTH branches
   (numeric `float(text)`; string regex→×25.4) funnel through a SINGLE `> 0`
   gate before returning — no early return. Added unit cases: numeric
   `parse_length_mm(0)` and `parse_length_mm(-5.0)` raise `ValueError`, alongside
   the string `"0"` / `"-5in"` cases.
5. **NIT — `cans_in_segment` partition vs physical placement.** *Addressed.* Kept
   the exact-sum partition (correct for v1) and added a note in `cans_in_segment`
   and the summary that the per-segment figure is a NOMINAL even split, not a
   per-segment physical capacity; the summary now prints `~<n> per segment
   (nominal split)`.
6. **NIT — `summary` sample hardcodes `16in` provenance.** *Addressed.* Dropped
   the `(16in)` annotation from the summary sample and stated explicitly that the
   config stores only the resolved `total_length_mm` float and `summary` receives
   no namespace, so the raw units string is deliberately not recoverable or
   persisted; the summary prints the resolved mm total and derivable segment
   lengths only.
7. **NIT — `base_bin` local `import math` vs module-scope import.** *Addressed.*
   `base_bin` now uses the module-level `import math` (dropped the local
   re-import), matching the segmentation block; one import style for `math` in
   the file.
8. **NIT — `cans_per_interior_segment` formula never asserted.** *Addressed.*
   Added a unit assertion pinning `cans_per_interior_segment ==
   floor((seg_length - joint_reserve_z) / pitch_z)` on a worked case (using
   `joint_reserve_z`, not `column_reserve_z`), distinct from the column
   `capacity` and the partition sum.

## Responses to design review — round 3 (`CHANGES_REQUESTED`, 0 HIGH / 2 MEDIUM / 3 NIT)

All 5 findings from the third review are **addressed** in this revision; none are
backlogged or ignored, and every change stays inside the locked design decisions
and the original user request. The review confirmed all 16 source-level
assumptions hold; the findings were internal-consistency / specification gaps in
the design's own logic, fixed here.

1. **MEDIUM — a `--total-length` driver can pass all guards yet yield a
   zero-capacity dispenser.** *Addressed.* Added an explicit capacity floor to
   `CanDispenserConfig.__post_init__`: `if self.capacity < 1: raise ValueError(
   "total length too short to hold even one can after the end-cap reserve; …")`.
   This ties the user's resolved `total_length` to `column_reserve_z` (the
   existing `cans_per_plate` and segment-too-short guards did not), so a short
   length driver can no longer emit a real file holding zero cans. Added the
   matching unit test — `--total-length` just under `column_reserve_z + pitch_z`
   → `ValueError`, plus a boundary assertion that exactly `column_reserve_z +
   pitch_z` builds with `capacity == 1` (so the guard does not over-reject), and
   that `--count 1` still passes with `capacity == 1`. The arithmetic stays in
   one place (the config), surfacing at exit 2 via the dispatcher mapping.
2. **MEDIUM — `GridfinityBaseFeature` Z-framing given as two mutually exclusive
   options, not one pinned rule.** *Addressed.* Pinned exactly one Z datum: the
   shell's bottom cap face sits on `z = 0` and the lane grows into `+Z`. Added a
   derived `CanDispenserConfig.bottom_z` property (returns `0.0`) as the single
   named datum, and changed `GridfinityBaseFeature` to **union the foot into
   `z < 0`** beneath that datum (the shell is never translated). The either/or
   prose is gone. `FrontDispenseFeature` and `StackInterfaceFeature` on the
   bottom now explicitly key off `bottom_z`, so their Z math is identical whether
   or not `--gridfinity-base` is on.
3. **NIT — `dovetail_profile` extraction does not state whether the reach-
   direction sign lives in the helper.** *Addressed.* Added a sentence to §C.0:
   the helper returns points with `v` already signed by reach (`+depth` male /
   `−depth` female) and both `half_mouth`/`half_inner` shrunk by `clearance` only
   when `male` — i.e. exactly today's `pts_local`. The caller re-applies neither
   the sign nor the shrink; it only maps `(u, v)` onto its chosen frame. This is
   what keeps `ConnectorFeature` byte-identical.
4. **NIT — `base_bin` builds an (unused) stacking lip via `BinConfig` default.**
   *Addressed.* Added a note to the `base_bin` docstring: `stacking_lip` keeps
   its `BinConfig` default (`True`) but is inert — `GridfinityBaseFeature` runs
   only `BinFootFeature`, never `StackingLipFeature`, so no Gridfinity lip is
   emitted; the dispenser's own `StackInterfaceFeature` owns vertical stacking.
5. **NIT — summary header example omits the custom-type branch wording.**
   *Addressed.* Added the explicit custom-path header example (`Built can
   dispenser: custom (dia 70.0 x len 120.0 mm)`) alongside the preset-path one,
   and stated that the first word is the recovered type — a `cans.PRESETS` match
   prints the preset name, a miss prints the literal `custom`, exactly as
   `battery.summary` prints `Battery type: custom`.

## Responses to design review — round 4 (`CHANGES_REQUESTED`, 1 HIGH / 2 MEDIUM / 4 NIT)

All 7 findings from the fourth review are **addressed** in this revision; none
are backlogged or ignored, and every change stays inside the locked design
decisions and the original user request (single-rail front-loader, plate-aware
segmentation, integrated dovetail+snap joint reusing the `ConnectorConfig`
vocabulary, optional Gridfinity base, battery-style presets). The review
confirmed all 16 source-level assumptions again; the three substantive findings
(1 HIGH, 2 MEDIUM) were self-consistency problems the round-3 revision
introduced, fixed here by giving the joint its own molded `cap` boss.

1. **HIGH — joint depth-vs-wall guard is mathematically inert (can never fire).**
   *Addressed.* The round-3 guard `connector.depth >= wall + joint_reserve_z`
   with `joint_reserve_z == connector.depth` reduced to `0 >= wall` and never
   fired. Fixed by introducing a dedicated **`CanJointConfig.cap`** field (the
   molded end-cap boss thickness, independent of the lane wall) and moving the
   guard onto `CanJointConfig.__post_init__` as `style == "dovetail" and
   connector.depth >= cap → ValueError("joint dovetail depth must be less than
   the joint cap thickness")`. Because `cap` does **not** contain `depth`, the
   comparison is a true bound that genuinely fires. The inert config-level guard
   is removed from `CanDispenserConfig.__post_init__`. §B.3, the §C edge-case
   "Joint depth vs cap boss," and `length_z`/`joint_reserve_z` docstrings are all
   updated. The test plan now includes a test that **observes** the exception
   (`depth=7.0`, `cap=6.0`) plus a passing boundary (`depth=5.9`, `cap=6.0`).
2. **MEDIUM — default dovetail depth (5.0) exceeds default wall (2.0); a correct
   guard rejects the default soda build.** *Addressed* by the same `cap` change:
   the dovetail lives inside the `cap`-thick boss, not the 2 mm lane wall, so the
   relevant bound is `depth < cap`. With the defaults `depth=5.0`, `cap=6.0` the
   guard passes, so the headline `--type soda --total-length 16in` / `22in`
   builds (and all of `run-sample-cans.sh`) stay rc 0. The test plan adds an
   explicit assertion that the default joint + soda preset constructs cleanly and
   that 16in→2 seg / 22in→3 seg build rc 0. A 5 mm dovetail no longer threatens
   the 2 mm bore because it is cut into the boss, stated in §B.3 and §C.2.
3. **MEDIUM — `front_stop` model ambiguous (external block vs occluding lip).**
   *Addressed.* Pinned the **occluding-lip** model: `front_stop` is the *height*
   of a retaining lip rising from `bottom_z` within the existing front wall, so
   it adds nothing to the footprint. `outer_depth` drops the `front_stop` term →
   `outer_depth = lane_bore + 2*wall` in both the §B.4 derived table and the
   Print-orientation table, and `FrontDispenseFeature` (§C.2) is rewritten to
   carve the *same* solid (solid front wall up to `front_stop`, then a one-can-
   tall mouth cut above it in Z). `column_reserve_z = front_stop + wall` is
   unchanged and remains correct (both are feed-axis/Z quantities at the bottom
   end).
4. **NIT — `__init__.py` docstring + import order note.** *Addressed.* The §D
   wiring note now calls out editing BOTH `cli/generators/__init__.py` places at
   implementation: the `from . import can` import line AND the docstring's
   literal order list → `["grid","bin","holder","battery","can"]`.
5. **NIT — `cans_per_interior_segment` defined and tested but never consumed.**
   *Addressed* via option (b): the property docstring now states it is
   DIAGNOSTICS / FUTURE-USE ONLY — not rendered in the v1 summary (which prints
   the nominal `cans_in_segment(i)` split), kept solely as the pinned definition
   of a middle segment's physical hold, exercised by its unit test so the
   physical-interior formula cannot drift. Not dead display code.
6. **NIT — `parse_length_mm` numeric branch admits `bool`.** *Addressed.* Both
   the docstring and the validation rules now reject `bool` as the first check
   (`isinstance(text, bool) → ValueError`) before the numeric branch, so
   `parse_length_mm(True)` raises rather than returning `1.0 mm`. Only non-`bool`
   `str`/`int`/`float` are accepted.
7. **NIT — `PlateConfig` derived `@property` stubs comment-only.** *Addressed.*
   `usable_x`/`usable_y`/`usable_min` now have real bodies (`return self.width -
   2*self.margin`, etc.) with a note that they are order-independent derived
   properties `__post_init__` depends on, not optional shorthand.