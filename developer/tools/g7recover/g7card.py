#!/usr/bin/env python3
"""Prepare an SD card for a G7 NOVA hardware-test step (HW-TEST-PLAN.md). Stdlib only, no camera.

The G7's flashed SD-loader looks for `a:\\GX80LDR.BIN` (the bootstrap "starter", loaded to 0x3c800); the bootstrap
then reads `a:\\NOVAG7.BIN` (NOVA). This tool stages exactly the files each test step needs, with the card-safety the
installer learned the hard way: each file is written to a temp name, fsynced, renamed, and the directory fsynced, then
read back and its SHA-256 checked. A card is recognised by its DCIM folder (use --force for any other folder).

Modes (match HW-TEST-PLAN.md):
  clean       remove NOVA's files from the card root (-> Step 1: loader install, NO NOVA files -> boots stock on any
              failure). Existing NOVA files are moved to NOVA-removed/<time>/, never deleted.
  bootstrap   GX80LDR.BIN only, no NOVAG7.BIN            (-> Step 2: bootstrap alone; G7BOOT.LOG should say "why 1")
  corrupt     GX80LDR.BIN + a deliberately corrupted NOVAG7.BIN (-> Step 2: checksum-refuse; G7BOOT.LOG "why 8")
  stage1/2/3  GX80LDR.BIN + the stage's NOVAG7.BIN       (-> Steps 3/4/5: Live LUT / +HUD / +key selector)

Usage:
  python3 g7card.py stage1 /run/media/me/LUMIX
  python3 g7card.py clean   /run/media/me/LUMIX
  python3 g7card.py stage3 E:\\ --force
Binaries come from developer/out/g7/stage<n>/ (run `STAGE=n sh build_g7.sh` first). Read-only to the camera; this
only writes the SD card. After it finishes, eject the card safely before putting it in the camera.
"""
import argparse
import hashlib
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve()
DEV = HERE.parents[2]                                    # .../nova/developer
OUT = DEV / "out/g7"
STARTER = "GX80LDR.BIN"
NOVA = "NOVAG7.BIN"
# every name NOVA / the loader may leave on the card root (moved aside by `clean`, never deleted)
NOVA_FILES = [STARTER, NOVA, "NOVA.CFG", "NOVA.RUN", "G7BOOT.LOG", "NOVALUTS.BIN", "NOVALANG.BIN"]
REMOVED_DIR = "NOVA-removed"


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def fsync_dir(d: Path) -> None:
    try:
        fd = os.open(str(d), os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    except OSError:
        pass                                            # some platforms can't fsync a directory; the file fsync stands


def write_file(dst: Path, data: bytes) -> None:
    """Write so the file survives taking the card out: data flushed, rename flushed, directory flushed."""
    tmp = dst.with_name(dst.name + ".g7tmp")
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, dst)
    fsync_dir(dst.parent)
    back = dst.read_bytes()                              # read back from the card and verify
    if sha(back) != sha(data):
        raise SystemExit(f"VERIFY FAILED: {dst.name} read back different from what was written")


def find_ci(card: Path, name: str):
    low = name.lower()
    for p in card.iterdir():
        if p.name.lower() == low:
            return p
    return None


def move_aside(card: Path, names) -> list:
    moved = []
    dest = card / REMOVED_DIR / time.strftime("%Y%m%d-%H%M%S")
    for n in names:
        p = find_ci(card, n)
        if p and p.is_file():
            dest.mkdir(parents=True, exist_ok=True)
            os.replace(str(p), str(dest / p.name))
            moved.append(p.name)
    if moved:
        fsync_dir(dest)
        fsync_dir(card)
    return moved


def stage_files(stage: str):
    """(GX80LDR.BIN bytes, NOVAG7.BIN bytes or None, corrupt?) for the mode."""
    if stage == "clean":
        return None, None, False
    d = OUT / ("stage1" if stage in ("bootstrap", "corrupt") else stage)
    sp = d / STARTER
    if not sp.is_file():
        raise SystemExit(f"{sp} not found - run `cd developer && STAGE=n sh build_g7.sh` first")
    starter = sp.read_bytes()
    if stage == "bootstrap":
        return starter, None, False
    if stage == "corrupt":
        nb = (OUT / "stage1" / NOVA).read_bytes()
        bad = bytearray(nb)
        bad[len(bad) // 2] ^= 0xFF                       # flip a byte so the bootstrap's checksum refuses it (why 8)
        return starter, bytes(bad), True
    nb = (d / NOVA).read_bytes()
    return starter, nb, False


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("mode", choices=["clean", "bootstrap", "corrupt", "stage1", "stage2", "stage3"])
    ap.add_argument("card", help="the SD card's mount point / drive")
    ap.add_argument("--force", action="store_true", help="write even if the folder has no DCIM folder")
    a = ap.parse_args()
    card = Path(a.card)
    if not card.is_dir():
        raise SystemExit(f"{card} is not a folder")
    if find_ci(card, "DCIM") is None and not a.force:
        raise SystemExit(f"{card} has no DCIM folder - is this really the camera's SD card? Use --force to override.")

    moved = move_aside(card, NOVA_FILES)                 # every mode starts from a clean root (files kept in NOVA-removed/)
    if moved:
        print(f"moved aside (kept in {REMOVED_DIR}/): {', '.join(moved)}")

    starter, nova, corrupt = stage_files(a.mode)
    if starter is None:
        print(f"clean: no NOVA files on the card root. The firmware SD-loader finds nothing and boots stock.")
    else:
        write_file(card / STARTER, starter)
        print(f"wrote {STARTER}  {len(starter)} B  sha256 {sha(starter)}")
        if nova is not None:
            write_file(card / NOVA, nova)
            tag = "  (DELIBERATELY CORRUPTED: the bootstrap must refuse it, G7BOOT.LOG why 8)" if corrupt else ""
            print(f"wrote {NOVA}  {len(nova)} B  sha256 {sha(nova)}{tag}")
        else:
            print(f"(no {NOVA}: the bootstrap should log 'why 1' = no NOVA file, and the camera boots stock)")
    try:
        os.sync()
    except AttributeError:
        pass
    print("\nDone. Eject the card safely before putting it in the camera.")
    print("After booting the camera, read a:\\G7BOOT.LOG back from the card to see the bootstrap's result.")


if __name__ == "__main__":
    main()
