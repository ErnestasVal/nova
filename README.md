<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/logo-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="docs/images/logo-light.svg">
    <img alt="NOVA" src="docs/images/logo-light.svg" width="420">
  </picture>
</p>

<h1 align="center">NOVA for the Lumix G7</h1>

<h3 align="center">An unofficial fork that brings NOVA's Live LUTs to the Panasonic Lumix DMC-G7</h3>

<p align="center">
  <img alt="Camera: DMC-G7 only" src="https://img.shields.io/badge/camera-DMC--G7%20ONLY-d32f2f?style=flat-square">
  <img alt="Firmware 2.2" src="https://img.shields.io/badge/firmware-2.2%20only-555?style=flat-square">
  <img alt="Port: vibecoded" src="https://img.shields.io/badge/port-vibecoded-8e44ad?style=flat-square">
  <img alt="Tested on a real G7" src="https://img.shields.io/badge/tested%20on-a%20real%20G7-2e7d32?style=flat-square">
  <img alt="Licence: MIT + Commons Clause (not for sale)" src="https://img.shields.io/badge/licence-MIT%20%2B%20Commons%20Clause-blue?style=flat-square">
</p>

<p align="center">
  <a href="docs/g7-installation.md"><b>Install on a G7</b></a> ·
  <a href="docs/g7-using-nova.md"><b>Use it</b></a> ·
  <a href="#how-this-differs-from-the-original-nova"><b>Differences</b></a> ·
  <a href="#what-has-been-tested"><b>What is tested</b></a> ·
  <a href="https://github.com/frxncyyy/nova"><b>Original NOVA</b></a>
</p>

---

