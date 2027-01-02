# Installing NOVA on a Lumix G7

[Home](../README.md) · **Installing on a G7** · [Using NOVA on a G7](g7-using-nova.md)

> [!CAUTION]
> **Only for the Panasonic Lumix DMC-G7 with firmware 2.2.** Not for any other camera. For a GX80, GX85 or GX7 Mark II,
> use the [original NOVA](https://github.com/frxncyyy/nova).

> [!WARNING]
> **The G7 port is vibecoded**: it was written by AI and directed and tested by this fork's owner. It has been installed
> and works on the owner's own G7. That is one camera. You do this at your own risk, without any warranty.

Read this page to the end before you start. You do the risky part (steps 2 and 3) once.

## The risks

- **The camera rewrites its firmware twice.** If the battery runs out or is removed during that time, the camera may never
  start again. No way to repair that without Panasonic service is known.
- **There is no proven way back to Panasonic's firmware on the G7 yet.** See [Removing NOVA](#removing-nova).
- **The installer can't read the G7's battery level.** It asks you to confirm that the battery is full. Really check it.
- **There is no backup of the factory calibration**, because the G7 doesn't let the installer read it. The firmware update
  isn't meant to touch it.
- Afterwards the camera accepts any firmware file signed with NOVA's project key. **That key is public**, so only use files
  you built yourself or trust.

## What you need

- A **DMC-G7** with firmware **2.2** (MENU > Setup > Version Disp.). On an older version, first update it with Panasonic's
  own update.
- A **fully charged** battery and the camera's USB cable.
- An SD card of at least 1 GB, formatted in the camera (this erases it), with one photo taken afterwards.
- **Panasonic's own firmware file** for the G7, version 2.2: `G7___V22.bin` (73,311,232 bytes). Get it from
  [Panasonic's support site](https://av.jpn.support.panasonic.com/). It can't be included here. The installer checks that
  it is the genuine file.
- A computer with:
  - **Python 3**
  - **LLVM** (`clang`, `ld.lld`, `llvm-nm`, `llvm-objcopy`) and a POSIX shell. On Windows, use Git Bash.
  - **libusb 1.0**. On Linux, install your distribution's package. On Windows, run `pip install libusb-package` and give
    the camera's service connection (`04DA 2370`) the WinUSB driver with [Zadig](https://zadig.akeo.ie/).
  - Optional: `pip install unicorn`, which lets the build test the starter in an emulator.

The port was developed on Linux. Building NOVA and preparing the card have also been done on Windows. The firmware
installation has not been confirmed on Windows.

## Step 1: get the code and build NOVA

```sh
git clone -b g7-port https://github.com/ErnestasVal/nova.git
cd nova/developer
STAGE=3 sh build_g7.sh
```

`STAGE=3` is the full G7 version. The script stops if one of its checks fails. When it succeeds, it leaves two files in
`developer/out/g7/stage3/`: `GX80LDR.BIN` (the starter) and `NOVAG7.BIN` (NOVA).

Yes, the starter is called `GX80LDR.BIN` on the G7 too. That is the name the loader looks for. **It is not the same file as
the original's `GX80LDR.BIN`**, and the two must never be swapped.

## Step 2: build the update files

From the `nova/installer` folder:

```sh
python3 -m gx80inst selftest
python3 -m gx80inst package --build --firmware g7-v2.2 --official /path/to/G7___V22.bin
```

Don't continue until the self-test says the computer is ready.

## Step 3: install the loader (once per camera)

Make sure there are **no NOVA files on the card** at this point. Then, still in `nova/installer`:

```sh
python3 -m gx80inst install
```

Follow the messages exactly. On the G7 each update goes like this:

1. The installer prepares the SD card. Put it back in the camera.
2. Start the camera in **service mode**: hold **DISPLAY + AF/AE LOCK + RIGHT** while switching it on. The screen may stay
   black. Then connect the USB cable.
3. The installer checks the camera. Before the first update it also writes the project key into the camera's memory.
4. **Unplug the USB cable. Don't take the battery out**, because that would clear the key again.
5. Press **PLAYBACK**. The camera asks whether to update its firmware.
6. Follow the installer's prompt, then choose **Yes** on the camera. **Don't touch anything until it has restarted by
   itself.**
7. Start it in service mode again and reconnect USB, so that the installer can check the result.

This happens twice. The first update makes the camera accept files signed with the project key. The second adds the small
loader that looks for `GX80LDR.BIN` on the card.

> [!NOTE]
> At the end the installer says to run `g7card.py bootstrap` and look for `G7BOOT.LOG`. **Skip that.** The current starter
> no longer writes that file, so its absence doesn't mean the installation failed. Seeing NOVA start in step 5 is the real
> check.

Before you go on, start the camera normally a few times without NOVA on the card. Check live view, menus, playback and a
short recording.

## Step 4: put NOVA on the card

With the card in the computer, from the `nova` folder:

```sh
python3 developer/tools/g7recover/g7card.py stage3 /path/to/card
```

On Windows the last part is the drive letter, for example `'F:\'`. The tool moves older NOVA files aside, copies the two
new ones to the top level of the card and checks them. Eject the card safely.

## Step 5: start the camera

Put the card in and switch the camera on in a shooting mode. A "NOVA ready" message should appear in live view. Continue
with [Using NOVA on a G7](g7-using-nova.md).

## Updating

Get the new code, build it again (step 1) and put it on the card (step 4). You don't need the installer again.

## Removing NOVA

**To switch NOVA off**, take the card out, or delete `GX80LDR.BIN` and `NOVAG7.BIN` from it. The camera then starts without
NOVA. The small loader stays in the camera and does nothing without those files.

**To put Panasonic's firmware back**, there is no tested way on the G7 yet:

- The installer's **Remove NOVA** still follows the GX80's steps. It asks you to open the camera's update question while USB
  is connected. The G7 only shows that question with USB unplugged.
- It has never been tried on a G7.

If being able to go back matters to you, wait until this is solved before you install.

## If something goes wrong

- **The camera hangs or restarts with NOVA on the card:** take the battery out, take the card out, and switch it on again.
  It should start without NOVA.
- **The installer stops:** read its message. If a progress bar is showing on the camera, wait until nothing moves. Then
  start the installer again; it checks the camera before doing anything.
- **Asking for help:** open an issue on [this fork](https://github.com/ErnestasVal/nova), not on the original project.
