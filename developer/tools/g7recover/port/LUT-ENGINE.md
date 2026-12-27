# G7 Live-LUT engine — the apply mechanism, ported at the address level

The user's priority. NOVA applies a Real-Time LUT by hooking the firmware's image pipeline: the firmware
builds a register image (via a getter), NOVA intercepts right before it is pushed to hardware and edits
the 3D-LUT section (`lut3d_apply_packed`). The hook is `p_ip_hook` (fw.c): it patches a `bl <getter>` in
the image-processing task to redirect through NOVA's `ip_tramp` → `ip_edit` → `feat_ip_edit`.

## G7 addresses (all verified against the GX80)
| piece | GX80 (v1.2 / v1.3) | **G7** | how |
|---|---|---|---|
| register-image getter | `0xf7024` | **`0xfd610`** | unique 16-byte prologue match |
| **image-engine hook site** (`bl` getter) | `0xe6842` | **`0xf0812`** | 8/8 identical boot context |
| hook ORIG bytes (the `bl` to replace) | `10 f0 ef fb` | **`0c f0 fd fe`** | read from image |

So the G7 `p_ip_hook` patches `0xf0812` (checks `p_peek16(0xf0812)==0xf00c`, `+2==0xfefd`) to `bl ip_tramp`,
and `ip_tramp` tail-calls `0xfd610` then runs the LUT edit — exactly the GX80 flow with two addresses swapped.

## The register-image LAYOUT transfers (big)
`lut3d.c` writes the 3D-LUT section at image `+0x14e4` (`LUT3D_SEC`) with the WB gains at `+0x10/+0x2e/
+0x44/+0x4c`. Both firmwares were found to contain the WB-gain builder writing those **exact offsets**,
so the G7's image engine uses the **same register-image structure**. Therefore `lut3d.c` / `lutc.c`
(the LUT math and register encoders) should work on the G7 **largely unchanged** — the hardest-looking
part of the LUT port.

## What this means / what remains
The Live-LUT **apply** path is mapped: hook site + getter + register layout. To make it run:
1. A G7 build of `p_ip_hook` using `0xf0812` / `0xfd610` and the ORIG bytes above (trivial given the above).
2. LUT data load: `NOVALUTS.BIN` / `.cube` via the fs functions (already in `sdk/g7.h`).
3. Still to verify (likely transfer, same layout): the hardware writers (`0xe7940`-family) and the custom-
   table signature check (`0x2ff504`) — NOVA doesn't call these but relies on them reading the section.
4. A minimal selector UI (Fn button + HUD), per SLIM-BUILD.md.
5. The image-engine hook runs on two cores at once — the GX80 handles this (idempotent, serial guard);
   same code applies.

This is the core of the user's Live-LUT feature, de-risked: the apply mechanism and register layout both
transfer, with only addresses changed.

## Firmware state the apply path needs (see STATE-PORT.md)
`fw.c` reads camera state through `gx80_state.h`. For a `NOVA_LUT_ONLY` build this reduces to **2 RAM
anchors** — `st_ui_app` (`0x01d6dbd4`, ==1 on the shooting screen) and the memmode variable
(`0x03c5b1f4`, ==`0x18` in live-view) — which together gate "safe to install the image-engine hook"
(`fw.c:440`, `:287`). Everything else is stubbable: `st_recording`→0, `st_card_present`→1,
`st_rtc_get`→no-op, and the whole exposure row (`p_state_text` cases 0–4) is dead because `ui.c` only
ever calls it with `what=5`. The 2 anchors are RAM *variables*, not code, so they can't be matched by
signature; they're resolved by read-only RAM-dump diffing with `statefind.py` (next hardware session).