> [!CAUTION]
> ## This fork is ONLY for the Panasonic Lumix DMC-G7
>
> It needs a **DMC-G7** with firmware **2.2**. **Do not use it on any other camera.**
>
> Have a **GX80, GX85 or GX7 Mark II**? You want the original: **[frxncyyy/nova](https://github.com/frxncyyy/nova)**.
>
> **Never mix the two.** Don't put the original's card files in a G7, or this fork's card files in a GX80. Both use the
> file name `GX80LDR.BIN`, but the code inside is for one camera only.

> [!WARNING]
> ## The G7 port is vibecoded
>
> The port was written by AI (Claude), directed and tested by this fork's owner. No firmware engineer has reviewed it.
>
> **It has been tested on actual hardware, and it works**: the features listed below run on the owner's own DMC-G7. That
> is **one camera**, so read [what has been tested](#what-has-been-tested) before you decide. Installing it rewrites your
> camera's firmware. You do that at your own risk.

## What it does

NOVA is a free add-on that the camera loads from the SD card. On the G7, this port gives you:

- **Live LUTs**: a 3D LUT applied by the camera's own image engine, visible in live view.
- **Your own `.cube` files** from the SD card, plus two built-in V-Log tables.
- **A button to switch LUT**: hold **Fn1** for half a second. A short press keeps its normal function.
- **The LUT's name on the screen**, placed where the camera's own display leaves room.
- **Your choice is remembered** after a restart.

Take the card out and the camera starts without NOVA.

## How this differs from the original NOVA

This is a much smaller program than the original. It is a port of the Live LUT part, **not** of the whole of NOVA.

| | [Original NOVA](https://github.com/frxncyyy/nova) | This fork |
|---|---|---|
| **Cameras** | DMC-GX80, GX85, GX7 Mark II | **DMC-G7 only** |
| **Firmware** | 1.2 and 1.3 | **2.2 only** |
| **How it was made** | By frxncyyy | G7 port vibecoded with AI on top of frxncyyy's work |
| **Tested on** | The author's GX80 | The fork owner's G7 |
| **Ready-made downloads** | Yes | **No**, you build it yourself |
| **Installer app** | Windows, macOS, Linux | Run from the source code in a terminal |
| **Remove NOVA (back to Panasonic's firmware)** | Yes, tested | **Not working yet**, see [below](#safety-and-limitations) |
| Live LUTs from `.cube` files | Yes | **Yes** |
| LUT name on the screen | Yes | **Yes** |
| Switching LUT | In NOVA's menu | **Hold Fn1** |
| Built-in LUTs | 300+ | 2 |
| LUT opacity, V-Log L base | Yes | No |
| Film simulations, grain, tone and colour tools | Yes | No |
| V-Log L, Cinelike D / V, L.Monochrome D | Yes | No |
| Open gate, 4K 24p, higher bitrates, no 29:59 limit | Yes | No |
| NOVA touch menu, S9-style menu, camera theme | Yes | No |
| Exposure and Fn button tools | Yes | No |
| USB webcam | Yes | No |
| Languages | English and nine others | English |

### What changed in the code

- **New camera addresses.** NOVA hooks into exact places in the firmware. All of those had to be found again for the G7:
  [`g7_addr.h`](developer/src/g7_addr.h), [`g7_state.h`](developer/src/g7_state.h).
- **A new starter and a new place in memory.** The G7 has less free memory in different places, so a small starter loads
  NOVA into a free area and adjusts its addresses: [`boot/`](developer/tools/g7recover/boot).
- **A slim build.** Only the Live LUT parts are built: [`build_g7.sh`](developer/build_g7.sh).
- **A different button and screen layout**, made for the G7's keys and live view.
- **G7 support in the installer**, with a different order of steps because of how the G7 handles USB.

The changes to NOVA's shared camera code are switched on only for the G7 build, so the GX80 code stays in this repository
as the original made it. That doesn't make this fork a GX80 release: GX80 owners should use the original.

## What has been tested

"Works" means the fork's owner saw it work on their own DMC-G7 with firmware 2.2.

| | Status |
|---|---|
| Installing the SD loader | Works |
| NOVA starting from the card | Works |
| LUT applied in live view | Works |
| LUT name on the screen | Works |
| Holding Fn1 to change LUT | Works |
| `.cube` files from the card | Works |
| LUT remembered after a restart | Works |
| A long session of mixed use (soak test) | **Not done yet** |
| Removing NOVA and going back to Panasonic's firmware | **Not tested, and the guided steps don't suit the G7 yet** |
| Another G7, or other regions | **Not tested** |
| Holding DISP to skip NOVA, skipping after a failed start | Built in, not confirmed on the camera |

The build is also checked on a computer each time: it is scanned for leftover GX80 addresses, its
memory use is checked, and the starter runs in an emulator. Details:
[HW-TEST-PLAN.md](developer/tools/g7recover/HW-TEST-PLAN.md).

## Getting started

1. **Install the loader, once**: [docs/g7-installation.md](docs/g7-installation.md). This is the risky part, so read the
   whole page first.
2. **Build NOVA and put it on the SD card**: the same page explains how.
3. **Use it**: [docs/g7-using-nova.md](docs/g7-using-nova.md).

You need to be comfortable with a terminal. There is no ready-made download for the G7.

## Safety and limitations

- **No warranty.** This is an unofficial modification. It is not made, endorsed or supported by Panasonic, and it isn't
  supported by the original NOVA's author either. It may affect your camera's warranty.
- **Installing can brick the camera.** The camera rewrites its firmware twice. If it loses power during that, it may never
  start again.
- **There is no proven way back to Panasonic's firmware on the G7 yet.** The installer's *Remove NOVA* still follows the
  GX80's steps. It asks for the camera's update question while USB is connected, and the G7 doesn't show that question
  while USB is connected. Taking the card out does stop NOVA, but the small loader stays in the camera.
- **No calibration backup.** The original installer saves the camera's factory calibration first. The G7 doesn't allow
  that data to be read over USB, so the step is skipped.
- **The camera will accept files signed with NOVA's public project key.** Anyone can make such a file, so only use files
  you built yourself or trust.
- **After installing, NOVA itself runs in the camera's memory (RAM)**, which is cleared when the camera is switched off.
  It saves its settings on the card.
- **LUTs go on top of the camera's normal picture.** The G7 build has no V-Log picture style, so LUTs made for V-Log may
  look too strong.
- **The LUT name is made for the rear screen**, not for the viewfinder.
- **Check your clips before an important shoot.**

## Documentation

**For the G7 (this fork)**

- [Installing on a G7](docs/g7-installation.md)
- [Using NOVA on a G7](docs/g7-using-nova.md)
- [G7 port: status and where everything is](developer/tools/g7recover/PORT-STATUS.md)
- [G7 hardware test plan and results](developer/tools/g7recover/HW-TEST-PLAN.md)

**For the GX80 (kept from the original, does not apply to the G7)**

The other pages in [`docs/`](docs), [`developer/DEVELOPERS.md`](developer/DEVELOPERS.md),
[`developer/INSTALLER.md`](developer/INSTALLER.md), and the `site/`, `webcam/` and `app/` folders describe the original
NOVA. They are useful for understanding the code. Don't follow their camera instructions with a G7.

## Where to report problems

- **Problems on a G7** belong to this fork: [ErnestasVal/nova](https://github.com/ErnestasVal/nova). Please don't send them
  to the original author.
- **Problems on a GX80, GX85 or GX7 Mark II** belong to the original: [frxncyyy/nova](https://github.com/frxncyyy/nova).

## Credits and licences

**NOVA was created by [frxncyyy](https://github.com/frxncyyy/nova).** The design, the LUT engine, the on-screen display,
the installer and nearly everything this port stands on are their work, given to the community for free. This fork only
adapts a part of it to the G7.

- **NOVA, the installer and this port**: [MIT + Commons Clause](LICENSE). Free to use, change and share, **not for sale**.
  Keep the licence text with any copy you share.
- **NOVA Webcam** (`webcam/`, `tools/release/build_webcam.py`):
  [GNU General Public License v2.0](webcam/licenses/LICENSE.txt).
- **Lumix G9 research**: [lumix-g9-firmware](https://github.com/flwrgirl/lumix-g9-firmware).
- **Film emulation LUTs** in the original: [Film-Luts](https://github.com/YahiaAngelo/Film-Luts) (MIT, Yahia 2024), derived
  from Pat David's film HaldCLUTs (CC BY-SA) as distributed with G'MIC / RawTherapee.
- **Kodak Gold 200, UltraMax 400, CineStill 800T / 50D looks**:
  [t3mujinpack](https://github.com/t3mujinpack/t3mujinpack) (MIT, © 2017 João Almeida).
- **Look recipes**: [caduceus-ep7](https://cakelesscoder.github.io/caduceus-ep7/) (Apache-2.0),
  [mfilm-canon-film-simulation](https://github.com/HNGSeries/mfilm-canon-film-simulation) (see its repository).
- **Fonts**: Barlow (SIL OFL 1.1), Noto Sans (SIL OFL), Material Symbols (Apache-2.0).
- Film and brand names only identify the stock a look approximates; NOVA is not affiliated with or endorsed by Kodak,
  Fujifilm, CineStill or other trademark owners. "Panasonic" and "Lumix" are trademarks of Panasonic Holdings Corporation.
- Details: [developer/DEVELOPERS.md#12-licences-of-bundled-data](developer/DEVELOPERS.md#12-licences-of-bundled-data).

<p align="center"><sub>NOVA for the Lumix G7 is an unofficial community project. Not affiliated with Panasonic. No warranty.</sub></p>
