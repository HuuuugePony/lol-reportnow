"""Shared, display-only projection of Live Client Data API snapshots."""
from math import isfinite

TEAMS = {"ORDER": "蓝方", "CHAOS": "红方"}
SCORES = {"kills": "击杀", "deaths": "死亡", "assists": "助攻",
          "creepScore": "补刀", "wardScore": "视野"}
EVENTS = {"ChampionKill": ("击杀", ("KillerName", "VictimName")),
          "TurretKilled": ("推塔", ("TurretKilled",)),
          "DragonKill": ("小龙", ("DragonType",)),
          "HeraldKill": ("先锋", ()), "BaronKill": ("大龙", ())}


def number(value):
    return value if type(value) in (int, float) and isfinite(value) else None


def fmt(value):
    return "—" if value is None else f"{value:,.1f}".removesuffix(".0")


def timestamp(seconds):
    if seconds is None:
        return "—"
    minutes, seconds = divmod(int(seconds), 60)
    return f"{minutes:02d}:{seconds:02d}"


def patch_series(version):
    return ".".join(version.split(".")[:2])


def inventory(items, catalogue):
    if items is None:
        return "—", None, None
    names, total, unknown = [], 0, 0
    for item in items:
        item_id = str(item.get("itemID") or "")
        if item_id == "0":
            continue
        count = item.get("count")
        count = count if type(count) is int and count > 0 else 1
        reference = catalogue.get(item_id, {})
        name = reference.get("name") or item.get("displayName") or item_id or "未知装备"
        names.append(name + (f" ×{count}" if count > 1 else ""))
        price = number(reference.get("gold", {}).get("total"))
        if price is None:
            unknown += count
        else:
            total += price * count
    return "、".join(names) or "—", len(names), (total, unknown) if catalogue else None


def value_text(value):
    if value is None:
        return "—"
    total, unknown = value
    return fmt(total) + ("+?" if unknown else "")


def complete_sum(values):
    values = list(values)
    return sum(values) if values and None not in values else None


class Match:
    def __init__(self):
        self.history = []
        self.seconds = None
        self.started = None
        self.roster = None
        self.ended = False
        self.catalogue_key = None

    def snapshot(self, data, catalogue, version, explicit_patch):
        players = data.get("allPlayers") or []
        game = data.get("gameData") or {}
        seconds = number(game.get("gameTime"))
        events = (data.get("events") or {}).get("Events") or []
        started = next((e.get("EventTime") for e in events if e.get("EventName") == "GameStart"), None)
        ended = any(e.get("EventName") == "GameEnd" for e in events)
        roster = frozenset((p.get("team") or "", p.get("riotId") or p.get("summonerName")
                            or p.get("championName") or "") for p in players)
        game_version = game.get("gameVersion") or game.get("gamePatch")
        price_note = f"装备目录 {version}"
        if catalogue and game_version and patch_series(str(game_version)) != patch_series(version):
            catalogue = {}
            price_note = f"目录 {version} 与对局版本 {game_version} 不匹配，暂停估值"
        elif catalogue and not game_version:
            if explicit_patch:
                price_note += "（手动指定，客户端未报告版本）"
            else:
                catalogue = {}
                price_note += "（客户端未报告版本，请用 --patch 指定匹配目录）"

        catalogue_key = version if catalogue else None
        if ((seconds is not None and self.seconds is not None and seconds < self.seconds)
                or (started is not None and self.started is not None and started != self.started)
                or (roster and self.roster and roster != self.roster)
                or (self.ended and not ended)
                or catalogue_key != self.catalogue_key):
            self.history.clear()
            self.seconds = self.started = self.roster = None
        self.seconds = seconds if seconds is not None else self.seconds
        self.started = started if started is not None else self.started
        self.roster = roster or self.roster
        self.ended = ended
        self.catalogue_key = catalogue_key

        groups, rows, heroes = {}, [], {}
        for player in sorted(players, key=lambda p: p.get("team") != "ORDER"):
            team = player.get("team") or "?"
            hero = player.get("championName") or "—"
            for identity in (player.get("riotId"), player.get("summonerName")):
                if identity:
                    heroes[identity] = hero
            scores = player.get("scores") or {}
            stats = {key: number(scores.get(key)) for key in SCORES}
            cs = stats["creepScore"]
            dead = player.get("isDead")
            respawn = number(player.get("respawnTimer"))
            items, count, value = inventory(player.get("items"), catalogue)
            row = dict(team=team, champion=hero, position=player.get("position") or "—",
                       level=number(player.get("level")), **stats,
                       cs_per_min=round(cs * 60 / seconds, 1) if cs is not None and seconds and seconds > 0 else None,
                       status=("复活 " + fmt(respawn) + " 秒" if respawn is not None else "阵亡")
                       if dead is True else "存活" if dead is False else "—",
                       items=items, item_count=count, item_value=value)
            groups.setdefault(team, []).append(row)
            rows.append(row)

        summaries = {}
        for team, members in groups.items():
            summary = {key: complete_sum(row[key] for row in members) for key in SCORES}
            levels = complete_sum(row["level"] for row in members)
            values = [row["item_value"] for row in members]
            summary["level"] = round(levels / len(members), 1) if levels is not None else None
            summary["item_value"] = tuple(map(sum, zip(*values))) if None not in values else None
            summaries[team] = summary

        delta = None
        if summaries.keys() == TEAMS.keys():
            blue, red = (summaries[team]["item_value"] for team in TEAMS)
            if blue and red and not (blue[1] or red[1]):
                delta = blue[0] - red[0]
        else:
            price_note += " · 当前阵容无法进行蓝红对比"
        if seconds is not None and (not self.history or seconds > self.history[-1][0]):
            self.history.append((seconds, delta))
            del self.history[:-1800]
        elif self.history and seconds == self.history[-1][0]:
            self.history[-1] = (seconds, delta)

        active = data.get("activePlayer") or {}
        champion_stats = active.get("championStats") or {}
        own = {key: number(champion_stats.get(key)) for key in (
            "currentHealth", "maxHealth", "resourceValue", "resourceMax",
            "attackDamage", "abilityPower", "armor", "magicResist")}
        own.update(currentGold=number(active.get("currentGold")),
                   resourceType=champion_stats.get("resourceType") or "资源")

        timeline = []
        for event in events:
            spec = EVENTS.get(event.get("EventName"))
            if spec:
                label, fields = spec
                if event["EventName"] == "ChampionKill":
                    details = [heroes.get(event.get(field), "未知英雄") for field in fields]
                else:
                    details = [str(event[field]) for field in fields if event.get(field)]
                timeline.append([number(event.get("EventTime")), label, " → ".join(details)])
        timeline.sort(key=lambda event: event[0] if event[0] is not None else -1, reverse=True)
        return dict(connected=True, seconds=seconds, teams=summaries, players=rows,
                    active=own, events=timeline[:12], delta=delta,
                    history=self.history.copy(), price_note=price_note)
