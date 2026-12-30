import json
import sys

sys.path.insert(0, "src")
from consistency_engine.engine import Engine

feed = json.load(open("samples/synthetic_feed.json"))
engine = Engine()
print("first delivery :", engine.apply_batch(feed["messages"], feed["cursor"]))
print("redelivery     :", engine.apply_batch(feed["messages"], feed["cursor"]))
print("final score    :", engine.state(9001, "demo-score")["score"])
print("saved cursor   :", engine.cursor)
