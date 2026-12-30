"""In-memory multi-source odds aggregation using Decimal arithmetic."""
from decimal import Decimal, InvalidOperation
from statistics import median


class Aggregator:
    def __init__(self, max_age=30, outlier_ratio=Decimal("0.15")):
        self.max_age = max_age
        self.outlier_ratio = outlier_ratio
        self.quotes = {}  # (event, market, line) -> {source: (at, prices)}

    def update(self, source, event, market, line, prices, at, is_open=True):
        """Store one source's complete quote. Returns False for a late update."""
        key = (str(event), market.strip().lower(), (line or "").strip())
        clean = {}
        if is_open:
            for outcome, price in prices.items():
                value = Decimal(str(price).strip())
                if not value.is_finite() or value <= 1:
                    raise ValueError(f"invalid decimal odds: {price!r}")
                clean[outcome.strip().lower()] = value
        book = self.quotes.setdefault(key, {})
        if source in book and at < book[source][0]:
            return False
        book[source] = (at, clean)  # empty dict = suspended
        return True

    def view(self, event, market, line, outcomes, now):
        """Aggregate fresh, open quotes for the expected outcomes."""
        key = (str(event), market.strip().lower(), (line or "").strip())
        wanted = [o.strip().lower() for o in outcomes]
        fresh = {s: p for s, (at, p) in self.quotes.get(key, {}).items()
                 if p and now - at <= self.max_age}
        best, consensus, outliers = {}, {}, []
        for outcome in wanted:
            offers = {s: p[outcome] for s, p in fresh.items() if outcome in p}
            if not offers:
                continue
            source = max(sorted(offers), key=offers.get)
            best[outcome] = (offers[source], source)
            middle = median(offers.values())
            consensus[outcome] = middle
            if len(offers) >= 3:
                outliers += [(s, outcome, v) for s, v in offers.items()
                             if abs(v - middle) / middle > self.outlier_ratio]
        complete = bool(wanted) and len(best) == len(wanted)
        margins = {s: overround(p[o] for o in wanted)
                   for s, p in fresh.items() if set(p) == set(wanted)}
        return {
            "sources": sorted(fresh),
            "best": best,
            "consensus": consensus,
            "margins": margins,
            "best_book_sum": overround(v for v, _ in best.values()) if complete else None,
            "fair": fair(consensus) if complete else None,
            "outliers": outliers,
        }


def implied(price):
    return Decimal(1) / price


def overround(prices):
    """Sum of implied probabilities minus 1. Negative values deserve scrutiny."""
    return sum(map(implied, prices)) - 1


def fair(prices):
    """Proportional margin removal. A simple estimate, not a true probability."""
    total = sum(implied(p) for p in prices.values())
    return {o: implied(p) / total for o, p in prices.items()}


def ingest_message(aggregator, source, message, at):
    """Adapter for the documented data.markets[].bets[] shape. Returns rejected count."""
    data = message["data"]
    event, rejected = data["orbistatsId"], 0
    for market in data.get("markets") or []:
        try:
            lines = {}
            for bet in market.get("bets") or []:
                line = (bet.get("line") or "").strip()
                prices = lines.setdefault(line, {})
                if bet.get("price"):
                    prices[bet["name"]] = bet["price"]
            name = market["providerMarket"]
            is_open = bool(market.get("open"))
            # A closed market suspends every line this source previously quoted.
            if not is_open:
                for ev, mk, line in list(aggregator.quotes):
                    if ev == str(event) and mk == name.strip().lower():
                        lines.setdefault(line, {})
            for line, prices in lines.items():
                aggregator.update(source, event, name, line, prices, at, is_open)
        except (KeyError, TypeError, ValueError, AttributeError, InvalidOperation):
            rejected += 1
    return rejected
