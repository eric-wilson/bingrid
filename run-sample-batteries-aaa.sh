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

OUT="../.output/battery-samples/AAA"
mkdir -p "$OUT"

# AA footprint for the square (rect) holder examples: 14.5 mm diameter cell
# modelled as a 14.5 x 14.5 square pocket, 50.5 mm long.
# AA_W=14.5
# AA_D=14.5
# AA_H=50.5

# # --- fit-count (--count) with --shape long --------------------------------
# # 60 AA cells, round, slim. fit-count packs them into the smallest elongated
# # bin (12x5 pockets in a 2x5 bin on the default pitch).
# bingrid battery --type AAA --count 60 --shape long --slim \
#     --output-dir "$OUT" --name battery_AAA_round_slim_count60_long

# # Same 60 AA cells, but SQUARE pockets via the generic holder (feeds AA's
# # footprint as a rect item). Noticeably less plastic than the round version.
# bingrid holder --count 60 --shape long --pocket-shape rect \
#     --item-w "$AA_W" --item-d "$AA_D" --item-height "$AA_H" --slim \
#     --output-dir "$OUT" --name battery_AA_square_slim_count60_long

# --- fill-bin (--x / --y) : a fixed 2x2-cell bin -------------------------
# Same slim preset, but the bin is pinned to 2x2 Gridfinity cells and the
# pocket count is whatever fits the interior (reported in the summary). Pair
# this with the --count runs above to compare the two layout drivers.
#   --pocket-shape auto|round|rect : auto = the type's own shape (round for
#                                    cylinders, rect for 9V); rect = square
#                                    pockets sized to the cell, no dims needed.
#   --height MM                    : overall bin height; rounds UP to the next
#                                    7 mm unit (or use --units N directly).
bingrid battery --type AAA --x 2 --y 2 \
    --slim \
    --pocket-shape round \
    --height 30 \
    --output-dir "$OUT" \
    --name battery_AAA_round_slim_bin2x2

bingrid battery --type AAA --x 2 --y 2 \
    --slim \
    --pocket-shape rect \
    --height 30 \
    --output-dir "$OUT" \
    --name battery_AAA_square_slim_bin2x2

# bingrid holder --x 2 --y 2 --pocket-shape rect \
#     --item-w "$AA_W" --item-d "$AA_D" --item-height "$AA_H" --slim \
#     --output-dir "$OUT" --name battery_AA_square_slim_bin2x2

# bingrid holder --x 2 --y 2 --pocket-shape rect \
#     --item-w "14.5" --item-d "14.5" --item-height "38.75" --slim \
#     --output-dir "../.output/battery-samples" --name battery_AA_square_slim_bin2x2_short
    
echo ""
echo "Wrote battery-tray samples to src/$OUT :"
ls -la "$OUT"
