"""Anonymous Web trend samples and bounded local replay storage."""
from collections import Counter, deque
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from time import monotonic
from uuid import uuid4

from app.panel_data import SCORES, TEAMS, number

METRICS = ("item_value", *SCORES)
HISTORY_PATH = Path(__file__).resolve().parents[1] / "data" / "history.sqlite3"
MAX_MATCHES = 50
MAX_POINTS = 3600
MAX_EVENTS = 1000
SAMPLE_SECONDS = 3
RECONNECT_SECONDS = 90


def values(row, *, team=False):
    price = row["item_value"]
    result = [price[0] if price and not price[1] else None]
    for key in SCORES:
        known, members = row["stat_coverage"][key] if team else (1, 1)
        complete = known == members
        result.append(row[key] if complete else None)
    return [value if number(value) is not None and value >= 0 else None for value in result]


class Trends:
    def __init__(self, path):
        self.path = path
        self.storage_error = False
        self.current = None
        self.points = deque(maxlen=MAX_POINTS)
        self.slots = {}
        self.heroes = {}
        self.events = {}
        self.seconds = self.started = self.last_seen = None
        self.gap = False

    @contextmanager
    def database(self):
        with closing(sqlite3.connect(self.path, timeout=0.5)) as db, db:
            yield db

    def initialize(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.database() as db:
                db.execute("""CREATE TABLE IF NOT EXISTS matches (
                    id TEXT PRIMARY KEY, recorded_at TEXT NOT NULL,
                    ended INTEGER NOT NULL, heroes TEXT NOT NULL)""")
                db.execute("""CREATE TABLE IF NOT EXISTS samples (
                    match_id TEXT NOT NULL REFERENCES matches(id) ON DELETE CASCADE,
                    seconds REAL NOT NULL, gap INTEGER NOT NULL, series TEXT NOT NULL,
                    PRIMARY KEY (match_id, seconds))""")
                db.execute("""CREATE TABLE IF NOT EXISTS details (
                    match_id TEXT NOT NULL, seconds REAL NOT NULL, players TEXT NOT NULL,
                    PRIMARY KEY (match_id, seconds),
                    FOREIGN KEY (match_id, seconds) REFERENCES samples(match_id, seconds) ON DELETE CASCADE)""")
                db.execute("""CREATE TABLE IF NOT EXISTS events (
                    match_id TEXT NOT NULL REFERENCES matches(id) ON DELETE CASCADE,
                    seconds REAL NOT NULL, label TEXT NOT NULL, detail TEXT NOT NULL,
                    PRIMARY KEY (match_id, seconds, label, detail))""")
        except (OSError, sqlite3.Error):
            self.storage_error = True

    def observe(self, raw, view, timeline):
        now = monotonic()
        seconds = view.get("seconds")
        if self.current and now - self.last_seen > RECONNECT_SECONDS and not self.current["ended"]:
            self.current["status"] = "interrupted"
        if seconds is None or seconds < 0:
            self.gap = True
            return

        events = (raw.get("events") or {}).get("Events") or []
        started = next((number(event.get("EventTime")) for event in events
                        if event.get("EventName") == "GameStart"), None)
        ended = any(event.get("EventName") == "GameEnd" for event in events)
        players = sorted(raw.get("allPlayers") or [], key=lambda p: p.get("team") != "ORDER")
        counts = Counter()
        rows = {}
        for player, row in zip(players, view["players"]):
            identity = (row["team"], row["champion"],
                        player.get("riotId") or player.get("summonerName") or "")
            counts[identity] += 1
            rows[(*identity, counts[identity])] = row

        known, observed = self.slots.keys(), rows.keys()
        changed = (self.seconds is not None and seconds < self.seconds
                   or started is not None and self.started is not None and started != self.started
                   or bool(known and observed and not (known <= observed or observed <= known)))
        if self.current and self.current["ended"] and not changed:
            return
        if self.current is None or changed or self.current["status"] == "interrupted":
            self.current = {"id": uuid4().hex, "status": "recording", "ended": False,
                            "recorded_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
            self.points.clear()
            self.slots.clear()
            self.heroes.clear()
            self.events.clear()
            self.started = None
            self.gap = False
        self.started = started if started is not None else self.started
        self.seconds, self.last_seen = seconds, now

        for identity, row in rows.items():
            if identity not in self.slots:
                slot = str(len(self.slots) + 1)
                self.slots[identity] = slot
                self.heroes[slot] = [row["team"], row["champion"]]
        last = self.points[-1][0] if self.points else None
        sample = last is None or seconds > last and (ended or self.gap or seconds - last >= SAMPLE_SECONDS)
        details = {}
        if sample:
            missing_teams = {identity[0] for identity in self.slots.keys() - observed}
            series = {team: values(view["teams"][team], team=True) for team in TEAMS
                      if team in view["teams"] and team not in missing_teams}
            series.update((self.slots[identity], values(row)) for identity, row in rows.items())
            details = {self.slots[identity]: [row["level"], row["items"]] for identity, row in rows.items()}
            self.points.append((seconds, last is not None and (self.gap or seconds - last > 8), series))
            self.gap = False
        # The public API can repeat events from before the panel began polling.
        start = self.points[0][0]
        new_events = {key: event for key, event in timeline
                      if key not in self.events and event[0] is not None and start <= event[0] <= seconds}
        if new_events:
            self.events.update(new_events)
            self.events = dict(sorted(self.events.items(), key=lambda item: item[1],
                                      reverse=True)[:MAX_EVENTS])
        if ended:
            self.current.update(ended=True, status="completed")
        if sample or ended or new_events:
            retained = [event for key, event in new_events.items() if key in self.events]
            self.save(sample, details, retained)

    def save(self, sample, details, events):
        if self.storage_error:
            return
        match_id = self.current["id"]
        try:
            with self.database() as db:
                db.execute("PRAGMA foreign_keys = ON")
                db.execute("""INSERT INTO matches VALUES (?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET ended=excluded.ended, heroes=excluded.heroes""",
                           (match_id, self.current["recorded_at"], self.current["ended"], json.dumps(self.heroes)))
                if sample:
                    seconds, gap, series = self.points[-1]
                    db.execute("INSERT INTO samples VALUES (?, ?, ?, ?)",
                               (match_id, seconds, gap, json.dumps(series, allow_nan=False)))
                    db.execute("INSERT INTO details VALUES (?, ?, ?)",
                               (match_id, seconds, json.dumps(details, ensure_ascii=False, allow_nan=False)))
                    db.execute("DELETE FROM samples WHERE match_id=? AND seconds<?",
                               (match_id, self.points[0][0]))
                if events:
                    db.executemany("INSERT OR IGNORE INTO events VALUES (?, ?, ?, ?)",
                                   ((match_id, *event) for event in events))
                if sample or events:
                    db.execute("DELETE FROM events WHERE match_id=? AND seconds<?",
                               (match_id, self.points[0][0]))
                    db.execute("""DELETE FROM events WHERE rowid IN (
                        SELECT rowid FROM events WHERE match_id=?
                        ORDER BY seconds DESC, label DESC, detail DESC LIMIT -1 OFFSET ?)""",
                               (match_id, MAX_EVENTS))
                db.execute("""DELETE FROM matches WHERE id IN (
                    SELECT id FROM matches ORDER BY rowid DESC LIMIT -1 OFFSET ?)""", (MAX_MATCHES,))
        except (sqlite3.Error, ValueError):
            self.storage_error = True

    def live(self):
        match = self.current
        return {"match": match, "heroes": self.heroes, "points": list(self.points),
                "storage_error": self.storage_error, "disconnected": self.gap}

    def history(self, match_id=None):
        if self.storage_error:
            return {"storage_error": True}
        try:
            with self.database() as db:
                if match_id is None:
                    rows = db.execute("""SELECT id, recorded_at, ended FROM matches
                                         ORDER BY rowid DESC LIMIT ?""", (MAX_MATCHES,))
                    return {"matches": [self.metadata(*row) for row in rows]}
                row = db.execute("SELECT recorded_at, ended, heroes FROM matches WHERE id=?",
                                 (match_id,)).fetchone()
                if row is None:
                    return None
                recorded_at, ended, heroes = row
                points = db.execute("""SELECT seconds, gap, series FROM samples
                    WHERE match_id=? ORDER BY seconds""", (match_id,))
                details = db.execute("""SELECT seconds, players FROM details
                    WHERE match_id=? ORDER BY seconds""", (match_id,))
                events = db.execute("""SELECT seconds, label, detail FROM events
                    WHERE match_id=? ORDER BY seconds, label, detail""", (match_id,))
                return {"match": self.metadata(match_id, recorded_at, ended),
                        "heroes": json.loads(heroes),
                        "points": [(seconds, bool(gap), json.loads(series)) for seconds, gap, series in points],
                        "details": [(seconds, json.loads(players)) for seconds, players in details],
                        "events": list(events)}
        except (sqlite3.Error, ValueError):
            return {"storage_error": True}

    def metadata(self, match_id, recorded_at, ended):
        status = "completed" if ended else "interrupted"
        if self.current and self.current["id"] == match_id:
            status = self.current["status"]
        return {"id": match_id, "recorded_at": recorded_at, "status": status}
