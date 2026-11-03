# Can-storage dispenser — design

**Status:** ✅ shipped (sloped-shoebox rework: X-frame config + geometry,
`--slope-deg` / `--side-pattern` CLI, flat-top equal-height segments,
floor-slab drop-in dovetail only when split; `--lane-padding` dented-can
allowance and the 3° default slope).

## Idea

A `can` generator (`bingrid can …`) that produces a **parametric gravity can
dispenser** shaped like a **shoe box lying on its side on the shelf**. The box's
long axis runs front-to-back; its solid floor slopes gently down toward the
**front** so cans — lying on their sides, single file — roll forward under
gravity and are caught by a **front lip**. You **load and dispense from the
front**: push cans in at the front, gravity settles them forward, grab the lead
can off the lip. The two long side walls carry an **open cutout pattern** so you
can see and reach the cans and save filament; the floor, corners, lip, back
stop, and top/bottom rails stay solid where strength matters. The top edge
registers a unit stacked above so dispensers tower.

This is the project's first move from "Gridfinity-shaped parts" toward a
**general storage utility**: the generator shares the codebase's SOLID/DRY spine
(schema-driven CLI, frozen validated configs, a feature-pipeline geometry
builder, a dedicated exporter name) but owns its own container geometry rather
than reusing the bin/holder pocket model.

The headline capability is **plate-aware length segmentation**: you ask for a
total shelf length (mm or inches), and the generator splits the box end-to-end
**along its long axis** into printable segments that fit your bed, exporting one
file per segment and joining them with an **integrated dovetail-slide joint
molded into the segments**. A shelf that fits one plate is a **single piece with
no joint at all** — the dovetail exists only to re-join pieces that had to be
split.

> **This is a rework.** The shipped `can` (commit `d229f22`) modelled a **tall
> vertical tube** — load from the top, dispense from the bottom, feed axis
> vertical (Z), and it dovetailed **every** segment. In Bambu Studio the
> `can_soda_16in` STL came out as a plain tall box: no sloped floor, no front
> lip, no back stop. That geometry is wrong and is being replaced wholesale by
> the horizontal shoe-box model described here. The shipped `cans.py` preset
> library, the battery-style `--type` front-end, inch-aware `--total-length`,
> plate-aware segmentation, `--count`, `--fit`, per-segment `_segNofM` export,
> and the optional Gridfinity base are **preserved** (reconciled to the new
> geometry); the core lane/capacity geometry and the "dovetail every segment"
> behaviour are **replaced**.

### Shipped → reworked rename map (authoritative)

The shipped `CanDispenserConfig` and `SegmentSpec` model the old vertical tube
in a **Z-frame** (feed axis along Z). This rework moves the feed/roll axis to
**X** (the long, segmentable axis) and relabels the cross-section axes. The
design below is the single source of truth; **every name in the left column is
renamed to the right column, and the formula is reworked, not just relabelled.**
Properties not listed are unchanged.

| shipped (Z-frame) | reworked (X-frame) | change |
|---|---|---|
| `pitch_z` (= `lane_bore + clearance`) | `pitch_x` (= `can_dia + clearance`) | **formula reworked** — roll pitch is a can *diameter*, not a lane bore |
| `column_reserve_z` (= `front_stop + wall`) | `column_reserve_x` (= `front_lip_base_x + wall`) | reworked (see Reserve model) |
| `joint_reserve_z` | `joint_reserve_x` | relabelled axis |
| `CanJointConfig.length_z` | `CanJointConfig.length_x` | relabelled axis (value still `= cap`) |
| `outer_width` (= `lane_width + 2·wall`, shipped "shell X") | `outer_width` (= `lane_width + 2·wall`, **shell Y / lane width**) | **axis remeaning**: now the lane-width (Y) cross-section bound |
| `outer_depth` (= `lane_bore + 2·wall`, shipped "shell Y") | `outer_height` (= `wall + lane_bore + top_rail + slope_rise_x`, **shell Z / up**) | **reworked** — height now includes the floor slab, top rail, **and the per-segment slope rise** (see Finding 1), not a bare bore |
| `front_stop` (= `max(lane_bore·0.25, 6.0)`) | `front_lip_z` (= `clamp(can_dia·0.20, 6.0, can_dia·0.5)`; 0.30 before the front-opening fix, then 0.15) | **formula reworked** — lip height derived from the can *diameter* (see Finding 7) |
| `usable_seg_len` (= `plate.usable_min`) | `usable_seg_len` (= `plate.usable_x`) | **datum reworked** — segmentation now runs along bed X (the shipped value was `usable_min`; see Finding 5) |
| `base_bin` (`grid_y = ceil(outer_depth / 42)`) | `base_bin` (`grid_y = ceil(seg_length / 42)`) | **reworked** — the removed `outer_depth` is replaced by `seg_length` on the X footprint axis (see Finding 4) |
| `SegmentSpec(is_first, is_last, male_top, female_bottom)` | `SegmentSpec(is_front, is_back, male_pos, female_neg, floor_base_z)` | relabelled to the roll frame + a new continuous-ramp offset (see Finding 2) |

`make_segments` and `CanDispenserConfig.__post_init__` are **rewritten** to the
X-frame (the shipped versions build/validate the Z-frame fields). The shipped
`PlateConfig` and `parse_length_mm` are reused verbatim; `cans.py`,
`can_default_name`/`can_segment_name`, `dovetail_profile`, and the
`ConnectorConfig` vocabulary are reused unchanged.

## Use-orientation coordinate frame (the build frame — locked)

The single most important fix: **we model the box in the exact pose it sits on
the shelf** (lying horizontal). That use frame is the **build frame**: every
feature, guard and test below is stated in it. The **print pose** is chosen
separately by `--print-orientation` (default `on-end`): the exporter rotates
each finished piece only at export so it stands on the right end (see
"Print orientation (`--print-orientation`)"). `flat` keeps the use pose as the
print pose (floor down). Everything below is stated in this one frame:

| axis | meaning | runs | drives |
|---|---|---|---|
| **X** | **long axis = roll direction** | front (low end) → back (high end) | the axis **segmented + dovetailed** when the shelf exceeds the plate |
| **Y** | **lane width** (single lane, one can wide) | across the lane | `can_length + 2·clearance` |
| **Z** | **up** | floor → top | wall / back-stop / front-lip **height**, plus the slope rise |

**Why this pose prints well (and the old one did not).** With the box lying as
used: the **sloped solid floor prints as the bottom layers** — flat-ish on the
bed, strong, no supports; the **front lip, back stop, and patterned side walls
rise as ordinary vertical walls** — no overhangs. Printing it *standing up* (the
old mistake) would turn the slope and the side cutouts into unsupported
overhangs. So the design pins the use-orientation pose as the BUILD frame and
sizes every box dimension against the bed in that pose. (The user's 1/4-scale
test prints then showed that standing a piece on end prints even better: it
removes the roof bridge, ~130 mm on full-size chunky, that floor-down printing
leaves. That is why `--print-orientation on-end` is the default; the
geometry is still built here, in the use frame.)

A segment's outer box is `seg_length (X) × outer_width (Y) × outer_height (Z)`.
Because the floor is a ramp, the **true Z extent** of a segment's solid is
`outer_height` (the height already folds in the segment's slope rise — see
Finding 1 below). The three reject-gating dimensions and the bed axis each
bounds against:

