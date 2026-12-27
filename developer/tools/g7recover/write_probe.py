#!/usr/bin/env python3
"""Reversible no-op test of the service WRITE opcode (0x9c) on a Lumix body (e.g. DMC-G7).

Gate 2 of a NOVA port (defeating the ECDSA update check) needs a USB RAM-write primitive: the
GX80 bootstrap swaps the firmware's verification public key in live RAM with 16-bit writes
(opcode 0x9c, gx80_policy_probe.write_word). This tool answers ONE question, read-first and
without changing anything:

    does this camera's service dispatcher accept the 0x9c write opcode?

It is a NO-OP by construction: it reads a halfword, then writes back THE SAME value it just read,
then reads again and requires the value to be unchanged. There is no way to make it write a
different value -- so it cannot alter camera state even if the write opcode works. RAM is cleared
at power-off regardless.

Guards (stops on any of these):
  * reads the target twice first; refuses if the two reads differ (a volatile/live location, where
    a "no-op" write would be meaningless or unsafe to interpret);
  * refuses unless the post-write readback exactly equals the original value;
  * requires the exact write ACK the GX80 dispatcher returns.

CHOOSE THE ADDRESS CAREFULLY. Use a plain-RAM address from the region you already dumped for
keyfind (ordinary program .data), NEVER a hardware/MMIO register: some registers act on ANY write,
so a same-value write there would not be a true no-op. When in doubt, pick an address whose dumped
bytes look like stable code/constants.

    python3 write_probe.py --addr 0x00020000 --dry-run     # reads only; rehearse, confirm 0x9b read works
    python3 write_probe.py --addr 0x00020000               # the real no-op write test

--addr is a RAM address; the service base 0x80000000 is added internally (same convention as ramdump.py).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path


def _add_project_to_path() -> None:
    here = Path(__file__).resolve()
    for parent in here.parents:
        proj = parent / "installer" / "project"
        if (proj / "gx80_policy_probe.py").exists():
            if str(proj) not in sys.path:
                sys.path.insert(0, str(proj))
            return
    raise RuntimeError("could not locate installer/project/gx80_policy_probe.py in the repository")


SERVICE = 0x80000000


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--addr", required=True, type=lambda s: int(s, 0),
                    help="RAM address (even/halfword-aligned) of a PLAIN-RAM location to test")
    ap.add_argument("--dry-run", action="store_true",
                    help="read-only rehearsal: do the reads and volatility check, but never write")
    ap.add_argument("--vid", type=lambda s: int(s, 0), default=0x04DA)
    ap.add_argument("--pid", type=lambda s: int(s, 0), default=0x2370)
    a = ap.parse_args()

    if a.addr % 2:
        ap.error("--addr must be halfword-aligned (even)")
    service_addr = SERVICE + a.addr

    _add_project_to_path()
    import gx80_usb_probe as probe          # noqa: E402  (read-only transport / enumerate)
    import gx80_policy_probe as pol          # noqa: E402  (0x9b read_word / 0x9c write_word)

    usb = probe.LibUSB()
    try:
        try:
            usb.open(a.vid, a.pid)
        except Exception as e:
            print(f"could not open {a.vid:04x}:{a.pid:04x}: {e}", file=sys.stderr)
            print("Is the camera in service mode? (ramdump.py --probe)", file=sys.stderr)
            return 1

        print(f"target: RAM {a.addr:#010x}  (service {service_addr:#010x})")

        # 1. Read twice with the 0x9b halfword-read op; both must succeed and agree.
        try:
            v1 = pol.read_word(usb, service_addr)
            v2 = pol.read_word(usb, service_addr)
        except Exception as e:
            print(f"0x9b halfword READ failed: {e}")
            print("Verdict: the halfword read opcode (0x9b) is not answering here; try another address, "
                  "or confirm service mode. (Block reads use a different op, 0x5c -- see ramdump.py.)")
            return 2
        print(f"read #1 (0x9b): {v1:#06x}")
        print(f"read #2 (0x9b): {v2:#06x}")
        if v1 != v2:
            print("STOP: the two reads differ -> this location is volatile/live. Pick a stable plain-RAM "
                  "address (e.g. from your keyfind dump); nothing was written.")
            return 3

        if a.dry_run:
            print("\n[dry-run] reads OK and stable; no write attempted.")
            print("0x9b halfword read: SUPPORTED.  Re-run without --dry-run to test the 0x9c write op.")
            return 0

        # 2. No-op write: write back EXACTLY v1. This cannot change state.
        print(f"\nno-op write (0x9c): writing back the same value {v1:#06x} ...")
        try:
            pol.write_word(usb, service_addr, v1)     # raises unless the exact write ACK comes back
        except Exception as e:
            print(f"0x9c WRITE not acknowledged: {e}")
            print("\nVERDICT: the service dispatcher did NOT accept the write opcode here.")
            print("  -> The GX80-style live public-key swap (gate 2) will not work by this route on this camera/")
            print("     address. A different flashing path (bootloader update-policy flag, or hardware) would be")
            print("     needed. (Nothing was written; the ACK was absent.)")
            return 4

        # 3. Read back; must be unchanged (it was a same-value write).
        after = pol.read_word(usb, service_addr)
        print(f"readback (0x9b): {after:#06x}")
        if after != v1:
            print("\nWARNING: readback differs from the original value! This should be impossible for a "
                  f"same-value write ({v1:#06x} -> {after:#06x}). Treat this address as unsafe. Power-cycle "
                  "the camera to clear RAM.")
            return 5

        print("\nVERDICT: the service dispatcher ACKed the 0x9c write and the value is unchanged (true no-op).")
        print("  -> The write primitive gate 2 depends on IS available on this camera. The GX80-style live")
        print("     public-key swap is feasible here, once the G7 verifier/key address is known (needs the")
        print("     decrypted program from gate 1). Nothing was changed on the camera.")
        return 0
    finally:
        usb.close()


if __name__ == "__main__":
    raise SystemExit(main())
