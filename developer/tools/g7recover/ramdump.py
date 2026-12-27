#!/usr/bin/env python3
"""READ-ONLY RAM dump over the Lumix service USB interface (04da:2370), for key recovery.

This reuses the NOVA installer's proven, read-only transport (installer/project/gx80_usb_probe.py:
opcode 0x5c, 1 KiB block reads, SERVICE base 0x80000000). It NEVER issues the write opcode (0x9c):
nothing is written to the camera, and RAM is lost at power-off, so this cannot modify the camera.

Prerequisites
  * The camera is in temporary service mode so 04da:2370 is exposed. Strong candidate combo for the
    DMC-G7 (same power-on entry the published shutter-count procedure uses, and the sibling of the GX80's
    PLAYBACK+AF/AE LOCK+RIGHT): put a photo on the card, take a shot, power OFF, single-shot mode, then
    hold  DISPLAY + AF/AE LOCK + RIGHT CURSOR  while turning the camera ON. The screen may stay BLANK in
    USB service mode -- that is normal; do NOT continue into the on-screen counter/alignment menus. Plug
    into the computer at this point and run  --probe  to confirm 04da:2370 appeared.
  * Linux: the udev rule installer/udev/60-gx80-service.rules grants access. Windows: bind WinUSB
    to 04DA:2370 with Zadig.

Usage
  python3 ramdump.py --probe                         # enumerate only; confirm the G7 is in service mode
  python3 ramdump.py --find-program                  # read a few plausible bases, look for program code
  python3 ramdump.py --range 0x20000 0x400000 --out g7_ram.bin   # dump 4 MiB from RAM 0x20000 (resumable)

The dispatcher on some bodies stops answering after ~40 reads per power cycle. This tool retries each
block, and on persistent failure it stops cleanly: pull the battery ~5 s, re-enter service mode, and
run the SAME command again -- it resumes from where the output file left off.
"""
from __future__ import annotations

import argparse
import struct
import sys
import time
from pathlib import Path


def _add_project_to_path() -> None:
    here = Path(__file__).resolve()
    for parent in here.parents:
        proj = parent / "installer" / "project"
        if (proj / "gx80_usb_probe.py").exists():
            if str(proj) not in sys.path:
                sys.path.insert(0, str(proj))
            return
    raise RuntimeError("could not locate installer/project/gx80_usb_probe.py in the repository")


SERVICE = 0x80000000
BLOCK = 1024


def _read_block(usb, mod, service_addr: int, tries: int = 4) -> bytes:
    """One 1 KiB read via opcode 0x5c, with retry/backoff. Returns 1024 bytes."""
    last = None
    for attempt in range(tries):
        try:
            reply = usb.exchange(mod.read_packet(service_addr), 1, 1030, 0.05)
            return mod.check_reply(reply)
        except Exception as e:                       # RuntimeError/ValueError/OSError from the transport
            last = e
            time.sleep(0.15 * (attempt + 1))
    raise RuntimeError(f"read {service_addr:#010x} failed after {tries} tries: {last}")


def _arm_reset_like(block: bytes) -> bool:
    w = struct.unpack_from("<I", block, 0)[0]
    return (w & 0xFFFFF000) == 0xE59FF000 or (w >> 24) == 0xEA


def probe(usb, mod) -> None:
    print("service interface present: yes")
    for i, name in ((1, "manufacturer"), (2, "product"), (3, "serial")):
        try:
            print(f"{name:12s}: {usb.string(i)}")
        except Exception as e:
            print(f"{name:12s}: <{e}>")


def find_program(usb, mod, bases) -> None:
    print("probing plausible program RAM bases (one 1 KiB read each; stops on USB error):")
    for b in bases:
        sa = (SERVICE + b) & ~(BLOCK - 1)
        try:
            blk = _read_block(usb, mod, sa)
        except Exception as e:
            print(f"  {b:#010x}: read failed ({e}) -- stopping (unmapped address can wedge the dispatcher)")
            return
        w = struct.unpack_from("<I", blk, 0)[0]
        flag = "  <-- looks like an ARM reset vector (program base?)" if _arm_reset_like(blk) else ""
        print(f"  RAM {b:#010x}: first16={blk[:16].hex()} word0={w:#010x}{flag}")


def dump(usb, mod, start: int, length: int, out: Path) -> int:
    done = out.stat().st_size if out.exists() else 0
    if done % BLOCK:
        print(f"existing {out} is not a block multiple ({done} bytes); refusing to resume.")
        return 1
    if done >= length:
        print(f"{out} already holds {done:#x} >= {length:#x} bytes; nothing to do.")
        return 0
    if done:
        print(f"resuming: {done:#x} of {length:#x} bytes already in {out}")
    t0 = time.time()
    with out.open("ab") as fh:
        off = done
        blocks = 0
        while off < length:
            sa = SERVICE + start + off
            try:
                blk = _read_block(usb, mod, sa)
            except Exception as e:
                fh.flush()
                print(f"\nstopped at offset {off:#x} ({off:,} bytes dumped): {e}")
                print("The service dispatcher likely stopped answering. Pull the battery ~5 s, re-enter "
                      "service mode, and re-run the SAME command to resume.")
                return 2
            fh.write(blk)
            off += BLOCK
            blocks += 1
            if blocks % 16 == 0 or off >= length:
                fh.flush()
                rate = (off - done) / max(1e-6, time.time() - t0)
                pct = 100.0 * off / length
                print(f"\r  {off:#010x}/{start + length:#010x} ({pct:5.1f}%), "
                      f"{rate/1024:.1f} KiB/s, {blocks} blocks this run", end="", file=sys.stderr, flush=True)
    print(f"\ndone: {length:#x} bytes dumped to {out}")
    print("Next: python3 keyfind.py --firmware <stock-fw> --dump", out)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--vid", type=lambda s: int(s, 0), default=0x04DA)
    ap.add_argument("--pid", type=lambda s: int(s, 0), default=0x2370)
    ap.add_argument("--probe", action="store_true", help="enumerate only, no reads")
    ap.add_argument("--find-program", action="store_true",
                    help="read a few plausible bases and flag any that look like program code")
    ap.add_argument("--bases", default="0x20000,0x0,0x8000,0x40000,0x100000",
                    help="comma-separated RAM bases for --find-program")
    ap.add_argument("--range", nargs=2, type=lambda s: int(s, 0), metavar=("START", "LEN"),
                    help="dump LEN bytes starting at RAM address START (1 KiB aligned)")
    ap.add_argument("--out", help="output file for --range (append-resumable)")
    a = ap.parse_args()

    _add_project_to_path()
    import gx80_usb_probe as mod                      # the installer's read-only transport

    usb = mod.LibUSB()
    try:
        usb.open(a.vid, a.pid)
    except Exception as e:
        print(f"could not open {a.vid:04x}:{a.pid:04x}: {e}", file=sys.stderr)
        print("Is the camera in service mode? Try --probe after each power-on button combo.", file=sys.stderr)
        return 1
    try:
        if a.probe or not (a.find_program or a.range):
            probe(usb, mod)
        if a.find_program:
            find_program(usb, mod, [int(x, 0) for x in a.bases.split(",")])
        if a.range:
            if not a.out:
                ap.error("--range requires --out")
            start, length = a.range
            if start % BLOCK or length % BLOCK:
                ap.error("START and LEN must be 1 KiB (1024) aligned")
            return dump(usb, mod, start, length, Path(a.out))
        return 0
    finally:
        usb.close()


if __name__ == "__main__":
    sys.exit(main())
