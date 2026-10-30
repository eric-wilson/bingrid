#!/usr/bin/env bash
#
# Generate the drawer-fit Gridfinity baseplates for a 19 1/2" x 25 6/16" drawer.
#
# Run from anywhere:   ./run-sample-drawer.sh
# Output lands in .output/drawer-samples/ (gitignored): one STL + STEP per
# plate, drawer_..._layout.txt showing where each plate goes, and (--3mf)
# drawer_..._plates.3mf -- every plate in one file. Bambu Studio opens it with
# all plates on one build plate; press Arrange (A) and each baseplate moves to
# its own build plate, ready to slice/print plate by plate.
#
# What you get (bed 256x256 with a 10 mm margin -> 236 mm usable, max 5x5
# full cells per plate, 1 mm total clearance per axis):
#   Drawer 495.3 x 644.5 mm -> 11 x 15 full 42 mm cells
#   + a 32.3 mm fill column (+X edge) and a 13.5 mm fill row (+Y edge)
#   = 3 x 3 = 9 plates; the grid sits flush in the -X/-Y corner (r1c1).
#   Fill cells are the same socket profile "squished" to the leftover size.
#   Turn the whole set 180 deg to put the fill strip on the other side.
#
# Joining: horizontal edge magnets (default) + small dovetails (--connectors)
# in the rib between two cells, only on plate-to-plate seams. The slot is open
# underneath: set one plate down, then lower its neighbour onto the tab.
#
# Useful tweaks (append to the command below):
#   --clearance 2        more slack if the drawer is tight / not square
#   --no-magnets         skip the edge magnet pockets
#   --connector-clearance 0.2   looser dovetail fit (default 0.15 per side)
#   --plate-margin 5     allow bigger plates on the 256 mm bed
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT/src"

# Prefer an activated/installed bingrid; fall back to the repo venv.
if command -v bingrid >/dev/null 2>&1; then
    BINGRID=(bingrid)
else
    BINGRID=("$ROOT/.venv/bin/bingrid")
fi

OUT="../.output/drawer-samples"
mkdir -p "$OUT"

"${BINGRID[@]}" drawer \
    --width '19 1/2in' \
    --depth '25 6/16in' \
    --connectors \
    --3mf \
    --output-dir "$OUT" \
    --no-input

echo ""
echo "Wrote drawer plates to .output/drawer-samples :"
ls -la "$OUT"
