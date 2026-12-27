from copy import deepcopy
import json
from threading import Thread
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from app.panel_web import Report, bind_address, make_server, valid_pin
from tests.test_panel import CATALOGUE, GAME


class WebTests(unittest.TestCase):
    def test_binding_defaults_and_restrictions(self):
        self.assertEqual(bind_address(False, None), "127.0.0.1")
        self.assertEqual(bind_address(True, "192.168.1.23"), "192.168.1.23")
        for lan, interface in ((False, "192.168.1.23"), (True, "0.0.0.0"), (True, "8.8.8.8")):
            with self.assertRaises(ValueError):
                bind_address(lan, interface)

    def test_http_report(self):
        report = Report("16.24.1")
        pin = "0000"
        with make_server("127.0.0.1", 0, report, pin) as server, patch("app.panel_web.monotonic") as now:
            now.return_value = 100
            thread = Thread(target=server.serve_forever)
            thread.start()
            url = f"http://127.0.0.1:{server.server_port}"

            def get(path, **options):
                return urlopen(Request(url + path, **options), timeout=2)

            def login(value):
                return get("/api/session", data=value.encode(),
                           headers={"Content-Type": "application/octet-stream"})

            def expect_error(status, request, *args, **kwargs):
                with self.assertRaises(HTTPError) as error:
                    request(*args, **kwargs)
                with error.exception as response:
                    self.assertEqual(response.code, status)
                    return response.headers

            try:
                with get("/") as page:
                    html = page.read().decode()
                    self.assertIn("width=device-width", html)
                    self.assertIn("/api/report", html)
                    self.assertIn("nonce-", page.headers["Content-Security-Policy"])
                    self.assertIn('inputmode="numeric"', html)
                    self.assertIn('pattern="[0-9]{4}"', html)
                for headers in ({}, {"Authorization": "Bearer wrong"}, {"Authorization": f"Bearer {pin}"}):
                    expect_error(401, get, "/api/report", headers=headers)
                expect_error(400, login, "12345")
                with login(pin) as response:
                    token = json.load(response)["token"]
                    self.assertGreaterEqual(len(token), 40)
                    self.assertEqual(response.headers["Cache-Control"], "no-store")
                auth = {"Authorization": f"Bearer {token}"}
                for _ in range(4):
                    expect_error(401, login, "9999")
                self.assertEqual(expect_error(429, login, "9999")["Retry-After"], "30")
                expect_error(429, login, pin)
                with get("/api/report", headers=auth) as response:
                    self.assertEqual(json.load(response), {"connected": False})
                game = deepcopy(GAME)
                del game["gameData"]["gameVersion"]
                game["allPlayers"][0]["items"] = ["101", 101]
                report.publish(("game", game))
                with get("/api/report", headers=auth) as response:
                    self.assertIsNone(json.load(response)["delta"])
                report.publish(("catalogue", ("16.24.1", CATALOGUE)))
                with get("/api/report", headers=auth) as response:
                    view = json.load(response)
                    self.assertEqual(view["delta"], 700)
                    self.assertNotIn("Private#", repr(view))
                    self.assertNotIn("allPlayers", view)
                    self.assertEqual(response.headers["Cache-Control"], "no-store")
                game["allPlayers"][1].update(championName="薇恩", items=[101])
                game["allPlayers"].append({"team": "CHAOS", "championName": "训练假人"})
                report.publish(("game", game))
                with get("/api/report", headers=auth) as response:
                    partial = json.load(response)
                    self.assertEqual(partial["teams"]["CHAOS"]["item_value"], [350, 1])
                    self.assertEqual(partial["teams"]["CHAOS"]["item_coverage"], [1, 2])
                    red = partial["teams"]["CHAOS"]
                    self.assertEqual(red["creepScore"], 25)
                    self.assertIsNone(red["kills"])
                    self.assertEqual(red["stat_coverage"]["creepScore"], [1, 2])
                    self.assertEqual(red["stat_coverage"]["kills"], [0, 2])
                    self.assertEqual(red["stat_coverage"]["level"], [1, 2])
                    self.assertIsNone(partial["delta"])
                    self.assertIsNone(partial["history"][-1][1])
                report.publish(("game", None))
                with get("/api/report", headers=auth) as response:
                    self.assertEqual(json.load(response), {"connected": False})
                now.return_value = 131
                with login(pin) as response:
                    self.assertEqual(response.status, 200)
                expect_error(404, get, "/api/report", headers=auth, method="POST")
                expect_error(404, get, "/liveclientdata/allgamedata", headers=auth)
                expect_error(400, get, "/api/report", headers={**auth, "Host": "external.example"})
            finally:
                server.shutdown()
                thread.join()


    def test_ascii_pin_only(self):
        self.assertTrue(valid_pin("0000"))
        for pin in ("012", "01234", " 012", "１２３４", "1e03"):
            self.assertFalse(valid_pin(pin))

    def test_report_without_pin_stays_read_only(self):
        report = Report(None)
        with make_server("127.0.0.1", 0, report) as server:
            thread = Thread(target=server.serve_forever)
            thread.start()
            url = f"http://127.0.0.1:{server.server_port}"
            try:
                with urlopen(url + "/api/report", timeout=2) as response:
                    self.assertEqual(json.load(response), {"connected": False})
                report.publish(("catalogue", ("16.24.1", CATALOGUE)))
                bad = deepcopy(GAME)
                bad["allPlayers"][0]["items"] = ["101", "unknown"]
                report.publish(("game", bad))
                with urlopen(url + "/api/report", timeout=2) as response:
                    view = json.load(response)
                    self.assertEqual(view["players"][0]["item_value"], [350, 1])
                    self.assertIsNone(view["delta"])
                report.publish(("game", {**GAME, "activePlayer": "invalid"}))
                with urlopen(url + "/api/report", timeout=2) as response:
                    self.assertEqual(json.load(response), {"connected": False, "unavailable": True})
                report.publish(("game", GAME))
                with urlopen(url + "/api/report", timeout=2) as response:
                    self.assertEqual(json.load(response)["delta"], 700)
                request = Request(url + "/api/session", data=b"0000")
                with self.assertRaises(HTTPError) as error:
                    urlopen(request, timeout=2)
                with error.exception as response:
                    self.assertEqual(response.code, 404)
            finally:
                server.shutdown()
                thread.join()
