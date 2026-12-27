from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from app.panel_web import Report, make_server
from tests.test_panel import CATALOGUE, GAME


class HistoryTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "history.sqlite3"
        self.report = Report("16.24.1", self.path)
        self.report.publish(("catalogue", ("16.24.1", CATALOGUE)))
        self.game = deepcopy(GAME)
        self.clock = self.enterContext(patch("app.panel_history.monotonic", return_value=100))

    def game_at(self, seconds):
        self.game["gameData"]["gameTime"] = seconds
        self.report.publish(("game", self.game))

    def live(self):
        return json.loads(self.report.trend_json("/api/trends", None))

    def test_sampling_gaps_and_anonymous_replay(self):
        self.game_at(120)
        self.game_at(120)
        self.game_at(122)
        self.assertEqual(len(self.live()["points"]), 1)
        self.report.publish(("game", None))
        self.assertTrue(self.live()["disconnected"])
        self.game["allPlayers"][0]["items"] = [999]
        self.game["allPlayers"].append({"team": "CHAOS", "championName": "训练假人"})
        self.game["events"]["Events"].append({"EventName": "ChampionKill", "EventTime": 123,
                                             "KillerName": "Private#Blue", "VictimName": "Private#Red"})
        self.game_at(124)
        live = self.live()
        match_id = live["match"]["id"]
        first, second = live["points"]
        self.assertEqual(first[2]["ORDER"], [700, 1, 1, 0, 20, 2])
        self.assertEqual(second[:2], [124, True])
        self.assertIsNone(second[2]["ORDER"][0])
        self.assertEqual(second[2]["CHAOS"], [None] * 6)
        self.assertEqual(second[2]["2"][4], 25)
        self.game["allPlayers"].pop(1)
        self.game_at(128)
        self.assertNotIn("CHAOS", self.live()["points"][-1][2])
        self.game["events"]["Events"].append({"EventName": "GameEnd"})
        self.game_at(128)
        self.game_at(130)
        self.assertEqual(len(self.live()["points"]), 3)
        reopened = Report(None, self.path)
        replay = json.loads(reopened.trend_json("/api/history/" + match_id, match_id))
        self.assertEqual(replay["match"]["status"], "completed")
        self.assertEqual(replay["points"], self.live()["points"])
        self.assertEqual(replay["events"], [[123, "击杀", "蓝英雄 → 红英雄"]])
        self.assertEqual(replay["details"][0][1]["1"], [3, "测试装备 ×2"])
        self.assertNotIn(b"Private#", self.path.read_bytes())
        self.assertNotIn("Private#", json.dumps(replay))

    def test_new_match_and_long_disconnect(self):
        self.game_at(120)
        first = self.live()["match"]["id"]
        self.game_at(30)
        second = self.live()["match"]["id"]
        self.assertNotEqual(first, second)
        self.assertEqual([point[0] for point in self.live()["points"]], [30])
        self.clock.return_value = 195
        self.report.publish(("game", None))
        self.assertEqual(self.live()["match"]["status"], "interrupted")
        self.game_at(130)
        third = self.live()["match"]["id"]
        self.assertNotIn(third, (first, second))
        reopened = Report(None, self.path)
        records = json.loads(reopened.trend_json("/api/history", None))["matches"]
        self.assertEqual([record["id"] for record in records], [third, second, first])
        self.assertEqual({record["status"] for record in records}, {"interrupted"})

    def test_retention_and_corrupt_storage(self):
        with patch("app.panel_history.MAX_MATCHES", 2), patch("app.panel_history.MAX_POINTS", 2):
            report = Report(None, self.path)
            for seconds in (100, 12, 1, 5, 9):
                self.game["gameData"]["gameTime"] = seconds
                report.publish(("game", self.game))
            records = report.trends.history()["matches"]
            self.assertEqual(len(records), 2)
            self.assertEqual([row[0] for row in report.trends.history(records[0]["id"])["points"]], [5, 9])
        self.path.write_bytes(b"invalid SQLite header")
        report = Report(None, self.path)
        report.publish(("game", self.game))
        self.assertTrue(report.trends.history()["storage_error"])
        self.assertEqual(len(report.trends.live()["points"]), 1)

    def test_authenticated_read_only_routes(self):
        self.game_at(120)
        blue, red = self.game["allPlayers"]
        blue["riotIdGameName"] = "HiddenBlue"
        red.update(riotIdGameName="HiddenRed", riotIdTagLine="TAG")
        events = self.game["events"]["Events"]
        events.extend([
            {"EventID": 1, "EventName": "ChampionKill", "EventTime": 121,
             "KillerName": "HiddenBlue", "VictimName": "HiddenRed#TAG"},
            {"EventID": 2, "EventName": "ChampionKill", "EventTime": 122,
             "KillerName": "AlternateBlue", "VictimName": "HiddenRed"},
        ])
        events.append(dict(events[-2]))
        self.game_at(123)
        blue["summonerName"] = "AlternateBlue"
        self.game_at(124)
        match_id = self.live()["match"]["id"]
        with make_server("127.0.0.1", 0, self.report, "0123") as server:
            thread = Thread(target=server.serve_forever)
            thread.start()
            url = f"http://127.0.0.1:{server.server_port}"

            def call(path, headers=None, **kwargs):
                with urlopen(Request(url + path, headers=headers or {}, **kwargs), timeout=2) as response:
                    return json.load(response)

            def status(code, path, headers=None, **kwargs):
                with self.assertRaises(HTTPError) as error:
                    call(path, headers, **kwargs)
                self.assertEqual(error.exception.code, code)
                error.exception.close()

            try:
                paths = ["/api/trends", "/api/history", "/api/history/" + match_id]
                for path in paths:
                    status(401, path)
                login = call("/api/session", {"Content-Type": "application/octet-stream"}, data=b"0123")
                auth = {"Authorization": "Bearer " + login["token"]}
                live, listing, replay = (call(path, auth) for path in paths)
                self.assertEqual(listing["matches"][0]["id"], match_id)
                self.assertEqual(replay["points"], live["points"])
                report = call("/api/report", auth)
                self.assertEqual([event[2] for event in report["events"] if event[0] >= 121],
                                 ["蓝英雄 → 红英雄", "蓝英雄 → 红英雄"])
                self.assertCountEqual(replay["events"], [
                    [121, "击杀", "蓝英雄 → 红英雄"], [122, "击杀", "未知英雄 → 红英雄"],
                ])
                for secret in (b"HiddenBlue", b"HiddenRed", b"AlternateBlue"):
                    self.assertNotIn(secret, self.path.read_bytes())
                    self.assertNotIn(secret, json.dumps([report, live, replay]).encode())
                for suffix in ("0" * 32, "../history.sqlite3", "%2e%2e", match_id + "?raw=1", match_id + "/"):
                    status(404, "/api/history/" + suffix, auth)
                status(404, paths[-1], auth, method="POST")
                status(400, paths[-1], {**auth, "Host": "external.example"})
            finally:
                server.shutdown()
                thread.join()
