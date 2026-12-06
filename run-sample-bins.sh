

# x: grid cells in X (footprint = x*42 - 0.5 mm)
# y: grid cells in Y (footprint = y*42 - 0.5 mm)
# units: height in 7 mm Gridfinity units (body height = units * 7 mm)
# --split-lip: export body + lip as two STLs for a two-color top

OUT_GRIP=".output/bins"

# bingrid bin --x 2 --y 2 --units 2 --stacking-lip --split-lip --3mf-paint
# bingrid bin --x 1 --y 1 --units 2 --stacking-lip --split-lip --3mf
# bingrid bin --x 3 --y 3 --units 2 --3mf
# bingrid bin --x 3 --y 5 --units 7 --stacking-lip \
#     --split-lip --3mf \
#     --output-dir "${OUT_GRIP}/3x5"
# bingrid bin --x 2 --y 5 --units 7 --stacking-lip \
#     --split-lip --3mf \
#     --output-dir "${OUT_GRIP}/2x5"

# bingrid bin --x 2 --y 2 --units 7 --stacking-lip \
#     --split-lip --3mf \
#     --output-dir "${OUT_GRIP}/2x2"

#     bingrid bin --x 2 --y 2 --units 7 --stacking-lip \
#     --split-lip --3mf \
#     --output-dir "${OUT_GRIP}/4x4"

bingrid bin --x 4 --y 5 --units 7 --stacking-lip \
    --split-lip --3mf \
    --output-dir "${OUT_GRIP}/4x5"