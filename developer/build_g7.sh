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
LIST="fw gfx feat looks assets lut3d cube ui filmdb hud disp ovl lutc i18n lut_only g7_stubs"
T=$(mktemp -d -p .)
for f in $LIST; do X=""; case $f in fw|feat|i18n) X="-DNOVA_NO_S9";; esac
  clang $CF $X -c src/$f.c -o $T/$f.o & done; wait
clang $CF -c src/tramp.S -o $T/tramp.o
ld.lld -T nova_g7.ld --gc-sections --emit-relocs $T/*.o -o $OUT/nova_g7.elf
llvm-nm -n $OUT/nova_g7.elf > $OUT/nova_g7.sym
python3 tools/g7recover/port/g7scan.py $OUT/nova_g7.elf || { echo "G7 SAFETY SCAN FAILED: a GX80-only address is in the G7 image"; rm -rf $T; exit 2; }
rm -rf $T
END=$(grep ' _end$' $OUT/nova_g7.sym | cut -c1-8)
echo "G7: _end 0x$END ($((0x$END)) bytes incl. BSS) -- pool-3 block target <= 0x30000 (see G7-BUILD-PLAN.md)"
