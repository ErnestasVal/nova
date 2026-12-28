"""G7 (read-constrained body) installer support: the usb_high_only read path and decision branch, and the
per-body content-key / model-code threading. The G7 profile is the drafted entry
(developer/tools/g7recover/g7_target_draft.json) merged onto the production targets, so these also check that the
draft is a valid, mergeable profile that leaves the GX80 profiles untouched."""
import json
import unittest
from pathlib import Path

import helpers  # noqa: F401  (puts the installer dir on sys.path)
from gx80inst import EXIT_REFUSED, InstallerError, camera, package
from gx80inst.flow import Flow
from gx80inst.targets import CameraFacts, Decision, Targets, decide

ROOT = Path(__file__).resolve().parents[2]
KEY_BLOCK = 0x622BC6                               # live verify-pubkey (non-flat .data map; see INSTALL-G7.md)
KEY_LEN = 64


def g7_targets() -> Targets:
    # the G7 profile is now merged into the production targets; load it as the installer does
    t = Targets(json.loads((ROOT / "installer/data/targets.json").read_text()), "production")
    t.validate()
    return t


def g7_profile(t: Targets) -> dict:
    return t.profile_by_usb_product("DMC-G7")


class RecordingCam:
    """A fake camera that records every RAM read and returns constant bytes. usb_strings reports a DMC-G7."""
    def __init__(self, product="DMC-G7"):
        self.product = product
        self.reads = []

    def usb_strings(self):
        return {"manufacturer": "Panasonic", "product": self.product, "serial": "X"}

    def read(self, addr, n):
        self.reads.append((addr, n))
        return b"\x11" * n


class TestG7ReadPath(unittest.TestCase):
    def test_g7_entry_present_and_valid_gx80_untouched(self):
        t = g7_targets()                               # production targets.json (G7 merged) loads + validates
        self.assertIsNotNone(g7_profile(t))
        self.assertEqual(g7_profile(t)["id"], "g7-v2.2")
        # the GX80 profiles are not matched by product, so their flow is unchanged
        self.assertIsNone(t.profile_by_usb_product("simulated"))
        self.assertIsNone(t.profile_by_usb_product("DMC-GX80"))
        self.assertIsNone(t.profile_by_usb_product(""))

    def test_collect_facts_reads_only_the_key_block_never_a_low_address(self):
        t = g7_targets()
        cam = RecordingCam()
        f = camera.collect_facts(cam, t)
        # exactly one RAM read, the USB-readable KEY block; nothing below 0x4c0000 (which hangs the G7)
        self.assertEqual(cam.reads, [(KEY_BLOCK, KEY_LEN)])
        self.assertTrue(all(addr >= 0x4C0000 for addr, _ in cam.reads))
        self.assertIn("key", f.blocks)
        self.assertEqual(f.version_word, 0x0220)        # taken from the profile, not read

    def test_wrong_product_is_refused(self):
        t = g7_targets()
        f = CameraFacts(usb_strings={"product": "DMC-GX9"}, version_word=0x0220, blocks={})
        d = decide(t, f)
        self.assertFalse(d.supported)
        self.assertEqual(d.state, "unknown")

    def _decide_with_key(self, t, key_hash):
        prof = g7_profile(t)
        f = CameraFacts(usb_strings={"product": "DMC-G7"}, version_word=0x0220,
                        blocks={"key": key_hash} if key_hash else {})
        return decide(t, f), prof

    def test_state_from_key_block(self):
        t = g7_targets()
        prof = g7_profile(t)
        off, cust = prof["blocks"]["key"]["official"], prof["blocks"]["key"]["custom"]
        self.assertEqual(self._decide_with_key(t, off)[0].state, "stock")
        self.assertEqual(self._decide_with_key(t, cust)[0].state, "keyed")
        d, _ = self._decide_with_key(t, "0" * 64)
        self.assertEqual(d.state, "unknown")
        self.assertFalse(d.supported)

    def test_battery_unverified_is_not_asserted_ok(self):
        t = g7_targets()
        prof = g7_profile(t)
        d, _ = self._decide_with_key(t, prof["blocks"]["key"]["official"])
        self.assertTrue(d.supported)        # stock + right model is supported...
        self.assertFalse(d.battery_ok)      # ...but battery is NOT claimed OK (unreadable over USB)


class TestItem1KeyModelThreading(unittest.TestCase):
    def test_model_and_key_come_from_the_g7_profile(self):
        t = g7_targets()
        prof = g7_profile(t)
        self.assertEqual(package._model_code(prof), b"G7")
        self.assertEqual(package._content_key(prof).hex(), "2d4d53908b679072590d59c3b758c680")

    def test_gx80_profiles_keep_the_defaults(self):
        t = g7_targets()
        gx80 = t.profile(0x0120)
        self.assertEqual(package._model_code(gx80), b"MC262")
        from gx80inst import rebuild as rb
        self.assertEqual(package._content_key(gx80), rb.KEY)


