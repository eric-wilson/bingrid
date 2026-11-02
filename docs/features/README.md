# Feature docs

Durable status for `bingrid` features — what exists, what's planned. Replaces
the old session-handoff note.

| Feature | Status | Doc |
| --- | --- | --- |
| Gridfinity baseplate / frame | ✅ shipped | [baseplate-and-bins.md](baseplate-and-bins.md) |
| Drawer-fit baseplates (drawer size in mm/inches → bed-sized plates + partial "fill" cells) | ✅ shipped | [baseplate-and-bins.md](baseplate-and-bins.md#drawer-fit-layout-bingrid-drawer) |
| Gridfinity bins (foot, hollow body, stacking lip, split-lip export) | ✅ shipped | [baseplate-and-bins.md](baseplate-and-bins.md) |
| Generic pocket holders (measure any item → pocket grid; batteries, tins, tools, containers) | ✅ shipped | [snug-fit-holder-bins.md](snug-fit-holder-bins.md) |
| Battery presets (curated front-end over holder; AA/AAA/C/D/9V/CR2032/CR2025/CR2016/18650) | ✅ shipped | [snug-fit-holder-bins.md](snug-fit-holder-bins.md) |
| Can-storage gravity dispenser (single-lane horizontal shoe-box front-loader; sloped floor, front lip, back stop, patterned sides, stackable top; plate-aware X-length segmentation with floor + top dovetails only when split; no-sag finger cutouts at the lead can (--no-finger-cutout); exports on end by default (--print-orientation on-end/flat); presets soda/soda_slim/soup_small/soup_reg/chunky/tall, tunable floor slope (default 2°, raise --slope-deg if cans stall) and hex/slots/solid side pattern, or a custom can via --can-dia/--can-length; --scale working-miniature prototypes (1/4 etc.) keep the full-size piece count; samples: 16in/22in soda, 16in chunky, plus 1/4-scale prototypes) | ✅ shipped | [can-storage.md](can-storage.md) |
| Settings files: `--config FILE.json` input for every generator (CLI flags win), and an always-on `<name>.settings.json` output (`--no-settings-json` to skip) with effective options, resolved auto values, internal constants and per-option docs; round-trips byte-identical | ✅ shipped | [settings-files.md](settings-files.md) |

Holders gained `--shape square|long|auto` (fit-count aspect preference) and
`--orientation flat|upright` (stand a thin item on edge in a slot); coin cells
(CR2032/CR2025/CR2016) default upright. See
[snug-fit-holder-bins.md](snug-fit-holder-bins.md).

## Conventions

- Run CLIs from `src/`: `bingrid grid ...` (baseplate),
  `bingrid bin ...` (bins), `python -m bingrid.meshtools.cli ...`.
- Tests: `pytest` (fast), `pytest -m integration` (builds solids). `src` is on
  pythonpath via `pyproject.toml`; integration tests are deselected by default.
- Commit style: emoji + type + (scope): short description
  (e.g. `✨ feat (bins): ...`). Commit only when asked.

## Licensing (important)

- `samples/` is **gitignored** and must stay out of the repo. The reference STLs
  are under a Standard Digital File License that forbids redistribution. Do not
  commit them or reference them by name in committed code/docs.
- All tests are self-contained: they measure our own generated meshes against
  the published Gridfinity spec, never a sample file. One local-only comparison
  test exists but is `@pytest.mark.skip`'d and points outside the repo.
