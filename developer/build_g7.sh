#!/bin/sh
# Build NOVA for the Lumix DMC-G7 (firmware 2.2): M1 (HUD) + M2 (key selector) + Live LUT.   ./build_g7.sh
# Separate from build.sh on purpose: the GX80 build path is untouched (its outputs stay byte-identical).
# Design and status: tools/g7recover/port/G7-BUILD-PLAN.md.  NOT FLASH-READY: no bootstrap/relocation yet (steps 5-6),
# and the image does not fit the pool-3 block yet (trimming pending). Output: out/g7/nova_g7.elf (linked at 0, with
# relocations kept for the bootstrap), out/g7/nova_g7.sym, a size report and the GX80-address safety scan.
set -e
cd "$(dirname "$0")"
STAGE=${STAGE:-3}                                    # HW-TEST-PLAN.md: 1 Live LUT, 2 + HUD, 3 + key selector (full)
OUT=out/g7/stage$STAGE; mkdir -p "$OUT"
CF="--target=armv7a-none-eabi -mthumb -mcpu=cortex-a7 -mfloat-abi=soft -O3 -ffreestanding -fno-builtin -nostdlib -fno-pic -mno-movt -mno-unaligned-access -ffunction-sections -fdata-sections -Isdk_g7 -Isdk -Isrc -Wall -Wno-misleading-indentation -Wno-parentheses -Wno-unused-function -DNOVA_FW=22 -DNOVA_LUT_ONLY -DNOVA_G7 -DNOVA_G7_STAGE=$STAGE"
BRUP=${BRUP:-0}; [ "$BRUP" = 1 ] && CF="$CF -DNOVA_G7_BRUP" && echo "G7 NOVA: bring-up tracer ON (writes a:\\BRUP.TXT, last char = furthest nova_bringup step)"
# the LUT_ONLY module set without native.c / pstyle.c (GX80-only firmware integration), plus their G7 stubs
LIST="fw gfx feat looks lut3d cube ui filmdb hud disp ovl lutc i18n lut_only g7_stubs"   # assets: G7 subset below
T=$(mktemp -d -p .)
for f in $LIST; do X=""; case $f in fw|feat|i18n) X="-DNOVA_NO_S9";; esac
  clang $CF $X -c src/$f.c -o $T/$f.o & done; wait
clang $CF -c src/tramp.S -o $T/tramp.o
# fonts: only F_XS / F_SM glyph data (tools/g7recover/port/mkassets_g7.py cuts asset_blob)
python3 tools/g7recover/port/mkassets_g7.py src/assets.c $OUT/assets_g7.c
clang $CF -c $OUT/assets_g7.c -o $T/assets.o
ld.lld -T nova_g7.ld --gc-sections --emit-relocs -Map=$OUT/nova_g7.map $(ls $T/*.o | LC_ALL=C sort) -o $OUT/nova_g7.elf   # fixed (C locale) order: verify_reloc.py relinks in the same order
llvm-nm -n $OUT/nova_g7.elf > $OUT/nova_g7.sym
python3 tools/g7recover/port/g7scan.py $OUT/nova_g7.elf || { echo "G7 SAFETY SCAN FAILED: a GX80-only address is in the G7 image"; rm -rf $T; exit 2; }
rm -rf $OUT/obj; mv $T $OUT/obj                      # objects kept for the relocation check (verify_reloc.py)
sym() { v=$(grep " $1\$" $OUT/nova_g7.sym | cut -c1-8); echo $((0x${v:-0})); }
MAIN=$(sym _end); FAR=$(( $(sym __far_end) - $(sym __far_start) )); FARS=$(( $(sym __fars_end) - $(sym __fars_start) ))
echo "G7 blocks: main $MAIN B (pool 3, target <= 196608), far $FAR B (pool 4, target <= 65536), scratch $FARS B (pool 11, target <= 61440)"
[ $MAIN -le 196608 ] && [ $FAR -le 65536 ] && [ $FARS -le 61440 ] || { echo "G7: a block is over its pool budget (G7-BUILD-PLAN.md)"; exit 3; }
# relocation table + proof (relink at three realistic pool addresses, must be byte-identical)
python3 tools/g7recover/port/mkreloc.py $OUT/nova_g7.elf $OUT/NOVAG7.BIN || { echo "G7: mkreloc refused"; exit 4; }
python3 tools/g7recover/port/verify_reloc.py $OUT || { echo "G7: relocation check FAILED"; exit 5; }
# the bootstrap (a:\GX80LDR.BIN for the SD loader at 0x3c800): restores sites, loads + relocates NOVAG7.BIN
B=tools/g7recover/boot
BF="--target=armv7a-none-eabi -mthumb -mcpu=cortex-a7 -mfloat-abi=soft -Os -ffreestanding -fno-builtin -nostdlib -fno-pic -mno-unaligned-access -ffunction-sections -fdata-sections -Isdk -Isrc -Wall -Wno-unused-function"
DIAG=${DIAG:-0}; [ "$DIAG" = 1 ] && BF="$BF -DG7BOOT_DIAG" && echo "G7 bootstrap: DIAG build (staged G7BOOT.LOG markers, no restore_sites / load)"
clang $BF -c $B/g7boot.c -o $OUT/g7boot.o && clang $BF -c $B/g7boot_s.S -o $OUT/g7boot_s.o
ld.lld -T $B/g7boot.ld --gc-sections $OUT/g7boot.o $OUT/g7boot_s.o -o $OUT/g7boot.elf
llvm-objcopy -O binary --only-section=.hdr --only-section=.text --only-section=.data $OUT/g7boot.elf $OUT/GX80LDR.BIN
llvm-nm -n $OUT/g7boot.elf > $OUT/g7boot.sym
python3 tools/g7recover/port/g7scan.py $OUT/g7boot.elf || { echo "G7: bootstrap safety scan FAILED"; exit 6; }
echo "G7 bootstrap: GX80LDR.BIN $(stat -c %s $OUT/GX80LDR.BIN) B (loader window 10240), _end 0x$(grep ' _end$' $OUT/g7boot.sym | cut -c1-8) (limit 0003ef00)"
if [ "$DIAG" = 1 ]; then echo "G7 bootstrap emulation: SKIPPED (DIAG build)";
elif python3 -c "import unicorn" 2>/dev/null; then   # emulate the bootstrap: normal boot, warm restart, bad file, full pool, no file
  python3 $B/emu_g7boot.py $OUT | tail -1 | grep -q "ALL PASS" || { python3 $B/emu_g7boot.py $OUT; echo "G7: bootstrap emulation FAILED"; exit 7; }
  echo "G7 bootstrap emulation: ALL PASS"
else echo "G7: unicorn not installed: bootstrap emulation SKIPPED"; fi
echo "G7 stage $STAGE: card files $OUT/GX80LDR.BIN + $OUT/NOVAG7.BIN -- NOT FLASH-TESTED; hardware steps only with the owner's go-ahead"