class G7Sim:
    """Minimal G7 simulator for the install_g7 dry-run: reports a DMC-G7 over USB and a KEY block that starts
    official and flips to custom when a flash completes (what a stock->keyed camera looks like after a restart)."""
    def __init__(self, t):
        self.prof = t.profile_by_usb_product("DMC-G7")
        self.kb = self.prof["blocks"]["key"]
        self.f = CameraFacts(usb_strings={"product": "DMC-G7", "manufacturer": "Panasonic", "serial": "X"},
                             version_word=0x0220, blocks={"key": self.kb["official"]})
        self.writes = []

    def open(self): pass
    def close(self): pass

    def facts(self):
        import copy
        return copy.deepcopy(self.f)

    def simulate_ram_key(self):          # the block flips on the flash that bakes the key, as on the GX80
        pass

    def simulate_flash(self, result_state):
        self.f.blocks["key"] = self.kb["custom"] if result_state in ("keyed", "installed") else self.kb["official"]


class TestInstallG7DryRun(unittest.TestCase):
    def test_dispatches_skips_backup_and_completes(self):
        from unittest import mock
        from helpers import quiet_ui, RecordingRunner
        from gx80inst import EXIT_OK
        t = g7_targets()
        cam = G7Sim(t)
        ui = quiet_ui([])
        runner = RecordingRunner(ui, dry_run=True)
        with mock.patch.object(Flow, "prepare_card", lambda *a, **k: None), \
                mock.patch.object(Flow, "build_missing", lambda *a, **k: None), \
                mock.patch("gx80inst.flow.verify_package", lambda *a, **k: {}):
            flow = Flow(t, ui, cam, runner, dry_run=True, skip_backup=True)
            code = flow.install()
        out = ui.out.getvalue()
        self.assertEqual(code, EXIT_OK, out[-2000:])
        self.assertIn("DMC-G7", flow.result_line)             # reached install_g7, not the GX80 tail
        self.assertIn("g7card", " ".join(flow.next_steps).lower())
        self.assertNotIn("calibration area (service area", out)  # GX80 backup() never ran


class TestG7CardPrepare(unittest.TestCase):
    def test_prepare_dry_run_no_test_payload_keyerror(self):
        import tempfile
        from unittest import mock
        from gx80inst import card as cardmod
        t = g7_targets()
        prof = g7_profile(t)

        class UI:
            def say(self, *a, **k): pass
            def title(self, *a, **k): pass

        with tempfile.TemporaryDirectory() as d:
            cardp = Path(d) / "card"
            (cardp / "DCIM").mkdir(parents=True)
            pkg = Path(d) / "pkg.bin"
            pkg.write_bytes(b"x" * 4096)
            with mock.patch("gx80inst.card.package_path", lambda prof, name: pkg), \
                    mock.patch("gx80inst.card.verify_package", lambda *a, **k: {}):
                # the G7 profile has no test_payload: prepare() must not KeyError (regression)
                cardmod.prepare(t, prof, cardp, "flash:key", UI(), dry_run=True)
                cardmod.prepare(t, prof, cardp, "flash:loader6", UI(), dry_run=True)


class StubUI:
    """Minimal UI with a `screen` method (so Flow._modern() is true) that returns a canned reply and records it."""
    def __init__(self, reply):
        self.reply = reply
        self.asked = None
        self.said = []

    def screen(self, **kw):
        self.asked = kw
        return self.reply

    def say(self, m):
        self.said.append(m)

    def log(self, *a, **k):
        pass


def _flow(ui):
    f = Flow(g7_targets(), ui, None, None, dry_run=False)
    f.progress = None                 # don't touch the state dir in the test
    return f


def _decision(prof):
    d = Decision(True, "stock", 0, profile=prof)
    d.battery_ok = False
    return d


class TestG7BatteryConfirm(unittest.TestCase):
    def test_confirm_marks_battery_ok(self):
        t = g7_targets()
        ui = StubUI("primary")
        _flow(ui)._confirm_battery_if_unreadable(d := _decision(g7_profile(t)))
        self.assertTrue(d.battery_ok)
        self.assertEqual(ui.asked["key"], "battery-confirm")

    def test_decline_stops_with_refused(self):
        t = g7_targets()
        ui = StubUI("secondary")
        with self.assertRaises(InstallerError) as cm:
            _flow(ui)._confirm_battery_if_unreadable(_decision(g7_profile(t)))
        self.assertEqual(cm.exception.code, EXIT_REFUSED)

    def test_gx80_profile_is_a_noop(self):
        t = g7_targets()
        ui = StubUI("secondary")
        d = _decision(t.profile(0x0120))
        _flow(ui)._confirm_battery_if_unreadable(d)     # GX80: no read_mode -> no screen, battery_ok untouched
        self.assertIsNone(ui.asked)
        self.assertFalse(d.battery_ok)


if __name__ == "__main__":
    unittest.main()
