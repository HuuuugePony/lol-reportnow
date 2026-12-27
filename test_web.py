import json
from threading import Thread
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from panel_web import Report, bind_address, make_server
from test_panel import CATALOGUE, GAME


class WebTests(unittest.TestCase):
    def test_binding_defaults_and_restrictions(self):
        self.assertEqual(bind_address(False, None), "127.0.0.1")
        self.assertEqual(bind_address(True, "192.168.1.23"), "192.168.1.23")
        for lan, interface in ((False, "192.168.1.23"), (True, "0.0.0.0"), (True, "8.8.8.8")):
            with self.assertRaises(ValueError):
                bind_address(lan, interface)

    def test_http_report(self):
        report = Report("16.24.1")
        password = "test-only-password"
        with make_server("127.0.0.1", 0, report, password) as server:
            thread = Thread(target=server.serve_forever)
            thread.start()
            url = f"http://127.0.0.1:{server.server_port}"

            def get(path, **options):
                return urlopen(Request(url + path, **options), timeout=2)

            auth = {"Authorization": f"Bearer {password}"}
            try:
                with get("/") as page:
                    html = page.read().decode()
                    self.assertIn("width=device-width", html)
                    self.assertIn("/api/report", html)
                    self.assertIn("nonce-", page.headers["Content-Security-Policy"])
                    self.assertNotIn(password, html)
                for headers in ({}, {"Authorization": "Bearer wrong"}):
                    with self.assertRaises(HTTPError) as error:
                        get("/api/report", headers=headers)
                    self.assertEqual(error.exception.code, 401)
                    error.exception.close()
                with get("/api/report", headers=auth) as response:
                    self.assertEqual(json.load(response), {"connected": False})
                report.publish(("catalogue", ("16.24.1", CATALOGUE)))
                report.publish(("game", GAME))
                with get("/api/report", headers=auth) as response:
                    view = json.load(response)
                    self.assertEqual(view["delta"], 700)
                    self.assertNotIn("Private#", repr(view))
                    self.assertNotIn("allPlayers", view)
                    self.assertEqual(response.headers["Cache-Control"], "no-store")
                with self.assertRaises(HTTPError) as error:
                    get("/api/report", headers=auth, method="POST")
                self.assertEqual(error.exception.code, 501)
                error.exception.close()
                with self.assertRaises(HTTPError) as error:
                    get("/liveclientdata/allgamedata", headers=auth)
                self.assertEqual(error.exception.code, 404)
                error.exception.close()
                with self.assertRaises(HTTPError) as error:
                    get("/api/report", headers={**auth, "Host": "external.example"})
                self.assertEqual(error.exception.code, 400)
                error.exception.close()
            finally:
                server.shutdown()
                thread.join()
