#!/usr/bin/env bash
#
# Generate a spread of Gridfinity BASEPLATE (grid) samples to eyeball in Bambu
# Studio -- handy for checking the rounded socket interior curve.
#
# Run from the repo root:   ./run-sample-grid.sh
# (or copy the lines you want). Output lands in src/.output/ (gitignored).
#
# Baseplate CLI flags (bingrid grid):
#   --x / --y        grid cells (footprint = N*42 mm)
#   --floor          floor thickness mm; 0 = open floor (default 0)
#   --no-magnets     omit magnet pockets (cleaner to inspect the socket)
#   --connectors     add dovetail tiling connectors
#   --style          socket (Gridfinity, default) | taper (simple draft)
#   --output-dir     output folder (default .output)
#   --name           base file name (default derived from config)
set -euo pipefail

cd "$(dirname "$0")/src"

OUT="../.output/grid-samples"
mkdir -p "$OUT"

# --- Socket interior curve: the main thing to inspect ---------------------
# 1x1, no magnets, open floor -> clearest view of the socket's inner opening
# curve (rounded corners growing toward the mouth).
bingrid grid --x 1 --y 1 --no-magnets --output-dir "$OUT" --name grid_1x1_nomag

# 2x2, no magnets -> see the curve repeated across cells and the crossbars.
bingrid grid --x 2 --y 2 --no-magnets --output-dir "$OUT" --name grid_2x2_nomag

# --- Fuller feature set ---------------------------------------------------
# 2x2 with magnets (default) -> the normal printable plate.
bingrid grid --x 2 --y 2 --output-dir "$OUT" --name grid_2x2_mag

# 3x3 with magnets -> larger grid.
bingrid grid --x 3 --y 3 --output-dir "$OUT" --name grid_3x3_mag

# 2x2 with a solid floor -> socket sits in a closed base (not open-bottom).
bingrid grid --x 2 --y 2 --floor 1.0 --output-dir "$OUT" --name grid_2x2_floor

# 1x2 with dovetail connectors -> tiling tabs for joining plates.
bingrid grid --x 1 --y 2 --connectors --output-dir "$OUT" --name grid_1x2_connect

echo ""
echo "Wrote baseplate samples to src/$OUT :"
ls -1 "$OUT"
