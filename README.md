[![Sports Odds Aggregation Engine by Orbistats](assets/banner.png)](https://orbistats.com/)

# Sports Odds Aggregation Engine

**Turn odds from several sources into one clean, comparable and trustworthy market view.**

A reference implementation for multi-source odds aggregation: best price, consensus price, bookmaker margin, implied probability, stale-quote expiry, market suspension and outlier detection. Python standard library only, maintained by [Orbistats](https://orbistats.com/).

[Quickstart](#quickstart) · [Architecture](#architecture) · [Odds maths](#odds-maths) · [Using feed messages](#using-feed-messages) · [About Orbistats](#about-orbistats)

---

## Table of contents

1. [What is odds aggregation](#what-is-odds-aggregation)
2. [Why it is hard](#why-it-is-hard)
3. [Core concepts](#core-concepts)
4. [Architecture](#architecture)
5. [Odds maths](#odds-maths)
6. [Aggregation rules](#aggregation-rules)
7. [Quickstart](#quickstart)
8. [Using feed messages](#using-feed-messages)
9. [Production guidance](#production-guidance)
10. [Limitations](#limitations)
11. [Roadmap](#roadmap)
12. [About Orbistats](#about-orbistats)

## What is odds aggregation

Different bookmakers price the same outcome differently and update at different speeds. An aggregation engine collects those quotes, lines them up so that like is compared with like, and answers practical questions:

- Which source offers the highest price right now?
- What is the typical (consensus) price?
- How much margin is built into each book?
- Which quotes are old, suspended or unusual?

Odds comparison sites, trading dashboards, research tools and media products all rest on this layer.

## Why it is hard

| Problem | Risk if ignored |
|---|---|
| Sources name markets and outcomes differently | Unrelated prices get compared |
| Lines differ (over 2.5 and over 3.5) | False "best price" |
| One source stops updating | An old price looks like the best one |
| A market is suspended | A price nobody offers stays on screen |
| Updates arrive out of order | Prices move backwards |
| Floating point arithmetic | Rounding drift |
| A source publishes a wrong price | It dominates the best-price column |

The highest number is often the one that deserves the most suspicion.

## Core concepts

**Decimal odds.** The total return per unit staked, including the stake. 2.50 returns 2.50 for every 1.

**Implied probability.** `1 / odds`. Odds of 2.50 imply 40%.

**Overround (margin).** The amount by which implied probabilities of all outcomes exceed 100%.

**Consensus price.** The median across sources. It resists a single extreme quote better than the average.

**Fair probability.** Implied probability with the margin removed. It is an estimate, and the method chosen changes the answer.

**Stale quote.** A price not refreshed within the allowed age.

**Line.** The threshold or handicap attached to a market. Only matching lines are comparable.

## Architecture

```mermaid
flowchart LR
    A[Source A] --> N[Adapter and normalisation]
    B[Source B] --> N
    C[Source C] --> N
    N --> V{Valid and in order?}
    V -- no --> R[Reject]
    V -- yes --> S[(Latest quote per source)]
    S --> F{Fresh and open?}
    F -- yes --> G[Best, consensus, margin, fair, outliers]
    F -- no --> X[Excluded]
    G --> O[Your API, dashboard or alerts]
```

Each source keeps its own latest quote. Aggregates are calculated on read, so an expired or suspended price can never linger inside a cached "best" value.

## Odds maths

For a three-way market priced 2.10 / 3.40 / 3.60:

| Outcome | Odds | Implied probability |
|---|---|---|
| Home | 2.10 | 47.62% |
| Draw | 3.40 | 29.41% |
| Away | 3.60 | 27.78% |

```text
overround        = 47.62 + 29.41 + 27.78 - 100 = 4.81%
fair probability = implied / sum of implied      (proportional method)
fair Home        = 47.62 / 104.81 = 45.43%
```

If the best prices across sources produce a sum **below** 100%, the engine reports a negative `best_book_sum`. Treat this first as a data-quality warning: it is frequently caused by a delayed quote or mismatched markets. It is not a promise of profit.

## Aggregation rules

| Rule | Behaviour |
|---|---|
| Comparison key | Event, market name and line |
| Latest wins | Older updates from the same source are rejected |
| Expiry | Quotes older than `max_age` seconds are excluded (default 30) |
| Suspension | A closed quote removes that source from the view |
| Validation | Odds must be finite and greater than 1 |
| Margin | Only for sources quoting exactly the expected outcomes |
| Fair probability | Only when every expected outcome has a price |
| Best-price ties | First source name alphabetically |
| Outliers | With 3+ sources, over 15% from the median is flagged, not removed |

## Quickstart

Requires Python 3.10 or newer. No third-party packages.

```bash
git clone https://github.com/orbistats/sports-odds-aggregation-engine.git
cd sports-odds-aggregation-engine
python demo.py
python -m unittest discover -s tests -v
```

Output with **synthetic** data (`book-c` is deliberately stale):

```text
fresh sources: book-a, book-b
best home : 2.10 (book-a), fair 46.2%
best draw : 3.50 (book-b), fair 27.8%
best away : 3.75 (book-b), fair 26.1%
margin book-a: 4.81%
margin book-b: 4.02%
best-price margin: 2.86%
```

## Using feed messages

`ingest_message()` reads the `markets[].bets[]` shape shown in the [Orbistats quickstart guide](https://docs.orbistats.com/getting-started/quickstart.html):

```python
import time
from odds_engine.engine import Aggregator, ingest_message

engine = Aggregator(max_age=30)
rejected = ingest_message(engine, "source-label", message, time.time())
```

Run it with `src` on your `PYTHONPATH`. You supply the source label yourself, because this project does not assume which message field identifies a bookmaker. Fetch with your `X-Customer-Key` from a server, never from browser code. See the [API reference](https://docs.orbistats.com/api-reference/) and [request access](https://orbistats.com/request-access.html).

## Production guidance

- Maintain explicit mapping tables for market and outcome names. Do not rely on fuzzy matching.
- Set `max_age` per sport and per phase. In-play needs a much shorter window than pre-match.
- Expire on the source's own timestamp once you have confirmed its time zone, so replayed data does not look fresh.
- Persist quote history if you need line-movement analysis.
- Alert when the number of fresh sources falls.
- Confirm that your licences permit combining and displaying each source's odds.

## Limitations

- In memory and single-threaded; state is lost on restart.
- Each update must contain a source's complete set of outcomes for a market and line.
- Handicap markets where the two sides carry opposite line strings need a mapping step before aggregation.
- Exchange commission, liquidity and stake limits are not modelled.
- Not tested against a live account. The adapter is built from the published example.

This software is for data engineering and analysis. It does not place bets or give betting advice. Follow the laws and licensing rules that apply to you, and use it responsibly.

## Roadmap

- [ ] Market and outcome mapping registry
- [ ] Line-movement history and alerts
- [ ] Alternative margin-removal methods
- [ ] Redis or PostgreSQL storage
- [ ] WebSocket ingestion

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

