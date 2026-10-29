#!/usr/bin/env bash
#
# Generate a spread of can-storage gravity dispenser samples to eyeball in
# Bambu Studio. One file is written PER SEGMENT (plate-aware length
# segmentation), joined by the integrated dovetail+snap joint (or a separate
# bridge clip under --lock-style clip).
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
#   --lock-style     segment joint (only when split): dovetail (default) / clip
#   --no-stack       disable the vertical stacking interface
#   --gridfinity-base add a Gridfinity foot base (default: plain flat bottom)
#   --output-dir     output folder (default .output)
#   --name           base file name (default derived from config)
set -euo pipefail

cd "$(dirname "$0")/src"

OUT="../.output/can-samples"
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

# Separate bridge-clip joint instead of the integrated dovetail.
bingrid can --type soda --total-length 16in --lock-style clip \
    --output-dir "$OUT" --name can_soda_16in_clip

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

echo ""
echo "Wrote can-storage samples to src/$OUT :"
ls -la "$OUT"
