import os
import sys
import unittest
from decimal import Decimal

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from odds_engine.engine import Aggregator, ingest_message

OUT = ["Home", "Away"]


def view(a, now=10):
    return a.view(1, "Winner", "", OUT, now)


class Tests(unittest.TestCase):
    def setUp(self):
        self.a = Aggregator(max_age=30)

    def put(self, source, home, away, at=1, **kw):
        return self.a.update(source, 1, "Winner", "", {"Home": home, "Away": away}, at, **kw)

    def test_best_price_across_sources(self):
        self.put("a", "1.90", "1.95")
        self.put("b", "2.00", "1.85")
        best = view(self.a)["best"]
        self.assertEqual(best["home"], (Decimal("2.00"), "b"))
        self.assertEqual(best["away"], (Decimal("1.95"), "a"))

    def test_stale_quote_excluded(self):
        self.put("a", "2.00", "2.00")
        self.assertEqual(view(self.a, now=100)["sources"], [])

    def test_late_update_rejected(self):
        self.put("a", "2.00", "2.00", at=5)
        self.assertFalse(self.put("a", "3.00", "1.50", at=4))

    def test_suspension_removes_source(self):
        self.put("a", "2.00", "2.00")
        self.put("a", "2.00", "2.00", at=2, is_open=False)
        self.assertEqual(view(self.a)["best"], {})

    def test_invalid_price(self):
        for bad in ("1.00", "NaN", "-2"):
            with self.assertRaises((ValueError, ArithmeticError)):
                self.put("a", bad, "2.00")

    def test_margin_and_fair_probability(self):
        self.put("a", "1.90", "1.90")
        v = view(self.a)
        self.assertAlmostEqual(float(v["margins"]["a"]), 0.0526, places=4)
        self.assertEqual(v["fair"]["home"], v["fair"]["away"])

    def test_incomplete_market_has_no_fair_price(self):
        self.a.update("a", 1, "Winner", "", {"Home": "2.00"}, 1)
        self.assertIsNone(view(self.a)["fair"])

    def test_outlier_flagged(self):
        for source, home in (("a", "2.00"), ("b", "2.02"), ("c", "3.00")):
            self.put(source, home, "1.80")
        self.assertEqual(view(self.a)["outliers"], [("c", "home", Decimal("3.00"))])

    def test_message_adapter_and_close(self):
        def message(is_open, bets):
            return {"data": {"orbistatsId": 1, "markets": [
                {"providerMarket": "Winner", "open": is_open, "bets": bets}]}}
        bets = [{"name": n, "price": "1.90", "line": " "} for n in OUT]
        ingest_message(self.a, "a", message(True, bets), 1)
        self.assertEqual(view(self.a)["sources"], ["a"])
        ingest_message(self.a, "a", message(False, []), 2)
        self.assertEqual(view(self.a)["sources"], [])


if __name__ == "__main__":
    unittest.main()
