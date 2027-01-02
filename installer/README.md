# NOVA Installer: engine

> [!NOTE]
> This fork is only for the **Lumix DMC-G7**. Its installation is run from this folder in a terminal: see
> [Installing on a G7](../docs/g7-installation.md). The rest of this page is from the original NOVA.

The Python engine behind the NOVA Installer app (`../app`). Standard library only; each release package bundles its own
Python 3.12 and libusb.

- `gx80inst/` the engine · `data/targets.json` supported firmware versions · `project/` the files it runs (USB tools,
  signing, loader, project key) · `tests/` unit tests · `licenses/`, `udev/`, `libusb-pins.txt`
- Run the guided installation as text: `python3 -m gx80inst wizard` (rehearsal: `install --dry-run`)
- Run the protocol the app speaks, on a simulated camera: `python3 -m gx80inst engine --demo`
- Tests: `cd tests && python3 -m unittest discover -s . -t .`
- Build the packages: `python3 ../tools/release/build_installers.py`

Everything is explained in [../developer/INSTALLER.md](../developer/INSTALLER.md); the user guide is
[../docs/installation-first-time.md](../docs/installation-first-time.md).
