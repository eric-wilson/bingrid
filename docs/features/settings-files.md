# Settings files (`--config` / `.settings.json`)

Every generator (`grid`, `bin`, `holder`, `battery`, `can`, `drawer`) can read
all of its options from a JSON file, and writes the settings it used next to
the model files on every successful build. Both files have the same structure,
so a written file can be fed straight back in.

## Quick start

```sh
# Build from flags; writes can_chunky_406mm_scale0.25.settings.json too.
bingrid can --type chunky --total-length 16in --scale 1/4 --test-can

# Rebuild exactly the same thing from the saved file (no subcommand needed:
# the file's "generator" picks it).
bingrid --config .output/can_chunky_406mm_scale0.25.settings.json

# Same file, one value changed on the command line.
bingrid --config .output/can_chunky_406mm_scale0.25.settings.json --wall 2.4

# Turn the output file off for a run.
bingrid bin --x 2 --no-settings-json
```

`--config` and `--no-settings-json` work before or after the subcommand
(`bingrid can --config f.json` and `bingrid --config f.json can` both work).

## Input: `--config FILE.json`

A minimal input file:

```json
{
  "generator": "holder",
  "options": {
    "pocket_shape": "round",
    "item_dia": 14.5,
    "item_height": 50.5,
    "count": 8
  }
}
```

The rules:

- Only `generator` and `options` are read. Every other top-level key is
  ignored, including the informational blocks below and any key of your own,
  such as a `"note"`.
- `generator` is optional when you give a subcommand, and must match it if
  present. Without a subcommand it is required. A missing or `null`
  `generator` is treated as absent.
- `options` is keyed by the option's JSON key (its `dest`, snake_case). That
  is usually the flag without the dashes (`--lane-padding` -> `lane_padding`).
  A few differ: drawer `--width` / `--depth` are `drawer_width` /
  `drawer_depth`, `--3mf` / `--3mf-paint` are `three_mf` / `three_mf_paint`,
  and a negative flag like `--no-magnets` is `"magnets": false`. The
  `option_docs` block of any written file lists the flag for every key.
- `options` may be partial. A missing key keeps its default.
- An unknown key inside `options` is an error, so a typo is never silently
  ignored.
- A run with `--config` never prompts, even on a terminal.

Values are native JSON:

| Option type | JSON | Notes |
| --- | --- | --- |
| integer | number | `3`, not `3.0` and not `true` |
| number | number | `2` is accepted as `2.0` |
| string | string | quote lengths and scales: `"16in"`, `"1/4"` |
| path | string | relative paths resolve against the current directory, not the file's |
| boolean | `true` / `false` | not `1` / `"true"` |
| choice | string | one of the listed `choices` |
| auto | `null` | only for options whose default is auto/unset |

Every problem exits 2 with one line that names the file, the key, and what is
valid. A close match is suggested where there is one, for example:

```
error: config file f.json: unknown option "lane_paddin" for generator "can" (did you mean "lane_padding"?); valid options: type, can_dia, ...
error: config file f.json: unknown option "width" for generator "drawer" ("width" is the --width flag; the JSON key is "drawer_width"); valid options: ...
error: config file f.json: option "scale" must be a string, got number 0.25 (quote it: "0.25")
error: config file f.json: option "fit" must be one of: snug, normal, loose; got "lose" (did you mean "loose"?)
```

A missing file, an unreadable file, invalid JSON, a top level that is not an
object, and a generator/subcommand mismatch also exit 2. Range checks (for
example `wall` too thin) are the same generator checks the CLI flags get.

### Precedence

**CLI flag > config file > default.** The file's values become the defaults
for that run, so any flag you type still wins.

Single-flag booleans can only be pushed one way from the command line:

- `--test-can` (and other on-only flags) can turn a feature on, but nothing on
  the command line turns off `"test_can": true` from a file.
- `--no-magnets` / `--no-stack` (off-only flags) can turn a feature off, but
  nothing turns `"magnets": false` back on.

Edit the file for those. Paired flags such as `--stacking-lip` /
`--no-stacking-lip` and `--center-grid` / `--pack` work both ways.

### `--slim` and saved files

`--slim` lowers `wall`, `floor`, `pocket_wall` and `stacking_lip` only where
you did not set them yourself. Every key in a config file counts as set by
you. A written file already holds the slimmed values (`"wall": 0.8`,
`"slim": true`), so it replays exactly. Slim is applied when the file is
written. To slim a saved file, edit `wall` / `floor` / `pocket_wall` /
`stacking_lip` directly, or delete those keys so slim fills them.

## Output: `<name>.settings.json`

Every successful build writes `<base>.settings.json` into the same
`--output-dir` as the models. This covers flag runs, `--config` runs, the
interactive walkthrough, and `--no-input` defaults. `<base>` is the run's base
output name, for example `can_chunky_406mm_scale0.25` for a can whose
pieces are `..._seg1of2.stl`, `..._seg2of2.stl` and `..._testcan.stl`.
`--name` sets it as usual. The path is listed in the summary with the model
files. Re-running into the same directory overwrites it. `--no-settings-json`
turns it off.

