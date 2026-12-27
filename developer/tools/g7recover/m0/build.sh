#!/bin/sh
# Build the G7 M0 sizing prototype -> out/M0.BIN, out/m0.sym. SIZING ONLY, NOT FLASH-READY.
set -e
cd "$(dirname "$0")"; D=../../..
mkdir -p out
CF="--target=armv7a-none-eabi -mthumb -mcpu=cortex-a7 -mfloat-abi=soft -Os -ffreestanding -fno-builtin -nostdlib -fno-pic -mno-unaligned-access -ffunction-sections -fdata-sections -I$D/sdk -I$D/src -Wall -Wno-unused-function"
clang $CF -c m0.c -o out/m0.o
clang $CF -c $D/src/lut3d.c -o out/lut3d.o
clang $CF -c m0.S -o out/m0s.o
ld.lld -T m0.ld --gc-sections out/m0.o out/lut3d.o out/m0s.o -o out/m0.elf
llvm-objcopy -O binary --only-section=.hdr --only-section=.text --only-section=.data out/m0.elf out/M0.BIN
llvm-nm -n out/m0.elf > out/m0.sym
F=$(stat -c %s out/M0.BIN); E=$(grep ' _end$' out/m0.sym | cut -c1-8)
echo "M0.BIN $F B; _end 0x$E (load 0x3c800, limit 0x0003f000)"
