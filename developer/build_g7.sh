#!/bin/sh
# Build NOVA for the Lumix DMC-G7 (firmware 2.2): M1 (HUD) + M2 (key selector) + Live LUT.   ./build_g7.sh
# Separate from build.sh on purpose: the GX80 build path is untouched (its outputs stay byte-identical).
# Design and status: tools/g7recover/port/G7-BUILD-PLAN.md.  NOT FLASH-READY: no bootstrap/relocation yet (steps 5-6),
# and the image does not fit the pool-3 block yet (trimming pending). Output: out/g7/nova_g7.elf (linked at 0, with
# relocations kept for the bootstrap), out/g7/nova_g7.sym, a size report and the GX80-address safety scan.
set -e
cd "$(dirname "$0")"
OUT=out/g7; mkdir -p "$OUT"
CF="--target=armv7a-none-eabi -mthumb -mcpu=cortex-a7 -mfloat-abi=soft -O3 -ffreestanding -fno-builtin -nostdlib -fno-pic -mno-unaligned-access -ffunction-sections -fdata-sections -Isdk_g7 -Isdk -Isrc -Wall -Wno-misleading-indentation -Wno-parentheses -Wno-unused-function -DNOVA_FW=22 -DNOVA_LUT_ONLY -DNOVA_G7"
# the LUT_ONLY module set without native.c / pstyle.c (GX80-only firmware integration), plus their G7 stubs
LIST="fw gfx feat looks lut3d cube ui filmdb hud disp ovl lutc i18n lut_only g7_stubs"   # assets: G7 subset below
T=$(mktemp -d -p .)
for f in $LIST; do X=""; case $f in fw|feat|i18n) X="-DNOVA_NO_S9";; esac
  clang $CF $X -c src/$f.c -o $T/$f.o & done; wait
clang $CF -c src/tramp.S -o $T/tramp.o
# fonts: only F_XS / F_SM glyph data (tools/g7recover/port/mkassets_g7.py cuts asset_blob)
python3 tools/g7recover/port/mkassets_g7.py src/assets.c $OUT/assets_g7.c
clang $CF -c $OUT/assets_g7.c -o $T/assets.o
ld.lld -T nova_g7.ld --gc-sections --emit-relocs -Map=$OUT/nova_g7.map $T/*.o -o $OUT/nova_g7.elf
llvm-nm -n $OUT/nova_g7.elf > $OUT/nova_g7.sym
python3 tools/g7recover/port/g7scan.py $OUT/nova_g7.elf || { echo "G7 SAFETY SCAN FAILED: a GX80-only address is in the G7 image"; rm -rf $T; exit 2; }
rm -rf $T
sym() { v=$(grep " $1\$" $OUT/nova_g7.sym | cut -c1-8); echo $((0x${v:-0})); }
MAIN=$(sym _end); FAR=$(( $(sym __far_end) - $(sym __far_start) )); FARS=$(( $(sym __fars_end) - $(sym __fars_start) ))
echo "G7 blocks: main $MAIN B (pool 3, target <= 196608), far $FAR B (pool 4, target <= 65536), scratch $FARS B (pool 11, target <= 61440)"
[ $MAIN -le 196608 ] && [ $FAR -le 65536 ] && [ $FARS -le 61440 ] || { echo "G7: a block is over its pool budget (G7-BUILD-PLAN.md)"; exit 3; }
