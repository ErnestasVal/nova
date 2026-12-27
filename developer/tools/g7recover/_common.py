"""Shared helpers for the G7 (and any other Lumix model) AES-5 content-key recovery tools.

These tools reuse the *already-proven* codec and UPD parser from the NOVA installer
(installer/gx80inst/aes5.py, installer/gx80inst/rebuild.py). Nothing here talks to a
camera; the only tool that touches USB is ramdump.py, and it is read-only.

Model note: the GX80 installer hard-codes model "MC262". For the DMC-G7 the UPD model
string is "G7". The partition layout and the 5-round AES-128-CBC + ECDSA-P256 scheme are
the same family, so the same parser and codec apply once the model check is relaxed.
"""
from __future__ import annotations

import hashlib
import struct
import sys
from pathlib import Path


def _find_installer_root(start: Path) -> Path:
    """Walk up from this file to the repo and return the 'installer' directory."""
    p = start.resolve()
    for parent in [p, *p.parents]:
        cand = parent / "installer" / "gx80inst" / "aes5.py"
        if cand.exists():
            return parent / "installer"
    raise RuntimeError("could not locate installer/gx80inst next to this tool; "
                       "run it from inside the NOVA repository")


_INSTALLER = _find_installer_root(Path(__file__).parent)
if str(_INSTALLER) not in sys.path:
    sys.path.insert(0, str(_INSTALLER))

from gx80inst import aes5                       # noqa: E402  (pure-python 5-round AES-128-CBC)
from gx80inst.rebuild import records as _records  # noqa: E402


def partitions(firmware: bytes, model: bytes | None = None) -> list:
    """Parse a Lumix UPD package. If model is None, auto-detect the model string at [12:28]
    and parse with it (so this works for G7, MC262, MC361, ... without editing code)."""
    if model is None:
        model = firmware[12:28].split(b"\x00")[0]
    recs = _records(firmware, expected_model=model)
    # Re-read the stored plaintext SHA-256 (record+0x1C, 32 bytes) and the IV for each entry,
    # which the installer's records() does not expose but every recovery step needs.
    count = struct.unpack_from("<I", firmware, 0x2E8)[0]
    by_name = {r["name"]: r for r in recs}
    out = []
    for i in range(count):
        at = 0x2EC + i * 0x5C
        name, rel, size, dest, flags, f32, f16, resv = struct.unpack_from(
            "<12s4I32s16s16s", firmware, at)
        nm = name.split(b"\x00")[0].decode("ascii", "replace")
        if nm not in by_name or not size:
            # empty / unnamed slots: keep a minimal record
            out.append({"name": nm, "index": i, "file_offset": rel + 512, "bytes": size,
                        "flags": flags, "iv": f16.hex(), "sha256": firmware[at + 0x1C:at + 0x3C].hex()})
            continue
        r = dict(by_name[nm])
        r["index"] = i
        r["iv"] = f16.hex()
        r["sha256"] = firmware[at + 0x1C:at + 0x3C].hex()
        out.append(r)
    return out


def encrypted_code_partition(parts: list, name: str = "program") -> dict:
    """Return the named flags==3 partition (default 'program'), the key-recovery oracle target."""
    for p in parts:
        if p["name"] == name and p["bytes"] and p["flags"] == 3:
            return p
    raise KeyError(f"no encrypted (flags==3) partition named {name!r}")


def decrypt_partition(firmware: bytes, part: dict, key: bytes) -> bytes:
    ct = firmware[part["file_offset"]:part["file_offset"] + part["bytes"]]
    return aes5.cbc(ct, key, bytes.fromhex(part["iv"]), encrypt=False)


def sha256_ok(plain: bytes, part: dict) -> bool:
    return hashlib.sha256(plain).hexdigest() == part["sha256"]


__all__ = ["aes5", "partitions", "encrypted_code_partition", "decrypt_partition", "sha256_ok"]