The key order is fixed (`indent=2`), so two runs differ only in `created`.

| Key | Read back? | Contents |
| --- | --- | --- |
| `format_version` | no | `1` |
| `generator` | **yes** | the generator name |
| `bingrid_version` | no | package version |
| `created` | no | UTC ISO timestamp |
| `options` | **yes** | every option with its effective value; auto options stay `null` |
| `resolved` | no | what the auto options resolved to, plus key derived values |
| `constants` | no | curated internal constants (value, units, help); shown, not overridable yet |
| `option_docs` | no | flag, type, choices, default, auto note, units, `requires`, help for every option |
| `outputs` | no | files written, relative to the output dir; the settings file is not listed |

### `options` and auto (`null`)

`options` holds what you asked for, not what the generator worked out. An
auto option such as can `lip_height` stays `null`, so a replay re-derives it.
If you change `type`, the lip follows the new can. To pin a resolved value,
copy it from `resolved` into `options`.

### `resolved`

This block is read-only. Its contents per generator:

- **grid**: `height` (the auto-fit plate height), `width`, `length`.
- **bin**: `height_units`, `overall_height`, `width`, `length`, `inner_width`,
  `inner_length`, `lip_wall`, and `color_band_start` when a painted band is
  on.
- **holder**: bin `grid_x` x `grid_y`, `height_units`, `overall_height`, pocket
  grid `pocket_rows` x `pocket_cols` = `pocket_count`, `pocket_shape`,
  `pocket_w` / `pocket_d` (and `pocket_dia` for round), `clearance`, `proud`,
  `pocket_depth`, `leftover_x` / `leftover_y`, `lip_wall`.
- **battery**: the preset's `type`, `item_*`, `orientation` and
  `item_thickness`, then holder's block (including the auto `proud` and the
  effective `pocket_shape`).
- **can**: the full-size layout. That is `can_dia`, `can_length`,
  `total_length_mm`, `segment_count`, `seg_length`, `capacity`, `lip_height`,
  `finger_depth` (the notch apex), `lane_padding`, `clearance`, `lane_width`,
  `lane_bore` and `shelf_height`. The `printed` sub-block holds what is
  actually printed at `--scale`: the scaled dims, `front_opening`,
  `front_opening_extra`, `top_pad`, `test_can_count`, and `adjustments` (the
  printable-minimum clamps applied). Keys that share an option name
  (`can_dia`, `can_length`, `lip_height`, `finger_depth`, `lane_padding`) are
  full-size values in that option's units and can be pasted into `options`.
  The rest are derived values.
- **drawer**: drawer and grid size, full cells, fill column/row,
  `plate_height`, `plate_count`, and `plates`: one entry per plate with
  `label`, `col`, `row`, `x0`, `y0`, `cells`, `width` and `length`.

### `constants`

These are internal constants the generator uses that are not options yet. They
are shown so you know what is fixed, for example:

```json
"MIN_PRINT_WALL": {"value": 0.8, "units": "mm", "help": "--scale printable minimum: wall thickness"}
```

They are read from the source, so they can't drift. Editing them in the file
has no effect.

### `option_docs`

There is one entry per option, generated from the same option schema that
drives `--help` and the interactive prompts:

```json
"lip_height": {
  "flag": "--lip-height",
  "type": "number",
  "default": null,
  "auto": "auto, 0.20 x the can diameter, min 6 mm",
  "units": "mm",
  "help": "front lip height, mm at full size ..."
}
```

- `type` is one of `integer`, `number`, `string`, `path`, `boolean`,
  `choice`. `choices` lists the values of a choice.
- For booleans, `flag_sets` is the value the flag sets. `--no-magnets` sets
  `magnets` to `false`. Paired booleans also list `negative_flag`.
- `default: null` means auto or unset. `auto` explains what happens then.
- `required: true` marks an option the generator needs. It applies only when
  `requires` holds, so `item_dia` is required only for round pockets.
- `requires` lists the options this one depends on (the walkthrough asks for
  it only then).
- `units` is `mm` or `deg` where it is obvious. String lengths (`"16in"`) and
  counts have none.

## Round trip

`bingrid X <flags>` followed by `bingrid --config X.settings.json` gives the
same `options` and byte-identical STL files. The integration test
`tests/test_settings_integration.py` checks this for every generator. STEP and
3MF files embed timestamps, so only the STLs are compared.

## Examples

See [`docs/examples/`](../examples/). The unit tests load every file there, so
the examples stay valid.

- `can-chunky-16in-quarter.json`: 16in chunky-can shelf at 1/4 scale with a
  test can.
- `holder-aa.json`: round-pocket holder for 8 AA-sized cells.

```sh
bingrid --config docs/examples/can-chunky-16in-quarter.json --output-dir .output/can
```
