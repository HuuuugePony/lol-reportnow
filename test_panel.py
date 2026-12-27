from copy import deepcopy
import unittest

from panel_data import Match

CATALOGUE = {"101": {"name": "测试装备", "gold": {"total": 350}}}
GAME = {
    "gameData": {"gameTime": 120, "gameVersion": "16.24.99"},
    "activePlayer": {"currentGold": 0, "championStats": {"currentHealth": 0}},
    "allPlayers": [
        {"team": "ORDER", "championName": "蓝英雄", "riotId": "Private#Blue",
         "level": 3, "position": "TOP", "isDead": True, "respawnTimer": 5,
         "items": [{"itemID": 101, "count": 2}],
         "scores": {"kills": 1, "deaths": 1, "assists": 0, "creepScore": 20, "wardScore": 2}},
        {"team": "CHAOS", "championName": "红英雄", "riotId": "Private#Red",
         "level": 4, "items": [], "scores": {"creepScore": 25}},
    ],
    "events": {"Events": [{"EventName": "ChampionKill", "EventTime": 119,
                           "KillerName": "Private#Blue", "VictimName": "Private#Red"}]},
}


class MatchTests(unittest.TestCase):
    def setUp(self):
        self.game = deepcopy(GAME)
        self.match = Match()

    def project(self, explicit=None):
        return self.match.snapshot(self.game, CATALOGUE, "16.24.1", explicit)

    def test_projection_and_missing_fields(self):
        view = self.project()
        self.assertEqual(view["delta"], 700)
        self.assertEqual(view["teams"]["ORDER"]["wardScore"], 2)
        self.assertIsNone(view["teams"]["CHAOS"]["kills"])
        self.assertEqual(view["players"][0]["cs_per_min"], 10)
        self.assertEqual(view["active"]["currentHealth"], 0)
        self.assertEqual(view["events"][0][2], "蓝英雄 → 红英雄")
        self.assertNotIn("Private#", repr(view))

    def test_unknown_price_nonstandard_team_and_patch(self):
        self.game["allPlayers"][0]["items"].append({"itemID": 999, "displayName": "未知"})
        view = self.project()
        self.assertEqual(view["teams"]["ORDER"]["item_value"], (700, 1))
        self.assertIsNone(view["delta"])
        self.game["allPlayers"][0]["items"].pop()
        self.game["allPlayers"][1]["team"] = "OTHER"
        self.assertIsNone(self.project()["delta"])
        self.game["allPlayers"][1]["team"] = "CHAOS"
        self.game["gameData"]["gameVersion"] = "16.25.1"
        mismatch = self.project("16.24.1")
        self.assertIsNone(mismatch["delta"])
        self.assertIn("--patch", mismatch["price_note"])
        del self.game["gameData"]["gameVersion"]
        fallback = self.project()
        self.assertEqual(fallback["delta"], 700)
        self.assertEqual(fallback["history"], [(120, 700)])
        self.assertIn("对局版本未核实", fallback["price_note"])
        self.assertEqual(self.project("16.24.1")["delta"], 700)

    def test_history_resets_on_new_match(self):
        del self.game["gameData"]["gameVersion"]
        self.project()
        self.game["gameData"]["gameTime"] = 122
        self.assertEqual(self.project()["history"], [(120, 700), (122, 700)])
        self.game["gameData"]["gameTime"] = 3
        self.assertEqual(self.project()["history"], [(3, 700)])


if __name__ == "__main__":
    unittest.main()
