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


def player_aliases(player):
    game_name = player.get("riotIdGameName")
    tag = player.get("riotIdTagLine")
    aliases = {value for value in (player.get("riotId"), game_name, player.get("summonerName"))
               if isinstance(value, str) and value}
    bare_names = {alias.partition("#")[0] for alias in aliases}
    aliases.update(bare_names - {""})
    if isinstance(game_name, str) and game_name and isinstance(tag, str) and tag:
        aliases.add(f"{game_name}#{tag}")
    return aliases


def event_hero(identity, heroes):
    candidates = heroes.get(identity, ()) if isinstance(identity, str) else ()
    return candidates[0] if len(candidates) == 1 and candidates[0] != "—" else "未知英雄"


def inventory(items, catalogue):
    if items is None:
        return "—", None, None
    if isinstance(items, dict) and "itemID" in items:
        items = [items]
    if not isinstance(items, (list, tuple)):
        return "装备数据未知", None, None
    catalogue = catalogue if isinstance(catalogue, dict) else {}
    names, total, unknown = [], 0, 0
    complete_count = True
    for item in items:
        fields = item if isinstance(item, dict) else {}
        raw_id = fields.get("itemID") if isinstance(item, dict) else item
        item_id = str(raw_id) if type(raw_id) is int and raw_id >= 0 else raw_id
        if not (isinstance(item_id, str) and item_id.isascii() and item_id.isdecimal()):
            item_id = ""
            complete_count = False
        elif not (item_id := item_id.lstrip("0")):
            continue
        count = fields.get("count")
        count = count if type(count) is int and count > 0 else 1
        reference = catalogue.get(item_id, {})
        reference = reference if isinstance(reference, dict) else {}
        name = next((name for name in (reference.get("name"), fields.get("displayName"))
                     if isinstance(name, str) and name), item_id or "未知装备")
        names.append(name + (f" ×{count}" if count > 1 else ""))
        gold = reference.get("gold")
        price = number(gold.get("total")) if isinstance(gold, dict) else None
        if not item_id or price is None or price < 0:
            unknown += count
        else:
            total += price * count
    return ("、".join(names) or "—", len(names) if complete_count else None,
            (total, unknown) if catalogue else None)


def value_text(value):
    if value is None:
        return "—"
    total, unknown = value
    return fmt(total) + ("+?" if unknown else "")


def team_stat_text(summary, key):
    value = summary.get(key)
    known, members = summary.get("stat_coverage", {}).get(key, (0, 0))
    if key == "level" and members:
        return f"{fmt(value)} ({known}/{members})"
    return fmt(value) + ("+?" if 0 < known < members else "")


class Match:
    def __init__(self):
        self.history = []
        self.seconds = None
        self.started = None
        self.roster = None
        self.ended = False
        self.catalogue_key = None
        self.history_events = []

    def report(self, data, catalogue, version, explicit_patch):
        if data is None:
            return {"connected": False}
        if not isinstance(data, dict) or not data:
            return {"connected": False, "unavailable": True}
        try:
            return self.snapshot(data, catalogue, version, explicit_patch)
        except (AttributeError, TypeError, ValueError, OverflowError):
            return {"connected": False, "unavailable": True}

    def snapshot(self, data, catalogue, version, explicit_patch):
        if not isinstance(catalogue, dict):
            catalogue, version = {}, "加载失败"
        players = data.get("allPlayers")
        if players is not None and not isinstance(players, list):
            raise ValueError("invalid player list")
        players = players or []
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
            price_note = f"目录 {version} 与对局版本 {game_version} 不匹配，暂停估值。请用 --patch 指定匹配目录"
        elif catalogue and not game_version:
            if explicit_patch:
                price_note += "（手动指定，客户端未报告版本）"
            else:
                price_note += "（最新目录，对局版本未核实，仅供估算）"

        groups, rows, heroes = {}, [], {}
        for player in sorted(players, key=lambda p: p.get("team") != "ORDER"):
            team = player.get("team") or "?"
            hero = player.get("championName") or "—"
            for identity in player_aliases(player):
                heroes.setdefault(identity, []).append(hero)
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
            summary, stat_coverage = {}, {}
            for key in (*SCORES, "level"):
                known = [row[key] for row in members if row[key] is not None]
                stat_coverage[key] = (len(known), len(members))
                summary[key] = sum(known) if known else None
                if key == "level" and known:
                    summary[key] = round(summary[key] / len(known), 1)
            summary["stat_coverage"] = stat_coverage
            values = [row["item_value"] for row in members if row["item_value"] is not None]
            missing = len(members) - len(values)
            summary["item_value"] = (sum(total for total, _ in values),
                                     missing + sum(unknown for _, unknown in values)) if values else None
            summary["item_coverage"] = (sum(unknown == 0 for _, unknown in values), len(members))
            summaries[team] = summary

        delta = None
        if summaries.keys() == TEAMS.keys():
            blue, red = (summaries[team]["item_value"] for team in TEAMS)
            if blue and red and not (blue[1] or red[1]):
                delta = blue[0] - red[0]
        else:
            price_note += " · 当前阵容无法进行蓝红对比"
        active = data.get("activePlayer") or {}
        champion_stats = active.get("championStats") or {}
        own = {key: number(champion_stats.get(key)) for key in (
            "currentHealth", "maxHealth", "resourceValue", "resourceMax",
            "attackDamage", "abilityPower", "armor", "magicResist")}
        own.update(currentGold=number(active.get("currentGold")),
                   resourceType=champion_stats.get("resourceType") or "资源")

        timeline, history_events, seen = [], [], set()
        for event in events:
            spec = EVENTS.get(event.get("EventName"))
            if spec:
                label, fields = spec
                if event["EventName"] == "ChampionKill":
                    details = [event_hero(event.get(field), heroes) for field in fields]
                else:
                    details = [str(event[field]) for field in fields if event.get(field)]
                entry = [number(event.get("EventTime")), label, " → ".join(details)]
                event_id = event.get("EventID")
                # Used only in memory to recognize the same event as roster visibility changes.
                key = event_id if type(event_id) is int else (
                    entry[0], event["EventName"], tuple(str(event.get(field)) for field in fields))
                if key in seen:
                    continue
                seen.add(key)
                timeline.append(entry)
                history_events.append((key, tuple(entry)))
        timeline.sort(key=lambda event: event[0] if event[0] is not None else -1, reverse=True)
        self.history_events = history_events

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

        if seconds is not None and (not self.history or seconds > self.history[-1][0]):
            self.history.append((seconds, delta))
            del self.history[:-1800]
        elif self.history and seconds == self.history[-1][0]:
            self.history[-1] = (seconds, delta)

        return dict(connected=True, seconds=seconds, teams=summaries, players=rows,
                    active=own, events=timeline[:12], delta=delta,
                    history=self.history.copy(), price_note=price_note)
