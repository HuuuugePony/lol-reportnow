from copy import deepcopy
import unittest

from app.panel_data import Match, inventory, team_stat_text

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
        self.assertEqual(team_stat_text(view["teams"]["ORDER"], "assists"), "0")
        self.assertEqual(team_stat_text(view["teams"]["ORDER"], "level"), "3 (1/1)")
        self.assertIsNone(view["teams"]["CHAOS"]["kills"])
        self.assertEqual(view["players"][0]["cs_per_min"], 10)
        self.assertEqual(view["active"]["currentHealth"], 0)
        self.assertEqual(view["events"][0][2], "蓝英雄 → 红英雄")
        self.assertNotIn("Private#", repr(view))

    def test_kill_aliases_require_one_player(self):
        blue, red = self.game["allPlayers"]
        blue.update(riotId="HiddenBlue#ONE", summonerName="LegacyBlue")
        red.pop("riotId")
        red.update(riotIdGameName="HiddenRed", riotIdTagLine="TWO")
        event = self.game["events"]["Events"][0]
        for killer, victim, expected in [
            ("HiddenBlue", "HiddenRed", "蓝英雄 → 红英雄"),
            ("LegacyBlue", "HiddenRed#TWO", "蓝英雄 → 红英雄"),
            ("HiddenBlue#WRONG", "HiddenRed", "未知英雄 → 红英雄"),
            ("Minion_T100", None, "未知英雄 → 未知英雄"),
        ]:
            with self.subTest(killer=killer, victim=victim):
                event.update(KillerName=killer, VictimName=victim)
                self.assertEqual(self.project()["events"][0][2], expected)
        red.update(riotIdGameName="HiddenBlue")
        event.update(KillerName="HiddenBlue", VictimName="HiddenBlue#TWO")
        self.assertEqual(self.project()["events"][0][2], "未知英雄 → 红英雄")

    def test_unknown_price_nonstandard_team_and_patch(self):
        self.game["allPlayers"][0]["items"].append({"itemID": 999, "displayName": "未知"})
        view = self.project()
        self.assertEqual(view["teams"]["ORDER"]["item_value"], (700, 1))
        self.assertEqual(view["teams"]["ORDER"]["item_coverage"], (0, 1))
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

    def test_inventory_shapes(self):
        self.assertEqual(inventory([], CATALOGUE), ("—", 0, (0, 0)))
        self.assertEqual(inventory(None, CATALOGUE), ("—", None, None))
        for items in ("101", {"101": {"count": 1}}, {"items": [101]}, {}):
            with self.subTest(items=items):
                self.assertEqual(inventory(items, CATALOGUE), ("装备数据未知", None, None))
        self.assertEqual(inventory({"itemID": "101", "count": 2}, CATALOGUE),
                         ("测试装备 ×2", 1, (700, 0)))
        self.assertEqual(inventory(["101", 101, "0", None, {"unrelated": 1}], CATALOGUE),
                         ("测试装备、测试装备、未知装备、未知装备", None, (700, 2)))

    def test_team_estimate_with_missing_practice_member(self):
        vayne = self.game["allPlayers"][1]
        vayne.update(championName="薇恩", items=[101], scores={
            "kills": 3, "deaths": 0, "creepScore": 25, "wardScore": 0,
        })
        self.game["allPlayers"].extend([
            {"team": "CHAOS", "championName": "红方队友", "level": 7, "items": [],
             "scores": {"kills": 2, "creepScore": 15}},
            {"team": "CHAOS", "championName": "训练假人"},
        ])
        partial = self.project()
        red = partial["teams"]["CHAOS"]
        self.assertEqual(red["item_value"], (350, 1))
        self.assertEqual(red["item_coverage"], (2, 3))
        self.assertEqual(red["stat_coverage"], {
            "kills": (2, 3), "deaths": (1, 3), "assists": (0, 3),
            "creepScore": (2, 3), "wardScore": (1, 3), "level": (2, 3),
        })
        expected = {"kills": "5+?", "deaths": "0+?", "assists": "—",
                    "creepScore": "40+?", "wardScore": "0+?", "level": "5.5 (2/3)"}
        self.assertEqual({key: team_stat_text(red, key) for key in expected}, expected)
        self.assertIsNone(partial["delta"])
        self.assertEqual(partial["history"], [(120, None)])

        del vayne["items"]
        del self.game["allPlayers"][2]["items"]
        missing = self.project()
        self.assertIsNone(missing["teams"]["CHAOS"]["item_value"])
        self.assertEqual(missing["teams"]["CHAOS"]["item_coverage"], (0, 3))

        vayne["items"] = []
        self.assertEqual(self.project()["teams"]["CHAOS"]["item_value"], (0, 2))
        self.game["allPlayers"][2]["items"] = []
        self.game["allPlayers"][3]["items"] = []
        complete = self.project()
        self.assertEqual(complete["teams"]["CHAOS"]["item_value"], (0, 0))
        self.assertEqual(complete["teams"]["CHAOS"]["item_coverage"], (3, 3))
        self.assertEqual(complete["delta"], 700)

    def test_malformed_catalogue(self):
        self.assertIsNone(inventory([101], [CATALOGUE])[2])
        for reference in ("invalid", {"name": [], "gold": None}, {"gold": {"total": -1}}):
            with self.subTest(reference=reference):
                self.assertEqual(inventory([101], {"101": reference}), ("101", 1, (0, 1)))


if __name__ == "__main__":
    unittest.main()
