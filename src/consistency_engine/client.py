"""Polls the documented customer feed. Verify against your own account before production."""
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

from .engine import Engine


def fetch(base_url, key, since, limit=100):
    query = urllib.parse.urlencode({"limit": limit, "since": since})
    request = urllib.request.Request(
        f"{base_url.rstrip('/')}/api/customer/provider-data?{query}",
        headers={"X-Customer-Key": key})
    with urllib.request.urlopen(request, timeout=15) as response:
        return json.load(response)


def main():
    base_url = os.environ["ORBISTATS_BASE_URL"]
    key = os.environ["ORBISTATS_KEY"]
    engine = Engine(os.environ.get("STATE_DB", "state.db"))
    delay = 1
    while True:
        try:
            body = fetch(base_url, key, engine.cursor)
            stats = engine.apply_batch(body["messages"], body["cursor"])
            print(stats)
            delay = 1
            if not body["messages"]:
                time.sleep(5)
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                raise SystemExit(f"Access refused ({exc.code}). Check key and account scope.")
            time.sleep(delay)
            delay = min(delay * 2, 60)
        except (urllib.error.URLError, TimeoutError):
            time.sleep(delay)
            delay = min(delay * 2, 60)


if __name__ == "__main__":
    main()
