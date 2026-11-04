#!/usr/bin/env bash
#
# Generate a spread of can-storage gravity dispenser samples to eyeball in
# Bambu Studio. One file is written PER SEGMENT (plate-aware length
# segmentation), joined by the integrated dovetail+snap joint when split.
#
# Run from the repo root:   ./run-sample-cans.sh
# (or copy the lines you want). Output lands in src/.output/can-samples/
# (gitignored).
#
# Can dispenser CLI flags (bingrid can):
#   --type           known can type (soda/soda_slim/soup_small/soup_reg/
#                    chunky/tall) or `custom` with --can-dia/--can-length
#   --can-dia        custom can diameter, mm (with --type custom)
#   --can-length     custom can length, mm (with --type custom)
#   --total-length   total shelf length; mm (406.4) or inch (16in / 16")
#   --count          capacity target in cans instead of --total-length
#   --plate          printer bed WxD in mm (default 256x256, Bambu Lab P1S)
#   --plate-margin   keep-out margin per side, mm (default 10)
#   --wall           shell / floor wall thickness, mm (default 2.0)
#   --slope-deg      floor slope toward the front, degrees (0<slope<30; def 2.0)
#   --fit            snug / normal / loose clearance preset (default normal)
#   --side-pattern   side-wall cutout: hex (default) / slots / solid
#   --scale          working-miniature scale 0<S<=1 (0.25 or 1/4); layout
#                    (piece count) stays full-size (default 1)
#   --no-stack       disable the vertical stacking interface
#   --no-finger-cutout disable the open-front finger notches at the lead can
#   --gridfinity-base add a Gridfinity foot base (default: plain flat bottom)
#   --print-orientation on-end (default: each STL stands on the end it should
#                    print on) or flat (floor down, as used)
#   --output-dir     output folder (default .output)
#   --name           base file name (default derived from config)
set -euo pipefail

cd "$(dirname "$0")/src"

OUT="../.output/can-samples/regular"
mkdir -p "$OUT"

OUT_GRIP="../.output/can-samples/v3"
mkdir -p "$OUT_GRIP"

bingrid can --type chunky --total-length 16in --scale 1/4 \
    --output-dir "$OUT_GRIP" --test-can --lip-height 20 \
    --wall 5 --lane-padding 5


bingrid can --type chunky --total-length 16in \
    --output-dir "$OUT_GRIP" --test-can --lip-height 20 \
    --wall 5 --lane-padding 5
    


echo ""
echo "Wrote can-storage samples to src/$OUT :"
ls -la "$OUT"
echo "Wrote scaled prototypes to src/$OUT_SCALE :"
ls -la "$OUT_SCALE"
echo "Wrote grip samples to src/$OUT_GRIP :"
ls -la "$OUT_GRIP"
