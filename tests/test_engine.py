import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from consistency_engine.engine import Engine


def msg(at, score="", markets=None, event=1, kind="demo"):
    data = {"orbistatsId": event, "dataType": kind, "score": score}
    if markets is not None:
        data["markets"] = markets
    return {"createdAt": f"07.12.2026, {at}", "data": data}


def score(home, away):
    return {"totalHomeScore": home, "totalAwayScore": away}


def market(is_open):
    return [{"providerMarket": "Winner", "open": is_open,
             "bets": [{"name": "Home", "price": "1.80", "line": " "}]}]


class EngineTests(unittest.TestCase):
    def test_duplicate_is_ignored(self):
        e = Engine()
        m = msg("21:00:00", score(1, 0))
        self.assertEqual(e.apply_batch([m, m], 1)["duplicate"], 1)

    def test_older_message_cannot_overwrite(self):
        e = Engine()
        e.apply_batch([msg("21:10:00", score(2, 0))], 1)
        self.assertEqual(e.apply_batch([msg("21:05:00", score(1, 0))], 2)["stale"], 1)
        self.assertEqual(e.state(1, "demo")["score"], [2, 0])

    def test_odds_message_keeps_score(self):
        e = Engine()
        e.apply_batch([msg("21:00:00", score(1, 0)),
                       msg("21:01:00", markets=market(True))], 1)
        state = e.state(1, "demo")
        self.assertEqual(state["score"], [1, 0])
        self.assertEqual(state["markets"]["Winner"], {"Home|": "1.80"})

    def test_closed_market_clears_prices(self):
        e = Engine()
        e.apply_batch([msg("21:00:00", markets=market(True)),
                       msg("21:01:00", markets=market(False))], 1)
        self.assertEqual(e.state(1, "demo")["markets"]["Winner"], {})

    def test_correction_is_applied_and_flagged(self):
        e = Engine()
        e.apply_batch([msg("21:00:00", score(2, 0)), msg("21:01:00", score(1, 0))], 1)
        self.assertEqual(e.state(1, "demo")["score"], [1, 0])
        self.assertEqual(e.db.execute("SELECT COUNT(*) FROM anomaly").fetchone()[0], 1)

    def test_bad_message_is_quarantined(self):
        e = Engine()
        stats = e.apply_batch([{"data": {}}, None, msg("21:00:00", score(1, 1))], 3)
        self.assertEqual((stats["quarantined"], stats["applied"]), (2, 1))

    def test_cursor_and_state_survive_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "s.db")
            first = Engine(path)
            first.apply_batch([msg("21:00:00", score(1, 0))], 42)
            first.db.close()
            second = Engine(path)
            self.assertEqual(second.cursor, 42)
            self.assertEqual(second.state(1, "demo")["score"], [1, 0])
            second.db.close()

    def test_failed_batch_rolls_back(self):
        e = Engine()
        with self.assertRaises(TypeError):
            e.apply_batch([msg("21:00:00", score(1, 0))], object())  # cursor not serialisable
        self.assertEqual(e.cursor, 0)
        self.assertIsNone(e.state(1, "demo"))


if __name__ == "__main__":
    unittest.main()
