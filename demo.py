import json
import sys

sys.path.insert(0, "src")
from odds_engine.engine import Aggregator

engine = Aggregator(max_age=30)
for q in json.load(open("samples/synthetic_quotes.json")):
    engine.update(q["source"], 9001, "Match Winner", "", q["prices"], q["at"])

view = engine.view(9001, "Match Winner", "", ["Home", "Draw", "Away"], now=110)
print("fresh sources:", ", ".join(view["sources"]))
for outcome, (price, source) in view["best"].items():
    print(f"best {outcome:<5}: {price} ({source}), fair {view['fair'][outcome]:.1%}")
for source, margin in sorted(view["margins"].items()):
    print(f"margin {source}: {margin:.2%}")
print(f"best-price margin: {view['best_book_sum']:.2%}")
