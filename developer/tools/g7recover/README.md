# G7 content-key recovery toolkit

Tools to recover the per-model **5-round AES-128-CBC content key** for the Panasonic **Lumix DMC-G7**
(or any other Lumix body in the same UPD family), so its firmware can be decrypted — the unavoidable
first step before NOVA could ever be ported to it.

> **For using NOVA on a G7, go to [Installing on a G7](../../../docs/g7-installation.md).** The port this toolkit was made for
> now works on a real camera: see [PORT-STATUS.md](PORT-STATUS.md). The text below was written before that, when only the
> first step was being worked on.

> **Status: the key is *not* in the firmware file.** It is a constant that lives in the camera's
> program image in RAM at runtime. These tools recover it from your **own G7 over USB**, read-only,
> then decrypt the stock firmware you already have. This is exactly the method used to key the GX80
> and the G80/G81/G85 (NOVA PR #37; iampaulc/open-camera-firmware). It needs the physical camera.
>
> Recovering the key is **gate 1 of 3**. Flashing modified firmware is still blocked by ECDSA P-256
> signing (gate 2), and NOVA's actual camera code is 100% GX80-address-specific — a real port means
> re-deriving the whole address map, hooks and patches for the G7 (gate 3). This toolkit does gate 1,
> plus one read-first feasibility check for gate 2 (`write_probe.py`).

### Gate 2 in one paragraph

NOVA defeats the ECDSA check on the GX80 by swapping the firmware's verification **public key** in live
RAM (16-bit writes, opcode `0x9c`) with its own, so the unchanged verifier accepts a package signed with
the project's private key; the first flashed package bakes that key into flash permanently. The signing
math transfers to the G7 for free (same UPD container: 64-byte sig at `0x220`, extent `0x2a0..`, `gx80_sign.py`
already does P-256). What's **unknown** is (a) the G7's verify-key address — needs the decrypted program from
gate 1 — and (b) whether the G7 dispatcher accepts the `0x9c` **write** opcode at all. `write_probe.py` settles
(b) safely, read-first, before any of the gate-1/RE work is spent.

## What's here

| File | Camera needed? | What it does |
|---|---|---|
| `fwinfo.py` | no | Parse the stock UPD firmware; list partitions, flags, IVs, stored SHA-256. |
| `ramdump.py` | **yes** | **Read-only** RAM dump over the service interface `04da:2370` (opcode `0x5c`). Resumable. Never writes. |
| `keyfind.py` | no | Slide a 16-byte window over the RAM dump; decrypt-test each against the firmware file's `program` SHA-256. A match **is** the key. |
| `fwdecrypt.py` | no | Decrypt every partition with the recovered key and verify each SHA-256. |
| `write_probe.py` | **yes** | **Gate 2 probe.** Reversible **no-op** test of the `0x9c` write opcode: does the service dispatcher accept writes at all? Writes back only the value it just read; cannot change state. |
| `_common.py` | — | Shared helpers; reuses the installer's proven `aes5.py` codec and UPD parser. |

Everything is pure-Python stdlib except `ramdump.py`, which needs `libusb-1.0` (the same library the
NOVA installer carries). The offline tools reuse `installer/gx80inst/aes5.py` and
`installer/gx80inst/rebuild.py`, so run them from inside the repo.

## The workflow

```
# 0. Inspect the firmware you downloaded (no camera):
python3 fwinfo.py /path/to/G7___V22.bin

# 1. Put the G7 in temporary service mode, connect USB, confirm the interface appears:
python3 ramdump.py --probe
#    (and optionally locate the program image in RAM:)
python3 ramdump.py --find-program

# 2. Dump the program RAM region (read-only, resumable):
python3 ramdump.py --range 0x20000 0x400000 --out g7_ram.bin

# 3. Find the key in the dump, using the firmware file as the oracle:
python3 keyfind.py --firmware /path/to/G7___V22.bin --dump g7_ram.bin

# 4. Decrypt the firmware with the recovered key:
python3 fwdecrypt.py --firmware /path/to/G7___V22.bin --key <32-hex> --out decrypted_g7/
```

`keyfind.py --selftest` and `fwdecrypt.py` (wrong-key path) can be run **now**, without a camera, to
confirm the pipeline works; `keyfind`'s self-test plants a key in a synthetic image and recovers it.

## Two things we don't yet know for the G7 (and how the tools cope)

The DMC-G7 has **not** been documented by the Lumix RE community, unlike the GX80/G80/G97. So:

1. **Service-mode button combo — strong candidate identified.** The combo that exposes `04da:2370` on
   the G7 isn't documented for USB, but the published **shutter-count** procedure enters the camera's
   hidden service state with a power-on combo that is the sibling of the GX80's (which exposes USB):

   > Put a photo on the card and take a shot → power **OFF** → single-shot mode → hold
   > **DISPLAY + AF/AE LOCK + RIGHT CURSOR** while turning the camera **ON**.

   That power-on step is very likely the USB door. **Stop there** — do *not* continue into the shutter-count
   steps (AF/AE LOCK + MENU/SET + LEFT), which lead to an on-screen menu, not USB. The screen may stay
   **blank** in USB service mode (normal). Plug into the computer and run `ramdump.py --probe` to confirm.
   If it doesn't appear, try the GX80 variant *PLAYBACK + AF/AE LOCK + RIGHT*. (The "Panasonic DMC-G7/G70
   Series SM" service manual may name the exact combo.) Avoid the deeper *alignment* service menu.

2. **Where the program is mapped in RAM.** `keyfind` doesn't need the key's address (the firmware SHA-256
   is the oracle), but `ramdump` needs to know *which* RAM region to capture. On the GX80 the program is
   linked at `0x00020000`; the G7 is likely similar but unconfirmed. `--find-program` reads a few
   plausible bases and flags any that begin with an ARM reset vector (`ldr pc, …`), which marks the live
   decrypted program. Start the dump there and capture a few MB — the key is a 16-byte constant inside it.

## Safety

- `ramdump.py` is **read-only**: it issues only the `0x5c` read opcode and never the `0x9c` write opcode,
  so it cannot change the camera. RAM is cleared at power-off regardless.
- Reading an **unmapped** address can wedge the service dispatcher; `--find-program` stops on the first
  error, and you should only `--range`-dump from a base `--find-program` confirmed. Pull the battery
  ~5 s to reset the camera, then resume (`ramdump` continues from the existing output file).
- The on-screen **alignment "service menu"** (ROM BACKUP, custom data) is a *different* thing and can set
  a service flag / overwrite per-body calibration. These tools do **not** use it; don't go into it.
- Decryption only. Nothing here signs or flashes anything.
