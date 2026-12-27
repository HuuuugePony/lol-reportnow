import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from urllib.request import urlopen

from launcher import panel_watcher as watcher
from launcher.panel_hotkey import shortcut_loop


class WatcherTests(unittest.TestCase):
    def test_f6_conflict_and_queued_key_after_foreground_change(self):
        # The second lobby key arrives after the lobby has lost focus.
        windows = iter([100, 100, 100, 100, None, None])
        user = Mock()
        stop = SimpleNamespace(is_set=lambda: user.PeekMessageW.call_count == 6,
                               wait=lambda _seconds: None)
        user.RegisterHotKey.side_effect = [False, True]

        def peek(pointer, *_args):
            pointer._obj.wParam = 1
            return user.PeekMessageW.call_count in (2, 4)

        user.PeekMessageW.side_effect = peek
        open_panel, publish = Mock(), Mock()
        shortcut_loop(user, lambda: next(windows), open_panel, stop, publish)
        open_panel.assert_called_once_with()
        user.UnregisterHotKey.assert_called_once_with(None, 1)
        self.assertEqual([entry.args[0] for entry in publish.call_args_list],
                         ["conflict", "ready", "ready"])

    def test_settings_preserve_legacy_options_and_require_explicit_no_pin(self):
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            args = SimpleNamespace(plugin_dir=folder, lan=True, no_pin=True, port=8765)
            path = folder / "settings.json"
            path.write_text('{"enabled":true}', encoding="utf-8")
            self.assertEqual(watcher.settings(args), (True, "no_pin", 8765))
            path.write_text('{"enabled":true,"mode":"pin","port":9011}', encoding="utf-8")
            self.assertEqual(watcher.settings(args), (True, "pin", 9011))
            args.no_pin = False
            path.write_text('{"enabled":true,"mode":"no_pin"}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "--lan --no-pin"):
                watcher.settings(args)
            path.write_text('{"enabled":true,"mode":"local","port":true}', encoding="utf-8")
            with self.assertRaises(ValueError):
                watcher.settings(args)

    @unittest.skipUnless(sys.platform == "win32", "Windows watcher entry point")
    def test_settings_to_replay_through_cli(self):
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            (folder / "index.js").touch()
            settings = folder / "settings.json"
            status = folder / "status.json"
            game = {"gameData": {"gameTime": 120}, "allPlayers": []}
            # The disabled iterations must not touch the source.
            observations = iter([
                (None, False), (game, False), (None, False), (game, False),
                (game, True), (None, False), (None, False), (game, False),
            ])
            expected = iter([
                "disabled", "waiting", "running", "reconnecting", "running",
                "replay", "replay", "waiting", "running", "disabled",
            ])
            moments = iter([0, 2, 4, 6, 8, 10, 309, 310, 312, 314])
            original_run = watcher.run
            original_server = watcher.make_server
            addresses = []

            def pause(_interval):
                current = json.loads(status.read_text(encoding="utf-8"))
                state = next(expected)
                self.assertEqual(current["state"], state)
                if state in {"running", "reconnecting", "replay"}:
                    with urlopen(current["url"] + "api/report", timeout=2) as response:
                        report = json.load(response)
                    self.assertEqual(report["connected"], state == "running" or
                                     state == "replay" and len(addresses) == 3)
                    addresses.append(current["url"])
                    self.assertTrue(current["url"].startswith("http://127.0.0.1:"))
                    self.assertEqual(current["planned_url"], "http://127.0.0.1:8765/")
                    self.assertFalse(current["guest_allowed"])
                    if len(addresses) == 6:
                        settings.write_text('{"enabled":false}', encoding="utf-8")
                else:
                    self.assertIsNone(current["url"])
                if not settings.exists():
                    settings.write_text('{"enabled":true}', encoding="utf-8")
                elif state == "disabled":
                    raise KeyboardInterrupt

            def simulated_run(args, *, shortcut_enabled):
                self.assertTrue(shortcut_enabled)
                original_run(args, observe=lambda: next(observations),
                             pause=pause, clock=lambda: next(moments))

            with (
                patch.object(sys, "argv", ["panel_watcher.py", "--plugin-dir", directory]),
                patch.object(watcher, "run", simulated_run),
                patch.object(watcher, "HISTORY_PATH", folder / "history.sqlite3"),
                patch.object(watcher, "load_catalogue"),
                patch.object(watcher, "make_server",
                             side_effect=lambda address, _port, report, pin:
                             original_server(address, 0, report, pin)) as servers,
            ):
                watcher.main()

            self.assertEqual(servers.call_count, 2)
            self.assertEqual(len(set(addresses[:5])), 1)
            self.assertFalse(status.exists())
            self.assertEqual(list(observations), [])
            self.assertEqual(list(expected), [])
