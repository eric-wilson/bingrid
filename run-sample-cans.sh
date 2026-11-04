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

# --- Required targets -----------------------------------------------------
# 16" soda shelf -> 406.4 mm -> 2 segments (~203 mm each) on a 256 plate.
bingrid can --type soda --total-length 16in \
    --output-dir "$OUT" --name can_soda_16in

# 22" soda shelf -> 558.8 mm -> 3 segments (~186 mm each).
bingrid can --type soda --total-length 22in \
    --output-dir "$OUT" --name can_soda_22in

# --- Illustrative extras --------------------------------------------------
# Capacity target instead of a length: 10 regular soup cans.
bingrid can --type soup_reg --count 10 \
    --output-dir "$OUT" --name can_soup_reg_10

# 16" shelf for chunky-style soup (78 x 126 mm).
bingrid can --type chunky --total-length 16in \
    --output-dir "$OUT" --name can_chunky_16in

# Optional Gridfinity foot base under the first segment.
bingrid can --type soda --total-length 16in --gridfinity-base \
    --output-dir "$OUT" --name can_soda_16in_gf

# Vertical slot side pattern instead of the default honeycomb.
bingrid can --type soda --total-length 16in --side-pattern slots \
    --output-dir "$OUT" --name can_soda_16in_slots

# Steeper floor slope via --slope-deg: the defaults give a low-profile 2 deg
# floor; 3 deg rolls more reliably if cans stall on your print (compare with
# can_soda_16in).
bingrid can --type soda --total-length 16in --slope-deg 3 \
    --output-dir "$OUT" --name can_soda_16in_slope3
# Much steeper floor (faster roll, taller shelf).
bingrid can --type soda --total-length 16in --slope-deg 8 \
    --output-dir "$OUT" --name can_soda_16in_slope8

# --- Scaled working-miniature prototypes (--scale) -------------------------
# 1/4-scale prototypes to test fit, stacking and rolling. The real shelf's
# segmentation is kept (16in -> 2 pieces, 22in -> 3 pieces) even though the
# miniature would fit one plate; walls/features are clamped to printable
# minimums and clearances stay full-size (see the summary). Default names
# carry the scale tag, e.g. can_soda_406mm_scale0.25_seg1of2.
OUT_SCALE="../.output/can-samples/scaled-25-percent"
mkdir -p "$OUT_SCALE"
bingrid can --type soda --total-length 16in --scale 0.25 \
    --output-dir "$OUT_SCALE"
bingrid can --type soda --total-length 22in --scale 0.25 \
    --output-dir "$OUT_SCALE"
bingrid can --type chunky --total-length 16in --scale 0.25 \
    --output-dir "$OUT_SCALE"

# --- Grip samples: top dovetails, open-front finger notches, on-end export -
# Default names (no --name). Every STL is already standing on the end it
# prints on: the front piece on its open front end (tabs up), the back piece
# and a single piece on the back wall.
OUT_GRIP="../.output/can-samples/v2-with-grip"
mkdir -p "$OUT_GRIP"
bingrid can --type chunky --total-length 16in --scale 1/4 \
    --output-dir "$OUT_GRIP" --test-can --lip-height 20
bingrid can --type chunky --total-length 16in \
    --output-dir "$OUT_GRIP" --test-can --lip-height 20
    
bingrid can --type soda --total-length 200 \
    --output-dir "$OUT_GRIP"
echo ""
echo "Wrote can-storage samples to src/$OUT :"
ls -la "$OUT"
echo "Wrote scaled prototypes to src/$OUT_SCALE :"
ls -la "$OUT_SCALE"
echo "Wrote grip samples to src/$OUT_GRIP :"
ls -la "$OUT_GRIP"
