"""Idempotent, restart-safe state engine for a cursor-based sports feed."""
import hashlib
import json
import sqlite3
from datetime import datetime
from decimal import Decimal, InvalidOperation

SCHEMA = """
CREATE TABLE IF NOT EXISTS seen(fingerprint TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS state(event_id TEXT, data_type TEXT, updated_at TEXT, body TEXT,
  PRIMARY KEY(event_id, data_type));
CREATE TABLE IF NOT EXISTS quarantine(reason TEXT, payload TEXT);
CREATE TABLE IF NOT EXISTS anomaly(event_id TEXT, reason TEXT);
CREATE TABLE IF NOT EXISTS checkpoint(id INTEGER PRIMARY KEY CHECK(id=1), cursor TEXT);
"""


def fingerprint(message):
    raw = json.dumps(message, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def parse(message):
    """Validate one message. Raises on anything that cannot be applied safely."""
    data = message["data"]
    event_id, data_type = data["orbistatsId"], data["dataType"]
    if event_id is None or data_type is None:
        raise ValueError("missing identity")
    at = datetime.strptime(message["createdAt"], "%d.%m.%Y, %H:%M:%S").isoformat()

    score = None
    if isinstance(data.get("score"), dict):  # score can be "" on odds messages
        score = [data["score"].get("totalHomeScore"), data["score"].get("totalAwayScore")]

    markets = {}
    for market in data.get("markets") or []:
        name = market["providerMarket"]
        prices = {}
        if market.get("open"):
            for bet in market.get("bets") or []:
                if bet.get("price"):
                    line = (bet.get("line") or "").strip()
                    price = str(Decimal(bet["price"].strip()))
                    prices[f'{bet["name"]}|{line}'] = price
        markets[name] = prices  # closed market: all its prices are cleared
    return str(event_id), str(data_type), at, score, markets


class Engine:
    def __init__(self, path=":memory:"):
        self.db = sqlite3.connect(path)
        self.db.executescript(SCHEMA)

    @property
    def cursor(self):
        row = self.db.execute("SELECT cursor FROM checkpoint").fetchone()
        return json.loads(row[0]) if row else 0

    def state(self, event_id, data_type):
        row = self.db.execute(
            "SELECT body FROM state WHERE event_id=? AND data_type=?",
            (str(event_id), str(data_type))).fetchone()
        return json.loads(row[0]) if row else None

    def apply_batch(self, messages, cursor):
        """Apply messages and advance the cursor in ONE transaction."""
        stats = {"applied": 0, "duplicate": 0, "stale": 0, "quarantined": 0}
        with self.db:
            for message in messages:
                stats[self._apply(message)] += 1
            self.db.execute("INSERT OR REPLACE INTO checkpoint VALUES(1, ?)",
                            (json.dumps(cursor),))
        return stats

    def _apply(self, message):
        try:
            event_id, data_type, at, score, markets = parse(message)
        except (KeyError, TypeError, ValueError, AttributeError, InvalidOperation) as exc:
            self.db.execute("INSERT INTO quarantine VALUES(?, ?)",
                            (repr(exc), json.dumps(message)))
            return "quarantined"

        new = self.db.execute("INSERT OR IGNORE INTO seen VALUES(?)",
                              (fingerprint(message),)).rowcount
        if not new:
            return "duplicate"

        row = self.db.execute(
            "SELECT updated_at, body FROM state WHERE event_id=? AND data_type=?",
            (event_id, data_type)).fetchone()
        if row and at < row[0]:
            return "stale"
        body = json.loads(row[1]) if row else {"score": None, "markets": {}}

        if score is not None:
            if self._decreased(body["score"], score):
                # Corrections are legitimate: apply, but flag for review.
                self.db.execute("INSERT INTO anomaly VALUES(?, ?)",
                                (event_id, f'score decreased {body["score"]} -> {score}'))
            body["score"] = score
        body["markets"].update(markets)
        self.db.execute("INSERT OR REPLACE INTO state VALUES(?,?,?,?)",
                        (event_id, data_type, at, json.dumps(body)))
        return "applied"

    @staticmethod
    def _decreased(old, new):
        try:
            return any(Decimal(str(n)) < Decimal(str(o)) for o, n in zip(old, new))
        except (TypeError, InvalidOperation):
            return False
