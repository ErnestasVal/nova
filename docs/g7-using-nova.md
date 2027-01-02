# Using NOVA on a Lumix G7

[Home](../README.md) · [Installing on a G7](g7-installation.md) · **Using NOVA on a G7**

> [!CAUTION]
> **Only for the Panasonic Lumix DMC-G7.** This is a [vibecoded port](../README.md), tested on one real G7. The
> [original NOVA](https://github.com/frxncyyy/nova) for the GX80 works differently and has many more features.

## Starting

Switch the camera on with the NOVA card in it. "NOVA ready" appears for a moment in live view.

**The first time, no LUT is selected**, so nothing else shows until you choose one.

## Changing the LUT

**Hold Fn1 for about half a second** in live view. Each hold moves to the next LUT:

1. the two built-in tables, `V-Log L V-Gamut` and `V-Log L lift`
2. your own LUTs from the card
3. "LUT off", and then it starts again

The name of the active LUT is shown on the rear screen. Showing it in the viewfinder is not supported.

| You do this | This happens |
|---|---|
| Hold Fn1 in live view | Next LUT |
| Press Fn1 briefly | Its normal function. It reacts when you let go, not when you press |
| Press Fn1 in a menu, in playback or while recording | Its normal function. NOVA leaves it alone |
| Press the shutter while holding Fn1 | The camera gets both buttons, and the LUT doesn't change |
| Hold Fn1 within about 2 seconds after a recording | "LUT: try again". Wait a moment |

NOVA remembers your choice after a restart. Leave the LUT on for about 5 seconds so that it gets saved.

## Adding your own LUTs

1. Make a folder called `LUTS` at the top level of the SD card.
2. Copy your `.cube` files into it.
3. Rename each one to **at most 8 letters or numbers, ending in `.CUB`**, for example `WARM.CUB`.
4. Restart the camera with the card in it.

Good to know:

- They must be **3D** LUTs. A file NOVA can't read is skipped.
- Up to 32 files are listed.
- LUTs are applied on top of the camera's normal picture. The G7 build has no V-Log picture style, so use LUTs made for
  normal (Rec.709) footage. LUTs made for V-Log, including the two built-in ones, may look too strong.
- Opacity can't be changed. LUTs are always at full strength.

## Files on the card

| File | What it is |
|---|---|
| `GX80LDR.BIN` | The G7 starter. Not the same as the original NOVA's file of that name |
| `NOVAG7.BIN` | NOVA for the G7 |
| `LUTS` | Your own LUTs |
| `NOVA.CFG` | Your settings, written by NOVA |
| `NOVA.RUN` | Whether the last start finished. `ready` means it did |

## Starting without NOVA

- **Take the card out.** This always works.
- If a start doesn't finish, NOVA should skip itself on the next one.
- Holding **DISP** while switching on should also skip it.

The last two are built in but haven't been confirmed on a G7.

## What isn't there

There is no NOVA menu, film simulations, grain, video modes, webcam or any other feature of the original. See
[the comparison](../README.md#how-this-differs-from-the-original-nova).

## Problems

- **Nothing appears at start:** check that `GX80LDR.BIN` and `NOVAG7.BIN` are at the top level of the card, next to `DCIM`,
  and that you are in live view. If both are there, hold Fn1, because with no LUT selected the screen stays empty.
- **A LUT is missing from the list:** check the file name. It needs at most 8 characters and the ending `.CUB`.
- **The name disappears for a moment:** NOVA hides it when the camera shows something in the same place.
- **The camera hangs:** take the battery and the card out, then switch it on without the card. Please report it on
  [this fork](https://github.com/ErnestasVal/nova) and say what you were doing.
