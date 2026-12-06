#!/usr/bin/env bash
#
# Generate a spread of battery-tray samples to eyeball in Bambu Studio. These
# use the --slim preset (thinner walls / floor / ribs, no stacking lip) that
# suits a STATIONARY tray -- one that only cradles cells in a grid and is never
# picked up or stacked. Compared with the default bin thickness this roughly
# halves plastic and print time on a dense grid.
#
# Run from the repo root:   ./run-sample-batteries.sh
# (or copy the lines you want). Output lands in src/.output/battery-samples/
# (gitignored).
#
# --slim preset (bingrid holder / battery):
#   Lowers --wall, --floor and --pocket-wall to 0.8 mm and turns the stacking
#   lip OFF. It touches ONLY those four values -- pocket shape, corner radius,
#   proud and height units are left alone, so it composes with round OR square
#   pockets. Any of --wall / --floor / --pocket-wall / --stacking-lip you pass
#   yourself is kept as typed; slim only fills in the ones left at default.
#
# Round vs square pockets:
#   Round pockets each take a full square footprint but only use the inscribed
#   circle, wasting the corners and carving curved walls. Square (rect) pockets
#   share flat rib walls with no wasted corners, so for the same cell count the
#   tray is smaller and prints faster (~half the plastic of the round default).
#   The `battery` generator is round by preset; a square AA tray is built with
#   the generic `holder` generator feeding AA's footprint as a rect item.
#
# Two layout drivers (shown both ways below):
#   --count N --shape long : fit-count. Asks for N pockets and grows to the
#                            smallest bin that holds them; --shape long prefers
#                            an elongated bin over a square one.
#   --x GX --y GY          : fill-bin. Pins the bin to GX x GY Gridfinity cells
#                            and packs as many pockets as fit the interior
#                            (count is derived and reported).
set -euo pipefail

cd "$(dirname "$0")/src"

OUT="../.output/battery-samples/AA"

bingrid holder --x 2 --y 2 \
    --pocket-shape rect \
    --item-w "14.5" \
    --item-d "14.5" \
    --item-height "38.75" \
    --slim \
    --output-dir "$OUT" \
    --name battery_AA_square_slim_bin2x2_short
    
echo ""
echo "Wrote battery-tray samples to src/$OUT :"
ls -la "$OUT"