| box dim | formula | bed axis bounded against | reject when |
|---|---|---|---|
| `seg_length` | per-segment length along X | `plate.usable_x` (long / roll) | — (segmentation keeps it ≤ by construction) |
| `outer_width` | `lane_width + 2·wall` (Y) | `plate.usable_y` (lane width) | `outer_width > plate.usable_y + 1e-9` |
| `outer_height` | `wall + lane_bore + top_rail + slope_rise_x` (Z, one segment's own envelope) | — | — (folded into `shelf_height`) |
| `shelf_height` | `outer_height + (segment_count − 1)·slope_rise_x` (Z, **built height of every segment**) | `plate.usable_min` (conservative) | `shelf_height > plate.usable_min + 1e-9` |

`seg_length` is the only dimension that can exceed a plate (segmentation
controls it; see the segmentation math). `outer_width` and `outer_height` are
fixed by the can (and, for the height, the segment length through the slope
rise) and must fit the plate, else the build is rejected. `outer_height` is
**bounded by `plate.usable_min` (conservative)** — not "bed Z or the shorter
axis": the part is printed flat so its height is along bed Z, but bounding the
height by the *shorter* usable bed axis keeps it printable regardless of how the
slicer seats or re-orients a short part. For a single short dispenser
`outer_height` is one can diameter plus the floor slab, the top rail, **and the
whole-shelf slope rise** — still comfortably under the bed for soda-class cans
(see the worked check in Finding 1).

## Scope — what we're building (and not)

**In scope (v1):**

- A new `can` generator (`bingrid can …`): a full `GeneratorSpec` (its own
  `OPTIONS`, `build_config`, `precheck`, `build_and_export`, `summary`),
  registered via `REGISTRY.register(SPEC)` and wired into
  `cli/generators/__init__.py`.
- **Single-lane horizontal shoe-box** gravity dispenser: one lane, cans lying on
  their sides rolling front-to-back, **load and dispense from the front**. No
  multi-lane, no top loader in v1.
- **Sloped solid floor** (`--slope-deg`, default `3.0°`), **front lip**, **back
  stop**, **open patterned side walls** (`--side-pattern hex|slots|solid`,
  default `hex`), and a **stackable top** (`--stack`/`--no-stack`).
- **Parametric from can diameter + length**, via raw `--can-dia` /
  `--can-length` OR a **`--type` preset** (battery-style) from `cans.py`.
- **Plate-aware length segmentation** along X, driven by `--total-length` (mm or
  inch) OR `--count` (capacity target) — exactly one. One file per segment.
- **Dovetail joint only when the shelf is split** — a single-plate shelf is one
  piece with no joint; split shelves join X-segments with the integrated
  dovetail (the only segment joint — see Decision 10).
- **Optional Gridfinity base** (off by default) reconciled with the sloped
  floor.

**Out of scope (v1), possible follow-ups:**

- **Flat (0°) floor** — the gravity dispenser requires a positive slope so cans
  roll; a non-gravity straight shelf (`slope_deg == 0`) is deliberately out of
  scope, so the slope range is the open interval `(0, 30)` (see Validation).
- **Multi-lane / multi-column** dispensers (one lane in v1).
- **Cavity-from-mesh** (deriving the lane from a supplied can STL).
- **Curved / variable-slope floors**, labels, dividers. (Finger access is now
  in scope: see "Finger cutouts".)
- **Mixed can sizes in one dispenser** (one can spec per build).

## Geometry elements (all in use-orientation)

All elements are modelled with the lowest solid point on `z = 0` and the box
growing in `+X` (front→back) and `+Z` (up). The front is the low end (`x = 0`);
the back is the high end (`x = seg_length` for a segment, the whole shelf for
the uncut case).

### Sloped solid floor

A **solid, watertight** bottom that tilts down toward the **front** so cans roll
forward. It carries **no pattern** — it is the rolling surface, so it must be
smooth and continuous.

- Slope angle `--slope-deg`, **default `3.0°`**, exposed and tunable. The floor
  top surface rises from the front to the back at this angle: over one segment
  of length `seg_length`, the back is higher than the front by
  `slope_rise_x = seg_length · tan(radians(slope_deg))`.
- Floor thickness is `wall` measured **vertically** (along Z), so the floor is a
  solid slab, not a thin skin. `outer_height` includes one `wall` of floor slab
  (see the derived table).
- **Clearance datum (chosen, stated once):** the `lane_bore` channel clearance
  is measured **vertically** (along Z), not perpendicular to the sloped surface.
  So `outer_height` allocates `lane_bore` as a pure vertical envelope above the
  floor top, and the per-segment slope rise `slope_rise_x` is added on top so the
  channel stays `lane_bore` tall everywhere from the front edge to the back edge.
  (Measuring perpendicular to the ramp would differ from the vertical bore by
  `cos(slope_deg)` ≈ 0.9986 at 3° (≈ 0.996 at 5°) — below tessellation tolerance — so the vertical
  convention is both simpler and effectively exact at the shallow design slopes.)
- A gentle slope (a few degrees) is enough to overcome rolling friction without
  the cans slamming the lip. **`3.0°` is the default** (user-approved after
  the 1/4-scale test prints; soda 16in ≈ 96 mm tall, ≈ 87 mm at the old 2°
  with no lane padding, ≈ 110 mm at 5°); `--slope-deg 2` keeps the shelf
  lower, and if cans stall on your print (rough first layers, light/dented
  cans) raise it further (e.g. `4`). Bounded to a sane range (`0 < slope_deg < 30`, see validation) so
  the floor can never be flat, invert, or go vertical.

### Continuous ramp across segments (Finding 2 — locked model)

A split shelf's floor is **one continuous ramp** from the whole-shelf front to
the whole-shelf back — this is what the gravity story requires (a can must roll
across every interior seam without stalling). It is **not** a per-segment reset
ramp (which would sawtooth at each seam and stall the cans).

The consequence, stated plainly: **segments are not fully interchangeable.** Each
segment has the **same footprint** (`seg_length × outer_width`) and the same
cross-section, but its floor starts at a different elevation, so segment *k*'s
floor is slope-offset from segment *k−1*'s. To carry this, `SegmentSpec` gains a
per-segment field:

```
floor_base_z = index · seg_length · tan(radians(slope_deg))
```

`SlopedFloorFeature` starts each segment's floor top at `floor_base_z` at its
local front (`x = 0`) and rises to `floor_base_z + slope_rise_x` at its local
back (`x = seg_length`), where `slope_rise_x = seg_length · tan(radians(slope_deg))`
is the **per-segment** rise (the local rise within one segment). So segment 0's
floor runs `0 → slope_rise_x`, segment 1's runs `slope_rise_x → 2·slope_rise_x`,
and so on; assembled, they form one unbroken ramp with no sawtooth. The name
`length` is disambiguated everywhere: the **local rise** uses `seg_length`, the
**base offset** uses `index · seg_length`.

**Flat-top, equal-height segments (convergence-review decision).** Every
segment stands on the flat bed (`z = 0`) and the ramp lives in the **floor
slab**, which thickens up the shelf: segment *k*'s floor top runs
`wall + floor_base_z → wall + floor_base_z + slope_rise_x`. Every segment of a
shelf is built to **one shared height**

```
shelf_height = outer_height + (segment_count − 1) · slope_rise_x
```

so the **top is flat across the whole shelf** and the stack lip / bottom recess
sit at the same Z on every segment. Any two shelves with the same `seg_length` /
segment count stack and register segment-for-segment. The back segment has
exactly `lane_bore` of clearance at its back; segments further forward have
extra headroom over the cans (harmless — cans load from the front). The
alternative (each segment `floor_base_z` taller with its own top) was rejected
because the stepped tops would leave a second split shelf misaligned by one
`slope_rise_x` (~10.6 mm for 16in soda at the 3° default, ~17.8 mm at 5°) at
every seam. A single piece has `shelf_height == outer_height`. Equivalently
`shelf_height = floor_slab + lane_bore + top_rail + total_length · tan(slope_deg)`,
where `floor_slab = wall + stack_recess` (`stack_recess = stack_lip + clearance`
with stack on, 0 with `--no-stack`).
Worked at the 3° default with the 1.5 mm lane padding (soda, stack on; the
built part adds the 2 mm stack lip): 200 mm single `shelf_height ≈ 85.18 mm`
before the front-opening auto-grow, 88.5 mm after it with the 0.20 lip (part
≈ 90.5 mm; see
"Front opening"), 16in `≈ 96.0 mm` on both segments (part ≈ 98.0 mm), 22in
`≈ 104.0 mm` on all three (part ≈ 106.0 mm) — well within the P1S Z. (At the
old 2° with no padding: 83.7 / 87.4 / 92.7 mm. At an explicit `--slope-deg 5`
with `--lane-padding 0`: 16in ≈ 108.8 mm, 22in ≈ 122.1 mm.) The
summary and README call the segments **"identical footprint, slope-offset
floor"**, never "interchangeable."

### Front lip / stop

A raised lip at the **low (front) end** that catches the lead can so it does not
roll off the front, while staying low enough that the user can still **grab and
remove** the front can (retain, don't trap).

- **Height rule (documented):** `front_lip_z = clamp(can_dia · LIP_FRACTION,
  LIP_MIN, can_dia · LIP_MAX_FRACTION)` where `LIP_FRACTION = 0.20`,
  `LIP_MIN = 6.0 mm`, `LIP_MAX_FRACTION = 0.5`. So the lip is **20 % of the can
  diameter** (0.4 × the radius): soda 13.2 mm, chunky 15.6 mm. Why that is
  enough: a can resting against a lip of height `h` only climbs it once the
  floor slope passes `arccos(1 − h/r)`, which is `arccos(0.6)` ≈ 53° at
  `h = 0.4·r` (≈ 45° at the previous 0.15), far above the 3° default and above
  the 30° maximum `--slope-deg`. (It was 0.30 until the front-opening fix
  below, then 0.15; any value in the open range `(0, 0.5)` retains a resting
  cylinder.) **0.15 → 0.20 (user-approved):** after the front-opening fix made
  the shelf taller, the user's 1/4-scale chunky test print let the test can
  roll out too easily, so the lip was raised a little to retain the cans
  better. The front-opening invariant below still holds: the taller lip takes
  the opening down 1:1 and the shelf auto-grows if that leaves too little. `--lip-height H` overrides the rule (mm at full
  size, × S under `--scale`, still clamped to `MIN_FRONT_LIP` there); it must
  be > 0 and below the can radius, else exit 2 (`--lip-height must be
  positive` / `--lip-height H mm must be below the can radius (R mm); a taller
  lip traps the can`). The hard guarantee
  is the cap: `LIP_MAX_FRACTION = 0.5` keeps the lip at or below `can_dia · 0.5`,
  i.e. the can **radius** — above the radius the lip would trap the can (you
  could not lift it out over the lip). The `6.0 mm` floor (`LIP_MIN`) ensures a
  small can's lip still prints and functions. The cap is on the **can diameter**,
  not the lane bore, precisely so the guarantee "never above the radius" holds
  exactly (a `lane_bore·0.5` cap would be the radius *plus one clearance*,
  slightly above the radius). `LIP_FRACTION`, `LIP_MIN`, and `LIP_MAX_FRACTION`
  are named constants documented here so a reader can tell them from arbitrary
  values.
- The lip rises `front_lip_z` from the floor's front edge, spanning the full
  lane width in Y, formed as the solid un-cut portion of the front wall. Its
  **roll-axis footprint** (how much of the floor run it consumes along X) is one
  `wall` thickness — see `front_lip_base_x` in the reserve model.

### Front opening (lift the can out — hard invariant)

To take a can out you lift it over the lip and slide it out the front, so the
vertical gap over the lip must clear the can. The user's 1/4-scale 16in
chunky print with the `--test-can` cylinder (19.5 × 31.5 mm) showed it did
not: the gap from the lip top to the roof underside was 18.72 mm, so the test
can would not go in through the front, and a can fed in from the seam end was
trapped (it could not be lifted over the lip). At full size the old 0.30 lip
left 69.6 mm for a 78 mm chunky can and 54.0 mm for a 66 mm soda on a 200 mm
single piece.

- **`front_opening_z`** (config property) = the vertical clear gap on the
  front piece (or single piece) from the lip top (`floor_slab + front_lip_z`)
  to the lowest solid over the lead can's way out, `x ∈ [0, front_lip_base_x
  + lane_bore]`: the roof underside, or the front piece's male top-dovetail
  pad if a very short piece puts it in that range.
- **Invariant:** `front_opening_z ≥ front_opening_required = can_dia +
  clearance + lane_padding + FRONT_OPENING_MARGIN` (`FRONT_OPENING_MARGIN =
  1.0 mm`; under `--scale` `can_dia` and `lane_padding` are × S, the clearance
  and the margin stay full-size). The padding is folded in so a dented can
  that needs the padded lane still lifts out over the lip.
  Checked in `__post_init__`, so it cannot regress.
- **Auto-grow:** when the lip leaves less than that (short single pieces, a
  tall `--lip-height`, `--scale` clamps), `shelf_height` grows by exactly the
  shortfall (`front_opening_extra`), never more. Every segment of a split
  shelf shares `shelf_height`, so they grow together and still stack. The
  growth is inside the height-vs-plate guard.
- **Summary:** `front opening 86.0 mm for a 79.9 mm can + clearance + padding
  (lip 15.6 mm, needs >= 80.9 mm to lift the can out)`, plus `, shelf raised N
  mm so the can lifts out over the lip` when it grew.

At the 3° default with the 1.5 mm lane padding and the 0.20 lip (the previous
0.15 lip's values in parentheses; `needs` does not depend on the lip):

| shelf | lip | front opening | needs | growth | shelf_height |
|---|---|---|---|---|---|
| 16in chunky | 15.6 (11.7) | 86.0 (89.9) | 80.9 | 0 | 108.0 |
| 16in chunky 1/4 | 3.9 (2.93) | 22.1 (23.07) | 21.27 | 0 | 28.8 |
| 22in soda | 13.2 (9.9) | 84.4 (87.7) | 68.9 | 0 | 104.0 |
| 200 mm soda single | 13.2 (9.9) | 68.9 (68.9) | 68.9 | 3.32 (0.02) | 88.5 (85.2) |
| 16in soda / soup_small | 13.2 (9.9) | 76.4 (79.7) | 68.9 | 0 | 96.0 |
| 16in soup_reg | 14.8 (11.1) | 82.8 (86.5) | 76.9 | 0 | 104.0 |
| 16in tall | 16.6 (12.45) | 90.0 (94.15) | 85.9 | 0 | 113.0 |

Only the 200 mm single piece grows at the default slope; an explicit
`--slope-deg 2` 16in chunky at 1/4 also grows, by 0.23 mm.

(The old 0.30 lip — 23.4 / 5.85 / 19.8 mm — left 69.6 / 18.72 / 66.5 / 54.0 mm
on the first four rows at 2°.)

An integration test (`tests/test_can_front_opening_integration.py`) lays the
real test can on its side as the lead can resting against the lip of the
un-rotated front piece, lifts it straight up by the lip height + 0.25 mm and
slides it out past `x < 0`; the exact swept volume and sampled poses never
touch the shelf (16in chunky full size and 1/4, 200 mm soda single). On the
old 0.30 lip the same sweep overlaps the shelf by 529 mm³ at 1/4 scale.

### Lane padding (`--lane-padding`)

**Why.** The user's 1/4-scale test prints held the test cans a little snug.
Real cans are not perfect cylinders: a dented, bulged or slightly crushed can
in a lane sized to the nominal can + fit clearance can bind against a side
wall or the roof and jam the whole column. `--lane-padding P` (mm **per side
at full size**, default `LANE_PADDING_DEFAULT = 1.5`) adds a design allowance
for that. It is **separate from the fit clearance** and stacks on top of it.

**Where it goes.**

- **Width (Y): both sides.** `lane_width = can_length + 2·(clearance +
  lane_padding)`. A dented can end has room on either wall.
- **Height (Z): once, above the can.** The can rests on the floor, so the
  padding is only needed overhead: `lane_bore = can_dia + 2·clearance +
  lane_padding`. It is folded into the front opening too: `front_opening_required
  = can_dia + clearance + lane_padding + FRONT_OPENING_MARGIN`.
- **Roll axis (X, can to can): none.** `pitch_x = can_dia + clearance` is
  unchanged. Rolling cans just touch each other; padding there would only cost
  capacity. Capacity is therefore unchanged by the padding (16in chunky holds 5
  with or without it).

Everything derived from `lane_width` / `lane_bore` follows: `outer_width` and
the cross-section / height-vs-plate guards, `outer_height` / `shelf_height`
(flat top, front-opening auto-grow), stack lip / recess and both dovetails
(placed from the shell), the top pad, the side-pattern field and keepouts, the
finger notch (its nominal lead-can centre is `lane_bore / 2` behind the lip and
over the floor) and the single-piece wedge lip, and the Gridfinity `base_bin`
(from `outer_width`).

**Scaled vs unscaled.** Under `--scale S` the padding scales **truly**:
`padding_at_scale = lane_padding · S`, with **no printable-minimum clamp**. The
user wants a miniature to show the same proportions as the real shelf, and 1.5
mm per side on a 1/4 model would look (and behave) like 6 mm at full size. The
fit clearance is different: it is printer tolerance, not design proportion, so
it stays full-size (see "Scaled prototypes"). At 1/4 scale the default is
`0.375 mm padding + 0.40 mm fit = 0.775 mm` per side.

**`--test-can` is not padded.** The test can stays the exact (scaled) can, so
in a padded lane it visibly has more play — that play is the padding.

**Validation.** `--lane-padding` must be `>= 0` and at most
`LANE_PADDING_MAX_FRACTION · can_dia` (`0.25`, e.g. 16.5 mm for soda), else
exit 2 with `--lane-padding must be >= 0 mm` / `--lane-padding P mm is too
large for a D mm can (max M mm = 0.25 x the diameter); lower --lane-padding`.
`--lane-padding 0` reproduces the pre-padding lane exactly.

**Summary.** `lane padding 1.5 mm/side + fit 0.40 -> lane width 129.80 mm, lane
bore 80.30 mm` (16in chunky); scaled: `lane padding 1.5 mm/side (0.375 at 1/4
scale) + fit 0.40 -> lane width 33.05 mm, lane bore 20.68 mm`.

| build | lane width | lane bore | padding at scale | shelf_height (was: 2°, no padding) |
|---|---|---|---|---|
| 16in chunky | 129.80 | 80.30 | 1.5 | 108.0 (99.39) |
| 16in chunky 1/4 | 33.05 | 20.68 | 0.375 | 28.8 (27.37) |
| 200 mm soda single | 118.80 | 68.30 | 1.5 | 88.5 with the 0.20 lip; 85.2 at 0.15 (83.7) |

`tests/test_can_lane_padding.py` pins the formulas, validation, scaling and
summary; `tests/test_can_lane_padding_integration.py` places the real test can
as the lead can in the assembled front piece and brackets the measured gap to
each side wall (`clearance + padding_at_scale`) and to the roof (`>= clearance
+ padding`) at full size and 1/4 scale.

### Back stop

A solid wall at the **high (back) end** so cans don't roll out the back while
you load from the front. It rises the full `shelf_height` (a complete end wall),
spanning the lane width, closing the back of the box. Only the back-most segment
of a split shelf carries the full back stop; interior seams are open so the lane
is continuous across the joint.

### Open patterned side walls

The two **long side walls** (single lane → the long walls are the sides, running
along X) are **not solid**: they carry a cutout pattern to save material and show
the cans, leaving solid material only where strength is needed (floor, the four
vertical corners, top and bottom rails along each side, the front lip, the back
stop).

- `--side-pattern hex|slots|solid`, **default `hex`** (honeycomb). `solid` =
  full side walls (no cutouts). `slots` = vertical slot cutouts.
- **Pattern parameters (parametric, sensible defaults; library constants, not
  CLI flags in v1):** `PATTERN_CELL = 12.0 mm` (the honeycomb cell flat-to-flat
  / the slot width) and `PATTERN_WALL = 2.0 mm` (the solid web between cells /
  slots). `PATTERN_WALL` is a **fixed 2.0 mm library constant** — it does **not**
  track `--wall`; passing `--wall 3` changes the shell wall but leaves the
  pattern web at 2.0 mm (recommended for v1, matching holder's "pattern/measured
  constants are not CLI flags"). A **solid border frame** of `PATTERN_WALL` is
  kept around each side wall's perimeter (top rail, bottom rail, and both
  vertical edges) so the cutouts never breach the structural frame — the pattern
  only removes material from the interior field of each side wall.
- `hex` tiles the interior field with hexagonal holes; `slots` tiles it with
  vertical rounded-rectangle slots; `solid` removes nothing. The pattern is a
  **cut** against the finished side wall, so `solid` is simply the no-cut case
  and produces the same wall minus the cutouts for the other two.
- **The hex orientation follows the print pose** (`hex_vertex_axis`): a FLAT
  side of every hex faces print-up in the piece's export pose.
  - on end (print-up = model ±X): vertices on Z, flats facing ±X.
  - floor down (`--print-orientation flat`, and the forced-flat Gridfinity
    front piece): vertices on X, flats facing ±Z.

  Either way the four slanted sides are 30° from vertical (self-supporting)
  and each hole's roof is **one horizontal bridge one side long,
  `PATTERN_CELL / √3`** (6.93 mm full size, 1.73 mm at 1/4). That is the only
  bridge the hex pattern prints.
- **True honeycomb lattice** (`hex_cell_centers`): every neighbour sits
  `cell + web` away across a shared flat. The stepping axis is the one the
  flats face (step `cell + web`), the other axis has pitch
  `(cell + web)·√3/2`, and alternate rows/columns are shifted half a step. Every
  rib between two cells is therefore a parallel strip exactly `PATTERN_WALL`
  thick (the measured `hex_min_gap` equals the web). A cell is kept only when
  its whole hexagon is inside the bordered field (every vertex between the X
  borders, under the top border and above the sloped floor border), and cells
  within a border of a keepout (finger notch, wedge lip, top pads) are dropped
  whole, never clipped. So no rib, border or keepout strip is thinner than
  `min(PATTERN_WALL, border)` ≥ `MIN_PRINT_WALL` at any height.
- **Why (user report, Bambu Studio).** Full-size prints showed "floating
  regions" / "not enough filament" in the hex area of the side walls. The old
  code cut vertex-on-X hexes on a lattice spaced for vertex-on-Z cells, so
  diagonal neighbours nearly touched (a 0.008 mm rib), and standing on end each
  hex pointed a vertex up: two roof edges 30° from horizontal with knife-edge
  web tips starting in mid-air. Sliced at 0.2 mm the old STLs had 258 / 260
  (16in chunky seg2of2 / seg1of2) and 174 (200 mm soda) floating regions,
  0.1-0.2 mm wide, one per hex row; the 1/4-scale pieces had none because their
  web had been solved up to 1.41 mm. The fix keeps the cell count (82 / 80 cells
  on the 16in chunky pieces on end) and only changes the cell orientation and
  spacing.

### Stackable top

The top edge registers a unit stacked above so dispensers tower. A shallow
**registration lip around the top perimeter** mates a matching **recess around
the bottom perimeter** of the unit above (footprint-scale lugs, independent of
the optional Gridfinity base). The top rail that the lip sits on is the
`top_rail` term in `outer_height`.
- The lip is `stack_lip = min(3, wall)` tall (2 mm by default). The bottom
  recess is `stack_recess = stack_lip + clearance` deep, so the lip below sits
  fully inside it and the shelf above rests on its whole bottom face, not on
  the lip. The recess spans the lane underside, so the floor slab is raised by
  the same depth (`floor_slab = wall + stack_recess`, folded into
  `outer_height` / `shelf_height` and the height guard). That keeps at least
  one `wall` of floor over the recess everywhere, including the front of
  segment 0 under the lead cans. A Gridfinity-footed front segment keeps a
  solid bottom for the foot (no recess there).

- Controlled by `--stack` / `--no-stack` reusing the shipped `BoolStyle` pattern
  (`NEGATIVE_OFF`, on by default — see the OPTIONS table). `--no-stack` leaves a
  flat top and bottom.
- Keyed off the pinned `bottom_z = 0.0` datum and the shared flat top face at
  `shelf_height` — the **same Z on every segment** — so the stack interface is
  identical across a split shelf and whether or not the Gridfinity base is on.

## Capacity + segmentation math (the single source of truth)

**All** of this math lives in the config (`CanDispenserConfig` + `PlateConfig` +
`CanJointConfig` + the free `parse_length_mm`), CadQuery-free and unit-testable —
the same shape as `BinConfig` / `HolderConfig`. The geometry layer only reads
these derived values.

The headline change from the shipped build: cans lie on their sides in a
**horizontal row along X**, so **each can occupies ~one can diameter along the
roll axis (X)** and its **length across the lane (Y)**. The old build assumed a
vertical column stacked by bore along Z; the capacity formula is redone
accordingly.

### Lane / shell geometry (derived) — every term defined

| property | formula | meaning |
|---|---|---|
| `clearance` | `FIT_PRESETS[fit]` | per-side lane/joint clearance, mm (snug 0.25 / normal 0.40 / loose 0.60) |
| `lane_padding` | `--lane-padding` (default 1.5; × S under `--scale`, no clamp) | per-side dented-can allowance, mm (see "Lane padding") |
| `lane_bore` | `can_dia + 2·clearance + lane_padding` | the channel height the can rolls in (its resting envelope + the padding once, above the can), measured **vertically** (Z) |
| `lane_width` | `can_length + 2·(clearance + lane_padding)` | **lane width = can length + clearance + padding on both sides** (Y, one can lying across the lane) |
| `outer_width` | `lane_width + 2·wall` | shell **Y** (bounded by `plate.usable_y`) |
| `top_rail` | `wall` | solid top rail / stack-lip land, Z (a named term, not "rail allowance") |
| `slope_rise_x` | `seg_length · tan(radians(slope_deg))` | **per-segment** Z gained front→back over one segment (folds the ramp into the shell height) |
| `outer_height` | `wall + lane_bore + top_rail + slope_rise_x` | shell **Z** = floor slab (`wall`) + vertical can envelope (`lane_bore`) + top rail (`wall`) + per-segment slope rise (`slope_rise_x`). The stack lip sits **on** the top rail and does not add height. |
| `pitch_x` | `can_dia + clearance` | **roll-axis pitch = can diameter + clearance** (X, center-to-center of adjacent cans rolling single file; no lane padding) |
| `front_lip_z` | `clamp(can_dia·0.20, 6.0, can_dia·0.5)` (or `--lip-height`) | front retaining lip height (Z), capped at the can radius |
| `front_opening_z` | lip top → lowest solid over the front can path | ≥ `can_dia + clearance + lane_padding + 1.0`; `shelf_height` auto-grows by the shortfall (`front_opening_extra`) |
| `front_lip_base_x` | `wall` | the lip's **roll-axis footprint** (X): the lip is the solid un-cut front wall, so the roll run it consumes is one wall thickness |

`outer_height` has **exactly one** formula (`wall + lane_bore + top_rail +
slope_rise_x`), with every term defined above — there is no competing version.
The `slope_rise_x` term is the Finding 1 fix: without it the shell was too short
at the back (the rising floor would pinch the `lane_bore` channel closed, or the
can would protrude the top). Because `slope_rise_x` depends on `seg_length`,
`outer_height` is a property that reads `seg_length` (the even-split segment
length); it is identical for every segment of a given shelf (even split → one
`seg_length`).

`pitch_x` is the quantity that converts a shelf **length** to a can **capacity**
and back: `N` cans lying single file occupy `N · pitch_x` of usable roll run.
`lane_width` sets the one-can-wide lane across Y. These two formulas are the
reworked capacity math and each gets a dedicated unit test.

**Finding 1 worked check (single-segment soda, 3° default, 1.5 mm padding):**
the 200 mm single-piece soda shelf has `seg_length = 200`, so `slope_rise_x =
200·tan(3°) ≈ 10.48 mm`; `outer_height = floor_slab + lane_bore + top_rail +
slope_rise_x = 4.4 + 68.3 + 2.0 + 10.48 ≈ 85.18 mm` (stack on: `floor_slab =
2.0 + 2.4`; `lane_bore = 66 + 0.8 + 1.5`), well under `usable_min = 236`. For
the 16in front segment (`seg_length = 203.2`): `slope_rise_x ≈ 10.65 mm`,
`outer_height ≈ 85.3 mm`, and the shared `shelf_height ≈ 96.0 mm` — still
"fits easily" (at 5° with `--lane-padding 0` the same figures are 17.77 / 91.0
/ 108.8 mm). The integration `extents`
assertion (below) checks the Z extent against the slope-inclusive
`shelf_height`, **not** against `wall + lane_bore + top_rail` alone.

### Reserve model — every term defined

The usable roll run is the floor length between the **front lip** and the **back
stop**, counted **once per column** (the lip and stop exist only at the two ends
of the whole shelf, not on every segment). Interior segment seams give up only a
thin joint allowance.

```
front_lip_base_x = wall                         # lip roll-axis footprint (X),
                                                 # defined in the derived table
column_reserve_x = front_lip_base_x + wall       # roll run lost to the front lip
                                                 # base (X) + the back-stop wall,
                                                 # counted ONCE across the shelf
                                                 # = wall + wall = 2·wall
joint_reserve_x  = joint.length_x
                                                 # per interior seam end; the
                                                 # molded dovetail cap boss
```

`column_reserve_x` is a **defined X-axis quantity** (`2·wall` with the default
`front_lip_base_x = wall`) — it no longer references any Z height. It is the
roll run the lip base and back-stop wall remove from the usable floor, subtracted
once across the whole shelf. `joint_reserve_x` is the small boss the dovetail
occupies at an interior seam.
A **single-segment shelf has no interior seam**, so its `joint_reserve_x` is zero
and it loses only the column reserve.

### Capacity / length coupling

Exactly one of `total_length_mm` / `count` is the driver; the other is derived.

```
capacity = floor( (total_length - column_reserve_x) / pitch_x )   # floored at 0
total_length (count driver) = column_reserve_x + count · pitch_x
```

`capacity` is the headline figure — how many cans the whole shelf holds in its
single horizontal row along X. The column reserve is subtracted exactly once.

### Segmentation along X

```
usable_seg_len = plate.usable_x            # segmentation runs along bed X
segment_count  = max(1, ceil(total_length / usable_seg_len - 1e-9))
seg_length     = total_length / segment_count    # even split, each ≤ usable_seg_len
```

`usable_seg_len = plate.usable_x` (**segmentation runs along bed X**). The
cross-section bounds use the other two axes: `outer_width` bounds against
`plate.usable_y`, and `outer_height` bounds against `plate.usable_min`
(orientation-independent / conservative). On the default square `256×256` plate
`usable_x == usable_y == usable_min == 236`, so every worked example is identical
either way; the three distinct datums only diverge on a non-square `--plate`
(e.g. `256x180`), which is why a non-square-plate test is added below to exercise
the chosen datum.

Segmentation is **primarily along X (length)**. A shelf whose `total_length ≤
usable_seg_len` yields `segment_count == 1` — **one piece, no joint**. A longer
shelf splits end-to-end into `segment_count` equal X-segments joined by
dovetails. The even split gives every segment the same footprint and height; the
floor elevation differs per segment (continuous ramp — see Finding 2), so the
segments are **identical footprint, slope-offset floor**, not interchangeable.

`cans_in_segment(index)` distributes `capacity` across `segment_count` segments
as an exact integer partition (`base, extra = divmod(capacity, segment_count)`;
segment `index` holds `base + (1 if index < extra else 0)`), so
`sum(cans_in_segment(i)) == capacity` exactly. This is a **nominal** even split
of the column capacity (labelled as such in the summary), not a per-segment
physical guarantee.

### Worked targets (asserted in unit tests; non-integer lengths with `pytest.approx`)

For `soda` (`dia 66.0`, `len 115.0`), `normal` fit (`clearance 0.40`), `wall 2.0`,
plate `256×256` margin `10`: `pitch_x = 66.0 + 0.40 = 66.4`;
`column_reserve_x = 2·wall = 4.0`; `front_lip_z = clamp(66·0.20, 6.0, 66·0.5) =
clamp(13.2, 6.0, 33.0) = 13.2`.

- `--total-length 16in` → `406.4 mm` → `usable_seg_len = usable_x = 236`,
  `segment_count = ceil(406.4/236) = 2`, `seg_length = 203.2 mm` each (≤ 236 ✓).
  `capacity = floor((406.4 − 4.0)/66.4) = floor(402.4/66.4) = floor(6.06…) = 6`;
  nominal split `~3` per segment. `shelf_height ≈ 96.0 mm` at the 3° default
  with 1.5 mm lane padding (≈ 87.4 mm at 2°, no padding; ≤ 236 ✓).
- `--total-length 22in` → `558.8 mm` → `segment_count = ceil(558.8/236) = 3`,
  `seg_length == pytest.approx(186.266…) mm` each (≤ 236 ✓);
  `capacity = floor((558.8 − 4.0)/66.4) = floor(554.8/66.4) = floor(8.35…) = 8`.
  `558.8/3` is non-terminating, so the length is always asserted with
  `pytest.approx`, never `==`; prose rounds it consistently as `~186.27 mm`.
- A shelf that fits one plate (e.g. `--total-length 200` ≤ `236`) →
  `segment_count == 1`, **no dovetail joint** on the single piece;
  `capacity = floor((200 − 4.0)/66.4) = floor(2.95…) = 2`.

### Validation (`__post_init__`, exact rejects — design strings authoritative)

The `__post_init__` is **rewritten** to the X-frame. The strings below are
**authoritative**; where they differ from the shipped Z-frame text (noted
inline) the shipped text is being replaced.

- `can_dia`, `can_length`, `wall` positive; `slope_deg` positive and
  `0 < slope_deg < 30` (the open lower bound forbids a flat floor — see the Out
  of scope note).
- `fit in FIT_PRESETS`; `side_pattern in {hex, slots, solid}`.
- **Exactly one driver:** `(total_length_mm is None) == (count is None)` →
  `"exactly one of total_length_mm / count must be set"`. `total_length_mm > 0`
  (else `"total length must be positive"`); `count >= 1` (else
  `"count must be at least 1"`).
- **Cross-section fits the plate (exact parity — Finding 5).** The shipped
  Z-frame predicate is, verbatim:

  ```
  self.outer_width > self.plate.usable_x + 1e-9
      or self.outer_depth > self.plate.usable_y + 1e-9
  ```

  The reworked X-frame predicate keeps the **same `+ 1e-9` tolerance on both
  comparisons** and makes **three** datum moves (not two):
  1. the `outer_width` bound moves `usable_x → usable_y` (width is now the Y
     lane-width axis);
  2. the second term changes `outer_depth > usable_y → outer_height >
     usable_min` (the old shell-Y term becomes the shell-Z height term,
     slope-inclusive per Finding 1);
  3. **separately**, `usable_seg_len` moves `usable_min → usable_x` (segmentation
     now runs along bed X; the shipped `usable_seg_len` was `plate.usable_min`,
     **not** `usable_x` — correcting the earlier resolution note that implied the
     shipped datum was already `usable_x`).

  Reworked predicate, verbatim:

  ```
  self.outer_width > self.plate.usable_y + 1e-9
      or self.outer_height > self.plate.usable_min + 1e-9
  ```

  → `"dispenser cross-section does not fit the plate; reduce the can size or enlarge the plate"`.
- **Plate holds at least one can along X:**
  `cans_per_plate = floor((usable_seg_len − column_reserve_x)/pitch_x) < 1` →
  `"plate too small for even one can of this size; increase the plate or reduce the can"`.
- **Segment holds a can after its joint reserve:**
  `seg_length <= joint_reserve_x + pitch_x` →
  `"segment too short to hold a can after the joint reserve; shorten the shelf or coarsen the plate"`.
- **Resolved shelf holds a can after the end reserve** (string **reworded** from
  the shipped `"… after the end-cap reserve …"` to match the horizontal model):
  `capacity < 1` →
  `"total length too short to hold even one can after the end reserve; lengthen the shelf or reduce the can"`
  (only reachable on the length driver; `--count 1` resolves to `capacity 1`).
- **Dovetail tab tall enough for the detent** (split shelves only):
  `segment_count > 1 and joint_tab_height < joint.detent_dia` →
  `"slope too shallow for the dovetail joint; raise --slope-deg"`.
  Single-piece shelves are unaffected.

The dovetail-depth-vs-cap guard lives on `CanJointConfig` (below); the dispenser
does not re-check it.

### `CanJointConfig` (reuses the dovetail vocabulary)

The segment-to-segment joint reuses the **existing `ConnectorConfig` dovetail
vocabulary** (`width`/`depth`/`flare`/`clearance`, with the derived
`inner_width`) rather than inventing a new one. It adds a dedicated molded
**end-cap boss** thickness `cap` (the roll-axis joint reserve) and a snap
detent. In the built geometry the joint lives in the **solid floor slab** at
each seam (see `SegmentJointFeature`), never the thin lane or side wall:

- `connector`: `ConnectorConfig(enabled=True, width=14.0, depth=5.0, flare=2.0,
  clearance=…)` — `build_config` overrides `clearance` from the resolved `--fit`.
- `cap` (default `6.0 mm`): the solid boss the dovetail is cut into, at a mating
  face along X. Guard: `connector.depth >= cap` →
  `"joint dovetail depth must be less than the joint cap thickness"`. With the
  defaults (`depth=5.0`, `cap=6.0`) this passes, so the headline soda builds
  stand.
- `detent_dia` / `detent_depth` (default `4.0` / `1.0 mm`): the snap bump/dimple.
- `length_x` property = `cap` (renamed from the shipped `length_z`; the roll-axis
  length one seam end consumes), the value `joint_reserve_x` reads.

### `PlateConfig` (bed geometry)

Reused verbatim from the shipped module: `width`/`depth`/`margin` (defaults
`256`/`256`/`10`), with derived `usable_x = width − 2·margin`,
`usable_y = depth − 2·margin`, `usable_min = min(usable_x, usable_y)`, and the
guards (positive dims, non-negative margin, `usable_min > 0`). `--plate` is a
`WxD` string; `--plate-margin` is the per-side keep-out.

### Inch-aware length parsing (`parse_length_mm`, free module helper)

Reused verbatim from the shipped module: `--total-length` accepts a bare number
(mm) or an inch value (`16in` / `16"`), one grammar
`^[+-]?\d+(\.\d+)?\s*(in|")?$` case-insensitively, `bool` rejected first, both
numeric and string branches funnel through one `> 0` positivity gate, and any
other text or non-positive value raises `ValueError`
(`"--total-length: cannot parse '<raw>' as a length (use mm like 406.4 or inches like 16in / 16\")"`).
`16in`/`16"` → `406.4`; `22in` → `558.8`.

## Pinned Z datum + Gridfinity base reconciled with the sloped floor

**One pinned datum.** Every segment's **flat underside sits on `z = 0`**; the
slope lives entirely in the floor slab's top surface, which rises toward the
back (the slab thickens up the shelf). `bottom_z = 0.0` is a derived property
(not a bare literal) so every bottom-attached feature reads one source of truth.

> **As built (supersedes the pad text below):** because the underside is flat,
> `GridfinityBaseFeature` needs **no wedge pad** — it buries the mirrored foot
> `base_overlap` into the flat bottom directly (steps 2–4 below, step 1
> dropped). The pad description that follows is the original design rationale
> for a sloped underside and is kept for history.
>
> The footed front piece rounds only its **top** two X-running shell corners:
> the foot covers the bottom corners, and a bottom fillet there met the foot's
> corner cones near-tangentially, leaving an invalid, non-watertight solid at
> some widths (found on the padded 16in soda lane, `outer_width = 122.8`).

**`--gridfinity-base` reconciled with the slope (specified exactly, matching the
shipped bridge mechanism).** The Gridfinity foot needs a **flat datum** to mate a
baseplate, but the floor underside slopes. The resolution: when
`--gridfinity-base` is on, the generator adds a **flat pad** under the dispenser
— a thin solid slab whose **top face follows the sloped floor underside** and
whose **bottom face is flat on `z = 0`** (the pad fills the wedge created by the
slope). The Gridfinity foot lattice then attaches **under** this flat pad, in
`z < 0`.

Because `BinFootFeature` lofts its feet in **positive Z** and unions them into
the bin body, it emits nothing at negative Z on its own. The reconciling bridge
`GridfinityBaseFeature.apply` performs (this is exactly the shipped mechanism,
verified in `geometry.py:1456-1476`):

1. Build the flat pad occupying `z = 0` (flat bottom) up to the sloped floor
   underside.
2. Call `BinFootFeature().apply(cq.Workplane("XY"), config.base_bin)` to get the
   foot lattice lofted over `z = 0 .. config.base_bin.profile.total_height`
   (positive Z, `≈ 4.65 mm` for the stock `GridfinityProfile`; **not**
   `base_height`), origin-centered by `_bin_cell_centers`. (There is **no**
   `BinFootFeature.build` method — the only API is `apply(model, config)`; the
   earlier design's `BinFootFeature.build(base_bin, …)` call and the
   `z = 0 .. base_height` loft range were both wrong, Finding 3.)
3. **Mirror the foot about the XY plane (`z → −z`)** so it points downward, then
   `translate((0.0, 0.0, config.bottom_z + config.base_bin.base_overlap))` so its
   top is buried `base_overlap` into the pad bottom at `z = 0` and its body
   protrudes into `z < 0`. This is the shipped
   `foot.mirror(mirrorPlane="XY").translate((0, 0, bottom_z + base_overlap))`
   call, unchanged.
4. Union the mirrored foot into the pad.

- **Datum statement:** the Gridfinity foot datum is the **flat pad bottom at
  `z = 0`**, which is the lowest point of the whole part. The foot never attaches
  to the sloped surface directly — the flat pad is the reconciling layer between
  the slope and the flat Gridfinity foot, and the mirror-Z step is what turns
  `BinFootFeature`'s positive-Z plug into a downward-protruding foot.
- **`base_bin` reworked body (Finding 4 — pinned here as part of the config
  source of truth).** `base_bin` is a `@property` on the frozen
  `CanDispenserConfig`. The shipped body is written in terms of the removed
  `outer_depth`; it is **reworked** to the X-frame footprint:

  ```
  grid_x       = max(1, ceil(outer_width / 42.0))   # Y footprint (lane width) → cells
  grid_y       = max(1, ceil(seg_length / 42.0))     # X footprint (first segment) → cells
  height_units = 1
  pitch        = 42.0
  ```

  This replaces the shipped `grid_y = ceil(outer_depth / 42)`. **Foot-lattice
  axis mapping after the mirror:** the foot lattice's own X (`grid_x` cells) lies
  along the shell's **Y** (`outer_width`, lane width) and the lattice's Y
  (`grid_y` cells) lies along the shell's **X** (`seg_length`, roll axis) — the
  pad/foot footprint therefore matches the shell footprint `seg_length (X) ×
  outer_width (Y)`. `base_bin` sets **only** these four fields and **relies on the
  stock `BinConfig` defaults** for `GridfinityProfile`, `foot_clearance = 0.25`,
  `corner_radius = 3.75`, and `base_overlap = 1.0` (verified against
  `config.py` — those three defaults are correct for the foot, so `base_bin` does
  not set them). The foot is origin-centered by `_bin_cell_centers`, concentric
  under the origin-centered shell — no XY re-centering.
- **Default off** → **plain sloped floor, no pad, no foot**: the flat bottom is
  the sloped floor underside resting on the bed (the slicer's brim/supports or
  the slight wedge handle the tilt; the can weight holds it in place per the
  user's note). `--gridfinity-base` only adds the flat pad + mirrored foot below
  `z = 0`, leaving every other feature's Z math untouched.

## Geometry — `src/bingrid/geometry.py`

New feature-pipeline classes typed against `CanDispenserConfig`, following the
Open/Closed pattern (adding a feature = adding a class, not editing the builder).
The existing `GridfinityBin` / `GridfinityPlate` builders and their features are
untouched; the dispenser gets its own small builder + `DispenserFeature` base.
The shipped `DispenserFeature` subclasses (the vertical-tube feed/top-load/Z-axis
joint features) and the shipped `SegmentSpec` fields are **replaced** by the
X-frame classes below.

A `SegmentSpec` value (built by the generator, not the config) carries the
per-segment facts: `index`, `count`, `length` (= `seg_length`), `is_front`
(carries the front lip + dispense face, the `x = 0` end of the whole shelf),
`is_back` (carries the back stop), `male_pos` / `female_neg` (the X-face dovetail
joints — `male_pos` on the `+X`/back face, `female_neg` on the `−X`/front face),
and `floor_base_z` (= `index · seg_length · tan(radians(slope_deg))`, the
continuous-ramp floor offset from Finding 2). This renames the shipped
`is_first`/`is_last`/`male_top`/`female_bottom` and adds `floor_base_z`;
`make_segments` is rewritten to populate the new fields.

Feature classes and responsibilities (all in use-orientation):

1. **`LaneShellFeature`** — the outer box
   (`seg_length × outer_width × shelf_height`) with the rolling channel
   (`lane_bore`) running along X, open on the seam faces so cans pass between
   segments. **First feature** (seeds the solid from an empty workplane, like
   `BinBodyFeature`). Rounds the four outer X-running corners for printability.
2. **`SlopedFloorFeature`** — cuts/forms the **solid sloped floor** tilting down
   toward the front (`x = 0`), the no-pattern rolling surface. The floor top
   surface starts at `segment.floor_base_z` at the segment's local front
   (`x = 0`) and rises to `segment.floor_base_z + slope_rise_x` at its local
   back (`x = seg_length`), where `slope_rise_x = seg_length · tan(radians(
   slope_deg))` is the per-segment local rise. The `floor_base_z` offset makes
   the assembled floor one continuous ramp (no sawtooth at seams — Finding 2).
3. **`FrontLipFeature`** — on `is_front` only: the front retaining lip rising
   `front_lip_z` from the floor front edge across the lane width. The portion of
   the front face above the lip is open (the grab/dispense opening). On
   non-front segments the seam face is open lane.
4. **`BackStopFeature`** — on `is_back` only: the full-height solid back wall.
   On non-back segments the seam face is open lane.
5. **`SidePatternFeature`** — cuts the `hex` / `slots` pattern into the two long
   side walls, keeping the `PATTERN_WALL` border frame and the corner/rail solids
   intact. Each hex tool is the exact `config._hexagon` vertex list, turned per
   piece by `hex_vertex_axis` (a flat side faces print-up). **Self-skips
   entirely when `side_pattern == "solid"`** (no cut).
6. **`SegmentJointFeature`** — the integrated **drop-in dovetail + snap-detent**
   joint, built **inside the solid floor slab** at each X seam (below the rolling
   surface, out of the cans' path). At seam *k* the slab is
   `floor_slab + (k + 1) · slope_rise_x` thick on both mating faces. On `male_pos` (the `+X`/back face) it unions a vertical dovetail
   **tab** projecting `connector.depth` past `x = seg_length`, standing on
   `bottom_z` and `tab_height = seam_floor − wall − clearance` tall, with a
   detent bump on its tip. On `female_neg` (the `−X`/front face) it cuts the
   matching **socket** into the slab at `x ∈ [0, depth]`, open through the
   bottom face, with a detent dimple at its inner end. **Since can-grip** the
   socket is a THROUGH-slot (open into the lane) and the male tab is FLUSH
   (`seam_floor − clearance` tall) so the back piece can drop past the top
   dovetail tab; the detent keeps its original datum (see "Top dovetail"). Assembly: lower the back segment straight down onto the front
   segment's tab — the flare locks the seam along X and the detent clicks home.
   Reuses the shared `dovetail_profile(connector, male)` helper and the
   `ConnectorConfig` vocabulary, mapping `(u, v)` onto `(Y, X)` with `v` pointing
   away from each mating face into its own part — the helper already applies the
   sign/shrink (do not re-apply it). The male tab is undersized by
   `connector.clearance` per side for a slide fit. The tab is shortest at the
   first seam: `joint_tab_height = floor_slab + slope_rise_x − wall −
   clearance` (≈ 12.6 mm 16in / 11.8 mm 22in soda at the 3° default; 9.1 / 8.5
   mm at 2°). A split dovetail shelf
   whose `joint_tab_height < detent_dia` is rejected with `"slope too shallow
   for the dovetail joint; raise --slope-deg"`, so the
   joint and its detent are never silently dropped. Every segment exports as **one** connected
   solid (no floating rail). On a **single segment** both `male_pos` and
   `female_neg` are false so it self-skips — the single piece has **no dovetail
   at all** (the key fix).
7. **`StackInterfaceFeature`** — the stackable top: a registration lip around the
   top perimeter (at `bottom_z + shelf_height`, the same Z on every segment)
   and a matching `stack_recess`-deep recess in the bottom, keyed off
   `bottom_z`, under a floor slab raised by the same depth. On a dovetail
   `female_neg` segment the lip and recess start at
   `max(INSET, connector.depth + detent_depth + clearance)` instead of `INSET`,
   clear of the front neighbour's male tab (which crosses the seam from
   z = 0), so a stacked split shelf seats at every seam instead of riding on
   the tab footprints. **Since can-grip** both X ends of the lip and of the
   recess are 45° chamfers (parallel, one clearance apart at every height) so
   neither is a ledge when the piece prints on end.
   **Self-skips when `stack` is off.**
8. **`GridfinityBaseFeature`** — optional; on `is_front`/first segment only. The
   segment underside is already flat on `z = 0` (the ramp lives in the floor
   slab), so **no wedge pad is needed**: it runs
   `BinFootFeature().apply(cq.Workplane("XY"), config.base_bin)`, **mirrors the
   foot about XY (`z → −z`)** and translates it by
   `(seg_length / 2, 0, bottom_z + base_bin.base_overlap)` so it is buried
   `base_overlap` into the flat bottom and protrudes into `z < 0`. The shell
   keeps its `z = 0` datum, so the footed front segment's floor and joint tab
   line up with the footless segments behind it. **Self-skips when off** (the
   default).

Builder:

```python
class CanDispenser:
    def __init__(self, config, features=None): ...
    def build_segment(self, segment: SegmentSpec) -> cq.Workplane: ...
```

Default pipeline order: `LaneShellFeature`, `SlopedFloorFeature`,
`FrontLipFeature`, `BackStopFeature`, `SidePatternFeature`, `SegmentJointFeature`,
`StackInterfaceFeature`, `GridfinityBaseFeature` — shell/floor first, additive
joints/base last (the same "additive features run last" discipline the
lip/connector features already follow).

### Edge cases (geometry)

- **Single segment** (`segment_count == 1`): `is_front` and `is_back` both true;
  `floor_base_z == 0` (first and only segment); it carries the front lip and the
  back stop and **no dovetail** (joint feature self-skips). Stack + optional
  Gridfinity base still apply.
- **Two segments:** front segment is `is_front` (front lip + open back seam,
  `male_pos` true, `floor_base_z == 0`), back segment is `is_back` (open front
  seam + back stop, `female_neg` true, `floor_base_z == slope_rise_x`); one
  dovetail between them, floors forming one continuous ramp across the seam.
- **`--side-pattern solid`:** `SidePatternFeature` self-skips; full side walls.

## `can` generator — `src/bingrid/cli/generators/can.py`

A full `GeneratorSpec`. The `--type` preset front-end follows the **battery
shape**: `--type` is a CHOICE (preset names **plus `custom`**) that factory-loads
the preset's `diameter`/`length` onto the namespace; `build_config` then proceeds
as if raw `--can-dia`/`--can-length` were given. A `custom` member gates the two
raw-dims flags, so precheck/build_config never inspect raw argv.

### Ordered `OPTIONS` (full list — dest, flag, type, default, choices/bool_style, gating)

| # | dest | flag | type | default | choices / bool_style | prompt_when | help |
|---|---|---|---|---|---|---|---|
| 1 | `type` | `--type` | CHOICE | `soda` | `(*cans.preset_names(), "custom")` | — | known can type (help = `cans.type_help()`), or `custom` for raw dims |
| 2 | `can_dia` | `--can-dia` | FLOAT | `None` (`required=True`) | — | `(("type","custom"),)` | custom can diameter, mm (only with `--type custom`) |
| 3 | `can_length` | `--can-length` | FLOAT | `None` (`required=True`) | — | `(("type","custom"),)` | custom can length, mm (only with `--type custom`) |
| 4 | `total_length` | `--total-length` | STR | `None` | — | — | total shelf length; mm (`406.4`) or inch (`16in` / `16"`). Exactly one of this / `--count` |
| 5 | `count` | `--count` | INT | `None` | — | — | capacity target in cans instead of `--total-length` |
| 6 | `plate` | `--plate` | STR | `256x256` | — | — | printer bed `WxD` in mm (default Bambu Lab P1S) |
| 7 | `plate_margin` | `--plate-margin` | FLOAT | `10.0` | — | — | keep-out margin per side, mm |
| 8 | `wall` | `--wall` | FLOAT | `2.0` | — | — | shell/floor wall thickness, mm |
| 9 | `slope_deg` | `--slope-deg` | FLOAT | `3.0` | — | — | floor slope toward the front, degrees (cans roll forward); `0 < slope_deg < 30` (default: 3.0) |
| 10 | `fit` | `--fit` | CHOICE | `normal` | `("snug","normal","loose")` | — | clearance preset: snug 0.25 / normal 0.40 / loose 0.60 mm (lane + joint) |
| 10a | `lane_padding` | `--lane-padding` | FLOAT | `1.5` (`LANE_PADDING_DEFAULT`) | — | — | extra lane room for dented/bulged cans, mm per side at full size (both sides of the width, once above the can; scales truly with `--scale`, unlike the fit clearance); `>= 0` and `<= 0.25 × can_dia` (see "Lane padding (`--lane-padding`)") |
| 11 | `side_pattern` | `--side-pattern` | CHOICE | `hex` | `("hex","slots","solid")` | — | side-wall cutout pattern: honeycomb `hex` (default), vertical `slots`, or `solid` full walls |
| 11a | `lip_height` | `--lip-height` | FLOAT | `None` (auto) | — | — | front lip height, mm at full size (× S under `--scale`, `MIN_FRONT_LIP` clamp kept); > 0 and below the can radius; the shelf auto-grows if the can could not lift out over it (default: `clamp(0.20·can_dia, 6, 0.5·can_dia)`; see "Front opening") |
| 11b | `scale` | `--scale` | STR | `"1"` | — | — | working-miniature scale, `0 < S <= 1` (`0.25` or `1/4`); layout stays full-size (see "Scaled prototypes (`--scale`)") |
| 12 | `stack` | `--no-stack` | BOOL | `True` | `NEGATIVE_OFF` (no `negative_flag`) | — | disable the vertical stacking interface |
| 12a | `finger_cutout` | `--no-finger-cutout` | BOOL | `True` | `NEGATIVE_OFF` (no `negative_flag`) | — | disable the open-front finger notches in both side walls at the lead can |
| 12b | `finger_depth` | `--finger-depth` | FLOAT | `None` (auto) | — | `(("finger_cutout",True),)` | finger notch depth: apex tip distance from the front edge, mm at full size (scales with `--scale`; default: at the lead can's centre) |
| 13 | `gridfinity_base` | `--gridfinity-base` | BOOL | `False` | `POSITIVE_ON` | — | add a Gridfinity foot base under a flat pad (default: plain sloped floor) |
| 13a | `print_orientation` | `--print-orientation` | CHOICE | `on-end` | `("on-end","flat")` | — | export pose: `on-end` (front/interior pieces on their front end, back/single piece on its back wall) or `flat` (floor down) |
| 13b | `test_can` | `--test-can` | BOOL | `False` | `POSITIVE_ON` | — | also export a solid test can (exactly the can at `--scale`, prints upright) for prototype testing (see "Test can (`--test-can`)") |
| 14 | `output_dir` | `--output-dir` | PATH | `Path(".output")` | — | — | directory for STL/STEP output |
| 15 | `name` | `--name` | STR | `None` | — | — | base file name (default: derived from config) |

> **Rows 4 and 5 (`--total-length` / `--count`) are a mutually-exclusive
> required pair** — exactly one must be given. Both carry `default=None` and are
> optional to argparse; the "exactly one" rule is enforced by **`precheck`** (and
> re-checked in `CanDispenserConfig.__post_init__`), not by argparse. A
> first-time reader scanning the table should treat rows 4/5 as "pick one."

Schema notes (consistent with `schema.py` and the battery/holder/grid
references):

- `--type` is a **CHOICE with a non-None default** (`soda`), choices = the six
  preset names **plus `custom`**. `bingrid can` with no args shows a numbered
  type menu via the prompter (like `battery`); `custom` is the menu entry that
  opens the raw-dims path.
- `--can-dia` / `--can-length` gate on `--type custom` via
  `prompt_when=(("type","custom"),)`, `required=True`, `default=None` — the exact
  pattern `holder` uses to gate `--item-w`/`--item-d`. Interactive `custom`
  re-prompts on empty; a preset never shows those prompts. The gate references
  the **earlier** `type` option (schema requires `prompt_when` to name an
  earlier option).
- `--total-length` is **STR** (not FLOAT) so `16in`/`16"` reach `build_config`
  intact for `parse_length_mm`.
- `--slope-deg` and `--side-pattern` are the **new geometry controls**;
  `--side-pattern`'s pattern cell/wall parameters (`PATTERN_CELL`,
  `PATTERN_WALL`) are **library constants**, not CLI flags, in v1 (like holder's
  measured lip constants).
- `--no-stack` is `BoolStyle.NEGATIVE_OFF` with **no** `negative_flag`, mirroring
  `grid.py`'s `--no-magnets`: the builder emits the flag as
  `action="store_false", default=True`; the argparse `help` is the disable action,
  while `prompt_label` ("Vertical stacking interface") / `prompt_help` ("seat one
  dispenser on another (on by default)") carry the positive sense.
- `--gridfinity-base` is `BoolStyle.POSITIVE_ON` (off by default).
- The only `prompt_when` gates are the two on `--can-dia`/`--can-length`.

### `build_config(args) -> CanDispenserConfig`

1. **Resolve can dims off `args.type`** (always populated; default `soda`):
   `custom` → raw `--can-dia`/`--can-length`; any preset → factory-load
   `cans.PRESETS[args.type]` onto the namespace (`args.can_dia`,
   `args.can_length`). No raw-argv inspection.
2. **Resolve the driver** (exactly one of `--total-length`/`--count`):
   `total_length` present → `total_length_mm = parse_length_mm(args.total_length)`
   (a `ValueError` → dispatcher exit 2), `count=None`; else `count = args.count`.
3. **Resolve the plate:** split `args.plate` → `PlateConfig(width, depth,
   margin=args.plate_margin)`.
4. **Resolve the joint:** `CanJointConfig(connector=…)`
   with `connector.clearance = FIT_PRESETS[args.fit]`.
5. Construct and return the frozen `CanDispenserConfig(…)` (passing `slope_deg`,
   `side_pattern`, `stack`, `gridfinity_base`); any invariant failure →
   `ValueError` → dispatcher exit 2.

### `precheck(args) -> str | None` (parse-level guards, exact exit-2 strings)

Cheap flag/parse guards only — never re-derives segmentation/capacity (the
config owns that; the plate-too-small / segment-too-short cases surface as the
config's own `ValueError` → dispatcher exit 2). First failure wins:

1. **Custom can needs both raw dims:** `args.type == "custom"` and not both
   `--can-dia` and `--can-length` → `"custom can needs both --can-dia and --can-length"`.
   A preset passed with stray `--can-dia` → `None` (preset wins).
2. **Driver:** both given → `"give either --total-length or --count, not both"`;
   neither → `"one of --total-length or --count is required"`.
3. **Length parses** (when `--total-length` given): `parse_length_mm` `ValueError`
   → its message (`"--total-length: cannot parse '<raw>' as a length …"`).
4. **Plate parses:** `--plate` must be `"<w>x<d>"` positive → else
   `"--plate must be WxD in mm, e.g. 256x256"`.

Order: custom-dims → driver → length parse → plate parse, matching
`holder.precheck`.

### `build_and_export(config, args, exporter) -> list[Path]` (one file PER SEGMENT)

Builds `make_segments(config)` (a pure helper → ordered `SegmentSpec` list, len
== `segment_count`, **rewritten** to the X-frame fields including `floor_base_z`),
names the base via `args.name or exporter.can_default_name(config)`, and for each
segment builds + exports STL + STEP under
`exporter.can_segment_name(base, seg.index, seg.count)` (the `_segNofM` naming).

### `summary(config, paths) -> str`

Reports the split; counts are computed from the config at render time (no
hand-tuned numbers). The first word is the recovered preset name (matching
`can_dia`/`can_length` against `cans.PRESETS`, like `battery.summary`) or the
literal `custom`:

```
Built can dispenser: chunky (dia 78 x len 126 mm)
  total length 406.4 mm, 2 segments @ 203.2 mm each (identical footprint, slope-offset floor)
  capacity 5 cans overall (~3 per segment, nominal split)
  slope 3 deg, side pattern hex, joint: dovetail (snap-detent) + top dovetail, stack: on, gridfinity base: off
  lane padding 1.5 mm/side + fit 0.40 -> lane width 129.80 mm, lane bore 80.30 mm
  front opening 86.0 mm for a 79.9 mm can + clearance + padding (lip 15.6 mm, needs >= 80.9 mm to lift the can out)
  finger cutouts: on (front piece, both side walls, 52.1 x 42.1 mm notch open to the front edge)
  top dovetail: 6 mm pad under the roof at each seam (no detent)
  print orientation: on-end (rotated at export; built in use frame)
    seg1of2: stands on its open front end, dovetail tabs up (print bbox 110.0 x 133.8 x 209.2 mm)
    seg2of2: stands on its back wall (print bbox 110.0 x 133.8 x 203.2 mm)
  wrote .output/can_chunky_406mm_seg1of2.stl
  …
```

The lane-padding, front-opening, grip and orientation lines come after the slope line (after the "clearances
kept full-size" line in the scaled summary) and always before the "wrote"
lines. A `flat` (or Gridfinity-forced-flat) piece adds `note: flat prints need
support under the top tab, the roof and the finger-notch ceiling` (parts that do
not apply are dropped). `--side-pattern slots` on end adds `note: slots print as
~N mm bridges on end; hex (default) prints cleaner`.

The capacity line shows fully resolved numbers (`capacity 6 … ~3 per segment`),
computed from `config.capacity` and `config.cans_in_segment(0)` — no angle-bracket
placeholders. The segment line says **"identical footprint, slope-offset floor"**
(never "interchangeable" — the continuous ramp offsets each segment's floor, per
Finding 2). For a **single-piece** shelf the joint reads `joint: none (single
piece)` since no dovetail is emitted, and the slope-offset note is dropped (one
segment, `floor_base_z == 0`). `summary` receives no namespace and the config
stores only the resolved `total_length_mm` float, so the raw `"16in"` string is
not reprinted as provenance — only the resolved mm total and derivable segment
lengths. Segment lengths print rounded to 0.1 mm; tests assert the underlying
floats with `pytest.approx`.

### Registration + wiring

`SPEC = GeneratorSpec(name="can", …)` then `REGISTRY.register(SPEC)` at import.
`cli/generators/__init__.py` keeps `from . import can` after `battery` and the
docstring order `["grid", "bin", "holder", "battery", "can"]` (both the import
line and the docstring list — already wired in the shipped module, unchanged by
this rework).

## Exporter — `src/bingrid/exporter.py`

`can_default_name` (`can_<type-or-custom>_<len>mm[_tags]`, e.g.
`can_soda_406mm`; tags `_scale<S>` / `_nostack` / `_nofinger` / `_gf` /
`_flat`, in that order) and
`can_segment_name` (`<base>_seg<index+1>of<count>` → `_segNofM`) already exist
and are reused verbatim. `export` already accepts
`GridConfig | BinConfig | CanDispenserConfig` and writes STL + STEP from
`output_dir` + the explicit `name`. (A new tag could be added to
`can_default_name` to reflect `--side-pattern` / `--slope-deg`, but the base-name
shape is unchanged; v1 keeps the existing tags.) `can_print_orient(model, pose)`
(right after `can_segment_name`) rotates a use-frame piece into its print pose
before `export`, so STL and STEP both come out posed.

## Samples — `run-sample-cans.sh`

The shipped script already carries the two required targets (16in / 22in soda)
plus illustrative `--count`, `--type chunky`, and `--gridfinity-base` lines;
it is kept. A follow-up edit may add a `--side-pattern slots` and a
`--slope-deg` example to show the new controls, but the required 16in/22in lines
stand. An `OUT_SCALE` block writes the three `--scale 0.25` prototypes (16in
soda, 22in soda, 16in chunky) to `.output/can-scale-samples/`. An `OUT_GRIP`
block writes the on-end grip samples (16in chunky at 1/4 scale and full size,
200 mm soda single piece) with default names to `.output/can-grip-samples/`.

## Scaled prototypes (`--scale`)

`--scale S` (`0 < S <= 1`, default `1`) builds a **working miniature** of a real
shelf, so you can print a cheap 1/4-scale prototype to test fit, stacking and
rolling before committing to the full-size print. `S` is a decimal with at most
4 significant digits (`0.25`) or a fraction (`1/4`); anything else (0,
negatives, > 1, `1/0`, junk) exits 2 with
`--scale: must be a number or fraction in (0, 1], e.g. 0.25 or 1/4 (got '…')`.
`--scale 1` is exactly today's full-size build (same config object, geometry,
file names and summary).

**Layout is computed at full size.** The real shelf is resolved first as the
normal `CanDispenserConfig` (real can, real `--total-length` / `--count`, real
`--plate` / `--plate-margin`) and must itself be valid. It owns the segment
count, seam positions, capacity and the plate checks. The miniature keeps the
**same number of pieces**: a 16in soda shelf is 2 pieces at full size, so it is
2 pieces at 1/4 scale even though the miniature would fit one plate; 22in soda
is 3 pieces. Each printed segment is `S x` the full-size segment, and each
segment's floor base is `S x` the full-size base, so the ramp stays continuous
across the seams.

**Everything scales uniformly, including the slope.** Lengths, the can lane,
heights, lip height, back stop, pattern cells, dovetail, detent and stack lip are
all `x S`. Uniform scaling preserves angles, so **the slope angle is unchanged**
(3° stays 3°) while the rise and the shelf height scale with S. The lane
padding scales truly too (`lane_padding · S`, no minimum; see "Lane
padding").

**Printable minimums (the "working" part).** The miniature is not an exact
copy. Every feature is `x S` and then clamped to a named minimum in `config.py`
(the user's printer is a Bambu Lab P1S with a 0.4 mm nozzle):

| Feature | Rule | Constant |
|---|---|---|
| wall (shell wall, floor over the recess/socket, top rail, back stop, front-lip thickness, corner fillet) | `max(wall*S, 0.8)` | `MIN_PRINT_WALL = 0.8` (2 x nozzle) |
| front lip height | `min(max(lip*S, 1.5), can radius)`; the can-radius cap wins (a taller lip traps the can). The front-opening invariant then runs at the scaled can + full-size clearance + scaled padding + `FRONT_OPENING_MARGIN` (not scaled) and grows the height if needed | `MIN_FRONT_LIP = 1.5` |
| lane padding | `lane_padding*S`, **no clamp** (a design proportion, not printer tolerance) | — |
| stack lip | `max(lip*S, 0.8)`; recess = lip + clearance, slab = wall + recess | `MIN_STACK_LIP = 0.8` |
| stack lug inset | `max(4*S, wall + clearance + 0.8)` (keeps a 0.8 mm flat bearing strip past the wall) | `MIN_PRINT_WALL` |
| pattern cell (hex flat / slot width) | `max(12*S, 3.0)` (the pattern is coarsened) | `MIN_PATTERN_CELL = 3.0` |
| pattern border frame, slot web | `max(2*S, 0.8)` | `MIN_PRINT_WALL` |
| hex web | solved so the **measured** rib between neighbouring hexes is >= 0.8 mm; on the true honeycomb the rib is the web, so `max(2*S, 0.8)` (cell 3.0 → web 0.8) | `MIN_PRINT_WALL` |
| dovetail width / depth / flare | `max(14S, 6.0)` / `max(5S, 2.0)` / `max(2S, 1.0)` (flare > the loose clearance, so it still locks) | `MIN_DOVETAIL_*` |
| joint cap | `max(6S, depth + 0.8)` | `MIN_PRINT_WALL` |
| detent diameter / depth | `max(4S, 1.5)` / `max(1S, 0.4)` | `MIN_DETENT_DIA`, `MIN_DETENT_DEPTH` |

**Clearances are not scaled.** The lane/can fit, the dovetail slide fit and the
stack-recess clearance all stay at the full-size `--fit` value (snug 0.25 /
normal 0.40 / loose 0.60 mm). Clearance is a property of the printer's
tolerance, not of the design's proportions, so the pieces still slide, snap,
stack and roll a scaled test can (a can `S x` the real one). Because clearances
and printable minimums do not shrink, the miniature lane can hold fewer scaled
test cans than the full shelf holds real cans; the summary prints both. (The
lane padding is the exception that does scale — it is a design allowance for
dented cans, not tolerance.)

**Side pattern fallback.** After coarsening, the factory counts the cells the
geometry will actually cut on every segment (the same placement code the
geometry uses). If any segment would get 0 cells, the whole shelf switches to
`solid` and the summary reports it, e.g.
`side pattern hex -> solid (segment 1 of 1 fits 0 cells at cell 3 mm)`. A
pattern never silently vanishes.

**Guards re-run at the scaled dimensions.** Every `CanDispenserConfig` guard runs
again on the miniature (with clamped walls/joint and unscaled clearances), plus
one new guard for split shelves: the dovetail must fit the scaled cross-section
with 0.8 mm each side. A failure exits 2 with the guard's message prefixed and an
extra hint, e.g. `--scale 0.05: slope too shallow for the dovetail joint; raise
--slope-deg; or raise --scale`. With `--no-stack` the floor slab loses the recess
depth, so the dovetail tab is thinner: at `--slope-deg 2` 16in soda at 0.25
only builds with `--fit snug` (the 3° default builds), and the error adds `or keep stacking on (its recess thickens the
joint slab), or use --fit snug`. Raising `--slope-deg` also works but moves the
prototype away from the real shelf.

**Gridfinity.** `--gridfinity-base` mates a full-size 42 mm baseplate, so it is
rejected with `--scale < 1` (exit 2).

**Naming.** Default names carry the full-size type and length plus the scale
tag: `can_soda_406mm_scale0.25_seg1of2`. The tag is `S` at 4 significant digits,
so `1/3` → `scale0.3333`. With `--name` the scale tag is not added; include it
yourself.

**Summary.** At `S < 1`:

```
Built can dispenser: soda (dia 66 x len 115 mm) -- 1/4-scale prototype
  1/4-scale prototype of a 406.4 mm shelf, 2 pieces as at full size (layout computed at full size)
  full size: 2 segments @ 203.2 mm, capacity 6 cans; printed: 2 segments @ 50.8 mm, height 25.8 mm, lane holds 5 test cans of dia 16.5 mm (clearances full-size)
  slope 3 deg (unchanged by scale), side pattern hex, joint: dovetail (snap-detent) + top dovetail, stack: on, gridfinity base: off
  printable minimums applied:
    wall 0.5 -> 0.8 mm (MIN_PRINT_WALL)
    stack lip 0.5 -> 0.8 mm (MIN_STACK_LIP)
    stack inset 1 -> 2 mm (wall + clearance + MIN_PRINT_WALL)
    pattern border 0.5 -> 0.8 mm (MIN_PRINT_WALL)
    hex web 0.5 -> 0.8 mm (MIN_PRINT_WALL, measured rib)
    dovetail width 3.5 -> 6 mm (MIN_DOVETAIL_WIDTH)
    dovetail depth 1.25 -> 2 mm (MIN_DOVETAIL_DEPTH)
    dovetail flare 0.5 -> 1 mm (MIN_DOVETAIL_FLARE)
    joint cap 1.5 -> 2.8 mm (dovetail depth + MIN_PRINT_WALL)
    detent dia 1 -> 1.5 mm (MIN_DETENT_DIA)
    detent depth 0.25 -> 0.4 mm (MIN_DETENT_DEPTH)
    top pad 1.5 -> 2.4 mm (MIN_TOP_TAB + clearance)
  clearances kept full-size: 0.40 mm (fit normal: lane, dovetail, stack recess)
  lane padding 1.5 mm/side (0.375 at 1/4 scale) + fit 0.40 -> lane width 30.30 mm, lane bore 17.68 mm
  front opening 20.5 mm for a 17.3 mm can + clearance + padding (lip 2.5 mm, needs >= 18.3 mm to lift the can out)
  …
  wrote …
```

The label is `1/n-scale` when `1/S` is a whole number, else e.g. `0.3x-scale`.
Joint clamps are listed only for split shelves, stack clamps only with stacking
on, and pattern clamps only for a hex/slots pattern.

**Implementation.** `ScaledCanDispenserConfig(CanDispenserConfig)` carries the
scaled dims, the clamped feature sizes, `scale`, `adjustments` and the full-size
`layout`; it pins `segment_count` / `seg_length` to the layout. The factory
`scaled_can_config(full, S)` builds it (and returns `full` itself at `S = 1`).
The unchanged `CanDispenser` pipeline builds from it: there is no post-hoc mesh
scaling, because that would also scale the clearances. Tests:
`tests/test_can_scale.py` (fast) and `tests/test_can_scale_integration.py`
(meshes measured with `MeshInspector`). Out of scope: an "exact miniature" with
no minimums. (The old full-size quirk, a ~0.01 mm diagonal hex rib, was the
cause of the Bambu "floating regions" report and is fixed: see "Open patterned
side walls".)

## Grip, top dovetail and print orientation (can-grip)

Added after the user's 1/4-scale 16in chunky test prints, which came out clean
standing on end. Three features, plus fixes from an on-end overhang audit. The
geometry is still built in the use frame; only the export is rotated.

### Top dovetail (split shelves only)

A second dovetail joins every seam at the **top**, in addition to the floor
dovetail, for a sturdier seam.

- **Pad.** The roof is only `top_rail` thick, so each seam face gets a pad
  hanging `top_pad` under the roof (`TOP_PAD_THICKNESS = 6 mm`; under
  `--scale` clamped to `MIN_TOP_TAB + clearance` = 2.4 mm at normal fit,
  reported as `top pad 1.5 -> 2.4 mm`). The pad is `cap` long at the seam and its
  interior-facing side is an exact **45° chamfer** buried half a roof into the
  roof (`config.pad_polygons`), so it is self-supporting whichever end the
  piece stands on. It spans the lane plus `wall/2` into each side wall.
- **Lane never pinched.** The tightest point is the last seam's female pad
  corner (local `x = cap`), where the headroom over `lane_bore` is
  `slope_rise_x − cap·tan`. `top_pad_extra = max(0, top_pad + cap·tan −
  slope_rise_x)` is added to `shelf_height` on split shelves: 0 at full size
  for 16in / 22in soda and chunky, 0.72 mm on a 16in 1/4-scale prototype (0.87
  on 22in), which the summary reports as `shelf raised 0.72 mm to keep the lane
  clear`. Lane clearance is therefore ≥ `lane_bore` everywhere by construction.
- **Joint.** Same vertical (Z) slide as the floor joint, same assignment (male
  on the front-side piece's back seam), same flank clearance
  (`connector.clearance` = the `--fit` value, never scaled), so both joints lock
  in **one** drop-in motion. The male tab is the shrunk dovetail prism from the
  pad bottom, `top_pad − clearance` tall, its reach truncated to `depth −
  clearance` (tip gap). The female socket is the nominal dovetail cut from 1 mm
  under the pad bottom to the roof underside (the full roof stays over it; one
  clearance above the tab). **No top detent**: the floor detent already holds Z,
  and a second bump would have to scrape through the floor slot.
- **Why the floor socket became a through-slot.** A top tab sticking out past
  the seam collides with the back piece's solid floor slab as the back piece is
  lowered past it, at any X, because the floor spans the lane. So the female
  floor socket is cut up through the floor into the lane (a through-slot), and
  the male floor tab is raised to fill it (**flush tab**, `floor_tab_top(seam) =
  seam floor − clearance`). Cans roll over at most `clearance + depth·tan` ≈ 0.6
  mm of step with no pit. The snap detent keeps its original datum (mid height
  of the old closed-socket tab, `SegmentJointFeature.detent_z`), so it clicks
  exactly as before.
- **Stacking unaffected.** The pad and the top joint stay under the roof; the
  stack lip, recess and `front_inset` are unchanged, and two assembled shelves
  still seat with no gap.
- **Guards** (split only, exit 2): `top dovetail pad too thin for the joint`
  (defensive), `top dovetail joint does not fit the lane width`, `top dovetail
  too shallow for the fit clearance` (defensive; `depth − clearance <
  MIN_DOVETAIL_FLARE`). Height vs plate is the existing `shelf_height` guard,
  which includes `top_pad_extra`.

### Finger cutouts

A finger **notch** in **both** side walls at the lead can, open to the front
edge, so a thumb and finger pinch the lead can by its flat ends and pull it
straight out. On by default; `--no-finger-cutout` turns it off (tag
`_nofinger`). It is cut on the front piece of a split shelf, or on the single
piece, never on later pieces.

**Why open-front.** The first version was a closed "lemon" window with a solid
border all round, including a strip of wall between the window and the front
edge. The user's feedback from Bambu Studio: the opening shouldn't have any
walls to compete with fingers pulling a can out; with the window, the fingers
pinching the can's ends hit that front strip as the can comes forward. The
notch removes every bit of side wall between the fingers and the front of the
shelf: pinch the can ends, lift the can over the front lip, slide it out in −X.
An integration test drags a finger-sized probe from inside the notch's
full-height region (1 mm in front of `x_full`) out past `x = 0` in both walls
and measures zero solid; the old window fails the same probe.

**Why it stops at the lead can's centre.** The first open-front notch ran a
finger margin past the can's centre before its apex: about 40% of the way back
on a 16in chunky front piece (apex at x = 82.3 of 203.2 mm). The user's
feedback: the opening doesn't need to extend that far back and should be under
~20%. By default the apex tip now ends at the lead can's centre, so the
full-height opening covers the front half of the can (where the fingers pinch
its ends) and the wall behind the can stays whole. `--finger-depth` sets the
apex distance from the front edge (mm at full size) when a deeper or
shallower notch is wanted.

- **Shape (`config.finger_notch` / `finger_notch_polygon`).** A convex
  pentagon in the side wall's (x, z): open from the front edge (the tool
  starts `FINGER_FRONT_OVERCUT` = 1 mm in front of `x = 0`), full height back
  to `x_full = x_apex − height/2`, then closed by two 45° flanks meeting in a
  90° apex at `x_apex`. By default `x_apex = xc`, the lead can's centre
  (`xc = wall + lane_bore/2`); `--finger-depth D` sets `x_apex = D` (× S under
  `--scale`). The height and the 45° flanks do not depend on the depth.
  - **Lower edge** `z_lo` = floor at the front + `front_lip_z` +
    `pattern_wall`: one border over the lip top, so the lip (and the
    single-piece wedge) and the floor are never cut and still retain the cans.
  - **Upper edge** `z_hi = zc + FINGER_TOP·can_dia` (0.35) over the lead can's
    axis `zc`, well under the roof: the top rail stays tied to the side wall
    above the notch, and the wall in front becomes a C around the notch.
  - Size (default depth, 0.20 lip, 3° slope, 1.5 mm padding): chunky 52.1
    tall × 42.15 deep (band 22.0–74.1 mm, full height to x = 16.1, apex at
    x = 42.15: 21% of the 203.2 mm front piece); soda 43.9 × 36.15 (band
    19.6–63.5, full height to x = 14.2: 19% of a 22in front piece, 18% of a
    200 mm single piece); 16in chunky at 1/4: 13.05 × 11.14 (band 6.7–19.75,
    full height to x = 4.6; 22% of the 50.8 mm piece, the clamped borders
    weigh more). That is ~2/3 × can_dia tall, centred near the can axis (the
    lip + border sets the bottom). Lowering the lip from 0.30 to 0.15 moved
    the bottom edge down with it (chunky 29.8 → 18.1 mm); raising it to 0.20
    moved it back up 3.9 mm (chunky 18.1 → 22.0 mm), so the notch is shorter
    and, with the apex still at the lead can's centre, its full-height run is
    longer (chunky 14.2 → 16.1 mm, over the 11.7 mm `FINGER_MIN_OPEN`
    floor). On a steep `--slope-deg` (from ~14.5–17.5° for the presets at
    16in; ~9.5–13° with the 0.15 lip, ~20° with the 0.30 lip) the default
    notch trips the too-shallow guard; set `--finger-depth` as the error says. It scales with the can under `--scale`;
    only the border (`pattern_wall`, ≥ `MIN_PRINT_WALL`) is clamped, and that
    clamp is already reported.
  - `--finger-depth` under `--scale` is clamped like the other printable
    minimums and reported in `printable minimums applied` (`finger depth A ->
    B mm (FINGER_MIN_OPEN opening)`, or `(border to the segment end)`).
- **Print rationale.** On end (the default) the front piece stands on its open
  front end (+X up): the notch is open at the bed, its upper/lower edges are
  vertical walls, and the closed back end is the hole's roof, a 45° apex (two
  45° flanks, gothic style) with no steeper downward face. A half-circle or a
  flat end would sag there. The single piece stands on its back wall (−X up):
  the notch is open at the print top and the apex is the hole's floor. Both
  show zero steep overhang from the notch, full size and at 1/4 (tested).
  **Flat** (`--print-orientation flat`): the side walls are vertical and the
  notch's upper edge is a ceiling `x_full` long (14.2 mm chunky, 4.1 mm at
  1/4). Because the front is open, it is anchored only at its back end (a
  cantilever, not a two-ended bridge), and a 45° roof would have to climb all
  the way to the front edge, through the top rail. It is left flat and listed
  in the flat summary note (`… and the finger-notch ceiling`) as needing
  support; the apex flanks are 45° in flat too. On end needs no support.
- **Guards** (exit 2 `finger cutout does not fit this can/shelf; use
  --no-finger-cutout`, plus `; or raise --scale` under `--scale`): the lower
  edge must sit below the lead can's axis (binds first on a small can: custom
  8 or 12 mm cans, or soda at `--scale 0.05`); the upper edge must leave
  `pattern_wall` under the roof; and (defensive) a border to the floor and the
  lip. Depth guards: the full-height opening `x_full` must be at least
  `FINGER_MIN_OPEN·can_dia` (0.15) so fingers still get in (`finger notch too
  shallow: … set --finger-depth >= N mm or use --no-finger-cutout`), and the
  apex must keep a `pattern_wall` border to the front piece's back end
  (`--finger-depth D mm runs past the front piece (max M mm); lower
  --finger-depth or use --no-finger-cutout`). On a split shelf a notch within
  `pattern_wall` of the top dovetail pad raises `finger cutout collides with
  the top dovetail pad; lower --finger-depth or use --no-finger-cutout`.
- **No slivers.** Hex / slot cells are suppressed WHOLE when they come within
  `pattern_wall` of the notch, a top pad, or the single-piece wedge lip
  (`config.pattern_keepouts` / `side_pattern_cells`), so the narrowest rib next
  to any of them is ≥ the pattern border. The `--scale` solid fallback counts
  the filtered cells (a deep `--finger-depth 70` leaves no full-border slot on
  the ~12 mm single piece of a 200 mm shelf at `--scale 0.06`, so `slots` falls
  back to solid there, reported; the default depth keeps one).
- **Connectivity.** Removing the front border leaves each piece one solid: the
  lower arm of the C joins the floor and lip, the upper arm joins the roof, and
  both join the rest of the side wall behind the apex (tested watertight, one
  body). Standing on end, the front piece's bed footprint is two islands (the
  lower U and the upper arch), joined above the bed behind the notch.

### Print orientation (`--print-orientation`)

`--print-orientation on-end|flat`, default `on-end`. The pieces are built in the
use frame and rotated about Y only at export, then placed with min Z = 0 and
centered in XY (from the known model bounds, not an OCC bbox):

| piece | stands on | print up | print bbox (X × Y × Z) |
|---|---|---|---|
| front (split) | its open FRONT end; male tabs point up | model +X | (shelf_height + lip) × outer_width × (seg_length + depth + detent) |
| interior (3+ pieces) | its FEMALE (front) seam end; male tabs point up | model +X | same as front |
| back (split) | its solid BACK wall | model −X | (shelf_height + lip) × outer_width × seg_length |
| single piece | its solid BACK wall | model −X | same as back |
| any, `flat` | floor down (use pose; tag `_flat`) | model +Z | seg_length (+ tabs) × outer_width × (shelf_height + lip) |

16in chunky: 101.4 × 130.8 × 209.2 / 203.2 mm; at 1/4 scale 28.2 × 33.9 ×
53.2 / 50.8 mm. The on-end height is at most `usable_x + 6` = 242 mm on the
default plate, inside the P1S's 256 mm Z; the plate has no Z field, so the
summary prints each piece's bbox instead of adding a guard.

**`--gridfinity-base`** is a floor-down feature (the foot must sit on the bed),
so the footed front piece is always exported `flat` and the summary says `floor
down on its Gridfinity foot (forced flat: …)`; the other pieces follow
`--print-orientation`. (Rejecting the combination would make plain
`--gridfinity-base` fail under the on-end default.) `--scale < 1` still rejects
`--gridfinity-base`.

### On-end overhang audit (45° rule)

No downward face may lean more than 45° from vertical above the first layer.

| feature | front / interior (+X up) | back / single (−X up) | result |
|---|---|---|---|
| back stop | — | bed face | clean |
| front lip, split front | bed face; inner face points up | — | clean |
| front lip, single | — | inner face was a lane-wide ceiling | **fixed: 45° wedge lip** |
| stack lip ends | −X end was a 2 mm ledge | +X end the same | **fixed: 45° chamfers** |
| stack recess ends | +X end was a 2.4 mm ledge | −X end the same | **fixed: matching 45° chamfers** |
| top pads | interior ramp 45° | interior ramp 45° | clean by design |
| finger notch | 45° apex is the hole's roof; upper/lower edges vertical; open at the bed | open at the print top; apex is the hole's floor | clean by design (zero steep area, tested) |
| floor tab flanks / detent | 21.8° / 26.6° flanks, ~45° dome | — | clean |
| female slot / socket on interior pieces | inner end is an 18 mm (8 mm at 1/4) ceiling at the bed end | — | bounded bridge, allowed |
| hex cells | vertex-up roofs (edges 30° from horizontal) and knife-edge web tips: the Bambu "floating regions" | same | **fixed: flat side up (vertex on Z), slanted sides 30° from vertical; the roof is one horizontal bridge of `cell / √3` (6.93 mm full size, 1.73 mm at 1/4), the only side-pattern bridge allowed** |
| slots | long side becomes a ~50-80 mm bridge (77 mm on the 200 mm soda) | same | reported in the summary (hex is the default). Checked: zero floating layer regions and no knife edges (the webs are parallel 2 mm strips, the round ends are anchored arcs), so it is a long two-ended bridge, not an island. Making slots bridge-free on end would mean turning them to run along X (a different look), so that is left as a design choice |

The on-end overhang test (`test_can_grip_integration.py`, `test_e_*`) flags
every downward face steeper than 45° above the first layer. The only side-wall
faces it allows are horizontal hex roofs across the wall, at most
`PATTERN_CELL / √3` long; a sloped steep-down patch on a side wall fails it
(the old hex-roof whitelist is gone).

**Layer-island guard** (`tests/test_can_print_islands_integration.py`). Each
exported STL is sliced in its export pose at 0.2 mm layers (layer mid-planes,
`trimesh.section_multiplane` → shapely); any polygon above the first layer that
overlaps the previous layer by under 0.05 mm² is a floating region. The test
asserts zero for hex and slots, on end and flat, on the 16in chunky full size,
16in chunky at 1/4 and the 200 mm soda single piece. On the pre-fix code it
reproduces the Bambu counts (258 / 260 / 174).

**Wedge lip (single piece only).** The lip keeps its height but its inner face
becomes a 45° wedge buried in the floor, so the single piece prints standing
on its back wall. Retention height is unchanged; the static escape force drops
from ≈ 2.3 mg (vertical lip corner) to ≈ 1 mg (45° face), still far above the
≈ 0.052 mg-per-can queue push on the 3° default floor. The wedge is a pattern keepout
too, so no full-width pattern tool tunnels through it.

### Test can (`--test-can`)

`--test-can` (off by default) also exports one solid dummy can,
`<base>_testcan.stl` + `.step` (e.g. `can_chunky_406mm_scale0.25_testcan.stl`),
so a prototype, especially a `--scale` miniature, can be tested with cans that
match it.

- **Exact scale, no clamp, no clearance.** The test can is `can_dia × S` by
  `can_length × S` (`can_test_dims`), exactly the can the lane was sized for.
  No printable minimum applies and no clearance is added: the lane already
  carries the full-size fit clearance, so the test can fits the miniature the
  way a real can fits the real shelf. 16in chunky at 1/4: 19.5 × 31.5 mm. At
  `S = 1` it is a full-size dummy can.
- **Prints upright.** It is exported standing on an end (axis +Z, min Z = 0,
  centered in XY) whatever `--print-orientation` says. Lying down would leave a
  flat spot on the rolling surface; upright, every layer is a true circle.
- **Chamfered ends.** Both end edges get a 45° chamfer of `TEST_CAN_CHAMFER =
  0.5` mm at any scale, kept under `TEST_CAN_CHAMFER_MAX_FRACTION = 0.1` of the
  diameter, so a first-layer elephant's foot cannot form a ridge that catches
  while rolling.
- **Solid body; set the weight in the slicer.** 40-100 % infill gives a
  realistic rolling weight. The summary reports the dims and how many to print
  to fill the lane (the lane hold count, `lane holds N test cans` on a scaled
  build, the capacity at full size):

```
  test can: dia 19.5 x len 31.5 mm (prints upright; print 5 to fill the lane, use 40-100% infill for realistic weight)
```

## Test plan (self-contained; no sample files)

Fast unit tests measure the pure math; integration tests (marked
`@pytest.mark.integration`, deselected by default) build real solids and measure
**our own** generated meshes with `src/bingrid/meshtools/inspector.py`
`MeshInspector` — never a sample file (licensing). Files mirror the existing
split: `tests/test_cans.py`, `tests/test_can_config.py`, `tests/test_can_cli.py`,
`tests/test_can_integration.py`.

### Unit — preset resolution (`test_cans.py`)

- `preset_names()` returns the six names in insertion order, `soda` first;
  `type_help()` lists each preset + the custom note; `CanPreset` rejects a
  non-positive dim at import.
- `build_config --type soda` loads `can_dia=66.0`, `can_length=115.0`;
  `--type custom --can-dia 70 --can-length 120` produces those raw dims.
  `cans.preset_names()` does **not** include `custom`.

### Unit — capacity + segmentation + parsing (`test_can_config.py`, pure, no CadQuery)

- **Reworked capacity math (the key fix):**
  - `lane_width == can_length + 2·(clearance + lane_padding)` and `lane_bore ==
    can_dia + 2·clearance + lane_padding` for each preset × fit — dedicated
    assertions that the width carries the padding on both sides and the height
    once.
  - `pitch_x == can_dia + clearance` — a dedicated assertion that roll pitch =
    can diameter + clearance.
  - `capacity == floor((total_length − column_reserve_x)/pitch_x)`; monotonic
    non-decreasing in `total_length`.
- **`outer_height` terms, slope-inclusive (Finding 1):** `outer_height ==
  floor_slab + lane_bore + top_rail + slope_rise_x` with `top_rail == wall`,
  `floor_slab == wall + stack_recess` and
  `slope_rise_x == seg_length · tan(radians(slope_deg))`; assert for soda at the
  3° default (`seg_length 203.2` → `slope_rise_x ≈ 10.65`, `outer_height ≈
  85.3`) and at an explicit 5°, no padding (`17.77` / `91.0`) with
  `pytest.approx`, and that a steeper slope raises `outer_height`.
  `column_reserve_x == 2·wall` (`front_lip_base_x == wall`).
- **Continuous-ramp offset (Finding 2):** `make_segments(config)[k].floor_base_z
  == pytest.approx(k · seg_length · tan(radians(slope_deg)))` for a 3-segment
  (`22in`) shelf; `floor_base_z == 0` for the single-segment case; adjacent
  segments' floor top elevations meet at the seam (segment *k* back ==
  segment *k+1* front), confirming no sawtooth.
- **Inch parsing:** `parse_length_mm("406.4") == 406.4`;
  `"16in"`/`'16"'`/`"16 IN"` → `pytest.approx(406.4)`; `"22in"` →
  `pytest.approx(558.8)`; `300` → `300.0`; malformed (`"16mm"`, `"abc"`, `""`,
  `"-5"`, `"0"`, `"-5in"`) and numeric `0` / `-5.0` all raise `ValueError`.
- **Segmentation worked targets:** soda, `256×256`, margin `10`:
  - `16in` → `usable_seg_len == usable_x == 236`, `segment_count == 2`,
    `seg_length == pytest.approx(203.2)`, each ≤ 236; `capacity == 6`.
  - `22in` → `segment_count == 3`, `seg_length == pytest.approx(186.266…)`, ≤ 236;
    `capacity == 8`.
  - **Fits plate → single piece, no joint:** `--total-length 200` (≤ 236) →
    `segment_count == 1`, and `make_segments(config)[0]` has `male_pos is False`
    and `female_neg is False` (no dovetail on the single piece).
  - **Non-square plate datum (Finding 5):** `--plate 256x180` (margin 10 →
    `usable_x = 236`, `usable_y = 160`, `usable_min = 160`) exercises the three
    distinct datums: `usable_seg_len == 236` (X); the cross-section reject uses
    `usable_y = 160` (width) and `usable_min = 160` (height, slope-inclusive), so
    a can that fits the square plate but whose `outer_width > 160` is rejected
    here.
- **Even-split invariant:** `seg_length · segment_count == pytest.approx(total_length)`;
  `seg_length ≤ usable_seg_len + 1e-9` across a length sweep; non-integer lengths
  always `pytest.approx`.
- **Count driver:** `--count N` → `total_length == column_reserve_x + N·pitch_x`,
  `capacity == N`; exact partition `sum(cans_in_segment(i)) == capacity`.
- **Reserve model:** `column_reserve_x` subtracted exactly once;
  `joint_reserve_x == joint.length_x`;
  `cans_in_segment(i) >= 0`.
- **Validation guards (exact strings):** both drivers / neither driver →
  `ValueError`; plate margin ≥ half the bed → `ValueError`; cross-section too big
  (`--can-length 250` → `"dispenser cross-section does not fit the plate; …"`,
  exercising the reworked `outer_width > usable_y + 1e-9 or outer_height >
  usable_min + 1e-9` predicate); plate too small for one can (`"plate too small
  for even one can …"`); segment too short (`"segment too short to hold a can
  after the joint reserve; …"`); zero-capacity length driver (`"total length too
  short to hold even one can after the end reserve; …"`, with a positive boundary
  case that at exactly `column_reserve_x + pitch_x` builds `capacity == 1`);
  non-positive can/wall/slope and `slope_deg >= 30` and `slope_deg <= 0` →
  `ValueError` (the open `(0, 30)` range forbids a flat floor); `side_pattern`
  not in the set → `ValueError`.
- **Joint depth-vs-cap guard fires:** `CanJointConfig` dovetail `depth=7.0`,
  `cap=6.0` → `"joint dovetail depth must be less than the joint cap thickness"`;
  `depth=5.9`/`cap=6.0` and the defaults `depth=5.0`/`cap=6.0` construct cleanly
  (so the soda targets stand).
- **Front lip height rule:** `front_lip_z == clamp(can_dia·0.30, 6.0,
  can_dia·0.5)` — assert the derived value for a **small can** (`dia 20` → hits
  the `6.0` floor, since `20·0.30 = 6.0`), a **mid can** (`soda dia 66` →
  `66·0.30 = 19.8`, under the `33.0` cap), and that the cap guarantee
  `front_lip_z <= can_dia·0.5` always holds (the lip never exceeds the radius)
  across a can-diameter sweep.

### Unit — CLI / precheck guards (`test_can_cli.py`)

Build the parser via `app_mod._build_top_parser()`; assert each precheck branch
returns the exact string:

- `--type custom --can-dia 70` (no length) / `--type custom` with neither →
  `"custom can needs both --can-dia and --can-length"`; both given → `None`;
  `--type soda` with stray `--can-dia` → `None`.
- both drivers → `"give either --total-length or --count, not both"`; neither →
  `"one of --total-length or --count is required"`.
- bad length → `"--total-length: cannot parse '…' as a length …"`; bad plate →
  `"--plate must be WxD in mm, e.g. 256x256"`.
- tiny plate for a big can → `main(...)` exits 2 with
  `error: plate too small for even one can …` (asserted at the `main`/exit-code
  level, since the message originates in the config, not precheck).
- clean `bingrid can --type soda --total-length 16in --no-input` → rc 0, writing
  `seg1of2` + `seg2of2` STL + STEP (via `tmp_path --output-dir`).
- interactive custom path: feed the prompter `custom` then dia/length values;
  assert the config carries the typed dims and an empty dia answer re-prompts.
- schema integrity: `can` `OPTIONS` pass `GeneratorSpec.__post_init__` (no dup
  dests; the `--can-*` gates reference the earlier `type`); assert option
  order/flags and that `--can-dia`/`--can-length` carry `required=True` +
  `prompt_when=(("type","custom"),)`.

### Integration — build + measure our own meshes (`test_can_integration.py`)

Marked `integration`; mirrors `test_battery_integration.py`. For each case load
the built segment into `MeshInspector` and assert:

- **Watertight solid + bbox:** every preset's short `--count 4` dispenser segment
  is `.val().isValid()` and `MeshInspector(...).is_watertight`; segment `extents`
  ≈ `seg_length × outer_width × outer_height` (within tessellation tolerance),
  where `outer_height` is the **slope-inclusive** height `wall + lane_bore +
  top_rail + seg_length·tan(radians(slope_deg))` — the true Z extent of the
  sloped-floor solid (Finding 1), **not** the slope-free height.
- **Single-piece has no dovetail:** a shelf that fits one plate builds one
  segment whose seam faces are flat — no male rail / female socket void at either
  X end (compared against a split case that *does* show the rail/socket).
- **Slope reflected in floor geometry:** sampling `MeshInspector.slice_at` along
  X shows the floor's **front edge lower than its back edge** (the floor top
  surface z rises front→back by ≈ `seg_length·tan(radians(slope_deg))`); a
  Y-slice confirms the solid floor spans the full lane width with no cutout.
- **Continuous ramp across a seam (Finding 2):** for a 2-segment build, the back
  segment's floor-front elevation ≈ the front segment's floor-back elevation
  (= `slope_rise_x`), so assembling them yields one monotonic ramp (no sawtooth
  drop at the seam).
- **Front lip present at the derived height:** a slice near the front (`x≈0`)
  shows solid material rising to ≈ `front_lip_z` across the lane width, with open
  space above it (the grab/dispense opening).
- **Back stop present:** a slice near the back shows a full-height solid end wall.
- **Side-pattern cutouts:** `hex` and `slots` sections through a side wall show
  interior voids (cutouts), and the patterned build has **less volume** than the
  otherwise-identical `--side-pattern solid` build; `solid` shows **no** side-wall
  voids. (Volume delta via `MeshInspector.volume`, the material-removed check.)
- **No floating layer regions** (`test_can_print_islands_integration.py`):
  every exported STL, sliced in its export pose at 0.2 mm, has zero layer
  polygons resting on < 0.05 mm² of the layer below (hex + slots, on end +
  flat, 16in chunky full / 1/4 and 200 mm soda). See "On-end overhang audit".
- **Joint mates + unions:** build two adjacent X-segments; the male rail's
  extents ≈ the female socket's extents minus `2·clearance` (slide fit), and the
  two solids **union into one valid, watertight solid** at the seam.
- **16in / 22in soda split counts:** `main(["can","--type","soda",
  "--total-length","16in",…])` writes exactly `seg1of2` + `seg2of2`; `22in`
  writes `seg1of3..seg3of3`. Inch parsing is exercised end-to-end here.
- **Stack + Gridfinity base flags:** `--no-stack` omits the stack lip (footprint
  unchanged, no top-lip void); `--gridfinity-base` unions a flat pad + mirrored
  Gridfinity foot below `z = 0` (foot void present, pad bottom flat at `z = 0`);
  default leaves the plain sloped floor (no pad, no foot).
- **Preset + custom resolution:** a preset build and a `--type custom` build both
  produce valid segments with the expected bbox from their dims.

A design note on testability: because **all** the capacity, segmentation,
inch-parsing, slope-rise, lip-height, ramp-offset, and joint-clearance math lives
in `CanDispenserConfig` / `CanJointConfig` / `parse_length_mm` with no CadQuery,
the hard arithmetic is covered by fast pure tests; the slow integration tests
only confirm the geometry honors those numbers. That split is the sign the design
is testable.

## README update

**Yes — the `docs/features/README.md` row needs a wording + status update.** The
shipped row describes the wrong geometry ("single-rail front-loader … integrated
dovetail+snap joint") and is marked ✅ shipped. Reword it to the shoe-box model,
flip the status to 🧭 designed until the rework lands, and keep the sample
callout:

```
| Can-storage gravity dispenser (single-lane horizontal shoe-box front-loader; sloped floor, front lip, back stop, patterned sides, stackable top; plate-aware X-length segmentation with dovetail only when split; presets soda/soda_slim/soup_small/soup_reg/chunky/tall; samples: 16in/22in soda) | 🧭 designed | [can-storage.md](can-storage.md) |
```

Flip to ✅ shipped only once implementation + tests land. No sample STL is named
or committed.

## Reuse summary

- **Schema-driven CLI** — one `OptionSpec` list feeds argparse + prompter;
  `--type` renders as a numbered menu like `battery`.
- **Preset data module** — `cans.py` is `batteries.py`'s twin (frozen dataclass +
  ordered dict + `preset_names()`/`type_help()`, no CadQuery/CLI imports),
  preserved.
- **Dovetail vocabulary + profile math** — the segment joint reuses
  `ConnectorConfig` and the already-extracted `dovetail_profile(connector, male)`
  helper; the placement (X-face mate) is new and the snap detent is new.
- **Gridfinity foot** — the optional base delegates to `BinFootFeature` via a
  derived `base_bin`, reconciled with the slope by a flat pad and a mirror-Z
  step; not re-implemented.
- **Fit presets** — `FIT_PRESETS` drives lane AND joint clearance.
- **Exporter** — reuses `export` (STL+STEP) and the two can name helpers
  (`can_default_name`, `can_segment_name` → `_segNofM`), preserved.
- **MeshInspector** — the measurement backbone for the integration tests.

## Decisions (locked for v1)

1. **Use-orientation = BUILD frame; print pose chosen at export.** The box is
   modelled lying on its side exactly as used (X long/roll, Y lane width, Z up);
   modelling it standing up (the shipped mistake) is explicitly rejected. The
   print pose is chosen by `--print-orientation` (default `on-end`, rotated at
   export only; `flat` = floor down as used). See "Print orientation".
2. **Load and dispense from the front; no top loader.** Push cans in at the front,
   gravity settles them forward against the lip, grab the lead can off the lip.
   Open patterned sides make cans visible/reachable.
3. **Single lane, long axis = roll direction.** One can wide (Y = can length +
   clearance), single file rolling front→back; roll pitch = can diameter +
   clearance along X.
4. **Dovetail only when split.** A shelf fitting one plate is a single piece with
   **no joint**. Segmentation is along X; split shelves join X-segments with the
   integrated dovetail (the only segment joint). The vertical/stacking dovetail is the
   stack-lock interface between two stacked units, **not** a print-splitting
   mechanism — vertical splitting essentially never triggers for a short
   dispenser.
5. **Default floor slope `3.0°` — USER-APPROVED.** History: `5.0°` → `2.0°`
   (the user reviewed 2°/3°/5° previews of the 22in soda shelf in Bambu Studio,
   ≈92 / 102 / 122 mm tall, and chose 2° to keep the shelf low) → **`3.0°`**,
   which the user asked for after the 1/4-scale test prints. 2° remains
   available via `--slope-deg 2`. Do not revert the default (to 2° or 5°).
   **`--slope-deg` tunable** in the open interval
   `(0, 30)`. A flat (`0°`) floor is **deliberately excluded** — this is a gravity
   dispenser and needs a positive slope so cans roll; a non-gravity straight shelf
   is out of scope for v1.
6. **Side pattern default `hex`; `--side-pattern hex|slots|solid`.** `solid` =
   full walls; `hex`/`slots` cut the interior field of each side wall, keeping a
   solid border frame and the corner/rail solids. `PATTERN_CELL = 12.0`,
   `PATTERN_WALL = 2.0` are fixed library constants (not CLI flags, not tied to
   `--wall`).
7. **Front lip retains, doesn't trap.** `front_lip_z = clamp(can_dia·0.30, 6.0,
   can_dia·0.5)`. `LIP_FRACTION = 0.30` is a **chosen comfort default** (any value
   in `(0, 0.5)` retains without trapping — not a geometric derivation); the
   `LIP_MAX_FRACTION = 0.5` cap on the **can diameter** (the radius) is the hard
   retain/trap guarantee so the lead can is always liftable; `LIP_MIN = 6.0 mm`
   keeps a small can's lip printable.
8. **Plain sloped floor by default; Gridfinity base is opt-in** and reconciled via
   a flat pad whose bottom is the flat `z = 0` datum the foot mates, with the
   `BinFootFeature` output mirrored about XY into `z < 0` (the can weight holds it
   in place per the user's note).
9. **Continuous ramp, slope-offset segments (NOT interchangeable).** The split
   shelf's floor is one continuous ramp (the gravity story); each segment's floor
   starts at `floor_base_z = index · seg_length · tan(radians(slope_deg))`, so
   segments share a footprint and height but are **not interchangeable** — the
   floor elevation differs per segment. The summary/README say "identical
   footprint, slope-offset floor," never "interchangeable."
10. **No separate bridge clip — USER DECISION.** An earlier draft offered a
    `--lock-style clip` fallback (an external strap under the seam). Review found
    the strap had nothing to engage on the X-frame shell, and the user chose to
    remove the option rather than add underside pockets. The integrated
    floor-slab dovetail is the only segment joint; a slope too shallow for it is
    rejected with "raise --slope-deg".

### Convergence-review resolutions (geometry)

The first implementation review found the built solids did not match this
design; all seven findings are fixed and pinned by integration tests:

1. **Lane pinch** — the floor now starts at `bottom_z + wall` and the channel is
   cut from the lowest floor top to the top rail, so measured vertical clearance
   is ≥ `lane_bore` at the front, middle and back of every segment.
2. **Pattern cut the floor** — hex/slot cells follow the ramp and stay
   `PATTERN_WALL` above the local floor top (and below the top rail); the floor
   band is hole-free under every pattern.
3. **Continuous ramp** — `floor_base_z` is built into the solid (thickening slab,
   footprint on `z = 0`); measured floor Z matches across every seam.
4. **Floating dovetail** — moved into the floor slab as the drop-in tab/socket
   above.
5. **Floating stack lip** — lip and recess use the shared `shelf_height` /
   `bottom_z` datums. (Convergence pass 3: the recess is now `stack_lip +
   clearance` deep under a floor slab raised by that depth, so a stacked shelf
   seats on its bottom face and the front floor stays ≥ `wall`.)
6. **Tests** — one-connected-solid per segment, absolute clearance, floor solid
   under pattern, seam floor continuity, shared top Z.
7. **Status** — reverted to 🧭 designed pending the convergence verdict.

The height guard now checks `shelf_height` (the tallest — and every — segment):
`shelf_height > plate.usable_min + 1e-9` → `"dispenser too tall for the plate; …"`.

### Deferred to follow-ups (not in v1)

- Flat (0°) non-gravity shelf variant.
- Multi-lane / multi-column dispensers.
- Curved or variable slope, dividers, labels. (Finger scoops shipped as the
  finger cutouts: see "Finger cutouts".)
- **Flared front lip** (an outward-angled lip to grab the lead can). Considered
  with the user and DEFERRED: it would need the print orientation flipped and
  the male/female dovetail ends swapped. The finger cutouts solve the grip.
- `--side-pattern` cell/wall as CLI flags (library constants in v1).
- Non-even packing (full segments + short remainder).

## Review resolutions (design-review.json — 2 HIGH / 3 MEDIUM / 2 NIT)

Every finding is resolved in the rewrite above; responses in finding order.

1. **HIGH — `outer_height` omits the slope rise (ADDRESSED).** Added the explicit
   derived term `slope_rise_x = seg_length · tan(radians(slope_deg))` and folded
   it into `outer_height = wall + lane_bore + top_rail + slope_rise_x`, into the
   box-dim table, and into the reject bound (`outer_height > plate.usable_min +
   1e-9`). Stated the `lane_bore` clearance is measured **vertically** (Z), not
   perpendicular to the ramp, and noted the ≈`cos(5°)` difference is sub-tolerance.
   Re-derived the "fits easily" claim (soda `outer_height ≈ 88 mm ≪ 236`) and
   changed the integration `extents` assertion to compare the Z extent against the
   slope-inclusive `outer_height`.
2. **HIGH — continuous slope vs. interchangeable segments (ADDRESSED).** Chose the
   **continuous-ramp** model. Added `SegmentSpec.floor_base_z = index ·
   seg_length · tan(radians(slope_deg))`; `SlopedFloorFeature` starts each
   segment's floor at `floor_base_z`. Dropped the "identical interchangeable
   segments" guarantee — Decision 9 and the segmentation/summary/README text now
   say "identical footprint, slope-offset floor," explicitly **not**
   interchangeable. Disambiguated `length` in the rise formula: `seg_length` for
   the local per-segment rise, `index · seg_length` for the base offset. Added a
   unit test for `floor_base_z` and an integration test for ramp continuity at the
   seam.
3. **MEDIUM — Gridfinity bridge called a non-existent API (ADDRESSED).** Replaced
   `BinFootFeature.build(base_bin, …)` with `BinFootFeature().apply(cq.Workplane(
   "XY"), config.base_bin)`, and the loft range `z = 0 .. base_height` with
   `z = 0 .. config.base_bin.profile.total_height` (`≈ 4.65 mm`). Kept the
   mirror-about-XY + `translate((0, 0, bottom_z + base_overlap))` raise exactly as
   the shipped `GridfinityBaseFeature.apply` does (verified `geometry.py:
   1456-1476`).
4. **MEDIUM — `base_bin` respecified only in prose / implied removed `outer_depth`
   (ADDRESSED).** Added `base_bin` to the rename/rework table and pinned its
   reworked body in the Gridfinity config section: `grid_x = max(1,
   ceil(outer_width/42))`, `grid_y = max(1, ceil(seg_length/42))`,
   `height_units = 1`, `pitch = 42.0`, replacing the shipped
   `grid_y = ceil(outer_depth/42)`. Spelled out the foot-lattice axis mapping
   after the mirror (lattice X ↔ shell Y lane-width, lattice Y ↔ shell X roll),
   and confirmed it relies on the stock `BinConfig` defaults for
   profile/clearance/corner_radius/base_overlap.
5. **MEDIUM — cross-section reject parity claim wrong (ADDRESSED).** Quoted the
   **exact** shipped predicate verbatim (`outer_width > usable_x + 1e-9 or
   outer_depth > usable_y + 1e-9`) and the **exact** reworked predicate with the
   same `+ 1e-9` on both comparisons (`outer_width > usable_y + 1e-9 or
   outer_height > usable_min + 1e-9`). Listed all **three** datum moves
   (`usable_x→usable_y` for width; `outer_depth/usable_y→outer_height/usable_min`
   for the second term; `usable_min→usable_x` for `usable_seg_len`) and corrected
   the earlier wording that implied the shipped `usable_seg_len` was `usable_x`
   (it was `plate.usable_min`).
6. **NIT — `--slope-deg` "~5" vs `5.0`, and `(0, 30)` forbids flat (ADDRESSED).**
   Dropped the tilde everywhere — the default is `5.0°` consistently (later lowered to a low-profile `2.0°`, then raised to `3.0°` after the
   1/4-scale test prints). Kept the open
   `(0, 30)` interval deliberately and documented (Out of scope + Decision 5) that
   a flat `0°` floor is excluded because this is a gravity dispenser; a flat
   non-gravity shelf is a deferred follow-up.
7. **NIT — "contact point at ~30 %" asserted without derivation (ADDRESSED).**
   Relabelled `LIP_FRACTION = 0.30` as a **chosen comfort default** (any value in
   `(0, 0.5)` retains without trapping), removed the implied geometric derivation,
   and stated the retain/trap guarantee rests solely on the `can_dia·0.5` (radius)
   cap.
