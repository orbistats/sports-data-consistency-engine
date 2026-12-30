[![Sports Data Consistency Engine by Orbistats](assets/banner.png)](https://orbistats.com/)

# Sports Data Consistency Engine

**Keep live scores and odds correct when feeds repeat, arrive late, break or restart.**

A reference implementation of state reconciliation for real-time sports data: idempotent processing, stale-update protection, atomic cursor checkpoints and market-state safety. Built with Python's standard library and SQLite, and maintained by [Orbistats](https://orbistats.com/).

[Quickstart](#quickstart) · [Architecture](#architecture) · [Consistency rules](#consistency-rules) · [Connect a live feed](#connect-a-live-feed) · [About Orbistats](#about-orbistats)

---

## Table of contents

1. [Why consistency matters](#why-consistency-matters)
2. [Core concepts](#core-concepts)
3. [Architecture](#architecture)
4. [Consistency rules](#consistency-rules)
5. [Failure scenarios](#failure-scenarios)
6. [Quickstart](#quickstart)
7. [Connect a live feed](#connect-a-live-feed)
8. [Data model](#data-model)
9. [Production guidance](#production-guidance)
10. [Limitations](#limitations)
11. [Roadmap](#roadmap)
12. [About Orbistats](#about-orbistats)

## Why consistency matters

A sports application is a chain of copies: provider, feed, your consumer, your database, your cache, your user's screen. Each link can drift from the one before it.

| What goes wrong | What the user sees |
|---|---|
| The same message is processed twice | Duplicate goal alerts, inflated totals |
| An older update arrives after a newer one | The score goes backwards |
| The service crashes after saving the cursor but before saving data | Events silently disappear |
| An odds-only message overwrites the whole record | The score vanishes |
| A suspended market keeps its last price | Users act on a price that is no longer offered |
| One malformed payload stops the loop | Every match freezes |

A successful HTTP response does not mean your state is right. Consistency is a property you have to design and test.

## Core concepts

**Idempotency.** Processing a message once or ten times produces the same state. This lets you retry freely.

**At-least-once delivery.** Most recoverable pipelines can deliver a message again after a failure. Instead of chasing perfect delivery, make repeats harmless.

**Cursor checkpoint.** A marker of how far you have read. It is safe only if it moves together with the data it describes.

**Stale update.** A message older than the state you already hold. Applying it rewrites history.

**Correction.** A newer message that legitimately lowers a value, for example a disallowed goal. A consistency engine must not reject it just because the number went down.

**Quarantine.** A holding area for messages that cannot be applied safely, so they can be inspected without blocking the rest.

**Eventual consistency.** Copies may differ for a moment but converge once all messages are processed. Your job is to make sure they converge on the right answer.

## Architecture

```mermaid
flowchart LR
    A[Feed API] --> B[Poller with backoff]
    B --> C{Valid?}
    C -- no --> Q[(Quarantine)]
    C -- yes --> D{Seen before?}
    D -- yes --> X[Skip]
    D -- no --> E{Older than state?}
    E -- yes --> Y[Ignore]
    E -- no --> F[Merge score and markets]
    F --> G[(State, fingerprints, cursor)]
    F -- score decreased --> H[(Anomaly log)]
```

Everything produced by one batch, including the new cursor, is committed in **one database transaction**. A crash leaves you either before the batch or after it, never halfway.

## Consistency rules

| Rule | Behaviour |
|---|---|
| Identity | State is keyed by `orbistatsId` and `dataType` |
| Deduplication | SHA-256 fingerprint of the canonical JSON message |
| Ordering | A message with an older `createdAt` does not change state |
| Same timestamp | Applied in arrival order |
| Partial updates | A message without a score object keeps the stored score |
| Closed markets | All stored prices for that market are cleared |
| Prices | Parsed with `Decimal`, never binary floating point |
| Corrections | Applied, and recorded in the anomaly log |
| Invalid input | Quarantined; the batch continues |
| Checkpoint | Cursor commits with the data |

## Failure scenarios

**Crash mid-batch.** The transaction rolls back and the old cursor is still in place, so the batch is fetched again.

**Network timeout.** The poller retries with exponential backoff, capped at 60 seconds. The cursor does not move.

**Redelivery or replay.** Fingerprints match, so nothing is applied twice.

**Rejected credentials.** A 401 or 403 stops the process instead of retrying an invalid key forever.

**Silent gap.** This project does **not** claim to detect missing messages. That needs a sequence number or snapshot contract from the source. Treat a cursor as a position marker, not as proof of completeness.

## Quickstart

Requires Python 3.10 or newer. No third-party packages.

```bash
git clone https://github.com/orbistats/sports-data-consistency-engine.git
cd sports-data-consistency-engine
python demo.py
python -m unittest discover -s tests -v
```

The demo delivers five **synthetic** messages (including a duplicate, a late update and a broken one), then delivers the same batch again:

```text
first delivery : {'applied': 2, 'duplicate': 1, 'stale': 1, 'quarantined': 1}
redelivery     : {'applied': 0, 'duplicate': 4, 'stale': 0, 'quarantined': 1}
final score    : [1, 0]
saved cursor   : 105
```

## Connect a live feed

The client uses the request shape in the [Orbistats quickstart guide](https://docs.orbistats.com/getting-started/quickstart.html): `GET /api/customer/provider-data` with `limit`, `since` and the `X-Customer-Key` header.

```bash
export ORBISTATS_BASE_URL="YOUR_BASE_URL"   # issued with your account
export ORBISTATS_KEY="YOUR_CUSTOMER_KEY"    # keep it server-side
PYTHONPATH=src python -m consistency_engine.client
```

Need a key? [Request Orbistats API access](https://orbistats.com/request-access.html). Field definitions are in the [API reference](https://docs.orbistats.com/api-reference/).

> The tests and demo use synthetic data. Run the client against your own account and confirm message shapes before relying on it.

## Data model

| Table | Purpose |
|---|---|
| `state` | Current score and market prices per event and data type |
| `seen` | Fingerprints of processed messages |
| `checkpoint` | Last committed cursor |
| `quarantine` | Rejected payloads with the reason |
| `anomaly` | Score decreases for review |

Quarantined payloads can contain licensed data. Restrict access and set a retention period.

## Production guidance

- Move to PostgreSQL when you need several writers, and partition work by event ID.
- Expire old fingerprints only after confirming how far back your source can redeliver.
- Alert on quarantine growth, anomaly rate and the age of the last applied message.
- Block prices that are stale as well as closed. A quiet feed can leave an old price looking valid.
- If you publish events downstream, use a transactional outbox.

## Limitations

- Single process, single writer.
- No message ID is assumed. Two byte-identical messages count as one, even in the rare case where a value changes and changes back within one second.
- Market merging assumes each listed market is sent with its complete set of bets. Verify this for your feed.
- Timestamps are compared as received. Confirm the time zone and daylight-saving behaviour with your provider.
- The poller does not handle WebSocket streaming.

## Roadmap

- [ ] WebSocket consumer with REST catch-up
- [ ] PostgreSQL storage backend
- [ ] Metrics export
- [ ] Rebuild-and-compare reconciliation from an archived message log
- [ ] .NET and TypeScript ports

---

## About Orbistats

[Orbistats](https://orbistats.com/) is a sports data and odds API provider offering live scores, fixtures, statistics, historical data and odds across 13 sport categories, delivered over REST and WebSocket. Coverage varies by sport, competition, data type and account, so confirm what your plan includes.

### Products

| Product | What it is for |
|---|---|
| [Sports Data API](https://orbistats.com/api/sports-data-api.html) | Fixtures, results and team data |
| [Live Scores API](https://orbistats.com/api/live-scores-api.html) | Real-time scores and match events |
| [Sports Statistics API](https://orbistats.com/api/sports-statistics-api.html) | Team and player statistics |
| [Odds API](https://orbistats.com/api/odds-api.html) | Pre-match and live betting odds |
| [Historical Sports Data](https://orbistats.com/api/historical-sports-data-api.html) | Research and backtesting |
| [WebSocket API](https://orbistats.com/api/websocket-api.html) | Streaming live updates |
| [Webhooks](https://orbistats.com/api/webhooks-api.html) | Forwarding feed events to your endpoint |

### Sports

[Football](https://orbistats.com/sports/football.html) · [Cricket](https://orbistats.com/sports/cricket.html) · [Basketball](https://orbistats.com/sports/basketball.html) · [Tennis](https://orbistats.com/sports/tennis.html) · [Baseball](https://orbistats.com/sports/baseball.html) · [Ice Hockey](https://orbistats.com/sports/ice-hockey.html) · [American Football](https://orbistats.com/sports/american-football.html) · [Esports](https://orbistats.com/sports/esports.html) · [Combat Sports](https://orbistats.com/sports/combat-sports.html) · [Volleyball](https://orbistats.com/sports/volleyball.html) · [Handball](https://orbistats.com/sports/handball.html) · [Golf](https://orbistats.com/sports/golf.html) · [Horse Racing](https://orbistats.com/sports/horse-racing.html)

### Developer resources

[Documentation](https://docs.orbistats.com/) · [Sandbox](https://docs.orbistats.com/testing-and-sandbox/) · [Code examples](https://docs.orbistats.com/code-examples/) · [SDKs](https://docs.orbistats.com/sdks.html) · [Changelog](https://docs.orbistats.com/changelog.html) · [Service status](https://status.orbistats.com/) · [Pricing](https://orbistats.com/pricing.html)

## Contributing and security

Issues and pull requests are welcome. Add a test for every behaviour change, and use synthetic data only. Report vulnerabilities privately as described in [SECURITY.md](SECURITY.md).

## License

Code is released under the [MIT License](LICENSE). The licence does not grant rights to Orbistats data or trademarks; see [data licensing](https://orbistats.com/data-licensing.html).
